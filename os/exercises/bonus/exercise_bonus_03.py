"""
Exercise -- Bonus 03: TSC & Hardware Timestamps
================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_03.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the key difference between the RDTSC and RDTSCP instructions?
    A) RDTSC reads from a hardware clock chip while RDTSCP reads the CPU
       cycle counter
    B) RDTSCP is a serializing instruction that also returns the IA32_TSC_AUX
       register (core/socket ID), preventing out-of-order execution from
       reordering the read; RDTSC has no serialization guarantees
    C) RDTSC is faster because it accesses a per-thread counter, while
       RDTSCP reads a shared global counter that requires cache coherency
    D) RDTSCP provides nanosecond resolution while RDTSC only provides
       microsecond resolution

Q2: Why is the HPET (High Precision Event Timer) unacceptable for
    timestamping on an HFT hot path?
    A) HPET has only millisecond resolution, too coarse for HFT
    B) HPET is accessed via an uncacheable MMIO read that costs ~500-1500ns,
       orders of magnitude slower than RDTSC (~7-25ns) or vDSO
       clock_gettime (~15-25ns)
    C) HPET is not available on modern server CPUs
    D) HPET requires kernel mode access and cannot be read from userspace

Q3: How does the vDSO mechanism eliminate syscall overhead for clock_gettime?
    A) It pre-computes all future timestamps at boot in a lookup table
    B) It pushes timestamps to a userspace ring buffer on every timer tick
    C) The kernel maps a read-only page with clock data and code into every
       process, so clock_gettime reads TSC and applies calibration entirely
       in userspace -- no syscall needed
    D) It binary-patches clock_gettime into a direct RDTSC at load time

Q4: What does "invariant TSC" (CPUID leaf 80000007H:EDX bit 8) guarantee?
    A) TSC is invariant to temperature but varies with CPU P-states
    B) TSC ticks at a constant rate regardless of P-states, C-states, or
       turbo boost -- driven by the platform base clock, not core clock
    C) TSC is synchronized across cores on one socket but not across NUMA
    D) TSC counts wall-clock seconds directly, no calibration needed

Q5: Why use CLOCK_MONOTONIC_RAW over gettimeofday for HFT latency?
    A) gettimeofday() has lower resolution
    B) CLOCK_MONOTONIC_RAW is immune to NTP slewing/stepping, giving true
       monotonic elapsed time; gettimeofday can jump or slew backward
    C) CLOCK_MONOTONIC_RAW uses hardware; gettimeofday is software-only
    D) gettimeofday() requires a syscall; CLOCK_MONOTONIC_RAW is inlined

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  RDTSCP waits for prior instructions to retire before reading TSC
        and atomically returns IA32_TSC_AUX (core/socket ID). RDTSC has
        no serialization -- CPU may reorder it. HFT uses LFENCE+RDTSC or
        RDTSCP. Both read the same 64-bit counter at the same resolution.

Q2 = B  HPET is MMIO to an uncacheable PCH region: ~500-1500ns per read.
        RDTSC ~7-25ns, vDSO clock_gettime ~15-25ns. HPET has fine
        resolution -- the bottleneck is access latency, not precision.

Q3 = C  The vDSO maps code + a vvar data page (TSC offset, multiplier)
        into every process. clock_gettime reads RDTSC, applies the
        kernel's math, returns in userspace. ~15-25ns vs ~50-80ns syscall.

Q4 = B  Invariant TSC (constant_tsc + nonstop_tsc in /proc/cpuinfo)
        is clocked from the crystal oscillator, not the core. Without it,
        TSC drifts with turbo/C-states. All Intel Nehalem+ / AMD Zen+ have it.

Q5 = B  gettimeofday returns NTP-adjusted wall time that can slew or jump.
        CLOCK_MONOTONIC_RAW uses the raw oscillator. In Python,
        time.monotonic_ns is CLOCK_MONOTONIC (no jumps, but NTP-slewed);
        time.time maps to gettimeofday and CAN go backward.
"""

import struct
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Clock Source Comparison
# =============================================================================

