"""
Exercise -- Day 27: Cache Hierarchy
=====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_27.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: On a modern Intel/AMD x86-64 core, typical L1 data cache size is:
    A) 4 KB
    B) 32-48 KB
    C) 512 KB
    D) 2 MB

Q2: In a 4-way set-associative cache with 256 sets and 64-byte lines,
    what is the total cache size?
    A) 16 KB
    B) 32 KB
    C) 64 KB
    D) 128 KB

Q3: Approximate access latencies for the memory hierarchy are:
    L1 ~ 1 ns, L2 ~ 4 ns, L3 ~ 10-40 ns, DRAM ~ 100 ns.
    If a program has a 90% L1 hit rate, 5% L2 hit rate, 4% L3 hit rate,
    and 1% DRAM hit rate, what is the approximate average access time?
    A) 1 ns
    B) 3.1 ns
    C) 5.5 ns
    D) 10 ns

Q4: In a direct-mapped cache, each memory block maps to exactly one cache
    line. What is the primary disadvantage compared to set-associative?
    A) Slower hit time because of tag comparison
    B) Higher conflict miss rate due to lack of placement flexibility
    C) Requires more complex replacement policy logic
    D) Uses significantly more power per access

Q5: Modern CPUs use separate L1 instruction (L1i) and L1 data (L1d)
    caches. What is the main reason for this split?
    A) Instructions and data use different voltage levels
    B) It allows simultaneous fetch and load/store in the same cycle
    C) Instruction cache does not need tag bits
    D) Data cache must be write-through while instruction cache is write-back

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Modern x86-64 cores typically have 32 KB (Intel) or 48 KB (AMD
        Zen 4) of L1 data cache per core. 4 KB was typical of 1980s
        processors. 512 KB and 2 MB are L2/L3 sizes.

Q2 = C  Total size = ways * sets * line_size = 4 * 256 * 64 = 65536 = 64 KB.

Q3 = B  Average = 0.90*1 + 0.05*4 + 0.04*25 + 0.01*100
             = 0.9 + 0.2 + 1.0 + 1.0 = 3.1 ns.
        This shows why L1 hit rate dominates performance. Even a small
        percentage of DRAM accesses adds significantly.

Q4 = B  Direct-mapped caches force each block into one specific line.
        Two frequently-accessed blocks mapping to the same line cause
        repeated evictions (conflict misses / thrashing), even if most
        of the cache is empty.

Q5 = B  The Harvard-style split allows the instruction fetch unit and
        the load/store unit to access their respective caches in the
        same clock cycle without port contention. This doubles effective
        bandwidth at L1. At L2 and below the caches are unified because
        the bandwidth advantage is less critical.
"""

import os
import sys
import time
import platform
import subprocess
import struct
from collections import OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Read System Cache Parameters
# =============================================================================
def exercise_1():
    """
    TODO: Read and display all CPU cache parameters from the system.

    On macOS, use subprocess to call:
        sysctl -a | grep cache
        sysctl hw.cachelinesize
        sysctl hw.l1icachesize hw.l1dcachesize hw.l2cachesize hw.l3cachesize

    On Linux, read from:
        /sys/devices/system/cpu/cpu0/cache/index{0,1,2,3}/
        Files: level, type, size, coherency_line_size, number_of_sets,
               ways_of_associativity

    Return a dict with keys like:
        "l1d_size", "l1i_size", "l2_size", "l3_size", "line_size"
    Values should be integers (bytes). Use 0 for unavailable values.
    """
    pass


