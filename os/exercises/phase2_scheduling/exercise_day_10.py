"""
Exercise -- Day 10: Classical Scheduling Algorithms
=====================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_10.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In FCFS (First-Come, First-Served) scheduling, what is the "convoy
    effect"?
    A) All processes finish at the same time because they share the CPU
    B) Short processes stuck behind a long-running process suffer inflated
       wait times
    C) Processes are re-ordered by burst time before execution
    D) The CPU idles while waiting for I/O-bound processes to arrive

Q2: SJF (Shortest Job First) is provably optimal for minimizing average
    waiting time. Why is it impractical in real systems?
    A) It requires too much memory to store the process table
    B) It cannot handle I/O-bound processes
    C) Future CPU burst lengths are unknown and must be estimated
    D) It causes excessive context switching overhead

Q3: In Round Robin scheduling, what is the tradeoff when choosing the
    time quantum size?
    A) Larger quantum increases throughput but wastes memory
    B) Smaller quantum improves response time but increases context switch
       overhead; larger quantum degrades response time but reduces overhead
    C) Quantum size only matters for I/O-bound processes
    D) Smaller quantum always produces better average turnaround time

Q4: In priority scheduling, starvation occurs when:
    A) A process voluntarily yields the CPU too often
    B) Low-priority processes wait indefinitely because higher-priority
       processes keep arriving
    C) Two processes have the same priority and deadlock
    D) The scheduler runs out of priority levels

Q5: In a Multi-Level Feedback Queue (MLFQ), which rule governs how a
    process moves between queues?
    A) Processes always stay in the queue they were initially assigned to
    B) A process that uses its full time quantum is demoted to a lower-
       priority queue; one that yields before the quantum expires stays
       or is promoted
    C) Processes are randomly shuffled between queues at each scheduling
       interval
    D) Only I/O-bound processes can be promoted to higher-priority queues

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  The convoy effect occurs when many short processes queue behind
        a single CPU-bound process, inflating their waiting times far
        beyond their actual burst durations. This makes FCFS particularly
        poor for interactive or latency-sensitive workloads.

Q2 = C  SJF requires knowing future burst lengths in advance. In practice,
        the OS can only estimate them (e.g., exponential averaging of past
        bursts). Mispredictions degrade its optimality guarantees.

Q3 = B  A small quantum yields rapid CPU sharing (good response time) but
        the context switch cost is paid more often. A large quantum reduces
        switching overhead but degrades interactive responsiveness --
        in the limit, RR with infinite quantum degenerates into FCFS.

Q4 = B  Starvation (indefinite postponement) happens when a steady stream
        of high-priority arrivals prevents low-priority processes from ever
        being selected. Aging is the classic remedy.

Q5 = B  MLFQ uses feedback: processes that consume their full quantum are
        assumed CPU-bound and demoted. Processes that relinquish the CPU
        early (e.g., for I/O) are assumed interactive and stay at high
        priority or are promoted. Periodic priority boosts prevent starvation.
"""

import heapq
from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: FCFS Scheduler
# =============================================================================
def fcfs_scheduler(processes):
    """
    TODO: Implement First-Come, First-Served (FCFS) scheduling.

    Args:
        processes: list of tuples (pid, arrival_time, burst_time)
            Example: [(1, 0, 8), (2, 1, 4), (3, 2, 9), (4, 3, 5)]

    Returns:
        dict with keys:
            "gantt_chart": list of (pid, start_time, end_time) in execution order
            "metrics": dict mapping pid -> {
                "turnaround": completion_time - arrival_time,
                "waiting":    turnaround - burst_time,
                "response":   first_run_time - arrival_time
            }
            "averages": {
                "avg_turnaround": float,
                "avg_waiting": float,
                "avg_response": float
            }

    Example:
        >>> result = fcfs_scheduler([(1, 0, 3), (2, 1, 2)])
        >>> result["gantt_chart"]
        [(1, 0, 3), (2, 3, 5)]
        >>> result["metrics"][1]
        {'turnaround': 3, 'waiting': 0, 'response': 0}
        >>> result["metrics"][2]
        {'turnaround': 4, 'waiting': 2, 'response': 2}
    """
    pass


