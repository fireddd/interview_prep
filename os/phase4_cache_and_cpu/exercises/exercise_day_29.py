"""
Exercise -- Day 29: False Sharing
==================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_29.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is false sharing?
    A) Two threads sharing the same variable without a lock
    B) Two threads accessing different variables that happen to reside on the
       same cache line, causing unnecessary cache invalidations
    C) A memory leak caused by shared pointers in concurrent code
    D) A race condition where threads read stale data from a shared buffer

Q2: On modern x86-64 processors, the typical cache line size is:
    A) 16 bytes
    B) 32 bytes
    C) 64 bytes
    D) 128 bytes

    Why does this matter for false sharing?
    (Think about it before checking the answer.)

Q3: Which technique eliminates false sharing between two counters that are
    independently updated by different threads?
    A) Using a mutex to serialize all accesses
    B) Padding each counter to occupy its own full cache line
    C) Using volatile declarations on both counters
    D) Allocating both counters on the heap instead of the stack

Q4: Which tool or method can detect false sharing on Linux?
    A) valgrind --tool=memcheck
    B) perf c2c (cache-to-cache) or perf stat with LLC-load-misses
    C) strace -e trace=memory
    D) gdb watchpoints on shared variables

Q5: In an HFT system, which scenario is MOST likely to suffer from false
    sharing?
    A) A single-threaded order book stored in a contiguous array
    B) Per-thread statistics counters packed into a single struct array
       with no padding, where each thread updates only its own element
    C) A read-only lookup table of instrument metadata shared across threads
    D) A lock-free SPSC queue with head and tail pointers separated by
       128 bytes of padding

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  False sharing occurs when distinct variables land on the same cache
        line. Each thread's write invalidates the other's cached copy even
        though they never access the same data. The hardware coherence
        protocol (MESI/MOESI) forces constant cache-line bouncing.

Q2 = C  64 bytes is the standard cache line size on x86-64 (Intel and AMD).
        Apple M-series chips use 128-byte lines. If two variables fit within
        the same 64-byte (or 128-byte) region, writing one invalidates the
        other in every core's L1/L2 cache.

Q3 = B  Padding each counter to a full cache line (64 or 128 bytes) ensures
        they reside on separate lines. A mutex (A) would "fix" it by
        eliminating concurrency, destroying throughput. volatile (C) only
        prevents compiler reordering, not cache-line bouncing. Heap vs
        stack (D) has no guaranteed alignment effect.

Q4 = B  `perf c2c` directly reports cache lines that bounce between cores.
        `perf stat -e LLC-load-misses,LLC-store-misses` shows elevated
        misses. valgrind's memcheck detects memory errors, not cache
        behavior. strace traces syscalls, not cache traffic.

Q5 = B  Per-thread stat counters packed tightly into consecutive array
        elements will share cache lines. Each thread's writes force
        invalidation on neighboring threads' counters -- classic false
        sharing. Option D explicitly pads head/tail to avoid this.
        Read-only data (C) never triggers invalidations. Single-threaded
        code (A) has no cross-core coherence traffic.
"""

import os
import sys
import time
import struct
import platform
import multiprocessing
from multiprocessing import Process, Value, Array
import ctypes

# Detect platform and cache line size

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

def get_cache_line_size():
    """Best-effort detection of L1 data cache line size."""
    if IS_MACOS:
        try:
            import subprocess
            out = subprocess.check_output(
                ["sysctl", "-n", "hw.cachelinesize"], text=True
            )
            return int(out.strip())
        except Exception:
            pass
    elif IS_LINUX:
        try:
            path = "/sys/devices/system/cpu/cpu0/cache/index0/coherency_line_size"
            with open(path) as f:
                return int(f.read().strip())
        except Exception:
            pass
    return 64  # safe default for x86-64


CACHE_LINE_SIZE = get_cache_line_size()


