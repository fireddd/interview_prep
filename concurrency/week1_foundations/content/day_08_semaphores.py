"""
Day 8: Semaphores
==================

Topics Covered:
    1. What is a Semaphore? (counting semaphore)
    2. Semaphore vs Lock (Lock = Semaphore(1))
    3. BoundedSemaphore — prevents release without acquire
    4. Use cases: connection pools, rate limiting, resource pools
    5. Binary semaphore for signaling between threads
    6. Semaphore as a concurrency limiter

=============================================================================
1. WHAT IS A SEMAPHORE? (COUNTING SEMAPHORE)
=============================================================================

    A semaphore maintains an internal counter:
      - acquire() decrements the counter (blocks if counter == 0)
      - release() increments the counter (never blocks)

    Created with an initial count:
        sem = threading.Semaphore(value=3)   # up to 3 threads at once

    Unlike a Lock, multiple threads can hold a semaphore simultaneously.

    Example — Semaphore(3):

        Thread A acquire()  counter: 3 -> 2  (enters)
        Thread B acquire()  counter: 2 -> 1  (enters)
        Thread C acquire()  counter: 1 -> 0  (enters)
        Thread D acquire()  counter: 0 -> BLOCKED
        Thread A release()  counter: 0 -> 1  (D unblocked)

    ASCII diagram — counter over time:

        counter
          3 |*
          2 | *
          1 |  *
          0 |   * * * *     <- threads blocked here
          1 |          *
          0 |           *
            +-------------> time
               A B C D A D  <- acquire(a)/release(r) events

=============================================================================
2. SEMAPHORE VS LOCK
=============================================================================

    A Lock is equivalent to Semaphore(1) — single holder only.
    Key differences:
      - Lock:        binary, single holder, ownership semantics
      - Semaphore:   counting, multiple holders, no ownership
    Any thread can release() a Semaphore, even one that never acquired it.

    INTERVIEW: "What's the difference between a semaphore and a mutex?"
    → A mutex is binary (locked/unlocked), has ownership semantics (only
    the holder can release it), and protects a critical section. A
    semaphore maintains a counter, allows multiple threads in (up to N),
    has no ownership (any thread can release), and is used for resource
    limiting or signaling. A mutex is conceptually Semaphore(1) but with
    stricter ownership guarantees.

    INTERVIEW: "How would you limit concurrent connections to a database?"
    → Use a counting semaphore initialized to the max pool size (e.g.,
    Semaphore(10)). Each thread acquires the semaphore before opening a
    connection and releases it when done. If all connections are in use,
    new threads block until one is released. Use BoundedSemaphore to
    catch accidental double-release bugs.

=============================================================================
3. BOUNDEDSEMAPHORE
=============================================================================

    threading.BoundedSemaphore(value=N)

    Same as Semaphore, EXCEPT release() raises ValueError if counter
    would exceed initial value. Catches release-without-acquire bugs.
    Rule of thumb: always prefer BoundedSemaphore.

=============================================================================
4. USE CASES
=============================================================================

    - Connection pools: limit concurrent DB connections to N
    - Rate limiting: cap concurrent API calls
    - Resource pools: control access to fixed resources (GPUs, printers)
    - Worker throttling: limit parallelism in batch pipelines

=============================================================================
5. BINARY SEMAPHORE FOR SIGNALING
=============================================================================

    A Semaphore(0) can signal between threads:

        ready = threading.Semaphore(0)
        # Producer: ready.release()    <- signal data is ready
        # Consumer: ready.acquire()    <- block until signaled

=============================================================================
6. SEMAPHORE AS A CONCURRENCY LIMITER
=============================================================================

    The most common pattern — use the context manager:

        limiter = threading.Semaphore(5)
        def limited_work():
            with limiter:          # acquire on enter, release on exit
                do_expensive_io()
"""

import threading
import time
import random


# =============================================================================
# DEMO 1: Basic Semaphore — Acquire and Release with Counter
# =============================================================================

def demo_semaphore_basic():
    """Show acquire/release with a visible counter."""
    print("=" * 60)
    print("DEMO: BASIC SEMAPHORE — ACQUIRE / RELEASE")
    print("=" * 60)

    sem = threading.Semaphore(3)
    guard = threading.Lock()
    active_count = [0]

    def worker(name, hold_time):
        sem.acquire()
        with guard:
            active_count[0] += 1
            current = active_count[0]
        print(f"    {name} acquired  | active workers: {current}")
        time.sleep(hold_time)
        with guard:
            active_count[0] -= 1
            current = active_count[0]
        sem.release()
        print(f"    {name} released  | active workers: {current}")

    threads = []
    for i in range(7):
        t = threading.Thread(target=worker, args=(f"Worker-{i}", 0.2))
        threads.append(t)

    print(f"  Semaphore capacity: 3 | Launching 7 workers\n")
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n  All workers finished. At most 3 ran concurrently.")
    print()


# =============================================================================
# DEMO 2: Connection Pool — Limiting Concurrent DB Connections
# =============================================================================

def demo_connection_pool():
    """Simulate a database connection pool limited to N connections."""
    print("=" * 60)
    print("DEMO: CONNECTION POOL (Semaphore as resource limiter)")
    print("=" * 60)

    MAX_CONNECTIONS = 3
    pool_sem = threading.BoundedSemaphore(MAX_CONNECTIONS)
    log_lock = threading.Lock()
    connection_log = []

    def db_query(query_id):
        name = threading.current_thread().name
        with pool_sem:
            with log_lock:
                connection_log.append(query_id)
            print(f"    Query-{query_id} ({name}): connected, executing...")
            time.sleep(random.uniform(0.1, 0.3))
            print(f"    Query-{query_id} ({name}): done, releasing connection")

    print(f"  Pool size: {MAX_CONNECTIONS} | Submitting 8 queries\n")

    threads = []
    for i in range(8):
        t = threading.Thread(target=db_query, args=(i,), name=f"Client-{i}")
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    print(f"\n  Queries completed: {len(connection_log)}")
    print(f"  No more than {MAX_CONNECTIONS} ran concurrently.")
    print()


