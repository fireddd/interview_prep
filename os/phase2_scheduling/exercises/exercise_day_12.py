"""
Exercise -- Day 12: Real-Time Scheduling
==========================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_12.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the key difference between SCHED_FIFO and SCHED_RR in Linux?
    A) SCHED_FIFO uses time slicing; SCHED_RR does not
    B) SCHED_FIFO runs until it voluntarily yields or is preempted by higher
       priority; SCHED_RR adds time slicing among same-priority tasks
    C) SCHED_RR has higher maximum priority than SCHED_FIFO
    D) SCHED_FIFO is for user-space only; SCHED_RR is for kernel threads

Q2: What is the valid real-time priority range for SCHED_FIFO/SCHED_RR
    in Linux?
    A) 0 to 99, where 0 is highest priority
    B) 1 to 99, where 99 is highest priority
    C) -20 to 19, same as nice values
    D) 1 to 139, where 1-99 are RT and 100-139 are normal

Q3: In SCHED_DEADLINE, which three parameters define a task's contract
    with the scheduler?
    A) priority, nice_value, cpu_affinity
    B) runtime, deadline, period
    C) burst_time, arrival_time, exit_time
    D) timeslice, preemption_count, yield_flag

Q4: Linux RT throttling defaults to rt_runtime_us=950000 and
    rt_period_us=1000000. What does this mean?
    A) RT tasks can use at most 95% of each CPU per 1-second window,
       reserving 5% for non-RT tasks to prevent starvation
    B) RT tasks are limited to 950 microseconds total CPU time
    C) The scheduler checks RT tasks every 950ms
    D) Non-RT tasks get 95% of CPU time, RT tasks get 5%

Q5: An HFT firm runs its order-entry thread as SCHED_FIFO priority 90
    on an isolated core. A monitoring daemon runs as SCHED_FIFO priority
    50 on the same core. Market data arrives. What happens?
    A) Both threads share the CPU via round-robin time slicing
    B) The monitoring daemon preempts the order-entry thread because it
       arrived first
    C) The order-entry thread runs uninterrupted; the monitoring daemon
       only runs when the order-entry thread sleeps or yields
    D) The kernel automatically balances load between the two threads

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  SCHED_FIFO is purely priority-based with no time slicing: a
        running task keeps the CPU until it blocks, yields, or a higher-
        priority task becomes runnable. SCHED_RR adds round-robin time
        slicing among tasks at the same priority level, preventing one
        same-priority task from starving others.

Q2 = B  Linux RT priorities range from 1 (lowest RT) to 99 (highest RT).
        Priority 0 is reserved for SCHED_OTHER (normal) tasks. The nice
        value range (-20 to 19) only applies to SCHED_OTHER. Any RT
        task at priority 1 still preempts all SCHED_OTHER tasks.

Q3 = B  SCHED_DEADLINE uses Earliest Deadline First (EDF) with Constant
        Bandwidth Server (CBS). Each task declares: runtime (worst-case
        execution per period), deadline (relative deadline within period),
        and period (how often the task repeats). The kernel enforces
        these guarantees.

Q4 = A  The RT throttling mechanism reserves 5% of each CPU for non-RT
        tasks per 1-second period. If RT tasks consume 950ms in a 1s
        window, they are throttled for the remaining 50ms so that
        essential system tasks (like sshd) can run. This can be disabled
        by writing -1 to rt_runtime_us, but that risks total lockout.

Q5 = C  Under SCHED_FIFO, priority 90 strictly preempts priority 50.
        The order-entry thread runs without interruption from the
        monitoring daemon. The daemon only gets CPU when the order-entry
        thread blocks (e.g., waiting on a network socket) or explicitly
        calls sched_yield(). This is exactly how HFT firms ensure
        deterministic latency on their hot path.
"""

