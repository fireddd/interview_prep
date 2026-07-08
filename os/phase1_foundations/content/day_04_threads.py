"""
Day 4: Threads
==============

Topics Covered:
    - Kernel threads vs user-level threads
    - 1:1, M:1, and M:N threading models
    - Thread creation and the shared address space
    - Thread-local storage (TLS)
    - Race conditions and thread scheduling
    - Thread pool patterns
    - HFT applications of threading

=============================================================================
SECTION 1: WHAT IS A THREAD?
=============================================================================

A thread is the smallest unit of execution scheduled by the OS kernel.
Every process starts with one thread (the "main thread"). Additional threads
share the same virtual address space -- heap, global variables, file
descriptors, memory-mapped regions -- but each thread gets its own:

    - Stack (local variables, return addresses)
    - Program counter / instruction pointer
    - Register set
    - Thread-local storage (TLS) slots
    - Signal mask (on some OSes)

    PROCESS ADDRESS SPACE
    +------------------------------------------------------------------+
    |  Code (text segment) -- SHARED across all threads                |
    +------------------------------------------------------------------+
    |  Global / static data -- SHARED (source of races!)               |
    +------------------------------------------------------------------+
    |  Heap (malloc/new)   -- SHARED (source of races!)                |
    +------------------------------------------------------------------+
    |  File descriptors    -- SHARED                                   |
    +------------------------------------------------------------------+
    |                                                                  |
    |  +------------+   +------------+   +------------+                |
    |  | Thread 1   |   | Thread 2   |   | Thread 3   |               |
    |  |  Stack     |   |  Stack     |   |  Stack     |   PRIVATE      |
    |  |  Registers |   |  Registers |   |  Registers |               |
    |  |  PC / IP   |   |  PC / IP   |   |  PC / IP   |               |
    |  |  TLS       |   |  TLS       |   |  TLS       |               |
    |  +------------+   +------------+   +------------+                |
    |                                                                  |
    +------------------------------------------------------------------+

Key insight: because threads share the heap and globals, communication
between threads is essentially free (just read/write memory), but
synchronization is required to prevent data corruption.

Compare with processes: each process has its OWN address space, so
inter-process communication requires explicit mechanisms (pipes, shared
memory segments, sockets, etc.).


=============================================================================
SECTION 2: KERNEL THREADS vs USER-LEVEL THREADS
=============================================================================

KERNEL THREADS (1:1 model -- used by Linux, macOS, Windows):
    - Each user thread maps to exactly one kernel schedulable entity.
    - The OS kernel is aware of every thread and schedules them.
    - A blocking syscall in one thread does NOT block other threads.
    - Context switch goes through the kernel -- more expensive (~1-5 us).
    - This is what pthread_create() gives you on Linux/macOS.

USER-LEVEL THREADS (M:1 model -- green threads, fibers):
    - Many user threads multiplex onto a single kernel thread.
    - Thread scheduling is done entirely in userspace (a library).
    - Extremely cheap to create and switch (no kernel crossing).
    - BUT: if one user thread makes a blocking syscall, ALL threads on
      that kernel thread block (the kernel only sees one thread).
    - Examples: early Java green threads, GNU Pth, some Lua coroutines.

HYBRID (M:N model):
    - M user threads multiplex onto N kernel threads (M >= N).
    - Combines benefits: cheap creation + true parallelism + blocking
      syscall doesn't stall everything.
    - Extremely complex to implement correctly.
    - Examples: Go goroutines (GOMAXPROCS kernel threads), Erlang BEAM,
      Solaris LWPs (historical).

    1:1 MODEL                M:1 MODEL              M:N MODEL
    ===========              ===========             ===========

    User    Kernel           User    Kernel          User    Kernel
    Space   Space            Space   Space           Space   Space

    T1 -----> KT1            T1 -+                   T1 -+
    T2 -----> KT2            T2 -+-> KT1             T2 -+-> KT1
    T3 -----> KT3            T3 -+                   T3 -+
                             T4 -+                   T4 -+-> KT2
                                                     T5 -+

    Pro: True               Pro: Fast               Pro: Best of
         parallelism             create/switch            both worlds
    Con: Heavier             Con: One blocks         Con: Very complex
         creation                 all                      to implement

INTERVIEW: Q: Why does Linux use the 1:1 threading model?
           A: Linux implements threads via clone(), which creates a new
              kernel task sharing the parent's address space. Each
              "thread" is a full kernel schedulable entity. This was a
              deliberate design choice by Linus Torvalds -- the NPTL
              (Native POSIX Threads Library) replaced the older
              LinuxThreads (which was also 1:1 but had quirks). The 1:1
              model is simpler to implement correctly, avoids the
              blocking-syscall problem of M:1, and modern kernels make
              thread creation fast enough (~20-50 us) that the overhead
              is acceptable. The scheduler (CFS) handles fairness.

INTERVIEW: Q: What threading model does Go use, and why does it matter
              for low-latency systems?
           A: Go uses an M:N model -- goroutines (user-level) are
              multiplexed onto OS threads by the Go runtime scheduler.
              GOMAXPROCS controls the max kernel threads. This allows
              millions of goroutines with low overhead. For HFT, the
              concern is that the Go runtime's scheduler introduces
              non-deterministic latency -- goroutine scheduling, garbage
              collection pauses, and stack growth can cause jitter. This
              is why most HFT hot paths use C/C++ with pinned kernel
              threads and no runtime overhead.


=============================================================================
SECTION 3: THREAD CREATION & SHARED ADDRESS SPACE
=============================================================================

On POSIX systems (Linux, macOS), threads are created with pthread_create().
Python's threading module wraps this via the _thread module (which calls
pthread_create under the hood on Unix).

    Thread Creation Flow:
    =====================

    Main Thread
        |
        |  threading.Thread(target=func, args=(...))
        |  t.start()
        |
        +---> pthread_create()  [kernel allocates new stack, TID]
        |         |
        |         +---> New thread begins executing func()
        |         |
        |    [both threads run concurrently]
        |         |
        |  t.join()  <--- main thread blocks until new thread finishes
        |
        v

Since threads share the address space, any mutable object (list, dict,
global variable) is visible to all threads. This is both the power and
the peril of threads.

INTERVIEW: Q: What is the difference between a thread's stack and the
              shared heap? Why does this matter for correctness?
           A: Each thread has a private stack (typically 1-8 MB,
              configurable). Local variables live on the stack and are
              private to the thread -- no race conditions on locals.
              The heap (and global/static data) is shared: any thread
              can read/write any heap object if it has a reference.
              This means two threads modifying the same list without a
              lock can corrupt it. In HFT, lock-free data structures
              (using atomics/CAS) are preferred over mutexes to avoid
              blocking and priority inversion.


=============================================================================
SECTION 4: THREAD-LOCAL STORAGE (TLS)
=============================================================================

Sometimes you want per-thread state without passing it through every
function call. Thread-local storage provides this:

    - Each thread sees its own copy of a TLS variable.
    - Writes by thread A are invisible to thread B.
    - Useful for: per-thread caches, database connections, random
      number generator state, request context in web servers.

    Thread-Local Storage Diagram:
    =============================

    +-------------------+-------------------+-------------------+
    |    Thread 1       |    Thread 2       |    Thread 3       |
    +-------------------+-------------------+-------------------+
    | tls.conn = conn_A | tls.conn = conn_B | tls.conn = conn_C |
    | tls.cache = {}    | tls.cache = {}    | tls.cache = {}    |
    | tls.req_id = 101  | tls.req_id = 202  | tls.req_id = 303  |
    +-------------------+-------------------+-------------------+
                    ^                ^                ^
                    |                |                |
               ALL INDEPENDENT -- no synchronization needed

    Python: threading.local() provides a simple TLS mechanism.
    C/C++:  __thread keyword (GCC) or thread_local (C11/C++11).


=============================================================================
SECTION 5: RACE CONDITIONS & THREAD SCHEDULING
=============================================================================

A race condition occurs when the correctness of a program depends on the
relative timing/order of thread execution. The OS scheduler can preempt a
thread at ANY instruction boundary.

    Classic Race: counter += 1 (non-atomic)
    ==========================================

    Thread A                    Thread B
    --------                    --------
    LOAD counter -> reg (0)
                                LOAD counter -> reg (0)
    ADD  reg, 1  -> reg (1)
                                ADD  reg, 1  -> reg (1)
    STORE reg -> counter (1)
                                STORE reg -> counter (1)

    Expected: counter = 2
    Actual:   counter = 1  <-- LOST UPDATE

    This interleaving is non-deterministic. It might work 999,999
    times and fail on the 1,000,000th run.

Note on Python's GIL: CPython has a Global Interpreter Lock that
prevents true parallel execution of Python bytecode. However:
    - Race conditions STILL occur because the GIL can be released
      between any two bytecodes.
    - I/O-bound threads do run concurrently (GIL released during I/O).
    - C extensions can release the GIL (numpy, etc.).
    - The GIL does NOT make your code thread-safe.

INTERVIEW: Q: "Python has the GIL, so threads are useless." True or false?
           A: False, with nuance. The GIL prevents CPU-bound parallelism
              in pure Python, but threads are very useful for I/O-bound
              workloads (network calls, file I/O, database queries) where
              threads spend most time waiting. For CPU-bound work, use
              multiprocessing or C extensions that release the GIL. In
              HFT context: Python is used for strategy research, risk
              management, and monitoring -- not the hot path. The hot
              path is C/C++ where there is no GIL and true thread
              parallelism is essential.

INTERVIEW: Q: In an HFT system, why are threads pinned to specific CPU
              cores, and what problem does this solve?
           A: Thread pinning (CPU affinity via sched_setaffinity on Linux
              or thread_policy_set on macOS) ensures a critical thread
              always runs on the same core. Benefits:
              1) Warm cache: L1/L2 caches stay hot for that thread's data.
              2) No migration overhead: the kernel won't move the thread
                 to another core (which invalidates caches).
              3) Predictable latency: eliminates scheduling jitter.
              4) NUMA locality: the thread accesses memory on its local
                 NUMA node.
              HFT firms like HRT and Jump Trading pin their market data
              and order entry threads to isolated cores (using isolcpus
              kernel parameter) so no other process can preempt them.


=============================================================================
SECTION 6: THREAD POOLS
=============================================================================

Creating and destroying threads has overhead (kernel calls, stack
allocation). A thread pool pre-creates a fixed number of worker threads
and dispatches tasks to them via a queue.

    Thread Pool Architecture:
    =========================

    Producers (submit tasks)
        |   |   |
        v   v   v
    +-------------------+
    |    Task Queue     |    <-- thread-safe queue (FIFO)
    |  [T5][T4][T3][T2] |
    +-------------------+
        |   |   |   |
        v   v   v   v
    +----+ +----+ +----+ +----+
    | W1 | | W2 | | W3 | | W4 |    <-- Worker threads (long-lived)
    +----+ +----+ +----+ +----+

    - Workers block on the queue until a task is available.
    - Avoids thread creation/destruction overhead per task.
    - Limits concurrency to prevent thread explosion.
    - Python: concurrent.futures.ThreadPoolExecutor

    In HFT: Thread pools are used for non-latency-critical paths
    (logging, risk calculation batches, position reconciliation).
    The hot path typically uses dedicated pinned threads, not pools.

=============================================================================
"""

