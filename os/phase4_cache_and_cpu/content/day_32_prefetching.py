"""
Day 32 -- Prefetching: Hiding Memory Latency
==============================================

THEORY
------

Modern CPUs spend enormous amounts of time stalled on memory. A last-level
cache (LLC) miss to DRAM costs ~60-100 ns -- enough for a 4 GHz core to
waste 240-400 cycles doing nothing. Prefetching is the art of fetching data
into the cache BEFORE the CPU needs it, overlapping memory latency with
useful computation.

There are two approaches:

  1. Hardware prefetching -- the CPU detects access patterns and issues
     prefetch requests automatically.
  2. Software prefetching -- the programmer inserts explicit prefetch
     instructions (__builtin_prefetch, PREFETCHT0/1/2/NTA on x86).


HARDWARE PREFETCHER TYPES (Intel)
---------------------------------

Modern Intel CPUs have multiple prefetchers per cache level:

  +-------------------------------------------------------------------+
  |  Prefetcher            | Level | Detects                          |
  |------------------------+-------+----------------------------------|
  |  L2 Streamer           | L2    | Sequential streams (up to 32)    |
  |  L2 Adjacent Line      | L2    | Pair of cache lines (128B)       |
  |  L1 Data (DCU)         | L1d   | Sequential ascending/descending  |
  |  L1 Stride (IP-based)  | L1d   | Constant-stride from same IP    |
  +-------------------------------------------------------------------+

Each works differently:

  Stream Prefetcher (L2):
  +---------+---------+---------+---------+---------+
  | Line N  | Line N+1| Line N+2| Line N+3| Line N+4| ...
  +---------+---------+---------+---------+---------+
    access    access    PREFETCH  PREFETCH  PREFETCH
     |         |          ^         ^         ^
     |         |          |         |         |
     +----+----+       detected as sequential stream
          |            -> prefetch ahead by several lines
       2 accesses
     trigger detection

  Stride Prefetcher (L1d):
  +-----+     +-----+     +-----+     +-----+
  | A   |     | A+S |     | A+2S|     | A+3S|  ...
  +-----+     +-----+     +-----+     +-----+
    IP=X        IP=X        IP=X        IP=X
     |           |           |
     +-----------+-----------+
        stride S detected from same instruction pointer
        -> prefetch A+3S, A+4S, ...

  The stride prefetcher tracks the instruction pointer (IP) that caused
  the load, records the delta between consecutive addresses, and if the
  delta is constant, begins issuing prefetches at that stride.

  Hardware prefetchers typically handle:
    - Sequential access (stride = 1 cache line = 64B)
    - Small constant strides (up to ~2KB on many Intel CPUs)
    - Up to ~32 simultaneous streams

  They CANNOT handle:
    - Random access (no pattern to detect)
    - Pointer chasing (next address is data-dependent)
    - Very large strides (exceed tracking window)
    - Irregular/non-constant strides


SOFTWARE PREFETCHING
--------------------

When hardware prefetchers cannot help, the programmer can insert explicit
prefetch hints:

  C/C++:  __builtin_prefetch(addr, rw, locality)
  x86:    PREFETCHT0  -- prefetch to all cache levels
          PREFETCHT1  -- prefetch to L2 and above
          PREFETCHT2  -- prefetch to L3 and above
          PREFETCHNTA -- prefetch non-temporal (minimize cache pollution)

  The key parameter is PREFETCH DISTANCE -- how far ahead to prefetch:

    for (int i = 0; i < N; i++) {
        __builtin_prefetch(&data[i + DISTANCE]);  // lookahead
        process(data[i]);                          // work on current
    }

  Optimal distance depends on:
    - Memory latency (~60-100ns to DRAM)
    - Loop body execution time
    - Distance = ceil(memory_latency / loop_body_time)

  Too small: data arrives after CPU needs it (stall remains)
  Too large: data evicted from cache before use (wasted bandwidth)

  Timeline with correct prefetch distance:

    CPU work:    |--process i--|--process i+1--|--process i+2--|
    Prefetch:    |<<< fetch i+D >>>|<<< fetch i+D+1 >>>|
                                    ^
                                    |
                              Data for i+D arrives just in time
                              for when iteration i+D begins


STREAM BUFFERS
--------------

Some architectures use dedicated stream buffer hardware:

  +--------+    +---+---+---+---+---+
  | CPU    |--->| B0| B1| B2| B3| B4|  Stream Buffer (FIFO)
  +--------+    +---+---+---+---+---+
                  |                 |
                  v                 v
              consumed          filled from DRAM
              by CPU            (next sequential lines)

  On a cache miss, the stream buffer is checked first. If the miss
  matches the next entry in a stream buffer, it is a "stream hit" --
  much faster than going to DRAM. The buffer shifts and fetches the
  next line from memory.


ADJACENT LINE PREFETCH
----------------------

The L2 adjacent-line prefetcher fetches cache line pairs:

  Memory:  | Line 2N | Line 2N+1 | Line 2N+2 | Line 2N+3 |
           +----+----+-----------+-----------+------------+
                |
          Access Line 2N  -->  Also prefetch Line 2N+1

  This effectively makes the L2 line size 128 bytes. It helps
  sequential access but wastes bandwidth for sparse/strided access.
  Can be disabled via MSR 0x1A4 bit 0 on Intel CPUs.


HFT RELEVANCE
-------------

In high-frequency trading, memory latency directly impacts:

  1. ORDER BOOK PROCESSING: Walking price levels is sequential -- the
     hardware prefetcher helps here. But following pointers to order
     nodes requires software prefetch or cache-friendly data structures.

  2. MARKET DATA PARSING: Sequential buffer scanning is prefetcher-
     friendly. Firms design packet formats for linear access.

  3. SIGNAL COMPUTATION: Matrix/array operations over time series
     benefit from prefetching. The key is ensuring the computation
     loop body is long enough to hide the memory latency.

  4. PREDICTABLE ACCESS: HFT firms lay out data structures so that
     the NEXT access is always prefetchable:
       - Array-of-structs -> Struct-of-arrays (for column scans)
       - Linked lists -> Flat arrays with indices
       - Hash tables -> Open addressing with linear probing

  Rule of thumb: If you can predict the next N memory addresses without
  loading data, you can prefetch them. The moment the next address depends
  on loaded data (pointer chasing), prefetching breaks down.


=============================================================================
INTERVIEW Q&A
=============================================================================

Q: How does hardware prefetching work?
A: Modern CPUs contain multiple hardware prefetchers that monitor memory
   access patterns at each cache level. The L2 stream prefetcher detects
   sequential access and can track up to ~32 simultaneous streams. The
   L1 stride prefetcher associates each load instruction (by IP) with a
   stride value; after 2-3 accesses with the same stride, it begins
   issuing prefetches at that stride. These operate transparently and
   handle sequential and small-stride patterns well, but cannot help with
   random or pointer-chasing access patterns since there is no pattern
   to detect.

Q: What is software prefetching and when would you use it?
A: Software prefetching uses explicit instructions (PREFETCHT0/1/2/NTA on
   x86, __builtin_prefetch in GCC/Clang) to hint to the CPU that a
   specific address will be needed soon. Use it when:
   (1) The access pattern is predictable but too complex for hardware
       prefetchers (e.g., pointer chasing in a linked list where you
       can look ahead N nodes),
   (2) The stride exceeds hardware prefetcher limits (~2KB on Intel),
   (3) You want to control cache pollution (using NTA hints).
   In HFT, software prefetch is used for order book traversal and batch
   processing of market data where the next addresses are computable.

Q: What is the optimal prefetch distance?
A: Optimal prefetch distance = ceil(memory_latency / loop_body_time).
   For example, if DRAM latency is 80ns and each loop iteration takes
   20ns of computation, prefetch 4 iterations ahead. Too short and the
   data hasn't arrived yet (CPU stalls). Too long and the data may be
   evicted before use (wasted cache space and memory bandwidth). In
   practice, you measure and tune this experimentally. The distance also
   depends on whether you're hitting L2 (~5ns), L3 (~20ns), or DRAM
   (~80ns). HFT firms often profile with perf stat to find the sweet spot.

Q: When does prefetching hurt rather than help?
A: Prefetching hurts in several scenarios:
   (1) Random access -- prefetches miss, polluting cache with useless
       lines and evicting useful data,
   (2) Working set fits in cache -- unnecessary prefetches waste bandwidth,
   (3) Memory bandwidth saturation -- prefetches compete with demand
       loads, increasing latency for critical accesses,
   (4) Wrong distance -- too-early prefetches get evicted; too-late ones
       don't hide latency,
   (5) Cache thrashing -- aggressive prefetching in a set-associative
       cache can evict hot lines (conflict misses increase).
   In HFT, overly aggressive prefetching can increase tail latency by
   polluting L1/L2 with speculative data that displaces hot order book
   or signal data.

Q: How does prefetching interact with cache associativity?
A: In a set-associative cache, prefetched lines map to specific sets
   based on their address. If multiple prefetch streams map to the same
   set (aliasing), they can evict each other or evict demand-loaded data,
   causing conflict misses. Example: accessing arrays at addresses that
   differ by a multiple of (num_sets * line_size) will all map to the
   same set. With 8-way associativity, 9 such streams will thrash.
   Mitigation: (1) pad arrays to avoid set conflicts, (2) use non-
   temporal prefetches to bypass certain cache levels, (3) reduce
   prefetch aggressiveness. Intel's adaptive prefetcher tries to detect
   when prefetching causes more evictions than hits and throttles itself.
"""

