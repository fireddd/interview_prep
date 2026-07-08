"""
Day 28: Multiprocessing
========================

Topics Covered:
    1. multiprocessing.Process -- creating and managing OS processes
    2. Pool -- parallel map, starmap, apply_async
    3. Shared memory -- Value, Array
    4. Manager -- shared dicts, lists across processes
    5. Queue and Pipe -- inter-process communication (IPC)
    6. fork vs spawn -- start methods and their tradeoffs
    7. CPU-bound speedup -- multiprocessing vs threading benchmark

=============================================================================
1. multiprocessing.Process -- THE BASICS
=============================================================================

    Unlike threading.Thread, each Process gets its OWN Python interpreter
    and its OWN memory space. This means:

      - No GIL contention -- true parallelism on multiple CPU cores
      - No shared state by default -- variables are COPIED, not shared
      - Higher overhead -- spawning a process is slower than a thread
      - IPC required -- processes must explicitly communicate

    Creating a process:
        p = multiprocessing.Process(target=func, args=(arg1, arg2))
        p.start()     # spawns a new OS process
        p.join()      # blocks until the process terminates
        p.pid         # OS-level process ID (different from parent)

    CRITICAL: All process-spawning code MUST be inside an
    if __name__ == "__main__": guard. Without it, on spawn-based
    systems (Windows, macOS default), each child re-imports the module
    and recursively spawns processes forever.

    INTERVIEW: "When would you use multiprocessing over threading?" → Use
    multiprocessing for CPU-bound work where you need true parallelism across
    cores. Each process has its own interpreter and memory space, bypassing
    the GIL entirely. The tradeoff is higher overhead: process creation is
    slower, and inter-process communication requires serialization (pickling).

=============================================================================
2. Pool -- PARALLEL MAP FOR DATA PARALLELISM
=============================================================================

    Pool manages a fixed set of worker processes and distributes tasks:

        with multiprocessing.Pool(processes=4) as pool:
            results = pool.map(func, iterable)         # blocking, ordered
            results = pool.starmap(func, [(a,b), ...]) # multi-arg version
            async_r = pool.apply_async(func, args)     # non-blocking
            result  = async_r.get(timeout=5)           # fetch result

    Pool handles chunking, load balancing, and result collection.
    Best for: embarrassingly parallel tasks (same function, many inputs).

=============================================================================
3. SHARED MEMORY -- Value AND Array
=============================================================================

    When processes need to share a single counter or a fixed-size buffer:

        counter = multiprocessing.Value('i', 0)   # 'i' = signed int
        buffer  = multiprocessing.Array('d', 10)  # 'd' = double, size 10

    Type codes follow the array module convention:
        'i' = int, 'f' = float, 'd' = double, 'c' = char

    Access with a lock (built-in):
        with counter.get_lock():
            counter.value += 1

    These live in shared memory mapped into all child processes.

=============================================================================
4. Manager -- SHARED HIGH-LEVEL OBJECTS
=============================================================================

    Manager spawns a server process that holds Python objects. Other
    processes get proxy objects that forward operations via IPC:

        with multiprocessing.Manager() as mgr:
            shared_dict = mgr.dict()
            shared_list = mgr.list()

    Slower than Value/Array (every access is an IPC call), but supports
    arbitrary Python types: dicts, lists, Namespace, Lock, Queue, etc.

=============================================================================
5. Queue AND Pipe -- INTER-PROCESS COMMUNICATION
=============================================================================

    Queue (multi-producer, multi-consumer):
        q = multiprocessing.Queue()
        q.put(item)            # blocks if full (maxsize)
        item = q.get()         # blocks if empty
        q.get(timeout=2)       # wait up to 2 seconds

    Pipe (two-endpoint, bidirectional by default):
        parent_conn, child_conn = multiprocessing.Pipe()
        parent_conn.send(obj)
        obj = child_conn.recv()

    Queue is safer for multiple producers/consumers.
    Pipe is faster for exactly two processes (no locking overhead).

=============================================================================
6. fork vs spawn -- START METHODS
=============================================================================

    multiprocessing.set_start_method('spawn')  # call once, early

    fork (Linux default):
      + Fast -- child is a copy-on-write clone of the parent
      - Dangerous -- copies locks, file descriptors, threads in bad states
      - Can deadlock if parent had threads holding locks at fork time

    spawn (Windows/macOS default since Python 3.8+):
      + Clean -- starts a fresh interpreter, imports the module
      + Safe with threads, GUI frameworks, CUDA
      - Slower -- full interpreter startup per child
      - Arguments must be picklable

    forkserver (Linux only):
      + Compromise -- forks from a clean server process
      + Avoids the dirty-fork problem
      - Still requires picklable arguments

    Check current method:
        multiprocessing.get_start_method()

    INTERVIEW: "What is the difference between fork and spawn?" → fork
    copies the parent process via copy-on-write (fast but dangerous -- it
    clones locks, threads, and file descriptors in potentially bad states).
    spawn starts a fresh interpreter that re-imports the module (safe but
    slower, and arguments must be picklable). macOS and Windows default to
    spawn; Linux defaults to fork.
"""

