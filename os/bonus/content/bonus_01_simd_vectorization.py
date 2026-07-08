"""
Bonus 01 -- SIMD and Vectorization
====================================

THEORY
------
SIMD (Single Instruction, Multiple Data) is a parallel processing paradigm
where one CPU instruction operates on multiple data elements simultaneously.
Instead of processing one 32-bit float at a time, a single SIMD instruction
can process 4, 8, or 16 floats in one cycle.

SIMD REGISTER HIERARCHY
~~~~~~~~~~~~~~~~~~~~~~~~

    Scalar (GPR):   [  64 bits  ]                1 x double
                    |<-- 64b -->|

    SSE (XMM):      [      128 bits      ]       4 x float  /  2 x double
                    |<----- 128b -------->|

    AVX2 (YMM):     [           256 bits           ]   8 x float / 4 x double
                    |<---------- 256b ------------>|

    AVX-512 (ZMM):  [                    512 bits                    ]
                    |<----------------- 512b ---------------------->|
                    16 x float  /  8 x double  /  64 x int8

    Register naming:
        XMM0-XMM15   (128-bit, SSE/SSE2/SSE4)
        YMM0-YMM15   (256-bit, AVX/AVX2)    -- lower 128 bits = XMM
        ZMM0-ZMM31   (512-bit, AVX-512)      -- lower 256 bits = YMM

    Throughput example (single-precision float multiply):
        Scalar:   1 mul/cycle
        SSE:      4 muls/cycle   (4x speedup)
        AVX2:     8 muls/cycle   (8x speedup)
        AVX-512: 16 muls/cycle  (16x speedup, but may downclock!)


AUTO-VECTORIZATION
~~~~~~~~~~~~~~~~~~
    Modern compilers (GCC, Clang, MSVC, ICC) can automatically convert scalar
    loops into SIMD instructions when certain conditions are met:

    Requirements for auto-vectorization:
        1. Fixed trip count (or countable at runtime)
        2. No data-dependent loop exits (no early break/return)
        3. No function calls (unless the function is intrinsic/inlined)
        4. No loop-carried dependencies (iteration N depends on N-1)
        5. Contiguous memory access pattern (stride-1 preferred)
        6. No pointer aliasing concerns (__restrict keyword helps)

    Vectorizable:                   NOT vectorizable:
    +---------------------------+   +---------------------------+
    | for (i=0; i<N; i++)       |   | for (i=0; i<N; i++)       |
    |   a[i] = b[i] + c[i];    |   |   a[i] = a[i-1] + b[i];  |
    |                           |   |   // loop-carried dep     |
    | // independent iterations |   +---------------------------+
    +---------------------------+
                                    +---------------------------+
    +---------------------------+   | for (i=0; i<N; i++) {     |
    | for (i=0; i<N; i++)       |   |   if (a[i] > 0)          |
    |   a[i] = b[i] * 2.0;     |   |     break; // early exit  |
    |                           |   | }                         |
    | // stride-1, no deps      |   +---------------------------+
    +---------------------------+


DATA LAYOUT: AoS vs SoA
~~~~~~~~~~~~~~~~~~~~~~~~
    Array of Structures (AoS):
    +---------+---------+---------+---------+
    | x0 y0 z0| x1 y1 z1| x2 y2 z2| x3 y3 z3|
    +---------+---------+---------+---------+
    Memory:  x0 y0 z0 x1 y1 z1 x2 y2 z2 x3 y3 z3

    Structure of Arrays (SoA):
    +--+--+--+--+    +--+--+--+--+    +--+--+--+--+
    |x0|x1|x2|x3|    |y0|y1|y2|y3|    |z0|z1|z2|z3|
    +--+--+--+--+    +--+--+--+--+    +--+--+--+--+
    Memory:  x0 x1 x2 x3 y0 y1 y2 y3 z0 z1 z2 z3

    Why SoA wins for SIMD:
    - SIMD needs CONTIGUOUS same-type data to fill a register
    - SoA: loading x0..x3 into XMM is one aligned 128-bit load
    - AoS: loading x0,x1,x2,x3 requires gather (scattered loads) or
      shuffle instructions -- 3-10x slower than contiguous loads

    When AoS is better:
    - When you always access ALL fields of ONE element (spatial locality)
    - Random access patterns where you need the full struct
    - When the struct fits in one cache line


ALIGNMENT FOR SIMD LOADS
~~~~~~~~~~~~~~~~~~~~~~~~~
    SIMD registers require data alignment for optimal performance:

        SSE:     16-byte alignment  (movaps vs movups)
        AVX:     32-byte alignment  (vmovaps vs vmovups)
        AVX-512: 64-byte alignment  (vmovaps vs vmovups)

    Cache line:  [<------------ 64 bytes ------------>]

    Aligned load (fast):
        Cache line: [....| data data data data |....]
                          ^--- 16-byte boundary

    Unaligned load (slower):
        Cache line: [.....|.data data data data.|...]
                           ^--- NOT on boundary
                    May span two cache lines -> 2x memory traffic

    Modern CPUs (since Haswell) handle unaligned loads with minimal penalty
    UNLESS the load crosses a cache line boundary. Crossing a 4K page
    boundary is even worse (~100 cycle penalty on some microarchitectures).


=============================================================================
HFT RELEVANCE
=============================================================================
    SIMD is critical in HFT for:

    1. ORDER BOOK PRICE SCANNING
       - Finding best bid/ask across N price levels
       - SIMD comparison: check 16 prices against a threshold in one op
       - SoA layout: prices[] separate from quantities[] for vectorized scan

    2. RISK CALCULATIONS
       - Portfolio delta/gamma/vega across thousands of positions
       - Each position: delta_i * price_change -> SIMD multiply-accumulate
       - AVX2: 8 position deltas * 8 price changes per cycle

    3. GREEKS COMPUTATION
       - Black-Scholes partial derivatives computed for many strikes
       - Same formula, different parameters -> textbook SIMD workload
       - SoA: strikes[], spots[], vols[], rates[] -> vectorized per-field

    4. MARKET DATA NORMALIZATION
       - Converting tick data: fixed-point to float for N symbols
       - Byte-level parsing with SIMD string operations (SSE4.2 PCMPESTRI)

    5. SIGNAL PROCESSING
       - Moving averages, exponential smoothing across multiple instruments
       - FIR/IIR filters on time series data

    Typical speedups in production HFT code:
        Scalar to SSE:     3-4x
        Scalar to AVX2:    5-7x
        Scalar to AVX-512: 8-14x (watch for frequency throttling!)


=============================================================================
INTERVIEW Q&A (HFT Focus)
=============================================================================

Q: How would you optimize an inner loop that processes order book updates?
A: First, profile to confirm it is the bottleneck. Then:
   (1) Check data layout -- convert AoS to SoA so price/qty arrays are
   contiguous and SIMD-friendly. (2) Ensure alignment to 32/64 bytes for
   AVX2/AVX-512 loads. (3) Eliminate data-dependent branches -- use
   branchless conditional select (CMOV or mask operations) so the compiler
   can auto-vectorize. (4) Remove function calls from the inner loop or
   mark them as inline. (5) Use compiler intrinsics (_mm256_*) for
   critical sections where auto-vectorization fails. (6) Verify with
   compiler reports (-fopt-info-vec, -Rpass=loop-vectorize).

Q: What is the difference between AoS and SoA, and when do you choose each?
A: AoS (Array of Structures) stores each element's fields together:
   {x,y,z}, {x,y,z}, ... Good for random access to full elements.
   SoA (Structure of Arrays) stores each field in a separate array:
   {x,x,...}, {y,y,...}, {z,z,...}. SoA is superior for SIMD because
   SIMD registers need contiguous same-type data. When processing all X
   coordinates, SoA fills a YMM register with 8 consecutive X values in
   one load; AoS requires expensive gather/shuffle. In HFT, SoA is the
   default for price level arrays, Greeks vectors, and signal buffers.
   AoS may be preferred for order objects accessed individually.

Q: What are the requirements for a loop to be auto-vectorized?
A: The loop must have: (1) a countable trip count known at entry, (2) no
   data-dependent exits (no break/return based on computed values), (3) no
   loop-carried dependencies (each iteration independent), (4) no opaque
   function calls (inline or intrinsic only), (5) stride-1 memory access
   (contiguous), (6) no pointer aliasing (__restrict helps). The compiler
   also needs sufficient alignment information and the absence of complex
   control flow. Use -ftree-vectorizer-verbose or -Rpass=loop-vectorize
   to check if vectorization succeeded.

Q: Why might AVX-512 not always be faster than AVX2?
A: AVX-512 can cause frequency throttling on many Intel CPUs. When AVX-512
   instructions execute, the core (or entire chip) drops to a lower
   frequency tier. If the workload is not purely compute-bound, the
   frequency penalty offsets the wider SIMD benefit. Additionally, AVX-512
   is only available on server-class CPUs (Xeon) and recent consumer chips.
   In HFT, some firms avoid AVX-512 on the hot path because the frequency
   transition itself introduces latency jitter. They use AVX2 for the hot
   path and AVX-512 only for batch risk calculations where sustained
   throughput matters more than per-operation latency.

Q: How does memory alignment affect SIMD performance?
A: SIMD loads/stores achieve peak performance when the address is aligned
   to the register width (16B for SSE, 32B for AVX, 64B for AVX-512).
   Unaligned accesses on modern CPUs (Haswell+) have near-zero penalty
   UNLESS they cross a cache line boundary (64B). A cross-line load
   requires fetching two cache lines and merging, roughly doubling latency.
   Crossing a 4K page boundary is worse (~100 cycles on some chips) due
   to TLB handling. In HFT, arrays are allocated with aligned_alloc() or
   posix_memalign() to guarantee alignment. C++ alignas(64) on structs
   ensures cache-line and SIMD alignment simultaneously.
"""

