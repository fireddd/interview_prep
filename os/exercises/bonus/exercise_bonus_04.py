"""
Exercise -- Bonus 04: Hardware Performance Counters (perf_event_open)
=====================================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_04.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When using perf_event_open to measure IPC (Instructions Per Cycle),
    why must the instructions counter and the cycles counter be in the
    same counter group (same group_fd)?
    A) Because the kernel will reject the syscall if they are separate
    B) Because grouping ensures both counters are scheduled on the PMU
       simultaneously, so the ratio is measured over the exact same time
       window -- without grouping, multiplexing may count them during
       different intervals, making the ratio meaningless
    C) Because counter groups share the same file descriptor, reducing
       the number of open fds
    D) Because the CPU physically cannot count cycles and instructions on
       separate PMU counters

Q2: A perf_event_attr is configured with type=PERF_TYPE_HW_CACHE and
    config=0x10002. What event does this measure?
    A) L1-dcache read accesses
    B) L1-dcache read misses
    C) LLC (last-level cache) read misses
    D) LLC (last-level cache) read accesses

Q3: An HFT system uses 12 perf_event_open counters on a CPU with 8
    programmable PMU registers. What happens?
    A) The syscall fails for counters 9-12 with ENOSPC
    B) The kernel multiplexes: time-shares the 8 registers among 12
       events, tracking time_enabled and time_running for scaling
    C) The extra counters fall back to software emulation at 100x overhead
    D) The kernel silently drops the extra counters and returns zero

Q4: For an HFT order processing loop, which approach gives the lowest
    overhead for reading a performance counter value per order?
    A) Call perf stat as a subprocess for each order and parse stdout
    B) Use read() on the perf_event_open file descriptor (~200 cycles)
    C) Use the RDPMC instruction directly from user space (~20 cycles),
       with the counter pinned and exclude_kernel=1
    D) Parse /proc/perf_events after each order

Q5: In an HFT system, perf counters show IPC=0.4, LLC-load-miss-rate=35%,
    branch-miss-rate=0.5%, and zero context switches. What is the primary
    bottleneck and the most likely fix?
    A) Branch misprediction -- rewrite with branchless code
    B) OS scheduling -- enable isolcpus and SCHED_FIFO
    C) Memory/cache -- restructure data layout (SOA, prefetching, smaller
       working set, huge pages for TLB)
    D) Compute-bound -- the CPU pipeline is fully utilized

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Counter groups guarantee co-scheduling on the PMU. Without grouping,
        the kernel may multiplex events independently, counting instructions
        during time window 1 and cycles during time window 2. The resulting
        ratio would not reflect simultaneous measurement and is unreliable.
        The syscall does not reject ungrouped counters (A is wrong), they
        do not share fds (C is wrong), and the PMU can physically count both
        on separate registers (D is wrong).
Q2 = C  The config encoding is: cache_id | (op << 8) | (result << 16).
        0x10002 = 2 | (0 << 8) | (1 << 16) = cache_id=2 (LLC), op=0 (READ),
        result=1 (MISS). So this counts LLC read misses, which go to DRAM.
Q3 = B  The kernel multiplexes by time-sharing the physical counters among
        all requested events. Each event's read_format includes time_enabled
        and time_running so the user can compute:
        scaled = raw_count * (time_enabled / time_running).
        The syscall succeeds (A is wrong), there is no software emulation
        fallback for hardware events (C is wrong), and counters are not
        silently dropped (D is wrong).
Q4 = C  RDPMC reads a PMU counter register directly from user space in ~20
        cycles, with no syscall overhead. This requires the counter to be
        pinned (pe.pinned=1 so it does not get multiplexed off) and
        exclude_kernel=1 so user-space RDPMC access is granted. read() on
        the fd (B) works but costs ~200 cycles due to the syscall. Options
        A and D are absurdly expensive.
Q5 = C  IPC=0.4 means the CPU is stalled ~80% of the time. LLC miss rate
        of 35% confirms many loads go all the way to DRAM (~200 cycles each).
        Branch misses are negligible (0.5%). The fix is data layout
        optimization: convert AOS to SOA, add prefetching, reduce working
        set to fit in cache, and use huge pages to eliminate TLB misses.
"""

import collections
import math
import random
import statistics
import time
from typing import Dict, List, Tuple, Optional


# perf_event_open constants (for reference in exercises)

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

PERF_TYPE_HARDWARE = 0
PERF_TYPE_HW_CACHE = 3

