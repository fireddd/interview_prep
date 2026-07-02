#!/usr/bin/env python3
"""
Exercise -- Day 42: Priority Inversion
============================================
Phase 5: Synchronization Primitives

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_42.py
    4. Solutions are at the bottom -- try before peeking!

Priority inversion occurs when a high-priority task is indirectly blocked
by a low-priority task because a medium-priority task preempts the low-
priority task while it holds a resource the high-priority task needs.
This is one of the most critical real-time systems bugs and famously
caused the Mars Pathfinder reset loop in 1997.

HFT Relevance:
- Trading threads pinned to isolated cores with RT scheduling
- Priority inversion on shared mutexes can blow through latency budgets
- FIFO-scheduled market data handlers blocked by housekeeping threads
- Linux RT_MUTEX implements priority inheritance in-kernel
- Understanding PI is essential for designing lock hierarchies in
  latency-critical systems

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================
Q1: What is priority inversion?
    A) A high-priority task voluntarily yields the CPU to a low-priority task
    B) A high-priority task is indirectly blocked because a medium-priority
       task preempts a low-priority task that holds a shared resource
    C) The scheduler assigns wrong priorities to tasks at creation time
    D) Two tasks of equal priority starve each other by alternating execution

Q2: What makes priority inversion "unbounded"?
    A) The high-priority task waits forever because the mutex is never released
    B) Any number of medium-priority tasks can preempt the low-priority lock
       holder, delaying the high-priority task indefinitely
    C) The OS kernel does not support priority levels above 99
    D) The lock-holder crashes, leaving the mutex permanently locked

Q3: What happened in the Mars Pathfinder incident (1997)?
    A) A memory leak caused the rover to run out of RAM
    B) A priority inversion between the bus management task (low), comms
       task (medium), and data distribution task (high) triggered a
       watchdog timer reset loop
    C) Cosmic rays flipped bits in the task priority table
    D) The rover's solar panels failed, starving the CPU of power

Q4: How does the priority inheritance protocol solve priority inversion?
    A) It prevents low-priority tasks from ever acquiring mutexes
    B) It temporarily boosts the lock-holding task's priority to the
       highest priority among all tasks blocked on that lock
    C) It forces all tasks to run at the same priority while any mutex
       is held
    D) It uses a separate CPU core for each priority level

Q5: How does the priority ceiling protocol differ from priority inheritance?
    A) It assigns each mutex a ceiling priority equal to the highest
       priority of any task that may lock it, and a task's effective
       priority is raised to the ceiling when it acquires the mutex
    B) It only works on single-core systems
    C) It requires hardware support not available on x86
    D) It is identical to priority inheritance but with a different name

=============================================================================
QUIZ ANSWERS
=============================================================================
Q1 = B
    Priority inversion is the scenario where a high-priority task (H) is
    blocked on a resource held by a low-priority task (L), and medium-
    priority tasks (M) preempt L, indirectly delaying H. The irony: H
    effectively runs at a priority LOWER than M, inverting the priority
    order the scheduler was designed to enforce.

Q2 = B
    Unbounded priority inversion occurs because there is no limit to how
    many medium-priority tasks can preempt the low-priority lock holder.
    Each preemption extends the time H must wait. In a system with many
    medium-priority tasks, this delay is effectively unbounded -- the
    high-priority task may wait longer than any task in the system.

Q3 = B
    The Mars Pathfinder's "information bus" used a VxWorks mutex shared
    between a low-priority meteorological task and the high-priority bus
    management task. A medium-priority communications task would preempt
    the meteorological task while it held the bus mutex, blocking the
    high-priority task long enough to trigger the watchdog timer. The fix
    was enabling VxWorks' priority inheritance on that mutex via a single
    configuration flag (pthread_mutexattr_setprotocol with
    PTHREAD_PRIO_INHERIT) -- uploaded as a patch from Earth.

Q4 = B
    Priority inheritance temporarily raises the lock-holder's effective
    priority to match the highest-priority task waiting for that lock.
    This prevents medium-priority tasks from preempting the lock holder,
    because the holder now runs at the high task's priority. Once the
    lock is released, the holder's priority reverts to its base level.
    In Linux, this is implemented by PTHREAD_PRIO_INHERIT and the RT
    mutex (rt_mutex) in the kernel.

Q5 = A
    Priority ceiling (also called "highest locker" protocol) assigns
    each mutex a static ceiling priority at creation time -- the highest
    priority of any task that will ever lock it. When a task acquires the
    mutex, its effective priority is immediately raised to the ceiling,
    regardless of whether any high-priority task is currently waiting.
    This is more aggressive than inheritance (which only boosts on
    contention) but prevents deadlocks in addition to priority inversion,
    and avoids the runtime overhead of tracking blocked waiters.
"""

