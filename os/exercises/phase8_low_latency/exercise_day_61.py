#!/usr/bin/env python3
"""
Exercise -- Day 61: Latency Anatomy
=====================================
Phase 8: Low Latency Systems

Focus: Monotonic clocks, percentile computation, latency histograms,
       coordinated omission, jitter detection. Core knowledge for HFT
       interviews where nanoseconds matter.

Instructions:
    1. Read each quiz question and try to answer before checking.
    2. Fill in the TODO sections in each exercise function.
    3. Run this file to see the solutions: python exercise_day_61.py

Prerequisites: time, math, threading (stdlib only)
"""

import time
import math
import threading
import random
import functools
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# QUIZ QUESTIONS
# =============================================================================

QUIZ = """
+======================================================================+
|                  DAY 61 QUIZ: LATENCY ANATOMY                        |
+======================================================================+

Q1. Why must latency measurements use a monotonic clock (e.g.,
    clock_gettime(CLOCK_MONOTONIC) / time.monotonic_ns()) instead of
    wall-clock time (gettimeofday / time.time())?

    A) Wall-clock time has lower resolution than monotonic time
    B) Wall-clock time can jump forward or backward due to NTP
       adjustments, leap seconds, or manual corrections, making
       interval measurements unreliable
    C) Monotonic clocks are faster to read because they avoid
       system calls
    D) Wall-clock time is only accurate to millisecond granularity


Q2. A system processes 1,000,000 requests. The p99.9 latency is 5ms.
    How many requests experienced latency >= 5ms?

    A) 10 requests
    B) 100 requests
    C) 1,000 requests
    D) 10,000 requests


Q3. What is "coordinated omission" in latency benchmarking?

    A) Deliberately omitting outlier measurements to get cleaner data
    B) The systematic error where a benchmark that waits for each
       response before sending the next request fails to record the
       latency experienced by requests that WOULD have arrived during
       a stall, under-reporting true user-experienced latency
    C) A technique for coordinating multiple benchmark clients to
       avoid overloading the system
    D) The practice of omitting cold-start measurements from results


Q4. On x86-64, which is the lowest-overhead method for sub-microsecond
    timing, and what is its main caveat?

    A) clock_gettime(CLOCK_MONOTONIC) -- no caveats, always preferred
    B) RDTSC (Read Time Stamp Counter) -- provides cycle-level
       resolution but TSC frequency may vary across cores, may not
       be invariant on older CPUs, and requires conversion from
       cycles to wall time
    C) gettimeofday() -- offers nanosecond precision with no overhead
    D) QueryPerformanceCounter -- portable across all architectures


Q5. For an HFT market-making system, which latency metric matters
    most and why?

    A) Mean latency -- it represents the average user experience
    B) Median (p50) -- it is the most statistically robust measure
    C) p99 or higher tail latencies -- in HFT, the worst-case
       latencies determine whether you get filled on adverse
       selections; a single slow tick can mean missing a cancel and
       eating a losing trade
    D) Minimum latency -- it shows the system's best-case capability

"""

# =============================================================================
# QUIZ ANSWERS
# =============================================================================

