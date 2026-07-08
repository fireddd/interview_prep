"""
Day 6: RLock and Lock Granularity
==================================

Topics Covered:
    1. threading.RLock -- reentrant locking
    2. Why Lock deadlocks on re-acquire but RLock doesn't
    3. Lock granularity: coarse-grained vs fine-grained
    4. Performance implications of lock scope
    5. When to use Lock vs RLock

=============================================================================
1. threading.RLock -- REENTRANT LOCKING
=============================================================================

    A normal Lock can only be acquired once. If the SAME thread tries to
    acquire it again before releasing, it deadlocks forever.

    An RLock tracks its owner thread and a recursion counter:

        rlock.acquire()     # counter = 1, owner = current thread
        rlock.acquire()     # counter = 2, same thread, allowed
        rlock.release()     # counter = 1, still held
        rlock.release()     # counter = 0, released

=============================================================================
2. WHY Lock DEADLOCKS ON RE-ACQUIRE
=============================================================================

    Common pattern: a locked method calls another locked method:

        def deposit(self):
            with self.lock:             # acquire
                self._update_log()      # also needs the lock

        def _update_log(self):
            with self.lock:             # DEADLOCK with Lock, fine with RLock
                ...

=============================================================================
3. LOCK GRANULARITY: COARSE vs FINE-GRAINED
=============================================================================

    Coarse-grained: one lock for many resources. Simple but serialized.
    Fine-grained:   lock per resource. Higher concurrency, more complexity.

=============================================================================
4. LOCK SCOPE
=============================================================================

    Wide scope  = lock held during I/O and computation. Threads serialize.
    Narrow scope = lock held only for the mutation. More throughput.

=============================================================================
5. WHEN TO USE Lock vs RLock
=============================================================================

    Lock:  self-contained critical sections, fastest primitive.
    RLock: nested locking on the same object, recursive algorithms.
    Rule:  start with Lock, switch to RLock when same-thread re-acquire needed.

    INTERVIEW: "When do you need a reentrant lock?" → When a thread
    holding a lock calls another function that also needs the same lock
    (e.g., a locked method calling another locked method on the same
    object). A regular mutex would deadlock; an RLock tracks the owner
    thread and a recursion counter, allowing re-acquisition.

    INTERVIEW: "What are the tradeoffs of fine-grained vs coarse-grained
    locking?" → Coarse-grained (one lock for everything) is simple but
    serializes all access, creating contention. Fine-grained (lock per
    resource) allows higher concurrency but adds complexity and increases
    the risk of deadlock when acquiring multiple locks. Start coarse,
    measure contention, then refine only where proven necessary.
"""

import threading
import time


# =============================================================================
# DEMO 1: Lock Deadlocks on Re-acquire
# =============================================================================

def demo_lock_deadlock_on_reacquire():
    """Show that a plain Lock deadlocks when the same thread acquires twice."""
    print("=" * 60)
    print("DEMO: Lock DEADLOCKS ON RE-ACQUIRE")
    print("=" * 60)

    lock = threading.Lock()

    def nested_acquire():
        print("  [Thread] Acquiring lock first time ...")
        lock.acquire()
        print("  [Thread] First acquire succeeded.")
        print("  [Thread] Attempting second acquire (will deadlock with Lock) ...")
        # Use timeout so we don't hang the demo forever
        got_it = lock.acquire(timeout=2)
        if got_it:
            print("  [Thread] Second acquire succeeded (unexpected for Lock).")
            lock.release()
        else:
            print("  [Thread] Second acquire TIMED OUT -- deadlock avoided by timeout.")
        lock.release()

    t = threading.Thread(target=nested_acquire, name="DeadlockDemo")
    t.start()
    t.join()

    # Contrast: show what would happen without the timeout guard
    print("\n  Without a timeout, that second acquire() would block forever.")
    print("  This is the classic same-thread deadlock with threading.Lock.\n")


# =============================================================================
# DEMO 2: RLock Reentrant Acquisition
# =============================================================================

