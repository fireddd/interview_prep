"""
Exercise -- Day 16: Low Latency Scheduling
============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_16.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the key trade-off between busy-polling and interrupt-driven I/O
    for low-latency applications?
    A) Busy polling uses less CPU but has higher latency
    B) Busy polling burns CPU cycles spinning but achieves lower and more
       deterministic latency by avoiding interrupt overhead and context
       switches; interrupt-driven I/O is efficient but adds variable latency
    C) Interrupt-driven I/O always has lower latency than busy polling
    D) Busy polling is only possible with specialized NIC hardware

Q2: What does the "nohz_full" kernel boot parameter do, and why is it
    critical for HFT?
    A) It removes all kernel timers from the system
    B) It stops the periodic scheduler tick on specified CPUs when they have
       only one runnable task, eliminating tick interrupts that cause jitter
       on the critical path
    C) It makes all CPUs run without a timer, improving throughput
    D) It replaces hardware timers with software timers for precision

Q3: Why is RCU (Read-Copy-Update) callback offloading important for
    latency-sensitive cores?
    A) RCU callbacks are always latency-free
    B) Without offloading, RCU grace-period callbacks execute on the calling
       CPU during softirq, injecting unpredictable latency spikes into the
       critical thread; rcu_nocbs moves them to dedicated kernel threads on
       housekeeping CPUs
    C) RCU offloading reduces memory usage
    D) RCU callbacks only run during system boot

Q4: Which of the following is the MOST complete CPU isolation stack for an
    HFT trading core on Linux?
    A) nice -20 + SCHED_FIFO
    B) isolcpus + nohz_full + rcu_nocbs + irqaffinity (steer IRQs away) +
       SCHED_FIFO + CPU pinning
    C) taskset + cgroups cpuset
    D) SCHED_DEADLINE + CPU hotplug

Q5: Which of these is NOT a common source of jitter on an isolated CPU?
    A) Timer tick interrupts (scheduler tick)
    B) TLB shootdown IPIs from other cores
    C) L1 cache hits on hot data
    D) Kernel workqueue threads running on the isolated core

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Busy polling (spin-polling) keeps the CPU in a tight loop checking
        for new data, achieving sub-microsecond response times with very low
        variance. The cost is 100% CPU utilization on that core. Interrupt-
        driven I/O lets the CPU sleep and wakes it when data arrives, saving
        power but adding 2-10us of interrupt delivery, context switch, and
        cache warming latency with higher variance. HFT systems dedicate
        entire cores to busy polling on critical paths.

Q2 = B  By default, Linux sends a timer interrupt (HZ=1000 means every 1ms)
        to every CPU for scheduling, timekeeping, and RCU. With nohz_full,
        when a CPU has a single runnable task, the kernel stops sending tick
        interrupts to that CPU entirely. This eliminates a guaranteed 1ms
        interrupt source. The timekeeping duty moves to a housekeeping CPU.
        Without nohz_full, every 1ms the critical thread is interrupted for
        ~1-5us, adding deterministic jitter.

Q3 = B  RCU is used extensively in the Linux kernel for lock-free reads.
        After an RCU update, callbacks must run to free old data. By default,
        these callbacks run on the CPU that registered them, during softirq
        processing. On an isolated core running a latency-critical thread,
        this injects random latency spikes (10-100us+). The rcu_nocbs boot
        parameter moves these callbacks to dedicated rcuo/N kthreads that
        can be pinned to housekeeping cores.

Q4 = B  Full isolation requires a layered approach: isolcpus removes the
        core from the general scheduler domain; nohz_full stops the timer
        tick; rcu_nocbs offloads RCU callbacks; irqaffinity steers hardware
        interrupts to housekeeping cores; SCHED_FIFO prevents preemption by
        normal tasks; and CPU pinning (sched_setaffinity) locks the critical
        thread to the isolated core. Missing any one of these layers leaves
        a jitter source active.

Q5 = C  L1 cache hits are the fastest memory access (~1ns) and do not
        generate any interrupts, stalls, or jitter. They are the ideal case
        for hot-path data access. All other options are genuine jitter
        sources: timer ticks (A) inject periodic interrupts, TLB shootdowns
        (B) cause cross-core IPIs, and kernel workqueue threads (D) can
        preempt or share the core if not properly isolated.
"""