import threading
import multiprocessing
import time
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed


def _noop():
    """Module-level no-op target for multiprocessing (must be picklable)."""
    pass


# =============================================================================
# DEMO 1: Shared Memory Space -- Threads vs Processes
# =============================================================================
def demo_1_shared_memory():
    """
    Demonstrate that threads share the same address space.
    Multiple threads append to a shared list and increment a shared counter.
    This proves threads can see each other's mutations -- no IPC needed.
    """
    print("=" * 60)
    print("DEMO 1: SHARED MEMORY SPACE")
    print("=" * 60)

    shared_list = []
    shared_counter = {"value": 0}  # dict so threads can mutate it
    lock = threading.Lock()

    def worker(thread_id, iterations):
        """Each thread appends to the shared list and increments counter."""
        for i in range(iterations):
            with lock:
                shared_list.append((thread_id, i))
                shared_counter["value"] += 1

    num_threads = 4
    iterations_per_thread = 100
    threads = []

    print(f"\nCreating {num_threads} threads, each doing {iterations_per_thread} "
          f"iterations...")
    print(f"All threads share: shared_list (id={id(shared_list):#x})")
    print(f"                   shared_counter (id={id(shared_counter):#x})")
    print(f"Main thread PID: {os.getpid()}")
    print()

    for t_id in range(num_threads):
        t = threading.Thread(target=worker, args=(t_id, iterations_per_thread))
        threads.append(t)

    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - start

    expected = num_threads * iterations_per_thread
    print(f"Shared list length : {len(shared_list)} (expected {expected})")
    print(f"Shared counter     : {shared_counter['value']} (expected {expected})")
    print(f"All in same process: PID {os.getpid()}")
    print(f"Time elapsed       : {elapsed * 1000:.2f} ms")

    # Show a sample of entries to prove interleaving
    print(f"\nFirst 8 entries in shared_list (showing thread interleaving):")
    for entry in shared_list[:8]:
        print(f"  Thread {entry[0]}, iteration {entry[1]}")

    assert len(shared_list) == expected, "Data corruption detected!"
    assert shared_counter["value"] == expected, "Counter corruption detected!"
    print("\n[OK] All assertions passed -- shared state is consistent.")
    print()


