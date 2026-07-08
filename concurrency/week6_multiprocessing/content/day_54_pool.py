"""Day 54: Process Pools

Theory
------
Process pools pre-fork a fixed number of workers and distribute tasks across
them, avoiding the cost of spawning a new process per task.

1. multiprocessing.Pool (classic API)
   - Pool(processes=N) creates N workers (defaults to cpu_count()).
   - pool.map(func, iterable)        -- blocking, ordered results.
   - pool.imap(func, iterable)       -- lazy iterator, ordered.
   - pool.imap_unordered(func, iter) -- lazy iterator, fastest-first.
   - pool.starmap(func, iterable)    -- like map() but unpacks arg tuples.
   - Always use as a context manager for proper cleanup.

2. concurrent.futures.ProcessPoolExecutor (modern API, PEP 3148)
   - Shares interface with ThreadPoolExecutor -- easy to swap.
   - executor.submit(func, *args) returns a Future.
   - executor.map(func, *iterables) for ordered results.
   - Futures: .result(), .done(), .cancel(), .add_done_callback().
   - Preferred for new code due to cleaner exception handling.

Key concepts:
- Chunk size: batches items per IPC message. Larger = less overhead but
  possible load imbalance with variable-duration tasks.
- Serialization: args/results are pickled through pipes. Keep them small.
- Worker init: Pool(initializer=func, initargs=(...)) runs setup once per worker.
- Exceptions: re-raised when you access the result (Pool) or call .result() (Future).

    INTERVIEW: "How does a process pool work and how do you choose chunk size?" -->
    A process pool pre-forks N worker processes (usually one per core).
    Tasks are serialized with pickle, sent over a pipe to an idle worker,
    executed, and the result is pickled back.  Chunk size controls how many
    items are batched per IPC message -- larger chunks reduce pipe overhead
    but cause load imbalance when task durations vary.  For uniform tasks,
    use `len(items) // (4 * num_workers)` as a starting point; for
    variable-duration tasks, use `chunksize=1` with `imap_unordered` so
    fast tasks do not wait for slow ones.

    INTERVIEW: "Pool vs ProcessPoolExecutor -- which should you use?" -->
    ProcessPoolExecutor (concurrent.futures) is the modern API: cleaner
    exception handling, Future objects with callbacks, and a shared
    interface with ThreadPoolExecutor for easy swap.  multiprocessing.Pool
    offers more features (starmap, imap_unordered, initializer) and is
    still common in data-processing code.  For new projects, prefer
    ProcessPoolExecutor unless you need Pool-specific methods.
"""

import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed


# ---------------------------------------------------------------------------
# Helper functions (run inside worker processes)
# ---------------------------------------------------------------------------

def cpu_bound_square(n):
    """Compute sum of squares up to n."""
    return (n, sum(i * i for i in range(n)))


def multiply(a, b):
    """Two-argument function for starmap demo."""
    return (a, b, a * b, os.getpid())


def worker_init(shared_value):
    """Initializer: store a value as a per-worker global."""
    global WORKER_CONFIG
    WORKER_CONFIG = shared_value


def task_with_init(x):
    """Uses the per-worker initialized global."""
    return (os.getpid(), WORKER_CONFIG, x * 2)


# ---------------------------------------------------------------------------
# Demo 1: Pool.map -- blocking, ordered results
# ---------------------------------------------------------------------------

