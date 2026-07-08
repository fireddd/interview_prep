#!/usr/bin/env python3
"""
==============================================================================
DAY 28 - CACHE LINES: THE FUNDAMENTAL UNIT OF MEMORY TRANSFER
==============================================================================
Phase 4: Cache & CPU | OS Internals for HFT Interview Prep
Target firms: HRT, Jane Street, Jump Trading, Citadel, Two Sigma

==============================================================================
THEORY: WHAT IS A CACHE LINE?
==============================================================================

A cache line is the smallest unit of data transfer between main memory and
the CPU cache. On x86-64 it is 64 bytes. On Apple Silicon it is 128 bytes.
HFT production runs on x86-64, so 64 bytes is the standard interview answer.

When the CPU reads a single byte from memory, it actually fetches the entire
aligned block containing that byte. This has profound implications for data
layout and performance.

CACHE HIERARCHY (typical modern x86-64):
==========================================================================

    +--------+
    |  CPU   |  Registers: ~1 cycle, ~1 KB
    +--------+
        |
    +--------+
    | L1 Cache|  ~4 cycles,  32-48 KB per core (data + instruction)
    +--------+   Line size: 64 bytes
        |
    +--------+
    | L2 Cache|  ~12 cycles, 256 KB - 1 MB per core
    +--------+   Line size: 64 bytes
        |
    +--------+
    | L3 Cache|  ~40 cycles, 8-64 MB shared across cores
    +--------+   Line size: 64 bytes
        |
    +--------+
    |  DRAM  |  ~200+ cycles, GBs
    +--------+

CACHE LINE STRUCTURE:
==========================================================================

    x86-64: 64 bytes per line.  Apple Silicon (M1/M2/M3/M4): 128 bytes.
    HFT servers run x86-64, so 64 bytes is the interview answer.

    Address:  0x1000                                          0x103F
              |<------------------ 64 bytes (x86) ------------->|
              +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
              |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  ...
              +--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+--+
              ^                                                 ^
              |  Reading ANY byte here loads the ENTIRE line    |
              |  into the cache.                                |

    Alignment: Cache lines are aligned to their size boundary.
               x86: Line N starts at address (N * 64).
               Byte at address A belongs to line (A // line_size).

SPATIAL vs TEMPORAL LOCALITY:
==========================================================================

    SPATIAL LOCALITY:
    "If you access address X, you will likely access X+1, X+2, ... soon."

    Example: iterating through an array sequentially.
    Cache implication: one cache miss prefetches 64 bytes of useful data.

        Access:  arr[0]  arr[1]  arr[2]  ... arr[15]
                 ^MISS    ^HIT    ^HIT   ... ^HIT
                 |<---- all in same 64-byte cache line ---->|
                 (for 4-byte ints: 64/4 = 16 elements per line)

    TEMPORAL LOCALITY:
    "If you access address X, you will likely access X again soon."

    Example: a loop counter, a frequently read config value.
    Cache implication: data stays in cache between accesses (if not evicted).

STRUCTURE OF ARRAYS (SoA) vs ARRAY OF STRUCTURES (AoS):
==========================================================================

    AoS (Array of Structures) - traditional OOP layout:
    +--------+--------+--------+--------+--------+--------+
    | price1 |  vol1  | time1  | price2 |  vol2  | time2  | ...
    +--------+--------+--------+--------+--------+--------+
    ^--- struct 1 ---^^--- struct 2 ---^

    If you only need prices, you still load vol and time into cache.
    Wastes cache capacity on unused fields.

    SoA (Structure of Arrays) - columnar layout:
    +--------+--------+--------+--------+--------+--------+
    | price1 | price2 | price3 | price4 | price5 | price6 | ...
    +--------+--------+--------+--------+--------+--------+
    | vol1   | vol2   | vol3   | vol4   | vol5   | vol6   | ...
    +--------+--------+--------+--------+--------+--------+

    Reading only prices? Perfect spatial locality. Every byte in the
    cache line is useful data. 8x more prices per cache line.

    HFT RELEVANCE: Market data feeds often process one field at a time
    (e.g., update all mid prices). SoA layout means the hot loop touches
    only the relevant array, maximizing cache utilization.

STRIDE ACCESS AND CACHE UTILIZATION:
==========================================================================

    Stride 1 (sequential): Every element in the cache line is used.
    Utilization = 100%

        Line: [e0][e1][e2][e3][e4][e5][e6][e7]  (8 x 8-byte doubles)
               ^    ^    ^    ^    ^    ^    ^    ^   all accessed

    Stride 8 (every 8th element for 8-byte data = every 64 bytes):
    One element per cache line. Utilization = 12.5%

        Line: [e0][..][..][..][..][..][..][..]  only e0 accessed
               ^                                  then next line...

    Stride 16: One element per TWO cache lines. Utilization = 6.25%
    This is catastrophic for performance.

==============================================================================
INTERVIEW Q&A
==============================================================================

Q: What is a cache line and how big is it on x86?
A: A cache line is the smallest unit of data transferred between main memory
   and CPU cache. On x86-64, it is 64 bytes (defined by CLFLUSH). When the
   CPU accesses any byte, the entire aligned block is fetched. Apple
   Silicon uses 128-byte lines, but HFT production is x86-64 so 64 bytes
   is the answer. The line size is the same across L1/L2/L3. Knowing this
   lets you pack hot data into fewer lines and align structures to avoid
   straddling line boundaries.

Q: Explain spatial locality vs temporal locality with examples.
A: Spatial locality means nearby addresses are accessed close in time.
   Example: sequential array iteration. The CPU prefetcher detects
   sequential patterns and loads lines ahead of demand.
   Temporal locality means the same address is accessed repeatedly.
   Example: a loop counter or a hot variable. The data stays in L1
   across iterations. In HFT, the order book's best bid/ask exhibits
   strong temporal locality (read every tick), while scanning all
   price levels is spatial. Good code maximizes both.

Q: What is the difference between SoA and AoS for cache performance?
A: AoS groups all fields of one entity contiguously. If you only process
   one field, you waste cache bandwidth loading unused fields. SoA groups
   each field into its own array, so processing one field achieves perfect
   spatial locality. For N entities with F fields of size S:
   - AoS processes one field: touches N * F * S bytes, uses only N * S.
   - SoA processes one field: touches N * S bytes, uses N * S.
   The cache efficiency ratio is 1/F for AoS vs 1.0 for SoA when
   processing a single field. In HFT, SoA is preferred for hot paths
   where you compute across one dimension (e.g., all prices).

Q: How does stride access pattern affect cache utilization?
A: For elements of size E and cache line size L (64 bytes):
   - Stride 1: L/E elements per line are all used. 100% utilization.
   - Stride S (where S*E < L): L/(S*E) elements used. Utilization = 1/S.
   - Stride S (where S*E >= L): at most 1 element per line.
     Utilization = E/L (e.g., 8/64 = 12.5% for doubles).
   Large strides cause capacity misses because each access pollutes a
   full cache line for a single element, evicting other useful data.
   In HFT, matrix traversals (e.g., correlation matrices) should be
   done in row-major order to match C/Python memory layout.

==============================================================================
DEMOS
==============================================================================
"""

