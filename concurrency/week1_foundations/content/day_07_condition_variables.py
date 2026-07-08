"""
Day 7: Condition Variables
===========================

Topics Covered:
    1. What is a Condition Variable?
    2. wait() -- atomically release lock and sleep
    3. notify() vs notify_all()
    4. The "while" pattern -- why you must use while, not if (spurious wakeups)
    5. Condition variable with custom lock
    6. Common pattern: producer signals, consumer waits
    7. The Monitor pattern (mutex + condition variables as a unit)
    8. Convoy effect (lock-based performance degradation)

=============================================================================
1. WHAT IS A CONDITION VARIABLE?
=============================================================================

    Think of a condition variable like a doctor's waiting room:
      - You CHECK IN (acquire the lock) and tell the nurse you're waiting.
      - You SIT DOWN (call wait() -- this releases the lock and blocks you).
      - When the doctor is ready, the nurse CALLS YOUR NAME (notify()).
      - You STAND UP (re-acquire the lock) and enter the exam room.
      - The key insight: sitting down (wait) and releasing your spot at the
        desk (releasing the lock) happen ATOMICALLY -- no one can sneak in
        between those two steps.

    A Condition wraps a lock and lets threads WAIT until a predicate becomes
    true, rather than busy-looping. It always owns an underlying lock
    (RLock by default). You must hold the lock before calling wait/notify.

    cv = threading.Condition()
    with cv:              # acquires the underlying lock
        cv.wait()         # releases lock, sleeps, re-acquires on wakeup
        cv.notify()       # wakes one waiting thread
        cv.notify_all()   # wakes ALL waiting threads

=============================================================================
2. wait() -- ATOMICALLY RELEASE LOCK AND SLEEP
=============================================================================

    cv.wait() atomically: (1) releases the lock, (2) sleeps, (3) on wakeup
    re-acquires the lock before returning. If release and sleep were separate,
    a notify could slip between them and the signal would be lost.

    wait(timeout=N) returns True if notified, False on timeout.

=============================================================================
3. notify() vs notify_all()
=============================================================================

    notify(n=1)  -- wake at most n waiters. Use for single-consumer patterns.
    notify_all() -- wake ALL waiters. Use for broadcasts / shutdown signals.

=============================================================================
4. THE "while" PATTERN -- SPURIOUS WAKEUPS
=============================================================================

    WRONG:  if not ready:  cv.wait()      # checks only once
    RIGHT:  while not ready:  cv.wait()   # re-checks after every wakeup

    Why? Spurious wakeups (OS wakes without notify), stolen wakeups (another
    thread consumed the data first), or multiple predicates on one CV.

=============================================================================
5. CONDITION VARIABLE WITH CUSTOM LOCK
=============================================================================

    lock = threading.Lock()
    cv = threading.Condition(lock)      # shares lock with other sections

=============================================================================
6. COMMON PATTERN: PRODUCER SIGNALS, CONSUMER WAITS
=============================================================================

    Producer                      Consumer
    with cv:                      with cv:
        buffer.append(item)           while not buffer:
        cv.notify()                       cv.wait()
                                      item = buffer.pop(0)

    Wait/Notify flow:

        Producer             Condition Variable              Consumer
        --------             ------------------              --------
                                                        acquire lock
                                                        while not ready:
                                                            cv.wait()
                                                            | (release lock, sleep)
        acquire lock                                        |
        buffer.append(item)                                 |
        cv.notify() ---------- wakeup signal ---------> re-acquire lock
        release lock                                    item = buffer.pop(0)
                                                        release lock
=============================================================================
7. THE MONITOR PATTERN
=============================================================================

    A MONITOR is an object (or class) that bundles:
      - Private shared state (data)
      - A mutex (lock)
      - One or more condition variables

    Crucially, EVERY method on the monitor acquires the lock on entry
    and releases it on exit. Callers never see or touch the lock.

    This is the dominant concurrency abstraction in Java (every object
    is a monitor via synchronized/wait/notify) and the pattern behind
    Python's queue.Queue, threading.Event, and threading.Barrier.

        class BoundedBuffer:           <-- This IS a monitor
            def __init__(self, cap):
                self._lock = Lock()
                self._not_full = Condition(self._lock)
                self._not_empty = Condition(self._lock)
                self._buf = []
                self._cap = cap

            def put(self, item):       <-- auto-locks
                with self._not_full:
                    while len(self._buf) >= self._cap:
                        self._not_full.wait()
                    self._buf.append(item)
                    self._not_empty.notify()

            def get(self):             <-- auto-locks
                with self._not_empty:
                    while not self._buf:
                        self._not_empty.wait()
                    item = self._buf.pop(0)
                    self._not_full.notify()
                    return item

    INTERVIEW: "What is a monitor?" → A thread-safe object that
    encapsulates data + lock + condition variable(s) so that callers
    never manage synchronization themselves.

=============================================================================
8. CONVOY EFFECT
=============================================================================

    When many threads compete for a single lock and the critical section
    is non-trivial, a CONVOY forms:

        Thread A acquires lock → runs critical section (long)
        Threads B, C, D, E all arrive → BLOCKED on lock
        A releases → OS wakes ONE (say B) → B runs → C, D, E still blocked
        B releases → OS wakes C → and so on, one at a time

    The result is near-SERIAL execution despite having many cores:

        Time →  [A holds lock][B holds lock][C holds lock][D holds lock]
                  ^^^^^^^^^^^  ^^^^^^^^^^^  ^^^^^^^^^^^  ^^^^^^^^^^^
                  Others: ALL blocked       Others: ALL blocked

    The convoy effect is worse than coarse-grained locking because each
    unlock-relock cycle involves an OS context switch (1-10 μs each).

    Fixes:
      1. Shorten the critical section (move work outside the lock)
      2. Use lock striping (different keys → different locks)
      3. Use reader-writer locks (many concurrent readers)
      4. Use lock-free data structures (no lock at all)
      5. Use batching (accumulate work, lock once)

    INTERVIEW: "What is the convoy effect?" → When threads line up
    waiting for a single lock, effectively serializing despite parallelism.
    Fix by reducing lock granularity or eliminating the lock.
"""

