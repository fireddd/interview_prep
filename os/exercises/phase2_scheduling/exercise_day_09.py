"""
Exercise -- Day 9: Scheduling Fundamentals
============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_09.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a preemptive scheduler, what triggers a context switch away from a
    running process?
    A) The process must explicitly call yield()
    B) A hardware timer interrupt fires and the scheduler decides to switch
    C) The process completes its entire CPU burst before any switch occurs
    D) Another process sends a polite IPC request

Q2: What happens when the time quantum in Round Robin scheduling is set
    too small?
    A) Processes starve because they never get enough CPU time
    B) Context switch overhead dominates and throughput drops
    C) The scheduler degenerates into FCFS behavior
    D) Priority inversion occurs more frequently

Q3: A process that performs frequent disk reads with short CPU bursts
    between them is best described as:
    A) CPU-bound    B) I/O-bound
    C) Real-time constrained    D) Compute-intensive

Q4: For a set of processes under FCFS scheduling, the turnaround time
    of a process is defined as:
    A) The time from submission until the process first gets the CPU
    B) The total time the process spends executing on the CPU
    C) The time from arrival to completion (finish_time - arrival_time)
    D) The time spent waiting in the ready queue only

Q5: In an HFT context, which scheduling property is MOST critical for
    the market-data-to-order path?
    A) Maximizing overall CPU throughput across all processes
    B) Minimizing average turnaround time for batch jobs
    C) Ensuring fairness so every process gets equal CPU time
    D) Minimizing worst-case latency (tail latency) for the critical thread

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Hardware timer interrupt invokes the scheduler, which may switch.
        Cooperative scheduling (A) requires voluntary yielding.

Q2 = B  Tiny quantum means constant context switching eats throughput.
        Very large quantum degenerates into FCFS (C is opposite extreme).

Q3 = B  Frequent I/O with short CPU bursts = textbook I/O-bound process.

Q4 = C  Turnaround = finish - arrival. Includes wait + execution + I/O.

Q5 = D  HFT cares about tail latency. A 99.9th-percentile scheduling
        delay costs more than slightly lower average throughput. This is
        why HFT firms use CPU isolation, busy-poll, and RT scheduling.
"""

from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Calculate Scheduling Metrics (FCFS)
# =============================================================================
def calculate_scheduling_metrics(processes):
    """
    TODO: Implement FCFS scheduling and compute per-process and average metrics.

    Args:
        processes: list of (pid, arrival_time, burst_time) tuples.
    Returns:
        {"per_process": [{"pid", "arrival", "burst", "start", "finish",
                          "turnaround", "waiting", "response"}, ...],
         "averages": {"avg_turnaround", "avg_waiting", "avg_response"}}
    Notes:
        Sort by arrival_time (break ties by pid). Fast-forward idle CPU.
    Example:
        [(1,0,5), (2,1,3), (3,2,4)] -> P1:0-5, P2:5-8, P3:8-12
        Avg turnaround=7.33, waiting=3.33, response=3.33
    """
    pass


# =============================================================================
# EXERCISE 2: Simulate Cooperative Scheduler
# =============================================================================
def simulate_cooperative_scheduler(tasks):
    """
    TODO: Simulate a cooperative (non-preemptive) scheduler.

    Args:
        tasks: dict of task_name -> [(run_units, yield_flag), ...]
               yield_flag=True means task voluntarily yields after that phase.
    Returns:
        [(task_name, start_time, end_time), ...] in chronological order.
    Notes:
        Tasks enqueue in dict order. Yielding tasks go to back of ready queue
        with their next phase. Non-yielding or final phases finish the task.
    Example:
        {"A": [(2,True),(1,False)], "B": [(3,False)]}
        -> [("A",0,2), ("B",2,5), ("A",5,6)]
    """
    pass


