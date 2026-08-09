"""Extension 3 (Staff) — Extending a hold when the payment provider is slow.

The ask is mundane: the gateway is taking ninety seconds tonight, fans are watching their seats
evaporate on the payment page, and the war room wants a "keep my seats" button.

**The tension.** The client contract does not merely fail to mention this — it forbids it:

    Guarantees the returned `Hold` carries its own `expires_at`. That instant is authoritative
    and is not extended by anything the caller does afterwards.

That sentence is load-bearing. It is what lets a caller cache a `Hold`, what lets the venue promise
that an abandoned seat comes back within a bounded time with no operator involvement, and what
makes the sweep safe to run from any thread. Two honest resolutions exist:

*   **Keep the contract.** Authorise rather than capture, let the hold die, and reconcile the
    late-arriving success as a refund. The seat map stays pristine and the fan gets an apology
    email. This is the right answer when seats are scarce, and it is what the base README already
    recommends.
*   **Renegotiate it.** Admit that a system which cannot extend a hold will, under a slow gateway,
    systematically cancel the shoppers who were furthest along — the worst possible people to
    cancel.

I renegotiated, but narrowly, and the narrowness is the design. The new wording:

    A `Hold` value is an immutable snapshot and is never mutated in place. `expires_at` moves only
    through an explicit `extend()` call, at most once per hold, by at most `grant_seconds`, and
    never while the demand ratio exceeds `max_demand_ratio`. `extend()` returns the new snapshot;
    any `Hold` value you were already holding is stale, and the exchange is the authority.

What survives is the guarantee the *venue* depends on: a held seat is still reclaimed automatically
within a bounded time — the bound simply moves from `ttl` to `ttl + grant_seconds`. What dies is the
guarantee the *caller* had: that a particular float was final. That is the cheaper of the two, and
it is the one whose breakage a caller can detect (it re-reads the returned `Hold`) rather than
discover as a silently leaked seat.

The cost is stated rather than hidden: extension is refused exactly when the queue is deepest, which
is exactly when a fan most wants it. Under a real on-sale spike this button does nothing. It is a
slow-gateway mitigation, not a fan feature, and it should be labelled as such in the UI.

Two implementation notes worth arguing about:

*   `ExtendableHoldRegistry` subclasses `HoldRegistry` and reaches into its private state. It has to.
    Written from outside as `discard()` then `add()`, extension becomes a check-then-act across two
    public calls, with a window in which a concurrent `confirm` sees no hold and raises
    `HoldExpiredError` for a hold that is very much alive. The atomic operation belongs inside the
    lock that owns the invariant.
*   Nothing needed to change in `pop_expired`. Extending pushes a second heap entry and leaves the
    old one as a ghost; the pop path already re-validates against the dict and skips holds whose
    `expires_at` has moved. Lazy deletion paid for itself here.

Client contract delta: `extend(hold_id) -> Hold` is new; `Hold.expires_at` is downgraded from
"authoritative forever" to "authoritative for this snapshot"; the venue-side reclaim bound becomes
`ttl + grant_seconds`. Every other operation is unchanged.

    python3 problems/concert-ticket-booking/extension_3_hold_extension.py
"""
from __future__ import annotations

import heapq
import threading
from dataclasses import replace

from solution import (
    FifoAdmission,
    FixedHoldTtl,
    Hold,
    HoldExpiredError,
    HoldRegistry,
    SeatStatus,
    TicketExchange,
    TicketingError,
    build_venue,
)


class ExtensionDeniedError(TicketingError):
    """The hold is alive but policy says no. Distinct from `HoldExpiredError` because the caller's
    next move differs: re-pick seats versus stop asking and finish paying."""


class ExtendableHoldRegistry(HoldRegistry):
    """Adds one atomic operation: move a live hold's expiry, or report that it is already gone.

    The stale heap entry is left behind on purpose — `pop_expired` re-validates every popped id
    against the dict, so a ghost costs one heap pop and nothing else.
    """

    def extend(self, hold_id: str, grant_seconds: float, now: float) -> Hold | None:
        with self._lock:
            hold = self._holds.get(hold_id)
            if hold is None or hold.expires_at <= now:
                return None  # swept, confirmed, or dead-but-not-yet-swept: do not resurrect
            extended = replace(hold, expires_at=hold.expires_at + grant_seconds)
            self._holds[hold_id] = extended
            heapq.heappush(self._expiry, (extended.expires_at, hold_id))
            return extended

    def ghost_entries(self) -> int:
        """Diagnostic: heap entries beyond one per live hold. Grows by one per extension."""
        return len(self._expiry) - len(self._holds)


