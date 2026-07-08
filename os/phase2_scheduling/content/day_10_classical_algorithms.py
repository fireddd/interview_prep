"""
Day 10: Classical Scheduling Algorithms
========================================

Deep dive into the five classical CPU scheduling algorithms that every OS
textbook covers -- and that HFT interviewers love to probe. We implement
each algorithm from scratch, visualize execution with ASCII Gantt charts,
and compute the metrics that matter: turnaround time, waiting time, and
response time.

==============================================================================
1. FIRST COME FIRST SERVED (FCFS)
==============================================================================

The simplest possible scheduler: a plain FIFO queue.  Processes are dispatched
in the order they arrive in the ready queue.  No preemption -- once a process
starts, it runs to completion.

    Ready Queue:  [P1] -> [P2] -> [P3] -> CPU

Gantt chart example (P1=6, P2=3, P3=4, all arrive at t=0):

    Time:  0     3     6     9    13
           |--P1--|--P1--|--P2--|--P3--|
           |  P1 (burst=6)  |P2(3)|P3(4)|

    Process  Arrival  Burst  Finish  Turnaround  Waiting
    P1       0        6      6       6           0
    P2       0        3      9       9           6
    P3       0        4      13      13          9
    Avg turnaround = (6+9+13)/3 = 9.33
    Avg waiting    = (0+6+9)/3  = 5.00

CONVOY EFFECT:  When a long CPU-bound process arrives first, every short
process behind it must wait.  This inflates average waiting time dramatically.
In an HFT context, imagine a fat batch job holding up latency-critical
market-data handlers -- unacceptable.

==============================================================================
2. SHORTEST JOB FIRST (SJF) / SHORTEST REMAINING TIME FIRST (SRTF)
==============================================================================

SJF selects the process with the smallest burst time.  It is provably optimal
for minimizing average waiting time among non-preemptive algorithms (the proof
is a simple exchange argument).

Non-preemptive SJF (same processes, all arrive at t=0):

    Sorted by burst: P2(3) < P3(4) < P1(6)

    Time:  0     3     7    13
           |--P2--|--P3--|--P1--|

    Process  Arrival  Burst  Finish  Turnaround  Waiting
    P2       0        3      3       3           0
    P3       0        4      7       7           3
    P1       0        6      13      13          7
    Avg turnaround = (3+7+13)/3 = 7.67
    Avg waiting    = (0+3+7)/3  = 3.33   <-- better than FCFS

Preemptive SJF (SRTF / STCF):  At every time unit (or whenever a new process
arrives), the scheduler picks the process with the shortest REMAINING time.
If a newly arrived process has a shorter remaining burst, the current process
is preempted.

    Example: P1(arr=0,burst=7), P2(arr=2,burst=4), P3(arr=4,burst=1), P4(arr=5,burst=4)

    Time: 0  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15 16
          |P1|P1|P2|P2|P3|P2|P2|P4|P4|P4|P4|P1|P1|P1|P1|P1|

    At t=2 P2 arrives with burst=4 < P1 remaining=5, so P2 preempts P1.
    At t=4 P3 arrives with burst=1 < P2 remaining=2, so P3 preempts P2.
    At t=5 P3 done, P2 remaining=2 < P4 burst=4 < P1 remaining=5, so P2 runs.

THE PREDICTION PROBLEM:  SJF requires knowing burst times in advance.  In
practice we estimate using exponential averaging:
    tau_(n+1) = alpha * t_n + (1 - alpha) * tau_n
where t_n is the actual nth burst and tau_n is the nth prediction.

==============================================================================
3. ROUND ROBIN (RR)
==============================================================================

Each process gets a fixed time quantum (q).  After q time units, the running
process is preempted and placed at the back of the ready queue.

    Circular queue:  -> [P1] -> [P2] -> [P3] -> [P1] -> ...

Example (q=2, P1=6, P2=3, P3=4, all arrive t=0):

    Time: 0  1  2  3  4  5  6  7  8  9 10 11 12 13
          |P1|P1|P2|P2|P3|P3|P1|P1|P2|P3|P3|P1|P1|
                                      ^P2 finishes (1 unit left from burst=3)

QUANTUM SIZE TRADEOFFS:
    q -> infinity:  Degrades to FCFS (no preemption ever occurs).
    q -> 0:         "Processor sharing" -- perfect fairness but infinite
                    context-switch overhead.  Each switch costs ~1-10 us
                    on modern hardware.

    Rule of thumb: q should be large enough that 80% of CPU bursts complete
    within one quantum.  Linux CFS uses a dynamic "nice-weighted" virtual
    runtime rather than a fixed quantum.

    Context switch overhead with small quantum:
    +------+------+------+------+------+------+------+
    |P1|cs |P2|cs |P3|cs |P1|cs |P2|cs |P3|cs |...  |
    +------+------+------+------+------+------+------+
    "cs" = context switch overhead (save/restore registers, TLB flush)

==============================================================================
4. PRIORITY SCHEDULING
==============================================================================

Each process has a priority (lower number = higher priority in our
implementation, matching Unix convention).  The scheduler always runs the
highest-priority ready process.

Static priority:  Set once, never changes.
Dynamic priority: Adjusted over time based on aging, CPU usage, etc.

STARVATION PROBLEM:  Low-priority processes may never run if high-priority
processes keep arriving.  In an HFT system, you might intentionally starve
housekeeping threads to guarantee latency for market-data handlers -- but
you must be aware of the tradeoff.

AGING SOLUTION:  Gradually increase the priority of waiting processes.
After every T time units of waiting, boost priority by 1.  Eventually
even the lowest-priority process reaches the top.

    Without aging:                   With aging (boost every 5 ticks):
    P1(pri=1) runs forever           P1(pri=1) runs
    P2(pri=5) starves                P2 pri: 5 -> 4 -> 3 -> 2 -> 1 -> runs!

==============================================================================
5. MULTILEVEL FEEDBACK QUEUE (MLFQ)
==============================================================================

The most sophisticated classical algorithm.  Used (in modified form) by
Windows, macOS, and older Linux schedulers (O(1) scheduler).

Structure (3-level example):

    Queue 0 (highest priority, quantum=2):  [interactive processes]
        |
        | demotion (used full quantum)
        v
    Queue 1 (medium priority, quantum=4):   [mixed processes]
        |
        | demotion (used full quantum)
        v
    Queue 2 (lowest priority, quantum=8):   [CPU-bound batch processes]

MLFQ RULES:
    Rule 1: If priority(A) > priority(B), A runs.
    Rule 2: If priority(A) == priority(B), run in Round Robin.
    Rule 3: New processes enter at the highest priority queue.
    Rule 4: If a process uses its entire time quantum, it is demoted.
            If it yields the CPU before the quantum expires (e.g., I/O),
            it stays at the same level.
    Rule 5 (Priority Boost): Periodically move ALL processes to the top
            queue to prevent starvation and handle phase changes.

WHY MLFQ APPROXIMATES SJF:
    Short interactive jobs stay in the top queue (they yield before the
    quantum expires for I/O).  Long CPU-bound jobs sink to the bottom.
    This naturally sorts processes by burst length without requiring
    advance knowledge -- which is exactly the SJF ordering.

    ASCII diagram of MLFQ behavior:

    Process X (interactive):  arrives -> Q0 -> yields (I/O) -> Q0 -> yields -> Q0
    Process Y (CPU-bound):    arrives -> Q0 -> full quantum -> Q1 -> full quantum -> Q2

==============================================================================
6. ALGORITHM COMPARISON
==============================================================================

    +----------+------------+-----------+----------+-----------+----------+
    |Algorithm | Throughput | Response  | Fairness | Starvation| Overhead |
    |          |            | Time      |          | Risk      |          |
    +----------+------------+-----------+----------+-----------+----------+
    | FCFS     | Medium     | Poor      | Fair*    | No        | Lowest   |
    | SJF      | High       | Good**    | Poor     | Yes       | Low      |
    | SRTF     | Highest    | Best**    | Poor     | Yes       | Medium   |
    | RR       | Medium     | Good      | Best     | No        | High***  |
    | Priority | Varies     | Varies    | Poor     | Yes       | Low      |
    | MLFQ     | High       | Good      | Good     | No****    | Medium   |
    +----------+------------+-----------+----------+-----------+----------+

    *   Fair in arrival order, not in execution time
    **  Optimal for avg waiting time, but only with perfect burst prediction
    *** Overhead from frequent context switches; depends on quantum
    **** With periodic priority boost (Rule 5)

==============================================================================
INTERVIEW Q&A
==============================================================================

Q: Why is SJF optimal but impractical?
A: SJF minimizes average waiting time (provable via exchange argument: any
   swap of a shorter job behind a longer one increases total waiting time).
   It is impractical because future CPU burst durations are unknown.  We can
   only estimate them via exponential averaging or ML models, which adds
   error and overhead.  In HFT, you sometimes CAN predict burst times
   (e.g., fixed-size message parsing), which makes SJF-like scheduling
   viable for specialized workloads.

Q: What is the convoy effect in FCFS?
A: When a single long CPU-bound process monopolizes the CPU, all shorter
   processes queue behind it, leading to high average waiting times even if
   most jobs are short.  Named by analogy with a slow truck on a one-lane
   road causing a convoy of cars.  In HFT systems, this is why you NEVER
   use a simple FIFO scheduler for mixed workloads -- a batch risk
   calculation could block a latency-critical order handler.

Q: How does MLFQ approximate SJF without knowing burst times?
A: MLFQ uses observed behavior as a proxy for burst length.  Short
   interactive jobs voluntarily yield the CPU (for I/O) before the quantum
   expires, so they stay in high-priority queues.  Long CPU-bound jobs
   consume their full quantum and get demoted.  Over time, processes
   naturally sort by burst length -- short jobs at the top, long jobs at
   the bottom -- mimicking SJF's ordering without any prediction.

Q: What is the tradeoff in choosing Round Robin quantum size?
A: Large quantum -> fewer context switches but worse response time (degrades
   to FCFS in the limit).  Small quantum -> better response time but more
   context-switch overhead (register save/restore, TLB flush, cache
   pollution).  Rule of thumb: pick q so that 80% of bursts complete within
   one quantum.  In HFT, RR is rarely used directly; CFS or custom
   schedulers with weighted fair queueing are preferred.

Q: How do you prevent starvation in priority scheduling?
A: AGING: periodically increment the priority of waiting processes.  After
   enough time, even the lowest-priority process reaches the top.  In MLFQ,
   the equivalent is the periodic "priority boost" (Rule 5) that moves all
   processes to the highest queue.  In practice, Linux CFS avoids starvation
   entirely by using a red-black tree of virtual runtimes -- every process
   eventually becomes the one with the smallest vruntime.
"""

