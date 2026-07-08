"""
=============================================================================
Day 19 — Design a Distributed Rate Limiter
=============================================================================

Probed at: Stripe, Amazon, Cloudflare-style infra teams, Google, Uber.

Every API gateway needs one. The naive single-machine token bucket is a
15-minute problem; the interviewer is really probing the DISTRIBUTED version:
when a user's requests land on any of N app servers, how do all N agree on
"has this key exceeded 100 req/min?" — and what accuracy do you trade for cost?

We walk the 7-step frame, then build the HARD PART: a shared SLIDING-WINDOW
counter (with the sliding-window-LOG and sliding-window-COUNTER approximation),
plus a token bucket for comparison. Time is INJECTED so the demo is deterministic.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - allow(key) -> bool: admit or reject a request for `key` (user/IP/API-token).
   - Configurable limit + window per rule (e.g. 100 req / 60 s; 5 req / 1 s).
   - Return standard signals: Retry-After / X-RateLimit-Remaining.
   - Must work when requests for one key hit DIFFERENT app servers.

2) NON-FUNCTIONAL REQUIREMENTS
   - LOW LATENCY: the limiter is on every request; budget < ~1 ms.
   - Correct ENOUGH: bounded over/under-count; never wildly over the limit.
   - Available: if the limiter store is down, decide FAIL-OPEN (admit) vs
     FAIL-CLOSED (reject). Most user-facing APIs fail-open to avoid outages.
   - Memory-efficient: millions of keys => cheap per-key state.

3) CAPACITY ESTIMATION
   - 1M active keys, each hit ~10 req/s => ~10M limiter checks/sec globally.
   - Per-key state: a counter (a few bytes) or a small window log (a few KB if
     you store timestamps). Counters win at scale — 1M keys * ~16 B ~= 16 MB.
   - The shared store (Redis) does ~1 INCR + 1 EXPIRE per request => it must
     sustain ~10M ops/s => shard by key across a Redis cluster.

4) API
   - allow(key) -> (allowed: bool, remaining: int, retry_after: float)
   - Config: rule(key_pattern) -> (limit, window_seconds).

5) DATA MODEL  (all keyed by the rate-limit key)
   - Fixed/sliding COUNTER: redis key "rl:{key}:{window}" -> integer, TTL=window.
   - Sliding LOG: a sorted set of request timestamps; trim entries older than
     `now - window`; count what remains. Exact but O(requests) memory.
   - Token BUCKET: two fields per key — {tokens, last_refill_ts}.

6) HIGH-LEVEL DESIGN
     req ─▶ [App server 1] ─┐
     req ─▶ [App server 2] ─┼─▶  atomic op on  ─▶ [ Redis / KV ]  ── shared
     req ─▶ [App server N] ─┘   the shared key      (sharded)       counter
                    │
                    └─ decision returned in < 1 ms; state lives ONLY in Redis so
                       all N servers see the same count (single source of truth).

   The atomicity matters: check-then-increment must be ONE atomic step (a Lua
   script / INCR) or two servers racing both read "99" and both admit -> over
   the limit. That race is the classic bug interviewers plant.

7) DEEP DIVE & BOTTLENECKS — the HARD PART: window accuracy vs cost
   - FIXED WINDOW: one counter per (key, floor(now/window)). Cheap (1 INCR) but
     allows a 2x BURST at the window boundary: 100 reqs at 0:59 + 100 at 1:00 =
     200 in ~1 s while never exceeding the per-minute counter.
   - SLIDING WINDOW LOG: keep every request timestamp; count those within the
     last `window`. EXACT, no boundary burst — but memory/CPU O(requests/key).
   - SLIDING WINDOW COUNTER (the pragmatic answer): keep the current AND previous
     fixed-window counts, and estimate:
         count ~= curr + prev * (fraction of the window still overlapping)
     One extra counter, O(1) memory, and it smooths the boundary burst to a
     small bounded error. This is what Cloudflare/Kong-style limiters ship.
   - TOKEN BUCKET: tokens refill at a steady rate up to a cap; each request
     spends one. Allows controlled bursts (up to bucket size) and is smooth.

Below: runnable limiters (time injected) proving the boundary-burst behavior and
the sliding-window-counter approximation error bound.
=============================================================================
"""

