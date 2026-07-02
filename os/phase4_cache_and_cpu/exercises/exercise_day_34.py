"""
Exercise -- Day 34: Profiling with perf
==========================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_34.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When running `perf stat` on a workload, which counter directly tells you
    how many clock cycles the CPU spent executing (not stalled)?
    A) task-clock
    B) cycles
    C) cpu-clock
    D) context-switches

Q2: A process reports 0.35 IPC (Instructions Per Cycle) via perf stat.
    What does this most likely indicate?
    A) The workload is compute-bound and saturating the ALU pipeline
    B) The workload is memory-bound, stalling on cache misses or memory loads
    C) The profiler is miscounting due to hyperthreading interference
    D) The binary was compiled without optimization flags

Q3: Which perf stat output pattern most clearly identifies an L3 (LLC)
    cache miss problem?
    A) High branch-misses with low cache-references
    B) High LLC-load-misses relative to LLC-loads (miss ratio > 10%)
    C) High context-switches with low page-faults
    D) High task-clock with low cycles

Q4: In sampling-based profiling (perf record / perf report), the profiler
    periodically interrupts execution. What is the primary source of
    inaccuracy this introduces?
    A) It misses functions that run between samples (sampling bias / skid),
       and interrupt handling shifts the recorded IP from the true hotspot
    B) It counts every instruction so it slows the workload by 100x
    C) It only works on statically-linked binaries
    D) It cannot attribute samples to specific functions

Q5: For an HFT trading system, which set of hardware performance counters
    is MOST relevant to monitor for latency-sensitive order-entry paths?
    A) page-faults, context-switches, cpu-migrations
    B) L1-dcache-load-misses, branch-misses, iTLB-load-misses
    C) alignment-faults, emulation-faults, dummy
    D) task-clock, cpu-clock, duration_time

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  `cycles` counts the CPU clock cycles consumed by the process.
        `task-clock` and `cpu-clock` measure wall/CPU time in milliseconds,
        not cycle counts. `context-switches` counts scheduler interventions.
Q2 = B  Modern superscalar CPUs can retire 2-4+ IPC when compute-bound.
        An IPC of 0.35 means the pipeline is mostly stalled, which is the
        hallmark of a memory-bound workload waiting on cache/DRAM.
Q3 = B  LLC-load-misses / LLC-loads gives the last-level cache miss ratio.
        A ratio above ~10% means many loads go all the way to DRAM, which
        is the definitive sign of an LLC cache miss problem.
Q4 = A  Sampling-based profilers interrupt at intervals and record the
        instruction pointer. Functions executing between samples are missed,
        and the recorded IP may be skidded past the actual stalling
        instruction due to out-of-order execution and interrupt latency.
Q5 = B  L1-dcache-load-misses catches data cache pressure, branch-misses
        catches misprediction stalls, iTLB-load-misses catches instruction
        fetch overhead. These directly impact per-message latency. Option A
        covers OS-level events (important but coarser). Option D is timing,
        not root-cause counters.
"""

import cProfile
import io
import math
import pstats
import platform
import random
import signal
import statistics
import sys
import time
import timeit
import traceback
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Function Profiler with cProfile
# =============================================================================
def exercise_1(func, *args, **kwargs) -> dict:
    """Profile a function using cProfile and return a structured report.

    Run the given function with the provided arguments under cProfile.
    Parse the profiling output and return a dict with:
        "total_calls": int         -- total number of function calls
        "total_time": float        -- cumulative time in seconds
        "top_functions": list      -- top 5 functions by cumulative time,
                                      each a dict with keys:
                                      "name", "ncalls", "tottime", "cumtime"

    Hint: use cProfile.Profile(), enable/disable around the call,
    then use pstats.Stats to extract data.

    TODO: Implement the profiler.
    """
    pass


def sample_workload_for_ex1():
    """A sample workload to profile: nested math operations."""
    total = 0.0
    for i in range(1, 5001):
        total += math.sqrt(i) * math.log(i + 1)
        if i % 100 == 0:
            total = math.sin(total)
    return total