import heapq
from collections import deque
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

# ==============================================================================
# Common data structures and utilities
# ==============================================================================

@dataclass
class Process:
    pid: str
    arrival: int
    burst: int
    priority: int = 0
    remaining: int = 0
    start_time: int = -1
    finish_time: int = 0
    waiting_time: int = 0

    def __post_init__(self):
        if self.remaining == 0:
            self.remaining = self.burst


def print_gantt_chart(timeline: List[str], label: str = ""):
    """Print an ASCII Gantt chart from a timeline list where timeline[t] = pid."""
    if label:
        print(f"  {label}")
    if not timeline:
        print("  (empty timeline)")
        return

    # Build compressed runs
    runs = []
    current = timeline[0]
    start = 0
    for t in range(1, len(timeline)):
        if timeline[t] != current:
            runs.append((current, start, t))
            current = timeline[t]
            start = t
    runs.append((current, start, len(timeline)))

    # Print time axis
    max_t = len(timeline)
    time_row = "  Time: "
    for t in range(max_t + 1):
        time_row += f"{t:<3}"
    print(time_row)

    # Print process bar
    bar = "        "
    for pid, s, e in runs:
        width = (e - s) * 3
        name = pid if pid != "idle" else "---"
        bar += f"|{name:^{width - 1}}"
    bar += "|"
    print(bar)
    print()