import multiprocessing
import threading
import time
import os
import math


# =============================================================================
# DEMO 1: Basic Process -- Different PIDs
# =============================================================================

def _worker_show_pid(name):
    """Worker that prints its own PID and parent PID."""
    pid = os.getpid()
    ppid = os.getppid()
    print(f"    [{name}] PID={pid}  Parent PID={ppid}")
    time.sleep(0.1)
    print(f"    [{name}] Done.")


def demo_process_basic():
    """Create processes and observe that each gets a unique OS PID."""
    print("=" * 60)
    print("DEMO 1: BASIC PROCESS -- DIFFERENT PIDs")
    print("=" * 60)

    main_pid = os.getpid()
    print(f"  Main process PID: {main_pid}")
    print()

    processes = []
    for i in range(3):
        p = multiprocessing.Process(
            target=_worker_show_pid,
            args=(f"Worker-{i}",),
            name=f"Worker-{i}"
        )
        processes.append(p)

    # Start all processes
    for p in processes:
        p.start()

    # Wait for all to finish
    for p in processes:
        p.join()

    print()
    print(f"  All child processes finished.")
    print(f"  Notice: each child has a DIFFERENT PID from the main process.")
    print(f"  Unlike threads, these are separate OS processes with their")
    print(f"  own memory space, interpreter, and GIL.")
    print()


# =============================================================================
# DEMO 2: Pool.map -- Parallel Computation
# =============================================================================

def _is_prime(n):
    """Check if n is prime. Deliberately CPU-intensive for small n."""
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


def _count_primes_in_range(args):
    """Count primes in [start, end). Accepts a tuple for pool.map."""
    start, end = args
    count = 0
    for n in range(start, end):
        if _is_prime(n):
            count += 1
    return count


def demo_pool_map():
    """Use Pool.map to distribute prime counting across workers."""
    print("=" * 60)
    print("DEMO 2: POOL.MAP -- PARALLEL PRIME COUNTING")
    print("=" * 60)

    upper_bound = 200_000
    num_workers = 4
    chunk_size = upper_bound // num_workers

    # Build ranges for each worker
    ranges = []
    for i in range(num_workers):
        start = i * chunk_size
        end = (i + 1) * chunk_size if i < num_workers - 1 else upper_bound
        ranges.append((start, end))

    print(f"  Counting primes up to {upper_bound:,} using {num_workers} workers")
    print(f"  Ranges: {ranges}")

    # Sequential baseline
    t0 = time.perf_counter()
    sequential_count = _count_primes_in_range((0, upper_bound))
    seq_time = time.perf_counter() - t0

    # Parallel with Pool
    t0 = time.perf_counter()
    with multiprocessing.Pool(processes=num_workers) as pool:
        partial_counts = pool.map(_count_primes_in_range, ranges)
    pool_time = time.perf_counter() - t0

    parallel_count = sum(partial_counts)
    speedup = seq_time / pool_time if pool_time > 0 else float('inf')

    print(f"\n  Sequential: {sequential_count} primes in {seq_time:.4f}s")
    print(f"  Pool.map:   {parallel_count} primes in {pool_time:.4f}s")
    print(f"  Speedup:    {speedup:.2f}x")
    print(f"  Partial counts per worker: {partial_counts}")
    print()


# =============================================================================
# DEMO 3: Shared Memory -- Value and Array
# =============================================================================

def _increment_shared_counter(counter, num_increments):
    """Increment a shared Value with proper locking."""
    for _ in range(num_increments):
        with counter.get_lock():
            counter.value += 1


def _fill_array_segment(shared_arr, start, end, value):
    """Fill a segment of a shared Array."""
    for i in range(start, end):
        shared_arr[i] = value * (i + 1)


