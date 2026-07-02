#!/usr/bin/env python3
"""
Exercise -- Day 62: CPU Pinning & Isolation
=============================================
Phase 8: Low Latency

Focus: isolcpus, cpuset cgroups, nohz_full, IRQ affinity, rcu_nocbs,
       CPU topology detection, and measuring affinity-related latency.
       Core knowledge for HFT systems where deterministic latency requires
       complete control over which code runs on which core.

Prerequisites: os, subprocess, time, platform
"""

import os
import sys
import time
import platform
import subprocess
import struct
import ctypes
import multiprocessing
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
|              DAY 62 QUIZ: CPU PINNING & ISOLATION                    |
+======================================================================+

Q1. What is the key difference between isolcpus and cpuset cgroups
    for CPU isolation?

    A) isolcpus is a runtime setting; cpuset cgroups require a reboot
    B) isolcpus removes cores from the kernel scheduler at boot and
       cannot be changed without reboot, while cpuset cgroups allow
       dynamic runtime partitioning of CPUs among process groups
    C) cpuset cgroups are faster because they bypass the scheduler
    D) isolcpus works on any OS; cpuset cgroups are Linux-specific

    Answer: B
    Explanation: isolcpus is a kernel boot parameter that removes the
    specified CPUs from the general scheduler domain at boot time.
    Processes must be explicitly assigned to isolated cores via
    taskset or sched_setaffinity(). cpuset cgroups provide runtime-
    configurable CPU partitioning -- you can create, modify, and
    destroy cpusets without rebooting. In HFT, isolcpus is preferred
    for the critical trading path because it provides stronger isolation
    (the kernel never schedules anything else there), while cpuset
    cgroups are used for less critical partitioning. Modern practice
    often combines both: isolcpus for the hot cores, cgroups for
    organizing everything else.


Q2. What does the nohz_full kernel parameter do, and why is it
    critical for latency-sensitive applications?

    A) It disables the CPU frequency governor to maintain full speed
    B) It stops the periodic scheduler tick on specified CPUs when
       they are running a single task, eliminating timer interrupt
       jitter that can cause microsecond-level latency spikes
    C) It disables all interrupts on the specified CPUs
    D) It forces the CPU to run at maximum frequency without throttling

    Answer: B
    Explanation: By default, the Linux kernel fires a timer interrupt
    (the scheduler tick) on every CPU at HZ frequency (typically 250
    or 1000 Hz). Each tick takes 1-10us to service and can displace
    cache-hot data. nohz_full=<cpulist> tells the kernel to stop the
    tick on those CPUs when only one runnable task is present. This
    eliminates periodic jitter. Combined with isolcpus, it ensures
    the trading thread runs uninterrupted. The tick is needed for
    timekeeping, so at least one CPU (the housekeeping CPU) must
    continue ticking.


Q3. Why does IRQ affinity matter for low-latency applications, and
    what is the standard practice?

    A) IRQs should be spread across all cores for load balancing
    B) IRQs should be steered away from isolated cores to prevent
       hardware interrupts from preempting the latency-critical
       thread, causing cache pollution and unpredictable delays
    C) IRQs do not affect application latency because they run
       in kernel space
    D) IRQ affinity only matters for network drivers

    Answer: B
    Explanation: When a hardware interrupt fires on a CPU, the current
    thread is immediately preempted, CPU state is saved, the interrupt
    handler runs (polluting L1/L2 cache), and then the thread resumes
    with a cold cache. A single NIC interrupt can cause a 5-20us
    latency spike. Best practice: use /proc/irq/<N>/smp_affinity to
    pin all IRQs to housekeeping cores (typically core 0). Network
    card IRQs are particularly important -- use irqbalance --banirq
    or disable irqbalance entirely and set affinity manually. In HFT,
    the network card feeding market data often has its IRQ pinned to
    a specific non-trading core that runs the kernel bypass path.


Q4. What is the approximate cost of a CPU migration (a thread moving
    from one core to another), and what causes it?

    A) ~1ns -- just updating a register
    B) ~10-50us -- the thread's working set must be reloaded into the
       new core's L1/L2 caches, TLB entries are lost, and branch
       predictor state is cold
    C) ~1ms -- the kernel must halt both cores
    D) ~100ns -- only the L1 cache needs to be invalidated

    Answer: B
    Explanation: CPU migration is expensive because each core has
    private L1 (32-64KB) and L2 (256KB-1MB) caches plus TLB entries
    and branch predictor state. When a thread migrates, none of this
    transfers -- the new core starts completely cold. Reloading a
    256KB L2 cache from L3 costs ~5-10us; reloading from DRAM costs
    even more. The kernel also takes ~1-5us for the migration
    mechanics. For HFT, a single migration can blow the latency
    budget for an entire trading cycle. CPU pinning via
    sched_setaffinity() prevents migration entirely.


