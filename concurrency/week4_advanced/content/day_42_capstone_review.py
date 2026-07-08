"""
Day 42: Review and Capstone Preparation

This module consolidates everything learned over the past 4 weeks.
We present a decision tree for choosing the right concurrency model,
a summary table of all primitives encountered, common anti-patterns
to avoid, and a performance checklist for production code.

=== DECISION TREE: Threads vs Processes vs Async ===

    Is the workload I/O-bound or CPU-bound?
    |
    +-- I/O-bound (network calls, file reads, DB queries)
    |   |
    |   +-- Are there many (100+) concurrent connections?
    |   |   |
    |   |   +-- YES --> asyncio (single thread, event loop)
    |   |   |           Best for: web scrapers, chat servers,
    |   |   |           API gateways, websocket handlers
    |   |   |
    |   |   +-- NO  --> threading (simpler mental model)
    |   |               Best for: a handful of parallel downloads,
    |   |               background tasks, simple producers/consumers
    |   |
    |   +-- Do you need to call blocking C libraries?
    |       |
    |       +-- YES --> threading (asyncio cannot yield during C calls)
    |       +-- NO  --> either threading or asyncio works
    |
    +-- CPU-bound (math, image processing, compression)
        |
        +-- Does each task need shared mutable state?
            |
            +-- YES --> multiprocessing + Manager or shared memory
            |           (GIL prevents true parallelism in threads)
            |
            +-- NO  --> multiprocessing / ProcessPoolExecutor
                        Best for: data pipelines, rendering,
                        number crunching, batch transforms

    INTERVIEW: "Threads vs processes vs asyncio -- when do you use each?" → Threads for simple I/O-bound work with a handful of concurrent tasks. asyncio for I/O-bound work with many (100+) concurrent connections (web crawlers, chat servers). Multiprocessing for CPU-bound work that needs true parallelism across cores. In practice, hybrid pipelines combine all three, matching each stage to its bottleneck.

=== SUMMARY TABLE OF CONCURRENCY PRIMITIVES ===

    Category        | Primitive              | Purpose
    ----------------+------------------------+----------------------------------
    Threading       | Thread                 | Run function in OS thread
                    | Lock / RLock           | Mutual exclusion
                    | Event                  | One-shot signaling
                    | Condition              | Wait-and-notify pattern
                    | Semaphore              | Limit concurrent access
                    | Barrier                | Synchronize N threads at a point
                    | Timer                  | Delayed execution
                    | Queue (queue module)   | Thread-safe producer/consumer
    ----------------+------------------------+----------------------------------
    Multiprocessing | Process                | Run function in OS process
                    | Pool / ProcessPool     | Manage worker processes
                    | Manager                | Shared state across processes
                    | Value / Array          | Shared memory primitives
                    | Pipe / Queue           | Inter-process communication
    ----------------+------------------------+----------------------------------
    asyncio         | coroutine (async def)  | Cooperative task unit
                    | Task                   | Schedule a coroutine
                    | gather / wait          | Run tasks concurrently
                    | Lock / Semaphore       | Async-safe synchronization
                    | Queue                  | Async producer/consumer
                    | Event                  | Async signaling
    ----------------+------------------------+----------------------------------
    concurrent.futures | ThreadPoolExecutor  | High-level thread pool
                       | ProcessPoolExecutor | High-level process pool
                       | Future              | Represents pending result

=== COMMON ANTI-PATTERNS ===

    1. Spawning threads/processes without an upper bound
       Fix: use pools (ThreadPoolExecutor, ProcessPoolExecutor)

    2. Sharing mutable state without a lock
       Fix: protect with Lock, or use thread-safe structures (Queue)

    3. Using threading for CPU-bound work (GIL bottleneck)
       Fix: switch to multiprocessing or C extensions

    4. Forgetting to join threads/processes (zombie resources)
       Fix: always join() or use context managers

    5. Mixing blocking I/O into an asyncio event loop
       Fix: run blocking calls in run_in_executor()

    6. Over-synchronizing (lock contention kills parallelism)
       Fix: minimize critical sections, use lock-free structures

    7. Ignoring exceptions in background threads/tasks
       Fix: use Future.result(), Task.result(), or callbacks

    INTERVIEW: "What is the most common concurrency bug you have seen?" → Sharing mutable state without synchronization. The classic pattern is check-then-act: 'if key not in dict: dict[key] = compute()' where two threads both pass the check before either writes. The fix is a Lock around the compound operation, or using a thread-safe structure like queue.Queue that internalizes the locking.

=== PERFORMANCE CHECKLIST ===

    [ ] Profile first -- do not guess the bottleneck
    [ ] Pick the right model (see decision tree above)
    [ ] Size your pool to match hardware (os.cpu_count() for CPU work)
    [ ] Batch small tasks to reduce scheduling overhead
    [ ] Prefer immutable data to avoid locking
    [ ] Use queue-based designs for natural backpressure
    [ ] Monitor memory -- each process copies the address space
    [ ] Test under realistic load before shipping
"""

