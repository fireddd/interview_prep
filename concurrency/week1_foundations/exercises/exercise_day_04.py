"""
Exercise -- Day 4: CPU Caches, Cache Lines, False Sharing
==========================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_04.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the typical cache line size on modern x86 CPUs?
    A) 16 bytes
    B) 32 bytes
    C) 64 bytes
    D) 128 bytes

Q2: In the MESI protocol, what state is a cache line in when exactly one
    core has modified it and it differs from main memory?
    A) Exclusive
    B) Modified
    C) Shared
    D) Invalid

Q3: What is the primary cause of false sharing?
    A) Two threads reading the same variable simultaneously
    B) Two threads writing to different variables that happen to live on
       the same cache line
    C) Using locks that are too coarse-grained
    D) A thread accessing memory that has been freed

Q4: What is the most common fix for false sharing?
    A) Using a mutex around every memory access
    B) Padding data so each thread's variable occupies its own cache line
    C) Disabling CPU caching via OS calls
    D) Switching from threads to processes

Q5: Approximately how much faster is an L1 cache hit compared to a DRAM
    (main memory) access?
    A) 2x faster
    B) 10x faster
    C) 50-100x faster
    D) 1000x faster

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  64 bytes is the standard cache line size on x86 (Intel/AMD).
Q2 = B  Modified = dirty line owned by one core, not yet written back.
Q3 = B  Different variables on the same cache line cause invisible
        coherence traffic between cores even though there is no logical
        sharing.
Q4 = B  Padding (or aligning) each variable to a 64-byte boundary
        eliminates false sharing by giving each its own cache line.
Q5 = C  L1 ~1 ns vs DRAM ~50-100 ns, so roughly 50-100x faster.
"""

import multiprocessing
import ctypes
import time
import threading
import array
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Measure false sharing with multiprocessing.Array
# =============================================================================
def exercise_1_false_sharing():
    """
    TODO:
    Create a multiprocessing shared Array of 64 C longs (ctypes.c_long).
    - "Adjacent" test: spawn 4 processes that each increment arr[i]
      (indices 0, 1, 2, 3) in a tight loop (1_000_000 times).
      These adjacent indices sit on the same cache line -> false sharing.
    - "Padded" test: use indices 0, 16, 32, 48 instead (each 16 longs
      apart = 128 bytes apart at 8 bytes/long, i.e. two 64-byte cache
      lines apart), so each process writes to its own cache line.
    - Time both and print the ratio.

    Return: dict {"adjacent_ms": float, "padded_ms": float, "ratio": float}
    """
    pass


# =============================================================================
# EXERCISE 2: Show read-sharing is cheap vs write-sharing
# =============================================================================
def exercise_2_read_vs_write_sharing():
    """
    TODO:
    Use a shared multiprocessing.Value or Array.
    - "Read-only" test: spawn 4 processes that each READ a shared value
      1_000_000 times (just load it into a local variable).
    - "Write-heavy" test: spawn 4 processes that each WRITE (increment)
      a shared value 1_000_000 times.
    - Time both.  Read-sharing should be significantly faster because
      the cache line stays in Shared state (no invalidation traffic).

    Return: dict {"read_ms": float, "write_ms": float, "ratio": float}
    """
    pass