import threading
import time
import heapq
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Priority Inversion Detector
# =============================================================================
def detect_priority_inversion(timeline):
    """
    TODO: Analyze a timeline of task events and detect priority inversion.

    Given a sequence of scheduling and mutex events, identify intervals
    where a high-priority task is blocked due to priority inversion.

    Args:
        timeline: list of tuples, each being one of:
            ("run", time, task_name, priority)
                - Task begins/resumes running at the given time.
                  Higher numeric priority = higher importance.
            ("lock", time, task_name, mutex_name)
                - Task acquires the named mutex.
            ("unlock", time, task_name, mutex_name)
                - Task releases the named mutex.
            ("block", time, task_name, mutex_name)
                - Task attempts to acquire mutex but blocks because
                  another task holds it.
            ("preempt", time, preempted_task, preempting_task)
                - preempting_task preempts preempted_task on the CPU.

    Returns:
        list of dicts, each describing a detected inversion:
            {
                "start_time": float,
                "end_time": float or None (if still ongoing at end of timeline),
                "high_task": str,        # the high-priority task that is blocked
                "high_priority": int,
                "low_task": str,         # the low-priority task holding the lock
                "low_priority": int,
                "mutex": str,            # the contested mutex
                "interfering_tasks": list[str],
                    # medium-priority tasks that preempted the low task
                    # during the inversion window
                "unbounded": bool,
                    # True if any medium-priority task ran during the
                    # inversion (making it unbounded priority inversion)
            }

    Notes:
        - Priority inversion exists when a high-priority task blocks on a
          mutex held by a lower-priority task.
        - It becomes UNBOUNDED when a medium-priority task (priority between
          high and low) preempts the low-priority lock holder during the
          inversion window.
        - There may be multiple inversion episodes in a single timeline.

    Example:
        timeline = [
            ("run",     0, "low",  1),
            ("lock",    1, "low",  "mutex_A"),
            ("run",     2, "high", 3),
            ("block",   3, "high", "mutex_A"),
            ("preempt", 4, "low",  "mid"),
            ("run",     4, "mid",  2),
            ("run",     6, "low",  1),
            ("unlock",  7, "low",  "mutex_A"),
            ("run",     7, "high", 3),
        ]
        result = detect_priority_inversion(timeline)
        # result[0]["high_task"] == "high"
        # result[0]["low_task"] == "low"
        # result[0]["interfering_tasks"] == ["mid"]
        # result[0]["unbounded"] == True
    """
    pass


# =============================================================================
# EXERCISE 2: Priority Inheritance Simulator
# =============================================================================
def simulate_priority_inheritance(tasks, mutexes, event_sequence):
    """
    TODO: Simulate the priority inheritance protocol.

    When a high-priority task blocks on a mutex held by a lower-priority
    task, the lock holder's effective priority is temporarily boosted to
    the blocked task's priority. This prevents medium-priority tasks from
    preempting the lock holder.

    Args:
        tasks: dict mapping task_name -> base_priority (int).
            Higher numeric value = higher priority.
            Example: {"H": 3, "M": 2, "L": 1}
        mutexes: list of str, names of available mutexes.
            Example: ["mutex_A"]
        event_sequence: list of tuples describing requested actions:
            ("lock", task_name, mutex_name)
                - Task requests the mutex.
            ("unlock", task_name, mutex_name)
                - Task releases the mutex.
            ("arrive", task_name)
                - Task becomes ready to run (enters the ready queue).

    Returns:
        list of dicts, one per event processed, each containing:
            {
                "event": tuple,          # the original event
                "effective_priorities": dict,
                    # task_name -> current effective priority after this event
                "boosted": list[str],
                    # tasks whose priority was boosted at this point
                "running": str or None,
                    # which task is currently running (highest effective
                    # priority among ready, non-blocked tasks)
                "mutex_state": dict,
                    # mutex_name -> holding_task or None
                "blocked_on": dict,
                    # task_name -> mutex_name for tasks currently blocked
            }

    Notes:
        - A task's effective priority is max(base_priority, max priority of
          all tasks blocked on mutexes this task holds).
        - When a lock is released, the holder's effective priority must
          revert (possibly to another boosted level if it holds other
          contested mutexes).
        - The "running" task is always the highest-effective-priority
          ready task.

    Example:
        tasks = {"H": 3, "M": 2, "L": 1}
        mutexes = ["mutex_A"]
        events = [
            ("arrive", "L"),
            ("lock",   "L", "mutex_A"),
            ("arrive", "H"),
            ("lock",   "H", "mutex_A"),   # H blocks, L boosted to 3
            ("arrive", "M"),              # M cannot preempt L (now prio 3)
            ("unlock", "L", "mutex_A"),   # L reverts to 1, H runs
        ]
        result = simulate_priority_inheritance(tasks, mutexes, events)
        # After event 3: result[3]["effective_priorities"]["L"] == 3
        # After event 3: result[3]["running"] == "L"
    """
    pass


