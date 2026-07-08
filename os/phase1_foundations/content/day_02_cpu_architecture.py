#!/usr/bin/env python3
"""
Day 2: CPU Architecture Primer
===============================

Topics Covered:
    - Registers (General Purpose, Special Purpose: IP, SP, FLAGS)
    - Instruction Pipeline (Fetch, Decode, Execute, Writeback)
    - Clock Speed vs IPC, Superscalar Execution
    - Branch Prediction and Pipeline Stalls
    - Cache Line Effects on Performance
    - Timer Resolution and Measurement Overhead

Target Audience: HFT systems engineers (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
SECTION 1: CPU REGISTERS
=============================================================================

Registers are the fastest storage in the CPU hierarchy -- accessed in a
single clock cycle (sub-nanosecond). Understanding register architecture
is foundational for writing low-latency code.

x86-64 Register File (AMD64 / Intel 64):

    GENERAL PURPOSE REGISTERS (64-bit)
    +--------------------------------------------------+
    |  RAX  (Accumulator)    -- return values, mul/div  |
    |  RBX  (Base)           -- callee-saved, general   |
    |  RCX  (Counter)        -- loop counter, arg 4     |
    |  RDX  (Data)           -- I/O, mul/div, arg 3     |
    |  RSI  (Source Index)   -- string ops src, arg 2   |
    |  RDI  (Dest Index)     -- string ops dst, arg 1   |
    |  RBP  (Base Pointer)   -- stack frame base        |
    |  RSP  (Stack Pointer)  -- top of stack            |
    |  R8-R15                -- additional GP registers |
    +--------------------------------------------------+

    SPECIAL PURPOSE REGISTERS
    +--------------------------------------------------+
    |  RIP  (Instruction Pointer)                       |
    |       Points to next instruction to execute.      |
    |  RFLAGS (Status/Control Flags)                    |
    |       ZF=Zero, CF=Carry, SF=Sign, OF=Overflow     |
    |  RSP  (Stack Pointer)                             |
    |       push decrements, pop increments.            |
    +--------------------------------------------------+

    SIMD REGISTERS: XMM0-15 (128b SSE), YMM0-15 (256b AVX), ZMM0-31 (512b)

    System V AMD64 ABI (Linux/macOS):
        Args:   RDI, RSI, RDX, RCX, R8, R9 (then stack)
        Return: RAX    Callee-saved: RBX, RBP, R12-R15

    HFT: Register pressure in hot loops = stack spills = added latency.
    SIMD registers enable parallel price/quantity calculations.


INTERVIEW Q&A #1: Registers and Calling Conventions
----------------------------------------------------
Q: "Why does x86-64 have callee-saved vs caller-saved registers?"
A: Tradeoff minimizing total save/restore operations. Caller-saved (volatile)
   regs can be freely clobbered by callees; callee-saved (non-volatile) survive
   across calls. In HFT, minimizing function calls avoids this overhead entirely.

Q: "How many GP registers does x86-64 have and why does it matter?"
A: 16 (RAX-R15). More registers = fewer memory spills. The jump from x86's 8
   to x86-64's 16 measurably improved performance for register-heavy code.


=============================================================================
SECTION 2: INSTRUCTION PIPELINE
=============================================================================

Classic 5-Stage RISC Pipeline:

    Time -->
    Cycle:   1    2    3    4    5    6    7    8    9
    Instr 1: IF | ID | EX | MEM| WB |
    Instr 2:      IF | ID | EX | MEM| WB |
    Instr 3:           IF | ID | EX | MEM| WB |
    Instr 4:                IF | ID | EX | MEM| WB |
    Instr 5:                     IF | ID | EX | MEM| WB |

    IF=Fetch, ID=Decode, EX=Execute, MEM=Memory, WB=WriteBack
    Without pipeline: 25 cycles.  With: 9 cycles.  Steady state IPC=1.

Modern Out-of-Order Superscalar Pipeline (e.g., Intel Alder Lake):

    +----------+     +----------+     +------------+
    | Fetch    |---->| Decode   |---->| Rename/    |
    | (16B/cyc)|     | (6 uops) |     | Allocate   |
    +----------+     +----------+     +------------+
                                            |
                          +-----------------+------------------+
                          v                 v                  v
                    +-----------+    +-----------+    +-----------+
                    | ALU/FP    |    | ALU/Branch|    | Load/Store|
                    +-----------+    +-----------+    +-----------+
                          +-----------------+------------------+
                                            v
                                     +------------+
                                     | Retire     |
                                     | (in-order) |
                                     +------------+

    - SUPERSCALAR: Multiple execution units, IPC > 1 (typically 3-6).
    - OUT-OF-ORDER: Execute when operands ready, not in program order.
    - SPECULATIVE: Guess branch outcomes, flush on misprediction (~15-20 cyc).


INTERVIEW Q&A #2: Pipeline Hazards
------------------------------------
Q: "What are the three types of pipeline hazards?"
A: 1. DATA: RAW (forwarding), WAR/WAW (register renaming)
   2. CONTROL: Branch changes flow, pipeline may have wrong instrs.
      Misprediction cost: ~15-20 cycles on modern Intel/AMD.
   3. STRUCTURAL: Two instrs need same resource. Solved by duplication.

Q: "Why do branch mispredictions matter in HFT?"
A: ~15-20 cycles wasted per mispredict = ~4-5 ns at 4 GHz. Processing
   market data at millions of packets/sec, a few mispredicts per packet
   = tens of ns -- the difference between getting a fill and missing it.
   Fixes: branchless code (cmov), sorted data, likely/unlikely hints.


=============================================================================
SECTION 3: CLOCK SPEED, IPC, AND THROUGHPUT
=============================================================================

    Performance = IPC * Clock Frequency
    CPU A: 4.0 GHz, IPC=3.5 --> 14.0B instr/sec
    CPU B: 3.0 GHz, IPC=5.0 --> 15.0B instr/sec  (B wins!)

    This is why HFT firms care about MICROARCHITECTURE, not just GHz.


INTERVIEW Q&A #3: Superscalar and IPC
---------------------------------------
Q: "Can IPC exceed 1.0? How?"
A: Yes. Multiple execution units dispatch/retire multiple instrs/cycle.
   Modern x86: IPC 3-6 on integer. Requires: independent instructions,
   no data deps, good branch prediction, no cache misses.

Q: "What limits IPC in practice?"
A: Data dependencies, branch mispredictions, cache misses, limited ILP,
   resource conflicts. In HFT, cache misses and branch mispredictions
   are the primary IPC killers.


=============================================================================
SECTION 4: CACHE LINES AND MEMORY HIERARCHY
=============================================================================

    +-------------------+----------+-----------+
    | Level             | Latency  | Size      |
    +-------------------+----------+-----------+
    | Registers         | <1 ns    | ~1 KB     |
    | L1 Cache          | ~1 ns    | 32-48 KB  |
    | L2 Cache          | ~4 ns    | 256KB-1MB |
    | L3 Cache          | ~10 ns   | 8-64 MB   |
    | DRAM              | ~60-100ns| 16-512 GB |
    +-------------------+----------+-----------+

    Cache Line = 64 bytes (unit of transfer). Sequential access uses
    full lines + enables prefetcher. Random access wastes 87.5% bandwidth.

    FALSE SHARING: Two threads writing different vars on the SAME cache
    line causes MESI bouncing (~40-70 ns vs ~1 ns for local L1).
    Fix: alignas(64) + padding to cache line boundary.


INTERVIEW Q&A #4: Cache Effects in HFT
----------------------------------------
Q: "Explain false sharing and how to detect/fix it."
A: Threads on different cores write to vars sharing a 64B cache line.
   MESI coherence bounces the line between cores: ~1ns --> ~40-70ns.
   Detect: perf c2c on Linux. Fix: alignas(64) + padding.

Q: "Why is sequential access faster than random?"
A: (1) Spatial locality: use all 64B vs 8B/line. (2) HW prefetcher detects
   sequential patterns. (3) TLB coverage: same pages vs TLB misses.
   HFT: arrays > linked lists, flat maps > pointer-chasing.


=============================================================================
SECTION 5: BRANCH PREDICTION
=============================================================================

    Branch Predictor (simplified):
    BHT (history) --> PHT (2-bit counters: 00/01/10/11) --> BTB (targets)

    Modern predictors (TAGE): >97% accuracy. But 3% miss rate still hurts:
    15 cycles/miss * 10M msgs/sec * 1 miss/msg = 37.5 ms/sec = 3.75% loss.

    Branchless alternative:
        // Branchy:  if (x > t) r = a; else r = b;
        // Branchless: r = b + (a-b) * (x > t);   // or CMOV

    Use branchless only when branch is unpredictable (~50/50).
    Predictable branches (>95% one way) are fine -- zero overhead.

=============================================================================
"""

