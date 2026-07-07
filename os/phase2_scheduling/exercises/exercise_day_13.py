"""
Exercise -- Day 13: Context Switching
======================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_13.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is typically the LARGEST cost component of a context switch on
    modern hardware?
    A) Saving and restoring CPU registers
    B) Cache and TLB pollution (indirect costs)
    C) Updating the process state in the PCB
    D) Running the scheduler algorithm

Q2: Which type of context switch does NOT require a TLB flush?
    A) Switching between two single-threaded processes
    B) Switching between two threads in the SAME process
    C) Switching from a user process to kernel mode
    D) Switching between two processes with different page tables

Q3: In /proc/[pid]/status on Linux, a high "nonvoluntary_ctxt_switches"
    count for a CPU-bound HFT thread likely indicates:
    A) The thread is performing too many system calls
    B) The thread is being preempted by the scheduler (bad for latency)
    C) The thread is voluntarily yielding too often
    D) The thread has excellent CPU affinity configuration

Q4: What does PCID (Process Context Identifier) do?
    A) Assigns a unique ID to each process for scheduling
    B) Tags TLB entries so they don't need to be flushed on context switch
    C) Identifies which CPU core a process is pinned to
    D) Tracks the number of context switches per process

Q5: In an HFT system, which combination BEST minimizes context switch
    impact on a critical trading thread?
    A) Nice value -20 + large time slice
    B) SCHED_FIFO + isolcpus + CPU pinning
    C) SCHED_RR + thread pooling
    D) SCHED_OTHER + cgroups CPU quota

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The direct cost of saving/restoring registers is small (dozens of
        nanoseconds). The real killer is the indirect cost: the new process
        has a cold cache and cold TLB. Refilling L1/L2 cache lines and TLB
        entries causes thousands of extra memory accesses, dominating total
        context switch cost by 10-100x over direct register save/restore.

Q2 = B  Threads within the same process share the same virtual address
        space and therefore the same page tables. Since the TLB maps
        virtual-to-physical addresses using page table entries, no flush
        is needed. Cross-process switches (A, D) require a TLB flush
        because page tables differ.

Q3 = B  nonvoluntary_ctxt_switches counts how many times the kernel
        preempted the thread (took the CPU away). For a CPU-bound HFT
        thread, this means the scheduler is interrupting the critical
        path -- introducing jitter and cache pollution. The fix: use
        SCHED_FIFO, CPU isolation, and pinning.

Q4 = B  PCID tags each TLB entry with a process identifier so the CPU
        can keep TLB entries from multiple processes simultaneously.
        On context switch, the CPU just switches the active PCID tag
        instead of flushing the entire TLB. Intel introduced PCID
        support and it became critical after Meltdown mitigations
        increased TLB flush frequency.

Q5 = B  SCHED_FIFO gives the thread highest real-time priority so it is
        never preempted by normal processes. isolcpus removes cores from
        the general scheduler so no other work lands on them. CPU pinning
        (sched_setaffinity) locks the thread to the isolated core. This
        triple combination virtually eliminates involuntary context
        switches on the critical trading path.
"""

import os
import sys
import time
import platform
import resource
import multiprocessing
from collections import OrderedDict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Measure Context Switch Time (Pipe Ping-Pong)
# =============================================================================
def exercise_1(num_iterations=10000):
    """
    TODO: Measure the approximate cost of a context switch using pipe
    ping-pong between a parent and child process.

    Approach:
        1. Create two pipes: parent_to_child and child_to_parent.
        2. Fork a child process (use multiprocessing or os.fork).
        3. Parent writes a byte to parent_to_child, child reads it,
           child writes a byte to child_to_parent, parent reads it.
        4. Repeat num_iterations times, measuring total elapsed time.
        5. Each round-trip involves ~2 context switches.

    Args:
        num_iterations: Number of ping-pong round trips to perform.

    Returns:
        dict with:
            {"total_time_us": float,    # total elapsed time in microseconds
             "avg_switch_us": float,    # estimated avg context switch time
             "num_iterations": int}

    Hints:
        - Use os.pipe() to create pipes.
        - Use multiprocessing.Process for portability (works on macOS).
        - Use time.perf_counter_ns() for high-resolution timing.
        - avg_switch_us ~= total_time / (num_iterations * 2)
    """
    pass


