"""
Day 34: concurrent.futures Advanced
====================================

Day 15 introduced ThreadPoolExecutor and the basics of submit/map.
Now we go deeper into the concurrent.futures toolkit -- the patterns
that separate toy examples from production-grade concurrent code.

1) CALLBACKS WITH add_done_callback()
   -----------------------------------
   Instead of blocking on future.result(), you can register a function
   that the executor calls automatically when the future completes.
   The callback receives the finished Future as its only argument.

   Key rules:
     - Callbacks run in the WORKER thread that completed the task, not
       in the main thread. Protect shared state accordingly.
     - If the future is already done when you attach the callback, the
       callback fires immediately in the CALLING thread.
     - Exceptions inside a callback are silently swallowed (logged to
       the concurrent.futures logger). Always wrap callback bodies in
       try/except if you need to know about failures.

2) as_completed() -- REVISITED
   ----------------------------
   as_completed(futures, timeout=None) yields futures in the order they
   FINISH. Combined with a dict mapping future -> metadata, it is the
   standard pattern for processing heterogeneous tasks as fast as
   possible. You can also set a timeout to give up on slow tasks.

3) wait() AND ITS RETURN_WHEN MODES
   ---------------------------------
   concurrent.futures.wait(fs, timeout, return_when) partitions a set
   of futures into two sets: done and not_done. The return_when param
   controls when wait() returns:

     FIRST_COMPLETED  -- returns as soon as ANY future finishes.
     FIRST_EXCEPTION  -- returns when any future raises, or all finish.
     ALL_COMPLETED    -- returns only after every future finishes.

   wait() is lower-level than as_completed(). Use it when you need to
   react to the first result or first failure without iterating all.

4) EXCEPTION HANDLING
   -------------------
   - future.result() re-raises the exception from the worker thread.
   - future.exception() returns the exception object (or None).
   - If a task raises, the traceback is captured and re-raised in the
     caller's thread when you call result(). This is clean, but it
     means UNHANDLED exceptions vanish silently if you never call
     result() or exception().

5) ProcessPoolExecutor
   --------------------
   Same API as ThreadPoolExecutor, but each worker runs in a separate
   OS process. This sidesteps the GIL for CPU-bound work. Caveats:
     - Arguments and return values must be picklable.
     - Process creation is heavier than thread creation.
     - Shared state requires multiprocessing primitives (not threading).
   Use it when the GIL is your bottleneck (number crunching, image
   processing, compression). Stick with threads for I/O-bound work.

6) THE FORK/JOIN PATTERN
   ----------------------
   A recursive divide-and-conquer parallelism model:

     1. FORK: split the problem into sub-problems, each in its own task.
     2. SOLVE: each sub-problem is solved concurrently (may fork further).
     3. JOIN: wait for all sub-problems to finish, combine results.

        fork_join_sort([5,3,8,1,7,2,6,4]):
          FORK:  left = submit(sort, [5,3,8,1])
                 right = submit(sort, [7,2,6,4])
          JOIN:  merge(left.result(), right.result())
                   ↓ each half forks again recursively

   In Java: ForkJoinPool (JDK 7+) with work stealing.
   In Python: concurrent.futures provides the building blocks:
     - submit() = fork
     - future.result() = join
     - as_completed() = join-any
     - Recursive submission is possible but beware pool exhaustion:
       if all pool threads are blocked on .result() of submitted tasks,
       the pool deadlocks.  Fix: increase max_workers or limit depth.

   INTERVIEW: "Explain fork/join parallelism." →
   Recursively split work into sub-tasks (fork), execute concurrently,
   then wait and merge results (join).  Key benefit: work stealing
   keeps all cores busy when sub-tasks have unequal size.
"""

import time
import math
import threading
from concurrent.futures import (
    ThreadPoolExecutor,
    ProcessPoolExecutor,
    as_completed,
    wait,
    FIRST_COMPLETED,
    FIRST_EXCEPTION,
    ALL_COMPLETED,
    Future,
)


# ---------------------------------------------------------------------------
# Demo 1: Callbacks -- fire-and-forget result handling
# ---------------------------------------------------------------------------

def _slow_square(n: int) -> int:
    """Simulate a task with variable latency."""
    time.sleep(0.05 + n * 0.02)
    return n * n


def demo_callbacks():
    """Attach callbacks that run automatically when futures complete."""
    print("=" * 60)
    print("DEMO 1: Callbacks with add_done_callback()")
    print("=" * 60)

    collected = []
    lock = threading.Lock()

    def on_complete(future: Future):
        """Callback invoked by the worker thread upon completion."""
        result = future.result()
        thread = threading.current_thread().name
        with lock:
            collected.append((result, thread))

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="cb-pool") as executor:
        for n in range(6):
            fut = executor.submit(_slow_square, n)
            fut.add_done_callback(on_complete)
        # No explicit future.result() calls needed -- callbacks handle it

    print(f"  Submitted 6 tasks, collected {len(collected)} results via callbacks.")
    for result, thread in sorted(collected):
        print(f"    result={result:<4}  callback ran in: {thread}")

    # Callbacks on an already-done future fire immediately in the caller
    fut = Future()
    fut.set_result(42)
    callback_called = []
    fut.add_done_callback(lambda f: callback_called.append(f.result()))
    assert callback_called == [42], "Callback on done future should fire instantly"
    print("  Callback on already-done future fired immediately.")
    print()


