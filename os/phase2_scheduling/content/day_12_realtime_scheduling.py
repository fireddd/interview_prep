"""
DAY 12: REAL-TIME SCHEDULING

=============================================================================
1. REAL-TIME SCHEDULING OVERVIEW
=============================================================================

Real-time scheduling is about DETERMINISM, not speed.  A system that
guarantees a response within 10 ms every single time is "more real-time"
than one that usually responds in 1 us but occasionally spikes to 100 ms.

Two categories:

    HARD real-time  -- Missing a deadline is a system failure.
                       Examples: flight control, airbag deployment.

    SOFT real-time  -- Missing a deadline degrades quality but is tolerable.
                       Examples: video playback, VoIP, HFT order execution.

HFT sits in the soft-real-time camp, but firms treat it like hard-real-time
because every microsecond of tail latency is lost alpha.

Key insight: the Linux kernel is NOT a real-time OS by default.  CFS
(Completely Fair Scheduler) optimizes for throughput and fairness, not
determinism.  Real-time scheduling policies (SCHED_FIFO, SCHED_RR,
SCHED_DEADLINE) override CFS to provide bounded latency guarantees.

=============================================================================
2. LINUX SCHEDULING CLASSES -- PRIORITY HIERARCHY
=============================================================================

    +-----------------------------------------------+
    |  SCHED_DEADLINE  (Earliest Deadline First)    |  <-- highest
    |  Admission-controlled, theoretically optimal  |
    +-----------------------------------------------+
    |  SCHED_FIFO / SCHED_RR  (Fixed Priority RT)   |
    |  Priority range: 1 (lowest RT) .. 99 (highest)|
    +-----------------------------------------------+
    |  SCHED_OTHER (CFS)   nice -20 .. +19          |  <-- default
    |  SCHED_BATCH  (CPU-intensive, no preemption)   |
    +-----------------------------------------------+
    |  SCHED_IDLE  (only runs when nothing else can) |  <-- lowest
    +-----------------------------------------------+

A task in a higher class ALWAYS preempts a task in a lower class.
Within SCHED_FIFO/SCHED_RR, higher numeric priority wins.

=============================================================================
3. SCHED_FIFO -- FIRST-IN-FIRST-OUT REAL-TIME
=============================================================================

Rules:
  - A SCHED_FIFO task runs until it:
      (a) voluntarily yields (sched_yield)
      (b) blocks on I/O or a mutex
      (c) is preempted by a HIGHER priority RT task
  - NO time slicing among same-priority SCHED_FIFO tasks.
  - First task to run at a given priority level monopolizes the CPU
    until one of (a)-(c) occurs.

This is the policy HFT hot paths use.  With priority 99 on an isolated
core, nothing preempts you except hardware interrupts (which can also
be steered away via irq affinity).

=============================================================================
4. SCHED_RR -- ROUND-ROBIN REAL-TIME
=============================================================================

Identical to SCHED_FIFO except:
  - Same-priority tasks are time-sliced with a configurable quantum
    (typically 100 ms, see /proc/sys/kernel/sched_rr_timeslice_ms).
  - When a task exhausts its quantum, it goes to the back of the queue
    for that priority level.

Used when you have multiple RT tasks at the same priority and want
fairness among them.

=============================================================================
5. SCHED_DEADLINE -- EARLIEST DEADLINE FIRST (EDF)
=============================================================================

Three parameters per task:
    runtime  -- worst-case execution time per period
    deadline -- relative deadline (must finish within this after activation)
    period   -- activation period

The kernel runs the task whose absolute deadline is nearest.  EDF is
theoretically optimal for uniprocessor periodic task sets: if any
scheduler can meet all deadlines, EDF can too.

Admission control: the kernel REJECTS sched_setattr() if adding the task
would overload the CPU (sum of runtime/period > total capacity).

=============================================================================
6. RT THROTTLING
=============================================================================

To prevent a buggy RT task from starving the entire system (including
the SSH session you need to kill it), Linux enforces:

    /proc/sys/kernel/sched_rt_runtime_us   default: 950000  (950 ms)
    /proc/sys/kernel/sched_rt_period_us    default: 1000000 (1000 ms)

Meaning: RT tasks collectively get at most 95% of each CPU per second.
The remaining 5% is reserved for CFS tasks.

For HFT:
    echo -1 > /proc/sys/kernel/sched_rt_runtime_us
This disables RT throttling entirely.  You MUST do this on dedicated
trading servers or your hot path will stall for 50 ms every second.

=============================================================================
7. HFT PERSPECTIVE
=============================================================================

Typical HFT core configuration:
  1. Isolate cores with isolcpus= or cpusets
  2. Pin the hot-path thread to an isolated core (sched_setaffinity)
  3. Set SCHED_FIFO priority 99 (sched_setscheduler)
  4. Disable RT throttling (echo -1 > sched_rt_runtime_us)
  5. Move IRQs away from the isolated core (irq affinity)
  6. Use NOHZ_FULL to stop timer ticks on that core

This gives you a core that does NOTHING except run your order-entry
loop with sub-microsecond jitter.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q: What is the difference between SCHED_FIFO and SCHED_RR?
A: Both are fixed-priority real-time policies.  SCHED_FIFO has no time
   slicing -- a task runs until it yields, blocks, or is preempted by a
   higher-priority task.  SCHED_RR adds a time quantum for round-robin
   scheduling among tasks at the SAME priority level.  Tasks at different
   priorities behave identically under both policies.

Q: Why do HFT systems use SCHED_FIFO?
A: SCHED_FIFO on an isolated core with priority 99 guarantees the hot-path
   thread is never preempted (no time slicing, no CFS interference).  This
   minimizes scheduling jitter to near zero, which is critical when you
   need deterministic sub-microsecond latency for order execution.

Q: What is RT throttling and why does it exist?
A: RT throttling caps RT tasks to 95% of CPU time per period (default
   950ms out of every 1000ms).  It exists to prevent a runaway RT task
   from starving all other tasks, including the SSH shell you need to
   kill it.  HFT firms disable it on production servers because the 5%
   gap causes 50ms latency spikes.

Q: What happens if a SCHED_FIFO process never yields?
A: Without RT throttling, it monopolizes its CPU indefinitely -- no CFS
   task (including your shell) will ever run on that core.  With the
   default RT throttling, it gets paused for 50ms every second to let
   CFS tasks run.  This is why isolcpus + dedicated cores are essential.

Q: Explain SCHED_DEADLINE's three parameters.
A: runtime = worst-case execution time the task needs per period.
   deadline = time after activation by which execution must complete.
   period = how often the task activates.  The kernel uses these for
   admission control (rejects if sum of runtime/period > 1.0) and runs
   the task with the earliest absolute deadline first (EDF).  deadline
   must be <= period, and runtime must be <= deadline.
"""

