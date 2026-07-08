"""
DAY 42: PRIORITY INVERSION

================================================================================
PRIORITY INVERSION — WHEN HIGH PRIORITY WAITS ON LOW PRIORITY
================================================================================

Priority inversion occurs when a high-priority task is blocked waiting for a
resource held by a low-priority task. If a medium-priority task preempts the
low-priority task, the high-priority task's wait becomes UNBOUNDED — it is
effectively running at the lowest priority in the system.

This is not a theoretical concern. It brought down the Mars Pathfinder in 1997.

================================================================================
1. PRIORITY INVERSION DEFINITION
================================================================================

  Three tasks: H (high), M (medium), L (low)
  One shared mutex: held by L

  CLASSIC PRIORITY INVERSION:

  Priority
    ▲
    │
  H │  ████░░░░░░░░░░░░░░░░████████████
    │      ▲ blocked on mutex        ▲ finally runs
    │      │                         │
  M │  ░░░░░░░░████████████░░░░░░░░░░░░
    │            ▲ preempts L!       │
    │            │                   │
  L │  ████████░░░░░░░░░░░░████░░░░░░░░
    │  ▲ holds │             ▲ resumes, releases mutex
    │  │ mutex │             │
    └──┴───────┴─────────────┴──────────► Time
       t0     t1    t2      t3     t4

  Timeline:
    t0: L acquires mutex, begins work
    t1: H wakes up, tries to acquire mutex — BLOCKED (L holds it)
    t2: M wakes up, preempts L (M > L priority). L cannot run!
    t3: M finishes. L resumes, finishes, releases mutex
    t4: H finally acquires mutex and runs

  THE PROBLEM: H effectively ran at L's priority during [t1, t4].
  M — which has NOTHING to do with the mutex — delayed H.
  With many medium-priority tasks, H can be delayed INDEFINITELY.

================================================================================
2. UNBOUNDED PRIORITY INVERSION
================================================================================

  If multiple medium-priority tasks exist (M1, M2, M3...), each can preempt L:

  H:  ████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░████
  M1: ░░░░░░░░████████░░░░░░░░░░░░░░░░░░░░░░░░░░
  M2: ░░░░░░░░░░░░░░░░████████░░░░░░░░░░░░░░░░░░
  M3: ░░░░░░░░░░░░░░░░░░░░░░░░████████░░░░░░░░░░
  L:  ████░░░░░░░░░░░░░░░░░░░░░░░░░░░░████░░░░░░

  H is delayed by ALL medium tasks, not just L's critical section.
  This is UNBOUNDED priority inversion — the delay grows with the
  number of medium-priority tasks in the system.

================================================================================
3. MARS PATHFINDER INCIDENT (1997)
================================================================================

  The Mars Pathfinder rover used VxWorks RTOS with three relevant tasks:

  ┌─────────────────────────────────────────────────────────┐
  │  MARS PATHFINDER PRIORITY INVERSION                    │
  │                                                         │
  │  HIGH:   Bus management task (1553 bus scheduler)       │
  │          - Must run at precise intervals                │
  │          - Shares "information bus" mutex with LOW      │
  │                                                         │
  │  MEDIUM: Communications task (Earth link)               │
  │          - Long-running, does NOT use the mutex         │
  │          - But preempts LOW!                            │
  │                                                         │
  │  LOW:    Meteorological data collection task            │
  │          - Acquires "information bus" mutex              │
  │          - Preempted by MEDIUM while holding it          │
  │                                                         │
  │  Result: HIGH blocked, watchdog timer expires,           │
  │          system resets. Repeated "random" resets on Mars.│
  └─────────────────────────────────────────────────────────┘

  The fix: Engineers at JPL diagnosed the issue and uploaded a patch
  to Mars (!) that enabled VxWorks' priority inheritance on the mutex.
  The "random resets" stopped immediately.

  Key lesson: The bug was known during testing but deemed unlikely.
  On Mars, different timing conditions made it happen repeatedly.

================================================================================
4. PRIORITY INHERITANCE PROTOCOL (PIP)
================================================================================

  REACTIVE solution: when H blocks on a mutex held by L, BOOST L's
  priority to H's level temporarily.

  WITHOUT PIP:                    WITH PIP:
  H: ████░░░░░░░░████            H: ████░░░░████████████
  M: ░░░░████████░░░░            M: ░░░░░░░░░░░░████░░░░
  L: ████░░░░░░░░████            L: ████████░░░░░░░░░░░░
      ^   ^       ^                  ^  ^    ^
      │   M       L releases         │  L    L releases (at H's priority!)
      │  preempts                    │ boosted  M cannot preempt
      H blocked                     H blocked

  Algorithm:
    1. H tries to lock mutex held by L
    2. H blocks; system sets L.priority = max(L.priority, H.priority)
    3. L now runs at H's priority — M cannot preempt!
    4. L releases mutex; L.priority reverts to original
    5. H acquires mutex and runs

  Properties:
    - Reactive: only boosts when contention detected
    - Transitive: if L blocks on a mutex held by LL, then LL is also boosted
    - Bounded inversion: limited to L's critical section length
    - Linux: rt_mutex implements this (CONFIG_RT_MUTEXES)

================================================================================
5. PRIORITY CEILING PROTOCOL (PCP)
================================================================================

  PREVENTIVE solution: assign each mutex a "ceiling" equal to the highest
  priority of any task that will ever lock it.

  A task can only acquire a mutex if its priority is HIGHER than the ceiling
  of all currently locked mutexes (by other tasks).

  When a task holds a mutex, it runs at the mutex's ceiling priority.

  Example:
    Mutex M has ceiling = H_priority (because H uses M)
    When L acquires M, L immediately runs at H_priority
    M cannot preempt L (L is already at H's priority!)
    No blocking of H is possible (L finishes quickly at high priority)

  Properties:
    - Preventive: priority boost happens at lock acquisition, not at contention
    - No transitive blocking: ceiling prevents deadlock
    - At most ONE blocking period per task per resource
    - Requires knowing ALL tasks that will use each mutex (static analysis)
    - Used in Ada's Protected Objects, POSIX PTHREAD_PRIO_PROTECT

  ┌─────────────────────────────────────────────────────────────┐
  │           PIP vs PCP COMPARISON                             │
  │                                                             │
  │  Aspect          │ PIP (Inheritance)  │ PCP (Ceiling)       │
  │  ─────────────── │ ────────────────── │ ─────────────────── │
  │  When boost?     │ At contention      │ At lock acquire     │
  │  Approach        │ Reactive           │ Preventive          │
  │  Deadlock?       │ Still possible     │ Prevented           │
  │  Config needed?  │ None               │ Must set ceilings   │
  │  Blocking bound  │ Per-resource       │ At most 1 block     │
  │  Linux support   │ rt_mutex           │ PTHREAD_PRIO_PROTECT│
  │  Overhead        │ Low (rare path)    │ Higher (every lock) │
  └─────────────────────────────────────────────────────────────┘

================================================================================
6. TRANSITIVE PRIORITY INHERITANCE
================================================================================

  If multiple locks form a chain:

    H blocked on Lock1 held by M
    M blocked on Lock2 held by L

  Then L must be boosted to H's priority (not just M's).
  The boost propagates through the entire dependency chain.

  H ──blocks on──► Lock1 (held by M) ──blocks on──► Lock2 (held by L)
                                                          │
                              L gets H's priority ◄───────┘

================================================================================
7. LINUX REAL-TIME SCHEDULING
================================================================================

  Scheduling policies:
    SCHED_FIFO:  Real-time FIFO (no timeslicing, runs until blocks/yields)
    SCHED_RR:    Real-time round-robin (timesliced among same-priority)
    SCHED_OTHER: Default CFS (not real-time)

  Priority range:
    Real-time: 1-99 (higher = more important)
    Normal:    nice values -20 to 19

  rt_mutex (CONFIG_RT_MUTEXES):
    - Regular mutex with priority inheritance built in
    - Used internally by futex PI (FUTEX_LOCK_PI)
    - Available to userspace via pthread_mutexattr_setprotocol(PTHREAD_PRIO_INHERIT)

  PREEMPT_RT patch:
    - Converts spinlocks to rt_mutexes (sleeping, with PI)
    - Makes Linux suitable for hard real-time
    - Merged gradually into mainline (mostly in by 6.x)

================================================================================
8. HFT: REAL-TIME CONCERNS IN TRADING SYSTEMS
================================================================================

  In HFT, priority inversion means latency spikes:

  ┌─────────────────────────────────────────────────────────┐
  │  MARKET DATA THREAD (high priority, CPU-pinned)         │
  │    │                                                     │
  │    ├── Needs a lock to update shared order book          │
  │    │                                                     │
  │    ▼                                                     │
  │  LOGGING THREAD (low priority) holds the lock!           │
  │    │                                                     │
  │    ├── Writing to disk, slow I/O                         │
  │    │                                                     │
  │    ▼                                                     │
  │  RISK THREAD (medium priority) preempts logger           │
  │    │                                                     │
  │    └── Market data thread DELAYED by risk computation!   │
  └─────────────────────────────────────────────────────────┘

  HFT mitigations:
    - Lock-free data structures (avoid the problem entirely)
    - CPU pinning + isolated CPUs (no other tasks to cause inversion)
    - SCHED_FIFO with proper priorities
    - Avoid shared locks between threads of different priorities
    - Use lock-free queues for inter-thread communication
    - Kernel bypass (DPDK/SPDK) to avoid kernel scheduling entirely

================================================================================
INTERVIEW Q&A — PRIORITY INVERSION
================================================================================

Q1: "Explain priority inversion with an example"
A1: Priority inversion occurs when a high-priority task (H) is blocked waiting
    for a resource held by a low-priority task (L). A medium-priority task (M)
    then preempts L, delaying L's completion and thus H's ability to run.
    Effectively, H runs at L's priority. Example: in an RTOS, a high-priority
    sensor-reading task blocks on a mutex held by a low-priority logging task.
    A medium-priority communications task preempts the logger. The sensor task —
    the most important — is delayed by the communications task, which has
    nothing to do with the mutex.

Q2: "What happened with Mars Pathfinder?"
A2: The 1997 Mars Pathfinder rover experienced repeated system resets on Mars.
    The high-priority bus management task shared a mutex with a low-priority
    meteorological task. A medium-priority communications task would preempt the
    meteorological task while it held the mutex, blocking the bus manager
    indefinitely. A watchdog timer detected the bus manager hadn't run and
    reset the system. JPL engineers diagnosed priority inversion and uploaded a
    patch to Mars enabling priority inheritance on the mutex. The resets stopped
    immediately. This is the most famous real-world priority inversion bug.

Q3: "How does priority inheritance solve the problem?"
A3: When a high-priority task H blocks on a mutex held by low-priority task L,
    the system temporarily boosts L's priority to H's level. This prevents any
    medium-priority task from preempting L. L completes its critical section
    quickly (running at H's priority), releases the mutex, and H can run.
    L's priority then reverts to its original level. The key property: the
    inversion is bounded to L's critical section length, not to the number
    of medium-priority tasks in the system.

Q4: "Compare priority inheritance vs priority ceiling protocol"
A4: Priority Inheritance (PIP) is reactive — it boosts priority only when
    contention is detected. Priority Ceiling Protocol (PCP) is preventive —
    each mutex has a ceiling (highest priority of any user), and a task runs
    at the ceiling priority whenever it holds the mutex. PIP is simpler and
    needs no static analysis, but allows transitive blocking and doesn't
    prevent deadlock. PCP requires knowing all mutex users upfront but
    prevents deadlock and limits blocking to at most one critical section.
    Linux supports PIP via rt_mutex and PCP via PTHREAD_PRIO_PROTECT.

Q5: "HFT angle: RT scheduling concerns in trading systems"
A5: In HFT, priority inversion causes latency spikes — the market data thread
    (highest priority) blocked by a logging thread holding a lock, with risk
    computation threads preempting the logger. Mitigations: (1) use lock-free
    structures to avoid shared locks, (2) pin threads to isolated CPUs so no
    other tasks interfere, (3) use SCHED_FIFO with careful priority assignment,
    (4) kernel bypass (DPDK) to avoid kernel scheduling entirely. The best
    solution is avoiding shared locks between threads of different priorities.

================================================================================
"""