# =============================================================================
# DEMO 2: Thread vs Process Creation Overhead
# =============================================================================
def demo_2_creation_overhead():
    """
    Compare the time to create and join threads vs processes.
    Threads are much cheaper because they share the address space
    (no need to copy page tables, file descriptors, etc.).
    """
    print("=" * 60)
    print("DEMO 2: THREAD vs PROCESS CREATION OVERHEAD")
    print("=" * 60)

    num_entities = 50
    trials = 3

    # --- Measure thread creation ---
    thread_times = []
    for _ in range(trials):
        start = time.perf_counter()
        threads = []
        for _ in range(num_entities):
            t = threading.Thread(target=_noop)
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        thread_times.append(time.perf_counter() - start)
    avg_thread = sum(thread_times) / trials

    # --- Measure process creation ---
    process_times = []
    for _ in range(trials):
        start = time.perf_counter()
        procs = []
        for _ in range(num_entities):
            p = multiprocessing.Process(target=_noop)
            procs.append(p)
            p.start()
        for p in procs:
            p.join()
        process_times.append(time.perf_counter() - start)
    avg_process = sum(process_times) / trials

    per_thread_us = (avg_thread / num_entities) * 1e6
    per_process_us = (avg_process / num_entities) * 1e6
    ratio = avg_process / avg_thread if avg_thread > 0 else float('inf')

    print(f"\nCreating {num_entities} entities, averaged over {trials} trials:")
    print(f"{'Metric':<30} {'Threads':>12} {'Processes':>12}")
    print("-" * 56)
    print(f"{'Total time (ms)':<30} {avg_thread*1000:>12.2f} {avg_process*1000:>12.2f}")
    print(f"{'Per-entity (us)':<30} {per_thread_us:>12.1f} {per_process_us:>12.1f}")
    print(f"{'Ratio (process/thread)':<30} {ratio:>12.1f}x")

    print(f"\n[INSIGHT] Processes are ~{ratio:.0f}x more expensive to create.")
    print("  Threads share the address space -- the kernel only needs to")
    print("  allocate a new stack and thread control block.")
    print("  Processes require duplicating the entire virtual memory layout")
    print("  (even with copy-on-write, the page table setup is expensive).")
    print()


