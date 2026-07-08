"""
Day 5: Locks -- Protecting Shared State
=========================================

Topics Covered:
    1. threading.Lock -- the fundamental primitive
    2. acquire() and release() -- parameters, behavior
    3. Context manager usage (with lock:)
    4. Mutual exclusion explained with diagrams
    5. Why Python's GIL does NOT prevent race conditions
    6. Lock contention and performance impact
    7. Common mistakes (forgetting release, double acquire deadlock)

=============================================================================
1. threading.Lock -- THE FUNDAMENTAL PRIMITIVE
=============================================================================

    A Lock (mutex -- mutual exclusion) has exactly two states:

        UNLOCKED ──acquire()──► LOCKED ──release()──► UNLOCKED
           ▲                                            │
           └────────────────────────────────────────────┘

    Only ONE thread can hold a lock at any time. Others block until release.
    A Lock is NOT reentrant -- if the holder calls acquire() again, deadlock.
    For reentrant locking, use threading.RLock (Day 4).

=============================================================================
2. acquire() AND release()
=============================================================================

    lock.acquire(blocking=True, timeout=-1)
        blocking=True  → blocks until available, always returns True
        blocking=False → non-blocking try, returns True/False immediately
        timeout=N      → blocks up to N seconds, returns True/False

    lock.release()   → releases the lock; RuntimeError if not held
    lock.locked()    → returns True if currently held

=============================================================================
3. CONTEXT MANAGER USAGE (with lock:)
=============================================================================

    Always prefer the context manager -- guarantees release on exception:

        # Manual (error-prone):          # Context manager (preferred):
        lock.acquire()                   with lock:
        try:                                 do_work()
            do_work()
        finally:
            lock.release()

=============================================================================
4. MUTUAL EXCLUSION -- HOW IT WORKS
=============================================================================

    Without lock:
        Thread A: ──read(0)──add──write(1)──────────────────►
        Thread B: ──────read(0)──add──write(1)──────────────►
        Result: counter = 1  (WRONG! expected 2)

    With lock:
        Thread A: ──[acquire]──read(0)──add──write(1)──[release]──────────►
        Thread B: ──[blocked..........................]──[acquire]──read(1)►
        Result: counter = 2  (CORRECT)

    INTERVIEW: "What is a race condition?" → A race condition occurs when
    two or more threads access shared data and at least one writes, and
    the outcome depends on the scheduling order of the threads. Fix: use
    locks to serialize access to the shared state, ensuring only one
    thread executes the critical section at a time.

    INTERVIEW: "Explain mutex vs spinlock." → A mutex puts the waiting
    thread to sleep (OS deschedules it) until the lock is released,
    saving CPU but incurring context-switch overhead. A spinlock busy-waits
    in a tight loop, wasting CPU but avoiding context-switch latency.
    Spinlocks are preferred for very short critical sections (nanoseconds)
    on multi-core systems; mutexes are better for longer critical sections.

=============================================================================
5. WHY PYTHON'S GIL DOES NOT PREVENT RACE CONDITIONS
=============================================================================

    `counter += 1` compiles to MULTIPLE bytecodes. The GIL can release
    between any two of them:

        Thread A                    Thread B
        ─────────                   ─────────
        LOAD_GLOBAL counter (=0)
        LOAD_CONST 1
          ── GIL released ──
                                    LOAD_GLOBAL counter (=0)
                                    LOAD_CONST 1
                                    BINARY_ADD (0+1=1)
                                    STORE_GLOBAL counter (=1)
          ── GIL reacquired ──
        BINARY_ADD (0+1=1)
        STORE_GLOBAL counter (=1)   ← LOST UPDATE

    The GIL protects CPython internals, NOT your application logic.

=============================================================================
6. LOCK CONTENTION AND PERFORMANCE IMPACT
=============================================================================

    Contention = multiple threads competing for the same lock.

    Low contention:
        Thread A: ──[lock]──work──[unlock]───────────────[lock]──work──►
        Thread B: ──────────────────────[lock]──work──[unlock]─────────►

    High contention:
        Thread A: ──[lock]──long work──────────────────[unlock]──►
        Thread B: ──[waiting...........................][lock]──►

    Reduce contention: minimize critical sections, use fine-grained locks.

=============================================================================
7. COMMON MISTAKES
=============================================================================

    Mistake 1: Forgetting release (exception skips lock.release())
        Fix: always use `with lock:`.

    Mistake 2: Double acquire deadlock on non-reentrant Lock
        lock.acquire(); lock.acquire()  → DEADLOCK forever
        Fix: use RLock if you need reentrant locking.

    Mistake 3: Locking too broadly (I/O inside the lock)
        Fix: move computation/IO outside, lock only the shared mutation.

    Mistake 4: Inconsistent lock discipline (locking writes but not reads)
        Fix: use the SAME lock for ALL accesses to the shared resource.
"""

