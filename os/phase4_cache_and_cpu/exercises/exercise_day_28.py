"""
Exercise -- Day 28: Cache Lines
=================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_28.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the typical cache line size on modern x86-64 processors?
    A) 16 bytes
    B) 32 bytes
    C) 64 bytes
    D) 128 bytes

Q2: A function iterates over an array sequentially (arr[0], arr[1], arr[2], ...).
    Which type of locality does this access pattern primarily exploit?
    A) Temporal locality
    B) Spatial locality
    C) Associative locality
    D) Inclusive locality

Q3: Consider a particle system with fields (x, y, z, mass) for 1 million
    particles. A hot loop only reads (x, y, z). Which layout minimizes
    cache misses for that loop?
    A) Array of Structures (AoS): struct { x, y, z, mass } particles[N]
    B) Structure of Arrays (SoA): { x[N], y[N], z[N], mass[N] }
    C) Both layouts have identical cache behavior
    D) AoS is always faster because of prefetching

Q4: An array of 8-byte doubles is accessed with a stride of 8 elements
    (64 bytes). Compared to stride-1 access, what is the primary
    performance consequence?
    A) No difference -- the CPU prefetcher handles any stride
    B) Each access touches a new cache line, wasting 7/8 of fetched data
    C) The TLB is bypassed, causing page faults
    D) The L1 cache becomes write-through instead of write-back

Q5: A struct has fields: uint8_t a; uint64_t b; uint8_t c; on x86-64
    with default alignment. What is the struct's total size including
    padding?
    A) 10 bytes (no padding needed)
    B) 17 bytes (fields placed contiguously)
    C) 24 bytes (padding inserted for alignment)
    D) 32 bytes (rounded to cache line boundary)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  All modern x86-64 processors (Intel since Pentium 4, AMD since
        Athlon 64) use 64-byte cache lines. This is defined by the CLFLUSH
        instruction granularity and confirmed via CPUID leaf 1 (bits 15:8
        of EBX * 8). ARM Cortex-A series also commonly uses 64 bytes.

Q2 = B  Sequential access exploits spatial locality: once a cache line is
        fetched, subsequent accesses hit neighboring bytes already in cache.
        Temporal locality means accessing the SAME location repeatedly.
        A sequential scan has high spatial but low temporal locality.

Q3 = B  SoA packs all x values contiguously, then all y, then all z. The
        hot loop touches only position data, so every fetched cache line
        contains useful values. AoS interleaves mass with positions,
        wasting 25% of each cache line fetch on unneeded data.

Q4 = B  A stride of 64 bytes on 8-byte elements means each access lands
        on a different cache line. The CPU fetches 64 bytes per miss but
        only uses 8, giving 12.5% utilization. Hardware prefetchers can
        detect constant strides but cannot recover the wasted bandwidth.

Q5 = C  With default alignment: a at offset 0 (1 byte), 7 bytes padding,
        b at offset 8 (8 bytes), c at offset 16 (1 byte), 7 bytes tail
        padding to align the struct for arrays. Total = 24 bytes.
        __attribute__((packed)) would give 10 bytes but risks misaligned
        access penalties.
"""

import os
import sys
import time
import struct
import array
import random
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Sequential vs Strided Array Access Benchmark
# =============================================================================
def exercise_1(array_size=1_000_000, iterations=5):
    """
    TODO: Benchmark sequential vs strided array access.

    Steps:
        1. Create a Python array.array of 'l' (signed long) with `array_size`
           elements initialized to 1.
        2. For each stride in [1, 2, 4, 8, 16, 32, 64]:
           - Sum every stride-th element (arr[0], arr[stride], arr[2*stride], ...)
           - Time this over `iterations` runs and compute the average.
           - Compute "ns per element accessed" for each stride.
        3. Return a list of dicts with keys:
           - "stride": the stride value
           - "ns_per_element": average nanoseconds per element accessed
           - "elements_accessed": how many elements were touched
           - "total_ns": total average time in nanoseconds

    Expected observation: ns_per_element increases with stride because
    spatial locality decreases -- each access is more likely to miss cache.
    """
    pass


