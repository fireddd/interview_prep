"""
Exercise — Day 24: Redis — Build a Sliding-Window Rate Limiter

Asked (in various forms) at: Stripe, Uber, Cloudflare, Discord.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Rate limiting is THE classic Redis interview task. Implement a fixed-window and
a sliding-window rate limiter using only counter+TTL and a sorted-set (ZSET)
respectively — the two canonical Redis approaches. In-process, deterministic
(injected clock), stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Which Redis structure implements a leaderboard, and why is it O(log n)?
Q2. How do you build a rate limiter with just a string counter + TTL, and what
    is the boundary-burst flaw of that fixed-window approach?
Q3. How does a ZSET fix the boundary burst (the sliding-window approach)?
Q4. Cache-aside: what are the three classic failure modes and their fixes?
Q5. RDB vs AOF — which is more durable, and what do you lose with each?

--- ANSWERS ---
A1. The sorted set (ZSET): members ordered by score. Backed by a skiplist + hash,
    so add/update/rank are O(log n) and range queries are O(log n + k).
A2. INCR a key "rl:{user}:{window}" and EXPIRE it to the window length; reject
    when it exceeds the limit. Flaw: two windows abut, so a client can send
    `limit` requests at the end of one window and `limit` more at the start of
    the next — up to 2x the limit across the boundary.
A3. Store each request's timestamp as a ZSET member scored by time; on each
    request drop entries older than (now - window) with ZREMRANGEBYSCORE, then
    count what remains. The window slides continuously, so no boundary burst.
A4. Staleness (fix: TTL / write-through invalidation); thundering herd on a hot
    miss (fix: single-flight lock so one loader repopulates); cache penetration
    on missing keys (fix: cache the negative result briefly).
A5. AOF (append-only log of writes) is more durable — replay reconstructs state
    to the last fsync. RDB snapshots lose everything since the last dump on a
    crash but are compact and restart fast. Production often runs both.

=============================================================================
YOUR TASK
=============================================================================
Implement two limiters. `allow()` returns True if the request is permitted.
  - FixedWindowLimiter(limit, window): counter per window bucket.
  - SlidingWindowLimiter(limit, window): ZSET of request timestamps.
Both take a clock with .now() and are deterministic.
"""

from __future__ import annotations

import bisect
from typing import Callable


class Clock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, s: float) -> None:
        self._t += s


class FixedWindowLimiter:
    def __init__(self, limit: int, window: float, clock: Clock):
        # TODO(you): store config + a per-(key,window) counter map
        raise NotImplementedError

    def allow(self, key: str) -> bool:
        # TODO(you): bucket = floor(now/window); count++; allow if <= limit
        raise NotImplementedError


class SlidingWindowLimiter:
    def __init__(self, limit: int, window: float, clock: Clock):
        # TODO(you): store config + a per-key sorted list of timestamps (the ZSET)
        raise NotImplementedError

    def allow(self, key: str) -> bool:
        # TODO(you): drop timestamps older than now-window, then allow if count<limit
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefFixed:
    def __init__(self, limit: int, window: float, clock: Clock):
        self.limit = limit
        self.window = window
        self.clock = clock
        self.counts: dict[tuple[str, int], int] = {}

    def allow(self, key: str) -> bool:
        bucket = int(self.clock.now() // self.window)
        k = (key, bucket)
        self.counts[k] = self.counts.get(k, 0) + 1
        return self.counts[k] <= self.limit


class _RefSliding:
    def __init__(self, limit: int, window: float, clock: Clock):
        self.limit = limit
        self.window = window
        self.clock = clock
        self.hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = self.clock.now()
        stamps = self.hits.setdefault(key, [])
        # evict timestamps older than the sliding window (ZREMRANGEBYSCORE)
        cutoff = now - self.window
        drop = bisect.bisect_right(stamps, cutoff)
        del stamps[:drop]
        if len(stamps) < self.limit:
            stamps.append(now)          # record this request
            return True
        return False


# =============================================================================
# TESTS
# =============================================================================

def _run(FixedCls, SlidingCls) -> None:
    # Fixed window: 3 per 10s.
    clk = Clock(0.0)
    fixed = FixedCls(limit=3, window=10.0, clock=clk)
    assert [fixed.allow("u") for _ in range(4)] == [True, True, True, False]
    clk.advance(10)                     # new window bucket -> resets
    assert fixed.allow("u") is True

    # Fixed window boundary burst: 3 at t=9.9, 3 more at t=10.1 -> 6 in ~0.2s.
    clk2 = Clock(9.9)
    fx = FixedCls(limit=3, window=10.0, clock=clk2)
    burst = sum(fx.allow("u") for _ in range(3))
    clk2.advance(0.2)                   # crosses the window boundary
    burst += sum(fx.allow("u") for _ in range(3))
    assert burst == 6                   # the boundary-burst flaw is real

    # Sliding window: 3 per 10s, NO boundary burst.
    clk3 = Clock(9.9)
    sl = SlidingCls(limit=3, window=10.0, clock=clk3)
    allowed = sum(sl.allow("u") for _ in range(3))
    clk3.advance(0.2)                   # still within a 10s sliding window
    allowed += sum(sl.allow("u") for _ in range(3))
    assert allowed == 3                 # sliding window caps at 3 across boundary
    # After the window fully passes, requests are allowed again.
    clk3.advance(10)
    assert sl.allow("u") is True


def tests() -> None:
    _run(_RefFixed, _RefSliding)        # reference always verified
    try:
        _run(FixedWindowLimiter, SlidingWindowLimiter)
        print("Your limiters: all cases pass.")
    except NotImplementedError:
        print("Limiters not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