import threading
import time


# =============================================================================
# DEMO 1: Basic Lock Acquire / Release and Context Manager
# =============================================================================

def demo_lock_basic():
    """Show lock states, manual acquire/release, and context manager usage."""
    print("=" * 60)
    print("DEMO: BASIC LOCK USAGE")
    print("=" * 60)

    lock = threading.Lock()

    # Manual acquire / release
    print(f"\n  Lock state before acquire: locked={lock.locked()}")
    lock.acquire()
    print(f"  Lock state after acquire:  locked={lock.locked()}")
    lock.release()
    print(f"  Lock state after release:  locked={lock.locked()}")

    # Context manager
    print("\n  Using context manager:")
    with lock:
        print(f"    Inside 'with lock:' — locked={lock.locked()}")
    print(f"    Outside 'with lock:' — locked={lock.locked()}")

    # Prove serialized access
    log = []

    def worker(name):
        with lock:
            log.append(f"{name} entered")
            time.sleep(0.05)
            log.append(f"{name} exited")

    threads = [threading.Thread(target=worker, args=(f"T{i}",)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("\n  Serialized access order:")
    for entry in log:
        print(f"    {entry}")
    print()


# =============================================================================
# DEMO 2: Fix the Day 1 Shared Counter Race Condition
# =============================================================================

def demo_fix_race_condition():
    """Fix the classic shared counter race condition from Day 1 using a Lock."""
    print("=" * 60)
    print("DEMO: FIX RACE CONDITION WITH LOCK")
    print("=" * 60)

    NUM_THREADS = 5
    INCREMENTS = 100_000
    expected = NUM_THREADS * INCREMENTS

    # --- Without lock (race condition) ---
    counter_bad = {"value": 0}

    def increment_unsafe():
        for _ in range(INCREMENTS):
            counter_bad["value"] += 1

    threads = [threading.Thread(target=increment_unsafe) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n  WITHOUT lock:")
    print(f"    Expected: {expected:>10,}")
    print(f"    Actual:   {counter_bad['value']:>10,}")
    print(f"    Lost:     {expected - counter_bad['value']:>10,} updates")

    # --- With lock (safe) ---
    counter_good = {"value": 0}
    lock = threading.Lock()

    def increment_safe():
        for _ in range(INCREMENTS):
            with lock:
                counter_good["value"] += 1

    threads = [threading.Thread(target=increment_safe) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n  WITH lock:")
    print(f"    Expected: {expected:>10,}")
    print(f"    Actual:   {counter_good['value']:>10,}")
    print(f"    Correct:  {counter_good['value'] == expected}")
    print()


# =============================================================================
# DEMO 3: Lock Contention -- Overhead Benchmark
# =============================================================================

def demo_lock_contention():
    """Benchmark locked vs unlocked increments to show locking overhead."""
    print("=" * 60)
    print("DEMO: LOCK CONTENTION -- OVERHEAD BENCHMARK")
    print("=" * 60)

    ITERATIONS = 200_000
    NUM_THREADS = 4
    lock = threading.Lock()

    # Single-threaded, no lock
    counter = {"value": 0}
    start = time.perf_counter()
    for _ in range(ITERATIONS * NUM_THREADS):
        counter["value"] += 1
    time_no_lock = time.perf_counter() - start

    # Multi-threaded, with lock
    counter = {"value": 0}

    def locked_increment():
        for _ in range(ITERATIONS):
            with lock:
                counter["value"] += 1

    start = time.perf_counter()
    threads = [threading.Thread(target=locked_increment) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    time_with_lock = time.perf_counter() - start

    print(f"\n  Total increments: {ITERATIONS * NUM_THREADS:,}")
    print(f"  Single-threaded, no lock:    {time_no_lock:.4f}s")
    print(f"  {NUM_THREADS} threads, with lock:        {time_with_lock:.4f}s")
    print(f"  Overhead factor:             {time_with_lock / time_no_lock:.1f}x")
    print(f"\n  Locking adds overhead. Keep critical sections small.")
    print()


# =============================================================================
# DEMO 4: Non-Blocking Acquire and Timeout
# =============================================================================

def demo_try_lock():
    """Demonstrate non-blocking acquire and acquire with timeout."""
    print("=" * 60)
    print("DEMO: NON-BLOCKING ACQUIRE AND TIMEOUT")
    print("=" * 60)

    lock = threading.Lock()

    # Non-blocking acquire
    print("\n  Non-blocking acquire (blocking=False):")
    success = lock.acquire(blocking=False)
    print(f"    First attempt:  acquired={success}")
    success2 = lock.acquire(blocking=False)
    print(f"    Second attempt: acquired={success2}  (lock already held)")
    lock.release()

    # Acquire with timeout
    print("\n  Acquire with timeout:")
    ready = threading.Event()

    def hold_lock_briefly():
        with lock:
            ready.set()
            time.sleep(0.3)

    holder = threading.Thread(target=hold_lock_briefly)
    holder.start()
    ready.wait()

    start = time.perf_counter()
    got_it = lock.acquire(timeout=0.1)
    elapsed = time.perf_counter() - start
    print(f"    timeout=0.1s: acquired={got_it}, waited {elapsed:.3f}s")

    start = time.perf_counter()
    got_it = lock.acquire(timeout=1.0)
    elapsed = time.perf_counter() - start
    if got_it:
        lock.release()
    print(f"    timeout=1.0s: acquired={got_it}, waited {elapsed:.3f}s")

    holder.join()
    print()


# =============================================================================
# DEMO 5: Lock Scope Matters -- Granularity and Performance
# =============================================================================

def demo_lock_scope_matters():
    """Show how lock granularity (coarse vs fine) affects performance."""
    print("=" * 60)
    print("DEMO: LOCK SCOPE MATTERS -- GRANULARITY")
    print("=" * 60)

    ITEMS = 50_000
    NUM_THREADS = 4
    lock = threading.Lock()

    def simulate_work():
        total = 0
        for _ in range(10):
            total += 1
        return total

    # Coarse-grained: lock held during work AND append
    results_coarse = []

    def coarse_worker():
        for _ in range(ITEMS):
            with lock:
                val = simulate_work()
                results_coarse.append(val)

    start = time.perf_counter()
    threads = [threading.Thread(target=coarse_worker) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    time_coarse = time.perf_counter() - start

    # Fine-grained: lock held ONLY during append
    results_fine = []

    def fine_worker():
        for _ in range(ITEMS):
            val = simulate_work()
            with lock:
                results_fine.append(val)

    start = time.perf_counter()
    threads = [threading.Thread(target=fine_worker) for _ in range(NUM_THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    time_fine = time.perf_counter() - start

    print(f"\n  {ITEMS * NUM_THREADS:,} items across {NUM_THREADS} threads:")
    print(f"    Coarse lock (work + append): {time_coarse:.4f}s")
    print(f"    Fine lock   (append only):   {time_fine:.4f}s")
    print(f"    Speedup from fine-grained:   {time_coarse / time_fine:.2f}x")
    print(f"\n  Lesson: hold the lock for as little time as possible.")
    print()


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 5: LOCKS -- PROTECTING SHARED STATE")
    print("=" * 60 + "\n")

    demo_lock_basic()
    demo_fix_race_condition()
    demo_lock_contention()
    demo_try_lock()
    demo_lock_scope_matters()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. threading.Lock() is the fundamental synchronization primitive.
       Two states: LOCKED and UNLOCKED.

    2. Always use `with lock:` to guarantee release on exceptions.

    3. The GIL does NOT make your code thread-safe. Operations like
       counter += 1 span multiple bytecodes -- you need a lock.

    4. Lock contention adds overhead. Keep critical sections small.

    5. Use non-blocking acquire (blocking=False) or timeouts to avoid
       waiting forever on a contested lock.

    6. Lock granularity matters: move computation outside the lock
       and only protect the shared state mutation.

    7. Every access to shared state (reads AND writes) must use the
       same lock to prevent data races.

    Tomorrow: RLock, Condition Variables, and Events.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Lock objects — acquire/release semantics and context-manager
#   usage — https://docs.python.org/3/library/threading.html#lock-objects
# - David Beazley — 'Understanding the Python GIL' — why the GIL does NOT
#   remove the need for locks — https://www.dabeaz.com/GIL/
# =============================================================================
