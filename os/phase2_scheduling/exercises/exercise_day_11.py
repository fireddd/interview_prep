"""
Exercise -- Day 11: CFS (Completely Fair Scheduler)
=====================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_11.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What data structure does CFS use to organize runnable tasks, and why
    was it chosen over alternatives like a sorted linked list?

    A) A hash table, because O(1) lookup by PID is the dominant operation
    B) A red-black tree keyed by vruntime, because it guarantees O(log N)
       insert, delete, and O(1) access to the leftmost (smallest) element
    C) A min-heap, because extracting the minimum vruntime is O(1)
    D) A doubly-linked list sorted by priority, matching the O(1) scheduler

Q2: A process with nice value 0 (weight 1024) runs for 10 ms of wall-clock
    time. What is its vruntime increment?

    A) 10 ms, because vruntime equals wall-clock time for nice-0 tasks
    B) 10 * 1024 ms, because vruntime is scaled up by the weight
    C) 10 / 1024 ms, because vruntime is divided by the weight
    D) 0 ms, because nice-0 is the baseline and accumulates no vruntime

Q3: Process A has nice -5 (weight 3121) and process B has nice 5 (weight
    335). Both are CPU-bound and the only runnable tasks. Approximately
    what fraction of CPU time does process A receive?

    A) 50% -- CFS always divides time equally regardless of weight
    B) About 90.3% -- proportional to 3121 / (3121 + 335)
    C) About 75% -- nice values map linearly to CPU shares
    D) 100% -- higher-weight processes fully preempt lower ones

Q4: How does CFS calculate a task's ideal time slice (scheduling period)?

    A) Fixed quantum of 4 ms for all tasks regardless of weight or load
    B) sched_latency * (task_weight / total_weight_of_all_runnable_tasks),
       floored at min_granularity
    C) sched_latency / nr_running, with no minimum bound
    D) The task's nice value converted directly to milliseconds

Q5: An HFT market-data handler runs at nice -20 (weight 88761) alongside
    nine housekeeping threads at nice 19 (weight 15 each). With
    sched_latency = 6 ms, what is the market-data handler's time slice?

    A) 0.6 ms -- equal share among 10 tasks
    B) Approximately 5.991 ms -- its weight dominates the total
    C) 6.0 ms -- it gets the entire scheduling period
    D) 0.75 ms -- clamped to min_granularity

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  CFS uses a red-black tree (rbtree) keyed by vruntime. The rbtree
        gives O(log N) insert and delete while caching a pointer to the
        leftmost node for O(1) pick-next. A min-heap would give O(1)
        find-min but O(log N) delete-arbitrary (needed when a task blocks).
        A sorted list is O(N) insert. The rbtree balances all operations.

Q2 = A  vruntime increments by: delta_exec * (NICE_0_WEIGHT / task_weight).
        For nice 0, task_weight = 1024 = NICE_0_WEIGHT, so the ratio is 1.
        vruntime advances at wall-clock rate for the reference nice level.

Q3 = B  CPU share is proportional to weight. A gets 3121/(3121+335) = 90.3%
        and B gets 335/(3121+335) = 9.7%. The nice-value-to-weight table is
        designed so that each nice step changes CPU share by roughly 10%.

Q4 = B  The ideal time slice is sched_latency * (task_weight / sum_of_all_
        weights). If the resulting slice is below min_granularity, CFS
        extends the total period beyond sched_latency so every task gets
        at least min_granularity.

Q5 = B  Total weight = 88761 + 9*15 = 88896. Time slice for the handler =
        6 * (88761/88896) = 5.991 ms. The handler's weight so dominates
        that it receives nearly the entire scheduling period, which is
        exactly the kind of priority advantage HFT firms achieve via nice.
"""

import heapq
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Linux CFS Weight Table (nice value -> weight)
# =============================================================================

NICE_TO_WEIGHT = {
    -20: 88761, -19: 71755, -18: 56483, -17: 46273, -16: 36291,
    -15: 29154, -14: 23254, -13: 18705, -12: 14949, -11: 11916,
    -10: 9548,  -9: 7620,   -8: 6100,   -7: 4904,   -6: 3906,
    -5: 3121,   -4: 2501,   -3: 1991,   -2: 1586,   -1: 1277,
     0: 1024,    1: 820,     2: 655,     3: 526,     4: 423,
     5: 335,     6: 272,     7: 215,     8: 172,     9: 137,
    10: 110,    11: 87,     12: 70,     13: 56,     14: 45,
    15: 36,     16: 29,     17: 23,     18: 18,     19: 15,
}

