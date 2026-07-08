#!/usr/bin/env python3
"""
DAY 11: LINUX CFS (COMPLETELY FAIR SCHEDULER)

=============================================================================
1. CFS OVERVIEW
=============================================================================

The Completely Fair Scheduler (CFS) replaced the O(1) scheduler in Linux
2.6.23 (October 2007), designed by Ingo Molnar. The core idea: give every
runnable process an "ideal" share of the CPU proportional to its weight.

"Completely Fair" means:
  - If N equal-weight tasks are running, each gets 1/N of the CPU.
  - Higher-weight tasks get proportionally more CPU time.
  - No fixed time slices -- the scheduler approximates an ideal
    multitasking CPU that runs all tasks simultaneously.

CFS does NOT use run queues with priority arrays like O(1). Instead, it
uses a single metric -- virtual runtime (vruntime) -- to decide who
runs next. The process with the smallest vruntime is always chosen.

=============================================================================
2. VIRTUAL RUNTIME (vruntime)
=============================================================================

vruntime is the central abstraction. It tracks how much "normalized" CPU
time a process has consumed:

    vruntime += delta_exec * (NICE_0_WEIGHT / weight)

Where:
  - delta_exec = actual wall-clock time the process ran
  - NICE_0_WEIGHT = 1024 (weight of a nice-0 process)
  - weight = the process's weight (from nice value)

Key insight: Higher-weight (higher-priority) processes accumulate vruntime
MORE SLOWLY, so they stay at the left side of the tree longer and get
picked more often.

Example:
  Process A: nice 0,  weight 1024  -> vruntime += delta * 1024/1024 = delta
  Process B: nice -5, weight 3121  -> vruntime += delta * 1024/3121 = 0.33*delta
  Process B accumulates vruntime 3x slower, so it gets ~3x more CPU.

=============================================================================
3. RED-BLACK TREE
=============================================================================

CFS organizes all runnable tasks in a red-black tree, keyed by vruntime:

                        [vruntime=50]  (BLACK)
                       /              \\
              [vruntime=30] (RED)    [vruntime=80] (RED)
              /           \\                  \\
      [vruntime=10] (BLK) [vruntime=40](BLK) [vruntime=90](BLK)
       ^
       |
       leftmost -- NEXT TO RUN

Why an RB-tree?
  - O(log n) insert and delete
  - Self-balancing: worst-case height is 2*log2(n+1)
  - Leftmost node (smallest vruntime) is cached for O(1) access
  - Better cache behavior than skip lists or heaps for this use case

The leftmost node is cached in cfs_rq->rb_leftmost for O(1) pick_next.

=============================================================================
4. NICE VALUES AND WEIGHTS
=============================================================================

Nice values range from -20 (highest priority) to +19 (lowest priority).
Each nice level changes the weight by a factor of ~1.25 (actually 1.2599).

This ratio ensures that the effect of changing nice by 1 is consistent
regardless of the starting nice value: a nice-0 vs nice-1 pair gets the
same CPU ratio (55:45) as a nice-10 vs nice-11 pair.

Actual weight table from kernel (sched_prio_to_weight[]):

    Nice  Weight  |  Nice  Weight  |  Nice  Weight  |  Nice  Weight
    ----  ------  |  ----  ------  |  ----  ------  |  ----  ------
    -20   88761   |  -10    9548   |    0    1024   |   10     110
    -19   71755   |   -9    7620   |    1     820   |   11      87
    -18   56483   |   -8    6100   |    2     655   |   12      70
    -17   46273   |   -7    4904   |    3     526   |   13      56
    -16   36291   |   -6    3906   |    4     423   |   14      45
    -15   29154   |   -5    3121   |    5     335   |   15      36
    -14   23254   |   -4    2501   |    6     272   |   16      29
    -13   18705   |   -3    1991   |    7     215   |   17      23
    -12   14949   |   -2    1586   |    8     172   |   18      18
    -11   11916   |   -1    1277   |    9     137   |   19      15

=============================================================================
5. TIME SLICE CALCULATION
=============================================================================

CFS does not assign fixed time slices. Instead, it uses:

  sched_latency = 6ms  (target scheduling period, for <= 8 tasks)
  min_granularity = 0.75ms  (minimum time a task runs before preemption)

  If nr_running > sched_latency / min_granularity (i.e., > 8):
      period = nr_running * min_granularity

  time_slice = period * (weight_i / total_weight)

Example with 3 tasks (nice 0, nice 0, nice 5):
  weights: 1024, 1024, 335  -> total = 2383
  period = 6ms (3 <= 8)
  slice_A = 6ms * 1024/2383 = 2.58ms
  slice_B = 6ms * 1024/2383 = 2.58ms
  slice_C = 6ms * 335/2383  = 0.84ms  (clamped to min_granularity)

=============================================================================
6. CFS INTERNALS
=============================================================================

Key structures:
  - struct sched_entity: per-task scheduling info (vruntime, load_weight,
    run_node for RB-tree, on_rq flag)
  - struct cfs_rq: per-CPU CFS run queue (rb_root, rb_leftmost,
    min_vruntime, nr_running, load total)
  - struct load_weight: { unsigned long weight; u32 inv_weight; }

Key functions:
  - calc_delta_fair(delta, se): computes vruntime delta
      = delta * NICE_0_WEIGHT / se->load.weight
  - update_curr(cfs_rq): updates current task's vruntime
  - pick_next_entity(cfs_rq): returns leftmost RB-tree node
  - place_entity(cfs_rq, se): sets initial vruntime for new/waking tasks
      to max(vruntime, min_vruntime - sched_latency/2) to prevent
      starvation of existing tasks by new arrivals
  - enqueue_entity / dequeue_entity: add/remove from RB-tree

min_vruntime: monotonically increasing value tracking the minimum vruntime
across all tasks. New tasks get vruntime = min_vruntime so they don't
starve existing tasks, but also don't have to "catch up" from zero.

=============================================================================
7. HFT PERSPECTIVE
=============================================================================

CFS is the default scheduler for SCHED_NORMAL (SCHED_OTHER) tasks. This
is what your trading code runs under unless you explicitly change it.

Why HFT cares:
  - Tail latency: CFS is "fair" but not "fast." A spike in runnable
    processes increases scheduling latency for everyone.
  - Nice values: Production trading processes are often niced to -20, but
    this only helps within CFS. Any SCHED_FIFO task preempts all CFS tasks.
  - Core isolation: HFT uses isolcpus + taskset to pin trading threads
    to dedicated cores, removing them from CFS's balancing entirely.
  - SCHED_FIFO: The real HFT move. SCHED_FIFO tasks always preempt CFS.
    Combined with CPU pinning, this gives deterministic latency.

Typical HFT stack:
  1. isolcpus=4,5,6,7 on boot (remove from CFS balancing)
  2. taskset -c 4 ./trading_engine (pin to isolated core)
  3. chrt -f 99 ./trading_engine (SCHED_FIFO, max priority)
  4. echo 1 > /proc/sys/kernel/sched_rt_runtime_us  (allow 100% RT)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q: How does CFS decide which process to run next?
A: CFS picks the process with the smallest vruntime from a red-black tree.
   The leftmost node is cached in cfs_rq->rb_leftmost for O(1) access.
   This process has received the least "fair share" of CPU so far.

Q: What is vruntime and how is it calculated?
A: vruntime = accumulated (delta_exec * NICE_0_WEIGHT / weight). It is
   a normalized measure of CPU consumption. Higher-weight processes
   accumulate vruntime more slowly, so they get scheduled more often.
   vruntime is in nanoseconds internally.

Q: Why does CFS use a red-black tree instead of a heap or sorted list?
A: RB-tree gives O(log n) insert AND delete (heaps are O(log n) delete
   only for the min, O(n) for arbitrary elements). CFS needs to remove
   the current task from an arbitrary position when it blocks. The
   leftmost pointer gives O(1) access to the minimum. RB-trees also
   provide good cache locality during tree walks.

Q: How do nice values affect CPU allocation in CFS?
A: Each nice level changes the weight by ~1.25x. The CPU share a process
   gets is proportional to its weight divided by the total weight of all
   runnable processes. Nice 0 = weight 1024. Nice -20 = weight 88761
   (87x more CPU than nice 0; ~5917x more than nice 19 = weight 15).

Q: What happens when a new process is created under CFS?
A: The new process gets its vruntime initialized to the cfs_rq's
   min_vruntime (possibly adjusted by sched_latency/2). This ensures it
   does not starve existing processes by starting at vruntime 0, and
   does not get starved itself by starting with a huge vruntime.

Q: In HFT, why do firms move from CFS to SCHED_FIFO?
A: CFS provides fairness, not determinism. Under load, CFS scheduling
   latency grows as it must cycle through all runnable tasks within the
   scheduling period. SCHED_FIFO provides fixed-priority preemptive
   scheduling: a SCHED_FIFO task always preempts any CFS task, and among
   SCHED_FIFO tasks, the highest priority wins. Combined with CPU
   isolation, this eliminates scheduling jitter.
"""