def compute_metrics(processes: List[Process]) -> dict:
    """Compute average turnaround and waiting times."""
    n = len(processes)
    turnarounds = []
    waitings = []
    responses = []
    for p in processes:
        turnaround = p.finish_time - p.arrival
        waiting = turnaround - p.burst
        response = p.start_time - p.arrival if p.start_time >= 0 else 0
        turnarounds.append(turnaround)
        waitings.append(waiting)
        responses.append(response)
    return {
        "avg_turnaround": sum(turnarounds) / n if n else 0,
        "avg_waiting": sum(waitings) / n if n else 0,
        "avg_response": sum(responses) / n if n else 0,
        "turnarounds": turnarounds,
        "waitings": waitings,
        "responses": responses,
    }


def print_metrics_table(processes: List[Process], metrics: dict):
    """Print a formatted table of per-process and average metrics."""
    print(f"  {'PID':<6}{'Arrival':<9}{'Burst':<8}{'Finish':<9}"
          f"{'Turnaround':<13}{'Waiting':<10}{'Response':<10}")
    print(f"  {'-'*65}")
    for i, p in enumerate(processes):
        ta = metrics["turnarounds"][i]
        wt = metrics["waitings"][i]
        rt = metrics["responses"][i]
        print(f"  {p.pid:<6}{p.arrival:<9}{p.burst:<8}{p.finish_time:<9}"
              f"{ta:<13}{wt:<10}{rt:<10}")
    print(f"  {'-'*65}")
    print(f"  {'AVG':<6}{'':<9}{'':<8}{'':<9}"
          f"{metrics['avg_turnaround']:<13.2f}"
          f"{metrics['avg_waiting']:<10.2f}"
          f"{metrics['avg_response']:<10.2f}")
    print()


