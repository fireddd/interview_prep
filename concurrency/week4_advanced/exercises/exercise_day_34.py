"""
Exercise -- Day 34: concurrent.futures Advanced
================================================

The concurrent.futures module offers more than basic submit/map.
Advanced patterns let you attach callbacks to futures, process results
as they arrive with as_completed(), cancel unneeded work, and switch
between threads and processes with almost no code changes.

This file contains:
  1. A 5-question multiple-choice quiz
  2. Four hands-on exercises (with starter code)
  3. Full solutions at the bottom

---------------------------------------------------------------------
QUIZ -- 5 Multiple Choice Questions
---------------------------------------------------------------------

Q1: When you attach a callback via Future.add_done_callback(fn), when
    is fn called?
    a) Immediately when add_done_callback is invoked
    b) When the future completes (or immediately if already done)
    c) Only if the future raises an exception
    d) Only after you call future.result()

Q2: What does concurrent.futures.as_completed(futures) return?
    a) Futures sorted by submission order
    b) An iterator yielding futures as each one finishes
    c) A list of all results at once
    d) A dictionary mapping futures to results

Q3: What happens when you call future.cancel() on a future that is
    already running?
    a) The running thread is killed immediately
    b) It always returns True and stops the task
    c) It returns False -- running futures cannot be cancelled
    d) It raises a CancelledError inside the running thread

Q4: Why would you choose ProcessPoolExecutor over ThreadPoolExecutor
    for CPU-bound work?
    a) Processes share the GIL and thus run faster
    b) Each process has its own GIL, achieving true parallelism
    c) ProcessPoolExecutor uses less memory than threads
    d) ProcessPoolExecutor supports callbacks but threads do not

Q5: If a future's callback raises an exception, what happens?
    a) The exception propagates to the main thread
    b) The executor shuts down immediately
    c) The exception is silently swallowed (logged in some impls)
    d) The future's result is replaced with the callback exception

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=b, Q5=c
"""

import time
import math
import threading
from concurrent.futures import (

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

    ThreadPoolExecutor,
    ProcessPoolExecutor,
    as_completed,
    Future,
    wait,
    FIRST_COMPLETED,
)
from typing import List, Dict


# ---------------------------------------------------------------------------
# Helper functions used by the exercises
# ---------------------------------------------------------------------------

def slow_square(n: int) -> int:
    """Simulate a slow I/O-bound computation."""
    time.sleep(0.1)
    return n * n


def cpu_is_prime(n: int) -> bool:
    """CPU-bound primality test (trial division)."""
    if n < 2:
        return False
    if n < 4:
        return True
    if n % 2 == 0 or n % 3 == 0:
        return False
    i = 5
    while i * i <= n:
        if n % i == 0 or n % (i + 2) == 0:
            return False
        i += 6
    return True


# ===================================================================
# EXERCISE 1: Future Callbacks
# ===================================================================
# Submit several tasks to a ThreadPoolExecutor and attach a callback
# to each future that records the result into a shared list.
#
# Requirements:
#   - Submit slow_square(n) for n in range(1, 6)
#   - Attach a callback that appends (n, result) to `collected`
#   - After all futures finish, return `collected` sorted by n
#   - The callback must be thread-safe (use a lock)
# ===================================================================

def exercise_callbacks() -> List[tuple]:
    collected: List[tuple] = []
    # TODO: create a lock, submit tasks, attach callbacks, wait, return sorted
    return sorted(collected)


# ===================================================================
# EXERCISE 2: as_completed Pattern
# ===================================================================
# Use as_completed() to process results in the order they finish
# rather than submission order.
#
# Requirements:
#   - Submit slow_square(n) for n in [5, 3, 1, 4, 2] (varied delay)
#   - Use as_completed() to collect results
#   - Return a list of results in completion order
# ===================================================================

def exercise_as_completed() -> List[int]:
    results: List[int] = []
    # TODO: submit tasks, iterate with as_completed, collect results
    return results