# =============================================================================
# EXERCISE 2: Preemptive Shortest Remaining Time First (SRTF)
# =============================================================================
def srtf_scheduler(processes):
    """
    TODO: Implement preemptive Shortest Remaining Time First scheduling.

    At each time unit, the process with the shortest remaining burst time
    runs. If a new process arrives with a shorter remaining time than the
    currently running process, preempt immediately.

    Args:
        processes: list of tuples (pid, arrival_time, burst_time)
            Example: [(1, 0, 7), (2, 2, 4), (3, 4, 1), (4, 5, 4)]

    Returns:
        Same format as fcfs_scheduler:
            "gantt_chart": list of (pid, start_time, end_time)
                           Consecutive same-pid entries should be merged.
            "metrics": dict mapping pid -> {turnaround, waiting, response}
            "averages": {avg_turnaround, avg_waiting, avg_response}

    Example:
        >>> result = srtf_scheduler([(1, 0, 7), (2, 2, 4), (3, 4, 1), (4, 5, 4)])
        >>> # At t=0: P1 runs (only process)
        >>> # At t=2: P2 arrives (rem 4 < P1 rem 5), preempt P1
        >>> # At t=4: P3 arrives (rem 1 < P2 rem 2), preempt P2
        >>> # At t=5: P3 done. P2 rem=2, P4 rem=4, P1 rem=5 -> P2 runs
        >>> # At t=7: P2 done. P4 rem=4, P1 rem=5 -> P4 runs
        >>> # At t=11: P4 done. P1 runs remaining 5
        >>> # At t=16: P1 done
    """
    pass


# =============================================================================
# EXERCISE 3: Round Robin -- Find Optimal Quantum
# =============================================================================
def round_robin_optimal(processes, quantum_range):
    """
    TODO: Implement Round Robin scheduling and find the optimal quantum.

    For each quantum value in quantum_range, run the Round Robin algorithm
    and compute average turnaround time. Return the quantum that minimizes
    average turnaround time along with the full metrics for that quantum.

    Args:
        processes: list of tuples (pid, arrival_time, burst_time)
        quantum_range: iterable of quantum values to test, e.g. range(1, 11)

    Returns:
        dict with keys:
            "optimal_quantum": int, the quantum minimizing avg turnaround
            "gantt_chart": Gantt chart for the optimal quantum
            "metrics": per-process metrics for the optimal quantum
            "averages": averages for the optimal quantum
            "all_results": dict mapping quantum -> avg_turnaround for analysis

    Example:
        >>> procs = [(1, 0, 5), (2, 1, 3), (3, 2, 8)]
        >>> result = round_robin_optimal(procs, range(1, 6))
        >>> result["optimal_quantum"]  # whichever quantum minimizes avg TAT
        3
        >>> result["all_results"]  # shows avg TAT for each quantum tested
        {1: ..., 2: ..., 3: ..., 4: ..., 5: ...}
    """
    pass


# =============================================================================
# EXERCISE 4: Priority Scheduling with Aging
# =============================================================================
def priority_with_aging(processes, aging_rate):
    """
    TODO: Implement non-preemptive priority scheduling with aging.

    Lower priority number = higher priority (priority 0 is highest).
    Aging: for every time unit a process waits in the ready queue, its
    effective priority decreases (improves) by aging_rate.

    Args:
        processes: list of tuples (pid, arrival_time, burst_time, priority)
            Example: [(1, 0, 10, 3), (2, 0, 5, 0), (3, 0, 8, 2)]
        aging_rate: float, how much priority improves per time unit of waiting
            Example: 0.5 means after waiting 2 time units, effective priority
            decreases by 1.0

    Returns:
        dict with keys:
            "gantt_chart": list of (pid, start_time, end_time)
            "metrics": per-process dict with turnaround, waiting, response
            "averages": avg turnaround, waiting, response
            "aging_log": list of dicts showing effective priorities at each
                         scheduling decision point:
                         {"time": t, "pid": selected_pid,
                          "effective_priorities": {pid: eff_priority, ...}}

    Example:
        >>> procs = [(1, 0, 10, 5), (2, 0, 3, 0), (3, 0, 5, 3)]
        >>> result = priority_with_aging(procs, aging_rate=0.5)
        >>> # P2 (priority 0) runs first. After P2 finishes at t=3:
        >>> # P1 waited 3 units -> eff_priority = 5 - 3*0.5 = 3.5
        >>> # P3 waited 3 units -> eff_priority = 3 - 3*0.5 = 1.5
        >>> # P3 runs next (lower eff_priority = higher priority)
    """
    pass