# =============================================================================
# EXERCISE 1: Identify False Sharing in a C Struct Layout
# =============================================================================
def exercise_1():
    """
    Consider this C struct used by 4 threads in an HFT matching engine.
    Each thread i updates ONLY the fields with its index.

        struct ThreadCounters {
            uint64_t orders_processed_0;   // offset  0, thread 0
            uint64_t orders_processed_1;   // offset  8, thread 1
            uint64_t orders_processed_2;   // offset 16, thread 2
            uint64_t orders_processed_3;   // offset 24, thread 3
            uint64_t total_latency_ns_0;   // offset 32, thread 0
            uint64_t total_latency_ns_1;   // offset 40, thread 1
            uint64_t total_latency_ns_2;   // offset 48, thread 2
            uint64_t total_latency_ns_3;   // offset 56, thread 3
        };

    Assuming a 64-byte cache line and natural alignment:

    TODO: Return a dict with:
        "fields_on_line_0": list of field names on the first cache line
        "fields_on_line_1": list of field names on the second cache line
        "false_sharing_pairs": list of tuples (thread_a, thread_b) that
            suffer false sharing (where thread_a < thread_b)
        "fix_description": a short string describing how to fix it
    """
    pass


# =============================================================================
# EXERCISE 2: False Sharing Benchmark
# =============================================================================
def exercise_2(num_increments=2_000_000):
    """
    TODO: Demonstrate false sharing using multiprocessing shared memory.

    Steps:
        1. Create a shared ctypes array of 16 int64 values (use
           multiprocessing.Array('q', 16)).
        2. "Contiguous" test: spawn 2 processes where:
           - Process 0 increments array[0] num_increments times
           - Process 1 increments array[1] num_increments times
           These indices are adjacent (same cache line -> false sharing).
        3. "Separated" test: spawn 2 processes where:
           - Process 0 increments array[0] num_increments times
           - Process 1 increments array[8] num_increments times
           Index 8 is 64 bytes away (different cache line).
        4. Return a dict:
           - "contiguous_ms": time for the contiguous test (milliseconds)
           - "separated_ms": time for the separated test (milliseconds)
           - "slowdown_ratio": contiguous_ms / separated_ms

    Hint: Define a worker function that takes (shared_array, index, count)
    and increments shared_array[index] in a tight loop.

    NOTE: On macOS, the effect may be smaller due to multiprocessing overhead
    masking cache behavior. On Linux, the difference is typically 2-5x.
    """
    pass


# =============================================================================
# EXERCISE 3: Padding Fix and Measurement
# =============================================================================
def exercise_3(num_increments=2_000_000):
    """
    TODO: Fix false sharing by padding shared counters.

    Steps:
        1. Calculate how many int64 (8-byte) elements fit in one cache line
           (use CACHE_LINE_SIZE).
        2. Create a shared array large enough that counter_0 and counter_1
           each start on their own cache line.
           - counter_0 at index 0
           - counter_1 at index (CACHE_LINE_SIZE // 8) -- start of next line
        3. Benchmark the padded version the same way as exercise_2's
           contiguous test.
        4. Return a dict:
           - "padding_elements": number of int64 elements per cache line
           - "padded_ms": time in milliseconds
           - "vs_contiguous_speedup": exercise_2 contiguous_ms / padded_ms
             (you may hardcode or re-run exercise_2 to obtain this)
    """
    pass


# =============================================================================
# EXERCISE 4: Cache-Line-Aligned Counter Class
# =============================================================================
def exercise_4():
    """
    TODO: Design a CacheLineCounter class that avoids false sharing.

    Requirements:
        - Uses multiprocessing.Value or a shared ctypes buffer internally.
        - Ensures each counter occupies exactly CACHE_LINE_SIZE bytes by
          using a ctypes Structure with explicit padding.
        - Provides increment(n=1) and read() methods.
        - A create_counters(n) class method returns n independent counters
          backed by a single shared memory allocation, each on its own
          cache line.

    Demonstrate by:
        1. Creating 4 counters.
        2. Spawning 4 processes, each incrementing its own counter 1M times.
        3. Printing the final values and total elapsed time.
        4. Return the list of final counter values.
    """
    pass


