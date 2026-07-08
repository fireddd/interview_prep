"""
=============================================================================
Day 87 — Thread-Safe Rate Limiter (Concurrent Machine Coding Round)
=============================================================================

Asked (in various forms) at: Uber, Confluent, Stripe, and HFT firms (order-rate
throttles). Usual phrasing: "implement a thread-safe rate limiter — token bucket
and/or sliding window — allow(key) returns True/False; make it correct under
concurrent callers." The single most important interview point: WITHOUT a lock,
two threads can both observe an available token and BOTH proceed, over-admitting
past the limit. The whole exercise is closing that check-then-act race.

This is a 90-minute concurrency machine-coding round. Marks are for: correctness
under contention (never over-admit), zero data races on per-key state, a clean
common interface for multiple algorithms, and — crucially — a DETERMINISTIC test
via an injectable clock so the allowed-count is exactly known.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build two rate limiters behind one interface:
  1. TokenBucket(capacity, refill_rate): a bucket holds up to `capacity` tokens
     and refills `refill_rate` tokens per second (continuously). allow() consumes
     one token if available.
  2. SlidingWindowLog(limit, window_seconds): allow at most `limit` requests in
     any trailing `window_seconds`; keep a log of recent timestamps and evict
     ones older than the window.
Both are PER-KEY (each key — user id, API key, IP — gets its own independent
limiter) and both compute time against an INJECTABLE clock so tests are exact.
allow(key) -> bool. Concurrent allow() calls must never admit more than the
limit permits.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. A common RateLimiter interface: allow(key) -> bool.
2. TokenBucket(capacity, refill_rate, clock): starts full; refills lazily based
   on elapsed time on each allow(); consumes 1 token when allowed. Tokens never
   exceed capacity.
3. SlidingWindowLog(limit, window_seconds, clock): admit iff the count of
   timestamps within the trailing window is < limit; record the timestamp on
   admit; evict expired timestamps.
4. Per-key isolation: exhausting key "A" never affects key "B".
5. Injectable clock: a Clock object with now() -> float; a FakeClock lets tests
   fix and advance time so the admitted count is exactly determined.
6. Thread-safe: all state mutation for a key is under a lock so concurrent
   allow() calls cannot over-admit.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS (the heart of the problem)
-----------------------------------------------------------------------------
What is shared, its invariant, and the primitive guarding it:

- Per-key limiter state (TokenBucket: _tokens + _last_refill; SlidingWindowLog:
  the timestamp deque). INVARIANT: the check "is there capacity?" and the act
  "consume it / record it" are ONE atomic step, so the total admitted within any
  window never exceeds the limit. GUARDED BY: a per-key threading.Lock. The read
  (compute tokens / count in window) and the write (decrement / append) happen
  under the SAME lock hold — this is the check-then-act critical section that,
  left unlocked, lets two threads both admit on the last token.

- The registry mapping key -> limiter. INVARIANT: exactly one limiter object per
  key, even if two threads first touch the same new key simultaneously (no two
  limiters created for one key, else each would admit `limit`). GUARDED BY: a
  registry-level threading.Lock around the get-or-create.

Why per-key locks (not one global lock)? Different keys are independent, so
per-key locks let requests for different users proceed in parallel; a single
global lock would serialize the entire service. The registry lock is held only
for the brief get-or-create, never while running the limiter logic.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library `threading` only.
- Time MUST come from an injected clock (never call time.time() directly inside
  the limiter) so tests are deterministic: under a fixed FakeClock the allowed
  count is exactly the capacity, provably, regardless of thread interleaving.
- Deterministic under `python3 file.py`: assert only FINAL invariants after
  joining every thread. No correctness depends on sleep durations.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask before coding)
-----------------------------------------------------------------------------
- Fixed window vs sliding? (We do a sliding-window LOG — exact, no boundary
  burst; fixed-window is the cheaper live extension.)
- Should token bucket allow bursts up to capacity? (Yes — that's the point of a
  bucket; sustained rate is refill_rate, burst is capacity.)
- Blocking or non-blocking? (Non-blocking allow() returning bool. A blocking
  acquire() that waits for a token is a separate feature.)
- One limiter per process or per key? (Per key — the registry hands out an
  independent limiter per key.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: with C threads hammering allow() on the same key
  under a fixed clock, EXACTLY `capacity` (or `limit`) are admitted — never more.
- No data races: check-then-act (has-capacity -> consume) is under one lock hold;
  registry get-or-create is atomic (one limiter per key).
- No deadlock: locks are leaf-level (no nested lock ordering issues); each held
  briefly with `with`.
- Determinism: injectable clock; asserts are on exact counts, not timing.
- Class design: interface + TokenBucket + SlidingWindowLog + per-key registry,
  each single-responsibility; adding a variant needs no interface change.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Clock / FakeClock   — now() -> float; FakeClock is set/advanced by the test.
  RateLimiter         — abstract: allow(key) -> bool.
  TokenBucket         — per-key {_tokens, _last_refill} + Lock; lazy refill.
  SlidingWindowLog    — per-key deque of timestamps + Lock; evict + count.
  KeyedRateLimiter    — registry: key -> limiter via a factory, get-or-create
                        under a registry Lock; delegates allow(key).

Synchronization strategy & why:
  Per-key Lock around the full check-then-act — the ONLY way to stop two threads
  both admitting on the last unit. Compute available capacity and consume it
  without releasing the lock in between.
  Registry Lock around get-or-create — guarantees a single limiter per key so
  concurrent first-touchers don't each build a limiter (which would double the
  effective limit).
  Injected clock — removes wall-clock nondeterminism: with the clock FIXED, the
  bucket never refills mid-test, so exactly `capacity` admits succeed no matter
  how the threads interleave; advancing the clock deterministically refills.

TIME BUDGET (90 min):
  10 read/clarify + design (interface, clock injection, per-key registry)
  20 TokenBucket: lazy refill + atomic consume under lock
  20 SlidingWindowLog: evict + count + append under lock
  15 KeyedRateLimiter registry (atomic get-or-create) + per-key isolation
  15 main(): C threads under fixed clock -> exactly capacity; refill on advance
  10 fixed-window / leaky-bucket live extension behind the same interface
=============================================================================
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from typing import Callable, Deque, Dict


# --- Clock abstraction (injectable for deterministic tests) ------------------

class Clock(ABC):
    @abstractmethod
    def now(self) -> float:
        ...


class SystemClock(Clock):
    """Production clock: monotonic wall time."""

    def now(self) -> float:
        return time.monotonic()


class FakeClock(Clock):
    """Test clock: time only moves when the test moves it.

    Reads under a lock so a background thread reading now() while the test
    advances it never sees a torn value. Tests hold time FIXED to make the
    admitted count exact.
    """

    def __init__(self, start: float = 0.0) -> None:
        self._t = start
        self._lock = threading.Lock()

    def now(self) -> float:
        with self._lock:
            return self._t

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._t += seconds

    def set(self, value: float) -> None:
        with self._lock:
            self._t = value


# --- Common interface -------------------------------------------------------

class RateLimiter(ABC):
    @abstractmethod
    def allow(self) -> bool:
        """Return True and consume capacity if permitted, else False."""
        ...


# --- Token bucket -----------------------------------------------------------

class TokenBucket(RateLimiter):
    """Bucket of up to `capacity` tokens, refilling `refill_rate`/sec.

    allow() lazily refills based on elapsed time, then consumes one token if
    available. Starts FULL (burst allowance = capacity).
    """

    def __init__(self, capacity: float, refill_rate: float, clock: Clock) -> None:
        if capacity <= 0 or refill_rate < 0:
            raise ValueError("capacity>0 and refill_rate>=0 required")
        self._capacity = float(capacity)
        self._rate = float(refill_rate)
        self._clock = clock
        # _tokens + _last_refill: the bucket state. INVARIANT: 0 <= _tokens <=
        # capacity; check-available and consume happen atomically so two threads
        # can't both spend the last token. GUARDED BY: _lock.
        self._tokens = float(capacity)
        self._last_refill = clock.now()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:  # refill + check + consume are ONE atomic step
            now = self._clock.now()
            elapsed = now - self._last_refill
            if elapsed > 0:
                self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
                self._last_refill = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False


# --- Sliding window log -----------------------------------------------------

class SlidingWindowLog(RateLimiter):
    """Admit iff fewer than `limit` requests occurred in the trailing window.

    Keeps a deque of admit-timestamps; evicts those older than the window; the
    exact sliding count avoids the fixed-window boundary-burst problem.
    """

    def __init__(self, limit: int, window_seconds: float, clock: Clock) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit>0 and window_seconds>0 required")
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        # _log: timestamps of admitted requests within the window. INVARIANT:
        # after eviction, len(_log) <= limit; evict+count+append are atomic so
        # concurrent callers can't both admit past the limit. GUARDED BY: _lock.
        self._log: Deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:  # evict + count + record are ONE atomic step
            now = self._clock.now()
            cutoff = now - self._window
            while self._log and self._log[0] <= cutoff:
                self._log.popleft()
            if len(self._log) < self._limit:
                self._log.append(now)
                return True
            return False


# --- Fixed window counter (live extension; same interface) ------------------

class FixedWindowCounter(RateLimiter):
    """Live extension: cheaper approximate limiter. Counts requests within the
    current fixed window [k*window, (k+1)*window); resets on window rollover.
    Same allow() interface — no caller change. Cheaper (O(1) memory) but allows
    up to 2*limit across a window boundary (the tradeoff vs. the sliding log)."""

    def __init__(self, limit: int, window_seconds: float, clock: Clock) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit>0 and window_seconds>0 required")
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        # _count within _window_start's window. GUARDED BY: _lock.
        self._window_start = self._window_of(clock.now())
        self._count = 0
        self._lock = threading.Lock()

    def _window_of(self, now: float) -> float:
        return (now // self._window) * self._window

    def allow(self) -> bool:
        with self._lock:
            w = self._window_of(self._clock.now())
            if w != self._window_start:  # rolled into a new window: reset
                self._window_start = w
                self._count = 0
            if self._count < self._limit:
                self._count += 1
                return True
            return False


# --- Per-key registry -------------------------------------------------------

class KeyedRateLimiter:
    """Hands out one independent limiter PER KEY via a factory.

    get-or-create is atomic so two threads first touching the same key don't
    each build a limiter (which would double the effective limit for that key).
    """

    def __init__(self, factory: Callable[[], RateLimiter]) -> None:
        self._factory = factory
        # _limiters: key -> its limiter. INVARIANT: at most one limiter object
        # per key ever exists. GUARDED BY: _registry_lock (held only for the
        # brief get-or-create, never during allow()).
        self._limiters: Dict[str, RateLimiter] = {}
        self._registry_lock = threading.Lock()

    def _get(self, key: str) -> RateLimiter:
        with self._registry_lock:
            limiter = self._limiters.get(key)
            if limiter is None:
                limiter = self._factory()
                self._limiters[key] = limiter
            return limiter

    def allow(self, key: str) -> bool:
        # Registry lock is released before running the (per-key-locked) limiter,
        # so different keys never serialize against each other.
        return self._get(key).allow()


# --- Demo -------------------------------------------------------------------

def _hammer(fn: Callable[[], bool], attempts: int, sink: list, sink_lock: threading.Lock) -> None:
    """Call fn() `attempts` times; append each boolean under a lock so the test
    can count admits exactly on final state."""
    local = [fn() for _ in range(attempts)]
    with sink_lock:
        sink.extend(local)


def main() -> None:
    sink_lock = threading.Lock()

    # ---- 1) Token bucket: fixed clock => EXACTLY capacity admitted ---------
    # With the clock frozen, the bucket never refills mid-test, so no matter how
    # the threads interleave, exactly `capacity` allow() calls can return True.
    clock = FakeClock(start=1000.0)
    CAP = 100
    bucket = TokenBucket(capacity=CAP, refill_rate=10.0, clock=clock)

    THREADS = 20
    ATTEMPTS = 50  # 20*50 = 1000 attempts contend for 100 tokens
    results: list = []
    ts = [threading.Thread(target=_hammer, args=(bucket.allow, ATTEMPTS, results, sink_lock))
          for _ in range(THREADS)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()

    admitted = sum(results)
    # INVARIANT: never over-admit. Under a frozen clock it is EXACTLY capacity.
    assert admitted == CAP, f"expected exactly {CAP} admitted, got {admitted}"
    assert len(results) == THREADS * ATTEMPTS
    print(f"[ok] token bucket: {admitted}/{THREADS*ATTEMPTS} admitted == capacity {CAP} (no over-admit under contention)")

    # ---- 2) Advancing the clock refills deterministically -----------------
    # Bucket is empty. Advance 5s at 10 tok/s => exactly 50 tokens refill.
    clock.advance(5.0)
    refill_results: list = []
    ts = [threading.Thread(target=_hammer, args=(bucket.allow, 20, refill_results, sink_lock))
          for _ in range(10)]  # 200 attempts for 50 refilled tokens
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    refilled_admits = sum(refill_results)
    assert refilled_admits == 50, f"expected 50 after 5s refill, got {refilled_admits}"
    print(f"[ok] token bucket: advancing clock 5s @10/s refilled exactly {refilled_admits} tokens")

    # ---- 3) Sliding window log: fixed clock => EXACTLY limit ---------------
    clock2 = FakeClock(start=0.0)
    LIMIT = 60
    window = SlidingWindowLog(limit=LIMIT, window_seconds=1.0, clock=clock2)
    win_results: list = []
    ts = [threading.Thread(target=_hammer, args=(window.allow, 40, win_results, sink_lock))
          for _ in range(15)]  # 600 attempts for a limit of 60 in-window
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    win_admitted = sum(win_results)
    assert win_admitted == LIMIT, f"expected exactly {LIMIT}, got {win_admitted}"
    print(f"[ok] sliding window: exactly {win_admitted} admitted == limit {LIMIT} in-window")

    # After the window fully passes, all slots free up again (deterministic).
    clock2.advance(1.001)
    next_admitted = sum(window.allow() for _ in range(LIMIT + 5))
    assert next_admitted == LIMIT, f"expected {LIMIT} in the new window, got {next_admitted}"
    print(f"[ok] sliding window: after window elapses, exactly {LIMIT} admitted again")

    # ---- 4) Per-key isolation --------------------------------------------
    clock3 = FakeClock(start=0.0)
    keyed = KeyedRateLimiter(factory=lambda: TokenBucket(capacity=5, refill_rate=1.0, clock=clock3))
    # Exhaust key "alice"; "bob" must be unaffected.
    alice_sink: list = []
    bob_sink: list = []
    ta = [threading.Thread(target=_hammer, args=(lambda: keyed.allow("alice"), 10, alice_sink, sink_lock))
          for _ in range(4)]
    tb = [threading.Thread(target=_hammer, args=(lambda: keyed.allow("bob"), 10, bob_sink, sink_lock))
          for _ in range(4)]
    for t in ta + tb:
        t.start()
    for t in ta + tb:
        t.join()
    assert sum(alice_sink) == 5, f"alice: expected 5, got {sum(alice_sink)}"
    assert sum(bob_sink) == 5, f"bob: expected 5, got {sum(bob_sink)}"
    print("[ok] per-key isolation: each key admitted exactly its own capacity (5)")

    # ---- 5) Fixed-window extension behind the same interface --------------
    clock4 = FakeClock(start=0.0)
    fixed: RateLimiter = FixedWindowCounter(limit=30, window_seconds=1.0, clock=clock4)
    fw_results: list = []
    ts = [threading.Thread(target=_hammer, args=(fixed.allow, 20, fw_results, sink_lock))
          for _ in range(10)]  # 200 attempts for a limit of 30 in this window
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(fw_results) == 30, f"fixed window: expected 30, got {sum(fw_results)}"
    print("[ok] fixed-window extension: exactly 30 admitted, same interface")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The ONE bug every interviewer probes: check-then-act. "See a token, then
#   consume it" must be a single atomic step under one lock hold. Split them and
#   two threads both read tokens==1, both consume, and you admit 2 on the last
#   token — over-admission. The lock IS the correctness argument.
# - Per-key locks, not a global one: independent keys proceed in parallel; a
#   global lock would serialize the whole service. The registry lock is held only
#   for the brief get-or-create so different keys never contend on it.
# - Get-or-create must be atomic. If two threads first-touch a new key and each
#   builds a limiter, the key silently gets double its limit. One registry lock
#   around the dict get-or-create fixes it (or dict.setdefault as a shortcut).
# - Inject the clock. Never call time.time() inside the limiter. A FakeClock held
#   FIXED makes the admitted count EXACTLY the capacity regardless of scheduling,
#   so the concurrency test is deterministic; advancing it refills by an exact,
#   computable amount. This is how you test rate limiters without flaky sleeps.
# - One interface, many algorithms: token bucket (burst + sustained rate),
#   sliding-window log (exact, more memory), fixed-window counter (O(1), allows a
#   boundary burst). Swapping the factory changes policy with zero caller change.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Token bucket — the token-bucket algorithm and its
#   burst/refill behavior —
#   https://en.wikipedia.org/wiki/Token_bucket
# - Stripe: Scaling your API with rate limiters — token-bucket vs. sliding-
#   window in a real production system —
#   https://stripe.com/blog/rate-limiters
# - Python docs: Lock objects — why concurrent callers need a lock around
#   bucket state —
#   https://docs.python.org/3/library/threading.html#lock-objects
# =============================================================================