# =============================================================================
# EXERCISE 5: Identify the Scheduling Algorithm
# =============================================================================
def identify_algorithm(gantt_chart, processes):
    """
    TODO: Given a Gantt chart and the original process list, determine which
    scheduling algorithm produced the Gantt chart.

    Analyze execution order and preemption patterns to identify one of:
        "FCFS", "SJF", "SRTF", "RR", "PRIORITY"

    Args:
        gantt_chart: list of (pid, start_time, end_time)
        processes: list of tuples -- (pid, arrival_time, burst_time) or
                   (pid, arrival_time, burst_time, priority)

    Returns:
        str: one of "FCFS", "SJF", "SRTF", "RR", "PRIORITY"

    Hints for identification:
        - FCFS: processes run in arrival order, no preemption
        - SJF:  processes run in burst-time order (among available), no preemption
        - SRTF: like SJF but with preemption (a process may appear in
                 multiple Gantt segments)
        - RR:   processes alternate in a cyclic pattern with equal time slices
        - PRIORITY: processes run in priority order (if priority info available)

    Example:
        >>> gantt = [(1, 0, 3), (2, 3, 5)]
        >>> procs = [(1, 0, 3), (2, 0, 5)]
        >>> identify_algorithm(gantt, procs)
        'SJF'  # or 'FCFS' -- both would produce this; prefer SJF if burst order matches
    """
    pass


# #############################################################################
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# #############################################################################
# ============================== STOP HERE ====================================
# Try the exercises above before reading further!
# =============================================================================


# -----------------------------------------------------------------------------
# SOLUTION 1: FCFS Scheduler
# -----------------------------------------------------------------------------
def _sol_fcfs_scheduler(processes):
    """Complete FCFS implementation."""
    procs = sorted(processes, key=lambda p: (p[1], p[0]))  # sort by arrival, then pid
    gantt = []
    metrics = {}
    current_time = 0

    for pid, arrival, burst in procs:
        start = max(current_time, arrival)
        end = start + burst
        gantt.append((pid, start, end))
        turnaround = end - arrival
        waiting = turnaround - burst
        response = start - arrival
        metrics[pid] = {
            "turnaround": turnaround,
            "waiting": waiting,
            "response": response,
        }
        current_time = end

    n = len(procs)
    avg_ta = sum(m["turnaround"] for m in metrics.values()) / n
    avg_wt = sum(m["waiting"] for m in metrics.values()) / n
    avg_rt = sum(m["response"] for m in metrics.values()) / n

    return {
        "gantt_chart": gantt,
        "metrics": metrics,
        "averages": {
            "avg_turnaround": avg_ta,
            "avg_waiting": avg_wt,
            "avg_response": avg_rt,
        },
    }


