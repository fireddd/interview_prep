#!/usr/bin/env python3
"""
===============================================================================
 DAY 27 : CACHE HIERARCHY -- L1 / L2 / L3 AND ASSOCIATIVITY
===============================================================================

THEORY
------
Every modern x86 processor hides DRAM latency behind a multi-level SRAM cache
hierarchy.  In high-frequency trading, the difference between an L1 hit (< 1 ns)
and an L3 miss (~100 ns) is the difference between placing a quote first and
being arbitraged.

TYPICAL CACHE HIERARCHY (Intel / AMD, per-core view)
-----------------------------------------------------

        +-------+     +-------+
        | L1i   |     | L1d   |      <-- private per-core, split I/D
        | 32 KB |     | 32 KB |          latency ~ 1 ns  (4-5 cycles)
        +---+---+     +---+---+
            |             |
            +------+------+
                   |
              +----+----+
              |   L2    |             <-- private per-core (unified)
              | 256 KB  |                 latency ~ 4 ns  (12-14 cycles)
              +----+----+
                   |
        +----------+----------+
        |       L3 (LLC)      |       <-- shared across cores
        |     8-64 MB         |           latency ~ 10-40 ns  (30-70 cycles)
        +----------+----------+
                   |
        +----------+----------+
        |       DRAM          |       <-- off-chip
        |     GB range        |           latency ~ 60-100 ns  (200+ cycles)
        +---------------------+

CACHE ORGANISATION
------------------
A cache with S sets, E lines per set, and B bytes per block:

    Capacity = S x E x B

    Address bits:  [ Tag | Set Index | Block Offset ]
                     t      s = log2(S)   b = log2(B)

    Direct-mapped       : E = 1   (one line per set, fast, high conflict)
    Set-associative     : E = 2,4,8,16 ...  (balance)
    Fully-associative   : S = 1   (one huge set, low conflict, slow lookup)

    Typical x86 config:
        L1d:  64 sets x 8 ways x 64 B  = 32 KB   (8-way set-associative)
        L2 : 1024 sets x 4 ways x 64 B = 256 KB   (4-way set-associative)
        L3 : varies, 16-way set-associative is common

WHY SEPARATE L1 INSTRUCTION AND DATA CACHES?
    - The CPU pipeline fetches instructions and data *simultaneously*.
    - A unified L1 would create a structural hazard (two ports or stalls).
    - Separate L1i/L1d lets fetch + load/store proceed in parallel.
    - L1i can be optimised for sequential access patterns.
    - L1d can be optimised for random access / store forwarding.

CACHE LINE (BLOCK) SIZE
    - Nearly universal: 64 bytes on x86.
    - Prefetchers pull in adjacent lines speculatively.
    - Spatial locality: accessing one int brings in 15 neighbours.

HFT RELEVANCE
    - Hot-path code + data MUST fit in L1.  Exceeding L1 adds ~3 ns/access.
    - Order book data structures are designed around cache-line alignment.
    - False sharing across cache lines between threads is a latency killer.
    - NUMA-local memory avoids remote-socket L3 + interconnect overhead.
    - Kernel bypass (DPDK / UMEM) keeps NIC data in L1/L2.


===============================================================================
 INTERVIEW Q & A  (targeting HRT / Jane Street / Jump Trading)
===============================================================================

Q1: What are the typical cache sizes and latencies on a modern x86 processor?
A:  L1 data/instruction: 32-48 KB each, ~1 ns (4-5 cycles).
    L2 (unified, per-core): 256 KB - 1 MB, ~4 ns (12-14 cycles).
    L3 (shared, last-level): 8-64 MB, ~10-40 ns (30-70 cycles).
    DRAM: GB-scale, ~60-100 ns (200+ cycles).
    The key insight for HFT: an L1 hit is ~100x faster than a DRAM access.
    Every cache miss on a hot path costs roughly 100 ns -- enough time for
    light to travel 30 metres or a modern CPU to execute ~300 instructions.

Q2: What is the difference between direct-mapped, set-associative, and
    fully-associative caches?
A:  Direct-mapped (E=1): each address maps to exactly one cache line.
        + Fastest lookup (no comparisons needed beyond one tag check).
        - Highest conflict-miss rate (two addresses mapping to the same set
          cause thrashing even when the cache has room elsewhere).
    Set-associative (E=2,4,8,...): each address maps to a set of E lines.
        + Good balance of lookup speed and conflict reduction.
        - Needs E tag comparators per lookup (parallelised in HW).
    Fully-associative (S=1): any line can go anywhere.
        + Lowest conflict-miss rate (eviction only on capacity).
        - Needs N comparators (or CAM) -- only practical for small caches
          like TLBs, victim caches, or store buffers.
    Modern L1d caches are typically 8-way set-associative because 8-way
    nearly eliminates conflict misses for most workloads while keeping
    lookup latency at 4-5 cycles.

Q3: Why do we have separate L1 instruction and data caches?
A:  The instruction fetch unit and the load/store unit operate in parallel
    in a superscalar pipeline.  A unified L1 would create a structural
    hazard -- either needing a dual-ported SRAM (expensive in area and
    power) or stalling one of the two units.  Splitting into L1i and L1d:
      - Removes the structural hazard entirely.
      - Lets L1i be optimised for sequential, read-only access.
      - Lets L1d be optimised for random read/write, store forwarding,
        and coherence (MESI/MOESI protocol).
    L2 and below are unified because the bandwidth demand is lower and
    the extra die area of duplication is not justified.

Q4: How does cache associativity affect performance?
A:  Higher associativity reduces conflict misses but increases:
      - Lookup latency (more tag comparisons, though parallelised).
      - Power consumption (more SRAM banks activated per access).
      - Die area (more comparators, muxes, LRU tracking).
    Empirical rule of thumb (from Hennessy & Patterson):
      - 2-way has ~85% of the miss rate of direct-mapped.
      - 4-way has ~95% of the miss rate of 2-way.
      - Beyond 8-way, diminishing returns for most workloads.
    In HFT, the practical implication is: if your hot-path working set
    exceeds the number of sets x line size, associativity determines
    whether you get conflict misses.  Aligning critical data structures
    to avoid set collisions is a real optimisation in latency-sensitive
    code.

===============================================================================
"""