# ==============================================================================
# DEMO 1: FCFS Scheduler
# ==============================================================================

def demo_1():
    print("=" * 60)
    print("DEMO 1: FIRST COME FIRST SERVED (FCFS)")
    print("=" * 60)
    print()

    # Process data: (pid, arrival_time, burst_time)
    process_data = [
        ("P1", 0, 7),
        ("P2", 1, 4),
        ("P3", 2, 1),
        ("P4", 3, 5),
    ]

    processes = [Process(pid=pid, arrival=arr, burst=burst)
                 for pid, arr, burst in process_data]

    # Sort by arrival time (stable for ties -> FCFS order)
    processes.sort(key=lambda p: p.arrival)

    timeline = []
    current_time = 0

    print("  FCFS: processes served in arrival order, no preemption.")
    print()

    for p in processes:
        if current_time < p.arrival:
            # CPU idle
            for _ in range(p.arrival - current_time):
                timeline.append("idle")
            current_time = p.arrival
        p.start_time = current_time
        for _ in range(p.burst):
            timeline.append(p.pid)
        current_time += p.burst
        p.finish_time = current_time

    print_gantt_chart(timeline, "FCFS Gantt Chart:")
    metrics = compute_metrics(processes)
    print_metrics_table(processes, metrics)

    # Show convoy effect
    print("  CONVOY EFFECT DEMO:")
    print("  Moving P1 (longest job) to arrive first with short jobs behind it.")
    convoy_data = [
        ("P_long", 0, 10),
        ("P_s1", 1, 1),
        ("P_s2", 2, 1),
        ("P_s3", 3, 1),
    ]
    convoy_procs = [Process(pid=pid, arrival=arr, burst=burst)
                    for pid, arr, burst in convoy_data]
    convoy_procs.sort(key=lambda p: p.arrival)
    timeline2 = []
    t = 0
    for p in convoy_procs:
        if t < p.arrival:
            for _ in range(p.arrival - t):
                timeline2.append("idle")
            t = p.arrival
        p.start_time = t
        for _ in range(p.burst):
            timeline2.append(p.pid)
        t += p.burst
        p.finish_time = t
    print_gantt_chart(timeline2, "Convoy Effect Gantt Chart:")
    m2 = compute_metrics(convoy_procs)
    print_metrics_table(convoy_procs, m2)
    print(f"  Short jobs wait avg {m2['avg_waiting']:.1f} time units due to convoy effect!")
    print()


# ==============================================================================
# DEMO 2: SJF (Non-Preemptive) and SRTF (Preemptive)
# ==============================================================================

