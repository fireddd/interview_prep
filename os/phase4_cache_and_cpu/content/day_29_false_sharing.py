"""
DAY 29: FALSE SHARING -- The Silent Performance Killer
======================================================

FALSE SHARING is one of the most insidious performance bugs in concurrent
systems. Two threads write to DIFFERENT variables, yet performance degrades
as if they shared a lock. The culprit: the CPU cache coherence protocol.

This is a CLASSIC interview question at every HFT firm. Know it cold.

THEORY
------
Modern CPUs cache memory in fixed-size blocks called CACHE LINES (typically
64 bytes on x86). When one core writes to ANY byte in a cache line, the
coherence protocol (MESI/MOESI) invalidates that ENTIRE line on all other
cores, even if they are reading/writing completely different bytes.

    Core 0                      Core 1
    +--------+                  +--------+
    | L1 $   |                  | L1 $   |
    | Line X |  <-- INVALIDATE  | Line X |
    |[A][B]  |  ------------->  |[A][B]  |
    +--------+                  +--------+
         |                           |
         +--------- L3 $ -----------+

    Thread 0 writes variable A (offset 0)
    Thread 1 writes variable B (offset 8)
    A and B sit on the SAME cache line!

    Result: The cache line "bounces" between cores on every write.
    Each write forces a full cache line transfer (~100 cycles penalty).

MESI PROTOCOL STATE TRANSITIONS (False Sharing Path)
-----------------------------------------------------
    Core 0 writes A:  Line -> Modified (M) on Core 0
    Core 1 writes B:  Core 0 line -> Invalid (I)
                       Line fetched from Core 0 -> Modified (M) on Core 1
    Core 0 writes A:  Core 1 line -> Invalid (I)
                       Line fetched from Core 1 -> Modified (M) on Core 0
    ... and so on, bouncing forever

    Each bounce = ~40-100ns latency (L3 snoop + data transfer)
    At 1 billion ops/sec, this DESTROYS throughput

THE FIX: PADDING / ALIGNMENT
-----------------------------
Ensure each thread's data lives on its OWN cache line:

    WITHOUT padding (false sharing):
    +----------------------------------------------------------+
    | Cache Line (64 bytes)                                     |
    | [counter_0: 8B][counter_1: 8B][...unused: 48B...]        |
    +----------------------------------------------------------+
      ^-- Core 0 writes    ^-- Core 1 writes
      CONFLICT! Line bounces between cores.

    WITH padding (no false sharing):
    +----------------------------------------------------------+
    | Cache Line 0 (64 bytes)                                   |
    | [counter_0: 8B][padding: 56B]                             |
    +----------------------------------------------------------+
    | Cache Line 1 (64 bytes)                                   |
    | [counter_1: 8B][padding: 56B]                             |
    +----------------------------------------------------------+
      ^-- Core 0 only        ^-- Core 1 only
      No conflict. Each core owns its line exclusively.


__cacheline_aligned (Linux Kernel / C/C++)
-------------------------------------------
In C/C++, the fix is explicit alignment:

    // Bad: counters share a cache line
    struct Counters {
        long count_a;    // offset 0
        long count_b;    // offset 8  <-- same cache line!
    };

    // Good: each counter on its own cache line
    struct Counters {
        long count_a __attribute__((aligned(64)));
        long count_b __attribute__((aligned(64)));
    };

    // Linux kernel macro:
    struct Counters {
        long count_a ____cacheline_aligned;
        long count_b ____cacheline_aligned;
    };

    // C++17 and later:
    struct alignas(std::hardware_destructive_interference_size) Counter {
        std::atomic<long> value;
    };


DETECTION METHODS
-----------------
1. perf stat -e cache-misses,cache-references  (Linux)
2. perf c2c record / perf c2c report           (Linux, best tool)
3. Intel VTune "Memory Access" analysis
4. Instruments.app -> Counters -> L1 misses     (macOS)
5. Manual inspection: look for adjacent per-thread data
6. Benchmark: if adding padding speeds things up, it was false sharing


HFT RELEVANCE
-------------
- Per-thread order counters, latency stats, sequence numbers
- Market data handlers with per-symbol update counters
- Lock-free queues where head/tail pointers share a cache line
- Strategy threads with independent P&L accumulators
- Matching engine per-thread fill counters

In production HFT code, false sharing can add 100ns+ of jitter
per operation -- enough to lose the race on every fill.


=============================================================================
INTERVIEW Q&A
=============================================================================

Q: What is false sharing and why is it a problem?
A: False sharing occurs when two or more threads on different cores write to
   different variables that happen to reside on the same cache line (typically
   64 bytes). The CPU's cache coherence protocol (MESI) treats the cache line
   as the unit of coherence, so a write to ANY byte in the line invalidates
   the ENTIRE line on all other cores. This causes the line to "bounce"
   between cores on every write, each bounce costing ~40-100ns for L3 snoop
   and data transfer. The threads aren't logically sharing data, but the
   hardware treats them as if they are -- hence "false" sharing. It can
   degrade throughput by 10-50x in tight loops.

Q: How do you detect false sharing?
A: Several approaches:
   1. Linux perf c2c (cache-to-cache): shows which cache lines are being
      bounced between cores and which code addresses cause it.
   2. perf stat with cache-miss counters: unexpectedly high L1/L2 miss rates
      for data that should fit in cache suggests coherence traffic.
   3. Intel VTune Memory Access analysis: visual heatmap of contested lines.
   4. Benchmark-driven: add 64-byte padding between suspected variables.
      If performance improves dramatically, false sharing was the cause.
   5. Code review: look for per-thread data packed into structs/arrays
      without alignment. Adjacent array elements written by different threads
      are a classic source.

Q: How do you fix false sharing?
A: Three main approaches:
   1. PADDING: Insert dummy bytes between variables so each lands on its own
      cache line. E.g., add char pad[64] between counters.
   2. ALIGNMENT: Use __attribute__((aligned(64))) or alignas(64) to force
      each variable to a cache line boundary.
   3. RESTRUCTURING: Instead of an array of structs (AoS), use struct of
      arrays (SoA) with each array separately aligned. Or use thread-local
      storage so each thread has its own cache-line-aligned copy.
   The key insight: ensure data written by different threads never shares
   a 64-byte (or 128-byte on some ARM) cache line.

Q: What is __cacheline_aligned and when would you use it?
A: __cacheline_aligned is a Linux kernel macro (____cacheline_aligned) that
   expands to __attribute__((aligned(L1_CACHE_BYTES))). It forces a struct
   field or variable to start at a cache line boundary. Use it for:
   - Per-CPU counters in kernel code
   - Lock structures that different threads contend on
   - Any data that is frequently written by one specific thread/core
   In C++17, the portable equivalent is:
     alignas(std::hardware_destructive_interference_size)
   std::hardware_destructive_interference_size is typically 64.

Q: In an HFT system with per-thread counters, how would you avoid false sharing?
A: Design a per-thread stats structure where each thread's data occupies at
   least one full cache line:

     struct alignas(64) ThreadStats {
         uint64_t orders_sent;
         uint64_t fills_received;
         uint64_t cancels;
         uint64_t latency_sum;
         uint64_t latency_count;
         // 5 * 8 = 40 bytes used, 24 bytes padding auto-added by alignas
     };
     ThreadStats stats[NUM_THREADS];  // each entry on its own line

   For aggregation (reads), sum across all threads periodically from a
   single reader thread. The reader only reads (shared MESI state), so it
   doesn't cause invalidations. The writer threads each exclusively own
   their cache line (exclusive/modified MESI state).

   Additional measures:
   - Use thread-local storage (__thread / thread_local) for hot counters
   - Batch updates: increment a local variable, flush to shared stats
     every N iterations to reduce coherence traffic
   - On NUMA systems, also ensure the backing memory is allocated local
     to the thread's NUMA node (e.g., numactl --membind)

=============================================================================
"""

