"""
Exercise -- Day 39: Low-Latency Patterns
==========================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_61.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: A system uses 4 KB pages and has a TLB with 1024 entries.
    If it switches to 2 MB huge pages, how much memory can the TLB cover?
    A) 4 MB (same as before, huge pages don't help TLB coverage)
    B) 1 GB (1024 entries * 2 MB per entry / 2 because of overhead)
    C) 2 GB (1024 entries * 2 MB per entry)
    D) 512 MB

Q2: When is a spin lock preferred over a blocking (OS) lock?
    A) When the critical section is very long (many milliseconds)
    B) When threads are expected to hold the lock for a very short time
       (nanoseconds to low microseconds) and context switches are too costly
    C) When there are hundreds of threads contending for the lock
    D) When the system has a single CPU core

Q3: On a NUMA system, what happens when a thread accesses memory that
    belongs to a remote NUMA node?
    A) The access fails with a segfault
    B) The access works but takes 1.5-3x longer due to inter-node
       interconnect latency
    C) The OS transparently migrates the page to local memory
    D) The thread is automatically rescheduled to the correct node

Q4: What is the main benefit of CPU pinning (setting thread affinity)?
    A) It makes the thread run at a higher priority
    B) It prevents the OS from migrating the thread between cores,
       preserving cache warmth and reducing TLB misses
    C) It allocates more memory to the thread
    D) It disables interrupts for that core

Q5: What causes a TLB shootdown?
    A) A process allocates new memory with malloc
    B) A page table entry is modified (e.g., munmap, page permission change)
       and other cores must invalidate their stale TLB entries via IPI
    C) A cache line is evicted from L1
    D) The CPU branch predictor makes a wrong prediction

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  1024 entries * 2 MB = 2 GB.  With 4 KB pages the same TLB only
        covers 1024 * 4 KB = 4 MB.  Huge pages improve TLB coverage by
        512x in this scenario.
Q2 = B  Spin locks avoid the overhead of sleeping/waking threads.  They
        waste CPU cycles, so they're only worthwhile when hold times are
        extremely short (< a few microseconds).
Q3 = B  NUMA remote access works transparently but the cross-node
        interconnect (QPI/UPI) adds 50-100+ ns of latency.
Q4 = B  Pinning keeps a thread on one core so L1/L2 cache and TLB stay
        warm.  Migration to another core means cold caches.
Q5 = B  When a page table entry changes, all cores that might have cached
        the old TLB entry must be notified via Inter-Processor Interrupt
        (IPI) to invalidate it.  This is expensive and called a "shootdown."
"""

import threading
import time
import sys
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement a spin lock and benchmark vs threading.Lock
# =============================================================================
def exercise_1_spinlock_benchmark():
    """
    TODO:
    Implement a simple spin lock class with acquire() and release() methods:
    - Use a threading.Event or a simple boolean + busy-wait loop.
    - acquire(): spin (busy-wait) until the lock is free, then take it.
    - release(): mark the lock as free.
    (Hint: you can use a list [False] as an atomic-ish flag under the GIL.)

    Benchmark:
    - Spawn 4 threads, each incrementing a shared counter 100_000 times.
    - Time it with your spin lock vs threading.Lock.
    - Report both times.

    Return: dict {"spinlock_ms": float, "mutex_ms": float,
                  "counter_spin": int, "counter_mutex": int}
    """
    pass


# =============================================================================
# EXERCISE 2: Calculate TLB coverage for different page sizes
# =============================================================================
def exercise_2_tlb_coverage():
    """
    TODO:
    Write a function that calculates TLB coverage for different configurations:
    - Given a number of TLB entries and a page size, compute total coverage.
    - Calculate for:
        * 1024 TLB entries, 4 KB pages
        * 1024 TLB entries, 2 MB pages (huge pages)
        * 1024 TLB entries, 1 GB pages (giant pages)
        * 512 TLB entries, 4 KB pages (smaller TLB, e.g., data TLB)
    - Express results in human-readable form (KB, MB, GB).
    - Also compute: for a 1 GB working set, how many TLB misses would
      occur in the worst case for each page size?  (working_set / page_size)

    Return: list of dicts, each with keys:
        {"entries": int, "page_size_label": str, "coverage": str,
         "tlb_misses_for_1gb": int}
    """
    pass


