"""
Day 52: Multiprocessing Basics

WHY MULTIPROCESSING?
====================
Python's Global Interpreter Lock (GIL) prevents true parallel execution of
threads for CPU-bound work. The multiprocessing module sidesteps the GIL
entirely by spawning separate OS processes, each with its own Python
interpreter and its own memory space. This means:
  - True parallelism on multi-core CPUs
  - No GIL contention for CPU-bound tasks
  - But higher overhead than threads (process creation, memory duplication)

THE PROCESS CLASS
=================
multiprocessing.Process mirrors threading.Thread in its API:
  - target: the callable to run in the new process
  - args / kwargs: arguments forwarded to that callable
  - start(): launch the child process
  - join(timeout=None): block until the child finishes
  - is_alive(): check if the process is still running
  - pid: the OS-level process ID of the child
  - exitcode: None while running, 0 on success, >0 or negative on failure/signal

SEPARATE MEMORY SPACES
======================
Unlike threads, processes do NOT share memory. Each child gets a copy of
the parent's memory at the time of fork (or a fresh interpreter on spawn).
Modifications to variables in one process are invisible to all others.
This eliminates data races by default but means you need explicit IPC
(pipes, queues, shared memory) to communicate between processes.

FORK vs SPAWN
=============
The "start method" controls how a child process is created:

  fork (default on Linux):
    - os.fork() clones the parent. Fast (copy-on-write) but unsafe if the
      parent has active threads (forked locks can deadlock the child).
  spawn (default on macOS 3.8+, Windows):
    - Launches a fresh interpreter. Safer but slower; requires picklable
      target and args since the child re-imports the module from scratch.
  forkserver:
    - Hybrid: forks from a clean single-threaded server process.

Check/set: multiprocessing.get_start_method() / .set_start_method("spawn")

THE if __name__ == "__main__" GUARD
====================================
On spawn (and forkserver), the child process imports your module from
scratch to reconstruct the target function. Without the guard, any
top-level code that creates processes would execute again in the child,
leading to infinite recursive process spawning. Always wrap process
creation in:

    if __name__ == "__main__":
        ...

This is mandatory on Windows and macOS (spawn), and strongly recommended
everywhere for portability.

ZOMBIE AND ORPHAN PROCESSES
============================
Two critical OS concepts that come up in every interview:

ZOMBIE PROCESS:
  A child that has terminated but whose parent hasn't called wait()/join()
  yet. The process table entry still exists (holds exit status) but the
  process is no longer running. It consumes a PID slot.

    Parent                          Child
    ------                          -----
    fork() → child PID              starts executing
    (busy, hasn't joined)           exits (calls _exit())
                                    → becomes ZOMBIE (defunct)
    join() or waitpid()             → entry reaped, PID freed
    reads exit status

  Python multiprocessing: calling p.join() reaps the zombie.
  If you forget to join, zombies accumulate until the parent exits
  (init/systemd then reaps them).

ORPHAN PROCESS:
  A child whose parent has already terminated.  The orphan is
  "re-parented" to init (PID 1) or systemd, which will eventually
  wait() on it.

  Python daemon processes (p.daemon = True) are killed when the main
  process exits, preventing orphans. Non-daemon children that are
  still running when the parent crashes become orphans.

  INTERVIEW: "What is a zombie process?" → A child that exited but
  hasn't been reaped (join/wait).  Fix: always join your children.
  "What is an orphan?" → A child whose parent died.  Adopted by init.
"""

import multiprocessing
import os
import time
import math


# ---------------------------------------------------------------------------
# Demo 1: Basic Process Creation
# ---------------------------------------------------------------------------

def _worker_function(name, count):
    """A simple function that runs inside a child process."""
    pid = os.getpid()
    parent_pid = os.getppid()
    print(f"  [{name}] Child process started  | PID={pid}, Parent PID={parent_pid}")
    for i in range(count):
        print(f"  [{name}] Working... step {i + 1}/{count}")
        time.sleep(0.3)
    print(f"  [{name}] Child process finished | PID={pid}")