import threading
import multiprocessing
import asyncio
import time
import math
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor


# ---------------------------------------------------------------------------
# Helpers for benchmarks
# ---------------------------------------------------------------------------

def _io_bound_task(task_id: int) -> str:
    """Simulate an I/O-bound operation (network call, file read)."""
    time.sleep(0.05)  # 50 ms simulated latency
    return f"io-task-{task_id}-done"


async def _async_io_bound_task(task_id: int) -> str:
    """Async version of the I/O-bound simulation."""
    await asyncio.sleep(0.05)
    return f"async-io-task-{task_id}-done"


def _cpu_bound_task(n: int) -> float:
    """CPU-intensive work: compute sum of sines."""
    total = 0.0
    for i in range(n):
        total += math.sin(i) * math.cos(i)
    return total


# ---------------------------------------------------------------------------
# Demo 1: Decision Tree Walkthrough
# ---------------------------------------------------------------------------

SCENARIOS = [
    {
        "name": "Web scraper hitting 500 URLs",
        "io_bound": True,
        "high_concurrency": True,
        "blocking_c_lib": False,
        "shared_state": False,
        "recommendation": "asyncio with aiohttp",
        "reason": "I/O-bound with many concurrent connections; async scales best.",
    },
    {
        "name": "Resize 200 images on disk",
        "io_bound": False,
        "high_concurrency": False,
        "blocking_c_lib": True,
        "shared_state": False,
        "recommendation": "multiprocessing (ProcessPoolExecutor)",
        "reason": "CPU-bound pixel math; processes bypass the GIL.",
    },
    {
        "name": "Download 5 large files in parallel",
        "io_bound": True,
        "high_concurrency": False,
        "blocking_c_lib": False,
        "shared_state": False,
        "recommendation": "threading (ThreadPoolExecutor)",
        "reason": "I/O-bound with few tasks; threads are simpler than async.",
    },
    {
        "name": "Real-time chat server with 10k users",
        "io_bound": True,
        "high_concurrency": True,
        "blocking_c_lib": False,
        "shared_state": False,
        "recommendation": "asyncio with websockets",
        "reason": "Massive concurrency; one thread per user is not viable.",
    },
    {
        "name": "Monte Carlo simulation across 8 cores",
        "io_bound": False,
        "high_concurrency": False,
        "blocking_c_lib": False,
        "shared_state": False,
        "recommendation": "multiprocessing with Pool",
        "reason": "Pure CPU work that benefits from true parallelism.",
    },
    {
        "name": "GUI app doing a background DB query",
        "io_bound": True,
        "high_concurrency": False,
        "blocking_c_lib": True,
        "shared_state": False,
        "recommendation": "threading (single background thread)",
        "reason": "Blocking DB driver; thread keeps the UI responsive.",
    },
]


def demo_decision_tree():
    """Walk through several real-world scenarios and show which concurrency
    approach the decision tree recommends for each one."""

    print("=" * 70)
    print("DEMO: Decision Tree -- Choosing the Right Concurrency Model")
    print("=" * 70)

    for i, scenario in enumerate(SCENARIOS, 1):
        bound_type = "I/O-bound" if scenario["io_bound"] else "CPU-bound"
        concurrency = "high" if scenario["high_concurrency"] else "low"

        print(f"\n--- Scenario {i}: {scenario['name']} ---")
        print(f"  Workload type     : {bound_type}")
        print(f"  Concurrency level : {concurrency}")
        print(f"  Blocking C lib?   : {'yes' if scenario['blocking_c_lib'] else 'no'}")
        print(f"  Shared state?     : {'yes' if scenario['shared_state'] else 'no'}")
        print(f"  --> Recommendation: {scenario['recommendation']}")
        print(f"      Why: {scenario['reason']}")

    print()


# ---------------------------------------------------------------------------
# Demo 2: Performance Comparison
# ---------------------------------------------------------------------------

def _benchmark_sequential_io(num_tasks: int) -> float:
    start = time.perf_counter()
    for i in range(num_tasks):
        _io_bound_task(i)
    return time.perf_counter() - start


def _benchmark_threaded_io(num_tasks: int, workers: int) -> float:
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_io_bound_task, range(num_tasks)))
    return time.perf_counter() - start


def _benchmark_multiprocess_io(num_tasks: int, workers: int) -> float:
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_io_bound_task, range(num_tasks)))
    return time.perf_counter() - start


def _benchmark_async_io(num_tasks: int) -> float:
    async def run_all():
        tasks = [_async_io_bound_task(i) for i in range(num_tasks)]
        await asyncio.gather(*tasks)

    start = time.perf_counter()
    asyncio.run(run_all())
    return time.perf_counter() - start


def _benchmark_sequential_cpu(iterations: int, chunks: int) -> float:
    start = time.perf_counter()
    for _ in range(chunks):
        _cpu_bound_task(iterations)
    return time.perf_counter() - start


def _benchmark_threaded_cpu(iterations: int, chunks: int, workers: int) -> float:
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_cpu_bound_task, [iterations] * chunks))
    return time.perf_counter() - start


