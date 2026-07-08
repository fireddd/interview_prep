"""
Day 2: Threading Basics
========================

Topics Covered:
    1. threading.Thread — creation, start, join
    2. Passing arguments to threads
    3. Daemon threads vs non-daemon threads
    4. Thread naming and identification
    5. Thread lifecycle (NEW → RUNNABLE → RUNNING → BLOCKED/WAITING → TERMINATED)
    6. Returning values from threads
    7. Exception handling in threads

=============================================================================
1. threading.Thread — CREATION, START, JOIN
=============================================================================

    Creating a thread:
        t = threading.Thread(target=function, args=(arg1, arg2))

    Starting a thread:
        t.start()   # begins execution in a new OS thread

    Waiting for a thread to finish:
        t.join()     # blocks the calling thread until t finishes
        t.join(timeout=5)  # wait up to 5 seconds

    IMPORTANT:
      - You must call start() exactly once. Calling it again raises RuntimeError.
      - If you don't call join(), the main thread may exit before the worker
        finishes (unless the worker is non-daemon).

=============================================================================
2. PASSING ARGUMENTS
=============================================================================

    Positional args:
        t = threading.Thread(target=func, args=(10, "hello"))

    Keyword args:
        t = threading.Thread(target=func, kwargs={"count": 10, "msg": "hello"})

    Common pitfall — lambda closures in loops:

        # WRONG — all threads see i=4 (last value of loop variable)
        for i in range(5):
            threading.Thread(target=lambda: print(i)).start()

        # CORRECT — bind i as default argument
        for i in range(5):
            threading.Thread(target=lambda x=i: print(x)).start()

=============================================================================
3. DAEMON THREADS
=============================================================================

    Non-daemon (default):
      - The main program waits for all non-daemon threads to finish.
      - Program exits only when all non-daemon threads are done.

    Daemon threads:
      - Background threads that are killed when all non-daemon threads exit.
      - Set via: t.daemon = True  (before start) or Thread(daemon=True)
      - Use for: background tasks, heartbeats, monitoring.
      - NEVER use for: tasks that must complete (file writes, DB commits).

    INTERVIEW: "What is a daemon thread?" → A daemon thread is a
    background thread that is automatically killed when all non-daemon
    threads exit. Use them for housekeeping tasks like heartbeats or
    monitoring. Never use them for work that must complete (file writes,
    DB transactions), because they can be terminated mid-operation.

    INTERVIEW: "What happens if the main thread exits while child threads
    are still running?" → Non-daemon threads keep the process alive until
    they finish. Daemon threads are killed immediately. If you need to
    wait for threads to complete, call join() on each thread before the
    main thread exits.

=============================================================================
4. THREAD NAMING AND IDENTIFICATION
=============================================================================

    t = threading.Thread(target=func, name="WorkerThread")
    t.name                       # "WorkerThread"
    threading.current_thread()   # reference to current Thread object
    threading.get_ident()        # unique integer ID for current thread
    threading.active_count()     # number of alive threads
    threading.enumerate()        # list of all alive Thread objects

=============================================================================
5. THREAD LIFECYCLE
=============================================================================

    Created ──start()──► Runnable ──scheduled──► Running
                              ▲                    │  │
                              │                    │  │
                              └── preempted ◄──────┘  │
                              ▲                       ▼
                              │               Blocked/Waiting
                              │              (lock, I/O, sleep,
                              │               condition.wait)
                              └── event ◄─────────────┘
                                                   │
                         Running ──────────────────►│
                                                   ▼
                                              Terminated

    States:
      CREATED:  Thread object exists, start() not called yet.
      RUNNABLE: start() called, waiting for OS to schedule it on a core.
      RUNNING:  Actively executing on a CPU core.
      BLOCKED:  Waiting for a lock, I/O completion, sleep(), or
                condition.wait().  The OS deschedules this thread.
                When the event occurs, it moves back to RUNNABLE.
      TERMINATED: run() returned or raised an unhandled exception.

    t.is_alive()   # True if thread has started and not yet terminated

=============================================================================
6. RETURNING VALUES FROM THREADS
=============================================================================

    Threads don't have a built-in return mechanism. Common patterns:

    Pattern 1: Shared mutable container
        results = {}
        def worker(key):
            results[key] = compute()

    Pattern 2: Queue
        q = queue.Queue()
        def worker():
            q.put(compute())

    Pattern 3: concurrent.futures (covered in Week 3)
        future = executor.submit(compute)
        result = future.result()

=============================================================================
7. EXCEPTION HANDLING IN THREADS
=============================================================================

    Exceptions in a thread do NOT propagate to the caller.
    The thread just dies silently.

    To catch exceptions:
        def safe_worker():
            try:
                risky_work()
            except Exception as e:
                error_queue.put(e)

    Or use threading.excepthook (Python 3.8+):
        def my_hook(args):
            print(f"Thread {args.thread.name} raised {args.exc_type}")
        threading.excepthook = my_hook
"""

import threading
import time
import queue


# =============================================================================
# DEMO 1: Basic Thread Creation and Joining
# =============================================================================

