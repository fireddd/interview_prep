"""Extension 3 (Staff) — One limit across a fleet, by leasing instead of asking.

`time.monotonic()` is per-process, so N replicas behind a load balancer each enforce the whole
limit and a client gets N times what it paid for. The README names this as the first thing to
say when asked to scale the limiter out; this is the part after that.

THE TENSION. Two guarantees in the client contract cannot both survive a fleet:

  * "the total granted across a window never exceeds the configured limit", and
  * "`try_acquire` is bounded by local work — it never raises, never blocks on anything, and
    calls for different keys never block each other."

Exactness needs one round trip to shared state per request, which puts a network hop, a timeout
and someone else's availability on the hot path of the component whose entire job is protecting
the hot path. Locality needs no round trip, which means no node can know what the others have
spent. You cannot have both, and pretending otherwise is how a rate limiter becomes the outage.

THE RESOLUTION. Nodes do not ask permission per request; they **lease** a block of the global
budget and spend it locally. The error that buys is deliberately one-sided:

  * While the store is reachable the fleet **never over-admits**. Leases are the unit of
    accounting and the store never issues more than `limit` per window, so grants are bounded by
    issued units, exactly.
  * It may **under-admit** instead. A node holding an unused lease has stranded that budget for
    the rest of the window, so the fleet can serve as few as `limit - N*(lease_size - 1)`. The
    lease size is therefore the whole trade, spelled out in one number: round trips fall by a
    factor of `lease_size`, worst-case under-admission rises by `N*(lease_size - 1)`.
  * A partition is a policy choice, not an accident, and both options are bounded and stated.
    `FAIL_CLOSED` keeps the exact bound and degrades to whatever each node has already leased.
    `FAIL_OPEN_SHARE` falls back to a static `limit // nodes` share per node, admitting at most
    `limit + N*share <= 2*limit` — worse than exact, still nothing like the `N*limit` you get
    from independent nodes.

Client contract delta:
  * "never exceeds the limit" becomes "never exceeds the limit while the store is reachable; at
    most `2*limit` while it is not, under FAIL_OPEN_SHARE".
  * A new promise appears: the fleet serves at least `limit - N*(lease_size - 1)`.
  * `Decision.remaining` now means *this node's local budget*, not the fleet's. `headers()` built
    from it under-reports, which is the right direction to be wrong in.
  * `try_acquire` may now block for the duration of one store round trip, and only on the request
    that renews a lease — one in `lease_size` of them.

One thing genuinely could not be reused: `RateLimiter`'s per-key registry. `StrategyFactory` takes
no arguments, so a strategy cannot learn the key it is limiting, and a leased strategy must know
its key to address the shared store. That is the one-line upstream change worth making
(`StrategyFactory.__call__(key)` — README follow-up 5 asks for it for per-customer plans), and it
is a distributed implementation that surfaces the need.

    python3 problems/rate-limiter/extension_3_distributed_leases.py
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from solution import (
    Decision,
    FakeClock,
    FixedWindowStrategy,
    RateLimiter,
    RateLimitError,
)


class StoreUnavailable(RateLimitError):
    """The shared budget store could not be reached. Never propagates to the caller."""


class LeaseStore:
    """Stand-in for the one atomic counter in Redis. One aligned window, one number per key.

    The only operation is "give me up to `want` units of this key's budget for this window",
    which is a single `INCRBY`-and-clamp — the same shape as the Lua script you would actually
    deploy. Everything else in this file exists so that this call happens rarely.
    """

    def __init__(self, limit: int, window_seconds: float) -> None:
        self._limit = limit
        self._window = window_seconds
        self._issued: dict[tuple[str, int], int] = {}
        self._lock = threading.Lock()
        self.round_trips = 0
        self.failed_round_trips = 0
        self.available = True

    def window_index(self, now: float) -> int:
        return math.floor(now / self._window)

    def lease(self, key: str, now: float, want: int) -> int:
        if not self.available:
            self.failed_round_trips += 1
            raise StoreUnavailable(f"lease store unreachable for {key!r}")
        with self._lock:
            self.round_trips += 1
            slot = (key, self.window_index(now))
            issued = self._issued.get(slot, 0)
            granted = max(0, min(want, self._limit - issued))
            self._issued[slot] = issued + granted
            return granted

    def issued(self, key: str, now: float) -> int:
        with self._lock:
            return self._issued.get((key, self.window_index(now)), 0)

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def window(self) -> float:
        return self._window


class PartitionPolicy(Enum):
    """What a node does when it cannot renew a lease. Both answers are defensible; pick one."""

    FAIL_CLOSED = "fail_closed"          # exact bound preserved, availability sacrificed
    FAIL_OPEN_SHARE = "fail_open_share"  # static 1/N share, bound relaxed to <= 2*limit


@dataclass(slots=True)
class _Local:
    """One key's leased budget on one node, valid for one window."""

    window_index: int
    budget: int = 0
    degraded: int = 0    # units self-issued during a partition, this window
    exhausted: bool = False  # the store said "empty" for this window; stop asking