PERF_COUNT_HW_CPU_CYCLES = 0
PERF_COUNT_HW_INSTRUCTIONS = 1
PERF_COUNT_HW_CACHE_REFERENCES = 2
PERF_COUNT_HW_CACHE_MISSES = 3
PERF_COUNT_HW_BRANCH_INSTRUCTIONS = 4
PERF_COUNT_HW_BRANCH_MISSES = 5

PERF_COUNT_HW_CACHE_L1D = 0
PERF_COUNT_HW_CACHE_L1I = 1
PERF_COUNT_HW_CACHE_LL = 2
PERF_COUNT_HW_CACHE_DTLB = 3
PERF_COUNT_HW_CACHE_ITLB = 4
PERF_COUNT_HW_CACHE_BPU = 5

PERF_COUNT_HW_CACHE_OP_READ = 0
PERF_COUNT_HW_CACHE_OP_WRITE = 1
PERF_COUNT_HW_CACHE_OP_PREFETCH = 2

PERF_COUNT_HW_CACHE_RESULT_ACCESS = 0
PERF_COUNT_HW_CACHE_RESULT_MISS = 1


# =============================================================================
# EXERCISE 1: Identify the Correct perf Counter Type
# =============================================================================
def exercise_1() -> dict:
    """Given a set of scenarios, return the correct perf_event_attr configuration.

    For each scenario, determine:
      - type: PERF_TYPE_HARDWARE (0) or PERF_TYPE_HW_CACHE (3)
      - config: the correct config value (integer)

    Scenarios:
      "cpu_cycles":     Count total CPU clock cycles
      "llc_read_miss":  Count last-level cache read misses
      "branch_misses":  Count branch mispredictions
      "l1d_read_miss":  Count L1 data cache read misses
      "dtlb_read_miss": Count data TLB read misses

    Return a dict mapping scenario name -> {"type": int, "config": int}

    Hint for HW_CACHE: config = cache_id | (op << 8) | (result << 16)

    TODO: Implement the counter type identification.
    """
    pass


# =============================================================================
# EXERCISE 2: Calculate IPC and Classify Workload
# =============================================================================
def exercise_2(cycles: int, instructions: int,
               cache_refs: int, cache_misses: int,
               llc_loads: int, llc_misses: int,
               branch_instr: int, branch_misses: int) -> dict:
    """Calculate derived metrics from raw hardware counter values and classify.

    Compute:
      - ipc: instructions / cycles
      - cache_miss_pct: (cache_misses / cache_refs) * 100
      - llc_miss_pct: (llc_misses / llc_loads) * 100
      - branch_miss_pct: (branch_misses / branch_instr) * 100
      - estimated_stall_cycles: llc_misses * 200 (each LLC miss ~ 200 cycles)
      - stall_pct: (estimated_stall_cycles / cycles) * 100

    Classify the workload:
      - "memory_bound" if ipc < 1.0 AND llc_miss_pct > 5%
      - "branch_bound" if branch_miss_pct > 10%
      - "compute_bound" if ipc > 2.0 AND llc_miss_pct < 2%
      - "balanced" otherwise

    Return a dict with all computed values plus "classification" (str).

    TODO: Implement the calculation and classification.
    """
    pass


# =============================================================================
# EXERCISE 3: Predict Cache Miss Patterns
# =============================================================================
def exercise_3() -> dict:
    """Predict and measure cache behavior for different access patterns.

    Create an array of 1,000,000 integers (list(range(1_000_000))).
    Perform 200,000 accesses using each pattern:

    1. "sequential":  indices 0, 1, 2, ..., 199999
    2. "stride_16":   indices 0, 16, 32, ..., (i*16 % 1_000_000)
    3. "stride_256":  indices 0, 256, 512, ..., (i*256 % 1_000_000)
    4. "random":      random indices (use seed=42 for reproducibility)

    For each pattern:
      - Time the access loop (sum all accessed elements)
      - Record elapsed_ns and ns_per_access
      - Predict the cache behavior: "cache_friendly", "moderate", or
        "cache_hostile"

    Prediction rules (based on stride vs cache line size of 64 bytes):
      - stride <= 1 element: "cache_friendly" (spatial locality)
      - stride <= 64 elements: "moderate" (some spatial locality)
      - stride > 64 or random: "cache_hostile" (no locality)

    Return a dict mapping pattern name -> {"elapsed_ns": int,
        "ns_per_access": float, "prediction": str}

    TODO: Implement the access pattern measurement and prediction.
    """
    pass


