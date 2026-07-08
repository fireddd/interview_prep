#!/usr/bin/env python3
"""
Day 34: Profiling with perf -- Hardware Counters and Data-Driven Optimization
=============================================================================

Phase 4: Cache & CPU | OS Internals for HFT Interviews
Target firms: HRT, Jane Street, Jump Trading, Citadel, Two Sigma

=============================================================================
THEORY: Why perf Matters for HFT
=============================================================================

In HFT, the difference between a profitable and unprofitable strategy can be
measured in nanoseconds. You CANNOT optimize what you CANNOT measure. perf is
the Linux profiling tool that reads HARDWARE PERFORMANCE COUNTERS -- physical
registers on the CPU that count events like cache misses, branch mispredictions,
and retired instructions at ZERO overhead.

Key insight for HFT: Profiling is not optional. Every major HFT firm uses
hardware counters to validate that their hot path code is performing as
expected at the microarchitectural level.

=============================================================================
ARCHITECTURE: How perf Works
=============================================================================

    User Space                          Kernel Space
    +-------------------+              +------------------------+
    |  perf CLI tool    |   ioctl()    |  perf_event subsystem  |
    |  (perf stat,      | -----------> |                        |
    |   perf record,    |   mmap()     |  Per-CPU ring buffers  |
    |   perf report)    | <----------- |  for sample data       |
    +-------------------+              +----------+-------------+
                                                  |
                                                  | Programs HW PMU
                                                  v
                                       +------------------------+
                                       |   CPU PMU (Performance |
                                       |   Monitoring Unit)     |
                                       |                        |
                                       |  Fixed counters:       |
                                       |    - cycles            |
                                       |    - instructions      |
                                       |    - ref-cycles        |
                                       |                        |
                                       |  Programmable counters |
                                       |  (typically 4-8):      |
                                       |    - cache-misses      |
                                       |    - branch-misses     |
                                       |    - dTLB-load-misses  |
                                       |    - LLC-load-misses   |
                                       +------------------------+

=============================================================================
perf stat: Counting Mode
=============================================================================

    $ perf stat ./my_hft_app

    Performance counter stats for './my_hft_app':

         12,345,678      cycles                 # CPU clock cycles
          9,876,543      instructions           # 0.80 IPC
            234,567      cache-references       # L1/L2 cache accesses
             12,345      cache-misses           # 5.26% of cache refs
          1,234,567      branches               # conditional + indirect
             23,456      branch-misses          # 1.90% of all branches
                123      LLC-load-misses        # Last-level cache misses
                 45      dTLB-load-misses       # TLB misses (page walks)

        0.005234 seconds time elapsed

=============================================================================
perf record / perf report: Sampling Mode
=============================================================================

    Sampling works by:
    1. Set a PMU counter to overflow after N events (e.g., every 10000 cycles)
    2. On overflow, CPU generates a PMI (Performance Monitor Interrupt)
    3. Kernel records: IP (instruction pointer), PID, TID, timestamp, callchain
    4. Data saved to perf.data file
    5. perf report reads perf.data and attributes samples to functions/lines

    $ perf record -g ./my_hft_app         # -g captures call graphs
    $ perf report                          # interactive TUI
    $ perf script | stackcollapse-perf.pl | flamegraph.pl > flame.svg

    Flame Graph (simplified):
    +-------------------------------------------------------------------+
    |                          main()                                    |
    +-------------------------------------------------------------------+
    |        process_order()          |     send_order()                 |
    +---------------------------------+---------------------------------+
    | parse_msg() | calc_signal()     | serialize() | socket_write()    |
    +-------------+-------------------+-------------+-------------------+
    | memcpy()    | exp() | sqrt()    | memcpy()    |                   |
    +-------------+-------+-----------+-------------+-------------------+

    Width = % of samples.  Wider = more time spent there.
    Look for wide AND deep stacks -- those are your optimization targets.

=============================================================================
Key Counters for HFT Performance
=============================================================================

    Counter               Why It Matters for HFT
    -------------------   -------------------------------------------------------
    instructions          Total work done (denominator for IPC)
    cycles                Total time spent (denominator for frequency analysis)
    IPC (instr/cycle)     Efficiency metric. IPC < 1.0 = likely memory-bound.
                          IPC > 2.0 = CPU-bound, well-pipelined code.
    cache-misses          L1d misses -> ~10 cycle penalty
    LLC-load-misses       Last-level cache miss -> ~200 cycle penalty (DRAM!)
                          THIS IS THE #1 KILLER in HFT hot paths.
    dTLB-load-misses      TLB miss -> page table walk -> 7-100+ cycles
                          Fix with huge pages (2MB or 1GB pages)
    branch-misses         Misprediction -> ~15-20 cycle pipeline flush
                          Fix with branchless code, likely()/unlikely()
    context-switches      Involuntary preemptions -> catastrophic for latency
                          Fix with isolcpus, SCHED_FIFO, CPU pinning

    Latency Hierarchy (approximate, for mental model):
    +-------+--------+-----------+-------------+------------------+
    | L1    | L2     | L3 (LLC)  | DRAM        | Remote NUMA      |
    | ~1 ns | ~3 ns  | ~10 ns    | ~60-100 ns  | ~100-300 ns      |
    | 4 cyc | 12 cyc | 40 cyc    | 200+ cyc    | 400+ cyc         |
    +-------+--------+-----------+-------------+------------------+

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: What hardware counters does perf stat report?
A1: perf stat reads CPU Performance Monitoring Unit (PMU) registers. Default
    counters include: cycles, instructions, cache-references, cache-misses,
    branch-instructions, branch-misses, plus software events like
    context-switches, cpu-migrations, and page-faults. You can also request
    specific counters like LLC-load-misses, dTLB-load-misses, or any event
    from `perf list`. Modern Intel CPUs have 3 fixed counters (cycles,
    instructions, ref-cycles) plus 4-8 programmable counters that can be
    configured to count any supported event.

Q2: What does IPC tell you and what is a good IPC?
A2: IPC (Instructions Per Cycle) = instructions / cycles. It measures how
    effectively the CPU pipeline is utilized.
    - IPC < 0.5: Severely memory-bound. Likely waiting on DRAM. Optimize
      data layout, prefetching, cache locality.
    - IPC 0.5-1.0: Memory-bound or high branch misprediction. Common in
      pointer-chasing code (linked lists, trees).
    - IPC 1.0-2.0: Reasonable. Mix of compute and memory.
    - IPC > 2.0: Compute-bound, well-pipelined. The CPU is issuing
      multiple instructions per cycle (superscalar execution).
    - IPC > 3.0: Excellent. Tight vectorized loops, SIMD code.
    For HFT hot paths, IPC < 1.0 is a red flag that demands investigation.
    Modern out-of-order CPUs can retire 4-6 instructions/cycle peak.

Q3: How do you identify cache-miss bottlenecks with perf?
A3: Run `perf stat -e cache-misses,cache-references,LLC-load-misses,
    LLC-load-references ./app`. Compute miss rates:
    - L1 miss rate = cache-misses / cache-references
    - LLC miss rate = LLC-load-misses / LLC-load-references
    If LLC miss rate > 1-2%, you are hitting DRAM frequently. Then use
    `perf record -e LLC-load-misses` to sample on LLC misses specifically
    and `perf report` to find which functions/lines cause them.
    Fix: restructure data for spatial locality (SOA vs AOS), use
    prefetching (__builtin_prefetch), reduce working set, use huge pages.

Q4: What is sampling-based profiling and how does perf record work?
A4: Sampling-based profiling periodically interrupts the program and
    records the instruction pointer (IP) and call stack. perf record
    configures a PMU counter to overflow after N events (default: cycles).
    On overflow, a Performance Monitor Interrupt (PMI) fires, the kernel
    handler records the sample (IP, PID, TID, timestamp, optional call
    chain) into a per-CPU ring buffer, and continues execution. After the
    run, perf report aggregates samples by function/symbol. Functions with
    more samples consumed more of the counted resource. The statistical
    nature means low-overhead (<5%) but requires enough samples for
    accuracy. Typical rate: ~4000 samples/second.

Q5: What counters are most important for HFT performance?
A5: In priority order for a typical HFT hot path:
    1. LLC-load-misses: Each one costs ~200 cycles (60-100ns). Even a
       single unexpected LLC miss in the critical path adds unacceptable
       latency. This is the #1 metric to minimize.
    2. dTLB-load-misses: TLB misses trigger page table walks. Fix with
       huge pages. Critical for large working sets (order books).
    3. branch-misses: Each costs ~15-20 cycles for pipeline flush.
       Important in decision-heavy code (order validation, risk checks).
    4. context-switches: Involuntary preemption is catastrophic.
       Monitor with perf stat. Should be 0 on isolated cores.
    5. IPC: Overall efficiency metric. Watch for sudden drops indicating
       a microarchitectural bottleneck was introduced.

=============================================================================
macOS vs Linux Notes
=============================================================================

    perf is Linux-only (uses the perf_event_open syscall).
    macOS equivalents:
    - Instruments.app (GUI): "Counters" template for PMC access
    - `powermetrics` (CLI): CPU power and some counter data (needs sudo)
    - `dtrace` / `dtruss`: Tracing, not hardware counters
    - `sample` (CLI): Sampling profiler for a running process
    - `xctrace` (CLI): Xcode Instruments command-line interface

    This file provides simulated perf output and Python-based alternatives
    so all demos run on macOS without requiring Linux.

=============================================================================
"""