import multiprocessing
import ctypes
import time
import sys
import os
import struct
import platform

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
CACHE_LINE_SIZE = 64          # bytes, standard on x86_64 and Apple Silicon
ITERATIONS = 5_000_000        # per-process iteration count
NUM_WORKERS = 2               # two processes to show the bouncing effect


def get_system_info():
    """Print system info relevant to cache behavior."""
    print("=" * 70)
    print("SYSTEM INFORMATION")
    print("=" * 70)
    machine = platform.machine()
    print(f"  Platform:    {sys.platform}")
    print(f"  CPU arch:    {machine}")
    print(f"  CPU count:   {os.cpu_count()}")
    print(f"  Cache line:  {CACHE_LINE_SIZE} bytes (assumed)")
    if machine == "arm64" and sys.platform == "darwin":
        print("  Note:        Apple Silicon (M-series) has 128-byte cache lines")
        print("               on performance cores. Using 64B for demonstration.")
    print("=" * 70)


# ===========================================================================
# DEMO 1: False Sharing with Adjacent Counters
# ===========================================================================

def worker_adjacent(shared_array, index, iterations):
    """
    Increment a counter at the given index in a shared array.
    When two workers use adjacent indices (0 and 1), their counters
    sit on the same cache line -> false sharing.
    """
    for _ in range(iterations):
        shared_array[index] += 1