# =============================================================================
# DEMO 3: Thread-Local Storage
# =============================================================================
def demo_3_thread_local_storage():
    """
    Demonstrate threading.local() -- each thread gets its own copy
    of attributes on the TLS object. Thread A's writes are invisible
    to Thread B.
    """
    print("=" * 60)
    print("DEMO 3: THREAD-LOCAL STORAGE (TLS)")
    print("=" * 60)

    tls = threading.local()
    results = {}
    results_lock = threading.Lock()

    def worker(thread_id):
        """Each thread sets its own TLS attributes."""
        # Set thread-local values -- these are private to this thread
        tls.thread_id = thread_id
        tls.connection = f"db_conn_{thread_id}"
        tls.request_count = 0

        # Simulate some work with TLS
        for _ in range(10):
            tls.request_count += 1
            time.sleep(0.001)

        # Record what this thread sees
        with results_lock:
            results[thread_id] = {
                "tls_thread_id": tls.thread_id,
                "tls_connection": tls.connection,
                "tls_request_count": tls.request_count,
                "os_thread_ident": threading.current_thread().ident,
            }

    threads = []
    num_threads = 4
    print(f"\nSpawning {num_threads} threads, each with its own TLS state...\n")

    for t_id in range(num_threads):
        t = threading.Thread(target=worker, args=(t_id,))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    print(f"{'Thread':<10} {'TLS ID':<10} {'TLS Connection':<18} "
          f"{'Requests':<12} {'OS Ident'}")
    print("-" * 70)
    for t_id in sorted(results.keys()):
        r = results[t_id]
        print(f"{t_id:<10} {r['tls_thread_id']:<10} {r['tls_connection']:<18} "
              f"{r['tls_request_count']:<12} {r['os_thread_ident']}")

    # Verify isolation: each thread saw only its own state
    for t_id, r in results.items():
        assert r["tls_thread_id"] == t_id, f"TLS leak! Thread {t_id} saw wrong ID"
        assert r["tls_request_count"] == 10, f"TLS corruption in thread {t_id}"

    print(f"\n[OK] Each thread maintained independent TLS state.")
    print("  No locks needed for TLS variables -- they are inherently")
    print("  thread-safe because each thread has its own copy.")

    # Show that main thread does NOT see worker TLS
    print(f"\n  Main thread TLS check: hasattr(tls, 'thread_id') = "
          f"{hasattr(tls, 'thread_id')}")
    print("  (Main thread never set these attributes, so they don't exist here)")
    print()


