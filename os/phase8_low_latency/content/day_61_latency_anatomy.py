"""
Day 61: Latency Anatomy
=======================

Topics Covered:
    - Measuring latency: wall clock, monotonic clock, perf_counter, TSC
    - Percentiles: p50, p99, p99.9, p99.99 and why tail latency matters
    - Jitter: variance in latency and its sources
    - Latency histograms and HdrHistogram concepts
    - Coordinated omission problem
    - Building a reusable latency measurement harness

=============================================================================
SECTION 1: CLOCKS AND TIME SOURCES
=============================================================================

Latency measurement starts with choosing the right clock. Not all clocks
are equal -- using the wrong one gives misleading or incorrect results.

    CLOCK HIERARCHY ON A MODERN x86 SYSTEM
    =======================================

    +-----------------------------------------------------------+
    |  Application Layer                                        |
    |                                                           |
    |  time.time()          Wall clock (affected by NTP/adjtime)|
    |  time.monotonic()     Monotonic (never goes backward)     |
    |  time.perf_counter()  Highest resolution available        |
    +-----------------------------------------------------------+
           |                    |                    |
           v                    v                    v
    +-----------------------------------------------------------+
    |  OS Layer                                                 |
    |                                                           |
    |  gettimeofday()       clock_gettime()      QueryPerf...   |
    |  CLOCK_REALTIME       CLOCK_MONOTONIC      (Windows)      |
    +-----------------------------------------------------------+
           |                    |
           v                    v
    +-----------------------------------------------------------+
    |  Hardware Layer                                            |
    |                                                           |
    |  TSC (Time Stamp       HPET            PIT               |
    |   Counter)             (legacy)        (ancient)          |
    |  ~1ns resolution       ~100ns          ~1ms               |
    |  RDTSC / RDTSCP        Memory-mapped   I/O port          |
    +-----------------------------------------------------------+

    TSC (Time Stamp Counter):
        - A per-core 64-bit register that counts CPU cycles.
        - Read via the RDTSC or RDTSCP instruction.
        - On modern CPUs with "invariant TSC", it ticks at a constant
          rate regardless of frequency scaling (turbo boost, C-states).
        - Fastest possible time source: ~20-25 cycles to read (~7-8ns).
        - HFT systems read TSC directly via inline assembly or intrinsics.
        - Caveat: TSC values may differ across sockets on multi-socket
          systems (though modern hardware synchronizes them).

    time.time() vs time.monotonic() vs time.perf_counter():
    ========================================================

    +------------------+------------+-----------+----------+----------+
    |    Function       | Monotonic? | Adjusted  | Best     | Use      |
    |                   |            | by NTP?   | Resoln   | Case     |
    +------------------+------------+-----------+----------+----------+
    | time.time()       |     NO     |    YES    | ~1us     | Wall     |
    |                   |            |           |          | clock    |
    +------------------+------------+-----------+----------+----------+
    | time.monotonic()  |    YES     |     NO    | ~1us     | Elapsed  |
    |                   |            |           |          | time     |
    +------------------+------------+-----------+----------+----------+
    | time.perf_counter |    YES     |     NO    | ~100ns   | Bench-   |
    | ()                |            |           |          | marking  |
    +------------------+------------+-----------+----------+----------+
    | time.perf_counter |    YES     |     NO    | ~1ns     | Precise  |
    | _ns()             |            |           |          | bench    |
    +------------------+------------+-----------+----------+----------+

    Key rule: NEVER use time.time() for latency measurement.
    It can jump forward or backward when NTP adjusts the system clock.
    A latency measurement could come out negative or off by seconds.

INTERVIEW: Q: What's the difference between wall clock and monotonic clock?
           A: Wall clock (time.time(), CLOCK_REALTIME) tracks "real world"
              time and can be adjusted by NTP, manual clock changes, or leap
              second corrections. It can jump forward or backward. Monotonic
              clock (time.monotonic(), CLOCK_MONOTONIC) only moves forward
              at a steady rate -- it cannot be adjusted. For latency
              measurement, you MUST use a monotonic source because a
              backward jump in wall clock would produce a negative duration,
              and a forward jump (NTP step) could make a 1us operation
              appear to take 500ms. In HFT, even time.perf_counter_ns()
              may not be precise enough -- firms read the TSC directly via
              RDTSCP for sub-10ns measurement granularity.

INTERVIEW: Q: How would you measure latency with nanosecond precision on
              x86?
           A: Use the RDTSCP instruction to read the Time Stamp Counter
              (TSC). RDTSCP is preferred over RDTSC because it serializes
              the instruction stream (prevents out-of-order execution from
              reordering the read). The flow:
              1) RDTSCP before the operation -> get start_tsc
              2) Execute the operation
              3) RDTSCP after the operation -> get end_tsc
              4) Convert: nanoseconds = (end_tsc - start_tsc) / tsc_freq_ghz
              The TSC frequency can be read from /proc/cpuinfo or calibrated
              at startup. On modern Intel/AMD with invariant TSC, this gives
              ~1ns resolution. In Python, you can approximate this with
              time.perf_counter_ns() which typically uses CLOCK_MONOTONIC
              backed by TSC on Linux, giving ~1ns granularity. For true
              RDTSCP access, you need C/C++ or inline assembly.


=============================================================================
SECTION 2: PERCENTILES AND TAIL LATENCY
=============================================================================

"What's your p99?" is the first question in any HFT performance discussion.
Average latency is meaningless -- a system with 1us average but 100ms p99
is unusable for trading.

    WHY PERCENTILES MATTER
    ======================

    Suppose a trading system processes 1,000,000 messages per second.

    Latency distribution:
        p50  =    1 us   (median -- half are faster)
        p90  =    3 us
        p99  =   10 us   (1% of messages take > 10us)
        p99.9 =  50 us   (0.1% take > 50us)
        p99.99= 500 us   (0.01% take > 500us)

    At 1M msg/sec:
        p99.9  = 50us    means 1,000 messages/sec are delayed > 50us
        p99.99 = 500us   means 100 messages/sec are delayed > 500us

    In a market with 100 opportunities per second, if your p99.9 is
    500us while your competitor's is 50us, you lose ~10% of trades
    where you WOULD have won on signal but lost on speed.

    VISUALIZING PERCENTILES
    =======================

    Count
    |
    |****
    |********
    |************
    |**************                                    <- p50 here
    |*************
    |***********
    |*********
    |*******
    |*****
    |***
    |**
    |*                                                 <- p99 here
    |*
    |                                                  <- p99.9 here
    +---------------------------------------------------> Latency
    1us    5us    10us   50us   100us  500us  1ms  10ms

    The "tail" (rightmost part) is where the money is lost.
    A single 10ms spike during a market event means a missed fill
    worth potentially millions.

    PERCENTILE FORMULA
    ==================

    Given N sorted latency samples:
        p(k) = sample at index ceil(k/100 * N)

    Example: 1000 samples, p99 = sample at index 990
             1000 samples, p99.9 = sample at index 999
             1000 samples, p99.99 = need 10,000+ samples for accuracy

    Rule of thumb: To measure p99.X accurately, you need at least
    10^(X+2) samples. For p99.99, you need >= 1,000,000 samples.

INTERVIEW: Q: Why does p99.9 matter more than average in trading systems?
           A: Average latency hides outliers. A system with 1us average
              might have a p99.9 of 1ms due to GC pauses, page faults,
              or context switches. In HFT, you care about EVERY message
              because any one of them could carry the signal for a
              profitable trade. If your order to buy arrives 1ms late on
              the one opportunity that matters, you lose the trade. The
              average doesn't tell you how often you're slow -- percentiles
              do. HFT firms optimize for p99.9 and p99.99 because those
              represent the worst-case scenarios that actually happen in
              production. Some firms track p99.9999 for critical paths.
              The "nines" you care about depend on your message rate:
              at 1M msg/sec, even p99.9999 fires once per second.


=============================================================================
SECTION 3: JITTER AND ITS SOURCES
=============================================================================

Jitter = variance in latency. A system with consistent 5us latency is
better than one oscillating between 1us and 20us, even though the second
has a lower average (if the distribution is skewed).

    SOURCES OF JITTER IN A TRADING SYSTEM
    ======================================

    +---------------------+-------------+----------------------------------+
    | Source              | Magnitude   | Mitigation                       |
    +---------------------+-------------+----------------------------------+
    | OS Scheduler        | 1-10 ms     | isolcpus, CPU pinning,           |
    |  (context switch)   |             | SCHED_FIFO, tickless kernel      |
    +---------------------+-------------+----------------------------------+
    | Interrupts (IRQs)   | 1-100 us    | IRQ affinity (move IRQs off      |
    |                     |             | critical cores), busy-polling     |
    +---------------------+-------------+----------------------------------+
    | TLB miss            | 10-100 ns   | Huge pages (2MB/1GB), mlock()    |
    +---------------------+-------------+----------------------------------+
    | L3 cache miss       | 50-100 ns   | Cache-friendly data structures,  |
    |  (DRAM access)      |             | prefetching, cache partitioning   |
    +---------------------+-------------+----------------------------------+
    | Page fault          | 1-10 us     | mlock(), pre-fault all memory    |
    |  (minor/major)      | / 1-10 ms   | at startup, no swap              |
    +---------------------+-------------+----------------------------------+
    | Garbage Collection  | 1-100 ms    | Don't use GC'd languages on hot  |
    |  (Java GC, Python)  |             | path, or tune GC aggressively    |
    +---------------------+-------------+----------------------------------+
    | NUMA remote access  | 30-100 ns   | numactl --membind, NUMA-aware    |
    |                     | penalty     | allocation                       |
    +---------------------+-------------+----------------------------------+
    | Power management    | 10-100 us   | Disable C-states, disable turbo  |
    |  (C-states, P-states|             | boost, set performance governor   |
    +---------------------+-------------+----------------------------------+
    | Kernel work         | 1 us-10 ms  | nohz_full (tickless), RCU        |
    |  (timers, RCU, etc) |             | callbacks off critical cores      |
    +---------------------+-------------+----------------------------------+

    In Python specifically, additional sources of jitter:
        - GIL contention (threads waiting to acquire the GIL)
        - Garbage collector (reference counting + cyclic GC)
        - Memory allocation (malloc/free)
        - JIT compilation (in PyPy)

    HFT systems mitigate ALL of the above on their critical paths.
    The hot path is typically C/C++ with:
        - No dynamic memory allocation (pre-allocated pools)
        - No system calls (busy-polling for network data)
        - CPU isolation (no other process on the core)
        - Kernel bypass (DPDK/Solarflare OpenOnload for networking)


=============================================================================
SECTION 4: LATENCY HISTOGRAMS AND HdrHistogram
=============================================================================

A histogram bins latency values into ranges (buckets) and counts how many
samples fall into each bucket. This gives a complete picture of the
distribution, not just a few percentiles.

    LINEAR vs LOGARITHMIC BUCKETING
    ===============================

    Linear buckets (0-1us, 1-2us, 2-3us, ...):
        - Wastes space: you need millions of buckets to cover 1us to 1s.
        - Most buckets in the tail will be empty.

    Logarithmic buckets (1-2us, 2-4us, 4-8us, 8-16us, ...):
        - Each bucket covers a range that doubles.
        - Covers a huge range with few buckets.
        - BUT: precision is poor at higher values (a bucket covering
          512ms-1024ms is not very useful).

    HdrHistogram (High Dynamic Range):
        - Uses sub-buckets within each logarithmic bucket.
        - Provides configurable precision (e.g., 3 significant digits).
        - Covers values from 1ns to hours with only ~tens of KB.
        - Used by virtually every HFT firm for latency tracking.

    HdrHistogram Structure (simplified):
    =====================================

    Bucket 0 (1-2):     [0][1]  (2 sub-buckets, 1 unit each)
    Bucket 1 (2-4):     [0][1]  (2 sub-buckets, 1 unit each)
    Bucket 2 (4-8):     [0][1]  (2 sub-buckets, 2 units each)
    Bucket 3 (8-16):    [0][1]  (2 sub-buckets, 4 units each)
    Bucket 4 (16-32):   [0][1]  (2 sub-buckets, 8 units each)
    ...

    With 3 significant digits of precision, each log bucket has
    1024-2048 sub-buckets, giving < 0.1% error at any value.


=============================================================================
SECTION 5: COORDINATED OMISSION
=============================================================================

Coordinated omission is a benchmarking anti-pattern that makes systems
appear faster than they actually are. It was named by Gil Tene (Azul
Systems, creator of HdrHistogram).

    THE PROBLEM
    ===========

    Typical benchmark loop:

        for each request:
            start = now()
            send_request()
            wait_for_response()
            end = now()
            record(end - start)

    If the system stalls for 100ms (e.g., GC pause), here's what happens:

    Timeline:
    =========
    t=0ms    Request 1 sent, response at t=1ms     -> recorded: 1ms
    t=1ms    Request 2 sent, response at t=2ms     -> recorded: 1ms
    t=2ms    Request 3 sent... SYSTEM STALLS (GC)
    t=102ms  Response to request 3 arrives          -> recorded: 100ms
    t=102ms  Request 4 sent, response at t=103ms   -> recorded: 1ms
    t=103ms  Request 5 sent, response at t=104ms   -> recorded: 1ms

    What SHOULD have been recorded (if requests were independent):
    =========
    t=0ms    Request 1 sent, response at t=1ms     -> recorded: 1ms
    t=1ms    Request 2 sent, response at t=2ms     -> recorded: 1ms
    t=2ms    Request 3 would be sent                -> recorded: 100ms
    t=3ms    Request 4 WOULD have been sent at t=3  -> recorded: 99ms
    t=4ms    Request 5 WOULD have been sent at t=4  -> recorded: 98ms
    ...
    t=102ms  Request 102 would have been sent       -> recorded: 1ms

    The benchmark loop "coordinates" with the stall: it stops sending
    requests during the pause, so only ONE bad measurement is recorded
    instead of the ~100 that should have been. This makes the p99 look
    much better than reality.

    In real trading, market data keeps arriving whether your system is
    stalled or not. Messages queue up. Every queued message has higher
    latency, not just the one that triggered the stall.

INTERVIEW: Q: What is coordinated omission and why does it make benchmarks
              misleading?
           A: Coordinated omission occurs when a benchmark synchronizes
              its request rate with the system's response time. If the
              system stalls, the benchmark pauses too (because it waits
              for the response before sending the next request). This
              means a 100ms stall shows up as ONE slow measurement
              instead of affecting all the requests that WOULD have been
              sent during those 100ms. The fix is to use a fixed-rate
              sender that records expected_send_time as the start, not
              actual_send_time. That way, a stall correctly penalizes all
              requests that were delayed. HdrHistogram supports coordinated
              omission correction via its expectedInterval parameter. In
              HFT, this matters because market data arrives at a fixed
              rate regardless of your system's state -- if you stall,
              every subsequent message in the queue has additional latency.

"""