# =============================================================================
# EXERCISE 3: Classify Processes as CPU-bound or I/O-bound
# =============================================================================
def classify_processes(processes):
    """
    TODO: Classify each process based on CPU vs I/O time ratio.

    Args:
        processes: dict of name -> [(cpu_burst, io_burst), ...]
    Returns:
        dict of name -> {"classification": "CPU-bound"|"IO-bound",
                         "cpu_total", "io_total", "cpu_ratio"}
    Rule: cpu_ratio > 0.5 -> "CPU-bound", else "IO-bound"
    Example:
        {"P1": [(10,2),(8,3)]} -> cpu=18, io=5, ratio=0.783 -> "CPU-bound"
    """
    pass


# =============================================================================
# EXERCISE 4: Find Optimal Round Robin Quantum
# =============================================================================
def find_optimal_quantum(processes, quantum_range):
    """
    TODO: Simulate Round Robin for each quantum, return the one that
    minimizes average turnaround time.

    Args:
        processes: list of (pid, arrival_time, burst_time) tuples.
        quantum_range: list of int quantum values to try.
    Returns:
        {"best_quantum": int, "best_avg_turnaround": float,
         "all_results": {quantum: avg_turnaround, ...}}
    RR rules:
        - Each process runs min(remaining, quantum) then re-queues if unfinished.
        - New arrivals enqueue before the preempted process.
    """
    pass