# =============================================================================
# EXERCISE 5: Analyze and Fix an HFT Data Structure
# =============================================================================
def exercise_5():
    """
    An HFT system tracks per-thread statistics for its order gateway:

        class GatewayStats:
            def __init__(self, num_threads):
                self.orders_sent     = [0] * num_threads  # each thread i writes [i]
                self.orders_filled   = [0] * num_threads
                self.orders_rejected = [0] * num_threads
                self.total_rtt_ns    = [0] * num_threads
                self.max_rtt_ns      = [0] * num_threads

    TODO:
        1. Analyze: explain why this layout causes false sharing.
           (Consider how Python lists of ints are stored, and how a
           C/ctypes equivalent would be laid out.)

        2. Implement a FixedGatewayStats class that uses ctypes shared
           memory with padding to eliminate false sharing. Each thread's
           stats should be in its own cache-line-aligned block.

        3. Write a benchmark comparing GatewayStats (simulated with
           multiprocessing.Array) vs FixedGatewayStats.
           Use 4 threads, 1M increments each. Return:
           - "original_ms": time for tightly-packed version
           - "fixed_ms": time for padded version
           - "speedup": original_ms / fixed_ms
           - "analysis": a string explaining the root cause
    """
    pass


# =====================================================================
# =====================================================================
# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================
# =====================================================================
# =====================================================================

# ── C/C++ Reference Numbers ──────────────────────────────────────
# Python multiprocessing overhead masks the effect (~ms timescale)
# C with pthreads: contiguous ~500ms vs padded ~100ms for 100M increments
# Real false sharing penalty: 2-10x slowdown on x86-64
# ─────────────────────────────────────────────────────────────────

def solution_1():
    """Identify false sharing in the C struct layout."""

    fields = [
        ("orders_processed_0", 0, 0),
        ("orders_processed_1", 8, 1),
        ("orders_processed_2", 16, 2),
        ("orders_processed_3", 24, 3),
        ("total_latency_ns_0", 32, 0),
        ("total_latency_ns_1", 40, 1),
        ("total_latency_ns_2", 48, 2),
        ("total_latency_ns_3", 56, 3),
    ]

    # With 64-byte cache lines:
    # Line 0: offsets 0-63 -> all 8 fields
    # (The entire struct is 64 bytes, so it fits in ONE cache line!)
    fields_on_line_0 = [name for name, offset, _ in fields if offset < 64]
    fields_on_line_1 = [name for name, offset, _ in fields if offset >= 64]

    # Every pair of threads that writes to a field on the same cache line
    # suffers false sharing.
    threads_on_line_0 = sorted(set(t for _, offset, t in fields if offset < 64))
    false_sharing_pairs = []
    for i in range(len(threads_on_line_0)):
        for j in range(i + 1, len(threads_on_line_0)):
            false_sharing_pairs.append(
                (threads_on_line_0[i], threads_on_line_0[j])
            )

    result = {
        "fields_on_line_0": fields_on_line_0,
        "fields_on_line_1": fields_on_line_1,
        "false_sharing_pairs": false_sharing_pairs,
        "fix_description": (
            "Pad each thread's fields to occupy a full cache line. "
            "Group all of thread i's fields together (orders_processed_i "
            "and total_latency_ns_i) and add padding to reach 64 bytes. "
            "This gives each thread its own cache line, eliminating "
            "cross-core invalidation."
        ),
    }

    print("  Struct layout analysis (64-byte cache lines):")
    print(f"    Cache line 0 (offsets 0-63): {fields_on_line_0}")
    print(f"    Cache line 1 (offsets 64+):  {fields_on_line_1 or '(none)'}")
    print(f"\n  The ENTIRE struct fits in one cache line!")
    print(f"  False sharing pairs (thread_a, thread_b):")
    for a, b in false_sharing_pairs:
        print(f"    Thread {a} <-> Thread {b}")
    print(f"\n  Fix: {result['fix_description']}")
    return result


