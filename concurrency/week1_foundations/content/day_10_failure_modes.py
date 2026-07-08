"""
Day 10: Concurrency Failure Modes Beyond Deadlock
====================================================

Topics Covered:
    1. Livelock -- active threads making zero progress
    2. Priority inversion -- low priority blocks high priority
    3. Thundering herd -- mass wakeup, only one wins
    4. Starvation -- perpetually denied access
    5. Comparison table -- deadlock vs livelock vs starvation vs thundering herd

=============================================================================
1. LIVELOCK -- ACTIVE THREADS MAKING ZERO PROGRESS
=============================================================================

A livelock occurs when two or more threads are actively running and
responding to each other, but none of them make any forward progress.
Unlike deadlock where threads are BLOCKED, in a livelock threads are
BUSY -- they keep changing state, retrying, yielding, but the work
never gets done.

    Classic analogy: two people in a narrow hallway

        Person A        Person B
        --------        --------
        steps left  --> steps left      (same direction -- still blocked)
        steps right --> steps right     (same direction -- still blocked)
        steps left  --> steps left      (forever...)

    Both are actively trying to be polite, but they mirror each
    other's movements and never get past.

    In code, this typically happens when threads detect a conflict and
    both respond identically:

        Thread A                        Thread B
        --------                        --------
        acquire(resource)               acquire(resource) FAILS
        detect conflict                 detect conflict
        release(resource)               release(resource)
        yield / retry                   yield / retry
        acquire(resource) FAILS         acquire(resource)
        detect conflict                 detect conflict
        ... (repeat forever) ...        ... (repeat forever) ...

    Key differences from deadlock:

        Deadlock                        Livelock
        --------                        --------
        Threads are BLOCKED             Threads are ACTIVE
        CPU usage is low (waiting)      CPU usage is HIGH (spinning)
        Easy to detect (stuck threads)  Hard to detect (threads look busy)
        Threads do nothing              Threads do useless work

    Fix: add randomized backoff. If both threads wait a RANDOM amount
    of time before retrying, they will eventually desynchronize and one
    will proceed. This is the same principle behind Ethernet's CSMA/CD
    collision resolution (exponential backoff).

    INTERVIEW: "What is the thundering herd problem?" → When many threads
    are waiting on the same event (e.g., a condition variable) and all are
    woken simultaneously via notify_all(), but only one can actually
    proceed. The rest waste CPU re-checking the condition and going back
    to sleep. Fix: use notify() to wake only one thread when only one
    can benefit, or use single-flight patterns for cache stampedes.

=============================================================================
2. PRIORITY INVERSION -- LOW PRIORITY BLOCKS HIGH PRIORITY
=============================================================================

Priority inversion occurs when a high-priority thread is effectively
blocked by a lower-priority thread -- not because the low-priority
thread is holding a resource (that alone is acceptable), but because
a MEDIUM-priority thread preempts the low-priority thread, preventing
it from releasing the resource.

    Three threads, three priorities:

        Thread-High   (priority 3)  -- needs lock L
        Thread-Med    (priority 2)  -- CPU-bound, no locks needed
        Thread-Low    (priority 1)  -- holds lock L

    Timeline:

        Time -->
        Thread-Low:   [===acquire(L)===][------preempted by Med------]
        Thread-Med:                     [============running=========]
        Thread-High:           [wait for L............................]

        1. Thread-Low acquires lock L and starts working.
        2. Thread-High wakes up, needs lock L, blocks waiting.
        3. Thread-Med wakes up. Since Med > Low priority, the scheduler
           preempts Thread-Low to run Thread-Med.
        4. Thread-Low cannot run, so it cannot release lock L.
        5. Thread-High (highest priority!) is stuck waiting for
           Thread-Low, which is stuck waiting for Thread-Med.

    Result: the MEDIUM-priority thread effectively blocks the
    HIGH-priority thread, inverting the priority hierarchy.

    THE MARS PATHFINDER INCIDENT (1997)
    ------------------------------------
    The Mars Pathfinder rover experienced repeated system resets on
    Mars caused by priority inversion. The scenario:

        - A LOW-priority meteorological data thread held a shared
          mutex for an IPC bus.
        - A HIGH-priority bus management thread needed the same mutex.
        - MEDIUM-priority communication threads would preempt the
          low-priority thread, preventing it from releasing the mutex.
        - The high-priority thread would miss its deadline, triggering
          the watchdog timer, which reset the entire system.

    The fix was to enable PRIORITY INHERITANCE in the VxWorks RTOS
    mutex, which had been available but was disabled. With priority
    inheritance, when Thread-High blocks on the mutex held by
    Thread-Low, Thread-Low's priority is temporarily boosted to
    match Thread-High, preventing Thread-Med from preempting it.

    FIX: Priority Inheritance Protocol
    -----------------------------------
        When a high-priority thread blocks on a lock held by a
        low-priority thread, the lock holder temporarily inherits
        the waiter's priority:

        Without inheritance:        With inheritance:
        Low holds lock              Low holds lock
        High blocks on lock         High blocks on lock
        Med preempts Low            Low boosted to High priority
        Low is stuck                Low runs, finishes, releases lock
        High is stuck               High acquires lock immediately

    Note: Python's threading module does not expose OS thread
    priorities, so we simulate priority via scheduling order in
    the demo.

    INTERVIEW: "What is priority inversion? Give a real example." →
    Priority inversion occurs when a high-priority thread is blocked
    waiting for a lock held by a low-priority thread, while a
    medium-priority thread preempts the low-priority thread, preventing
    it from releasing the lock. The classic example is the 1997 Mars
    Pathfinder rover, which experienced repeated system resets due to
    priority inversion. The fix is priority inheritance: temporarily
    boost the lock-holder's priority to match the highest-priority waiter.

=============================================================================
3. THUNDERING HERD -- MASS WAKEUP, ONLY ONE WINS
=============================================================================

The thundering herd problem occurs when many threads (or processes)
are all waiting on the same event. When the event fires, ALL of them
wake up simultaneously, but only ONE can actually proceed. The rest
do wasted work (re-check condition, find nothing to do, go back to
sleep).

    Scenario with notify_all():

        10 threads waiting on a Condition
        1 item produced
        notify_all() wakes ALL 10 threads
        Thread-1: checks condition --> True, takes the item
        Thread-2: checks condition --> False, goes back to sleep
        Thread-3: checks condition --> False, goes back to sleep
        ...
        Thread-10: checks condition --> False, goes back to sleep

        9 threads did useless work: acquire lock, check condition,
        release lock, go back to sleep. This is the "herd."

    Where this matters in practice:

        1. Web servers: N worker processes call accept() on the same
           socket. A connection arrives, all N wake up, only one gets
           the connection. Linux solved this with SO_REUSEPORT and
           EPOLLEXCLUSIVE.

        2. Cache stampede: a cached value expires, 1000 requests
           arrive simultaneously, all see the cache miss, all hit
           the database to regenerate the same value. Fix: use a
           single-flight / mutex pattern -- one thread regenerates
           while others wait.

        3. Condition variables: pthread_cond_broadcast() (Python's
           notify_all()) wakes everyone. Often notify() (wake one)
           is sufficient and avoids the herd.

    Fix: use notify() instead of notify_all() when only one waiter
    needs to proceed. Use notify_all() only when ALL waiters
    genuinely need to re-evaluate (e.g., shutdown signal).

=============================================================================
4. STARVATION -- PERPETUALLY DENIED ACCESS
=============================================================================

Starvation occurs when a thread is perpetually unable to access a
resource it needs, even though the resource periodically becomes
available. The thread is not deadlocked -- the system is making
progress -- but THIS particular thread never gets its turn.

    Common causes:

        1. Unfair locking: a lock always favors the thread that just
           released it (re-acquisition before other waiters).

        2. Priority-based scheduling: low-priority threads never run
           because high-priority threads always preempt them.

        3. Readers-writers problem: a steady stream of readers holds
           the read lock continuously. A writer waiting for exclusive
           access never gets it because new readers keep arriving
           before all current readers finish.

            Time -->
            Reader 1: [====reading====]
            Reader 2:     [====reading====]
            Reader 3:         [====reading====]
            Reader 4:             [====reading====]
            Writer:   [wait.......wait.......wait.......STARVED]

            Each reader overlaps with the next, so the read-lock
            is never fully released. The writer waits forever.

    Starvation vs Deadlock:

        Deadlock: NO thread makes progress. System is stuck.
        Starvation: SOME threads make progress. One or more do not.
                    The system appears healthy from outside.

    Fix: use FAIR scheduling policies. For readers-writers, once a
    writer is waiting, block new readers until the writer gets its
    turn. Python's threading.Lock is fair (FIFO) on most platforms,
    but readers-writers fairness must be implemented explicitly.

=============================================================================
5. COMPARISON TABLE
=============================================================================

    +-------------------+---------+---------+----------+------------------+
    | Property          |Deadlock |Livelock |Starvation|Thundering Herd   |
    +-------------------+---------+---------+----------+------------------+
    | Threads blocked?  | YES     | NO      | Partially| Briefly (waiting)|
    | Threads active?   | NO      | YES     | Some yes | YES (all wake)   |
    | Making progress?  | NO      | NO      | Some do  | 1 does, rest no  |
    | CPU wasted?       | NO      | YES     | NO       | YES (all check)  |
    | System appears    | Frozen  | Busy    | Working  | Working (spiky)  |
    +-------------------+---------+---------+----------+------------------+
    | Detection method  | Timeout | Monitor | Monitor  | Count wakeups vs |
    |                   | or wait | CPU but | specific | actual work done |
    |                   | graph   | no work | thread's |                  |
    |                   |         | done    | progress |                  |
    +-------------------+---------+---------+----------+------------------+
    | Resolution        | Lock    | Random  | Fair     | notify() instead |
    |                   | ordering| backoff | sched /  | of notify_all(), |
    |                   | or      |         | fair     | single-flight    |
    |                   | timeout |         | locks    | pattern          |
    +-------------------+---------+---------+----------+------------------+
"""

