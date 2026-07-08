"""
Day 29: Threads vs Processes -- Quantitative Decision Making
=============================================================

Day 30 gave you a decision tree: "I/O-bound → threads/async, CPU-bound →
processes."  That is necessary but not sufficient.  Real-world questions
sound like:

    "I have 8 cores.  Should I use 1 process with 8 threads or 8 processes
     with 1 thread each?"

    "My web scraper downloads and parses.  Where do I draw the line?"

    "Is the memory overhead of 8 processes worth it?"

This lesson replaces gut feel with NUMBERS.

=============================================================================
1. MEMORY OVERHEAD: THREADS vs PROCESSES
=============================================================================

    Threads:
      - Each thread adds ~64 KB of stack space (configurable via
        threading.stack_size()).
      - All threads share the process's heap, code, and file descriptors.
      - 100 threads ≈ 6.4 MB of stack overhead + minimal kernel structs.

    Processes:
      - Each process gets a COPY of the parent's memory space.
      - On fork (Linux): copy-on-write (CoW) -- pages are shared until
        modified, then copied.  So 8 processes of a 200 MB program don't
        use 1.6 GB immediately, but they can as they mutate state.
      - On spawn (macOS/Windows): full fresh interpreter.  Overhead is
        the interpreter + imported modules (~30-50 MB per process).
      - Each process also carries its own GIL, file descriptor table,
        and signal handlers.

    Rule of thumb:
      Threads:  ~100 KB per thread  (stack + kernel struct)
      Processes: ~30-50 MB per process (interpreter + imports)
      → Processes are ~300-500x more expensive to create and maintain.

=============================================================================
2. CONTEXT SWITCHING COST
=============================================================================

    Thread context switch (same process):
      - Save/restore registers, stack pointer, program counter.
      - TLB (translation lookaside buffer) is NOT flushed -- same address
        space.
      - Cost: ~1-10 μs on modern hardware.

    Process context switch:
      - Same register save/restore PLUS TLB flush (different address space).
      - CPU caches (L1/L2) become cold -- cache misses spike.
      - Cost: ~10-100 μs, PLUS the indirect cost of cache misses.

    Why this matters:
      If tasks are small and switch frequently (many short I/O waits),
      process switching overhead adds up.  Threads (or async) dominate
      for fine-grained interleaving.

=============================================================================
3. THE GIL AND THE "1x8 vs 8x1" QUESTION
=============================================================================

    Scenario: 8-core CPU, 8 units of work.

    Case A: CPU-bound work (number crunching, image processing)
      - 1 process × 8 threads:
          The GIL serializes all 8 threads → only 1 core utilized.
          Actual speedup: ~1x (or worse due to GIL contention overhead).
      - 8 processes × 1 thread:
          Each process has its own GIL → all 8 cores utilized.
          Actual speedup: ~7-8x (limited by Amdahl's law, IPC overhead).
      WINNER: 8 processes.

    Case B: I/O-bound work (HTTP requests, database queries)
      - 1 process × 8 threads:
          GIL is released during I/O → all 8 threads make progress.
          Memory: low (~800 KB total stack overhead).
          Speedup: near 8x for pure I/O workloads.
      - 8 processes × 1 thread:
          Also works, but 8× interpreter memory overhead (~240-400 MB).
          IPC needed to aggregate results (serialization cost).
      WINNER: 1 process × 8 threads (simpler, lighter).

    Case C: Mixed workload (download + parse + compute)
      - Neither pure model wins.  The answer is a HYBRID pipeline
        (covered in Day 55).
      - General rule: use threads/async for the I/O stage, processes
        for the CPU stage.

=============================================================================
4. THREAD COUNT TUNING
=============================================================================

    For I/O-bound work (all waiting, no CPU):
      Optimal threads ≈ (num_connections * avg_wait_time) / avg_compute_time
      In practice: start at 2 * cpu_count, increase until throughput
      plateaus.  Going too high wastes memory and increases scheduling
      jitter.

    For CPU-bound work (with threads, e.g., C extensions that release GIL):
      Optimal threads = cpu_count.  More threads just contend on cores.

    For processes:
      Optimal processes = cpu_count for CPU work.
      More processes than cores means context switching with no benefit.

    For asyncio:
      "Threads" = 1.  Concurrency is bounded by the number of tasks, not
      threads.  The bottleneck moves to: kernel socket buffers, DNS
      resolution, and the event loop's callback processing speed.

    BRIAN GOETZ FORMULA (from "Java Concurrency in Practice"):
      For mixed workloads (CPU + I/O):

          N_threads = N_cpu × U_cpu × (1 + W/C)

      where:
        N_cpu = number of CPU cores (os.cpu_count())
        U_cpu = target CPU utilization (0.0 to 1.0, usually ~0.8)
        W     = average WAIT time per task (I/O, sleep, network)
        C     = average COMPUTE time per task (CPU work)

      Examples on an 8-core machine:
        Pure I/O (W/C = 50): 8 × 0.8 × 51 = 326 threads
        Balanced (W/C = 1):  8 × 0.8 × 2  = 12.8 → 13 threads
        Pure CPU (W/C = 0):  8 × 0.8 × 1  = 6.4 → 6 threads

=============================================================================
4b. USER-LEVEL vs KERNEL-LEVEL THREADS (GREEN THREADS)
=============================================================================

    KERNEL-LEVEL THREADS (1:1 model):
      - Created and scheduled by the OS kernel.
      - The kernel sees each thread and can schedule them on different cores.
      - Context switch requires kernel mode transition (~1-10 μs).
      - Python's threading.Thread uses kernel-level threads (pthreads).

    USER-LEVEL THREADS (N:1 model, "green threads"):
      - Created and scheduled in user space by a runtime library.
      - The kernel sees ONE process; it cannot schedule green threads
        on multiple cores.
      - Context switch is fast (~100 ns, no kernel involvement).
      - But: if one green thread makes a blocking syscall, ALL are blocked.
      - Example: early Java green threads, Ruby fibers.

    HYBRID (M:N model):
      - M user-level threads multiplexed onto N kernel threads.
      - Runtime schedules user threads; kernel schedules kernel threads.
      - Best of both: lightweight + true parallelism.
      - Examples: Go goroutines (GOMAXPROCS kernel threads), Erlang processes.

    Python's model:
      - threading.Thread → 1:1 (kernel-level, via pthreads)
      - asyncio coroutines → N:1 on a single thread (cooperative, not
        preemptive; not exactly green threads, but similar in spirit)
      - gevent monkey-patches → green threads via libev/libuv

    INTERVIEW: "What are green threads?" → User-space threads scheduled
    by the runtime, not the kernel. Cheaper to create/switch, but can't
    use multiple cores without kernel threads underneath (M:N model).

=============================================================================
4c. HYPER-THREADING (SMT) AWARENESS (was 4b)
=============================================================================

    Modern CPUs report MORE logical cores than physical cores:
      os.cpu_count() on a 6-core/12-thread CPU → 12.

    But hyper-threaded (HT) siblings SHARE the same execution units,
    L1/L2 cache, and TLB.  Two HT siblings can share resources, not
    double them.

    Rules:
      - For CPU-BOUND work: use physical core count, not logical.
        HT gives ~0-30% benefit for CPU work (not 2×).
      - For I/O-BOUND work: logical core count is fine as a baseline.
      - To get physical count on Linux:
          lscpu | grep "Core(s) per socket"
        In Python (Linux):
          len(os.sched_getaffinity(0))  → logical cores
          Physical: parse /proc/cpuinfo or use psutil.cpu_count(logical=False)

    INTERVIEW: "You have 8 logical cores (4 physical + HT).  How many
    process pool workers for CPU-bound work?"
    → 4 (physical cores).  HT siblings compete for the same ALU/FPU.

=============================================================================
4d. WORK STEALING AND LOAD BALANCING
=============================================================================

    When tasks have variable execution time, some workers finish early
    and sit idle while others are still busy.  This is LOAD IMBALANCE.

    WORK STEALING:
      - Each worker has its own task queue (deque).
      - When a worker's queue is empty, it "steals" tasks from the
        TAIL of another worker's deque.
      - Stealer takes from the tail; owner works from the head.
        → minimal contention (different ends of the deque).

    Python's ThreadPoolExecutor and ProcessPoolExecutor do NOT use
    work stealing.  They use a shared queue (all workers pull from one).
    This works fine for many cases but can bottleneck under high throughput.

    concurrent.futures work distribution:
      - submit(): adds to a shared queue.
      - Workers pull tasks in FIFO order.
      - If tasks are uniform length, this is fair and efficient.
      - If tasks vary wildly, some workers finish early.

    To simulate work stealing in Python:
      - Use map() with chunksize=1 (default for ThreadPoolExecutor).
      - Or use multiprocessing.Pool with imap_unordered().
      - Or build a custom work-stealing deque (rarely needed in Python).

    COOPERATIVE vs PREEMPTIVE:
      - Threading in Python: PREEMPTIVE.  The OS scheduler switches
        threads after a time slice (~1-10 ms).  Threads have no control
        over when they're preempted.
      - asyncio: COOPERATIVE.  Coroutines yield control explicitly at
        `await` points.  A coroutine that never awaits blocks the loop.
      - Processes: PREEMPTIVE (OS-level scheduling, same as threads).

=============================================================================
5. AMDAHL'S LAW -- THE CEILING ON SPEEDUP
=============================================================================

    If a fraction P of your program is parallelizable and (1-P) is serial:

        Max speedup = 1 / ((1 - P) + P/N)

    where N = number of parallel workers.

    Example: if 90% of your code is parallelizable:
        N=8:  max speedup = 1 / (0.1 + 0.9/8) = ~4.7x   (not 8x!)
        N=16: max speedup = 1 / (0.1 + 0.9/16) = ~6.4x  (not 16x!)
        N=∞:  max speedup = 1 / 0.1 = 10x

    The serial fraction is the BOTTLENECK.  Before adding more workers,
    identify and minimize the serial portion (locks, aggregation, I/O
    setup, result collection).
"""

