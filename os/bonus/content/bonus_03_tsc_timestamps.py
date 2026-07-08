#!/usr/bin/env python3
"""
Bonus 3: TSC and Hardware Timestamps
======================================

Topics Covered:
    - Time Stamp Counter (TSC): RDTSC/RDTSCP instructions, invariant TSC
    - TSC calibration: converting cycles to nanoseconds
    - TSC synchronization across cores and NUMA nodes
    - Clock sources: clock_gettime, RDTSC, vDSO, HPET, ACPI PM timer
    - vDSO: eliminating syscall overhead for time queries
    - Python clock functions and their underlying implementations

Target Audience: HFT systems engineers (HRT, Jane Street, Jump Trading, Citadel)

=============================================================================
SECTION 1: TIME STAMP COUNTER (TSC)
=============================================================================

The TSC is a 64-bit register in every x86 CPU that counts processor cycles
(or a fixed-frequency reference) since reset. It is the fastest and most
precise time source available on modern hardware.

    RDTSC Instruction Execution:
    +-----------+
    |  User     |    RDTSC        +------------------+
    |  Code     | --------------> |  TSC Register    |
    |           | <-------------- |  (64-bit counter)|
    |  EAX:EDX  |   ~20-25 cyc   +------------------+
    +-----------+                        |
         |                               | increments every
         v                               | reference cycle
    Timestamp in                         v
    (EDX:EAX)                   Crystal Oscillator
    = cycle count                  (100 MHz ref)

    RDTSC vs RDTSCP:
    +----------+------------------+-----------------------------------+
    | Instr    | Serialization    | Notes                             |
    +----------+------------------+-----------------------------------+
    | RDTSC    | None             | May be reordered by CPU.          |
    |          |                  | Fast but imprecise boundaries.    |
    +----------+------------------+-----------------------------------+
    | RDTSCP   | Partial (waits   | Reads IA32_TSC_AUX (core ID).    |
    |          | for prior instrs)| Use for end-timestamp.            |
    +----------+------------------+-----------------------------------+
    | LFENCE + | Full before      | LFENCE serializes prior loads.    |
    | RDTSC    |                  | Use for start-timestamp.          |
    +----------+------------------+-----------------------------------+

    Typical measurement pattern in C/C++:
        LFENCE; RDTSC      -> start (prevents reordering before)
        ... code ...
        RDTSCP             -> end   (waits for prior instructions)
        LFENCE             ->       (prevents later reorder into region)


TSC Variants:
    - Non-invariant TSC (old): frequency changes with CPU P-states/C-states.
      Useless for wall-clock timing. Check: CPUID.80000007H:EDX[8].
    - Invariant TSC (modern): runs at constant rate regardless of power state.
      Ticks at the CPU's base frequency (not turbo). Required for HFT.
    - Constant TSC: invariant + nonstop in deep sleep. Ideal.

    Check on Linux:
        $ grep -E 'constant_tsc|nonstop_tsc' /proc/cpuinfo
        flags: ... constant_tsc nonstop_tsc tsc_known_freq ...


=============================================================================
SECTION 2: TSC CALIBRATION
=============================================================================

TSC ticks are cycle counts, not time units. To convert to nanoseconds:

    nanoseconds = (tsc_end - tsc_start) * (1e9 / tsc_frequency_hz)

    Calibration methods:
    +-----------------------------+----------+---------------------------+
    | Method                      | Accuracy | How                       |
    +-----------------------------+----------+---------------------------+
    | /proc/cpuinfo model name    | ~1%      | Parse MHz from string     |
    | calibrate_tsc kernel msg    | ~0.01%   | dmesg | grep tsc          |
    | PIT/HPET calibration        | ~0.001%  | Kernel uses at boot       |
    | CPUID leaf 0x15             | Exact    | Numerator/denominator     |
    +-----------------------------+----------+---------------------------+

    CPUID 0x15 (Time Stamp Counter / Core Crystal Clock):
        EAX = denominator
        EBX = numerator
        ECX = crystal frequency (Hz)
        TSC_freq = ECX * EBX / EAX

    Example (Intel i9-13900K):
        Crystal = 38.4 MHz, ratio = 260/2
        TSC_freq = 38,400,000 * 260 / 2 = 4,992,000,000 Hz (~5 GHz)


=============================================================================
SECTION 3: CLOCK SOURCE HIERARCHY AND COMPARISON
=============================================================================

    Clock Source Latency Comparison (approximate):
    +-------------------------+----------+----------+--------------------+
    | Source                  | Latency  | Accuracy | Mechanism          |
    +-------------------------+----------+----------+--------------------+
    | RDTSC/RDTSCP            | ~7-25 ns | Sub-ns   | Register read      |
    | clock_gettime (vDSO)    | ~15-25ns | ~1 ns    | Userspace, no      |
    |   CLOCK_MONOTONIC_RAW   |          |          | syscall via vDSO   |
    | clock_gettime (syscall) | ~50-80ns | ~1 ns    | Kernel entry/exit  |
    | gettimeofday()          | ~15-25ns | ~1 us    | vDSO, legacy       |
    | HPET                    | ~500+ns  | ~100 ns  | MMIO register read |
    | ACPI PM Timer           | ~300+ns  | ~280 ns  | I/O port read      |
    +-------------------------+----------+----------+--------------------+

    HFT RULE: RDTSC or vDSO-backed clock_gettime ONLY in the hot path.
              HPET/ACPI PM timers are 10-50x too slow.

    vDSO (virtual Dynamic Shared Object):
    +-------------------------------------------------------------------+
    |                        USER SPACE                                  |
    |  Application                                                      |
    |     |                                                              |
    |     | clock_gettime()                                              |
    |     v                                                              |
    |  +--------------------+     +-------------------------------+     |
    |  | C Library (glibc)  | --> | vDSO page (mapped by kernel)  |     |
    |  |  wrapper function  |     |  __vdso_clock_gettime()        |     |
    |  +--------------------+     |  Reads TSC + kernel time data  |     |
    |                             |  NO SYSCALL (no ring transition)|     |
    |                             +-------------------------------+     |
    +-------------------------------------------------------------------+
    |                        KERNEL SPACE                                |
    |  Kernel updates vDSO time data periodically (every tick)          |
    |  via vsyscall/vvar pages mapped read-only into userspace          |
    +-------------------------------------------------------------------+

    Without vDSO, clock_gettime would require:
        User -> SYSCALL -> Kernel -> read TSC -> return -> User
        Cost: ~50-80 ns (mode switch overhead)

    With vDSO:
        User -> vDSO function -> read TSC + vvar data -> User
        Cost: ~15-25 ns (no mode switch)

    Why not gettimeofday()?
        - Returns microsecond resolution (struct timeval)
        - Subject to NTP adjustments (clock can jump)
        - For HFT, use CLOCK_MONOTONIC_RAW (no NTP adjustment)


=============================================================================
SECTION 4: TSC SYNCHRONIZATION ACROSS CORES
=============================================================================

    Multi-Socket / NUMA TSC Challenge:
    +------------------+          +------------------+
    |  Socket 0        |          |  Socket 1        |
    |  +------+------+ |          | +------+------+  |
    |  |Core 0|Core 1| |          | |Core 4|Core 5|  |
    |  |TSC=N |TSC=N | | <--??--> | |TSC=M |TSC=M |  |
    |  +------+------+ |          | +------+------+  |
    |  |Core 2|Core 3| |          | |Core 6|Core 7|  |
    |  |TSC=N |TSC=N | |          | |TSC=M |TSC=M |  |
    |  +------+------+ |          | +------+------+  |
    +------------------+          +------------------+

    Within a socket: TSC is synchronized (shared clock domain).
    Across sockets: TSC MAY drift unless hardware sync exists.

    Problem: Thread on Core 0 timestamps event, thread on Core 4
    reads TSC -- timestamps may not be comparable!

    Solutions:
    1. Hardware TSC sync (modern Intel/AMD): synchronize at reset,
       use invariant TSC. Check: constant_tsc + nonstop_tsc flags.
    2. Kernel TSC offset correction: Linux adjusts per-CPU TSC offsets.
    3. Pin HFT threads to one socket (avoid cross-socket TSC reads).
    4. Use RDTSCP which returns IA32_TSC_AUX (processor ID) so you
       can detect cross-core migration and correct.


INTERVIEW Q&A:
=============================================================================

Q1: "How do you get nanosecond-precision timestamps in an HFT system?"
A1: Use RDTSC with calibration for lowest overhead (~20 cycles, ~7 ns).
    Read the TSC register directly, multiply by a pre-calibrated
    nanoseconds-per-cycle factor. Alternatively, use clock_gettime with
    CLOCK_MONOTONIC_RAW via vDSO (~20 ns). Never use gettimeofday() --
    it has only microsecond resolution and is subject to NTP adjustments.

Q2: "What is the overhead of different clock sources?"
A2: RDTSC/RDTSCP: ~7-25 ns (register read, no syscall).
    clock_gettime via vDSO: ~15-25 ns (userspace, reads TSC + vvar data).
    clock_gettime via syscall: ~50-80 ns (kernel mode switch).
    HPET: ~500+ ns (MMIO read to hardware timer).
    ACPI PM Timer: ~300+ ns (I/O port read).
    For HFT, only RDTSC or vDSO-backed clock_gettime are acceptable.

Q3: "How do you handle TSC synchronization across NUMA nodes?"
A3: Modern Intel/AMD CPUs with invariant TSC (constant_tsc flag) synchronize
    TSCs across cores at reset. For multi-socket systems, verify nonstop_tsc
    is present. Use RDTSCP to read the processor ID (IA32_TSC_AUX) to detect
    core migration. Best practice: pin critical threads to a single socket
    to avoid cross-socket TSC discrepancies entirely. The kernel also applies
    per-CPU TSC offset corrections visible in /sys/devices/system/clocksource.

Q4: "Why not just use gettimeofday()?"
A4: Three problems: (1) microsecond resolution -- HFT needs nanoseconds.
    (2) Subject to NTP step/slew adjustments -- time can jump backward.
    (3) Even via vDSO, it returns struct timeval (seconds + microseconds),
    losing precision. Use clock_gettime(CLOCK_MONOTONIC_RAW) for monotonic
    nanosecond timestamps immune to NTP adjustments, or RDTSC for the
    absolute lowest overhead path.


HFT RELEVANCE:
=============================================================================

Every timestamp in an HFT system originates from the TSC -- directly via
RDTSC or indirectly via clock_gettime/vDSO. Understanding TSC behavior is
critical because:

    1. ORDER BOOK TIMESTAMPS: Every market data event (quote, trade) must be
       timestamped with nanosecond precision for sequencing and latency
       measurement. TSC drift between cores can cause out-of-order events.

    2. LATENCY MEASUREMENT: The tick-to-trade latency is measured as
       TSC_order_sent - TSC_market_data_received. Calibration errors
       directly corrupt latency metrics.

    3. REGULATORY: MiFID II requires microsecond timestamp granularity for
       all orders. FINRA CAT requires nanosecond-level clock sync.

    4. CROSS-SYSTEM SYNC: PTP (IEEE 1588) synchronizes clocks across
       machines to ~100 ns. TSC provides the local interpolation between
       PTP corrections.
"""