import os
import sys
import time
import heapq
import platform
import threading
import subprocess
from collections import namedtuple

# ---------------------------------------------------------------------------
# Linux CFS weight table (from kernel/sched/core.c: sched_prio_to_weight)
# Indexed by nice value: nice_to_weight[nice + 20]
# ---------------------------------------------------------------------------
NICE_TO_WEIGHT = {
    -20: 88761, -19: 71755, -18: 56483, -17: 46273, -16: 36291,
    -15: 29154, -14: 23254, -13: 18705, -12: 14949, -11: 11916,
    -10:  9548,  -9:  7620,  -8:  6100,  -7:  4904,  -6:  3906,
     -5:  3121,  -4:  2501,  -3:  1991,  -2:  1586,  -1:  1277,
      0:  1024,   1:   820,   2:   655,   3:   526,   4:   423,
      5:   335,   6:   272,   7:   215,   8:   172,   9:   137,
     10:   110,  11:    87,  12:    70,  13:    56,  14:    45,
     15:    36,  16:    29,  17:    23,  18:    18,  19:    15,
}

NICE_0_WEIGHT = 1024
SCHED_LATENCY_MS = 6.0       # Target scheduling period (ms)
MIN_GRANULARITY_MS = 0.75    # Minimum preemption granularity (ms)


