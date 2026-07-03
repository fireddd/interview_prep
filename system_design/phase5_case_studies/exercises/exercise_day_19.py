"""
Exercise — Day 19: Distributed Rate Limiter (sliding window)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: a SLIDING-WINDOW COUNTER limiter that bounds the
boundary-burst problem of a fixed window using O(1) state per key. You keep the
current and previous fixed-window counts and blend them by how far into the
current window you are. Time is injected (a FakeClock) so tests are deterministic.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does a FIXED-WINDOW counter allow up to 2x the limit across a window
    boundary? Give the concrete scenario.
Q2. Write the sliding-window-counter estimate formula and explain each term.
Q3. Why is the sliding-window LOG exact but impractical at scale?
Q4. In a DISTRIBUTED setting, where must the counter live and why must
    check-and-increment be atomic?
Q5. FAIL-OPEN vs FAIL-CLOSED when the limiter store is unreachable — which for a
    public API, and why?

--- ANSWERS ---
A1. Two separate counters: 100 requests at 0:59 and 100 at 1:00 each stay under
    the per-minute limit of their own window, but they land within ~1 second of
    each other => 200 in ~1s. The reset at the boundary erases memory of the
    just-past burst.
A2. estimate = curr + prev * (1 - elapsed_fraction), where curr = count in the
    current fixed window, prev = count in the previous window, and
    elapsed_fraction in [0,1] is how far into the current window we are. As time
    advances, the previous window's weight decays linearly to 0.
A3. It stores a timestamp per request and counts those within the last window, so
    it's exact with no boundary burst — but memory/CPU is O(requests per key),
    which explodes for hot keys at scale.
A4. In ONE shared, sharded store (e.g. Redis) so all app servers see the same
    count; per-server local counters allow Nx the limit. Check-and-increment must
    be atomic (INCR / Lua) or two servers both read "99" and both admit — a race
    that overshoots the limit.
A5. Public APIs usually FAIL-OPEN (admit) so a limiter/store outage doesn't take
    down the whole API; FAIL-CLOSED only where over-admission is more dangerous
    than an outage (e.g. an expensive/destructive downstream).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from typing import Dict, Tuple


class FakeClock:
    def __init__(self, start: float = 0.0):
        # TODO(you)
        raise NotImplementedError

    def now(self) -> float:
        raise NotImplementedError

    def advance(self, s: float) -> None:
        raise NotImplementedError


def sliding_window_estimate(curr: int, prev: int, elapsed_fraction: float) -> float:
    """curr + prev * (1 - elapsed_fraction)."""
    # TODO(you)
    raise NotImplementedError


class SlidingWindowCounterLimiter:
    def __init__(self, limit: int, window: float, clock: "FakeClock"):
        # TODO(you): track per-key (bucket_index, curr, prev).
        raise NotImplementedError

    def allow(self, key: str) -> bool:
        # TODO(you): slide buckets, compute estimate, admit if < limit.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, s: float) -> None:
        self._t += s


def _ref_estimate(curr: int, prev: int, elapsed_fraction: float) -> float:
    if not 0.0 <= elapsed_fraction <= 1.0:
        raise ValueError("elapsed_fraction in [0,1]")
    return curr + prev * (1.0 - elapsed_fraction)


class _RefSlidingCounter:
    def __init__(self, limit: int, window: float, clock: _RefClock):
        self._limit = limit
        self._window = window
        self._clock = clock
        self._state: Dict[str, Tuple[int, int, int]] = {}

    def _slide(self, key: str) -> Tuple[int, int, int]:
        now = self._clock.now()
        bkt = int(now // self._window)
        prev_bkt, curr, prev = self._state.get(key, (bkt, 0, 0))
        if bkt == prev_bkt:
            return bkt, curr, prev
        if bkt == prev_bkt + 1:
            return bkt, 0, curr
        return bkt, 0, 0

    def allow(self, key: str) -> bool:
        now = self._clock.now()
        bkt, curr, prev = self._slide(key)
        elapsed = (now % self._window) / self._window
        est = curr + prev * (1.0 - elapsed)
        if est >= self._limit:
            self._state[key] = (bkt, curr, prev)
            return False
        self._state[key] = (bkt, curr + 1, prev)
        return True


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # formula
    assert _ref_estimate(0, 100, 0.0) == 100.0
    assert _ref_estimate(30, 100, 0.5) == 80.0
    assert _ref_estimate(70, 100, 1.0) == 70.0

    clock = _RefClock(0.0)
    lim = _RefSlidingCounter(limit=100, window=60.0, clock=clock)

    # fill the window at t=59
    clock.advance(59.0)
    assert sum(1 for _ in range(100) if lim.allow("u")) == 100

    # cross boundary at t=60: previous window still overlaps ~fully => burst tiny
    clock.advance(1.0)
    burst = sum(1 for _ in range(100) if lim.allow("u"))
    assert burst < 5, burst

    # far into the future: capacity fully restored
    clock.advance(130.0)
    assert lim.allow("u") is True

    # two keys are independent
    clock2 = _RefClock(0.0)
    lim2 = _RefSlidingCounter(limit=2, window=10.0, clock=clock2)
    assert lim2.allow("a") and lim2.allow("a") and not lim2.allow("a")
    assert lim2.allow("b")  # different key unaffected


if __name__ == "__main__":
    tests()
    print("All tests passed.")