# -- Shared worker for exercises 2 & 3 --
def _increment_worker(shared_arr, index, count):
    """Increment shared_arr[index] count times in a tight loop."""
    for _ in range(count):
        shared_arr[index] += 1


def solution_2(num_increments=2_000_000):
    """Benchmark false sharing: adjacent vs separated indices."""

    # -- Contiguous (false sharing) --
    arr_contig = Array('q', 16, lock=False)
    t0 = time.perf_counter()
    p0 = Process(target=_increment_worker, args=(arr_contig, 0, num_increments))
    p1 = Process(target=_increment_worker, args=(arr_contig, 1, num_increments))
    p0.start(); p1.start()
    p0.join(); p1.join()
    contiguous_ms = (time.perf_counter() - t0) * 1000

    # -- Separated (less/no false sharing) --
    arr_sep = Array('q', 16, lock=False)
    t0 = time.perf_counter()
    p0 = Process(target=_increment_worker, args=(arr_sep, 0, num_increments))
    p1 = Process(target=_increment_worker, args=(arr_sep, 8, num_increments))
    p0.start(); p1.start()
    p0.join(); p1.join()
    separated_ms = (time.perf_counter() - t0) * 1000

    ratio = contiguous_ms / separated_ms if separated_ms > 0 else float("inf")

    result = {
        "contiguous_ms": round(contiguous_ms, 2),
        "separated_ms": round(separated_ms, 2),
        "slowdown_ratio": round(ratio, 2),
    }

    print(f"  Contiguous (indices 0,1):  {result['contiguous_ms']:>10.2f} ms")
    print(f"  Separated  (indices 0,8):  {result['separated_ms']:>10.2f} ms")
    print(f"  Slowdown ratio:            {result['slowdown_ratio']:>10.2f}x")
    print(f"  ({num_increments:,} increments per process)")
    print(f"\n  Verification: arr_contig[0]={arr_contig[0]}, arr_contig[1]={arr_contig[1]}")
    print(f"                arr_sep[0]={arr_sep[0]}, arr_sep[8]={arr_sep[8]}")

    note = (
        "  NOTE: In Python multiprocessing, the IPC overhead may dominate.\n"
        "  In C/C++ with threads and atomics, the contiguous case is\n"
        "  typically 2-5x slower due to cache-line bouncing."
    )
    print(f"\n{note}")
    return result


def solution_3(num_increments=2_000_000):
    """Fix false sharing with cache-line padding."""
    elements_per_line = CACHE_LINE_SIZE // 8  # 8 = sizeof(int64)
    total_elements = elements_per_line * 2  # two counters, each on own line

    arr_padded = Array('q', total_elements, lock=False)
    idx_0 = 0
    idx_1 = elements_per_line  # starts at next cache line boundary

    t0 = time.perf_counter()
    p0 = Process(target=_increment_worker, args=(arr_padded, idx_0, num_increments))
    p1 = Process(target=_increment_worker, args=(arr_padded, idx_1, num_increments))
    p0.start(); p1.start()
    p0.join(); p1.join()
    padded_ms = (time.perf_counter() - t0) * 1000

    # Compare against contiguous case (re-run for fairness)
    arr_contig = Array('q', 8, lock=False)
    t0 = time.perf_counter()
    p0 = Process(target=_increment_worker, args=(arr_contig, 0, num_increments))
    p1 = Process(target=_increment_worker, args=(arr_contig, 1, num_increments))
    p0.start(); p1.start()
    p0.join(); p1.join()
    contiguous_ms = (time.perf_counter() - t0) * 1000

    speedup = contiguous_ms / padded_ms if padded_ms > 0 else float("inf")

    result = {
        "padding_elements": elements_per_line,
        "padded_ms": round(padded_ms, 2),
        "contiguous_ms": round(contiguous_ms, 2),
        "vs_contiguous_speedup": round(speedup, 2),
    }

    print(f"  Cache line size:        {CACHE_LINE_SIZE} bytes")
    print(f"  Elements per line:      {elements_per_line} int64s")
    print(f"  Counter 0 at index:     {idx_0}")
    print(f"  Counter 1 at index:     {idx_1}")
    print(f"\n  Padded time:            {result['padded_ms']:>10.2f} ms")
    print(f"  Contiguous time:        {result['contiguous_ms']:>10.2f} ms")
    print(f"  Speedup from padding:   {result['vs_contiguous_speedup']:>10.2f}x")
    print(f"\n  Verification: padded[{idx_0}]={arr_padded[idx_0]}, "
          f"padded[{idx_1}]={arr_padded[idx_1]}")
    return result