# =============================================================================
# DEMO 4: Race Conditions and Thread Scheduling
# =============================================================================
def demo_4_race_conditions():
    """
    Demonstrate a race condition by having multiple threads increment
    a shared counter WITHOUT synchronization, then show the correct
    version with a lock.

    Even with CPython's GIL, races occur because the GIL can be
    released between bytecodes.
    """
    print("=" * 60)
    print("DEMO 4: RACE CONDITIONS & SCHEDULING")
    print("=" * 60)

    # --- Part A: Unsafe (no lock) ---
    class UnsafeCounter:
        def __init__(self):
            self.value = 0

        def increment(self):
            # This is NOT atomic -- it compiles to multiple bytecodes:
            #   LOAD_ATTR  value
            #   LOAD_CONST 1
            #   BINARY_ADD
            #   STORE_ATTR value
            # The GIL can switch threads between any of these.
            current = self.value
            # Artificial yield to increase chance of race
            time.sleep(0)
            self.value = current + 1

    # --- Part B: Safe (with lock) ---
    class SafeCounter:
        def __init__(self):
            self.value = 0
            self.lock = threading.Lock()

        def increment(self):
            with self.lock:
                current = self.value
                time.sleep(0)
                self.value = current + 1

    def run_counter_test(counter, label, num_threads, increments_per_thread):
        """Run increment test and return final value."""
        def worker():
            for _ in range(increments_per_thread):
                counter.increment()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start
        return counter.value, elapsed

    num_threads = 4
    increments = 50  # kept small due to sleep(0) per increment
    expected = num_threads * increments

    print(f"\n{num_threads} threads x {increments} increments = "
          f"{expected} expected total\n")

    # Run unsafe version
    unsafe = UnsafeCounter()
    unsafe_val, unsafe_time = run_counter_test(
        unsafe, "UNSAFE", num_threads, increments
    )

    # Run safe version
    safe = SafeCounter()
    safe_val, safe_time = run_counter_test(
        safe, "SAFE", num_threads, increments
    )

    print(f"{'Version':<12} {'Final Value':>12} {'Expected':>10} "
          f"{'Correct?':>10} {'Time (ms)':>10}")
    print("-" * 58)
    print(f"{'No Lock':<12} {unsafe_val:>12} {expected:>10} "
          f"{'YES' if unsafe_val == expected else 'NO !!!':>10} "
          f"{unsafe_time*1000:>10.1f}")
    print(f"{'With Lock':<12} {safe_val:>12} {expected:>10} "
          f"{'YES' if safe_val == expected else 'NO !!!':>10} "
          f"{safe_time*1000:>10.1f}")

    if unsafe_val != expected:
        lost = expected - unsafe_val
        print(f"\n[RACE DETECTED] {lost} increments lost without lock!")
        print("  This is a classic lost-update bug. In HFT, a lost update")
        print("  on a position counter could mean incorrect risk exposure.")
    else:
        print(f"\n[NOTE] No race observed this run -- races are probabilistic.")
        print("  Doesn't mean the code is safe! Run again or increase load.")

    assert safe_val == expected, "Lock-protected counter should be exact!"
    print(f"\n[OK] Lock-protected counter is always correct: {safe_val}")
    print()