# ===========================================================================
# DEMO 1: vruntime Calculation Simulation
# ===========================================================================

def demo_1():
    """Simulate CFS vruntime accumulation for processes with different nice values."""
    print("=" * 60)
    print("DEMO 1: VRUNTIME CALCULATION SIMULATION")
    print("=" * 60)

    Process = namedtuple("Process", ["name", "nice", "weight", "vruntime"])

    procs = [
        Process("WebServer",     0,  NICE_TO_WEIGHT[0],   0.0),
        Process("TradingEngine", -10, NICE_TO_WEIGHT[-10], 0.0),
        Process("LogRotator",    10, NICE_TO_WEIGHT[10],  0.0),
        Process("DataFeed",      -5, NICE_TO_WEIGHT[-5],  0.0),
    ]

    print("\nInitial state:")
    print(f"  {'Process':<18} {'Nice':>5} {'Weight':>7} {'vruntime':>10}")
    print(f"  {'-'*18} {'-'*5} {'-'*7} {'-'*10}")
    for p in procs:
        print(f"  {p.name:<18} {p.nice:>5} {p.weight:>7} {p.vruntime:>10.2f}")

    # Simulate 10 rounds where each process runs for 1ms of actual CPU time
    DELTA_EXEC_MS = 1.0
    NUM_ROUNDS = 10

    print(f"\nSimulating {NUM_ROUNDS} rounds, each process gets {DELTA_EXEC_MS}ms actual CPU per round.")
    print("vruntime += delta_exec * (NICE_0_WEIGHT / weight)\n")

    updated = list(procs)
    for round_num in range(1, NUM_ROUNDS + 1):
        new_procs = []
        for p in updated:
            vruntime_delta = DELTA_EXEC_MS * (NICE_0_WEIGHT / p.weight)
            new_vruntime = p.vruntime + vruntime_delta
            new_procs.append(p._replace(vruntime=new_vruntime))
        updated = new_procs

    print(f"After {NUM_ROUNDS} rounds ({NUM_ROUNDS * DELTA_EXEC_MS}ms actual CPU each):")
    print(f"  {'Process':<18} {'Nice':>5} {'Weight':>7} {'vruntime (ms)':>14} {'Relative':>9}")
    print(f"  {'-'*18} {'-'*5} {'-'*7} {'-'*14} {'-'*9}")
    base_vruntime = updated[0].vruntime
    for p in updated:
        ratio = p.vruntime / base_vruntime if base_vruntime > 0 else 0
        print(f"  {p.name:<18} {p.nice:>5} {p.weight:>7} {p.vruntime:>14.4f} {ratio:>8.2f}x")

    print("\n  --> TradingEngine (nice -10) accumulated vruntime ~9x slower than LogRotator (nice 10).")
    print("  --> In real CFS, TradingEngine would be picked to run ~9x more often.")
    print()