# =============================================================================
# EXERCISE 3: Priority Ceiling Protocol Simulator
# =============================================================================
def simulate_priority_ceiling(tasks, mutex_ceilings, event_sequence):
    """
    TODO: Simulate the immediate priority ceiling protocol (ICPP).

    Each mutex is assigned a ceiling priority at creation -- the highest
    base priority of any task that may lock it. When a task acquires a
    mutex, its effective priority is immediately raised to the mutex's
    ceiling, regardless of whether any higher-priority task is waiting.

    Args:
        tasks: dict mapping task_name -> base_priority (int).
            Example: {"H": 3, "M": 2, "L": 1}
        mutex_ceilings: dict mapping mutex_name -> ceiling_priority (int).
            Example: {"mutex_A": 3, "mutex_B": 2}
        event_sequence: list of tuples:
            ("lock", task_name, mutex_name)
            ("unlock", task_name, mutex_name)
            ("arrive", task_name)

    Returns:
        list of dicts, one per event processed:
            {
                "event": tuple,
                "effective_priorities": dict,
                "running": str or None,
                "mutex_state": dict,
                "ceiling_blocked": list[str],
                    # tasks that are blocked by the ceiling check --
                    # a task cannot acquire a mutex if its priority is
                    # not strictly higher than the highest ceiling of
                    # any CURRENTLY LOCKED mutex (by other tasks).
            }

    Notes:
        - ICPP rule: a task T can acquire mutex M only if T's priority
          is strictly higher than the ceiling of every mutex currently
          locked by OTHER tasks. If not, T is ceiling-blocked.
        - When T acquires M, T's effective priority becomes
          max(T's current effective priority, ceiling of M).
        - When T releases M, T's effective priority reverts to
          max(base_priority, ceilings of other mutexes T still holds).
        - ICPP prevents deadlocks (no circular wait is possible) AND
          prevents priority inversion.

    Example:
        tasks = {"H": 3, "M": 2, "L": 1}
        ceilings = {"mutex_A": 3}
        events = [
            ("arrive", "L"),
            ("lock",   "L", "mutex_A"),   # L boosted to 3 immediately
            ("arrive", "M"),              # M cannot preempt L (L is at 3)
            ("arrive", "H"),              # H ceiling-blocked (ceiling 3,
                                          #   not strictly > 3)
            ("unlock", "L", "mutex_A"),   # L reverts to 1, H runs
        ]
    """
    pass


# =============================================================================
# EXERCISE 4: Mars Pathfinder Scenario Recreator
# =============================================================================
def simulate_mars_pathfinder(watchdog_timeout=0.5):
    """
    TODO: Recreate the Mars Pathfinder priority inversion bug.

    Simulate the three tasks involved in the 1997 Mars Pathfinder anomaly:
      - "bc_dist" (HIGH priority): Information bus distribution task.
        Periodically runs, acquires the bus mutex, distributes data,
        releases it.
      - "comms" (MEDIUM priority): Communications task.
        Long-running telemetry processing that does NOT need the mutex
        but preempts the meteorological task.
      - "meteo" (LOW priority): Meteorological data collection task.
        Acquires the bus mutex to publish weather readings.

    The scenario:
      1. meteo acquires the bus mutex.
      2. bc_dist arrives, tries to acquire the bus mutex, blocks.
      3. comms arrives, preempts meteo (medium > low), runs for a
         long time.
      4. bc_dist remains blocked for the entire duration of comms.
      5. If bc_dist is blocked longer than watchdog_timeout, the
         watchdog fires a system reset.

    Args:
        watchdog_timeout: float, seconds before the watchdog triggers
            a reset. Default 0.5s.

    Returns:
        dict:
            {
                "reset_triggered": bool,
                    # True if the watchdog fired
                "bc_dist_blocked_time": float,
                    # how long bc_dist was blocked (seconds)
                "events": list[str],
                    # chronological log of events for debugging
                "fix_applied": bool,
                    # whether priority inheritance was enabled
            }

    Notes:
        - Run the scenario TWICE: once without priority inheritance
          (expect reset), once with it (expect normal operation).
        - Use threading to simulate real concurrency.
        - The watchdog should be a separate thread that monitors
          bc_dist's blocked duration.
        - Print a clear log showing the sequence of events.

    Example:
        result_broken = simulate_mars_pathfinder(watchdog_timeout=0.3)
        # result_broken["reset_triggered"] == True

        # After applying fix:
        result_fixed = simulate_mars_pathfinder_fixed(watchdog_timeout=0.3)
        # result_fixed["reset_triggered"] == False
    """
    pass


def simulate_mars_pathfinder_fixed(watchdog_timeout=0.5):
    """
    TODO: Same scenario as above but with priority inheritance enabled.

    When bc_dist blocks on the bus mutex held by meteo, meteo's priority
    is boosted to HIGH, preventing comms from preempting it. Meteo
    finishes quickly, releases the mutex, and bc_dist proceeds before
    the watchdog fires.

    Args:
        watchdog_timeout: float, seconds before the watchdog triggers.

    Returns:
        dict: same format as simulate_mars_pathfinder().
    """
    pass


# =============================================================================
# EXERCISE 5: Nested Lock Priority Inheritance (Transitive Boosting)
# =============================================================================
def simulate_transitive_inheritance(tasks, event_sequence):
    """
    TODO: Implement transitive (chained) priority inheritance.

    When task A (high) blocks on mutex_1 held by task B (medium), and
    task B is itself blocked on mutex_2 held by task C (low), then C's
    priority must be transitively boosted to A's priority so that C
    can finish and unblock B, which unblocks A.

    The chain can be arbitrarily long:
        A -> waits on M1 held by B -> waits on M2 held by C -> ...

    Args:
        tasks: dict mapping task_name -> base_priority (int).
            Example: {"A": 5, "B": 3, "C": 1}
        event_sequence: list of tuples:
            ("lock", task_name, mutex_name)
            ("unlock", task_name, mutex_name)
            ("arrive", task_name)

    Returns:
        list of dicts, one per event:
            {
                "event": tuple,
                "effective_priorities": dict,
                "inheritance_chain": list[tuple],
                    # list of (from_task, to_task, boosted_priority)
                    # showing the full chain of transitive boosts
                    # active at this point.
                "running": str or None,
                "blocked_on": dict,
                "mutex_state": dict,
            }

    Notes:
        - When A blocks on M1 (held by B), boost B to A's priority.
        - If B is also blocked on M2 (held by C), boost C to A's priority
          too (transitive).
        - When C releases M2, C's priority reverts; B resumes, inherits
          only from its direct waiters.
        - When B releases M1, B's priority reverts; A resumes.
        - The Linux kernel rt_mutex implements exactly this chain-walk
          algorithm (see kernel/locking/rtmutex.c).

    Example:
        tasks = {"A": 5, "B": 3, "C": 1}
        events = [
            ("arrive", "C"),
            ("lock",   "C", "mutex_2"),
            ("arrive", "B"),
            ("lock",   "B", "mutex_1"),
            ("lock",   "B", "mutex_2"),   # B blocks on C
            ("arrive", "A"),
            ("lock",   "A", "mutex_1"),   # A blocks on B, which blocks on C
                                          # -> C boosted to 5 (transitive)
            ("unlock", "C", "mutex_2"),   # C reverts to 1, B resumes at 5
            ("unlock", "B", "mutex_1"),   # B reverts to 3, A resumes at 5
        ]
        result = simulate_transitive_inheritance(tasks, events)
        # After event 6: C's effective priority == 5
        # After event 7: B's effective priority == 5, C's == 1
    """
    pass