import threading
import time
import random


# =============================================================================
# DEMO 1: Livelock -- Two Threads Yielding Forever
# =============================================================================

def demo_livelock():
    """Demonstrate a livelock where two threads keep deferring to each other.

    Both threads hold a resource the other needs. Each detects the
    conflict and politely releases its resource, but they do so in
    lockstep, so neither ever completes. We cap iterations to prevent
    the demo from running forever.
    """
    print("=" * 60)
    print("DEMO 1: LIVELOCK -- Two Threads Yielding Forever")
    print("=" * 60)

    resource_a = threading.Lock()
    resource_b = threading.Lock()
    max_attempts = 8
    log = []

    def worker_1():
        for attempt in range(1, max_attempts + 1):
            resource_a.acquire()
            log.append(f"    Worker-1 attempt {attempt}: acquired resource_a")
            time.sleep(0.01)  # give Worker-2 time to grab resource_b

            if resource_b.acquire(timeout=0.02):
                # Success -- got both resources
                log.append(f"    Worker-1 attempt {attempt}: acquired resource_b -- SUCCESS!")
                resource_b.release()
                resource_a.release()
                return
            else:
                # Conflict detected -- "politely" release and retry
                log.append(f"    Worker-1 attempt {attempt}: cannot get resource_b, yielding resource_a")
                resource_a.release()
                # BUG: fixed sleep means both threads re-sync
                time.sleep(0.02)

        log.append("    Worker-1: gave up after max attempts (LIVELOCK)")

    def worker_2():
        for attempt in range(1, max_attempts + 1):
            resource_b.acquire()
            log.append(f"    Worker-2 attempt {attempt}: acquired resource_b")
            time.sleep(0.01)

            if resource_a.acquire(timeout=0.02):
                log.append(f"    Worker-2 attempt {attempt}: acquired resource_a -- SUCCESS!")
                resource_a.release()
                resource_b.release()
                return
            else:
                log.append(f"    Worker-2 attempt {attempt}: cannot get resource_a, yielding resource_b")
                resource_b.release()
                time.sleep(0.02)  # same fixed delay -- stays in lockstep

        log.append("    Worker-2: gave up after max attempts (LIVELOCK)")

    t1 = threading.Thread(target=worker_1, name="Worker-1")
    t2 = threading.Thread(target=worker_2, name="Worker-2")
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    for entry in log:
        print(entry)

    print()
    print("  KEY INSIGHT: Both threads are ACTIVE (not blocked), but neither")
    print("  completes because they keep yielding in lockstep.")
    print("  Fix: add RANDOMIZED backoff so they desynchronize.\n")