import time
import random
import array
import struct
import ctypes
import sys
import platform


# =============================================================================
# Utility
# =============================================================================

def _header(title: str) -> None:
    """Print a formatted demo header."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width)


def _time_ns() -> int:
    """High-resolution monotonic time in nanoseconds."""
    return time.monotonic_ns()


def _median(values: list) -> float:
    """Return median of a list of numbers."""
    s = sorted(values)
    n = len(s)
    if n % 2 == 1:
        return float(s[n // 2])
    return (s[n // 2 - 1] + s[n // 2]) / 2.0


def _benchmark(func, *args, trials: int = 5, warmup: int = 2):
    """Run func(*args) with warmup, return median time in ns and the result."""
    result = None
    for _ in range(warmup):
        result = func(*args)
    times = []
    for _ in range(trials):
        t0 = _time_ns()
        result = func(*args)
        t1 = _time_ns()
        times.append(t1 - t0)
    return _median(times), result


# =============================================================================
# DEMO 1: Scalar vs Vectorized (Batch Array Operations)
# =============================================================================

def demo_1_scalar_vs_vectorized():
    """
    Compare element-by-element scalar processing vs batch array operations
    that simulate how SIMD works: processing multiple elements together.

    In real SIMD (C/Rust), a single instruction like VADDPS processes 8
    floats simultaneously. In Python, we approximate this concept by
    comparing one-at-a-time loops against batch operations using the
    array module (which stores data contiguously like a C array).

    The key insight: SIMD wins because it amortizes instruction decode,
    pipeline overhead, and memory access across multiple data elements.
    """
    _header("DEMO 1: Scalar vs Vectorized (Batch Array Operations)")

    SIZE = 200_000

    # Create contiguous float arrays (like C arrays)
    random.seed(42)
    a_list = [random.uniform(-100.0, 100.0) for _ in range(SIZE)]
    b_list = [random.uniform(-100.0, 100.0) for _ in range(SIZE)]

    a_arr = array.array('d', a_list)  # 'd' = double (64-bit float)
    b_arr = array.array('d', b_list)

    # --- Scalar: process one element at a time ---
    def scalar_add(a, b):
        """One element at a time -- this is what non-SIMD code does."""
        result = array.array('d', [0.0]) * len(a)
        for i in range(len(a)):
            result[i] = a[i] + b[i]
        return result

    # --- "Vectorized": batch operation using list comprehension ---
    def batch_add(a, b):
        """Process in batch -- analogous to SIMD operating on full registers."""
        return array.array('d', [a[i] + b[i] for i in range(len(a))])

    # --- "Vectorized": using struct for packed operations ---
    def struct_batch_add(a, b):
        """
        Use struct.pack/unpack to simulate packed memory operations.
        In real SIMD, this would be a single VADDPD instruction.
        """
        n = len(a)
        fmt = f'{n}d'
        a_bytes = struct.pack(fmt, *a)
        b_bytes = struct.pack(fmt, *b)
        a_vals = struct.unpack(fmt, a_bytes)
        b_vals = struct.unpack(fmt, b_bytes)
        result = tuple(a_vals[i] + b_vals[i] for i in range(n))
        return array.array('d', result)

    # --- Benchmark ---
    t_scalar, r_scalar = _benchmark(scalar_add, a_arr, b_arr, trials=3)
    t_batch, r_batch = _benchmark(batch_add, a_arr, b_arr, trials=3)

    print(f"\n  Array size:     {SIZE:,} doubles (64-bit float)")
    print(f"  Operation:      element-wise addition\n")
    print(f"  Scalar (one-at-a-time):  {t_scalar / 1e6:8.2f} ms")
    print(f"  Batch (comprehension):   {t_batch / 1e6:8.2f} ms")

    if t_batch > 0:
        speedup = t_scalar / t_batch
        print(f"\n  Batch speedup: {speedup:.2f}x")

    print("\n  REAL-WORLD SIMD COMPARISON (C/C++):")
    print("    Scalar (1 double/cycle):     baseline")
    print("    SSE2 (2 doubles/cycle):      ~2x")
    print("    AVX2 (4 doubles/cycle):      ~4x")
    print("    AVX-512 (8 doubles/cycle):   ~8x (may downclock)")

    print("\n  Register layout for AVX2 double-precision add:")
    print("    YMM0: [ a0 | a1 | a2 | a3 ]  (4 x 64-bit double)")
    print("    YMM1: [ b0 | b1 | b2 | b3 ]")
    print("    VADDPD YMM2, YMM0, YMM1")
    print("    YMM2: [a0+b0|a1+b1|a2+b2|a3+b3]  -- one instruction!")


# =============================================================================
# DEMO 2: AoS vs SoA (Array of Structures vs Structure of Arrays)
# =============================================================================

def demo_2_aos_vs_soa():
    """
    Demonstrate the performance difference between AoS and SoA layouts
    when processing a single field across many elements.

    AoS layout: each "order" is a tuple (price, qty, side, timestamp)
    stored contiguously per element. Accessing all prices requires
    striding over the other fields.

    SoA layout: prices[], quantities[], sides[], timestamps[] stored
    as separate contiguous arrays. Accessing all prices is a sequential
    scan through one array -- perfect for SIMD.
    """
    _header("DEMO 2: AoS vs SoA (Data Layout for Vectorization)")

    SIZE = 200_000
    random.seed(42)

    # --- AoS: list of tuples (simulating struct array) ---
    # Each "order" has: price (float), qty (int), side (0/1), timestamp (int)
    aos_data = [
        (random.uniform(90.0, 110.0),   # price
         random.randint(1, 1000),         # quantity
         random.randint(0, 1),            # side: 0=bid, 1=ask
         random.randint(1_000_000, 9_999_999))  # timestamp
        for _ in range(SIZE)
    ]

    # --- SoA: separate arrays for each field ---
    soa_prices = array.array('d', [o[0] for o in aos_data])
    soa_qtys = array.array('i', [o[1] for o in aos_data])
    soa_sides = array.array('i', [o[2] for o in aos_data])
    soa_timestamps = array.array('i', [o[3] for o in aos_data])

    # --- Operation: sum all prices where side == 0 (bids) ---

    def sum_bid_prices_aos(data):
        """AoS access pattern: stride through tuples to read price and side."""
        total = 0.0
        for price, qty, side, ts in data:
            if side == 0:
                total += price
        return total

    def sum_bid_prices_soa(prices, sides):
        """SoA access pattern: sequential scan through two contiguous arrays."""
        total = 0.0
        for i in range(len(prices)):
            if sides[i] == 0:
                total += prices[i]
        return total

    def sum_bid_prices_soa_branchless(prices, sides):
        """SoA + branchless: multiply by (1 - side) to avoid the branch."""
        total = 0.0
        for i in range(len(prices)):
            total += prices[i] * (1 - sides[i])
        return total

    # --- Benchmark ---
    t_aos, r_aos = _benchmark(sum_bid_prices_aos, aos_data, trials=3)
    t_soa, r_soa = _benchmark(sum_bid_prices_soa, soa_prices, soa_sides, trials=3)
    t_soa_bl, r_soa_bl = _benchmark(
        sum_bid_prices_soa_branchless, soa_prices, soa_sides, trials=3
    )

    # Verify correctness (allow float tolerance)
    assert abs(r_aos - r_soa) < 0.01, f"AoS vs SoA mismatch: {r_aos} vs {r_soa}"
    assert abs(r_aos - r_soa_bl) < 0.01, f"AoS vs SoA-BL mismatch"

    print(f"\n  Elements:    {SIZE:,} orders (price, qty, side, timestamp)")
    print(f"  Operation:   sum of bid prices (side == 0)")
    print(f"  Bid count:   {sum(1 for s in soa_sides if s == 0):,}")
    print(f"  Sum result:  {r_aos:,.2f}\n")

    print(f"  AoS (tuples):           {t_aos / 1e6:8.2f} ms")
    print(f"  SoA (arrays, branchy):  {t_soa / 1e6:8.2f} ms")
    print(f"  SoA (arrays, BL):       {t_soa_bl / 1e6:8.2f} ms")

    if t_soa > 0:
        print(f"\n  SoA speedup over AoS:   {t_aos / t_soa:.2f}x")
    if t_soa_bl > 0:
        print(f"  SoA+BL speedup over AoS: {t_aos / t_soa_bl:.2f}x")

    print("\n  Memory layout comparison:")
    print("  AoS: [p0 q0 s0 t0] [p1 q1 s1 t1] [p2 q2 s2 t2] ...")
    print("        ^-- to read prices, skip 3 fields each time (strided)")
    print("  SoA: [p0 p1 p2 p3 ...] [q0 q1 q2 ...] [s0 s1 s2 ...] ...")
    print("        ^-- prices are contiguous, fill SIMD register directly")

    print("\n  In C with AVX2:")
    print("    SoA: vmovapd ymm0, [prices + i*8]  // load 4 prices, 1 instr")
    print("    AoS: vgatherdpd ymm0, [orders + idx*32]  // gather, ~5x slower")


# =============================================================================
# DEMO 3: Aligned vs Unaligned Memory Access Patterns
# =============================================================================

def demo_3_alignment():
    """
    Demonstrate the impact of memory alignment on access patterns.

    SIMD instructions have aligned (movaps, vmovaps) and unaligned
    (movups, vmovups) variants. Aligned loads require the address to be
    a multiple of the register width (16B, 32B, or 64B).

    On modern CPUs (Haswell+), unaligned loads have near-zero penalty
    UNLESS they cross a cache line boundary (64 bytes). We simulate
    this by comparing access to aligned vs offset array positions.
    """
    _header("DEMO 3: Aligned vs Unaligned Memory Access Patterns")

    # Use ctypes to allocate raw memory and control alignment
    SIZE = 500_000
    ALIGNMENT_BOUNDARY = 64  # Cache line size

    # --- Create a large buffer and find aligned/unaligned starts ---
    # We use array.array which stores data contiguously
    # Then access with different offsets to simulate alignment effects

    random.seed(42)

    # Aligned access: process from index 0 (naturally aligned for array)
    aligned_data = array.array('d', [random.uniform(-100, 100) for _ in range(SIZE)])

    # Unaligned access: process from an odd offset so every 8th element
    # might cross a cache line boundary at different points
    OFFSET = 3  # Start 3 elements in (24 bytes offset from start)
    unaligned_data = array.array('d', [0.0] * OFFSET + list(aligned_data))

    def sum_sequential(data, start, count):
        """Sequential sum from a given start index."""
        total = 0.0
        end = start + count
        for i in range(start, end):
            total += data[i]
        return total

    def sum_strided(data, start, count, stride):
        """Strided access: skip elements, causing cache line crossing."""
        total = 0.0
        idx = start
        for _ in range(count):
            total += data[idx]
            idx += stride
        return total

    # --- Benchmark sequential (simulates aligned SIMD load) ---
    t_seq, r_seq = _benchmark(sum_sequential, aligned_data, 0, SIZE, trials=3)

    # --- Benchmark with offset (simulates unaligned SIMD load) ---
    t_off, r_off = _benchmark(sum_sequential, unaligned_data, OFFSET, SIZE, trials=3)

    # --- Benchmark strided (simulates gather / cache-unfriendly access) ---
    STRIDE = 8  # Every 8th element (64 bytes apart = one per cache line)
    STRIDE_COUNT = SIZE // STRIDE
    t_stride, r_stride = _benchmark(
        sum_strided, aligned_data, 0, STRIDE_COUNT, STRIDE, trials=3
    )

    # --- Benchmark with larger stride (multiple cache lines apart) ---
    BIG_STRIDE = 64  # Every 64th element (512 bytes apart)
    BIG_STRIDE_COUNT = SIZE // BIG_STRIDE
    t_big_stride, r_big_stride = _benchmark(
        sum_strided, aligned_data, 0, BIG_STRIDE_COUNT, BIG_STRIDE, trials=3
    )

    print(f"\n  Array size: {SIZE:,} doubles ({SIZE * 8 / 1024:.0f} KB)")
    print(f"  Cache line: {ALIGNMENT_BOUNDARY} bytes (8 doubles)\n")

    # Normalize to per-element time
    per_seq = t_seq / SIZE
    per_off = t_off / SIZE
    per_stride = t_stride / STRIDE_COUNT if STRIDE_COUNT > 0 else 0
    per_big = t_big_stride / BIG_STRIDE_COUNT if BIG_STRIDE_COUNT > 0 else 0

    print(f"  {'Access Pattern':<35} {'Total (ms)':>10} {'Per-elem (ns)':>14}")
    print(f"  {'-'*35} {'-'*10} {'-'*14}")
    print(f"  {'Sequential (aligned):':<35} {t_seq / 1e6:>9.2f}  {per_seq:>13.1f}")
    print(f"  {'Sequential (offset by 3):':<35} {t_off / 1e6:>9.2f}  {per_off:>13.1f}")
    print(f"  {'Strided (every 8th):':<35} {t_stride / 1e6:>9.2f}  {per_stride:>13.1f}")
    print(f"  {'Strided (every 64th):':<35} {t_big_stride / 1e6:>9.2f}  {per_big:>13.1f}")

    print("\n  ALIGNMENT IN C/C++:")
    print("    aligned:   float* p = (float*)aligned_alloc(64, N * sizeof(float));")
    print("    C++ way:   alignas(64) float prices[N];")
    print("    SIMD load: __m256 v = _mm256_load_ps(p);   // requires 32B align")
    print("    Fallback:  __m256 v = _mm256_loadu_ps(p);  // unaligned, ~0-10% slower")

    print("\n  CACHE LINE CROSSING PENALTY:")
    print("    Same line:     ~4-5 cycles (L1 hit)")
    print("    Cross line:    ~8-12 cycles (two line fetches)")
    print("    Cross 4K page: ~50-100 cycles (TLB miss possible)")

    # Show alignment checking
    buf_address = ctypes.addressof(ctypes.c_double.from_buffer(aligned_data))
    align_16 = buf_address % 16 == 0
    align_32 = buf_address % 32 == 0
    align_64 = buf_address % 64 == 0

    print(f"\n  Array buffer address: 0x{buf_address:016x}")
    print(f"    16-byte aligned (SSE):     {'YES' if align_16 else 'NO'}")
    print(f"    32-byte aligned (AVX):     {'YES' if align_32 else 'NO'}")
    print(f"    64-byte aligned (AVX-512): {'YES' if align_64 else 'NO'}")


# =============================================================================
# DEMO 4: Branchless Operations Using Bitwise Tricks
# =============================================================================

def demo_4_branchless():
    """
    Demonstrate branchless operations that enable SIMD vectorization.

    Branches (if/else) prevent vectorization because different SIMD lanes
    would need to follow different code paths. SIMD handles this with
    MASKED operations: compute BOTH paths, then blend results using a mask.

    In scalar code, branchless techniques:
    - Eliminate branch misprediction penalties
    - Enable the compiler to auto-vectorize the loop
    - Produce consistent, predictable latency (critical for HFT)
    """
    _header("DEMO 4: Branchless Operations (Enabling Vectorization)")

    SIZE = 300_000
    random.seed(42)
    data = [random.randint(-1000, 1000) for _ in range(SIZE)]

    # --- Branchy conditional accumulation ---
    def branchy_conditional_sum(data, threshold):
        """Sum values above threshold using an if-statement."""
        total = 0
        for val in data:
            if val > threshold:
                total += val
        return total

    # --- Branchless conditional accumulation ---
    def branchless_conditional_sum(data, threshold):
        """
        Sum values above threshold using arithmetic mask.
        (val > threshold) evaluates to True (1) or False (0).
        Multiply: val * (val > threshold) -> val or 0.
        No branch instruction generated in compiled languages.
        """
        total = 0
        for val in data:
            total += val * (val > threshold)
        return total

    # --- Branchless min/max ---
    def branchless_max_32(a: int, b: int) -> int:
        """Branchless max for signed 32-bit integers."""
        diff = a - b
        sign = (diff >> 31) & 1  # 1 if a < b, else 0
        mask = -sign             # -1 (all 1s) or 0
        return a ^ ((a ^ b) & mask)

    def branchless_min_32(a: int, b: int) -> int:
        """Branchless min for signed 32-bit integers."""
        diff = a - b
        sign = (diff >> 31) & 1
        mask = -sign
        return b ^ ((a ^ b) & mask)

    def branchless_abs_32(x: int) -> int:
        """Branchless absolute value: (x ^ mask) - mask."""
        mask = x >> 31
        return (x ^ mask) - mask

    def branchless_clamp(x: int, lo: int, hi: int) -> int:
        """Branchless clamp to [lo, hi] range."""
        return branchless_max_32(lo, branchless_min_32(x, hi))

    # --- Branchless conditional select ---
    def branchless_select(cond: int, a: int, b: int) -> int:
        """
        Select a if cond != 0, else b. No branch.
        mask = -(cond != 0)  --> all 1s or all 0s
        result = (a & mask) | (b & ~mask)

        In SIMD, this is the VBLENDVPS / VPBLENDVB instruction.
        """
        mask = -(cond != 0)  # -1 or 0
        # For arbitrary Python ints, use XOR trick
        return b ^ ((a ^ b) & mask)

    THRESHOLD = 0

    # --- Benchmark conditional sum ---
    t_branchy, r_branchy = _benchmark(
        branchy_conditional_sum, data, THRESHOLD, trials=3
    )
    t_branchless, r_branchless = _benchmark(
        branchless_conditional_sum, data, THRESHOLD, trials=3
    )

    assert r_branchy == r_branchless, "Results must match!"

    print(f"\n  Array size:    {SIZE:,} signed integers")
    print(f"  Operation:     sum(val for val in data if val > {THRESHOLD})\n")

    print(f"  Branchy (if/else):   {t_branchy / 1e6:8.2f} ms")
    print(f"  Branchless (mask):   {t_branchless / 1e6:8.2f} ms")

    if t_branchless > 0:
        ratio = t_branchy / t_branchless
        print(f"  Ratio: {ratio:.2f}x")

    # --- Verify branchless primitives ---
    print("\n  Branchless primitive verification:")

    test_pairs = [(5, 3), (3, 5), (-1, 1), (0, 0), (-100, -200), (999, 999)]
    max_ok = all(branchless_max_32(a, b) == max(a, b) for a, b in test_pairs)
    min_ok = all(branchless_min_32(a, b) == min(a, b) for a, b in test_pairs)
    abs_ok = all(branchless_abs_32(x) == abs(x) for x in [-5, 0, 5, -999, 1])
    sel_ok = (branchless_select(1, 10, 20) == 10 and
              branchless_select(0, 10, 20) == 20)
    clamp_ok = (branchless_clamp(5, 0, 10) == 5 and
                branchless_clamp(-5, 0, 10) == 0 and
                branchless_clamp(15, 0, 10) == 10)

    print(f"    branchless_max:    {'PASS' if max_ok else 'FAIL'}")
    print(f"    branchless_min:    {'PASS' if min_ok else 'FAIL'}")
    print(f"    branchless_abs:    {'PASS' if abs_ok else 'FAIL'}")
    print(f"    branchless_select: {'PASS' if sel_ok else 'FAIL'}")
    print(f"    branchless_clamp:  {'PASS' if clamp_ok else 'FAIL'}")

    print("\n  WHY BRANCHLESS ENABLES SIMD:")
    print("    Branchy loop:    if (a[i] > T) sum += a[i];")
    print("      -> compiler cannot vectorize (divergent lanes)")
    print("    Branchless loop: sum += a[i] * (a[i] > T);")
    print("      -> compiler generates: VCMPPS + VANDPS + VADDPS")
    print("      -> all SIMD lanes execute the same instructions")
    print("      -> 8 elements processed per cycle with AVX2")


# =============================================================================
# DEMO 5: HFT Order Book -- Vectorized Price Level Scanning
# =============================================================================

def demo_5_hft_scenario():
    """
    HFT scenario: scanning an order book for the best price levels
    that can fill an incoming order.

    Given an order book with N price levels (price, quantity), find
    all levels where price <= limit and accumulate fillable quantity
    until the requested size is met.

    Compare:
    1. AoS with branchy logic (typical naive implementation)
    2. SoA with branchless logic (SIMD-friendly implementation)
    3. SoA with early-exit optimization (latency-optimal)
    """
    _header("DEMO 5: HFT Order Book -- Vectorized Price Level Scanning")

    NUM_LEVELS = 50_000
    random.seed(42)

    # Generate synthetic order book (sorted by price for ask side)
    base_price = 100.00
    prices_raw = sorted([base_price + random.uniform(0, 5.0)
                         for _ in range(NUM_LEVELS)])
    qtys_raw = [random.randint(1, 500) for _ in range(NUM_LEVELS)]

    # --- AoS layout ---
    aos_book = list(zip(prices_raw, qtys_raw))

    # --- SoA layout ---
    soa_prices = array.array('d', prices_raw)
    soa_qtys = array.array('i', qtys_raw)

    # Order parameters
    LIMIT_PRICE = 103.50  # Maximum price willing to pay
    ORDER_SIZE = 10_000   # Total quantity to fill

    # --- Method 1: AoS, branchy ---
    def scan_aos_branchy(book, limit_price, order_size):
        """
        Naive AoS scan: iterate through price levels, check price,
        accumulate quantity. Has branches and strided memory access.
        """
        filled = 0
        total_cost = 0.0
        levels_used = 0
        for price, qty in book:
            if price > limit_price:
                break  # Sorted, so no more valid levels
            fill_qty = min(qty, order_size - filled)
            filled += fill_qty
            total_cost += price * fill_qty
            levels_used += 1
            if filled >= order_size:
                break
        return filled, total_cost, levels_used

    # --- Method 2: SoA, branchless price check ---
    def scan_soa_branchless(prices, qtys, limit_price, order_size):
        """
        SoA layout with branchless price filtering.

        Step 1: Create a mask of valid price levels (branchless comparison)
        Step 2: Accumulate quantities using the mask

        In real SIMD (AVX2):
            VCMPLEPD  ymm_mask, ymm_prices, ymm_limit   // 4 comparisons
            VANDPD    ymm_valid_qty, ymm_qtys, ymm_mask  // mask quantities
            VHADDPD   ...                                 // horizontal add
        """
        filled = 0
        total_cost = 0.0
        levels_used = 0
        n = len(prices)
        for i in range(n):
            valid = (prices[i] <= limit_price)  # 1 or 0
            fill_qty = qtys[i] * valid
            # Clamp to remaining needed
            remaining = order_size - filled
            # Branchless min: take smaller of fill_qty and remaining
            use_qty = fill_qty - (fill_qty - remaining) * (fill_qty > remaining)
            filled += use_qty
            total_cost += prices[i] * use_qty
            levels_used += valid
        return filled, total_cost, levels_used

    # --- Method 3: SoA with early-exit (latency-optimal for HFT) ---
    def scan_soa_early_exit(prices, qtys, limit_price, order_size):
        """
        SoA with early exit. Not SIMD-friendly, but latency-optimal
        because it stops as soon as the order is filled.

        In HFT, the hot path is the common case where the order fills
        within the first few levels. Early exit on the fast path,
        fall through to full scan on the slow path.
        """
        filled = 0
        total_cost = 0.0
        levels_used = 0
        n = len(prices)
        for i in range(n):
            if prices[i] > limit_price:
                break
            fill_qty = min(qtys[i], order_size - filled)
            filled += fill_qty
            total_cost += prices[i] * fill_qty
            levels_used += 1
            if filled >= order_size:
                break
        return filled, total_cost, levels_used

    # --- Benchmark ---
    t_aos, r_aos = _benchmark(
        scan_aos_branchy, aos_book, LIMIT_PRICE, ORDER_SIZE, trials=5
    )
    t_soa_bl, r_soa_bl = _benchmark(
        scan_soa_branchless, soa_prices, soa_qtys, LIMIT_PRICE, ORDER_SIZE,
        trials=5
    )
    t_soa_ee, r_soa_ee = _benchmark(
        scan_soa_early_exit, soa_prices, soa_qtys, LIMIT_PRICE, ORDER_SIZE,
        trials=5
    )

    print(f"\n  Order book: {NUM_LEVELS:,} price levels (sorted asks)")
    print(f"  Limit price: {LIMIT_PRICE}")
    print(f"  Order size:  {ORDER_SIZE:,} units\n")

    print(f"  Method 1 -- AoS, branchy:      {t_aos / 1e6:8.2f} ms")
    print(f"    filled={r_aos[0]:,}, cost={r_aos[1]:,.2f}, levels={r_aos[2]}")

    print(f"  Method 2 -- SoA, branchless:   {t_soa_bl / 1e6:8.2f} ms")
    print(f"    filled={r_soa_bl[0]:,}, cost={r_soa_bl[1]:,.2f}, levels={r_soa_bl[2]}")

    print(f"  Method 3 -- SoA, early-exit:   {t_soa_ee / 1e6:8.2f} ms")
    print(f"    filled={r_soa_ee[0]:,}, cost={r_soa_ee[1]:,.2f}, levels={r_soa_ee[2]}")

    print("\n  TRADE-OFF ANALYSIS:")
    print("  - AoS branchy: simple but poor cache behavior (strided access)")
    print("  - SoA branchless: SIMD-friendly, scans ALL levels (high throughput)")
    print("    In C/AVX2: processes 4 price levels per cycle")
    print("  - SoA early-exit: lowest latency when fill is near top of book")
    print("    But not vectorizable (data-dependent exit)")

    print("\n  HFT STRATEGY:")
    print("  1. Use SoA for the order book data layout (always)")
    print("  2. For matching engine: early-exit (latency-critical fast path)")
    print("  3. For risk/analytics: branchless SIMD scan (throughput matters)")
    print("  4. Pre-compute cumulative quantities per level for O(1) fill checks")

    # --- Show SIMD pseudocode for the branchless scan ---
    print("\n  AVX2 PSEUDOCODE for price level scan:")
    print("    limit_vec = _mm256_set1_pd(limit_price);  // broadcast limit")
    print("    for (i = 0; i < N; i += 4) {")
    print("        prices_vec = _mm256_load_pd(&prices[i]);")
    print("        mask = _mm256_cmp_pd(prices_vec, limit_vec, _CMP_LE_OQ);")
    print("        qty_vec = _mm256_maskload_pd(&qtys[i], mask);")
    print("        sum_vec = _mm256_add_pd(sum_vec, qty_vec);")
    print("    }")


# =============================================================================
# Print Takeaways
# =============================================================================

def print_takeaways():
    """Print key takeaways from this module."""
    print("\n" + "=" * 72)
    print("  KEY TAKEAWAYS")
    print("=" * 72)
    print("""
  1. SIMD processes multiple data elements with one instruction. SSE
     handles 4 floats (128-bit), AVX2 handles 8 floats (256-bit), and
     AVX-512 handles 16 floats (512-bit) simultaneously.

  2. SoA (Structure of Arrays) layout is essential for SIMD. It keeps
     same-type fields contiguous so a single aligned load fills the
     entire SIMD register. AoS requires expensive gather operations.

  3. AUTO-VECTORIZATION requires: countable trip count, no data-dependent
     exits, no loop-carried dependencies, no opaque function calls,
     stride-1 access, and no pointer aliasing. If any condition fails,
     the compiler falls back to scalar code.

  4. ALIGNMENT to cache line boundaries (64 bytes) prevents costly
     cross-line loads. Use aligned_alloc() or alignas(64) in C/C++.
     Unaligned loads on modern CPUs have minimal penalty unless they
     cross a 64-byte boundary.

  5. BRANCHLESS CODE enables vectorization by ensuring all SIMD lanes
     execute the same instruction sequence. Replace if/else with
     arithmetic masks or conditional select (CMOV / VBLENDV).

  6. HFT APPLICATIONS: Order book price arrays in SoA layout, risk
     calculations across positions with SIMD multiply-accumulate,
     Greeks computation as embarrassingly parallel SIMD workload.
     Use early-exit for latency-critical paths, SIMD for throughput.

  7. AVX-512 CAVEAT: wider SIMD is not always faster. Intel CPUs may
     throttle clock frequency when executing AVX-512 instructions.
     Many HFT firms prefer AVX2 on the hot path to avoid jitter from
     frequency transitions.