# -----------------------------------------------------------------------------
# SOLUTION 2: SRTF Scheduler
# -----------------------------------------------------------------------------
def _sol_srtf_scheduler(processes):
    """Complete preemptive SRTF implementation."""
    procs = sorted(processes, key=lambda p: p[1])
    n = len(procs)

    remaining = {}       # pid -> remaining burst
    arrival = {}         # pid -> arrival time
    burst_orig = {}      # pid -> original burst
    for pid, arr, bur in procs:
        remaining[pid] = bur
        arrival[pid] = arr
        burst_orig[pid] = bur

    first_run = {}       # pid -> first time it ran
    completion = {}      # pid -> completion time
    gantt_raw = []       # (pid, start, end) per time unit

    completed = 0
    current_time = 0
    proc_idx = 0
    ready_heap = []      # (remaining_time, pid)
    running_pid = None

    total_time_needed = max(a + b for _, a, b in procs)
    # Upper bound: run until all done
    while completed < n:
        # Add newly arrived processes
        while proc_idx < n and procs[proc_idx][1] <= current_time:
            pid = procs[proc_idx][0]
            heapq.heappush(ready_heap, (remaining[pid], pid))
            proc_idx += 1

        if not ready_heap:
            # CPU idle -- advance to next arrival
            if proc_idx < n:
                current_time = procs[proc_idx][1]
                continue
            else:
                break

        rem, pid = heapq.heappop(ready_heap)
        # Refresh remaining in case it was updated
        rem = remaining[pid]
        if rem <= 0:
            continue

        if pid not in first_run:
            first_run[pid] = current_time

        # Determine how long this process runs before next arrival or completion
        next_arrival = procs[proc_idx][1] if proc_idx < n else float("inf")
        run_duration = min(rem, next_arrival - current_time)
        run_duration = max(run_duration, 1)  # at least 1 time unit

        start = current_time
        end = start + run_duration
        gantt_raw.append((pid, start, end))

        remaining[pid] -= run_duration
        current_time = end

        if remaining[pid] <= 0:
            completion[pid] = current_time
            completed += 1
        else:
            heapq.heappush(ready_heap, (remaining[pid], pid))

    # Merge consecutive Gantt entries for the same pid
    gantt = []
    for entry in gantt_raw:
        if gantt and gantt[-1][0] == entry[0] and gantt[-1][2] == entry[1]:
            gantt[-1] = (gantt[-1][0], gantt[-1][1], entry[2])
        else:
            gantt.append(list(entry))
    gantt = [tuple(g) for g in gantt]

    # Compute metrics
    metrics = {}
    for pid in arrival:
        ta = completion[pid] - arrival[pid]
        wt = ta - burst_orig[pid]
        rt = first_run[pid] - arrival[pid]
        metrics[pid] = {"turnaround": ta, "waiting": wt, "response": rt}

    avg_ta = sum(m["turnaround"] for m in metrics.values()) / n
    avg_wt = sum(m["waiting"] for m in metrics.values()) / n
    avg_rt = sum(m["response"] for m in metrics.values()) / n

    return {
        "gantt_chart": gantt,
        "metrics": metrics,
        "averages": {
            "avg_turnaround": avg_ta,
            "avg_waiting": avg_wt,
            "avg_response": avg_rt,
        },
    }