def demo_2():
    print("=" * 60)
    print("DEMO 2: SHORTEST JOB FIRST (SJF) & SRTF")
    print("=" * 60)
    print()

    process_data = [
        ("P1", 0, 7),
        ("P2", 2, 4),
        ("P3", 4, 1),
        ("P4", 5, 4),
    ]

    # --- Non-preemptive SJF ---
    print("  --- Non-Preemptive SJF ---")
    print()
    processes = [Process(pid=pid, arrival=arr, burst=burst)
                 for pid, arr, burst in process_data]

    timeline = []
    current_time = 0
    completed = 0
    n = len(processes)
    done = [False] * n

    while completed < n:
        # Find available processes sorted by burst (ties broken by arrival)
        candidates = [(processes[i].burst, processes[i].arrival, i)
                      for i in range(n)
                      if not done[i] and processes[i].arrival <= current_time]
        if not candidates:
            timeline.append("idle")
            current_time += 1
            continue

        candidates.sort()
        idx = candidates[0][2]
        p = processes[idx]
        p.start_time = current_time
        for _ in range(p.burst):
            timeline.append(p.pid)
        current_time += p.burst
        p.finish_time = current_time
        done[idx] = True
        completed += 1

    print_gantt_chart(timeline, "Non-Preemptive SJF Gantt Chart:")
    metrics = compute_metrics(processes)
    print_metrics_table(processes, metrics)

    # --- Preemptive SJF (SRTF) ---
    print("  --- Preemptive SJF (Shortest Remaining Time First) ---")
    print()
    processes2 = [Process(pid=pid, arrival=arr, burst=burst)
                  for pid, arr, burst in process_data]

    timeline2 = []
    current_time = 0
    completed = 0
    n = len(processes2)
    first_run = [False] * n

    total_burst = sum(p.burst for p in processes2)
    max_time = max(p.arrival for p in processes2) + total_burst + 1

    while completed < n and current_time < max_time:
        # Find process with shortest remaining time among arrived processes
        best_idx = -1
        best_remaining = float("inf")
        for i in range(n):
            p = processes2[i]
            if p.arrival <= current_time and p.remaining > 0:
                if p.remaining < best_remaining or (
                    p.remaining == best_remaining and p.arrival < processes2[best_idx].arrival
                ):
                    best_remaining = p.remaining
                    best_idx = i

        if best_idx == -1:
            timeline2.append("idle")
            current_time += 1
            continue

        p = processes2[best_idx]
        if not first_run[best_idx]:
            p.start_time = current_time
            first_run[best_idx] = True

        timeline2.append(p.pid)
        p.remaining -= 1
        current_time += 1

        if p.remaining == 0:
            p.finish_time = current_time
            completed += 1

    print_gantt_chart(timeline2, "SRTF (Preemptive SJF) Gantt Chart:")
    metrics2 = compute_metrics(processes2)
    print_metrics_table(processes2, metrics2)

    print(f"  SJF avg waiting:  {metrics['avg_waiting']:.2f}")
    print(f"  SRTF avg waiting: {metrics2['avg_waiting']:.2f}")
    print(f"  SRTF is {'better' if metrics2['avg_waiting'] <= metrics['avg_waiting'] else 'worse'}"
          f" (preemption helps when short jobs arrive mid-execution)")
    print()


# ==============================================================================
# DEMO 3: Round Robin with Different Quantum Sizes
# ==============================================================================

def demo_3():
    print("=" * 60)
    print("DEMO 3: ROUND ROBIN - QUANTUM SIZE EFFECTS")
    print("=" * 60)
    print()

    process_data = [
        ("P1", 0, 6),
        ("P2", 0, 3),
        ("P3", 0, 4),
        ("P4", 0, 2),
    ]

    quanta = [1, 2, 4, 100]

    for q in quanta:
        label = f"q={q}" if q < 100 else f"q={q} (effectively FCFS)"
        print(f"  --- Round Robin with {label} ---")

        processes = [Process(pid=pid, arrival=arr, burst=burst)
                     for pid, arr, burst in process_data]

        timeline = []
        ready_queue = deque()
        current_time = 0
        n = len(processes)
        arrived = [False] * n
        first_run = [False] * n

        # Add all processes that arrive at time 0
        for i, p in enumerate(processes):
            if p.arrival <= current_time:
                ready_queue.append(i)
                arrived[i] = True

        completed = 0
        total_burst = sum(p.burst for p in processes)
        max_time = max(p.arrival for p in processes) + total_burst + n * 2

        while completed < n and current_time < max_time:
            if not ready_queue:
                timeline.append("idle")
                current_time += 1
                # Check for new arrivals
                for i in range(n):
                    if not arrived[i] and processes[i].arrival <= current_time:
                        ready_queue.append(i)
                        arrived[i] = True
                continue

            idx = ready_queue.popleft()
            p = processes[idx]

            if not first_run[idx]:
                p.start_time = current_time
                first_run[idx] = True

            run_time = min(q, p.remaining)
            for _ in range(run_time):
                timeline.append(p.pid)
            current_time += run_time
            p.remaining -= run_time

            # Check for new arrivals during this quantum
            for i in range(n):
                if not arrived[i] and processes[i].arrival <= current_time:
                    ready_queue.append(i)
                    arrived[i] = True

            if p.remaining > 0:
                ready_queue.append(idx)
            else:
                p.finish_time = current_time
                completed += 1

        print_gantt_chart(timeline, f"RR (q={q}) Gantt Chart:")
        metrics = compute_metrics(processes)
        print_metrics_table(processes, metrics)

    print("  OBSERVATION: As quantum increases, RR converges to FCFS behavior.")
    print("  Small quantum gives better response time but more context switches.")
    print()