import math
from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: SCHED_FIFO Simulator
# =============================================================================
def exercise_1(tasks):
    """
    TODO: Simulate SCHED_FIFO scheduling.

    Args:
        tasks: list of (task_id, priority, arrival_time, burst_time) tuples.
               Higher priority number = higher priority.
               Example: [(1, 90, 0, 5), (2, 50, 2, 3), (3, 90, 3, 2)]

    Returns:
        list of (task_id, start_time, end_time) tuples representing the
        execution timeline in chronological order.

    Rules:
        - A higher-priority task preempts a lower-priority running task.
        - Same priority: FIFO order (whoever arrived/became ready first).
        - A preempted task resumes where it left off when re-selected.
        - If no task is ready, fast-forward to the next arrival.

    Example:
        Input:  [(1, 90, 0, 4), (2, 50, 0, 3)]
        Output: [(1, 0, 4), (2, 4, 7)]
        Task 1 (priority 90) runs first despite both arriving at t=0.
    """
    pass


# =============================================================================
# EXERCISE 2: EDF (Earliest Deadline First) Scheduler
# =============================================================================
def exercise_2(tasks, simulation_time):
    """
    TODO: Simulate Earliest Deadline First scheduling for periodic tasks.

    Args:
        tasks: list of (task_id, period, execution_time) tuples.
               Deadline equals period (implicit deadline).
               Example: [(1, 5, 2), (2, 10, 3)]
               Task 1: period=5, needs 2 time units per period.
        simulation_time: int, total time to simulate.

    Returns:
        dict with:
            "timeline": list of (task_id, start, end) in chronological order,
            "deadline_misses": list of (task_id, missed_deadline_time)

    Rules:
        - At each time step, run the ready task with the earliest absolute
          deadline. Preempt if a newly released job has an earlier deadline.
        - A new job is released at multiples of the task's period.
        - A deadline miss occurs if a job is not finished by its deadline.

    Example:
        tasks = [(1, 4, 1), (2, 6, 2)], simulation_time = 12
        No deadline misses; EDF schedules both feasibly.
    """
    pass


# =============================================================================
# EXERCISE 3: RT Throttling Calculations
# =============================================================================
def exercise_3(rt_runtime_us, rt_period_us, rt_tasks):
    """
    TODO: Calculate real-time throttling limits and their impact.

    Args:
        rt_runtime_us: int, microseconds of RT execution allowed per period.
        rt_period_us:  int, the period length in microseconds.
        rt_tasks: list of (task_name, cpu_us_per_period) tuples.
                  Each entry is how many microseconds of CPU a task needs
                  per rt_period_us window.

    Returns:
        dict with:
            "max_rt_utilization_pct": float, (rt_runtime_us/rt_period_us)*100
            "rt_budget_us": int, rt_runtime_us
            "total_rt_demand_us": int, sum of all tasks' cpu_us_per_period
            "will_throttle": bool, True if total demand > budget
            "per_task": list of dicts with task_name and its share info
            "headroom_us": int, budget minus demand (negative if overloaded)

    Example:
        rt_runtime_us=950000, rt_period_us=1000000
        rt_tasks=[("order_entry", 200000), ("risk_check", 100000)]
        max_util=95%, budget=950000, demand=300000, will_throttle=False
        headroom=650000
    """
    pass


# =============================================================================
# EXERCISE 4: RMS Schedulability Test (Liu & Layland Bound)
# =============================================================================
def exercise_4(tasks):
    """
    TODO: Test schedulability under Rate Monotonic Scheduling.

    Args:
        tasks: list of (task_id, period, execution_time) tuples.
               Example: [(1, 10, 2), (2, 20, 5), (3, 50, 10)]

    Returns:
        dict with:
            "utilizations": list of (task_id, utilization) per task,
            "total_utilization": float, sum of Ci/Ti for all tasks,
            "ll_bound": float, n*(2^(1/n) - 1) where n = number of tasks,
            "schedulable_by_ll": bool, True if total_util <= ll_bound,
            "note": str, explanation of result

    The Liu & Layland sufficient condition:
        U = sum(Ci/Ti) <= n * (2^(1/n) - 1)
        If U <= bound, guaranteed schedulable under RMS.
        If bound < U <= 1.0, might still be schedulable (need exact test).
        If U > 1.0, definitely not schedulable.

    Example:
        tasks = [(1, 10, 2), (2, 20, 5)]
        U = 2/10 + 5/20 = 0.45
        LL bound for n=2: 2*(2^(1/2)-1) = 0.828
        0.45 <= 0.828 -> schedulable
    """
    pass


