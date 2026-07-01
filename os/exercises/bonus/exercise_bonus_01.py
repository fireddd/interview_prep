"""
Exercise -- Bonus 01: SIMD and Vectorization
==============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_01.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: An AVX2 YMM register is how many bits wide, and can hold how many
    single-precision (32-bit) floats simultaneously?
    A) 128 bits, 4 floats
    B) 256 bits, 8 floats
    C) 512 bits, 16 floats
    D) 256 bits, 4 floats

Q2: In the context of SIMD-friendly data layout, what is the key
    advantage of Structure of Arrays (SoA) over Array of Structures (AoS)?
    A) SoA uses less total memory than AoS
    B) SoA keeps same-type fields contiguous, enabling direct SIMD loads
       without gather operations
    C) SoA provides better random access to individual elements
    D) SoA allows the compiler to eliminate all branches automatically

Q3: Which of the following conditions will PREVENT a compiler from
    auto-vectorizing a loop?
    A) The loop body contains only addition and multiplication
    B) The loop accesses arrays with stride-1 (contiguous) pattern
    C) The loop has a data-dependent early exit (break based on a
       computed value)
    D) The loop trip count is known at compile time

Q4: What is the recommended memory alignment for arrays used with AVX2
    SIMD instructions to avoid cross-cache-line penalties?
    A) 8-byte alignment (same as a double)
    B) 16-byte alignment (SSE register width)
    C) 32-byte alignment (AVX register width) or 64-byte (cache line)
    D) 4096-byte alignment (page boundary)

Q5: In HFT, why might a firm choose AVX2 over AVX-512 for their
    latency-critical hot path, despite AVX-512 offering wider registers?
    A) AVX-512 is not supported on any production hardware
    B) AVX-512 instructions can cause CPU frequency throttling, introducing
       latency jitter that is unacceptable on the hot path
    C) AVX-512 registers are too small for order book data
    D) AVX2 has lower instruction latency than AVX-512 for all operations

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  AVX2 uses 256-bit YMM registers. A 32-bit float occupies 4 bytes,
        so 256 / 32 = 8 floats per register. SSE uses 128-bit XMM (4 floats),
        and AVX-512 uses 512-bit ZMM (16 floats).

Q2 = B  SoA stores all values of a single field contiguously in memory
        (e.g., all prices together, all quantities together). This means
        a SIMD load instruction can fill an entire register with useful
        same-type data in one operation. AoS interleaves fields, requiring
        expensive gather instructions to collect scattered values.

Q3 = C  A data-dependent early exit (break/return based on computed values)
        prevents auto-vectorization because different SIMD lanes would need
        to exit at different iterations. The compiler cannot determine the
        trip count and cannot safely execute iterations in parallel. Other
        blockers include loop-carried dependencies and opaque function calls.

Q4 = C  AVX2 operates on 256-bit (32-byte) registers, so 32-byte alignment
        guarantees aligned loads. Aligning to 64 bytes (cache line size) is
        even better as it prevents any single SIMD load from spanning two
        cache lines. On modern CPUs (Haswell+), unaligned loads within a
        cache line have near-zero penalty, but crossing a line boundary
        roughly doubles the load latency.

Q5 = B  On many Intel CPUs, executing AVX-512 instructions triggers a
        frequency downshift to a lower clock tier. The transition itself
        introduces latency jitter (microseconds to stabilize), and the
        sustained lower frequency may negate the wider SIMD benefit for
        latency-sensitive code. HFT firms prefer the consistent clock
        frequency of AVX2 on the hot path and reserve AVX-512 for batch
        analytics where throughput matters more than per-operation latency.
"""

