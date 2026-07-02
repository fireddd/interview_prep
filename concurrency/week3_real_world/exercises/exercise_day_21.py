"""
Exercise -- Day 21: Rate Limiter
=================================
Rate limiters control how frequently an action can be performed. They are
essential in APIs, web scrapers, and any system that must respect throughput
constraints. Building a thread-safe rate limiter exercises locks, timing,
and coordination between many concurrent callers.

QUIZ (5 MCQs)
-------------
Q1: In a token-bucket rate limiter, what happens when a request arrives
    and the bucket is empty?
    a) The request is silently dropped
    b) The request must wait or be denied
    c) A new bucket is created
    d) The bucket size doubles

Q2: What is the main advantage of a sliding-window rate limiter over a
    fixed-window one?
    a) It uses less memory
    b) It avoids the burst-at-boundary problem
    c) It is lock-free
    d) It does not need timestamps

Q3: When multiple threads call acquire() on a rate limiter simultaneously,
    which primitive best protects the internal state?
    a) A global interpreter lock alone
    b) A threading.Lock or threading.Condition
    c) A bare try/except
    d) An asyncio.Lock

Q4: In a token-bucket algorithm, tokens are added at a fixed rate. If the
    bucket capacity is 10 and refill rate is 2 tokens/sec, how many tokens
    are available after 3 seconds of inactivity starting from 0?
    a) 2
    b) 6
    c) 10
    d) 3

Q5: Why is time.monotonic() preferred over time.time() inside a rate limiter?
    a) It returns integers instead of floats
    b) It is immune to system clock adjustments
    c) It is faster to call
    d) It works across processes

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=b, Q5=b
"""

import threading
import time
from collections import deque

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: TokenBucketRateLimiter
# ---------------------------------------------------------------------------
# Implement a token-bucket rate limiter.
#
# - __init__(self, capacity, refill_rate):
#       capacity    -- max tokens the bucket can hold
#       refill_rate -- tokens added per second
#       The bucket starts full.
#
# - acquire(self, timeout=None) -> bool:
#       Try to take one token. If a token is available, consume it and
#       return True. If not, wait up to `timeout` seconds for a token
#       (None means do not wait at all). Return False if timed out.
#
# Hints:
#   - Use a threading.Condition so waiting threads can be notified.
#   - Lazily refill tokens based on elapsed time since last refill.
#   - Clamp tokens to capacity after refill.
# ---------------------------------------------------------------------------

class TokenBucketRateLimiter:
    def __init__(self, capacity: int, refill_rate: float):
        # TODO: initialize fields and synchronization primitives
        pass

    def _refill(self):
        """Add tokens based on elapsed time. Call while holding the lock."""
        # TODO: compute elapsed time, add tokens, clamp to capacity
        pass

    def acquire(self, timeout=None) -> bool:
        # TODO: refill, try to consume a token, optionally wait
        pass


# ---------------------------------------------------------------------------
# Exercise 2: SlidingWindowRateLimiter
# ---------------------------------------------------------------------------
# Implement a sliding-window rate limiter.
#
# - __init__(self, max_requests, window_seconds):
#       max_requests   -- how many requests are allowed in the window
#       window_seconds -- length of the sliding window in seconds
#
# - acquire(self) -> bool:
#       Record the current timestamp. Discard timestamps older than the
#       window. If the count of remaining timestamps is within the limit,
#       allow the request (return True). Otherwise deny it (return False).
#
# Hints:
#   - Use a collections.deque to store timestamps.
#   - Protect with a Lock.
# ---------------------------------------------------------------------------

class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float):
        # TODO: initialize fields
        pass

    def acquire(self) -> bool:
        # TODO: purge old timestamps, decide allow/deny, record if allowed
        pass


# ---------------------------------------------------------------------------
# Exercise 3: Test with 20 threads
# ---------------------------------------------------------------------------
# Write a function that spawns 20 threads, each trying to acquire the
# rate limiter 5 times (100 total attempts). Count how many succeed and
# how many are denied. Print the results.
#
# Use the TokenBucketRateLimiter with capacity=5, refill_rate=10.
# Each thread should call acquire(timeout=0.2) and tally results.
# ---------------------------------------------------------------------------

def stress_test():
    # TODO: create limiter, counters, threads, run, print results
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class TokenBucketRateLimiterSolution:
    def __init__(self, capacity: int, refill_rate: float):
        self.capacity = capacity
        self.tokens = float(capacity)
        self.refill_rate = refill_rate
        self._lock = threading.Condition(threading.Lock())
        self._last_refill = time.monotonic()

    def _refill(self):
        now = time.monotonic()
        elapsed = now - self._last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self._last_refill = now

    def acquire(self, timeout=None) -> bool:
        with self._lock:
            self._refill()
            if self.tokens >= 1.0:
                self.tokens -= 1.0
                return True
            if timeout is None:
                return False
            deadline = time.monotonic() + timeout
            while self.tokens < 1.0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._lock.wait(timeout=remaining)
                self._refill()
            self.tokens -= 1.0
            return True


class SlidingWindowRateLimiterSolution:
    def __init__(self, max_requests: int, window_seconds: float):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._timestamps = deque()
        self._lock = threading.Lock()

    def acquire(self) -> bool:
        with self._lock:
            now = time.monotonic()
            cutoff = now - self.window_seconds
            while self._timestamps and self._timestamps[0] <= cutoff:
                self._timestamps.popleft()
            if len(self._timestamps) < self.max_requests:
                self._timestamps.append(now)
                return True
            return False


def stress_test_solution():
    limiter = TokenBucketRateLimiterSolution(capacity=5, refill_rate=10)
    allowed = 0
    denied = 0
    counter_lock = threading.Lock()

    def worker():
        nonlocal allowed, denied
        local_ok = 0
        local_no = 0
        for _ in range(5):
            if limiter.acquire(timeout=0.2):
                local_ok += 1
            else:
                local_no += 1
            time.sleep(0.01)
        with counter_lock:
            allowed += local_ok
            denied += local_no

    threads = [threading.Thread(target=worker) for _ in range(20)]
    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - start

    print(f"Stress test complete in {elapsed:.2f}s")
    print(f"  Total attempts : 100")
    print(f"  Allowed         : {allowed}")
    print(f"  Denied          : {denied}")


def demo_sliding_window():
    limiter = SlidingWindowRateLimiterSolution(max_requests=3, window_seconds=0.5)
    results = []
    for i in range(6):
        ok = limiter.acquire()
        results.append(("allowed" if ok else "denied"))
        time.sleep(0.1)
    print(f"Sliding window results: {results}")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 17: Rate Limiter")
    print("=" * 60)

    print("\n-- Token Bucket stress test (20 threads, 100 attempts) --")
    stress_test_solution()

    print("\n-- Sliding Window demo --")
    demo_sliding_window()

    print("\nDone. Now implement the TODO classes above!")