# =============================================================================
# DEMO 2: Livelock Fixed with Randomized Backoff
# =============================================================================

def demo_livelock_fixed():
    """Fix the livelock by introducing randomized backoff.

    Instead of a fixed sleep, each thread sleeps a random amount. This
    breaks the lockstep synchronization, letting one thread proceed.
    """
    print("=" * 60)
    print("DEMO 2: LIVELOCK FIXED -- Randomized Backoff")
    print("=" * 60)

    resource_a = threading.Lock()
    resource_b = threading.Lock()
    max_attempts = 10
    results = {"Worker-1": None, "Worker-2": None}

    def worker_1():
        for attempt in range(1, max_attempts + 1):
            resource_a.acquire()
            time.sleep(0.005)
            if resource_b.acquire(timeout=0.02):
                print(f"    Worker-1: SUCCESS on attempt {attempt}")
                time.sleep(0.01)  # do work
                resource_b.release()
                resource_a.release()
                results["Worker-1"] = attempt
                return
            else:
                resource_a.release()
                backoff = random.uniform(0.005, 0.05)  # RANDOM backoff
                print(f"    Worker-1: attempt {attempt} failed, backoff {backoff:.3f}s")
                time.sleep(backoff)
        results["Worker-1"] = -1

    def worker_2():
        for attempt in range(1, max_attempts + 1):
            resource_b.acquire()
            time.sleep(0.005)
            if resource_a.acquire(timeout=0.02):
                print(f"    Worker-2: SUCCESS on attempt {attempt}")
                time.sleep(0.01)
                resource_a.release()
                resource_b.release()
                results["Worker-2"] = attempt
                return
            else:
                resource_b.release()
                backoff = random.uniform(0.005, 0.05)  # RANDOM backoff
                print(f"    Worker-2: attempt {attempt} failed, backoff {backoff:.3f}s")
                time.sleep(backoff)
        results["Worker-2"] = -1

    t1 = threading.Thread(target=worker_1)
    t2 = threading.Thread(target=worker_2)
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    print(f"\n  Results: {results}")
    print("  Both threads eventually completed thanks to randomized backoff.\n")


