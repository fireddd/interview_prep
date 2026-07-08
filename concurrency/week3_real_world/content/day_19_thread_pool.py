"""
Day 19: Thread Pool -- Building One from Scratch
=================================================

A thread pool is one of the most important concurrency patterns. Instead of
creating a new thread for every task (expensive!), we maintain a fixed set of
worker threads that pull tasks from a shared queue.

1) WHY THREAD POOLS?
   -----------------
   Creating a thread has real cost: the OS must allocate a stack (typically
   1-8 MB), set up kernel structures, and schedule the new thread. If you
   need to run 10,000 short tasks, spawning 10,000 threads is wasteful.

   Thread pools solve three problems at once:
     a) REUSE  -- Worker threads are created once and reused for many tasks.
     b) LIMIT  -- The pool caps the number of concurrent threads, preventing
                  resource exhaustion and excessive context switching.
     c) REDUCE -- Amortizes thread-creation overhead across many tasks.

    INTERVIEW: "How does a thread pool work internally?" → A fixed number of
    worker threads loop forever pulling tasks from a shared thread-safe work
    queue. Callers submit callables and receive a Future immediately; a worker
    eventually executes the callable and stores the result in the Future so the
    caller can retrieve it without blocking the submit path.

2) ARCHITECTURE: WORK QUEUE + WORKER THREADS
   ------------------------------------------
   The classic design has two parts:
     - A thread-safe work queue (Python's queue.Queue) where callers submit
       tasks (callables).
     - A fixed number of worker threads that loop forever: pull a task from
       the queue, execute it, store the result, repeat.

   Callers get back a "future" -- a handle they can use to retrieve the
   result later, once the worker finishes.

3) concurrent.futures.ThreadPoolExecutor INTERNALS
   ------------------------------------------------
   Python's standard library ships a production-grade pool. Under the hood:
     - It uses a SimpleQueue to hold _WorkItem objects.
     - Each _WorkItem wraps a callable and a Future.
     - Worker threads call _worker(), which loops pulling items.
     - The pool lazily creates threads up to max_workers.
     - Calling shutdown(wait=True) joins all workers.

4) submit() RETURNS Future, map() RETURNS ITERATOR
   ------------------------------------------------
   - submit(fn, *args) schedules ONE call and returns a Future immediately.
     You call future.result() to block until the answer is ready.
   - map(fn, *iterables) is a parallel version of the built-in map().
     It returns an iterator of results IN THE ORIGINAL ORDER (not completion
     order). Internally it calls submit() for each item.

5) POOL SIZING GUIDELINES
   -----------------------
   - I/O-bound work (HTTP calls, file reads, DB queries):
       Use more threads than CPU cores. A common starting point is
       min(32, os.cpu_count() + 4), which is Python's default.
   - CPU-bound work: Thread pools give NO speedup in CPython due to the GIL.
     Use ProcessPoolExecutor instead.
   - Too few threads -> I/O devices sit idle while threads wait.
     Too many threads -> excessive memory use and context-switch overhead.
   - Measure! The optimal size depends on task latency and system resources.

    INTERVIEW: "How do you size a thread pool?" → For I/O-bound work, use more
    threads than CPU cores (Python defaults to min(32, cpu_count+4)) because
    threads spend most of their time waiting on I/O. For CPU-bound work, thread
    pools give no speedup under CPython's GIL -- use a process pool instead with
    one worker per core.
"""

import threading
import queue
import time
import os
from concurrent.futures import ThreadPoolExecutor, as_completed, Future


# ---------------------------------------------------------------------------
# Demo 1: Build a thread pool from scratch
# ---------------------------------------------------------------------------