import time
import math
import statistics
import random
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Busy Poll vs Sleep Poll Latency Simulator
# =============================================================================
def busy_vs_sleep_poll(events, poll_interval_us=100):
    """
    TODO: Simulate busy-polling and sleep-polling to compare latency.

    Given a list of event arrival times (in microseconds), simulate two
    approaches for detecting them:

    Busy poll: At each microsecond, check for events. Detection latency = 0
        (events are detected immediately upon arrival).

    Sleep poll: The poller wakes every poll_interval_us microseconds and
        checks for events. Detection latency = time from event arrival to
        next poll wake-up.

    Args:
        events: list of float, event arrival times in microseconds, sorted.
        poll_interval_us: float, interval between sleep-poll wake-ups.

    Returns:
        dict with:
            {"busy_poll": {
                 "latencies_us": list of float,   # detection latency per event
                 "avg_latency_us": float,
                 "max_latency_us": float,
                 "cpu_usage_pct": float},          # always 100.0
             "sleep_poll": {
                 "latencies_us": list of float,
                 "avg_latency_us": float,
                 "max_latency_us": float,
                 "cpu_usage_pct": float}}          # (num_wakeups / total_us) * 100

    Notes:
        - For sleep poll, if an event arrives at t=150 and polls happen at
          t=0, 100, 200, ..., detection latency is 200 - 150 = 50us.
        - cpu_usage_pct for sleep poll: approximate as
          (number_of_polls / simulation_duration_us) * wake_cost_us,
          where wake_cost_us = 5 (assume 5us of CPU per wakeup).

    Example:
        >>> events = [10.0, 55.0, 110.0, 250.0]
        >>> result = busy_vs_sleep_poll(events, poll_interval_us=100)
    """
    pass


# =============================================================================
# EXERCISE 2: Timer Tick Jitter Analyzer
# =============================================================================
def analyze_tick_jitter(timestamps_ns, expected_tick_interval_ns=1_000_000):
    """
    TODO: Analyze a series of timestamps to detect jitter from timer ticks.

    Given a list of measured timestamps (e.g., from a busy-loop reading
    the TSC/clock), find intervals that correlate with the scheduler tick.

    Args:
        timestamps_ns: list of int, nanosecond timestamps from successive
            loop iterations (already sorted ascending).
        expected_tick_interval_ns: int, the expected scheduler tick period
            (default 1ms = 1_000_000 ns for HZ=1000).

    Returns:
        dict with:
            {"intervals_ns": list of int,     # delta between successive timestamps
             "mean_interval_ns": float,
             "stddev_interval_ns": float,
             "tick_aligned_spikes": list of dict,  # intervals likely caused by ticks
                 # Each: {"index": int, "interval_ns": int,
                 #        "tick_multiple": int}  # which tick multiple it's near
             "total_spikes": int,
             "jitter_ratio": float}  # stddev / mean

    Notes:
        - A "tick-aligned spike" is an interval that is within 10% of
          a multiple of expected_tick_interval_ns AND is at least 5x the
          mean interval (i.e., it's an outlier).
        - tick_multiple is the nearest integer multiple
          (round(interval / tick_interval)).
    """
    pass