import ctypes
import time
import platform
import subprocess
import struct
import sys
import os
import array


# ---------------------------------------------------------------------------
# Utility: detect cache line size at runtime
# ---------------------------------------------------------------------------

def detect_cache_line_size():
    """Return the system's cache line size in bytes. Defaults to 64."""
    system = platform.system()
    try:
        if system == "Darwin":
            r = subprocess.run(["sysctl", "-n", "hw.cachelinesize"],
                               capture_output=True, text=True, timeout=5)
            if r.returncode == 0:
                return int(r.stdout.strip())
        elif system == "Linux":
            path = "/sys/devices/system/cpu/cpu0/cache/index0/coherency_line_size"
            if os.path.exists(path):
                with open(path) as f:
                    return int(f.read().strip())
    except (ValueError, OSError, subprocess.TimeoutExpired):
        pass
    return 64  # x86-64 default


CACHE_LINE_SIZE = detect_cache_line_size()


# ---------------------------------------------------------------------------
# Utility: high-resolution timer
# ---------------------------------------------------------------------------

def _get_timer():
    """Return the best available high-resolution timer."""
    return time.perf_counter_ns  # Python 3.7+


timer_ns = _get_timer()


def fmt_ns(ns):
    """Format nanoseconds for display."""
    if ns < 1_000:
        return f"{ns:.1f} ns"
    elif ns < 1_000_000:
        return f"{ns / 1_000:.2f} us"
    elif ns < 1_000_000_000:
        return f"{ns / 1_000_000:.2f} ms"
    else:
        return f"{ns / 1_000_000_000:.3f} s"