import os
import sys
import time
import heapq
import platform
import threading
import statistics
import collections
from typing import List, Tuple


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PLATFORM = platform.system()


def _is_linux() -> bool:
    return PLATFORM == "Linux"


def _header(n: int, title: str) -> None:
    print("\n" + "=" * 60)
    print(f"DEMO {n}: {title}")
    print("=" * 60)


# ---------------------------------------------------------------------------
# DEMO 1: Query current scheduling policy and priority
# ---------------------------------------------------------------------------

POLICY_NAMES = {
    0: "SCHED_OTHER (CFS)",
    1: "SCHED_FIFO",
    2: "SCHED_RR",
    6: "SCHED_DEADLINE",
}


def demo_1_current_scheduling_policy():
    """Show the scheduling policy and priority of the current process."""
    _header(1, "CURRENT SCHEDULING POLICY AND PRIORITY")

    pid = os.getpid()
    print(f"PID: {pid}")

    if _is_linux():
        policy = os.sched_getscheduler(pid)
        param = os.sched_getparam(pid)
        policy_name = POLICY_NAMES.get(policy, f"UNKNOWN({policy})")
        print(f"Scheduling policy : {policy_name}")
        print(f"RT priority       : {param.sched_priority}")
        print(f"  (0 means non-RT, range for RT is 1-99)")

        # Also show the RT priority range for FIFO/RR
        try:
            fifo_min = os.sched_get_priority_min(1)  # SCHED_FIFO
            fifo_max = os.sched_get_priority_max(1)
            print(f"SCHED_FIFO priority range: {fifo_min} - {fifo_max}")
            rr_min = os.sched_get_priority_min(2)  # SCHED_RR
            rr_max = os.sched_get_priority_max(2)
            print(f"SCHED_RR   priority range: {rr_min} - {rr_max}")
        except OSError as e:
            print(f"Could not query priority ranges: {e}")

        # Show RT throttling parameters
        try:
            with open("/proc/sys/kernel/sched_rt_runtime_us") as f:
                rt_runtime = int(f.read().strip())
            with open("/proc/sys/kernel/sched_rt_period_us") as f:
                rt_period = int(f.read().strip())
            pct = (rt_runtime / rt_period * 100) if rt_runtime > 0 else -1
            print(f"\nRT throttling:")
            print(f"  rt_runtime_us = {rt_runtime}")
            print(f"  rt_period_us  = {rt_period}")
            if rt_runtime == -1:
                print("  Throttling DISABLED (unlimited RT CPU)")
            else:
                print(f"  RT tasks capped at {pct:.1f}% of each CPU")
        except (FileNotFoundError, PermissionError):
            print("  (could not read RT throttle params)")
    else:
        print(f"Platform: {PLATFORM} (not Linux)")
        print("os.sched_getscheduler() is Linux-only.")
        print()
        print("Simulated output for a default CFS process:")
        print(f"  Scheduling policy : SCHED_OTHER (CFS)")
        print(f"  RT priority       : 0  (non-RT)")
        print(f"  SCHED_FIFO range  : 1 - 99")
        print(f"  SCHED_RR   range  : 1 - 99")
        print()
        print("On macOS, thread scheduling uses Mach priorities:")
        print("  Default threads have QoS classes (User Interactive,")
        print("  User Initiated, Utility, Background).")
        print("  There is no SCHED_FIFO equivalent without Mach APIs.")