import threading
import multiprocessing
import os
import time
import math
import sys
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor


# ---------------------------------------------------------------------------
# Demo 1: Measure actual memory overhead
# ---------------------------------------------------------------------------

def demo_memory_overhead():
    """Measure and compare the memory cost of threads vs processes."""

    print("=" * 65)
    print("DEMO 1: Memory Overhead -- Threads vs Processes")
    print("=" * 65)

    try:
        import resource
        can_measure = True
    except ImportError:
        can_measure = False

    # -- Thread memory --
    barriers = threading.Barrier(parties=1)  # dummy
    thread_stack_size = threading.stack_size() or 524288  # default 512 KB

    print(f"  Thread stack size: {thread_stack_size / 1024:.0f} KB")
    print(f"  Estimated overhead for 8 threads:  "
          f"{8 * thread_stack_size / (1024**2):.1f} MB (stack only)")
    print(f"  Estimated overhead for 100 threads: "
          f"{100 * thread_stack_size / (1024**2):.1f} MB (stack only)")

    # -- Process memory --
    print(f"\n  Process start method: {multiprocessing.get_start_method()}")

    if can_measure:
        baseline_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            baseline_mb = baseline_kb / (1024 * 1024)
        else:
            baseline_mb = baseline_kb / 1024

        print(f"  Current process RSS: ~{baseline_mb:.0f} MB")
        print(f"  Estimated overhead for 8 processes:  "
              f"~{8 * baseline_mb:.0f} MB (before CoW savings)")
    else:
        print(f"  (resource module unavailable on this platform)")

    print(f"""
  KEY INSIGHT:
    If you have 1 GB of imported data/models in your process, and you
    spawn 8 worker processes with 'spawn' start method, you could use
    up to 8 GB of RAM.  With 'fork' + copy-on-write, it's ~1 GB until
    you start modifying data.

    Threads share all of this memory at zero extra cost.
    Processes duplicate it.
""")