# =============================================================================
# EXERCISE 2: SoA vs AoS Particle System Benchmark
# =============================================================================
def exercise_2(num_particles=500_000, iterations=5):
    """
    TODO: Implement and benchmark two particle system layouts.

    AoS (Array of Structures):
        Store particles as a list of tuples: [(x, y, z, mass), ...]

    SoA (Structure of Arrays):
        Store as four separate array.array('d'): xs, ys, zs, masses

    Benchmark: "position-only update" -- add a velocity (0.1) to each x, y, z
    but do NOT touch mass. Time both layouts over `iterations` runs.

    Return a dict with keys:
        - "aos_ns": average total nanoseconds for AoS update
        - "soa_ns": average total nanoseconds for SoA update
        - "speedup": aos_ns / soa_ns
        - "num_particles": the particle count
    """
    pass


# =============================================================================
# EXERCISE 3: Experimental Cache Line Size Detection
# =============================================================================
def exercise_3(max_stride=256, buffer_size=4 * 1024 * 1024):
    """
    TODO: Determine cache line size experimentally by measuring access
    time at different strides.

    Technique:
        1. Allocate a bytearray of `buffer_size` bytes.
        2. For each stride in [4, 8, 16, 32, 64, 128, 256]:
           - Walk through the buffer reading every stride-th byte.
           - Time the walk and compute ns per access.
        3. The cache line size is where ns_per_access jumps significantly.
           Below the cache line size, increasing stride still hits the same
           cache line. At and above the cache line size, each access is a
           guaranteed new cache line fetch.

    Return a dict with keys:
        - "timings": list of (stride, ns_per_access) tuples
        - "detected_cache_line_size": the stride where timing jumps (int)
        - "method": brief string describing the detection method
    """
    pass


# =============================================================================
# EXERCISE 4: Struct Packing Analyzer
# =============================================================================
def exercise_4():
    """
    TODO: Build a struct packing analyzer.

    Given a list of (field_name, field_size, field_alignment) tuples,
    compute the memory layout WITH and WITHOUT packing.

    Analyze this struct:
        fields = [
            ("flags",    1, 1),   # uint8_t
            ("price",    8, 8),   # double
            ("qty",      4, 4),   # uint32_t
            ("side",     1, 1),   # char
            ("order_id", 8, 8),   # uint64_t
        ]

    For each layout mode (padded and packed), return:
        - Each field's offset and any padding before it
        - Total struct size (including tail padding for padded mode)
        - Wasted bytes (total padding)

    Return a dict with keys:
        - "padded": {
            "fields": [(name, offset, size, padding_before), ...],
            "total_size": int,
            "wasted_bytes": int,
          }
        - "packed": {
            "fields": [(name, offset, size, padding_before), ...],
            "total_size": int,
            "wasted_bytes": int,
          }
        - "savings_bytes": padded total - packed total
    """
    pass