# =============================================================================
# DEMO 3: Priority Inversion
# =============================================================================

def demo_priority_inversion():
    """Simulate priority inversion with three threads.

    Python does not expose OS thread priorities, so we simulate the
    effect using events and explicit scheduling control:
      - Thread-Low acquires a lock and starts working slowly.
      - Thread-High wakes up and blocks waiting for the lock.
      - Thread-Med runs CPU-bound work, "preempting" Thread-Low
        by holding the GIL (simulated via a barrier + sleep pattern).

    We show that Thread-High (the most important thread) finishes
    LAST because Thread-Med delays Thread-Low's lock release.
    """
    print("=" * 60)
    print("DEMO 3: PRIORITY INVERSION")
    print("=" * 60)

    shared_lock = threading.Lock()
    finish_order = []
    finish_lock = threading.Lock()

    # Events to control scheduling order
    low_has_lock = threading.Event()
    med_started = threading.Event()

    def record_finish(name):
        with finish_lock:
            finish_order.append(name)
            print(f"    {name} finished (position {len(finish_order)})")

    def thread_low():
        """Low priority: acquires lock, does slow work."""
        shared_lock.acquire()
        print("    Thread-Low:  acquired shared_lock")
        low_has_lock.set()

        # Wait for medium to "preempt" us
        med_started.wait(timeout=2)
        # Simulate being delayed by medium-priority preemption
        time.sleep(0.15)  # slow because we're being preempted

        print("    Thread-Low:  releasing shared_lock")
        shared_lock.release()
        record_finish("Thread-Low")

    def thread_med():
        """Medium priority: CPU-bound, no lock needed."""
        low_has_lock.wait(timeout=2)
        time.sleep(0.01)  # small delay so high starts waiting first
        med_started.set()
        print("    Thread-Med:  running CPU-bound work (preempts Low)")
        # This work delays Thread-Low from releasing the lock
        time.sleep(0.1)
        print("    Thread-Med:  CPU-bound work complete")
        record_finish("Thread-Med")

    def thread_high():
        """High priority: needs the lock urgently."""
        low_has_lock.wait(timeout=2)
        print("    Thread-High: needs shared_lock -- BLOCKED!")
        start = time.monotonic()
        shared_lock.acquire()
        wait_time = time.monotonic() - start
        print(f"    Thread-High: acquired shared_lock after {wait_time:.3f}s")
        shared_lock.release()
        record_finish("Thread-High")

    t_low = threading.Thread(target=thread_low, name="Low")
    t_med = threading.Thread(target=thread_med, name="Med")
    t_high = threading.Thread(target=thread_high, name="High")

    t_low.start()
    t_high.start()
    t_med.start()

    t_low.join(timeout=5)
    t_med.join(timeout=5)
    t_high.join(timeout=5)

    print(f"\n  Finish order: {finish_order}")
    print("  EXPECTED: High should finish first (highest priority)")
    print("  ACTUAL:   High finishes last! Medium effectively blocked High")
    print("            by preempting Low, which held the lock High needed.")
    print()
    print("  FIX: Priority Inheritance -- boost Low to High's priority")
    print("  while Low holds a lock High is waiting for. This prevents")
    print("  Medium from preempting Low, so Low finishes quickly and")
    print("  releases the lock for High.\n")