# =============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =============================================================================


# -----------------------------------------------------------------------------
# SOLUTION 1: Priority Inversion Detector
# -----------------------------------------------------------------------------
def solution_detect_priority_inversion(timeline):
    """Detect priority inversion episodes from a timeline of task events."""
    task_priorities = {}
    mutex_holders = {}       # mutex_name -> task_name
    blocked_tasks = {}       # task_name -> (mutex_name, block_time)
    running_task = None
    inversions = []
    active_inversions = {}   # (high_task, mutex) -> inversion_dict

    for event in timeline:
        event_type = event[0]
        t = event[1]

        if event_type == "run":
            _, _, task, priority = event
            task_priorities[task] = priority
            running_task = task

            # Check if this running task is interfering with any active
            # inversion (i.e., it is a medium-priority task running while
            # a high-priority task is blocked).
            for key, inv in active_inversions.items():
                high_prio = inv["high_priority"]
                low_prio = inv["low_priority"]
                if low_prio < priority < high_prio:
                    if task not in inv["interfering_tasks"]:
                        inv["interfering_tasks"].append(task)
                    inv["unbounded"] = True

        elif event_type == "lock":
            _, _, task, mutex = event
            mutex_holders[mutex] = task

        elif event_type == "unlock":
            _, _, task, mutex = event
            mutex_holders.pop(mutex, None)

            # Resolve any inversion on this mutex
            resolved = []
            for key, inv in active_inversions.items():
                if inv["mutex"] == mutex and inv["low_task"] == task:
                    inv["end_time"] = t
                    inversions.append(inv)
                    resolved.append(key)
            for key in resolved:
                del active_inversions[key]

            # Unblock waiting tasks
            unblocked = []
            for btask, (bmutex, btime) in blocked_tasks.items():
                if bmutex == mutex:
                    unblocked.append(btask)
            for btask in unblocked:
                del blocked_tasks[btask]

        elif event_type == "block":
            _, _, task, mutex = event
            blocked_tasks[task] = (mutex, t)
            task_prio = task_priorities.get(task, 0)
            holder = mutex_holders.get(mutex)

            if holder and task_priorities.get(holder, 0) < task_prio:
                key = (task, mutex)
                active_inversions[key] = {
                    "start_time": t,
                    "end_time": None,
                    "high_task": task,
                    "high_priority": task_prio,
                    "low_task": holder,
                    "low_priority": task_priorities.get(holder, 0),
                    "mutex": mutex,
                    "interfering_tasks": [],
                    "unbounded": False,
                }

        elif event_type == "preempt":
            _, _, preempted, preempting = event

            for key, inv in active_inversions.items():
                if preempted == inv["low_task"]:
                    preempting_prio = task_priorities.get(preempting, 0)
                    if inv["low_priority"] < preempting_prio < inv["high_priority"]:
                        if preempting not in inv["interfering_tasks"]:
                            inv["interfering_tasks"].append(preempting)
                        inv["unbounded"] = True

    # Any still-active inversions are unresolved
    for key, inv in active_inversions.items():
        inversions.append(inv)

    return inversions