import ctypes
import time
import random
import sys
import os
import struct
import platform
import array

# =============================================================================
# Utility: high-resolution timer
# =============================================================================

def _get_timer():
    """Return the best available high-resolution timer."""
    return time.perf_counter_ns  # Python 3.7+, nanosecond resolution


timer_ns = _get_timer()


def measure_ns(func, *args, **kwargs):
    """Measure execution time in nanoseconds."""
    start = timer_ns()
    result = func(*args, **kwargs)
    elapsed = timer_ns() - start
    return elapsed, result


def format_ns(ns):
    """Format nanoseconds into a human-readable string."""
    if ns < 1_000:
        return f"{ns:.0f} ns"
    elif ns < 1_000_000:
        return f"{ns / 1_000:.1f} us"
    elif ns < 1_000_000_000:
        return f"{ns / 1_000_000:.1f} ms"
    else:
        return f"{ns / 1_000_000_000:.2f} s"


# =============================================================================
# DEMO 1: Sequential vs Random Access -- Hardware Prefetcher Effectiveness
# =============================================================================

def demo_sequential_vs_random():
    """
    Demonstrate that sequential access is dramatically faster than random
    access because the hardware prefetcher can detect and prefetch sequential
    streams but cannot predict random access patterns.

    We use a ctypes array to get contiguous memory, then measure access
    times for sequential vs randomized index orders.
    """
    print("=" * 72)
    print("DEMO 1: Sequential vs Random Access")
    print("       (Hardware Prefetcher Effectiveness)")
    print("=" * 72)

    # Use a large array that exceeds L2 cache (typically 256KB-1MB)
    # but fits in physical memory. 4M ints = 16MB.
    N = 4 * 1024 * 1024  # 4M elements
    ArrayType = ctypes.c_int * N
    data = ArrayType()

    # Initialize with sequential values
    for i in range(N):
        data[i] = i

    # Create index arrays for access patterns
    sequential_indices = list(range(N))
    random_indices = list(range(N))
    random.shuffle(random_indices)

    # Convert to array.array for faster Python-level iteration
    seq_arr = array.array('i', sequential_indices)
    rand_arr = array.array('i', random_indices)

    # -- Sequential access --
    def access_sequential():
        checksum = 0
        for i in range(0, N, 16):  # stride by 16 to reduce Python overhead
            checksum += data[seq_arr[i]]
        return checksum

    # -- Random access --
    def access_random():
        checksum = 0
        for i in range(0, N, 16):
            checksum += data[rand_arr[i]]
        return checksum

    # Warmup
    access_sequential()
    access_random()

    # Measure
    TRIALS = 3
    seq_times = []
    rand_times = []

    for trial in range(TRIALS):
        t, _ = measure_ns(access_sequential)
        seq_times.append(t)
        t, _ = measure_ns(access_random)
        rand_times.append(t)

    seq_avg = min(seq_times)   # best of trials (least OS noise)
    rand_avg = min(rand_times)

    elements_accessed = N // 16
    seq_per_access = seq_avg / elements_accessed
    rand_per_access = rand_avg / elements_accessed

    print(f"\n  Array size: {N:,} ints ({N * 4 / 1024 / 1024:.0f} MB)")
    print(f"  Elements accessed: {elements_accessed:,}")
    print(f"\n  Sequential access:  {format_ns(seq_avg):>10}  "
          f"({seq_per_access:.1f} ns/access)")
    print(f"  Random access:      {format_ns(rand_avg):>10}  "
          f"({rand_per_access:.1f} ns/access)")
    print(f"  Slowdown factor:    {rand_avg / seq_avg:.1f}x")

    print(f"""
  ANALYSIS:
  ---------
  Sequential access is ~{rand_avg / seq_avg:.0f}x faster than random access.

  With sequential access, the hardware prefetcher detects the linear
  pattern after just 2-3 cache line accesses and begins fetching ahead.
  By the time the CPU needs the next line, it is already in L1/L2.

  With random access, every access is unpredictable. The prefetcher
  cannot help, and nearly every access is a cache miss to L3 or DRAM.

  In HFT, this is why firms use contiguous arrays (not linked lists)
  for order books and time series -- sequential traversal lets the
  hardware prefetcher hide the memory latency entirely.
  """)