def demo_1_false_sharing():
    """
    DEMO 1: Create a false sharing scenario.

    Two processes each increment their own counter in a shared ctypes array.
    The counters are adjacent (indices 0 and 1), so they reside on the
    same 64-byte cache line. Every write by one process invalidates the
    line on the other core.

    Array layout in memory:
        [counter_0 (8B)][counter_1 (8B)][...remaining...]
        |<---------- same cache line (64B) ------------>|
    """
    print("\n" + "=" * 70)
    print("DEMO 1: False Sharing -- Adjacent Counters")
    print("=" * 70)
    print()
    print("  Two processes increment ADJACENT counters in shared memory.")
    print("  Both counters sit on the SAME cache line.")
    print(f"  Each process does {ITERATIONS:,} increments.")
    print()

    # Shared array of long longs (8 bytes each).
    # Adjacent elements share a cache line.
    shared = multiprocessing.Array(ctypes.c_longlong, 16, lock=False)

    # Process 0 writes index 0, Process 1 writes index 1
    # These are 8 bytes apart -> same cache line -> FALSE SHARING
    processes = []
    start = time.perf_counter()

    for i in range(NUM_WORKERS):
        p = multiprocessing.Process(
            target=worker_adjacent,
            args=(shared, i, ITERATIONS)
        )
        processes.append(p)
        p.start()

    for p in processes:
        p.join()

    elapsed = time.perf_counter() - start

    print(f"  Counter 0: {shared[0]:>12,}")
    print(f"  Counter 1: {shared[1]:>12,}")
    print(f"  Time:      {elapsed:.4f} seconds")
    print(f"  Throughput: {(NUM_WORKERS * ITERATIONS) / elapsed:,.0f} ops/sec")
    print()
    print("  These counters are 8 bytes apart (same cache line).")
    print("  The cache line bounces between cores on every write.")

    return elapsed


# ===========================================================================
# DEMO 2: No False Sharing -- Padded Counters
# ===========================================================================

def worker_padded(shared_array, index, iterations):
    """
    Increment a counter at a padded index.
    Each counter is separated by CACHE_LINE_SIZE / 8 = 8 long-long slots,
    ensuring they fall on different cache lines.
    """
    for _ in range(iterations):
        shared_array[index] += 1