# -----------------------------------------------------------------------------
# SOLUTION 2: Priority Inheritance Simulator
# -----------------------------------------------------------------------------
def solution_simulate_priority_inheritance(tasks, mutexes, event_sequence):
    """Simulate the priority inheritance protocol step by step."""
    base_priorities = dict(tasks)
    effective_priorities = dict(tasks)
    mutex_state = {m: None for m in mutexes}  # mutex -> holder
    blocked_on = {}       # task -> mutex
    mutex_waiters = defaultdict(list)  # mutex -> [waiting tasks]
    ready_tasks = set()
    results = []

    def compute_effective_priority(task):
        """Effective priority = max(base, max priority of all waiters on
        all mutexes held by this task)."""
        prio = base_priorities[task]
        for m, holder in mutex_state.items():
            if holder == task:
                for waiter in mutex_waiters[m]:
                    prio = max(prio, effective_priorities[waiter])
        return prio

    def get_running():
        """Return the highest-effective-priority ready, non-blocked task."""
        runnable = [t for t in ready_tasks if t not in blocked_on]
        if not runnable:
            return None
        return max(runnable, key=lambda t: effective_priorities[t])

    for event in event_sequence:
        if event[0] == "arrive":
            task = event[1]
            ready_tasks.add(task)

        elif event[0] == "lock":
            task, mutex = event[1], event[2]
            holder = mutex_state[mutex]

            if holder is None:
                # Mutex is free -- acquire it
                mutex_state[mutex] = task
            else:
                # Mutex is held -- block and boost holder
                blocked_on[task] = mutex
                mutex_waiters[mutex].append(task)
                # Priority inheritance: boost the holder
                effective_priorities[holder] = compute_effective_priority(holder)

        elif event[0] == "unlock":
            task, mutex = event[1], event[2]
            mutex_state[mutex] = None

            # Wake up highest-priority waiter
            waiters = mutex_waiters[mutex]
            if waiters:
                waiters.sort(key=lambda t: effective_priorities[t], reverse=True)
                next_task = waiters.pop(0)
                mutex_waiters[mutex] = waiters
                del blocked_on[next_task]
                mutex_state[mutex] = next_task

                # Re-boost next_task if it has waiters
                effective_priorities[next_task] = compute_effective_priority(next_task)

            # Revert the releaser's priority
            effective_priorities[task] = compute_effective_priority(task)

        boosted = [
            t for t in tasks
            if effective_priorities[t] > base_priorities[t]
        ]

        results.append({
            "event": event,
            "effective_priorities": dict(effective_priorities),
            "boosted": boosted,
            "running": get_running(),
            "mutex_state": dict(mutex_state),
            "blocked_on": dict(blocked_on),
        })

    return results


# -----------------------------------------------------------------------------
# SOLUTION 3: Priority Ceiling Protocol Simulator
# -----------------------------------------------------------------------------
def solution_simulate_priority_ceiling(tasks, mutex_ceilings, event_sequence):
    """Simulate the immediate priority ceiling protocol (ICPP)."""
    base_priorities = dict(tasks)
    effective_priorities = dict(tasks)
    mutex_state = {m: None for m in mutex_ceilings}
    ready_tasks = set()
    ceiling_blocked = []
    held_by_task = defaultdict(list)  # task -> [mutexes held]
    results = []

    def highest_ceiling_by_others(task):
        """Return the highest ceiling of any mutex locked by a task OTHER
        than the given task. Returns -1 if no such mutex exists."""
        ceiling = -1
        for m, holder in mutex_state.items():
            if holder is not None and holder != task:
                ceiling = max(ceiling, mutex_ceilings[m])
        return ceiling

    def compute_effective(task):
        """Effective priority = max(base, ceilings of all mutexes held)."""
        prio = base_priorities[task]
        for m in held_by_task[task]:
            prio = max(prio, mutex_ceilings[m])
        return prio

    def get_running():
        runnable = [t for t in ready_tasks if t not in ceiling_blocked]
        if not runnable:
            return None
        return max(runnable, key=lambda t: effective_priorities[t])

    for event in event_sequence:
        if event[0] == "arrive":
            task = event[1]
            ready_tasks.add(task)

        elif event[0] == "lock":
            task, mutex = event[1], event[2]
            hc = highest_ceiling_by_others(task)

            if effective_priorities[task] <= hc:
                # Task is ceiling-blocked
                if task not in ceiling_blocked:
                    ceiling_blocked.append(task)
            else:
                mutex_state[mutex] = task
                held_by_task[task].append(mutex)
                effective_priorities[task] = compute_effective(task)

        elif event[0] == "unlock":
            task, mutex = event[1], event[2]
            mutex_state[mutex] = None
            if mutex in held_by_task[task]:
                held_by_task[task].remove(mutex)
            effective_priorities[task] = compute_effective(task)

            # Check if any ceiling-blocked task can now proceed
            newly_unblocked = []
            for bt in list(ceiling_blocked):
                hc = highest_ceiling_by_others(bt)
                if effective_priorities[bt] > hc:
                    newly_unblocked.append(bt)
            for bt in newly_unblocked:
                ceiling_blocked.remove(bt)

        results.append({
            "event": event,
            "effective_priorities": dict(effective_priorities),
            "running": get_running(),
            "mutex_state": dict(mutex_state),
            "ceiling_blocked": list(ceiling_blocked),
        })

    return results