# =============================================================================
# EXERCISE 5: Multi-Class RT Scheduler (FIFO + RR + OTHER)
# =============================================================================
def exercise_5(tasks, rr_quantum):
    """
    TODO: Simulate a scheduler handling SCHED_FIFO, SCHED_RR, and
    SCHED_OTHER tasks together.

    Args:
        tasks: list of dicts, each with:
            {"task_id": int,
             "policy": "FIFO" | "RR" | "OTHER",
             "priority": int,    # 1-99 for FIFO/RR, 0 for OTHER
             "arrival": int,
             "burst": int}
        rr_quantum: int, time slice for SCHED_RR tasks.

    Returns:
        list of (task_id, start_time, end_time) timeline entries.

    Rules:
        - FIFO and RR tasks always preempt OTHER tasks.
        - Among FIFO/RR tasks, higher priority wins (preemptive).
        - FIFO tasks at same priority: first-come, first-served (no slicing).
        - RR tasks at same priority: round-robin with rr_quantum slicing.
        - OTHER tasks run only when no FIFO/RR tasks are ready; use FCFS
          among them.
        - A preempted task resumes with its remaining burst.

    Example:
        tasks = [
            {"task_id": 1, "policy": "FIFO", "priority": 90, ...},
            {"task_id": 2, "policy": "OTHER", "priority": 0, ...},
        ]
        FIFO task runs first regardless of arrival order (if ready).
    """
    pass


# ============================================================================
# ============================================================================
# ============================================================================
#
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
#
# ============================================================================
# ============================================================================
# ============================================================================


def solution_1(tasks):
    """SCHED_FIFO simulator with preemption."""
    events = []
    for tid, prio, arr, burst in tasks:
        events.append((arr, tid, prio, burst))

    remaining = {}
    ready = []
    timeline = []
    pending = sorted(events, key=lambda e: (e[0], -e[2], e[1]))
    t = 0
    running = None  # (task_id, priority)
    run_start = 0

    while pending or ready or running:
        # Add all tasks arriving at time t
        while pending and pending[0][0] <= t:
            arr, tid, prio, burst = pending.pop(0)
            remaining[tid] = burst
            ready.append((tid, prio))

        # Sort ready queue: highest priority first, then by arrival (FIFO)
        ready.sort(key=lambda x: (-x[1], x[0]))

        if ready:
            best_tid, best_prio = ready[0]
            if running is None:
                running = (best_tid, best_prio)
                ready.pop(0)
                run_start = t
            elif best_prio > running[1]:
                # Preempt
                timeline.append((running[0], run_start, t))
                ready.append(running)
                ready.sort(key=lambda x: (-x[1], x[0]))
                running = (best_tid, best_prio)
                ready.pop(0)
                run_start = t

        if running is None:
            if pending:
                t = pending[0][0]
                continue
            else:
                break

        # Determine how long current task runs uninterrupted
        next_arrival = pending[0][0] if pending else float("inf")
        run_for = min(remaining[running[0]], next_arrival - t)
        if run_for <= 0:
            run_for = remaining[running[0]]

        t += run_for
        remaining[running[0]] -= run_for

        if remaining[running[0]] == 0:
            timeline.append((running[0], run_start, t))
            running = None

    # Merge adjacent segments for same task
    merged = []
    for entry in timeline:
        if merged and merged[-1][0] == entry[0] and merged[-1][2] == entry[1]:
            merged[-1] = (entry[0], merged[-1][1], entry[2])
        else:
            merged.append(entry)

    print("  SCHED_FIFO Timeline:")
    for tid, s, e in merged:
        bar = "#" * (e - s)
        print(f"    t={s:>3}-{e:<3}  Task {tid}  [{bar}]")
    return merged