import os
import sys
import time
import random
import array
import struct
import platform
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Identify Vectorizable vs Non-Vectorizable Loops
# =============================================================================
def exercise_1():
    """
    TODO: For each of the loop patterns below, determine whether a compiler
    could auto-vectorize it. Return a dict mapping loop name to a boolean
    (True = vectorizable, False = not vectorizable).

    Consider these auto-vectorization requirements:
        - Countable trip count (known at loop entry)
        - No data-dependent exits (no break/return based on computed values)
        - No loop-carried dependencies (iteration N depends on N-1)
        - No opaque function calls in the body
        - Stride-1 (contiguous) memory access preferred

    Loop patterns to classify:

    loop_a: for i in range(N): c[i] = a[i] + b[i]
        -> independent iterations, stride-1, no deps

    loop_b: for i in range(N): a[i] = a[i-1] * 2
        -> each iteration reads the previous iteration's result

    loop_c: for i in range(N):
                if a[i] > threshold: break
                b[i] = a[i] * 2

    loop_d: for i in range(N): b[i] = math.sin(a[i])
        -> opaque function call (math.sin is a library call)

    loop_e: for i in range(N): c[i] = a[i] * b[i] + d[i]
        -> multiply-accumulate, independent, stride-1

    Return: {"loop_a": True/False, "loop_b": ..., "loop_c": ...,
             "loop_d": ..., "loop_e": ...}
    """
    pass


# =============================================================================
# EXERCISE 2: Convert AoS Layout to SoA Layout
# =============================================================================
def exercise_2():
    """
    TODO: Given an Array of Structures (AoS) representation of market data,
    convert it to Structure of Arrays (SoA) format and benchmark a
    field-level operation on both layouts.

    The AoS data is a list of tuples:
        [(price, volume, bid_ask, instrument_id), ...]

    where:
        price:         float (64-bit double)
        volume:        int (32-bit signed)
        bid_ask:       int (0 = bid, 1 = ask)
        instrument_id: int (32-bit signed)

    Steps:
        1. Generate 100,000 random AoS entries (use random.seed(42)).
           - price: random.uniform(50.0, 150.0)
           - volume: random.randint(1, 10000)
           - bid_ask: random.randint(0, 1)
           - instrument_id: random.randint(1, 500)

        2. Convert to SoA using array.array:
           - prices:  array.array('d', ...)   (double)
           - volumes: array.array('i', ...)   (signed int)
           - sides:   array.array('i', ...)   (signed int)
           - ids:     array.array('i', ...)   (signed int)

        3. Implement "compute total bid volume" on both layouts:
           AoS: sum(vol for price, vol, side, iid in aos_data if side == 0)
           SoA: sum(volumes[i] for i in range(N) if sides[i] == 0)

        4. Verify both give the same result.

        5. Time each version (5 trials, median).

    Return: {
        "aos_ms": float,
        "soa_ms": float,
        "speedup": float,        # aos_ms / soa_ms
        "total_bid_volume": int,  # the computed result
        "num_elements": int,
    }
    """
    pass


# =============================================================================
# EXERCISE 3: Implement Branchless Min/Max
# =============================================================================
def exercise_3():
    """
    TODO: Implement branchless min and max for signed 32-bit integers
    using ONLY arithmetic and bitwise operators. No if/else, no ternary
    operator, no builtin min/max, no abs().

    Implement:
        branchless_min(a, b) -> smaller of a and b
        branchless_max(a, b) -> larger of a and b

    Technique (for max):
        diff = a - b
        sign = (diff >> 31) & 1      # 1 if a < b (diff negative), else 0
        mask = -sign                  # all-1s (-1) if a < b, else 0
        max  = a ^ ((a ^ b) & mask)  # selects b when a < b, else a

    For min, adjust the final selection.

    Test with these pairs:
        (5, 3), (3, 5), (0, 0), (-1, 1), (1, -1),
        (-100, -200), (999, 999), (-1, -1)

    Return True if all tests pass, False otherwise.
    """
    pass