# =============================================================================
# EXERCISE 2: Analyze Context Switch Counts
# =============================================================================
def exercise_2(pid=None):
    """
    TODO: Read the voluntary and involuntary context switch counts for
    a given process.

    On Linux:
        Parse /proc/[pid]/status for:
            voluntary_ctxt_switches: <count>
            nonvoluntary_ctxt_switches: <count>

    On macOS:
        Use resource.getrusage(resource.RUSAGE_SELF) which provides:
            ru_nvcsw  (voluntary context switches)
            ru_nivcsw (involuntary context switches)
        Note: on macOS, pid parameter is ignored; only self is available.

    Args:
        pid: Process ID to query (default: current process).
             On macOS, only the current process is supported.

    Returns:
        dict with:
            {"voluntary": int,
             "involuntary": int,
             "platform": str}   # "linux" or "darwin"
    """
    pass


# =============================================================================
# EXERCISE 3: Calculate Total Context Switch Overhead
# =============================================================================
def exercise_3(switch_rate_per_sec, direct_cost_us, cache_miss_penalty_us,
               working_set_cache_lines, cache_line_miss_rate_after_switch):
    """
    TODO: Calculate the total cost of context switching, including both
    direct costs (register save/restore, scheduler) and indirect costs
    (cache/TLB pollution).

    Args:
        switch_rate_per_sec:  How many context switches happen per second.
        direct_cost_us:       Direct cost of one context switch (microseconds).
        cache_miss_penalty_us: Cost of one cache miss (microseconds).
        working_set_cache_lines: Number of cache lines in the working set.
        cache_line_miss_rate_after_switch: Fraction of cache lines that miss
            after a context switch (0.0 to 1.0).

    Returns:
        dict with:
            {"direct_cost_per_sec_us": float,
             "indirect_cost_per_switch_us": float,
             "indirect_cost_per_sec_us": float,
             "total_cost_per_sec_us": float,
             "overhead_pct": float}  # total_cost / 1_000_000 * 100

    Formulas:
        direct_cost_per_sec = switch_rate * direct_cost
        indirect_per_switch = working_set_lines * miss_rate * miss_penalty
        indirect_cost_per_sec = switch_rate * indirect_per_switch
        total = direct + indirect per sec
        overhead_pct = (total_us / 1_000_000) * 100
    """
    pass


# =============================================================================
# EXERCISE 4: Simulate Cache Pollution Effects
# =============================================================================
def exercise_4(array_size=1_000_000, polluter_size=2_000_000):
    """
    TODO: Demonstrate how cache pollution from another "process" degrades
    performance, simulating the indirect cost of a context switch.

    Approach:
        1. Create a primary array of `array_size` integers.
        2. "Warm" the cache: iterate over the primary array, summing values.
           Time this operation (warm_cache_time).
        3. Create a polluter array of `polluter_size` integers.
        4. "Pollute" the cache: iterate over the polluter array, summing it.
        5. Re-access the primary array and time it again (cold_cache_time).
        6. Calculate the slowdown factor.

    Args:
        array_size:   Number of elements in the primary working set.
        polluter_size: Number of elements in the cache polluter.

    Returns:
        dict with:
            {"warm_cache_time_ns": int,
             "cold_cache_time_ns": int,
             "slowdown_factor": float}

    Hints:
        - Use list(range(N)) for arrays.
        - Use time.perf_counter_ns() for timing.
        - Run the warm pass twice and use the second timing to ensure
          the cache is truly warm.
    """
    pass