def demo_basic_process():
    """
    Demonstrate creating, starting, and joining processes.

    Key points illustrated:
      - Process() accepts target, args, and an optional name.
      - start() is non-blocking: the parent continues immediately.
      - join() blocks the parent until the child exits.
      - Each child has its own PID distinct from the parent.
    """
    print("=" * 65)
    print("DEMO 1: Basic Process Creation")
    print("=" * 65)

    parent_pid = os.getpid()
    print(f"Parent process PID: {parent_pid}")
    print(f"Start method: {multiprocessing.get_start_method()}\n")

    # Create two processes
    p1 = multiprocessing.Process(target=_worker_function, args=("Alpha", 3))
    p2 = multiprocessing.Process(target=_worker_function, args=("Beta", 2))

    # start() launches each process -- parent does NOT block here
    p1.start()
    p2.start()

    print(f"Parent: both children launched (p1.pid={p1.pid}, p2.pid={p2.pid})")
    print(f"Parent: p1.is_alive()={p1.is_alive()}, p2.is_alive()={p2.is_alive()}")

    # join() blocks until the child finishes
    p1.join()
    p2.join()

    print(f"\nParent: both children done")
    print(f"  p1.exitcode={p1.exitcode} (0 means success)")
    print(f"  p2.exitcode={p2.exitcode}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Separate Memory Spaces
# ---------------------------------------------------------------------------

shared_list_for_demo = [0, 0, 0]  # module-level variable


def _modify_shared_list(index, value):
    """Attempt to modify the module-level list from a child process."""
    global shared_list_for_demo
    pid = os.getpid()
    print(f"  Child PID={pid}: setting shared_list_for_demo[{index}] = {value}")
    shared_list_for_demo[index] = value
    print(f"  Child PID={pid}: list is now {shared_list_for_demo} (child's copy)")


def demo_separate_memory():
    """
    Prove that child processes get independent copies of memory.

    Each child modifies the module-level list, but the parent's copy
    remains untouched. Compare this to threading, where the same
    modification would be visible to all threads immediately.
    """
    print("=" * 65)
    print("DEMO 2: Separate Memory Spaces")
    print("=" * 65)

    global shared_list_for_demo
    shared_list_for_demo = [0, 0, 0]

    print(f"Parent BEFORE: shared_list_for_demo = {shared_list_for_demo}\n")

    processes = []
    for i in range(3):
        p = multiprocessing.Process(
            target=_modify_shared_list,
            args=(i, (i + 1) * 100),
        )
        processes.append(p)
        p.start()

    for p in processes:
        p.join()

    print(f"\nParent AFTER:  shared_list_for_demo = {shared_list_for_demo}")
    print("  --> Still [0, 0, 0]! Children modified their OWN copies.")
    print("  --> To share state, use multiprocessing.Queue, Pipe, or Value/Array.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Process vs Thread -- CPU-bound Benchmark
# ---------------------------------------------------------------------------

def _cpu_heavy_work(n):
    """
    Burn CPU by computing a sum of square roots.
    This is intentionally CPU-bound with no I/O.
    """
    total = 0.0
    for i in range(n):
        total += math.sqrt(i)
    return total


def _cpu_worker_wrapper(n, label):
    """Wrapper so we can print from child processes."""
    result = _cpu_heavy_work(n)
    # result is lost unless we use a Queue -- that is fine for this demo
    _ = result  # silence linters


def demo_process_vs_thread_benchmark():
    """
    Compare wall-clock time for CPU-bound work using:
      1. Sequential execution (single process, single thread)
      2. threading (multiple threads, GIL-limited)
      3. multiprocessing (true parallelism)

    Expected outcome: multiprocessing achieves near-linear speedup
    proportional to available cores, while threading shows no speedup
    (or even slight slowdown) due to the GIL.
    """
    import threading

    print("=" * 65)
    print("DEMO 3: Process vs Thread -- CPU-bound Benchmark")
    print("=" * 65)

    num_workers = 4
    work_per_worker = 2_000_000
    cpu_count = multiprocessing.cpu_count()

    print(f"CPU cores available:   {cpu_count}")
    print(f"Workers to launch:     {num_workers}")
    print(f"Iterations per worker: {work_per_worker:,}")
    print()

    # --- Sequential ---
    t0 = time.perf_counter()
    for _ in range(num_workers):
        _cpu_heavy_work(work_per_worker)
    seq_time = time.perf_counter() - t0
    print(f"  Sequential:      {seq_time:.3f}s")

    # --- Threaded ---
    threads = []
    t0 = time.perf_counter()
    for i in range(num_workers):
        t = threading.Thread(target=_cpu_heavy_work, args=(work_per_worker,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    thread_time = time.perf_counter() - t0
    print(f"  Threaded:        {thread_time:.3f}s")

    # --- Multiprocessing ---
    procs = []
    t0 = time.perf_counter()
    for i in range(num_workers):
        p = multiprocessing.Process(
            target=_cpu_worker_wrapper,
            args=(work_per_worker, f"Proc-{i}"),
        )
        procs.append(p)
        p.start()
    for p in procs:
        p.join()
    mp_time = time.perf_counter() - t0
    print(f"  Multiprocessing: {mp_time:.3f}s")

    print()
    print("  Analysis:")
    if thread_time > 0:
        print(f"    Thread speedup vs sequential:  {seq_time / thread_time:.2f}x")
    if mp_time > 0:
        print(f"    Process speedup vs sequential: {seq_time / mp_time:.2f}x")
    print()
    print("  Threads show ~1x speedup (GIL prevents true parallelism).")
    print("  Processes achieve real speedup by using multiple CPU cores.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 52: MULTIPROCESSING BASICS")
    print("*" * 65)
    print()

    demo_basic_process()
    demo_separate_memory()
    demo_process_vs_thread_benchmark()

    # ------------------------------------------------------------------
    # KEY TAKEAWAYS
    # ------------------------------------------------------------------
    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. USE PROCESSES FOR CPU-BOUND WORK
       The GIL blocks threads from running Python bytecode in parallel.
       multiprocessing.Process bypasses the GIL by running separate
       interpreters, giving true parallelism on multiple cores.

    2. PROCESSES DO NOT SHARE MEMORY
       Each child gets its own copy of the parent's data. Mutations in
       one process are invisible to others. Use Queue, Pipe, Value,
       Array, or Manager for inter-process communication (covered in
       upcoming lessons).

    3. ALWAYS USE THE if __name__ == "__main__" GUARD
       On spawn/forkserver start methods (macOS, Windows), the child
       re-imports your module. Without the guard, process creation code
       at module level causes infinite recursion.

    4. KNOW YOUR START METHOD
       - fork:  fast, copy-on-write, but unsafe with threads/C-libs
       - spawn: safe, slower, requires picklable targets and args
       - forkserver: safe fork from a clean single-threaded server
       Check with multiprocessing.get_start_method().

    5. PROCESS LIFECYCLE: start() -> join() -> check exitcode
       start() is non-blocking. join() waits for the child. exitcode
       is None while running, 0 on normal exit, non-zero on failure.

    6. HIGHER OVERHEAD THAN THREADS
       Process creation, memory duplication, and IPC serialization all
       cost more than thread creation. For I/O-bound tasks, threads
       (or asyncio) are usually the better choice. Reserve processes
       for work that genuinely saturates CPU cores.

    7. ZOMBIE = child exited but parent hasn't join()'d yet.
       Fix: always call p.join() or use p.exitcode to reap.
       ORPHAN = parent exited before child. Child re-parented to init.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: the Process class — start, join, daemon, and the child
#   lifecycle
#   https://docs.python.org/3/library/multiprocessing.html#the-process-class
# - Python docs: start methods — fork vs spawn vs forkserver semantics
#   https://docs.python.org/3/library/multiprocessing.html#contexts-and-start-methods
# - Python docs: programming guidelines — picklability rules and cross-
#   platform pitfalls
#   https://docs.python.org/3/library/multiprocessing.html#programming-guidelines
# =============================================================================