# ===================================================================
# EXERCISE 3: First-completed with Cancellation
# ===================================================================
# Submit several slow tasks and keep only the first result. Cancel
# all remaining futures to avoid wasted work.
#
# Requirements:
#   - Submit slow_square(n) for n in range(1, 6)
#   - Use wait(fs, return_when=FIRST_COMPLETED) to get the first done
#   - Cancel every future in the not_done set
#   - Return (first_result, num_cancelled) where num_cancelled is
#     the count of futures where cancel() returned True
# ===================================================================

def exercise_first_completed() -> tuple:
    # TODO: submit tasks, wait for first, cancel rest, return tuple
    pass


# ===================================================================
# EXERCISE 4: ProcessPool for CPU Work
# ===================================================================
# Use ProcessPoolExecutor to test primality of large numbers in
# parallel, taking advantage of multiple CPU cores.
#
# Requirements:
#   - Accept a list of integers
#   - Use ProcessPoolExecutor with max_workers=4
#   - Return a dict mapping each number to True/False
#   - Use executor.map() for simplicity
# ===================================================================

def exercise_process_pool(numbers: List[int]) -> Dict[int, bool]:
    # TODO: use ProcessPoolExecutor and cpu_is_prime
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_callbacks() -> List[tuple]:
    """Solution for Exercise 1."""
    collected: List[tuple] = []
    lock = threading.Lock()

    def on_done(n: int, future: Future):
        result = future.result()
        with lock:
            collected.append((n, result))

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = []
        for n in range(1, 6):
            f = pool.submit(slow_square, n)
            f.add_done_callback(lambda fut, num=n: on_done(num, fut))
            futures.append(f)
        # Executor __exit__ waits for all futures
    return sorted(collected)


def solution_as_completed() -> List[int]:
    """Solution for Exercise 2."""
    results: List[int] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        future_map = {}
        for n in [5, 3, 1, 4, 2]:
            f = pool.submit(slow_square, n)
            future_map[f] = n
        for f in as_completed(future_map):
            results.append(f.result())
    return results


def solution_first_completed() -> tuple:
    """Solution for Exercise 3."""
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(slow_square, n): n for n in range(1, 6)}
        done, not_done = wait(futures, return_when=FIRST_COMPLETED)

        first_future = done.pop()
        first_result = first_future.result()

        num_cancelled = sum(1 for f in not_done if f.cancel())
        # Wait for any non-cancelled futures to finish cleanly
        for f in not_done:
            if not f.cancelled():
                try:
                    f.result()
                except Exception:
                    pass
    return (first_result, num_cancelled)


def solution_process_pool(numbers: List[int]) -> Dict[int, bool]:
    """Solution for Exercise 4."""
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = pool.map(cpu_is_prime, numbers)
    return dict(zip(numbers, results))


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("Exercise 1: Future Callbacks")
    print("=" * 60)
    result = solution_callbacks()
    expected = [(1, 1), (2, 4), (3, 9), (4, 16), (5, 25)]
    assert result == expected, f"Expected {expected}, got {result}"
    print(f"Collected via callbacks: {result}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 2: as_completed Pattern")
    print("=" * 60)
    result = solution_as_completed()
    assert set(result) == {1, 4, 9, 16, 25}, f"Wrong values: {result}"
    assert len(result) == 5
    print(f"Results in completion order: {result}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 3: First-completed with Cancellation")
    print("=" * 60)
    first_result, num_cancelled = solution_first_completed()
    assert first_result in {1, 4, 9, 16, 25}, (
        f"Unexpected result: {first_result}"
    )
    print(f"First result: {first_result}, cancelled: {num_cancelled}")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 4: ProcessPool for CPU Work")
    print("=" * 60)
    test_numbers = [
        15485863,   # prime
        15485864,   # not prime
        32452843,   # prime
        32452844,   # not prime
        49979687,   # prime
    ]
    result = solution_process_pool(test_numbers)
    assert result[15485863] is True, "15485863 should be prime"
    assert result[15485864] is False, "15485864 should not be prime"
    assert result[32452843] is True, "32452843 should be prime"
    assert result[32452844] is False, "32452844 should not be prime"
    assert result[49979687] is True, "49979687 should be prime"
    for num, is_prime in result.items():
        label = "prime" if is_prime else "composite"
        print(f"  {num:>10} -> {label}")
    print("PASSED\n")

    print("All exercises verified successfully.")


if __name__ == "__main__":
    main()