# ---------------------------------------------------------------------------
# Demo 2: The 1×8 vs 8×1 benchmark
# ---------------------------------------------------------------------------

def _cpu_work(n):
    """Pure CPU: compute sum of sines."""
    total = 0.0
    for i in range(n):
        total += math.sin(i)
    return total


def _io_work(duration):
    """Simulated I/O: sleep."""
    time.sleep(duration)
    return duration


def demo_1x8_vs_8x1():
    """Benchmark 1 process × 8 threads vs 8 processes × 1 thread for
    both CPU-bound and I/O-bound workloads."""

    print("=" * 65)
    print("DEMO 2: 1×8 Threads vs 8×1 Processes")
    print("=" * 65)

    cores = os.cpu_count() or 4
    workers = min(8, cores)
    iterations = 500_000

    print(f"  CPU cores: {cores}")
    print(f"  Workers:   {workers}")
    print(f"  Work per unit: {iterations:,} iterations (CPU) / 100ms sleep (I/O)")

    # --- CPU-bound ---
    print(f"\n  [ CPU-BOUND: {workers} units of {iterations:,} iterations ]")

    # Sequential baseline
    t0 = time.perf_counter()
    for _ in range(workers):
        _cpu_work(iterations)
    seq_cpu = time.perf_counter() - t0

    # 1 process × N threads
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_cpu_work, [iterations] * workers))
    thread_cpu = time.perf_counter() - t0

    # N processes × 1 thread
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_cpu_work, [iterations] * workers))
    proc_cpu = time.perf_counter() - t0

    print(f"    {'Model':<30} {'Time':>8} {'Speedup':>8}")
    print(f"    {'-'*30} {'-'*8} {'-'*8}")
    print(f"    {'Sequential':<30} {seq_cpu:>7.3f}s {'1.00x':>8}")
    print(f"    {'1 proc × {0} threads'.format(workers):<30} "
          f"{thread_cpu:>7.3f}s {seq_cpu/thread_cpu:>7.2f}x")
    print(f"    {'{0} procs × 1 thread'.format(workers):<30} "
          f"{proc_cpu:>7.3f}s {seq_cpu/proc_cpu:>7.2f}x")

    if thread_cpu > seq_cpu * 0.9:
        print(f"    --> Threads show ~1x speedup: GIL blocks CPU parallelism")
    print(f"    --> Processes achieve real speedup via separate GILs")

    # --- I/O-bound ---
    io_duration = 0.1
    print(f"\n  [ I/O-BOUND: {workers} units of {io_duration}s sleep each ]")

    t0 = time.perf_counter()
    for _ in range(workers):
        _io_work(io_duration)
    seq_io = time.perf_counter() - t0

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_io_work, [io_duration] * workers))
    thread_io = time.perf_counter() - t0

    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_io_work, [io_duration] * workers))
    proc_io = time.perf_counter() - t0

    print(f"    {'Model':<30} {'Time':>8} {'Speedup':>8}")
    print(f"    {'-'*30} {'-'*8} {'-'*8}")
    print(f"    {'Sequential':<30} {seq_io:>7.3f}s {'1.00x':>8}")
    print(f"    {'1 proc × {0} threads'.format(workers):<30} "
          f"{thread_io:>7.3f}s {seq_io/thread_io:>7.2f}x")
    print(f"    {'{0} procs × 1 thread'.format(workers):<30} "
          f"{proc_io:>7.3f}s {seq_io/proc_io:>7.2f}x")

    print(f"    --> Both achieve ~{workers}x for I/O, but threads use")
    print(f"        ~{workers * 100} KB vs processes ~{workers * 40} MB")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Amdahl's Law visualisation