# -----------------------------------------------------------------------------
# SOLUTION 3: Round Robin -- Find Optimal Quantum
# -----------------------------------------------------------------------------
def _sol_round_robin(processes, quantum):
    """Run Round Robin with a given quantum. Returns (gantt, metrics, averages)."""
    procs = sorted(processes, key=lambda p: p[1])
    n = len(procs)

    remaining = {pid: bur for pid, _, bur in procs}
    arrival = {pid: arr for pid, arr, _ in procs}
    burst_orig = {pid: bur for pid, _, bur in procs}
    first_run = {}
    completion = {}

    ready_queue = deque()
    gantt_raw = []
    current_time = 0
    proc_idx = 0
    completed = 0

    # Add processes arriving at time 0
    while proc_idx < n and procs[proc_idx][1] <= current_time:
        ready_queue.append(procs[proc_idx][0])
        proc_idx += 1

    while completed < n:
        if not ready_queue:
            if proc_idx < n:
                current_time = procs[proc_idx][1]
                while proc_idx < n and procs[proc_idx][1] <= current_time:
                    ready_queue.append(procs[proc_idx][0])
                    proc_idx += 1
            else:
                break

        pid = ready_queue.popleft()
        if remaining[pid] <= 0:
            continue

        if pid not in first_run:
            first_run[pid] = current_time

        run_time = min(quantum, remaining[pid])
        start = current_time
        end = start + run_time
        gantt_raw.append((pid, start, end))

        remaining[pid] -= run_time
        current_time = end

        # Add any processes that arrived during this slice
        while proc_idx < n and procs[proc_idx][1] <= current_time:
            ready_queue.append(procs[proc_idx][0])
            proc_idx += 1

        if remaining[pid] > 0:
            ready_queue.append(pid)
        else:
            completion[pid] = current_time
            completed += 1

    # Merge consecutive same-pid entries
    gantt = []
    for entry in gantt_raw:
        if gantt and gantt[-1][0] == entry[0] and gantt[-1][2] == entry[1]:
            gantt[-1] = (gantt[-1][0], gantt[-1][1], entry[2])
        else:
            gantt.append(list(entry))
    gantt = [tuple(g) for g in gantt]

    metrics = {}
    for pid in arrival:
        ta = completion[pid] - arrival[pid]
        wt = ta - burst_orig[pid]
        rt = first_run[pid] - arrival[pid]
        metrics[pid] = {"turnaround": ta, "waiting": wt, "response": rt}

    avg_ta = sum(m["turnaround"] for m in metrics.values()) / n
    avg_wt = sum(m["waiting"] for m in metrics.values()) / n
    avg_rt = sum(m["response"] for m in metrics.values()) / n

    return gantt, metrics, {
        "avg_turnaround": avg_ta,
        "avg_waiting": avg_wt,
        "avg_response": avg_rt,
    }


def _sol_round_robin_optimal(processes, quantum_range):
    """Find the optimal quantum that minimizes average turnaround time."""
    all_results = {}
    best_quantum = None
    best_avg_ta = float("inf")
    best_data = None

    for q in quantum_range:
        gantt, metrics, averages = _sol_round_robin(processes, q)
        avg_ta = averages["avg_turnaround"]
        all_results[q] = avg_ta
        if avg_ta < best_avg_ta:
            best_avg_ta = avg_ta
            best_quantum = q
            best_data = (gantt, metrics, averages)

    gantt, metrics, averages = best_data
    return {
        "optimal_quantum": best_quantum,
        "gantt_chart": gantt,
        "metrics": metrics,
        "averages": averages,
        "all_results": all_results,
    }


# -----------------------------------------------------------------------------
# SOLUTION 4: Priority Scheduling with Aging
# -----------------------------------------------------------------------------
def _sol_priority_with_aging(processes, aging_rate):
    """Non-preemptive priority scheduling with aging."""
    procs = sorted(processes, key=lambda p: p[1])
    n = len(procs)

    remaining_procs = []
    for pid, arr, bur, pri in procs:
        remaining_procs.append({
            "pid": pid, "arrival": arr, "burst": bur,
            "base_priority": pri,
        })

    gantt = []
    metrics = {}
    aging_log = []
    current_time = 0
    completed = set()
    proc_idx = 0
    ready = []

    while len(completed) < n:
        # Add newly arrived processes
        while proc_idx < n and procs[proc_idx][1] <= current_time:
            p = remaining_procs[proc_idx]
            if p["pid"] not in completed:
                ready.append(p)
            proc_idx += 1

        # Filter out completed from ready
        ready = [p for p in ready if p["pid"] not in completed]

        if not ready:
            if proc_idx < n:
                current_time = procs[proc_idx][1]
                continue
            else:
                break

        # Compute effective priorities
        eff_priorities = {}
        for p in ready:
            wait_time = current_time - p["arrival"]
            eff_pri = p["base_priority"] - (wait_time * aging_rate)
            eff_priorities[p["pid"]] = eff_pri

        # Select process with lowest effective priority (highest priority)
        selected = min(ready, key=lambda p: (eff_priorities[p["pid"]], p["pid"]))

        aging_log.append({
            "time": current_time,
            "pid": selected["pid"],
            "effective_priorities": dict(eff_priorities),
        })

        start = current_time
        end = start + selected["burst"]
        gantt.append((selected["pid"], start, end))

        turnaround = end - selected["arrival"]
        waiting = turnaround - selected["burst"]
        response = start - selected["arrival"]
        metrics[selected["pid"]] = {
            "turnaround": turnaround,
            "waiting": waiting,
            "response": response,
        }

        completed.add(selected["pid"])
        current_time = end

    avg_ta = sum(m["turnaround"] for m in metrics.values()) / n
    avg_wt = sum(m["waiting"] for m in metrics.values()) / n
    avg_rt = sum(m["response"] for m in metrics.values()) / n

    return {
        "gantt_chart": gantt,
        "metrics": metrics,
        "averages": {
            "avg_turnaround": avg_ta,
            "avg_waiting": avg_wt,
            "avg_response": avg_rt,
        },
        "aging_log": aging_log,
    }


