"""
Exercise -- Day 29: Threads vs Processes -- Quantitative Decision Making
=========================================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_54.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: An 8-core machine runs CPU-bound work.  What is the expected speedup
    with 1 process × 8 threads in Python (with the GIL)?
    A) ~8x
    B) ~4x
    C) ~1x (or worse)
    D) ~2x

Q2: Why is a process context switch more expensive than a thread switch?
    A) Processes use more CPU instructions
    B) Process switches require TLB flush and cause cache misses
    C) The OS doesn't support fast process switching
    D) Thread switches skip register saving

Q3: Per Amdahl's Law, if 20% of your code is serial, what is the maximum
    possible speedup with infinite workers?
    A) 20x
    B) 10x
    C) 5x
    D) 2x

Q4: Each Python process uses approximately how much memory for the
    interpreter alone?
    A) ~100 KB
    B) ~1 MB
    C) ~30-50 MB
    D) ~500 MB

Q5: For I/O-bound work with 500 concurrent connections, which approach
    uses the LEAST memory?
    A) 500 threads (one per connection)
    B) 500 processes (one per connection)
    C) asyncio (one thread, many coroutines)
    D) 500 threads + 500 processes

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  The GIL serializes CPU work; threads get ~1x speedup for CPU.
Q2 = B  TLB flush + cold caches make process switches 10-100x slower.
Q3 = C  1 / 0.20 = 5x maximum speedup.
Q4 = C  Python interpreter + standard imports ≈ 30-50 MB per process.
Q5 = C  asyncio uses 1 thread for all 500 connections; coroutines are ~KB.
"""

import threading
import multiprocessing
import time
import math
import os
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Measure and compare thread vs process creation time
# =============================================================================
def exercise_1_creation_overhead():
    """
    TODO:
    Measure the time to create and join:
      - 50 threads (each does nothing)
      - 50 processes (each does nothing)
    Run each measurement 3 times and report the average.

    Return: dict {"thread_ms": float, "process_ms": float, "ratio": float}
    where ratio = process_ms / thread_ms.
    """
    pass


# =============================================================================
# EXERCISE 2: Find the optimal thread count for mixed workloads
# =============================================================================
def exercise_2_optimal_thread_count():
    """
    TODO:
    A task does 10ms of I/O (sleep) followed by 5ms of CPU work (math).
    Run 32 of these tasks with varying thread counts: 1, 2, 4, 8, 16, 32, 64.
    For each thread count, measure the total wall-clock time.

    Return: list of (thread_count, elapsed_seconds) tuples, sorted by
    thread_count.

    Note which thread count gives the best throughput and explain why in
    a comment.
    """
    pass