# =============================================================================
# DEMO 3: BoundedSemaphore — Catching Over-Release
# =============================================================================

def demo_bounded_semaphore():
    """Show BoundedSemaphore catching an extra release."""
    print("=" * 60)
    print("DEMO: BOUNDEDSEMAPHORE — CATCHING OVER-RELEASE")
    print("=" * 60)

    # Regular semaphore allows over-release silently
    regular = threading.Semaphore(2)
    regular.acquire()
    regular.release()
    regular.release()  # no error — counter is now 3 (was initially 2)
    print("  Semaphore(2): acquired once, released TWICE — no error.")
    print("    Counter silently grew beyond initial value of 2.")

    # BoundedSemaphore catches the bug
    bounded = threading.BoundedSemaphore(2)
    bounded.acquire()
    bounded.release()
    print("\n  BoundedSemaphore(2): acquired once, released once — OK.")

    try:
        bounded.release()
    except ValueError as e:
        print(f"  BoundedSemaphore(2): second release -> ValueError: {e}")

    print("\n  Always prefer BoundedSemaphore to catch accidental over-release.")
    print()


# =============================================================================
# DEMO 4: Rate Limiter — Capping Concurrent Operations
# =============================================================================

def demo_rate_limiter_simple():
    """Use a semaphore to limit concurrent operations."""
    print("=" * 60)
    print("DEMO: RATE LIMITER — CAPPING CONCURRENT API CALLS")
    print("=" * 60)

    MAX_CONCURRENT = 2
    limiter = threading.Semaphore(MAX_CONCURRENT)
    start_time = time.monotonic()

    def api_call(call_id):
        with limiter:
            entered = time.monotonic() - start_time
            print(f"    Call-{call_id}: started  at t={entered:.2f}s")
            time.sleep(0.3)  # simulate network I/O
            finished = time.monotonic() - start_time
            print(f"    Call-{call_id}: finished at t={finished:.2f}s")

    print(f"  Max concurrent calls: {MAX_CONCURRENT} | Issuing 6 calls\n")

    threads = []
    for i in range(6):
        t = threading.Thread(target=api_call, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    total_time = time.monotonic() - start_time
    print(f"\n  Total wall time: {total_time:.2f}s")
    print(f"  Without limiter: ~0.30s | With limiter (2 at a time): ~0.90s")
    print()


# =============================================================================
# DEMO 5: Semaphore vs Lock — Behavior Comparison
# =============================================================================

def demo_semaphore_vs_lock():
    """Compare Lock and Semaphore side by side."""
    print("=" * 60)
    print("DEMO: SEMAPHORE VS LOCK — BEHAVIOR COMPARISON")
    print("=" * 60)

    entry_lock = threading.Lock()

    def run_trial(label, ctx_manager):
        """Run 4 threads through a given context manager, return wall time."""
        entries = []

        def worker(wid):
            with ctx_manager:
                with entry_lock:
                    entries.append(wid)
                time.sleep(0.1)

        start = time.monotonic()
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.monotonic() - start

        print(f"    {label}")
        print(f"      Entry order: {entries}")
        print(f"      Wall time:   {elapsed:.2f}s")
        return elapsed

    print()
    lock_time = run_trial("Lock — 4 threads, 1 at a time:", threading.Lock())
    sem1_time = run_trial("Semaphore(1) — behaves like Lock:", threading.Semaphore(1))
    sem2_time = run_trial("Semaphore(2) — 2 at a time:", threading.Semaphore(2))

    print(f"\n  Summary:")
    print(f"    Lock          -> {lock_time:.2f}s  (1 at a time)")
    print(f"    Semaphore(1)  -> {sem1_time:.2f}s  (same as Lock)")
    print(f"    Semaphore(2)  -> {sem2_time:.2f}s  (2 at a time, ~2x faster)")
    print()


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 8: SEMAPHORES")
    print("=" * 60 + "\n")

    demo_semaphore_basic()
    demo_connection_pool()
    demo_bounded_semaphore()
    demo_rate_limiter_simple()
    demo_semaphore_vs_lock()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. Semaphore(N) allows up to N threads to enter concurrently.
       acquire() decrements the counter, release() increments it.

    2. Lock is equivalent to Semaphore(1) — single holder only.
       But Lock enforces ownership; Semaphore does not.

    3. BoundedSemaphore prevents the counter from exceeding its
       initial value. Always prefer it to catch release-without-acquire bugs.

    4. Primary use cases: connection pools, rate limiting, resource
       pools — anywhere you need to cap concurrent access to N.

    5. Semaphore(0) acts as a signaling mechanism between threads —
       the consumer blocks until the producer calls release().

    6. Use the context manager form (with sem:) to guarantee release
       even when exceptions occur inside the critical section.

    Tomorrow: Events and Conditions — thread coordination patterns.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Semaphore objects — counting/BoundedSemaphore for resource
#   pools and concurrency limits —
#   https://docs.python.org/3/library/threading.html#semaphore-objects
# - Allen Downey — 'The Little Book of Semaphores' — building every
#   synchronization pattern from P/V primitives —
#   https://greenteapress.com/semaphores/LittleBookOfSemaphores.pdf
# =============================================================================