# =============================================================================
# EXERCISE 2: Bottleneck Signature Comparison
# =============================================================================
def exercise_2() -> dict:
    """Create three workloads and profile each with timeit, showing different
    bottleneck signatures.

    Implement three functions:
      cpu_bound()     -- pure arithmetic (e.g., sum of squares to 500_000)
      memory_bound()  -- random access into a large list (simulates cache misses)
      branch_heavy()  -- unpredictable branching on random data

    Time each workload with timeit (number=5) and compute:
      - ops_per_second: estimated operations / elapsed time
      - a short "signature" string: "cpu", "memory", or "branch"

    Return a dict mapping name -> {"elapsed": float, "ops_per_sec": float,
                                    "signature": str}

    TODO: Implement the three workloads and the timing harness.
    """
    pass


# =============================================================================
# EXERCISE 3: Sampling Profiler Using SIGALRM
# =============================================================================
def exercise_3(func, interval_ms=10, *args, **kwargs) -> list:
    """Build a simple sampling profiler using signal.SIGALRM.

    Set up a SIGALRM handler that captures the current call stack each time
    it fires. Schedule the alarm to fire every `interval_ms` milliseconds
    using signal.setitimer(signal.ITIMER_REAL, ...).

    Run `func(*args, **kwargs)`, then restore the previous signal handler
    and timer.

    Return a list of samples, where each sample is a list of strings
    representing the call stack frames (function names from outermost to
    innermost). Example:
        [["<module>", "exercise_3", "my_func", "inner"], ...]

    NOTE: SIGALRM is only available on Unix (macOS/Linux). If unavailable,
    return [["SIGALRM not available on this platform"]].

    TODO: Implement the sampling profiler.
    """
    pass


def sample_workload_for_ex3():
    """Workload that calls sub-functions to produce interesting stack traces."""
    def compute_primes(n):
        sieve = [True] * (n + 1)
        for i in range(2, int(n**0.5) + 1):
            if sieve[i]:
                for j in range(i * i, n + 1, i):
                    sieve[j] = False
        return [i for i in range(2, n + 1) if sieve[i]]

    def sum_primes(primes):
        total = 0
        for p in primes:
            total += p
        return total

    # Run multiple iterations to give the sampling profiler time to fire
    result = 0
    for _ in range(5):
        primes = compute_primes(500_000)
        result = sum_primes(primes)
    return result


# =============================================================================
# EXERCISE 4: Simulated perf stat Output Parser
# =============================================================================
def exercise_4(perf_output: str) -> dict:
    """Parse simulated `perf stat` output and identify the primary bottleneck.

    The input is a multi-line string resembling `perf stat` output with
    counters like:
        instructions, cycles, cache-references, cache-misses,
        branch-instructions, branch-misses, LLC-loads, LLC-load-misses, etc.

    Parse each counter line to extract (value, counter_name).
    Compute the following derived metrics:
        "ipc":              instructions / cycles
        "cache_miss_rate":  cache-misses / cache-references (as percentage)
        "branch_miss_rate": branch-misses / branch-instructions (as percentage)
        "llc_miss_rate":    LLC-load-misses / LLC-loads (as percentage)

    Classify the bottleneck:
        - "memory"  if llc_miss_rate > 10% OR cache_miss_rate > 15%
        - "branch"  if branch_miss_rate > 10%
        - "compute" if ipc > 2.0
        - "stalled" if ipc < 0.5 and no memory/branch issue detected
        - "balanced" otherwise

    Return a dict with keys:
        "counters": dict of counter_name -> int value
        "ipc", "cache_miss_rate", "branch_miss_rate", "llc_miss_rate": floats
        "bottleneck": str

    TODO: Implement the parser and classifier.
    """
    pass


SAMPLE_PERF_OUTPUT_MEMORY = """\
 Performance counter stats for './trading_engine':

     2,500,000,000      instructions
     7,100,000,000      cycles
       800,000,000      cache-references
       180,000,000      cache-misses
     1,200,000,000      branch-instructions
        24,000,000      branch-misses
       500,000,000      LLC-loads
       120,000,000      LLC-load-misses

       3.542891200 seconds time elapsed
"""

SAMPLE_PERF_OUTPUT_COMPUTE = """\
 Performance counter stats for './matrix_multiply':

    12,000,000,000      instructions
     4,800,000,000      cycles
        50,000,000      cache-references
         1,500,000      cache-misses
     3,000,000,000      branch-instructions
        30,000,000      branch-misses
        20,000,000      LLC-loads
           400,000      LLC-load-misses

       2.100000000 seconds time elapsed
"""