# =============================================================================
# DEMO 2: Software Prefetch Simulation
#         (Lookahead Pattern for Pointer-Chasing)
# =============================================================================

def demo_software_prefetch_simulation():
    """
    Simulate the effect of software prefetching on a linked-list-style
    traversal. In real C/C++ code, you would use __builtin_prefetch().
    Here we demonstrate the CONCEPT: by looking ahead in a structure and
    touching future data early, we can overlap memory latency with
    computation.

    We simulate this by:
    1. Building a "linked list" as an array of next-indices (pointer chasing)
    2. Traversal WITHOUT lookahead (pure pointer chasing -- cache hostile)
    3. Traversal WITH lookahead (batch + pre-touch -- cache friendlier)
    """
    print("=" * 72)
    print("DEMO 2: Software Prefetch Simulation")
    print("       (Lookahead for Pointer-Chasing Traversal)")
    print("=" * 72)

    # Build a permutation: each index points to the next in a random chain
    N = 1024 * 1024  # 1M nodes
    ArrayType = ctypes.c_int * N
    data_values = ArrayType()
    next_indices = ArrayType()

    # Create a random single-cycle permutation (random linked list order)
    # This ensures we visit every element exactly once in random memory order
    order = list(range(N))
    random.shuffle(order)
    for i in range(N):
        next_indices[order[i]] = order[(i + 1) % N]
        data_values[order[i]] = i  # some payload

    # -- Pure pointer chasing (no lookahead) --
    def chase_no_lookahead():
        checksum = 0
        idx = 0
        for _ in range(N):
            checksum += data_values[idx]
            idx = next_indices[idx]
        return checksum

    # -- With lookahead: pre-touch future nodes in small batches --
    # This simulates what __builtin_prefetch does: we "touch" nodes
    # several steps ahead to bring them into cache. In C, the prefetch
    # instruction is non-blocking so the CPU continues execution while
    # the cache line is fetched. In Python we approximate this with
    # batch collection.
    LOOKAHEAD = 8

    def chase_with_lookahead():
        checksum = 0
        idx = 0
        # Collect LOOKAHEAD future indices
        lookahead_buf = [0] * LOOKAHEAD
        # Prime the lookahead buffer
        temp = idx
        for k in range(LOOKAHEAD):
            lookahead_buf[k] = temp
            temp = next_indices[temp]

        for i in range(N):
            # Process current node (it should be warm in cache from
            # when we pre-touched it LOOKAHEAD steps ago)
            cur = lookahead_buf[i % LOOKAHEAD]
            checksum += data_values[cur]
            # Advance the lookahead slot: follow the chain forward
            # and "pre-touch" a node LOOKAHEAD steps ahead
            next_node = next_indices[lookahead_buf[(i + LOOKAHEAD - 1) % LOOKAHEAD]]
            _ = data_values[next_node]  # pre-touch (simulated prefetch)
            lookahead_buf[i % LOOKAHEAD] = next_node

        return checksum

    # Warmup
    chase_no_lookahead()
    chase_with_lookahead()

    TRIALS = 3
    no_la_times = []
    la_times = []

    for _ in range(TRIALS):
        t, _ = measure_ns(chase_no_lookahead)
        no_la_times.append(t)
        t, _ = measure_ns(chase_with_lookahead)
        la_times.append(t)

    no_la_best = min(no_la_times)
    la_best = min(la_times)

    no_la_per = no_la_best / N
    la_per = la_best / N

    print(f"\n  Linked list size: {N:,} nodes")
    print(f"  Traversal order:  random permutation (worst case for cache)")
    print(f"\n  No lookahead:     {format_ns(no_la_best):>10}  "
          f"({no_la_per:.1f} ns/node)")
    print(f"  With lookahead:   {format_ns(la_best):>10}  "
          f"({la_per:.1f} ns/node)")

    if la_best < no_la_best:
        pct = (1 - la_best / no_la_best) * 100
        print(f"  Improvement:      {pct:.1f}%")
    else:
        print(f"  Note: Python overhead dominates; in C/C++ with real")
        print(f"        __builtin_prefetch, the improvement is 2-4x.")

    print(f"""
  ANALYSIS:
  ---------
  In C/C++, software prefetching for pointer chasing works like this:

    node* p = head;
    node* lookahead = head;
    // Advance lookahead DISTANCE steps ahead
    for (int k = 0; k < DISTANCE; k++)
        lookahead = lookahead->next;

    while (lookahead) {{
        __builtin_prefetch(lookahead->next, 0, 1);
        process(p);
        p = p->next;
        lookahead = lookahead->next;
    }}

  The prefetch instruction is NON-BLOCKING: the CPU issues the memory
  request and continues executing. By the time we reach that node
  (DISTANCE iterations later), the cache line has arrived.

  In HFT, this technique is used for:
  - Order book level traversal (walking price levels)
  - Hash table probing (prefetch the next probe location)
  - Batch processing of market data events
  """)