# =============================================================================
# DEMO 5: Thread Pool Pattern
# =============================================================================
def demo_5_thread_pool():
    """
    Demonstrate the thread pool pattern using concurrent.futures.
    A pool of worker threads processes tasks from a queue, avoiding
    repeated thread creation/destruction overhead.
    """
    print("=" * 60)
    print("DEMO 5: THREAD POOL PATTERN")
    print("=" * 60)

    def simulate_io_task(task_id, duration_ms):
        """Simulate an I/O-bound task (e.g., network call, disk read)."""
        thread_name = threading.current_thread().name
        start = time.perf_counter()
        time.sleep(duration_ms / 1000.0)
        elapsed_ms = (time.perf_counter() - start) * 1000
        return {
            "task_id": task_id,
            "thread": thread_name,
            "requested_ms": duration_ms,
            "actual_ms": round(elapsed_ms, 1),
        }

    num_tasks = 12
    pool_size = 4
    task_duration_ms = 50

    print(f"\nSubmitting {num_tasks} tasks to a pool of {pool_size} workers")
    print(f"Each task simulates {task_duration_ms}ms of I/O\n")

    # --- Thread Pool execution ---
    pool_start = time.perf_counter()
    results = []

    with ThreadPoolExecutor(max_workers=pool_size, thread_name_prefix="Pool") as pool:
        futures = {
            pool.submit(simulate_io_task, i, task_duration_ms): i
            for i in range(num_tasks)
        }
        for future in as_completed(futures):
            results.append(future.result())

    pool_elapsed = time.perf_counter() - pool_start

    # --- Sequential baseline ---
    seq_start = time.perf_counter()
    for i in range(num_tasks):
        simulate_io_task(i, task_duration_ms)
    seq_elapsed = time.perf_counter() - seq_start

    # Display results
    results.sort(key=lambda r: r["task_id"])

    print(f"{'Task':<6} {'Worker Thread':<25} {'Duration (ms)':>14}")
    print("-" * 48)
    for r in results:
        print(f"{r['task_id']:<6} {r['thread']:<25} {r['actual_ms']:>14.1f}")

    # Show thread reuse
    unique_threads = set(r["thread"] for r in results)
    print(f"\nUnique worker threads used: {len(unique_threads)} "
          f"(pool size = {pool_size})")
    for tname in sorted(unique_threads):
        count = sum(1 for r in results if r["thread"] == tname)
        print(f"  {tname}: handled {count} tasks")

    # Performance summary
    theoretical_sequential = num_tasks * task_duration_ms
    print(f"\n{'Metric':<35} {'Value':>10}")
    print("-" * 47)
    print(f"{'Sequential time (ms)':<35} {seq_elapsed*1000:>10.1f}")
    print(f"{'Thread pool time (ms)':<35} {pool_elapsed*1000:>10.1f}")
    print(f"{'Speedup':<35} {seq_elapsed/pool_elapsed:>10.1f}x")
    print(f"{'Theoretical max speedup':<35} {pool_size:>10.1f}x")
    print(f"{'Efficiency':<35} "
          f"{(seq_elapsed/pool_elapsed/pool_size)*100:>9.1f}%")

    print(f"\n[INSIGHT] With {pool_size} workers and I/O-bound tasks, we get")
    print(f"  ~{seq_elapsed/pool_elapsed:.1f}x speedup. Workers are reused across "
          f"tasks,")
    print(f"  avoiding the overhead of creating {num_tasks} threads.")
    print()


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  DAY 4: THREADS")
    print("=" * 60 + "\n")

    demo_1_shared_memory()
    demo_2_creation_overhead()
    demo_3_thread_local_storage()
    demo_4_race_conditions()
    demo_5_thread_pool()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. THREADS SHARE MEMORY: All threads in a process share the heap,
       globals, and file descriptors. Only the stack, registers, and
       TLS are private. This makes communication fast but requires
       synchronization.

    2. 1:1 MODEL DOMINATES: Linux and macOS use 1:1 threading (each
       thread = one kernel schedulable entity). M:N models (Go, Erlang)
       trade determinism for scalability -- not ideal for HFT hot paths.

    3. CREATION COST: Threads are 10-100x cheaper to create than
       processes (no address space duplication). Thread pools amortize
       even this cost by reusing workers.

    4. THREAD-LOCAL STORAGE: Use threading.local() for per-thread state
       that doesn't need synchronization. Common in connection pools,
       per-thread caches, and request contexts.

    5. RACES ARE SILENT KILLERS: A race condition can produce correct
       results 99.999% of the time and corrupt data on the one run
       that matters. Always use locks, atomics, or lock-free structures
       for shared mutable state.

    6. HFT THREADING: Every HFT engine is multi-threaded. The market
       data thread, strategy thread, and order entry thread are
       typically pinned to isolated cores with pre-allocated memory.
       Understanding the threading model is not academic -- it directly
       impacts whether your system can achieve sub-microsecond latency.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, Ch. 26 "Concurrency: An Introduction" — what a thread is, the
#   shared address space, and how race conditions arise.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/threads-intro.pdf
# - pthreads(7) — the POSIX threads API and Linux's 1:1 (NPTL) model.
#   https://man7.org/linux/man-pages/man7/pthreads.7.html
# - clone(2) — the syscall that creates a thread sharing the address
#   space (CLONE_VM, CLONE_FILES, ...).
#   https://man7.org/linux/man-pages/man2/clone.2.html
# =============================================================================