# =============================================================================
# EXERCISE 3: Verify Amdahl's Law empirically
# =============================================================================
def exercise_3_amdahls_law():
    """
    TODO:
    Create a workload where:
      - 20% of the work is serial (must run single-threaded)
      - 80% of the work is parallelizable (can run on N processes)

    Implementation:
      - serial_work(): compute math.factorial(10000) once (serial portion)
      - parallel_work(n): compute sum of math.sin(i) for i in range(n)
        (parallelizable, split across workers)

    Measure total time for worker counts: 1, 2, 4, 8.
    Compare actual speedup vs Amdahl's predicted speedup.

    Return: list of (workers, actual_speedup, predicted_speedup) tuples.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _noop_thread():
    pass


def _noop_process():
    pass


def solution_1_creation_overhead():
    thread_times = []
    process_times = []

    for _ in range(3):
        # Threads
        t0 = time.perf_counter()
        threads = [threading.Thread(target=_noop_thread) for _ in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        thread_times.append(time.perf_counter() - t0)

        # Processes
        t0 = time.perf_counter()
        procs = [multiprocessing.Process(target=_noop_process) for _ in range(50)]
        for p in procs:
            p.start()
        for p in procs:
            p.join()
        process_times.append(time.perf_counter() - t0)

    thread_ms = sum(thread_times) / len(thread_times) * 1000
    process_ms = sum(process_times) / len(process_times) * 1000
    ratio = process_ms / thread_ms if thread_ms > 0 else float('inf')

    result = {"thread_ms": thread_ms, "process_ms": process_ms, "ratio": ratio}
    print(f"[Solution 1] Creation overhead (50 workers):")
    print(f"  Threads:   {thread_ms:.1f} ms")
    print(f"  Processes: {process_ms:.1f} ms")
    print(f"  Ratio:     {ratio:.0f}x slower for processes")
    return result


def _mixed_task(_):
    time.sleep(0.01)  # 10ms I/O
    total = 0.0
    for i in range(20_000):
        total += math.sin(i)
    return total


def solution_2_optimal_thread_count():
    num_tasks = 32
    thread_counts = [1, 2, 4, 8, 16, 32, 64]
    results = []

    for n in thread_counts:
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n) as pool:
            list(pool.map(_mixed_task, range(num_tasks)))
        elapsed = time.perf_counter() - t0
        results.append((n, elapsed))

    print(f"[Solution 2] Optimal thread count for mixed workload ({num_tasks} tasks):")
    best_n, best_time = min(results, key=lambda x: x[1])
    for n, t in results:
        marker = " <-- best" if n == best_n else ""
        print(f"  {n:>3} threads: {t:.3f}s{marker}")
    print(f"  Optimal: {best_n} threads")
    # The optimal is typically around 2× the CPU count for mixed workloads,
    # because threads spend ~2/3 of their time in I/O (10ms) vs 1/3 in CPU
    # (5ms), so you want enough threads to keep the CPU busy during I/O waits.
    return results


def _parallel_chunk(n):
    total = 0.0
    for i in range(n):
        total += math.sin(i)
    return total


def solution_3_amdahls_law():
    serial_iterations = 300_000
    parallel_iterations = 1_200_000

    # Measure serial portion
    t0 = time.perf_counter()
    total = 0.0
    for i in range(serial_iterations):
        total += math.sin(i)
    serial_time = time.perf_counter() - t0

    # Measure parallel portion (single worker)
    t0 = time.perf_counter()
    _parallel_chunk(parallel_iterations)
    parallel_time_1 = time.perf_counter() - t0

    total_time_1 = serial_time + parallel_time_1
    P = parallel_time_1 / total_time_1  # actual parallel fraction

    worker_counts = [1, 2, 4, 8]
    results = []

    for n in worker_counts:
        t0 = time.perf_counter()
        # Serial part
        s = 0.0
        for i in range(serial_iterations):
            s += math.sin(i)

        # Parallel part
        chunk = parallel_iterations // n
        if n == 1:
            _parallel_chunk(parallel_iterations)
        else:
            with ProcessPoolExecutor(max_workers=n) as pool:
                list(pool.map(_parallel_chunk, [chunk] * n))

        elapsed = time.perf_counter() - t0
        actual_speedup = total_time_1 / elapsed
        predicted = 1 / ((1 - P) + P / n)
        results.append((n, actual_speedup, predicted))

    print(f"[Solution 3] Amdahl's Law verification (P={P:.2f}):")
    print(f"  {'Workers':<10} {'Actual':>10} {'Predicted':>10} {'Match':>10}")
    print(f"  {'-'*10} {'-'*10} {'-'*10} {'-'*10}")
    for n, actual, predicted in results:
        match = "✓" if abs(actual - predicted) / predicted < 0.3 else "~"
        print(f"  {n:<10} {actual:>9.2f}x {predicted:>9.2f}x {match:>10}")

    return results


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 54 Exercises -- Threads vs Processes Quantitative")
    print("=" * 60)

    print("\n--- Solution 1: Creation Overhead ---")
    solution_1_creation_overhead()

    print("\n--- Solution 2: Optimal Thread Count ---")
    solution_2_optimal_thread_count()

    print("\n--- Solution 3: Amdahl's Law ---")
    solution_3_amdahls_law()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