QUIZ_ANSWERS = """
+======================================================================+
|                        QUIZ ANSWERS                                  |
+======================================================================+

Q1. Answer: B
    Wall-clock time (CLOCK_REALTIME / gettimeofday) is adjusted by
    NTP, which can slew the clock forward or backward by milliseconds
    or even seconds. A latency measurement spanning an NTP adjustment
    can appear negative or wildly inflated. Monotonic clocks guarantee
    they never go backward and are immune to NTP corrections. In HFT
    systems, even a 1ms NTP slew during a measurement window can
    completely corrupt timing data.

Q2. Answer: C
    p99.9 means 99.9% of requests completed in <= 5ms. The remaining
    0.1% exceeded 5ms. 0.1% of 1,000,000 = 1,000 requests. This is
    a common interview trap -- candidates often confuse the percentile
    direction or make decimal errors. Note: 1,000 slow requests in a
    trading system can represent enormous P&L impact.

Q3. Answer: B
    Coined by Gil Tene. In a closed-loop benchmark (send request,
    wait for response, send next), when a response takes 1 second,
    the benchmark records ONE slow request. But in a real system
    receiving 10,000 req/s, during that 1-second stall ~10,000
    requests would have ALSO been delayed. The benchmark omits all
    of them, dramatically understating tail latency. Fix: use
    open-loop benchmarks or apply correction (e.g., wrk2 tool).

Q4. Answer: B
    RDTSC reads the CPU cycle counter in ~20-25 cycles (vs ~250
    cycles for clock_gettime via vDSO). On modern CPUs with an
    invariant TSC (constant_tsc + nonstop_tsc flags), the frequency
    is fixed regardless of power state. However, you must calibrate
    TSC frequency to convert cycles to nanoseconds, and on older or
    virtualized systems the TSC may not be invariant. HFT systems
    typically verify invariant TSC at startup and pre-calibrate.

Q5. Answer: C
    In HFT, you are racing against other participants. Mean and
    median latency are irrelevant when a single p99.9 spike causes
    you to be late canceling a stale quote. The "tail" IS the risk.
    Market makers specifically optimize for worst-case latency
    because adverse selection concentrates in exactly those moments
    when the system is slowest (correlated with market volatility
    spikes). Many firms track p99.99 or even max latency.
"""


# =============================================================================
# EXERCISE 1: Percentile Calculator (no numpy)
# =============================================================================

"""
Exercise 1: Percentile Calculator
-----------------------------------
Implement a function that takes a list of latency values (in microseconds)
and returns a dict with keys: p50, p90, p99, p99.9, p99.99.

Use the nearest-rank method: for percentile p over N sorted values,
the index is ceil(p/100 * N) - 1, clamped to valid range.

Do NOT use numpy or any external library.

Requirements:
  - Handle edge cases: empty list, single element
  - Return results as a dict: {"p50": val, "p90": val, ...}
  - Must handle non-integer percentiles (99.9, 99.99)
"""


def exercise_1():
    # TODO: implement compute_percentiles(latencies) -> dict
    pass


# =============================================================================
# EXERCISE 2: Logarithmic Latency Histogram
# =============================================================================

"""
Exercise 2: Logarithmic Latency Histogram
-------------------------------------------
Build a LatencyHistogram class with power-of-2 buckets:
  [0-1us), [1-2us), [2-4us), [4-8us), [8-16us), ... up to [2^20, inf)

Methods:
  - add(latency_us: float) -- record a latency sample
  - print_histogram() -- print ASCII bar chart with counts and percentages
  - get_percentile(p: float) -> float -- estimate percentile from histogram

Requirements:
  - Bucket index = floor(log2(latency)) for latency >= 1, else bucket 0
  - Track total count, min, max, sum for computing mean
  - print_histogram should show bars scaled to terminal width
"""


def exercise_2():
    # TODO: implement class LatencyHistogram with add(), print_histogram(),
    #       get_percentile()
    pass


# =============================================================================
# EXERCISE 3: Outlier Detection via IQR Method
# =============================================================================

"""
Exercise 3: Latency Outlier Detection (IQR Method)
----------------------------------------------------
Implement a function that detects latency outliers using the
Interquartile Range (IQR) method:

  1. Compute Q1 (25th percentile) and Q3 (75th percentile)
  2. IQR = Q3 - Q1
  3. Lower fence = Q1 - 1.5 * IQR
  4. Upper fence = Q3 + 1.5 * IQR
  5. Any value outside [lower_fence, upper_fence] is an outlier

Requirements:
  - Return a dict with: outliers (list), count, lower_fence, upper_fence,
    Q1, Q3, IQR
  - Also classify outliers as "mild" (1.5*IQR) or "extreme" (3*IQR)
  - Handle edge cases: empty list, uniform data
"""


def exercise_3():
    # TODO: implement detect_outliers(latencies) -> dict
    pass