# ==============================================================================
# DEMO 4: Priority Scheduling with Aging
# ==============================================================================

def demo_4():
    print("=" * 60)
    print("DEMO 4: PRIORITY SCHEDULING WITH AGING")
    print("=" * 60)
    print()

    # (pid, arrival, burst, priority) -- lower number = higher priority
    process_data = [
        ("P1", 0, 4, 1),
        ("P2", 0, 6, 5),   # low priority -- will it starve?
        ("P3", 5, 3, 2),
        ("P4", 10, 3, 2),
    ]

    # --- Without aging ---
    print("  --- Priority Scheduling WITHOUT Aging (non-preemptive) ---")
    processes = [Process(pid=pid, arrival=arr, burst=burst, priority=pri)
                 for pid, arr, burst, pri in process_data]

    timeline = []
    current_time = 0
    completed = 0
    n = len(processes)
    done = [False] * n
    first_run = [False] * n

    total_burst = sum(p.burst for p in processes)
    max_time = max(p.arrival for p in processes) + total_burst + 10

    while completed < n and current_time < max_time:
        candidates = [(processes[i].priority, processes[i].arrival, i)
                      for i in range(n)
                      if not done[i] and processes[i].arrival <= current_time]
        if not candidates:
            timeline.append("idle")
            current_time += 1
            continue

        candidates.sort()
        idx = candidates[0][2]
        p = processes[idx]
        if not first_run[idx]:
            p.start_time = current_time
            first_run[idx] = True
        for _ in range(p.burst):
            timeline.append(p.pid)
        current_time += p.burst
        p.finish_time = current_time
        done[idx] = True
        completed += 1

    print_gantt_chart(timeline, "Priority (No Aging) Gantt Chart:")
    metrics = compute_metrics(processes)
    print_metrics_table(processes, metrics)

    # Find P3's waiting time
    p3 = [p for p in processes if p.pid == "P3"][0]
    p3_wait = p3.finish_time - p3.arrival - p3.burst
    print(f"  P3 (priority=4) waited {p3_wait} time units -- starvation risk!")
    print()

    # --- With aging ---
    print("  --- Priority Scheduling WITH Aging (preemptive, age every 3 ticks) ---")
    print("  Aging: every 3 time units of waiting, boost priority by 1.")
    print()
    processes2 = [Process(pid=pid, arrival=arr, burst=burst, priority=pri)
                  for pid, arr, burst, pri in process_data]

    timeline2 = []
    current_time = 0
    completed = 0
    n = len(processes2)
    done2 = [False] * n
    first_run2 = [False] * n
    wait_ticks = [0] * n  # how long each process has been waiting
    effective_priority = [p.priority for p in processes2]
    aging_interval = 3

    total_burst2 = sum(p.burst for p in processes2)
    max_time2 = max(p.arrival for p in processes2) + total_burst2 + 20

    while completed < n and current_time < max_time2:
        candidates = [(effective_priority[i], processes2[i].arrival, i)
                      for i in range(n)
                      if not done2[i] and processes2[i].arrival <= current_time
                      and processes2[i].remaining > 0]
        if not candidates:
            timeline2.append("idle")
            current_time += 1
            continue

        candidates.sort()
        idx = candidates[0][2]
        p = processes2[idx]
        if not first_run2[idx]:
            p.start_time = current_time
            first_run2[idx] = True

        timeline2.append(p.pid)
        p.remaining -= 1
        current_time += 1

        if p.remaining == 0:
            p.finish_time = current_time
            done2[idx] = True
            completed += 1

        # Age waiting processes
        for i in range(n):
            if not done2[i] and processes2[i].arrival <= current_time and i != idx and processes2[i].remaining > 0:
                wait_ticks[i] += 1
                if wait_ticks[i] % aging_interval == 0 and effective_priority[i] > 0:
                    effective_priority[i] -= 1  # boost (lower number = higher priority)
            elif i == idx:
                wait_ticks[i] = 0  # reset wait counter when running

    print_gantt_chart(timeline2, "Priority (With Aging) Gantt Chart:")
    metrics2 = compute_metrics(processes2)
    print_metrics_table(processes2, metrics2)

    p3_b = [p for p in processes2 if p.pid == "P3"][0]
    p3_wait_b = p3_b.finish_time - p3_b.arrival - p3_b.burst
    print(f"  P3 waiting time without aging: {p3_wait}")
    print(f"  P3 waiting time with aging:    {p3_wait_b}")
    print(f"  Aging reduced P3's wait by {p3_wait - p3_wait_b} time units.")
    print()