class SimpleThreadPool:
    """A minimal but fully functional thread pool built from primitives."""

    def __init__(self, num_workers: int = 4):
        self._task_queue: queue.Queue = queue.Queue()
        self._workers: list[threading.Thread] = []
        self._shutdown = False

        for i in range(num_workers):
            t = threading.Thread(target=self._worker, name=f"pool-worker-{i}", daemon=True)
            t.start()
            self._workers.append(t)

    def _worker(self):
        """Loop forever: grab a task, execute it, store the result."""
        while True:
            item = self._task_queue.get()
            if item is None:
                # Poison pill -- time to exit
                self._task_queue.task_done()
                break
            func, args, kwargs, future_result = item
            try:
                result = func(*args, **kwargs)
                future_result["value"] = result
                future_result["done"] = True
            except Exception as e:
                future_result["error"] = e
                future_result["done"] = True
            finally:
                self._task_queue.task_done()

    def submit(self, func, *args, **kwargs) -> dict:
        """Submit a task and return a future-like dict to retrieve the result."""
        if self._shutdown:
            raise RuntimeError("Pool is shut down")
        future_result = {"done": False, "value": None, "error": None}
        self._task_queue.put((func, args, kwargs, future_result))
        return future_result

    def shutdown(self, wait: bool = True):
        """Signal all workers to exit and optionally wait for them."""
        self._shutdown = True
        for _ in self._workers:
            self._task_queue.put(None)  # One poison pill per worker
        if wait:
            for t in self._workers:
                t.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.shutdown(wait=True)


def _fake_download(url: str) -> str:
    """Simulate an I/O-bound task (network download)."""
    time.sleep(0.1)  # Simulated latency
    return f"content-of-{url}"


def demo_manual_thread_pool():
    """Build and exercise our SimpleThreadPool."""
    print("=" * 60)
    print("DEMO 1: Hand-built SimpleThreadPool")
    print("=" * 60)

    urls = [f"https://example.com/page/{i}" for i in range(12)]

    # -- Sequential baseline --
    start = time.perf_counter()
    sequential_results = [_fake_download(u) for u in urls]
    seq_time = time.perf_counter() - start
    print(f"  Sequential ({len(urls)} tasks): {seq_time:.3f}s")

    # -- Using our pool --
    start = time.perf_counter()
    with SimpleThreadPool(num_workers=4) as pool:
        futures = [pool.submit(_fake_download, u) for u in urls]
        # Wait for all tasks to complete
        pool._task_queue.join()
    pool_time = time.perf_counter() - start
    print(f"  SimpleThreadPool (4 workers, {len(urls)} tasks): {pool_time:.3f}s")
    print(f"  Speedup: {seq_time / pool_time:.1f}x")

    # Verify correctness
    results = [f["value"] for f in futures]
    assert results == sequential_results, "Results mismatch!"
    print(f"  All {len(results)} results verified correct.")
    print()


# ---------------------------------------------------------------------------
# Demo 2: concurrent.futures.ThreadPoolExecutor basics
# ---------------------------------------------------------------------------

def _compute_square(n: int) -> int:
    """A trivial task for demonstration."""
    time.sleep(0.05)
    return n * n