# =============================================================================
# DEMO 4: Thundering Herd -- notify_all() vs notify()
# =============================================================================

def demo_thundering_herd():
    """Demonstrate the thundering herd with notify_all() vs notify().

    A producer adds one item. Using notify_all(), all waiting consumers
    wake up, but only one gets the item. We count how many "spurious"
    wakeups occur (wakeup without getting work).
    """
    print("=" * 60)
    print("DEMO 4: THUNDERING HERD -- notify_all() vs notify()")
    print("=" * 60)

    # --- Part A: Using notify_all() (thundering herd) ---
    print("\n  Part A: Using notify_all() (thundering herd)\n")

    queue_a = []
    cond_a = threading.Condition()
    stats_a = {"wakeups": 0, "useful_wakeups": 0}
    stats_lock_a = threading.Lock()
    num_consumers = 8

    def consumer_herd(consumer_id):
        with cond_a:
            cond_a.wait()   # NO while-loop: count every wakeup from notify_all
        # Count this wakeup (outside the Condition lock)
        with stats_lock_a:
            stats_a["wakeups"] += 1
        # Try to get an item
        with cond_a:
            if queue_a:
                item = queue_a.pop(0)
                with stats_lock_a:
                    stats_a["useful_wakeups"] += 1
                print(f"    Consumer-{consumer_id}: got item '{item}'")
            else:
                print(f"    Consumer-{consumer_id}: woke up but queue empty (WASTED)")

    consumers = []
    for i in range(num_consumers):
        t = threading.Thread(target=consumer_herd, args=(i,))
        consumers.append(t)
        t.start()

    time.sleep(0.1)  # let all consumers enter cond.wait()

    # Produce ONE item and wake ALL consumers
    with cond_a:
        queue_a.append("task-1")
        print(f"    Producer: added 1 item, calling notify_all() on {num_consumers} waiters")
        cond_a.notify_all()

    for t in consumers:
        t.join(timeout=3)

    print(f"\n    Results: {stats_a['wakeups']} total wakeups, "
          f"{stats_a['useful_wakeups']} useful, "
          f"{stats_a['wakeups'] - stats_a['useful_wakeups']} wasted")

    # --- Part B: Using notify() (efficient) ---
    print("\n  Part B: Using notify() (efficient -- wake only one)\n")

    queue_b = []
    cond_b = threading.Condition()
    stats_b = {"wakeups": 0, "useful_wakeups": 0}
    stats_lock_b = threading.Lock()
    done_event = threading.Event()

    def consumer_efficient(consumer_id):
        with cond_b:
            while not queue_b and not done_event.is_set():
                cond_b.wait(timeout=1)
            with stats_lock_b:
                stats_b["wakeups"] += 1
            if queue_b:
                item = queue_b.pop(0)
                with stats_lock_b:
                    stats_b["useful_wakeups"] += 1
                print(f"    Consumer-{consumer_id}: got item '{item}'")

    consumers_b = []
    for i in range(num_consumers):
        t = threading.Thread(target=consumer_efficient, args=(i,))
        consumers_b.append(t)
        t.start()

    time.sleep(0.05)

    # Produce ONE item and wake only ONE consumer
    with cond_b:
        queue_b.append("task-1")
        print(f"    Producer: added 1 item, calling notify() (wake 1 of {num_consumers})")
        cond_b.notify()  # wake exactly one

    time.sleep(0.2)
    done_event.set()
    with cond_b:
        cond_b.notify_all()  # wake remaining so they can exit

    for t in consumers_b:
        t.join(timeout=3)

    print(f"\n    Results: {stats_b['useful_wakeups']} useful wakeup(s), "
          f"no thundering herd")
    print(f"\n  COMPARISON: notify_all() caused {stats_a['wakeups']} wakeups for 1 item.")
    print(f"             notify()     caused {stats_b['useful_wakeups']} useful wakeup(s).")
    print("  Use notify() when only one waiter can benefit from the event.\n")