def demo_2_padded():
    """
    DEMO 2: Fix false sharing with padding.

    Separate counters so each one occupies its own cache line.
    With 8-byte longs and 64-byte cache lines, we need a stride
    of 64/8 = 8 elements between counters.

    Array layout in memory:
        [counter_0 (8B)][pad 56B          ]  <- cache line 0
        [counter_1 (8B)][pad 56B          ]  <- cache line 1
        Each counter on its OWN cache line. No bouncing.
    """
    print("\n" + "=" * 70)
    print("DEMO 2: Fixed -- Padded Counters (64-Byte Separation)")
    print("=" * 70)
    print()
    print("  Two processes increment PADDED counters in shared memory.")
    print("  Counters are 64 bytes apart -> different cache lines.")
    print(f"  Each process does {ITERATIONS:,} increments.")
    print()

    # Stride: 64 bytes / 8 bytes per long = 8 indices apart
    stride = CACHE_LINE_SIZE // ctypes.sizeof(ctypes.c_longlong)

    # Need at least stride * NUM_WORKERS elements
    total_elements = stride * NUM_WORKERS
    shared = multiprocessing.Array(ctypes.c_longlong, total_elements, lock=False)

    processes = []
    start = time.perf_counter()

    for i in range(NUM_WORKERS):
        p = multiprocessing.Process(
            target=worker_padded,
            args=(shared, i * stride, ITERATIONS)
        )
        processes.append(p)
        p.start()

    for p in processes:
        p.join()

    elapsed = time.perf_counter() - start

    print(f"  Counter 0 (index {0}):  {shared[0]:>12,}")
    print(f"  Counter 1 (index {stride}):  {shared[stride]:>12,}")
    print(f"  Time:      {elapsed:.4f} seconds")
    print(f"  Throughput: {(NUM_WORKERS * ITERATIONS) / elapsed:,.0f} ops/sec")
    print()
    print(f"  Counters are {stride * 8} bytes apart (different cache lines).")
    print("  Each core owns its cache line exclusively -- no bouncing.")

    return elapsed


# ===========================================================================
# DEMO 3: Throughput Comparison -- Before vs After
# ===========================================================================

def demo_3_comparison(time_adjacent, time_padded):
    """
    DEMO 3: Side-by-side comparison of false sharing vs padded performance.
    """
    print("\n" + "=" * 70)
    print("DEMO 3: Throughput Comparison")
    print("=" * 70)
    print()

    ops = NUM_WORKERS * ITERATIONS
    tp_adj = ops / time_adjacent
    tp_pad = ops / time_padded

    speedup = time_adjacent / time_padded if time_padded > 0 else float('inf')
    improvement_pct = ((time_adjacent - time_padded) / time_adjacent) * 100

    print(f"  {'Metric':<30} {'Adjacent':>15} {'Padded':>15}")
    print(f"  {'-' * 30} {'-' * 15} {'-' * 15}")
    print(f"  {'Time (seconds)':<30} {time_adjacent:>15.4f} {time_padded:>15.4f}")
    print(f"  {'Throughput (ops/sec)':<30} {tp_adj:>15,.0f} {tp_pad:>15,.0f}")
    print(f"  {'Speedup':<30} {'1.00x':>15} {f'{speedup:.2f}x':>15}")
    print()

    # ASCII bar chart
    max_bar = 50
    bar_adj = int(max_bar * (tp_adj / max(tp_adj, tp_pad)))
    bar_pad = int(max_bar * (tp_pad / max(tp_adj, tp_pad)))

    print("  Throughput visualization:")
    print(f"    Adjacent: |{'#' * bar_adj}{' ' * (max_bar - bar_adj)}|")
    print(f"    Padded:   |{'#' * bar_pad}{' ' * (max_bar - bar_pad)}|")
    print()

    if speedup > 1.0:
        print(f"  Result: Padding gave {speedup:.2f}x speedup ({improvement_pct:.1f}% faster)")
    else:
        print(f"  Result: No clear difference this run (ratio {speedup:.2f}x).")
    print()
    print("  HONESTY CAVEAT: In CPython each `arr[i] += 1` costs ~100-300ns of")
    print("  ctypes/interpreter dispatch, which DWARFS the ~tens-of-ns cache-")
    print("  coherence penalty this demo is trying to expose. So the measured")
    print("  adjacent-vs-padded ratio is usually small and noisy -- padded can")
    print("  even look slower on a given run. Do NOT quote these Python numbers.")
    print("  In C/C++ the gap is a real 2-10x; prove it with `perf c2c` on the")
    print("  equivalent C program (see the C reference near the top of this file).")

    print()
    print("  WHY THE SPEEDUP?")
    print("  -----------------")
    print("  Adjacent: Every write by Core 0 invalidates Core 1's copy,")
    print("            and vice versa. The cache line bounces continuously.")
    print("            Each bounce costs ~40-100 nanoseconds (L3 snoop).")
    print()
    print("  Padded:   Each core owns its cache line exclusively (MESI")
    print("            Modified state). Writes complete in L1 (~1ns).")
    print("            No coherence traffic between cores.")