import time
import platform
import sys
import struct
import os
import ctypes
import statistics
import collections


# ---------------------------------------------------------------------------
# Demo 1: Clock Sources Comparison
# ---------------------------------------------------------------------------

def demo_1_clock_sources():
    """Compare Python clock sources and measure their characteristics.
    Maps to underlying OS clock sources: TSC-backed on Linux, mach_absolute_time
    on macOS. Each has different precision and overhead tradeoffs."""
    print("=" * 70)
    print("DEMO 1: Clock Source Comparison")
    print("=" * 70)

    clocks = [
        ("time.time()",             time.time,             "Wall clock, epoch-based"),
        ("time.monotonic()",        time.monotonic,        "Monotonic, NTP-adjusted rate"),
        ("time.monotonic_ns()",     time.monotonic_ns,     "Monotonic, nanosecond int"),
        ("time.perf_counter()",     time.perf_counter,     "Highest-res, includes sleep"),
        ("time.perf_counter_ns()",  time.perf_counter_ns,  "Highest-res, nanosecond int"),
        ("time.process_time()",     time.process_time,     "CPU time only, no sleep"),
    ]

    # Detect underlying clock info
    print(f"\n  Platform: {platform.system()} {platform.machine()}")
    print(f"  Python:   {sys.version.split()[0]}")

    try:
        info = time.get_clock_info("perf_counter")
        print(f"  perf_counter info: resolution={info.resolution:.0e}s, "
              f"monotonic={info.monotonic}, adjustable={info.adjustable}")
        info_m = time.get_clock_info("monotonic")
        print(f"  monotonic info:    resolution={info_m.resolution:.0e}s, "
              f"monotonic={info_m.monotonic}, adjustable={info_m.adjustable}")
        info_t = time.get_clock_info("time")
        print(f"  time info:         resolution={info_t.resolution:.0e}s, "
              f"monotonic={info_t.monotonic}, adjustable={info_t.adjustable}")
    except Exception:
        pass

    print(f"\n  {'Clock':<25s} {'Resolution':>12s} {'Overhead':>10s}  {'Notes'}")
    print(f"  {'-'*25} {'-'*12} {'-'*10}  {'-'*30}")

    for name, func, notes in clocks:
        # Measure resolution: smallest non-zero delta
        res = float('inf')
        for _ in range(2000):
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

        # Measure call overhead
        n = 100_000
        st = time.perf_counter_ns()
        for _ in range(n):
            func()
        overhead_ns = (time.perf_counter_ns() - st) / n
        print(f"  {name:<25s} {rs:>12s} {overhead_ns:>7.1f} ns  {notes}")

    # Underlying implementation notes
    system = platform.system()
    print()
    if system == "Linux":
        print("  Linux backend: perf_counter uses clock_gettime(CLOCK_MONOTONIC).")
        print("  On modern kernels with invariant TSC, this goes through vDSO")
        print("  and ultimately reads the TSC register -- no syscall overhead.")
    elif system == "Darwin":
        print("  macOS backend: perf_counter uses mach_absolute_time().")
        print("  On Apple Silicon, this reads CNTVCT_EL0 (ARM generic timer).")
        print("  On Intel Macs, it reads the TSC via a Mach trap.")
    print("  HFT: In C++, use RDTSC directly for ~7-25 ns. Python adds ~30-80 ns")
    print("  overhead from function call dispatch and object allocation.\n")