# ---------------------------------------------------------------------------
# DEMO 2: SCHED_FIFO vs SCHED_RR simulation
# ---------------------------------------------------------------------------

def demo_2_fifo_vs_rr_simulation():
    """Simulate FIFO and RR scheduling to show time-slicing differences."""
    _header(2, "SCHED_FIFO vs SCHED_RR SIMULATION")

    class Task:
        def __init__(self, name: str, priority: int, burst: int):
            self.name = name
            self.priority = priority
            self.burst = burst        # total work units
            self.remaining = burst
            self.history: list = []   # (start_time, end_time) tuples

    def schedule_fifo(tasks: List[Task]) -> List[str]:
        """FIFO: highest priority runs to completion, no time slicing."""
        timeline: list = []
        ready = sorted(tasks, key=lambda t: -t.priority)
        tick = 0
        for t in ready:
            start = tick
            for _ in range(t.remaining):
                timeline.append(t.name)
                tick += 1
            t.history.append((start, tick - 1))
            t.remaining = 0
        return timeline

    def schedule_rr(tasks: List[Task], quantum: int = 2) -> List[str]:
        """RR: round-robin among same-priority tasks with time quantum."""
        timeline: list = []
        # Group by priority, process highest first
        by_prio: dict = collections.defaultdict(collections.deque)
        for t in tasks:
            t.remaining = t.burst
            by_prio[t.priority].append(t)

        tick = 0
        for prio in sorted(by_prio.keys(), reverse=True):
            queue = by_prio[prio]
            while queue:
                t = queue.popleft()
                run_for = min(quantum, t.remaining)
                start = tick
                for _ in range(run_for):
                    timeline.append(t.name)
                    tick += 1
                t.remaining -= run_for
                t.history.append((start, tick - 1))
                if t.remaining > 0:
                    queue.append(t)
        return timeline

    # Create tasks: two tasks at priority 50, one at priority 90
    print("Tasks:")
    print("  A: priority=90, burst=4")
    print("  B: priority=50, burst=6")
    print("  C: priority=50, burst=4")
    print()

    # FIFO scheduling
    tasks_fifo = [Task("A", 90, 4), Task("B", 50, 6), Task("C", 50, 4)]
    tl_fifo = schedule_fifo(tasks_fifo)
    print("SCHED_FIFO timeline (no time slicing):")
    print(f"  {''.join(f'[{x}]' for x in tl_fifo)}")
    print("  A runs to completion (highest priority).")
    print("  B runs to completion (arrived first at priority 50).")
    print("  C runs last. No interleaving at same priority.")

    print()

    # RR scheduling with quantum=2
    tasks_rr = [Task("A", 90, 4), Task("B", 50, 6), Task("C", 50, 4)]
    tl_rr = schedule_rr(tasks_rr, quantum=2)
    print("SCHED_RR timeline (quantum=2):")
    print(f"  {''.join(f'[{x}]' for x in tl_rr)}")
    print("  A still runs first (higher priority, unaffected).")
    print("  B and C interleave with quantum=2 at same priority.")

    print()
    print("KEY DIFFERENCE:")
    print("  FIFO -- B monopolizes CPU until done, C waits.")
    print("  RR   -- B and C take turns with 2-unit quanta.")
    print("  Higher-priority tasks preempt in BOTH policies.")