import threading
import time


# =============================================================================
# DEMO 1: Basic Condition Variable
# =============================================================================

def demo_basic_condition():
    """One thread waits for a condition, another thread signals it."""
    print("=" * 60)
    print("DEMO: BASIC CONDITION VARIABLE")
    print("=" * 60)

    cv = threading.Condition()
    ready = [False]  # mutable container so inner functions can modify

    def waiter():
        print("    [Waiter]   Acquiring lock and waiting...")
        with cv:
            while not ready[0]:
                cv.wait()
            print("    [Waiter]   Woke up! ready is True. Proceeding.")

    def notifier():
        time.sleep(0.3)
        print("    [Notifier] Preparing data...")
        time.sleep(0.2)
        with cv:
            ready[0] = True
            print("    [Notifier] Data ready. Calling notify().")
            cv.notify()

    t_wait = threading.Thread(target=waiter, name="Waiter")
    t_notify = threading.Thread(target=notifier, name="Notifier")

    t_wait.start()
    t_notify.start()

    t_wait.join()
    t_notify.join()

    print("    Both threads finished.\n")


# =============================================================================
# DEMO 2: Simple Producer-Consumer with Condition
# =============================================================================

def demo_producer_consumer_simple():
    """Single producer, single consumer communicating via Condition."""
    print("=" * 60)
    print("DEMO: PRODUCER-CONSUMER WITH CONDITION")
    print("=" * 60)

    cv = threading.Condition()
    buffer = []
    DONE = object()  # sentinel value to signal completion

    def producer():
        items = ["apple", "banana", "cherry", "date"]
        for item in items:
            time.sleep(0.1)
            with cv:
                buffer.append(item)
                print(f"    [Producer] Put: {item:10s}  (buffer size: {len(buffer)})")
                cv.notify()
        # Signal completion
        with cv:
            buffer.append(DONE)
            cv.notify()

    def consumer():
        while True:
            with cv:
                while not buffer:
                    cv.wait()
                item = buffer.pop(0)
            if item is DONE:
                print("    [Consumer] Received DONE sentinel. Exiting.")
                break
            print(f"    [Consumer] Got: {item}")

    t_prod = threading.Thread(target=producer, name="Producer")
    t_cons = threading.Thread(target=consumer, name="Consumer")

    t_cons.start()
    t_prod.start()

    t_prod.join()
    t_cons.join()

    print("    Producer-consumer finished.\n")