# ---------------------------------------------------------------------------

def demo_amdahls_law():
    """Calculate and display Amdahl's Law speedup for different serial
    fractions and worker counts."""

    print("=" * 65)
    print("DEMO 3: Amdahl's Law -- The Ceiling on Parallel Speedup")
    print("=" * 65)

    serial_fractions = [0.01, 0.05, 0.10, 0.25, 0.50]
    worker_counts = [2, 4, 8, 16, 64, 256]

    print(f"\n    {'Serial %':<10}", end="")
    for n in worker_counts:
        print(f"  {'N=' + str(n):>7}", end="")
    print(f"  {'N=∞':>7}")
    print(f"    {'-'*10}", end="")
    for _ in worker_counts:
        print(f"  {'-'*7}", end="")
    print(f"  {'-'*7}")

    for s in serial_fractions:
        print(f"    {s*100:>7.0f}%  ", end="")
        for n in worker_counts:
            speedup = 1 / (s + (1 - s) / n)
            print(f"  {speedup:>6.2f}x", end="")
        max_speedup = 1 / s
        print(f"  {max_speedup:>6.1f}x")

    print(f"""
  Read this table carefully:
    - With 10% serial code and 8 workers, max speedup is 4.71x (not 8x).
    - With 50% serial code, even 256 workers only get 1.99x.
    - The serial fraction is the bottleneck.  Optimise THAT first.

  In Python concurrency terms, "serial fraction" includes:
    - Time holding the GIL in CPU-bound threads
    - Lock contention (critical sections)
    - Result aggregation / fan-in merge
    - Process startup / IPC serialization
    - Single-threaded setup code
""")