# ---------------------------------------------------------------------------
# DEMO 3: EDF (Earliest Deadline First) scheduler simulation
# ---------------------------------------------------------------------------

def demo_3_edf_simulation():
    """Simulate SCHED_DEADLINE (EDF) for periodic real-time tasks."""
    _header(3, "SCHED_DEADLINE (EDF) SIMULATION")

    class PeriodicTask:
        def __init__(self, name: str, runtime: int, deadline: int, period: int):
            self.name = name
            self.runtime = runtime      # execution units per period
            self.deadline = deadline    # relative deadline
            self.period = period        # activation period
            self.next_release = 0
            self.abs_deadline = deadline
            self.remaining = runtime

        def release(self, current_time: int):
            self.next_release = current_time + self.period
            self.abs_deadline = current_time + self.deadline
            self.remaining = self.runtime

    # Admission control: sum(runtime/period) <= 1.0
    tasks = [
        PeriodicTask("T1", runtime=1, deadline=4, period=4),
        PeriodicTask("T2", runtime=2, deadline=6, period=6),
        PeriodicTask("T3", runtime=1, deadline=12, period=12),
    ]

    utilization = sum(t.runtime / t.period for t in tasks)
    print("Periodic tasks (SCHED_DEADLINE parameters):")
    print(f"  {'Name':<6} {'Runtime':<10} {'Deadline':<10} {'Period':<10} {'Util':<10}")
    for t in tasks:
        u = t.runtime / t.period
        print(f"  {t.name:<6} {t.runtime:<10} {t.deadline:<10} {t.period:<10} {u:<10.3f}")
    print(f"  Total utilization: {utilization:.3f}")
    if utilization <= 1.0:
        print("  Admission control: ACCEPTED (utilization <= 1.0)")
    else:
        print("  Admission control: REJECTED (utilization > 1.0)")
        return

    # Simulate for the LCM of periods (12 time units)
    hyperperiod = 12
    timeline = ["-"] * hyperperiod
    deadlines_met = 0
    deadlines_total = 0

    # Initialize releases
    for t in tasks:
        t.release(0)

    for tick in range(hyperperiod):
        # Check for new releases
        for t in tasks:
            if tick == t.next_release and tick > 0:
                t.release(tick)

        # EDF: pick ready task with earliest absolute deadline
        ready = [t for t in tasks if t.remaining > 0 and tick >= (t.abs_deadline - t.deadline)]
        if not ready:
            continue

        chosen = min(ready, key=lambda t: t.abs_deadline)
        chosen.remaining -= 1
        timeline[tick] = chosen.name

        # Check if task completed
        if chosen.remaining == 0:
            deadlines_total += 1
            if tick < chosen.abs_deadline:
                deadlines_met += 1

    print(f"\nEDF Schedule (hyperperiod = {hyperperiod}):")
    print(f"  Time: {' '.join(f'{i:>3}' for i in range(hyperperiod))}")
    print(f"  Task: {' '.join(f'{c:>3}' for c in timeline)}")
    print(f"\n  Deadlines met: {deadlines_met}/{deadlines_total}")

    # Show per-task execution windows
    print("\n  Execution windows:")
    for t in tasks:
        slots = [i for i, c in enumerate(timeline) if c == t.name]
        print(f"    {t.name}: ran at ticks {slots}, period={t.period}, deadline={t.deadline}")

    print("\n  EDF is optimal for uniprocessor periodic tasks:")
    print("  if ANY scheduler can meet all deadlines, EDF can too.")


# ---------------------------------------------------------------------------
# DEMO 4: Latency jitter comparison -- CFS vs RT simulation
# ---------------------------------------------------------------------------

