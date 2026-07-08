"""
Day 9: Deadlocks — Detection, Prevention, and Avoidance
=========================================================

Topics Covered:
    1. Deadlock recap — the 4 Coffman conditions revisited
    2. Deadlock prevention strategies (break each condition)
    3. Lock ordering — most practical prevention
    4. Timeout-based detection (try_lock with timeout)
    5. Deadlock avoidance — Banker's algorithm concept
    6. Real-world deadlock debugging tips

=============================================================================
1. DEADLOCK RECAP — THE 4 COFFMAN CONDITIONS REVISITED
=============================================================================

All four Coffman conditions must hold simultaneously for deadlock:

    1. Mutual Exclusion   — at least one resource is non-shareable
    2. Hold and Wait      — a thread holds one lock while waiting for another
    3. No Preemption      — locks cannot be forcibly taken from a thread
    4. Circular Wait      — a cycle exists in the wait-for graph

    Circular wait — the classic two-lock scenario:

        Thread A                    Thread B
        ────────                    ────────
        acquire(lock_1)  OK         acquire(lock_2)  OK
              │                           │
              ▼                           ▼
        acquire(lock_2)  BLOCKED    acquire(lock_1)  BLOCKED
              │                           │
              └───── waiting for ─────────┘
              │                           │
              └────── held by ◄───────────┘

        Both threads are stuck forever — neither can proceed.

    INTERVIEW: "What are the four conditions for deadlock?" → The four
    Coffman conditions are: (1) Mutual Exclusion -- a resource is held
    exclusively, (2) Hold and Wait -- a thread holds resources while
    waiting for more, (3) No Preemption -- resources cannot be forcibly
    taken, (4) Circular Wait -- a cycle exists in the wait-for graph.
    ALL four must hold simultaneously for deadlock to occur.

    INTERVIEW: "How do you prevent deadlock?" → The most practical
    strategy is to break Circular Wait by imposing a global ordering on
    lock acquisition (e.g., always acquire locks in ascending order of
    ID). This makes cycles impossible. Other approaches: use timeout-based
    acquisition to break No Preemption, or request all locks atomically
    to break Hold and Wait.

=============================================================================
2. DEADLOCK PREVENTION STRATEGIES (BREAK EACH CONDITION)
=============================================================================

    Break Mutual Exclusion:
      - Use lock-free data structures or read-write locks for concurrent reads.

    Break Hold and Wait:
      - Require threads to request ALL locks at once, atomically.
      - Downside: reduces concurrency, threads may hold locks longer.

    Break No Preemption:
      - If a thread cannot get a lock, release everything and retry.
      - This is what timeout-based acquisition achieves.

    Break Circular Wait:
      - Impose a global ordering on locks. Always acquire in that order.
      - MOST PRACTICAL and widely-used prevention strategy.

=============================================================================
3. LOCK ORDERING — MOST PRACTICAL PREVENTION
=============================================================================

    Assign a rank to every lock (by id() or logical name). All threads
    acquire locks in ascending order of rank.

    Why it works: if every thread acquires lock_A before lock_B, no thread
    can hold lock_B while waiting for lock_A — the cycle cannot form.

        def acquire_ordered(*locks):
            for lock in sorted(locks, key=id):
                lock.acquire()

=============================================================================
4. TIMEOUT-BASED DETECTION (TRY_LOCK WITH TIMEOUT)
=============================================================================

    lock.acquire(timeout=N)  returns True if acquired, False if timed out.

        if not lock.acquire(timeout=2):
            # Possible deadlock — back off, release held locks, retry.

    Breaks "No Preemption." Simple but the timeout value is a guess:
    too short = false positives, too long = slow detection.

=============================================================================
5. DEADLOCK AVOIDANCE — BANKER'S ALGORITHM CONCEPT
=============================================================================

    Banker's algorithm (Dijkstra, 1965): before granting a lock, check
    whether doing so leaves the system in a "safe state" where all
    threads can still eventually finish. If not, make the requester wait.

    Used in DB transaction managers and OS resource allocators.
    Rarely used in application-level Python (too much overhead).

=============================================================================
6. REAL-WORLD DEADLOCK DEBUGGING TIPS
=============================================================================

    1. Reproduce: use time.sleep() to force interleaving, reduce to 2 threads.
    2. Thread dumps: faulthandler.enable(), then Ctrl+\\ for stack traces.
    3. Logging: log every acquire/release with thread name + lock id.
    4. Tools: sys._current_frames() to inspect stacks at runtime.
    5. Design: minimize locks, minimize locked regions, never call unknown
       code while holding a lock, document lock ordering.
"""

import threading
import time
import contextlib


# =============================================================================
# DEMO 1: Intentionally Create a Deadlock (with timeout detection)
# =============================================================================