import time
import math
import sys
import os
import platform
import statistics
import random

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates latency measurement using Python's time module.
# In production C/C++, you would use rdtsc/rdtscp intrinsics or
# clock_gettime(CLOCK_MONOTONIC) for sub-nanosecond precision instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# =============================================================================
# DEMO 1: Clock Comparison
# =============================================================================
def demo_1_clock_comparison():
    """
    Compare time.time(), time.monotonic_ns(), and time.perf_counter_ns().
    Show resolution differences, monotonicity guarantees, and why
    perf_counter is the right choice for latency measurement.
    """
    print("=" * 60)
    print("DEMO 1: CLOCK COMPARISON")
    print("=" * 60)

    # --- Part A: Clock info ---
    print("\n--- Clock Metadata (from time.get_clock_info) ---\n")
    clocks = ["time", "monotonic", "perf_counter"]
    print(f"{'Clock':<18} {'Adjustable':<13} {'Monotonic':<12} "
          f"{'Resolution (ns)':<18} {'Implementation'}")
    print("-" * 85)
    for name in clocks:
        info = time.get_clock_info(name)
        res_ns = info.resolution * 1e9
        print(f"{name:<18} {str(info.adjustable):<13} "
              f"{str(info.monotonic):<12} {res_ns:<18.1f} "
              f"{info.implementation}")

    # --- Part B: Resolution test ---
    # Measure the smallest detectable time delta for each clock
    print("\n--- Smallest Detectable Delta (empirical) ---\n")

    def measure_min_delta_ns(clock_fn_ns, trials=10000):
        """Find the smallest non-zero delta from a nanosecond clock."""
        min_delta = float('inf')
        for _ in range(trials):
            t1 = clock_fn_ns()
            t2 = clock_fn_ns()
            delta = t2 - t1
            if delta > 0:
                min_delta = min(min_delta, delta)
        return min_delta if min_delta != float('inf') else 0

    def measure_min_delta_float(clock_fn, trials=10000):
        """Find the smallest non-zero delta from a float-seconds clock."""
        min_delta = float('inf')
        for _ in range(trials):
            t1 = clock_fn()
            t2 = clock_fn()
            delta = t2 - t1
            if delta > 0:
                min_delta = min(min_delta, delta)
        return min_delta * 1e9 if min_delta != float('inf') else 0

    deltas = {
        "time.time()": measure_min_delta_float(time.time),
        "time.monotonic_ns()": measure_min_delta_ns(time.monotonic_ns),
        "time.perf_counter_ns()": measure_min_delta_ns(time.perf_counter_ns),
    }

    print(f"{'Clock Function':<28} {'Min Delta (ns)':<16} {'Min Delta (us)'}")
    print("-" * 60)
    for name, delta_ns in deltas.items():
        print(f"{name:<28} {delta_ns:<16.0f} {delta_ns/1000:<.3f}")

    # --- Part C: Monotonicity test ---
    print("\n--- Monotonicity Check ---\n")
    # time.time() can go backward (NTP adjustment), monotonic cannot

    def check_monotonicity(clock_fn_ns, label, samples=100000):
        """Check if a clock ever produces non-increasing values."""
        backwards = 0
        prev = clock_fn_ns()
        for _ in range(samples):
            curr = clock_fn_ns()
            if curr < prev:
                backwards += 1
            prev = curr
        return backwards

    for label, fn in [("monotonic_ns", time.monotonic_ns),
                      ("perf_counter_ns", time.perf_counter_ns)]:
        backwards = check_monotonicity(fn, label)
        status = "GUARANTEED MONOTONIC" if backwards == 0 else \
            f"WENT BACKWARD {backwards} times!"
        print(f"  {label}: {status} (100K samples)")

    print(f"\n  time.time() is NOT guaranteed monotonic.")
    print(f"  It can jump backward during NTP adjustments.")
    print(f"  NEVER use time.time() for latency measurement.")

    # --- Part D: Overhead of clock reads ---
    print("\n--- Clock Read Overhead ---\n")
    num_reads = 100000

    clock_fns = [
        ("time.time()", lambda: time.time()),
        ("time.monotonic_ns()", lambda: time.monotonic_ns()),
        ("time.perf_counter_ns()", lambda: time.perf_counter_ns()),
    ]

    print(f"{'Clock Function':<28} {'Overhead per read (ns)'}")
    print("-" * 52)
    for name, fn in clock_fns:
        start = time.perf_counter_ns()
        for _ in range(num_reads):
            fn()
        end = time.perf_counter_ns()
        per_read_ns = (end - start) / num_reads
        print(f"{name:<28} {per_read_ns:>10.1f}")

    print(f"\n[INSIGHT] perf_counter_ns gives the best resolution with")
    print(f"  monotonic guarantees. For HFT-grade measurement, you'd")
    print(f"  read TSC directly via RDTSCP (~7-8ns overhead).")
    print()