SAMPLE_PERF_OUTPUT_BRANCH = """\
 Performance counter stats for './packet_classifier':

     5,000,000,000      instructions
     4,200,000,000      cycles
       200,000,000      cache-references
        10,000,000      cache-misses
     2,000,000,000      branch-instructions
       350,000,000      branch-misses
        80,000,000      LLC-loads
         2,000,000      LLC-load-misses

       1.850000000 seconds time elapsed
"""


# =============================================================================
# EXERCISE 5: Performance Regression Detector
# =============================================================================
def exercise_5(benchmark_func, n_runs=10, n_warmup=3, threshold_pct=15.0) -> dict:
    """Run a benchmark multiple times, compute statistics, and flag regressions.

    1. Run benchmark_func() for n_warmup iterations (discard results).
    2. Run benchmark_func() for n_runs iterations, collecting elapsed time
       for each run.
    3. Compute:
       - mean, median, stdev, min, max of the collected times
       - coefficient of variation (CV = stdev / mean * 100)
       - p95 (95th percentile)
    4. Simulate a "baseline" by using the median of the first half of runs.
       Compare the median of the second half against this baseline.
       If the second half median exceeds baseline by more than threshold_pct,
       flag it as a regression.

    Return a dict with:
        "times":      list of floats (the n_runs measurements)
        "mean":       float
        "median":     float
        "stdev":      float
        "min":        float
        "max":        float
        "cv_pct":     float (coefficient of variation as percentage)
        "p95":        float (95th percentile)
        "baseline":   float (median of first half)
        "current":    float (median of second half)
        "regression": bool
        "delta_pct":  float (percentage change from baseline)

    TODO: Implement the benchmark runner and regression detector.
    """
    pass


def sample_benchmark():
    """A benchmark function: sort a random list."""
    data = [random.random() for _ in range(50_000)]
    data.sort()
    return data


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(func, *args, **kwargs) -> dict:
    """Profile a function using cProfile and return structured results."""
    profiler = cProfile.Profile()
    profiler.enable()
    func(*args, **kwargs)
    profiler.disable()

    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.sort_stats("cumulative")

    # Extract raw stats: (filename, line, name) -> (ncalls, tottime, ...)
    raw = stats.stats
    total_calls = sum(v[0] for v in raw.values())
    total_time = stats.total_tt

    top_items = sorted(raw.items(), key=lambda x: x[1][3], reverse=True)[:5]
    top_functions = []
    for (filename, line, name), (ncalls, _totcalls, tottime, cumtime, _callers) in top_items:
        top_functions.append({
            "name": name,
            "ncalls": ncalls,
            "tottime": round(tottime, 6),
            "cumtime": round(cumtime, 6),
        })

    return {
        "total_calls": total_calls,
        "total_time": round(total_time, 6),
        "top_functions": top_functions,
    }


def solution_2() -> dict:
    """Three workloads with different bottleneck signatures."""

    def cpu_bound():
        total = 0
        for i in range(500_000):
            total += i * i
        return total

    def memory_bound():
        size = 2_000_000
        data = list(range(size))
        total = 0
        indices = [random.randint(0, size - 1) for _ in range(200_000)]
        for idx in indices:
            total += data[idx]
        return total

    def branch_heavy():
        random.seed(42)
        data = [random.randint(0, 255) for _ in range(500_000)]
        total = 0
        for val in data:
            if val < 64:
                total += val
            elif val < 128:
                total -= val
            elif val < 192:
                total += val * 2
            else:
                total -= val * 3
        return total

    results = {}
    workloads = [
        ("cpu_bound", cpu_bound, 500_000, "cpu"),
        ("memory_bound", memory_bound, 200_000, "memory"),
        ("branch_heavy", branch_heavy, 500_000, "branch"),
    ]

    for name, func, ops, signature in workloads:
        elapsed = timeit.timeit(func, number=5)
        per_run = elapsed / 5.0
        ops_per_sec = ops / per_run if per_run > 0 else 0
        results[name] = {
            "elapsed": round(elapsed, 6),
            "ops_per_sec": round(ops_per_sec, 2),
            "signature": signature,
        }

    return results