# =============================================================================
# EXERCISE 4: Nanosecond Timing Decorator with Stats
# =============================================================================

"""
Exercise 4: Nanosecond Timing Decorator
-----------------------------------------
Write a decorator @latency_tracker that:
  1. Measures each call's execution time using time.monotonic_ns()
  2. Accumulates stats in a thread-safe manner
  3. Provides a .stats property returning: count, mean, min, max,
     p50, p99, stdev
  4. Has a .reset() method to clear accumulated data

Requirements:
  - Thread-safe accumulation (use a lock)
  - Nanosecond precision
  - Store all samples (up to a configurable max to bound memory)
  - The decorated function should behave identically to the original
"""


def exercise_4():
    # TODO: implement @latency_tracker decorator
    pass


# =============================================================================
# EXERCISE 5: Coordinated Omission Simulation
# =============================================================================

"""
Exercise 5: Coordinated Omission Simulation
----------------------------------------------
Demonstrate how coordinated omission distorts latency measurements.

Simulate a service with:
  - Normal processing time: ~100us (0.1ms)
  - Every 100th request: a 10ms stall (simulating GC, page fault, etc.)
  - Target throughput: 10,000 requests/second (one every 100us)

Compare two measurement approaches:
  1. Closed-loop (naive): send request, wait for response, record
     response time, send next. This misses the latency impact on
     requests that WOULD have arrived during the stall.
  2. Open-loop (correct): record intended send time for each request,
     measure latency as (completion_time - intended_send_time). This
     captures the queueing delay caused by stalls.

Show the difference in reported p50, p99, p99.9 between the two.
"""


def exercise_5():
    # TODO: implement coordinated omission comparison
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Percentile Calculator (no numpy)"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Percentile Calculator")
    print("=" * 70)

    def compute_percentiles(latencies):
        """Compute p50, p90, p99, p99.9, p99.99 using nearest-rank method."""
        if not latencies:
            return {k: 0.0 for k in ("p50", "p90", "p99", "p99.9", "p99.99")}

        sorted_lat = sorted(latencies)
        n = len(sorted_lat)

        def percentile(p):
            if n == 1:
                return sorted_lat[0]
            rank = math.ceil(p / 100.0 * n) - 1
            rank = max(0, min(rank, n - 1))
            return sorted_lat[rank]

        return {
            "p50": percentile(50),
            "p90": percentile(90),
            "p99": percentile(99),
            "p99.9": percentile(99.9),
            "p99.99": percentile(99.99),
        }

    # Generate synthetic latency data: mostly fast, some slow
    random.seed(42)
    latencies = []
    for _ in range(100_000):
        base = random.gauss(50, 10)  # ~50us typical
        if random.random() < 0.01:
            base += random.expovariate(1 / 500)  # 1% chance of spike
        if random.random() < 0.001:
            base += random.uniform(1000, 5000)  # 0.1% chance of big spike
        latencies.append(max(1, base))

    result = compute_percentiles(latencies)
    print(f"\n  Sample count: {len(latencies)}")
    for k, v in result.items():
        print(f"  {k:>8}: {v:10.2f} us")

    # Edge cases
    print("\n  Edge cases:")
    print(f"    Empty list:    {compute_percentiles([])}")
    print(f"    Single value:  {compute_percentiles([42.0])}")
    print(f"    Two values:    {compute_percentiles([10.0, 100.0])}")
    print()