# ---------------------------------------------------------------------------
# Demo 2: as_completed with timeout
# ---------------------------------------------------------------------------

def _fetch_page(page_id: int) -> dict:
    """Simulate fetching a web page with variable latency."""
    delay = 0.05 * (page_id + 1)
    time.sleep(delay)
    return {"page": page_id, "size": 1000 + page_id * 200, "delay": delay}


def demo_as_completed():
    """Process results in completion order, including timeout behavior."""
    print("=" * 60)
    print("DEMO 2: as_completed() -- completion order and timeout")
    print("=" * 60)

    page_ids = list(range(8))

    # --- Basic as_completed usage ---
    print("\n  Results arriving in completion order:")
    with ThreadPoolExecutor(max_workers=4) as executor:
        future_map = {
            executor.submit(_fetch_page, pid): pid for pid in page_ids
        }
        for i, future in enumerate(as_completed(future_map)):
            data = future.result()
            pid = future_map[future]
            print(f"    [{i+1}] page {pid} finished "
                  f"(size={data['size']}, delay={data['delay']:.2f}s)")

    # --- as_completed with timeout ---
    print("\n  Using as_completed(timeout=0.15) -- slow tasks will be missed:")
    with ThreadPoolExecutor(max_workers=4) as executor:
        futs = {executor.submit(_fetch_page, pid): pid for pid in page_ids}
        finished_count = 0
        try:
            for future in as_completed(futs, timeout=0.15):
                future.result()
                finished_count += 1
        except TimeoutError:
            pass
        timed_out = len(futs) - finished_count
        print(f"    Finished: {finished_count}, timed out: {timed_out}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: wait() with FIRST_COMPLETED
# ---------------------------------------------------------------------------

def _search_engine(name: str, query: str) -> dict:
    """Simulate querying different search backends with varying speed."""
    latencies = {"fast_db": 0.05, "medium_api": 0.15, "slow_service": 0.30}
    delay = latencies.get(name, 0.1)
    time.sleep(delay)
    return {"source": name, "query": query, "results": 10 + len(name)}


def demo_first_completed():
    """Use wait(FIRST_COMPLETED) to get the fastest result and cancel the rest."""
    print("=" * 60)
    print("DEMO 3: wait() modes -- FIRST_COMPLETED / FIRST_EXCEPTION / ALL")
    print("=" * 60)

    engines = ["fast_db", "medium_api", "slow_service"]
    query = "concurrency patterns"

    # --- FIRST_COMPLETED: race multiple backends ---
    print("\n  FIRST_COMPLETED -- race three search backends:")
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {
            executor.submit(_search_engine, eng, query): eng
            for eng in engines
        }
        done, not_done = wait(futures, return_when=FIRST_COMPLETED)

        winner = done.pop()
        result = winner.result()
        print(f"    Winner: {result['source']} ({result['results']} results)")
        print(f"    Still running: {[futures[f] for f in not_done]}")

        # Cancel remaining futures (best-effort, may already be running)
        cancelled = 0
        for f in not_done:
            if f.cancel():
                cancelled += 1
        print(f"    Cancelled {cancelled} of {len(not_done)} remaining futures.")

    # --- ALL_COMPLETED: wait for everything ---
    print("\n  ALL_COMPLETED -- gather all results:")
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(_search_engine, eng, query) for eng in engines]
        done, not_done = wait(futures, return_when=ALL_COMPLETED)
        print(f"    Done: {len(done)}, Not done: {len(not_done)}")
        for f in done:
            r = f.result()
            print(f"    {r['source']}: {r['results']} results")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Exception handling
# ---------------------------------------------------------------------------

def _risky_task(task_id: int) -> str:
    """A task that fails on certain inputs."""
    time.sleep(0.03)
    if task_id == 3:
        raise ValueError(f"Task {task_id} hit a bad input!")
    if task_id == 7:
        raise ConnectionError(f"Task {task_id} lost connection!")
    return f"task-{task_id}-ok"