def demo_pool_map():
    """Pool.map() distributes work and returns ordered results."""
    print("=" * 65)
    print("DEMO: Pool.map() -- blocking, ordered results")
    print("=" * 65)

    inputs = list(range(1000, 11000, 1000))
    num_workers = min(4, multiprocessing.cpu_count())

    # Sequential baseline
    start = time.perf_counter()
    seq_results = [cpu_bound_square(n) for n in inputs]
    seq_time = time.perf_counter() - start
    print(f"\nSequential: {seq_time:.4f}s")

    # Parallel with Pool.map
    start = time.perf_counter()
    with multiprocessing.Pool(processes=num_workers) as pool:
        par_results = pool.map(cpu_bound_square, inputs)
    par_time = time.perf_counter() - start
    print(f"Pool.map ({num_workers} workers): {par_time:.4f}s")

    assert seq_results == par_results, "Order must be preserved"
    print(f"Ordered and identical: True | Speedup: {seq_time / par_time:.2f}x")

    for n, total in par_results[:3]:
        print(f"  sum_sq({n}) = {total}")

    # starmap for multi-argument functions
    print(f"\n--- Pool.starmap() ---")
    pairs = [(2, 3), (4, 5), (6, 7), (8, 9), (10, 11)]
    with multiprocessing.Pool(processes=num_workers) as pool:
        results = pool.starmap(multiply, pairs)
    for a, b, product, pid in results:
        print(f"  {a} * {b} = {product}  (pid={pid})")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Pool.imap_unordered -- results as they arrive
# ---------------------------------------------------------------------------

def demo_imap_unordered():
    """imap_unordered() yields results as workers finish, not in input order."""
    print("=" * 65)
    print("DEMO: Pool.imap_unordered() -- results as they complete")
    print("=" * 65)

    inputs = [8000, 2000, 10000, 3000, 9000, 1000, 7000, 5000]
    num_workers = min(4, multiprocessing.cpu_count())
    print(f"\nSubmission order: {inputs} | Workers: {num_workers}")

    # imap -- ordered, lazy
    print(f"\n--- pool.imap() (ordered) ---")
    start = time.perf_counter()
    with multiprocessing.Pool(processes=num_workers) as pool:
        arrival = []
        for n, _ in pool.imap(cpu_bound_square, inputs):
            arrival.append(n)
            print(f"  [{time.perf_counter() - start:6.3f}s] n={n}")
    print(f"  Order: {arrival}")

    # imap_unordered -- fastest-first
    print(f"\n--- pool.imap_unordered() (fastest-first) ---")
    start = time.perf_counter()
    with multiprocessing.Pool(processes=num_workers) as pool:
        arrival = []
        for n, _ in pool.imap_unordered(cpu_bound_square, inputs):
            arrival.append(n)
            print(f"  [{time.perf_counter() - start:6.3f}s] n={n}")
    print(f"  Order: {arrival}")

    # Worker initializer
    print(f"\n--- Worker initializer ---")
    with multiprocessing.Pool(2, initializer=worker_init,
                              initargs=("cfg_42",)) as pool:
        for pid, cfg, val in pool.map(task_with_init, [1, 2, 3, 4]):
            print(f"  pid={pid} config={cfg} result={val}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: ProcessPoolExecutor -- modern Future-based API
# ---------------------------------------------------------------------------

def demo_process_pool_executor():
    """ProcessPoolExecutor with submit/as_completed, exception handling, callbacks."""
    print("=" * 65)
    print("DEMO: ProcessPoolExecutor -- Future-based parallelism")
    print("=" * 65)

    inputs = [5000, 8000, 3000, 10000, 6000, 2000, 9000, 4000]
    num_workers = min(4, multiprocessing.cpu_count())

    # executor.map() -- ordered
    print(f"\n--- executor.map() (ordered) ---")
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=num_workers) as executor:
        results = list(executor.map(cpu_bound_square, inputs))
    print(f"  {len(results)} tasks in {time.perf_counter() - start:.4f}s")

    # submit() + as_completed() -- fastest-first
    print(f"\n--- submit() + as_completed() ---")
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=num_workers) as executor:
        fut_to_n = {executor.submit(cpu_bound_square, n): n for n in inputs}
        order = []
        for fut in as_completed(fut_to_n):
            n, total = fut.result()
            order.append(n)
            print(f"  [{time.perf_counter() - start:6.3f}s] n={n} sum_sq={total}")
    print(f"  Completion order: {order}")

    # Exception handling
    print(f"\n--- Exception handling ---")

    def might_fail(x):
        if x < 0:
            raise ValueError(f"Negative input: {x}")
        return x * x

    with ProcessPoolExecutor(max_workers=2) as executor:
        futs = {executor.submit(might_fail, x): x for x in [4, -1, 9, -3, 16]}
        for fut in as_completed(futs):
            x = futs[fut]
            try:
                print(f"  might_fail({x}) = {fut.result()}")
            except ValueError as exc:
                print(f"  might_fail({x}) raised: {exc}")

    # Callbacks
    print(f"\n--- Future callbacks ---")
    captured = []

    def on_done(future):
        n, _ = future.result()
        captured.append(n)

    with ProcessPoolExecutor(max_workers=num_workers) as executor:
        for n in [1000, 2000, 3000]:
            executor.submit(cpu_bound_square, n).add_done_callback(on_done)
    print(f"  Callback captured: {sorted(captured)}")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Chunk size tuning