# =============================================================================
# DEMO 3: Why while, Not if (Spurious Wakeup Protection)
# =============================================================================

def demo_why_while_not_if():
    """Two consumers compete for one item. 'while' is safe; 'if' is not."""
    print("=" * 60)
    print("DEMO: WHY while, NOT if")
    print("=" * 60)

    cv = threading.Condition()
    buffer = []
    log = []

    def safe_consumer(name):
        """Uses while -- correct."""
        with cv:
            while not buffer:
                log.append(f"    [{name}] waiting (while loop)...")
                cv.wait()
                log.append(f"    [{name}] woke up, re-checking condition")
            if buffer:
                log.append(f"    [{name}] consumed: {buffer.pop(0)}")
            else:
                log.append(f"    [{name}] buffer empty -- while saved us!")

    def unsafe_consumer_simulated(name):
        """Simulates 'if' behavior by breaking after first wakeup."""
        with cv:
            while not buffer:
                log.append(f"    [{name}] waiting (if-style)...")
                cv.wait()
                log.append(f"    [{name}] woke up, NO re-check (if bug)")
                if not buffer:
                    log.append(f"    [{name}] BUG: buffer empty after wakeup!")
                break  # simulate 'if' -- no re-check
            if buffer:
                log.append(f"    [{name}] consumed: {buffer.pop(0)}")
            else:
                log.append(f"    [{name}] ERROR: no item! (the 'if' bug)")

    t1 = threading.Thread(target=safe_consumer, args=("Safe-A",))
    t2 = threading.Thread(target=unsafe_consumer_simulated,
                          args=("Unsafe-B",))
    t1.start()
    t2.start()
    time.sleep(0.2)

    with cv:
        buffer.append("only-one-item")
        log.append("    [Producer] Put one item, calling notify_all()")
        cv.notify_all()

    t1.join()
    t2.join()

    for entry in log:
        print(entry)
    print("\n    Lesson: 'while' re-checks after wakeup; 'if' does not.\n")


# =============================================================================
# DEMO 4: notify() vs notify_all()
# =============================================================================

def demo_notify_vs_notify_all():
    """Show the difference between notify (one waiter) and notify_all."""
    print("=" * 60)
    print("DEMO: notify() vs notify_all()")
    print("=" * 60)

    # -- Part A: notify() wakes exactly one thread ---
    print("\n  --- Part A: notify() wakes ONE thread ---")

    cv = threading.Condition()
    woken = []

    def waiter_a(name):
        with cv:
            cv.wait()
            woken.append(name)
            print(f"    [{name}] woke up")

    threads = [threading.Thread(target=waiter_a, args=(f"W-{i}",))
               for i in range(3)]
    for t in threads:
        t.start()

    time.sleep(0.2)  # let all threads enter wait()

    with cv:
        print("    [Main] Calling notify() -- only one should wake")
        cv.notify()

    time.sleep(0.3)
    print(f"    Threads woken: {woken}")

    # Clean up remaining waiters so they don't hang
    with cv:
        cv.notify_all()
    for t in threads:
        t.join()

    # -- Part B: notify_all() wakes all threads ---
    print("\n  --- Part B: notify_all() wakes ALL threads ---")

    cv2 = threading.Condition()
    woken2 = []

    def waiter_b(name):
        with cv2:
            cv2.wait()
            woken2.append(name)
            print(f"    [{name}] woke up")

    threads2 = [threading.Thread(target=waiter_b, args=(f"W-{i}",))
                for i in range(3)]
    for t in threads2:
        t.start()

    time.sleep(0.2)

    with cv2:
        print("    [Main] Calling notify_all() -- all should wake")
        cv2.notify_all()

    for t in threads2:
        t.join()

    print(f"    Threads woken: {woken2}\n")


# =============================================================================
# DEMO 5: Monitor Pattern (BoundedBuffer)
# =============================================================================