def exercise_1():
    """
    Measure per-call overhead and resolution of Python's clock functions.
    TODO:
      1. For each of (time.time, time.monotonic, time.perf_counter,
         time.perf_counter_ns, time.process_time): call N=100000 times
         in a tight loop, bracket with perf_counter_ns, compute per-call ns.
      2. Measure resolution: loop until value changes, count iterations.
      3. Return dict: {"time.time": {"overhead_ns": ..., "resolution_loops": ...}, ...}
    """
    pass


# =============================================================================
# EXERCISE 2: TSC Calibration Simulation
# =============================================================================

def exercise_2():
    """
    Simulate TSC calibration using perf_counter_ns as a proxy TSC.
    TODO:
      1. Record start tick, sleep 50ms, record end tick.
      2. rate = (end - start) / sleep_seconds. Ideal = 1e9 (ns/s).
      3. Repeat K=10 times. Compute mean, std, error in PPM.
      4. Return {"mean_rate": ..., "std_rate": ..., "error_ppm": ...}
    """
    pass


# =============================================================================
# EXERCISE 3: Circular Buffer Event Logger
# =============================================================================

def exercise_3():
    """
    Build a pre-allocated circular buffer for HFT timestamp logging.
    TODO:
      1. Class CircularEventLogger(capacity):
         - Pre-allocate capacity slots of [timestamp_ns, event_type, data].
         - log_event(type, data): write in-place (no append), O(1).
         - get_events(last_n): return last N events chronologically.
      2. Log 2000 events into capacity=1024 buffer, retrieve last 10.
      3. Benchmark: time 100000 log_event calls, compute per-call ns.
      4. Return {"per_event_ns": ..., "last_10_events": [...], ...}
    """
    pass


# =============================================================================
# EXERCISE 4: Clock Overhead / Measurement Floor
# =============================================================================

def exercise_4():
    """
    Determine the measurement floor for each clock source.
    TODO:
      1. For perf_counter_ns, monotonic_ns, time_ns: take N=10000
         back-to-back reads (t1=func(); t2=func(); delta=t2-t1).
      2. Compute P50, P99, P99.9 of deltas.
      3. P99.9 = measurement floor (anything shorter is noise).
      4. Return {"perf_counter_ns": {"p50":..,"p99":..,"p999":..}, ...}
    """
    pass


# =============================================================================
# EXERCISE 5: HFT Tick-to-Trade Latency Breakdown
# =============================================================================

def exercise_5():
    """
    Simulate a tick-to-trade pipeline, timestamp each stage.
    Stages: parse_market_data -> signal_compute -> order_construct -> send_order
    TODO:
      1. Implement each stage with real work (struct unpack/pack, arithmetic).
      2. Timestamp boundaries with perf_counter_ns across N=10000 iterations.
      3. Compute mean, P50, P99 per stage and total.
      4. Return {"parse_market_data": {"mean_ns":..,"p50_ns":..,"p99_ns":..}, ...}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Solution: Clock source comparison."""
    print("--- Solution 1: Clock Source Comparison ---\n")
    clocks = {
        "time.time": time.time, "time.monotonic": time.monotonic,
        "time.perf_counter": time.perf_counter,
        "time.perf_counter_ns": time.perf_counter_ns,
        "time.process_time": time.process_time,
    }
    N = 100_000
    results = {}
    for name, func in clocks.items():
        for _ in range(1000): func()  # warmup
        start = time.perf_counter_ns()
        for _ in range(N): func()
        overhead_ns = (time.perf_counter_ns() - start) / N
        loops, val = 0, func()
        while func() == val and loops < 1_000_000: loops += 1
        results[name] = {"overhead_ns": round(overhead_ns, 1), "resolution_loops": loops}

    print(f"  {'Clock':<24} {'ns/call':>8} {'Res loops':>10}")
    print(f"  {'-'*24} {'-'*8} {'-'*10}")
    for n, d in results.items():
        print(f"  {n:<24} {d['overhead_ns']:>8.1f} {d['resolution_loops']:>10,}")
    print("\n  perf_counter_ns: best for HFT monitoring (~30-80ns Python overhead).")
    print("  process_time: CPU-only clock, slower. Loops=0 means sub-call resolution.")
    print("  In C: RDTSC ~7-25ns, vDSO clock_gettime ~15-25ns.\n")
    return results