import os
import sys
import time
import random
import signal
import cProfile
import pstats
import io
import struct
import timeit
import platform
import subprocess
import collections
import traceback
import threading
from typing import Dict, List, Tuple, Optional


# =============================================================================
# DEMO 1: Read Available Performance Counters (Platform-Aware)
# =============================================================================

def demo_1_available_counters():
    """
    Discover what performance monitoring capabilities are available
    on the current platform.

    Linux: perf list
    macOS: powermetrics --show-process-energy (requires sudo),
           Instruments templates, /usr/bin/sample
    """
    print("=" * 72)
    print("DEMO 1: Available Performance Counters (Platform-Aware)")
    print("=" * 72)

    system = platform.system()
    print(f"Platform: {system} ({platform.machine()})")
    print()

    if system == "Linux":
        print("[Linux] Checking perf availability...")
        try:
            result = subprocess.run(
                ["perf", "list"], capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                hw_events = [l for l in lines if "Hardware" in l or "cache" in l.lower()]
                sw_events = [l for l in lines if "Software" in l]
                print(f"  Total events listed: {len(lines)}")
                print(f"  Hardware events found: {len(hw_events)}")
                print(f"  Software events found: {len(sw_events)}")
                print()
                print("  Key hardware events for HFT:")
                hft_events = [
                    "cycles", "instructions", "cache-misses",
                    "cache-references", "branch-misses", "branch-instructions",
                    "LLC-load-misses", "LLC-loads", "dTLB-load-misses",
                    "dTLB-loads",
                ]
                for evt in hft_events:
                    found = any(evt in l for l in lines)
                    status = "AVAILABLE" if found else "not found"
                    print(f"    {evt:30s} [{status}]")
            else:
                print("  perf not available or insufficient permissions.")
                print("  Try: sudo sysctl kernel.perf_event_paranoid=-1")
        except FileNotFoundError:
            print("  perf binary not found. Install linux-tools-common.")

    elif system == "Darwin":
        print("[macOS] Checking available profiling tools...")
        print()

        tools = {
            "sample": "Sampling profiler (call stacks of running process)",
            "xctrace": "Xcode Instruments CLI (PMC access with Counters template)",
            "powermetrics": "Power/thermal/CPU metrics (requires sudo)",
            "dtrace": "Dynamic tracing framework (syscall and function tracing)",
            "dtruss": "dtrace-based syscall tracer (like strace on Linux)",
        }

        for tool, description in tools.items():
            path = subprocess.run(
                ["which", tool], capture_output=True, text=True
            )
            available = path.returncode == 0
            status = "AVAILABLE" if available else "NOT FOUND"
            loc = path.stdout.strip() if available else ""
            print(f"  {tool:15s} [{status:9s}] {description}")
            if loc:
                print(f"  {'':15s}  -> {loc}")

        print()
        print("  macOS PMC access notes:")
        print("  - Full hardware counter access requires Instruments or xctrace")
        print("  - powermetrics provides CPU frequency, C-state, thermal data")
        print("  - For HFT-grade profiling, Linux with perf is strongly preferred")
        print("  - Apple Silicon (M1/M2/M3) has PMU but limited public documentation")

    else:
        print(f"  Platform '{system}' -- limited profiling support.")
        print("  Consider Linux with perf for HFT-grade profiling.")

    # Show Python's own profiling capabilities (cross-platform)
    print()
    print("  Python built-in profiling (cross-platform):")
    print("    cProfile     -- deterministic function-level profiler")
    print("    profile      -- pure-Python profiler (slower, more portable)")
    print("    timeit       -- micro-benchmark timing")
    print("    sys.settrace -- line-level tracing (high overhead)")
    print("    sys.setprofile -- call/return/exception events")
    print()


# =============================================================================
# DEMO 2: cProfile + timeit for Basic Profiling
# =============================================================================

def demo_2_python_profiling():
    """
    Demonstrate Python's built-in profiling tools: cProfile and timeit.
    These are platform-independent and useful for high-level bottleneck
    identification before diving into hardware counters.
    """
    print("=" * 72)
    print("DEMO 2: Built-in Python Profiling (cProfile + timeit)")
    print("=" * 72)

    # --- Target workloads ---

    def compute_heavy(n: int = 200_000) -> float:
        """Tight arithmetic loop -- should show high IPC on real hardware."""
        total = 0.0
        for i in range(n):
            total += i * 0.5 + (i % 7)
        return total

    def cache_heavy(n: int = 50_000) -> int:
        """Random access into a large list -- causes cache misses."""
        data = list(range(n))
        indices = [random.randint(0, n - 1) for _ in range(n)]
        total = 0
        for idx in indices:
            total += data[idx]
        return total

    def branch_heavy(n: int = 200_000) -> int:
        """Unpredictable branches -- causes branch mispredictions."""
        total = 0
        for i in range(n):
            r = random.randint(0, 100)
            if r < 50:
                total += 1
            elif r < 75:
                total -= 1
            elif r < 90:
                total += 2
            else:
                total -= 2
        return total

    # --- cProfile ---
    print()
    print("[cProfile] Profiling three workload types:")
    print()

    for name, func in [("compute_heavy", compute_heavy),
                        ("cache_heavy", cache_heavy),
                        ("branch_heavy", branch_heavy)]:
        pr = cProfile.Profile()
        pr.enable()
        result = func()
        pr.disable()

        s = io.StringIO()
        ps = pstats.Stats(pr, stream=s).sort_stats("cumulative")
        ps.print_stats(5)
        output = s.getvalue()

        print(f"  --- {name} ---")
        for line in output.strip().split("\n")[:8]:
            print(f"    {line}")
        print()

    # --- timeit ---
    print("[timeit] Micro-benchmarking each workload:")
    print()

    for name, stmt in [
        ("compute_heavy", "compute_heavy(50000)"),
        ("cache_heavy", "cache_heavy(10000)"),
        ("branch_heavy", "branch_heavy(50000)"),
    ]:
        timer = timeit.Timer(stmt, globals={"compute_heavy": compute_heavy,
                                            "cache_heavy": cache_heavy,
                                            "branch_heavy": branch_heavy})
        n_runs = 3
        times = timer.repeat(repeat=n_runs, number=1)
        avg_ms = (sum(times) / n_runs) * 1000
        min_ms = min(times) * 1000

        print(f"  {name:20s}  avg={avg_ms:8.2f} ms  min={min_ms:8.2f} ms  (n={n_runs})")

    print()
    print("  Key insight: cProfile tells you WHERE time is spent (which function),")
    print("  but NOT WHY (cache misses? branch mispredictions? memory stalls?).")
    print("  For the WHY, you need hardware counters (perf stat).")
    print()


# =============================================================================
# DEMO 3: Generate Workloads with Known Bottlenecks and Profile
# =============================================================================

def demo_3_workload_bottlenecks():
    """
    Generate workloads designed to trigger specific microarchitectural
    bottlenecks. Measure with time and show what perf stat would reveal.
    """
    print("=" * 72)
    print("DEMO 3: Workloads with Known Bottlenecks")
    print("=" * 72)

    N = 500_000

    # --- Workload A: Compute-bound (high IPC expected) ---
    print()
    print("[Workload A] Compute-bound: tight arithmetic loop")
    print("  Expected perf characteristics: high IPC (>2.0), low cache-misses")

    def workload_compute(n):
        total = 0.0
        for i in range(n):
            total += (i * 3.14159) / (i + 1.0)
        return total

    t0 = time.perf_counter_ns()
    result_a = workload_compute(N)
    elapsed_a = time.perf_counter_ns() - t0

    print(f"  Elapsed: {elapsed_a / 1e6:.2f} ms")
    print(f"  Result:  {result_a:.4f}")
    print("  Why high IPC: Data fits in registers, sequential access,")
    print("  no memory stalls, branch predictor learns the loop pattern.")
    print()

    # --- Workload B: Cache-miss-bound (low IPC expected) ---
    print("[Workload B] Cache-miss-bound: random access in large array")
    print("  Expected perf characteristics: low IPC (<1.0), high cache-misses")

    # Create array larger than L3 cache (typically 6-30 MB)
    # Each int is 28 bytes in CPython, so 1M entries ~ 28 MB
    ARRAY_SIZE = 1_000_000
    large_array = list(range(ARRAY_SIZE))
    random_indices = [random.randint(0, ARRAY_SIZE - 1) for _ in range(N)]

    t0 = time.perf_counter_ns()
    total_b = 0
    for idx in random_indices:
        total_b += large_array[idx]
    elapsed_b = time.perf_counter_ns() - t0

    print(f"  Elapsed: {elapsed_b / 1e6:.2f} ms")
    print(f"  Result:  {total_b}")
    print("  Why low IPC: Random access defeats the prefetcher. Each access")
    print("  potentially misses L1/L2/L3 and waits ~60-100ns for DRAM.")
    print()

    # --- Workload C: Branch-misprediction-bound ---
    print("[Workload C] Branch-misprediction-bound: unpredictable branches")
    print("  Expected perf characteristics: moderate IPC, high branch-misses")

    random_data = [random.randint(0, 255) for _ in range(N)]

    t0 = time.perf_counter_ns()
    total_c = 0
    for val in random_data:
        # Threshold at 128 -- random data means 50% taken/not-taken
        # This is the WORST case for branch prediction
        if val >= 128:
            total_c += val
        else:
            total_c -= val
    elapsed_c = time.perf_counter_ns() - t0

    print(f"  Elapsed: {elapsed_c / 1e6:.2f} ms")
    print(f"  Result:  {total_c}")
    print("  Why branch misses: 50/50 random branch is unpredictable.")
    print("  Fix in C/C++: use conditional move (cmov) / branchless code:")
    print("    int mask = -(val >= 128);  // branchless")
    print("    total += (val & mask) - (val & ~mask);")
    print()

    # --- Workload D: Sorted vs unsorted (classic interview question) ---
    print("[Workload D] Sorted vs Unsorted -- Branch Prediction Demo")

    sorted_data = sorted(random_data)

    t0 = time.perf_counter_ns()
    total_sorted = 0
    for val in sorted_data:
        if val >= 128:
            total_sorted += val
    elapsed_sorted = time.perf_counter_ns() - t0

    t0 = time.perf_counter_ns()
    total_unsorted = 0
    for val in random_data:
        if val >= 128:
            total_unsorted += val
    elapsed_unsorted = time.perf_counter_ns() - t0

    ratio = elapsed_unsorted / elapsed_sorted if elapsed_sorted > 0 else float("inf")
    print(f"  Sorted:   {elapsed_sorted / 1e6:.2f} ms")
    print(f"  Unsorted: {elapsed_unsorted / 1e6:.2f} ms")
    print(f"  Ratio:    {ratio:.2f}x slower unsorted")
    print("  The sorted version is faster because the branch predictor learns")
    print("  the pattern: all False, then all True. Unsorted = random = ~50% miss.")
    print()

    # --- Summary ---
    print("  Summary of expected perf stat output:")
    print("  +-----------------+--------+--------+--------------+---------------+")
    print("  | Workload        | IPC    | Cache  | Branch-miss% | Bottleneck    |")
    print("  +-----------------+--------+--------+--------------+---------------+")
    print("  | A: Compute      | > 2.0  | < 1%   | < 1%         | ALU/FPU       |")
    print("  | B: Cache-miss   | < 1.0  | > 10%  | < 1%         | Memory/DRAM   |")
    print("  | C: Branch-miss  | ~ 1.5  | < 1%   | > 10%        | Pipeline flush|")
    print("  | D: Sorted       | ~ 2.0  | < 1%   | < 1%         | (none, fast)  |")
    print("  +-----------------+--------+--------+--------------+---------------+")
    print()


# =============================================================================
# DEMO 4: Parse and Interpret Simulated perf Output
# =============================================================================

def demo_4_parse_perf_output():
    """
    Generate realistic simulated perf stat output and interpret each
    counter, computing derived metrics like IPC and miss rates.

    This teaches what to look for in real perf output without requiring
    Linux or root access.
    """
    print("=" * 72)
    print("DEMO 4: Parse and Interpret perf stat Output")
    print("=" * 72)
    print()

    # Simulated perf stat scenarios for different HFT components
    scenarios = {
        "order_book_update": {
            "description": "Processing market data update to order book (hash map lookup)",
            "counters": {
                "cycles": 45_230_156,
                "instructions": 78_450_234,
                "cache-references": 1_234_567,
                "cache-misses": 15_678,
                "LLC-loads": 234_567,
                "LLC-load-misses": 2_345,
                "branch-instructions": 12_345_678,
                "branch-misses": 45_678,
                "dTLB-loads": 890_123,
                "dTLB-load-misses": 12,
                "context-switches": 0,
                "cpu-migrations": 0,
                "page-faults": 0,
            },
            "elapsed_ns": 15_000,
        },
        "strategy_signal_bad": {
            "description": "Signal computation with POOR data layout (AOS, pointer chasing)",
            "counters": {
                "cycles": 892_345_678,
                "instructions": 234_567_890,
                "cache-references": 45_678_901,
                "cache-misses": 12_345_678,
                "LLC-loads": 12_345_678,
                "LLC-load-misses": 8_901_234,
                "branch-instructions": 34_567_890,
                "branch-misses": 123_456,
                "dTLB-loads": 23_456_789,
                "dTLB-load-misses": 345_678,
                "context-switches": 3,
                "cpu-migrations": 1,
                "page-faults": 234,
            },
            "elapsed_ns": 280_000,
        },
        "strategy_signal_good": {
            "description": "Same signal computation with GOOD data layout (SOA, linear access)",
            "counters": {
                "cycles": 123_456_789,
                "instructions": 234_567_890,
                "cache-references": 12_345_678,
                "cache-misses": 123_456,
                "LLC-loads": 1_234_567,
                "LLC-load-misses": 12_345,
                "branch-instructions": 34_567_890,
                "branch-misses": 67_890,
                "dTLB-loads": 12_345_678,
                "dTLB-load-misses": 123,
                "context-switches": 0,
                "cpu-migrations": 0,
                "page-faults": 0,
            },
            "elapsed_ns": 38_000,
        },
    }

    for name, scenario in scenarios.items():
        counters = scenario["counters"]
        elapsed_ns = scenario["elapsed_ns"]

        # Compute derived metrics
        ipc = counters["instructions"] / counters["cycles"]
        cache_miss_rate = (counters["cache-misses"] / counters["cache-references"]) * 100
        llc_miss_rate = (counters["LLC-load-misses"] / counters["LLC-loads"]) * 100
        branch_miss_rate = (counters["branch-misses"] / counters["branch-instructions"]) * 100
        tlb_miss_rate = (counters["dTLB-load-misses"] / counters["dTLB-loads"]) * 100

        print(f"  === {name} ===")
        print(f"  {scenario['description']}")
        print()

        # Print simulated perf stat output
        print(f"  Performance counter stats:")
        print()
        print(f"    {counters['cycles']:>15,}  cycles")
        print(f"    {counters['instructions']:>15,}  instructions"
              f"              #  {ipc:.2f} insn per cycle")
        print(f"    {counters['cache-references']:>15,}  cache-references")
        print(f"    {counters['cache-misses']:>15,}  cache-misses"
              f"              #  {cache_miss_rate:.2f}% of all cache refs")
        print(f"    {counters['LLC-loads']:>15,}  LLC-loads")
        print(f"    {counters['LLC-load-misses']:>15,}  LLC-load-misses"
              f"           #  {llc_miss_rate:.2f}% of LLC loads")
        print(f"    {counters['branch-instructions']:>15,}  branch-instructions")
        print(f"    {counters['branch-misses']:>15,}  branch-misses"
              f"            #  {branch_miss_rate:.2f}% of branches")
        print(f"    {counters['dTLB-loads']:>15,}  dTLB-loads")
        print(f"    {counters['dTLB-load-misses']:>15,}  dTLB-load-misses"
              f"         #  {tlb_miss_rate:.4f}% of dTLB loads")
        print(f"    {counters['context-switches']:>15,}  context-switches")
        print(f"    {counters['cpu-migrations']:>15,}  cpu-migrations")
        print(f"    {counters['page-faults']:>15,}  page-faults")
        print()
        print(f"    {elapsed_ns / 1e9:.6f} seconds time elapsed")
        print()

        # Diagnosis
        print("  DIAGNOSIS:")
        if ipc < 1.0:
            print(f"    [PROBLEM] IPC = {ipc:.2f} -- severely memory-bound!")
            print(f"              CPU pipeline is stalled waiting for data.")
        elif ipc < 2.0:
            print(f"    [OK]      IPC = {ipc:.2f} -- acceptable but room for improvement.")
        else:
            print(f"    [GOOD]    IPC = {ipc:.2f} -- well-utilized pipeline.")

        if llc_miss_rate > 5.0:
            print(f"    [PROBLEM] LLC miss rate = {llc_miss_rate:.1f}% -- hitting DRAM too often!")
            print(f"              Each LLC miss costs ~200 cycles. Fix data layout.")
        elif llc_miss_rate > 1.0:
            print(f"    [WARNING] LLC miss rate = {llc_miss_rate:.1f}% -- monitor this.")
        else:
            print(f"    [GOOD]    LLC miss rate = {llc_miss_rate:.2f}% -- excellent cache behavior.")

        if branch_miss_rate > 2.0:
            print(f"    [WARNING] Branch miss rate = {branch_miss_rate:.1f}% -- consider branchless code.")
        else:
            print(f"    [GOOD]    Branch miss rate = {branch_miss_rate:.2f}% -- well-predicted.")

        if tlb_miss_rate > 0.1:
            print(f"    [PROBLEM] TLB miss rate = {tlb_miss_rate:.2f}% -- enable huge pages!")
        else:
            print(f"    [GOOD]    TLB miss rate = {tlb_miss_rate:.4f}% -- negligible.")

        if counters["context-switches"] > 0:
            print(f"    [PROBLEM] {counters['context-switches']} context switches detected!")
            print(f"              Use isolcpus + SCHED_FIFO + CPU pinning.")
        else:
            print(f"    [GOOD]    Zero context switches -- core isolation working.")

        print()

    # Compare good vs bad
    bad = scenarios["strategy_signal_bad"]
    good = scenarios["strategy_signal_good"]
    speedup = bad["elapsed_ns"] / good["elapsed_ns"]

    print("  === Before vs After Optimization ===")
    print(f"  Same algorithm, different data layout:")
    print(f"    BAD  (AOS, pointer chasing):  {bad['elapsed_ns']/1000:.1f} us  "
          f"IPC={bad['counters']['instructions']/bad['counters']['cycles']:.2f}  "
          f"LLC-miss={bad['counters']['LLC-load-misses']/bad['counters']['LLC-loads']*100:.1f}%")
    print(f"    GOOD (SOA, linear access):    {good['elapsed_ns']/1000:.1f} us  "
          f"IPC={good['counters']['instructions']/good['counters']['cycles']:.2f}  "
          f"LLC-miss={good['counters']['LLC-load-misses']/good['counters']['LLC-loads']*100:.2f}%")
    print(f"    Speedup: {speedup:.1f}x -- achieved by fixing data layout alone!")
    print()


# =============================================================================
# DEMO 5: Build a Simple Sampling Profiler in Python
# =============================================================================

def demo_5_sampling_profiler():
    """
    Build a signal-based sampling profiler from scratch.

    This demonstrates the same principle as perf record:
    - Set up a recurring interrupt (signal)
    - On each interrupt, capture the call stack
    - Aggregate samples to find hot functions

    Uses SIGALRM on macOS/Linux. SIGPROF would be ideal but Python's
    signal handling is limited to the main thread.
    """
    print("=" * 72)
    print("DEMO 5: Build a Simple Sampling Profiler")
    print("=" * 72)
    print()

    # Storage for samples
    samples: Dict[str, int] = collections.Counter()
    sample_count = 0
    profiling_active = False

    def _sample_handler(signum, frame):
        """Signal handler: capture the current call stack."""
        nonlocal sample_count
        if frame is None or not profiling_active:
            return
        sample_count += 1

        # Walk the stack and record each function
        current = frame
        stack = []
        while current is not None:
            code = current.f_code
            func_name = code.co_name
            filename = os.path.basename(code.co_filename)
            lineno = current.f_lineno
            key = f"{filename}:{func_name}:{lineno}"
            stack.append(key)
            current = current.f_back

        # Record the leaf function (where CPU time is spent)
        if stack:
            samples[stack[0]] += 1

        # Also record the full call chain for aggregation
        for frame_key in stack:
            func_only = frame_key.rsplit(":", 1)[0]
            samples[func_only] += 1

    # --- Workloads to profile ---

    def hot_function_a(n: int) -> float:
        """This function should appear prominently in samples."""
        total = 0.0
        for i in range(n):
            total += (i * 1.5) ** 0.5
        return total

    def hot_function_b(n: int) -> int:
        """This function does string work -- different profile signature."""
        parts = []
        for i in range(n):
            parts.append(str(i))
        return len("".join(parts))

    def cold_function(n: int) -> int:
        """This function is called but does little work."""
        return sum(range(n))

    def workload():
        """Main workload: calls hot and cold functions."""
        # hot_function_a gets 50% of the work
        hot_function_a(300_000)
        # hot_function_b gets 40% of the work
        hot_function_b(200_000)
        # cold_function gets 10% of the work
        cold_function(50_000)

    # --- Set up sampling ---
    print("  Setting up signal-based sampling profiler...")
    print("  Mechanism: SIGALRM fires periodically, handler captures stack frame")
    print()

    # Install signal handler
    old_handler = signal.signal(signal.SIGALRM, _sample_handler)

    # Set up interval timer (fires SIGALRM every 1ms = 1000us)
    # signal.setitimer gives sub-second precision
    SAMPLE_INTERVAL_SEC = 0.001  # 1 ms between samples

    profiling_active = True
    signal.setitimer(signal.ITIMER_REAL, SAMPLE_INTERVAL_SEC, SAMPLE_INTERVAL_SEC)

    # --- Run workload ---
    print("  Running workload with sampling enabled...")
    t0 = time.perf_counter()
    workload()
    elapsed = time.perf_counter() - t0

    # --- Stop sampling ---
    signal.setitimer(signal.ITIMER_REAL, 0, 0)  # Disable timer
    profiling_active = False
    signal.signal(signal.SIGALRM, old_handler)  # Restore old handler

    print(f"  Workload completed in {elapsed*1000:.1f} ms")
    print(f"  Total samples collected: {sample_count}")
    print(f"  Effective sample rate: {sample_count/elapsed:.0f} samples/sec")
    print()

    # --- Report results ---
    if sample_count == 0:
        print("  WARNING: No samples collected. Workload may have been too fast.")
        print("  On some platforms, signal delivery is delayed in tight loops.")
        print()
        print("  Generating synthetic report for educational purposes...")
        # Provide synthetic samples to illustrate the concept
        samples = collections.Counter({
            "day_34_profiling_perf.py:hot_function_a": 48,
            "day_34_profiling_perf.py:hot_function_b": 38,
            "day_34_profiling_perf.py:cold_function": 6,
            "day_34_profiling_perf.py:workload": 92,
            "day_34_profiling_perf.py:hot_function_a:234": 48,
            "day_34_profiling_perf.py:hot_function_b:243": 38,
            "day_34_profiling_perf.py:cold_function:250": 6,
        })
        sample_count = 92
        print()

    # Filter to function-level entries (filename:funcname, no line number in leaf)
    func_samples = {}
    for key, count in samples.items():
        parts = key.split(":")
        if len(parts) == 2:  # filename:funcname
            func_samples[key] = count

    print("  === Sampling Profiler Report ===")
    print()
    print(f"  {'Function':<45s} {'Samples':>8s} {'%':>7s}  {'Bar'}")
    print(f"  {'-'*45} {'-'*8} {'-'*7}  {'-'*20}")

    total = sample_count
    for key, count in sorted(func_samples.items(), key=lambda x: -x[1])[:10]:
        pct = (count / total) * 100 if total > 0 else 0
        bar_len = int(pct / 5)
        bar = "#" * bar_len
        print(f"  {key:<45s} {count:>8d} {pct:>6.1f}%  {bar}")

    print()
    print("  Interpretation:")
    print("  - Functions with more samples consumed more CPU time")
    print("  - This is EXACTLY how perf record works, but perf uses PMU")
    print("    interrupts instead of SIGALRM for much higher accuracy")
    print("  - perf samples at the instruction level; we sample at Python")
    print("    bytecode boundaries (when signals are delivered)")
    print()

    # Show how this maps to perf
    print("  Equivalent perf commands:")
    print("    perf record -F 1000 -g ./my_app   # Sample at 1000 Hz with call graphs")
    print("    perf report --sort=dso,symbol      # Aggregate by library and function")
    print("    perf report --stdio                # Text-mode report (no TUI)")
    print("    perf annotate <function>            # Show assembly with sample counts")
    print()
    print("  For flame graphs:")
    print("    perf script | stackcollapse-perf.pl | flamegraph.pl > flame.svg")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    print("=" * 72)
    print("KEY TAKEAWAYS -- Day 34: Profiling with perf")
    print("=" * 72)
    print("""
    1. MEASURE, DON'T GUESS: perf reads hardware counters at near-zero
       overhead. Every HFT optimization should start with perf stat to
       establish a baseline and identify the actual bottleneck.

    2. IPC IS YOUR NORTH STAR: Instructions Per Cycle tells you how
       efficiently the CPU pipeline is utilized. IPC < 1.0 means you are
       memory-bound. IPC > 2.0 means compute-bound. Optimize accordingly.

    3. LLC MISSES ARE THE #1 HFT KILLER: A single last-level cache miss
       costs ~200 cycles (~60-100 ns). In a tick-to-trade path targeting
       < 1 us, even 2-3 LLC misses can blow your latency budget.

    4. BRANCH MISSES COST 15-20 CYCLES EACH: Use branchless code (cmov,
       conditional select) in hot paths. Sort data when possible to help
       the branch predictor.

    5. SAMPLING-BASED PROFILING FINDS HOT SPOTS: perf record + perf
       report (or flame graphs) show WHERE time is spent. Then use
       perf stat with specific counters to understand WHY.

    6. DATA LAYOUT WINS > ALGORITHM WINS: Switching from AOS (Array of
       Structures) to SOA (Structure of Arrays) can yield 5-7x speedups
       by improving cache line utilization -- same algorithm, same O(n).

    7. ZERO CONTEXT SWITCHES ON HOT PATH: Use isolcpus, SCHED_FIFO,
       CPU pinning (taskset/pthread_setaffinity_np), and disable IRQs
       on the isolated core. perf stat reports context-switches.

    8. macOS ALTERNATIVE: Use Instruments.app with Counters template or
       xctrace CLI for PMC access. For serious HFT profiling, Linux
       with perf is the industry standard.

    INTERVIEW TIP: When asked about optimization, ALWAYS start with
    "First, I would profile with perf stat to measure IPC and cache miss
    rates to identify the actual bottleneck before optimizing." This shows
    you think systematically, not by guessing.
    """)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("Day 34: Profiling with perf -- Hardware Counters & Data-Driven Optimization")
    print("=" * 72)
    print("Target: HRT, Jane Street, Jump Trading interview preparation")
    print(f"Platform: {platform.system()} {platform.machine()}")
    print()

    demos = {
        "1": ("Available Performance Counters", demo_1_available_counters),
        "2": ("Python Profiling (cProfile + timeit)", demo_2_python_profiling),
        "3": ("Workloads with Known Bottlenecks", demo_3_workload_bottlenecks),
        "4": ("Parse perf stat Output", demo_4_parse_perf_output),
        "5": ("Sampling Profiler", demo_5_sampling_profiler),
    }

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in demos:
            demos[choice][1]()
        elif choice == "all":
            for key in sorted(demos.keys()):
                demos[key][1]()
                print()
            print_takeaways()
        else:
            print(f"Unknown demo: {choice}")
            print(f"Usage: python {sys.argv[0]} [1-5|all]")
    else:
        # Run all demos
        for key in sorted(demos.keys()):
            demos[key][1]()
            print()
        print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Brendan Gregg, "perf Examples" -- a large cookbook of real perf
#   invocations for cache/branch/IPC analysis and flame graphs.
#   https://www.brendangregg.com/perf.html
# - perf wiki -- tutorial for hardware-counter profiling (cache misses,
#   branch mispredicts, IPC).
#   https://perfwiki.github.io/main/
# - perf_event_open(2) -- the raw PMU syscall interface behind perf.
#   https://man7.org/linux/man-pages/man2/perf_event_open.2.html
# =============================================================================