def demo_monitor_pattern():
    """Demonstrate the Monitor pattern: data + lock + condition variables
    encapsulated in one object. Callers never see the lock."""
    print("=" * 60)
    print("DEMO: MONITOR PATTERN (BOUNDED BUFFER)")
    print("=" * 60)

    class BoundedBuffer:
        def __init__(self, capacity):
            self._lock = threading.Lock()
            self._not_full = threading.Condition(self._lock)
            self._not_empty = threading.Condition(self._lock)
            self._buf = []
            self._capacity = capacity

        def put(self, item):
            with self._not_full:
                while len(self._buf) >= self._capacity:
                    self._not_full.wait()
                self._buf.append(item)
                self._not_empty.notify()

        def get(self):
            with self._not_empty:
                while not self._buf:
                    self._not_empty.wait()
                item = self._buf.pop(0)
                self._not_full.notify()
                return item

    buf = BoundedBuffer(capacity=3)
    produced = []
    consumed = []

    def producer():
        for i in range(8):
            buf.put(i)
            produced.append(i)
            time.sleep(0.01)

    def consumer():
        for _ in range(8):
            item = buf.get()
            consumed.append(item)

    t1 = threading.Thread(target=producer)
    t2 = threading.Thread(target=consumer)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print(f"\n  Produced: {produced}")
    print(f"  Consumed: {consumed}")
    print(f"  Match: {sorted(consumed) == sorted(produced)}")
    print(f"\n  The BoundedBuffer IS a monitor: callers just call put/get.")
    print(f"  No one outside the class touches the lock or condition.\n")


# =============================================================================
# DEMO 6: Convoy Effect
# =============================================================================

def demo_convoy_effect():
    """Show how a single hot lock serializes threads (convoy effect)."""
    print("=" * 60)
    print("DEMO: CONVOY EFFECT")
    print("=" * 60)

    lock = threading.Lock()
    counter = [0]
    N_THREADS = 4
    OPS = 5000

    def work_with_lock():
        for _ in range(OPS):
            with lock:
                counter[0] += 1
                for _ in range(10):  # simulate work inside lock
                    pass

    def work_no_lock():
        local = 0
        for _ in range(OPS):
            local += 1
            for _ in range(10):
                pass
        return local

    # Convoy: all threads fight for one lock
    counter[0] = 0
    start = time.perf_counter()
    threads = [threading.Thread(target=work_with_lock) for _ in range(N_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    convoy_time = time.perf_counter() - start

    # No convoy: thread-local work, aggregate at end
    start = time.perf_counter()
    threads = [threading.Thread(target=work_no_lock) for _ in range(N_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    no_convoy_time = time.perf_counter() - start

    print(f"\n  {N_THREADS} threads × {OPS} ops each:")
    print(f"    With single lock (convoy):  {convoy_time:.4f}s")
    print(f"    Thread-local + aggregate:   {no_convoy_time:.4f}s")
    print(f"    Convoy slowdown:            {convoy_time/max(no_convoy_time,1e-9):.1f}×")
    print(f"\n  Fix: shorten critical sections, lock-stripe, or use atomics.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 7: CONDITION VARIABLES")
    print("=" * 60 + "\n")

    demo_basic_condition()
    demo_producer_consumer_simple()
    demo_why_while_not_if()
    demo_notify_vs_notify_all()
    demo_monitor_pattern()
    demo_convoy_effect()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Condition = Lock + wait/notify. You MUST hold the lock
       before calling wait(), notify(), or notify_all().

    2. wait() atomically releases the lock and sleeps. On wakeup
       it re-acquires the lock before returning.

    3. ALWAYS use 'while not condition' -- never 'if'. Spurious
       and stolen wakeups WILL happen in real programs.

    4. notify() wakes one thread -- use for single consumer.
       notify_all() wakes all -- use for broadcasts/shutdown.

    5. You can pass a custom Lock to Condition(lock) when you
       need the same lock across multiple CVs or critical sections.

    6. The producer-consumer pattern is the canonical use case:
       producer appends + notify, consumer while-waits + pops.

    7. A MONITOR bundles data + lock + condition variables into one
       object. Callers never see the lock. Python's queue.Queue, Java's
       synchronized, and Go's sync.Cond are all monitors.

    8. The CONVOY EFFECT: threads line up on a hot lock, running
       nearly serially despite having multiple cores. Fix by
       shortening critical sections, lock-striping, or going lock-free.

    Tomorrow: Events and Barriers.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Condition objects — wait/notify/notify_all and the
#   predicate-in-a-while-loop pattern —
#   https://docs.python.org/3/library/threading.html#condition-objects
# - Allen Downey — 'The Little Book of Semaphores' — signaling, rendezvous,
#   and why you re-check the condition —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# =============================================================================