def _benchmark_multiprocess_cpu(iterations: int, chunks: int, workers: int) -> float:
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_cpu_bound_task, [iterations] * chunks))
    return time.perf_counter() - start


def demo_performance_comparison():
    """Benchmark threading vs multiprocessing vs asyncio for both
    I/O-bound and CPU-bound workloads, printing a comparison table."""

    print("=" * 70)
    print("DEMO: Performance Comparison -- Threads vs Processes vs Async")
    print("=" * 70)

    num_io_tasks = 40
    workers = min(8, multiprocessing.cpu_count() or 4)

    # -- I/O-bound benchmarks --
    print(f"\n[ I/O-Bound: {num_io_tasks} tasks, each sleeping 50 ms ]")
    print(f"  Worker pool size: {workers}\n")

    seq_io = _benchmark_sequential_io(num_io_tasks)
    thr_io = _benchmark_threaded_io(num_io_tasks, workers)
    mp_io = _benchmark_multiprocess_io(num_io_tasks, workers)
    aio_io = _benchmark_async_io(num_io_tasks)

    print(f"  {'Approach':<25} {'Time (s)':>10} {'Speedup':>10}")
    print(f"  {'-' * 25} {'-' * 10} {'-' * 10}")
    print(f"  {'Sequential':<25} {seq_io:>10.4f} {'1.00x':>10}")
    print(f"  {'ThreadPoolExecutor':<25} {thr_io:>10.4f} {seq_io / thr_io:>9.2f}x")
    print(f"  {'ProcessPoolExecutor':<25} {mp_io:>10.4f} {seq_io / mp_io:>9.2f}x")
    print(f"  {'asyncio.gather':<25} {aio_io:>10.4f} {seq_io / aio_io:>9.2f}x")

    # -- CPU-bound benchmarks --
    cpu_iterations = 200_000
    cpu_chunks = 8

    print(f"\n[ CPU-Bound: {cpu_chunks} chunks of {cpu_iterations:,} iterations ]")
    print(f"  Worker pool size: {workers}\n")

    seq_cpu = _benchmark_sequential_cpu(cpu_iterations, cpu_chunks)
    thr_cpu = _benchmark_threaded_cpu(cpu_iterations, cpu_chunks, workers)
    mp_cpu = _benchmark_multiprocess_cpu(cpu_iterations, cpu_chunks, workers)

    print(f"  {'Approach':<25} {'Time (s)':>10} {'Speedup':>10}")
    print(f"  {'-' * 25} {'-' * 10} {'-' * 10}")
    print(f"  {'Sequential':<25} {seq_cpu:>10.4f} {'1.00x':>10}")
    print(f"  {'ThreadPoolExecutor':<25} {thr_cpu:>10.4f} {seq_cpu / thr_cpu:>9.2f}x")
    print(f"  {'ProcessPoolExecutor':<25} {mp_cpu:>10.4f} {seq_cpu / mp_cpu:>9.2f}x")

    print("\n  Key takeaways:")
    print("  - For I/O-bound work, threading and asyncio both shine.")
    print("    asyncio handles massive concurrency with less overhead.")
    print("  - For CPU-bound work, only multiprocessing gives true speedup.")
    print("    Threading may actually be SLOWER due to GIL contention.")
    print("  - ProcessPoolExecutor has startup cost; amortize over large tasks.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  DAY 42 -- Review and Capstone Preparation                        *")
    print("*  Consolidating 4 weeks of Python concurrency                      *")
    print("*" * 70)
    print()
    print("Today we step back and see the full picture: when to use threads,")
    print("when to use processes, when to use asyncio, and how to avoid the")
    print("most common mistakes. The demos below put theory into practice.")
    print()

    demo_decision_tree()
    demo_performance_comparison()

    print("=" * 70)
    print("FINAL SUMMARY")
    print("=" * 70)
    print("""
    Over the past 30 days you have learned:

    Week 1 - Threading Fundamentals
      Threads, locks, events, conditions, semaphores, barriers,
      thread-safe queues, and the producer/consumer pattern.

    Week 2 - Multiprocessing
      Processes, pools, shared memory, Manager objects, pipes,
      inter-process communication, and process-safe synchronization.

    Week 3 - asyncio
      Coroutines, tasks, gather/wait, async generators, async context
      managers, aiohttp, and combining async with threads/processes.

    Week 4 - Advanced Patterns
      Concurrent.futures, cancellation, throttling, fan-out/fan-in,
      pipeline architectures, testing strategies, and this review.

    Next step: build your capstone project applying these concepts
    to a real-world problem. Good luck!
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - David Beazley — "Python Concurrency From the Ground Up" (PyCon 2015)
#   https://www.youtube.com/watch?v=MCs5OvhV9S4
# - Raymond Hettinger — "Thinking about Concurrency" -- model selection
#   https://www.youtube.com/watch?v=Bv25Dwe84g0
# - Python docs: concurrent.futures — the unified high-level API tying the
#   models together
#   https://docs.python.org/3/library/concurrent.futures.html
# =============================================================================