NICE_0_WEIGHT = 1024


# =============================================================================
# EXERCISE 1: vruntime Calculation
# =============================================================================
def exercise_1():
    """
    Given a list of processes as (name, nice_value, actual_runtime_ms) tuples,
    calculate each process's vruntime.

    vruntime = actual_runtime * (NICE_0_WEIGHT / task_weight)

    TODO:
        1. For each process, look up its weight from NICE_TO_WEIGHT.
        2. Compute vruntime using the formula above.
        3. Return a list of (name, vruntime) tuples sorted by vruntime
           ascending (the process CFS would schedule next is first).
    """
    pass


# =============================================================================
# EXERCISE 2: Simplified CFS Scheduler
# =============================================================================
def exercise_2():
    """
    Implement a simplified CFS run queue using a min-heap keyed by vruntime.

    TODO:
        1. Create a CFSRunQueue class with these methods:
           - enqueue(name, nice, vruntime): add a task to the run queue
           - pick_next(): remove and return the task with the smallest vruntime
           - put_prev(name, nice, new_vruntime): re-enqueue a task after it ran
           - size(): return number of tasks in the queue
        2. Use heapq internally. Heap entries should be (vruntime, name, nice).
        3. Simulate: enqueue 4 processes (nice values 0, 0, 5, -5) all with
           vruntime=0. Run 8 scheduling rounds where each picked task runs
           for 1 ms and its vruntime is updated accordingly before re-enqueue.
        4. Print each scheduling decision and return the list of
           (round, picked_name, vruntime_after) tuples.
    """
    pass


# =============================================================================
# EXERCISE 3: Time Slice Calculation
# =============================================================================
def exercise_3():
    """
    Given N processes with nice values, compute each process's time slice.

    Rules:
        - sched_latency = 6.0 ms (the target scheduling period)
        - min_granularity = 0.75 ms
        - If nr_running * min_granularity > sched_latency, use
          nr_running * min_granularity as the effective period instead.
        - Each task's slice = period * (task_weight / total_weight)

    TODO:
        1. Accept a list of (name, nice_value) tuples.
        2. Compute the effective scheduling period.
        3. Compute each task's time slice.
        4. Return a list of (name, nice, weight, slice_ms) tuples.
    """
    pass


# =============================================================================
# EXERCISE 4: CFS Scheduling Simulation
# =============================================================================
def exercise_4():
    """
    Simulate CFS scheduling for a process trace and produce a timeline.

    Input: list of (name, arrival_time, burst_time, nice_value) tuples.
    Time unit: 1 ms. At each time unit, CFS picks the runnable task with
    the lowest vruntime. On ties, pick alphabetically by name.

    TODO:
        1. Maintain a set of runnable tasks (those that have arrived and
           have remaining burst time > 0).
        2. At each time step, pick the task with the smallest vruntime.
        3. Run it for 1 ms: subtract 1 from remaining burst, add the
           vruntime delta (1 ms * NICE_0_WEIGHT / task_weight).
        4. Check for new arrivals at each time step.
        5. Continue until all tasks have completed.
        6. Return the timeline as a list of (time, running_task_name) tuples,
           and a dict mapping task name to its completion time.
    """
    pass


# =============================================================================
# EXERCISE 5: CPU Share Prediction
# =============================================================================
def exercise_5():
    """
    Given a set of processes with nice values, predict the relative CPU share
    each process receives under CFS.

    TODO:
        1. Accept a list of (name, nice_value) tuples.
        2. Look up each process's weight from NICE_TO_WEIGHT.
        3. Calculate CPU share as: task_weight / total_weight * 100.
        4. Print a table with name, nice, weight, and predicted CPU%.
        5. Verify: demonstrate that changing nice by 1 shifts CPU share
           by roughly 10% relative to a competing nice-0 task.
        6. Return a list of (name, nice, weight, cpu_pct) tuples.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Calculate vruntime for a set of processes."""
    print("--- Exercise 1: vruntime Calculation ---\n")

    processes = [
        ("market_data", -10, 20.0),
        ("order_engine", -5, 15.0),
        ("risk_check", 0, 25.0),
        ("logger", 5, 30.0),
        ("backup", 10, 40.0),
    ]

    results = []
    print(f"  {'Name':<16} {'Nice':>5} {'Weight':>7} {'Runtime':>10} {'vruntime':>10}")
    print(f"  {'-' * 52}")

    for name, nice, runtime_ms in processes:
        weight = NICE_TO_WEIGHT[nice]
        vruntime = runtime_ms * (NICE_0_WEIGHT / weight)
        results.append((name, vruntime))
        print(f"  {name:<16} {nice:>5} {weight:>7} {runtime_ms:>8.1f}ms {vruntime:>9.3f}ms")

    results.sort(key=lambda x: x[1])
    print(f"\n  Sorted by vruntime (next to schedule first):")
    for name, vrt in results:
        print(f"    {name}: {vrt:.3f} ms")
    print()
    return results