# ===========================================================================
# DEMO 4: Scaling Test -- False Sharing Gets Worse with More Cores
# ===========================================================================

def worker_scaling(shared_array, index, iterations):
    """Worker for the scaling test."""
    for _ in range(iterations):
        shared_array[index] += 1


def demo_4_scaling():
    """
    DEMO 4: Show how false sharing scales (badly) with more contenders.

    With 2 processes on the same cache line, performance is bad.
    With 4 processes, it's worse. With N, it's N times worse.
    Padded version stays roughly constant regardless of N.
    """
    print("\n" + "=" * 70)
    print("DEMO 4: Scaling -- More Workers on the Same Cache Line")
    print("=" * 70)
    print()

    max_workers = min(os.cpu_count() or 2, 4)
    stride = CACHE_LINE_SIZE // ctypes.sizeof(ctypes.c_longlong)  # 8
    iters = ITERATIONS // 2  # reduce per-worker to keep runtime reasonable

    print(f"  Testing with 1 to {max_workers} workers, {iters:,} iterations each.")
    print(f"  Adjacent: all counters packed in same cache line")
    print(f"  Padded:   each counter on its own cache line ({stride * 8}B apart)")
    print()
    print(f"  {'Workers':>8} {'Adjacent (s)':>14} {'Padded (s)':>14} {'Ratio':>8}")
    print(f"  {'--------':>8} {'-' * 14:>14} {'-' * 14:>14} {'--------':>8}")

    for n_workers in range(1, max_workers + 1):
        # --- Adjacent (false sharing) ---
        shared_adj = multiprocessing.Array(ctypes.c_longlong, 16, lock=False)
        procs = []
        start = time.perf_counter()
        for i in range(n_workers):
            p = multiprocessing.Process(
                target=worker_scaling, args=(shared_adj, i, iters)
            )
            procs.append(p)
            p.start()
        for p in procs:
            p.join()
        time_adj = time.perf_counter() - start

        # --- Padded (no false sharing) ---
        total_elements = stride * n_workers
        shared_pad = multiprocessing.Array(
            ctypes.c_longlong, total_elements, lock=False
        )
        procs = []
        start = time.perf_counter()
        for i in range(n_workers):
            p = multiprocessing.Process(
                target=worker_scaling, args=(shared_pad, i * stride, iters)
            )
            procs.append(p)
            p.start()
        for p in procs:
            p.join()
        time_pad = time.perf_counter() - start

        ratio = time_adj / time_pad if time_pad > 0 else float('inf')
        print(f"  {n_workers:>8} {time_adj:>14.4f} {time_pad:>14.4f} {ratio:>7.2f}x")

    print()
    print("  Key observation: the adjacent (false sharing) time grows faster")
    print("  as workers increase because more cores contend for the same line.")
    print("  The padded version scales nearly flat -- each core is independent.")


# ===========================================================================
# DEMO 5: HFT Scenario -- Per-Thread Statistics Counters
# ===========================================================================