# ---------------------------------------------------------------------------
# Demo 2: TSC Concept Demonstration
# ---------------------------------------------------------------------------

def demo_2_tsc_concept():
    """Demonstrate the TSC concept. On Linux x86, attempt to read TSC via
    ctypes. On other platforms, simulate the concept using perf_counter_ns
    as a proxy for cycle-level timing."""
    print("=" * 70)
    print("DEMO 2: TSC Concept -- Cycle Counter")
    print("=" * 70)

    system = platform.system()
    machine = platform.machine()

    # Attempt real TSC read on Linux x86_64
    tsc_available = False
    if system == "Linux" and machine in ("x86_64", "AMD64"):
        print("\n  Attempting to read TSC via inline assembly (ctypes)...")
        try:
            # Use ctypes to call a small machine-code snippet for RDTSC
            # RDTSC: 0F 31 -> EDX:EAX
            # We wrap it in a function: push rbx; rdtsc; shl rdx,32;
            #   or rax,rdx; pop rbx; ret
            code = (
                b"\x53"                     # push rbx
                b"\x0f\x31"                 # rdtsc
                b"\x48\xc1\xe2\x20"         # shl rdx, 32
                b"\x48\x09\xd0"             # or rax, rdx
                b"\x5b"                     # pop rbx
                b"\xc3"                     # ret
            )
            # Allocate executable memory
            libc = ctypes.CDLL("libc.so.6", use_errno=True)
            PROT_READ = 0x1
            PROT_WRITE = 0x2
            PROT_EXEC = 0x4
            MAP_PRIVATE = 0x02
            MAP_ANONYMOUS = 0x20

            mmap_func = libc.mmap
            mmap_func.restype = ctypes.c_void_p
            mmap_func.argtypes = [
                ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_long
            ]

            page_size = 4096
            mem = mmap_func(
                None, page_size,
                PROT_READ | PROT_WRITE | PROT_EXEC,
                MAP_PRIVATE | MAP_ANONYMOUS, -1, 0
            )

            if mem and mem != ctypes.c_void_p(-1).value:
                ctypes.memmove(mem, code, len(code))
                rdtsc = ctypes.CFUNCTYPE(ctypes.c_uint64)(mem)

                # Read TSC multiple times
                readings = []
                for _ in range(10):
                    readings.append(rdtsc())

                print(f"  TSC readings (raw cycle count):")
                for i, val in enumerate(readings):
                    print(f"    [{i}] TSC = {val:>20,d}")

                deltas = [readings[i+1] - readings[i] for i in range(len(readings)-1)]
                print(f"\n  Deltas between consecutive reads:")
                for i, d in enumerate(deltas):
                    print(f"    [{i}->{i+1}] {d:>8,d} cycles")
                print(f"  Mean delta: {statistics.mean(deltas):.0f} cycles")
                print(f"  Min delta:  {min(deltas)} cycles")

                tsc_available = True
                # Cleanup
                libc.munmap(mem, page_size)
        except Exception as e:
            print(f"  Could not read TSC directly: {e}")

    if not tsc_available:
        print(f"\n  Platform: {system}/{machine}")
        print("  Direct TSC read requires Linux x86_64. Simulating concept")
        print("  using perf_counter_ns() as a proxy for cycle-level timing.")

        print(f"\n  Simulated 'cycle counter' readings (perf_counter_ns):")
        readings = []
        for _ in range(10):
            readings.append(time.perf_counter_ns())
        for i, val in enumerate(readings):
            print(f"    [{i}] counter = {val:>20,d} ns")

        deltas = [readings[i+1] - readings[i] for i in range(len(readings)-1)]
        print(f"\n  Deltas between consecutive reads:")
        for i, d in enumerate(deltas):
            print(f"    [{i}->{i+1}] {d:>8,d} ns")
        if deltas:
            print(f"  Mean delta: {statistics.mean(deltas):.0f} ns")
            print(f"  Min delta:  {min(deltas)} ns")

    # Explain the concept
    print(f"\n  TSC Concept Summary:")
    print(f"  - RDTSC reads a 64-bit cycle counter in ~20-25 cycles")
    print(f"  - On a 3 GHz CPU, TSC increments 3,000,000,000 times/sec")
    print(f"  - At 3 GHz, 1 cycle = 0.33 ns -- sub-nanosecond resolution")
    print(f"  - The counter never resets (wraps after ~195 years at 3 GHz)")
    print(f"  - RDTSCP also returns the processor ID (IA32_TSC_AUX)")
    print(f"  - HFT: This is the fastest possible timestamp source.\n")