# =============================================================================
# EXERCISE 3: Isolation Stack Validator
# =============================================================================
def validate_isolation_config(config):
    """
    TODO: Check a kernel/system configuration for all required low-latency
    isolation settings and report what is present vs missing.

    Args:
        config: dict representing the system configuration, with keys:
            "cmdline": str,        # kernel boot command line
            "irq_affinity": str,   # content of /proc/irq/default_smp_affinity
            "sched_policy": str,   # e.g., "SCHED_FIFO", "SCHED_OTHER"
            "cpu_governor": str,   # e.g., "performance", "powersave"
            "transparent_hugepages": str,  # "always", "madvise", "never"
            "isolated_cpus": list of int,  # CPUs the user wants isolated
            "watchdog_cpus": str,  # content of /proc/sys/kernel/watchdog_cpumask

    Returns:
        dict with:
            {"checks": list of dict,  # each check result
                 # {"setting": str, "status": "PASS"|"FAIL"|"WARN",
                 #  "detail": str}
             "total_pass": int,
             "total_fail": int,
             "total_warn": int,
             "isolation_score": float}  # pass / total * 100

    Required checks (FAIL if missing):
        1. "isolcpus=<cpus>" present in cmdline
        2. "nohz_full=<cpus>" present in cmdline
        3. "rcu_nocbs=<cpus>" present in cmdline
        4. sched_policy is "SCHED_FIFO" or "SCHED_DEADLINE"
        5. cpu_governor is "performance"

    Recommended checks (WARN if missing):
        6. "intel_pstate=disable" or "amd_pstate=disable" in cmdline
        7. transparent_hugepages is "never" or "madvise"
        8. irq_affinity does not include isolated CPUs
        9. watchdog is not running on isolated CPUs

    Example:
        >>> config = {"cmdline": "isolcpus=2,3 nohz_full=2,3 rcu_nocbs=2,3",
        ...           "irq_affinity": "0-1", "sched_policy": "SCHED_FIFO",
        ...           "cpu_governor": "performance",
        ...           "transparent_hugepages": "never",
        ...           "isolated_cpus": [2, 3],
        ...           "watchdog_cpus": "0-1"}
        >>> result = validate_isolation_config(config)
    """
    pass


# =============================================================================
# EXERCISE 4: Jitter Budget Calculator
# =============================================================================
def jitter_budget(sources):
    """
    TODO: Compute the total jitter budget from multiple independent sources.

    In HFT systems, total jitter is the sum of worst-case contributions from
    all sources. This function computes per-source and total jitter.

    Args:
        sources: list of dicts, each with:
            {"name": str,
             "typical_ns": float,     # typical (average) jitter in ns
             "worst_case_ns": float,  # worst-case jitter in ns
             "frequency_hz": float}   # how often this source fires per second
                                      # (0 means it can happen at any time)

    Returns:
        dict with:
            {"per_source": list of dict,
                 # {"name": str, "typical_ns": float, "worst_case_ns": float,
                 #  "frequency_hz": float,
                 #  "worst_per_sec_ns": float}  # worst_case * min(freq, 1)
             "total_typical_ns": float,   # sum of all typical
             "total_worst_case_ns": float, # sum of all worst_case
             "total_typical_us": float,
             "total_worst_case_us": float,
             "budget_ok": bool}  # True if total_worst_case < 10_000 ns (10us)

    Notes:
        - For sources with frequency_hz > 0, worst_per_sec_ns =
          worst_case_ns * frequency_hz (total ns of jitter per second).
        - For sources with frequency_hz == 0 (sporadic), worst_per_sec_ns =
          worst_case_ns (assume at least one occurrence per second).
        - budget_ok threshold is 10us (10,000 ns) -- a typical HFT target
          for maximum single-event jitter.

    Example:
        >>> sources = [
        ...     {"name": "timer_tick", "typical_ns": 1000, "worst_case_ns": 5000,
        ...      "frequency_hz": 1000},
        ...     {"name": "tlb_shootdown", "typical_ns": 500, "worst_case_ns": 15000,
        ...      "frequency_hz": 0},
        ... ]
        >>> result = jitter_budget(sources)
    """
    pass