# =============================================================================
# EXERCISE 2: Direct-Mapped Cache Simulator
# =============================================================================
def exercise_2(num_lines=16, line_size=64, address_sequence=None):
    """
    TODO: Implement a direct-mapped cache simulator.

    Parameters:
        num_lines: number of cache lines (must be power of 2)
        line_size: bytes per cache line (must be power of 2)
        address_sequence: list of integer memory addresses to access

    Cache mapping:
        - offset bits = log2(line_size)
        - index bits  = log2(num_lines)
        - tag = address >> (offset_bits + index_bits)
        - index = (address >> offset_bits) & (num_lines - 1)

    Simulate each access:
        - If cache[index].tag == tag => HIT
        - Else => MISS, update cache[index].tag = tag

    If address_sequence is None, use this default:
        [0, 64, 128, 192, 256, 0, 64, 1024, 0, 64, 128, 1024, 0]

    Return a dict with:
        "total_accesses": int,
        "hits": int,
        "misses": int,
        "hit_rate": float (0.0 to 1.0),
        "access_log": list of (address, "HIT"/"MISS") tuples
    """
    pass


# =============================================================================
# EXERCISE 3: N-Way Set-Associative Cache Simulator with LRU
# =============================================================================
def exercise_3(num_sets=8, num_ways=2, line_size=64, address_sequence=None):
    """
    TODO: Implement an N-way set-associative cache with LRU replacement.

    Parameters:
        num_sets: number of sets (must be power of 2)
        num_ways: associativity (ways per set)
        line_size: bytes per cache line (must be power of 2)
        address_sequence: list of integer memory addresses

    Cache mapping:
        - offset bits = log2(line_size)
        - index bits  = log2(num_sets)
        - tag = address >> (offset_bits + index_bits)
        - set_index = (address >> offset_bits) & (num_sets - 1)

    Each set has `num_ways` slots. On a miss when all ways are full,
    evict the Least Recently Used entry.

    Hint: Use an OrderedDict per set, or a list with recency tracking.

    If address_sequence is None, use:
        [0, 512, 1024, 0, 512, 1536, 0, 512, 1024, 1536]

    Return a dict with:
        "total_accesses": int,
        "hits": int,
        "misses": int,
        "hit_rate": float,
        "evictions": int,
        "access_log": list of (address, "HIT"/"MISS") tuples
    """
    pass


# =============================================================================
# EXERCISE 4: Cache Size Boundary Benchmark
# =============================================================================
def exercise_4():
    """
    TODO: Create a benchmark that reveals cache size boundaries by
    measuring access times for different working set sizes.

    Strategy:
        1. Create byte arrays of increasing sizes:
           [4KB, 8KB, 16KB, 32KB, 64KB, 128KB, 256KB, 512KB,
            1MB, 2MB, 4MB, 8MB, 16MB, 32MB]
        2. For each size, perform a large number of random-ish accesses
           (use a stride pattern to defeat prefetching, e.g., stride = 67
           which is coprime with most power-of-2 sizes).
        3. Measure the average access time per element.
        4. Print a table/chart showing size vs. time -- you should see
           jumps at L1, L2, and L3 boundaries.

    Use bytearray for the buffer and time.perf_counter_ns() for timing.
    Perform enough iterations to get stable measurements (at least 1M
    accesses per size, or adjust based on size).

    Return a list of (size_kb, ns_per_access) tuples.
    """
    pass