# ---------------------------------------------------------------------------
# Demo 3: TSC Frequency Calibration
# ---------------------------------------------------------------------------

def demo_3_calibration():
    """Calibrate the effective 'tick rate' of perf_counter_ns by measuring
    how many ticks occur in a known wall-clock interval. This mirrors
    the real TSC calibration process where cycles are counted over a
    reference interval from a known-good timer (PIT, HPET, or ACPI PM)."""
    print("=" * 70)
    print("DEMO 3: TSC Frequency Calibration")
    print("=" * 70)

    print("\n  Real TSC calibration process:")
    print("  1. Read TSC start value")
    print("  2. Wait a known interval using a reference timer (PIT/HPET)")
    print("  3. Read TSC end value")
    print("  4. TSC_frequency = (end - start) / known_interval")
    print()
    print("  We simulate this using perf_counter_ns as our 'TSC' and")
    print("  time.sleep + time.monotonic as the reference timer.")

    # Calibrate over multiple intervals for accuracy
    intervals_ms = [10, 50, 100, 200]
    print(f"\n  {'Interval':>10s} {'Ticks':>14s} {'Rate (ticks/s)':>18s} {'Error':>10s}")
    print(f"  {'-'*10} {'-'*14} {'-'*18} {'-'*10}")

    rates = []
    for interval_ms in intervals_ms:
        interval_s = interval_ms / 1000.0
        # Use monotonic as reference
        ref_start = time.monotonic()
        tsc_start = time.perf_counter_ns()
        time.sleep(interval_s)
        tsc_end = time.perf_counter_ns()
        ref_end = time.monotonic()

        ref_elapsed = ref_end - ref_start
        tsc_ticks = tsc_end - tsc_start
        rate = tsc_ticks / ref_elapsed  # ticks per second

        # perf_counter_ns should give ~1e9 ticks/s (nanoseconds)
        expected = 1e9
        error_ppm = abs(rate - expected) / expected * 1e6
        rates.append(rate)

        print(f"  {interval_ms:>8d}ms {tsc_ticks:>14,d} {rate:>18,.0f} {error_ppm:>8.1f}ppm")

    avg_rate = statistics.mean(rates)
    print(f"\n  Average calibrated rate: {avg_rate:,.0f} ticks/second")
    print(f"  Expected (ns counter):   1,000,000,000 ticks/second")
    print(f"  Calibration error:       {abs(avg_rate - 1e9) / 1e9 * 1e6:.1f} ppm")

    # Demonstrate conversion
    print(f"\n  Conversion example:")
    ns_per_tick = 1e9 / avg_rate
    print(f"  Calibrated ns_per_tick = {ns_per_tick:.6f}")
    tsc_a = time.perf_counter_ns()
    # Simulate some work
    total = 0
    for i in range(10000):
        total += i * i
    tsc_b = time.perf_counter_ns()
    raw_ticks = tsc_b - tsc_a
    converted_ns = raw_ticks * ns_per_tick
    print(f"  Work loop: {raw_ticks:,d} ticks = {converted_ns:,.0f} ns "
          f"= {converted_ns/1000:,.1f} us")

    # Real-world calibration notes
    print(f"\n  Real TSC calibration on Linux:")
    print(f"  - Kernel calibrates at boot: dmesg | grep 'tsc.*MHz'")
    print(f"  - CPUID leaf 0x15 gives exact ratio (modern Intel)")
    print(f"  - /sys/devices/system/clocksource/clocksource0/current_clocksource")
    print(f"  - Typical server: TSC freq = base CPU freq (e.g., 2.1 GHz)")
    print(f"  - Calibration accuracy matters: 1 ppm = 1 us drift per second\n")


