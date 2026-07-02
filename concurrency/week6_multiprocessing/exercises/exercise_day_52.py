"""
Exercise -- Day 52: Introduction to Multiprocessing
====================================================

QUIZ: 5 Multiple-Choice Questions
-----------------------------------

Q1. Why does multiprocessing exist alongside threading in Python?
    A) Threads cannot be created on all operating systems
    B) The GIL prevents threads from achieving true CPU parallelism
    C) Processes use less memory than threads
    D) The threading module is deprecated
    Answer: B -- The GIL limits threads to one at a time for CPU work.

Q2. What happens when a child process modifies a global variable?
    A) The change is visible in the parent immediately
    B) The change is visible after join()
    C) The change is NOT visible -- each process has its own memory
    D) A RuntimeError is raised
    Answer: C -- Each process gets an independent copy of memory.

Q3. Why is  if __name__ == "__main__"  essential with multiprocessing?
    A) It prevents the module from being importable
    B) It stops child processes from re-executing process-creation code
    C) It is only a stylistic convention
    D) It ensures the process runs in the background
    Answer: B -- Without it, "spawn" mode causes infinite recursion.

Q4. Which method blocks until a process finishes?
    A) process.wait()    B) process.join()
    C) process.block()   D) process.sync()
    Answer: B -- join() blocks until the target process terminates.

Q5. For I/O-bound tasks, which is generally true?
    A) Processes are always faster than threads
    B) Threads suffice because the GIL is released during I/O
    C) Neither threads nor processes help with I/O
    D) Processes and threads perform identically always
    Answer: B -- The GIL is released during I/O, so threads work fine.

EXERCISES
---------
"""

import multiprocessing
import threading
import time
import os
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ===================================================================
# Exercise 1: Prove Separate Memory Spaces
# ===================================================================
# Create a child process that modifies a module-level list.
# Then do the same with a thread. Compare the parent's list after each.

shared_data = [1, 2, 3]


def modify_in_process(items_to_add):
    """Append items to shared_data in a child process."""
    # TODO: append each item, print the list from inside the child
    pass


def modify_in_thread(items_to_add):
    """Append items to shared_data in a thread."""
    # TODO: append each item, print the list from inside the thread
    pass


def exercise_1_prove_separate_memory():
    """Spawn a process and a thread; compare memory effects."""
    # TODO: reset shared_data, run process, print parent list
    # TODO: reset shared_data, run thread, print parent list
    pass


# ===================================================================
# Exercise 2: Benchmark Process vs Thread for CPU-Bound Work
# ===================================================================
# Show that multiprocessing beats threading for CPU-heavy tasks.

def cpu_heavy(n):
    """Perform CPU-intensive work: sum of square roots 0..n-1."""
    # TODO: implement
    pass


def benchmark_threads(num_workers, n):
    """Run cpu_heavy in num_workers threads, return elapsed seconds."""
    # TODO: implement
    pass


def benchmark_processes(num_workers, n):
    """Run cpu_heavy in num_workers processes, return elapsed seconds."""
    # TODO: implement
    pass


def exercise_2_benchmark():
    """Compare sequential vs threaded vs multiprocessing times."""
    # TODO: run all three approaches with 4 workers, print results
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def modify_in_process_sol(items_to_add):
    global shared_data
    for item in items_to_add:
        shared_data.append(item)
    print(f"  [Child PID={os.getpid()}] shared_data = {shared_data}")


def modify_in_thread_sol(items_to_add):
    global shared_data
    for item in items_to_add:
        shared_data.append(item)
    print(f"  [Thread PID={os.getpid()}] shared_data = {shared_data}")


def exercise_1_sol():
    global shared_data
    print("=" * 58)
    print("Exercise 1: Proving Separate Memory Spaces")
    print("=" * 58)

    shared_data = [1, 2, 3]
    print(f"\nBefore process: shared_data = {shared_data}")
    proc = multiprocessing.Process(
        target=modify_in_process_sol, args=([10, 20, 30],)
    )
    proc.start()
    proc.join()
    print(f"After process:  shared_data = {shared_data}")
    print("  --> Parent list UNCHANGED (separate memory).\n")

    shared_data = [1, 2, 3]
    print(f"Before thread:  shared_data = {shared_data}")
    thr = threading.Thread(
        target=modify_in_thread_sol, args=([10, 20, 30],)
    )
    thr.start()
    thr.join()
    print(f"After thread:   shared_data = {shared_data}")
    print("  --> Parent list IS modified (shared memory).\n")


def cpu_heavy_sol(n):
    total = 0.0
    for i in range(n):
        total += math.sqrt(i)
    return total


def benchmark_threads_sol(num_workers, n):
    threads = []
    start = time.perf_counter()
    for _ in range(num_workers):
        t = threading.Thread(target=cpu_heavy_sol, args=(n,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    return time.perf_counter() - start


def benchmark_processes_sol(num_workers, n):
    procs = []
    start = time.perf_counter()
    for _ in range(num_workers):
        p = multiprocessing.Process(target=cpu_heavy_sol, args=(n,))
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    return time.perf_counter() - start


def exercise_2_sol():
    print("=" * 58)
    print("Exercise 2: Process vs Thread CPU-Bound Benchmark")
    print("=" * 58)
    num_workers = 4
    n = 2_000_000
    print(f"\nWorkers: {num_workers}  |  Iterations per worker: {n:,}")
    print("-" * 48)

    seq_start = time.perf_counter()
    for _ in range(num_workers):
        cpu_heavy_sol(n)
    seq_time = time.perf_counter() - seq_start
    print(f"Sequential:                {seq_time:.3f}s")

    thr_time = benchmark_threads_sol(num_workers, n)
    print(f"Threaded   ({num_workers} threads):   {thr_time:.3f}s")

    proc_time = benchmark_processes_sol(num_workers, n)
    print(f"Processes  ({num_workers} procs):    {proc_time:.3f}s")

    print("-" * 48)
    print(f"Thread speedup vs sequential:  {seq_time / thr_time:.2f}x")
    print(f"Process speedup vs sequential: {seq_time / proc_time:.2f}x")
    if proc_time < thr_time:
        print("\nProcesses beat threads for CPU-bound work because")
        print("each process has its own GIL and runs on a separate core.")
    else:
        print("\nDifference was small -- possibly low core count or")
        print("process-spawn overhead dominated on this machine.")
    print()


# ===================================================================
# Main entry point
# ===================================================================

if __name__ == "__main__":
    print(f"Parent PID: {os.getpid()}")
    print(f"CPU cores:  {multiprocessing.cpu_count()}\n")

    exercise_1_sol()
    exercise_2_sol()

    print("All exercises complete.")