def hft_worker_naive(stats_array, thread_id, iterations):
    """
    Simulate an HFT strategy thread that updates per-thread stats.
    NAIVE version: all stats packed together -> false sharing.

    Stats layout (4 counters per thread, 8 bytes each = 32 bytes/thread):
        Thread 0: [orders][fills][cancels][latency] at indices 0-3
        Thread 1: [orders][fills][cancels][latency] at indices 4-7
        ... all on adjacent cache lines or even the SAME cache line
    """
    base = thread_id * 4
    for i in range(iterations):
        # Simulate: send order, get fill, update stats
        stats_array[base + 0] += 1      # orders_sent
        if i % 3 == 0:
            stats_array[base + 1] += 1   # fills_received
        if i % 5 == 0:
            stats_array[base + 2] += 1   # cancels
        stats_array[base + 3] += i % 100  # latency accumulator


def hft_worker_padded(stats_array, thread_id, iterations, stride):
    """
    Simulate an HFT strategy thread that updates per-thread stats.
    PADDED version: each thread's stats block aligned to its own cache line.

    Stats layout (padded stride = CACHE_LINE_SIZE / 8 = 8 slots per thread):
        Thread 0: [orders][fills][cancels][latency][pad][pad][pad][pad]
                   ^--- cache line 0
        Thread 1: [orders][fills][cancels][latency][pad][pad][pad][pad]
                   ^--- cache line 1  (64 bytes later)
    """
    base = thread_id * stride
    for i in range(iterations):
        stats_array[base + 0] += 1
        if i % 3 == 0:
            stats_array[base + 1] += 1
        if i % 5 == 0:
            stats_array[base + 2] += 1
        stats_array[base + 3] += i % 100