# =============================================================================
# DEMO 2: Percentile Calculator
# =============================================================================
def demo_2_percentile_calculator():
    """
    Generate synthetic latency data with a realistic distribution:
    most samples are fast, with a long tail of slow outliers.
    Compute p50/p90/p99/p99.9/p99.99 and show how tail latency
    dominates system behavior in HFT.
    """
    print("=" * 60)
    print("DEMO 2: PERCENTILE CALCULATOR")
    print("=" * 60)

    random.seed(42)  # reproducible

    # Generate realistic HFT-like latency distribution:
    # - 95% of samples: normal around 2us with small stddev
    # - 4% of samples:  "warm" outliers around 10-50us (cache miss, etc.)
    # - 0.9% of samples: "cold" outliers around 100-500us (TLB miss, IRQ)
    # - 0.1% of samples: "catastrophic" outliers 1-10ms (context switch, GC)
    num_samples = 100000
    latencies_us = []

    for _ in range(num_samples):
        r = random.random()
        if r < 0.95:
            # Fast path: most operations
            lat = max(0.5, random.gauss(2.0, 0.5))
        elif r < 0.99:
            # Warm outlier: cache miss, branch mispredict
            lat = random.uniform(10, 50)
        elif r < 0.999:
            # Cold outlier: TLB miss, interrupt
            lat = random.uniform(100, 500)
        else:
            # Catastrophic: context switch, GC pause
            lat = random.uniform(1000, 10000)
        latencies_us.append(lat)

    latencies_us.sort()

    # Compute percentiles
    def percentile(sorted_data, p):
        """Compute the p-th percentile from sorted data."""
        n = len(sorted_data)
        idx = math.ceil(p / 100.0 * n) - 1
        idx = max(0, min(idx, n - 1))
        return sorted_data[idx]

    percentiles = [50, 90, 95, 99, 99.9, 99.99]
    avg = sum(latencies_us) / len(latencies_us)
    min_val = latencies_us[0]
    max_val = latencies_us[-1]

    print(f"\n--- Synthetic Latency Distribution ({num_samples:,} samples) ---\n")
    print(f"  95.0% samples: ~2us   (fast path)")
    print(f"   4.0% samples: 10-50us (cache miss)")
    print(f"   0.9% samples: 100-500us (TLB miss, IRQ)")
    print(f"   0.1% samples: 1-10ms (context switch, GC)\n")

    print(f"{'Metric':<20} {'Value (us)':>14} {'Value (ms)':>14}")
    print("-" * 50)
    print(f"{'Min':<20} {min_val:>14.2f} {min_val/1000:>14.4f}")
    print(f"{'Average':<20} {avg:>14.2f} {avg/1000:>14.4f}")
    for p in percentiles:
        val = percentile(latencies_us, p)
        label = f"p{p:g}"
        print(f"{label:<20} {val:>14.2f} {val/1000:>14.4f}")
    print(f"{'Max':<20} {max_val:>14.2f} {max_val/1000:>14.4f}")

    # Show the impact: what happens at 1M msg/sec
    print(f"\n--- Impact at 1,000,000 messages/sec ---\n")
    msg_rate = 1_000_000
    print(f"{'Percentile':<12} {'Latency (us)':>14} {'Msgs/sec exceeding':>22}")
    print("-" * 50)
    for p in percentiles:
        val = percentile(latencies_us, p)
        exceeding = msg_rate * (1 - p / 100.0)
        print(f"p{p:<10g} {val:>14.2f} {exceeding:>22,.0f}")

    # Show why average is meaningless
    p99 = percentile(latencies_us, 99)
    p999 = percentile(latencies_us, 99.9)
    print(f"\n[KEY INSIGHT]")
    print(f"  Average latency: {avg:.2f} us -- looks great!")
    print(f"  But p99 = {p99:.1f} us ({p99/avg:.0f}x the average)")
    print(f"  And p99.9 = {p999:.1f} us ({p999/avg:.0f}x the average)")
    print(f"  At 1M msg/sec, p99.9 fires {msg_rate * 0.001:,.0f} times/sec.")
    print(f"  If any of those carry a profitable signal, you lose money.")
    print()