# =============================================================================
# EXERCISE 4: Design a Performance Monitoring Struct for HFT
# =============================================================================
def exercise_4() -> dict:
    """Design and simulate a per-order performance monitoring system.

    Create a class or data structure that tracks per-order metrics for an
    HFT system. Process 100 simulated orders and collect stats.

    For each order, simulate counter reads (use random with seed=123):
      - cycles: random.randint(500, 5000)
      - instructions: random.randint(1000, 3000)
      - l1_misses: random.randint(0, 50)
      - llc_misses: random.randint(0, 20)
      - branch_misses: random.randint(0, 10)

    Compute per-order: ipc = instructions / cycles

    After processing all orders, compute aggregate statistics:
      - mean, median, p99 for cycles, ipc, and llc_misses
      - count of "anomalous" orders where cycles > mean + 2*stdev
      - the order_id(s) with the highest LLC misses

    Return a dict with:
      "total_orders": int
      "cycles_mean": float
      "cycles_median": float
      "cycles_p99": float
      "ipc_mean": float
      "ipc_median": float
      "llc_misses_mean": float
      "llc_misses_p99": float
      "anomaly_count": int
      "worst_llc_order_id": int (order with highest LLC misses)

    TODO: Implement the monitoring system.
    """
    pass


# =============================================================================
# EXERCISE 5: Analyze perf Output and Identify the Bottleneck
# =============================================================================
def exercise_5(perf_outputs: List[str]) -> List[dict]:
    """Parse multiple perf stat outputs and rank them by severity.

    Each string in perf_outputs is a simulated perf stat output with lines
    like:
        "    1,234,567      instructions"
        "    2,345,678      cycles"
        etc.

    For each output:
    1. Parse all counter lines (format: optional whitespace, comma-separated
       number, whitespace, counter name).
    2. Compute IPC, LLC miss rate (%), branch miss rate (%).
    3. Identify the primary bottleneck:
       - "memory" if LLC miss rate > 10%
       - "branch" if branch miss rate > 10%
       - "compute" if IPC > 2.5 (CPU-bound, not a problem per se)
       - "stalled" if IPC < 0.5 and no other issue
       - "healthy" otherwise
    4. Compute a "severity_score" (0-100):
       - Start at 0
       - Add 30 * (LLC miss rate / 100) capped at 40
       - Add 20 * (branch miss rate / 100) capped at 30
       - Add 20 if IPC < 0.5
       - Add 10 if IPC < 1.0 (but >= 0.5)

    Return a list of dicts (one per output), each containing:
      "ipc", "llc_miss_pct", "branch_miss_pct", "bottleneck",
      "severity_score"
    Sorted by severity_score descending (worst first).

    TODO: Implement the parser and analyzer.
    """
    pass