class ExtendableExchange(TicketExchange):
    """`TicketExchange` plus a bounded, at-most-once, demand-gated hold extension.

    Lock order: `_grant_lock` is taken alone, and the registry lock beneath it; no section stripe is
    ever held across either, so extension cannot participate in a cycle with `hold` or `confirm`.
    """

    def __init__(
        self,
        *args,
        grant_seconds: float = 120.0,
        max_demand_ratio: float = 2.0,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._holds = ExtendableHoldRegistry()  # no holds exist yet; safe to swap
        self._grant_seconds = grant_seconds
        self._max_demand_ratio = max_demand_ratio
        self._extended: set[str] = set()
        self._grant_lock = threading.Lock()

    @property
    def grant_seconds(self) -> float:
        return self._grant_seconds

    def extend(self, hold_id: str) -> Hold:
        """Move this hold's expiry once. Returns the new snapshot; the old one is stale."""
        self.sweep()
        now = self._clock()
        with self._grant_lock:
            if hold_id in self._extended:
                raise ExtensionDeniedError(f"{hold_id} has already used its one extension")
            ratio = self.demand_ratio()
            if ratio > self._max_demand_ratio:
                raise ExtensionDeniedError(
                    f"demand ratio {ratio:.1f} exceeds {self._max_demand_ratio:.1f}; "
                    f"seats are too scarce to lend out"
                )
            extended = self._holds.extend(hold_id, self._grant_seconds, now)
            if extended is None:
                raise HoldExpiredError(f"{hold_id} expired or was already used")
            self._extended.add(hold_id)
        return extended


class RecordingExchange(ExtendableExchange):
    """Test double: records every hold the sweep reclaims, from whichever path swept it."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.deaths: list[Hold] = []
        self._deaths_lock = threading.Lock()

    def sweep(self) -> list[Hold]:
        dead = super().sweep()
        if dead:
            with self._deaths_lock:
                self.deaths.extend(dead)
        return dead


def main() -> None:
    now = [1_000.0]
    clock = lambda: now[0]  # noqa: E731 - injected clock, deterministic demo

    exchange = ExtendableExchange(
        build_venue(),
        clock=clock,
        room_capacity=4,
        session_ttl=10_000.0,
        admission=FifoAdmission(),
        hold_policy=FixedHoldTtl(600.0),
        grant_seconds=120.0,
        max_demand_ratio=2.0,
    )
    for fan in ("ana", "bo", "cy"):
        exchange.join_queue(fan)
    exchange.admit_next()

    original = exchange.hold("ana", ["FLOOR-A1", "FLOOR-A2"])
    assert original.expires_at == 1_600.0, original.expires_at

    # The gateway stalls at t=1550, fifty seconds from the cliff.
    now[0] = 1_550.0
    extended = exchange.extend(original.hold_id)
    assert extended.expires_at == 1_720.0, extended.expires_at
    assert extended.expires_at - original.expires_at <= exchange.grant_seconds, "grant is bounded"
    assert original.expires_at == 1_600.0, "the caller's snapshot is immutable, not mutated"
    assert extended.seat_ids == original.seat_ids and extended.hold_id == original.hold_id
    print(f"{original.hold_id}: expiry {original.expires_at:.0f} -> {extended.expires_at:.0f} "
          f"(+{exchange.grant_seconds:.0f}s, once)")

    # The ghost heap entry: lazy deletion absorbs it with no change to pop_expired.
    assert exchange._holds.ghost_entries() == 1, exchange._holds.ghost_entries()
    now[0] = 1_601.0
    assert exchange.sweep() == [], "the old expiry is a ghost and reclaims nothing"
    assert exchange._seats["FLOOR-A1"].status is SeatStatus.HELD
    assert exchange._holds.ghost_entries() == 0, "and the ghost is gone after one pop"
    print("swept past the old expiry: 1 ghost popped, 0 seats reclaimed")

    # At most once. The second ask is denied while the hold is still perfectly alive.
    try:
        exchange.extend(original.hold_id)
    except ExtensionDeniedError as exc:
        print(f"second ask: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the grant must be at-most-once, or the hold is unbounded")

    order = exchange.confirm(original.hold_id)
    assert exchange._seats["FLOOR-A1"].status is SeatStatus.SOLD
    print(f"ana paid inside the grant: {order.order_id} {list(order.seat_ids)}")

    # The reclaim bound the venue actually cares about still holds: ttl + grant, then gone.
    live = exchange.hold("bo", ["FLOOR-B1"])
    exchange.extend(live.hold_id)
    now[0] = live.expires_at + exchange.grant_seconds + 1.0
    dead = exchange.sweep()
    assert [h.hold_id for h in dead] == [live.hold_id]
    assert exchange._seats["FLOOR-B1"].status is SeatStatus.FREE
    print(f"bound intact: an extended hold still dies by ttl+grant ({dead[0].hold_id} reclaimed)")

    # Demand gate: when the queue outnumbers the seats, nobody borrows time.
    scarce = ExtendableExchange(
        build_venue()[:2], clock=clock, room_capacity=1, session_ttl=10_000.0,
        hold_policy=FixedHoldTtl(600.0), grant_seconds=120.0, max_demand_ratio=2.0,
    )
    scarce.join_queue("first")
    scarce.admit_next()
    squeezed = scarce.hold("first", ["FLOOR-A1"])
    for i in range(9):
        scarce.join_queue(f"waiting{i}")
    assert scarce.demand_ratio() == 9.0, scarce.demand_ratio()
    try:
        scarce.extend(squeezed.hold_id)
    except ExtensionDeniedError as exc:
        print(f"under a spike the button does nothing, by design: {exc}")
    else:  # pragma: no cover
        raise AssertionError("extension must be refused when seats are scarce")

    # Race 1 — eight threads ask to extend one live hold. At most once means exactly once.
    arena = RecordingExchange(
        build_venue(), clock=clock, room_capacity=1, session_ttl=10_000.0,
        hold_policy=FixedHoldTtl(600.0), grant_seconds=120.0,
    )
    arena.join_queue("ana")
    arena.admit_next()
    contested = arena.hold("ana", ["STAND-C1"])
    barrier = threading.Barrier(8)
    grants: list[Hold] = []
    grants_lock = threading.Lock()

    def ask() -> None:
        barrier.wait()
        try:
            got = arena.extend(contested.hold_id)
        except (ExtensionDeniedError, HoldExpiredError):
            return
        with grants_lock:
            grants.append(got)

    threads = [threading.Thread(target=ask) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(grants) == 1, f"{len(grants)} grants for one hold"
    assert grants[0].expires_at == contested.expires_at + 120.0
    print(f"8 threads asked to extend {contested.hold_id}: 1 grant, 7 denials")

    # Race 2 — extend and sweep collide on a hold that is already past its expiry. The registry's
    # one lock decides: the sweep reclaims and no extension resurrects a dead hold.
    now[0] = contested.expires_at + 121.0
    barrier = threading.Barrier(8)
    late_grants: list[Hold] = []

    def sweep_or_extend(index: int) -> None:
        barrier.wait()
        if index % 2 == 0:
            arena.sweep()
        else:
            try:
                got = arena.extend(contested.hold_id)
            except (ExtensionDeniedError, HoldExpiredError):
                return
            with grants_lock:
                late_grants.append(got)

    threads = [threading.Thread(target=sweep_or_extend, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert late_grants == [], "a dead hold cannot be extended back to life"
    assert [h.hold_id for h in arena.deaths] == [contested.hold_id], arena.deaths
    assert arena._seats["STAND-C1"].status is SeatStatus.FREE
    try:
        arena.confirm(contested.hold_id)
    except HoldExpiredError as exc:
        print(f"extend/sweep race: seat reclaimed exactly once, payment refused ({exc})")
    else:  # pragma: no cover
        raise AssertionError("a reclaimed hold must not confirm")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