# =============================================================================
# EXERCISE 5: Optimal Task-to-Core Assignment
# =============================================================================
def exercise_5(tasks, num_isolated_cores=2, num_general_cores=4):
    """
    TODO: Given a list of tasks, assign them to cores to minimize context
    switch impact on latency-critical tasks.

    Args:
        tasks: list of dicts, each with:
            {"name": str,
             "cpu_burst_ms": float,
             "io_burst_ms": float,
             "priority": str}       # "critical", "high", "normal", "low"
        num_isolated_cores: Number of cores reserved (isolcpus) for
            critical tasks.
        num_general_cores: Number of cores available for all other tasks.

    Returns:
        dict with:
            {"isolated_assignments": dict,  # core_id -> [task_names]
             "general_assignments": dict,   # core_id -> [task_names]
             "warnings": list of str}       # any issues detected

    Strategy:
        - Critical-priority tasks go on isolated cores (1 task per core).
        - If more critical tasks than isolated cores, warn about contention.
        - High/normal/low tasks go on general cores, distributed by load.
        - I/O-bound tasks (io_burst > cpu_burst) can share cores more
          freely since they spend time waiting.
        - CPU-bound non-critical tasks should be spread across general
          cores to minimize preemption.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


def _child_ping_pong(read_fd, write_fd, num_iterations):
    """Child process worker for pipe ping-pong."""
    for _ in range(num_iterations):
        os.read(read_fd, 1)
        os.write(write_fd, b"x")
    os.close(read_fd)
    os.close(write_fd)


def solution_1(num_iterations=10000):
    """Measure context switch time via pipe ping-pong."""
    # Create two pipes: parent->child and child->parent
    p2c_r, p2c_w = os.pipe()
    c2p_r, c2p_w = os.pipe()

    # Use a 'fork' context so the child inherits the pipe file descriptors.
    # The default start method on macOS is 'spawn', which fork+execs a fresh
    # interpreter; the os.pipe() fds are non-inheritable (O_CLOEXEC) and would
    # be closed across the exec, causing both processes to block on reads.
    ctx = multiprocessing.get_context("fork")
    child = ctx.Process(
        target=_child_ping_pong,
        args=(p2c_r, c2p_w, num_iterations),
    )
    child.start()

    # Close unused ends in parent
    os.close(p2c_r)
    os.close(c2p_w)

    # Warm up
    for _ in range(100):
        os.write(p2c_w, b"x")
        os.read(c2p_r, 1)

    # Timed ping-pong
    actual_iters = num_iterations - 100
    start = time.perf_counter_ns()
    for _ in range(actual_iters):
        os.write(p2c_w, b"x")
        os.read(c2p_r, 1)
    elapsed_ns = time.perf_counter_ns() - start

    os.close(p2c_w)
    os.close(c2p_r)
    child.join()

    total_us = elapsed_ns / 1000.0
    # Each round trip has ~2 context switches (parent->child, child->parent)
    avg_switch_us = total_us / (actual_iters * 2)

    result = {
        "total_time_us": round(total_us, 2),
        "avg_switch_us": round(avg_switch_us, 2),
        "num_iterations": actual_iters,
    }

    print(f"  Pipe ping-pong context switch measurement:")
    print(f"    Iterations:        {actual_iters}")
    print(f"    Total time:        {total_us:,.0f} us")
    print(f"    Avg per switch:    {avg_switch_us:.2f} us")
    print(f"    (includes pipe overhead -- true ctx switch is lower)")
    return result


def solution_2(pid=None):
    """Read context switch counts for a process."""
    system = platform.system().lower()

    if system == "linux":
        if pid is None:
            pid = os.getpid()
        vol = 0
        invol = 0
        status_path = f"/proc/{pid}/status"
        try:
            with open(status_path, "r") as f:
                for line in f:
                    if line.startswith("voluntary_ctxt_switches:"):
                        vol = int(line.split(":")[1].strip())
                    elif line.startswith("nonvoluntary_ctxt_switches:"):
                        invol = int(line.split(":")[1].strip())
        except FileNotFoundError:
            print(f"  WARNING: {status_path} not found. PID {pid} may not exist.")
            vol, invol = -1, -1

        result = {"voluntary": vol, "involuntary": invol, "platform": "linux"}

    elif system == "darwin":
        # macOS: resource.getrusage only supports current process
        usage = resource.getrusage(resource.RUSAGE_SELF)
        vol = usage.ru_nvcsw
        invol = usage.ru_nivcsw
        result = {"voluntary": vol, "involuntary": invol, "platform": "darwin"}

    else:
        print(f"  WARNING: Unsupported platform '{system}'. Returning zeros.")
        result = {"voluntary": 0, "involuntary": 0, "platform": system}

    print(f"  Context switch counts (platform: {result['platform']}):")
    if pid is not None and system == "linux":
        print(f"    PID:                  {pid}")
    else:
        print(f"    PID:                  {os.getpid()} (self)")
    print(f"    Voluntary switches:   {result['voluntary']}")
    print(f"    Involuntary switches: {result['involuntary']}")
    return result


def solution_3(switch_rate_per_sec, direct_cost_us, cache_miss_penalty_us,
               working_set_cache_lines, cache_line_miss_rate_after_switch):
    """Calculate total context switch overhead including cache pollution."""
    direct_per_sec = switch_rate_per_sec * direct_cost_us

    indirect_per_switch = (working_set_cache_lines
                           * cache_line_miss_rate_after_switch
                           * cache_miss_penalty_us)

    indirect_per_sec = switch_rate_per_sec * indirect_per_switch

    total_per_sec = direct_per_sec + indirect_per_sec

    # 1 second = 1_000_000 microseconds
    overhead_pct = (total_per_sec / 1_000_000) * 100

    result = {
        "direct_cost_per_sec_us": round(direct_per_sec, 2),
        "indirect_cost_per_switch_us": round(indirect_per_switch, 2),
        "indirect_cost_per_sec_us": round(indirect_per_sec, 2),
        "total_cost_per_sec_us": round(total_per_sec, 2),
        "overhead_pct": round(overhead_pct, 4),
    }

    print(f"  Context Switch Overhead Analysis:")
    print(f"    Switch rate:          {switch_rate_per_sec}/sec")
    print(f"    Direct cost/switch:   {direct_cost_us} us")
    print(f"    Direct cost/sec:      {direct_per_sec:,.0f} us")
    print(f"    Cache lines:          {working_set_cache_lines}")
    print(f"    Miss rate after sw:   {cache_line_miss_rate_after_switch:.1%}")
    print(f"    Miss penalty:         {cache_miss_penalty_us} us")
    print(f"    Indirect cost/switch: {indirect_per_switch:,.0f} us")
    print(f"    Indirect cost/sec:    {indirect_per_sec:,.0f} us")
    print(f"    Total cost/sec:       {total_per_sec:,.0f} us")
    print(f"    CPU overhead:         {overhead_pct:.4f}%")
    return result


def solution_4(array_size=1_000_000, polluter_size=2_000_000):
    """Demonstrate cache pollution effects on memory access time."""
    # Create primary working set
    primary = list(range(array_size))

    # Warm pass 1 (load into cache)
    s = 0
    for x in primary:
        s += x

    # Warm pass 2 (now truly warm)
    start = time.perf_counter_ns()
    s = 0
    for x in primary:
        s += x
    warm_ns = time.perf_counter_ns() - start

    # Pollute the cache with a different large array
    polluter = list(range(polluter_size))
    s = 0
    for x in polluter:
        s += x

    # Re-access primary (cache is now cold for this data)
    start = time.perf_counter_ns()
    s = 0
    for x in primary:
        s += x
    cold_ns = time.perf_counter_ns() - start

    slowdown = cold_ns / warm_ns if warm_ns > 0 else 0.0

    result = {
        "warm_cache_time_ns": warm_ns,
        "cold_cache_time_ns": cold_ns,
        "slowdown_factor": round(slowdown, 2),
    }

    print(f"  Cache Pollution Simulation:")
    print(f"    Primary array:  {array_size:,} elements")
    print(f"    Polluter array: {polluter_size:,} elements")
    print(f"    Warm cache:     {warm_ns:,} ns ({warm_ns / 1e6:.2f} ms)")
    print(f"    Cold cache:     {cold_ns:,} ns ({cold_ns / 1e6:.2f} ms)")
    print(f"    Slowdown:       {slowdown:.2f}x")
    if slowdown > 1.0:
        print(f"    --> Cache pollution caused {slowdown:.2f}x slowdown!")
    else:
        print(f"    --> No measurable slowdown (try larger arrays)")
    return result


def solution_5(tasks, num_isolated_cores=2, num_general_cores=4):
    """Assign tasks to cores to minimize context switch impact."""
    warnings = []

    # Separate tasks by priority
    critical_tasks = [t for t in tasks if t["priority"] == "critical"]
    other_tasks = [t for t in tasks if t["priority"] != "critical"]

    # Assign critical tasks to isolated cores (1 per core)
    isolated_assignments = {}
    for i in range(num_isolated_cores):
        core_id = f"isolated_{i}"
        isolated_assignments[core_id] = []

    if len(critical_tasks) > num_isolated_cores:
        warnings.append(
            f"WARNING: {len(critical_tasks)} critical tasks but only "
            f"{num_isolated_cores} isolated cores -- contention will occur!"
        )

    for i, task in enumerate(critical_tasks):
        core_idx = i % num_isolated_cores
        core_id = f"isolated_{core_idx}"
        isolated_assignments[core_id].append(task["name"])

    # Classify other tasks as CPU-bound or IO-bound
    cpu_bound = []
    io_bound = []
    for t in other_tasks:
        if t["io_burst_ms"] > t["cpu_burst_ms"]:
            io_bound.append(t)
        else:
            cpu_bound.append(t)

    # Initialize general cores
    general_assignments = {}
    general_load = {}
    for i in range(num_general_cores):
        core_id = f"general_{i}"
        general_assignments[core_id] = []
        general_load[core_id] = 0.0

    # Spread CPU-bound tasks first (they need dedicated time)
    for task in sorted(cpu_bound, key=lambda t: t["cpu_burst_ms"], reverse=True):
        # Assign to least-loaded core
        min_core = min(general_load, key=general_load.get)
        general_assignments[min_core].append(task["name"])
        general_load[min_core] += task["cpu_burst_ms"]

    # I/O-bound tasks can share more freely
    for task in io_bound:
        min_core = min(general_load, key=general_load.get)
        general_assignments[min_core].append(task["name"])
        # I/O-bound tasks contribute less effective CPU load
        general_load[min_core] += task["cpu_burst_ms"] * 0.5

    # Check for overloaded general cores
    max_load = max(general_load.values()) if general_load else 0
    min_load = min(general_load.values()) if general_load else 0
    if max_load > 0 and max_load > min_load * 3:
        warnings.append(
            "WARNING: General cores have imbalanced load. "
            "Consider redistributing tasks."
        )

    result = {
        "isolated_assignments": isolated_assignments,
        "general_assignments": general_assignments,
        "warnings": warnings,
    }

    print(f"  Task-to-Core Assignment:")
    print(f"\n  Isolated Cores ({num_isolated_cores} cores, critical tasks):")
    for core_id, task_names in isolated_assignments.items():
        tasks_str = ", ".join(task_names) if task_names else "(empty)"
        print(f"    {core_id}: {tasks_str}")

    print(f"\n  General Cores ({num_general_cores} cores, other tasks):")
    for core_id, task_names in general_assignments.items():
        tasks_str = ", ".join(task_names) if task_names else "(empty)"
        load = general_load[core_id]
        print(f"    {core_id}: {tasks_str}  (load: {load:.1f} ms)")

    if warnings:
        print(f"\n  Warnings:")
        for w in warnings:
            print(f"    {w}")

    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 13: CONTEXT SWITCHING")
    print("=" * 60)

    # ------------------------------------------------------------------
    print("\n--- Solution 1: Context Switch Time Measurement ---")
    solution_1(num_iterations=5000)

    # ------------------------------------------------------------------
    print("\n--- Solution 2: Context Switch Counts ---")
    solution_2()

    # ------------------------------------------------------------------
    print("\n--- Solution 3: Context Switch Overhead Calculation ---")
    # Scenario: typical server with 1000 switches/sec
    print("\n  Scenario A: Typical server")
    solution_3(
        switch_rate_per_sec=1000,
        direct_cost_us=5,
        cache_miss_penalty_us=0.1,
        working_set_cache_lines=10000,
        cache_line_miss_rate_after_switch=0.3,
    )

    print("\n  Scenario B: HFT system with poor isolation")
    solution_3(
        switch_rate_per_sec=5000,
        direct_cost_us=3,
        cache_miss_penalty_us=0.05,
        working_set_cache_lines=50000,
        cache_line_miss_rate_after_switch=0.5,
    )

    # ------------------------------------------------------------------
    print("\n--- Solution 4: Cache Pollution Simulation ---")
    solution_4(array_size=500_000, polluter_size=1_000_000)

    # ------------------------------------------------------------------
    print("\n--- Solution 5: Optimal Task-to-Core Assignment ---")
    test_tasks = [
        {"name": "order_gateway", "cpu_burst_ms": 0.5, "io_burst_ms": 0.1,
         "priority": "critical"},
        {"name": "market_data", "cpu_burst_ms": 0.3, "io_burst_ms": 0.2,
         "priority": "critical"},
        {"name": "risk_engine", "cpu_burst_ms": 2.0, "io_burst_ms": 0.5,
         "priority": "high"},
        {"name": "position_tracker", "cpu_burst_ms": 1.0, "io_burst_ms": 3.0,
         "priority": "normal"},
        {"name": "logging", "cpu_burst_ms": 0.5, "io_burst_ms": 5.0,
         "priority": "low"},
        {"name": "monitoring", "cpu_burst_ms": 0.2, "io_burst_ms": 2.0,
         "priority": "low"},
        {"name": "backup", "cpu_burst_ms": 3.0, "io_burst_ms": 10.0,
         "priority": "low"},
    ]
    solution_5(test_tasks, num_isolated_cores=2, num_general_cores=4)

    print("\n  Oversubscribed scenario (3 critical, 1 isolated core):")
    oversubscribed = [
        {"name": "strat_A", "cpu_burst_ms": 0.5, "io_burst_ms": 0.1,
         "priority": "critical"},
        {"name": "strat_B", "cpu_burst_ms": 0.4, "io_burst_ms": 0.1,
         "priority": "critical"},
        {"name": "strat_C", "cpu_burst_ms": 0.6, "io_burst_ms": 0.1,
         "priority": "critical"},
    ]
    solution_5(oversubscribed, num_isolated_cores=1, num_general_cores=2)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