PERF_OUTPUTS_FOR_EX5 = [
    # Output A: healthy system
    """\
 Performance counter stats for './fast_path':

     8,000,000,000      instructions
     4,500,000,000      cycles
       200,000,000      cache-references
         6,000,000      cache-misses
     2,000,000,000      branch-instructions
        20,000,000      branch-misses
       100,000,000      LLC-loads
         2,000,000      LLC-load-misses

       1.500000000 seconds time elapsed
""",
    # Output B: memory-bound disaster
    """\
 Performance counter stats for './order_book_rebuild':

     3,000,000,000      instructions
     9,500,000,000      cycles
     1,500,000,000      cache-references
       450,000,000      cache-misses
     1,000,000,000      branch-instructions
        15,000,000      branch-misses
       800,000,000      LLC-loads
       280,000,000      LLC-load-misses

       4.200000000 seconds time elapsed
""",
    # Output C: branch misprediction problem
    """\
 Performance counter stats for './packet_classifier':

     6,000,000,000      instructions
     5,000,000,000      cycles
       300,000,000      cache-references
        12,000,000      cache-misses
     2,500,000,000      branch-instructions
       400,000,000      branch-misses
       150,000,000      LLC-loads
         5,000,000      LLC-load-misses

       2.000000000 seconds time elapsed
""",
    # Output D: stalled, unclear cause
    """\
 Performance counter stats for './legacy_engine':

     1,500,000,000      instructions
     4,000,000,000      cycles
       400,000,000      cache-references
        30,000,000      cache-misses
       800,000,000      branch-instructions
        20,000,000      branch-misses
       200,000,000      LLC-loads
        12,000,000      LLC-load-misses

       1.800000000 seconds time elapsed
""",
]


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1() -> dict:
    """Identify the correct perf counter type for each scenario."""
    return {
        "cpu_cycles": {
            "type": PERF_TYPE_HARDWARE,
            "config": PERF_COUNT_HW_CPU_CYCLES,  # 0
        },
        "llc_read_miss": {
            "type": PERF_TYPE_HW_CACHE,
            # LLC=2 | (READ=0 << 8) | (MISS=1 << 16)
            "config": PERF_COUNT_HW_CACHE_LL
                      | (PERF_COUNT_HW_CACHE_OP_READ << 8)
                      | (PERF_COUNT_HW_CACHE_RESULT_MISS << 16),  # 0x10002
        },
        "branch_misses": {
            "type": PERF_TYPE_HARDWARE,
            "config": PERF_COUNT_HW_BRANCH_MISSES,  # 5
        },
        "l1d_read_miss": {
            "type": PERF_TYPE_HW_CACHE,
            # L1D=0 | (READ=0 << 8) | (MISS=1 << 16)
            "config": PERF_COUNT_HW_CACHE_L1D
                      | (PERF_COUNT_HW_CACHE_OP_READ << 8)
                      | (PERF_COUNT_HW_CACHE_RESULT_MISS << 16),  # 0x10000
        },
        "dtlb_read_miss": {
            "type": PERF_TYPE_HW_CACHE,
            # DTLB=3 | (READ=0 << 8) | (MISS=1 << 16)
            "config": PERF_COUNT_HW_CACHE_DTLB
                      | (PERF_COUNT_HW_CACHE_OP_READ << 8)
                      | (PERF_COUNT_HW_CACHE_RESULT_MISS << 16),  # 0x10003
        },
    }


def solution_2(cycles: int, instructions: int,
               cache_refs: int, cache_misses: int,
               llc_loads: int, llc_misses: int,
               branch_instr: int, branch_misses: int) -> dict:
    """Calculate IPC and classify the workload."""
    ipc = instructions / cycles if cycles > 0 else 0
    cache_miss_pct = (cache_misses / cache_refs * 100) if cache_refs > 0 else 0
    llc_miss_pct = (llc_misses / llc_loads * 100) if llc_loads > 0 else 0
    branch_miss_pct = (branch_misses / branch_instr * 100) if branch_instr > 0 else 0
    estimated_stall_cycles = llc_misses * 200
    stall_pct = (estimated_stall_cycles / cycles * 100) if cycles > 0 else 0

    if ipc < 1.0 and llc_miss_pct > 5:
        classification = "memory_bound"
    elif branch_miss_pct > 10:
        classification = "branch_bound"
    elif ipc > 2.0 and llc_miss_pct < 2:
        classification = "compute_bound"
    else:
        classification = "balanced"

    return {
        "ipc": round(ipc, 4),
        "cache_miss_pct": round(cache_miss_pct, 2),
        "llc_miss_pct": round(llc_miss_pct, 2),
        "branch_miss_pct": round(branch_miss_pct, 2),
        "estimated_stall_cycles": estimated_stall_cycles,
        "stall_pct": round(stall_pct, 2),
        "classification": classification,
    }


def solution_3() -> dict:
    """Predict and measure cache behavior for different access patterns."""
    ARRAY_SIZE = 1_000_000
    ACCESS_COUNT = 200_000

    data = list(range(ARRAY_SIZE))

    patterns = {
        "sequential": list(range(ACCESS_COUNT)),
        "stride_16": [(i * 16) % ARRAY_SIZE for i in range(ACCESS_COUNT)],
        "stride_256": [(i * 256) % ARRAY_SIZE for i in range(ACCESS_COUNT)],
    }

    # Random indices with fixed seed
    rng = random.Random(42)
    patterns["random"] = [rng.randint(0, ARRAY_SIZE - 1) for _ in range(ACCESS_COUNT)]

    # Prediction rules based on stride vs cache line
    predictions = {
        "sequential": "cache_friendly",   # stride 1, full spatial locality
        "stride_16": "moderate",          # stride 16, some locality
        "stride_256": "cache_hostile",    # stride 256, skips many cache lines
        "random": "cache_hostile",        # no locality at all
    }

    results = {}
    for name in ["sequential", "stride_16", "stride_256", "random"]:
        indices = patterns[name]
        t0 = time.perf_counter_ns()
        total = 0
        for idx in indices:
            total += data[idx]
        elapsed_ns = time.perf_counter_ns() - t0

        results[name] = {
            "elapsed_ns": elapsed_ns,
            "ns_per_access": round(elapsed_ns / ACCESS_COUNT, 2),
            "prediction": predictions[name],
        }

    return results