def demo_shared_memory():
    """Demonstrate Value and Array for shared state across processes."""
    print("=" * 60)
    print("DEMO 3: SHARED MEMORY -- VALUE AND ARRAY")
    print("=" * 60)

    # --- Part A: Shared counter with Value ---
    increments_per_process = 10_000
    num_processes = 4
    expected_total = increments_per_process * num_processes

    counter = multiprocessing.Value('i', 0)

    processes = []
    for _ in range(num_processes):
        p = multiprocessing.Process(
            target=_increment_shared_counter,
            args=(counter, increments_per_process)
        )
        processes.append(p)
        p.start()

    for p in processes:
        p.join()

    print(f"  [Value] Shared counter after {num_processes} processes x "
          f"{increments_per_process:,} increments:")
    print(f"    Expected: {expected_total:,}")
    print(f"    Actual:   {counter.value:,}")
    print(f"    Correct:  {counter.value == expected_total}")
    print()

    # --- Part B: Shared Array ---
    arr_size = 8
    shared_arr = multiprocessing.Array('d', arr_size)

    mid = arr_size // 2
    p1 = multiprocessing.Process(
        target=_fill_array_segment,
        args=(shared_arr, 0, mid, 1.0)
    )
    p2 = multiprocessing.Process(
        target=_fill_array_segment,
        args=(shared_arr, mid, arr_size, 2.0)
    )

    p1.start()
    p2.start()
    p1.join()
    p2.join()

    print(f"  [Array] Shared array filled by 2 processes:")
    print(f"    Process 1 filled indices 0-{mid-1} with multiplier 1.0")
    print(f"    Process 2 filled indices {mid}-{arr_size-1} with multiplier 2.0")
    print(f"    Result: {list(shared_arr)}")
    print()


# =============================================================================
# DEMO 4: CPU-Bound Speedup -- Multiprocessing vs Threading
# =============================================================================

def _cpu_heavy_work(n):
    """Pure CPU work: compute sum of sines. No I/O, no waiting."""
    total = 0.0
    for i in range(n):
        total += math.sin(i) * math.cos(i)
    return total


def _cpu_worker_thread(n, results, index):
    """Thread wrapper that stores result in shared list."""
    results[index] = _cpu_heavy_work(n)


def _cpu_worker_process(n):
    """Process worker that returns result (via Pool)."""
    return _cpu_heavy_work(n)


def demo_cpu_speedup():
    """Benchmark: threads vs processes for CPU-bound work.

    The GIL prevents threads from running Python bytecode in parallel,
    so threading gives NO speedup for CPU-bound tasks. Multiprocessing
    bypasses the GIL entirely since each process has its own interpreter.
    """
    print("=" * 60)
    print("DEMO 4: CPU-BOUND SPEEDUP -- MULTIPROCESSING vs THREADING")
    print("=" * 60)

    iterations = 500_000
    num_workers = 4

    # --- Sequential baseline ---
    t0 = time.perf_counter()
    for _ in range(num_workers):
        _cpu_heavy_work(iterations)
    sequential_time = time.perf_counter() - t0

    # --- Threading ---
    results_thread = [None] * num_workers
    t0 = time.perf_counter()
    threads = []
    for i in range(num_workers):
        t = threading.Thread(
            target=_cpu_worker_thread,
            args=(iterations, results_thread, i)
        )
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    threading_time = time.perf_counter() - t0

    # --- Multiprocessing ---
    t0 = time.perf_counter()
    with multiprocessing.Pool(processes=num_workers) as pool:
        results_mp = pool.map(
            _cpu_worker_process,
            [iterations] * num_workers
        )
    mp_time = time.perf_counter() - t0

    # --- Results ---
    thread_speedup = sequential_time / threading_time if threading_time > 0 else 0
    mp_speedup = sequential_time / mp_time if mp_time > 0 else 0

    print(f"\n  Task: math.sin * math.cos, {iterations:,} iterations x {num_workers} workers")
    print(f"  CPU cores available: {multiprocessing.cpu_count()}")
    print()
    print(f"  Sequential:      {sequential_time:.4f}s  (baseline)")
    print(f"  Threading:       {threading_time:.4f}s  ({thread_speedup:.2f}x)")
    print(f"  Multiprocessing: {mp_time:.4f}s  ({mp_speedup:.2f}x)")
    print()

    if thread_speedup < 1.5:
        print(f"  --> Threading gave ~NO speedup for CPU-bound work (GIL!)")
    else:
        print(f"  --> Threading showed some speedup (interpreter optimizations)")

    if mp_speedup > 1.5:
        print(f"  --> Multiprocessing achieved TRUE parallelism ({mp_speedup:.1f}x)")
    else:
        print(f"  --> Multiprocessing overhead dominated at this task size")
    print()


