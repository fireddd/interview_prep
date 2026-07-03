"""
Machine Coding Exercise — Day 87: Thread-Safe Rate Limiter
Time limit: 90 minutes

Asked (in various forms) at: Uber, Confluent, Stripe, and HFT firms (order-rate
throttles). Usual phrasing: "implement a thread-safe rate limiter — token bucket
and sliding window — allow(key) returns True/False; make it correct under
concurrent callers." The core interview point: without a lock, two threads both
see an available token and both proceed, over-admitting past the limit.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build two limiters behind one interface:
  1. TokenBucket(capacity, refill_rate, clock): up to `capacity` tokens,
     refilling `refill_rate`/sec; allow() consumes one if available; starts full.
  2. SlidingWindowLog(limit, window_seconds, clock): admit iff fewer than `limit`
     requests occurred in the trailing window; log timestamps, evict expired.
Both are PER-KEY (a registry hands out an independent limiter per key) and both
read time from an INJECTABLE clock so tests are exact. allow(key) -> bool.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. Common RateLimiter interface: allow() -> bool.
2. TokenBucket: lazy refill from elapsed clock time; atomic consume; tokens
   never exceed capacity.
3. SlidingWindowLog: evict expired timestamps, admit iff count < limit, record.
4. Per-key isolation via a registry with an ATOMIC get-or-create.
5. Injectable clock (Clock.now()); a FakeClock the test fixes/advances.
6. Thread-safe: all per-key state mutation under a lock so concurrent allow()
   can't over-admit.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- The check ("is there capacity?") and the act ("consume/record") MUST be ONE
  atomic step under a per-key Lock. This is the whole point: unlocked, two
  threads both see the last token and both admit.
- The registry get-or-create must be atomic (one limiter object per key) or two
  first-touchers build two limiters and the key gets double its limit.
- Use PER-KEY locks (not one global lock) so different keys proceed in parallel;
  hold the registry lock only for the brief get-or-create.

-----------------------------------------------------------------------------
EXTENSION (after the core works)
-----------------------------------------------------------------------------
Add a FixedWindowCounter (O(1) memory: a count + current-window start, reset on
rollover) behind the SAME interface — no caller change. Note its tradeoff: it can
admit up to 2*limit across a window boundary, which the sliding log does not.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (under a fixed clock, EXACTLY capacity/limit admit —
never more) | no data races (check-then-act under one lock; registry get-or-
create atomic) | no deadlock (leaf locks, held briefly) | determinism (injected
clock; exact-count asserts, no timing) | class design (interface + bucket +
window + registry, each one concern; variant needs no interface change).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Concretely, what is the "check-then-act" race in allow(), and how does one
    lock hold around it prevent over-admission on the last token?
Q2. Why per-key locks instead of a single global lock, and what is the registry
    lock for?
Q3. What breaks if two threads first-touch the same NEW key and the get-or-create
    is not atomic?
Q4. Why inject a clock instead of calling time.time() inside the limiter — and
    how does a FIXED fake clock make the concurrency test deterministic?
Q5. Why does the token bucket read the clock and refill INSIDE the lock rather
    than before acquiring it?

--- ANSWERS ---
A1. allow() reads "tokens available?" then writes "consume one." Unlocked, two
    threads can both read tokens==1, both decide yes, both decrement — admitting
    two on one token. Holding one lock across the read AND the write makes the
    pair atomic: the second thread sees tokens==0 and is denied.
A2. Different keys are independent, so per-key locks let different users' requests
    run in parallel; a global lock serializes the whole service. The registry
    lock guards only the shared key->limiter dict during get-or-create and is
    released before the (per-key-locked) limiter logic runs.
A3. Both build a separate limiter for the key; each independently admits up to
    the limit, so the key effectively gets 2x its limit. An atomic get-or-create
    (registry lock, or dict.setdefault) guarantees exactly one limiter per key.
A4. Real wall-clock time makes the admitted count depend on how fast threads run
    (refill during the test) — flaky. A clock frozen for the test means the
    bucket never refills mid-run, so EXACTLY capacity admits succeed regardless
    of interleaving; advancing the clock refills by an exact, computable amount.
A5. The refill depends on elapsed time and mutates _tokens/_last_refill — shared
    state. Reading the clock and refilling must be inside the same lock hold as
    the consume, or two threads could refill/consume against a stale token count
    and over-admit. The lock covers refill + check + consume as one step.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from typing import Callable, Deque, Dict


class Clock(ABC):
    @abstractmethod
    def now(self) -> float:
        ...


class SystemClock(Clock):
    def now(self) -> float:
        return time.monotonic()


class FakeClock(Clock):
    def __init__(self, start: float = 0.0) -> None:
        self._t = start
        self._lock = threading.Lock()

    def now(self) -> float:
        with self._lock:
            return self._t

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._t += seconds


class RateLimiter(ABC):
    @abstractmethod
    def allow(self) -> bool:
        ...


class TokenBucket(RateLimiter):
    def __init__(self, capacity: float, refill_rate: float, clock: Clock) -> None:
        # TODO(you): store capacity/rate/clock; start full; _last_refill=now;
        # a Lock guarding _tokens + _last_refill.
        raise NotImplementedError

    def allow(self) -> bool:
        # TODO(you): under the lock — lazily refill from elapsed time (cap at
        # capacity), then consume 1 token if available; return bool.
        raise NotImplementedError


class SlidingWindowLog(RateLimiter):
    def __init__(self, limit: int, window_seconds: float, clock: Clock) -> None:
        # TODO(you): store limit/window/clock; a deque of timestamps; a Lock.
        raise NotImplementedError

    def allow(self) -> bool:
        # TODO(you): under the lock — evict timestamps <= now-window; if
        # len<limit append now and return True, else False.
        raise NotImplementedError


class KeyedRateLimiter:
    def __init__(self, factory: Callable[[], RateLimiter]) -> None:
        # TODO(you): store factory; key->limiter dict; a registry Lock.
        raise NotImplementedError

    def allow(self, key: str) -> bool:
        # TODO(you): atomic get-or-create limiter for key, then delegate allow().
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefTokenBucket(RateLimiter):
    def __init__(self, capacity, refill_rate, clock):
        if capacity <= 0 or refill_rate < 0:
            raise ValueError("capacity>0 and refill_rate>=0")
        self._capacity = float(capacity)
        self._rate = float(refill_rate)
        self._clock = clock
        self._tokens = float(capacity)   # guarded by _lock, 0<=_tokens<=capacity
        self._last = clock.now()         # guarded by _lock
        self._lock = threading.Lock()

    def allow(self):
        with self._lock:  # refill + check + consume: one atomic step
            now = self._clock.now()
            elapsed = now - self._last
            if elapsed > 0:
                self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
                self._last = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False


class _RefSlidingWindowLog(RateLimiter):
    def __init__(self, limit, window_seconds, clock):
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit>0 and window>0")
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        self._log: Deque[float] = deque()  # guarded by _lock, len<=limit
        self._lock = threading.Lock()

    def allow(self):
        with self._lock:  # evict + count + record: one atomic step
            now = self._clock.now()
            cutoff = now - self._window
            while self._log and self._log[0] <= cutoff:
                self._log.popleft()
            if len(self._log) < self._limit:
                self._log.append(now)
                return True
            return False


class _RefFixedWindowCounter(RateLimiter):
    """Extension: O(1) memory, same interface. Allows up to 2*limit across a
    boundary (the tradeoff vs. the sliding log)."""

    def __init__(self, limit, window_seconds, clock):
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        self._start = (clock.now() // self._window) * self._window  # guarded by _lock
        self._count = 0                                             # guarded by _lock
        self._lock = threading.Lock()

    def allow(self):
        with self._lock:
            w = (self._clock.now() // self._window) * self._window
            if w != self._start:
                self._start = w
                self._count = 0
            if self._count < self._limit:
                self._count += 1
                return True
            return False


class _RefKeyedRateLimiter:
    def __init__(self, factory):
        self._factory = factory
        self._limiters: Dict[str, RateLimiter] = {}  # guarded by _reg_lock
        self._reg_lock = threading.Lock()

    def _get(self, key):
        with self._reg_lock:  # atomic get-or-create: one limiter per key
            lim = self._limiters.get(key)
            if lim is None:
                lim = self._factory()
                self._limiters[key] = lim
            return lim

    def allow(self, key):
        return self._get(key).allow()  # registry lock released before limiter runs


# =============================================================================
# TESTS
# =============================================================================

def _hammer(fn, attempts, sink, sink_lock):
    local = [fn() for _ in range(attempts)]
    with sink_lock:
        sink.extend(local)


def tests() -> None:
    sink_lock = threading.Lock()

    # 1) Token bucket under a FROZEN clock => exactly capacity admitted.
    clock = FakeClock(0.0)
    CAP = 100
    bucket = _RefTokenBucket(CAP, 10.0, clock)
    res: list = []
    ts = [threading.Thread(target=_hammer, args=(bucket.allow, 50, res, sink_lock))
          for _ in range(20)]  # 1000 attempts for 100 tokens
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(res) == CAP, f"expected {CAP}, got {sum(res)}"
    assert len(res) == 1000

    # 2) Advance 5s @10/s => exactly 50 refilled.
    clock.advance(5.0)
    res2: list = []
    ts = [threading.Thread(target=_hammer, args=(bucket.allow, 20, res2, sink_lock))
          for _ in range(10)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(res2) == 50, f"expected 50 after refill, got {sum(res2)}"

    # 3) Sliding window under a frozen clock => exactly limit admitted.
    clock2 = FakeClock(0.0)
    LIMIT = 60
    win = _RefSlidingWindowLog(LIMIT, 1.0, clock2)
    res3: list = []
    ts = [threading.Thread(target=_hammer, args=(win.allow, 40, res3, sink_lock))
          for _ in range(15)]  # 600 attempts for a limit of 60
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(res3) == LIMIT, f"expected {LIMIT}, got {sum(res3)}"
    # After the full window passes, all slots free again.
    clock2.advance(1.001)
    assert sum(win.allow() for _ in range(LIMIT + 5)) == LIMIT

    # 4) Per-key isolation.
    clock3 = FakeClock(0.0)
    keyed = _RefKeyedRateLimiter(lambda: _RefTokenBucket(5, 1.0, clock3))
    a: list = []
    b: list = []
    ta = [threading.Thread(target=_hammer, args=(lambda: keyed.allow("alice"), 10, a, sink_lock))
          for _ in range(4)]
    tb = [threading.Thread(target=_hammer, args=(lambda: keyed.allow("bob"), 10, b, sink_lock))
          for _ in range(4)]
    for t in ta + tb:
        t.start()
    for t in ta + tb:
        t.join()
    assert sum(a) == 5, f"alice expected 5, got {sum(a)}"
    assert sum(b) == 5, f"bob expected 5, got {sum(b)}"

    # 5) Fixed-window extension, same interface.
    clock4 = FakeClock(0.0)
    fixed = _RefFixedWindowCounter(30, 1.0, clock4)
    res5: list = []
    ts = [threading.Thread(target=_hammer, args=(fixed.allow, 20, res5, sink_lock))
          for _ in range(10)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(res5) == 30, f"fixed window expected 30, got {sum(res5)}"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