def solution_3(func, interval_ms=10, *args, **kwargs) -> list:
    """Sampling profiler using SIGALRM to capture call stacks."""
    if not hasattr(signal, "SIGALRM") or not hasattr(signal, "setitimer"):
        return [["SIGALRM not available on this platform"]]

    samples = []

    def sample_handler(signum, frame):
        stack = []
        f = frame
        while f is not None:
            stack.append(f.f_code.co_name)
            f = f.f_back
        stack.reverse()
        samples.append(stack)

    old_handler = signal.signal(signal.SIGALRM, sample_handler)
    interval_sec = interval_ms / 1000.0
    signal.setitimer(signal.ITIMER_REAL, interval_sec, interval_sec)

    try:
        func(*args, **kwargs)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)

    return samples


def solution_4(perf_output: str) -> dict:
    """Parse simulated perf stat output and classify bottleneck."""
    import re

    counters = {}
    for line in perf_output.strip().splitlines():
        line = line.strip()
        match = re.match(r"([\d,]+)\s+(.+)", line)
        if match:
            value_str = match.group(1).replace(",", "")
            name = match.group(2).strip()
            counters[name] = int(value_str)

    instructions = counters.get("instructions", 0)
    cycles = counters.get("cycles", 1)
    cache_refs = counters.get("cache-references", 1)
    cache_misses = counters.get("cache-misses", 0)
    branch_instr = counters.get("branch-instructions", 1)
    branch_misses = counters.get("branch-misses", 0)
    llc_loads = counters.get("LLC-loads", 1)
    llc_load_misses = counters.get("LLC-load-misses", 0)

    ipc = instructions / cycles if cycles else 0
    cache_miss_rate = (cache_misses / cache_refs * 100) if cache_refs else 0
    branch_miss_rate = (branch_misses / branch_instr * 100) if branch_instr else 0
    llc_miss_rate = (llc_load_misses / llc_loads * 100) if llc_loads else 0

    # Classification logic
    if llc_miss_rate > 10 or cache_miss_rate > 15:
        bottleneck = "memory"
    elif branch_miss_rate > 10:
        bottleneck = "branch"
    elif ipc > 2.0:
        bottleneck = "compute"
    elif ipc < 0.5:
        bottleneck = "stalled"
    else:
        bottleneck = "balanced"

    return {
        "counters": counters,
        "ipc": round(ipc, 4),
        "cache_miss_rate": round(cache_miss_rate, 2),
        "branch_miss_rate": round(branch_miss_rate, 2),
        "llc_miss_rate": round(llc_miss_rate, 2),
        "bottleneck": bottleneck,
    }


def solution_5(benchmark_func, n_runs=10, n_warmup=3, threshold_pct=15.0) -> dict:
    """Run benchmark, compute statistics, detect regression."""
    # Warmup
    for _ in range(n_warmup):
        benchmark_func()

    # Collect timings
    times = []
    for _ in range(n_runs):
        start = time.perf_counter()
        benchmark_func()
        elapsed = time.perf_counter() - start
        times.append(elapsed)

    mean_t = statistics.mean(times)
    median_t = statistics.median(times)
    stdev_t = statistics.stdev(times) if len(times) > 1 else 0.0
    min_t = min(times)
    max_t = max(times)
    cv_pct = (stdev_t / mean_t * 100) if mean_t > 0 else 0.0

    # 95th percentile
    sorted_times = sorted(times)
    p95_idx = int(math.ceil(0.95 * len(sorted_times))) - 1
    p95_idx = max(0, min(p95_idx, len(sorted_times) - 1))
    p95 = sorted_times[p95_idx]

    # Regression detection: compare first half vs second half
    half = len(times) // 2
    baseline = statistics.median(times[:half])
    current = statistics.median(times[half:])
    delta_pct = ((current - baseline) / baseline * 100) if baseline > 0 else 0.0
    regression = delta_pct > threshold_pct

    return {
        "times": [round(t, 6) for t in times],
        "mean": round(mean_t, 6),
        "median": round(median_t, 6),
        "stdev": round(stdev_t, 6),
        "min": round(min_t, 6),
        "max": round(max_t, 6),
        "cv_pct": round(cv_pct, 2),
        "p95": round(p95, 6),
        "baseline": round(baseline, 6),
        "current": round(current, 6),
        "regression": regression,
        "delta_pct": round(delta_pct, 2),
    }


