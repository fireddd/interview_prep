"""
=============================================================================
Day 13 — Rate Limiting (token bucket, leaky bucket, windows, distributed)
=============================================================================

Probed at: Stripe, Amazon, Cloudflare, Uber, Google, GitHub.

Rate limiting protects a service from overload and abuse and enforces fairness
and quotas. The interviewer wants you to compare the classic algorithms, know
their burst/smoothness/memory tradeoffs, and understand why DISTRIBUTED rate
limiting is hard (a shared counter across N nodes trades accuracy for cost).
Below is the theory plus RUNNABLE limiters — token bucket AND sliding-window —
driven by a request stream with time INJECTED (no real sleep) so allow/deny
decisions are fully deterministic.

-----------------------------------------------------------------------------
THE ALGORITHMS
-----------------------------------------------------------------------------
TOKEN BUCKET: a bucket holds up to `capacity` tokens and refills at `rate`
   tokens/sec. Each request costs a token; if the bucket has one, ALLOW and
   spend it, else DENY. Allows BURSTS up to `capacity` (you can spend saved-up
   tokens), then settles to the steady rate. This is the industry default
   (Stripe, AWS) — cheap (O(1) state: tokens + last_refill) and burst-friendly.

LEAKY BUCKET: requests enter a FIFO queue that drains ("leaks") at a fixed rate.
   Output is perfectly SMOOTH (constant outflow); bursts are buffered up to the
   queue size then dropped. Use when the downstream needs a steady, shaped rate
   (traffic shaping) rather than bursty allowance. (Token bucket allows bursts;
   leaky bucket removes them.)

FIXED WINDOW: count requests per fixed clock window (e.g. per calendar minute);
   reset at the boundary. Trivial (one counter) but has the BOUNDARY BURST
   flaw: a client can send `limit` at 0:59 and `limit` again at 1:00 => 2x the
   limit in a ~1s span straddling the boundary.

SLIDING WINDOW LOG: store the TIMESTAMP of every request; a request is allowed
   iff the count of timestamps within the trailing window < limit. Perfectly
   ACCURATE (true rolling window), but memory = O(requests in window) — costly
   under high volume.

SLIDING WINDOW COUNTER: approximate the log with two fixed-window counters and
   weight the previous window by how much of it still overlaps the rolling
   window. O(1) memory, smooths the fixed-window boundary burst, slight
   approximation error. The common production compromise.

-----------------------------------------------------------------------------
ALGORITHM COMPARISON
-----------------------------------------------------------------------------
   algorithm             bursts     smoothness   memory        accuracy
   token bucket          up to cap  n/a          O(1)          exact
   leaky bucket          none       perfect      O(queue)      shaping
   fixed window          2x at edge no           O(1)          boundary flaw
   sliding window log    exact      n/a          O(reqs/win)   exact
   sliding window counter smoothed  good         O(1)          ~exact

-----------------------------------------------------------------------------
DISTRIBUTED RATE LIMITING — the accuracy/cost tradeoff
-----------------------------------------------------------------------------
With N app servers, per-node local limits sum to N*limit (too loose). To enforce
a GLOBAL limit you need SHARED state:
- Central store (Redis) with atomic INCR/Lua: accurate, but every request pays a
  network round-trip to the store => latency + the store is a hot shared
  dependency (and a SPOF/bottleneck). This is the accuracy end.
- Local buckets + async reconciliation (or sticky routing / consistent hashing
  a key to one owner node): fast, no per-request round-trip, but approximate —
  brief over-admission across nodes. This is the cost/latency end.
The exam answer: name the tradeoff. Exact global limits cost a synchronous
shared counter; cheap/fast limits accept some over-admission. Most systems shard
the limit by key (per-user, per-API-key) so each key's counter lives on one node
and the "shared" contention disappears.
=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque


# =============================================================================
# TOKEN BUCKET — importable, time injected (no wall-clock)
# =============================================================================

class TokenBucket:
    """Refills `rate` tokens/sec up to `capacity`; each allow() spends a token.
    Time is passed in (`now`) so behavior is deterministic and testable. Allows
    bursts up to `capacity`, then settles to `rate`. O(1) state."""

    def __init__(self, rate: float, capacity: float, now: float = 0.0):
        if rate <= 0 or capacity <= 0:
            raise ValueError("rate and capacity must be positive")
        self.rate = rate
        self.capacity = capacity
        self.tokens = float(capacity)     # start full (allow an initial burst)
        self.last_refill = now

    def _refill(self, now: float) -> None:
        if now < self.last_refill:
            return                         # clock never goes backwards here
        elapsed = now - self.last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.last_refill = now

    def allow(self, now: float, cost: float = 1.0) -> bool:
        """Return True and spend `cost` tokens if available at time `now`."""
        self._refill(now)
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False


# =============================================================================
# SLIDING WINDOW LOG — exact rolling window
# =============================================================================

class SlidingWindowLog:
    """Exact rolling-window limiter: keep the timestamp of each allowed request
    and allow iff the count within the trailing `window` seconds < `limit`.
    Memory is O(requests in window)."""

    def __init__(self, limit: int, window: float):
        if limit <= 0 or window <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = limit
        self.window = window
        self._events: Deque[float] = deque()

    def allow(self, now: float) -> bool:
        # Evict timestamps that have aged out of the trailing window.
        boundary = now - self.window
        while self._events and self._events[0] <= boundary:
            self._events.popleft()
        if len(self._events) < self.limit:
            self._events.append(now)
            return True
        return False


# =============================================================================
# SLIDING WINDOW COUNTER — O(1) approximation of the log
# =============================================================================

class SlidingWindowCounter:
    """Two fixed-window counters; weight the previous window by its remaining
    overlap with the rolling window. O(1) memory, smooths the fixed-window
    boundary burst with slight approximation."""

    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self._cur_start = 0.0
        self._cur_count = 0
        self._prev_count = 0

    def _roll(self, now: float) -> None:
        idx = int(now // self.window)
        cur_idx = int(self._cur_start // self.window)
        if idx == cur_idx:
            return
        if idx == cur_idx + 1:
            self._prev_count = self._cur_count      # slide by one window
        else:
            self._prev_count = 0                    # gap: previous is stale
        self._cur_count = 0
        self._cur_start = idx * self.window

    def allow(self, now: float) -> bool:
        self._roll(now)
        # Fraction of the CURRENT window elapsed; the previous window's weight is
        # the complementary fraction still overlapping the rolling view.
        elapsed = (now - self._cur_start) / self.window
        weight = max(0.0, 1.0 - elapsed)
        estimated = self._prev_count * weight + self._cur_count
        if estimated < self.limit:
            self._cur_count += 1
            return True
        return False


# =============================================================================
# FIXED WINDOW — shows the boundary-burst flaw
# =============================================================================

class FixedWindow:
    """Count per fixed window; reset at the boundary. O(1) but a client can send
    `limit` just before and `limit` just after a boundary => 2x in a short span."""

    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self._window_idx = -1
        self._count = 0

    def allow(self, now: float) -> bool:
        idx = int(now // self.window)
        if idx != self._window_idx:
            self._window_idx = idx
            self._count = 0
        if self._count < self.limit:
            self._count += 1
            return True
        return False


# =============================================================================
# DISTRIBUTED LIMITER (shared counter) — accuracy/cost model
# =============================================================================

class SharedCounterLimiter:
    """Models a GLOBAL limit enforced via one shared atomic counter (a Redis
    INCR). Every node calls the SAME limiter -> exact global enforcement, at the
    cost of a round-trip to the shared store on each request (modeled here as a
    hit counter)."""

    def __init__(self, limit: int, window: float):
        self._log = SlidingWindowLog(limit, window)
        self.round_trips = 0    # each allow() = one network hop to the store

    def allow(self, now: float) -> bool:
        self.round_trips += 1
        return self._log.allow(now)


class LocalPerNodeLimiter:
    """Models per-node local limits (no shared store). Fast (no round-trip) but
    the EFFECTIVE global limit is num_nodes * per_node_limit -> over-admission."""

    def __init__(self, per_node_limit: int, window: float, num_nodes: int):
        self._buckets = [SlidingWindowLog(per_node_limit, window)
                         for _ in range(num_nodes)]
        self.per_node_limit = per_node_limit
        self.num_nodes = num_nodes

    def allow(self, node: int, now: float) -> bool:
        return self._buckets[node].allow(now)  # no cross-node coordination


# =============================================================================
# DEMOS
# =============================================================================

def demo_token_bucket_burst_then_rate() -> None:
    print("== token bucket: burst up to capacity, then steady rate ==")
    # capacity 5, refill 1 token/sec, start full.
    tb = TokenBucket(rate=1.0, capacity=5.0, now=0.0)
    # Burst: 5 requests at t=0 all pass (spend the full bucket), 6th denied.
    results = [tb.allow(now=0.0) for _ in range(6)]
    assert results == [True, True, True, True, True, False], results
    # After 2s, ~2 tokens refilled => 2 more allowed, 3rd denied.
    assert tb.allow(now=2.0) is True
    assert tb.allow(now=2.0) is True
    assert tb.allow(now=2.0) is False
    print("[ok] 5-burst then deny; refills 1/s and allows 2 after 2s")


def demo_sliding_window_log_exact() -> None:
    print("== sliding window log: exact rolling limit ==")
    swl = SlidingWindowLog(limit=3, window=10.0)
    assert [swl.allow(now=t) for t in (0.0, 1.0, 2.0)] == [True, True, True]
    assert swl.allow(now=3.0) is False           # 4th within 10s window denied
    # At t=11, the t=0 event has aged out => one slot frees up.
    assert swl.allow(now=11.0) is True
    print("[ok] 3 allowed in window, 4th denied, slot frees as events age out")


def demo_fixed_window_boundary_burst() -> None:
    print("== fixed window: the 2x boundary-burst flaw ==")
    fw = FixedWindow(limit=3, window=60.0)
    # 3 near the end of window 0 (t in [0,60)) ...
    assert [fw.allow(now=t) for t in (59.0, 59.2, 59.4)] == [True, True, True]
    assert fw.allow(now=59.6) is False           # window 0 exhausted
    # ... then 3 more just after the boundary (window 1) -> 6 in ~1s span.
    assert [fw.allow(now=t) for t in (60.1, 60.2, 60.3)] == [True, True, True]
    print("[ok] 3 at ~59s + 3 at ~60s = 6 in a ~1s span (the boundary burst)")


def demo_sliding_counter_smooths_boundary() -> None:
    print("== sliding window counter: smooths the boundary burst ==")
    swc = SlidingWindowCounter(limit=3, window=60.0)
    # Fill window 0 with 3 near its end.
    assert [swc.allow(now=t) for t in (55.0, 56.0, 57.0)] == [True, True, True]
    # Just after the boundary the previous window still weighs heavily:
    # estimate = 3 * (1 - 0.5/60) ~= 2.975, still under 3, so ONE request slips
    # through (cur_count -> 1). Fixed window would have allowed 3 here.
    assert swc.allow(now=60.5) is True
    # The very next request: estimate ~= 2.975 + 1 = 3.975 >= 3 => DENIED. So the
    # counter admits only 1 near the boundary, not a full extra window's worth.
    assert swc.allow(now=60.5) is False
    print("[ok] only 1 request slips past the boundary (vs 3 for fixed window)")


def demo_distributed_tradeoff() -> None:
    print("== distributed: shared counter (exact, costly) vs local (fast, loose) ==")
    # Shared counter: exact global limit of 3, but each call is a round-trip.
    shared = SharedCounterLimiter(limit=3, window=10.0)
    allowed = sum(shared.allow(now=1.0) for _ in range(5))
    assert allowed == 3                           # global limit exactly enforced
    assert shared.round_trips == 5                # every request paid a hop
    # Local per-node: 2 nodes each with local limit 3 => up to 6 admitted
    # globally (over-admission) with ZERO cross-node round-trips.
    local = LocalPerNodeLimiter(per_node_limit=3, window=10.0, num_nodes=2)
    admitted = 0
    for node in (0, 1):
        for _ in range(5):
            admitted += local.allow(node, now=1.0)
    assert admitted == 6                          # 3 per node * 2 nodes = 6 > 3
    print(f"[ok] shared: {allowed} allowed / {shared.round_trips} round-trips; "
          f"local: {admitted} admitted (over the global 3) but no coordination")


def main() -> None:
    demo_token_bucket_burst_then_rate()
    demo_sliding_window_log_exact()
    demo_fixed_window_boundary_burst()
    demo_sliding_counter_smooths_boundary()
    demo_distributed_tradeoff()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Token bucket is the default: O(1) state, allows bursts up to capacity then
#   settles to the refill rate. Leaky bucket instead SHAPES to a perfectly smooth
#   outflow (buffers/drops bursts) — pick it when downstream needs a steady rate.
# - Fixed window is cheap but has the 2x BOUNDARY BURST (limit at 0:59 + limit at
#   1:00). The demo reproduces it: 6 requests in a ~1s span.
# - Sliding window LOG is exact but O(requests in window) memory; sliding window
#   COUNTER approximates it in O(1) by weighting the previous window's overlap —
#   the production compromise that kills the boundary burst.
# - Distributed rate limiting is an accuracy/cost tradeoff: a shared atomic
#   counter (Redis INCR) is globally exact but costs a round-trip per request and
#   is a hot dependency; local per-node buckets are fast but admit up to
#   N*limit. The demo shows exactly-3 (5 round-trips) vs 6-admitted (0 coord).
# - Shard the limit by KEY (per-user / per-API-key) so each counter lives on one
#   owner node — the "shared" contention largely disappears.
# - Always INJECT the clock in a limiter so allow/deny is deterministic and
#   unit-testable without real sleeps.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Stripe — "Scaling your API with rate limiters": token bucket in
#   production, plus concurrency limiters and load shedding at the edge —
#   https://stripe.com/blog/rate-limiters
# - Cloudflare — "How we built rate limiting capable of scaling...":
#   the sliding-window-counter approximation that smooths the boundary —
#   https://blog.cloudflare.com/counting-things-a-lot-of-different-things/
# - Figma Engineering — "An alternative approach to rate limiting": a
#   distributed Redis + Lua token bucket and the accuracy/cost tradeoff —
#   https://www.figma.com/blog/an-alternative-approach-to-rate-limiting/
# =============================================================================