# ---------------------------------------------------------------------------
# Demo 4: Brian Goetz formula
# ---------------------------------------------------------------------------

def demo_goetz_formula():
    """Calculate optimal thread count using the Goetz formula."""

    print("=" * 65)
    print("DEMO 4: Brian Goetz Formula -- Optimal Thread Count")
    print("=" * 65)

    n_cpu = os.cpu_count() or 4
    u_cpu = 0.8  # target 80% CPU utilization

    scenarios = [
        ("Pure CPU (W/C=0)", 0),
        ("Light I/O (W/C=0.5)", 0.5),
        ("Balanced (W/C=1)", 1),
        ("I/O heavy (W/C=5)", 5),
        ("Mostly I/O (W/C=10)", 10),
        ("Network calls (W/C=50)", 50),
    ]

    print(f"  CPU cores (N_cpu): {n_cpu}")
    print(f"  Target utilization (U_cpu): {u_cpu}")
    print(f"  Formula: N_threads = N_cpu × U_cpu × (1 + W/C)")
    print()
    print(f"  {'Scenario':<28s} {'W/C':>6s} {'N_threads':>10s}")
    print(f"  {'─' * 28} {'─' * 6} {'─' * 10}")

    for name, wc_ratio in scenarios:
        n_threads = n_cpu * u_cpu * (1 + wc_ratio)
        print(f"  {name:<28s} {wc_ratio:>6.1f} {n_threads:>10.0f}")

    # Physical vs logical cores
    logical = n_cpu
    # Estimate physical (typically half of logical if HT is enabled)
    physical_est = max(1, logical // 2)

    print(f"""
  HYPER-THREADING:
    os.cpu_count() = {logical} (logical cores)
    Estimated physical cores = {physical_est} (logical / 2 if HT enabled)

    For CPU-bound work, use physical core count ({physical_est}), not logical.
    HT siblings share ALU/FPU → only ~0-30% benefit for CPU work.
    For I/O-bound work, logical count is fine as a starting baseline.

  INTERVIEW: "How many threads for a web scraper that spends 200ms
  on HTTP I/O and 10ms on parsing per page, on an 8-core machine?"
  → W/C = 200/10 = 20.  N = 8 × 0.8 × 21 = 134 threads.
  Then tune based on actual measurements (bandwidth, memory, etc).
""")


# ---------------------------------------------------------------------------
# Demo 5: Thread count tuning for I/O workloads
# ---------------------------------------------------------------------------

def demo_thread_tuning():
    """Show how throughput changes as you vary thread count for I/O work."""

    print("=" * 65)
    print("DEMO 5: Thread Count Tuning for I/O-Bound Work")
    print("=" * 65)

    num_tasks = 32
    io_latency = 0.05  # 50ms per task

    print(f"  Tasks: {num_tasks}, each with {io_latency*1000:.0f}ms I/O latency")
    print(f"  CPU cores: {os.cpu_count()}\n")

    thread_counts = [1, 2, 4, 8, 16, 32, 64]
    results = []

    for n in thread_counts:
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n) as pool:
            list(pool.map(_io_work, [io_latency] * num_tasks))
        elapsed = time.perf_counter() - t0
        throughput = num_tasks / elapsed
        results.append((n, elapsed, throughput))

    print(f"    {'Threads':<10} {'Time':>8} {'Throughput':>15} {'Utilization':>12}")
    print(f"    {'-'*10} {'-'*8} {'-'*15} {'-'*12}")

    best_throughput = max(r[2] for r in results)
    for n, elapsed, throughput in results:
        util = throughput / best_throughput * 100
        bar = "█" * int(util / 5)
        print(f"    {n:<10} {elapsed:>7.3f}s {throughput:>11.1f} t/s "
              f"{util:>7.0f}%  {bar}")

    print(f"""
  OBSERVATIONS:
    - Throughput increases linearly until threads ≥ tasks.
    - Beyond that, extra threads add overhead with no benefit.
    - For pure I/O work: start at ~2× cpu_count, tune upward.
    - For mixed work: CPU stages become the bottleneck.
""")


# ---------------------------------------------------------------------------
# Demo 5: Cost of process startup
# ---------------------------------------------------------------------------