# =============================================================================
# EXERCISE 3: Demonstrate cache warming effect on access latency
# =============================================================================
def exercise_3_cache_warming():
    """
    TODO:
    Demonstrate that accessing data the second time is faster than the first:
    - Create a large data structure (e.g., list of 1_000_000 dicts or objects).
    - "Cold" run: time a full scan/sum over the data (first access).
    - "Warm" run: immediately time the same scan again (data is now in cache).
    - "Cold again" run: create NEW data of same size (evicts old from cache),
      then time a scan of the original data (which was evicted).
    - Compare cold vs warm times.

    Return: dict {"cold_ms": float, "warm_ms": float, "cold_again_ms": float,
                  "warmup_speedup": float}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_spinlock_benchmark():
    class SpinLock:
        """Simple spin lock using a list as an atomic flag under the GIL."""
        def __init__(self):
            self._locked = [False]

        def acquire(self):
            while True:
                if not self._locked[0]:
                    self._locked[0] = True
                    return
                # Spin -- in real code you'd add a pause/yield hint

        def release(self):
            self._locked[0] = False

    ITERS = 100_000
    NUM_THREADS = 4

    # --- Spin lock benchmark ---
    spin = SpinLock()
    counter_spin = [0]

    def work_spin():
        for _ in range(ITERS):
            spin.acquire()
            counter_spin[0] += 1
            spin.release()

    threads = [threading.Thread(target=work_spin) for _ in range(NUM_THREADS)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    spinlock_ms = (time.perf_counter() - t0) * 1000

    # --- threading.Lock benchmark ---
    mutex = threading.Lock()
    counter_mutex = [0]

    def work_mutex():
        for _ in range(ITERS):
            with mutex:
                counter_mutex[0] += 1

    threads = [threading.Thread(target=work_mutex) for _ in range(NUM_THREADS)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    mutex_ms = (time.perf_counter() - t0) * 1000

    result = {
        "spinlock_ms": round(spinlock_ms, 1),
        "mutex_ms": round(mutex_ms, 1),
        "counter_spin": counter_spin[0],
        "counter_mutex": counter_mutex[0],
    }
    expected = NUM_THREADS * ITERS
    print(f"[Solution 1] Spin Lock vs threading.Lock:")
    print(f"  Spin lock:  {spinlock_ms:.1f} ms  counter={counter_spin[0]} (expected {expected})")
    print(f"  Mutex lock: {mutex_ms:.1f} ms  counter={counter_mutex[0]} (expected {expected})")
    print(f"  Note: In Python, the GIL makes our naive spin lock 'work' but it")
    print(f"  wastes CPU cycles.  threading.Lock is implemented in C and is")
    print(f"  much more efficient because it can release the GIL while waiting.")
    print(f"  In low-latency C/C++ code, spin locks beat mutexes when hold times")
    print(f"  are < 1 microsecond.")
    return result


def solution_2_tlb_coverage():
    configs = [
        (1024, 4 * 1024, "4 KB"),
        (1024, 2 * 1024 * 1024, "2 MB"),
        (1024, 1 * 1024 * 1024 * 1024, "1 GB"),
        (512, 4 * 1024, "4 KB"),
    ]

    ONE_GB = 1024 * 1024 * 1024
    results = []

    print(f"[Solution 2] TLB Coverage Calculations:")
    print(f"  {'Entries':>8} | {'Page Size':>10} | {'Coverage':>12} | {'TLB misses for 1 GB':>20}")
    print(f"  {'-'*8}-+-{'-'*10}-+-{'-'*12}-+-{'-'*20}")

    for entries, page_size, label in configs:
        coverage_bytes = entries * page_size
        tlb_misses = ONE_GB // page_size

        # Format coverage
        if coverage_bytes >= ONE_GB:
            coverage_str = f"{coverage_bytes / ONE_GB:.0f} GB"
        elif coverage_bytes >= 1024 * 1024:
            coverage_str = f"{coverage_bytes / (1024 * 1024):.0f} MB"
        elif coverage_bytes >= 1024:
            coverage_str = f"{coverage_bytes / 1024:.0f} KB"
        else:
            coverage_str = f"{coverage_bytes} B"

        row = {
            "entries": entries,
            "page_size_label": label,
            "coverage": coverage_str,
            "tlb_misses_for_1gb": tlb_misses,
        }
        results.append(row)
        print(f"  {entries:>8} | {label:>10} | {coverage_str:>12} | {tlb_misses:>20,}")

    print(f"\n  Key insight: 2 MB huge pages give 512x better TLB coverage than 4 KB.")
    print(f"  For a 1 GB working set, 4 KB pages need 262,144 TLB entries (way more")
    print(f"  than available), while 2 MB pages need only 512 (fits in most TLBs).")
    return results


def solution_3_cache_warming():
    SIZE = 500_000

    # Build original data
    data = [{"idx": i, "value": i * 3.14} for i in range(SIZE)]

    # --- Cold run (first access) ---
    t0 = time.perf_counter()
    total = sum(d["value"] for d in data)
    cold_ms = (time.perf_counter() - t0) * 1000

    # --- Warm run (data in cache) ---
    t0 = time.perf_counter()
    total = sum(d["value"] for d in data)
    warm_ms = (time.perf_counter() - t0) * 1000

    # --- Evict by creating and scanning new data ---
    eviction_data = [{"idx": i, "value": i * 2.71} for i in range(SIZE)]
    _ = sum(d["value"] for d in eviction_data)  # fill cache with new data

    # --- Cold again (original data evicted) ---
    t0 = time.perf_counter()
    total = sum(d["value"] for d in data)
    cold_again_ms = (time.perf_counter() - t0) * 1000

    speedup = cold_ms / warm_ms if warm_ms > 0 else 0

    result = {
        "cold_ms": round(cold_ms, 1),
        "warm_ms": round(warm_ms, 1),
        "cold_again_ms": round(cold_again_ms, 1),
        "warmup_speedup": round(speedup, 2),
    }
    print(f"[Solution 3] Cache Warming Effect:")
    print(f"  Cold run (first access):   {cold_ms:.1f} ms")
    print(f"  Warm run (data in cache):  {warm_ms:.1f} ms")
    print(f"  Cold again (after eviction): {cold_again_ms:.1f} ms")
    print(f"  Warm-up speedup: {speedup:.2f}x")
    print(f"  --> Second access is faster because data is in CPU cache.")
    print(f"  --> After eviction (new data displaces old), latency increases")
    print(f"      back toward cold levels.  This is why cache warming matters")
    print(f"      in low-latency systems: pre-touch data before the hot path.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 61 Exercises -- Low-Latency Patterns")
    print("=" * 60)

    print("\n--- Solution 1: Spin Lock Benchmark ---")
    solution_1_spinlock_benchmark()

    print("\n--- Solution 2: TLB Coverage ---")
    solution_2_tlb_coverage()

    print("\n--- Solution 3: Cache Warming ---")
    solution_3_cache_warming()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