# ---------------------------------------------------------------------------
# Demo 4: Clock Call Overhead Measurement
# ---------------------------------------------------------------------------

def demo_4_clock_overhead():
    """Measure the overhead of calling each clock function itself.
    This is critical for HFT: you cannot trust measurements shorter than
    10x the timer overhead. Demonstrates the measurement floor concept."""
    print("=" * 70)
    print("DEMO 4: Clock Call Overhead")
    print("=" * 70)

    clocks = [
        ("time.time",            time.time),
        ("time.monotonic",       time.monotonic),
        ("time.monotonic_ns",    time.monotonic_ns),
        ("time.perf_counter",    time.perf_counter),
        ("time.perf_counter_ns", time.perf_counter_ns),
        ("time.process_time",    time.process_time),
    ]

    print(f"\n  Measuring overhead of each clock call (N=100,000 calls)...")
    print(f"  {'Clock':<25s} {'Mean':>8s} {'Median':>8s} {'P99':>8s} {'P999':>8s} {'Min':>8s}")
    print(f"  {'-'*25} {'-'*8} {'-'*8} {'-'*8} {'-'*8} {'-'*8}")

    for name, func in clocks:
        # Warmup
        for _ in range(1000):
            func()

        # Collect back-to-back timing samples
        samples = []
        for _ in range(100_000):
            t1 = time.perf_counter_ns()
            func()
            t2 = time.perf_counter_ns()
            samples.append(t2 - t1)

        samples.sort()
        n = len(samples)
        mean_ns = statistics.mean(samples)
        median_ns = samples[n // 2]
        p99 = samples[int(n * 0.99)]
        p999 = samples[int(n * 0.999)]
        min_ns = samples[0]

        print(f"  {name:<25s} {mean_ns:>6.0f}ns {median_ns:>6d}ns "
              f"{p99:>6d}ns {p999:>6d}ns {min_ns:>6d}ns")

    # Overhead distribution for best clock
    print(f"\n  Detailed overhead distribution for perf_counter_ns():")
    samples = []
    for _ in range(500_000):
        t1 = time.perf_counter_ns()
        t2 = time.perf_counter_ns()
        samples.append(t2 - t1)
    samples.sort()
    n = len(samples)

    # Build histogram
    buckets = collections.Counter()
    for s in samples:
        if s < 50:
            buckets[f"  0-49ns"] += 1
        elif s < 100:
            buckets[f" 50-99ns"] += 1
        elif s < 200:
            buckets[f"100-199ns"] += 1
        elif s < 500:
            buckets[f"200-499ns"] += 1
        else:
            buckets[f"500+ns"] += 1

    print(f"  {'Bucket':<15s} {'Count':>8s} {'Pct':>8s}")
    print(f"  {'-'*15} {'-'*8} {'-'*8}")
    for bucket in sorted(buckets.keys()):
        count = buckets[bucket]
        pct = count / n * 100
        bar = "#" * int(pct / 2)
        print(f"  {bucket:<15s} {count:>8,d} {pct:>6.1f}%  {bar}")

    print(f"\n  Percentiles: P50={samples[n//2]}ns  P99={samples[int(n*0.99)]}ns  "
          f"P999={samples[int(n*0.999)]}ns  Max={samples[-1]}ns")

    print(f"\n  Measurement floor rule:")
    floor_ns = samples[int(n * 0.99)]
    print(f"  - Clock P99 overhead: {floor_ns} ns")
    print(f"  - Minimum trustworthy measurement: {floor_ns * 10} ns ({floor_ns * 10 / 1000:.1f} us)")
    print(f"  - For shorter intervals, use loop averaging or RDTSC in C++")
    print(f"  - HFT: RDTSC overhead is ~7-25 ns, measurement floor ~100 ns\n")


# ---------------------------------------------------------------------------
# Demo 5: HFT Event Timestamp Logger
# ---------------------------------------------------------------------------

def demo_5_hft_timestamps():
    """Build a low-overhead event logger mimicking HFT timestamp capture.
    Demonstrates circular buffer design, pre-allocated storage, and
    event sequencing -- patterns used in real trading systems."""
    print("=" * 70)
    print("DEMO 5: HFT Event Timestamp Logger")
    print("=" * 70)

    class EventLogger:
        """Fixed-size circular buffer event logger with pre-allocated storage.

        Design principles from real HFT systems:
        - Pre-allocate all memory (no malloc in hot path)
        - Circular buffer avoids growing/shifting
        - Store raw timestamps, convert later (offline)
        - Sequential writes for cache friendliness
        """

        # Event type constants
        MARKET_DATA_RECV = 0
        SIGNAL_GENERATED = 1
        ORDER_CREATED    = 2
        ORDER_SENT       = 3
        ACK_RECEIVED     = 4

        EVENT_NAMES = {
            0: "MKT_DATA_RECV",
            1: "SIGNAL_GEN",
            2: "ORDER_CREATE",
            3: "ORDER_SENT",
            4: "ACK_RECV",
        }

        def __init__(self, capacity):
            """Pre-allocate circular buffer."""
            self.capacity = capacity
            # Pre-allocate arrays (in C++, these would be cache-aligned)
            self.timestamps = [0] * capacity    # nanosecond timestamps
            self.event_types = [0] * capacity   # event type codes
            self.sequence_nums = [0] * capacity # monotonic sequence
            self.data = [0] * capacity          # associated data (order_id, etc.)
            self.write_pos = 0
            self.count = 0
            self.seq_counter = 0

        def log_event(self, event_type, data=0):
            """Log an event with minimal overhead.
            In a real system, this would be a single RDTSC + 3 store instructions."""
            ts = time.perf_counter_ns()
            pos = self.write_pos
            self.timestamps[pos] = ts
            self.event_types[pos] = event_type
            self.sequence_nums[pos] = self.seq_counter
            self.data[pos] = data
            self.write_pos = (pos + 1) % self.capacity
            self.seq_counter += 1
            if self.count < self.capacity:
                self.count += 1

        def get_events(self, last_n=None):
            """Retrieve events in chronological order."""
            if last_n is None:
                last_n = self.count
            last_n = min(last_n, self.count)
            events = []
            if self.count < self.capacity:
                start = max(0, self.count - last_n)
                for i in range(start, self.count):
                    events.append((
                        self.timestamps[i],
                        self.event_types[i],
                        self.sequence_nums[i],
                        self.data[i],
                    ))
            else:
                start = (self.write_pos - last_n) % self.capacity
                for j in range(last_n):
                    i = (start + j) % self.capacity
                    events.append((
                        self.timestamps[i],
                        self.event_types[i],
                        self.sequence_nums[i],
                        self.data[i],
                    ))
            return events

    # Create logger
    logger = EventLogger(capacity=1024)

    print(f"\n  Event logger: capacity={logger.capacity} events, "
          f"pre-allocated, circular buffer")

    # Simulate HFT event flow: market data -> signal -> order -> send -> ack
    print(f"\n  Simulating trading event flows...")
    num_trades = 5
    for trade_id in range(num_trades):
        # Market data received
        logger.log_event(EventLogger.MARKET_DATA_RECV, trade_id)
        # Simulate signal computation
        total = 0
        for x in range(100):
            total += x
        logger.log_event(EventLogger.SIGNAL_GENERATED, trade_id)
        # Order creation
        logger.log_event(EventLogger.ORDER_CREATED, trade_id)
        # Order sent to exchange
        logger.log_event(EventLogger.ORDER_SENT, trade_id)
        # Simulate network round-trip
        for x in range(500):
            total += x
        logger.log_event(EventLogger.ACK_RECEIVED, trade_id)

    # Display events
    events = logger.get_events()
    print(f"\n  {'Seq':>5s} {'Event':<16s} {'Timestamp (ns)':>20s} "
          f"{'Delta (ns)':>12s} {'TradeID':>8s}")
    print(f"  {'-'*5} {'-'*16} {'-'*20} {'-'*12} {'-'*8}")

    prev_ts = None
    for ts, etype, seq, data in events:
        delta = ts - prev_ts if prev_ts is not None else 0
        ename = EventLogger.EVENT_NAMES.get(etype, f"UNKNOWN({etype})")
        print(f"  {seq:>5d} {ename:<16s} {ts:>20,d} {delta:>12,d} {data:>8d}")
        prev_ts = ts

    # Measure logging overhead
    print(f"\n  Measuring log_event() overhead...")
    overhead_samples = []
    for _ in range(50_000):
        t1 = time.perf_counter_ns()
        logger.log_event(EventLogger.MARKET_DATA_RECV, 0)
        t2 = time.perf_counter_ns()
        overhead_samples.append(t2 - t1)
    overhead_samples.sort()
    n = len(overhead_samples)
    print(f"  log_event() overhead: "
          f"P50={overhead_samples[n//2]}ns  "
          f"P99={overhead_samples[int(n*0.99)]}ns  "
          f"P999={overhead_samples[int(n*0.999)]}ns")

    # Compute per-trade latencies
    print(f"\n  Per-trade latency breakdown (from events):")
    trade_events = {}
    for ts, etype, seq, data in events:
        trade_id = data
        if trade_id not in trade_events:
            trade_events[trade_id] = {}
        trade_events[trade_id][etype] = ts

    print(f"  {'Trade':>6s} {'Signal':>10s} {'Create':>10s} {'Send':>10s} "
          f"{'RTT':>10s} {'Total':>10s}")
    print(f"  {'-'*6} {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*10}")

    for tid in sorted(trade_events.keys()):
        te = trade_events[tid]
        if len(te) < 5:
            continue
        signal_ns = te[1] - te[0]
        create_ns = te[2] - te[1]
        send_ns = te[3] - te[2]
        rtt_ns = te[4] - te[3]
        total_ns = te[4] - te[0]
        print(f"  {tid:>6d} {signal_ns:>8d}ns {create_ns:>8d}ns "
              f"{send_ns:>8d}ns {rtt_ns:>8d}ns {total_ns:>8d}ns")

    print(f"\n  Design notes for production HFT loggers:")
    print(f"  - Use RDTSC directly: ~7 ns overhead vs ~30-80 ns for Python")
    print(f"  - Pre-allocate fixed arrays, never malloc in hot path")
    print(f"  - Circular buffer: O(1) write, no reallocation")
    print(f"  - Store raw TSC ticks, convert to wall-clock offline")
    print(f"  - Use memory-mapped file for persistence without syscalls")
    print(f"  - Align event struct to cache line (64 bytes) to avoid splits\n")


# ---------------------------------------------------------------------------
# Takeaways
# ---------------------------------------------------------------------------

def print_takeaways():
    """Print key takeaways for HFT interviews."""
    print("=" * 70)
    print("KEY TAKEAWAYS FOR HFT INTERVIEWS")
    print("=" * 70)
    print("""
    1. TSC IS THE FASTEST CLOCK: RDTSC reads a 64-bit cycle counter in
       ~20-25 cycles (~7-8 ns at 3 GHz). No syscall, no kernel transition.
       This is the gold standard for HFT timestamping.

    2. CALIBRATION IS ESSENTIAL: Raw TSC ticks mean nothing without
       calibration. Convert via ns = ticks * (1e9 / tsc_freq). Calibrate
       at boot using a reference timer. 1 ppm error = 1 us drift/second.

    3. VDSO ELIMINATES SYSCALL OVERHEAD: clock_gettime via vDSO reads
       TSC in userspace (~15-25 ns). Without vDSO, it costs ~50-80 ns
       due to kernel mode switch. Always verify vDSO is active.

    4. TSC SYNC MATTERS FOR MULTI-CORE: Within a socket, TSCs are synced.
       Across sockets, verify constant_tsc + nonstop_tsc flags. Pin
       critical threads to one socket. Use RDTSCP for core ID detection.

    5. NEVER USE SLOW CLOCKS IN HOT PATH: HPET (~500+ ns) and ACPI PM
       timer (~300+ ns) are 10-50x slower than RDTSC. Never use
       gettimeofday() -- microsecond resolution, NTP-adjustable.

    INTERVIEW POWER MOVES:
    - "I'd use RDTSCP for the end timestamp and LFENCE+RDTSC for start"
    - "TSC frequency comes from CPUID leaf 0x15 on modern Intel"
    - "We pin threads to one socket to avoid cross-NUMA TSC issues"
    - "clock_gettime via vDSO is acceptable -- ~20 ns, no syscall"
    - "We log raw TSC ticks and convert offline to avoid division"
    """)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\n" + "*" * 70)
    print("*  BONUS 3: TSC AND HARDWARE TIMESTAMPS                             *")
    print("*  Operating Systems for HFT Interview Preparation                  *")
    print("*" * 70)

    demos = [
        ("Clock Sources",        demo_1_clock_sources),
        ("TSC Concept",          demo_2_tsc_concept),
        ("TSC Calibration",      demo_3_calibration),
        ("Clock Overhead",       demo_4_clock_overhead),
        ("HFT Event Logger",     demo_5_hft_timestamps),
    ]

    for i, (name, func) in enumerate(demos, 1):
        print(f"\n{'#' * 70}")
        print(f"# Demo {i}/5: {name}")
        print(f"{'#' * 70}\n")
        try:
            func()
        except Exception as e:
            print(f"  [ERROR] {name}: {e}\n")

    print_takeaways()
    print("=" * 70)
    print("End of Bonus 3: TSC and Hardware Timestamps")
    print("=" * 70)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Intel (G. Paoloni), "How to Benchmark Code Execution Times on IA-32 and
#   IA-64" — RDTSC vs RDTSCP, CPUID serialization, out-of-order pitfalls —
#   https://cis.temple.edu/~qzeng/cis3207-spring18/files/ia-32-ia-64-benchmark-code-execution-paper.pdf
# - LWN, "Counting on the time stamp counter" — using the TSC as a kernel
#   clocksource and the stability tests it must pass —
#   https://lwn.net/Articles/209101/
# - Andrey Akinshin, "Time Stamp Counter (TSC)" — invariant TSC, calibration,
#   and cross-core/NUMA synchronization caveats —
#   https://aakinshin.net/vignettes/tsc/
# =============================================================================