# -----------------------------------------------------------------------------
# SOLUTION 5: Identify the Scheduling Algorithm
# -----------------------------------------------------------------------------
def _sol_identify_algorithm(gantt_chart, processes):
    """Identify the scheduling algorithm from a Gantt chart."""
    has_priority = len(processes[0]) == 4
    proc_map = {}
    for p in processes:
        pid = p[0]
        proc_map[pid] = {
            "arrival": p[1],
            "burst": p[2],
            "priority": p[3] if has_priority else None,
        }

    # Check for preemption: does any pid appear in multiple Gantt segments?
    pid_segments = {}
    for pid, start, end in gantt_chart:
        pid_segments.setdefault(pid, []).append((start, end))

    has_preemption = any(len(segs) > 1 for segs in pid_segments.values())

    # Check if it looks like Round Robin: equal-length slices (except last)
    if has_preemption:
        # For RR, all non-final slices should be equal
        non_final_lengths = []
        for pid, segs in pid_segments.items():
            for seg_start, seg_end in segs[:-1]:  # all but last segment
                non_final_lengths.append(seg_end - seg_start)

        if non_final_lengths:
            quantum_candidate = non_final_lengths[0]
            is_rr = all(l == quantum_candidate for l in non_final_lengths)
            # Also check that final segments are <= quantum
            final_ok = all(
                segs[-1][1] - segs[-1][0] <= quantum_candidate
                for segs in pid_segments.values()
            )
            if is_rr and final_ok:
                return "RR"

        # Preemptive but not RR -> check SRTF
        # Verify: at each preemption point, the selected process has shortest
        # remaining time among available processes
        return "SRTF"

    # No preemption -- check FCFS, SJF, or PRIORITY
    execution_order = [pid for pid, _, _ in gantt_chart]

    # Check FCFS: ordered by arrival time
    arrivals_in_exec_order = [proc_map[pid]["arrival"] for pid in execution_order]
    is_fcfs = all(
        arrivals_in_exec_order[i] <= arrivals_in_exec_order[i + 1]
        for i in range(len(arrivals_in_exec_order) - 1)
    )

    # Check SJF: at each scheduling point, the process with shortest burst
    # among available processes was chosen
    is_sjf = True
    time_cursor = 0
    scheduled = set()
    for pid, start, end in gantt_chart:
        available = [
            p for p in processes
            if p[0] not in scheduled and p[1] <= start
        ]
        if available:
            shortest = min(available, key=lambda p: (p[2], p[1], p[0]))
            if shortest[0] != pid:
                is_sjf = False
                break
        scheduled.add(pid)
        time_cursor = end

    # Check PRIORITY: ordered by priority among available processes
    is_priority = False
    if has_priority:
        is_priority = True
        scheduled = set()
        for pid, start, end in gantt_chart:
            available = [
                p for p in processes
                if p[0] not in scheduled and p[1] <= start
            ]
            if available:
                highest_pri = min(available, key=lambda p: (p[3], p[1], p[0]))
                if highest_pri[0] != pid:
                    is_priority = False
                    break
            scheduled.add(pid)

    if is_sjf:
        return "SJF"
    if has_priority and is_priority:
        return "PRIORITY"
    if is_fcfs:
        return "FCFS"

    # Fallback
    return "FCFS"


# #############################################################################
#                           MAIN -- RUN & VERIFY
# #############################################################################