def demo_create_deadlock():
    """Demonstrate a deadlock between two threads.

    Both threads try to acquire the same two locks but in opposite order.
    We use a timeout so the demo does not hang forever.
    """
    print("=" * 60)
    print("DEMO: CREATING A DEADLOCK (with timeout detection)")
    print("=" * 60)

    lock_a = threading.Lock()
    lock_b = threading.Lock()
    deadlock_detected = threading.Event()

    def thread_1():
        lock_a.acquire()
        print("    Thread-1: acquired lock_a")
        time.sleep(0.1)  # ensure Thread-2 grabs lock_b
        print("    Thread-1: waiting for lock_b...")
        got_it = lock_b.acquire(timeout=2)
        if not got_it:
            print("    Thread-1: TIMEOUT — deadlock detected!")
            deadlock_detected.set()
            lock_a.release()
            return
        print("    Thread-1: acquired lock_b (no deadlock)")
        lock_b.release()
        lock_a.release()

    def thread_2():
        lock_b.acquire()
        print("    Thread-2: acquired lock_b")
        time.sleep(0.1)  # ensure Thread-1 grabs lock_a
        print("    Thread-2: waiting for lock_a...")
        got_it = lock_a.acquire(timeout=2)
        if not got_it:
            print("    Thread-2: TIMEOUT — deadlock detected!")
            deadlock_detected.set()
            lock_b.release()
            return
        print("    Thread-2: acquired lock_a (no deadlock)")
        lock_a.release()
        lock_b.release()

    t1 = threading.Thread(target=thread_1, name="Thread-1")
    t2 = threading.Thread(target=thread_2, name="Thread-2")
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    if deadlock_detected.is_set():
        print("  Result: deadlock was detected via timeout.\n")
    else:
        print("  Result: no deadlock occurred (lucky scheduling).\n")


# =============================================================================
# DEMO 2: Fix Deadlock with Lock Ordering
# =============================================================================

def demo_fix_with_lock_ordering():
    """Prevent deadlock by always acquiring locks in a consistent order.

    Both threads acquire lock_a first, then lock_b — no cycle is possible.
    """
    print("=" * 60)
    print("DEMO: FIX WITH LOCK ORDERING")
    print("=" * 60)

    lock_a = threading.Lock()
    lock_b = threading.Lock()

    def acquire_in_order(first, second, worker_name):
        """Always acquire the lock with the smaller id() first."""
        ordered = sorted([first, second], key=id)
        ordered[0].acquire()
        print(f"    {worker_name}: acquired first lock (id={id(ordered[0])})")
        ordered[1].acquire()
        print(f"    {worker_name}: acquired second lock (id={id(ordered[1])})")
        # Critical section
        time.sleep(0.05)
        print(f"    {worker_name}: work done, releasing both locks")
        ordered[1].release()
        ordered[0].release()

    def worker_1():
        acquire_in_order(lock_a, lock_b, "Worker-1")

    def worker_2():
        # Even though the call site passes (lock_b, lock_a), the function
        # sorts by id(), so the actual acquisition order is the same.
        acquire_in_order(lock_b, lock_a, "Worker-2")

    t1 = threading.Thread(target=worker_1, name="Worker-1")
    t2 = threading.Thread(target=worker_2, name="Worker-2")
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print("  Result: both threads completed — no deadlock!\n")


# =============================================================================
# DEMO 3: Fix Deadlock with Timeout and Retry
# =============================================================================

def demo_fix_with_timeout():
    """Use acquire(timeout=...) to detect and recover from potential deadlock.

    If a thread cannot get the second lock within the timeout, it releases
    the first lock, backs off, and retries.
    """
    print("=" * 60)
    print("DEMO: FIX WITH TIMEOUT AND RETRY")
    print("=" * 60)

    lock_a = threading.Lock()
    lock_b = threading.Lock()
    attempts = {"worker_1": 0, "worker_2": 0}

    def try_acquire_both(first, second, worker_name, max_retries=5):
        for attempt in range(1, max_retries + 1):
            attempts[worker_name] = attempt
            first.acquire()
            got_second = second.acquire(timeout=0.1)
            if got_second:
                # Success — do the work
                print(f"    {worker_name}: acquired both locks on attempt {attempt}")
                time.sleep(0.05)
                second.release()
                first.release()
                return True
            else:
                # Could not get second lock — release first and back off
                first.release()
                backoff = 0.01 * attempt
                print(f"    {worker_name}: attempt {attempt} failed, backing off {backoff:.3f}s")
                time.sleep(backoff)
        print(f"    {worker_name}: gave up after {max_retries} retries")
        return False

    def worker_1():
        try_acquire_both(lock_a, lock_b, "worker_1")

    def worker_2():
        # Opposite order — will sometimes conflict with worker_1
        try_acquire_both(lock_b, lock_a, "worker_2")

    t1 = threading.Thread(target=worker_1)
    t2 = threading.Thread(target=worker_2)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    print(f"  Attempts: worker_1={attempts['worker_1']}, worker_2={attempts['worker_2']}")
    print("  Result: both threads eventually completed.\n")


# =============================================================================
# DEMO 4: Fix with Context Manager for Multiple Locks
# =============================================================================