def demo_rlock_reentrant():
    """Show RLock allowing the same thread to acquire multiple times."""
    print("=" * 60)
    print("DEMO: RLock REENTRANT ACQUISITION")
    print("=" * 60)

    class SafeLogger:
        """A logger whose methods can safely call each other under the lock."""
        def __init__(self):
            self.lock = threading.RLock()
            self.entries = []

        def log(self, message):
            with self.lock:                     # acquire #1
                self.entries.append(message)
                if len(self.entries) >= 3:
                    self._flush()               # calls acquire #2

        def _flush(self):
            with self.lock:                     # same thread, RLock allows it
                print(f"    [Flush] Writing {len(self.entries)} entries:")
                for entry in self.entries:
                    print(f"      -> {entry}")
                self.entries.clear()

    logger = SafeLogger()

    def writer(name, count):
        for i in range(count):
            logger.log(f"{name}: entry {i}")
            time.sleep(0.01)

    threads = [
        threading.Thread(target=writer, args=(f"Writer-{n}", 4))
        for n in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    logger._flush()  # flush any remaining

    # Demonstrate the counter directly
    print("\n  Direct RLock counter demonstration:")
    rlock = threading.RLock()
    rlock.acquire()
    print(f"    After 1st acquire: owned by {threading.current_thread().name}")
    rlock.acquire()
    print("    After 2nd acquire: counter incremented, no deadlock")
    rlock.release()
    print("    After 1st release: still held (counter > 0)")
    rlock.release()
    print("    After 2nd release: fully released (counter = 0)")
    print()


# =============================================================================
# DEMO 3: Coarse-grained vs Fine-grained Locking
# =============================================================================

def demo_coarse_vs_fine_grained():
    """Benchmark one big lock vs per-resource locks for independent data."""
    print("=" * 60)
    print("DEMO: COARSE-GRAINED vs FINE-GRAINED LOCKING")
    print("=" * 60)

    NUM_THREADS = 4
    OPS_PER_THREAD = 50_000

    # -- Coarse-grained: single lock guards all counters --
    class CoarseGrained:
        def __init__(self, n):
            self.lock = threading.Lock()
            self.counters = [0] * n

        def increment(self, index):
            with self.lock:
                self.counters[index] += 1

    # -- Fine-grained: one lock per counter --
    class FineGrained:
        def __init__(self, n):
            self.locks = [threading.Lock() for _ in range(n)]
            self.counters = [0] * n

        def increment(self, index):
            with self.locks[index]:
                self.counters[index] += 1

    def worker(store, index, ops):
        for _ in range(ops):
            store.increment(index)

    # Benchmark coarse-grained
    coarse = CoarseGrained(NUM_THREADS)
    start = time.perf_counter()
    threads = [
        threading.Thread(target=worker, args=(coarse, i, OPS_PER_THREAD))
        for i in range(NUM_THREADS)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    coarse_time = time.perf_counter() - start

    # Benchmark fine-grained
    fine = FineGrained(NUM_THREADS)
    start = time.perf_counter()
    threads = [
        threading.Thread(target=worker, args=(fine, i, OPS_PER_THREAD))
        for i in range(NUM_THREADS)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    fine_time = time.perf_counter() - start

    print(f"  Coarse-grained ({NUM_THREADS} threads, 1 lock):       {coarse_time:.3f}s")
    print(f"  Fine-grained   ({NUM_THREADS} threads, {NUM_THREADS} locks):      {fine_time:.3f}s")

    # Verify correctness
    assert coarse.counters == [OPS_PER_THREAD] * NUM_THREADS
    assert fine.counters == [OPS_PER_THREAD] * NUM_THREADS
    print(f"  Correctness verified: all counters = {OPS_PER_THREAD}")

    speedup = coarse_time / fine_time if fine_time > 0 else float("inf")
    print(f"  Fine-grained speedup: {speedup:.2f}x")
    print()
    print("  When threads access INDEPENDENT resources, fine-grained locks")
    print("  eliminate unnecessary contention. The speedup grows with more")
    print("  threads and more independent resources.\n")


# =============================================================================
# DEMO 4: Lock Scope -- Narrow vs Wide
# =============================================================================

def demo_lock_scope():
    """Show how narrowing the locked region improves throughput."""
    print("=" * 60)
    print("DEMO: LOCK SCOPE -- NARROW vs WIDE")
    print("=" * 60)

    NUM_THREADS = 4
    ITEMS = 50
    SLEEP_SEC = 0.002  # simulate 2ms of I/O per item
    results_wide = []
    results_narrow = []
    lock_wide = threading.Lock()
    lock_narrow = threading.Lock()

    def simulate_io():
        """Simulate blocking I/O that does NOT need the lock."""
        time.sleep(SLEEP_SEC)
        return 42

    # -- Wide scope: lock held during "I/O" --
    def worker_wide(thread_id):
        for i in range(ITEMS):
            with lock_wide:
                value = simulate_io()  # I/O INSIDE lock -- serialized
                results_wide.append((thread_id, value))

    # -- Narrow scope: lock held only for the append --
    def worker_narrow(thread_id):
        for i in range(ITEMS):
            value = simulate_io()     # I/O OUTSIDE lock -- concurrent
            with lock_narrow:
                results_narrow.append((thread_id, value))

    # Benchmark wide scope
    start = time.perf_counter()
    threads = [
        threading.Thread(target=worker_wide, args=(i,))
        for i in range(NUM_THREADS)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wide_time = time.perf_counter() - start

    # Benchmark narrow scope
    start = time.perf_counter()
    threads = [
        threading.Thread(target=worker_narrow, args=(i,))
        for i in range(NUM_THREADS)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    narrow_time = time.perf_counter() - start

    print(f"  Wide scope   (lock held during computation): {wide_time:.3f}s")
    print(f"  Narrow scope (lock held only for mutation):  {narrow_time:.3f}s")
    print(f"  Results count: wide={len(results_wide)}, narrow={len(results_narrow)}")

    speedup = wide_time / narrow_time if narrow_time > 0 else float("inf")
    print(f"  Narrow-scope speedup: {speedup:.2f}x")
    print()
    print("  Lesson: move computation, I/O, and anything that doesn't touch")
    print("  shared state OUTSIDE the lock. Hold the lock only for the")
    print("  minimum critical section.\n")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 6: RLock AND LOCK GRANULARITY")
    print("=" * 60 + "\n")

    demo_lock_deadlock_on_reacquire()
    demo_rlock_reentrant()
    demo_coarse_vs_fine_grained()
    demo_lock_scope()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Lock deadlocks if the SAME thread acquires it twice without
       releasing. RLock allows reentrant acquisition via an internal
       counter.

    2. Use RLock when locked methods call other locked methods on the
       same object, or in recursive algorithms. Prefer Lock otherwise
       (it is simpler and slightly faster).

    3. Coarse-grained locking (one lock for everything) is simple but
       serializes all access. Fine-grained locking (lock per resource)
       allows true concurrent access to independent data.

    4. Lock SCOPE matters as much as granularity. Keep the critical
       section as small as possible -- do I/O and computation outside
       the lock, hold it only for shared-state mutation.

    5. There is a trade-off: fine-grained locking adds complexity and
       risk of deadlock (when acquiring multiple locks). Start coarse,
       measure, refine only where contention is proven.

    Tomorrow: Condition variables and producer-consumer patterns.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — RLock objects — reentrant locking and its owner/recursion
#   counter — https://docs.python.org/3/library/threading.html#rlock-objects
# =============================================================================