def run_demo(title, func):
    """Run a demo with a header."""
    sep = "=" * 70
    print(f"\n{sep}")
    print(f"  DEMO: {title}")
    print(sep)
    func()
    print()


# ===========================================================================
# DEMO 1: Detect Cache Line Size from the System
# ===========================================================================

def demo_detect_cache_line_size():
    """
    Query the OS for cache line size and cache hierarchy information.
    Works on macOS (sysctl) and Linux (/sys/devices/system/cpu/).
    """
    system = platform.system()
    machine = platform.machine()

    print(f"\n  Platform: {system} ({machine})")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  Pointer:  {struct.calcsize('P') * 8}-bit")

    if system == "Darwin":
        # macOS: use sysctl
        queries = {
            "hw.cachelinesize":   "Cache Line Size",
            "hw.l1dcachesize":    "L1 Data Cache",
            "hw.l1icachesize":    "L1 Instruction Cache",
            "hw.l2cachesize":     "L2 Cache",
            "hw.l3cachesize":     "L3 Cache",
            "hw.memsize":         "Physical Memory",
            "machdep.cpu.brand_string": "CPU",
            "hw.perflevel0.l1dcachesize": "P-core L1D (Apple Silicon)",
            "hw.perflevel1.l1dcachesize": "E-core L1D (Apple Silicon)",
        }

        print("\n  Cache Hierarchy (from sysctl):")
        print("  " + "-" * 50)

        for key, label in queries.items():
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0 and result.stdout.strip():
                    val = result.stdout.strip()
                    # Format byte sizes
                    try:
                        num = int(val)
                        if num >= 1024 * 1024:
                            formatted = f"{num // (1024 * 1024)} MB"
                        elif num >= 1024:
                            formatted = f"{num // 1024} KB"
                        else:
                            formatted = f"{num} bytes"
                        print(f"    {label:.<35s} {formatted}")
                    except ValueError:
                        print(f"    {label:.<35s} {val}")
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

    elif system == "Linux":
        # Linux: read from /sys
        print("\n  Cache Hierarchy (from /sys):")
        print("  " + "-" * 50)

        cpu_base = "/sys/devices/system/cpu/cpu0/cache"
        if os.path.exists(cpu_base):
            index = 0
            while True:
                idx_path = f"{cpu_base}/index{index}"
                if not os.path.exists(idx_path):
                    break
                try:
                    with open(f"{idx_path}/type") as f:
                        cache_type = f.read().strip()
                    with open(f"{idx_path}/level") as f:
                        level = f.read().strip()
                    with open(f"{idx_path}/size") as f:
                        size = f.read().strip()
                    with open(f"{idx_path}/coherency_line_size") as f:
                        line_size = f.read().strip()

                    label = f"L{level} {cache_type}"
                    print(f"    {label:.<35s} {size}, line={line_size} bytes")
                except (IOError, OSError):
                    pass
                index += 1
        else:
            # Fallback: getconf
            try:
                result = subprocess.run(
                    ["getconf", "LEVEL1_DCACHE_LINESIZE"],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    print(f"    Cache line size: {result.stdout.strip()} bytes")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                print("    Could not determine cache parameters.")
    else:
        print(f"  Unsupported platform: {system}")
        return

    print(f"\n  NOTE: x86-64 cache line = 64 bytes. Apple Silicon = 128 bytes.")
    print(f"        HFT production servers are x86-64, so 64B is the answer.")
    print(f"        Prefetch, invalidate, writeback -- all operate per line.")
    print(f"        Demos below use the system-detected line size where relevant.")


# ===========================================================================
# DEMO 2: Sequential vs Strided Access -- Spatial Locality Effects
# ===========================================================================

def demo_stride_access_patterns():
    """
    Measure access times for different stride patterns over a large array.
    Demonstrates that sequential access (stride=1) is fastest due to
    spatial locality: each cache line miss loads 64 bytes of useful data.
    """
    # Use a large array to exceed L1/L2 cache
    # 4 million 8-byte doubles = 32 MB (exceeds typical L3)
    N = 4_000_000
    ELEM_SIZE = 8  # bytes per double

    CLS = CACHE_LINE_SIZE
    print(f"\n  Array: {N:,} doubles = {N * ELEM_SIZE / (1024*1024):.0f} MB")
    print(f"  Element size: {ELEM_SIZE} bytes, cache line: {CLS} bytes")
    print(f"  Elements per cache line: {CLS // ELEM_SIZE}")
    print()

    # Allocate using ctypes for precise memory layout
    ArrayType = ctypes.c_double * N
    arr = ArrayType()

    # Initialize
    for i in range(0, N, 1024):
        arr[i] = float(i)

    strides = [1, 2, 4, 8, 16, 32, 64]
    results = []

    print(f"  {'Stride':>8s} {'Elements':>10s} {'Time':>12s} {'ns/elem':>10s} "
          f"{'Cache util':>12s} {'Slowdown':>10s}")
    print(f"  {'-'*8:>8s} {'-'*10:>10s} {'-'*12:>12s} {'-'*10:>10s} "
          f"{'-'*12:>12s} {'-'*10:>10s}")

    baseline_rate = None

    for stride in strides:
        # Number of elements we actually touch
        n_accessed = N // stride
        # Ensure enough iterations for stable timing
        if n_accessed < 1000:
            continue

        # Warm up
        total = 0.0
        for i in range(0, N, stride):
            total += arr[i]

        # Timed run -- multiple passes for stability
        passes = 3
        t_start = timer_ns()
        for _ in range(passes):
            total = 0.0
            for i in range(0, N, stride):
                total += arr[i]
        t_end = timer_ns()

        elapsed_ns = (t_end - t_start) / passes
        ns_per_elem = elapsed_ns / n_accessed

        # Cache utilization: fraction of loaded bytes actually used
        # Stride 1: all elements per line used = 100%
        # Stride S: we use fewer elements from each fetched line
        bytes_per_stride = stride * ELEM_SIZE
        if bytes_per_stride <= CLS:
            elems_per_line = CLS // ELEM_SIZE
            used_per_line = max(1, elems_per_line // stride)
            utilization = used_per_line / elems_per_line
        else:
            utilization = ELEM_SIZE / CLS  # one element per line or worse

        if baseline_rate is None:
            baseline_rate = ns_per_elem

        slowdown = ns_per_elem / baseline_rate if baseline_rate else 1.0

        results.append((stride, n_accessed, elapsed_ns, ns_per_elem,
                         utilization, slowdown))

        print(f"  {stride:>8d} {n_accessed:>10,d} {fmt_ns(elapsed_ns):>12s} "
              f"{ns_per_elem:>10.1f} {utilization:>11.1%} "
              f"{slowdown:>9.1f}x")

    # Prevent dead code elimination
    if total == -999.999:
        print(total)

    print(f"\n  KEY INSIGHT: Stride-1 access is fastest because each cache")
    print(f"  line miss loads 8 consecutive doubles (64B / 8B = 8 elements).")
    print(f"  At stride 8+, every access is a new cache line fetch.")
    print(f"  The slowdown reflects the cost of poor spatial locality.")


# ===========================================================================
# DEMO 3: Structure of Arrays (SoA) vs Array of Structures (AoS)
# ===========================================================================

def demo_soa_vs_aos():
    """
    Compare cache performance of SoA vs AoS layout when processing
    a single field across many records. Models an HFT scenario:
    computing the average mid-price across N instruments.
    """
    N = 500_000
    PASSES = 5

    print(f"\n  Scenario: {N:,} market data records, each with 8 fields")
    print(f"  Task: compute sum of one field (price) across all records")
    print(f"  Passes: {PASSES}")
    print()

    # -----------------------------------------------------------------------
    # AoS layout: struct { price, volume, bid, ask, ts, seq, flags, pad }
    # Each struct = 8 doubles = 64 bytes (one full cache line)
    # -----------------------------------------------------------------------
    FIELDS_PER_STRUCT = 8

    print("  AoS layout: [price|vol|bid|ask|ts|seq|flags|pad] x N")
    print(f"    Struct size: {FIELDS_PER_STRUCT * 8} bytes (= 1 cache line)")
    print(f"    Total memory: {N * FIELDS_PER_STRUCT * 8 / (1024*1024):.1f} MB")

    AoSType = ctypes.c_double * (N * FIELDS_PER_STRUCT)
    aos_data = AoSType()

    # Fill price field (index 0 of each struct)
    for i in range(N):
        aos_data[i * FIELDS_PER_STRUCT] = 100.0 + (i % 1000) * 0.01

    # Warm up
    total = 0.0
    for i in range(N):
        total += aos_data[i * FIELDS_PER_STRUCT]

    # Timed AoS access
    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(N):
            total += aos_data[i * FIELDS_PER_STRUCT]
    t_end = timer_ns()
    aos_ns = (t_end - t_start) / PASSES
    aos_per = aos_ns / N

    print(f"    Time per pass:    {fmt_ns(aos_ns)}")
    print(f"    Per element:      {aos_per:.1f} ns")
    print(f"    Cache util:       {1/FIELDS_PER_STRUCT:.1%} "
          f"(only price used, {FIELDS_PER_STRUCT - 1} fields wasted)")
    print()

    # -----------------------------------------------------------------------
    # SoA layout: separate arrays for each field
    # -----------------------------------------------------------------------
    print("  SoA layout: prices[N], volumes[N], bids[N], ... (separate arrays)")
    print(f"    Price array:  {N * 8 / (1024*1024):.1f} MB")
    print(f"    Total memory: {N * FIELDS_PER_STRUCT * 8 / (1024*1024):.1f} MB (same total)")

    PriceArrayType = ctypes.c_double * N
    soa_prices = PriceArrayType()

    # Fill
    for i in range(N):
        soa_prices[i] = 100.0 + (i % 1000) * 0.01

    # Warm up
    total = 0.0
    for i in range(N):
        total += soa_prices[i]

    # Timed SoA access
    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(N):
            total += soa_prices[i]
    t_end = timer_ns()
    soa_ns = (t_end - t_start) / PASSES
    soa_per = soa_ns / N

    print(f"    Time per pass:    {fmt_ns(soa_ns)}")
    print(f"    Per element:      {soa_per:.1f} ns")
    print(f"    Cache util:       100% (every byte in line is a price)")
    print()

    speedup = aos_ns / soa_ns if soa_ns > 0 else 0
    print(f"  RESULT: SoA is {speedup:.2f}x faster for single-field scan")
    print(f"          Memory bandwidth savings: "
          f"{(1 - 1/speedup)*100:.0f}% fewer cache misses")
    print()
    print(f"  HFT INSIGHT: When your hot loop touches only one field")
    print(f"  (e.g., scanning all prices to find best bid), SoA layout")
    print(f"  packs {FIELDS_PER_STRUCT}x more useful data per cache line.")
    print(f"  This is why columnar data stores dominate analytics.")

    if total == -999.999:
        print(total)


# ===========================================================================
# DEMO 4: Alignment Effects on Access Patterns
# ===========================================================================

def demo_alignment_effects():
    """
    Demonstrate the cost of misaligned access by comparing access to
    aligned vs misaligned data within cache lines. Shows that crossing
    a cache line boundary requires loading two lines instead of one.
    """
    # We simulate alignment effects using ctypes buffer with offsets
    N = 1_000_000
    PASSES = 5

    print(f"\n  Concept: Accessing a value that straddles two cache lines")
    print(f"  requires the CPU to load BOTH lines, doubling memory traffic.")
    print()
    print(f"    Aligned (within one line):      Misaligned (crosses boundary):")
    print(f"    +-------+-------+               +-------+-------+")
    print(f"    | Line N          |              | Line N | Line N+1|")
    print(f"    | [  value  ]     |              |    [val|ue]      |")
    print(f"    +-------+-------+               +-------+-------+")
    print(f"    1 line loaded                    2 lines loaded")
    print()

    # Use Python array module for a more controlled test
    # Create a large array and access it at different alignments
    ARRAY_SIZE = N
    ELEM_SIZE = 8  # double

    # Aligned access: sequential doubles
    aligned = array.array('d', [0.0]) * ARRAY_SIZE
    for i in range(ARRAY_SIZE):
        aligned[i] = float(i)

    # Measure aligned sequential access
    total = 0.0
    for i in range(ARRAY_SIZE):
        total += aligned[i]

    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(ARRAY_SIZE):
            total += aligned[i]
    t_end = timer_ns()
    aligned_ns = (t_end - t_start) / PASSES

    print(f"  Test: {ARRAY_SIZE:,} elements, {PASSES} passes each")
    print()

    # Demonstrate cache line boundary effects using stride patterns
    # Access every 64/8 = 8th element (one per cache line, aligned)
    stride_aligned = 8  # hits offset 0 in each line
    n_accessed = ARRAY_SIZE // stride_aligned

    total = 0.0
    for i in range(0, ARRAY_SIZE, stride_aligned):
        total += aligned[i]

    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(0, ARRAY_SIZE, stride_aligned):
            total += aligned[i]
    t_end = timer_ns()
    stride8_ns = (t_end - t_start) / PASSES

    # Access at offset within line: stride 8, but starting at offset 7
    # This accesses the LAST element in each cache line
    total = 0.0
    for i in range(7, ARRAY_SIZE, stride_aligned):
        total += aligned[i]

    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(7, ARRAY_SIZE, stride_aligned):
            total += aligned[i]
    t_end = timer_ns()
    stride8_off7_ns = (t_end - t_start) / PASSES

    # Access pairs that straddle cache lines
    # Element at offset 7 and 8 cross a 64-byte boundary
    total = 0.0
    for i in range(0, ARRAY_SIZE - 1, stride_aligned):
        idx = i + 7
        if idx + 1 < ARRAY_SIZE:
            total += aligned[idx] + aligned[idx + 1]

    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(0, ARRAY_SIZE - 1, stride_aligned):
            idx = i + 7
            if idx + 1 < ARRAY_SIZE:
                total += aligned[idx] + aligned[idx + 1]
    t_end = timer_ns()
    boundary_ns = (t_end - t_start) / PASSES

    # Access pairs within same cache line
    total = 0.0
    for i in range(0, ARRAY_SIZE - 1, stride_aligned):
        total += aligned[i] + aligned[i + 1]

    t_start = timer_ns()
    for _ in range(PASSES):
        total = 0.0
        for i in range(0, ARRAY_SIZE - 1, stride_aligned):
            total += aligned[i] + aligned[i + 1]
    t_end = timer_ns()
    sameline_ns = (t_end - t_start) / PASSES

    print(f"  {'Pattern':.<45s} {'Time':>12s}")
    print(f"  {'Sequential (stride 1)':.<45s} {fmt_ns(aligned_ns):>12s}")
    print(f"  {'Stride 8, offset 0 (line start)':.<45s} {fmt_ns(stride8_ns):>12s}")
    print(f"  {'Stride 8, offset 7 (line end)':.<45s} {fmt_ns(stride8_off7_ns):>12s}")
    print(f"  {'Pair access within same line (0,1)':.<45s} {fmt_ns(sameline_ns):>12s}")
    print(f"  {'Pair access crossing boundary (7,8)':.<45s} {fmt_ns(boundary_ns):>12s}")

    if sameline_ns > 0 and boundary_ns > 0:
        ratio = boundary_ns / sameline_ns
        print(f"\n  Boundary-crossing pair / same-line pair: {ratio:.2f}x")

    print(f"\n  INSIGHT: When data structures are aligned to cache line")
    print(f"  boundaries, accesses stay within a single line. Misaligned")
    print(f"  structures that straddle boundaries cause extra cache traffic.")
    print(f"  In HFT, critical structs (order, quote) should be aligned")
    print(f"  to 64-byte boundaries using alignas(64) in C/C++.")

    if total == -999.999:
        print(total)


# ===========================================================================
# DEMO 5: Working Set Size vs Cache Level Effects
# ===========================================================================

def demo_working_set_vs_cache():
    """
    Vary the working set size and measure access latency to reveal
    the cache hierarchy. As data exceeds L1, L2, L3 capacity, access
    time jumps up in steps.
    """
    print(f"\n  Concept: As working set exceeds each cache level,")
    print(f"  access time increases in discrete steps:")
    print()
    print(f"    ns |")
    print(f"       |                              .......  DRAM")
    print(f"       |                     .........         L3")
    print(f"       |            .........                  L2")
    print(f"       |  ..........                           L1")
    print(f"       +--+--------+---------+--------+----->")
    print(f"         32K     256K       8M       32M  size")
    print()

    # Working set sizes: powers of 2 from 4 KB to 64 MB
    sizes_kb = [4, 8, 16, 32, 64, 128, 256, 512,
                1024, 2048, 4096, 8192, 16384, 32768, 65536]

    # Number of accesses per test (keep constant for fair comparison)
    TOTAL_ACCESSES = 2_000_000

    print(f"  {'Working Set':>14s} {'Time/access':>14s} {'Relative':>10s}  Bar")
    print(f"  {'-'*14:>14s} {'-'*14:>14s} {'-'*10:>10s}  ---")

    baseline = None
    results = []

    for size_kb in sizes_kb:
        n_elements = (size_kb * 1024) // 8  # 8 bytes per double
        if n_elements < 8:
            continue

        # Create array of this working set size
        ArrType = ctypes.c_double * n_elements
        arr = ArrType()

        # Initialize
        for i in range(n_elements):
            arr[i] = float(i)

        # Random-ish access pattern using a simple LCG to defeat prefetcher
        # LCG: next = (a * current + c) % n
        # Use a stride that's coprime with n_elements
        a = 2654435761  # Knuth's multiplicative hash constant
        c = 1

        # Warm up
        idx = 0
        total = 0.0
        for _ in range(min(TOTAL_ACCESSES, n_elements * 4)):
            idx = (a * idx + c) % n_elements
            total += arr[idx]

        # Timed pseudo-random access
        idx = 0
        total = 0.0
        t_start = timer_ns()
        for _ in range(TOTAL_ACCESSES):
            idx = (a * idx + c) % n_elements
            total += arr[idx]
        t_end = timer_ns()

        elapsed_ns = t_end - t_start
        ns_per_access = elapsed_ns / TOTAL_ACCESSES

        if baseline is None:
            baseline = ns_per_access

        relative = ns_per_access / baseline if baseline else 1.0
        results.append((size_kb, ns_per_access, relative))

        # Visual bar
        bar_len = int(relative * 4)
        bar = "#" * min(bar_len, 60)

        # Size label
        if size_kb >= 1024:
            size_label = f"{size_kb // 1024} MB"
        else:
            size_label = f"{size_kb} KB"

        print(f"  {size_label:>14s} {ns_per_access:>11.1f} ns {relative:>9.2f}x  {bar}")

    print()

    # Try to identify cache boundaries
    if len(results) >= 3:
        print(f"  Cache boundary detection (large relative jumps):")
        for i in range(1, len(results)):
            prev_size, _, prev_rel = results[i - 1]
            curr_size, _, curr_rel = results[i]
            jump = curr_rel / prev_rel if prev_rel > 0 else 1.0
            if jump > 1.3:
                if curr_size >= 1024:
                    label = f"{curr_size // 1024} MB"
                else:
                    label = f"{curr_size} KB"
                print(f"    Jump at ~{label}: {jump:.2f}x increase "
                      f"(likely L-cache boundary)")

    print(f"\n  NOTE: Python overhead masks some effects. In C, the steps")
    print(f"  are dramatic: L1 ~1ns, L2 ~4ns, L3 ~12ns, DRAM ~60ns.")
    print(f"  Even through Python, the trend should be visible.")
    print(f"\n  HFT INSIGHT: Keep your hot working set under L1 size (32 KB).")
    print(f"  Order book top-of-book for ~50 instruments fits in L1.")
    print(f"  Full book data may spill to L2/L3 -- profile to verify.")

    if total == -999.999:
        print(total)


# ===========================================================================
# MAIN
# ===========================================================================

def main():
    print("""
 ============================================================================
   DAY 28: CACHE LINES - THE FUNDAMENTAL UNIT OF MEMORY TRANSFER
 ============================================================================
   Phase 4: Cache & CPU | HFT Interview Prep
   Platform: {} ({})
 ============================================================================
    """.format(platform.system(), platform.machine()))

    demos = [
        ("Detect Cache Line Size", demo_detect_cache_line_size),
        ("Sequential vs Strided Access (Spatial Locality)",
         demo_stride_access_patterns),
        ("SoA vs AoS Layout Comparison", demo_soa_vs_aos),
        ("Alignment Effects on Access Patterns", demo_alignment_effects),
        ("Working Set Size vs Cache Hierarchy", demo_working_set_vs_cache),
    ]

    if len(sys.argv) > 1:
        try:
            idx = int(sys.argv[1]) - 1
            if 0 <= idx < len(demos):
                run_demo(*demos[idx])
            else:
                print(f"  Demo number must be 1-{len(demos)}")
        except ValueError:
            print(f"  Usage: {sys.argv[0]} [demo_number 1-{len(demos)}]")
    else:
        for title, func in demos:
            run_demo(title, func)

    print("""
 ============================================================================
  KEY TAKEAWAYS FOR HFT INTERVIEWS
 ============================================================================

  1. CACHE LINE SIZE: 64 bytes on x86-64 and Apple Silicon. This is the
     atomic unit of memory transfer. You MUST know this number.

  2. SPATIAL LOCALITY: Sequential access patterns are dramatically faster
     than strided access because each cache miss loads 64 bytes of
     adjacent, soon-to-be-needed data.

  3. SoA vs AoS: When processing one field across many records, Structure
     of Arrays eliminates wasted cache bandwidth. This is why HFT systems
     use columnar layouts for market data.

  4. ALIGNMENT: Data structures should be aligned to cache line boundaries
     to prevent a single access from loading two cache lines. Use
     alignas(64) in C++, __attribute__((aligned(64))) in C.

  5. WORKING SET: Keep your hot data under L1 cache size (~32 KB).
     Know your cache hierarchy sizes and profile to verify your data
     fits. Cache misses to DRAM cost 200+ cycles -- unacceptable in
     the hot path of a trading system.

  6. FALSE SHARING: Two threads writing to different variables on the
     same cache line cause constant invalidation traffic. Pad shared
     data to 64-byte boundaries. (Covered in depth on Day 29.)

  7. PREFETCHING: Modern CPUs detect sequential and strided patterns
     and prefetch cache lines ahead of demand. Irregular access patterns
     defeat the prefetcher, causing stalls.
 ============================================================================
    """)


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 3 (CPU Caches) -- cache-line size, alignment, and line fills.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# - Igor Ostrovsky, "Gallery of Processor Cache Effects" -- Examples 1-2
#   reproduce line-size and stride effects with plain loops.
#   http://igoro.com/archive/gallery-of-processor-cache-effects/
# =============================================================================