# ==============================================================================
# DEMO 5: Simplified MLFQ (3 Levels)
# ==============================================================================

def demo_5():
    print("=" * 60)
    print("DEMO 5: MULTILEVEL FEEDBACK QUEUE (MLFQ)")
    print("=" * 60)
    print()

    print("  3-level MLFQ:")
    print("    Queue 0: highest priority, quantum = 2 (interactive)")
    print("    Queue 1: medium priority,  quantum = 4 (mixed)")
    print("    Queue 2: lowest priority,  quantum = 8 (batch/CPU-bound)")
    print("    Priority boost every 15 time units.")
    print()

    # Processes with varying burst lengths
    # Short bursts = interactive, long bursts = CPU-bound
    process_data = [
        ("P_int1", 0, 3, 0),    # interactive, short burst
        ("P_int2", 1, 4, 0),    # interactive, short burst
        ("P_cpu",  2, 18, 0),   # CPU-bound, long burst
        ("P_mix",  3, 8, 0),    # mixed
    ]

    quanta = {0: 2, 1: 4, 2: 8}
    num_queues = 3
    boost_interval = 15

    @dataclass
    class MLFQProcess:
        pid: str
        arrival: int
        burst: int
        priority: int = 0
        remaining: int = 0
        current_queue: int = 0
        start_time: int = -1
        finish_time: int = 0
        quantum_used: int = 0

        def __post_init__(self):
            if self.remaining == 0:
                self.remaining = self.burst

    processes = [MLFQProcess(pid=pid, arrival=arr, burst=burst)
                 for pid, arr, burst, _ in process_data]

    # Queues: list of deques
    queues = [deque() for _ in range(num_queues)]
    timeline = []
    queue_log = []  # track which queue was used at each time step
    current_time = 0
    completed = 0
    n = len(processes)
    arrived = [False] * n
    first_run = [False] * n

    total_burst = sum(p.burst for p in processes)
    max_time = max(p.arrival for p in processes) + total_burst + 20

    while completed < n and current_time < max_time:
        # Priority boost
        if current_time > 0 and current_time % boost_interval == 0:
            for q_idx in range(1, num_queues):
                while queues[q_idx]:
                    proc_idx = queues[q_idx].popleft()
                    processes[proc_idx].current_queue = 0
                    processes[proc_idx].quantum_used = 0
                    queues[0].append(proc_idx)

        # Add newly arrived processes to Queue 0
        for i in range(n):
            if not arrived[i] and processes[i].arrival <= current_time:
                queues[0].append(i)
                arrived[i] = True

        # Find highest non-empty queue
        active_queue = -1
        for q_idx in range(num_queues):
            if queues[q_idx]:
                active_queue = q_idx
                break

        if active_queue == -1:
            timeline.append("idle")
            queue_log.append(-1)
            current_time += 1
            continue

        idx = queues[active_queue].popleft()
        p = processes[idx]
        quantum = quanta[active_queue]

        if not first_run[idx]:
            p.start_time = current_time
            first_run[idx] = True

        # Run for min(quantum_remaining, remaining_burst)
        quantum_left = quantum - p.quantum_used
        run_time = min(quantum_left, p.remaining)

        for t in range(run_time):
            timeline.append(p.pid)
            queue_log.append(active_queue)
            p.quantum_used += 1

            # Check for new arrivals during execution
            for i in range(n):
                if not arrived[i] and processes[i].arrival <= current_time + t + 1:
                    queues[0].append(i)
                    arrived[i] = True

        current_time += run_time
        p.remaining -= run_time

        if p.remaining == 0:
            p.finish_time = current_time
            completed += 1
        elif p.quantum_used >= quantum:
            # Used full quantum -> demote
            new_queue = min(active_queue + 1, num_queues - 1)
            p.current_queue = new_queue
            p.quantum_used = 0
            queues[new_queue].append(idx)
        else:
            # Yielded before quantum expired -> stay in same queue
            p.quantum_used = 0
            queues[active_queue].append(idx)

    print_gantt_chart(timeline, "MLFQ Gantt Chart:")

    # Show queue assignments over time
    print("  Queue level per time step:")
    q_line = "        "
    for q in queue_log:
        q_line += f"Q{q:<2}" if q >= 0 else "-- "
    print(q_line)
    print()

    # Print per-process results
    print(f"  {'PID':<10}{'Arrival':<9}{'Burst':<8}{'Finish':<9}"
          f"{'Turnaround':<13}{'Waiting':<10}")
    print(f"  {'-'*59}")
    for p in processes:
        ta = p.finish_time - p.arrival
        wt = ta - p.burst
        print(f"  {p.pid:<10}{p.arrival:<9}{p.burst:<8}{p.finish_time:<9}"
              f"{ta:<13}{wt:<10}")
    print()

    # Show how processes moved between queues
    print("  MLFQ QUEUE MOVEMENT LOG:")
    print("  -------------------------")
    for p in processes:
        behavior = "interactive (short)" if p.burst <= 4 else (
            "CPU-bound (long)" if p.burst > 10 else "mixed"
        )
        print(f"  {p.pid}: burst={p.burst}, type={behavior}")

    print()
    print("  KEY INSIGHT: Short interactive processes (P_int1, P_int2) finish")
    print("  entirely in Queue 0 (high priority).  The CPU-bound process (P_cpu)")
    print("  gets demoted to lower queues, running with larger quanta but lower")
    print("  priority -- naturally approximating SJF behavior.")
    print()