# ---------------------------------------------------------------------------

def demo_chunk_size():
    """Show how chunksize affects performance for many small tasks.

    Rule of thumb: chunksize = len(iterable) // (num_workers * 4).
    """
    print("=" * 65)
    print("DEMO: Chunk size tuning")
    print("=" * 65)

    num_tasks = 2000
    inputs = list(range(100, 100 + num_tasks))
    num_workers = min(4, multiprocessing.cpu_count())
    print(f"\n{num_tasks} small tasks, {num_workers} workers\n")

    # Pool.map with varying chunksize
    print("--- Pool.map() ---")
    timings = {}
    for cs in [1, 10, 50, 100, 250, 500]:
        start = time.perf_counter()
        with multiprocessing.Pool(processes=num_workers) as pool:
            pool.map(cpu_bound_square, inputs, chunksize=cs)
        elapsed = time.perf_counter() - start
        timings[cs] = elapsed
        print(f"  chunksize={cs:>4d}: {elapsed:.4f}s")

    best = min(timings, key=timings.get)
    worst = max(timings, key=timings.get)
    print(f"\n  Best: {best} ({timings[best]:.4f}s) | "
          f"Worst: {worst} ({timings[worst]:.4f}s) | "
          f"Ratio: {timings[worst] / timings[best]:.2f}x")

    # ProcessPoolExecutor.map with chunksize
    print(f"\n--- ProcessPoolExecutor.map() ---")
    for cs in [1, 50, 250]:
        start = time.perf_counter()
        with ProcessPoolExecutor(max_workers=num_workers) as executor:
            list(executor.map(cpu_bound_square, inputs, chunksize=cs))
        print(f"  chunksize={cs:>4d}: {time.perf_counter() - start:.4f}s")

    auto = max(1, num_tasks // (num_workers * 4))
    print(f"\n  Guideline: len(iterable)//(workers*4) = {auto}")
    print(f"  Uniform tasks -> larger chunks | Variable tasks -> smaller chunks")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Process Pools -- Day 38")
    print(f"CPU count: {multiprocessing.cpu_count()} | PID: {os.getpid()}\n")

    demo_pool_map()
    demo_imap_unordered()
    demo_process_pool_executor()
    demo_chunk_size()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
1. Pool.map() -- ordered, blocking. Simplest parallel map.
2. Pool.imap_unordered() -- yields fastest-first. Great for progress bars.
3. Pool.starmap() -- unpacks argument tuples for multi-arg functions.
4. ProcessPoolExecutor -- modern Future-based API with as_completed(),
   clean exception handling, and done callbacks. Prefer for new code.
5. Chunk size reduces IPC overhead: start with len(items)//(workers*4).
6. Always use pools as context managers for proper cleanup.
7. Worker initializers run once per process (DB connections, models).
8. Arguments and results are pickled -- keep payloads small.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: multiprocessing.pool — map, imap, imap_unordered, starmap,
#   apply_async
#   https://docs.python.org/3/library/multiprocessing.html#module-multiprocessing.pool
# - Python docs: ProcessPoolExecutor — the modern pool built on the futures
#   interface
#   https://docs.python.org/3/library/concurrent.futures.html#processpoolexecutor
# - PEP 3148 — the design of the futures/executor abstraction
#   https://peps.python.org/pep-3148/
# =============================================================================