# =============================================================================
# DEMO 3: ASCII Histogram
# =============================================================================
def demo_3_ascii_histogram():
    """
    Build and display an ASCII latency histogram with logarithmic
    buckets, similar to HdrHistogram's output format. Shows how
    logarithmic bucketing captures the full range of latencies from
    sub-microsecond to millisecond.
    """
    print("=" * 60)
    print("DEMO 3: ASCII LATENCY HISTOGRAM (LOG BUCKETS)")
    print("=" * 60)

    random.seed(42)

    # Generate latency data with the same distribution as Demo 2
    num_samples = 50000
    latencies_us = []
    for _ in range(num_samples):
        r = random.random()
        if r < 0.95:
            lat = max(0.5, random.gauss(2.0, 0.5))
        elif r < 0.99:
            lat = random.uniform(10, 50)
        elif r < 0.999:
            lat = random.uniform(100, 500)
        else:
            lat = random.uniform(1000, 10000)
        latencies_us.append(lat)

    # Build logarithmic buckets: [0.5, 1), [1, 2), [2, 4), [4, 8), ...
    def build_log_histogram(data, base=2.0, min_val=0.5):
        """Build a histogram with logarithmic bucket boundaries."""
        if not data:
            return [], []

        max_val = max(data)
        # Generate bucket boundaries
        boundaries = [min_val]
        boundary = min_val
        while boundary < max_val:
            boundary *= base
            boundaries.append(boundary)

        # Count samples in each bucket
        counts = [0] * (len(boundaries) - 1)
        for val in data:
            for i in range(len(boundaries) - 1):
                if boundaries[i] <= val < boundaries[i + 1]:
                    counts[i] += 1
                    break
            else:
                # Value >= last boundary, put in last bucket
                counts[-1] += 1

        return boundaries, counts

    boundaries, counts = build_log_histogram(latencies_us)
    max_count = max(counts) if counts else 1
    bar_width = 45

    print(f"\n{'Bucket Range (us)':<24} {'Count':>7} {'%':>7}  Distribution")
    print("-" * 90)

    cumulative = 0
    for i in range(len(counts)):
        lo = boundaries[i]
        hi = boundaries[i + 1]
        count = counts[i]
        cumulative += count
        pct = (count / num_samples) * 100
        cum_pct = (cumulative / num_samples) * 100
        bar_len = int((count / max_count) * bar_width)
        bar = "#" * bar_len

        # Format bucket range
        if hi < 1000:
            range_str = f"[{lo:>8.1f}, {hi:>8.1f})"
        else:
            range_str = f"[{lo:>8.0f}, {hi:>8.0f})"

        # Mark important percentiles
        marker = ""
        if 49 < cum_pct <= 51:
            marker = " <-- p50"
        elif 89 < cum_pct <= 91:
            marker = " <-- p90"
        elif 98.5 < cum_pct <= 99.5:
            marker = " <-- p99"
        elif 99.85 < cum_pct <= 99.95:
            marker = " <-- p99.9"

        if count > 0:
            print(f"{range_str:<24} {count:>7} {pct:>6.2f}% "
                  f" {bar}{marker}")

    print(f"\n  Total samples: {num_samples:,}")
    print(f"  Bucket count:  {len(counts)} (log2 buckets)")
    print(f"\n[INSIGHT] Logarithmic buckets cover 4+ orders of magnitude")
    print(f"  (0.5us to 16,000us) with only {len(counts)} buckets.")
    print(f"  Linear buckets would need 16,000+ to cover the same range.")
    print(f"  HdrHistogram refines this further with sub-buckets for")
    print(f"  configurable precision (typically 3 significant digits).")
    print()