def _print_gantt(gantt_chart, label=""):
    """Pretty-print a Gantt chart."""
    if label:
        print(f"\n  {label}")
    timeline = ""
    labels = ""
    for pid, start, end in gantt_chart:
        width = max((end - start) * 2, 4)
        timeline += f"|{'-' * width}"
        pid_str = f"P{pid}"
        labels += f"|{pid_str:^{width}}"
    timeline += "|"
    labels += "|"
    print(f"  {labels}")
    print(f"  {timeline}")
    times = "  "
    for _, start, end in gantt_chart:
        width = max((end - start) * 2, 4)
        times += f"{start:<{width + 1}}"
    times += str(gantt_chart[-1][2])
    print(times)


def _print_metrics(result):
    """Print per-process metrics and averages."""
    print("\n  Per-process metrics:")
    print(f"  {'PID':>5} {'Turnaround':>12} {'Waiting':>10} {'Response':>10}")
    print(f"  {'-'*5} {'-'*12} {'-'*10} {'-'*10}")
    for pid in sorted(result["metrics"]):
        m = result["metrics"][pid]
        print(f"  P{pid:>4} {m['turnaround']:>12} {m['waiting']:>10} {m['response']:>10}")
    avg = result["averages"]
    print(f"\n  Averages:  TAT={avg['avg_turnaround']:.2f}  "
          f"WT={avg['avg_waiting']:.2f}  RT={avg['avg_response']:.2f}")