# =============================================================================
# DEMO 5: Queue and Pipe -- IPC Basics
# =============================================================================

def _queue_producer(q, items):
    """Put items into a multiprocessing Queue."""
    for item in items:
        q.put(item)
        time.sleep(0.05)
    q.put(None)  # sentinel


def _queue_consumer(q, name):
    """Consume items from a multiprocessing Queue until sentinel."""
    received = []
    while True:
        item = q.get()
        if item is None:
            break
        received.append(item)
    print(f"    [{name}] Received: {received}")


def demo_queue_pipe():
    """Demonstrate Queue for inter-process communication."""
    print("=" * 60)
    print("DEMO 5: QUEUE -- INTER-PROCESS COMMUNICATION")
    print("=" * 60)

    q = multiprocessing.Queue()

    producer = multiprocessing.Process(
        target=_queue_producer,
        args=(q, [10, 20, 30, 40, 50])
    )
    consumer = multiprocessing.Process(
        target=_queue_consumer,
        args=(q, "Consumer")
    )

    producer.start()
    consumer.start()

    producer.join()
    consumer.join()

    print(f"\n  Queue enables safe message passing between processes.")
    print(f"  Unlike shared memory, data is serialized (pickled) and")
    print(f"  copied -- no races, but more overhead for large objects.")
    print()


# =============================================================================
# DEMO 6: Start Method Info
# =============================================================================

def demo_start_method():
    """Show the current start method and explain implications."""
    print("=" * 60)
    print("DEMO 6: START METHOD -- fork vs spawn")
    print("=" * 60)

    method = multiprocessing.get_start_method()
    cpu_count = multiprocessing.cpu_count()

    print(f"\n  Current start method: '{method}'")
    print(f"  Available CPU cores:  {cpu_count}")
    print()

    if method == "fork":
        print("  'fork' clones the parent process (copy-on-write).")
        print("  Fast, but can be unsafe if the parent has threads or")
        print("  holds locks at fork time. Default on Linux.")
    elif method == "spawn":
        print("  'spawn' starts a fresh Python interpreter per child.")
        print("  Slower but safe with threads, GUI, and CUDA.")
        print("  Default on Windows and macOS (Python 3.8+).")
    elif method == "forkserver":
        print("  'forkserver' forks from a dedicated clean server process.")
        print("  Avoids dirty-fork issues. Linux only.")

    print()
    print("  To change:  multiprocessing.set_start_method('spawn')")
    print("  Call it once, before any Process is created.")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 28: MULTIPROCESSING")
    print("=" * 60 + "\n")

    demo_process_basic()
    demo_pool_map()
    demo_shared_memory()
    demo_cpu_speedup()
    demo_queue_pipe()
    demo_start_method()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. multiprocessing.Process creates a separate OS process with its
       own PID, memory space, and GIL -- true parallelism for CPU work.

    2. Pool.map distributes work across a fixed number of workers.
       Great for embarrassingly parallel tasks (same function, many inputs).

    3. Value and Array provide shared memory with built-in locks.
       Use for simple counters and fixed-size buffers across processes.

    4. Manager provides shared dicts/lists but is slower (IPC per access).

    5. Queue and Pipe enable message-passing IPC. Queue is safe for
       multiple producers/consumers; Pipe is faster for exactly two.

    6. Threads give NO speedup for CPU-bound work (GIL). Multiprocessing
       achieves near-linear speedup on multi-core machines.

    7. 'spawn' (macOS/Windows default) is safer than 'fork'. Always use
       if __name__ == "__main__": guards with multiprocessing code.

    Next: Day 24 -- Advanced synchronization patterns.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: multiprocessing — Process, Pool, Queue, Manager, and shared
#   memory overview
#   https://docs.python.org/3/library/multiprocessing.html
# - Python docs: start methods — fork vs spawn vs forkserver and their
#   tradeoffs
#   https://docs.python.org/3/library/multiprocessing.html#contexts-and-start-methods
# - Python docs: multiprocessing.pool — parallel map, starmap, and apply_async
#   https://docs.python.org/3/library/multiprocessing.html#module-multiprocessing.pool
# =============================================================================