# =============================================================================
# EXERCISE 5: Spatial Locality Visualizer
# =============================================================================
def exercise_5(cache_line_size=64, element_size=8, array_elements=32):
    """
    TODO: Visualize which cache lines are touched by different access patterns.

    Consider an array of `array_elements` elements, each `element_size` bytes.
    Total array size = array_elements * element_size bytes.

    For each access pattern below, determine which cache lines are touched
    and print an ASCII visualization:

    Patterns:
        1. "sequential" -- access elements 0, 1, 2, ..., N-1
        2. "stride_2"   -- access elements 0, 2, 4, ..., N-2
        3. "stride_8"   -- access elements 0, 8, 16, ...,
        4. "random"     -- access 16 random element indices (use seed=42)
        5. "hot_loop"   -- access elements 0, 1, 2, 3 repeatedly (4 times)

    For each pattern return a dict with:
        - "name": pattern name
        - "cache_lines_touched": number of unique cache lines hit
        - "total_accesses": number of element accesses
        - "efficiency": total_accesses / cache_lines_touched
        - "line_map": list of bools, one per cache line, True if touched

    Return a list of these dicts (one per pattern).
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(array_size=1_000_000, iterations=5):
    """Benchmark sequential vs strided array access."""
    arr = array.array('l', [1]) * array_size
    strides = [1, 2, 4, 8, 16, 32, 64]
    results = []

    for stride in strides:
        times = []
        elements_accessed = 0
        for _ in range(iterations):
            total = 0
            start = time.perf_counter_ns()
            i = 0
            while i < array_size:
                total += arr[i]
                i += stride
            elapsed = time.perf_counter_ns() - start
            times.append(elapsed)
            elements_accessed = (array_size + stride - 1) // stride

        avg_ns = sum(times) / len(times)
        ns_per_elem = avg_ns / elements_accessed if elements_accessed > 0 else 0

        results.append({
            "stride": stride,
            "ns_per_element": round(ns_per_elem, 1),
            "elements_accessed": elements_accessed,
            "total_ns": round(avg_ns),
        })

    # Print results
    print("  Sequential vs Strided Access Benchmark:")
    print(f"  {'Stride':>8}  {'Elements':>10}  {'Total (ms)':>12}  {'ns/elem':>10}")
    print("  " + "-" * 48)
    for r in results:
        total_ms = r["total_ns"] / 1_000_000
        print(f"  {r['stride']:>8}  {r['elements_accessed']:>10,}  "
              f"{total_ms:>12.2f}  {r['ns_per_element']:>10.1f}")

    # Show relative slowdown
    baseline = results[0]["ns_per_element"]
    print(f"\n  Relative to stride-1:")
    for r in results:
        ratio = r["ns_per_element"] / baseline if baseline > 0 else 0
        bar = "#" * int(ratio * 10)
        print(f"    stride {r['stride']:>3}: {ratio:>5.2f}x  {bar}")

    return results


def solution_2(num_particles=500_000, iterations=5):
    """Benchmark SoA vs AoS particle update."""
    # --- AoS setup: list of [x, y, z, mass] lists ---
    random.seed(42)
    aos = [[random.random(), random.random(), random.random(), random.random()]
           for _ in range(num_particles)]

    # --- SoA setup: separate arrays ---
    xs = array.array('d', [p[0] for p in aos])
    ys = array.array('d', [p[1] for p in aos])
    zs = array.array('d', [p[2] for p in aos])
    masses = array.array('d', [p[3] for p in aos])

    velocity = 0.1

    # Benchmark AoS: update x, y, z but not mass
    aos_times = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        for i in range(num_particles):
            aos[i][0] += velocity
            aos[i][1] += velocity
            aos[i][2] += velocity
        elapsed = time.perf_counter_ns() - start
        aos_times.append(elapsed)

    # Benchmark SoA: update xs, ys, zs but not masses
    soa_times = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        for i in range(num_particles):
            xs[i] += velocity
            ys[i] += velocity
            zs[i] += velocity
        elapsed = time.perf_counter_ns() - start
        soa_times.append(elapsed)

    aos_avg = sum(aos_times) / len(aos_times)
    soa_avg = sum(soa_times) / len(soa_times)
    speedup = aos_avg / soa_avg if soa_avg > 0 else float("inf")

    result = {
        "aos_ns": round(aos_avg),
        "soa_ns": round(soa_avg),
        "speedup": round(speedup, 2),
        "num_particles": num_particles,
    }

    print("  SoA vs AoS Particle Update Benchmark:")
    print(f"    Particles:  {num_particles:>12,}")
    print(f"    AoS time:   {aos_avg / 1e6:>12.2f} ms")
    print(f"    SoA time:   {soa_avg / 1e6:>12.2f} ms")
    print(f"    Speedup:    {speedup:>12.2f}x")
    print()
    print("  Note: In Python the interpreter overhead dominates, so the")
    print("  speedup may be modest. In C/C++ with compiler vectorization,")
    print("  SoA typically wins by 2-4x for position-only workloads due to")
    print("  better cache utilization and SIMD-friendly memory layout.")
    return result


def solution_3(max_stride=256, buffer_size=4 * 1024 * 1024):
    """Detect cache line size experimentally."""
    buf = bytearray(buffer_size)
    # Initialize to prevent copy-on-write effects
    for i in range(0, buffer_size, 4096):
        buf[i] = 1

    strides = [4, 8, 16, 32, 64, 128, 256]
    timings = []
    iterations = 3

    for stride in strides:
        times = []
        for _ in range(iterations):
            accesses = 0
            total = 0
            start = time.perf_counter_ns()
            i = 0
            while i < buffer_size:
                total += buf[i]
                i += stride
                accesses += 1
            elapsed = time.perf_counter_ns() - start
            times.append(elapsed / accesses)
        avg_ns = sum(times) / len(times)
        timings.append((stride, round(avg_ns, 2)))

    # Detect jump: find the stride where ns_per_access increases most
    # relative to the previous stride.
    # Below cache line size, doubling stride halves work but time stays
    # similar (same cache lines). At cache line boundary, time per access
    # stays constant or increases because every access is a new line.
    max_ratio = 0
    detected = 64  # sensible default
    for i in range(1, len(timings)):
        prev_stride, prev_ns = timings[i - 1]
        cur_stride, cur_ns = timings[i]
        # Normalize: at strides below cache line, ns_per_access should
        # be roughly constant. At cache line size, it jumps.
        # Compute time * accesses (total time) -- it should drop linearly
        # as stride increases below cache line, then plateau.
        prev_total = prev_ns * (buffer_size / prev_stride)
        cur_total = cur_ns * (buffer_size / cur_stride)
        # The ratio of total times: below cache line, doubling stride
        # roughly halves total time. At cache line, total time stops
        # dropping.
        if prev_total > 0:
            ratio = cur_total / prev_total
            if ratio > max_ratio:
                max_ratio = ratio
                detected = cur_stride

    result = {
        "timings": timings,
        "detected_cache_line_size": detected,
        "method": ("Stride walk: measure ns/access at power-of-2 strides. "
                   "Below cache line size, total walk time drops ~linearly "
                   "with stride. At cache line size, it plateaus because "
                   "every access is a new cache line fetch."),
    }

    print("  Experimental Cache Line Size Detection:")
    print(f"  {'Stride':>8}  {'ns/access':>12}")
    print("  " + "-" * 24)
    for stride, ns in timings:
        marker = " <-- detected" if stride == detected else ""
        print(f"  {stride:>8}  {ns:>12.2f}{marker}")
    print(f"\n  Detected cache line size: {detected} bytes")
    print(f"\n  Note: Python bytecode interpretation adds overhead that can")
    print(f"  mask hardware effects. For precise measurement, use C or")
    print(f"  read CPUID directly. On this system:")

    # Show actual cache line size from system info
    system = platform.system()
    if system == "Darwin":
        try:
            result_cmd = os.popen("sysctl -n hw.cachelinesize").read().strip()
            print(f"  sysctl hw.cachelinesize = {result_cmd} bytes")
        except Exception:
            pass
    elif system == "Linux":
        try:
            result_cmd = os.popen(
                "getconf LEVEL1_DCACHE_LINESIZE"
            ).read().strip()
            print(f"  getconf LEVEL1_DCACHE_LINESIZE = {result_cmd} bytes")
        except Exception:
            pass

    return result


def solution_4():
    """Struct packing analyzer."""
    fields = [
        ("flags",    1, 1),   # uint8_t
        ("price",    8, 8),   # double
        ("qty",      4, 4),   # uint32_t
        ("side",     1, 1),   # char
        ("order_id", 8, 8),   # uint64_t
    ]

    def layout_padded(fields):
        """Compute layout with natural alignment (C default rules)."""
        offset = 0
        max_align = 1
        result_fields = []
        for name, size, align in fields:
            max_align = max(max_align, align)
            padding = (align - (offset % align)) % align
            result_fields.append((name, offset + padding, size, padding))
            offset += padding + size
        # Tail padding: struct size must be multiple of max alignment
        tail_padding = (max_align - (offset % max_align)) % max_align
        total_size = offset + tail_padding
        wasted = sum(f[3] for f in result_fields) + tail_padding
        return result_fields, total_size, wasted, tail_padding

    def layout_packed(fields):
        """Compute layout with no padding (packed)."""
        offset = 0
        result_fields = []
        for name, size, _align in fields:
            result_fields.append((name, offset, size, 0))
            offset += size
        return result_fields, offset, 0, 0

    padded_fields, padded_size, padded_waste, tail_pad = layout_padded(fields)
    packed_fields, packed_size, packed_waste, _ = layout_packed(fields)

    result = {
        "padded": {
            "fields": padded_fields,
            "total_size": padded_size,
            "wasted_bytes": padded_waste,
        },
        "packed": {
            "fields": packed_fields,
            "total_size": packed_size,
            "wasted_bytes": packed_waste,
        },
        "savings_bytes": padded_size - packed_size,
    }

    # Visualization
    def print_layout(label, field_list, total_size, wasted, show_map=True):
        print(f"\n  {label} (total: {total_size} bytes, wasted: {wasted} bytes):")
        print(f"  {'Field':>12}  {'Offset':>6}  {'Size':>4}  {'Padding':>7}")
        print("  " + "-" * 40)
        for name, offset, size, pad in field_list:
            pad_str = f"+{pad}" if pad > 0 else ""
            print(f"  {name:>12}  {offset:>6}  {size:>4}  {pad_str:>7}")

        if show_map:
            # ASCII memory map
            print(f"\n  Memory map (each char = 1 byte):")
            mem = ['.' for _ in range(total_size)]
            for name, offset, size, _pad in field_list:
                char = name[0].upper()
                for b in range(size):
                    if offset + b < total_size:
                        mem[offset + b] = char
            # Print in rows of 8
            row = "  |"
            for i, c in enumerate(mem):
                row += c
                if (i + 1) % 8 == 0:
                    row += "|"
                    if (i + 1) % 32 == 0:
                        print(f"  {row}  byte {i - 31}-{i}")
                        row = "  |"
            if len(row) > 4:
                remaining = total_size % 32
                start = total_size - remaining
                print(f"  {row.ljust(42)}  byte {start}-{total_size - 1}")

    print("  Struct Packing Analysis:")
    print("  " + "=" * 50)
    print(f"  Struct: flags(u8) price(f64) qty(u32) side(char) order_id(u64)")
    print_layout("PADDED (natural alignment)", padded_fields, padded_size,
                 padded_waste)
    print_layout("PACKED (__attribute__((packed)))", packed_fields, packed_size,
                 packed_waste, show_map=True)
    print(f"\n  Space savings from packing: {result['savings_bytes']} bytes "
          f"({result['savings_bytes'] / padded_size * 100:.0f}%)")
    print(f"  Warning: packed structs may cause misaligned access penalties")
    print(f"  on x86 and SIGBUS faults on strict-alignment architectures.")

    return result


def solution_5(cache_line_size=64, element_size=8, array_elements=32):
    """Visualize cache lines touched by different access patterns."""
    total_bytes = array_elements * element_size
    num_cache_lines = (total_bytes + cache_line_size - 1) // cache_line_size

    def get_cache_line(element_index):
        """Return cache line index for a given element index."""
        byte_offset = element_index * element_size
        return byte_offset // cache_line_size

    def analyze_pattern(name, indices):
        """Analyze which cache lines are touched by accessing given indices."""
        touched = set()
        for idx in indices:
            cl = get_cache_line(idx)
            touched.add(cl)
        line_map = [i in touched for i in range(num_cache_lines)]
        efficiency = len(indices) / len(touched) if touched else 0
        return {
            "name": name,
            "cache_lines_touched": len(touched),
            "total_accesses": len(indices),
            "efficiency": round(efficiency, 2),
            "line_map": line_map,
        }

    # Define patterns
    patterns = []

    # 1. Sequential
    seq_indices = list(range(array_elements))
    patterns.append(analyze_pattern("sequential", seq_indices))

    # 2. Stride 2
    stride2_indices = list(range(0, array_elements, 2))
    patterns.append(analyze_pattern("stride_2", stride2_indices))

    # 3. Stride 8
    stride8_indices = list(range(0, array_elements, 8))
    patterns.append(analyze_pattern("stride_8", stride8_indices))

    # 4. Random (seed=42, 16 accesses)
    rng = random.Random(42)
    random_indices = [rng.randint(0, array_elements - 1) for _ in range(16)]
    patterns.append(analyze_pattern("random", random_indices))

    # 5. Hot loop (elements 0-3, repeated 4 times)
    hot_indices = list(range(4)) * 4
    patterns.append(analyze_pattern("hot_loop", hot_indices))

    # Print visualization
    elems_per_line = cache_line_size // element_size

    print(f"  Spatial Locality Visualizer")
    print(f"  Array: {array_elements} elements x {element_size} bytes = "
          f"{total_bytes} bytes")
    print(f"  Cache line: {cache_line_size} bytes "
          f"({elems_per_line} elements per line)")
    print(f"  Total cache lines spanning array: {num_cache_lines}")
    print()

    for p in patterns:
        name = p["name"]
        touched = p["cache_lines_touched"]
        total = p["total_accesses"]
        eff = p["efficiency"]

        # Build visual: each cache line as a block
        visual = ""
        for hit in p["line_map"]:
            visual += "[##]" if hit else "[  ]"

        print(f"  {name:>12}: {visual}")
        print(f"  {'':>12}  lines touched: {touched}/{num_cache_lines}, "
              f"accesses: {total}, efficiency: {eff} accesses/line")
        print()

    # Summary table
    print(f"  {'Pattern':>12}  {'Lines':>5}  {'Accesses':>8}  "
          f"{'Efficiency':>10}  {'Utilization':>11}")
    print("  " + "-" * 55)
    for p in patterns:
        util = p["cache_lines_touched"] / num_cache_lines * 100
        print(f"  {p['name']:>12}  {p['cache_lines_touched']:>5}  "
              f"{p['total_accesses']:>8}  {p['efficiency']:>10.2f}  "
              f"{util:>10.0f}%")

    print(f"\n  Key insight: sequential access touches all {num_cache_lines} "
          f"lines but gets")
    print(f"  {elems_per_line} accesses per line. Stride-8 touches the same "
          f"number of lines")
    print(f"  but wastes {elems_per_line - 1}/{elems_per_line} of each "
          f"fetched cache line. The hot_loop")
    print(f"  pattern exploits temporal locality -- accessing the same line")
    print(f"  repeatedly after it is cached.")

    return patterns


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 28: CACHE LINES")
    print("=" * 60)

    print("\n--- Solution 1: Sequential vs Strided Access ---")
    solution_1(array_size=500_000, iterations=3)

    print("\n--- Solution 2: SoA vs AoS Particle Benchmark ---")
    solution_2(num_particles=100_000, iterations=2)

    print("\n--- Solution 3: Cache Line Size Detection ---")
    solution_3()

    print("\n--- Solution 4: Struct Packing Analyzer ---")
    solution_4()

    print("\n--- Solution 5: Spatial Locality Visualizer ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