def solution_2():
    """Logarithmic Latency Histogram"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Logarithmic Latency Histogram")
    print("=" * 70)

    class LatencyHistogram:
        """Histogram with power-of-2 buckets for latency distribution."""

        MAX_BUCKET = 21  # 2^20 = ~1 second in microseconds

        def __init__(self):
            self.buckets = [0] * (self.MAX_BUCKET + 1)
            self.total_count = 0
            self.total_sum = 0.0
            self.min_val = float("inf")
            self.max_val = 0.0

        def _bucket_index(self, latency_us):
            if latency_us < 1.0:
                return 0
            idx = int(math.log2(latency_us))
            return min(idx, self.MAX_BUCKET)

        def add(self, latency_us):
            idx = self._bucket_index(latency_us)
            self.buckets[idx] += 1
            self.total_count += 1
            self.total_sum += latency_us
            self.min_val = min(self.min_val, latency_us)
            self.max_val = max(self.max_val, latency_us)

        def print_histogram(self, bar_width=40):
            if self.total_count == 0:
                print("  (no data)")
                return

            max_count = max(self.buckets)
            print(f"\n  Total: {self.total_count}  "
                  f"Min: {self.min_val:.1f}us  "
                  f"Max: {self.max_val:.1f}us  "
                  f"Mean: {self.total_sum / self.total_count:.1f}us\n")

            cumulative = 0
            for i, count in enumerate(self.buckets):
                if count == 0:
                    continue
                if i == 0:
                    lo, hi = 0, 1
                elif i == self.MAX_BUCKET:
                    lo, hi = 2 ** i, float("inf")
                else:
                    lo, hi = 2 ** i, 2 ** (i + 1)

                cumulative += count
                pct = 100.0 * count / self.total_count
                cum_pct = 100.0 * cumulative / self.total_count
                bar_len = int(bar_width * count / max_count) if max_count else 0
                bar = "#" * bar_len

                if hi == float("inf"):
                    label = f"[{lo:>7}us, inf   )"
                else:
                    label = f"[{lo:>7}us, {hi:>6}us)"
                print(f"  {label} {count:>7} ({pct:5.1f}%) "
                      f"cum {cum_pct:5.1f}% |{bar}")

        def get_percentile(self, p):
            """Estimate a percentile from histogram bucket boundaries."""
            if self.total_count == 0:
                return 0.0
            target = math.ceil(p / 100.0 * self.total_count)
            cumulative = 0
            for i, count in enumerate(self.buckets):
                cumulative += count
                if cumulative >= target:
                    if i == 0:
                        return 0.5
                    return float(2 ** i)
            return float(2 ** self.MAX_BUCKET)

    # Populate with synthetic data
    random.seed(42)
    hist = LatencyHistogram()
    for _ in range(200_000):
        base = random.lognormvariate(3.5, 0.8)
        if random.random() < 0.001:
            base *= 100  # rare spike
        hist.add(max(0.1, base))

    hist.print_histogram()
    print(f"\n  Estimated p50:   {hist.get_percentile(50):.0f} us")
    print(f"  Estimated p99:   {hist.get_percentile(99):.0f} us")
    print(f"  Estimated p99.9: {hist.get_percentile(99.9):.0f} us")
    print()


def solution_3():
    """Outlier Detection via IQR"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Latency Outlier Detection (IQR)")
    print("=" * 70)

    def compute_quartile(sorted_data, p):
        """Compute percentile using nearest-rank on sorted data."""
        n = len(sorted_data)
        if n == 0:
            return 0.0
        rank = math.ceil(p / 100.0 * n) - 1
        rank = max(0, min(rank, n - 1))
        return sorted_data[rank]

    def detect_outliers(latencies):
        if not latencies:
            return {
                "outliers": [], "count": 0, "mild": [], "extreme": [],
                "lower_fence": 0, "upper_fence": 0,
                "Q1": 0, "Q3": 0, "IQR": 0,
            }

        s = sorted(latencies)
        q1 = compute_quartile(s, 25)
        q3 = compute_quartile(s, 75)
        iqr = q3 - q1

        lower_fence = q1 - 1.5 * iqr
        upper_fence = q3 + 1.5 * iqr
        extreme_lower = q1 - 3.0 * iqr
        extreme_upper = q3 + 3.0 * iqr

        mild = []
        extreme = []
        for v in latencies:
            if v < extreme_lower or v > extreme_upper:
                extreme.append(v)
            elif v < lower_fence or v > upper_fence:
                mild.append(v)

        return {
            "outliers": mild + extreme,
            "count": len(mild) + len(extreme),
            "mild": mild,
            "extreme": extreme,
            "lower_fence": lower_fence,
            "upper_fence": upper_fence,
            "Q1": q1,
            "Q3": q3,
            "IQR": iqr,
        }

    # Generate latency data with injected outliers
    random.seed(42)
    latencies = [random.gauss(50, 8) for _ in range(10_000)]
    # Inject some outliers
    latencies.extend([200, 350, 500, 1500, 3000, 5000])

    result = detect_outliers(latencies)
    print(f"\n  Total samples:   {len(latencies)}")
    print(f"  Q1:              {result['Q1']:.2f} us")
    print(f"  Q3:              {result['Q3']:.2f} us")
    print(f"  IQR:             {result['IQR']:.2f} us")
    print(f"  Lower fence:     {result['lower_fence']:.2f} us")
    print(f"  Upper fence:     {result['upper_fence']:.2f} us")
    print(f"  Mild outliers:   {len(result['mild'])}")
    print(f"  Extreme outliers:{len(result['extreme'])}")
    print(f"  Total outliers:  {result['count']} "
          f"({100.0 * result['count'] / len(latencies):.2f}%)")

    if result["extreme"]:
        top5 = sorted(result["extreme"], reverse=True)[:5]
        print(f"  Top 5 extreme:   {[f'{v:.1f}us' for v in top5]}")
    print()


