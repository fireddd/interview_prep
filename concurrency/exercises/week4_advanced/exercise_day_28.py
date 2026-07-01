"""
Exercise -- Day 28: Multiprocessing
=====================================

The multiprocessing module lets you sidestep the GIL by spawning separate
OS processes, each with its own Python interpreter and memory space.  This
makes it ideal for CPU-bound work where threading offers no real speedup.

Key concepts covered:
  - multiprocessing.Pool for parallel map/apply
  - Shared memory with multiprocessing.Value
  - multiprocessing.Manager for shared data structures
  - Comparing threads vs processes on CPU-bound tasks

==========================================================================
QUIZ  (5 multiple-choice questions)
==========================================================================

Q1.  Why does multiprocessing achieve true parallelism while threading
     does not for CPU-bound Python code?

     A) Threads cannot be created on modern operating systems
     B) Each process has its own GIL, so they run independently
     C) multiprocessing uses async/await internally
     D) Threads always run on a single CPU core

Q2.  What does Pool.map() return?

     A) A generator that yields results lazily
     B) A list of results in the same order as the input iterable
     C) A dictionary mapping inputs to outputs
     D) None -- results are stored in shared memory

Q3.  Which synchronization primitive should you use with
     multiprocessing.Value to prevent race conditions?

     A) threading.Lock
     B) The Value's built-in lock (value.get_lock())
     C) asyncio.Lock
     D) No lock is ever needed for Value

Q4.  What is the purpose of multiprocessing.Manager?

     A) To monitor CPU usage across processes
     B) To provide shared objects (lists, dicts) accessible by
        multiple processes via a proxy server process
     C) To schedule processes on specific CPU cores
     D) To replace the need for if __name__ == "__main__"

Q5.  Why is the  if __name__ == "__main__"  guard essential when using
     multiprocessing on Windows and macOS (spawn start method)?

     A) It makes the script run faster
     B) Without it, child processes re-import the module and
        recursively spawn new processes
     C) Python syntax requires it for all scripts
     D) It enables the GIL in child processes

Answers:  Q1=B, Q2=B, Q3=B, Q4=B, Q5=B

==========================================================================
EXERCISES
==========================================================================
"""

import multiprocessing
import time
import math
import threading


# ---------------------------------------------------------------------------
# Helper: check whether a number is prime
# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

def is_prime(n: int) -> bool:
    """Return True if n is a prime number."""
    if n < 2:
        return False
    if n < 4:
        return True
    if n % 2 == 0 or n % 3 == 0:
        return False
    i = 5
    while i * i <= n:
        if n % i == 0 or n % (i + 2) == 0:
            return False
        i += 6
    return True


# ---------------------------------------------------------------------------
# Exercise 1 -- Parallel Prime Counting with Pool
# ---------------------------------------------------------------------------
# Use multiprocessing.Pool to count how many primes exist in range(2, N).
# Split the range into chunks, have each worker count primes in its chunk,
# then sum the results.
#
# Requirements:
#   - Write a function  count_primes_in_range(args)  that takes a tuple
#     (start, end) and returns the count of primes in range(start, end).
#   - Write  parallel_prime_count(n, num_workers=4)  that divides
#     range(2, n) among workers and returns the total prime count.
# ---------------------------------------------------------------------------

def count_primes_in_range(args):
    """Count primes in range(start, end). Accepts a tuple for Pool.map."""
    # TODO: unpack args into start, end; count and return primes
    pass


def parallel_prime_count(n, num_workers=4):
    """Count primes in range(2, n) using a Pool of num_workers."""
    # TODO: divide the range, use Pool.map, sum results
    pass


# ---------------------------------------------------------------------------
# Exercise 2 -- Shared Memory Counter
# ---------------------------------------------------------------------------
# Use multiprocessing.Value to create a shared integer counter.
# Spawn several processes that each increment the counter many times.
# Use the Value's lock to prevent race conditions.
#
# Requirements:
#   - Write  increment_shared(counter, times)  that increments
#     the counter `times` times while holding its lock.
#   - Write  shared_counter_demo(num_procs=4, increments=1000)  that
#     creates a Value('i', 0), spawns processes, joins them,
#     and returns the final counter value.
# ---------------------------------------------------------------------------

def increment_shared(counter, times):
    """Increment a shared multiprocessing.Value `times` times."""
    # TODO: use counter.get_lock() to safely increment
    pass


def shared_counter_demo(num_procs=4, increments=1000):
    """Spawn processes that increment a shared counter and return its value."""
    # TODO: create Value, spawn processes, join, return counter.value
    pass


# ---------------------------------------------------------------------------
# Exercise 3 -- Manager Dict Across Processes
# ---------------------------------------------------------------------------
# Use multiprocessing.Manager to share a dictionary across processes.
# Each process writes its PID and a computed result into the shared dict.
#
# Requirements:
#   - Write  worker_with_manager(shared_dict, key, value)  that sets
#     shared_dict[key] = value.
#   - Write  manager_dict_demo(num_procs=4)  that creates a Manager dict,
#     spawns processes where each writes {"process_<i>": i * i},
#     then returns the dict as a plain Python dict.
# ---------------------------------------------------------------------------

def worker_with_manager(shared_dict, key, value):
    """Write a key-value pair into a Manager dict."""
    # TODO: set shared_dict[key] = value
    pass


def manager_dict_demo(num_procs=4):
    """Demonstrate Manager dict shared across processes."""
    # TODO: create Manager, spawn processes, join, return dict(shared_dict)
    pass