# =============================================================================
# DEMO 3: Stride Pattern Detection
# =============================================================================

def demo_stride_detection():
    """
    Demonstrate which stride patterns the hardware prefetcher can detect.
    Sequential and small strides should be fast (prefetcher kicks in).
    Large strides and random patterns should be slow (prefetcher fails).

    Intel's L1 stride prefetcher can handle strides up to ~2KB.
    The L2 stream prefetcher handles sequential (64B stride) access.
    """
    print("=" * 72)
    print("DEMO 3: Stride Pattern Detection")
    print("       (Which Strides Are Prefetchable?)")
    print("=" * 72)

    # Allocate 64MB buffer as bytes via ctypes
    BUF_SIZE = 64 * 1024 * 1024  # 64 MB
    BufType = ctypes.c_byte * BUF_SIZE
    buf = BufType()

    # Initialize to avoid copy-on-write effects
    ctypes.memset(buf, 0x42, BUF_SIZE)

    # Cast to int pointer for word-level access
    int_ptr = ctypes.cast(buf, ctypes.POINTER(ctypes.c_int))
    num_ints = BUF_SIZE // 4

    # Test different strides (in bytes)
    strides_bytes = [
        (4,       "1 int (4B) -- sequential"),
        (64,      "1 cache line (64B)"),
        (128,     "2 cache lines (128B)"),
        (256,     "4 cache lines (256B)"),
        (512,     "8 cache lines (512B)"),
        (1024,    "16 cache lines (1KB)"),
        (2048,    "32 cache lines (2KB)"),
        (4096,    "1 page (4KB)"),
        (8192,    "2 pages (8KB)"),
        (65536,   "16 pages (64KB)"),
    ]

    print(f"\n  Buffer: {BUF_SIZE // (1024*1024)} MB, measuring access time per element")
    print(f"  {'Stride':>10}  {'Description':<30}  {'Time/access':>12}  {'Relative':>8}")
    print(f"  {'-'*10}  {'-'*30}  {'-'*12}  {'-'*8}")

    baseline_time = None

    for stride_bytes, desc in strides_bytes:
        stride_ints = stride_bytes // 4
        # Number of accesses we can fit
        num_accesses = min(num_ints // stride_ints, 200_000)
        if num_accesses < 100:
            continue

        def access_strided(s=stride_ints, n=num_accesses):
            checksum = 0
            for i in range(n):
                checksum += int_ptr[i * s]
            return checksum

        # Warmup
        access_strided()

        # Measure
        times = []
        for _ in range(3):
            t, _ = measure_ns(access_strided)
            times.append(t)
        best = min(times)
        per_access = best / num_accesses

        if baseline_time is None:
            baseline_time = per_access

        relative = per_access / baseline_time

        print(f"  {stride_bytes:>8}B  {desc:<30}  {per_access:>9.1f} ns  {relative:>7.1f}x")

    print(f"""
  ANALYSIS:
  ---------
  You should observe a pattern like:

  - Strides up to ~2KB:   relatively fast (HW prefetcher tracks stride)
  - Strides 4KB+:         noticeably slower (exceeds prefetcher tracking)
  - Very large strides:   slowest (each access is an independent cache miss)

  The exact cutoff depends on your CPU's prefetcher implementation.
  Intel Skylake+ can track strides up to ~2KB per load instruction.
  Apple M-series chips have different prefetcher characteristics.

  In HFT, this means:
  - Struct sizes up to ~2KB can be traversed in arrays efficiently
  - Larger structs should be split (struct-of-arrays) or have hot
    fields packed into the first cache line
  - Page-strided access (4KB) is particularly bad because it also
    stresses the TLB
  """)


# =============================================================================
# DEMO 4: Prefetch Distance Effects
# =============================================================================

def demo_prefetch_distance():
    """
    Show how prefetch distance affects performance. We simulate
    a processing loop where each iteration does some "work" and
    also pre-touches data at varying distances ahead.

    With real __builtin_prefetch, the effects are more dramatic.
    Here we show the concept using Python-level pre-touching.
    """
    print("=" * 72)
    print("DEMO 4: Prefetch Distance Effects")
    print("       (How Far Ahead Should You Prefetch?)")
    print("=" * 72)

    # Build a large array with random-order traversal
    N = 256 * 1024  # 256K elements
    ArrayType = ctypes.c_int * N
    data = ArrayType()

    # Create random traversal order
    order = list(range(N))
    random.shuffle(order)
    order_arr = array.array('i', order)

    # Initialize data
    for i in range(N):
        data[i] = i * 7

    distances = [0, 1, 2, 4, 8, 16, 32, 64, 128]

    print(f"\n  Array size: {N:,} elements ({N * 4 / 1024:.0f} KB)")
    print(f"  Access pattern: random order")
    print(f"\n  {'Distance':>10}  {'Time':>12}  {'ns/element':>12}  {'vs no-prefetch':>14}")
    print(f"  {'-'*10}  {'-'*12}  {'-'*12}  {'-'*14}")

    baseline = None

    for dist in distances:
        def process_with_distance(d=dist):
            checksum = 0
            for i in range(N - d):
                # Simulate prefetch: touch data at position order[i + d]
                if d > 0:
                    _ = data[order_arr[i + d]]  # pre-touch (simulated prefetch)
                # Process current element
                checksum += data[order_arr[i]]
            return checksum

        # Warmup
        process_with_distance()

        times = []
        for _ in range(3):
            t, _ = measure_ns(process_with_distance)
            times.append(t)
        best = min(times)
        per_elem = best / (N - dist)

        if baseline is None:
            baseline = per_elem

        ratio = per_elem / baseline

        label = "baseline" if dist == 0 else f"{ratio:.2f}x"
        print(f"  {dist:>10}  {format_ns(best):>12}  {per_elem:>9.1f} ns  {label:>14}")

    print(f"""
  ANALYSIS:
  ---------
  In C/C++ with real __builtin_prefetch, you would see a clear sweet spot:

    Distance 0:    No prefetch -- baseline
    Distance 1-2:  Too close -- data hasn't arrived from memory yet
    Distance 4-16: Sweet spot -- data arrives just in time
    Distance 32+:  Too far -- data evicted before use

  The optimal formula:
    distance = memory_latency_cycles / loop_body_cycles
             = ~300 cycles / ~5 cycles per iteration
             = ~60 iterations ahead (for a tight loop hitting DRAM)

  In Python, the overhead of the interpreter dominates, so the effect
  is muted. In production HFT C++ code, getting the prefetch distance
  right can improve throughput by 2-5x for memory-bound loops.

  Key insight: The optimal distance CHANGES with:
  - CPU frequency and memory latency
  - Loop body complexity (more work = shorter distance needed)
  - Cache level being targeted (L2 miss vs L3 miss vs DRAM miss)
  """)


# =============================================================================
# DEMO 5: Access Pattern Comparison
# =============================================================================

def demo_access_patterns():
    """
    Compare all major access patterns head-to-head:
    1. Sequential -- best case for hardware prefetcher
    2. Strided (256B) -- prefetchable stride
    3. Pointer chasing -- data-dependent, unprefetchable
    4. Random -- worst case, completely unpredictable

    This summarizes which patterns benefit from prefetching.
    """
    print("=" * 72)
    print("DEMO 5: Access Pattern Comparison")
    print("       (Sequential vs Strided vs Pointer-Chase vs Random)")
    print("=" * 72)

    N = 1024 * 1024  # 1M elements
    ArrayType = ctypes.c_int * N
    data = ArrayType()

    # Initialize
    for i in range(N):
        data[i] = i

    # -- Pattern 1: Sequential --
    def sequential_access():
        checksum = 0
        for i in range(N):
            checksum += data[i]
        return checksum

    # -- Pattern 2: Strided (every 64th int = 256 bytes) --
    STRIDE = 64
    strided_count = N // STRIDE

    def strided_access():
        checksum = 0
        for i in range(strided_count):
            checksum += data[i * STRIDE]
        return checksum

    # -- Pattern 3: Pointer chasing (random permutation) --
    # Build a random single-cycle permutation
    perm = list(range(N))
    random.shuffle(perm)
    # Store as ctypes array for cache-realistic access
    NextType = ctypes.c_int * N
    next_arr = NextType()
    for i in range(N):
        next_arr[perm[i]] = perm[(i + 1) % N]

    # Only chase a subset to keep runtime manageable
    CHASE_COUNT = strided_count

    def pointer_chase():
        checksum = 0
        idx = 0
        for _ in range(CHASE_COUNT):
            checksum += data[idx]
            idx = next_arr[idx]
        return checksum

    # -- Pattern 4: Random access --
    random_indices = array.array('i', random.sample(range(N), strided_count))

    def random_access():
        checksum = 0
        for i in range(strided_count):
            checksum += data[random_indices[i]]
        return checksum

    # Normalize: all access roughly the same number of elements
    patterns = [
        ("Sequential",    sequential_access, N),
        ("Strided (256B)", strided_access,   strided_count),
        ("Pointer chase", pointer_chase,     CHASE_COUNT),
        ("Random",        random_access,     strided_count),
    ]

    # Warmup
    for _, func, _ in patterns:
        func()

    print(f"\n  Array: {N:,} ints ({N * 4 / 1024 / 1024:.0f} MB)")
    print(f"\n  {'Pattern':<18}  {'Elements':>10}  {'Total Time':>12}  "
          f"{'ns/element':>12}  {'HW Prefetch?':>14}")
    print(f"  {'-'*18}  {'-'*10}  {'-'*12}  {'-'*12}  {'-'*14}")

    results = []
    for name, func, count in patterns:
        times = []
        for _ in range(3):
            t, _ = measure_ns(func)
            times.append(t)
        best = min(times)
        per_elem = best / count
        results.append((name, count, best, per_elem))

    seq_per = results[0][3]
    for name, count, total, per_elem in results:
        ratio = per_elem / seq_per
        if name == "Sequential":
            pf = "YES (stream)"
        elif name == "Strided (256B)":
            pf = "YES (stride)"
        elif name == "Pointer chase":
            pf = "NO (data-dep)"
        else:
            pf = "NO (random)"

        print(f"  {name:<18}  {count:>10,}  {format_ns(total):>12}  "
              f"{per_elem:>9.1f} ns  {pf:>14}")

    print(f"""
  ANALYSIS:
  ---------
  Expected ranking (fastest to slowest):

    1. SEQUENTIAL  -- L2 stream prefetcher detects this immediately.
                      Near-zero stall cycles after warmup.

    2. STRIDED     -- L1 stride prefetcher detects constant stride.
                      Almost as fast as sequential for small strides.

    3. POINTER     -- Each address depends on loaded data.
       CHASE          No prefetcher can help (unless software prefetch
                      with lookahead is used -- see Demo 2).

    4. RANDOM      -- Worst case. No spatial or temporal locality.
                      Every access is likely an LLC miss to DRAM.

  +-------------------------------------------------------------------+
  |  Pattern      | Prefetchable? | Why?                              |
  |---------------+---------------+-----------------------------------|
  |  Sequential   | YES           | Next address = current + 64B      |
  |  Strided      | YES (small)   | Next addr = current + const stride|
  |  Ptr chase    | NO            | Next addr = *current (data-dep)   |
  |  Random       | NO            | Next addr = unpredictable         |
  +-------------------------------------------------------------------+

  HFT TAKEAWAY: Structure your hot-path data for sequential or strided
  access. Convert linked structures to arrays. Use struct-of-arrays
  instead of array-of-structs when scanning individual fields.
  """)


# =============================================================================
# MAIN
# =============================================================================

def print_platform_info():
    """Print CPU and platform info relevant to prefetching."""
    print("=" * 72)
    print("PLATFORM INFORMATION")
    print("=" * 72)

    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  Platform: {platform.platform()}")
    print(f"  Machine:  {platform.machine()}")
    print(f"  Processor: {platform.processor() or 'N/A'}")

    if sys.platform == "darwin":
        # macOS: get CPU info from sysctl
        try:
            import subprocess
            brand = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                stderr=subprocess.DEVNULL
            ).decode().strip()
            print(f"  CPU:      {brand}")

            l1d = subprocess.check_output(
                ["sysctl", "-n", "hw.l1dcachesize"],
                stderr=subprocess.DEVNULL
            ).decode().strip()
            l2 = subprocess.check_output(
                ["sysctl", "-n", "hw.l2cachesize"],
                stderr=subprocess.DEVNULL
            ).decode().strip()
            print(f"  L1d:      {int(l1d) // 1024} KB")
            print(f"  L2:       {int(l2) // 1024} KB")
        except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
            pass

        print(f"\n  Note: Apple Silicon has different prefetcher behavior than Intel.")
        print(f"  M-series chips have aggressive hardware prefetchers that can")
        print(f"  detect more complex patterns than Intel's stream/stride model.")

    elif sys.platform == "linux":
        # Linux: read from /proc/cpuinfo and sysfs
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if "model name" in line:
                        print(f"  CPU:      {line.split(':')[1].strip()}")
                        break
        except FileNotFoundError:
            pass

        # Check if prefetcher control is available
        prefetcher_msr = "/dev/cpu/0/msr"
        if os.path.exists(prefetcher_msr):
            print(f"  MSR:      {prefetcher_msr} available (can control prefetchers)")
        else:
            print(f"  MSR:      not available (load msr kernel module to control prefetchers)")

        print(f"\n  To disable/enable Intel hardware prefetchers:")
        print(f"    # MSR 0x1A4 controls 4 prefetchers (bits 0-3)")
        print(f"    # Bit 0: L2 adjacent line prefetcher")
        print(f"    # Bit 1: L2 stream prefetcher (DCU)")
        print(f"    # Bit 2: L1 data prefetcher (DCU)")
        print(f"    # Bit 3: L1 stride prefetcher (DCU IP)")
        print(f"    wrmsr -a 0x1A4 0xF  # disable all")
        print(f"    wrmsr -a 0x1A4 0x0  # enable all")

    print()