def solution_2(tasks, simulation_time):
    """EDF scheduler for periodic tasks."""
    timeline = []
    deadline_misses = []

    # Jobs: (absolute_deadline, task_id, remaining, release_time)
    jobs = []
    next_release = {tid: 0 for tid, _, _ in tasks}

    running = None  # (abs_deadline, task_id, remaining)
    run_start = 0

    for t in range(simulation_time):
        # Release new jobs
        for tid, period, exe in tasks:
            if t == next_release[tid]:
                abs_deadline = t + period
                jobs.append([abs_deadline, tid, exe, t])
                next_release[tid] = t + period

        # Check deadline misses
        missed = [j for j in jobs if j[2] > 0 and t >= j[0]]
        for j in missed:
            deadline_misses.append((j[1], j[0]))
            jobs.remove(j)
            # If the missed job is the one currently running, close out its
            # timeline segment and stop tracking it — otherwise the later
            # jobs.remove(running) would fail (it is no longer in `jobs`).
            if running is j:
                if t > run_start:
                    timeline.append((running[1], run_start, t))
                running = None

        # Pick job with earliest deadline
        ready_jobs = [j for j in jobs if j[2] > 0 and j[3] <= t]
        if not ready_jobs:
            if running:
                timeline.append((running[1], run_start, t))
                running = None
            continue

        ready_jobs.sort(key=lambda j: (j[0], j[1]))
        best = ready_jobs[0]

        if running is None:
            running = best
            run_start = t
        elif best[0] < running[0] or (best[0] == running[0] and best[1] != running[1]):
            if best[1] != running[1]:
                timeline.append((running[1], run_start, t))
                running = best
                run_start = t

        running[2] -= 1
        if running[2] == 0:
            timeline.append((running[1], run_start, t + 1))
            jobs.remove(running)
            running = None

    if running and running[2] > 0:
        timeline.append((running[1], run_start, simulation_time))

    # Merge adjacent
    merged = []
    for entry in timeline:
        if merged and merged[-1][0] == entry[0] and merged[-1][2] == entry[1]:
            merged[-1] = (entry[0], merged[-1][1], entry[2])
        else:
            merged.append(entry)

    print("  EDF Timeline:")
    for tid, s, e in merged:
        print(f"    t={s:>3}-{e:<3}  Task {tid}")
    if deadline_misses:
        print("  DEADLINE MISSES:")
        for tid, dl in deadline_misses:
            print(f"    Task {tid} missed deadline at t={dl}")
    else:
        print("  No deadline misses.")
    return {"timeline": merged, "deadline_misses": deadline_misses}


def solution_3(rt_runtime_us, rt_period_us, rt_tasks):
    """Calculate RT throttling impact."""
    max_util = (rt_runtime_us / rt_period_us) * 100
    total_demand = sum(cpu for _, cpu in rt_tasks)
    will_throttle = total_demand > rt_runtime_us
    headroom = rt_runtime_us - total_demand

    per_task = []
    for name, cpu in rt_tasks:
        share_pct = (cpu / rt_period_us) * 100
        per_task.append({
            "task_name": name,
            "cpu_us": cpu,
            "utilization_pct": round(share_pct, 2),
        })

    result = {
        "max_rt_utilization_pct": round(max_util, 2),
        "rt_budget_us": rt_runtime_us,
        "total_rt_demand_us": total_demand,
        "will_throttle": will_throttle,
        "per_task": per_task,
        "headroom_us": headroom,
    }

    print(f"  RT Throttling Analysis:")
    print(f"    Budget:    {rt_runtime_us:>10} us / {rt_period_us} us period")
    print(f"    Max util:  {max_util:>10.1f}%")
    print(f"    Demand:    {total_demand:>10} us")
    print(f"    Headroom:  {headroom:>10} us {'(THROTTLED!)' if will_throttle else '(OK)'}")
    print(f"    Per-task breakdown:")
    for pt in per_task:
        print(f"      {pt['task_name']:<20} {pt['cpu_us']:>8} us  ({pt['utilization_pct']:.1f}%)")
    return result


