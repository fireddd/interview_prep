"""
Exercise -- Day 4: Threads
============================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_04.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: In a 1:1 threading model (used by Linux/NPTL and macOS), each user
    thread maps to:
    A) A coroutine in the language runtime
    B) Exactly one kernel-level thread (lightweight process)
    C) A pool of kernel threads shared by all user threads
    D) A separate process with copy-on-write memory

Q2: Thread-local storage (TLS) is useful because:
    A) It eliminates the need for any synchronization primitives
    B) Each thread gets its own copy of a variable, avoiding shared-state bugs
    C) It stores thread data in CPU cache for faster access
    D) It allows threads to run on different machines

Q3: Which of the following is SHARED between threads in the same process?
    A) Stack pointer (RSP)
    B) Thread-local variables
    C) Heap memory and global variables
    D) Program counter (RIP)

Q4: Python's GIL (Global Interpreter Lock) means that:
    A) Python threads cannot be created at all
    B) Only one thread can execute Python bytecode at a time
    C) Threads cannot perform I/O concurrently
    D) Python processes share a single thread pool

Q5: For an HFT application, which threading concern has the MOST impact
    on tail latency?
    A) Thread creation overhead (one-time cost)
    B) Lock contention and priority inversion in critical sections
    C) Maximum number of threads the OS supports
    D) Thread naming conventions

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Linux NPTL and macOS use 1:1 mapping: each pthread corresponds to
        one kernel schedulable entity (task_struct on Linux, Mach thread on
        macOS). This gives the kernel full visibility for scheduling.

Q2 = B  TLS gives each thread private storage for variables that would
        otherwise need synchronization. Common uses: per-thread allocators,
        errno, connection handles. It does NOT eliminate all sync needs.

Q3 = C  Threads share the process address space: heap, globals, code, open
        files. Each thread has its own stack, registers (PC, SP), and TLS.

Q4 = B  The GIL serializes Python bytecode execution. Threads still run
        concurrently for I/O (the GIL is released during blocking calls).
        CPU-bound parallelism requires multiprocessing or C extensions
        that release the GIL.

Q5 = B  Lock contention causes threads to block unpredictably. Priority
        inversion (a high-priority thread waiting for a lock held by a
        low-priority thread) is a classic source of tail latency spikes
        in real-time and HFT systems.
"""

import os
import sys
import time
import threading
import queue
import multiprocessing
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Thread-Safe Counter
# =============================================================================
def exercise_1():
    """
    TODO: Implement a thread-safe counter that multiple threads increment.

    Steps:
        1. Create a shared counter starting at 0.
        2. Launch 10 threads, each incrementing the counter 100,000 times.
        3. Wait for all threads to finish.
        4. The final count MUST be exactly 1,000,000.

    Implement TWO versions:
        a. "unsafe":  no locking (demonstrate the race condition)
        b. "safe":    using threading.Lock()

    Return a dict with:
        - "unsafe_count":  final count without locks (likely < 1,000,000)
        - "safe_count":    final count with locks (must be 1,000,000)
    """
    pass


# =============================================================================
# EXERCISE 2: Producer-Consumer with Queue
# =============================================================================
def exercise_2():
    """
    TODO: Implement the classic producer-consumer pattern.

    Setup:
        - 3 producer threads, each producing 100 items (ints).
        - 2 consumer threads, each consuming until a sentinel (None) is received.
        - Use queue.Queue for thread-safe communication.

    Steps:
        1. Create a Queue.
        2. Each producer puts items (producer_id * 1000 + i) into the queue.
        3. After all producers finish, put one None sentinel per consumer.
        4. Each consumer collects items into a shared results list (use a lock).
        5. Wait for all threads to complete.

    Return a dict with:
        - "produced":  total items produced (should be 300)
        - "consumed":  total items consumed (should be 300)
        - "queue_empty": True if queue is empty at the end
    """
    pass


# =============================================================================
# EXERCISE 3: Thread Pool (Manual Implementation)
# =============================================================================
def exercise_3():
    """
    TODO: Build a simple thread pool from scratch (no concurrent.futures).

    Requirements:
        - Pool of 4 worker threads.
        - A submit(fn, *args) method that queues work.
        - Workers pull tasks from a shared Queue and execute them.
        - A shutdown() method that stops all workers gracefully.
        - Collect results via a thread-safe results list.

    Test it by submitting 20 tasks that each compute sum(range(n))
    for n in [1000, 2000, ..., 20000].

    Return a dict with:
        - "num_workers":  4
        - "num_tasks":    20
        - "results":      sorted list of computed sums
        - "all_correct":  True if all results match expected values
    """
    pass