# =============================================================================
# DEMO 5: Starvation -- Writer Starved by Continuous Readers
# =============================================================================

def demo_starvation():
    """Show writer starvation in a readers-writers scenario.

    A steady stream of readers keeps acquiring the read lock. A writer
    waits for exclusive access but never gets it because new readers
    keep arriving before all current readers finish.

    We use a timeout so the demo terminates.
    """
    print("=" * 60)
    print("DEMO 5: STARVATION -- Writer Starved by Readers")
    print("=" * 60)

    reader_count = 0
    reader_count_lock = threading.Lock()
    resource_lock = threading.Lock()
    writer_got_access = threading.Event()
    stop_readers = threading.Event()

    reads_completed = {"count": 0}
    writer_result = {"waited": 0.0, "got_access": False}

    def reader(reader_id):
        """Acquire read access. Multiple readers can read simultaneously."""
        while not stop_readers.is_set():
            nonlocal reader_count
            with reader_count_lock:
                reader_count += 1
                if reader_count == 1:
                    # First reader locks out the writer
                    resource_lock.acquire()

            # Read (simulate work) -- long enough to overlap with other readers
            time.sleep(random.uniform(0.01, 0.03))
            reads_completed["count"] += 1

            with reader_count_lock:
                reader_count -= 1
                if reader_count == 0:
                    resource_lock.release()

            # No gap -- immediately re-read to maintain continuous read-lock

    def writer():
        """Try to acquire exclusive write access."""
        time.sleep(0.02)  # let readers start first
        print("    Writer: requesting exclusive access...")
        start = time.monotonic()

        got_it = resource_lock.acquire(timeout=1.0)
        wait_time = time.monotonic() - start

        writer_result["waited"] = wait_time
        if got_it:
            print(f"    Writer: acquired lock after {wait_time:.3f}s")
            writer_result["got_access"] = True
            resource_lock.release()
            writer_got_access.set()
        else:
            print(f"    Writer: TIMED OUT after {wait_time:.3f}s -- STARVED!")
            writer_result["got_access"] = False

    # Start 6 continuous readers -- enough to keep the read-lock held
    reader_threads = []
    for i in range(6):
        t = threading.Thread(target=reader, args=(i,), daemon=True)
        reader_threads.append(t)
        t.start()

    # Start the writer (will be starved)
    writer_thread = threading.Thread(target=writer)
    writer_thread.start()
    writer_thread.join(timeout=3)

    # Stop readers
    stop_readers.set()
    time.sleep(0.05)

    print(f"\n    Reads completed while writer waited: {reads_completed['count']}")
    print(f"    Writer got access: {writer_result['got_access']}")
    if not writer_result['got_access']:
        print("    The writer was STARVED -- readers kept re-acquiring the lock.")
    print()
    print("  FIX: Once a writer is waiting, block NEW readers from acquiring.")
    print("  This is a 'write-preferring' or 'fair' readers-writers lock.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 10: CONCURRENCY FAILURE MODES BEYOND DEADLOCK")
    print("=" * 60 + "\n")

    demo_livelock()
    demo_livelock_fixed()
    demo_priority_inversion()
    demo_thundering_herd()
    demo_starvation()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. LIVELOCK: Threads are active but making no progress. They keep
       responding to each other in lockstep. Fix: randomized backoff.

    2. PRIORITY INVERSION: A medium-priority thread preempts a
       low-priority thread that holds a lock needed by a high-priority
       thread. The Mars Pathfinder (1997) is the classic example.
       Fix: priority inheritance protocol.

    3. THUNDERING HERD: notify_all() wakes N threads but only 1 can
       proceed. The other N-1 do wasted work. Fix: use notify() when
       only one waiter benefits. For cache stampede, use single-flight.

    4. STARVATION: A thread is perpetually denied access. Common in
       readers-writers when continuous readers block a waiting writer.
       Fix: fair scheduling -- block new readers once a writer waits.

    5. These failure modes are HARDER to detect than deadlock because
       threads appear to be running normally. Monitor throughput per
       thread, not just overall system activity.

    Next up: Classic concurrency problems and patterns.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Glenn Reeves (JPL) — 'What Really Happened on Mars' — the Mars Pathfinder
#   priority-inversion bug and its fix —
#   https://www.cs.cornell.edu/courses/cs614/1999sp/papers/pathfinder.html
# - Allen Downey — 'The Little Book of Semaphores' — starvation and fairness
#   in classic synchronization problems —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# =============================================================================