# =============================================================================
# DEMO 4: Latency Measurement Harness
# =============================================================================
def demo_4_latency_harness():
    """
    Build a reusable latency measurement harness class that collects
    measurements and reports comprehensive statistics including
    percentiles, histogram, and jitter metrics.
    """
    print("=" * 60)
    print("DEMO 4: LATENCY MEASUREMENT HARNESS")
    print("=" * 60)

    class LatencyHarness:
        """
        A reusable harness for collecting and analyzing latency measurements.
        Stores raw nanosecond timestamps and computes stats on demand.

        Usage:
            harness = LatencyHarness("order_entry")
            for msg in messages:
                harness.start()
                process(msg)
                harness.stop()
            harness.report()
        """

        def __init__(self, name="unnamed"):
            self.name = name
            self.samples_ns = []
            self._start_ns = None

        def start(self):
            """Mark the start of a measurement."""
            self._start_ns = time.perf_counter_ns()

        def stop(self):
            """Mark the end of a measurement and record the delta."""
            if self._start_ns is None:
                raise RuntimeError("stop() called without start()")
            end_ns = time.perf_counter_ns()
            self.samples_ns.append(end_ns - self._start_ns)
            self._start_ns = None

        def record_ns(self, duration_ns):
            """Directly record a duration in nanoseconds."""
            self.samples_ns.append(duration_ns)

        def percentile(self, p):
            """Compute the p-th percentile in nanoseconds."""
            if not self.samples_ns:
                return 0
            sorted_samples = sorted(self.samples_ns)
            idx = max(0, min(math.ceil(p / 100.0 * len(sorted_samples)) - 1,
                             len(sorted_samples) - 1))
            return sorted_samples[idx]

        def stats(self):
            """Compute comprehensive latency statistics."""
            if not self.samples_ns:
                return {}
            s = sorted(self.samples_ns)
            n = len(s)
            mean = sum(s) / n
            variance = sum((x - mean) ** 2 for x in s) / n
            stddev = math.sqrt(variance)

            return {
                "count": n,
                "min_ns": s[0],
                "max_ns": s[-1],
                "mean_ns": mean,
                "stddev_ns": stddev,
                "p50_ns": self.percentile(50),
                "p90_ns": self.percentile(90),
                "p99_ns": self.percentile(99),
                "p99.9_ns": self.percentile(99.9),
                "p99.99_ns": self.percentile(99.99),
                "jitter_ns": stddev,  # stddev is a measure of jitter
                "cv_pct": (stddev / mean * 100) if mean > 0 else 0,
            }

        def report(self):
            """Print a formatted latency report."""
            st = self.stats()
            if not st:
                print(f"  [{self.name}] No samples collected.")
                return

            print(f"\n  Latency Report: {self.name}")
            print(f"  {'=' * 50}")
            print(f"  {'Samples':<20} {st['count']:>15,}")
            print(f"  {'Min':<20} {st['min_ns']:>12,} ns "
                  f"({st['min_ns']/1000:.2f} us)")
            print(f"  {'Mean':<20} {st['mean_ns']:>12,.0f} ns "
                  f"({st['mean_ns']/1000:.2f} us)")
            print(f"  {'Stddev':<20} {st['stddev_ns']:>12,.0f} ns "
                  f"({st['stddev_ns']/1000:.2f} us)")
            print(f"  {'p50':<20} {st['p50_ns']:>12,} ns "
                  f"({st['p50_ns']/1000:.2f} us)")
            print(f"  {'p90':<20} {st['p90_ns']:>12,} ns "
                  f"({st['p90_ns']/1000:.2f} us)")
            print(f"  {'p99':<20} {st['p99_ns']:>12,} ns "
                  f"({st['p99_ns']/1000:.2f} us)")
            print(f"  {'p99.9':<20} {st['p99.9_ns']:>12,} ns "
                  f"({st['p99.9_ns']/1000:.2f} us)")
            print(f"  {'p99.99':<20} {st['p99.99_ns']:>12,} ns "
                  f"({st['p99.99_ns']/1000:.2f} us)")
            print(f"  {'Max':<20} {st['max_ns']:>12,} ns "
                  f"({st['max_ns']/1000:.2f} us)")
            print(f"  {'Jitter (stddev)':<20} {st['jitter_ns']:>12,.0f} ns")
            print(f"  {'CV (stddev/mean)':<20} {st['cv_pct']:>12.1f}%")

    # --- Exercise the harness with a real workload ---

    # Workload 1: Tight arithmetic loop (CPU-bound)
    harness_cpu = LatencyHarness("cpu_arithmetic")
    for _ in range(10000):
        harness_cpu.start()
        # Simulate a small computation (like checking a trading signal)
        total = 0
        for j in range(100):
            total += j * j
        harness_cpu.stop()

    harness_cpu.report()

    # Workload 2: Dictionary lookup (memory-bound, cache-friendly)
    lookup_table = {i: i * i for i in range(1000)}
    harness_lookup = LatencyHarness("dict_lookup")
    for _ in range(10000):
        harness_lookup.start()
        _ = lookup_table.get(500, 0)
        harness_lookup.stop()

    harness_lookup.report()

    # Workload 3: List allocation (memory allocation jitter)
    harness_alloc = LatencyHarness("list_allocation")
    for _ in range(10000):
        harness_alloc.start()
        _ = [0] * 1000  # allocate a list of 1000 elements
        harness_alloc.stop()

    harness_alloc.report()

    # Compare tail latency ratios
    print(f"\n  --- Tail Latency Ratio (p99.9 / p50) ---\n")
    for h in [harness_cpu, harness_lookup, harness_alloc]:
        st = h.stats()
        if st and st["p50_ns"] > 0:
            ratio = st["p99.9_ns"] / st["p50_ns"]
            print(f"  {h.name:<20} p99.9/p50 = {ratio:>8.1f}x")

    print(f"\n[INSIGHT] Even simple operations show tail latency ratios")
    print(f"  of 2-10x or more. Memory allocation typically has the")
    print(f"  worst tail because malloc may need to request pages from")
    print(f"  the OS. This is why HFT systems pre-allocate everything.")
    print()