# =============================================================================
# EXERCISE 4: Thread vs Process Benchmark
# =============================================================================
def exercise_4():
    """
    TODO: Compare threads vs processes for CPU-bound and I/O-bound work.

    CPU-bound task: Compute sum(range(2_000_000)) -- repeat 4 times.
    I/O-bound task: time.sleep(0.05) -- repeat 4 times.

    Measure wall-clock time for:
        1. "sequential":    Run 4 tasks one after another.
        2. "threaded":      Run 4 tasks in 4 threads.
        3. "multiprocess":  Run 4 tasks in 4 processes.

    Do this for BOTH the CPU-bound and I/O-bound task.

    Return a dict with:
        - "cpu_sequential_ms":   time for sequential CPU-bound
        - "cpu_threaded_ms":     time for threaded CPU-bound
        - "cpu_multiprocess_ms": time for multiprocess CPU-bound
        - "io_sequential_ms":    time for sequential I/O-bound
        - "io_threaded_ms":      time for threaded I/O-bound
        - "io_multiprocess_ms":  time for multiprocess I/O-bound
    """
    pass


# =============================================================================
# EXERCISE 5: Thread-Local Storage Demo
# =============================================================================
def exercise_5():
    """
    TODO: Demonstrate thread-local storage vs shared state.

    Steps:
        1. Create a threading.local() instance.
        2. Launch 5 threads. Each thread:
           a. Sets local_data.thread_id = threading.current_thread().name
           b. Sets local_data.counter = 0
           c. Increments local_data.counter 1000 times.
           d. Records (thread_name, local_data.counter) in a shared result list.
        3. Verify that each thread's counter is exactly 1000 (no cross-talk).

    Return a dict with:
        - "results":       list of (thread_name, counter_value) tuples
        - "all_isolated":  True if every counter == 1000
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Thread-safe counter with and without locks."""
    num_threads = 10
    increments = 100_000

    # --- Unsafe version ---
    unsafe_counter = [0]  # Mutable container for closure

    def unsafe_worker():
        for _ in range(increments):
            unsafe_counter[0] += 1

    threads = [threading.Thread(target=unsafe_worker) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    unsafe_count = unsafe_counter[0]

    # --- Safe version ---
    safe_counter = [0]
    lock = threading.Lock()

    def safe_worker():
        for _ in range(increments):
            with lock:
                safe_counter[0] += 1

    threads = [threading.Thread(target=safe_worker) for _ in range(num_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    safe_count = safe_counter[0]

    expected = num_threads * increments
    result = {
        "unsafe_count": unsafe_count,
        "safe_count": safe_count,
    }
    print("  Thread-Safe Counter:")
    print(f"    Expected:     {expected:>12,}")
    print(f"    Unsafe count: {unsafe_count:>12,}  "
          f"({'OK' if unsafe_count == expected else 'RACE CONDITION'})")
    print(f"    Safe count:   {safe_count:>12,}  "
          f"({'OK' if safe_count == expected else 'BUG'})")
    return result


def solution_2():
    """Producer-consumer with queue.Queue."""
    q = queue.Queue()
    results = []
    results_lock = threading.Lock()

    num_producers = 3
    items_per_producer = 100
    num_consumers = 2

    def producer(prod_id):
        for i in range(items_per_producer):
            q.put(prod_id * 1000 + i)

    def consumer():
        while True:
            item = q.get()
            if item is None:
                q.task_done()
                break
            with results_lock:
                results.append(item)
            q.task_done()

    # Start consumers
    consumer_threads = [
        threading.Thread(target=consumer, name=f"consumer-{i}")
        for i in range(num_consumers)
    ]
    for t in consumer_threads:
        t.start()

    # Start producers
    producer_threads = [
        threading.Thread(target=producer, args=(i,), name=f"producer-{i}")
        for i in range(num_producers)
    ]
    for t in producer_threads:
        t.start()
    for t in producer_threads:
        t.join()

    # Send sentinels
    for _ in range(num_consumers):
        q.put(None)

    for t in consumer_threads:
        t.join()

    produced = num_producers * items_per_producer
    consumed = len(results)

    result = {
        "produced": produced,
        "consumed": consumed,
        "queue_empty": q.empty(),
    }
    print("  Producer-Consumer:")
    print(f"    Produced:    {produced}")
    print(f"    Consumed:    {consumed}")
    print(f"    Queue empty: {q.empty()}")
    print(f"    Match:       {'OK' if produced == consumed else 'MISMATCH'}")
    return result


def solution_3():
    """Manual thread pool implementation."""

    class SimpleThreadPool:
        def __init__(self, num_workers):
            self._task_queue = queue.Queue()
            self._results = []
            self._results_lock = threading.Lock()
            self._workers = []
            for i in range(num_workers):
                t = threading.Thread(target=self._worker, daemon=True,
                                     name=f"pool-worker-{i}")
                t.start()
                self._workers.append(t)

        def _worker(self):
            while True:
                task = self._task_queue.get()
                if task is None:
                    self._task_queue.task_done()
                    break
                fn, args = task
                try:
                    result = fn(*args)
                    with self._results_lock:
                        self._results.append(result)
                except Exception as e:
                    with self._results_lock:
                        self._results.append(e)
                self._task_queue.task_done()

        def submit(self, fn, *args):
            self._task_queue.put((fn, args))

        def shutdown(self):
            for _ in self._workers:
                self._task_queue.put(None)
            for t in self._workers:
                t.join()

        def get_results(self):
            with self._results_lock:
                return list(self._results)

    # Test the pool
    pool = SimpleThreadPool(num_workers=4)

    def compute_sum(n):
        return sum(range(n))

    task_args = list(range(1000, 21000, 1000))  # 20 tasks
    expected = [sum(range(n)) for n in task_args]

    for n in task_args:
        pool.submit(compute_sum, n)

    pool.shutdown()
    results = sorted(pool.get_results())
    expected_sorted = sorted(expected)
    all_correct = results == expected_sorted

    result = {
        "num_workers": 4,
        "num_tasks": len(task_args),
        "results": results,
        "all_correct": all_correct,
    }
    print("  Thread Pool:")
    print(f"    Workers:      {4}")
    print(f"    Tasks:        {len(task_args)}")
    print(f"    All correct:  {all_correct}")
    print(f"    Sample results: {results[:3]}...")
    return result


def solution_4():
    """Thread vs process benchmark for CPU and I/O bound work."""

    def cpu_task():
        return sum(range(2_000_000))

    def io_task():
        time.sleep(0.05)

    def run_sequential(task, n):
        start = time.perf_counter()
        for _ in range(n):
            task()
        return (time.perf_counter() - start) * 1000

    def run_threaded(task, n):
        threads = [threading.Thread(target=task) for _ in range(n)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return (time.perf_counter() - start) * 1000

    def run_multiprocess(task, n):
        # multiprocessing requires picklable targets, so use a wrapper
        processes = [multiprocessing.Process(target=task) for _ in range(n)]
        start = time.perf_counter()
        for p in processes:
            p.start()
        for p in processes:
            p.join()
        return (time.perf_counter() - start) * 1000

    n = 4

    # CPU-bound benchmarks
    cpu_seq = run_sequential(cpu_task, n)
    cpu_thr = run_threaded(cpu_task, n)
    cpu_mp = run_multiprocess(cpu_task, n)

    # I/O-bound benchmarks
    io_seq = run_sequential(io_task, n)
    io_thr = run_threaded(io_task, n)
    io_mp = run_multiprocess(io_task, n)

    result = {
        "cpu_sequential_ms": round(cpu_seq, 1),
        "cpu_threaded_ms": round(cpu_thr, 1),
        "cpu_multiprocess_ms": round(cpu_mp, 1),
        "io_sequential_ms": round(io_seq, 1),
        "io_threaded_ms": round(io_thr, 1),
        "io_multiprocess_ms": round(io_mp, 1),
    }
    print("  Thread vs Process Benchmark:")
    print(f"    {'':20} {'Sequential':>12} {'Threaded':>12} {'Multiproc':>12}")
    print(f"    {'CPU-bound (ms)':20} {cpu_seq:>12.1f} {cpu_thr:>12.1f} {cpu_mp:>12.1f}")
    print(f"    {'I/O-bound (ms)':20} {io_seq:>12.1f} {io_thr:>12.1f} {io_mp:>12.1f}")
    print()
    print("  Key insight: Threads help I/O-bound work (GIL released during sleep).")
    print("  For CPU-bound work, multiprocessing bypasses the GIL.")
    return result


def solution_5():
    """Thread-local storage demonstration."""
    local_data = threading.local()
    results = []
    results_lock = threading.Lock()

    def worker():
        local_data.thread_id = threading.current_thread().name
        local_data.counter = 0
        for _ in range(1000):
            local_data.counter += 1
        with results_lock:
            results.append((local_data.thread_id, local_data.counter))

    threads = [
        threading.Thread(target=worker, name=f"tls-thread-{i}")
        for i in range(5)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    all_isolated = all(count == 1000 for _, count in results)

    result = {
        "results": results,
        "all_isolated": all_isolated,
    }
    print("  Thread-Local Storage:")
    for name, count in results:
        status = "OK" if count == 1000 else "CROSS-TALK!"
        print(f"    {name}: counter={count}  [{status}]")
    print(f"    All isolated: {all_isolated}")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 4: THREADS")
    print("=" * 60)

    print("\n--- Solution 1: Thread-Safe Counter ---")
    solution_1()

    print("\n--- Solution 2: Producer-Consumer ---")
    solution_2()

    print("\n--- Solution 3: Thread Pool ---")
    solution_3()

    print("\n--- Solution 4: Thread vs Process Benchmark ---")
    solution_4()

    print("\n--- Solution 5: Thread-Local Storage ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