def _noop(_x):
    return _x


def demo_startup_cost():
    """Measure the fixed cost of creating thread pools vs process pools."""

    print("=" * 65)
    print("DEMO 6: Pool Startup Cost -- Threads vs Processes")
    print("=" * 65)

    worker_counts = [1, 4, 8]

    for n in worker_counts:
        # Thread pool
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n) as pool:
            list(pool.map(_noop, range(n)))
        thread_startup = time.perf_counter() - t0

        # Process pool
        t0 = time.perf_counter()
        with ProcessPoolExecutor(max_workers=n) as pool:
            list(pool.map(_noop, range(n)))
        proc_startup = time.perf_counter() - t0

        ratio = proc_startup / thread_startup if thread_startup > 0 else float('inf')
        print(f"  {n} workers:  ThreadPool={thread_startup*1000:>7.1f}ms  "
              f"ProcessPool={proc_startup*1000:>7.1f}ms  "
              f"({ratio:.0f}x slower)")

    print(f"""
  CONCLUSION:
    Process pools have 10-100x higher startup cost than thread pools.
    For many short-lived tasks, this overhead dominates.
    Strategies:
      - Create pools ONCE at program start, reuse across requests.
      - Batch many small tasks into fewer large ones.
      - For < 100ms of total work, processes may be slower than sequential.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 29: THREADS vs PROCESSES -- Quantitative Decision Making")
    print("*" * 65)
    print()

    demo_memory_overhead()
    demo_1x8_vs_8x1()
    demo_amdahls_law()
    demo_goetz_formula()
    demo_thread_tuning()
    demo_startup_cost()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. "1 PROCESS × N THREADS" vs "N PROCESSES × 1 THREAD"
       CPU-bound: N processes wins (GIL prevents thread parallelism).
       I/O-bound: 1 process × N threads wins (lighter, simpler, shared mem).
       Mixed: hybrid pipeline (Day 55) -- use both.

    2. MEMORY: THREADS ARE 300-500x CHEAPER
       Thread: ~100 KB overhead (stack).
       Process: ~30-50 MB overhead (interpreter + imports).
       For 100 workers: 10 MB (threads) vs 3-5 GB (processes).

    3. CONTEXT SWITCHING: THREADS ARE 10x FASTER
       Thread switch: ~1-10 μs (same address space, no TLB flush).
       Process switch: ~10-100 μs (TLB flush + cache invalidation).
       Matters when tasks switch frequently (many short I/O waits).

    4. AMDAHL'S LAW SETS THE CEILING
       speedup = 1 / (serial_fraction + parallel_fraction / N)
       10% serial code → max 10x speedup no matter how many workers.
       Optimise the serial part (locks, aggregation, setup) first.

    5. BRIAN GOETZ FORMULA: N = N_cpu × U_cpu × (1 + W/C)
       W = wait time, C = compute time per task.
       Pure CPU → N = cpu_count.  Web scraper (W/C=20) → N = ~130.
       Always measure and tune from this starting point.

    6. HYPER-THREADING: PHYSICAL vs LOGICAL CORES
       os.cpu_count() returns logical cores (2× physical if HT).
       CPU-bound: use physical count.  HT gives ~0-30%, not 2×.
       I/O-bound: logical count is a fine starting point.

    7. WORK STEALING: idle workers steal from busy ones' queues.
       Python pools use a shared queue (no work stealing).
       Use chunksize=1 and imap_unordered for variable-length tasks.

    8. COOPERATIVE vs PREEMPTIVE
       Threads/processes: preemptive (OS schedules, no control).
       asyncio: cooperative (coroutines yield at await).

    9. STARTUP COST MATTERS FOR SHORT TASKS
       Process pools are 10-100x slower to create than thread pools.
       Create pools once, reuse them.  Batch small tasks.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python Wiki: GlobalInterpreterLock — why CPU-bound threads do not scale
#   across cores
#   https://wiki.python.org/moin/GlobalInterpreterLock
# - David Beazley — "Python Concurrency From the Ground Up" (PyCon 2015)
#   https://www.youtube.com/watch?v=MCs5OvhV9S4
# - Raymond Hettinger — "Thinking about Concurrency" -- picking a model
#   https://www.youtube.com/watch?v=Bv25Dwe84g0
# =============================================================================