def demo_thread_creation():
    """Create threads, start them, and join them."""
    def greet(name, delay):
        time.sleep(delay)
        print(f"    Hello from {name} (thread {threading.get_ident()})")

    print("=" * 60)
    print("DEMO: THREAD CREATION AND JOINING")
    print("=" * 60)

    t1 = threading.Thread(target=greet, args=("Alice", 0.2), name="Alice-Thread")
    t2 = threading.Thread(target=greet, args=("Bob", 0.1), name="Bob-Thread")

    print(f"  Before start: t1.is_alive()={t1.is_alive()}")

    t1.start()
    t2.start()

    print(f"  After start: t1.is_alive()={t1.is_alive()}")

    t1.join()
    t2.join()

    print(f"  After join: t1.is_alive()={t1.is_alive()}")
    print()


# =============================================================================
# DEMO 2: Daemon vs Non-Daemon Threads
# =============================================================================

def demo_daemon_threads():
    """Daemon threads are killed when the main thread exits."""
    def background_task(name, count):
        for i in range(count):
            print(f"    [{name}] tick {i}")
            time.sleep(0.1)
        print(f"    [{name}] FINISHED")

    print("=" * 60)
    print("DEMO: DAEMON vs NON-DAEMON THREADS")
    print("=" * 60)

    non_daemon = threading.Thread(target=background_task,
                                  args=("NonDaemon", 3), daemon=False)
    daemon = threading.Thread(target=background_task,
                              args=("Daemon", 3), daemon=True)

    non_daemon.start()
    daemon.start()

    # Only join non-daemon — daemon may be killed when main exits
    non_daemon.join()
    print("  Main thread done. Daemon thread may not have finished.\n")


# =============================================================================
# DEMO 3: Returning Values from Threads
# =============================================================================

def demo_returning_values():
    """Three patterns for getting results from threads."""
    print("=" * 60)
    print("DEMO: RETURNING VALUES FROM THREADS")
    print("=" * 60)

    # Pattern 1: Shared dict
    results = {}

    def compute_square(n, result_dict, key):
        time.sleep(0.1)
        result_dict[key] = n * n

    threads = []
    for i in range(4):
        t = threading.Thread(target=compute_square, args=(i, results, i))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    print(f"  Pattern 1 (shared dict): {results}")

    # Pattern 2: Queue
    result_queue = queue.Queue()

    def compute_cube(n, q):
        time.sleep(0.1)
        q.put((n, n ** 3))

    threads = []
    for i in range(4):
        t = threading.Thread(target=compute_cube, args=(i, result_queue))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    queue_results = {}
    while not result_queue.empty():
        key, val = result_queue.get()
        queue_results[key] = val

    print(f"  Pattern 2 (queue):       {queue_results}")
    print()


# =============================================================================
# DEMO 4: Exception Handling in Threads
# =============================================================================

def demo_exception_handling():
    """Exceptions in threads don't propagate — you must catch them."""
    print("=" * 60)
    print("DEMO: EXCEPTION HANDLING IN THREADS")
    print("=" * 60)

    errors = queue.Queue()

    def risky_worker(name, should_fail):
        try:
            if should_fail:
                raise ValueError(f"{name} encountered an error!")
            print(f"    {name}: completed successfully")
        except Exception as e:
            errors.put((name, e))
            print(f"    {name}: caught exception, stored in error queue")

    threads = [
        threading.Thread(target=risky_worker, args=("Worker-1", False)),
        threading.Thread(target=risky_worker, args=("Worker-2", True)),
        threading.Thread(target=risky_worker, args=("Worker-3", False)),
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"\n  Errors collected: {errors.qsize()}")
    while not errors.empty():
        name, err = errors.get()
        print(f"    {name}: {err}")
    print()


# =============================================================================
# DEMO 5: Thread Naming and Enumeration
# =============================================================================

def demo_thread_info():
    """Show thread naming, identification, and enumeration."""
    print("=" * 60)
    print("DEMO: THREAD NAMING AND ENUMERATION")
    print("=" * 60)

    def worker(duration):
        time.sleep(duration)

    threads = []
    for i in range(3):
        t = threading.Thread(target=worker, args=(0.5,),
                             name=f"MyWorker-{i}")
        threads.append(t)
        t.start()

    print(f"  Active threads: {threading.active_count()}")
    for t in threading.enumerate():
        print(f"    Name: {t.name:20s}  Daemon: {t.daemon}  Alive: {t.is_alive()}")

    for t in threads:
        t.join()

    print(f"\n  After join — active threads: {threading.active_count()}")
    print()


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 2: THREADING BASICS")
    print("=" * 60 + "\n")

    demo_thread_creation()
    demo_daemon_threads()
    demo_returning_values()
    demo_exception_handling()
    demo_thread_info()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. threading.Thread(target=func, args=(...)) to create
    2. .start() begins execution, .join() waits for completion
    3. Daemon threads die when the main program exits
    4. Threads don't return values — use shared containers or queues
    5. Exceptions in threads are silent — catch and propagate manually
    6. Use threading.enumerate() to see all alive threads

    Tomorrow: Locks — protecting shared state.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — Thread objects — start/join, daemon flag, naming, and the
#   thread lifecycle —
#   https://docs.python.org/3/library/threading.html#thread-objects
# - Python docs — threading.excepthook — how uncaught exceptions in a thread
#   are handled —
#   https://docs.python.org/3/library/threading.html#threading.excepthook
# =============================================================================