Q5. What does the rcu_nocbs kernel parameter do?

    A) It disables Read-Copy-Update entirely for better performance
    B) It offloads RCU callback processing from the specified CPUs
       to dedicated kernel threads on housekeeping CPUs, preventing
       RCU callback work from causing latency spikes on isolated cores
    C) It increases the RCU grace period for better throughput
    D) It replaces RCU with traditional reader-writer locks

    Answer: B
    Explanation: RCU (Read-Copy-Update) is used extensively in the
    Linux kernel for lock-free data structure access. RCU callbacks
    (deferred cleanup work) normally run on the CPU that registered
    them, during softirq context. On a latency-critical core, this
    can cause unpredictable pauses. rcu_nocbs=<cpulist> moves callback
    processing to rcuo* kthreads that can be pinned to housekeeping
    CPUs. Combined with rcu_nocb_poll, this eliminates RCU-related
    IPIs (inter-processor interrupts) to the isolated cores. This is
    a standard part of the HFT kernel tuning playbook alongside
    isolcpus and nohz_full.

+======================================================================+
"""

# =============================================================================
# EXERCISE 1: Detect CPU Topology
# =============================================================================

"""
Exercise 1: Detect CPU Topology
---------------------------------
Write a function that detects and reports the CPU topology of the system:
  - Number of physical cores
  - Number of logical cores (including hyperthreads)
  - Number of CPU sockets
  - Whether hyperthreading is enabled
  - On Linux: which cores share which physical core (sibling map)

Use only os and subprocess (no psutil).

Requirements:
  - Must work on both Linux (/proc/cpuinfo, /sys/devices/system/cpu/)
    and macOS (sysctl)
  - Return a dict with keys: physical_cores, logical_cores, sockets,
    hyperthreading
  - Print a formatted topology report
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 2: Get and Display CPU Affinity
# =============================================================================

"""
Exercise 2: Get and Display CPU Affinity
------------------------------------------
Write a function that retrieves the current process's CPU affinity mask
and displays it in a human-readable format.

Requirements:
  - On Linux: use os.sched_getaffinity(0)
  - On macOS: explain that macOS does not expose affinity masks to
    userspace (it uses "affinity tags" as hints, not hard pinning)
  - Display which CPUs the process is allowed to run on
  - Show the affinity as a bitmask, a list of CPU IDs, and a CPU range
  - If on Linux, also attempt to set affinity to a single core and
    report the change
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 3: Measure Latency Impact of CPU Affinity
# =============================================================================

"""
Exercise 3: Measure Latency Impact of CPU Affinity
-----------------------------------------------------
Implement a benchmark that measures the latency impact of CPU pinning vs
unpinned execution. Run a tight loop collecting per-iteration timestamps,
then analyze the distribution of inter-iteration latencies.

Requirements:
  - Run a tight loop of time.perf_counter_ns() calls (10,000+ iterations)
  - Collect per-iteration deltas
  - Compute: min, max, mean, median, p99, p999 latencies
  - Run once with default (unpinned) affinity
  - Run once pinned to a single CPU (on Linux)
  - Compare results -- pinning should reduce tail latency
  - On macOS: run the benchmark and explain the platform limitation
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 4: Generate Optimal isolcpus Boot Parameter
# =============================================================================

"""
Exercise 4: Generate Optimal isolcpus Boot Parameter
------------------------------------------------------
Write a function that, given the total number of cores and the number of
cores to isolate, generates the optimal isolcpus boot parameter string.

Requirements:
  - Take total_cores, num_isolated, and optional hyperthreading flag
  - Always keep core 0 as housekeeping (never isolate it -- it handles
    boot, IRQs, timers)
  - If hyperthreading: isolate both siblings together (never split an
    HT pair -- sharing an L1 between isolated and non-isolated threads
    defeats the purpose)
  - Return the isolcpus= parameter string
  - Also generate complementary nohz_full= and rcu_nocbs= parameters
  - Print a full recommended GRUB command line
  - Validate inputs and warn about common mistakes
"""

# YOUR CODE HERE


# =============================================================================
# EXERCISE 5: IRQ Affinity Audit
# =============================================================================