def main():
    print()
    print("  DAY 32: PREFETCHING -- HIDING MEMORY LATENCY")
    print("  " + "=" * 50)
    print("  Targeting: HRT, Jane Street, Jump Trading interviews")
    print()

    print_platform_info()

    demos = [
        ("Sequential vs Random Access", demo_sequential_vs_random),
        ("Software Prefetch Simulation", demo_software_prefetch_simulation),
        ("Stride Pattern Detection", demo_stride_detection),
        ("Prefetch Distance Effects", demo_prefetch_distance),
        ("Access Pattern Comparison", demo_access_patterns),
    ]

    for i, (name, func) in enumerate(demos, 1):
        try:
            func()
        except Exception as e:
            print(f"\n  [!] Demo {i} ({name}) failed: {e}")
            print(f"      This may be platform-specific. Continuing...\n")

    # =========================================================================
    # KEY TAKEAWAYS
    # =========================================================================
    print("=" * 72)
    print("KEY TAKEAWAYS")
    print("=" * 72)
    print("""
  1. HARDWARE PREFETCHERS are your best friend for sequential and small-
     stride access patterns. They are transparent, zero-overhead, and can
     track 16-32 simultaneous streams. Design data structures to exploit
     them: use arrays, not linked lists.

  2. SOFTWARE PREFETCHING fills the gap when hardware prefetchers cannot
     help. Use __builtin_prefetch for pointer chasing (with lookahead),
     large strides, or irregular-but-predictable patterns. The key is
     that the NEXT address must be COMPUTABLE without loading data.

  3. PREFETCH DISTANCE must be tuned: too short = data not ready (stall),
     too long = data evicted (waste). Formula:
       distance = ceil(memory_latency / loop_body_time)

  4. PREFETCHING CAN HURT when it pollutes caches, wastes memory bandwidth,
     or causes conflict misses in set-associative caches. Profile with
     perf stat -e L1-dcache-load-misses,LLC-load-misses before and after
     adding software prefetches.

  5. HFT DATA STRUCTURE DESIGN for prefetch-friendliness:
     - Array-of-Structs -> Struct-of-Arrays (for column scans)
     - Linked list -> flat array with index-based "pointers"
     - Hash table -> open addressing with linear probing
     - Sort/group data by access pattern, not logical structure
     - Pack hot fields into the first 64B (one cache line)

  6. INTERVIEW SIGNAL: Know the difference between spatial locality
     (adjacent data) and temporal locality (recently used data).
     Prefetching exploits SPATIAL locality that is PREDICTABLE.
     Caching exploits TEMPORAL locality. They are complementary.
""")


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 6.3 (Prefetching) -- hardware streams and software prefetch use.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# - GCC, "Other Built-in Functions", __builtin_prefetch -- issuing
#   software prefetch hints with locality and read/write arguments.
#   https://gcc.gnu.org/onlinedocs/gcc/Other-Builtins.html
# =============================================================================