class DistributedRateLimiter:
    """One node's view of a fleet-wide limit. Same call shape as `RateLimiter.try_acquire`.

    The per-key locking is the base design's, for the base design's reason: a rate limiter that
    serialises unrelated clients is the bottleneck it exists to prevent. Here it matters more,
    because the critical section can now contain a network round trip — so a slow store must
    stall one key, never the process.
    """

    def __init__(
        self,
        node_id: str,
        store: LeaseStore,
        clock: Callable[[], float],
        node_count: int = 1,
        lease_size: int = 10,
        policy: PartitionPolicy = PartitionPolicy.FAIL_CLOSED,
    ) -> None:
        self.node_id = node_id
        self._store = store
        self._clock = clock
        self._share = store.limit // max(1, node_count)
        self._lease_size = max(1, lease_size)
        self._policy = policy
        self._locals: dict[str, _Local] = {}
        self._key_locks: dict[str, threading.Lock] = {}
        self._registry_lock = threading.Lock()
        self.granted = 0

    def _slot(self, key: str, index: int) -> tuple[_Local, threading.Lock]:
        with self._registry_lock:
            lock = self._key_locks.setdefault(key, threading.Lock())
            state = self._locals.get(key)
            if state is None:
                state = self._locals[key] = _Local(index)
            return state, lock

    def try_acquire(self, key: str, cost: int = 1) -> Decision:
        now = self._clock()
        index = self._store.window_index(now)
        state, lock = self._slot(key, index)
        with lock:
            if state.window_index != index:
                state.window_index, state.budget = index, 0
                state.degraded, state.exhausted = 0, False
            if state.budget < cost and not state.exhausted:
                state.budget += self._top_up(key, now, max(self._lease_size, cost), state)
            if state.budget >= cost:
                state.budget -= cost
                self.granted += cost
                return Decision(True, float(state.budget), limit=self._store.limit)
            reset_at = (index + 1) * self._store.window
            return Decision(False, float(state.budget), retry_after=max(0.0, reset_at - now),
                            limit=self._store.limit)

    def _top_up(self, key: str, now: float, want: int, state: _Local) -> int:
        try:
            granted = self._store.lease(key, now, want)
        except StoreUnavailable:
            # Degradation is where the guarantee is renegotiated, so it is the one branch that
            # gets a policy rather than a default.
            if self._policy is PartitionPolicy.FAIL_CLOSED:
                return 0
            allowance = max(0, self._share - state.degraded)
            taken = min(want, allowance)
            state.degraded += taken
            return taken
        if granted == 0:
            # Remember it. Otherwise every request for the rest of the window is a round trip to
            # be told "no" — a thundering herd on the very store the leases exist to protect.
            state.exhausted = True
        return granted