import threading
import time
import random
import heapq
from collections import defaultdict

# ============================================================================
# PYTHON LIMITATION WARNING
# This demo simulates priority inversion, inheritance, and ceiling protocols
# using threading events and barriers to simulate OS scheduler decisions.
# In production C, you would use real-time scheduling (SCHED_FIFO), rt_mutex,
# and PTHREAD_PRIO_INHERIT instead.
# The GIL serializes threads, masking real concurrency bugs.
# See the C/C++ pseudocode section at the end for the real implementation.
# ============================================================================


# ==============================================================================
# DEMO 1: Classic Priority Inversion Demonstration
# ==============================================================================

def demo_classic_priority_inversion():
    """
    Demonstrate basic priority inversion with three threads.

    H (high) wants the mutex. L (low) holds it. M (medium) doesn't need
    the mutex but preempts L, delaying H.

    We simulate priorities using a scheduler that picks the highest-priority
    runnable thread to execute. This shows the inversion clearly.
    """
    print("=" * 70)
    print("DEMO 1: Classic Priority Inversion")
    print("=" * 70)

    # Event log for timeline visualization
    event_log = []
    log_lock = threading.Lock()
    start_time = time.perf_counter()

    def log_event(task, event):
        elapsed = time.perf_counter() - start_time
        with log_lock:
            event_log.append((elapsed, task, event))

    # Shared resource with a standard (non-PI) mutex
    resource_lock = threading.Lock()

    # Barriers and events for orchestrating the demo
    l_has_lock = threading.Event()
    h_wants_lock = threading.Event()
    m_can_start = threading.Event()
    m_done = threading.Event()

    def low_priority_task():
        """L: acquires lock, then gets preempted by M."""
        log_event("L", "acquires mutex")
        resource_lock.acquire()

        l_has_lock.set()       # Signal that L has the lock
        h_wants_lock.wait()    # Wait until H is blocked
        m_can_start.set()      # Let M run

        # L must wait for M to finish (simulating preemption)
        log_event("L", "preempted by M (waiting)")
        m_done.wait()

        # L resumes and releases
        log_event("L", "resumes, does work")
        time.sleep(0.05)       # L's remaining critical section
        log_event("L", "releases mutex")
        resource_lock.release()

    def medium_priority_task():
        """M: runs long computation, preempting L."""
        m_can_start.wait()     # Wait for signal
        log_event("M", "starts (preempts L)")
        time.sleep(0.15)       # Long computation
        log_event("M", "finishes")
        m_done.set()

    def high_priority_task():
        """H: tries to acquire lock held by L, gets blocked."""
        l_has_lock.wait()      # Wait until L has the lock
        log_event("H", "wants mutex — BLOCKED")
        h_wants_lock.set()     # Signal we're blocked
        resource_lock.acquire()
        log_event("H", "acquires mutex — runs")
        time.sleep(0.02)
        resource_lock.release()
        log_event("H", "done")

    # Launch threads
    threads = [
        threading.Thread(target=low_priority_task, name="L"),
        threading.Thread(target=medium_priority_task, name="M"),
        threading.Thread(target=high_priority_task, name="H"),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Print timeline
    print("\n  Timeline of events:")
    print("  " + "-" * 55)
    for elapsed, task, event in sorted(event_log):
        bar = "  " * {"L": 0, "M": 1, "H": 2}.get(task, 0)
        print(f"  {elapsed*1000:7.1f}ms  [{task}] {bar}{event}")

    total_h_wait = 0
    h_blocked_time = None
    for elapsed, task, event in sorted(event_log):
        if task == "H" and "BLOCKED" in event:
            h_blocked_time = elapsed
        if task == "H" and "acquires" in event and h_blocked_time is not None:
            total_h_wait = elapsed - h_blocked_time

    print(f"\n  H was blocked for: {total_h_wait*1000:.1f}ms")
    print("  M (which has NOTHING to do with the mutex) delayed H!")
    print("  This is PRIORITY INVERSION.")
    print()


# ==============================================================================
# DEMO 2: Unbounded Priority Inversion (Multiple Medium Tasks)
# ==============================================================================

def demo_unbounded_inversion():
    """
    Show that multiple medium-priority tasks make the inversion unbounded.

    Each medium-priority task preempts L, extending H's wait further.
    With N medium tasks, H waits for ALL of them plus L's critical section.
    """
    print("=" * 70)
    print("DEMO 2: Unbounded Priority Inversion")
    print("=" * 70)

    NUM_MEDIUM_TASKS = 4
    event_log = []
    log_lock = threading.Lock()
    start_time = time.perf_counter()

    def log_event(task, event):
        elapsed = time.perf_counter() - start_time
        with log_lock:
            event_log.append((elapsed, task, event))

    resource_lock = threading.Lock()

    l_has_lock = threading.Event()
    h_wants_lock = threading.Event()
    all_medium_done = threading.Barrier(NUM_MEDIUM_TASKS + 1)  # +1 for L
    medium_start_gate = threading.Event()

    def low_priority_task():
        log_event("L ", "acquires mutex")
        resource_lock.acquire()
        l_has_lock.set()
        h_wants_lock.wait()
        medium_start_gate.set()  # Let medium tasks start

        # L is "preempted" — waits for all medium tasks
        log_event("L ", "preempted — waiting for medium tasks")
        all_medium_done.wait()

        # L resumes
        log_event("L ", "resumes, releases mutex")
        time.sleep(0.02)
        resource_lock.release()

    def medium_priority_task(mid):
        medium_start_gate.wait()
        # Stagger slightly to show sequential preemption
        time.sleep(0.01 * mid)
        log_event(f"M{mid}", f"preempts L (task {mid})")
        time.sleep(0.05)  # Each M does work
        log_event(f"M{mid}", f"finishes")
        all_medium_done.wait()

    def high_priority_task():
        l_has_lock.wait()
        log_event("H ", "wants mutex — BLOCKED")
        h_wants_lock.set()
        resource_lock.acquire()
        log_event("H ", "acquires mutex — runs")
        resource_lock.release()
        log_event("H ", "done")

    threads = [threading.Thread(target=low_priority_task)]
    for i in range(NUM_MEDIUM_TASKS):
        threads.append(threading.Thread(target=medium_priority_task, args=(i,)))
    threads.append(threading.Thread(target=high_priority_task))

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("\n  Timeline:")
    print("  " + "-" * 55)
    for elapsed, task, event in sorted(event_log):
        print(f"  {elapsed*1000:7.1f}ms  [{task}] {event}")

    h_blocked = h_acquired = None
    for elapsed, task, event in sorted(event_log):
        if task.strip() == "H" and "BLOCKED" in event:
            h_blocked = elapsed
        if task.strip() == "H" and "acquires" in event:
            h_acquired = elapsed

    if h_blocked and h_acquired:
        delay = (h_acquired - h_blocked) * 1000
        print(f"\n  H was delayed {delay:.1f}ms by {NUM_MEDIUM_TASKS} medium tasks!")
        print(f"  With more medium tasks, this delay grows WITHOUT BOUND.")
    print()


# ==============================================================================
# DEMO 3: Priority Inheritance Protocol Implementation
# ==============================================================================

def demo_priority_inheritance():
    """
    Implement priority inheritance protocol.

    When H blocks on a mutex held by L, L's priority is temporarily
    boosted to H's level. This prevents M from preempting L.

    We implement a simple priority-inheritance mutex and show how
    it eliminates the unbounded inversion.
    """
    print("=" * 70)
    print("DEMO 3: Priority Inheritance Protocol")
    print("=" * 70)

    class PIThread:
        """Thread wrapper that tracks base and effective priority."""
        def __init__(self, name, base_priority):
            self.name = name
            self.base_priority = base_priority
            self.effective_priority = base_priority
            self.held_locks = []

        def boost_priority(self, new_priority):
            if new_priority > self.effective_priority:
                old = self.effective_priority
                self.effective_priority = new_priority
                return old
            return None

        def restore_priority(self):
            # Effective = max of base priority and priorities of all waiters on held locks
            self.effective_priority = self.base_priority
            for lock in self.held_locks:
                for waiter in lock.waiters:
                    self.effective_priority = max(
                        self.effective_priority, waiter.effective_priority
                    )

    class PIMutex:
        """Mutex with priority inheritance."""
        def __init__(self, name):
            self.name = name
            self.owner = None
            self.waiters = []
            self._real_lock = threading.Lock()
            self._condition = threading.Condition(self._real_lock)
            self.log = []

        def acquire(self, thread_info):
            with self._real_lock:
                if self.owner is None:
                    self.owner = thread_info
                    thread_info.held_locks.append(self)
                    self.log.append(
                        f"  [PI] {thread_info.name}(p={thread_info.effective_priority}) "
                        f"acquires {self.name}"
                    )
                    return

                # Priority inheritance: boost owner
                old_priority = self.owner.boost_priority(thread_info.effective_priority)
                if old_priority is not None:
                    self.log.append(
                        f"  [PI] {self.owner.name} priority BOOSTED: "
                        f"{old_priority} -> {self.owner.effective_priority} "
                        f"(inherited from {thread_info.name})"
                    )

                self.waiters.append(thread_info)
                self.log.append(
                    f"  [PI] {thread_info.name}(p={thread_info.effective_priority}) "
                    f"blocks on {self.name} (held by {self.owner.name})"
                )

                while self.owner is not thread_info:
                    self._condition.wait()

                self.waiters.remove(thread_info)
                thread_info.held_locks.append(self)

        def release(self, thread_info):
            with self._real_lock:
                self.log.append(
                    f"  [PI] {thread_info.name} releases {self.name}"
                )
                thread_info.held_locks.remove(self)
                thread_info.restore_priority()
                self.log.append(
                    f"  [PI] {thread_info.name} priority restored to "
                    f"{thread_info.effective_priority}"
                )

                if self.waiters:
                    # Hand off to highest-priority waiter
                    highest = max(self.waiters, key=lambda t: t.effective_priority)
                    self.owner = highest
                    self.log.append(
                        f"  [PI] {self.name} handed to {highest.name}"
                        f"(p={highest.effective_priority})"
                    )
                    self._condition.notify_all()
                else:
                    self.owner = None

    # Create tasks and mutex
    task_h = PIThread("H", base_priority=10)
    task_m = PIThread("M", base_priority=5)
    task_l = PIThread("L", base_priority=1)
    pi_mutex = PIMutex("resource")

    l_has_lock = threading.Event()
    h_wants_lock = threading.Event()

    def low_task():
        pi_mutex.acquire(task_l)
        l_has_lock.set()
        h_wants_lock.wait()  # Wait for H to block
        # With PI, L is now boosted — M cannot preempt
        time.sleep(0.05)  # L's critical section
        pi_mutex.release(task_l)

    def med_task():
        h_wants_lock.wait()
        time.sleep(0.01)  # Small delay
        # M wants to run, but L is at priority 10 now!
        pi_mutex.log.append(
            f"  [PI] M(p={task_m.effective_priority}) wants to run, "
            f"but L is at p={task_l.effective_priority} — M CANNOT preempt!"
        )
        time.sleep(0.05)

    def high_task():
        l_has_lock.wait()
        pi_mutex.acquire(task_h)  # This triggers PI
        h_wants_lock.set()
        time.sleep(0.02)
        pi_mutex.release(task_h)

    threads = [
        threading.Thread(target=low_task),
        threading.Thread(target=high_task),
        threading.Thread(target=med_task),
    ]

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    print("\n  Priority Inheritance Protocol events:\n")
    for entry in pi_mutex.log:
        print(entry)

    print(f"\n  Total time: {elapsed*1000:.1f}ms")
    print()
    print("  WITH PRIORITY INHERITANCE:")
    print("  - L is boosted to priority 10 when H blocks")
    print("  - M (priority 5) CANNOT preempt L (now running at priority 10)")
    print("  - L finishes quickly, H gets the mutex")
    print("  - Inversion bounded to L's critical section only")
    print()


# ==============================================================================
# DEMO 4: Priority Ceiling Protocol Implementation
# ==============================================================================

def demo_priority_ceiling():
    """
    Implement the priority ceiling protocol.

    Each mutex has a ceiling = highest priority of any task that will use it.
    When a task acquires a mutex, it runs at the ceiling priority.
    A task can only acquire a mutex if its priority > all ceilings of
    mutexes locked by other tasks.

    This PREVENTS priority inversion proactively (vs PIP's reactive approach).
    """
    print("=" * 70)
    print("DEMO 4: Priority Ceiling Protocol")
    print("=" * 70)

    class PCPTask:
        """Task with base and effective priority."""
        def __init__(self, name, priority):
            self.name = name
            self.base_priority = priority
            self.effective_priority = priority
            self.held_mutexes = []

        def __repr__(self):
            return f"{self.name}(base={self.base_priority}, eff={self.effective_priority})"

    class PCPMutex:
        """Mutex with priority ceiling protocol."""
        def __init__(self, name, ceiling):
            self.name = name
            self.ceiling = ceiling
            self.owner = None
            self._lock = threading.Lock()
            self._cond = threading.Condition(self._lock)

        def __repr__(self):
            owner = self.owner.name if self.owner else "none"
            return f"{self.name}(ceil={self.ceiling}, owner={owner})"

    class PCPScheduler:
        """Simulates PCP scheduling decisions."""
        def __init__(self):
            self.log = []
            self.global_lock = threading.Lock()

        def can_acquire(self, task, mutex, all_mutexes):
            """
            PCP rule: task can acquire mutex only if task's priority
            is strictly higher than the ceiling of every mutex currently
            locked by OTHER tasks.
            """
            for m in all_mutexes:
                if m.owner is not None and m.owner is not task:
                    if task.effective_priority <= m.ceiling:
                        return False
            return True

        def acquire(self, task, mutex, all_mutexes):
            with self.global_lock:
                if not self.can_acquire(task, mutex, all_mutexes):
                    self.log.append(
                        f"  [PCP] {task.name}(p={task.effective_priority}) "
                        f"BLOCKED — ceiling check failed for {mutex.name}"
                    )
                    return False

                mutex.owner = task
                task.held_mutexes.append(mutex)
                # Boost to ceiling
                old_eff = task.effective_priority
                task.effective_priority = max(task.effective_priority, mutex.ceiling)
                self.log.append(
                    f"  [PCP] {task.name} acquires {mutex.name} "
                    f"(priority: {old_eff} -> {task.effective_priority}, "
                    f"ceiling={mutex.ceiling})"
                )
                return True

        def release(self, task, mutex):
            with self.global_lock:
                mutex.owner = None
                task.held_mutexes.remove(mutex)
                # Restore priority
                old_eff = task.effective_priority
                if task.held_mutexes:
                    task.effective_priority = max(
                        task.base_priority,
                        max(m.ceiling for m in task.held_mutexes)
                    )
                else:
                    task.effective_priority = task.base_priority
                self.log.append(
                    f"  [PCP] {task.name} releases {mutex.name} "
                    f"(priority: {old_eff} -> {task.effective_priority})"
                )

    # Setup: three tasks, one mutex
    task_h = PCPTask("H", priority=10)
    task_m = PCPTask("M", priority=5)
    task_l = PCPTask("L", priority=1)

    # Mutex ceiling = 10 (H uses it)
    mutex = PCPMutex("resource", ceiling=10)
    all_mutexes = [mutex]
    scheduler = PCPScheduler()

    print("\n  Priority Ceiling Protocol simulation:\n")
    print(f"  Tasks: H(p=10), M(p=5), L(p=1)")
    print(f"  Mutex 'resource' ceiling = 10 (because H uses it)\n")

    # L acquires mutex — immediately runs at ceiling priority 10
    scheduler.acquire(task_l, mutex, all_mutexes)
    print(f"  After L acquires mutex:")
    print(f"    L effective priority = {task_l.effective_priority}")
    print(f"    M effective priority = {task_m.effective_priority}")
    print(f"    Can M preempt L? {task_m.effective_priority > task_l.effective_priority}")
    print()

    # M tries to run — cannot preempt L (L is at ceiling 10, M is at 5)
    scheduler.log.append(
        f"  [PCP] M(p={task_m.effective_priority}) wants CPU — "
        f"CANNOT preempt L(p={task_l.effective_priority})!"
    )

    # L finishes and releases
    scheduler.release(task_l, mutex)
    print(f"  After L releases mutex:")
    print(f"    L effective priority = {task_l.effective_priority} (restored)")
    print()

    # Now H can acquire
    scheduler.acquire(task_h, mutex, all_mutexes)
    scheduler.release(task_h, mutex)

    print("  Full PCP event log:\n")
    for entry in scheduler.log:
        print(entry)

    print()
    print("  KEY DIFFERENCE FROM PIP:")
    print("  - PIP boosts L only WHEN H blocks (reactive)")
    print("  - PCP boosts L IMMEDIATELY when it acquires the mutex (preventive)")
    print("  - PCP also prevents deadlock (ceiling check before acquisition)")
    print()


# ==============================================================================
# DEMO 5: Mars Pathfinder Scenario Simulation
# ==============================================================================

def demo_mars_pathfinder():
    """
    Simulate the Mars Pathfinder priority inversion scenario.

    Three tasks:
      - Bus Manager (HIGH): must run every 125ms, uses shared mutex
      - Communications (MEDIUM): long-running Earth data transfer
      - Meteorological (LOW): collects weather data, uses shared mutex

    Show: without PI, watchdog fires. With PI, system runs correctly.
    """
    print("=" * 70)
    print("DEMO 5: Mars Pathfinder Scenario Simulation")
    print("=" * 70)

    class PathfinderSimulator:
        """Simulates the Mars Pathfinder RTOS scenario."""

        def __init__(self, use_priority_inheritance):
            self.use_pi = use_priority_inheritance
            self.info_bus_lock = threading.Lock()
            self.bus_manager_ran = threading.Event()
            self.watchdog_timeout = 0.25  # 250ms watchdog
            self.watchdog_fired = False
            self.events = []
            self.events_lock = threading.Lock()
            self.start_time = None

            # Synchronization for scenario orchestration
            self.meteo_has_lock = threading.Event()
            self.bus_mgr_waiting = threading.Event()
            self.comms_done = threading.Event()
            self.pi_boost_applied = threading.Event()

        def log(self, msg):
            elapsed = (time.perf_counter() - self.start_time) * 1000
            with self.events_lock:
                self.events.append((elapsed, msg))

        def meteorological_task(self):
            """LOW priority: collects weather data using info bus."""
            self.log("METEO [LOW]:  Acquiring info bus mutex...")
            self.info_bus_lock.acquire()
            self.log("METEO [LOW]:  Got mutex. Collecting weather data...")
            self.meteo_has_lock.set()

            self.bus_mgr_waiting.wait()  # Wait for bus mgr to block

            if self.use_pi:
                self.log("METEO [LOW]:  *** PRIORITY BOOSTED to HIGH (PI) ***")
                self.pi_boost_applied.set()
                # With PI, meteo runs at high priority — comms cannot preempt
                time.sleep(0.05)  # Quick critical section at high priority
            else:
                # Without PI, meteo is preempted by comms
                self.log("METEO [LOW]:  Preempted by COMMS task!")
                self.comms_done.wait()  # Must wait for comms to finish
                time.sleep(0.05)

            self.log("METEO [LOW]:  Releasing info bus mutex")
            self.info_bus_lock.release()

        def communications_task(self):
            """MEDIUM priority: transfers data to Earth (long-running)."""
            self.bus_mgr_waiting.wait()  # Wait for scenario to develop
            time.sleep(0.01)

            if self.use_pi:
                self.pi_boost_applied.wait()
                self.log("COMMS [MED]:  Wants to run but METEO is at HIGH priority — BLOCKED")
                time.sleep(0.1)
                self.log("COMMS [MED]:  METEO done. COMMS now runs.")
            else:
                self.log("COMMS [MED]:  Running! Preempts METEO (higher priority)")
                time.sleep(0.2)  # Long data transfer
                self.log("COMMS [MED]:  Data transfer complete")

            self.comms_done.set()

        def bus_manager_task(self):
            """HIGH priority: must run within watchdog timeout."""
            self.meteo_has_lock.wait()  # Wait for meteo to get lock
            time.sleep(0.01)
            self.log("BUS MGR [HIGH]: Needs info bus mutex — BLOCKED!")
            self.bus_mgr_waiting.set()

            # Try to acquire with timeout (watchdog)
            acquired = self.info_bus_lock.acquire(timeout=self.watchdog_timeout)

            if acquired:
                self.log("BUS MGR [HIGH]: Got mutex! Running bus schedule.")
                self.bus_manager_ran.set()
                time.sleep(0.02)
                self.info_bus_lock.release()
                self.log("BUS MGR [HIGH]: Complete.")
            else:
                self.log("BUS MGR [HIGH]: *** WATCHDOG TIMEOUT! SYSTEM RESET! ***")
                self.watchdog_fired = True
                self.bus_manager_ran.set()

        def run(self):
            self.start_time = time.perf_counter()
            mode = "WITH" if self.use_pi else "WITHOUT"
            self.log(f"=== Pathfinder RTOS simulation {mode} priority inheritance ===")

            threads = [
                threading.Thread(target=self.meteorological_task),
                threading.Thread(target=self.communications_task),
                threading.Thread(target=self.bus_manager_task),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=2.0)

            return self.watchdog_fired

    # Run WITHOUT priority inheritance
    print("\n  --- Scenario 1: WITHOUT Priority Inheritance ---\n")
    sim1 = PathfinderSimulator(use_priority_inheritance=False)
    watchdog_fired = sim1.run()
    for elapsed, msg in sim1.events:
        print(f"  {elapsed:7.1f}ms  {msg}")
    if watchdog_fired:
        print("\n  RESULT: Watchdog fired! System reset (just like on Mars).")
    else:
        print("\n  RESULT: Bus manager completed (narrowly avoided watchdog).")

    # Run WITH priority inheritance
    print("\n  --- Scenario 2: WITH Priority Inheritance (the fix) ---\n")
    sim2 = PathfinderSimulator(use_priority_inheritance=True)
    watchdog_fired = sim2.run()
    for elapsed, msg in sim2.events:
        print(f"  {elapsed:7.1f}ms  {msg}")
    if not watchdog_fired:
        print("\n  RESULT: Bus manager ran on time. Priority inheritance prevented the inversion!")
    else:
        print("\n  RESULT: Watchdog still fired (unexpected).")

    print()
    print("  MARS PATHFINDER LESSONS:")
    print("  1. Priority inversion was found in testing but deemed 'unlikely'")
    print("  2. Different timing on Mars made it happen repeatedly")
    print("  3. Fix: enable priority inheritance via remote patch to Mars")
    print("  4. VxWorks had the PI flag — it just wasn't turned on!")
    print("  5. Always enable PI on mutexes shared between priority levels")
    print()


# ==============================================================================
# KEY TAKEAWAYS
# ==============================================================================

def print_takeaways():
    """Print key takeaways for priority inversion."""
    print("=" * 70)
    print("KEY TAKEAWAYS — PRIORITY INVERSION")
    print("=" * 70)
    print("""
  1. PRIORITY INVERSION: high-priority task blocked by low-priority task
     holding a lock, while medium-priority tasks preempt the low task.
     Without mitigation, the inversion is UNBOUNDED.

  2. MARS PATHFINDER (1997): Most famous real-world example. Fixed by
     enabling priority inheritance via remote software patch to Mars.

  3. PRIORITY INHERITANCE (PIP): Reactive. Boost lock holder's priority
     to the highest blocked waiter's priority. Linux rt_mutex does this.
     Bounds inversion to the critical section length.

  4. PRIORITY CEILING (PCP): Preventive. Each mutex has a ceiling =
     highest priority user. Task runs at ceiling while holding the lock.
     Also prevents deadlock. Requires static analysis of mutex usage.

  5. HFT RELEVANCE: Priority inversion = latency spikes. Market data
     threads delayed by logging threads. Mitigations: lock-free
     structures, CPU pinning, isolated cores, kernel bypass.

  6. INTERVIEW MUST-KNOW: Be able to draw the three-task timeline,
     explain Mars Pathfinder, and describe both PIP and PCP.
     This is asked at virtually every systems interview.
""")


# ==============================================================================
# MAIN
# ==============================================================================

if __name__ == "__main__":
    print()
    print("DAY 42: PRIORITY INVERSION")
    print("Priority inversion, Mars Pathfinder, inheritance & ceiling protocols")
    print()

    demo_classic_priority_inversion()
    demo_unbounded_inversion()
    demo_priority_inheritance()
    demo_priority_ceiling()
    demo_mars_pathfinder()
    print_takeaways()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Sha, Rajkumar & Lehoczky, "Priority Inheritance Protocols: An Approach
#   to Real-Time Synchronization" (1990, IEEE T. Computers 39(9)) -- the
#   priority-inheritance and priority-ceiling protocols, with proofs.
#   https://www.math.unipd.it/~tullio/RTS/2009/SRL-1990.pdf
# - Glenn Reeves (JPL), "What Really Happened on Mars?" -- the authoritative
#   account of the Mars Pathfinder priority-inversion resets and the fix.
#   https://www.cs.unc.edu/~anderson/teach/comp790/papers/mars_pathfinder_long_version.html
# - Linux kernel docs, "RT-mutex subsystem with PI support" -- how Linux
#   implements priority inheritance for real-time mutexes.
#   https://docs.kernel.org/locking/rt-mutex.html
# =============================================================================