def demo_fix_with_context_manager():
    """Use a context manager to safely acquire multiple locks in order.

    This encapsulates the lock-ordering logic so callers cannot get it wrong.
    """
    print("=" * 60)
    print("DEMO: FIX WITH CONTEXT MANAGER")
    print("=" * 60)

    lock_x = threading.Lock()
    lock_y = threading.Lock()
    lock_z = threading.Lock()

    @contextlib.contextmanager
    def acquire_locks(*locks):
        """Acquire multiple locks in a consistent order (sorted by id).

        Guarantees all locks are released on exit, even if an exception
        occurs inside the with-block.
        """
        ordered = sorted(locks, key=id)
        acquired = []
        try:
            for lock in ordered:
                lock.acquire()
                acquired.append(lock)
            yield
        finally:
            for lock in reversed(acquired):
                lock.release()

    shared_total = [0]

    def worker(name, amount, *locks_to_use):
        with acquire_locks(*locks_to_use):
            print(f"    {name}: holding {len(locks_to_use)} locks, adding {amount}")
            current = shared_total[0]
            time.sleep(0.05)  # simulate work
            shared_total[0] = current + amount

    # Three threads each acquiring different overlapping subsets of locks.
    # Without ordering, this could easily deadlock.
    t1 = threading.Thread(target=worker, args=("Worker-A", 10, lock_x, lock_y))
    t2 = threading.Thread(target=worker, args=("Worker-B", 20, lock_y, lock_z))
    t3 = threading.Thread(target=worker, args=("Worker-C", 30, lock_x, lock_z))

    t1.start()
    t2.start()
    t3.start()
    t1.join()
    t2.join()
    t3.join()

    print(f"  Shared total: {shared_total[0]} (expected 60)")
    print("  Result: all threads completed safely — no deadlock!\n")


# =============================================================================
# DEMO 5: Nested Lock Deadlock (self-deadlock)
# =============================================================================

def demo_nested_lock_deadlock():
    """Show how calling locked code from within locked code causes self-deadlock.

    A non-reentrant Lock will deadlock if the same thread tries to acquire
    it twice. RLock (reentrant lock) solves this.
    """
    print("=" * 60)
    print("DEMO: NESTED LOCK DEADLOCK (self-deadlock)")
    print("=" * 60)

    # --- Problem: non-reentrant Lock ---
    regular_lock = threading.Lock()

    def inner_operation_bad():
        """This function assumes it needs the lock."""
        got_it = regular_lock.acquire(timeout=1)
        if not got_it:
            print("    inner_operation_bad: TIMEOUT — self-deadlock!")
            return False
        try:
            return True
        finally:
            regular_lock.release()

    def outer_operation_bad():
        """Calls inner_operation while already holding the same lock."""
        regular_lock.acquire()
        print("    outer_operation_bad: acquired lock")
        result = inner_operation_bad()  # tries to acquire same lock -> deadlock
        regular_lock.release()
        return result

    print("\n  Using regular Lock (will self-deadlock):")
    t = threading.Thread(target=outer_operation_bad)
    t.start()
    t.join()

    # --- Solution: RLock (reentrant lock) ---
    reentrant_lock = threading.RLock()

    def inner_operation_good():
        with reentrant_lock:
            print("    inner_operation_good: acquired RLock (reentrant)")
            return True

    def outer_operation_good():
        with reentrant_lock:
            print("    outer_operation_good: acquired RLock")
            inner_operation_good()  # same thread can re-acquire RLock
            print("    outer_operation_good: inner call succeeded")

    print("\n  Using RLock (reentrant — no deadlock):")
    t = threading.Thread(target=outer_operation_good)
    t.start()
    t.join()

    print("  Result: RLock allows the same thread to re-acquire the lock.\n")


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 9: DEADLOCKS — DETECTION, PREVENTION, AND AVOIDANCE")
    print("=" * 60 + "\n")

    demo_create_deadlock()
    demo_fix_with_lock_ordering()
    demo_fix_with_timeout()
    demo_fix_with_context_manager()
    demo_nested_lock_deadlock()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Deadlock requires ALL 4 Coffman conditions — break any one to prevent it.
    2. Lock ordering is the most practical prevention: sort locks by id() and
       always acquire in that order. Circular wait becomes impossible.
    3. Timeout-based detection (lock.acquire(timeout=N)) prevents hangs and
       enables retry-with-backoff recovery.
    4. Wrap multi-lock acquisition in a context manager so callers cannot
       accidentally violate the ordering invariant.
    5. Self-deadlock (nested locking) happens with regular Lock — use RLock
       when the same thread may re-acquire a lock it already holds.
    6. In production: log lock acquisitions, use faulthandler to get thread
       dumps, and keep locked regions as small as possible.

    Next up: Week 2 — Classic Concurrency Problems.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP (Arpaci-Dusseau) — 'Common Concurrency Problems' — the four deadlock
#   conditions and prevention strategies —
#   https://pages.cs.wisc.edu/~remzi/OSTEP/threads-deadlock.pdf
# - Dijkstra (EWD310) — 'Hierarchical ordering of sequential processes' —
#   resource ordering to kill circular wait —
#   https://www.cs.utexas.edu/users/EWD/transcriptions/EWD03xx/EWD310.html
# =============================================================================
