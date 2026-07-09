"""
=============================================================================
CAPSTONE — The API & Delivery Layer (the client-facing contract, proven)
=============================================================================

Probed at: Stripe, Uber, Slack, Cloudflare, Discord, Twitter/X — the "design
the API and how it delivers data" round, where the follow-ups are the exam.

This capstone ties Phase 3 (Days 10-13) together by building the OUTWARD-FACING
edge of a service — how clients page through data, retry writes safely, get
throttled fairly, receive real-time updates, and how one write fans out to many
readers. Each claim is backed by a runnable model that makes the FAILURE MODE
and its FIX show up in the numbers:

  - PAGINATION (Day 10): OFFSET pagination DUPLICATES a row when a row is
    inserted between page fetches; KEYSET (cursor) pagination on a stable sort
    key does not. Both asserted head-to-head under a concurrent insert.
  - IDEMPOTENCY (Day 10): the same POST /charge retried with the same key
    REPLAYS the original result and does NOT double-charge; a different key
    charges again. Asserted against the running BALANCE.
  - RATE LIMITING (Day 13): a TOKEN BUCKET and a SLIDING-WINDOW LOG (both with
    an injected clock) produce exact allow/deny sequences; the FIXED-WINDOW
    counter lets 2x the limit through across the window edge — asserted, and the
    sliding window is shown to block that same burst.
  - REAL-TIME DELIVERY (Day 12): short poll vs long poll vs server push (SSE/
    WebSocket) compared on requests needed to deliver K events; push wins and
    short polling's waste is quantified.
  - FAN-OUT (Day 11/12): fan-out-on-write vs fan-out-on-read; a 10M-follower
    celebrity post is a 10M-write storm under pure push. The HYBRID bounds write
    amplification to the celebrity threshold while keeping reads cheap.

Everything is an IN-PROCESS MODEL: no HTTP, no Redis, no sockets. The clock is
injected, there is no randomness, and the file exits 0.

-----------------------------------------------------------------------------
THE EDGE THIS CAPSTONE HARDENS  (one request's journey)
-----------------------------------------------------------------------------
  client GET  /feed?cursor=..   -> KEYSET page (stable under inserts)   Day 10
  client POST /charge (Idem-Key)-> executed once, retried => replay     Day 10
  every request                 -> TOKEN BUCKET / SLIDING WINDOW gate   Day 13
  server has news for you       -> PUSH beats POLL on request count     Day 12
  one author posts              -> HYBRID fan-out bounds write storm    Day 11/12
=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Optional


# --- Day 10: OFFSET vs KEYSET pagination -------------------------------------

def offset_page(rows: list[dict], limit: int, offset: int) -> list[dict]:
    """OFFSET pagination: skip `offset` rows, take `limit`. In a real DB the
    engine WALKS and discards the first `offset` rows (O(offset)); worse, if the
    row set shifts between page fetches the window moves under you."""
    return rows[offset:offset + limit]


def keyset_page(rows: list[dict], limit: int,
                after_id: Optional[int], key: str = "id") -> list[dict]:
    """KEYSET (cursor) pagination: return up to `limit` rows whose sort key is
    strictly greater than `after_id`. Cost is an index SEEK + range scan,
    independent of depth, and STABLE under inserts before the cursor. `rows`
    must be sorted ascending by `key`."""
    window = [r for r in rows if after_id is None or r[key] > after_id]
    return window[:limit]


# --- Day 10: idempotent charge handler (dedup by Idempotency-Key) ------------

@dataclass
class ChargeGateway:
    """A payment endpoint. `balance` is the total money actually moved. A charge
    with a NEW Idempotency-Key executes and moves money; a retry with a SEEN key
    REPLAYS the stored receipt and moves NOTHING (safe at-least-once retries)."""

    balance: int = 0
    executions: int = 0
    _receipts: dict[str, dict] = field(default_factory=dict)

    def charge(self, idem_key: str, amount: int) -> dict:
        prior = self._receipts.get(idem_key)
        if prior is not None:
            return prior                       # REPLAY — no second charge
        self.executions += 1
        self.balance += amount                 # the side effect (money moves)
        receipt = {"receipt_id": f"rcpt_{self.executions}", "amount": amount}
        self._receipts[idem_key] = receipt
        return receipt


# --- Day 13: rate limiters (clock injected; no wall-clock) -------------------

class TokenBucket:
    """`capacity` tokens, refilled `rate`/sec; each allow() spends one. Permits
    bursts up to capacity, then settles to the steady rate. O(1) state."""

    def __init__(self, rate: float, capacity: float, now: float = 0.0):
        self.rate, self.capacity = rate, capacity
        self.tokens = float(capacity)
        self._last = now

    def allow(self, now: float) -> bool:
        self.tokens = min(self.capacity, self.tokens + (now - self._last) * self.rate)
        self._last = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


class SlidingWindowLog:
    """Exact rolling window: allow iff fewer than `limit` requests occurred in
    the trailing `window` seconds. O(requests in window) memory, no boundary
    burst (unlike the fixed window)."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._events: Deque[float] = deque()

    def allow(self, now: float) -> bool:
        boundary = now - self.window
        while self._events and self._events[0] <= boundary:
            self._events.popleft()
        if len(self._events) < self.limit:
            self._events.append(now)
            return True
        return False