def demo_5_hft_scenario():
    """
    DEMO 5: Real HFT scenario -- per-thread statistics counters.

    In an HFT system, each strategy thread maintains its own set of
    counters (orders sent, fills received, cancels, latency stats).
    A monitoring thread periodically reads these for reporting.

    If the per-thread stats are packed together, false sharing destroys
    the hot-path performance of the strategy threads.
    """
    print("\n" + "=" * 70)
    print("DEMO 5: HFT Scenario -- Per-Thread Statistics Counters")
    print("=" * 70)
    print()

    n_threads = min(os.cpu_count() or 2, 4)
    iters = ITERATIONS
    stats_per_thread = 4  # orders, fills, cancels, latency
    stride = CACHE_LINE_SIZE // ctypes.sizeof(ctypes.c_longlong)  # 8

    print(f"  Simulating {n_threads} strategy threads, each maintaining")
    print(f"  {stats_per_thread} counters (orders, fills, cancels, latency).")
    print(f"  Each thread does {iters:,} simulated order operations.")
    print()

    # --- NAIVE: stats packed together ---
    print("  [NAIVE] Stats packed together (false sharing)...")
    naive_size = n_threads * stats_per_thread + 8  # small buffer
    shared_naive = multiprocessing.Array(
        ctypes.c_longlong, naive_size, lock=False
    )

    procs = []
    start = time.perf_counter()
    for t in range(n_threads):
        p = multiprocessing.Process(
            target=hft_worker_naive, args=(shared_naive, t, iters)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    time_naive = time.perf_counter() - start

    # --- PADDED: each thread's stats on own cache line ---
    print("  [PADDED] Stats separated by cache line (no false sharing)...")
    padded_size = n_threads * stride + 8
    shared_padded = multiprocessing.Array(
        ctypes.c_longlong, padded_size, lock=False
    )

    procs = []
    start = time.perf_counter()
    for t in range(n_threads):
        p = multiprocessing.Process(
            target=hft_worker_padded, args=(shared_padded, t, iters, stride)
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    time_padded = time.perf_counter() - start

    # --- Results ---
    print()
    print(f"  {'Layout':<20} {'Time (s)':>12} {'Throughput':>18}")
    print(f"  {'-' * 20} {'-' * 12} {'-' * 18}")
    total_ops = n_threads * iters
    print(f"  {'Naive (packed)':<20} {time_naive:>12.4f} "
          f"{total_ops / time_naive:>15,.0f} ops/s")
    print(f"  {'Padded (aligned)':<20} {time_padded:>12.4f} "
          f"{total_ops / time_padded:>15,.0f} ops/s")

    speedup = time_naive / time_padded if time_padded > 0 else 0
    print()
    print(f"  Speedup: {speedup:.2f}x")

    # Print the actual stats for verification
    print()
    print("  Per-thread stats (padded version):")
    print(f"  {'Thread':>8} {'Orders':>12} {'Fills':>12} {'Cancels':>10} {'Lat Sum':>14}")
    for t in range(n_threads):
        base = t * stride
        orders = shared_padded[base + 0]
        fills = shared_padded[base + 1]
        cancels = shared_padded[base + 2]
        lat = shared_padded[base + 3]
        print(f"  {t:>8} {orders:>12,} {fills:>12,} {cancels:>10,} {lat:>14,}")

    print()
    print("  C/C++ EQUIVALENT (what you'd write in production):")
    print("  --------------------------------------------------")
    print("    struct alignas(64) ThreadStats {")
    print("        std::atomic<uint64_t> orders_sent{0};")
    print("        std::atomic<uint64_t> fills_received{0};")
    print("        std::atomic<uint64_t> cancels{0};")
    print("        std::atomic<uint64_t> latency_sum{0};")
    print("        // sizeof = 32 bytes, padded to 64 by alignas")
    print("    };")
    print("    std::array<ThreadStats, NUM_THREADS> stats;")
    print()
    print("    // Each ThreadStats starts at a 64-byte boundary.")
    print("    // sizeof(ThreadStats) == 64, not 32.")
    print("    // Thread i exclusively owns stats[i]'s cache line.")


# ===========================================================================
# KEY TAKEAWAYS
# ===========================================================================

def print_takeaways():
    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. FALSE SHARING happens when threads write to different variables
       that share a cache line. The CPU invalidates the entire line on
       each write, causing it to bounce between cores.

    2. DETECTION: Use perf c2c (Linux), VTune, or benchmark with/without
       padding. Look for per-thread data in arrays or adjacent struct fields.

    3. THE FIX: Pad or align data so each thread's hot variables occupy
       their own cache line. Use alignas(64), __attribute__((aligned(64))),
       or manual padding of 64 bytes.

    4. CACHE LINE SIZE: 64 bytes on x86_64, 64 or 128 bytes on ARM.
       When in doubt, pad to 128 bytes for portability.

    5. HFT SPECIFICS:
       - Per-thread stats/counters: align each thread's block to 64B
       - Lock-free queues: separate head and tail to different lines
       - SPSC ring buffers: writer and reader pointers on different lines
       - Batch local updates, flush to shared memory periodically
       - On NUMA: also pin memory to the local node

    6. COST OF FALSE SHARING: Each cache line bounce costs ~40-100ns.
       In HFT, where target latency is < 1 microsecond, even a few
       bounces can double your latency and lose the race.

    7. INTERVIEW TIP: Draw the cache line diagram showing two variables
       on the same line, explain MESI state transitions, then show the
       fix with padding. Mention C++ alignas and perf c2c for detection.
       This demonstrates deep systems understanding.
""")


# ===========================================================================
# MAIN
# ===========================================================================

def main():
    print()
    print("*" * 70)
    print("*  DAY 29: FALSE SHARING                                            *")
    print("*  The Silent Concurrent Performance Killer                         *")
    print("*" * 70)

    get_system_info()

    # Demo 1: Show false sharing
    time_adjacent = demo_1_false_sharing()

    # Demo 2: Fix with padding
    time_padded = demo_2_padded()

    # Demo 3: Compare them
    demo_3_comparison(time_adjacent, time_padded)

    # Demo 4: Scaling behavior
    demo_4_scaling()

    # Demo 5: HFT scenario
    demo_5_hft_scenario()

    # Takeaways
    print_takeaways()


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 6 (What Programmers Can Do) -- false sharing and RFO traffic.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# - cppreference, std::hardware_destructive_interference_size -- the
#   portable padding size for keeping hot fields on separate lines.
#   https://en.cppreference.com/w/cpp/thread/hardware_destructive_interference_size
# =============================================================================