def solution_2():
    """Simplified CFS scheduler using a min-heap."""
    print("--- Exercise 2: Simplified CFS Scheduler ---\n")

    class CFSRunQueue:
        def __init__(self):
            self._heap = []
            self._counter = 0

        def enqueue(self, name, nice, vruntime):
            heapq.heappush(self._heap, (vruntime, self._counter, name, nice))
            self._counter += 1

        def pick_next(self):
            if not self._heap:
                return None
            vruntime, _, name, nice = heapq.heappop(self._heap)
            return (name, nice, vruntime)

        def put_prev(self, name, nice, new_vruntime):
            self.enqueue(name, nice, new_vruntime)

        def size(self):
            return len(self._heap)

    rq = CFSRunQueue()
    tasks = [("alpha", 0), ("beta", 0), ("gamma", 5), ("delta", -5)]
    for name, nice in tasks:
        rq.enqueue(name, nice, 0.0)

    schedule_log = []
    print(f"  {'Round':>5} {'Picked':<10} {'Nice':>5} {'vruntime_after':>15}")
    print(f"  {'-' * 38}")

    for rnd in range(1, 9):
        task = rq.pick_next()
        if task is None:
            break
        name, nice, vruntime = task
        weight = NICE_TO_WEIGHT[nice]
        delta = 1.0 * (NICE_0_WEIGHT / weight)
        new_vruntime = vruntime + delta
        rq.put_prev(name, nice, new_vruntime)
        schedule_log.append((rnd, name, new_vruntime))
        print(f"  {rnd:>5} {name:<10} {nice:>5} {new_vruntime:>14.4f}ms")

    print()
    return schedule_log


def solution_3():
    """Calculate CFS time slices for a set of processes."""
    print("--- Exercise 3: Time Slice Calculation ---\n")

    SCHED_LATENCY = 6.0
    MIN_GRANULARITY = 0.75

    task_sets = [
        ("Scenario A: 4 mixed-priority tasks",
         [("trader", -5), ("monitor", 0), ("logger", 5), ("backup", 10)]),
        ("Scenario B: 12 equal tasks (period stretching)",
         [(f"worker_{i}", 0) for i in range(12)]),
    ]

    all_results = []
    for label, tasks in task_sets:
        print(f"  {label}")
        nr_running = len(tasks)
        period = max(SCHED_LATENCY, nr_running * MIN_GRANULARITY)
        total_weight = sum(NICE_TO_WEIGHT[nice] for _, nice in tasks)

        print(f"    nr_running={nr_running}, period={period:.2f}ms, "
              f"total_weight={total_weight}")
        print(f"    {'Name':<12} {'Nice':>5} {'Weight':>7} {'Slice':>9}")
        print(f"    {'-' * 36}")

        results = []
        for name, nice in tasks:
            weight = NICE_TO_WEIGHT[nice]
            slice_ms = period * (weight / total_weight)
            results.append((name, nice, weight, slice_ms))
            print(f"    {name:<12} {nice:>5} {weight:>7} {slice_ms:>8.4f}ms")

        slice_sum = sum(r[3] for r in results)
        print(f"    Sum of slices: {slice_sum:.4f}ms (should equal period)\n")
        all_results.extend(results)

    return all_results