def solution_4() -> dict:
    """Design and simulate per-order performance monitoring."""
    rng = random.Random(123)
    orders = []

    for i in range(100):
        cycles = rng.randint(500, 5000)
        instructions = rng.randint(1000, 3000)
        l1_misses = rng.randint(0, 50)
        llc_misses = rng.randint(0, 20)
        branch_misses = rng.randint(0, 10)
        ipc = instructions / cycles if cycles > 0 else 0

        orders.append({
            "order_id": i,
            "cycles": cycles,
            "instructions": instructions,
            "l1_misses": l1_misses,
            "llc_misses": llc_misses,
            "branch_misses": branch_misses,
            "ipc": ipc,
        })

    # Aggregate statistics
    all_cycles = [o["cycles"] for o in orders]
    all_ipc = [o["ipc"] for o in orders]
    all_llc = [o["llc_misses"] for o in orders]

    cycles_mean = statistics.mean(all_cycles)
    cycles_median = statistics.median(all_cycles)
    cycles_stdev = statistics.stdev(all_cycles)
    sorted_cycles = sorted(all_cycles)
    cycles_p99 = sorted_cycles[int(math.ceil(0.99 * len(sorted_cycles))) - 1]

    ipc_mean = statistics.mean(all_ipc)
    ipc_median = statistics.median(all_ipc)

    llc_mean = statistics.mean(all_llc)
    sorted_llc = sorted(all_llc)
    llc_p99 = sorted_llc[int(math.ceil(0.99 * len(sorted_llc))) - 1]

    # Anomaly detection: cycles > mean + 2*stdev
    threshold = cycles_mean + 2 * cycles_stdev
    anomalies = [o for o in orders if o["cycles"] > threshold]

    # Worst LLC order
    worst_llc = max(orders, key=lambda o: o["llc_misses"])

    return {
        "total_orders": len(orders),
        "cycles_mean": round(cycles_mean, 2),
        "cycles_median": round(cycles_median, 2),
        "cycles_p99": cycles_p99,
        "ipc_mean": round(ipc_mean, 4),
        "ipc_median": round(ipc_median, 4),
        "llc_misses_mean": round(llc_mean, 2),
        "llc_misses_p99": llc_p99,
        "anomaly_count": len(anomalies),
        "worst_llc_order_id": worst_llc["order_id"],
    }


def solution_5(perf_outputs: List[str]) -> List[dict]:
    """Parse perf stat outputs and rank by severity."""
    import re

    results = []
    for output in perf_outputs:
        counters = {}
        for line in output.strip().splitlines():
            line = line.strip()
            match = re.match(r"([\d,]+)\s+(.+)", line)
            if match:
                value = int(match.group(1).replace(",", ""))
                name = match.group(2).strip()
                counters[name] = value

        instructions = counters.get("instructions", 0)
        cycles = counters.get("cycles", 1)
        branch_instr = counters.get("branch-instructions", 1)
        branch_misses_val = counters.get("branch-misses", 0)
        llc_loads = counters.get("LLC-loads", 1)
        llc_load_misses = counters.get("LLC-load-misses", 0)

        ipc = instructions / cycles if cycles > 0 else 0
        llc_miss_pct = (llc_load_misses / llc_loads * 100) if llc_loads > 0 else 0
        branch_miss_pct = (branch_misses_val / branch_instr * 100) if branch_instr > 0 else 0

        # Classify
        if llc_miss_pct > 10:
            bottleneck = "memory"
        elif branch_miss_pct > 10:
            bottleneck = "branch"
        elif ipc > 2.5:
            bottleneck = "compute"
        elif ipc < 0.5:
            bottleneck = "stalled"
        else:
            bottleneck = "healthy"

        # Severity score
        score = 0.0
        score += min(30 * (llc_miss_pct / 100), 40)
        score += min(20 * (branch_miss_pct / 100), 30)
        if ipc < 0.5:
            score += 20
        elif ipc < 1.0:
            score += 10

        results.append({
            "ipc": round(ipc, 4),
            "llc_miss_pct": round(llc_miss_pct, 2),
            "branch_miss_pct": round(branch_miss_pct, 2),
            "bottleneck": bottleneck,
            "severity_score": round(score, 2),
        })

    results.sort(key=lambda r: r["severity_score"], reverse=True)
    return results