# =============================================================================
# EXERCISE 5: Cache Parameter Calculator
# =============================================================================
def exercise_5(cache_size_bytes, line_size_bytes, associativity, address_bits=48):
    """
    TODO: Given cache parameters, compute all derived values.

    Parameters:
        cache_size_bytes: total cache size in bytes (e.g., 32768 for 32 KB)
        line_size_bytes: cache line size in bytes (e.g., 64)
        associativity: number of ways (1 = direct-mapped, N = N-way)
        address_bits: size of address space (default 48 for x86-64)

    Calculate and return a dict with:
        "cache_size_kb":    cache_size_bytes / 1024
        "num_blocks":       cache_size_bytes / line_size_bytes
        "num_sets":         num_blocks / associativity
        "offset_bits":      log2(line_size_bytes)
        "index_bits":       log2(num_sets)
        "tag_bits":         address_bits - index_bits - offset_bits
        "overhead_bits":    tag_bits + 1 (valid bit) per line, total for cache
        "overhead_percent": overhead_bits / (cache_size_bytes * 8) * 100

    Also validate inputs (powers of 2 where required) and raise ValueError
    if invalid.

    Example: exercise_5(32768, 64, 8, 48)
        num_blocks = 512, num_sets = 64, offset = 6, index = 6, tag = 36
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Read and display system cache parameters."""
    info = {
        "l1d_size": 0,
        "l1i_size": 0,
        "l2_size": 0,
        "l3_size": 0,
        "line_size": 0,
    }

    system = platform.system()

    if system == "Darwin":
        sysctl_map = {
            "hw.l1dcachesize": "l1d_size",
            "hw.l1icachesize": "l1i_size",
            "hw.l2cachesize": "l2_size",
            "hw.l3cachesize": "l3_size",
            "hw.cachelinesize": "line_size",
        }
        for key, field in sysctl_map.items():
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0 and result.stdout.strip():
                    info[field] = int(result.stdout.strip())
            except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
                pass

        # Apple Silicon may not expose l3 via sysctl; try performancelevels
        if info["l2_size"] == 0:
            try:
                result = subprocess.run(
                    ["sysctl", "-a"], capture_output=True, text=True, timeout=5
                )
                for line in result.stdout.splitlines():
                    if "cachesize" in line.lower() or "cache" in line.lower():
                        pass  # Could parse further; sysctl -n is more reliable
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

    elif system == "Linux":
        cache_base = "/sys/devices/system/cpu/cpu0/cache"
        for idx in range(4):
            index_dir = os.path.join(cache_base, f"index{idx}")
            if not os.path.isdir(index_dir):
                continue
            try:
                with open(os.path.join(index_dir, "level")) as f:
                    level = int(f.read().strip())
                with open(os.path.join(index_dir, "type")) as f:
                    cache_type = f.read().strip()
                with open(os.path.join(index_dir, "size")) as f:
                    size_str = f.read().strip()
                    # Parse "32K", "256K", "8192K", etc.
                    if size_str.endswith("K"):
                        size_bytes = int(size_str[:-1]) * 1024
                    elif size_str.endswith("M"):
                        size_bytes = int(size_str[:-1]) * 1024 * 1024
                    else:
                        size_bytes = int(size_str)
                with open(os.path.join(index_dir, "coherency_line_size")) as f:
                    info["line_size"] = int(f.read().strip())

                if level == 1 and cache_type == "Data":
                    info["l1d_size"] = size_bytes
                elif level == 1 and cache_type == "Instruction":
                    info["l1i_size"] = size_bytes
                elif level == 2:
                    info["l2_size"] = size_bytes
                elif level == 3:
                    info["l3_size"] = size_bytes
            except (OSError, ValueError):
                continue
    else:
        print(f"  Unsupported platform: {system}")

    # Display
    print("  CPU Cache Parameters:")
    print(f"    L1 Data:       {info['l1d_size']:>10,} bytes ({info['l1d_size']//1024} KB)")
    print(f"    L1 Instruction:{info['l1i_size']:>10,} bytes ({info['l1i_size']//1024} KB)")
    print(f"    L2:            {info['l2_size']:>10,} bytes ({info['l2_size']//1024} KB)")
    print(f"    L3:            {info['l3_size']:>10,} bytes ({info['l3_size']//1024} KB)")
    print(f"    Line size:     {info['line_size']:>10} bytes")
    return info