def solution_4():
    """Nanosecond Timing Decorator with Stats"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: Nanosecond Timing Decorator")
    print("=" * 70)

    def latency_tracker(max_samples=100_000):
        """Decorator factory that tracks call latency with ns precision."""
        def decorator(func):
            lock = threading.Lock()
            samples = []

            @functools.wraps(func)
            def wrapper(*args, **kwargs):
                start = time.monotonic_ns()
                try:
                    result = func(*args, **kwargs)
                finally:
                    elapsed_ns = time.monotonic_ns() - start
                with lock:
                    if len(samples) < max_samples:
                        samples.append(elapsed_ns)
                return result

            @property
            def stats(_self=None):
                with lock:
                    if not samples:
                        return {"count": 0}
                    s = sorted(samples)
                    n = len(s)
                    mean = sum(s) / n
                    variance = sum((x - mean) ** 2 for x in s) / n
                    stdev = math.sqrt(variance)

                    def pct(p):
                        rank = max(0, min(math.ceil(p / 100.0 * n) - 1, n - 1))
                        return s[rank]

                    return {
                        "count": n,
                        "mean_ns": mean,
                        "min_ns": s[0],
                        "max_ns": s[-1],
                        "p50_ns": pct(50),
                        "p99_ns": pct(99),
                        "stdev_ns": stdev,
                    }

            def reset():
                with lock:
                    samples.clear()

            # Attach as function attributes (not properties on the function)
            wrapper.stats = property(lambda: stats.fget())
            wrapper.get_stats = lambda: stats.fget()
            wrapper.reset = reset
            return wrapper
        return decorator

    @latency_tracker()
    def fast_operation():
        """Simulate a fast operation."""
        total = 0
        for i in range(100):
            total += i
        return total

    @latency_tracker()
    def variable_operation():
        """Simulate an operation with variable latency."""
        n = random.randint(50, 5000)
        total = 0
        for i in range(n):
            total += i * i
        return total

    # Run many iterations
    print("\n  Running fast_operation 10,000 times...")
    for _ in range(10_000):
        fast_operation()

    st = fast_operation.get_stats()
    print(f"  Count:    {st['count']}")
    print(f"  Mean:     {st['mean_ns']:.0f} ns ({st['mean_ns']/1000:.2f} us)")
    print(f"  Min:      {st['min_ns']} ns")
    print(f"  Max:      {st['max_ns']} ns")
    print(f"  p50:      {st['p50_ns']} ns")
    print(f"  p99:      {st['p99_ns']} ns")
    print(f"  Stdev:    {st['stdev_ns']:.0f} ns")

    print("\n  Running variable_operation 5,000 times...")
    for _ in range(5_000):
        variable_operation()

    st = variable_operation.get_stats()
    print(f"  Count:    {st['count']}")
    print(f"  Mean:     {st['mean_ns']/1000:.2f} us")
    print(f"  Min:      {st['min_ns']/1000:.2f} us")
    print(f"  Max:      {st['max_ns']/1000:.2f} us")
    print(f"  p50:      {st['p50_ns']/1000:.2f} us")
    print(f"  p99:      {st['p99_ns']/1000:.2f} us")
    print(f"  Stdev:    {st['stdev_ns']/1000:.2f} us")
    print()


def solution_5():
    """Coordinated Omission Simulation"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: Coordinated Omission Simulation")
    print("=" * 70)

    def compute_percentiles(latencies):
        s = sorted(latencies)
        n = len(s)
        def pct(p):
            rank = max(0, min(math.ceil(p / 100.0 * n) - 1, n - 1))
            return s[rank]
        return {"p50": pct(50), "p90": pct(90), "p99": pct(99),
                "p99.9": pct(99.9), "max": s[-1]}

    def simulate_service(request_time_us):
        """Simulate service processing. Every 100th request stalls."""
        normal_latency = 100  # 100 us
        if request_time_us % 100 == 0:
            return normal_latency + 10_000  # 10ms stall
        return normal_latency + random.gauss(0, 5)

    num_requests = 10_000
    interval_us = 100  # one request every 100us => 10k req/s

    # --- Closed-loop benchmark (suffers from coordinated omission) ---
    closed_latencies = []
    current_time = 0
    for i in range(num_requests):
        service_time = simulate_service(i)
        service_time = max(1, service_time)
        closed_latencies.append(service_time)
        # In closed-loop, next request starts AFTER response
        current_time += service_time

    # --- Open-loop benchmark (correct measurement) ---
    open_latencies = []
    backlog_end = 0  # tracks when the server becomes free
    for i in range(num_requests):
        intended_start = i * interval_us
        # Request cannot start processing until server is free
        actual_start = max(intended_start, backlog_end)
        service_time = simulate_service(i)
        service_time = max(1, service_time)
        completion_time = actual_start + service_time
        backlog_end = completion_time
        # True user-experienced latency: from intended send to completion
        experienced_latency = completion_time - intended_start
        open_latencies.append(experienced_latency)

    closed_stats = compute_percentiles(closed_latencies)
    open_stats = compute_percentiles(open_latencies)

    print(f"\n  Simulated {num_requests} requests at {interval_us}us intervals")
    print(f"  Normal latency: ~100us, stall every 100th request: +10ms")
    print()
    print(f"  {'Metric':<10} {'Closed-loop':>14} {'Open-loop':>14} {'Ratio':>10}")
    print(f"  {'-'*10} {'-'*14} {'-'*14} {'-'*10}")
    for key in ("p50", "p90", "p99", "p99.9", "max"):
        c = closed_stats[key]
        o = open_stats[key]
        ratio = o / c if c > 0 else 0
        print(f"  {key:<10} {c:>12.1f}us {o:>12.1f}us {ratio:>9.1f}x")

    print()
    print("  Insight: Closed-loop reports p99 ~ 100us (only measures the")
    print("  stall on the request that triggered it). Open-loop correctly")
    print("  shows that requests arriving DURING the stall also experienced")
    print("  multi-millisecond latency due to queueing behind it.")

    # Show how many requests were affected by stalls in open-loop
    affected = sum(1 for lat in open_latencies if lat > 200)
    print(f"\n  Requests with >200us latency:")
    print(f"    Closed-loop: {sum(1 for l in closed_latencies if l > 200)}")
    print(f"    Open-loop:   {affected}")
    print(f"    (Open-loop captures {affected - sum(1 for l in closed_latencies if l > 200)}"
          f" additional queued requests)")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print(QUIZ)
    print(QUIZ_ANSWERS)

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("=" * 70)
    print("All Day 61 exercises completed.")
    print("=" * 70)