# ==============================================================================
# MAIN
# ==============================================================================

if __name__ == "__main__":
    print()
    print("=" * 60)
    print("  DAY 10: CLASSICAL SCHEDULING ALGORITHMS")
    print("=" * 60)
    print()
    print("  Implementing and comparing FCFS, SJF/SRTF, Round Robin,")
    print("  Priority Scheduling, and MLFQ from scratch.")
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
  1. FCFS is simple but suffers from the convoy effect -- unusable for
     latency-sensitive HFT workloads.

  2. SJF/SRTF is optimal for average waiting time but requires knowing
     burst times in advance.  HFT is one of the rare domains where burst
     times CAN be predictable (fixed message sizes, deterministic parsing).

  3. Round Robin provides fairness but the quantum choice is critical:
     too large -> FCFS, too small -> context-switch thrashing.

  4. Priority scheduling needs aging to prevent starvation.  HFT systems
     deliberately use strict priorities (market data > risk > logging)
     but must still handle starvation of background tasks.

  5. MLFQ is the most practical general-purpose algorithm: it approximates
     SJF without prediction by using observed behavior to classify processes.
     Modern schedulers (CFS, Windows dispatcher) are evolved descendants.

  6. For HFT interviews, know the metrics cold:
     - Turnaround time = finish - arrival
     - Waiting time = turnaround - burst
     - Response time = first_run - arrival
     Know which algorithm optimizes which metric.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, Ch. 7 "Scheduling: Introduction" — FCFS/SJF/STCF/RR worked
#   through with turnaround and response-time metrics.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched.pdf
# - OSTEP, Ch. 8 "The Multi-Level Feedback Queue" — the classic
#   priority-with-feedback scheduler.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched-mlfq.pdf
# - OSTEP, Ch. 9 "Proportional-Share Scheduling" — lottery and
#   stride scheduling.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched-lottery.pdf
# =============================================================================