def _aligned_counter_worker(shared_arr, index, count):
    """Worker for solution_4: increment counter at given index."""
    for _ in range(count):
        shared_arr[index] += 1


def solution_4():
    """Cache-line-aligned counter class demonstration."""
    elements_per_line = CACHE_LINE_SIZE // 8

    class CacheLineCounter:
        """
        A counter backed by shared memory, padded to occupy one full
        cache line to prevent false sharing.
        """

        def __init__(self, shared_arr, base_index):
            self._arr = shared_arr
            self._idx = base_index

        def increment(self, n=1):
            self._arr[self._idx] += n

        def read(self):
            return self._arr[self._idx]

        @classmethod
        def create_counters(cls, n):
            """Create n counters, each on its own cache line."""
            total = n * elements_per_line
            shared = Array('q', total, lock=False)
            counters = []
            for i in range(n):
                base = i * elements_per_line
                counters.append(cls(shared, base))
            return counters, shared

    # Demonstrate with 4 counters, 4 processes
    num_counters = 4
    increments = 1_000_000
    counters, shared = CacheLineCounter.create_counters(num_counters)

    t0 = time.perf_counter()
    procs = []
    for i in range(num_counters):
        idx = i * elements_per_line
        p = Process(
            target=_aligned_counter_worker,
            args=(shared, idx, increments),
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    elapsed_ms = (time.perf_counter() - t0) * 1000

    # Read final values
    final_values = [shared[i * elements_per_line] for i in range(num_counters)]

    print(f"  CacheLineCounter: {num_counters} counters, {increments:,} increments each")
    print(f"  Cache line size: {CACHE_LINE_SIZE} bytes ({elements_per_line} int64s per line)")
    print(f"  Elapsed: {elapsed_ms:.2f} ms")
    print(f"\n  Final values:")
    for i, val in enumerate(final_values):
        idx = i * elements_per_line
        status = "OK" if val == increments else "MISMATCH"
        print(f"    Counter {i} (index {idx:>3}): {val:>12,}  [{status}]")

    return final_values


def _packed_stats_worker(shared_arr, thread_id, num_fields, count):
    """Worker for tightly-packed stats (false sharing)."""
    base = thread_id * num_fields
    for _ in range(count):
        shared_arr[base + 0] += 1  # orders_sent
        shared_arr[base + 1] += 1  # orders_filled
        shared_arr[base + 2] += 1  # total_rtt_ns (simulated)


def _padded_stats_worker(shared_arr, thread_id, stride, count):
    """Worker for padded stats (no false sharing)."""
    base = thread_id * stride
    for _ in range(count):
        shared_arr[base + 0] += 1
        shared_arr[base + 1] += 1
        shared_arr[base + 2] += 1


def solution_5():
    """Analyze and fix an HFT data structure for false sharing."""
    num_threads = 4
    num_fields = 5  # orders_sent, orders_filled, orders_rejected, total_rtt, max_rtt
    increments = 500_000
    elements_per_line = CACHE_LINE_SIZE // 8

    analysis = (
        "The GatewayStats class stores per-thread counters in separate "
        "Python lists. In a ctypes/C equivalent, consecutive threads' "
        "fields are packed tightly: thread 0's 5 fields occupy offsets "
        "0-39, and thread 1's fields start at offset 40. Since a cache "
        "line is 64 bytes, thread 0 and thread 1's data share the same "
        "cache line. Every write by thread 0 invalidates thread 1's "
        "cached copy, and vice versa. With 4 threads, threads 0-1 share "
        "one line, and depending on alignment, threads 1-2 may also "
        "overlap. The fix: pad each thread's block to a full cache line."
    )

    # --- Original: tightly packed ---
    # Layout: [t0_f0, t0_f1, ..., t0_f4, t1_f0, t1_f1, ..., t3_f4]
    total_packed = num_threads * num_fields  # 20 int64s = 160 bytes
    arr_packed = Array('q', total_packed, lock=False)

    t0 = time.perf_counter()
    procs = []
    for tid in range(num_threads):
        p = Process(
            target=_packed_stats_worker,
            args=(arr_packed, tid, num_fields, increments),
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    original_ms = (time.perf_counter() - t0) * 1000

    # --- Fixed: padded to cache-line boundaries ---
    # Each thread gets `elements_per_line` slots (only first `num_fields` used)
    stride = elements_per_line
    if stride < num_fields:
        # If cache line can't hold all fields, use next multiple
        stride = ((num_fields + elements_per_line - 1) // elements_per_line) * elements_per_line
    total_padded = num_threads * stride
    arr_padded = Array('q', total_padded, lock=False)

    t0 = time.perf_counter()
    procs = []
    for tid in range(num_threads):
        p = Process(
            target=_padded_stats_worker,
            args=(arr_padded, tid, stride, increments),
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    fixed_ms = (time.perf_counter() - t0) * 1000

    speedup = original_ms / fixed_ms if fixed_ms > 0 else float("inf")

    result = {
        "original_ms": round(original_ms, 2),
        "fixed_ms": round(fixed_ms, 2),
        "speedup": round(speedup, 2),
        "analysis": analysis,
    }

    print("  HFT GatewayStats False Sharing Analysis")
    print("  " + "=" * 55)
    print(f"\n  Analysis:\n    {analysis}\n")
    print(f"  Layout comparison:")
    print(f"    Packed:  {num_fields} fields x {num_threads} threads = "
          f"{total_packed} int64s ({total_packed * 8} bytes)")
    print(f"    Padded:  {stride} slots x {num_threads} threads = "
          f"{total_padded} int64s ({total_padded * 8} bytes)")
    print(f"    Wasted space: {(total_padded - total_packed) * 8} bytes "
          f"(worth it for correctness!)")
    print(f"\n  Benchmark ({increments:,} increments/thread, {num_threads} threads):")
    print(f"    Original (packed):  {result['original_ms']:>10.2f} ms")
    print(f"    Fixed (padded):     {result['fixed_ms']:>10.2f} ms")
    print(f"    Speedup:            {result['speedup']:>10.2f}x")

    # Verify correctness
    print(f"\n  Verification (packed):")
    for tid in range(num_threads):
        base = tid * num_fields
        vals = [arr_packed[base + f] for f in range(3)]
        print(f"    Thread {tid}: sent={vals[0]:,} filled={vals[1]:,} rtt={vals[2]:,}")

    print(f"\n  Verification (padded):")
    for tid in range(num_threads):
        base = tid * stride
        vals = [arr_padded[base + f] for f in range(3)]
        print(f"    Thread {tid}: sent={vals[0]:,} filled={vals[1]:,} rtt={vals[2]:,}")

    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    # Guard required for multiprocessing on macOS (spawn start method)
    multiprocessing.set_start_method("fork", force=True)

    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 29: FALSE SHARING")
    print("=" * 60)

    print(f"\n  Platform: {platform.system()} {platform.machine()}")
    print(f"  Detected cache line size: {CACHE_LINE_SIZE} bytes")

    print("\n--- Solution 1: Identify False Sharing in Struct Layout ---")
    solution_1()

    print("\n--- Solution 2: False Sharing Benchmark ---")
    solution_2()

    print("\n--- Solution 3: Padding Fix and Measurement ---")
    solution_3()

    print("\n--- Solution 4: Cache-Line-Aligned Counter Class ---")
    solution_4()

    print("\n--- Solution 5: HFT Data Structure Analysis ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
