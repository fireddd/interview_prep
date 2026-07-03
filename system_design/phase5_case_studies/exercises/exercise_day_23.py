"""
Exercise — Day 23: Notification System (dedup + retry with backoff)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: a dispatcher that DEDUPS by idempotency key, then
delivers with RETRY + exponential BACKOFF, distinguishing TRANSIENT (retry) from
PERMANENT (don't retry) failures, and DEAD-LETTERS after max attempts. A flaky
provider stub and an injected clock keep it deterministic.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does an idempotency key buy you, and where does the duplicate come from?
Q2. Give the exponential backoff schedule for base=1s, factor=2, 4 attempts.
Q3. Why must you classify errors before retrying? Give one of each type.
Q4. Why one queue/worker pool PER channel instead of one shared pool?
Q5. Why add JITTER to backoff, and why might a deterministic demo omit it?

--- ANSWERS ---
A1. Dedup: the same logical notification requested twice (client retry, duplicate
    event, at-least-once queue redelivery) sends only ONCE. Check-and-set the key
    before sending; if present, skip.
A2. min(cap, base*factor**i) for i=0..3 => 1, 2, 4, 8 seconds.
A3. Retrying a PERMANENT failure (invalid email/phone) wastes attempts and never
    succeeds; only TRANSIENT failures (429 rate-limit, 5xx, timeout) should be
    retried. Classify first, then decide.
A4. Isolation: a slow or down provider on one channel (SMS) would otherwise tie
    up shared workers and stall the others (push/email). Per-channel pools
    contain the blast radius.
A5. Jitter randomizes retry timing so many clients failing at once don't retry in
    lockstep (thundering herd). A deterministic demo omits it to keep asserts
    reproducible; production adds it.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from enum import Enum
from typing import Callable, Dict, List


class Result(Enum):
    SENT = "sent"
    TRANSIENT = "transient"
    PERMANENT = "permanent"


def backoff_delays(base: float, attempts: int, factor: float = 2.0,
                   cap: float = 60.0) -> List[float]:
    """min(cap, base*factor**i) for i in range(attempts)."""
    # TODO(you)
    raise NotImplementedError


class FakeClock:
    def __init__(self, start: float = 0.0):
        raise NotImplementedError

    def now(self) -> float:
        raise NotImplementedError

    def advance(self, s: float) -> None:
        raise NotImplementedError


class Dispatcher:
    def __init__(self, provider: Callable[[str, int], "Result"], clock: "FakeClock",
                 max_attempts: int = 4, base_backoff: float = 1.0):
        # TODO(you): store provider, clock, backoff schedule, dedup set.
        raise NotImplementedError

    def dispatch(self, idem_key: str, payload: str) -> "Result":
        # TODO(you): dedup, then deliver with retry+backoff; classify failures.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_backoff(base: float, attempts: int, factor: float = 2.0,
                 cap: float = 60.0) -> List[float]:
    return [min(cap, base * (factor ** i)) for i in range(attempts)]


class _RefClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, s: float) -> None:
        self._t += s


class _RefDispatcher:
    def __init__(self, provider, clock, max_attempts=4, base_backoff=1.0):
        self._provider = provider
        self._clock = clock
        self._max = max_attempts
        self._backoff = _ref_backoff(base_backoff, max_attempts)
        self._dedup: Dict[str, float] = {}

    def dispatch(self, idem_key: str, payload: str) -> Result:
        if idem_key in self._dedup:
            return Result.SENT   # deduped: treat as already-sent, no re-send
        self._dedup[idem_key] = self._clock.now()
        for attempt in range(1, self._max + 1):
            res = self._provider(payload, attempt)
            if res == Result.SENT:
                return Result.SENT
            if res == Result.PERMANENT:
                return Result.PERMANENT
            if attempt < self._max:
                self._clock.advance(self._backoff[attempt - 1])
        return Result.TRANSIENT   # dead-letter after exhausting attempts


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    assert _ref_backoff(1.0, 4) == [1.0, 2.0, 4.0, 8.0]
    assert _ref_backoff(1.0, 6, cap=10.0) == [1, 2, 4, 8, 10, 10]

    # dedup: provider called only once across duplicate dispatches
    calls = {"n": 0}

    def once(_p, _a):
        calls["n"] += 1
        return Result.SENT

    clock = _RefClock()
    d = _RefDispatcher(once, clock)
    assert d.dispatch("k1", "hi") == Result.SENT
    assert d.dispatch("k1", "hi") == Result.SENT   # deduped
    assert calls["n"] == 1

    # retry + backoff: fail twice, then succeed at attempt 3; clock advanced 1+2
    def flaky(_p, attempt):
        return Result.SENT if attempt >= 3 else Result.TRANSIENT

    clock2 = _RefClock()
    d2 = _RefDispatcher(flaky, clock2, max_attempts=5, base_backoff=1.0)
    assert d2.dispatch("k2", "x") == Result.SENT
    assert clock2.now() == 3.0

    # permanent failure: exactly one attempt, no retry
    pcalls = {"n": 0}

    def permanent(_p, _a):
        pcalls["n"] += 1
        return Result.PERMANENT

    d3 = _RefDispatcher(permanent, _RefClock(), max_attempts=5)
    assert d3.dispatch("k3", "x") == Result.PERMANENT
    assert pcalls["n"] == 1

    # dead-letter after max attempts
    d4 = _RefDispatcher(lambda _p, _a: Result.TRANSIENT, _RefClock(),
                        max_attempts=4, base_backoff=1.0)
    assert d4.dispatch("k4", "x") == Result.TRANSIENT


if __name__ == "__main__":
    tests()
    print("All tests passed.")