def solution_2(num_lines=16, line_size=64, address_sequence=None):
    """Direct-mapped cache simulator."""
    import math

    if address_sequence is None:
        address_sequence = [0, 64, 128, 192, 256, 0, 64, 1024, 0, 64, 128, 1024, 0]

    offset_bits = int(math.log2(line_size))
    index_bits = int(math.log2(num_lines))

    # Cache storage: each line holds a tag (or None if invalid)
    cache = [None] * num_lines

    hits = 0
    misses = 0
    access_log = []

    for addr in address_sequence:
        index = (addr >> offset_bits) & (num_lines - 1)
        tag = addr >> (offset_bits + index_bits)

        if cache[index] == tag:
            hits += 1
            access_log.append((addr, "HIT"))
        else:
            misses += 1
            cache[index] = tag
            access_log.append((addr, "MISS"))

    total = hits + misses
    hit_rate = hits / total if total > 0 else 0.0

    result = {
        "total_accesses": total,
        "hits": hits,
        "misses": misses,
        "hit_rate": hit_rate,
        "access_log": access_log,
    }

    # Display
    print(f"  Direct-Mapped Cache Simulator ({num_lines} lines, {line_size}B line)")
    print(f"    offset_bits={offset_bits}, index_bits={index_bits}")
    print(f"    {'Address':>10}  {'Index':>5}  {'Tag':>5}  Result")
    print(f"    {'-'*10}  {'-'*5}  {'-'*5}  {'-'*6}")
    for addr, status in access_log:
        idx = (addr >> offset_bits) & (num_lines - 1)
        tg = addr >> (offset_bits + index_bits)
        marker = " *" if status == "HIT" else ""
        print(f"    {addr:>10}  {idx:>5}  {tg:>5}  {status}{marker}")
    print(f"\n    Total: {total}  Hits: {hits}  Misses: {misses}  "
          f"Hit Rate: {hit_rate:.1%}")
    return result


def solution_3(num_sets=8, num_ways=2, line_size=64, address_sequence=None):
    """N-way set-associative cache simulator with LRU replacement."""
    import math

    if address_sequence is None:
        address_sequence = [0, 512, 1024, 0, 512, 1536, 0, 512, 1024, 1536]

    offset_bits = int(math.log2(line_size))
    index_bits = int(math.log2(num_sets))

    # Each set is an OrderedDict: tag -> True. Insertion order = LRU order.
    # Most recently used is moved to end.
    cache_sets = [OrderedDict() for _ in range(num_sets)]

    hits = 0
    misses = 0
    evictions = 0
    access_log = []

    for addr in address_sequence:
        set_index = (addr >> offset_bits) & (num_sets - 1)
        tag = addr >> (offset_bits + index_bits)
        s = cache_sets[set_index]

        if tag in s:
            # HIT: move to end (most recently used)
            s.move_to_end(tag)
            hits += 1
            access_log.append((addr, "HIT"))
        else:
            # MISS
            if len(s) >= num_ways:
                # Evict LRU (first item)
                s.popitem(last=False)
                evictions += 1
            s[tag] = True
            misses += 1
            access_log.append((addr, "MISS"))

    total = hits + misses
    hit_rate = hits / total if total > 0 else 0.0

    result = {
        "total_accesses": total,
        "hits": hits,
        "misses": misses,
        "hit_rate": hit_rate,
        "evictions": evictions,
        "access_log": access_log,
    }

    # Display
    print(f"  {num_ways}-Way Set-Associative Cache ({num_sets} sets, "
          f"{line_size}B line, LRU)")
    print(f"    offset_bits={offset_bits}, index_bits={index_bits}")
    print(f"    {'Address':>10}  {'Set':>4}  {'Tag':>5}  Result")
    print(f"    {'-'*10}  {'-'*4}  {'-'*5}  {'-'*6}")
    for addr, status in access_log:
        si = (addr >> offset_bits) & (num_sets - 1)
        tg = addr >> (offset_bits + index_bits)
        print(f"    {addr:>10}  {si:>4}  {tg:>5}  {status}")
    print(f"\n    Total: {total}  Hits: {hits}  Misses: {misses}  "
          f"Evictions: {evictions}  Hit Rate: {hit_rate:.1%}")

    # Compare with direct-mapped on the same sequence
    dm = solution_2_inner(num_sets * num_ways, line_size, address_sequence)
    print(f"\n    Comparison -- direct-mapped ({num_sets * num_ways} lines) "
          f"hit rate: {dm['hit_rate']:.1%} vs "
          f"{num_ways}-way ({num_sets} sets): {hit_rate:.1%}")

    return result