class FixedWindowCounter:
    """One counter per fixed clock window, reset at the boundary. O(1) but has
    the 2x BOUNDARY BURST: `limit` just before the edge + `limit` just after =
    2*limit in a sub-second span straddling the boundary."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self._idx = -1
        self._count = 0

    def allow(self, now: float) -> bool:
        idx = int(now // self.window)
        if idx != self._idx:
            self._idx, self._count = idx, 0
        if self._count < self.limit:
            self._count += 1
            return True
        return False


# --- Day 12: real-time delivery cost model -----------------------------------

@dataclass
class DeliveryCost:
    """How a transport performs delivering K events over a window."""
    transport: str
    client_requests: int      # requests/reconnects the client must issue
    empty_responses: int      # responses that carried NO new data (pure waste)
    connections: int          # long-lived connections held open


def delivery_cost(transport: str, k_events: int, window_s: int,
                  poll_interval_s: int) -> DeliveryCost:
    """Model the cost of delivering `k_events` spread over `window_s` seconds.

    - short_poll: one request every `poll_interval_s`; only the polls that land
      after an event carry data, the rest are empty (the waste).
    - long_poll:  the server holds each request open until an event arrives, so
      it's one request+reconnect PER event — no empties, but churny.
    - push (SSE/WebSocket): ONE connection, events streamed down as messages;
      zero polling requests, zero empties.
    """
    if transport == "short_poll":
        polls = window_s // poll_interval_s
        return DeliveryCost("short_poll", polls, max(0, polls - k_events), 0)
    if transport == "long_poll":
        return DeliveryCost("long_poll", k_events, 0, 0)
    if transport == "push":
        return DeliveryCost("push", 0, 0, 1)
    raise ValueError(f"unknown transport {transport!r}")


# --- Day 11/12: fan-out timelines (write amplification) ----------------------

@dataclass
class FanoutResult:
    timeline_writes: int      # per-post writes into follower timelines
    read_cost: int            # work a reader does to build their timeline


class TimelineService:
    """Models the three fan-out strategies and COUNTS the work each does, so the
    celebrity write-storm and the hybrid's bound show up in the numbers.

    - on_write (push): a post fans out to every follower's timeline (F writes);
      reads are O(1) (slice a precomputed list).
    - on_read (pull): a post is 0 fan-out writes; a reader merges the posts of
      everyone they follow at read time (expensive reads).
    - hybrid: normal authors push; authors with >= threshold followers do NOT
      fan out (pulled at read). Write amplification is bounded by the threshold;
      a reader merges their push list + a live pull of the few celebs they follow.
    """

    def __init__(self, celeb_threshold: int):
        self.celeb_threshold = celeb_threshold

    def on_write(self, followers: int) -> FanoutResult:
        return FanoutResult(timeline_writes=followers, read_cost=1)

    def on_read(self, followees: int) -> FanoutResult:
        # 0 writes on post; a reader merges all `followees` authors' lists.
        return FanoutResult(timeline_writes=0, read_cost=followees)

    def hybrid_post(self, followers: int) -> FanoutResult:
        if followers >= self.celeb_threshold:
            return FanoutResult(timeline_writes=0, read_cost=1)   # celeb: pull
        return FanoutResult(timeline_writes=followers, read_cost=1)  # normal: push

    def hybrid_read_cost(self, celebs_followed: int) -> int:
        """A reader's work: 1 slice of the precomputed push list + a live pull of
        each celebrity they follow (a small, bounded number)."""
        return 1 + celebs_followed


# --- Demos -------------------------------------------------------------------

def demo_offset_duplicates_keyset_stable() -> None:
    print("Demo 1: pagination — OFFSET duplicates under insert, KEYSET is stable")
    rows = [{"id": i, "name": f"item-{i}"} for i in range(1, 21)]   # ids 1..20

    # --- OFFSET: fetch page 1, a row is inserted, fetch page 2 -> DUPLICATE ---
    p1 = offset_page(rows, limit=10, offset=0)                     # ids 1..10
    assert [r["id"] for r in p1] == list(range(1, 11))
    # Concurrent insert of id=0 sorts to the FRONT, shifting every row down one.
    rows_after = sorted(rows + [{"id": 0, "name": "just-inserted"}],
                        key=lambda r: r["id"])
    p2 = offset_page(rows_after, limit=10, offset=10)              # ids 10..19
    dupes = set(r["id"] for r in p1) & set(r["id"] for r in p2)
    assert dupes == {10}, dupes            # id 10 shown on BOTH pages — the bug
    print(f"  OFFSET: id {dupes} appeared on page 1 AND page 2 (duplicated)")

    # --- KEYSET: same insert, cursor keyed on id -> no duplicate, no skip ---
    k1 = keyset_page(rows, limit=10, after_id=None)               # ids 1..10
    assert [r["id"] for r in k1] == list(range(1, 11))
    cursor = k1[-1]["id"]                                          # remember id=10
    k2 = keyset_page(rows_after, limit=10, after_id=cursor)       # ids 11..20
    seen = [r["id"] for r in k1] + [r["id"] for r in k2]
    assert [r["id"] for r in k2] == list(range(11, 21))
    assert len(seen) == len(set(seen))     # NO duplicate
    assert set(seen) == set(range(1, 21))  # NO skip (id=0 is simply before us)
    print(f"  KEYSET: WHERE id > {cursor} -> page 2 = {seen[10:12]}.. no dup/skip")
    print("[ok] OFFSET shifted the window (dup id 10); KEYSET stayed stable")


def demo_idempotency_key_prevents_double_charge() -> None:
    print("Demo 2: idempotency — same key replays, different key charges again")
    gw = ChargeGateway()
    r1 = gw.charge("idem-A", 500)          # first charge: money moves
    assert gw.balance == 500 and gw.executions == 1
    r2 = gw.charge("idem-A", 500)          # network retry, SAME key: replay
    assert r2 == r1                        # original receipt returned
    assert gw.balance == 500               # NOT double-charged
    assert gw.executions == 1              # work ran exactly once
    r3 = gw.charge("idem-B", 500)          # a DIFFERENT logical op: charges
    assert r3 != r1
    assert gw.balance == 1000 and gw.executions == 2
    print(f"  balance after [charge A, retry A, charge B] = {gw.balance} "
          f"(executions={gw.executions})")
    print("[ok] retry with same key did not double-charge; new key charged again")


def demo_rate_limiters_exact_sequences() -> None:
    print("Demo 3: rate limiting — token bucket & sliding window exact sequences")
    # Token bucket: capacity 5, refill 1/s, start full.
    tb = TokenBucket(rate=1.0, capacity=5.0, now=0.0)
    burst = [tb.allow(now=0.0) for _ in range(6)]
    assert burst == [True, True, True, True, True, False], burst   # 5 then deny
    assert [tb.allow(now=2.0), tb.allow(now=2.0), tb.allow(now=2.0)] \
        == [True, True, False]             # ~2 tokens refilled after 2s
    print(f"  token bucket: 5-burst then deny, +2 after 2s -> {burst}")

    # Sliding window log: 3 per 10s, exact rolling window.
    swl = SlidingWindowLog(limit=3, window=10.0)
    assert [swl.allow(now=t) for t in (0.0, 1.0, 2.0)] == [True, True, True]
    assert swl.allow(now=3.0) is False     # 4th within the window denied
    assert swl.allow(now=11.0) is True     # t=0 aged out -> a slot frees
    print("  sliding window: 3 allowed / 4th denied / frees as events age out")
    print("[ok] both limiters produced exact deterministic allow/deny sequences")


def demo_fixed_window_boundary_burst_vs_sliding() -> None:
    print("Demo 4: fixed-window 2x boundary burst vs sliding window blocking it")
    # Identical arrival times hit BOTH limiters: 3 just before the 60s edge, 3
    # just after. limit=3 per 60s.
    arrivals = [57.0, 58.0, 59.0, 60.0, 61.0, 62.0]

    fixed = FixedWindowCounter(limit=3, window=60.0)
    fixed_allowed = sum(fixed.allow(now=t) for t in arrivals)
    assert fixed_allowed == 6              # 3 in window 0 + 3 in window 1 = 2x!

    sliding = SlidingWindowLog(limit=3, window=60.0)
    sliding_allowed = sum(sliding.allow(now=t) for t in arrivals)
    assert sliding_allowed == 3            # the trailing window still counts 57-59
    assert fixed_allowed == 2 * sliding_allowed
    print(f"  6 requests straddling the edge: fixed allowed {fixed_allowed} "
          f"(2x the limit of 3), sliding allowed {sliding_allowed}")
    print("[ok] fixed window leaks 2x at the boundary; sliding window holds at 3")


def demo_push_beats_polling() -> None:
    print("Demo 5: delivery — push beats short/long polling on request count")
    # 5 events trickle over a 60s window; the client short-polls every 5s.
    k, window, interval = 5, 60, 5
    short = delivery_cost("short_poll", k, window, interval)
    long_ = delivery_cost("long_poll", k, window, interval)
    push = delivery_cost("push", k, window, interval)

    assert short.client_requests == 12     # 60 / 5
    assert short.empty_responses == 7      # 12 polls, only 5 carried data
    assert long_.client_requests == 5      # one reconnect per event
    assert push.client_requests == 0 and push.connections == 1
    # Push issues the fewest requests; long poll beats short poll.
    assert push.client_requests < long_.client_requests < short.client_requests
    waste = short.empty_responses / short.client_requests
    print(f"  deliver {k} events/{window}s: short_poll={short.client_requests} reqs "
          f"({short.empty_responses} empty, {waste:.0%} wasted), "
          f"long_poll={long_.client_requests}, push={push.client_requests} "
          f"(+{push.connections} conn)")
    print("[ok] push delivers K events with 0 polling requests; short poll wastes 58%")


def demo_hybrid_fanout_bounds_write_storm() -> None:
    print("Demo 6: fan-out — hybrid bounds the celebrity write storm")
    threshold = 10_000
    svc = TimelineService(celeb_threshold=threshold)
    celeb_followers = 10_000_000          # a 10M-follower account

    # Pure fan-out-on-write: ONE celebrity post = 10M timeline writes (the storm).
    pure_push = svc.on_write(celeb_followers)
    assert pure_push.timeline_writes == 10_000_000
    assert pure_push.read_cost == 1        # but reads are O(1)

    # Fan-out-on-read: 0 write storm, but a reader following 5,000 people pays it.
    pull = svc.on_read(followees=5_000)
    assert pull.timeline_writes == 0
    assert pull.read_cost == 5_000         # expensive reads

    # Hybrid: the celebrity does NOT fan out -> write amplification bounded.
    hybrid = svc.hybrid_post(celeb_followers)
    assert hybrid.timeline_writes == 0     # celeb pulled, not pushed
    # A normal author (200 followers, under threshold) still pushes cheaply.
    normal = svc.hybrid_post(followers=200)
    assert normal.timeline_writes == 200
    assert normal.timeline_writes < threshold   # bounded by the threshold
    # The read path stays cheap: 1 slice + a live pull of the few celebs followed.
    read_cost = svc.hybrid_read_cost(celebs_followed=3)
    assert read_cost == 4                  # not 5,000
    print(f"  pure push celeb post = {pure_push.timeline_writes:,} writes (storm); "
          f"hybrid celeb = {hybrid.timeline_writes}; normal author = "
          f"{normal.timeline_writes}; hybrid read cost = {read_cost}")
    print("[ok] hybrid: celeb write storm -> 0, normal push bounded, reads O(1+celebs)")


def main() -> None:
    print("=== CAPSTONE: the API & delivery layer (Phase 3) ===\n")
    demo_offset_duplicates_keyset_stable()
    print()
    demo_idempotency_key_prevents_double_charge()
    print()
    demo_rate_limiters_exact_sequences()
    print()
    demo_fixed_window_boundary_burst_vs_sliding()
    print()
    demo_push_beats_polling()
    print()
    demo_hybrid_fanout_bounds_write_storm()
    print("\nAll capstone demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - OFFSET pagination is O(offset) AND unstable: a row inserted between page
#   fetches shifts the window so a row is duplicated (or, on delete, skipped).
#   KEYSET (WHERE id > cursor) is an index seek independent of depth and immune
#   to inserts before the cursor — the demo shows OFFSET dup id 10, KEYSET clean.
# - Idempotency keys turn at-least-once retries into exactly-once EFFECT: store
#   key -> receipt, REPLAY on a repeat, charge again only for a new key. The demo
#   proves the running BALANCE moves once per logical charge, not per retry.
# - Rate limiting: the token bucket allows bursts to capacity then the steady
#   rate; the sliding-window LOG is an exact rolling limit. The FIXED window is
#   cheap but leaks 2x at the boundary (6 in a ~1s span) — the sliding window
#   holds the same arrivals to the limit of 3.
# - Real-time delivery: server PUSH (SSE/WebSocket) delivers K events over ONE
#   connection with zero polling requests; short polling issues a fixed request
#   rate regardless of traffic and wastes most of them (58% empty here). Long
#   poll is between — one reconnect per event.
# - Fan-out is a write-vs-read amplification trade: pure push makes a 10M-follower
#   celebrity post a 10M-write storm; pure pull makes reads O(followees). The
#   HYBRID (push normals, pull celebs) bounds write amplification to the celeb
#   threshold while keeping reads O(1 + celebs followed).
# - The edge is where a design meets its clients: stable paging, safe retries,
#   fair throttling, efficient delivery, and bounded fan-out are the difference
#   between an API that scales and one that corrupts data or melts under load.
# =============================================================================