def solution_4(tasks):
    """Liu & Layland schedulability test for RMS."""
    n = len(tasks)
    utilizations = []
    for tid, period, exe in tasks:
        u = exe / period
        utilizations.append((tid, round(u, 4)))

    total_u = sum(u for _, u in utilizations)
    ll_bound = n * (2 ** (1.0 / n) - 1) if n > 0 else 0
    schedulable = total_u <= ll_bound

    if total_u > 1.0:
        note = "U > 1.0: NOT schedulable under any algorithm."
    elif schedulable:
        note = f"U={total_u:.4f} <= LL bound={ll_bound:.4f}: GUARANTEED schedulable under RMS."
    else:
        note = (f"U={total_u:.4f} > LL bound={ll_bound:.4f}: "
                "Inconclusive -- may still be schedulable (need exact analysis).")

    result = {
        "utilizations": utilizations,
        "total_utilization": round(total_u, 4),
        "ll_bound": round(ll_bound, 4),
        "schedulable_by_ll": schedulable,
        "note": note,
    }

    print(f"  RMS Schedulability Test (n={n}):")
    print(f"    {'Task':>6} {'Period':>7} {'Exec':>6} {'Util':>8}")
    print("    " + "-" * 30)
    for tid, period, exe in tasks:
        u = exe / period
        print(f"    {tid:>6} {period:>7} {exe:>6} {u:>8.4f}")
    print(f"    Total U = {total_u:.4f}")
    print(f"    LL Bound = {ll_bound:.4f}")
    print(f"    Result: {note}")
    return result