# =============================================================================
# EXERCISE 5: Calculate CPU Utilization
# =============================================================================
def calculate_cpu_utilization(processes, total_time):
    """
    TODO: Calculate CPU utilization percentage over a time window.

    Args:
        processes: [{"pid": int, "arrival": int,
                     "bursts": [(cpu_burst, io_burst), ...]}, ...]
                   Last io_burst may be 0 (process ends after CPU work).
        total_time: int, total time window to consider.
    Returns:
        {"cpu_busy_time": int, "cpu_idle_time": int, "utilization_pct": float}
    Notes:
        FCFS, non-preemptive. During I/O the CPU can run another process.
    Example:
        [{"pid":1, "arrival":0, "bursts":[(3,2),(2,0)]}], total_time=10
        CPU busy at 0-3 and 5-7 = 5 units -> 50.0%
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_calculate_scheduling_metrics(processes):
    """FCFS scheduling with full metric calculation."""
    sorted_procs = sorted(processes, key=lambda p: (p[1], p[0]))
    current_time, per_process = 0, []

    for pid, arrival, burst in sorted_procs:
        start = max(current_time, arrival)
        finish = start + burst
        current_time = finish
        per_process.append({
            "pid": pid, "arrival": arrival, "burst": burst,
            "start": start, "finish": finish,
            "turnaround": finish - arrival,
            "waiting": finish - arrival - burst,
            "response": start - arrival,
        })

    n = len(per_process)
    avgs = {k: round(sum(p[k] for p in per_process) / n, 2)
            for k in ("turnaround", "waiting", "response")} if n else {}
    result = {"per_process": per_process,
              "averages": {f"avg_{k}": v for k, v in avgs.items()}}

    print("  FCFS Schedule:")
    print(f"  {'PID':>4} {'Arr':>4} {'Bst':>4} {'Sta':>4} "
          f"{'Fin':>4} {'TAT':>4} {'Wai':>4} {'Rsp':>4}")
    print("  " + "-" * 40)
    for p in per_process:
        print(f"  {p['pid']:>4} {p['arrival']:>4} {p['burst']:>4} "
              f"{p['start']:>4} {p['finish']:>4} {p['turnaround']:>4} "
              f"{p['waiting']:>4} {p['response']:>4}")
    print(f"  Avg TAT={avgs.get('turnaround',0):.2f}  "
          f"Wait={avgs.get('waiting',0):.2f}  Resp={avgs.get('response',0):.2f}")
    return result


def solution_simulate_cooperative_scheduler(tasks):
    """Cooperative scheduler simulation."""
    task_phases = {name: list(phases) for name, phases in tasks.items()}
    ready = deque((name, 0) for name in tasks)
    timeline, current_time = [], 0

    while ready:
        name, idx = ready.popleft()
        if idx >= len(task_phases[name]):
            continue
        run_units, yield_flag = task_phases[name][idx]
        start, end = current_time, current_time + run_units
        timeline.append((name, start, end))
        current_time = end
        if yield_flag and idx + 1 < len(task_phases[name]):
            ready.append((name, idx + 1))

    print("  Cooperative Schedule Timeline:")
    for name, s, e in timeline:
        print(f"    t={s:>3}-{e:<3}  {name}  [{'#' * (e - s)}]")
    print(f"  Total time: {current_time}")
    return timeline


def solution_classify_processes(processes):
    """Classify processes as CPU-bound or IO-bound."""
    results = {}
    for name, bursts in processes.items():
        cpu = sum(c for c, _ in bursts)
        io = sum(i for _, i in bursts)
        ratio = cpu / (cpu + io) if (cpu + io) > 0 else 0.0
        results[name] = {"classification": "CPU-bound" if ratio > 0.5 else "IO-bound",
                         "cpu_total": cpu, "io_total": io,
                         "cpu_ratio": round(ratio, 3)}

    print("  Process Classification:")
    print(f"  {'Name':<16} {'CPU':>5} {'I/O':>5} {'Ratio':>7} {'Class'}")
    print("  " + "-" * 48)
    for name, info in results.items():
        print(f"  {name:<16} {info['cpu_total']:>5} {info['io_total']:>5} "
              f"{info['cpu_ratio']:>7.3f} {info['classification']}")
    return results


def _simulate_rr(procs, quantum):
    """Run Round Robin with given quantum, return avg turnaround time."""
    sorted_p = sorted(procs, key=lambda p: (p[1], p[0]))
    remaining = {pid: burst for pid, _, burst in sorted_p}
    arrival = {pid: arr for pid, arr, _ in sorted_p}
    finish_time, ready, arrived = {}, deque(), set()
    t, idx = 0, 0

    # Seed with processes at time 0
    while idx < len(sorted_p) and sorted_p[idx][1] <= t:
        ready.append(sorted_p[idx][0])
        arrived.add(sorted_p[idx][0])
        idx += 1

    while ready or idx < len(sorted_p):
        if not ready:
            t = sorted_p[idx][1]
            while idx < len(sorted_p) and sorted_p[idx][1] <= t:
                if sorted_p[idx][0] not in arrived:
                    ready.append(sorted_p[idx][0])
                    arrived.add(sorted_p[idx][0])
                idx += 1
            continue

        pid = ready.popleft()
        run = min(remaining[pid], quantum)
        t += run
        remaining[pid] -= run

        # Enqueue new arrivals before re-queuing current process
        while idx < len(sorted_p) and sorted_p[idx][1] <= t:
            if sorted_p[idx][0] not in arrived:
                ready.append(sorted_p[idx][0])
                arrived.add(sorted_p[idx][0])
            idx += 1

        if remaining[pid] > 0:
            ready.append(pid)
        else:
            finish_time[pid] = t

    n = len(procs)
    return round(sum(finish_time[p] - arrival[p] for p in finish_time) / n, 2) if n else 0


def solution_find_optimal_quantum(processes, quantum_range):
    """Simulate Round Robin for each quantum, find the best one."""
    all_results = {q: _simulate_rr(processes, q) for q in quantum_range}
    best_q = min(all_results, key=all_results.get)

    print("  Round Robin -- Quantum vs Avg Turnaround:")
    print(f"  {'Q':>4}  {'Avg TAT':>8}")
    print("  " + "-" * 20)
    for q in quantum_range:
        mark = " <-- best" if q == best_q else ""
        print(f"  {q:>4}  {all_results[q]:>8.2f}{mark}")
    return {"best_quantum": best_q, "best_avg_turnaround": all_results[best_q],
            "all_results": all_results}


def solution_calculate_cpu_utilization(processes, total_time):
    """Calculate CPU utilization via tick-by-tick FCFS simulation."""
    states = []
    for p in processes:
        states.append({"pid": p["pid"], "arrival": p["arrival"],
                       "bursts": list(p["bursts"]), "idx": 0,
                       "phase": "cpu", "rem": 0, "status": "pending"})

    cpu_busy, running = 0, None

    for t in range(total_time):
        # Arrivals
        for s in states:
            if s["status"] == "pending" and s["arrival"] <= t:
                s["status"] = "ready"
                s["rem"] = s["bursts"][0][0] if s["bursts"] else 0
                s["phase"] = "cpu"
                if not s["bursts"]:
                    s["status"] = "done"

        # Advance I/O
        for s in states:
            if s["status"] == "io":
                s["rem"] -= 1
                if s["rem"] <= 0:
                    s["idx"] += 1
                    if s["idx"] < len(s["bursts"]):
                        s["rem"] = s["bursts"][s["idx"]][0]
                        s["phase"] = "cpu"
                        s["status"] = "ready"
                    else:
                        s["status"] = "done"

        # Check if running process still active
        if running is not None:
            rs = next((s for s in states if s["pid"] == running), None)
            if rs and rs["status"] != "running":
                running = None

        # Pick next ready process (FCFS)
        if running is None:
            candidates = sorted([s for s in states if s["status"] == "ready"],
                                key=lambda s: (s["arrival"], s["pid"]))
            if candidates:
                candidates[0]["status"] = "running"
                running = candidates[0]["pid"]

        # Execute one tick
        if running is not None:
            rs = next(s for s in states if s["pid"] == running)
            cpu_busy += 1
            rs["rem"] -= 1
            if rs["rem"] <= 0:
                _, io_b = rs["bursts"][rs["idx"]]
                if io_b > 0:
                    rs["status"] = "io"
                    rs["rem"] = io_b
                else:
                    rs["idx"] += 1
                    if rs["idx"] < len(rs["bursts"]):
                        rs["rem"] = rs["bursts"][rs["idx"]][0]
                        rs["status"] = "ready"
                    else:
                        rs["status"] = "done"
                running = None

    idle = total_time - cpu_busy
    pct = (cpu_busy / total_time) * 100 if total_time > 0 else 0.0
    print(f"  CPU Utilization: {cpu_busy}/{total_time} busy = {pct:.1f}% "
          f"(idle={idle})")
    return {"cpu_busy_time": cpu_busy, "cpu_idle_time": idle,
            "utilization_pct": round(pct, 1)}


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 9: SCHEDULING FUNDAMENTALS")
    print("=" * 60)

    print("\n--- Solution 1: FCFS Scheduling Metrics ---")
    solution_calculate_scheduling_metrics([(1, 0, 5), (2, 1, 3), (3, 2, 4)])

    print("\n  With arrival gap:")
    solution_calculate_scheduling_metrics([(1, 0, 3), (2, 10, 2), (3, 10, 4)])

    print("\n--- Solution 2: Cooperative Scheduler ---")
    solution_simulate_cooperative_scheduler({
        "A": [(2, True), (3, True), (1, False)],
        "B": [(4, True), (2, False)],
        "C": [(1, False)],
    })

    print("\n--- Solution 3: Process Classification ---")
    solution_classify_processes({
        "web_server":    [(2, 10), (1, 8), (2, 12)],
        "video_encoder": [(50, 2), (45, 1), (60, 3)],
        "db_query":      [(3, 15), (2, 20), (1, 10)],
        "ml_training":   [(100, 5), (90, 3), (110, 4)],
    })

    print("\n--- Solution 4: Optimal Round Robin Quantum ---")
    solution_find_optimal_quantum(
        [(1, 0, 10), (2, 1, 4), (3, 2, 7)],
        [1, 2, 3, 4, 5, 7, 10])

    print("\n--- Solution 5: CPU Utilization ---")
    solution_calculate_cpu_utilization([
        {"pid": 1, "arrival": 0, "bursts": [(3, 2), (2, 0)]},
        {"pid": 2, "arrival": 1, "bursts": [(2, 3), (3, 0)]},
    ], total_time=15)

    print("\n  Single process with I/O gaps:")
    solution_calculate_cpu_utilization([
        {"pid": 1, "arrival": 0, "bursts": [(3, 4), (3, 4), (2, 0)]},
    ], total_time=20)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
