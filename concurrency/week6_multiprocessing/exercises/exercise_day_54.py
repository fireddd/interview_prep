"""
Exercise -- Day 54: Process Pools
=================================

Python provides two APIs for distributing CPU-bound work across processes:

  1. multiprocessing.Pool  (classic)
     - pool.map / pool.imap_unordered  -- ordered list vs lazy unordered iterator
  2. concurrent.futures.ProcessPoolExecutor  (modern)
     - executor.submit -> Future, as_completed() -> results as they finish

Key concept -- chunksize: groups N tasks into a single IPC message,
cutting overhead when you have many small tasks.

Instructions
------------
1. Answer the quiz questions, then check the answers below.
2. Fill in the three exercise skeletons (search for TODO).
3. Compare with the reference solutions and run:  python exercise_day_38.py
"""

import math
import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ SECTION
# ============================================================================

QUIZ = """
Q1: What does Pool.map(func, iterable) return?
    A) A list of Future objects
    B) An ordered list of results matching the input order
    C) An unordered set of results
    D) A generator that lazily yields results

Q2: How does Pool.imap_unordered differ from Pool.imap?
    A) imap_unordered returns results in the order tasks finish, not input order
    B) imap_unordered skips tasks that raise exceptions
    C) imap_unordered uses threads instead of processes
    D) imap_unordered automatically retries failed tasks

Q3: Which statement about ProcessPoolExecutor.map() is TRUE?
    A) It returns a list immediately with all results computed
    B) It returns Future objects that you must call .result() on
    C) It returns an iterator that yields results in submission order
    D) It raises an exception if any worker is idle

Q4: What happens when you increase chunksize from 1 to 100 for 10,000
    tiny tasks distributed across a pool of 4 workers?
    A) Each worker receives exactly 2,500 tasks regardless of chunksize
    B) IPC overhead drops because fewer messages are sent between processes
    C) Workers can no longer raise exceptions
    D) The pool silently switches from processes to threads

Q5: Which is the BEST way to handle results as soon as any worker finishes?
    A) Pool.map with chunksize=1
    B) Pool.apply followed by pool.join
    C) ProcessPoolExecutor.submit + as_completed
    D) Pool.starmap with chunksize equal to the list length
"""

QUIZ_ANSWERS = """
Q1: B -- Pool.map returns an ordered list matching the input iterable.
Q2: A -- imap_unordered yields results in completion order, not input order.
Q3: C -- executor.map returns an iterator yielding results in submission order.
Q4: B -- Fewer IPC messages are sent (100 vs 10,000), reducing overhead.
Q5: C -- submit + as_completed yields futures in completion order.
"""

# ============================================================================
# HELPERS
# ============================================================================

def is_prime(n):
    """Return True if n is prime."""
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


def heavy_square(x):
    """Return x squared after burning some CPU cycles."""
    for _ in range(1000):
        math.sqrt(x)
    return x * x


# ============================================================================
# EXERCISE 1 -- Pool.map with chunksize tuning
# ============================================================================
# Requirements:
#   - Use multiprocessing.Pool (4 workers) and pool.map to test each integer
#     in `numbers` for primality via is_prime.
#   - Pass `chunksize` through to pool.map.
#   - Return the ordered list of booleans.
# ============================================================================

def exercise_1_pool_map_chunksize(numbers, chunksize=1):
    pass  # TODO: implement using multiprocessing.Pool and pool.map


# ============================================================================
# EXERCISE 2 -- Pool.imap_unordered for streaming results
# ============================================================================
# Requirements:
#   - Use multiprocessing.Pool (4 workers) and pool.imap_unordered to apply
#     heavy_square to each integer in `numbers`.
#   - Collect results into a sorted list (ascending) before returning.
# ============================================================================

def exercise_2_imap_unordered(numbers):
    pass  # TODO: implement using Pool.imap_unordered


# ============================================================================
# EXERCISE 3 -- ProcessPoolExecutor with as_completed
# ============================================================================
# Requirements:
#   - Accept a dict mapping labels (str) to integers.
#   - Use ProcessPoolExecutor (max_workers=4) and submit + as_completed to
#     check each integer for primality.
#   - Return a dict mapping each label to its boolean result.
# Hint: map Future -> label so you can reconstruct the label on completion.
# ============================================================================

def exercise_3_executor_as_completed(label_to_number):
    pass  # TODO: implement using ProcessPoolExecutor + as_completed


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(numbers, chunksize=1):
    """Pool.map with configurable chunksize."""
    with multiprocessing.Pool(processes=4) as pool:
        return pool.map(is_prime, numbers, chunksize=chunksize)


def solution_2(numbers):
    """Pool.imap_unordered, then sort."""
    with multiprocessing.Pool(processes=4) as pool:
        results = list(pool.imap_unordered(heavy_square, numbers))
    results.sort()
    return results


def solution_3(label_to_number):
    """ProcessPoolExecutor.submit + as_completed."""
    results = {}
    with ProcessPoolExecutor(max_workers=4) as executor:
        future_to_label = {
            executor.submit(is_prime, num): label
            for label, num in label_to_number.items()
        }
        for future in as_completed(future_to_label):
            label = future_to_label[future]
            results[label] = future.result()
    return results


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":

    # --- Solution 1: Pool.map with chunksize ---
    print("=" * 60)
    print("Solution 1: Pool.map with chunksize tuning")
    print("=" * 60)
    test_numbers = list(range(2, 502))
    for cs in (1, 10, 50, 250):
        t0 = time.perf_counter()
        mask = solution_1(test_numbers, chunksize=cs)
        dt = time.perf_counter() - t0
        print(f"  chunksize={cs:<4}  primes: {sum(mask)}  time: {dt:.4f}s")
    primes_found = [n for n, ok in zip(test_numbers, mask) if ok]
    print(f"  First 10 primes: {primes_found[:10]}\n")

    # --- Solution 2: imap_unordered ---
    print("=" * 60)
    print("Solution 2: Pool.imap_unordered (sorted output)")
    print("=" * 60)
    nums = [9, 3, 7, 1, 5, 2, 8, 4, 6, 10]
    t0 = time.perf_counter()
    squared = solution_2(nums)
    dt = time.perf_counter() - t0
    print(f"  Input:          {nums}")
    print(f"  Sorted squares: {squared}")
    print(f"  Time: {dt:.4f}s\n")

    # --- Solution 3: ProcessPoolExecutor + as_completed ---
    print("=" * 60)
    print("Solution 3: ProcessPoolExecutor + as_completed")
    print("=" * 60)
    candidates = {
        "small_prime": 17, "composite": 100, "large_prime": 104729,
        "even": 42, "mersenne": 8191, "one": 1,
    }
    t0 = time.perf_counter()
    results = solution_3(candidates)
    dt = time.perf_counter() - t0
    for label, val in sorted(results.items()):
        status = "PRIME" if val else "not prime"
        print(f"  {label:>14}: {candidates[label]:>7} -> {status}")
    print(f"  Time: {dt:.4f}s\n")

    print("All solutions completed successfully.")