from __future__ import annotations

import math
from collections import deque
from typing import Callable, Deque, Dict, Tuple


# --- Injectable clock (deterministic time) -----------------------------------

class FakeClock:
    """Time only moves when you advance() it. Used to make bursts reproducible."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- Fixed window: cheap, but allows a boundary burst ------------------------

class FixedWindowLimiter:
    """One counter per (key, window bucket). O(1) memory, but 2x boundary burst.

    Models Redis "INCR rl:{key}:{bucket}" with TTL. `allow` is atomic here
    (single thread); in Redis you'd use INCR (atomic) to avoid the read-race.
    """

    def __init__(self, limit: int, window: float, clock: FakeClock):
        self._limit = limit
        self._window = window
        self._clock = clock
        self._counts: Dict[Tuple[str, int], int] = {}

    def _bucket(self) -> int:
        return int(self._clock.now() // self._window)

    def allow(self, key: str) -> bool:
        bkt = self._bucket()
        c = self._counts.get((key, bkt), 0)
        if c >= self._limit:
            return False
        self._counts[(key, bkt)] = c + 1
        return True


# --- Sliding window LOG: exact, but O(requests) memory -----------------------

class SlidingWindowLogLimiter:
    """Keeps a timestamp per request; counts those within the last `window`.

    EXACT: no boundary burst. Cost: memory grows with request rate per key
    (each key holds up to `limit` recent timestamps).
    """

    def __init__(self, limit: int, window: float, clock: FakeClock):
        self._limit = limit
        self._window = window
        self._clock = clock
        self._log: Dict[str, Deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock.now()
        dq = self._log.setdefault(key, deque())
        cutoff = now - self._window
        while dq and dq[0] <= cutoff:      # evict timestamps outside the window
            dq.popleft()
        if len(dq) >= self._limit:
            return False
        dq.append(now)
        return True


# --- Sliding window COUNTER: O(1) memory, smooths the boundary burst ----------

class SlidingWindowCounterLimiter:
    """Weighted blend of the current and previous fixed-window counts.

        estimate = curr + prev * (overlap fraction of previous window)

    O(1) state per key (two counters + bucket index). Small bounded error vs the
    exact log, and NO 2x boundary burst. This is the production sweet spot.
    """

    def __init__(self, limit: int, window: float, clock: FakeClock):
        self._limit = limit
        self._window = window
        self._clock = clock
        # key -> (bucket_index, curr_count, prev_count)
        self._state: Dict[str, Tuple[int, int, int]] = {}

    def estimate(self, key: str) -> float:
        now = self._clock.now()
        bkt = int(now // self._window)
        prev_bkt, curr, prev = self._state.get(key, (bkt, 0, 0))
        if bkt == prev_bkt:
            pass
        elif bkt == prev_bkt + 1:
            curr, prev = 0, curr            # slide: current becomes previous
        else:
            curr, prev = 0, 0               # gap wider than one window: reset
        # Fraction of the PREVIOUS window still overlapping the sliding window.
        elapsed = (now % self._window) / self._window
        return curr + prev * (1.0 - elapsed)

    def allow(self, key: str) -> bool:
        now = self._clock.now()
        bkt = int(now // self._window)
        prev_bkt, curr, prev = self._state.get(key, (bkt, 0, 0))
        if bkt == prev_bkt:
            pass
        elif bkt == prev_bkt + 1:
            curr, prev = 0, curr
        else:
            curr, prev = 0, 0
        elapsed = (now % self._window) / self._window
        est = curr + prev * (1.0 - elapsed)
        if est >= self._limit:
            self._state[key] = (bkt, curr, prev)
            return False
        self._state[key] = (bkt, curr + 1, prev)
        return True


# --- Token bucket: smooth, allows controlled bursts --------------------------

class TokenBucketLimiter:
    """Tokens refill at `rate`/sec up to `capacity`; each request spends one.

    Distributed version stores {tokens, last_refill} per key in Redis and
    refills lazily on read. Allows a burst up to `capacity`, then steady `rate`.
    """

    def __init__(self, rate: float, capacity: float, clock: FakeClock):
        self._rate = rate
        self._capacity = capacity
        self._clock = clock
        self._state: Dict[str, Tuple[float, float]] = {}  # key->(tokens, ts)

    def allow(self, key: str, cost: float = 1.0) -> bool:
        now = self._clock.now()
        tokens, last = self._state.get(key, (self._capacity, now))
        tokens = min(self._capacity, tokens + (now - last) * self._rate)
        if tokens >= cost:
            self._state[key] = (tokens - cost, now)
            return True
        self._state[key] = (tokens, now)
        return False


# --- Importable helper: the sliding-window-counter estimate (pure) -----------

def sliding_window_estimate(curr: int, prev: int, elapsed_fraction: float) -> float:
    """The core approximation: current bucket + weighted tail of previous bucket.

    elapsed_fraction in [0,1] is how far we are into the current window.
    """
    if not 0.0 <= elapsed_fraction <= 1.0:
        raise ValueError("elapsed_fraction must be in [0,1]")
    return curr + prev * (1.0 - elapsed_fraction)


# --- Demos -------------------------------------------------------------------

def demo_fixed_window_boundary_burst() -> None:
    clock = FakeClock(0.0)
    lim = FixedWindowLimiter(limit=100, window=60.0, clock=clock)
    # Fill the window at t=59s.
    clock.advance(59.0)
    admitted_a = sum(1 for _ in range(100) if lim.allow("u"))
    assert admitted_a == 100
    assert lim.allow("u") is False           # 101st in this bucket rejected
    # Cross into the next window at t=60s: a fresh 100 admitted immediately.
    clock.advance(1.0)
    admitted_b = sum(1 for _ in range(100) if lim.allow("u"))
    assert admitted_b == 100
    # => 200 requests admitted within ~1 second across the boundary: the burst.
    print(f"[ok] fixed window boundary burst: {admitted_a + admitted_b} "
          f"admitted in ~1s (2x the limit)")


def demo_sliding_log_is_exact() -> None:
    clock = FakeClock(0.0)
    lim = SlidingWindowLogLimiter(limit=100, window=60.0, clock=clock)
    clock.advance(59.0)
    for _ in range(100):
        assert lim.allow("u")
    clock.advance(1.0)                        # t=60s, but t=59 reqs still in window
    # The 100 requests from t=59 are still within the last 60s (cutoff=0), so
    # NO new request is admitted -> the boundary burst is eliminated.
    assert lim.allow("u") is False
    clock.advance(59.0)                        # t=119s: old requests now expired
    assert lim.allow("u") is True
    print("[ok] sliding log is exact: no boundary burst, old entries expire")


def demo_sliding_counter_bounds_burst() -> None:
    clock = FakeClock(0.0)
    lim = SlidingWindowCounterLimiter(limit=100, window=60.0, clock=clock)
    clock.advance(59.0)
    admitted_a = sum(1 for _ in range(100) if lim.allow("u"))
    assert admitted_a == 100
    # Cross the boundary just barely (t=60): the previous window's 100 still
    # overlap almost fully, so the estimate is ~100 and new requests are blocked.
    clock.advance(1.0)                         # t=60, elapsed fraction ~= 0
    burst = sum(1 for _ in range(100) if lim.allow("u"))
    # Far below the 100 that fixed-window let through: burst is bounded small.
    assert burst < 5, f"expected a tightly bounded burst, got {burst}"
    print(f"[ok] sliding counter bounds burst to {burst} extra (vs 100 fixed)")


def demo_sliding_counter_recovers() -> None:
    # As the window slides forward, capacity returns smoothly (no cliff).
    clock = FakeClock(0.0)
    lim = SlidingWindowCounterLimiter(limit=100, window=60.0, clock=clock)
    for _ in range(100):
        lim.allow("u")                         # fill window 0 (bucket 0)
    clock.advance(130.0)                        # t=130 => bucket 2, two past
    est = lim.estimate("u")
    # bucket 0's count is now two buckets back => outside the blend => estimate 0.
    assert est < 1.0
    assert lim.allow("u") is True
    print(f"[ok] sliding counter recovers smoothly (estimate={est:.2f})")


def demo_token_bucket_burst_then_steady() -> None:
    clock = FakeClock(0.0)
    lim = TokenBucketLimiter(rate=10.0, capacity=20.0, clock=clock)
    # Burst: 20 tokens available immediately.
    burst = sum(1 for _ in range(30) if lim.allow("u"))
    assert burst == 20
    assert lim.allow("u") is False             # bucket empty
    clock.advance(1.0)                         # refill 10 tokens
    steady = sum(1 for _ in range(30) if lim.allow("u"))
    assert steady == 10
    print(f"[ok] token bucket: burst {burst}, then steady {steady}/s")


def demo_estimate_helper() -> None:
    # At the very start of a window, the previous window counts fully.
    assert sliding_window_estimate(0, 100, 0.0) == 100.0
    # Halfway through, the previous window contributes half.
    assert sliding_window_estimate(30, 100, 0.5) == 80.0
    # At the end, only the current window counts.
    assert sliding_window_estimate(70, 100, 1.0) == 70.0
    print("[ok] sliding_window_estimate helper matches the formula")


def main() -> None:
    demo_fixed_window_boundary_burst()
    demo_sliding_log_is_exact()
    demo_sliding_counter_bounds_burst()
    demo_sliding_counter_recovers()
    demo_token_bucket_burst_then_steady()
    demo_estimate_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The DISTRIBUTED part is the point: per-key state must live in ONE shared,
#   sharded store (Redis) so every app server sees the same count. Local
#   per-server counters silently allow N x the limit.
# - Check-and-increment MUST be atomic (INCR / a Lua script). Read-then-write
#   races let two servers both see "99" and both admit — the classic bug.
# - Fixed window is cheapest but allows a 2x BOUNDARY BURST (demo proves 200 in
#   ~1s). Sliding-window LOG is exact but O(requests) memory.
# - Sliding-window COUNTER is the production sweet spot: two counters, O(1)
#   memory, estimate = curr + prev*(1-elapsed). It bounds the burst to a small
#   error and recovers smoothly (both asserted).
# - Token bucket gives smooth rate + controlled bursts up to bucket size; refill
#   lazily on read so you store only {tokens, last_refill} per key.
# - Decide the failure mode explicitly: FAIL-OPEN (admit on store outage) for
#   user-facing APIs to avoid a limiter outage becoming a full outage; FAIL-
#   CLOSED where over-admission is dangerous (e.g. costly downstream).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Stripe — "Scaling your API with rate limiters": the token-bucket +
#   concurrency-limiter design (and two load shedders) Stripe runs in
#   production — https://stripe.com/blog/rate-limiters
# - Cloudflare — "How we built rate limiting capable of scaling to millions of
#   domains": per-PoP sliding-window counters at the edge —
#   https://blog.cloudflare.com/counting-things-a-lot-of-different-things/
# - Figma — "An alternative approach to rate limiting": a homegrown
#   Redis-backed limiter and the shadow-ban trick against abusive clients —
#   https://www.figma.com/blog/an-alternative-approach-to-rate-limiting/
# =============================================================================