def demo_4_latency_jitter():
    """Compare execution time variance under simulated CFS vs SCHED_FIFO."""
    _header(4, "LATENCY JITTER: CFS vs SCHED_FIFO (SIMULATED)")

    iterations = 200
    work_units = 50000

    def do_work():
        """Deterministic busy work -- sum integers."""
        s = 0
        for i in range(work_units):
            s += i * i
        return s

    # Measure latency under "CFS-like" conditions:
    # other threads compete for CPU, causing jitter
    stop_event = threading.Event()
    contention_threads: list = []

    def background_load():
        """Simulate CFS contention from other processes."""
        x = 0
        while not stop_event.is_set():
            for _ in range(1000):
                x += 1

    # -- Baseline: no contention (simulates isolated SCHED_FIFO core) --
    latencies_rt: list = []
    for _ in range(iterations):
        t0 = time.perf_counter_ns()
        do_work()
        t1 = time.perf_counter_ns()
        latencies_rt.append((t1 - t0) / 1000.0)  # microseconds

    # -- With contention: other threads (simulates CFS environment) --
    for _ in range(4):
        t = threading.Thread(target=background_load, daemon=True)
        t.start()
        contention_threads.append(t)

    latencies_cfs: list = []
    for _ in range(iterations):
        t0 = time.perf_counter_ns()
        do_work()
        t1 = time.perf_counter_ns()
        latencies_cfs.append((t1 - t0) / 1000.0)

    stop_event.set()
    for t in contention_threads:
        t.join(timeout=2)

    def print_stats(name: str, data: list):
        avg = statistics.mean(data)
        med = statistics.median(data)
        std = statistics.stdev(data) if len(data) > 1 else 0
        p99 = sorted(data)[int(len(data) * 0.99)]
        mn = min(data)
        mx = max(data)
        jitter = mx - mn
        print(f"  {name}:")
        print(f"    Mean    : {avg:>10.1f} us")
        print(f"    Median  : {med:>10.1f} us")
        print(f"    Stdev   : {std:>10.1f} us")
        print(f"    Min     : {mn:>10.1f} us")
        print(f"    Max     : {mx:>10.1f} us")
        print(f"    P99     : {p99:>10.1f} us")
        print(f"    Jitter  : {jitter:>10.1f} us (max - min)")

    print(f"Workload: {work_units} integer ops x {iterations} iterations\n")
    print_stats("SCHED_FIFO (isolated, no contention)", latencies_rt)
    print()
    print_stats("SCHED_OTHER/CFS (4 contending threads)", latencies_cfs)

    rt_std = statistics.stdev(latencies_rt) if len(latencies_rt) > 1 else 0
    cfs_std = statistics.stdev(latencies_cfs) if len(latencies_cfs) > 1 else 0

    print()
    if cfs_std > rt_std:
        ratio = cfs_std / rt_std if rt_std > 0 else float("inf")
        print(f"  CFS jitter is ~{ratio:.1f}x higher than isolated execution.")
    else:
        print("  (contention effect was minimal on this run)")
    print("  In production HFT, SCHED_FIFO + isolated core eliminates")
    print("  scheduling jitter almost entirely.  CFS introduces")
    print("  unpredictable context-switch latency from competing tasks.")


# ---------------------------------------------------------------------------
# DEMO 5: RT throttling simulation
# ---------------------------------------------------------------------------