# =============================================================================
# EXERCISE 4: Simulate Aligned vs Unaligned Array Operations
# =============================================================================
def exercise_4():
    """
    TODO: Simulate the performance impact of aligned vs unaligned memory
    access by comparing sequential vs strided array traversal.

    In real SIMD code, aligned loads (vmovaps) access data at addresses
    that are multiples of the register width. Unaligned or strided access
    patterns cause cache inefficiency and prevent optimal SIMD utilization.

    Steps:
        1. Create an array.array('d') with 500,000 random doubles.
           (Use random.seed(42))

        2. Implement three access patterns:
           a) sequential_sum(data): sum all elements in order (stride-1)
              -> simulates aligned, contiguous SIMD loads
           b) strided_sum(data, stride): sum every Nth element
              -> simulates non-contiguous access (SIMD-unfriendly)
           c) random_sum(data, indices): sum elements at random indices
              -> simulates gather operations (worst case for SIMD)

        3. Benchmark:
           - Sequential (stride 1)
           - Strided with stride=8 (every 8th element, 64 bytes apart)
           - Strided with stride=64 (every 64th element, 512 bytes apart)
           - Random indices (pre-generate 50,000 random indices)

        4. Report per-element time in nanoseconds for each pattern.

    Return: {
        "sequential_ns_per_elem": float,
        "stride8_ns_per_elem": float,
        "stride64_ns_per_elem": float,
        "random_ns_per_elem": float,
    }
    """
    pass


# =============================================================================
# EXERCISE 5: HFT Greeks Calculation -- Optimize for Vectorization
# =============================================================================
def exercise_5():
    """
    TODO: Implement two versions of a simplified Greeks calculation for
    a portfolio of options, comparing AoS vs SoA + branchless layout.

    Simplified Delta approximation (not real Black-Scholes, but exercises
    the same computational pattern):
        delta = (spot - strike) / (vol * sqrt(time_to_expiry))
        clamped_delta = clamp(delta, -1.0, 1.0)

    Portfolio:
        10,000 option positions, each with:
            - spot_price:      float
            - strike_price:    float
            - volatility:      float (0.1 to 0.8)
            - time_to_expiry:  float (0.01 to 2.0 years)
            - position_size:   int (-100 to 100 contracts)

    Task:
        Compute portfolio_delta = sum(clamped_delta_i * position_size_i)

    Version 1 (AoS, branchy):
        Store as list of tuples. Use if/else for clamping.

    Version 2 (SoA, branchless):
        Store fields in separate array.array. Use branchless clamp:
            clamp(x, lo, hi) = max(lo, min(x, hi))
        Implement max/min as:
            min(a, b) = a + (b - a) * (b < a)  [for floats, simpler form]
            max(a, b) = a + (b - a) * (b > a)

    Steps:
        1. Generate 10,000 positions (random.seed(42))
        2. Implement both versions
        3. Verify they produce the same result (within float tolerance)
        4. Benchmark both (5 trials, median)

    Return: {
        "aos_ms": float,
        "soa_ms": float,
        "speedup": float,
        "portfolio_delta": float,
        "num_positions": int,
    }
    """
    pass


# =====================================================================
# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================
# =====================================================================


def solution_1():
    """Identify vectorizable vs non-vectorizable loops."""

    classifications = {
        "loop_a": True,   # c[i] = a[i] + b[i]: independent, stride-1
        "loop_b": False,  # a[i] = a[i-1] * 2: loop-carried dependency
        "loop_c": False,  # break on computed value: data-dependent exit
        "loop_d": False,  # math.sin: opaque function call (unless vectorized libm)
        "loop_e": True,   # c[i] = a[i]*b[i]+d[i]: FMA, independent, stride-1
    }

    print("  Loop Vectorization Analysis:")
    print(f"  {'Loop':<10} {'Vectorizable':<14} {'Reason'}")
    print(f"  {'-'*10} {'-'*14} {'-'*45}")

    reasons = {
        "loop_a": "Independent iterations, stride-1 access",
        "loop_b": "Loop-carried dependency: a[i] depends on a[i-1]",
        "loop_c": "Data-dependent exit (break on computed condition)",
        "loop_d": "Opaque function call (math.sin is a library call)",
        "loop_e": "Independent FMA (fused multiply-add), stride-1",
    }

    for loop_name in ["loop_a", "loop_b", "loop_c", "loop_d", "loop_e"]:
        vectorizable = classifications[loop_name]
        tag = "YES" if vectorizable else "NO"
        print(f"  {loop_name:<10} {tag:<14} {reasons[loop_name]}")

    print("\n  NOTES:")
    print("  - loop_d could be vectorized if the compiler has a vectorized")
    print("    math library (Intel SVML, AMD LibM). GCC/Clang with -ffast-math")
    print("    and -mveclibabi=svml can vectorize sin/cos/exp/log.")
    print("  - loop_b could be partially vectorized via scan/prefix operations")
    print("    but standard auto-vectorization does not handle this.")
    print("  - loop_c could be restructured: compute all, then find first.")

    # Verify with concrete examples
    N = 1000
    a = [float(i) for i in range(N)]
    b = [float(i * 2) for i in range(N)]
    d = [float(i * 3) for i in range(N)]

    # loop_a: vectorizable
    c_a = [0.0] * N
    for i in range(N):
        c_a[i] = a[i] + b[i]
    assert c_a[500] == 500.0 + 1000.0

    # loop_e: vectorizable (FMA pattern)
    c_e = [0.0] * N
    for i in range(N):
        c_e[i] = a[i] * b[i] + d[i]
    assert c_e[10] == 10.0 * 20.0 + 30.0

    print(f"\n  Verification: loop_a result[500] = {c_a[500]} (expected 1500.0)")
    print(f"  Verification: loop_e result[10]  = {c_e[10]} (expected 230.0)")

    return classifications