# ===========================================================================
# DEMO 2: Simplified CFS Scheduler (Sorted-List RB-Tree Stand-in)
# ===========================================================================

def demo_2():
    """Implement a simplified CFS scheduler using a heap as RB-tree stand-in."""
    print("=" * 60)
    print("DEMO 2: SIMPLIFIED CFS SCHEDULER SIMULATION")
    print("=" * 60)

    class SchedEntity:
        """Represents a sched_entity in the kernel."""
        __slots__ = ("pid", "name", "nice", "weight", "vruntime",
                     "exec_time_ms", "remaining_work_ms")

        def __init__(self, pid, name, nice, work_ms):
            self.pid = pid
            self.name = name
            self.nice = nice
            self.weight = NICE_TO_WEIGHT[nice]
            self.vruntime = 0.0
            self.exec_time_ms = 0.0
            self.remaining_work_ms = work_ms

        def __lt__(self, other):
            return self.vruntime < other.vruntime

        def __repr__(self):
            return f"SE(pid={self.pid}, {self.name}, nice={self.nice}, vr={self.vruntime:.3f})"

    class CFSRunQueue:
        """Simplified CFS run queue using a min-heap (stands in for RB-tree)."""

        def __init__(self):
            self._heap = []           # min-heap keyed by vruntime
            self.min_vruntime = 0.0
            self.nr_running = 0
            self.total_weight = 0

        def enqueue(self, se):
            """enqueue_entity: add task to the tree."""
            # New tasks get min_vruntime to avoid starvation
            se.vruntime = max(se.vruntime, self.min_vruntime)
            heapq.heappush(self._heap, se)
            self.nr_running += 1
            self.total_weight += se.weight

        def pick_next(self):
            """pick_next_entity: return leftmost (smallest vruntime)."""
            if not self._heap:
                return None
            se = heapq.heappop(self._heap)
            self.nr_running -= 1
            self.total_weight -= se.weight
            return se

        def put_prev(self, se):
            """put_prev_entity: re-insert after running."""
            self.enqueue(se)

        def calc_time_slice(self, se):
            """Calculate ideal time slice for this entity."""
            if self.nr_running == 0:
                total_w = se.weight
                nr = 1
            else:
                total_w = self.total_weight + se.weight
                nr = self.nr_running + 1

            if nr <= int(SCHED_LATENCY_MS / MIN_GRANULARITY_MS):
                period = SCHED_LATENCY_MS
            else:
                period = nr * MIN_GRANULARITY_MS

            time_slice = period * (se.weight / total_w)
            return max(time_slice, MIN_GRANULARITY_MS)

        def update_min_vruntime(self, current_vr):
            """Track monotonically increasing min_vruntime."""
            candidates = [current_vr]
            if self._heap:
                candidates.append(self._heap[0].vruntime)
            new_min = min(candidates)
            self.min_vruntime = max(self.min_vruntime, new_min)

    # Create tasks
    tasks = [
        SchedEntity(1, "market_data", -5, 8.0),
        SchedEntity(2, "order_mgr",    0, 6.0),
        SchedEntity(3, "logger",       5, 10.0),
        SchedEntity(4, "risk_check",  -2, 5.0),
    ]

    cfs = CFSRunQueue()
    for t in tasks:
        cfs.enqueue(t)

    print(f"\nTasks: {[(t.name, f'nice={t.nice}', f'work={t.remaining_work_ms}ms') for t in tasks]}")
    print(f"Scheduling with sched_latency={SCHED_LATENCY_MS}ms, min_granularity={MIN_GRANULARITY_MS}ms\n")

    step = 0
    completed = []
    print(f"  {'Step':>4} | {'Picked':<14} | {'Slice':>7} | {'Ran':>7} | {'vruntime':>9} | {'Remaining':>9}")
    print(f"  {'-'*4}-+-{'-'*14}-+-{'-'*7}-+-{'-'*7}-+-{'-'*9}-+-{'-'*9}")

    while True:
        current = cfs.pick_next()
        if current is None:
            break

        time_slice = cfs.calc_time_slice(current)
        actual_run = min(time_slice, current.remaining_work_ms)

        # Update vruntime
        vruntime_delta = actual_run * (NICE_0_WEIGHT / current.weight)
        current.vruntime += vruntime_delta
        current.exec_time_ms += actual_run
        current.remaining_work_ms -= actual_run

        cfs.update_min_vruntime(current.vruntime)
        step += 1

        print(f"  {step:>4} | {current.name:<14} | {time_slice:>6.3f}ms | "
              f"{actual_run:>6.3f}ms | {current.vruntime:>8.3f} | {current.remaining_work_ms:>8.3f}ms")

        if current.remaining_work_ms > 0:
            cfs.put_prev(current)
        else:
            completed.append(current)

        if step > 60:
            print("  ... (truncated)")
            break

    print(f"\nCompletion order and total execution times:")
    all_tasks = completed + [se for se in [cfs.pick_next()] if se] + list(cfs._heap)
    # Drain remaining
    while True:
        t = cfs.pick_next()
        if t is None:
            break
        all_tasks.append(t)

    for t in sorted(all_tasks, key=lambda x: x.exec_time_ms, reverse=True):
        print(f"  {t.name:<14} nice={t.nice:>3}  exec={t.exec_time_ms:.3f}ms  final_vruntime={t.vruntime:.3f}")
    print()