# =====================================================================
# MAIN -- run solutions as demos
# =====================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 34: PROFILING WITH PERF")
    print("=" * 60)

    # -- Exercise 1 demo --
    print("\n--- Exercise 1: Function Profiler (cProfile) ---")
    report = solution_1(sample_workload_for_ex1)
    print(f"  Total calls: {report['total_calls']}")
    print(f"  Total time:  {report['total_time']:.4f}s")
    print(f"  Top functions by cumulative time:")
    for fn in report["top_functions"]:
        print(f"    {fn['name']:<30} calls={fn['ncalls']:<8} "
              f"tot={fn['tottime']:.4f}s  cum={fn['cumtime']:.4f}s")

    # -- Exercise 2 demo --
    print("\n--- Exercise 2: Bottleneck Signature Comparison ---")
    signatures = solution_2()
    print(f"  {'Workload':<16} {'Time (5 runs)':>14} {'Ops/sec':>14} {'Type':<8}")
    print(f"  {'-'*16} {'-'*14} {'-'*14} {'-'*8}")
    for name, info in signatures.items():
        print(f"  {name:<16} {info['elapsed']:>13.4f}s {info['ops_per_sec']:>14,.0f} {info['signature']:<8}")

    # -- Exercise 3 demo --
    print("\n--- Exercise 3: Sampling Profiler (SIGALRM) ---")
    if platform.system() in ("Darwin", "Linux"):
        samples = solution_3(sample_workload_for_ex3, interval_ms=5)
        print(f"  Captured {len(samples)} samples")
        # Show function frequency
        func_freq = {}
        for stack in samples:
            for fname in stack:
                func_freq[fname] = func_freq.get(fname, 0) + 1
        top_funcs = sorted(func_freq.items(), key=lambda x: x[1], reverse=True)[:8]
        print(f"  Top functions by sample frequency:")
        for fname, count in top_funcs:
            pct = count / len(samples) * 100 if samples else 0
            bar = "#" * int(pct / 2)
            print(f"    {fname:<30} {count:>4} ({pct:5.1f}%)  {bar}")
    else:
        print("  Skipped: SIGALRM not available on this platform")

    # -- Exercise 4 demo --
    print("\n--- Exercise 4: perf stat Output Parser ---")
    for label, output in [("Memory-bound", SAMPLE_PERF_OUTPUT_MEMORY),
                          ("Compute-bound", SAMPLE_PERF_OUTPUT_COMPUTE),
                          ("Branch-heavy", SAMPLE_PERF_OUTPUT_BRANCH)]:
        result = solution_4(output)
        print(f"  [{label}]")
        print(f"    IPC: {result['ipc']:.2f}  |  Cache miss: {result['cache_miss_rate']:.1f}%  |  "
              f"Branch miss: {result['branch_miss_rate']:.1f}%  |  LLC miss: {result['llc_miss_rate']:.1f}%")
        print(f"    --> Bottleneck: {result['bottleneck'].upper()}")

    # -- Exercise 5 demo --
    print("\n--- Exercise 5: Performance Regression Detector ---")
    stats = solution_5(sample_benchmark, n_runs=10, n_warmup=3)
    print(f"  Runs:     {len(stats['times'])}")
    print(f"  Mean:     {stats['mean']*1000:.2f} ms")
    print(f"  Median:   {stats['median']*1000:.2f} ms")
    print(f"  Stdev:    {stats['stdev']*1000:.2f} ms")
    print(f"  Min/Max:  {stats['min']*1000:.2f} / {stats['max']*1000:.2f} ms")
    print(f"  CV:       {stats['cv_pct']:.1f}%")
    print(f"  P95:      {stats['p95']*1000:.2f} ms")
    print(f"  Baseline: {stats['baseline']*1000:.2f} ms")
    print(f"  Current:  {stats['current']*1000:.2f} ms")
    print(f"  Delta:    {stats['delta_pct']:+.1f}%")
    print(f"  Regression detected: {'YES' if stats['regression'] else 'NO'}")

    print("\n" + "=" * 60)
    print("  ALL DEMOS COMPLETE")
    print("=" * 60 + "\n")