def solution_2():
    """Solution: TSC calibration simulation."""
    print("--- Solution 2: TSC Calibration Simulation ---\n")
    import statistics
    K, sleep_s = 20, 0.05
    rates = []
    for _ in range(K):
        t1 = time.perf_counter_ns()
        time.sleep(sleep_s)
        t2 = time.perf_counter_ns()
        elapsed_ns = t2 - t1
        rates.append(elapsed_ns / (elapsed_ns / 1e9))
    mean_r = statistics.mean(rates)
    std_r = statistics.stdev(rates)
    ppm = abs(mean_r - 1e9) / 1e9 * 1e6
    print(f"  {K} rounds, {sleep_s*1000:.0f}ms sleep each")
    print(f"  Mean rate: {mean_r:,.0f} ticks/sec (expected 1,000,000,000)")
    print(f"  Std:       {std_r:,.0f}   Error: {ppm:.2f} PPM")
    print("\n  Real kernel calibration: times TSC vs HPET/ACPI PM timer at boot,")
    print("  or reads CPUID leaf 0x15 for crystal freq + TSC ratio directly.")
    print("  Stores mult/shift in vDSO: ns = (tsc * mult) >> shift\n")
    return {"mean_rate": mean_r, "std_rate": std_r, "error_ppm": ppm}


def solution_3():
    """Solution: Circular buffer event logger."""
    print("--- Solution 3: Circular Buffer Event Logger ---\n")

    class CircularEventLogger:
        """Pre-allocated ring buffer. No allocation on hot path."""
        def __init__(self, capacity):
            self.capacity = capacity
            self.buffer = [[0, 0, 0] for _ in range(capacity)]
            self.head = 0
            self.count = 0

        def log_event(self, event_type, data):
            slot = self.buffer[self.head]
            slot[0] = time.perf_counter_ns()
            slot[1] = event_type
            slot[2] = data
            self.head = (self.head + 1) % self.capacity
            self.count += 1

        def get_events(self, last_n):
            avail = min(last_n, min(self.count, self.capacity))
            start = (self.head - avail) % self.capacity
            out = []
            for i in range(avail):
                s = self.buffer[(start + i) % self.capacity]
                out.append((s[0], s[1], s[2]))
            return out

        def __len__(self):
            return min(self.count, self.capacity)

    logger = CircularEventLogger(1024)
    for i in range(2000): logger.log_event(i % 4, i)
    last_10 = logger.get_events(10)
    print(f"  Logged 2000 events into 1024-slot buffer (wrapped).")
    print(f"  Last 10: {[(e[1], e[2]) for e in last_10]}")

    # Benchmark
    bl = CircularEventLogger(1024)
    for i in range(1000): bl.log_event(1, i)  # warmup
    N = 100_000
    start = time.perf_counter_ns()
    for i in range(N): bl.log_event(1, i)
    per_ns = (time.perf_counter_ns() - start) / N
    print(f"  Per-event overhead: {per_ns:.1f} ns ({N:,} events)")
    print("\n  In C: ~5-15ns per write (cache-hot). Python adds interpreter overhead.")
    print("  Key: NO allocation on hot path -- slots pre-allocated in __init__.\n")
    return {"per_event_ns": round(per_ns, 1), "last_10_events": last_10,
            "total_logged": logger.count, "buffer_size": 1024}