if __name__ == "__main__":
    print(__doc__)

    print("=" * 77)
    print(" EXERCISE DESCRIPTIONS")
    print("=" * 77)

    exercises = [
        ("Exercise 1", "FCFS Scheduler",
         "Implement First-Come, First-Served scheduling with full metrics."),
        ("Exercise 2", "SRTF Scheduler",
         "Implement preemptive Shortest Remaining Time First scheduling."),
        ("Exercise 3", "Round Robin -- Optimal Quantum",
         "Implement Round Robin and find the quantum minimizing avg TAT."),
        ("Exercise 4", "Priority Scheduling with Aging",
         "Implement priority scheduling with aging to prevent starvation."),
        ("Exercise 5", "Identify Scheduling Algorithm",
         "Given a Gantt chart, determine which algorithm produced it."),
    ]
    for num, title, desc in exercises:
        print(f"\n  {num}: {title}")
        print(f"    {desc}")

    # =========================================================================
    # Test data
    # =========================================================================
    test_procs = [(1, 0, 8), (2, 1, 4), (3, 2, 9), (4, 3, 5)]
    test_procs_priority = [(1, 0, 10, 5), (2, 0, 3, 0), (3, 0, 5, 3),
                           (4, 2, 7, 4), (5, 3, 2, 1)]

    # =========================================================================
    # Solution 1: FCFS
    # =========================================================================
    print("\n" + "=" * 77)
    print(" SOLUTION 1: FCFS Scheduler")
    print("=" * 77)
    print(f"\n  Input processes (pid, arrival, burst): {test_procs}")

    result = _sol_fcfs_scheduler(test_procs)
    _print_gantt(result["gantt_chart"], "Gantt Chart:")
    _print_metrics(result)

    # =========================================================================
    # Solution 2: SRTF
    # =========================================================================
    print("\n" + "=" * 77)
    print(" SOLUTION 2: SRTF Scheduler")
    print("=" * 77)
    srtf_procs = [(1, 0, 7), (2, 2, 4), (3, 4, 1), (4, 5, 4)]
    print(f"\n  Input processes (pid, arrival, burst): {srtf_procs}")

    result = _sol_srtf_scheduler(srtf_procs)
    _print_gantt(result["gantt_chart"], "Gantt Chart:")
    _print_metrics(result)

    # =========================================================================
    # Solution 3: Round Robin Optimal Quantum
    # =========================================================================
    print("\n" + "=" * 77)
    print(" SOLUTION 3: Round Robin -- Optimal Quantum")
    print("=" * 77)
    rr_procs = [(1, 0, 10), (2, 0, 5), (3, 0, 8)]
    print(f"\n  Input processes (pid, arrival, burst): {rr_procs}")
    print(f"  Testing quantum range: 1 to 10")

    result = _sol_round_robin_optimal(rr_procs, range(1, 11))
    print(f"\n  Optimal quantum: {result['optimal_quantum']}")
    print(f"\n  Avg turnaround per quantum:")
    for q in sorted(result["all_results"]):
        marker = " <-- optimal" if q == result["optimal_quantum"] else ""
        print(f"    Q={q:>2}: avg TAT = {result['all_results'][q]:.2f}{marker}")
    _print_gantt(result["gantt_chart"], "Gantt Chart (optimal quantum):")
    _print_metrics(result)

    # =========================================================================
    # Solution 4: Priority with Aging
    # =========================================================================
    print("\n" + "=" * 77)
    print(" SOLUTION 4: Priority Scheduling with Aging")
    print("=" * 77)
    print(f"\n  Input processes (pid, arrival, burst, priority): {test_procs_priority}")
    print(f"  Aging rate: 0.5 per time unit")

    result = _sol_priority_with_aging(test_procs_priority, aging_rate=0.5)
    _print_gantt(result["gantt_chart"], "Gantt Chart:")
    _print_metrics(result)

    print("\n  Aging log (scheduling decisions):")
    for entry in result["aging_log"]:
        print(f"    t={entry['time']:>3}: selected P{entry['pid']}, "
              f"effective priorities = "
              + ", ".join(f"P{p}:{v:.1f}"
                          for p, v in sorted(entry["effective_priorities"].items())))

    # =========================================================================
    # Solution 5: Identify Algorithm
    # =========================================================================
    print("\n" + "=" * 77)
    print(" SOLUTION 5: Identify Scheduling Algorithm")
    print("=" * 77)

    # Test case 1: FCFS
    fcfs_gantt = [(1, 0, 8), (2, 8, 12), (3, 12, 21), (4, 21, 26)]
    fcfs_procs = [(1, 0, 8), (2, 1, 4), (3, 2, 9), (4, 3, 5)]
    algo = _sol_identify_algorithm(fcfs_gantt, fcfs_procs)
    print(f"\n  Test 1 -- Gantt: {fcfs_gantt}")
    print(f"           Procs: {fcfs_procs}")
    print(f"           Identified: {algo}")

    # Test case 2: SJF (non-preemptive)
    sjf_procs = [(1, 0, 6), (2, 0, 2), (3, 0, 8), (4, 0, 3)]
    sjf_gantt = [(2, 0, 2), (4, 2, 5), (1, 5, 11), (3, 11, 19)]
    algo = _sol_identify_algorithm(sjf_gantt, sjf_procs)
    print(f"\n  Test 2 -- Gantt: {sjf_gantt}")
    print(f"           Procs: {sjf_procs}")
    print(f"           Identified: {algo}")

    # Test case 3: Round Robin (quantum=3)
    rr_test_procs = [(1, 0, 7), (2, 0, 4), (3, 0, 2)]
    rr_gantt = [(1, 0, 3), (2, 3, 6), (3, 6, 8), (1, 8, 11), (2, 11, 12), (1, 12, 13)]
    algo = _sol_identify_algorithm(rr_gantt, rr_test_procs)
    print(f"\n  Test 3 -- Gantt: {rr_gantt}")
    print(f"           Procs: {rr_test_procs}")
    print(f"           Identified: {algo}")

    # Test case 4: PRIORITY
    pri_procs = [(1, 0, 5, 3), (2, 0, 3, 1), (3, 0, 8, 2)]
    pri_gantt = [(2, 0, 3), (3, 3, 11), (1, 11, 16)]
    algo = _sol_identify_algorithm(pri_gantt, pri_procs)
    print(f"\n  Test 4 -- Gantt: {pri_gantt}")
    print(f"           Procs: {pri_procs}")
    print(f"           Identified: {algo}")

    print("\n" + "=" * 77)
    print(" All solutions executed successfully.")
    print("=" * 77)