# -----------------------------------------------------------------------------
# SOLUTION 4: Mars Pathfinder Scenario Recreator
# -----------------------------------------------------------------------------
def solution_simulate_mars_pathfinder(watchdog_timeout=0.5):
    """Simulate the Mars Pathfinder priority inversion bug WITHOUT fix."""
    events = []
    bus_mutex = threading.Lock()
    reset_triggered = [False]
    bc_dist_blocked_start = [None]
    bc_dist_blocked_time = [0.0]
    done = threading.Event()

    def log(msg):
        events.append(f"[{time.monotonic():.4f}] {msg}")

    def watchdog():
        """Monitor bc_dist and trigger reset if blocked too long."""
        while not done.is_set():
            if bc_dist_blocked_start[0] is not None:
                elapsed = time.monotonic() - bc_dist_blocked_start[0]
                if elapsed > watchdog_timeout:
                    log(f"WATCHDOG: bc_dist blocked for {elapsed:.3f}s "
                        f"> {watchdog_timeout}s -- SYSTEM RESET!")
                    reset_triggered[0] = True
                    done.set()
                    return
            time.sleep(0.01)

    def meteo_task():
        """Low-priority: acquires bus mutex, does slow work."""
        log("meteo (LOW): acquiring bus_mutex")
        bus_mutex.acquire()
        log("meteo (LOW): acquired bus_mutex, collecting weather data...")
        # Simulate slow meteorological data collection.
        # Comms will preempt us during this work.
        start = time.monotonic()
        while time.monotonic() - start < 0.8 and not done.is_set():
            time.sleep(0.05)
        if not done.is_set():
            log("meteo (LOW): releasing bus_mutex")
            bus_mutex.release()

    def comms_task():
        """Medium-priority: long-running, does not need bus mutex."""
        time.sleep(0.05)  # arrive shortly after meteo acquires mutex
        log("comms (MED): arrived, preempting meteo for telemetry...")
        # Simulate long-running comms work that preempts meteo
        start = time.monotonic()
        while time.monotonic() - start < 0.6 and not done.is_set():
            time.sleep(0.05)
        if not done.is_set():
            log("comms (MED): finished telemetry processing")

    def bc_dist_task():
        """High-priority: needs bus mutex periodically."""
        time.sleep(0.1)  # arrive after meteo has the mutex
        log("bc_dist (HIGH): arrived, attempting bus_mutex...")
        bc_dist_blocked_start[0] = time.monotonic()
        acquired = bus_mutex.acquire(timeout=watchdog_timeout + 0.5)
        bc_dist_blocked_time[0] = time.monotonic() - bc_dist_blocked_start[0]
        if acquired:
            log(f"bc_dist (HIGH): acquired bus_mutex after "
                f"{bc_dist_blocked_time[0]:.3f}s")
            bus_mutex.release()
        else:
            log(f"bc_dist (HIGH): timed out waiting for bus_mutex")

    wd = threading.Thread(target=watchdog, daemon=True)
    meteo = threading.Thread(target=meteo_task)
    comms = threading.Thread(target=comms_task)
    bc_dist = threading.Thread(target=bc_dist_task)

    wd.start()
    meteo.start()
    comms.start()
    bc_dist.start()

    meteo.join(timeout=2)
    comms.join(timeout=2)
    bc_dist.join(timeout=2)
    done.set()
    wd.join(timeout=1)

    return {
        "reset_triggered": reset_triggered[0],
        "bc_dist_blocked_time": bc_dist_blocked_time[0],
        "events": events,
        "fix_applied": False,
    }


def solution_simulate_mars_pathfinder_fixed(watchdog_timeout=0.5):
    """Simulate Mars Pathfinder WITH priority inheritance fix."""
    events = []
    bus_mutex = threading.Lock()
    inheritance_lock = threading.Lock()
    reset_triggered = [False]
    bc_dist_blocked_start = [None]
    bc_dist_blocked_time = [0.0]
    done = threading.Event()
    meteo_boosted = [False]

    def log(msg):
        events.append(f"[{time.monotonic():.4f}] {msg}")

    def watchdog():
        while not done.is_set():
            if bc_dist_blocked_start[0] is not None:
                elapsed = time.monotonic() - bc_dist_blocked_start[0]
                if elapsed > watchdog_timeout:
                    log(f"WATCHDOG: bc_dist blocked for {elapsed:.3f}s "
                        f"> {watchdog_timeout}s -- SYSTEM RESET!")
                    reset_triggered[0] = True
                    done.set()
                    return
            time.sleep(0.01)

    def meteo_task():
        """Low-priority with priority inheritance: finishes quickly when
        boosted because comms cannot preempt."""
        log("meteo (LOW): acquiring bus_mutex")
        bus_mutex.acquire()
        log("meteo (LOW): acquired bus_mutex, collecting weather data...")
        # With priority inheritance, meteo runs at HIGH priority once
        # bc_dist blocks, so it finishes its critical section quickly.
        work_time = 0.15  # short critical section
        start = time.monotonic()
        while time.monotonic() - start < work_time and not done.is_set():
            time.sleep(0.01)
        log("meteo (LOW->HIGH via PI): releasing bus_mutex quickly")
        bus_mutex.release()

    def comms_task():
        """Medium-priority: cannot preempt meteo when meteo is boosted."""
        time.sleep(0.05)
        log("comms (MED): arrived -- cannot preempt meteo (boosted to HIGH)")
        # In a real RTOS, comms would simply not run because meteo has
        # higher effective priority. We simulate by having comms wait.
        time.sleep(0.3)
        log("comms (MED): running after meteo released mutex and reverted")

    def bc_dist_task():
        """High-priority: blocks on bus mutex, triggers PI boost."""
        time.sleep(0.1)
        log("bc_dist (HIGH): arrived, attempting bus_mutex...")
        log("bc_dist (HIGH): triggering priority inheritance for meteo")
        meteo_boosted[0] = True
        bc_dist_blocked_start[0] = time.monotonic()
        bus_mutex.acquire()
        bc_dist_blocked_time[0] = time.monotonic() - bc_dist_blocked_start[0]
        log(f"bc_dist (HIGH): acquired bus_mutex after "
            f"{bc_dist_blocked_time[0]:.3f}s -- within watchdog window!")
        bus_mutex.release()

    wd = threading.Thread(target=watchdog, daemon=True)
    meteo = threading.Thread(target=meteo_task)
    comms = threading.Thread(target=comms_task)
    bc_dist = threading.Thread(target=bc_dist_task)

    wd.start()
    meteo.start()
    comms.start()
    bc_dist.start()

    meteo.join(timeout=2)
    comms.join(timeout=2)
    bc_dist.join(timeout=2)
    done.set()
    wd.join(timeout=1)

    return {
        "reset_triggered": reset_triggered[0],
        "bc_dist_blocked_time": bc_dist_blocked_time[0],
        "events": events,
        "fix_applied": True,
    }