""")


# =============================================================================
# Main
# =============================================================================

def main():
    print("=" * 72)
    print("  Bonus 01: SIMD and Vectorization")
    print("=" * 72)
    print(f"\n  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")

    demo_1_scalar_vs_vectorized()
    demo_2_aos_vs_soa()
    demo_3_alignment()
    demo_4_branchless()
    demo_5_hft_scenario()
    print_takeaways()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Agner Fog, "Optimizing subroutines in assembly language" — vector
#   programming with XMM/YMM, instruction scheduling, and CPU dispatch —
#   https://www.agner.org/optimize/optimizing_assembly.pdf
# - Easyperf (Denis Bakhvalov), "Vectorization part 1" — how compiler
#   auto-vectorization works and how to read the opt reports —
#   https://easyperf.net/blog/2017/10/24/Vectorization_part1
# - Easyperf, "Tips for writing vectorizable code" — restructuring loops so
#   the compiler can emit SIMD —
#   https://easyperf.net/blog/2017/11/10/Tips_for_writing_vectorizable_code
# - Intel Intrinsics Guide — searchable SSE/AVX/AVX-512 intrinsics reference
#   with per-instruction latency/throughput —
#   https://www.intel.com/content/www/us/en/docs/intrinsics-guide/index.html
# =============================================================================