def main() -> None:
    limit, window, nodes = 100, 60.0, 4

    # --- 1. the failure: N processes each enforce the whole limit ---------------
    naive_clock = FakeClock()
    independent = [
        RateLimiter(lambda: FixedWindowStrategy(limit, window), naive_clock) for _ in range(nodes)
    ]
    naive_grants = sum(
        1
        for attempt in range(nodes * limit)
        if independent[attempt % nodes].try_acquire("acme").allowed
    )
    assert naive_grants == nodes * limit, naive_grants
    print(f"{nodes} independent nodes, limit {limit}/window: {naive_grants} requests served — "
          f"every replica enforces the whole limit on its own")

    # --- 2. leasing: exact global bound, and the round trips it costs ------------
    clock = FakeClock()
    store = LeaseStore(limit, window)
    fleet = [
        DistributedRateLimiter(f"node-{i}", store, clock, node_count=nodes, lease_size=10)
        for i in range(nodes)
    ]
    requests = 200
    served = sum(1 for i in range(requests) if fleet[i % nodes].try_acquire("acme").allowed)
    assert served == limit, served
    assert store.issued("acme", clock.now) == limit, store.issued("acme", clock.now)
    # 10 leases of 10 units, plus one "the window is empty" discovery per node, remembered so it
    # is not re-asked for every subsequent request.
    assert store.round_trips == 10 + nodes, store.round_trips
    print(f"{nodes} leasing nodes: {served} of {requests} requests served — exactly the global "
          f"limit, in {store.round_trips} store round trips "
          f"({requests / store.round_trips:.1f} requests per round trip)")

    denied = fleet[0].try_acquire("acme")
    assert not denied.allowed and math.isclose(denied.retry_after, window), denied
    print(f"  a denied request still gets a real retry_after: {denied.retry_after:.0f}s to the "
          f"window boundary")

    # --- 3. the price: stranded leases, and the bound on them --------------------
    strand_clock = FakeClock()
    strand_store = LeaseStore(limit, window)
    strand = [
        DistributedRateLimiter(f"n{i}", strand_store, strand_clock, node_count=nodes, lease_size=10)
        for i in range(nodes)
    ]
    for node in strand[1:]:
        assert node.try_acquire("acme").allowed  # one request each: 10 leased, 1 used, 9 stranded
    hot = sum(1 for _ in range(200) if strand[0].try_acquire("acme").allowed)
    total = hot + (nodes - 1)
    stranded = limit - total
    assert stranded == (nodes - 1) * 9, stranded
    assert total >= limit - nodes * 9, "the floor the contract now promises"
    assert total == 73, total
    print(f"\nskewed traffic: {nodes - 1} quiet nodes each stranded 9 leased units, so the fleet "
          f"served {total}/{limit} — under-admission of {stranded}, inside the "
          f"{nodes * 9}-unit worst case for lease_size=10")

    # --- 4. partition, fail-closed: the exact bound survives, availability does not
    closed_clock = FakeClock()
    closed_store = LeaseStore(limit, window)
    closed = [
        DistributedRateLimiter(f"c{i}", closed_store, closed_clock, node_count=nodes,
                               lease_size=10, policy=PartitionPolicy.FAIL_CLOSED)
        for i in range(nodes)
    ]
    for node in closed:
        assert node.try_acquire("acme").allowed
    assert closed_store.issued("acme", 0.0) == nodes * 10
    closed_store.available = False
    after = sum(1 for _ in range(50) for node in closed if node.try_acquire("acme").allowed)
    total_closed = nodes + after
    assert after == nodes * 9, after
    assert total_closed == nodes * 10, total_closed
    assert total_closed <= limit, "the exact bound is never violated"
    assert not any(node.try_acquire("acme").allowed for node in closed), "then everything denies"
    print(f"\npartition, FAIL_CLOSED: every node drained its outstanding lease ({total_closed} "
          f"served in total, still <= {limit}) and then denied everything. "
          f"{closed_store.failed_round_trips} failed round trips, none of which raised.")

    # --- 5. partition, fail-open: bounded over-admission, deliberately chosen ----
    open_clock = FakeClock()
    open_store = LeaseStore(limit, window)
    opened = [
        DistributedRateLimiter(f"o{i}", open_store, open_clock, node_count=nodes,
                               lease_size=10, policy=PartitionPolicy.FAIL_OPEN_SHARE)
        for i in range(nodes)
    ]
    for node in opened:
        assert node.try_acquire("acme").allowed
    issued_before = open_store.issued("acme", 0.0)
    open_store.available = False
    after_open = sum(1 for _ in range(100) for node in opened if node.try_acquire("acme").allowed)
    total_open = nodes + after_open
    share = limit // nodes
    assert total_open == nodes * (10 + share), total_open
    assert total_open <= issued_before + nodes * share, "the bound the contract now states"
    assert total_open <= 2 * limit and total_open < naive_grants
    print(f"partition, FAIL_OPEN_SHARE: {total_open} served against a limit of {limit} — over by "
          f"{total_open - limit}, bounded by issued({issued_before}) + {nodes}x share({share}). "
          f"Independent nodes would have served {naive_grants}.")

    # --- 6. the window rolls and the fleet gets its budget back -----------------
    open_store.available = True
    open_clock.advance(window)
    assert opened[0].try_acquire("acme").allowed, "a new window is a fresh global budget"
    assert open_store.issued("acme", open_clock.now) == 10, "leased fresh, not carried over"
    print(f"\nwindow rolled: fresh budget, {open_store.issued('acme', open_clock.now)} units "
          f"leased into the new window")

    # --- 7. concurrency: the global bound holds with every node under load ------
    race_clock = FakeClock()
    race_store = LeaseStore(limit, window)
    racers = [
        DistributedRateLimiter(f"r{i}", race_store, race_clock, node_count=nodes, lease_size=10)
        for i in range(nodes)
    ]
    grants: list[int] = []
    collect = threading.Lock()

    def hammer(node: DistributedRateLimiter) -> None:
        won = sum(1 for _ in range(40) if node.try_acquire("acme").allowed)
        with collect:
            grants.append(won)

    threads = [threading.Thread(target=hammer, args=(node,)) for node in racers for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(grants) == limit, (sum(grants), grants)
    assert race_store.issued("acme", 0.0) == limit
    print(f"{len(threads)} threads across {nodes} nodes, {len(threads) * 40} attempts: exactly "
          f"{sum(grants)} grants fleet-wide")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