# =====================================================================
# MAIN -- run solutions as demos
# =====================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 04: HARDWARE PERFORMANCE COUNTERS")
    print("=" * 60)

    # -- Exercise 1 demo --
    print("\n--- Exercise 1: Identify perf Counter Types ---")
    configs = solution_1()
    for scenario, cfg in configs.items():
        type_name = "PERF_TYPE_HARDWARE" if cfg["type"] == 0 else "PERF_TYPE_HW_CACHE"
        print(f"  {scenario:<18} type={type_name:<22} config=0x{cfg['config']:08X} ({cfg['config']})")

    # -- Exercise 2 demo --
    print("\n--- Exercise 2: Calculate IPC and Classify Workload ---")
    test_cases = [
        ("Memory-bound", 7_100_000_000, 2_500_000_000, 800_000_000, 180_000_000,
         500_000_000, 120_000_000, 1_200_000_000, 24_000_000),
        ("Compute-bound", 4_800_000_000, 12_000_000_000, 50_000_000, 1_500_000,
         20_000_000, 400_000, 3_000_000_000, 30_000_000),
        ("Branch-bound", 4_200_000_000, 5_000_000_000, 200_000_000, 10_000_000,
         80_000_000, 2_000_000, 2_000_000_000, 350_000_000),
    ]
    for label, *args in test_cases:
        result = solution_2(*args)
        print(f"  [{label}]")
        print(f"    IPC={result['ipc']:.2f}  Cache-miss={result['cache_miss_pct']:.1f}%  "
              f"LLC-miss={result['llc_miss_pct']:.1f}%  Branch-miss={result['branch_miss_pct']:.1f}%")
        print(f"    Stall cycles: {result['estimated_stall_cycles']:,} "
              f"({result['stall_pct']:.1f}% of total)")
        print(f"    Classification: {result['classification'].upper()}")

    # -- Exercise 3 demo --
    print("\n--- Exercise 3: Predict Cache Miss Patterns ---")
    patterns = solution_3()
    print(f"  {'Pattern':<16} {'Time (ms)':<12} {'ns/access':<12} {'Prediction'}")
    print(f"  {'-'*16} {'-'*12} {'-'*12} {'-'*15}")
    for name, info in patterns.items():
        print(f"  {name:<16} {info['elapsed_ns']/1e6:<12.2f} "
              f"{info['ns_per_access']:<12.1f} {info['prediction']}")

    # -- Exercise 4 demo --
    print("\n--- Exercise 4: HFT Performance Monitoring ---")
    monitoring = solution_4()
    print(f"  Total orders: {monitoring['total_orders']}")
    print(f"  Cycles:  mean={monitoring['cycles_mean']:.0f}  "
          f"median={monitoring['cycles_median']:.0f}  "
          f"p99={monitoring['cycles_p99']}")
    print(f"  IPC:     mean={monitoring['ipc_mean']:.3f}  "
          f"median={monitoring['ipc_median']:.3f}")
    print(f"  LLC misses: mean={monitoring['llc_misses_mean']:.1f}  "
          f"p99={monitoring['llc_misses_p99']}")
    print(f"  Anomalous orders (>2-sigma cycles): {monitoring['anomaly_count']}")
    print(f"  Worst LLC miss order: #{monitoring['worst_llc_order_id']}")

    # -- Exercise 5 demo --
    print("\n--- Exercise 5: Analyze perf Output and Rank Severity ---")
    analysis = solution_5(PERF_OUTPUTS_FOR_EX5)
    print(f"  {'Bottleneck':<12} {'IPC':<8} {'LLC-miss%':<12} "
          f"{'Branch-miss%':<14} {'Severity'}")
    print(f"  {'-'*12} {'-'*8} {'-'*12} {'-'*14} {'-'*8}")
    for r in analysis:
        print(f"  {r['bottleneck']:<12} {r['ipc']:<8.2f} {r['llc_miss_pct']:<12.1f} "
              f"{r['branch_miss_pct']:<14.1f} {r['severity_score']:.1f}")

    print("\n" + "=" * 60)
    print("  ALL DEMOS COMPLETE")
    print("=" * 60 + "\n")