"""
Exercise 5: IRQ Affinity Audit
-------------------------------
Write a function that audits IRQ affinity settings by listing all IRQs
and their CPU affinity masks.

Requirements:
  - On Linux: read /proc/interrupts for IRQ names and counts,
    read /proc/irq/<N>/smp_affinity for each IRQ's affinity mask
  - Identify IRQs that are assigned to isolated CPUs (potential
    latency hazard)
  - Flag network card IRQs specifically (common source of jitter)
  - On macOS: explain the platform differences and show how to list
    interrupts via system profiler
  - Return a report of problematic IRQ assignments
"""

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_exercise_1():
    """Detect CPU Topology"""
    print("=" * 70)
    print("EXERCISE 1 SOLUTION: Detect CPU Topology")
    print("=" * 70)

    def detect_topology():
        result = {
            "physical_cores": 0,
            "logical_cores": 0,
            "sockets": 0,
            "hyperthreading": False,
            "platform": platform.system(),
            "siblings": {},  # physical_core_id -> [logical_cpu_ids]
        }

        system = platform.system()

        if system == "Linux":
            # Parse /proc/cpuinfo
            try:
                with open("/proc/cpuinfo", "r") as f:
                    cpuinfo = f.read()

                processors = []
                current = {}
                for line in cpuinfo.split("\n"):
                    if line.strip() == "":
                        if current:
                            processors.append(current)
                            current = {}
                        continue
                    if ":" in line:
                        key, val = line.split(":", 1)
                        current[key.strip()] = val.strip()
                if current:
                    processors.append(current)

                result["logical_cores"] = len(processors)

                # Count unique physical IDs (sockets)
                physical_ids = set()
                core_ids = set()
                for proc in processors:
                    phys_id = proc.get("physical id", "0")
                    core_id = proc.get("core id", proc.get("processor", "0"))
                    physical_ids.add(phys_id)
                    core_ids.add((phys_id, core_id))

                    # Build sibling map
                    key = f"{phys_id}:{core_id}"
                    cpu_num = int(proc.get("processor", 0))
                    if key not in result["siblings"]:
                        result["siblings"][key] = []
                    result["siblings"][key].append(cpu_num)

                result["sockets"] = len(physical_ids)
                result["physical_cores"] = len(core_ids)
                result["hyperthreading"] = (
                    result["logical_cores"] > result["physical_cores"]
                )

            except FileNotFoundError:
                # Fallback to sysfs
                result["logical_cores"] = os.cpu_count() or 1
                result["physical_cores"] = result["logical_cores"]
                result["sockets"] = 1

        elif system == "Darwin":
            # macOS: use sysctl
            def sysctl_int(name):
                try:
                    out = subprocess.check_output(
                        ["sysctl", "-n", name],
                        stderr=subprocess.DEVNULL
                    ).decode().strip()
                    return int(out)
                except (subprocess.CalledProcessError, ValueError):
                    return 0

            result["logical_cores"] = sysctl_int("hw.logicalcpu")
            result["physical_cores"] = sysctl_int("hw.physicalcpu")
            result["sockets"] = sysctl_int("hw.packages") or 1
            result["hyperthreading"] = (
                result["logical_cores"] > result["physical_cores"]
            )

            # Apple Silicon detection
            try:
                brand = subprocess.check_output(
                    ["sysctl", "-n", "machdep.cpu.brand_string"],
                    stderr=subprocess.DEVNULL
                ).decode().strip()
                result["cpu_brand"] = brand
            except subprocess.CalledProcessError:
                result["cpu_brand"] = "Unknown"

            # Performance vs efficiency cores (Apple Silicon)
            perf_cores = sysctl_int("hw.perflevel0.logicalcpu")
            eff_cores = sysctl_int("hw.perflevel1.logicalcpu")
            if perf_cores > 0:
                result["performance_cores"] = perf_cores
                result["efficiency_cores"] = eff_cores

        else:
            result["logical_cores"] = os.cpu_count() or 1
            result["physical_cores"] = result["logical_cores"]
            result["sockets"] = 1

        return result

    topo = detect_topology()

    print(f"\n  Platform:          {topo['platform']}")
    if "cpu_brand" in topo:
        print(f"  CPU:               {topo['cpu_brand']}")
    print(f"  Sockets:           {topo['sockets']}")
    print(f"  Physical cores:    {topo['physical_cores']}")
    print(f"  Logical cores:     {topo['logical_cores']}")
    print(f"  Hyperthreading:    {topo['hyperthreading']}")

    if "performance_cores" in topo:
        print(f"  Performance cores: {topo['performance_cores']}")
        print(f"  Efficiency cores:  {topo['efficiency_cores']}")

    if topo["siblings"]:
        print(f"\n  Sibling map (physical core -> logical CPUs):")
        for key in sorted(topo["siblings"].keys()):
            cpus = topo["siblings"][key]
            print(f"    Core {key}: CPUs {cpus}")

    # HFT relevance
    print(f"\n  --- HFT Implications ---")
    print(f"  Available cores for isolation: {topo['logical_cores'] - 1}")
    print(f"  (core 0 reserved for housekeeping)")
    if topo["hyperthreading"]:
        ht_pairs = topo["logical_cores"] // 2
        print(f"  HT pairs: {ht_pairs} -- isolate both siblings together")
        print(f"  Recommended: disable HT in BIOS for lowest jitter")
    print()

    return topo


