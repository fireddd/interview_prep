"""
Exercise -- Day 2: Threading Basics
====================================
Practice creating threads, using join(), understanding daemon threads,
collecting return values, and handling exceptions safely.

QUIZ  (answers at bottom of quiz section)

Q1: Which module provides the Thread class in Python?
    a) multiprocessing  b) threading  c) concurrent.futures  d) asyncio

Q2: What happens when a thread's daemon attribute is True?
    a) It runs with higher priority
    b) It cannot be joined
    c) It is killed when all non-daemon threads finish
    d) It ignores exceptions

Q3: What does thread.join(timeout=2) do if the thread is still running?
    a) Raises TimeoutError   b) Kills the thread
    c) Returns; the thread keeps running   d) Restarts the thread

Q4: How can you retrieve a return value from a Thread target function?
    a) thread.result()  b) Stored on the Thread object automatically
    c) Use a shared container such as queue.Queue  d) Impossible

Q5: If an unhandled exception occurs inside a thread, what happens?
    a) The program crashes immediately
    b) The exception is silently ignored
    c) A traceback prints but the main thread is unaffected
    d) Python restarts the thread

ANSWERS: Q1=b  Q2=c  Q3=c  Q4=c  Q5=c

"""

import threading
import queue
import time
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# -- Exercise 1: Thread Creation ---------------------------------------------
def exercise_1_thread_creation():
    """Create 5 threads that each print their name and thread ID.
    Use threading.Thread with a target function.
    Start all threads, then join all threads.
    """
    pass  # TODO

# -- Exercise 2: Join Order --------------------------------------------------
def exercise_2_join_order():
    """Show that join() order does not affect execution order.
    Create 3 threads sleeping 0.3, 0.1, 0.2s respectively.
    Join in REVERSE order. Observe finish order follows sleep duration.
    """
    pass  # TODO

# -- Exercise 3: Daemon Behavior ---------------------------------------------
def exercise_3_daemon_behavior():
    """Create one daemon thread (5 iterations, 0.15s each) and one
    non-daemon thread (2 iterations, 0.1s each). Start both, join only
    the non-daemon thread, then print whether each is alive.
    """
    pass  # TODO

# -- Exercise 4: Return Values via Queue --------------------------------------
def exercise_4_return_values():
    """Launch 4 threads (inputs 2,4,6,8) that put (input, input**2) into
    a shared queue.Queue. After joining, drain the queue and return a
    sorted list of (input, result) tuples.
    """
    pass  # TODO

# -- Exercise 5: Exception-Safe Threads --------------------------------------
def exercise_5_exception_safe():
    """Worker receives a number: negative -> raise ValueError, otherwise
    put sqrt into results queue. Use an errors queue for (name, exc).
    Inputs: [4, -1, 9, -3, 16]. Return sorted results and sorted errors.
    """
    pass  # TODO


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_thread_creation():
    def worker():
        t = threading.current_thread()
        print(f"  {t.name} | id={t.ident}")

    threads = [threading.Thread(target=worker, name=f"Worker-{i}") for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def solution_2_join_order():
    start = time.perf_counter()

    def sleeper(duration):
        time.sleep(duration)
        elapsed = time.perf_counter() - start
        print(f"  {threading.current_thread().name} finished at {elapsed:.3f}s")

    durations = [0.3, 0.1, 0.2]
    threads = []
    for i, d in enumerate(durations):
        t = threading.Thread(target=sleeper, args=(d,), name=f"Thread-{i}")
        threads.append(t)
        t.start()

    for t in reversed(threads):
        t.join()
    print("  Join order was reversed, but finish order follows sleep time.")


def solution_3_daemon_behavior():
    def long_task():
        for i in range(5):
            print(f"  [daemon] iteration {i}")
            time.sleep(0.15)

    def short_task():
        for i in range(2):
            print(f"  [non-daemon] iteration {i}")
            time.sleep(0.1)

    daemon_t = threading.Thread(target=long_task, daemon=True)
    regular_t = threading.Thread(target=short_task)
    daemon_t.start()
    regular_t.start()

    regular_t.join()
    print(f"  Regular alive? {regular_t.is_alive()}")
    print(f"  Daemon  alive? {daemon_t.is_alive()}")
    daemon_t.join(timeout=1)  # clean up for the runner


def solution_4_return_values():
    results_q = queue.Queue()

    def square_worker(n):
        results_q.put((n, n * n))

    threads = [threading.Thread(target=square_worker, args=(v,)) for v in (2, 4, 6, 8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    results = sorted(results_q.get() for _ in range(results_q.qsize()))
    print(f"  Results: {results}")
    return results


def solution_5_exception_safe():
    results_q, errors_q = queue.Queue(), queue.Queue()

    def safe_worker(n):
        name = threading.current_thread().name
        try:
            if n < 0:
                raise ValueError(f"negative input: {n}")
            results_q.put((n, math.sqrt(n)))
        except Exception as exc:
            errors_q.put((name, exc))

    inputs = [4, -1, 9, -3, 16]
    threads = [threading.Thread(target=safe_worker, args=(v,), name=f"W-{v}") for v in inputs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    results = sorted(results_q.get() for _ in range(results_q.qsize()))
    errors = sorted((errors_q.get() for _ in range(errors_q.qsize())), key=lambda e: e[0])
    print(f"  Results: {results}")
    print(f"  Errors:  {[(n, str(e)) for n, e in errors]}")
    return results, errors


# ======================= MAIN ================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 2: Threading Basics -- Running Solutions")
    print("=" * 60)

    for label, fn in [
        ("1: Thread Creation",    solution_1_thread_creation),
        ("2: Join Order",         solution_2_join_order),
        ("3: Daemon Behavior",    solution_3_daemon_behavior),
        ("4: Return Values",      solution_4_return_values),
        ("5: Exception-Safe",     solution_5_exception_safe),
    ]:
        print(f"\n--- Solution {label} ---")
        fn()

    print("\n" + "=" * 60)
    print("All solutions executed.")
    print("=" * 60)