# =============================================================================
# EXERCISE 3: Sequential vs random access pattern speed difference
# =============================================================================
def exercise_3_sequential_vs_random():
    """
    TODO:
    Create a large list (e.g., 1_000_000 integers).
    - "Sequential" test: iterate through the list in order, summing values.
    - "Random" test: access the same number of elements but at random
      indices (pre-generate a shuffled index list so the shuffle time
      is not measured).
    - Time both.  Sequential should be faster due to spatial locality
      (prefetcher brings in adjacent cache lines).
    - Run each test multiple times and average.

    Return: dict {"sequential_ms": float, "random_ms": float, "ratio": float}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _worker_increment(arr, index, count):
    """Helper: increment arr[index] count times."""
    for _ in range(count):
        arr[index] += 1


def _worker_read(arr, index, count):
    """Helper: read arr[index] count times."""
    total = 0
    for _ in range(count):
        total += arr[index]


def _worker_write(arr, index, count):
    """Helper: write to arr[index] count times."""
    for _ in range(count):
        arr[index] = arr[index] + 1


def solution_1_false_sharing():
    ITERS = 500_000
    NUM_PROCS = 4

    # --- Adjacent (false sharing) ---
    adj_arr = multiprocessing.Array(ctypes.c_long, 64, lock=False)
    procs = []
    t0 = time.perf_counter()
    for i in range(NUM_PROCS):
        p = multiprocessing.Process(target=_worker_increment,
                                    args=(adj_arr, i, ITERS))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    adjacent_ms = (time.perf_counter() - t0) * 1000

    # --- Padded (no false sharing) ---
    pad_arr = multiprocessing.Array(ctypes.c_long, 64, lock=False)
    procs = []
    t0 = time.perf_counter()
    for i in range(NUM_PROCS):
        idx = i * 16  # 16 longs * 8 bytes = 128 bytes apart (>= 1 cache line)
        p = multiprocessing.Process(target=_worker_increment,
                                    args=(pad_arr, idx, ITERS))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    padded_ms = (time.perf_counter() - t0) * 1000

    ratio = adjacent_ms / padded_ms if padded_ms > 0 else 0

    result = {
        "adjacent_ms": round(adjacent_ms, 1),
        "padded_ms": round(padded_ms, 1),
        "ratio": round(ratio, 2),
    }
    print(f"[Solution 1] False sharing benchmark:")
    print(f"  Adjacent (false sharing):  {adjacent_ms:.1f} ms")
    print(f"  Padded (no false sharing): {padded_ms:.1f} ms")
    print(f"  Ratio: {ratio:.2f}x")
    print(f"  --> Adjacent is slower due to cache line bouncing between cores.")
    print(f"  Note: In Python/multiprocessing the effect may be modest due to")
    print(f"  interpreter overhead dominating. In C this ratio can be 5-10x.")
    return result


def solution_2_read_vs_write_sharing():
    ITERS = 500_000
    NUM_PROCS = 4

    arr = multiprocessing.Array(ctypes.c_long, 64, lock=False)
    arr[0] = 42

    # --- Read-only test ---
    procs = []
    t0 = time.perf_counter()
    for i in range(NUM_PROCS):
        p = multiprocessing.Process(target=_worker_read,
                                    args=(arr, 0, ITERS))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    read_ms = (time.perf_counter() - t0) * 1000

    # --- Write-heavy test ---
    write_arr = multiprocessing.Array(ctypes.c_long, 64, lock=False)
    procs = []
    t0 = time.perf_counter()
    for i in range(NUM_PROCS):
        p = multiprocessing.Process(target=_worker_write,
                                    args=(write_arr, 0, ITERS))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    write_ms = (time.perf_counter() - t0) * 1000

    ratio = write_ms / read_ms if read_ms > 0 else 0

    result = {
        "read_ms": round(read_ms, 1),
        "write_ms": round(write_ms, 1),
        "ratio": round(ratio, 2),
    }
    print(f"[Solution 2] Read-sharing vs Write-sharing:")
    print(f"  Read-only (Shared state):   {read_ms:.1f} ms")
    print(f"  Write-heavy (Modified/Invalid): {write_ms:.1f} ms")
    print(f"  Write/Read ratio: {ratio:.2f}x")
    print(f"  --> Reads can share a cache line across cores (S state).")
    print(f"  --> Writes force invalidation traffic (M->I transitions).")
    return result


def solution_3_sequential_vs_random():
    import random

    SIZE = 1_000_000
    TRIALS = 3

    data = list(range(SIZE))
    random_indices = list(range(SIZE))
    random.shuffle(random_indices)

    # --- Sequential ---
    seq_times = []
    for _ in range(TRIALS):
        t0 = time.perf_counter()
        total = 0
        for i in range(SIZE):
            total += data[i]
        seq_times.append((time.perf_counter() - t0) * 1000)
    seq_ms = sum(seq_times) / len(seq_times)

    # --- Random ---
    rand_times = []
    for _ in range(TRIALS):
        t0 = time.perf_counter()
        total = 0
        for i in random_indices:
            total += data[i]
        rand_times.append((time.perf_counter() - t0) * 1000)
    rand_ms = sum(rand_times) / len(rand_times)

    ratio = rand_ms / seq_ms if seq_ms > 0 else 0

    result = {
        "sequential_ms": round(seq_ms, 1),
        "random_ms": round(rand_ms, 1),
        "ratio": round(ratio, 2),
    }
    print(f"[Solution 3] Sequential vs Random access:")
    print(f"  Sequential: {seq_ms:.1f} ms (avg of {TRIALS} trials)")
    print(f"  Random:     {rand_ms:.1f} ms (avg of {TRIALS} trials)")
    print(f"  Random/Sequential ratio: {ratio:.2f}x")
    print(f"  --> Sequential access benefits from spatial locality:")
    print(f"      prefetcher loads adjacent cache lines speculatively.")
    print(f"  --> Random access causes frequent cache misses.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 4 Exercises -- CPU Caches, Cache Lines, False Sharing")
    print("=" * 60)

    print("\n--- Solution 1: False Sharing ---")
    solution_1_false_sharing()

    print("\n--- Solution 2: Read vs Write Sharing ---")
    solution_2_read_vs_write_sharing()

    print("\n--- Solution 3: Sequential vs Random Access ---")
    solution_3_sequential_vs_random()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