def demo_executor_basic():
    """Show submit() and map() with ThreadPoolExecutor."""
    print("=" * 60)
    print("DEMO 2: ThreadPoolExecutor -- submit() and map()")
    print("=" * 60)

    numbers = list(range(1, 13))

    # --- Using submit() ---
    print("\n  Using submit():")
    with ThreadPoolExecutor(max_workers=4) as executor:
        future_to_num = {executor.submit(_compute_square, n): n for n in numbers}
        results_submit = {}
        for future in future_to_num:
            num = future_to_num[future]
            result = future.result()  # Blocks until this future is done
            results_submit[num] = result
    print(f"    Results: { {k: results_submit[k] for k in sorted(results_submit)[:6]} } ...")

    # --- Using map() ---
    print("\n  Using map():")
    with ThreadPoolExecutor(max_workers=4) as executor:
        # map() preserves input order automatically
        results_map = list(executor.map(_compute_square, numbers))
    print(f"    Results: {results_map[:6]} ...")

    # Verify both approaches give the same answers
    ordered_submit = [results_submit[n] for n in numbers]
    assert ordered_submit == results_map, "submit and map gave different results!"
    print("    submit() and map() results match.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: as_completed -- process results in completion order
# ---------------------------------------------------------------------------

def _variable_work(task_id: int) -> tuple[int, float]:
    """Simulate tasks that take varying amounts of time."""
    # Tasks with higher IDs finish faster (to show ordering difference)
    delay = 0.3 - (task_id * 0.03)
    delay = max(delay, 0.02)
    time.sleep(delay)
    return task_id, delay


def demo_as_completed():
    """Show how as_completed yields futures in the order they finish."""
    print("=" * 60)
    print("DEMO 3: as_completed -- results in completion order")
    print("=" * 60)

    task_ids = list(range(8))

    # --- Ordered results (map) ---
    print("\n  Using map() -- results arrive in SUBMISSION order:")
    with ThreadPoolExecutor(max_workers=4) as executor:
        ordered_results = list(executor.map(_variable_work, task_ids))
    submission_order = [tid for tid, _ in ordered_results]
    print(f"    Order: {submission_order}")

    # --- Completion-order results (as_completed) ---
    print("\n  Using as_completed() -- results arrive in COMPLETION order:")
    with ThreadPoolExecutor(max_workers=4) as executor:
        future_to_id = {
            executor.submit(_variable_work, tid): tid
            for tid in task_ids
        }
        completion_order = []
        for future in as_completed(future_to_id):
            tid, delay = future.result()
            completion_order.append(tid)
    print(f"    Order: {completion_order}")

    # They should differ because tasks have different durations
    if submission_order != completion_order:
        print("    --> Orders differ! as_completed lets you act on fast results first.")
    else:
        print("    --> Orders happened to match (rare with varied delays).")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Pool sizing -- benchmark with different worker counts
# ---------------------------------------------------------------------------

def _io_bound_task(item: int) -> int:
    """Simulate an I/O-bound task with 50ms latency."""
    time.sleep(0.05)
    return item * 2


def demo_pool_sizing():
    """Benchmark the same workload with different pool sizes."""
    print("=" * 60)
    print("DEMO 4: Pool sizing -- finding the sweet spot")
    print("=" * 60)

    num_tasks = 40
    items = list(range(num_tasks))
    cpu_count = os.cpu_count() or 4

    pool_sizes = [1, 2, 4, 8, 16, 32]

    print(f"\n  CPU cores detected: {cpu_count}")
    print(f"  Tasks: {num_tasks}, each with ~50ms simulated I/O\n")
    print(f"  {'Workers':<10} {'Time (s)':<12} {'Speedup vs 1':<15} {'Note'}")
    print(f"  {'-'*10} {'-'*12} {'-'*15} {'-'*20}")

    baseline_time = None
    for size in pool_sizes:
        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=size) as executor:
            results = list(executor.map(_io_bound_task, items))
        elapsed = time.perf_counter() - start

        if baseline_time is None:
            baseline_time = elapsed
        speedup = baseline_time / elapsed

        note = ""
        if size == 1:
            note = "(sequential baseline)"
        elif size <= cpu_count:
            note = f"(<= {cpu_count} cores)"
        else:
            note = f"(> {cpu_count} cores)"

        print(f"  {size:<10} {elapsed:<12.3f} {speedup:<15.1f} {note}")

    # Verify correctness of the last run
    assert results == [i * 2 for i in items], "Results incorrect!"
    print(f"\n  Python's default pool size: min(32, os.cpu_count() + 4) = "
          f"{min(32, cpu_count + 4)}")
    print("  For I/O-bound work, more threads help because they sleep on I/O.")
    print("  For CPU-bound work, extra threads just add overhead (use processes).")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  Day 15: Thread Pool -- Building One from Scratch")
    print("*" * 60)
    print()

    demo_manual_thread_pool()
    demo_executor_basic()
    demo_as_completed()
    demo_pool_sizing()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. A thread pool = work queue + fixed set of reusable worker threads.
     Creating threads is expensive; reusing them is cheap.

  2. Our SimpleThreadPool (queue.Queue + daemon threads + poison pills)
     is the same architecture used by production pools.

  3. concurrent.futures.ThreadPoolExecutor is the standard-library pool:
       - submit(fn, *args) -> Future   (single task)
       - map(fn, iterable)  -> iterator (bulk, preserves order)

  4. as_completed() yields futures in the order they FINISH, not the
     order they were submitted. Use it when you want to process fast
     results immediately.

  5. Pool sizing rules of thumb:
       - I/O-bound: more threads than cores (default is good)
       - CPU-bound: use ProcessPoolExecutor, not threads
       - Always benchmark YOUR workload to find the sweet spot

  6. shutdown(wait=True) blocks until all tasks complete and workers
     exit. Using the pool as a context manager calls this for you.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — ThreadPoolExecutor — the stdlib thread pool, submit/map, and
#   worker-reuse semantics —
#   https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor
# - Python docs — queue — the thread-safe task queue that a pool's workers
#   pull from — https://docs.python.org/3/library/queue.html
# =============================================================================