# =============================================================================
# DEMO 5: Jitter Measurement
# =============================================================================
def demo_5_jitter_measurement():
    """
    Measure jitter by timing a tight loop and analyzing the variance
    in iteration times. Demonstrates how OS scheduling, interrupts,
    and other system activity create unpredictable latency spikes
    even in a simple loop.
    """
    print("=" * 60)
    print("DEMO 5: JITTER MEASUREMENT")
    print("=" * 60)

    # --- Part A: Measure jitter in a tight timing loop ---
    print(f"\n--- Measuring jitter in a tight timing loop ---")
    print(f"  (Each iteration does a fixed small computation)\n")

    num_iterations = 50000
    deltas_ns = []

    # Pre-compute to avoid measurement artifacts
    prev = time.perf_counter_ns()
    for _ in range(num_iterations):
        # Small fixed-cost operation
        x = 1 + 1
        now = time.perf_counter_ns()
        deltas_ns.append(now - prev)
        prev = now

    # Filter out the first few (warmup)
    deltas_ns = deltas_ns[100:]

    deltas_ns_sorted = sorted(deltas_ns)
    n = len(deltas_ns_sorted)
    mean_ns = sum(deltas_ns_sorted) / n
    variance = sum((d - mean_ns) ** 2 for d in deltas_ns_sorted) / n
    stddev_ns = math.sqrt(variance)
    median_ns = deltas_ns_sorted[n // 2]

    # Percentiles
    def pctl(data, p):
        idx = max(0, min(math.ceil(p / 100.0 * len(data)) - 1, len(data) - 1))
        return data[idx]

    p50 = pctl(deltas_ns_sorted, 50)
    p90 = pctl(deltas_ns_sorted, 90)
    p99 = pctl(deltas_ns_sorted, 99)
    p999 = pctl(deltas_ns_sorted, 99.9)
    p9999 = pctl(deltas_ns_sorted, 99.99)

    print(f"  {'Iterations':<24} {n:>12,}")
    print(f"  {'Mean delta':<24} {mean_ns:>12,.0f} ns")
    print(f"  {'Stddev (jitter)':<24} {stddev_ns:>12,.0f} ns")
    print(f"  {'CV (stddev/mean)':<24} {stddev_ns/mean_ns*100:>12.1f}%")
    print(f"  {'Min':<24} {deltas_ns_sorted[0]:>12,} ns")
    print(f"  {'p50':<24} {p50:>12,} ns")
    print(f"  {'p90':<24} {p90:>12,} ns")
    print(f"  {'p99':<24} {p99:>12,} ns")
    print(f"  {'p99.9':<24} {p999:>12,} ns")
    print(f"  {'p99.99':<24} {p9999:>12,} ns")
    print(f"  {'Max':<24} {deltas_ns_sorted[-1]:>12,} ns")

    # --- Part B: Identify spikes ---
    print(f"\n--- Jitter Spike Analysis ---\n")
    # Define a spike as > 10x the median
    spike_threshold = median_ns * 10
    spikes = [d for d in deltas_ns if d > spike_threshold]
    spike_pct = len(spikes) / len(deltas_ns) * 100

    print(f"  Spike threshold:  > {spike_threshold:,.0f} ns "
          f"(10x median of {median_ns:,} ns)")
    print(f"  Spikes detected:  {len(spikes):,} ({spike_pct:.3f}%)")

    if spikes:
        print(f"  Largest spike:    {max(spikes):,} ns "
              f"({max(spikes)/1000:.1f} us)")
        print(f"  Average spike:    {sum(spikes)/len(spikes):,.0f} ns "
              f"({sum(spikes)/len(spikes)/1000:.1f} us)")

    # --- Part C: Show jitter distribution in buckets ---
    print(f"\n--- Jitter Distribution (iteration-to-iteration delta) ---\n")

    # Create buckets relative to the median
    bucket_defs = [
        ("< 1x median", 0, median_ns),
        ("1-2x median", median_ns, median_ns * 2),
        ("2-5x median", median_ns * 2, median_ns * 5),
        ("5-10x median", median_ns * 5, median_ns * 10),
        ("10-100x median", median_ns * 10, median_ns * 100),
        ("> 100x median", median_ns * 100, float('inf')),
    ]

    max_bar = 40
    max_count_for_bar = max(
        sum(1 for d in deltas_ns if lo <= d < hi)
        for _, lo, hi in bucket_defs
    )

    print(f"  {'Range':<20} {'Count':>8} {'%':>8}  Distribution")
    print(f"  {'-' * 70}")
    for label, lo, hi in bucket_defs:
        count = sum(1 for d in deltas_ns if lo <= d < hi)
        pct = count / len(deltas_ns) * 100
        bar_len = int((count / max_count_for_bar) * max_bar) if max_count_for_bar > 0 else 0
        bar = "#" * bar_len
        if count > 0:
            print(f"  {label:<20} {count:>8,} {pct:>7.2f}%  {bar}")

    # --- Part D: Platform-specific info ---
    print(f"\n--- Platform Information ---\n")
    print(f"  OS:           {platform.system()} {platform.release()}")
    print(f"  Python:       {sys.version.split()[0]}")
    print(f"  CPU:          {platform.machine()}")
    if platform.system() == "Darwin":
        try:
            import subprocess
            result = subprocess.run(
                ["sysctl", "-n", "hw.ncpu"],
                capture_output=True, text=True, timeout=5
            )
            print(f"  Cores:        {result.stdout.strip()}")
        except Exception:
            pass
        print(f"  Timer source: mach_absolute_time (Mach kernel)")
    elif platform.system() == "Linux":
        # Try to read clocksource
        try:
            with open("/sys/devices/system/clocksource/"
                       "clocksource0/current_clocksource") as f:
                print(f"  Timer source: {f.read().strip()}")
        except FileNotFoundError:
            print(f"  Timer source: (could not determine)")

    print(f"\n[INSIGHT] Even on an idle system, iteration times vary by")
    print(f"  10-100x due to OS scheduling, interrupts, and cache effects.")
    print(f"  On Linux, HFT firms mitigate this with:")
    print(f"  - isolcpus: remove cores from the OS scheduler")
    print(f"  - nohz_full: disable timer ticks on isolated cores")
    print(f"  - irqaffinity: steer all interrupts to non-critical cores")
    print(f"  - SCHED_FIFO: real-time scheduling priority")
    print(f"  On macOS, these kernel-level tunings are not available,")
    print(f"  which is one reason production HFT runs on Linux.")
    print()


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 61: LATENCY ANATOMY")
    print("=" * 60 + "\n")

    demo_1_clock_comparison()
    demo_2_percentile_calculator()
    demo_3_ascii_histogram()
    demo_4_latency_harness()
    demo_5_jitter_measurement()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. USE THE RIGHT CLOCK: Never measure latency with time.time().
       Use time.perf_counter_ns() for Python benchmarks, or RDTSCP
       for nanosecond-grade measurement in C/C++. The clock itself
       has overhead (25-100ns) which sets a floor on what you can
       measure.

    2. PERCENTILES OVER AVERAGES: Average latency is meaningless in
       HFT. A system with 1us average and 10ms p99.9 loses money.
       Always report p50, p99, p99.9, and p99.99. At 1M messages/sec,
       p99.9 fires 1,000 times per second -- those are 1,000
       opportunities to lose a trade.

    3. JITTER IS THE ENEMY: Consistent 5us is better than variable
       1-20us. Sources of jitter include OS scheduling, interrupts,
       cache misses, page faults, GC pauses, and power management.
       HFT firms eliminate all of these on their critical paths.

    4. LOGARITHMIC HISTOGRAMS: Use logarithmic bucketing (or
       HdrHistogram) to capture the full latency distribution from
       nanoseconds to seconds without excessive memory. Linear
       histograms waste space on empty high-value buckets.

    5. BEWARE COORDINATED OMISSION: If your benchmark waits for each
       response before sending the next request, stalls are under-
       counted. Use a fixed-rate sender and measure from intended
       send time, not actual send time. Real market data does not
       pause when your system stalls.

    6. MEASUREMENT HARNESS: Build a reusable latency harness that
       collects raw nanosecond samples, computes percentiles, and
       reports jitter metrics. Instrument every component of your
       trading system. You cannot optimize what you do not measure.
""")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Gil Tene, "How NOT to Measure Latency" (InfoQ talk) — coordinated
#   omission explained and why the mean/p50 lie about tail latency.
#   https://www.infoq.com/presentations/latency-response-time/
# - Tyler Treat, "Everything You Know About Latency Is Wrong" — a written
#   walk-through of coordinated omission with worked examples.
#   https://bravenewgeek.com/everything-you-know-about-latency-is-wrong/
# - HdrHistogram — the constant-cost, high-dynamic-range recorder you use
#   instead of storing the mean.
#   https://github.com/HdrHistogram/HdrHistogram
# =============================================================================