def solution_exercise_2():
    """Get and Display CPU Affinity"""
    print("=" * 70)
    print("EXERCISE 2 SOLUTION: Get and Display CPU Affinity")
    print("=" * 70)

    system = platform.system()
    pid = os.getpid()

    print(f"\n  PID: {pid}")
    print(f"  Platform: {system}")

    if system == "Linux":
        # Get current affinity
        affinity = os.sched_getaffinity(0)
        cpu_list = sorted(affinity)
        num_cpus = os.cpu_count() or 1

        # Build bitmask
        bitmask = 0
        for cpu in cpu_list:
            bitmask |= (1 << cpu)

        # Format as range string (e.g., "0-3,6-7")
        def cpus_to_range_str(cpus):
            if not cpus:
                return "none"
            ranges = []
            start = cpus[0]
            end = cpus[0]
            for c in cpus[1:]:
                if c == end + 1:
                    end = c
                else:
                    if start == end:
                        ranges.append(str(start))
                    else:
                        ranges.append(f"{start}-{end}")
                    start = c
                    end = c
            if start == end:
                ranges.append(str(start))
            else:
                ranges.append(f"{start}-{end}")
            return ",".join(ranges)

        range_str = cpus_to_range_str(cpu_list)

        print(f"\n  Current CPU affinity:")
        print(f"    CPU list:  {cpu_list}")
        print(f"    Range:     {range_str}")
        print(f"    Bitmask:   0x{bitmask:x} (binary: {bin(bitmask)})")
        print(f"    Count:     {len(cpu_list)} of {num_cpus} CPUs")

        # Visual representation
        print(f"\n  CPU map: ", end="")
        for i in range(num_cpus):
            if i in affinity:
                print("X", end="")
            else:
                print(".", end="")
        print(f"  (X = allowed, . = excluded)")

        # Try to pin to a single core and report
        print(f"\n  --- Attempting to pin to CPU 0 ---")
        original_affinity = affinity.copy()
        try:
            os.sched_setaffinity(0, {0})
            new_affinity = os.sched_getaffinity(0)
            print(f"    New affinity: {sorted(new_affinity)}")
            print(f"    Successfully pinned to CPU 0")

            # Restore original
            os.sched_setaffinity(0, original_affinity)
            restored = os.sched_getaffinity(0)
            print(f"    Restored affinity: {sorted(restored)}")
        except PermissionError:
            print(f"    Permission denied (may need root)")
        except OSError as e:
            print(f"    OS error: {e}")

    elif system == "Darwin":
        num_cpus = os.cpu_count() or 1
        print(f"\n  Logical CPUs: {num_cpus}")
        print(f"\n  macOS CPU Affinity Model:")
        print(f"    macOS does NOT support hard CPU affinity masks.")
        print(f"    Instead, it uses 'affinity tags' (thread_policy_set")
        print(f"    with THREAD_AFFINITY_POLICY). Threads with the same")
        print(f"    affinity tag are HINTS to the scheduler to run them")
        print(f"    on the same core/package, but it is NOT enforced.")
        print(f"")
        print(f"    For HFT on macOS (rare in production):")
        print(f"    - No equivalent to Linux taskset or sched_setaffinity")
        print(f"    - No isolcpus, no cpuset cgroups")
        print(f"    - Apple Silicon has P/E core distinction but the")
        print(f"      scheduler decides which core type to use")
        print(f"    - Production HFT systems run Linux for this reason")

        # Show what macOS can tell us
        print(f"\n  --- Current process info ---")
        try:
            out = subprocess.check_output(
                ["ps", "-p", str(pid), "-o", "pid,psr,pri,ni,comm"],
                stderr=subprocess.DEVNULL
            ).decode().strip()
            print(f"    {out}")
        except subprocess.CalledProcessError:
            print(f"    Could not query process info")

    else:
        print(f"  Unsupported platform for affinity queries")

    print()