# ---------------------------------------------------------------------------
# Exercise 4 -- Compare Threads vs Processes for CPU Work
# ---------------------------------------------------------------------------
# Time a CPU-bound task (summing is_prime checks) using:
#   a) sequential execution
#   b) threading.Thread
#   c) multiprocessing.Process (or Pool)
#
# Requirements:
#   - Write  cpu_work(start, end)  that returns count of primes in range.
#   - Write  compare_threads_vs_processes(n, num_workers=4)  that runs
#     the task three ways and returns a dict:
#       {"sequential": time_s, "threaded": time_t, "multiprocess": time_m}
# ---------------------------------------------------------------------------

def cpu_work(start, end):
    """Return count of primes in range(start, end)."""
    # TODO: iterate and count primes
    pass


def compare_threads_vs_processes(n=200_000, num_workers=4):
    """Compare sequential, threaded, and multiprocess prime counting."""
    # TODO: time all three approaches and return dict of elapsed times
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def count_primes_in_range_solution(args):
    start, end = args
    count = 0
    for num in range(start, end):
        if is_prime(num):
            count += 1
    return count


def parallel_prime_count_solution(n, num_workers=4):
    chunk_size = (n - 2) // num_workers
    ranges = []
    for i in range(num_workers):
        start = 2 + i * chunk_size
        end = start + chunk_size if i < num_workers - 1 else n
        ranges.append((start, end))
    with multiprocessing.Pool(processes=num_workers) as pool:
        results = pool.map(count_primes_in_range_solution, ranges)
    return sum(results)


def increment_shared_solution(counter, times):
    for _ in range(times):
        with counter.get_lock():
            counter.value += 1


def shared_counter_demo_solution(num_procs=4, increments=1000):
    counter = multiprocessing.Value('i', 0)
    processes = []
    for _ in range(num_procs):
        p = multiprocessing.Process(
            target=increment_shared_solution,
            args=(counter, increments),
        )
        processes.append(p)
        p.start()
    for p in processes:
        p.join()
    return counter.value


def worker_with_manager_solution(shared_dict, key, value):
    shared_dict[key] = value


def manager_dict_demo_solution(num_procs=4):
    with multiprocessing.Manager() as manager:
        shared_dict = manager.dict()
        processes = []
        for i in range(num_procs):
            p = multiprocessing.Process(
                target=worker_with_manager_solution,
                args=(shared_dict, f"process_{i}", i * i),
            )
            processes.append(p)
            p.start()
        for p in processes:
            p.join()
        return dict(shared_dict)


def cpu_work_solution(start, end):
    count = 0
    for num in range(start, end):
        if is_prime(num):
            count += 1
    return count


def compare_threads_vs_processes_solution(n=200_000, num_workers=4):
    chunk_size = (n - 2) // num_workers
    ranges = []
    for i in range(num_workers):
        s = 2 + i * chunk_size
        e = s + chunk_size if i < num_workers - 1 else n
        ranges.append((s, e))

    # Sequential
    t0 = time.time()
    cpu_work_solution(2, n)
    time_seq = time.time() - t0

    # Threaded
    t0 = time.time()
    threads = []
    for s, e in ranges:
        t = threading.Thread(target=cpu_work_solution, args=(s, e))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    time_thr = time.time() - t0

    # Multiprocess
    t0 = time.time()
    with multiprocessing.Pool(processes=num_workers) as pool:
        pool.map(count_primes_in_range_solution, ranges)
    time_mp = time.time() - t0

    return {
        "sequential": round(time_seq, 4),
        "threaded": round(time_thr, 4),
        "multiprocess": round(time_mp, 4),
    }


# ==========================================================================
# Main -- run the solutions to verify correctness
# ==========================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  Day 23: Multiprocessing -- Running Solutions")
    print("=" * 60)

    # Exercise 1
    print("\n--- Exercise 1: Parallel Prime Counting ---")
    N = 100_000
    total = parallel_prime_count_solution(N, num_workers=4)
    print(f"  Primes below {N:,}: {total}")

    # Exercise 2
    print("\n--- Exercise 2: Shared Memory Counter ---")
    expected = 4 * 1000
    result = shared_counter_demo_solution(num_procs=4, increments=1000)
    status = "PASS" if result == expected else "FAIL"
    print(f"  Counter value: {result}  (expected {expected}) [{status}]")

    # Exercise 3
    print("\n--- Exercise 3: Manager Dict ---")
    d = manager_dict_demo_solution(num_procs=4)
    print(f"  Shared dict: {d}")
    status = "PASS" if len(d) == 4 else "FAIL"
    print(f"  Entries: {len(d)}  (expected 4) [{status}]")

    # Exercise 4
    print("\n--- Exercise 4: Threads vs Processes ---")
    timings = compare_threads_vs_processes_solution(n=200_000, num_workers=4)
    print(f"  Sequential:    {timings['sequential']:.4f}s")
    print(f"  Threaded:      {timings['threaded']:.4f}s")
    print(f"  Multiprocess:  {timings['multiprocess']:.4f}s")
    if timings["multiprocess"] < timings["sequential"]:
        print("  --> Multiprocessing was faster than sequential (expected).")
    if timings["threaded"] >= timings["sequential"] * 0.7:
        print("  --> Threading gave little speedup for CPU work (GIL effect).")

    print("\n" + "=" * 60)
    print("  All exercises complete.")
    print("=" * 60)