import sys
import os
import time
import struct
import platform
import subprocess
import random
import array
import math
from collections import OrderedDict


# ---------------------------------------------------------------------------
#  Utility helpers
# ---------------------------------------------------------------------------

def banner(title: str) -> None:
    """Print a section banner."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width + "\n")


def is_macos() -> bool:
    return platform.system() == "Darwin"


def is_linux() -> bool:
    return platform.system() == "Linux"


# ===========================================================================
#  DEMO 1: Read cache hierarchy info from the OS
# ===========================================================================

def demo_read_cache_info():
    """
    Read cache sizes, line sizes, and associativity from the OS.

    macOS:  sysctl hw.l1icachesize, hw.l2cachesize, etc.
    Linux:  /sys/devices/system/cpu/cpu0/cache/index{0,1,2,3}/
    """
    banner("DEMO 1: Read Cache Hierarchy Info from the OS")

    if is_macos():
        _read_cache_info_macos()
    elif is_linux():
        _read_cache_info_linux()
    else:
        print(f"[!] Unsupported platform: {platform.system()}")
        print("    This demo requires macOS (sysctl) or Linux (/sys/devices).")


def _read_cache_info_macos():
    """Read cache info via sysctl on macOS."""
    keys = [
        ("hw.l1icachesize",     "L1 Instruction Cache Size"),
        ("hw.l1dcachesize",     "L1 Data Cache Size"),
        ("hw.l2cachesize",      "L2 Cache Size"),
        ("hw.l3cachesize",      "L3 Cache Size"),
        ("hw.cachelinesize",    "Cache Line Size"),
        ("hw.ncpu",             "Logical CPUs"),
        ("hw.physicalcpu",      "Physical CPUs"),
        ("machdep.cpu.cache.L2_associativity", "L2 Associativity"),
    ]

    print("Cache hierarchy (via sysctl):\n")
    print(f"  {'Parameter':<42} {'Value':>12}")
    print(f"  {'-'*42} {'-'*12}")

    for sysctl_key, label in keys:
        try:
            result = subprocess.run(
                ["sysctl", "-n", sysctl_key],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                raw = result.stdout.strip()
                val = int(raw)
                if "cachesize" in sysctl_key.lower():
                    if val >= 1024 * 1024:
                        display = f"{val // (1024*1024)} MB ({val:,} B)"
                    elif val >= 1024:
                        display = f"{val // 1024} KB ({val:,} B)"
                    else:
                        display = f"{val} B"
                elif "linesize" in sysctl_key.lower():
                    display = f"{val} bytes"
                else:
                    display = str(val)
                print(f"  {label:<42} {display:>12}")
            else:
                print(f"  {label:<42} {'(n/a)':>12}")
        except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
            print(f"  {label:<42} {'(error)':>12}")

    # Additional Apple Silicon / Intel-specific info
    try:
        result = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            print(f"\n  CPU: {result.stdout.strip()}")
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    print()
    print("  Note: Apple Silicon reports L1/L2 per-core (performance cores).")
    print("  Intel Macs report L3 as total shared cache.")


def _read_cache_info_linux():
    """Read cache info from sysfs on Linux."""
    base = "/sys/devices/system/cpu/cpu0/cache"
    if not os.path.isdir(base):
        print("[!] sysfs cache info not available.")
        return

    print("Cache hierarchy (via sysfs):\n")
    print(f"  {'Index':<8} {'Type':<15} {'Level':<8} {'Size':>10} "
          f"{'Line Size':>12} {'Assoc':>8} {'Sets':>10}")
    print(f"  {'-'*8} {'-'*15} {'-'*8} {'-'*10} {'-'*12} {'-'*8} {'-'*10}")

    for idx in range(8):
        index_dir = os.path.join(base, f"index{idx}")
        if not os.path.isdir(index_dir):
            break

        def read_attr(name):
            path = os.path.join(index_dir, name)
            try:
                with open(path) as f:
                    return f.read().strip()
            except (OSError, IOError):
                return "?"

        cache_type = read_attr("type")
        level = read_attr("level")
        size = read_attr("size")
        line_size = read_attr("coherency_line_size")
        assoc = read_attr("ways_of_associativity")
        num_sets = read_attr("number_of_sets")

        print(f"  {idx:<8} {cache_type:<15} {'L'+level:<8} {size:>10} "
              f"{line_size+' B':>12} {assoc+'-way':>8} {num_sets:>10}")


# ===========================================================================
#  DEMO 2: Cache size effects on array traversal latency
# ===========================================================================

def demo_cache_size_effects():
    """
    Demonstrate how access latency increases as the working set exceeds
    each cache level.

    Strategy:
        - Allocate arrays of increasing size (4 KB -> 64 MB).
        - Perform random reads from each array.
        - Measure average access time.
        - Expect step-like latency increases at L1, L2, L3 boundaries.

    This is a classic microbenchmark used in computer architecture courses
    and is directly relevant to HFT: if your order book exceeds L2, every
    lookup costs 10-40 ns instead of 4 ns.
    """
    banner("DEMO 2: Cache Size Effects on Array Traversal Latency")

    # Array sizes: powers of 2 from 4 KB to 32 MB
    sizes_kb = [4, 8, 16, 32, 64, 128, 256, 512,
                1024, 2048, 4096, 8192, 16384, 32768]

    num_accesses = 500_000  # number of random reads per size
    results = []

    print("Measuring random-access latency across different working set sizes.")
    print("Each test performs {:,} random reads.\n".format(num_accesses))
    print(f"  {'Size':>10}  {'Avg Latency':>14}  {'Relative':>10}  {'Likely Level'}")
    print(f"  {'-'*10}  {'-'*14}  {'-'*10}  {'-'*15}")

    baseline_ns = None

    for size_kb in sizes_kb:
        num_elements = (size_kb * 1024) // 8  # 8 bytes per int64
        # Use array module for compact memory layout (contiguous C array)
        arr = array.array('q', range(num_elements))

        # Generate random indices (pre-compute to avoid RNG overhead in loop)
        indices = [random.randint(0, num_elements - 1) for _ in range(num_accesses)]

        # Warm up -- touch the array once
        _sink = 0
        for i in range(0, num_elements, max(1, num_elements // 1000)):
            _sink += arr[i]

        # Timed random access
        start = time.perf_counter_ns()
        _sink = 0
        for idx in indices:
            _sink += arr[idx]
        elapsed_ns = time.perf_counter_ns() - start

        avg_ns = elapsed_ns / num_accesses

        if baseline_ns is None:
            baseline_ns = avg_ns

        relative = avg_ns / baseline_ns

        # Heuristic cache level guess
        if size_kb <= 32:
            level = "L1d"
        elif size_kb <= 256:
            level = "L2"
        elif size_kb <= 8192:
            level = "L3"
        else:
            level = "DRAM"

        if size_kb >= 1024:
            size_str = f"{size_kb // 1024} MB"
        else:
            size_str = f"{size_kb} KB"

        print(f"  {size_str:>10}  {avg_ns:>11.1f} ns  {relative:>9.2f}x  {level}")
        results.append((size_kb, avg_ns, level))

        del arr

    print()
    print("  Interpretation:")
    print("  - Latency should be roughly constant while the array fits in L1d.")
    print("  - A jump occurs when the array exceeds L1d (~32 KB).")
    print("  - Another jump occurs around L2 boundary (~256 KB).")
    print("  - A final jump occurs around L3 boundary (~8-64 MB).")
    print()
    print("  Note: Python overhead dominates absolute values, but the RELATIVE")
    print("  increase between levels is clearly visible. In C, you would see")
    print("  L1=1ns, L2=4ns, L3=10-40ns, DRAM=60-100ns.")


# ===========================================================================
#  DEMO 3: Sequential vs Random Access (spatial locality)
# ===========================================================================

def demo_sequential_vs_random():
    """
    Demonstrate the impact of spatial locality on cache performance.

    Sequential access benefits from:
        - Hardware prefetchers detecting stride patterns.
        - Each cache line (64 B) serves 8 consecutive int64 accesses.

    Random access defeats:
        - Prefetcher prediction (no detectable pattern).
        - Spatial locality (only 1 of 8 elements per cache line is used).

    In HFT: sequential iteration over an order book array is dramatically
    faster than following pointers in a linked list, even if both have the
    same number of elements.
    """
    banner("DEMO 3: Sequential vs Random Access (Spatial Locality)")

    size = 1_000_000  # 1M elements ~ 8 MB (exceeds L2, fits in L3)
    arr = array.array('q', range(size))

    # Pre-generate access patterns
    sequential_indices = list(range(size))
    random_indices = list(range(size))
    random.shuffle(random_indices)

    num_accesses = min(size, 500_000)

    # -- Sequential --
    _sink = 0
    start = time.perf_counter_ns()
    for i in range(num_accesses):
        _sink += arr[sequential_indices[i]]
    seq_ns = time.perf_counter_ns() - start

    # -- Random --
    _sink = 0
    start = time.perf_counter_ns()
    for i in range(num_accesses):
        _sink += arr[random_indices[i]]
    rand_ns = time.perf_counter_ns() - start

    seq_per = seq_ns / num_accesses
    rand_per = rand_ns / num_accesses

    print(f"  Array size:     {size:,} elements ({size * 8 / 1024 / 1024:.1f} MB)")
    print(f"  Accesses:       {num_accesses:,}\n")
    print(f"  Sequential:     {seq_per:.1f} ns/access")
    print(f"  Random:         {rand_per:.1f} ns/access")
    print(f"  Slowdown:       {rand_per / seq_per:.2f}x\n")
    print("  Why?")
    print("  - Sequential: prefetcher pulls in next cache lines ahead of demand.")
    print("    Each 64-byte line serves 8 consecutive int64 reads.")
    print("  - Random: no prefetching, each access likely touches a new cache line.")
    print("    Effective cache utilisation = 12.5% (1/8 of each fetched line used).")
    print()
    print("  HFT Takeaway:")
    print("  - Store hot data in contiguous arrays, not linked structures.")
    print("  - Iterate sequentially when possible (e.g., matching engine scans).")
    print("  - The struct-of-arrays (SoA) layout often beats array-of-structs (AoS)")
    print("    because each field's values are contiguous in memory.")


# ===========================================================================
#  DEMO 4: Cache Associativity Simulation
# ===========================================================================

def demo_associativity_simulation():
    """
    Simulate direct-mapped, set-associative, and fully-associative caches
    to demonstrate how associativity affects hit rate.

    We simulate a cache with a fixed total capacity and vary the
    associativity.  The workload accesses addresses with a mix of
    patterns that create conflicts in low-associativity caches.

    Cache parameters:
        Total capacity: 32 KB (512 lines of 64 bytes)
        Line size:      64 bytes

    Associativity variations:
        Direct-mapped:    512 sets x 1 way
        2-way:            256 sets x 2 ways
        4-way:            128 sets x 4 ways
        8-way:             64 sets x 8 ways
        Fully-associative:  1 set x 512 ways
    """
    banner("DEMO 4: Cache Associativity Simulation (Hit Rate Comparison)")

    CACHE_SIZE = 32 * 1024   # 32 KB
    LINE_SIZE = 64           # 64 bytes
    NUM_LINES = CACHE_SIZE // LINE_SIZE  # 512 lines

    class CacheSimulator:
        """Simulate a set-associative cache with LRU eviction."""

        def __init__(self, num_sets: int, ways: int, line_size: int):
            self.num_sets = num_sets
            self.ways = ways
            self.line_size = line_size
            self.hits = 0
            self.misses = 0
            # Each set is an OrderedDict for LRU tracking: tag -> True
            self.sets = [OrderedDict() for _ in range(num_sets)]

        def access(self, address: int) -> bool:
            """Access an address. Returns True on hit, False on miss."""
            line_addr = address // self.line_size
            set_index = line_addr % self.num_sets
            tag = line_addr // self.num_sets

            cache_set = self.sets[set_index]

            if tag in cache_set:
                # Hit -- move to end (most recently used)
                cache_set.move_to_end(tag)
                self.hits += 1
                return True
            else:
                # Miss
                self.misses += 1
                if len(cache_set) >= self.ways:
                    # Evict LRU (first item)
                    cache_set.popitem(last=False)
                cache_set[tag] = True
                return False

        @property
        def hit_rate(self) -> float:
            total = self.hits + self.misses
            return self.hits / total if total > 0 else 0.0

        @property
        def total_accesses(self) -> int:
            return self.hits + self.misses

    # ---- Generate a workload that exposes associativity differences ----
    # Mix of:
    #  1. Sequential scan (good locality, all caches do well)
    #  2. Strided access with stride = cache_size (conflict-heavy for DM)
    #  3. Random access within a working set slightly larger than cache

    workload = []

    # Part 1: Sequential scan over 16 KB (fits in cache)
    for addr in range(0, 16 * 1024, 4):
        workload.append(addr)

    # Part 2: Strided access -- addresses that map to the SAME set in
    # a direct-mapped cache.  Stride = cache_size ensures set collision.
    # Access 4 different addresses that all map to set 0 in DM cache.
    conflict_addrs = [i * CACHE_SIZE for i in range(4)]  # sets 0,0,0,0 in DM
    for _ in range(500):
        for addr in conflict_addrs:
            workload.append(addr)

    # Part 3: Working set = 48 KB (1.5x cache), random access
    ws_size = 48 * 1024
    for _ in range(5000):
        workload.append(random.randint(0, ws_size - 1) & ~0x3)  # align to 4B

    # Part 4: Re-access the sequential data (tests whether it survived eviction)
    for addr in range(0, 16 * 1024, 4):
        workload.append(addr)

    # ---- Run each associativity config ----
    configs = [
        ("Direct-mapped (1-way)",   NUM_LINES, 1),
        ("2-way set-associative",   NUM_LINES // 2, 2),
        ("4-way set-associative",   NUM_LINES // 4, 4),
        ("8-way set-associative",   NUM_LINES // 8, 8),
        ("Fully-associative",       1, NUM_LINES),
    ]

    print(f"  Cache capacity:   {CACHE_SIZE // 1024} KB")
    print(f"  Cache line size:  {LINE_SIZE} bytes")
    print(f"  Total lines:      {NUM_LINES}")
    print(f"  Workload size:    {len(workload):,} accesses\n")
    print(f"  {'Configuration':<30} {'Sets':>6} {'Ways':>6} "
          f"{'Hits':>8} {'Misses':>8} {'Hit Rate':>10}")
    print(f"  {'-'*30} {'-'*6} {'-'*6} {'-'*8} {'-'*8} {'-'*10}")

    for name, num_sets, ways in configs:
        cache = CacheSimulator(num_sets, ways, LINE_SIZE)
        for addr in workload:
            cache.access(addr)
        print(f"  {name:<30} {num_sets:>6} {ways:>6} "
              f"{cache.hits:>8,} {cache.misses:>8,} "
              f"{cache.hit_rate:>9.2%}")

    print()
    print("  Analysis:")
    print("  - Direct-mapped has the lowest hit rate due to conflict misses.")
    print("    The strided workload (Part 2) causes 4 addresses to fight for")
    print("    the same single-line set, thrashing continuously.")
    print("  - 4-way eliminates most conflicts from the strided workload.")
    print("  - Fully-associative has the highest hit rate (only capacity misses).")
    print("  - In practice, 8-way is the sweet spot: nearly as good as fully-")
    print("    associative but with fast, fixed-size tag comparisons.")


# ===========================================================================
#  DEMO 5: Cache Line Utilisation -- Stride Experiment
# ===========================================================================

def demo_stride_experiment():
    """
    Show how stride size relative to cache line size affects throughput.

    Stride 1 (4 bytes) : 16 useful reads per cache line fetch (64B / 4B)
    Stride 4 (16 bytes): 4 useful reads per line
    Stride 16 (64 bytes): 1 useful read per line (100% wasted bandwidth)
    Stride 32 (128 bytes): every other line skipped, plus wasted

    In HFT, this manifests when iterating over structs with large padding
    or when only one field of a wide struct is accessed.

    Layout comparison:
        Array-of-Structs (AoS):  [price,qty,id, price,qty,id, ...]
            Accessing only `price` -> stride = sizeof(struct), poor util.

        Struct-of-Arrays (SoA):  [price,price,...] [qty,qty,...] [id,id,...]
            Accessing only `price` -> stride = sizeof(price), full util.
    """
    banner("DEMO 5: Cache Line Utilisation -- Stride Experiment")

    total_bytes = 4 * 1024 * 1024  # 4 MB working set
    num_elements = total_bytes // 4  # int32 elements
    arr = array.array('i', [1] * num_elements)

    strides = [1, 2, 4, 8, 16, 32]  # in elements (each element = 4 bytes)
    results = []

    print("  Measuring sum-reduction over a 4 MB array with varying strides.")
    print(f"  Cache line = 64 bytes = 16 int32 elements.\n")
    print(f"  {'Stride':>8} {'Bytes':>8} {'Accesses':>12} "
          f"{'Time':>12} {'ns/access':>12} {'Line Util':>12}")
    print(f"  {'-'*8} {'-'*8} {'-'*12} {'-'*12} {'-'*12} {'-'*12}")

    for stride in strides:
        # Count accesses with this stride
        num_accesses = num_elements // stride
        if num_accesses < 1000:
            continue

        # Warm up
        _sink = 0
        for i in range(0, min(num_elements, stride * 100), stride):
            _sink += arr[i]

        # Timed loop
        start = time.perf_counter_ns()
        _sink = 0
        for i in range(0, num_elements, stride):
            _sink += arr[i]
        elapsed_ns = time.perf_counter_ns() - start

        ns_per = elapsed_ns / num_accesses
        stride_bytes = stride * 4

        # Cache line utilisation: how many elements in a 64-byte line are used?
        elements_per_line = 64 // 4  # 16
        used_per_line = max(1, elements_per_line // stride)
        utilisation = used_per_line / elements_per_line

        print(f"  {stride:>8} {stride_bytes:>6} B {num_accesses:>12,} "
              f"{elapsed_ns/1e6:>9.1f} ms {ns_per:>9.1f} ns "
              f"{utilisation:>10.0%}")
        results.append((stride, ns_per, utilisation))

    if results:
        base_ns = results[0][1]
        print()
        print("  Relative slowdown vs stride=1:")
        for stride, ns_per, util in results:
            print(f"    stride={stride:<4}  {ns_per/base_ns:.2f}x  "
                  f"(cache line util: {util:.0%})")

    print()
    print("  Key insight: even though the total data touched is 4 MB regardless")
    print("  of stride, larger strides cause more cache line fetches because")
    print("  fewer elements per fetched line are actually used.")
    print()
    print("  HFT Takeaway:")
    print("  - Pack hot fields together (SoA layout for single-field scans).")
    print("  - Avoid padding/alignment waste in frequently-iterated structures.")
    print("  - sizeof(hot_struct) <= 64 bytes keeps one order per cache line.")


# ===========================================================================
#  KEY TAKEAWAYS
# ===========================================================================

def print_takeaways():
    """Print the key takeaways for cache hierarchy."""
    banner("KEY TAKEAWAYS")
    takeaways = [
        "L1 hit ~ 1 ns, L3 miss ~ 100 ns. A 100x gap. In HFT, this is the\n"
        "    difference between first-in-queue and last-in-queue.",

        "Cache lines are 64 bytes on x86. Every memory access fetches an\n"
        "    entire line. Design data structures to use all 64 bytes.",

        "L1 is split into instruction (L1i) and data (L1d) caches so the\n"
        "    pipeline can fetch instructions and data simultaneously.",

        "Set-associative caches (4-8 way) are the practical sweet spot:\n"
        "    near-zero conflict misses without the cost of full associativity.",

        "Sequential access >>> random access. Hardware prefetchers detect\n"
        "    sequential/strided patterns and pull data into cache ahead of demand.",

        "Working set size determines which cache level dominates latency.\n"
        "    Keep hot-path data < 32 KB (L1) or < 256 KB (L2) to stay fast.",

        "For HFT order books: use contiguous arrays, pack hot fields, align\n"
        "    to cache lines, avoid pointer chasing, prefer SoA over AoS.",

        "False sharing: two threads writing to different variables on the SAME\n"
        "    cache line causes the line to ping-pong between cores (~100 ns each).\n"
        "    Pad shared-but-independent variables to separate cache lines.",
    ]

    for i, t in enumerate(takeaways, 1):
        print(f"  {i}. {t}\n")


# ===========================================================================
#  MAIN
# ===========================================================================

def main():
    print(__doc__)

    demo_read_cache_info()       # Demo 1: OS-level cache info
    demo_cache_size_effects()    # Demo 2: Working set size vs latency
    demo_sequential_vs_random()  # Demo 3: Spatial locality
    demo_associativity_simulation()  # Demo 4: Associativity hit rates
    demo_stride_experiment()     # Demo 5: Cache line utilisation

    print_takeaways()


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 3 (CPU Caches) -- L1/L2/L3, set associativity, replacement.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# - Igor Ostrovsky, "Gallery of Processor Cache Effects" -- runnable
#   experiments exposing line size, associativity, and cache levels.
#   http://igoro.com/archive/gallery-of-processor-cache-effects/
# - Hennessy & Patterson, "Computer Architecture: A Quantitative
#   Approach" (6th ed., 2017) -- memory hierarchy and associativity.
#   (no stable free URL)
# =============================================================================