# =============================================================================
# EXERCISE 5: Latency Distribution Analyzer
# =============================================================================
def latency_distribution(samples_ns):
    """
    TODO: Compute a detailed latency distribution from raw samples.

    Args:
        samples_ns: list of int or float, latency samples in nanoseconds.

    Returns:
        dict with:
            {"count": int,
             "min_ns": float,
             "max_ns": float,
             "mean_ns": float,
             "median_ns": float,       # p50
             "stddev_ns": float,
             "p50_ns": float,
             "p90_ns": float,
             "p95_ns": float,
             "p99_ns": float,
             "p999_ns": float,         # 99.9th percentile
             "p9999_ns": float,        # 99.99th percentile
             "tail_ratio": float,      # p99 / p50
             "histogram": list of (str, int)}
                 # Buckets: "<1us", "1-2us", "2-5us", "5-10us",
                 #          "10-50us", "50-100us", "100us-1ms", ">1ms"

    Notes:
        - To compute the k-th percentile: sort the samples, take the value
          at index int(k/100 * (n-1)).
        - tail_ratio shows how much worse the tail is than the median.
          For HFT, a ratio > 10x is concerning.
        - Convert ns to us for histogram bucket boundaries:
          1us = 1000ns, 1ms = 1_000_000ns.

    Example:
        >>> samples = [100, 200, 150, 5000, 300, 120, 180, 90000]
        >>> result = latency_distribution(samples)
        >>> result["p99_ns"]
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_busy_vs_sleep_poll(events, poll_interval_us=100):
    """Solution: Compare busy-poll vs sleep-poll latency."""
    if not events:
        empty = {"latencies_us": [], "avg_latency_us": 0, "max_latency_us": 0,
                 "cpu_usage_pct": 0}
        return {"busy_poll": empty, "sleep_poll": empty}

    sim_end = max(events) + poll_interval_us

    # Busy poll: instant detection
    busy_latencies = [0.0] * len(events)

    # Sleep poll: detection at next poll boundary
    sleep_latencies = []
    for t in events:
        next_poll = math.ceil(t / poll_interval_us) * poll_interval_us
        if next_poll == t and t > 0:
            # Event arrives exactly at poll time -- detected immediately
            sleep_latencies.append(0.0)
        elif next_poll == t and t == 0:
            sleep_latencies.append(0.0)
        else:
            sleep_latencies.append(next_poll - t)

    num_polls = int(sim_end / poll_interval_us) + 1
    wake_cost_us = 5.0
    cpu_pct = (num_polls * wake_cost_us / sim_end) * 100 if sim_end > 0 else 0

    busy_result = {
        "latencies_us": busy_latencies,
        "avg_latency_us": 0.0,
        "max_latency_us": 0.0,
        "cpu_usage_pct": 100.0,
    }
    sleep_result = {
        "latencies_us": sleep_latencies,
        "avg_latency_us": round(sum(sleep_latencies) / len(sleep_latencies), 2),
        "max_latency_us": round(max(sleep_latencies), 2),
        "cpu_usage_pct": round(cpu_pct, 2),
    }

    result = {"busy_poll": busy_result, "sleep_poll": sleep_result}

    print("  Busy Poll vs Sleep Poll Comparison:")
    print(f"    Events: {len(events)}, Poll interval: {poll_interval_us} us")
    print(f"    Busy poll:  avg={busy_result['avg_latency_us']:.1f} us, "
          f"max={busy_result['max_latency_us']:.1f} us, "
          f"CPU={busy_result['cpu_usage_pct']:.0f}%")
    print(f"    Sleep poll: avg={sleep_result['avg_latency_us']:.1f} us, "
          f"max={sleep_result['max_latency_us']:.1f} us, "
          f"CPU={sleep_result['cpu_usage_pct']:.1f}%")
    print(f"    Sleep poll per-event latencies: "
          f"{[round(l, 1) for l in sleep_latencies]}")
    return result


def solution_analyze_tick_jitter(timestamps_ns, expected_tick_interval_ns=1_000_000):
    """Solution: Detect tick-related jitter from timestamps."""
    if len(timestamps_ns) < 2:
        return {"intervals_ns": [], "mean_interval_ns": 0,
                "stddev_interval_ns": 0, "tick_aligned_spikes": [],
                "total_spikes": 0, "jitter_ratio": 0}

    intervals = [timestamps_ns[i+1] - timestamps_ns[i]
                 for i in range(len(timestamps_ns) - 1)]

    mean_iv = statistics.mean(intervals)
    stddev_iv = statistics.stdev(intervals) if len(intervals) > 1 else 0.0

    tick_spikes = []
    for i, iv in enumerate(intervals):
        if iv < mean_iv * 5:
            continue
        # Check if near a multiple of the tick interval
        multiple = round(iv / expected_tick_interval_ns)
        if multiple < 1:
            continue
        expected = multiple * expected_tick_interval_ns
        tolerance = 0.10 * expected
        if abs(iv - expected) <= tolerance:
            tick_spikes.append({
                "index": i,
                "interval_ns": iv,
                "tick_multiple": multiple,
            })

    jitter_ratio = stddev_iv / mean_iv if mean_iv > 0 else 0.0

    result = {
        "intervals_ns": intervals,
        "mean_interval_ns": round(mean_iv, 2),
        "stddev_interval_ns": round(stddev_iv, 2),
        "tick_aligned_spikes": tick_spikes,
        "total_spikes": len(tick_spikes),
        "jitter_ratio": round(jitter_ratio, 4),
    }

    print("  Timer Tick Jitter Analysis:")
    print(f"    Samples: {len(timestamps_ns)}, Intervals: {len(intervals)}")
    print(f"    Mean interval: {mean_iv:,.0f} ns ({mean_iv/1000:.1f} us)")
    print(f"    Stddev: {stddev_iv:,.0f} ns")
    print(f"    Jitter ratio (stddev/mean): {jitter_ratio:.4f}")
    print(f"    Tick-aligned spikes detected: {len(tick_spikes)}")
    for spike in tick_spikes[:5]:
        print(f"      index={spike['index']}: {spike['interval_ns']:,} ns "
              f"(~{spike['tick_multiple']}x tick)")
    return result


def solution_validate_isolation_config(config):
    """Solution: Validate low-latency kernel isolation configuration."""
    checks = []
    cmdline = config.get("cmdline", "")
    iso_cpus = config.get("isolated_cpus", [])
    iso_str = ",".join(str(c) for c in iso_cpus)

    # --- Required checks (FAIL if missing) ---

    # 1. isolcpus
    if "isolcpus=" in cmdline:
        checks.append({"setting": "isolcpus", "status": "PASS",
                        "detail": f"isolcpus found in cmdline"})
    else:
        checks.append({"setting": "isolcpus", "status": "FAIL",
                        "detail": f"isolcpus= not in kernel cmdline"})

    # 2. nohz_full
    if "nohz_full=" in cmdline:
        checks.append({"setting": "nohz_full", "status": "PASS",
                        "detail": "nohz_full found in cmdline"})
    else:
        checks.append({"setting": "nohz_full", "status": "FAIL",
                        "detail": "nohz_full= not in kernel cmdline (tick jitter!)"})

    # 3. rcu_nocbs
    if "rcu_nocbs=" in cmdline:
        checks.append({"setting": "rcu_nocbs", "status": "PASS",
                        "detail": "rcu_nocbs found in cmdline"})
    else:
        checks.append({"setting": "rcu_nocbs", "status": "FAIL",
                        "detail": "rcu_nocbs= not in cmdline (RCU callback jitter!)"})

    # 4. Scheduler policy
    policy = config.get("sched_policy", "")
    if policy in ("SCHED_FIFO", "SCHED_DEADLINE"):
        checks.append({"setting": "sched_policy", "status": "PASS",
                        "detail": f"Using {policy}"})
    else:
        checks.append({"setting": "sched_policy", "status": "FAIL",
                        "detail": f"Using {policy} -- need SCHED_FIFO or SCHED_DEADLINE"})

    # 5. CPU governor
    governor = config.get("cpu_governor", "")
    if governor == "performance":
        checks.append({"setting": "cpu_governor", "status": "PASS",
                        "detail": "Governor set to performance"})
    else:
        checks.append({"setting": "cpu_governor", "status": "FAIL",
                        "detail": f"Governor is '{governor}' -- frequency scaling adds jitter"})

    # --- Recommended checks (WARN if missing) ---

    # 6. pstate disable
    if "intel_pstate=disable" in cmdline or "amd_pstate=disable" in cmdline:
        checks.append({"setting": "pstate_disable", "status": "PASS",
                        "detail": "P-state driver disabled"})
    else:
        checks.append({"setting": "pstate_disable", "status": "WARN",
                        "detail": "P-state driver not explicitly disabled in cmdline"})

    # 7. THP
    thp = config.get("transparent_hugepages", "")
    if thp in ("never", "madvise"):
        checks.append({"setting": "transparent_hugepages", "status": "PASS",
                        "detail": f"THP set to '{thp}'"})
    else:
        checks.append({"setting": "transparent_hugepages", "status": "WARN",
                        "detail": f"THP is '{thp}' -- compaction can cause latency spikes"})

    # 8. IRQ affinity
    irq_aff = config.get("irq_affinity", "")
    irq_includes_iso = False
    for cpu in iso_cpus:
        if str(cpu) in irq_aff:
            irq_includes_iso = True
            break
    if not irq_includes_iso:
        checks.append({"setting": "irq_affinity", "status": "PASS",
                        "detail": f"IRQ affinity '{irq_aff}' excludes isolated CPUs"})
    else:
        checks.append({"setting": "irq_affinity", "status": "WARN",
                        "detail": f"IRQ affinity '{irq_aff}' may include isolated CPUs"})

    # 9. Watchdog
    wd = config.get("watchdog_cpus", "")
    wd_on_iso = False
    for cpu in iso_cpus:
        if str(cpu) in wd:
            wd_on_iso = True
            break
    if not wd_on_iso:
        checks.append({"setting": "watchdog_cpumask", "status": "PASS",
                        "detail": f"Watchdog mask '{wd}' excludes isolated CPUs"})
    else:
        checks.append({"setting": "watchdog_cpumask", "status": "WARN",
                        "detail": f"Watchdog mask '{wd}' includes isolated CPUs (NMI jitter!)"})

    total_pass = sum(1 for c in checks if c["status"] == "PASS")
    total_fail = sum(1 for c in checks if c["status"] == "FAIL")
    total_warn = sum(1 for c in checks if c["status"] == "WARN")
    total = len(checks)
    score = (total_pass / total * 100) if total > 0 else 0

    result = {
        "checks": checks,
        "total_pass": total_pass,
        "total_fail": total_fail,
        "total_warn": total_warn,
        "isolation_score": round(score, 1),
    }

    print("  Isolation Stack Validation:")
    for c in checks:
        icon = {"PASS": "[OK]", "FAIL": "[!!]", "WARN": "[??]"}[c["status"]]
        print(f"    {icon} {c['setting']:25s} {c['status']:4s}  {c['detail']}")
    print(f"    Score: {score:.0f}% ({total_pass} pass, {total_fail} fail, "
          f"{total_warn} warn)")
    return result


def solution_jitter_budget(sources):
    """Solution: Compute total jitter budget from multiple sources."""
    per_source = []
    total_typical = 0.0
    total_worst = 0.0

    for s in sources:
        freq = s["frequency_hz"]
        if freq > 0:
            worst_per_sec = s["worst_case_ns"] * freq
        else:
            worst_per_sec = s["worst_case_ns"]

        entry = {
            "name": s["name"],
            "typical_ns": s["typical_ns"],
            "worst_case_ns": s["worst_case_ns"],
            "frequency_hz": freq,
            "worst_per_sec_ns": worst_per_sec,
        }
        per_source.append(entry)
        total_typical += s["typical_ns"]
        total_worst += s["worst_case_ns"]

    budget_ok = total_worst < 10_000

    result = {
        "per_source": per_source,
        "total_typical_ns": round(total_typical, 2),
        "total_worst_case_ns": round(total_worst, 2),
        "total_typical_us": round(total_typical / 1000, 3),
        "total_worst_case_us": round(total_worst / 1000, 3),
        "budget_ok": budget_ok,
    }

    print("  Jitter Budget Analysis:")
    print(f"    {'Source':<25s} {'Typical':>10s} {'Worst-case':>12s} {'Freq':>10s}")
    print(f"    {'-'*25} {'-'*10} {'-'*12} {'-'*10}")
    for s in per_source:
        freq_str = f"{s['frequency_hz']:.0f} Hz" if s['frequency_hz'] > 0 else "sporadic"
        print(f"    {s['name']:<25s} {s['typical_ns']:>8.0f}ns "
              f"{s['worst_case_ns']:>10.0f}ns {freq_str:>10s}")
    print(f"    {'-'*60}")
    print(f"    Total typical:    {total_typical:>8.0f} ns ({total_typical/1000:.2f} us)")
    print(f"    Total worst-case: {total_worst:>8.0f} ns ({total_worst/1000:.2f} us)")
    status = "WITHIN BUDGET" if budget_ok else "EXCEEDS BUDGET (>10us)"
    print(f"    Budget status: {status}")
    return result


def solution_latency_distribution(samples_ns):
    """Solution: Compute detailed latency distribution with percentiles."""
    if not samples_ns:
        return {"count": 0, "min_ns": 0, "max_ns": 0, "mean_ns": 0,
                "median_ns": 0, "stddev_ns": 0, "p50_ns": 0, "p90_ns": 0,
                "p95_ns": 0, "p99_ns": 0, "p999_ns": 0, "p9999_ns": 0,
                "tail_ratio": 0, "histogram": []}

    s = sorted(samples_ns)
    n = len(s)

    def percentile(k):
        idx = int(k / 100.0 * (n - 1))
        return float(s[idx])

    p50 = percentile(50)
    p90 = percentile(90)
    p95 = percentile(95)
    p99 = percentile(99)
    p999 = percentile(99.9)
    p9999 = percentile(99.99)

    mean_val = sum(s) / n
    stddev_val = (sum((x - mean_val) ** 2 for x in s) / n) ** 0.5
    tail_ratio = p99 / p50 if p50 > 0 else 0.0

    # Histogram buckets (boundaries in ns)
    bucket_defs = [
        ("<1us", 0, 1_000),
        ("1-2us", 1_000, 2_000),
        ("2-5us", 2_000, 5_000),
        ("5-10us", 5_000, 10_000),
        ("10-50us", 10_000, 50_000),
        ("50-100us", 50_000, 100_000),
        ("100us-1ms", 100_000, 1_000_000),
        (">1ms", 1_000_000, float("inf")),
    ]

    histogram = []
    for label, lo, hi in bucket_defs:
        count = sum(1 for x in s if lo <= x < hi)
        histogram.append((label, count))

    result = {
        "count": n,
        "min_ns": float(s[0]),
        "max_ns": float(s[-1]),
        "mean_ns": round(mean_val, 2),
        "median_ns": p50,
        "stddev_ns": round(stddev_val, 2),
        "p50_ns": p50,
        "p90_ns": p90,
        "p95_ns": p95,
        "p99_ns": p99,
        "p999_ns": p999,
        "p9999_ns": p9999,
        "tail_ratio": round(tail_ratio, 2),
        "histogram": histogram,
    }

    print("  Latency Distribution:")
    print(f"    Samples: {n}")
    print(f"    Min:    {s[0]:>10,.0f} ns ({s[0]/1000:.2f} us)")
    print(f"    Mean:   {mean_val:>10,.0f} ns ({mean_val/1000:.2f} us)")
    print(f"    Median: {p50:>10,.0f} ns ({p50/1000:.2f} us)")
    print(f"    p90:    {p90:>10,.0f} ns ({p90/1000:.2f} us)")
    print(f"    p95:    {p95:>10,.0f} ns ({p95/1000:.2f} us)")
    print(f"    p99:    {p99:>10,.0f} ns ({p99/1000:.2f} us)")
    print(f"    p99.9:  {p999:>10,.0f} ns ({p999/1000:.2f} us)")
    print(f"    p99.99: {p9999:>10,.0f} ns ({p9999/1000:.2f} us)")
    print(f"    Max:    {s[-1]:>10,.0f} ns ({s[-1]/1000:.2f} us)")
    print(f"    Tail ratio (p99/p50): {tail_ratio:.1f}x")
    if tail_ratio > 10:
        print(f"    WARNING: Tail ratio > 10x -- significant tail latency!")
    print(f"\n    Histogram:")
    max_count = max(c for _, c in histogram) if histogram else 1
    for label, count in histogram:
        bar = "#" * int(count / max_count * 30) if max_count > 0 else ""
        print(f"      {label:>10s}: {count:5d}  {bar}")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 16: LOW LATENCY SCHEDULING")
    print("=" * 60)

    # ------------------------------------------------------------------
    print("\n--- Solution 1: Busy Poll vs Sleep Poll ---")
    events = [10.0, 55.0, 110.0, 250.0, 305.0, 499.0, 500.0, 780.0]
    solution_busy_vs_sleep_poll(events, poll_interval_us=100)

    # ------------------------------------------------------------------
    print("\n--- Solution 2: Timer Tick Jitter Analysis ---")
    # Simulate timestamps: mostly 500ns apart, with tick spikes at ~1ms
    random.seed(42)
    ts = [0]
    for i in range(1, 2000):
        base = 500  # 500ns typical interval
        if i % 2000 == 0 or i == 500 or i == 1000 or i == 1500:
            # Simulate a tick interrupt (~1ms spike)
            delta = 1_000_000 + random.randint(-50000, 50000)
        else:
            delta = base + random.randint(-50, 200)
        ts.append(ts[-1] + delta)
    solution_analyze_tick_jitter(ts)

    # ------------------------------------------------------------------
    print("\n--- Solution 3: Isolation Stack Validator ---")
    print("\n  Scenario A: Well-configured HFT system")
    good_config = {
        "cmdline": "isolcpus=2,3 nohz_full=2,3 rcu_nocbs=2,3 "
                   "intel_pstate=disable",
        "irq_affinity": "0-1",
        "sched_policy": "SCHED_FIFO",
        "cpu_governor": "performance",
        "transparent_hugepages": "never",
        "isolated_cpus": [2, 3],
        "watchdog_cpus": "0-1",
    }
    solution_validate_isolation_config(good_config)

    print("\n  Scenario B: Poorly configured system")
    bad_config = {
        "cmdline": "quiet splash",
        "irq_affinity": "0-3",
        "sched_policy": "SCHED_OTHER",
        "cpu_governor": "powersave",
        "transparent_hugepages": "always",
        "isolated_cpus": [2, 3],
        "watchdog_cpus": "0-3",
    }
    solution_validate_isolation_config(bad_config)

    # ------------------------------------------------------------------
    print("\n--- Solution 4: Jitter Budget ---")
    jitter_sources = [
        {"name": "timer_tick", "typical_ns": 1000,
         "worst_case_ns": 5000, "frequency_hz": 1000},
        {"name": "tlb_shootdown", "typical_ns": 500,
         "worst_case_ns": 15000, "frequency_hz": 0},
        {"name": "rcu_callback", "typical_ns": 200,
         "worst_case_ns": 8000, "frequency_hz": 0},
        {"name": "cache_snoop", "typical_ns": 50,
         "worst_case_ns": 500, "frequency_hz": 0},
        {"name": "nmi_watchdog", "typical_ns": 300,
         "worst_case_ns": 2000, "frequency_hz": 1},
    ]
    solution_jitter_budget(jitter_sources)

    print("\n  After applying isolation stack:")
    isolated_sources = [
        {"name": "timer_tick (nohz_full)", "typical_ns": 0,
         "worst_case_ns": 0, "frequency_hz": 0},
        {"name": "tlb_shootdown", "typical_ns": 500,
         "worst_case_ns": 15000, "frequency_hz": 0},
        {"name": "rcu_callback (offloaded)", "typical_ns": 0,
         "worst_case_ns": 0, "frequency_hz": 0},
        {"name": "cache_snoop", "typical_ns": 50,
         "worst_case_ns": 500, "frequency_hz": 0},
        {"name": "nmi_watchdog (disabled)", "typical_ns": 0,
         "worst_case_ns": 0, "frequency_hz": 0},
    ]
    solution_jitter_budget(isolated_sources)

    # ------------------------------------------------------------------
    print("\n--- Solution 5: Latency Distribution ---")
    # Generate realistic latency samples: mostly low with tail spikes
    random.seed(123)
    latency_samples = []
    for _ in range(10000):
        base = random.gauss(500, 100)  # ~500ns typical
        if random.random() < 0.01:  # 1% chance of spike
            base += random.uniform(5000, 50000)  # 5-50us spike
        if random.random() < 0.001:  # 0.1% chance of big spike
            base += random.uniform(100000, 500000)  # 100-500us spike
        latency_samples.append(max(50, base))
    solution_latency_distribution(latency_samples)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