def solution_4():
    """Simulate CFS scheduling and produce a timeline."""
    print("--- Exercise 4: CFS Scheduling Simulation ---\n")

    trace = [
        ("A", 0, 5, 0),
        ("B", 0, 4, -5),
        ("C", 2, 3, 5),
    ]

    print("  Input trace:")
    print(f"    {'Name':<6} {'Arrive':>7} {'Burst':>6} {'Nice':>5} {'Weight':>7}")
    print(f"    {'-' * 34}")
    for name, arr, burst, nice in trace:
        print(f"    {name:<6} {arr:>7} {burst:>6} {nice:>5} {NICE_TO_WEIGHT[nice]:>7}")
    print()

    remaining = {name: burst for name, _, burst, _ in trace}
    nice_map = {name: nice for name, _, _, nice in trace}
    arrival = {name: arr for name, arr, _, _ in trace}
    vruntimes = {name: 0.0 for name, _, _, _ in trace}
    completion = {}

    max_time = sum(burst for _, _, burst, _ in trace) + max(arr for _, arr, _, _ in trace)
    timeline = []

    t = 0
    while t <= max_time and len(completion) < len(trace):
        runnable = [
            name for name in remaining
            if arrival[name] <= t and remaining[name] > 0
            and name not in completion
        ]
        if not runnable:
            t += 1
            continue

        runnable.sort(key=lambda n: (vruntimes[n], n))
        picked = runnable[0]

        timeline.append((t, picked))
        weight = NICE_TO_WEIGHT[nice_map[picked]]
        vruntimes[picked] += 1.0 * (NICE_0_WEIGHT / weight)
        remaining[picked] -= 1

        if remaining[picked] == 0:
            completion[picked] = t + 1

        t += 1

    print("  Timeline:")
    print(f"    {'Time':>4} | {'Task':<6} | {'vruntime':>10}")
    print(f"    {'-' * 28}")
    for t_step, name in timeline:
        print(f"    {t_step:>4} | {name:<6} | {vruntimes[name]:>9.3f}ms")

    print(f"\n  Completion times:")
    for name in sorted(completion.keys()):
        print(f"    {name}: finished at t={completion[name]}")

    print(f"\n  Observation: B (nice -5, weight 3121) accumulates vruntime")
    print(f"  slower and thus gets scheduled more often than C (nice 5,")
    print(f"  weight 335), which is exactly how CFS provides proportional")
    print(f"  fairness.\n")

    return timeline, completion


def solution_5():
    """Predict CPU share based on nice values and weights."""
    print("--- Exercise 5: CPU Share Prediction ---\n")

    processes = [
        ("market_data", -20),
        ("order_engine", -10),
        ("risk_check", 0),
        ("logger", 10),
        ("monitoring", 19),
    ]

    total_weight = sum(NICE_TO_WEIGHT[nice] for _, nice in processes)
    results = []

    print(f"  {'Name':<16} {'Nice':>5} {'Weight':>7} {'CPU%':>8}")
    print(f"  {'-' * 40}")
    for name, nice in processes:
        weight = NICE_TO_WEIGHT[nice]
        cpu_pct = (weight / total_weight) * 100
        results.append((name, nice, weight, cpu_pct))
        print(f"  {name:<16} {nice:>5} {weight:>7} {cpu_pct:>7.2f}%")

    print(f"\n  Total weight: {total_weight}")
    pct_sum = sum(r[3] for r in results)
    print(f"  Sum of CPU%%: {pct_sum:.2f}%")

    print(f"\n  --- Nice step verification ---")
    print(f"  Each nice step should change relative CPU share by ~10%:")
    print(f"  Comparing pairs of tasks differing by 1 nice level:\n")
    print(f"    {'Nice A':>7} {'Nice B':>7} {'Weight A':>9} {'Weight B':>9} "
          f"{'Ratio':>7} {'~Change':>8}")
    print(f"    {'-' * 52}")
    for n in [-3, -2, -1, 0, 1, 2, 3]:
        w_a = NICE_TO_WEIGHT[n]
        w_b = NICE_TO_WEIGHT[n + 1]
        ratio = w_a / w_b
        pct_change = ((w_a - w_b) / w_b) * 100
        print(f"    {n:>7} {n+1:>7} {w_a:>9} {w_b:>9} {ratio:>7.3f} "
              f"{pct_change:>7.1f}%")

    print(f"\n  The ratio between adjacent nice levels is approximately")
    print(f"  1.25, meaning each nice step grants or takes away ~25%")
    print(f"  relative weight. When two tasks differ by 1 nice level,")
    print(f"  the higher-priority one gets about 10% more total CPU.\n")

    return results


# =====================================================================
# MAIN
# =====================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 11: CFS (COMPLETELY FAIR SCHEDULER)")
    print("=" * 60 + "\n")

    solution_1()
    solution_2()
    solution_3()
    solution_4()
    solution_5()

    print("=" * 60)
    print("  ALL EXERCISES COMPLETE")
    print("=" * 60)
