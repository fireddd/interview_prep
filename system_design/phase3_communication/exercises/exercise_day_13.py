"""
Exercise — Day 13: Rate Limiting (token bucket + sliding window log)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build two rate limiters IN PROCESS with TIME INJECTED (no real sleep):

  Part A — TokenBucket(rate, capacity): refills `rate` tokens/sec up to
  `capacity`; allow(now) spends one token if available. Must permit a burst up
  to `capacity`, then settle to `rate`.

  Part B — SlidingWindowLog(limit, window): allow(now) is True iff fewer than
  `limit` allowed requests fall within the trailing `window` seconds (evict
  timestamps that have aged out). This is the EXACT rolling-window limiter.

Then answer: for a GLOBAL limit across N nodes, what do you trade to get
accuracy? (see quiz Q5).

Constraints: Python 3 stdlib only, deterministic, no input(), no real sleep.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Token bucket vs leaky bucket: which permits bursts and which produces a
    perfectly smooth output?
Q2. What is the boundary-burst flaw of a FIXED window, and roughly how much over
    the limit can a client push?
Q3. Sliding window LOG vs sliding window COUNTER: what does each cost in memory,
    and what does the counter give up?
Q4. Why must you inject the clock into a rate limiter?
Q5. For a GLOBAL limit across N app servers, describe the accuracy/cost tradeoff
    between a shared atomic counter (Redis INCR) and local per-node buckets.

--- ANSWERS ---
A1. Token bucket permits bursts up to its capacity, then settles to the refill
    rate. Leaky bucket drains a queue at a fixed rate => a perfectly smooth,
    shaped output (bursts are buffered then dropped).
A2. A fixed window counts per clock window and resets at the boundary, so a
    client can send `limit` just before the boundary and `limit` just after —
    up to 2x the limit within a short span straddling the boundary.
A3. The log stores every request timestamp: O(requests in window) memory but
    exact. The counter keeps two fixed-window counts and weights the previous
    window's overlap: O(1) memory but slightly approximate.
A4. Real sleeps make tests slow and flaky and behavior non-deterministic.
    Injecting `now` makes allow/deny decisions reproducible and instant to test.
A5. A shared atomic counter enforces the global limit EXACTLY but costs a
    network round-trip per request and makes the store a hot, single dependency.
    Local per-node buckets need no coordination (fast) but admit up to N*limit
    globally (over-admission). Accuracy costs latency + a shared bottleneck;
    speed costs accuracy. Sharding the limit by key sidesteps most contention.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import deque
from typing import Deque


class TokenBucket:
    def __init__(self, rate: float, capacity: float, now: float = 0.0):
        # TODO(you): store rate, capacity, tokens=capacity (start full),
        # last_refill=now.
        raise NotImplementedError

    def allow(self, now: float, cost: float = 1.0) -> bool:
        # TODO(you): refill by elapsed*rate capped at capacity; if tokens>=cost
        # spend and return True, else False.
        raise NotImplementedError


class SlidingWindowLog:
    def __init__(self, limit: int, window: float):
        # TODO(you): store limit, window, and a deque of timestamps.
        raise NotImplementedError

    def allow(self, now: float) -> bool:
        # TODO(you): evict timestamps <= now-window; if count < limit append now
        # and return True, else False.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefBucket:
    def __init__(self, rate, capacity, now=0.0):
        self.rate = rate
        self.capacity = capacity
        self.tokens = float(capacity)
        self.last = now

    def allow(self, now, cost=1.0):
        if now >= self.last:
            self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
            self.last = now
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False


class _RefSWL:
    def __init__(self, limit, window):
        self.limit = limit
        self.window = window
        self._events: Deque[float] = deque()

    def allow(self, now):
        boundary = now - self.window
        while self._events and self._events[0] <= boundary:
            self._events.popleft()
        if len(self._events) < self.limit:
            self._events.append(now)
            return True
        return False


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Part A: burst to capacity, then deny, then refill.
    tb = _RefBucket(rate=1.0, capacity=5.0, now=0.0)
    assert [tb.allow(0.0) for _ in range(6)] == [True] * 5 + [False]
    assert tb.allow(2.0) is True                  # ~2 tokens refilled
    assert tb.allow(2.0) is True
    assert tb.allow(2.0) is False

    # capacity clamp: waiting a long time doesn't exceed capacity.
    tb2 = _RefBucket(rate=1.0, capacity=3.0, now=0.0)
    assert tb2.allow(1000.0) is True              # refilled but clamped at 3
    assert [tb2.allow(1000.0) for _ in range(3)] == [True, True, False]

    # Part B: exact rolling window.
    swl = _RefSWL(limit=3, window=10.0)
    assert [swl.allow(t) for t in (0.0, 1.0, 2.0)] == [True, True, True]
    assert swl.allow(3.0) is False                # 4th within window denied
    assert swl.allow(11.0) is True                # t=0 aged out, slot frees

    # sustained rate: at 1 req/sec with limit 3/10s, steady state allows.
    swl2 = _RefSWL(limit=3, window=3.0)
    decisions = [swl2.allow(float(t)) for t in range(6)]
    # t0,1,2 allowed (fill window); t3 -> t0 aged out (t0 <= 3-3=0) allowed; etc.
    assert decisions == [True, True, True, True, True, True], decisions


if __name__ == "__main__":
    tests()
    print("All tests passed.")