def solution_2():
    """Convert AoS to SoA and benchmark field-level operation."""
    SIZE = 100_000
    random.seed(42)

    # Step 1: Generate AoS data
    aos_data = [
        (random.uniform(50.0, 150.0),    # price
         random.randint(1, 10000),        # volume
         random.randint(0, 1),            # bid_ask
         random.randint(1, 500))          # instrument_id
        for _ in range(SIZE)
    ]

    # Step 2: Convert to SoA
    soa_prices = array.array('d', [row[0] for row in aos_data])
    soa_volumes = array.array('i', [row[1] for row in aos_data])
    soa_sides = array.array('i', [row[2] for row in aos_data])
    soa_ids = array.array('i', [row[3] for row in aos_data])

    # Step 3: Implement total bid volume calculation
    def total_bid_volume_aos(data):
        total = 0
        for price, vol, side, iid in data:
            if side == 0:
                total += vol
        return total

    def total_bid_volume_soa(volumes, sides):
        total = 0
        n = len(volumes)
        for i in range(n):
            if sides[i] == 0:
                total += volumes[i]
        return total

    # Step 4: Verify
    result_aos = total_bid_volume_aos(aos_data)
    result_soa = total_bid_volume_soa(soa_volumes, soa_sides)
    assert result_aos == result_soa, (
        f"Mismatch: AoS={result_aos}, SoA={result_soa}"
    )

    # Step 5: Benchmark
    def median_time(func, *args, trials=5, warmup=2):
        for _ in range(warmup):
            func(*args)
        times = []
        for _ in range(trials):
            t0 = time.perf_counter_ns()
            func(*args)
            t1 = time.perf_counter_ns()
            times.append((t1 - t0) / 1_000_000)  # ms
        return sorted(times)[trials // 2]

    aos_ms = median_time(total_bid_volume_aos, aos_data)
    soa_ms = median_time(total_bid_volume_soa, soa_volumes, soa_sides)
    speedup = aos_ms / soa_ms if soa_ms > 0 else float("inf")

    result = {
        "aos_ms": round(aos_ms, 2),
        "soa_ms": round(soa_ms, 2),
        "speedup": round(speedup, 2),
        "total_bid_volume": result_aos,
        "num_elements": SIZE,
    }

    print("  AoS to SoA Conversion and Benchmark:")
    print(f"    Elements:          {SIZE:>12,}")
    print(f"    Total bid volume:  {result_aos:>12,}")
    print(f"    AoS time:          {aos_ms:>10.2f} ms")
    print(f"    SoA time:          {soa_ms:>10.2f} ms")
    print(f"    Speedup:           {speedup:>10.2f}x")
    print()
    print("    Memory layout comparison:")
    print("    AoS: [p0,v0,s0,id0][p1,v1,s1,id1]...  (strided price access)")
    print("    SoA: [p0,p1,p2,...][v0,v1,...][s0,s1,...]  (contiguous per field)")
    print()
    print("    In compiled SIMD code, SoA enables direct vector loads:")
    print("    __m256i vols = _mm256_load_si256(&volumes[i]);  // 8 volumes")
    print("    __m256i mask = _mm256_cmpeq_epi32(sides_vec, zero);  // bid mask")
    print("    __m256i bid_vols = _mm256_and_si256(vols, mask);  // masked vols")

    return result


def solution_3():
    """Branchless min and max using bitwise operations."""

    def branchless_min(a, b):
        """
        Branchless min for signed integers.
        diff = a - b
        sign = (diff >> 31) & 1  -> 1 if a < b (negative diff), else 0
        mask = -sign             -> all 1s if a < b, else 0
        min = b ^ ((a ^ b) & mask) -> b when mask=0 (a>=b), a when mask=-1 (a<b)
        Wait -- that gives max. For min, we want:
           when a < b: result = a  -> need mask = -1 when a < b
           b ^ ((a ^ b) & mask): mask=-1 -> b ^ (a^b) = a. Correct!
        So this IS min.
        """
        diff = a - b
        sign = (diff >> 31) & 1
        mask = -sign
        return b ^ ((a ^ b) & mask)

    def branchless_max(a, b):
        """
        Branchless max for signed integers.
        We want: when a < b return b, when a >= b return a.
        a ^ ((a ^ b) & mask): mask=-1 (a<b) -> a^(a^b) = b, mask=0 (a>=b) -> a.
        """
        diff = a - b
        sign = (diff >> 31) & 1
        mask = -sign
        return a ^ ((a ^ b) & mask)

    test_pairs = [
        (5, 3), (3, 5), (0, 0), (-1, 1), (1, -1),
        (-100, -200), (999, 999), (-1, -1),
    ]

    all_passed = True
    print("  Branchless Min/Max Tests:")
    print(f"  {'(a, b)':<16} {'min':>6} {'exp_min':>8} {'max':>6} {'exp_max':>8} {'ok':>4}")
    print(f"  {'-'*16} {'-'*6} {'-'*8} {'-'*6} {'-'*8} {'-'*4}")

    for a, b in test_pairs:
        got_min = branchless_min(a, b)
        got_max = branchless_max(a, b)
        exp_min = min(a, b)
        exp_max = max(a, b)
        ok = got_min == exp_min and got_max == exp_max
        if not ok:
            all_passed = False
        tag = "OK" if ok else "ERR"
        print(f"  ({a:>4}, {b:>4})    {got_min:>6} {exp_min:>8} "
              f"{got_max:>6} {exp_max:>8} {tag:>4}")

    print(f"\n  All tests passed: {all_passed}")

    print("\n  Assembly equivalent (x86-64):")
    print("    ; branchless max(eax, ebx) -> result in eax")
    print("    sub  ecx, eax, ebx    ; ecx = a - b")
    print("    sar  ecx, 31          ; ecx = sign mask (all 1s or 0s)")
    print("    xor  edx, eax, ebx    ; edx = a ^ b")
    print("    and  edx, ecx         ; edx = (a ^ b) & mask")
    print("    xor  eax, edx         ; eax = a ^ ((a^b) & mask) = max")

    return all_passed


def solution_4():
    """Simulate aligned vs unaligned array access patterns."""
    SIZE = 500_000
    random.seed(42)

    data = array.array('d', [random.uniform(-100, 100) for _ in range(SIZE)])

    def sequential_sum(data):
        """Sequential (stride-1) access -- SIMD-friendly."""
        total = 0.0
        for i in range(len(data)):
            total += data[i]
        return total

    def strided_sum(data, stride):
        """Strided access -- requires gather in SIMD."""
        total = 0.0
        n = len(data)
        i = 0
        while i < n:
            total += data[i]
            i += stride
        return total

    def random_sum(data, indices):
        """Random access -- worst case for SIMD (scatter/gather)."""
        total = 0.0
        for idx in indices:
            total += data[idx]
        return total

    # Pre-generate random indices
    NUM_RANDOM = 50_000
    random_indices = [random.randint(0, SIZE - 1) for _ in range(NUM_RANDOM)]

    def median_time(func, *args, trials=5, warmup=2):
        for _ in range(warmup):
            func(*args)
        times = []
        for _ in range(trials):
            t0 = time.perf_counter_ns()
            func(*args)
            t1 = time.perf_counter_ns()
            times.append(t1 - t0)
        return sorted(times)[trials // 2]

    t_seq = median_time(sequential_sum, data)
    t_s8 = median_time(strided_sum, data, 8)
    t_s64 = median_time(strided_sum, data, 64)
    t_rand = median_time(random_sum, data, random_indices)

    n_seq = SIZE
    n_s8 = SIZE // 8
    n_s64 = SIZE // 64
    n_rand = NUM_RANDOM

    seq_ns = t_seq / n_seq
    s8_ns = t_s8 / n_s8 if n_s8 > 0 else 0
    s64_ns = t_s64 / n_s64 if n_s64 > 0 else 0
    rand_ns = t_rand / n_rand if n_rand > 0 else 0

    result = {
        "sequential_ns_per_elem": round(seq_ns, 1),
        "stride8_ns_per_elem": round(s8_ns, 1),
        "stride64_ns_per_elem": round(s64_ns, 1),
        "random_ns_per_elem": round(rand_ns, 1),
    }

    print("  Aligned vs Unaligned Access Patterns:")
    print(f"    Array size: {SIZE:,} doubles ({SIZE * 8 / 1024:.0f} KB)")
    print(f"    Cache line: 64 bytes (8 doubles)\n")

    print(f"    {'Pattern':<28} {'Elements':>10} {'Total (ms)':>10} {'Per-elem (ns)':>14}")
    print(f"    {'-'*28} {'-'*10} {'-'*10} {'-'*14}")
    print(f"    {'Sequential (stride-1)':<28} {n_seq:>10,} {t_seq / 1e6:>9.2f}  {seq_ns:>13.1f}")
    print(f"    {'Strided (every 8th)':<28} {n_s8:>10,} {t_s8 / 1e6:>9.2f}  {s8_ns:>13.1f}")
    print(f"    {'Strided (every 64th)':<28} {n_s64:>10,} {t_s64 / 1e6:>9.2f}  {s64_ns:>13.1f}")
    print(f"    {'Random indices':<28} {n_rand:>10,} {t_rand / 1e6:>9.2f}  {rand_ns:>13.1f}")

    print("\n    SIMD implications:")
    print("    - Sequential: vmovapd (aligned load), fills full register")
    print("    - Stride-8:   one useful element per cache line (87.5% wasted)")
    print("    - Stride-64:  one useful element per 8 cache lines")
    print("    - Random:     vgatherdpd needed, ~5x slower than sequential load")

    return result


def solution_5():
    """HFT Greeks calculation: AoS branchy vs SoA branchless."""
    import math

    NUM_POSITIONS = 10_000
    random.seed(42)

    # Generate portfolio data
    spots = [random.uniform(80.0, 120.0) for _ in range(NUM_POSITIONS)]
    strikes = [random.uniform(70.0, 130.0) for _ in range(NUM_POSITIONS)]
    vols = [random.uniform(0.1, 0.8) for _ in range(NUM_POSITIONS)]
    expiries = [random.uniform(0.01, 2.0) for _ in range(NUM_POSITIONS)]
    sizes = [random.randint(-100, 100) for _ in range(NUM_POSITIONS)]

    # AoS layout
    aos_data = list(zip(spots, strikes, vols, expiries, sizes))

    # SoA layout
    soa_spots = array.array('d', spots)
    soa_strikes = array.array('d', strikes)
    soa_vols = array.array('d', vols)
    soa_expiries = array.array('d', expiries)
    soa_sizes = array.array('i', sizes)

    # Version 1: AoS, branchy
    def portfolio_delta_aos(data):
        total_delta = 0.0
        for spot, strike, vol, expiry, size in data:
            raw_delta = (spot - strike) / (vol * math.sqrt(expiry))
            # Branchy clamp
            if raw_delta < -1.0:
                clamped = -1.0
            elif raw_delta > 1.0:
                clamped = 1.0
            else:
                clamped = raw_delta
            total_delta += clamped * size
        return total_delta

    # Version 2: SoA, branchless
    def portfolio_delta_soa(spots, strikes, vols, expiries, sizes):
        total_delta = 0.0
        n = len(spots)
        for i in range(n):
            raw_delta = (spots[i] - strikes[i]) / (vols[i] * math.sqrt(expiries[i]))
            # Branchless clamp using float arithmetic
            # min(a, b) for floats: a + (b - a) * (b < a)
            # max(a, b) for floats: a + (b - a) * (b > a)
            # clamp(x, lo, hi) = max(lo, min(x, hi))
            clamped = raw_delta
            # min(clamped, 1.0)
            clamped = clamped + (1.0 - clamped) * (1.0 < clamped)
            # max(clamped, -1.0)
            clamped = clamped + (-1.0 - clamped) * (-1.0 > clamped)
            total_delta += clamped * sizes[i]
        return total_delta

    # Verify
    r_aos = portfolio_delta_aos(aos_data)
    r_soa = portfolio_delta_soa(soa_spots, soa_strikes, soa_vols,
                                 soa_expiries, soa_sizes)
    assert abs(r_aos - r_soa) < 0.01, (
        f"Delta mismatch: AoS={r_aos:.4f}, SoA={r_soa:.4f}"
    )

    # Benchmark
    def median_time(func, *args, trials=5, warmup=2):
        for _ in range(warmup):
            func(*args)
        times = []
        for _ in range(trials):
            t0 = time.perf_counter_ns()
            func(*args)
            t1 = time.perf_counter_ns()
            times.append((t1 - t0) / 1_000_000)
        return sorted(times)[trials // 2]

    aos_ms = median_time(portfolio_delta_aos, aos_data)
    soa_ms = median_time(
        portfolio_delta_soa,
        soa_spots, soa_strikes, soa_vols, soa_expiries, soa_sizes
    )
    speedup = aos_ms / soa_ms if soa_ms > 0 else float("inf")

    result = {
        "aos_ms": round(aos_ms, 2),
        "soa_ms": round(soa_ms, 2),
        "speedup": round(speedup, 2),
        "portfolio_delta": round(r_aos, 4),
        "num_positions": NUM_POSITIONS,
    }

    print("  HFT Greeks Calculation (Portfolio Delta):")
    print(f"    Positions:        {NUM_POSITIONS:>10,}")
    print(f"    Portfolio delta:  {r_aos:>10.4f}")
    print(f"    AoS (branchy):   {aos_ms:>10.2f} ms")
    print(f"    SoA (branchless):{soa_ms:>10.2f} ms")
    print(f"    Speedup:         {speedup:>10.2f}x")
    print()
    print("    In C/AVX2, the SoA branchless version processes 4 positions")
    print("    per cycle using vectorized sqrt (vsqrtpd), multiply (vmulpd),")
    print("    subtract (vsubpd), and masked clamp (vcmppd + vblendvpd).")
    print()
    print("    SIMD pseudocode:")
    print("      spots_v  = _mm256_load_pd(&spots[i]);")
    print("      strikes_v = _mm256_load_pd(&strikes[i]);")
    print("      diff_v = _mm256_sub_pd(spots_v, strikes_v);")
    print("      denom_v = _mm256_mul_pd(vols_v, _mm256_sqrt_pd(exp_v));")
    print("      delta_v = _mm256_div_pd(diff_v, denom_v);")
    print("      delta_v = _mm256_max_pd(neg_one, _mm256_min_pd(delta_v, one));")

    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 01: SIMD AND VECTORIZATION")
    print("=" * 60)

    print("\n--- Solution 1: Vectorizable Loop Identification ---")
    solution_1()

    print("\n--- Solution 2: AoS to SoA Conversion ---")
    solution_2()

    print("\n--- Solution 3: Branchless Min/Max ---")
    solution_3()

    print("\n--- Solution 4: Aligned vs Unaligned Access ---")
    solution_4()

    print("\n--- Solution 5: HFT Greeks Calculation ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