import os
import platform
import subprocess
import sys
import time
import array
import random


# ---------------------------------------------------------------------------
# Demo 1: Read CPU Information (platform-aware)
# ---------------------------------------------------------------------------

def demo_cpu_info():
    """Read CPU details using sysctl (macOS) or /proc/cpuinfo (Linux).
    HFT: Know your hardware -- model determines pipeline, caches, SIMD."""
    print("=" * 70)
    print("DEMO 1: CPU Information")
    print("=" * 70)

    system = platform.system()
    print(f"Platform: {system} ({platform.machine()})")

    if system == "Darwin":
        queries = {
            "CPU Brand":       "machdep.cpu.brand_string",
            "Physical Cores":  "hw.physicalcpu",
            "Logical Cores":   "hw.logicalcpu",
            "L1 I-Cache":      "hw.l1icachesize",
            "L1 D-Cache":      "hw.l1dcachesize",
            "L2 Cache":        "hw.l2cachesize",
            "L3 Cache":        "hw.l3cachesize",
            "Cache Line Size": "hw.cachelinesize",
            "Memory Size":     "hw.memsize",
            "CPU Frequency":   "hw.cpufrequency",
        }
        for label, key in queries.items():
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                value = result.stdout.strip()
                if not value:
                    continue
                if "cache" in key.lower() or "memsize" in key.lower():
                    try:
                        num = int(value)
                        for unit, div in [("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)]:
                            if num >= div:
                                value = f"{num:,} ({num // div} {unit})"; break
                    except ValueError:
                        pass
                if "frequency" in key.lower():
                    try:
                        value = f"{int(value) / 1e9:.2f} GHz"
                    except ValueError:
                        pass
                print(f"  {label:20s}: {value}")
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass
    elif system == "Linux":
        try:
            with open("/proc/cpuinfo") as f:
                fields = {}
                for line in f:
                    if ":" in line:
                        k, _, v = line.partition(":")
                        fields.setdefault(k.strip(), v.strip())
            for key in ["model name", "cpu MHz", "cache size", "cpu cores"]:
                print(f"  {key:20s}: {fields.get(key, 'N/A')}")
        except FileNotFoundError:
            print("  /proc/cpuinfo not available")
    else:
        print(f"  CPU count: {os.cpu_count()}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Measure Instruction Throughput
# ---------------------------------------------------------------------------

def demo_instruction_throughput():
    """Compare throughput of different operations in tight loops.
    HFT: Per-operation cycle costs matter when your latency budget is microseconds."""
    print("=" * 70)
    print("DEMO 2: Instruction Throughput Measurement")
    print("=" * 70)

    iterations = 5_000_000
    print(f"\n  {iterations:,} iterations per operation:\n")

    tests = []

    # Integer addition
    x = 0
    t = time.perf_counter_ns()
    for i in range(iterations):
        x = x + 1
    tests.append(("Integer ADD", time.perf_counter_ns() - t))

    # Integer multiplication
    t = time.perf_counter_ns()
    for i in range(iterations):
        x = 7 * 13
    tests.append(("Integer MUL", time.perf_counter_ns() - t))

    # Float multiplication
    t = time.perf_counter_ns()
    for i in range(iterations):
        x = 3.14159 * 2.71828
    tests.append(("Float MUL", time.perf_counter_ns() - t))

    # Integer division
    t = time.perf_counter_ns()
    for i in range(iterations):
        x = 1000000 // 7
    tests.append(("Integer DIV", time.perf_counter_ns() - t))

    # List append (memory allocation)
    result = []
    t = time.perf_counter_ns()
    for i in range(iterations):
        result.append(i)
    tests.append(("List APPEND", time.perf_counter_ns() - t))
    del result

    for name, ns in tests:
        ops = iterations / (ns / 1e9)
        print(f"  {name:15s}: {ns / 1e6:8.2f} ms  ({ops / 1e6:.1f} M ops/sec)")

    print("\n  NOTE: Python interpreter overhead dominates. In C/C++, ADD=1 cycle,")
    print("  MUL=3-4 cycles, DIV=20-40+ cycles -- these differences are critical.\n")


# ---------------------------------------------------------------------------
# Demo 3: Branch Prediction Impact
# ---------------------------------------------------------------------------

def demo_branch_prediction():
    """Show how branch predictability affects performance.
    Sorted data = predictable branches. Random = mispredictions = pipeline flushes.
    HFT: Branchless code eliminates misprediction penalty entirely."""
    print("=" * 70)
    print("DEMO 3: Branch Prediction Impact")
    print("=" * 70)

    size = 2_000_000
    threshold = 128
    random.seed(42)
    data = [random.randint(0, 255) for _ in range(size)]
    sorted_data = sorted(data)

    # Sorted (predictable branches)
    total = 0
    t = time.perf_counter_ns()
    for val in sorted_data:
        if val >= threshold:
            total += val
    sorted_ns = time.perf_counter_ns() - t

    # Random (unpredictable branches)
    total2 = 0
    t = time.perf_counter_ns()
    for val in data:
        if val >= threshold:
            total2 += val
    random_ns = time.perf_counter_ns() - t

    # Branchless
    total3 = 0
    t = time.perf_counter_ns()
    for val in data:
        total3 += val * (val >= threshold)
    branchless_ns = time.perf_counter_ns() - t

    assert total == total2 == total3

    print(f"\n  Data: {size:,} elements, threshold={threshold}, sum={total:,}")
    print(f"\n  Sorted   (predictable):   {sorted_ns / 1e6:8.2f} ms")
    print(f"  Random   (unpredictable): {random_ns / 1e6:8.2f} ms")
    print(f"  Branchless (no branch):   {branchless_ns / 1e6:8.2f} ms")

    if random_ns > sorted_ns:
        print(f"\n  Random is {random_ns / sorted_ns:.2f}x slower than sorted!")
    print("  In C++, random is typically 2-6x slower. Use CMOV for hot paths.\n")


# ---------------------------------------------------------------------------
# Demo 4: Cache Line Effects on Performance
# ---------------------------------------------------------------------------

def demo_cache_effects():
    """Show how access stride affects throughput via cache line utilization.
    HFT: Order book structures must be array-based for sequential access."""
    print("=" * 70)
    print("DEMO 4: Cache Line Effects")
    print("=" * 70)

    size = 1_000_000
    data = array.array('l', range(size))
    strides = [1, 2, 4, 8, 16, 32, 64, 128]

    print(f"\n  Array: {size:,} longs ({size * 8 / 1024 / 1024:.1f} MB)")
    print(f"  {'Stride':>8s} {'Touched':>10s} {'Time ms':>10s} {'Mops/s':>10s} {'Relative':>10s}")
    print(f"  {'-'*8} {'-'*10} {'-'*10} {'-'*10} {'-'*10}")

    baseline_per_elem = None
    for stride in strides:
        touched = size // stride
        # Warmup
        s = sum(data[i] for i in range(0, size, stride))
        # Measure
        total = 0
        t = time.perf_counter_ns()
        for i in range(0, size, stride):
            total += data[i]
        ns = time.perf_counter_ns() - t

        ns_per = ns / touched
        if baseline_per_elem is None:
            baseline_per_elem = ns_per
        relative = ns_per / baseline_per_elem
        mops = touched / (ns / 1e9) / 1e6
        print(f"  {stride:>8d} {touched:>10,d} {ns/1e6:>10.2f} {mops:>10.1f} {relative:>9.2f}x")

    print("\n  As stride increases, per-element cost rises because the prefetcher")
    print("  becomes ineffective and each access touches a new cache line.")
    print("  HFT: Arrays >> Linked Lists. SoA >> AoS for partial-field access.\n")


# ---------------------------------------------------------------------------
# Demo 5: Clock Resolution and Timer Overhead
# ---------------------------------------------------------------------------

def demo_timer_resolution():
    """Measure resolution and overhead of Python timing mechanisms.
    HFT: Timer overhead sets the floor for meaningful measurements.
    Use RDTSC in C++ for ~20-cycle overhead."""
    print("=" * 70)
    print("DEMO 5: Clock Resolution and Timer Overhead")
    print("=" * 70)

    clocks = [
        ("time.time()",            time.time),
        ("time.monotonic()",       time.monotonic),
        ("time.perf_counter()",    time.perf_counter),
        ("time.perf_counter_ns()", time.perf_counter_ns),
        ("time.process_time()",    time.process_time),
    ]

    print(f"\n  {'Clock':35s} {'Resolution':>12s} {'Overhead':>10s}")
    print(f"  {'-'*35} {'-'*12} {'-'*10}")

    for name, func in clocks:
        # Resolution: smallest non-zero delta
        res = float('inf')
        for _ in range(1000):
            t1, t2 = func(), func()
            d = t2 - t1
            if d > 0:
                res = min(res, d)
        if isinstance(res, int):
            rs = f"{res} ns"
        elif res < 1e-6:
            rs = f"{res*1e9:.0f} ns"
        elif res < 1e-3:
            rs = f"{res*1e6:.1f} us"
        else:
            rs = f"{res*1e3:.1f} ms"

        # Overhead: average cost of calling the function
        n = 100_000
        st = time.perf_counter_ns()
        for _ in range(n):
            func()
        overhead = (time.perf_counter_ns() - st) / n
        print(f"  {name:35s} {rs:>12s} {overhead:>7.1f} ns")

    # Back-to-back overhead distribution
    samples = sorted(time.perf_counter_ns() - t
                     for t in (time.perf_counter_ns() for _ in range(10000)))
    # Re-measure properly
    samples = []
    for _ in range(10000):
        t1 = time.perf_counter_ns()
        t2 = time.perf_counter_ns()
        samples.append(t2 - t1)
    samples.sort()
    n = len(samples)

    print(f"\n  perf_counter_ns() back-to-back overhead distribution:")
    print(f"    P50={samples[n//2]}ns  P99={samples[int(n*0.99)]}ns  "
          f"P999={samples[int(n*0.999)]}ns  Max={samples[-1]}ns")
    print(f"\n  Rule: don't trust measurements < 10x timer overhead.")

    system = platform.system()
    if system == "Darwin":
        print("  macOS uses mach_absolute_time() (TSC-based), ~41ns on Apple Silicon.")
    elif system == "Linux":
        print("  Linux: RDTSC/RDTSCP with invariant TSC for best resolution.")
    print("  HFT: Use RDTSC directly in C++ (~20 cycles). Never gettimeofday().\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\n" + "*" * 70)
    print("*  DAY 2: CPU ARCHITECTURE PRIMER                                  *")
    print("*  Operating Systems for HFT Interview Preparation                 *")
    print("*" * 70)

    demos = [
        ("CPU Information",        demo_cpu_info),
        ("Instruction Throughput", demo_instruction_throughput),
        ("Branch Prediction",      demo_branch_prediction),
        ("Cache Line Effects",     demo_cache_effects),
        ("Timer Resolution",       demo_timer_resolution),
    ]

    for i, (name, func) in enumerate(demos, 1):
        print(f"\n{'#' * 70}")
        print(f"# Demo {i}/5: {name}")
        print(f"{'#' * 70}\n")
        try:
            func()
        except Exception as e:
            print(f"  [ERROR] {name}: {e}\n")

    print("\n" + "=" * 70)
    print("KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
    1. REGISTERS: Fastest storage (<1ns). 16 GP regs on x86-64. Spilling
       to stack in hot loops = added latency. Know the calling convention.

    2. PIPELINE: 15-20+ stages on modern x86. Branch misprediction flushes
       all stages = 15-20 cycles (4-5 ns). Use branchless code (CMOV) for
       unpredictable branches in the hot path.

    3. IPC: Modern superscalar CPUs achieve IPC 3-6. Performance = IPC *
       Frequency. Profile with 'perf stat' to measure actual IPC.

    4. CACHE LINES: 64 bytes. Sequential access enables prefetching.
       False sharing between cores costs 40-70 ns/access. Fix: alignas(64).

    5. TIMERS: Resolution sets measurement floor. RDTSC in C++ = ~20 cycle
       overhead. Never trust measurements < 10x timer overhead.

    INTERVIEW POWER MOVES:
    - "I'd check IPC and branch-miss rate with perf stat"
    - "Could be false sharing -- perf c2c would confirm"
    - "Branchless code eliminates misprediction penalty"
    - "Array-based for cache locality, SoA over AoS"
    - "RDTSC for timestamps, ~20 cycles vs 200+ for clock_gettime"
    """)
    print("=" * 70)
    print("End of Day 2: CPU Architecture Primer")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Agner Fog, "The Microarchitecture of Intel, AMD, and VIA CPUs" —
#   pipelines, superscalar issue, and branch prediction in depth.
#   https://www.agner.org/optimize/microarchitecture.pdf
# - Ulrich Drepper, "What Every Programmer Should Know About Memory" —
#   cache lines, the cache hierarchy, and their performance effects.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# =============================================================================