def solution_2_inner(num_lines, line_size, address_sequence):
    """Helper: direct-mapped sim without printing (for comparison)."""
    import math
    offset_bits = int(math.log2(line_size))
    index_bits = int(math.log2(num_lines))
    cache = [None] * num_lines
    hits = 0
    misses = 0
    for addr in address_sequence:
        index = (addr >> offset_bits) & (num_lines - 1)
        tag = addr >> (offset_bits + index_bits)
        if cache[index] == tag:
            hits += 1
        else:
            misses += 1
            cache[index] = tag
    total = hits + misses
    return {"hits": hits, "misses": misses, "hit_rate": hits / total if total else 0}


def solution_4():
    """Benchmark to demonstrate cache size boundaries."""
    sizes_kb = [4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192,
                16384, 32768]
    results = []
    stride = 67  # Coprime with power-of-2 sizes to defeat simple prefetch

    print("  Cache Size Boundary Benchmark")
    print(f"  {'Size':>10}  {'ns/access':>10}  {'Relative':>10}  Histogram")
    print(f"  {'-'*10}  {'-'*10}  {'-'*10}  {'-'*40}")

    baseline_ns = None

    for size_kb in sizes_kb:
        size_bytes = size_kb * 1024
        buf = bytearray(size_bytes)

        # Number of accesses -- more for small arrays to get stable timing
        num_accesses = max(500_000, 2_000_000 // max(1, size_kb // 64))

        # Warm up
        pos = 0
        for _ in range(min(1000, size_bytes)):
            pos = (pos + stride) % size_bytes
            buf[pos]

        # Timed run
        pos = 0
        start = time.perf_counter_ns()
        for _ in range(num_accesses):
            pos = (pos + stride) % size_bytes
            _ = buf[pos]
        elapsed = time.perf_counter_ns() - start

        ns_per = elapsed / num_accesses
        if baseline_ns is None:
            baseline_ns = ns_per
        relative = ns_per / baseline_ns

        bar_len = int(relative * 10)
        bar = "#" * min(bar_len, 50)

        size_label = f"{size_kb} KB" if size_kb < 1024 else f"{size_kb // 1024} MB"
        print(f"  {size_label:>10}  {ns_per:>10.2f}  {relative:>10.2f}x  {bar}")

        results.append((size_kb, round(ns_per, 2)))

    print("\n  Look for jumps in ns/access -- these indicate cache boundaries.")
    print("  Typical boundaries: ~32-48 KB (L1), ~256 KB-1 MB (L2), "
          "~4-32 MB (L3)")
    print("  Note: Python overhead adds noise; C would show sharper steps.")
    return results


def solution_5(cache_size_bytes, line_size_bytes, associativity, address_bits=48):
    """Calculate all cache geometry parameters."""
    import math

    # Validate inputs
    if cache_size_bytes <= 0 or (cache_size_bytes & (cache_size_bytes - 1)) != 0:
        raise ValueError(f"cache_size_bytes must be a positive power of 2, "
                         f"got {cache_size_bytes}")
    if line_size_bytes <= 0 or (line_size_bytes & (line_size_bytes - 1)) != 0:
        raise ValueError(f"line_size_bytes must be a positive power of 2, "
                         f"got {line_size_bytes}")
    if associativity <= 0:
        raise ValueError(f"associativity must be positive, got {associativity}")

    num_blocks = cache_size_bytes // line_size_bytes
    if num_blocks % associativity != 0:
        raise ValueError(f"num_blocks ({num_blocks}) must be divisible by "
                         f"associativity ({associativity})")
    num_sets = num_blocks // associativity

    if num_sets > 0 and (num_sets & (num_sets - 1)) != 0:
        raise ValueError(f"num_sets ({num_sets}) must be a power of 2")

    offset_bits = int(math.log2(line_size_bytes))
    index_bits = int(math.log2(num_sets)) if num_sets > 1 else 0
    tag_bits = address_bits - index_bits - offset_bits

    if tag_bits <= 0:
        raise ValueError(f"tag_bits would be {tag_bits} -- address space too "
                         f"small for this cache geometry")

    # Overhead: each cache line needs tag_bits + 1 valid bit (+ dirty bit for
    # write-back, but we count minimum overhead here)
    overhead_per_line = tag_bits + 1  # valid bit
    total_overhead_bits = overhead_per_line * num_blocks
    total_data_bits = cache_size_bytes * 8
    overhead_percent = (total_overhead_bits / total_data_bits) * 100

    result = {
        "cache_size_kb": cache_size_bytes / 1024,
        "num_blocks": num_blocks,
        "num_sets": num_sets,
        "offset_bits": offset_bits,
        "index_bits": index_bits,
        "tag_bits": tag_bits,
        "overhead_bits_per_line": overhead_per_line,
        "total_overhead_bits": total_overhead_bits,
        "overhead_percent": round(overhead_percent, 2),
    }

    # Display
    assoc_label = ("direct-mapped" if associativity == 1
                   else f"{associativity}-way set-associative"
                   if associativity < num_blocks
                   else "fully associative")
    print(f"  Cache Parameter Calculator")
    print(f"    Configuration: {cache_size_bytes//1024} KB, "
          f"{line_size_bytes}B lines, {assoc_label}")
    print(f"    Address space: {address_bits} bits")
    print()
    print(f"    Total blocks:      {num_blocks}")
    print(f"    Number of sets:    {num_sets}")
    print(f"    Ways per set:      {associativity}")
    print()
    print(f"    Address breakdown ({address_bits} bits total):")
    print(f"      Tag bits:        {tag_bits:>3}  (bits [{address_bits-1}:{index_bits + offset_bits}])")
    if index_bits > 0:
        print(f"      Index bits:      {index_bits:>3}  (bits [{index_bits + offset_bits - 1}:{offset_bits}])")
    else:
        print(f"      Index bits:        0  (fully associative -- no index)")
    print(f"      Offset bits:     {offset_bits:>3}  (bits [{offset_bits-1}:0])")
    print()
    print(f"    Overhead per line: {overhead_per_line} bits "
          f"({tag_bits} tag + 1 valid)")
    print(f"    Total overhead:    {total_overhead_bits:,} bits "
          f"({total_overhead_bits // 8:,} bytes)")
    print(f"    Overhead ratio:    {overhead_percent:.2f}% of data capacity")

    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 27: CACHE HIERARCHY")
    print("=" * 60)

    print("\n--- Solution 1: System Cache Parameters ---")
    solution_1()

    print("\n--- Solution 2: Direct-Mapped Cache Simulator ---")
    solution_2()

    print("\n--- Solution 3: Set-Associative Cache (LRU) ---")
    solution_3()

    print("\n--- Solution 4: Cache Size Boundary Benchmark ---")
    print("  (This may take 10-30 seconds...)")
    solution_4()

    print("\n--- Solution 5: Cache Parameter Calculator ---")
    print("\n  Example 1: Intel-like L1D (32 KB, 64B lines, 8-way)")
    solution_5(32768, 64, 8, 48)
    print("\n  Example 2: Direct-mapped (16 KB, 64B lines)")
    solution_5(16384, 64, 1, 48)
    print("\n  Example 3: Fully associative (2 KB, 64B lines, 32-way)")
    solution_5(2048, 64, 32, 48)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