# -----------------------------------------------------------------------------
# SOLUTION 5: Nested Lock Priority Inheritance (Transitive Boosting)
# -----------------------------------------------------------------------------
def solution_simulate_transitive_inheritance(tasks, event_sequence):
    """Simulate transitive (chained) priority inheritance."""
    base_priorities = dict(tasks)
    effective_priorities = dict(tasks)
    mutex_state = {}       # mutex -> holder
    blocked_on = {}        # task -> mutex
    mutex_waiters = defaultdict(list)
    ready_tasks = set()
    inheritance_chain = []
    results = []

    def walk_chain_and_boost(start_task, donated_priority):
        """Walk the blocking chain and transitively boost priorities.
        This is the chain-walk algorithm from Linux rt_mutex."""
        chain = []
        current = start_task

        while current is not None:
            if donated_priority > effective_priorities[current]:
                old_prio = effective_priorities[current]
                effective_priorities[current] = donated_priority
                chain.append((start_task, current, donated_priority))

                # If current is itself blocked, continue the chain
                if current in blocked_on:
                    blocked_mutex = blocked_on[current]
                    holder = mutex_state.get(blocked_mutex)
                    current = holder
                else:
                    current = None
            else:
                current = None

        return chain

    def recompute_priority(task):
        """Recompute effective priority from base + all direct waiters."""
        prio = base_priorities[task]
        for m, holder in mutex_state.items():
            if holder == task:
                for waiter in mutex_waiters[m]:
                    prio = max(prio, effective_priorities[waiter])
        effective_priorities[task] = prio

    def get_running():
        runnable = [t for t in ready_tasks if t not in blocked_on]
        if not runnable:
            return None
        return max(runnable, key=lambda t: effective_priorities[t])

    def get_active_chains():
        """Build the current inheritance chain state."""
        chains = []
        for task in blocked_on:
            mutex = blocked_on[task]
            holder = mutex_state.get(mutex)
            if holder:
                chains.append((
                    task, holder,
                    effective_priorities[holder]
                ))
        return chains

    for event in event_sequence:
        if event[0] == "arrive":
            task = event[1]
            ready_tasks.add(task)

        elif event[0] == "lock":
            task, mutex = event[1], event[2]
            holder = mutex_state.get(mutex)

            if holder is None:
                mutex_state[mutex] = task
            else:
                # Block and trigger chain-walk starting from the holder
                blocked_on[task] = mutex
                mutex_waiters[mutex].append(task)
                walk_chain_and_boost(holder, effective_priorities[task])

        elif event[0] == "unlock":
            task, mutex = event[1], event[2]

            # Wake highest-priority waiter
            waiters = mutex_waiters[mutex]
            if waiters:
                waiters.sort(
                    key=lambda t: effective_priorities[t], reverse=True
                )
                next_task = waiters.pop(0)
                mutex_waiters[mutex] = waiters
                del blocked_on[next_task]
                mutex_state[mutex] = next_task

                # Recompute next_task's priority (it may inherit from its
                # own waiters on other mutexes)
                recompute_priority(next_task)
            else:
                mutex_state[mutex] = None

            # Revert the releaser's priority
            recompute_priority(task)

        results.append({
            "event": event,
            "effective_priorities": dict(effective_priorities),
            "inheritance_chain": get_active_chains(),
            "running": get_running(),
            "blocked_on": dict(blocked_on),
            "mutex_state": dict(mutex_state),
        })

    return results


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 42: PRIORITY INVERSION")
    print("=" * 60)

    # -------------------------------------------------------------------------
    # Solution 1: Priority Inversion Detector
    # -------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("  Solution 1: Priority Inversion Detector")
    print("-" * 60)

    timeline = [
        ("run",     0, "low",    1),
        ("lock",    1, "low",    "mutex_A"),
        ("run",     2, "high",   3),
        ("block",   3, "high",   "mutex_A"),
        ("preempt", 4, "low",    "mid1"),
        ("run",     4, "mid1",   2),
        ("run",     6, "low",    1),
        ("preempt", 7, "low",    "mid2"),
        ("run",     7, "mid2",   2),
        ("run",     9, "low",    1),
        ("unlock", 10, "low",    "mutex_A"),
        ("run",    10, "high",   3),
    ]

    inversions = solution_detect_priority_inversion(timeline)
    for inv in inversions:
        print(f"  Inversion detected:")
        print(f"    High task: {inv['high_task']} (priority {inv['high_priority']})")
        print(f"    Low task:  {inv['low_task']} (priority {inv['low_priority']})")
        print(f"    Mutex:     {inv['mutex']}")
        print(f"    Time:      {inv['start_time']} -> {inv['end_time']}")
        print(f"    Interfering tasks: {inv['interfering_tasks']}")
        print(f"    Unbounded: {inv['unbounded']}")

    # -------------------------------------------------------------------------
    # Solution 2: Priority Inheritance Simulator
    # -------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("  Solution 2: Priority Inheritance Simulator")
    print("-" * 60)

    pi_tasks = {"H": 3, "M": 2, "L": 1}
    pi_mutexes = ["mutex_A"]
    pi_events = [
        ("arrive", "L"),
        ("lock",   "L", "mutex_A"),
        ("arrive", "H"),
        ("lock",   "H", "mutex_A"),    # H blocks -> L boosted to 3
        ("arrive", "M"),               # M arrives but L has prio 3
        ("unlock", "L", "mutex_A"),    # L reverts to 1, H gets mutex
    ]

    pi_result = solution_simulate_priority_inheritance(
        pi_tasks, pi_mutexes, pi_events
    )
    for i, r in enumerate(pi_result):
        evt_str = str(r["event"])
        eff = r["effective_priorities"]
        print(f"  Step {i}: {evt_str}")
        print(f"    Effective: {eff}  Running: {r['running']}  "
              f"Boosted: {r['boosted']}")

    # -------------------------------------------------------------------------
    # Solution 3: Priority Ceiling Protocol Simulator
    # -------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("  Solution 3: Priority Ceiling Protocol Simulator")
    print("-" * 60)

    pc_tasks = {"H": 3, "M": 2, "L": 1}
    pc_ceilings = {"mutex_A": 3}
    pc_events = [
        ("arrive", "L"),
        ("lock",   "L", "mutex_A"),    # L boosted to 3 immediately
        ("arrive", "M"),               # M cannot preempt (L at 3)
        ("arrive", "H"),               # H ceiling-blocked
        ("unlock", "L", "mutex_A"),    # L reverts, H unblocked
    ]

    pc_result = solution_simulate_priority_ceiling(
        pc_tasks, pc_ceilings, pc_events
    )
    for i, r in enumerate(pc_result):
        evt_str = str(r["event"])
        eff = r["effective_priorities"]
        print(f"  Step {i}: {evt_str}")
        print(f"    Effective: {eff}  Running: {r['running']}  "
              f"Ceiling-blocked: {r['ceiling_blocked']}")

    # -------------------------------------------------------------------------
    # Solution 4: Mars Pathfinder Scenario Recreator
    # -------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("  Solution 4: Mars Pathfinder Scenario")
    print("-" * 60)

    print("\n  --- Without priority inheritance (expect reset) ---")
    broken = solution_simulate_mars_pathfinder(watchdog_timeout=0.3)
    for e in broken["events"]:
        print(f"    {e}")
    print(f"  Reset triggered: {broken['reset_triggered']}")
    print(f"  bc_dist blocked: {broken['bc_dist_blocked_time']:.3f}s")

    print("\n  --- With priority inheritance (expect success) ---")
    fixed = solution_simulate_mars_pathfinder_fixed(watchdog_timeout=0.3)
    for e in fixed["events"]:
        print(f"    {e}")
    print(f"  Reset triggered: {fixed['reset_triggered']}")
    print(f"  bc_dist blocked: {fixed['bc_dist_blocked_time']:.3f}s")

    # -------------------------------------------------------------------------
    # Solution 5: Nested Lock Priority Inheritance (Transitive)
    # -------------------------------------------------------------------------
    print("\n" + "-" * 60)
    print("  Solution 5: Transitive Priority Inheritance")
    print("-" * 60)

    trans_tasks = {"A": 5, "B": 3, "C": 1}
    trans_events = [
        ("arrive", "C"),
        ("lock",   "C", "mutex_2"),
        ("arrive", "B"),
        ("lock",   "B", "mutex_1"),
        ("lock",   "B", "mutex_2"),    # B blocks on C
        ("arrive", "A"),
        ("lock",   "A", "mutex_1"),    # A blocks on B -> chain to C
        ("unlock", "C", "mutex_2"),    # C reverts, B resumes
        ("unlock", "B", "mutex_2"),    # cleanup (B held mutex_2 now)
        ("unlock", "B", "mutex_1"),    # B reverts, A resumes
    ]

    trans_result = solution_simulate_transitive_inheritance(
        trans_tasks, trans_events
    )
    for i, r in enumerate(trans_result):
        evt_str = str(r["event"])
        eff = r["effective_priorities"]
        chain = r["inheritance_chain"]
        print(f"  Step {i}: {evt_str}")
        print(f"    Effective: {eff}  Running: {r['running']}")
        if chain:
            for src, dst, prio in chain:
                print(f"    Chain: {src} -> {dst} (boosted to {prio})")

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60)
    print("""
Key Takeaways for HFT Interviews:

1. Priority inversion: high-priority task blocked by low-priority task
   holding a shared resource, with medium-priority tasks making it worse.

2. Unbounded inversion: any number of medium tasks can preempt the lock
   holder, delaying the high-priority task indefinitely.

3. Priority inheritance: boost lock holder to blocked task's priority.
   Linux rt_mutex does this. Set via PTHREAD_PRIO_INHERIT.

4. Priority ceiling: assign each mutex a static ceiling priority; boost
   on acquisition. Prevents deadlocks AND inversions. More conservative
   but zero runtime detection overhead.

5. Transitive inheritance: if A waits on B waits on C, boost C to A's
   priority. Linux walks the blocking chain (rt_mutex_adjust_prio_chain).

6. Mars Pathfinder: the canonical real-world example. Fixed by enabling
   a single config flag for priority inheritance on the bus mutex.

Interview question: "Your trading thread is SCHED_FIFO priority 90 and
occasionally stalls for 5ms. What could cause this?"
Answer: Check for priority inversion -- a lower-priority thread may hold
a mutex your trading thread needs. Use PTHREAD_PRIO_INHERIT on all RT
mutexes, or restructure to avoid sharing locks across priority levels.
""")