def solution_exercise_3():
    """Measure Latency Impact of CPU Affinity"""
    print("=" * 70)
    print("EXERCISE 3 SOLUTION: Measure Latency Impact of CPU Affinity")
    print("=" * 70)

    def run_latency_benchmark(label, iterations=50000):
        """Run a tight loop benchmark and collect per-iteration deltas."""
        # Warmup
        for _ in range(1000):
            time.perf_counter_ns()

        # Collect timestamps
        timestamps = [0] * iterations
        for i in range(iterations):
            timestamps[i] = time.perf_counter_ns()

        # Compute deltas
        deltas = [0] * (iterations - 1)
        for i in range(iterations - 1):
            deltas[i] = timestamps[i + 1] - timestamps[i]

        # Sort for percentile computation
        sorted_deltas = sorted(deltas)
        n = len(sorted_deltas)

        stats = {
            "label": label,
            "count": n,
            "min_ns": sorted_deltas[0],
            "max_ns": sorted_deltas[-1],
            "mean_ns": sum(sorted_deltas) / n,
            "median_ns": sorted_deltas[n // 2],
            "p99_ns": sorted_deltas[int(n * 0.99)],
            "p999_ns": sorted_deltas[int(n * 0.999)],
            "stdev_ns": 0,
        }

        # Standard deviation
        mean = stats["mean_ns"]
        variance = sum((d - mean) ** 2 for d in sorted_deltas) / n
        stats["stdev_ns"] = variance ** 0.5

        return stats, sorted_deltas

    def print_stats(stats):
        print(f"\n  --- {stats['label']} ---")
        print(f"    Iterations:  {stats['count']}")
        print(f"    Min:         {stats['min_ns']:>8} ns")
        print(f"    Max:         {stats['max_ns']:>8} ns")
        print(f"    Mean:        {stats['mean_ns']:>8.1f} ns")
        print(f"    Median:      {stats['median_ns']:>8} ns")
        print(f"    Stdev:       {stats['stdev_ns']:>8.1f} ns")
        print(f"    P99:         {stats['p99_ns']:>8} ns")
        print(f"    P99.9:       {stats['p999_ns']:>8} ns")
        print(f"    Jitter (max-min): {stats['max_ns'] - stats['min_ns']} ns")

    def print_histogram(sorted_deltas, label, buckets=10):
        """Print a simple text histogram of latency distribution."""
        if not sorted_deltas:
            return
        lo = sorted_deltas[0]
        hi = sorted_deltas[min(int(len(sorted_deltas) * 0.99), len(sorted_deltas) - 1)]
        if lo == hi:
            hi = lo + 1
        width = (hi - lo) / buckets
        counts = [0] * buckets
        over = 0
        for d in sorted_deltas:
            idx = int((d - lo) / width)
            if 0 <= idx < buckets:
                counts[idx] += 1
            else:
                over += 1
        max_count = max(counts) if counts else 1
        print(f"\n    Latency histogram ({label}, p0-p99):")
        for i in range(buckets):
            low_edge = lo + i * width
            bar_len = int(counts[i] / max_count * 40)
            bar = "#" * bar_len
            print(f"      {low_edge:>7.0f} ns | {bar} ({counts[i]})")
        if over > 0:
            print(f"      outliers | ({over} above p99)")

    system = platform.system()

    # Run baseline (default affinity)
    print(f"\n  Running baseline benchmark (default affinity)...")
    stats_default, deltas_default = run_latency_benchmark(
        "Default affinity (no pinning)"
    )
    print_stats(stats_default)
    print_histogram(deltas_default, "default")

    if system == "Linux":
        # Pin to a single core and re-run
        original_affinity = os.sched_getaffinity(0)
        target_cpu = max(original_affinity)  # Use highest CPU to avoid core 0

        print(f"\n  Pinning to CPU {target_cpu}...")
        try:
            os.sched_setaffinity(0, {target_cpu})
            actual = os.sched_getaffinity(0)
            print(f"  Affinity set to: {sorted(actual)}")

            stats_pinned, deltas_pinned = run_latency_benchmark(
                f"Pinned to CPU {target_cpu}"
            )
            print_stats(stats_pinned)
            print_histogram(deltas_pinned, "pinned")

            # Compare
            print(f"\n  --- Comparison ---")
            p99_reduction = stats_default["p99_ns"] - stats_pinned["p99_ns"]
            p999_reduction = stats_default["p999_ns"] - stats_pinned["p999_ns"]
            jitter_default = stats_default["max_ns"] - stats_default["min_ns"]
            jitter_pinned = stats_pinned["max_ns"] - stats_pinned["min_ns"]
            print(f"    P99  change:   {p99_reduction:+d} ns")
            print(f"    P999 change:   {p999_reduction:+d} ns")
            print(f"    Jitter change: {jitter_pinned - jitter_default:+d} ns")
            if p99_reduction > 0:
                print(f"    Pinning REDUCED tail latency (expected)")
            else:
                print(f"    Pinning did not reduce tail latency")
                print(f"    (may need isolcpus + nohz_full for real improvement)")

            # Restore
            os.sched_setaffinity(0, original_affinity)
        except (PermissionError, OSError) as e:
            print(f"  Could not set affinity: {e}")

    elif system == "Darwin":
        print(f"\n  macOS does not support hard CPU pinning.")
        print(f"  The benchmark above shows baseline jitter without pinning.")
        print(f"  On Linux with isolcpus + nohz_full + CPU pinning, you would")
        print(f"  typically see p99.9 drop by 10-100x compared to unpinned.")
        print(f"  This is why HFT firms run Linux, not macOS, in production.")

    print()


def solution_exercise_4():
    """Generate Optimal isolcpus Boot Parameter"""
    print("=" * 70)
    print("EXERCISE 4 SOLUTION: Generate Optimal isolcpus Boot Parameter")
    print("=" * 70)

    def generate_isolcpus(total_cores, num_isolated, hyperthreading=False):
        """Generate isolcpus, nohz_full, and rcu_nocbs boot parameters.

        Args:
            total_cores: Total logical CPUs in the system
            num_isolated: Number of cores to isolate for latency-critical work
            hyperthreading: If True, cores come in pairs (0,N/2), (1,N/2+1)...

        Returns:
            dict with 'isolcpus', 'nohz_full', 'rcu_nocbs', 'grub_line',
            'isolated_list', 'housekeeping_list'
        """
        errors = []
        warnings = []

        # Validation
        if total_cores < 2:
            errors.append("Need at least 2 cores (1 housekeeping + 1 isolated)")
        if num_isolated < 1:
            errors.append("Must isolate at least 1 core")
        if num_isolated >= total_cores:
            errors.append("Cannot isolate ALL cores -- need at least 1 for housekeeping")

        if hyperthreading:
            if total_cores % 2 != 0:
                errors.append("With HT, total_cores must be even")
            physical = total_cores // 2
            if num_isolated > physical - 1:
                errors.append(
                    f"With HT, can isolate at most {physical - 1} physical "
                    f"cores ({(physical - 1) * 2} logical) -- core 0 pair "
                    f"reserved for housekeeping"
                )
            if num_isolated > 0:
                # Each isolated physical core means 2 logical cores
                logical_isolated = num_isolated * 2
                logical_housekeeping = total_cores - logical_isolated
                if logical_housekeeping < 2:
                    errors.append(
                        "Need at least 1 physical core (2 logical) for housekeeping"
                    )

        else:
            if num_isolated >= total_cores:
                errors.append(f"Can isolate at most {total_cores - 1} cores")

        if errors:
            return {"errors": errors}

        # Generate isolated CPU list
        isolated = []
        housekeeping = []

        if hyperthreading:
            physical = total_cores // 2
            # Core 0 and its sibling (core 0 + physical) are housekeeping.
            # Common HT layout: core i has siblings i and i+physical.
            # Isolate from the highest physical cores downward.
            for phys_core in range(physical - 1, physical - 1 - num_isolated, -1):
                isolated.append(phys_core)
                isolated.append(phys_core + physical)  # HT sibling

            for i in range(total_cores):
                if i not in isolated:
                    housekeeping.append(i)

            warnings.append(
                "HT pairs isolated together -- verify sibling mapping with "
                "cat /sys/devices/system/cpu/cpu*/topology/thread_siblings_list"
            )
        else:
            # Isolate from the highest core number downward (keep core 0)
            for core in range(total_cores - 1, total_cores - 1 - num_isolated, -1):
                isolated.append(core)

            for i in range(total_cores):
                if i not in isolated:
                    housekeeping.append(i)

        isolated.sort()
        housekeeping.sort()

        def to_range_str(cpu_list):
            """Convert [1,2,3,5,6] to '1-3,5-6'."""
            if not cpu_list:
                return ""
            ranges = []
            start = cpu_list[0]
            end = cpu_list[0]
            for c in cpu_list[1:]:
                if c == end + 1:
                    end = c
                else:
                    if start == end:
                        ranges.append(str(start))
                    else:
                        ranges.append(f"{start}-{end}")
                    start = c
                    end = c
            if start == end:
                ranges.append(str(start))
            else:
                ranges.append(f"{start}-{end}")
            return ",".join(ranges)

        iso_str = to_range_str(isolated)
        hk_str = to_range_str(housekeeping)

        result = {
            "isolated_list": isolated,
            "housekeeping_list": housekeeping,
            "isolcpus": f"isolcpus={iso_str}",
            "nohz_full": f"nohz_full={iso_str}",
            "rcu_nocbs": f"rcu_nocbs={iso_str}",
            "irqaffinity": f"irqaffinity={hk_str}",
            "grub_line": (
                f"isolcpus={iso_str} nohz_full={iso_str} "
                f"rcu_nocbs={iso_str} irqaffinity={hk_str} "
                f"nosoftlockup"
            ),
            "warnings": warnings,
            "errors": [],
        }

        return result

    # Test scenarios
    scenarios = [
        ("8-core, no HT, isolate 2", 8, 2, False),
        ("8-core, no HT, isolate 4", 8, 4, False),
        ("16-core with HT, isolate 4 physical", 16, 4, True),
        ("24-core with HT, isolate 8 physical", 24, 8, True),
        ("4-core, no HT, isolate 2", 4, 2, False),
    ]

    for label, total, isolated, ht in scenarios:
        print(f"\n  --- {label} ---")
        result = generate_isolcpus(total, isolated, ht)

        if result.get("errors"):
            for err in result["errors"]:
                print(f"    ERROR: {err}")
            continue

        print(f"    Total logical CPUs:  {total}")
        print(f"    Isolated CPUs:       {result['isolated_list']}")
        print(f"    Housekeeping CPUs:   {result['housekeeping_list']}")
        print(f"")
        print(f"    Kernel parameters:")
        print(f"      {result['isolcpus']}")
        print(f"      {result['nohz_full']}")
        print(f"      {result['rcu_nocbs']}")
        print(f"      {result['irqaffinity']}")
        print(f"")
        print(f"    Full GRUB_CMDLINE_LINUX:")
        print(f"      \"{result['grub_line']}\"")

        for w in result.get("warnings", []):
            print(f"    WARNING: {w}")

    # Error cases
    print(f"\n  --- Error cases ---")
    err_cases = [
        ("Isolate all cores", 4, 4, False),
        ("Only 1 core", 1, 1, False),
        ("HT: too many isolated", 8, 4, True),
    ]
    for label, total, isolated, ht in err_cases:
        result = generate_isolcpus(total, isolated, ht)
        if result.get("errors"):
            print(f"    {label}: {result['errors'][0]}")

    # Show current system recommendation
    print(f"\n  --- Recommendation for THIS system ---")
    num_cpus = os.cpu_count() or 1
    if num_cpus >= 4:
        recommend_isolate = max(1, num_cpus // 2 - 1)
        result = generate_isolcpus(num_cpus, recommend_isolate, False)
        if not result.get("errors"):
            print(f"    System has {num_cpus} logical CPUs")
            print(f"    Suggested: isolate {recommend_isolate} cores")
            print(f"    {result['grub_line']}")
    else:
        print(f"    System has only {num_cpus} CPUs -- limited isolation possible")

    print()


def solution_exercise_5():
    """IRQ Affinity Audit"""
    print("=" * 70)
    print("EXERCISE 5 SOLUTION: IRQ Affinity Audit")
    print("=" * 70)

    system = platform.system()

    if system == "Linux":
        def parse_interrupts():
            """Parse /proc/interrupts to get IRQ names and per-CPU counts."""
            irqs = {}
            try:
                with open("/proc/interrupts", "r") as f:
                    lines = f.readlines()

                # First line is CPU headers
                cpu_headers = lines[0].split()
                num_cpus = len(cpu_headers)

                for line in lines[1:]:
                    parts = line.split()
                    if not parts:
                        continue
                    irq_id = parts[0].rstrip(":")

                    # Extract per-CPU counts (next num_cpus fields)
                    counts = []
                    for i in range(1, min(num_cpus + 1, len(parts))):
                        try:
                            counts.append(int(parts[i]))
                        except ValueError:
                            break

                    # Remaining fields are the description
                    desc_start = 1 + len(counts)
                    description = " ".join(parts[desc_start:])

                    irqs[irq_id] = {
                        "counts": counts,
                        "total": sum(counts),
                        "description": description,
                    }

            except FileNotFoundError:
                print("    /proc/interrupts not found (not Linux?)")

            return irqs

        def get_irq_affinity(irq_id):
            """Read the SMP affinity mask for a given IRQ."""
            path = f"/proc/irq/{irq_id}/smp_affinity"
            try:
                with open(path, "r") as f:
                    mask_str = f.read().strip().replace(",", "")
                    mask = int(mask_str, 16)
                    return mask
            except (FileNotFoundError, PermissionError, ValueError):
                return None

        def mask_to_cpus(mask, num_cpus):
            """Convert a bitmask to a list of CPU IDs."""
            cpus = []
            for i in range(num_cpus):
                if mask & (1 << i):
                    cpus.append(i)
            return cpus

        num_cpus = os.cpu_count() or 1
        irqs = parse_interrupts()

        # Network-related keywords
        nic_keywords = ["eth", "eno", "enp", "ens", "wlan", "wlp",
                        "mlx", "ixgbe", "i40e", "ice", "ena", "virtio",
                        "nvme", "sfc"]

        print(f"\n  System has {num_cpus} CPUs")
        print(f"  Found {len(irqs)} interrupt sources")

        # Check each IRQ's affinity
        problematic = []
        nic_irqs = []

        for irq_id, info in sorted(irqs.items(), key=lambda x: x[1]["total"],
                                     reverse=True):
            if info["total"] == 0:
                continue

            # Check if it is a NIC interrupt
            desc_lower = info["description"].lower()
            is_nic = any(kw in desc_lower for kw in nic_keywords)

            affinity = get_irq_affinity(irq_id)
            if affinity is not None:
                cpus = mask_to_cpus(affinity, num_cpus)
                entry = {
                    "irq": irq_id,
                    "description": info["description"],
                    "total_count": info["total"],
                    "affinity_mask": affinity,
                    "affinity_cpus": cpus,
                    "is_nic": is_nic,
                }
                if is_nic:
                    nic_irqs.append(entry)

        # Print top IRQs by count
        print(f"\n  Top 15 IRQs by total count:")
        print(f"    {'IRQ':>6} {'Count':>12} {'Affinity':>12} {'Description'}")
        print(f"    {'---':>6} {'-----':>12} {'--------':>12} {'-----------'}")

        sorted_irqs = sorted(irqs.items(), key=lambda x: x[1]["total"],
                              reverse=True)
        for irq_id, info in sorted_irqs[:15]:
            if info["total"] == 0:
                continue
            affinity = get_irq_affinity(irq_id)
            if affinity is not None:
                cpus = mask_to_cpus(affinity, num_cpus)
                cpu_str = ",".join(str(c) for c in cpus[:8])
                if len(cpus) > 8:
                    cpu_str += "..."
            else:
                cpu_str = "N/A"
            desc = info["description"][:40]
            print(f"    {irq_id:>6} {info['total']:>12} {cpu_str:>12} {desc}")

        # NIC IRQ report
        if nic_irqs:
            print(f"\n  Network card IRQs (potential jitter sources):")
            for entry in nic_irqs:
                print(f"    IRQ {entry['irq']}: {entry['description']}")
                print(f"      Count: {entry['total_count']}, "
                      f"Affinity: CPUs {entry['affinity_cpus']}")

        # Recommendations
        print(f"\n  --- Recommendations ---")
        print(f"  1. Pin all IRQs to housekeeping core(s): echo <mask> > "
              f"/proc/irq/<N>/smp_affinity")
        print(f"  2. Disable irqbalance: systemctl stop irqbalance")
        print(f"  3. Use irqaffinity= boot parameter for static assignment")
        print(f"  4. For NIC IRQs with multiple queues, pin each queue to a")
        print(f"     separate housekeeping core for parallel processing")

    elif system == "Darwin":
        print(f"\n  macOS Interrupt Model:")
        print(f"  macOS does not expose per-IRQ affinity controls to userspace.")
        print(f"  The IOKit framework manages interrupt routing internally.")
        print(f"")
        print(f"  Key differences from Linux:")
        print(f"  - No /proc/interrupts or /proc/irq/")
        print(f"  - No user-controllable IRQ affinity masks")
        print(f"  - Interrupt coalescing is managed by the kernel/firmware")
        print(f"  - Apple Silicon uses a different interrupt controller (AIC)")
        print(f"    that routes interrupts differently than x86 APIC")

        # Show available interrupt info via system_profiler
        print(f"\n  Querying system interrupt info...")
        try:
            # Use sysctl to get interrupt counts (limited info)
            out = subprocess.check_output(
                ["sysctl", "hw.optional"],
                stderr=subprocess.DEVNULL
            ).decode().strip()
            print(f"\n  Hardware capabilities (hw.optional):")
            for line in out.split("\n")[:15]:
                print(f"    {line}")
        except subprocess.CalledProcessError:
            print(f"  Could not query hardware info")

        # Show interrupt stats if available
        try:
            out = subprocess.check_output(
                ["sysctl", "-a"],
                stderr=subprocess.DEVNULL
            ).decode()
            intr_lines = [l for l in out.split("\n") if "interrupt" in l.lower()]
            if intr_lines:
                print(f"\n  Interrupt-related sysctl entries:")
                for line in intr_lines[:10]:
                    print(f"    {line}")
        except subprocess.CalledProcessError:
            pass

        print(f"\n  --- Why this matters for HFT ---")
        print(f"  On Linux, you can pin network card IRQs to specific cores,")
        print(f"  ensuring that market data processing never interferes with")
        print(f"  the trading thread. On macOS, you have no such control.")
        print(f"  This is one reason production HFT systems use Linux with")
        print(f"  custom kernel parameters, not macOS.")

    else:
        print(f"  Unsupported platform: {system}")

    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print(QUIZ)

    solutions = [
        ("Exercise 1: CPU Topology Detection", solution_exercise_1),
        ("Exercise 2: CPU Affinity Display", solution_exercise_2),
        ("Exercise 3: Affinity Latency Benchmark", solution_exercise_3),
        ("Exercise 4: isolcpus Parameter Generator", solution_exercise_4),
        ("Exercise 5: IRQ Affinity Audit", solution_exercise_5),
    ]

    if len(sys.argv) > 1:
        try:
            idx = int(sys.argv[1]) - 1
            if 0 <= idx < len(solutions):
                name, func = solutions[idx]
                print(f"\nRunning {name}...\n")
                func()
            else:
                print(f"Invalid exercise number. Use 1-{len(solutions)}")
        except ValueError:
            print("Usage: python exercise_day_62.py [exercise_number]")
    else:
        for name, func in solutions:
            print(f"\nRunning {name}...")
            func()