def demo_5_rt_throttling():
    """Simulate and explain the RT throttling mechanism."""
    _header(5, "RT THROTTLING SIMULATION")

    print("Linux RT throttling parameters:")
    print("  sched_rt_runtime_us = 950000  (950 ms)")
    print("  sched_rt_period_us  = 1000000 (1000 ms)")
    print()
    print("Effect: RT tasks get at most 950ms of CPU per 1000ms period.")
    print("The remaining 50ms is forcibly given to CFS tasks.\n")

    # Simulate a 1-second period
    period_ms = 1000
    rt_budget_ms = 950
    cfs_reserved_ms = period_ms - rt_budget_ms

    # Simulate two RT tasks and one CFS task
    class RTTask:
        def __init__(self, name: str, priority: int, demand_ms: int):
            self.name = name
            self.priority = priority
            self.demand_ms = demand_ms
            self.executed_ms = 0
            self.throttled_at: int = -1

    rt_tasks = [
        RTTask("HotPath", priority=99, demand_ms=980),
        RTTask("Logger",  priority=50, demand_ms=100),
    ]

    timeline: list = []    # (tick_ms, task_name)
    rt_used = 0            # cumulative RT ms used this period
    throttle_point = -1

    # Simulate ms by ms
    tick = 0
    while tick < period_ms:
        if rt_used < rt_budget_ms:
            # RT tasks can run -- pick highest priority with remaining demand
            candidates = [t for t in rt_tasks if t.executed_ms < t.demand_ms]
            candidates.sort(key=lambda t: -t.priority)
            if candidates:
                chosen = candidates[0]
                # Run until budget exhausted or demand met
                run_for = min(
                    rt_budget_ms - rt_used,
                    chosen.demand_ms - chosen.executed_ms,
                    period_ms - tick,
                )
                timeline.append((tick, tick + run_for, chosen.name))
                chosen.executed_ms += run_for
                rt_used += run_for
                if rt_used >= rt_budget_ms and throttle_point < 0:
                    throttle_point = tick + run_for
                tick += run_for
                continue

        # RT budget exhausted or no RT tasks -- CFS runs
        remaining = period_ms - tick
        if remaining > 0:
            timeline.append((tick, tick + remaining, "CFS"))
            tick += remaining

    print("Simulated 1-second period with RT throttling enabled:")
    print(f"  {'Task':<12} {'Start (ms)':<12} {'End (ms)':<12} {'Duration':<10}")
    print(f"  {'-'*46}")
    for start, end, name in timeline:
        print(f"  {name:<12} {start:<12} {end:<12} {end - start:<10}")

    if throttle_point >= 0:
        print(f"\n  RT tasks THROTTLED at t={throttle_point}ms")
        print(f"  CFS tasks forced to run for remaining {period_ms - throttle_point}ms")

    print(f"\n  RT task execution summary:")
    for t in rt_tasks:
        status = "COMPLETED" if t.executed_ms >= t.demand_ms else "INCOMPLETE"
        print(f"    {t.name}: wanted {t.demand_ms}ms, got {t.executed_ms}ms [{status}]")

    # Show the problem for HFT
    print("\n  HFT IMPACT:")
    print("  The HotPath task wanted 980ms but only got 950ms.")
    print("  At t=950ms it was FORCIBLY descheduled for 50ms.")
    print("  That is a 50ms latency spike -- catastrophic for HFT.")
    print()
    print("  FIX: echo -1 > /proc/sys/kernel/sched_rt_runtime_us")
    print("  This disables RT throttling.  The HotPath gets 100% of the core.")
    print("  Safe only on dedicated servers with isolated cores.")

    # Show what happens with throttling disabled
    print("\n  With RT throttling DISABLED (-1):")
    print(f"    HotPath: gets full 980ms [COMPLETED]")
    print(f"    Logger:  gets remaining 20ms (preempted by HotPath)")
    print(f"    CFS:     gets 0ms (completely starved)")
    print("    This is why you need isolcpus -- CFS tasks run on OTHER cores.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("  DAY 12: REAL-TIME SCHEDULING")
    print("=" * 60)

    demo_1_current_scheduling_policy()
    demo_2_fifo_vs_rr_simulation()
    demo_3_edf_simulation()
    demo_4_latency_jitter()
    demo_5_rt_throttling()

    print("\n" + "=" * 60)
    print("  KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. Real-time scheduling is about DETERMINISM, not raw speed.
     Bounded worst-case latency matters more than average throughput.

  2. SCHED_FIFO with priority 99 is the HFT standard for hot paths.
     No time slicing, no CFS interference, pure run-to-completion.

  3. SCHED_RR is SCHED_FIFO with time slicing at equal priority.
     Rarely used in HFT because you want exactly one task per core.

  4. SCHED_DEADLINE (EDF) is theoretically optimal but complex.
     Useful for periodic tasks; admission control prevents overload.

  5. RT throttling (95% default cap) causes 50ms stalls -- DISABLE IT
     on production HFT servers with: echo -1 > sched_rt_runtime_us

  6. The full HFT recipe: isolcpus + SCHED_FIFO 99 + disable RT
     throttle + move IRQs + NOHZ_FULL = near-zero scheduling jitter.

  7. You need CAP_SYS_NICE or root to set RT scheduling policies.
     In production, use capabilities rather than running as root.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Liu & Layland, "Scheduling Algorithms for Multiprogramming in a
#   Hard-Real-Time Environment" (JACM 1973) — the paper that proves the
#   Rate-Monotonic and EDF optimality results.
#   https://www.cs.ru.nl/~hooman/DES/liu-layland.pdf
# - Kernel docs, "Deadline Task Scheduling" — SCHED_DEADLINE, CBS/GEDF.
#   https://docs.kernel.org/scheduler/sched-deadline.html
# - sched(7) — real-time policies SCHED_FIFO and SCHED_RR.
#   https://man7.org/linux/man-pages/man7/sched.7.html
# =============================================================================