# ===========================================================================
# DEMO 3: Nice Value Effects on CPU Time (Live Measurement)
# ===========================================================================

def demo_3():
    """Measure or simulate the effect of nice values on CPU share."""
    print("=" * 60)
    print("DEMO 3: NICE VALUE EFFECTS ON CPU TIME")
    print("=" * 60)

    is_linux = platform.system() == "Linux"
    is_root = os.geteuid() == 0 if hasattr(os, "geteuid") else False

    if is_linux and is_root:
        # On Linux as root, actually spawn processes with different nice values
        print("\n  Running on Linux as root -- measuring real nice value effects.")
        print("  Spawning CPU-bound workers at nice 0, 5, 10 for 2 seconds...\n")

        worker_script = (
            "import time, os; start=time.time(); count=0\n"
            "while time.time()-start < 2:\n"
            "    for _ in range(10000): pass\n"
            "    count += 1\n"
            "print(f'{os.getpid()} {os.nice(0)} {count}')\n"
        )

        procs = []
        for nice_val in [0, 5, 10]:
            p = subprocess.Popen(
                ["nice", "-n", str(nice_val), sys.executable, "-c", worker_script],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            procs.append((nice_val, p))

        results = []
        for nice_val, p in procs:
            stdout, _ = p.communicate(timeout=10)
            parts = stdout.decode().strip().split()
            if len(parts) == 3:
                results.append((nice_val, int(parts[2])))

        if results:
            max_count = max(r[1] for r in results)
            print(f"  {'Nice':>5} | {'Iterations':>12} | {'Relative Share':>15}")
            print(f"  {'-'*5}-+-{'-'*12}-+-{'-'*15}")
            for nice_val, count in results:
                share = count / max_count * 100
                print(f"  {nice_val:>5} | {count:>12} | {share:>14.1f}%")
    else:
        # Simulation mode
        env_desc = "macOS" if platform.system() == "Darwin" else "Linux (non-root)"
        print(f"\n  Running on {env_desc} -- simulating nice value effects.")
        print("  (Real nice value measurement requires Linux as root.)\n")

        print("  Theoretical CPU share based on CFS weight table:")
        print(f"  {'Nice':>5} | {'Weight':>7} | {'CPU Share':>10} | {'Relative to nice 0':>20}")
        print(f"  {'-'*5}-+-{'-'*7}-+-{'-'*10}-+-{'-'*20}")

        test_nices = [-20, -10, -5, 0, 5, 10, 19]
        total_weight = sum(NICE_TO_WEIGHT[n] for n in test_nices)
        nice0_share = NICE_TO_WEIGHT[0] / total_weight

        for n in test_nices:
            w = NICE_TO_WEIGHT[n]
            share = w / total_weight * 100
            relative = (w / total_weight) / nice0_share
            marker = " <-- default" if n == 0 else ""
            print(f"  {n:>5} | {w:>7} | {share:>9.2f}% | {relative:>19.2f}x{marker}")

        # Also demonstrate actual os.nice() if available
        print("\n  Current process nice value:", end=" ")
        try:
            current_nice = os.nice(0)
            print(f"{current_nice}")
            print("  (os.nice(0) returns current nice without changing it)")
        except (OSError, AttributeError):
            print("unavailable on this platform")

    print()


# ===========================================================================
# DEMO 4: Time Slice Calculation for Various Scenarios
# ===========================================================================

def demo_4():
    """Calculate and display CFS time slices for different task configurations."""
    print("=" * 60)
    print("DEMO 4: CFS TIME SLICE CALCULATIONS")
    print("=" * 60)

    def calc_slices(task_nices):
        """Calculate time slices for a list of tasks identified by nice values."""
        weights = [NICE_TO_WEIGHT[n] for n in task_nices]
        total_weight = sum(weights)
        nr_running = len(task_nices)

        if nr_running <= int(SCHED_LATENCY_MS / MIN_GRANULARITY_MS):
            period = SCHED_LATENCY_MS
        else:
            period = nr_running * MIN_GRANULARITY_MS

        slices = []
        for i, (nice, weight) in enumerate(zip(task_nices, weights)):
            raw_slice = period * (weight / total_weight)
            actual_slice = max(raw_slice, MIN_GRANULARITY_MS)
            slices.append((nice, weight, raw_slice, actual_slice))

        return period, slices

    scenarios = [
        ("2 equal tasks (both nice 0)", [0, 0]),
        ("3 tasks (nice 0, 0, 5)", [0, 0, 5]),
        ("HFT scenario (nice -20, -10, 0, 10)", [-20, -10, 0, 10]),
        ("4 equal tasks", [0, 0, 0, 0]),
        ("12 tasks (all nice 0) -- exceeds sched_latency/min_gran", [0] * 12),
        ("Mixed HFT (nice -20, 0, 0, 0, 0, 10, 10, 19)", [-20, 0, 0, 0, 0, 10, 10, 19]),
    ]

    for desc, nices in scenarios:
        period, slices = calc_slices(nices)
        print(f"\n  Scenario: {desc}")
        print(f"  nr_running={len(nices)}, period={period:.2f}ms")
        print(f"  {'Nice':>5} | {'Weight':>7} | {'Raw Slice':>10} | {'Actual Slice':>13} | {'CPU %':>6}")
        print(f"  {'-'*5}-+-{'-'*7}-+-{'-'*10}-+-{'-'*13}-+-{'-'*6}")
        total_actual = sum(s[3] for s in slices)
        for nice, weight, raw, actual in slices:
            pct = actual / total_actual * 100
            clamped = " (clamped)" if actual > raw else ""
            print(f"  {nice:>5} | {weight:>7} | {raw:>9.3f}ms | {actual:>10.3f}ms{clamped:>3s} | {pct:>5.1f}%")

    print()


# ===========================================================================
# DEMO 5: Reading /proc/[pid]/sched Info (Linux) or Simulated (macOS)
# ===========================================================================

def demo_5():
    """Read scheduling information from /proc on Linux or simulate on macOS."""
    print("=" * 60)
    print("DEMO 5: PROCESS SCHEDULING INFORMATION")
    print("=" * 60)

    is_linux = platform.system() == "Linux"
    pid = os.getpid()

    if is_linux:
        print(f"\n  Running on Linux -- reading /proc/{pid}/sched")

        sched_path = f"/proc/{pid}/sched"
        try:
            with open(sched_path, "r") as f:
                content = f.read()
            print(f"\n  Contents of {sched_path}:")
            for line in content.strip().split("\n")[:25]:
                print(f"    {line}")
            if len(content.strip().split("\n")) > 25:
                print("    ... (truncated)")
        except (FileNotFoundError, PermissionError) as e:
            print(f"  Could not read {sched_path}: {e}")

        # Also try to read scheduling policy
        print(f"\n  Reading /proc/{pid}/stat for scheduling info...")
        try:
            with open(f"/proc/{pid}/stat", "r") as f:
                stat = f.read().split()
            # Fields: pid, comm, state, ppid, pgrp, session, tty_nr, tpgid,
            #         flags, minflt, cminflt, majflt, cmajflt, utime, stime,
            #         cutime, cstime, priority, nice, num_threads, ...
            if len(stat) > 18:
                print(f"    PID:        {stat[0]}")
                print(f"    State:      {stat[2]}")
                print(f"    Priority:   {stat[17]}")
                print(f"    Nice:       {stat[18]}")
                print(f"    Threads:    {stat[19]}")
                utime = int(stat[13])
                stime = int(stat[14])
                hz = os.sysconf("SC_CLK_TCK")
                print(f"    User time:  {utime/hz:.3f}s")
                print(f"    Sys time:   {stime/hz:.3f}s")
        except (FileNotFoundError, PermissionError, ValueError) as e:
            print(f"    Could not read: {e}")

        # Check CFS bandwidth control
        print("\n  CFS bandwidth control (cgroup v2):")
        cfs_paths = [
            "/sys/fs/cgroup/cpu.max",
            "/sys/fs/cgroup/cpu/cpu.cfs_period_us",
            "/sys/fs/cgroup/cpu/cpu.cfs_quota_us",
        ]
        for path in cfs_paths:
            try:
                with open(path) as f:
                    val = f.read().strip()
                print(f"    {path}: {val}")
            except (FileNotFoundError, PermissionError):
                pass

    else:
        print(f"\n  Running on {platform.system()} -- /proc not available.")
        print(f"  Showing simulated CFS scheduling data for PID {pid}.\n")

        # Simulate what /proc/pid/sched would show
        print(f"  Simulated /proc/{pid}/sched (as it would appear on Linux):")
        print(f"  {'='*55}")
        sched_sim = [
            f"python3 ({pid}, #threads: 1)",
            "-" * 45,
            f"{'se.exec_start':<35}: {time.time()*1e6:>18.6f}",
            f"{'se.vruntime':<35}: {'12345678.901234':>18}",
            f"{'se.sum_exec_runtime':<35}: {'4567890.123456':>18}",
            f"{'se.nr_migrations':<35}: {'42':>18}",
            f"{'nr_switches':<35}: {'1337':>18}",
            f"{'nr_voluntary_switches':<35}: {'1200':>18}",
            f"{'nr_involuntary_switches':<35}: {'137':>18}",
            f"{'se.load.weight':<35}: {'1024':>18}",
            f"{'se.avg.load_sum':<35}: {'47742':>18}",
            f"{'se.avg.runnable_sum':<35}: {'47742':>18}",
            f"{'se.avg.util_sum':<35}: {'47742':>18}",
            f"{'policy':<35}: {'0':>18}",
            f"{'prio':<35}: {'120':>18}",
        ]
        for line in sched_sim:
            print(f"    {line}")

        print(f"\n  Key fields explained:")
        print(f"    se.vruntime:                CFS virtual runtime (nanoseconds)")
        print(f"    se.sum_exec_runtime:        Total actual CPU time (nanoseconds)")
        print(f"    nr_voluntary_switches:      Task voluntarily gave up CPU (I/O, sleep)")
        print(f"    nr_involuntary_switches:    Task was preempted by scheduler")
        print(f"    se.load.weight:             1024 = nice 0 (default)")
        print(f"    policy:                     0 = SCHED_NORMAL (CFS)")
        print(f"    prio:                       120 = nice 0 (prio = 120 + nice)")

        # Show real info available on macOS
        print(f"\n  Actual scheduling info available on macOS:")
        try:
            result = subprocess.run(
                ["ps", "-o", "pid,ni,pri,stat,time,command", "-p", str(pid)],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    print(f"    {line}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("    (ps command not available)")

    print()


# ===========================================================================
# MAIN
# ===========================================================================

if __name__ == "__main__":
    print()
    print("=" * 60)
    print("  DAY 11: LINUX CFS (COMPLETELY FAIR SCHEDULER)")
    print("=" * 60)
    print()

    demo_1()
    demo_2()
    demo_3()
    demo_4()
    demo_5()

    print("=" * 60)
    print("  KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. CFS uses vruntime (virtual runtime) to ensure proportional
     fairness. The process with the smallest vruntime runs next.

  2. Higher-weight processes (lower nice) accumulate vruntime more
     slowly, so they get scheduled more often and receive more CPU.

  3. The red-black tree provides O(log n) insert/delete with O(1)
     access to the leftmost (minimum vruntime) node.

  4. Time slices are dynamic: time_slice = period * (weight / total_weight).
     The period grows when there are many runnable tasks.

  5. In HFT, CFS is the starting point but not the destination.
     Production trading systems use SCHED_FIFO + CPU isolation
     (isolcpus + taskset + chrt) to eliminate scheduling jitter.

  6. Nice values follow an exponential weight curve (~1.25x per level).
     Nice -20 gets ~5900x more CPU than nice 19.

  7. New processes start with vruntime = min_vruntime to prevent
     both starvation of existing tasks and disadvantage to new ones.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "CFS Scheduler" — vruntime, the red-black runqueue,
#   and nice-to-weight mapping (Ingo Molnar's CFS).
#   https://docs.kernel.org/scheduler/sched-design-CFS.html
# - sched(7) — Linux scheduling policies: SCHED_OTHER, nice, weights.
#   https://man7.org/linux/man-pages/man7/sched.7.html
# - LWN, "An EEVDF CPU scheduler for Linux" — the eligibility/virtual-
#   deadline model that replaced CFS in 6.6.
#   https://lwn.net/Articles/925371/
# =============================================================================
