"""
Exercise — Day 16: Fault Tolerance (Circuit Breaker, Backoff + Jitter, Bulkhead)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement a CIRCUIT BREAKER state machine (CLOSED/OPEN/HALF_OPEN) over a
callable, plus a jittered exponential-backoff function. Drive the breaker
through every transition with an injected clock and a deterministic fail plan.

Fill in the stubs. A `tests()` asserts the reference. Deterministic: FakeClock
(no real sleep), seeded RNG (no unseeded randomness), no real network.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Name the three circuit-breaker states and every transition between them.
Q2. Why does exponential backoff WITHOUT jitter make an outage worse? What does
    full jitter compute?
Q3. What must be true about an operation before you retry it? Give an example of
    a failure you must NOT retry.
Q4. What does a bulkhead isolate, and what disaster does it prevent?
Q5. A breaker is OPEN. A request arrives. What happens, and does the downstream
    dependency get called?

--- ANSWERS ---
A1. CLOSED (calls pass, count consecutive failures) -> OPEN when failures reach
    the threshold. OPEN (fail fast, don't call) -> HALF_OPEN once the cooldown
    elapses. HALF_OPEN (allow trial calls) -> CLOSED after enough consecutive
    successes, or -> OPEN again on any failed probe (cooldown reset).
A2. Pure exponential backoff is deterministic, so every client that failed at
    the same time retries at the same instant (t=b, then 2b, ...) — a thundering
    herd that re-crashes the recovering dependency. Full jitter picks a delay
    uniformly in [0, backoff], spreading the retries across the window.
A3. It must be IDEMPOTENT (or the failure must be known to have had no effect) —
    retrying must not double-charge or duplicate. Do NOT retry a deterministic
    client error like HTTP 400 or a 409 conflict; it will just fail again.
A4. It isolates a dependency's resources (its own thread/connection/concurrency
    pool). It prevents one slow/hung dependency from consuming ALL the caller's
    workers and taking the whole service down (cascading failure).
A5. The breaker fails fast: it raises immediately (e.g. CircuitOpenError) and
    does NOT call the dependency — that's the entire point of being OPEN, to give
    the dependency room to recover.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import random
from typing import Callable


class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class CircuitOpenError(RuntimeError):
    pass


def backoff_delay(attempt: int, base: float, cap: float,
                  jitter: bool, rng: random.Random) -> float:
    # TODO(you): raw = min(cap, base * 2**attempt).
    # jitter=False -> raw; jitter=True -> rng.uniform(0, raw)
    raise NotImplementedError


class CircuitBreaker:
    def __init__(self, clock: FakeClock, fail_threshold: int = 3,
                 cooldown: float = 30.0, success_threshold: int = 2):
        # TODO(you): store config; state="CLOSED"; counters; opened_at
        raise NotImplementedError

    def call(self, fn: Callable[[], object]) -> object:
        # TODO(you):
        #   if OPEN: if cooldown elapsed -> HALF_OPEN (reset success count);
        #            else raise CircuitOpenError (do NOT call fn).
        #   run fn(); on exception:
        #       HALF_OPEN -> trip OPEN; CLOSED -> count, trip at threshold; re-raise.
        #   on success:
        #       HALF_OPEN -> count successes, CLOSED at success_threshold;
        #       CLOSED -> reset failure count. return result.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_backoff(attempt, base, cap, jitter, rng) -> float:
    raw = min(cap, base * (2 ** attempt))
    return rng.uniform(0, raw) if jitter else raw


class _RefBreaker:
    def __init__(self, clock, fail_threshold=3, cooldown=30.0,
                 success_threshold=2):
        self.clock = clock
        self.fail_threshold = fail_threshold
        self.cooldown = cooldown
        self.success_threshold = success_threshold
        self.state = "CLOSED"
        self._fails = 0
        self._succ = 0
        self._opened_at = 0.0
        self.trips = 0

    def _trip(self):
        self.state = "OPEN"
        self._opened_at = self.clock.now()
        self._fails = 0
        self._succ = 0
        self.trips += 1

    def call(self, fn):
        if self.state == "OPEN":
            if self.clock.now() - self._opened_at >= self.cooldown:
                self.state = "HALF_OPEN"
                self._succ = 0
            else:
                raise CircuitOpenError("circuit OPEN")
        try:
            result = fn()
        except Exception:
            if self.state == "HALF_OPEN":
                self._trip()
            else:
                self._fails += 1
                if self._fails >= self.fail_threshold:
                    self._trip()
            raise
        if self.state == "HALF_OPEN":
            self._succ += 1
            if self._succ >= self.success_threshold:
                self.state = "CLOSED"
                self._fails = 0
        else:
            self._fails = 0
        return result


class _Flaky:
    def __init__(self, plan):
        self._plan = list(plan)
        self._i = 0
        self.calls = 0

    def call(self):
        self.calls += 1
        fail = self._plan[self._i] if self._i < len(self._plan) else False
        self._i += 1
        if fail:
            raise ConnectionError("dep failed")
        return "ok"


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    rng = random.Random(7)

    # Backoff: no jitter deterministic & capped; jitter within [0, raw].
    assert _ref_backoff(3, 1.0, 30.0, jitter=False, rng=rng) == 8.0
    assert _ref_backoff(10, 1.0, 30.0, jitter=False, rng=rng) == 30.0  # capped
    samples = [_ref_backoff(3, 1.0, 30.0, jitter=True, rng=rng)
               for _ in range(500)]
    assert all(0.0 <= s <= 8.0 for s in samples)
    assert len(set(samples)) > 450                     # spread out (not a spike)

    clock = FakeClock()
    cb = _RefBreaker(clock, fail_threshold=3, cooldown=30.0, success_threshold=2)

    # 3 failures -> OPEN.
    dep = _Flaky([True, True, True])
    for _ in range(3):
        try:
            cb.call(dep.call)
        except ConnectionError:
            pass
    assert cb.state == "OPEN" and cb.trips == 1

    # OPEN fails fast without calling the dependency.
    before = dep.calls
    fast = False
    try:
        cb.call(dep.call)
    except CircuitOpenError:
        fast = True
    assert fast and dep.calls == before

    # Cooldown -> HALF_OPEN -> CLOSED after 2 successes.
    clock.advance(30.0)
    good = _Flaky([False, False])
    assert cb.call(good.call) == "ok" and cb.state == "HALF_OPEN"
    assert cb.call(good.call) == "ok" and cb.state == "CLOSED"

    # A failed probe in HALF_OPEN re-opens.
    cb2 = _RefBreaker(clock, fail_threshold=1, cooldown=10.0)
    bad = _Flaky([True])
    try:
        cb2.call(bad.call)
    except ConnectionError:
        pass
    assert cb2.state == "OPEN"
    clock.advance(10.0)
    still = _Flaky([True])
    try:
        cb2.call(still.call)         # probe fails
    except ConnectionError:
        pass
    assert cb2.state == "OPEN" and cb2.trips == 2

    print("All tests passed.")


if __name__ == "__main__":
    tests()