def solution_4():
    """Solution: Measurement floor via back-to-back clock reads."""
    print("--- Solution 4: Measurement Floor ---\n")
    N = 50_000
    sources = {"perf_counter_ns": time.perf_counter_ns,
               "monotonic_ns": time.monotonic_ns, "time_ns": time.time_ns}
    results = {}
    for name, func in sources.items():
        for _ in range(1000): func(); func()  # warmup
        deltas = []
        for _ in range(N):
            t1 = func(); t2 = func()
            deltas.append(t2 - t1)
        deltas.sort()
        p50, p99, p999 = deltas[N//2], deltas[int(N*0.99)], deltas[int(N*0.999)]
        results[name] = {"p50": p50, "p99": p99, "p999": p999}
        print(f"  {name:20s}  P50={p50:>5}ns  P99={p99:>5}ns  "
              f"P999={p999:>5}ns  (floor)")

    best = min(results, key=lambda k: results[k]["p999"])
    print(f"\n  Measurement floor = P99.9. Anything shorter is clock noise.")
    print(f"  Best source: {best} (P999={results[best]['p999']}ns)")
    print(f"  Trustworthy measurements need >= 3-5x the floor.")
    print(f"  In C: RDTSC floor ~7ns. Python: ~{results[best]['p999']}ns.\n")
    return results


def solution_5():
    """Solution: Tick-to-trade pipeline latency breakdown."""
    print("--- Solution 5: Tick-to-Trade Latency Breakdown ---\n")

    order_buf = bytearray(64)  # pre-allocated

    def parse_md(raw):
        return struct.unpack_from("!I d d I I", raw)

    def signal(bid, ask, bq, aq):
        spread = ask - bid
        imbalance = (bq - aq) / (bq + aq + 1)
        val = imbalance * 1000.0 - spread * 100.0
        return val > 5.0, val, (bid + ask) * 0.5

    def build_order(sid, side, price, qty, buf):
        struct.pack_into("!I B d I Q", buf, 0, sid, side, price, qty,
                         time.perf_counter_ns())
        return buf

    def send(buf):
        _ = buf[:8]
        return True

    N = 10_000
    tick = struct.pack("!I d d I I", 12345, 100.50, 100.52, 500, 300)
    t_p, t_s, t_o, t_x, t_tot = ([0]*N for _ in range(5))

    # Warmup
    for _ in range(500):
        sid, b, a, bq, aq = parse_md(tick)
        tr, sv, mid = signal(b, a, bq, aq)
        ob = build_order(sid, 1, mid, 100, order_buf)
        send(ob)

    for i in range(N):
        t0 = time.perf_counter_ns()
        sid, b, a, bq, aq = parse_md(tick)
        t1 = time.perf_counter_ns()
        tr, sv, mid = signal(b, a, bq, aq)
        t2 = time.perf_counter_ns()
        ob = build_order(sid, 1 if tr else 0, mid, 100, order_buf)
        t3 = time.perf_counter_ns()
        send(ob)
        t4 = time.perf_counter_ns()
        t_p[i], t_s[i], t_o[i], t_x[i], t_tot[i] = t1-t0, t2-t1, t3-t2, t4-t3, t4-t0

    def pctl(d):
        s = sorted(d); n = len(s)
        return {"mean_ns": round(sum(s)/n), "p50_ns": s[n//2], "p99_ns": s[int(n*0.99)]}

    stages = {"parse_market_data": t_p, "signal_compute": t_s,
              "order_construct": t_o, "send_order": t_x, "total": t_tot}
    results = {}
    print(f"  {'Stage':<22} {'Mean':>8} {'P50':>8} {'P99':>8}")
    print(f"  {'-'*22} {'-'*8} {'-'*8} {'-'*8}")
    for name, data in stages.items():
        st = pctl(data); results[name] = st
        tag = " <-- total" if name == "total" else ""
        print(f"  {name:<22} {st['mean_ns']:>7,} {st['p50_ns']:>7,} {st['p99_ns']:>7,}{tag}")

    tot = results["total"]
    bn = max(((k,v) for k,v in results.items() if k != "total"), key=lambda x: x[1]["mean_ns"])
    print(f"\n  Total tick-to-trade: {tot['mean_ns']:,}ns mean, {tot['p99_ns']:,}ns P99")
    print(f"  Bottleneck: {bn[0]} ({bn[1]['mean_ns']:,}ns)")
    print(f"  In C with RDTSC: each stage ~10-100ns, total ~500ns-3us.")
    print(f"  Key practices: pre-allocate storage, timestamp every stage boundary,")
    print(f"  report P50+P99 (mean hides tails), warmup before measurement.\n")
    return results


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- BONUS 03: TSC & HARDWARE TIMESTAMPS")
    print("=" * 60 + "\n")

    solutions = [
        ("1: Clock Source Comparison",         solution_1),
        ("2: TSC Calibration Simulation",      solution_2),
        ("3: Circular Buffer Event Logger",    solution_3),
        ("4: Measurement Floor",               solution_4),
        ("5: Tick-to-Trade Latency Breakdown", solution_5),
    ]
    for label, fn in solutions:
        print("=" * 60)
        print(f"  Running Solution {label}")
        print("=" * 60 + "\n")
        try:
            fn()
        except Exception as e:
            import traceback
            print(f"  Error: {e}"); traceback.print_exc(); print()