def solution_5(tasks, rr_quantum):
    """Multi-class scheduler: FIFO + RR + OTHER."""
    remaining = {t["task_id"]: t["burst"] for t in tasks}
    pending = sorted(tasks, key=lambda t: (t["arrival"], t["task_id"]))
    ready_rt = []    # (priority, arrival_order, task_id, policy)
    ready_other = deque()
    timeline = []
    arrival_seq = 0
    arrival_map = {}  # task_id -> arrival_order for FIFO tiebreak

    t = 0
    running = None  # (task_id, policy, priority)
    run_start = 0
    rr_remaining_slice = 0

    max_time = max(tk["arrival"] + tk["burst"] for tk in tasks) + 1
    pending_idx = 0

    while t < max_time:
        # Check if all done
        if all(remaining[tk["task_id"]] == 0 for tk in tasks):
            break

        # Arrivals
        while pending_idx < len(pending) and pending[pending_idx]["arrival"] <= t:
            tk = pending[pending_idx]
            tid = tk["task_id"]
            if remaining[tid] > 0:
                arrival_map[tid] = arrival_seq
                arrival_seq += 1
                if tk["policy"] in ("FIFO", "RR"):
                    ready_rt.append((tk["priority"], arrival_map[tid], tid, tk["policy"]))
                else:
                    ready_other.append(tid)
            pending_idx += 1

        ready_rt.sort(key=lambda x: (-x[0], x[1]))

        # Select best task
        best = None
        if ready_rt:
            best_entry = ready_rt[0]
            best = (best_entry[2], best_entry[3], best_entry[0])

        if best is None and ready_other:
            oid = ready_other[0]
            best = (oid, "OTHER", 0)

        if best is None:
            if pending_idx < len(pending):
                t = pending[pending_idx]["arrival"]
                continue
            break

        # Check preemption
        if running and best[0] != running[0]:
            should_preempt = False
            if running[1] == "OTHER" and best[1] in ("FIFO", "RR"):
                should_preempt = True
            elif running[1] in ("FIFO", "RR") and best[1] in ("FIFO", "RR"):
                if best[2] > running[2]:
                    should_preempt = True
            if should_preempt:
                timeline.append((running[0], run_start, t))
                # Re-queue preempted task
                if running[1] in ("FIFO", "RR"):
                    ready_rt.append((running[2], arrival_map[running[0]], running[0], running[1]))
                    ready_rt.sort(key=lambda x: (-x[0], x[1]))
                else:
                    ready_other.appendleft(running[0])
                running = None

        if running is None:
            if ready_rt:
                entry = ready_rt.pop(0)
                running = (entry[2], entry[3], entry[0])
            elif ready_other:
                oid = ready_other.popleft()
                running = (oid, "OTHER", 0)
            else:
                t += 1
                continue
            run_start = t
            rr_remaining_slice = rr_quantum

        # Run for one tick
        remaining[running[0]] -= 1
        rr_remaining_slice -= 1
        t += 1

        if remaining[running[0]] == 0:
            timeline.append((running[0], run_start, t))
            running = None
        elif running[1] == "RR" and rr_remaining_slice == 0:
            timeline.append((running[0], run_start, t))
            arrival_map[running[0]] = arrival_seq
            arrival_seq += 1
            ready_rt.append((running[2], arrival_map[running[0]], running[0], "RR"))
            ready_rt.sort(key=lambda x: (-x[0], x[1]))
            running = None

    # Merge adjacent
    merged = []
    for entry in timeline:
        if merged and merged[-1][0] == entry[0] and merged[-1][2] == entry[1]:
            merged[-1] = (entry[0], merged[-1][1], entry[2])
        else:
            merged.append(entry)

    print("  Multi-Class RT Schedule:")
    for tid, s, e in merged:
        pol = next(tk["policy"] for tk in tasks if tk["task_id"] == tid)
        pri = next(tk["priority"] for tk in tasks if tk["task_id"] == tid)
        bar = "#" * (e - s)
        print(f"    t={s:>3}-{e:<3}  Task {tid} ({pol} p={pri})  [{bar}]")
    return merged


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 12: REAL-TIME SCHEDULING")
    print("=" * 60)

    # ------------------------------------------------------------------
    print("\n--- Solution 1: SCHED_FIFO Simulator ---")
    test_tasks_1 = [
        (1, 90, 0, 4),   # high priority, arrives at 0
        (2, 50, 0, 3),   # low priority, arrives at 0
        (3, 90, 2, 2),   # high priority, arrives at 2
    ]
    solution_1(test_tasks_1)

    print("\n  Preemption scenario:")
    test_tasks_1b = [
        (1, 30, 0, 6),   # low priority, starts running
        (2, 80, 3, 2),   # high priority arrives at t=3, preempts
    ]
    solution_1(test_tasks_1b)

    # ------------------------------------------------------------------
    print("\n--- Solution 2: EDF Scheduler ---")
    test_edf = [(1, 5, 2), (2, 7, 3)]
    solution_2(test_edf, simulation_time=14)

    print("\n  Overloaded scenario (expect deadline miss):")
    test_edf_overload = [(1, 4, 2), (2, 5, 3)]
    solution_2(test_edf_overload, simulation_time=20)

    # ------------------------------------------------------------------
    print("\n--- Solution 3: RT Throttling ---")
    solution_3(950000, 1000000, [
        ("order_entry", 200000),
        ("risk_check", 100000),
        ("market_data", 150000),
    ])

    print("\n  Overloaded RT scenario:")
    solution_3(950000, 1000000, [
        ("strategy_a", 400000),
        ("strategy_b", 350000),
        ("logging", 250000),
    ])

    # ------------------------------------------------------------------
    print("\n--- Solution 4: RMS Schedulability ---")
    print("  Case 1 -- Two tasks (should pass):")
    solution_4([(1, 10, 2), (2, 20, 5)])

    print("\n  Case 2 -- Three tasks (tight):")
    solution_4([(1, 10, 3), (2, 15, 4), (3, 35, 5)])

    print("\n  Case 3 -- Overloaded (fails):")
    solution_4([(1, 5, 3), (2, 8, 4), (3, 10, 5)])

    # ------------------------------------------------------------------
    print("\n--- Solution 5: Multi-Class RT Scheduler ---")
    test_multi = [
        {"task_id": 1, "policy": "FIFO",  "priority": 90, "arrival": 0, "burst": 3},
        {"task_id": 2, "policy": "RR",    "priority": 50, "arrival": 0, "burst": 4},
        {"task_id": 3, "policy": "RR",    "priority": 50, "arrival": 1, "burst": 4},
        {"task_id": 4, "policy": "OTHER", "priority": 0,  "arrival": 0, "burst": 3},
    ]
    solution_5(test_multi, rr_quantum=2)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