def demo_exception_handling():
    """Show the three ways to handle exceptions from futures."""
    print("=" * 60)
    print("DEMO 4: Exception handling in concurrent.futures")
    print("=" * 60)

    task_ids = list(range(10))

    # --- Method 1: try/except around future.result() ---
    print("\n  Method 1: try/except on future.result()")
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(_risky_task, tid): tid for tid in task_ids}
        successes, failures = 0, 0
        for future in as_completed(futures):
            tid = futures[future]
            try:
                result = future.result()
                successes += 1
            except Exception as e:
                failures += 1
                print(f"    Task {tid} failed: {type(e).__name__}: {e}")
    print(f"    Successes: {successes}, Failures: {failures}")

    # --- Method 2: future.exception() for non-blocking check ---
    print("\n  Method 2: future.exception() -- inspect without raising")
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(_risky_task, tid) for tid in task_ids]
        wait(futures, return_when=ALL_COMPLETED)
        for f in futures:
            exc = f.exception()
            if exc is not None:
                print(f"    Exception object: {type(exc).__name__}({exc})")

    # --- Method 3: FIRST_EXCEPTION to fail fast ---
    print("\n  Method 3: wait(FIRST_EXCEPTION) -- fail fast")
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(_risky_task, tid) for tid in task_ids]
        done, not_done = wait(futures, return_when=FIRST_EXCEPTION)
        errored = [f for f in done if f.exception() is not None]
        print(f"    Done: {len(done)}, Not done: {len(not_done)}, "
              f"Errored: {len(errored)}")
        if errored:
            exc = errored[0].exception()
            print(f"    First error: {type(exc).__name__}: {exc}")
    print()


# ---------------------------------------------------------------------------
# Demo 5: ProcessPoolExecutor for CPU-bound work
# ---------------------------------------------------------------------------

def _is_prime(n: int) -> bool:
    """Check if n is prime (intentionally CPU-heavy for large n)."""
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


def _count_primes_in_range(start_end: tuple[int, int]) -> int:
    """Count primes in [start, end). Must be top-level for pickling."""
    start, end = start_end
    return sum(1 for n in range(start, end) if _is_prime(n))


def demo_process_pool():
    """Compare ThreadPool vs ProcessPool on CPU-bound prime counting."""
    print("=" * 60)
    print("DEMO 5: ProcessPoolExecutor -- CPU-bound prime counting")
    print("=" * 60)

    limit = 200_000
    num_chunks = 8
    chunk_size = limit // num_chunks
    chunks = [(i * chunk_size, (i + 1) * chunk_size) for i in range(num_chunks)]

    # --- Sequential baseline ---
    start = time.perf_counter()
    seq_total = sum(_count_primes_in_range(c) for c in chunks)
    seq_time = time.perf_counter() - start
    print(f"\n  Primes below {limit:,}: {seq_total:,}")
    print(f"  Sequential:          {seq_time:.3f}s")

    # --- ThreadPoolExecutor (GIL limits parallelism) ---
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as executor:
        thread_total = sum(executor.map(_count_primes_in_range, chunks))
    thread_time = time.perf_counter() - start
    print(f"  ThreadPool (4w):     {thread_time:.3f}s  "
          f"(speedup: {seq_time / thread_time:.1f}x)")

    # --- ProcessPoolExecutor (bypasses GIL) ---
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=4) as executor:
        proc_total = sum(executor.map(_count_primes_in_range, chunks))
    proc_time = time.perf_counter() - start
    print(f"  ProcessPool (4w):    {proc_time:.3f}s  "
          f"(speedup: {seq_time / proc_time:.1f}x)")

    assert seq_total == thread_total == proc_total, "Results mismatch!"
    print(f"\n  All three approaches found {seq_total:,} primes -- results match.")
    print("  ProcessPool achieves real parallelism for CPU-bound work.")
    print("  ThreadPool shows ~1x speedup due to the GIL.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  Day 27: concurrent.futures Advanced")
    print("*" * 60)
    print()

    demo_callbacks()
    demo_as_completed()
    demo_first_completed()
    demo_exception_handling()
    demo_process_pool()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. add_done_callback() lets you react to completion without blocking.
     Callbacks run in the worker thread -- protect shared state with locks.

  2. as_completed(futures, timeout) yields futures in FINISH order.
     Pair with a future->metadata dict for real-world dispatch patterns.

  3. wait(fs, return_when=...) partitions futures into done/not_done:
       FIRST_COMPLETED -- react to the fastest result immediately.
       FIRST_EXCEPTION -- fail fast when any task raises.
       ALL_COMPLETED   -- block until everything finishes.

  4. Exception handling: future.result() re-raises, future.exception()
     returns the exception object. Unread exceptions vanish silently,
     so always check your futures.

  5. ProcessPoolExecutor has the same API as ThreadPoolExecutor but
     runs tasks in separate OS processes, bypassing the GIL. Use it
     for CPU-bound work. Arguments and results must be picklable.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: concurrent.futures — executors, futures, submit, and map
#   https://docs.python.org/3/library/concurrent.futures.html
# - Python docs: Future.add_done_callback — completion callbacks and which
#   thread runs them
#   https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.Future.add_done_callback
# - Python docs: as_completed — consume results in finish order, not submit
#   order
#   https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.as_completed
# - PEP 3148 — the design of the futures/executor abstraction
#   https://peps.python.org/pep-3148/
# =============================================================================
