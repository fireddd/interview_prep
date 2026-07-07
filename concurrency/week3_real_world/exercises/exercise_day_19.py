"""
Exercise -- Day 19: Thread Pool
===============================
Thread pools reuse a fixed set of worker threads instead of spawning
a new one for every task.  Python's concurrent.futures module provides
ThreadPoolExecutor, pairing each submitted task with a Future object.

This file contains:
  1. A 5-question multiple-choice quiz
  2. Four hands-on exercises (with starter code)
  3. Full solutions at the bottom
"""

import time
import threading
from queue import Queue
from concurrent.futures import ThreadPoolExecutor, as_completed, Future
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ -- Thread Pools, Futures, and Executors
# ============================================================

# Q1: Main advantage of a thread pool over one-thread-per-task?
#   A) Pool threads run faster than regular threads.
#   B) Avoids overhead of repeatedly creating/destroying threads.
#   C) Thread pools bypass the GIL entirely.
#   D) Thread pools automatically use multiple CPU cores.
quiz_1 = ""

# Q2: Which ThreadPoolExecutor method returns a Future?
#   A) map()   B) apply()   C) submit()   D) run()
quiz_2 = ""

# Q3: What does Future.result(timeout=5) do if the task is still running?
#   A) Returns None silently.
#   B) Cancels the task and returns a default.
#   C) Raises concurrent.futures.TimeoutError.
#   D) Blocks indefinitely ignoring the timeout.
quiz_3 = ""

# Q4: How does executor.map() differ from executor.submit()?
#   A) map() returns an ordered result iterator; submit() returns Futures.
#   B) map() is sequential; submit() is parallel.
#   C) map() supports callbacks; submit() does not.
#   D) No practical difference.
quiz_4 = ""

# Q5: What happens when you call executor.shutdown(wait=True)?
#   A) All pending tasks are cancelled immediately.
#   B) Stops accepting new tasks, blocks until running tasks finish.
#   C) Worker threads are killed with no cleanup.
#   D) Only the currently running task is allowed to finish.
quiz_5 = ""

# ============================================================
# EXERCISE 1 -- Build a SimpleThreadPool class
# ============================================================
# Build a pool from scratch with threading.Thread and queue.Queue.
#   - __init__: accept max_workers, start that many daemon threads.
#   - submit(fn, *args): enqueue work.
#   - shutdown(): send sentinel values and join every worker.

class SimpleThreadPool:
    def __init__(self, max_workers: int = 4):
        pass  # TODO

    def _worker(self):
        pass  # TODO

    def submit(self, fn, *args):
        pass  # TODO

    def shutdown(self):
        pass  # TODO

# ============================================================
# EXERCISE 2 -- Concurrent downloads with ThreadPoolExecutor
# ============================================================
# Use ThreadPoolExecutor + as_completed() to run fake_download
# for each URL concurrently and collect results.

def fake_download(url: str) -> str:
    time.sleep(0.3)
    return f"Content of {url} ({len(url)} chars)"

def concurrent_downloads(urls: list[str]) -> dict[str, str]:
    results = {}
    # TODO: use ThreadPoolExecutor and as_completed()
    return results

# ============================================================
# EXERCISE 3 -- Compare submit() vs map()
# ============================================================
# Square a list of numbers with ThreadPoolExecutor two ways.
# Both must return a list of squared values in original order.

def square(n: int) -> int:
    time.sleep(0.05)
    return n * n

def squares_via_submit(numbers: list[int]) -> list[int]:
    return []  # TODO

def squares_via_map(numbers: list[int]) -> list[int]:
    return []  # TODO

# ============================================================
# EXERCISE 4 -- Graceful shutdown with cancellation
# ============================================================
# Submit 20 slow tasks to a pool of 2 workers.  After 0.5s,
# cancel all futures not yet started, then shut down the
# executor.  Return (completed_count, cancelled_count).

def slow_task(task_id: int) -> int:
    time.sleep(0.3)
    return task_id

def graceful_shutdown_demo() -> tuple[int, int]:
    return (0, 0)  # TODO


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

_solution_quiz = {
    "quiz_1": "B",  # reuse avoids creation/destruction overhead
    "quiz_2": "C",  # submit() returns a Future
    "quiz_3": "C",  # raises TimeoutError
    "quiz_4": "A",  # map -> ordered iterator; submit -> Futures
    "quiz_5": "B",  # blocks until running tasks finish
}

class SimpleThreadPoolSolution:
    def __init__(self, max_workers: int = 4):
        self._queue: Queue = Queue()
        self._workers = []
        for _ in range(max_workers):
            t = threading.Thread(target=self._worker, daemon=True)
            t.start()
            self._workers.append(t)

    def _worker(self):
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                break
            fn, args = item
            try:
                fn(*args)
            except Exception as exc:
                print(f"Worker error: {exc}")
            finally:
                self._queue.task_done()

    def submit(self, fn, *args):
        self._queue.put((fn, args))

    def shutdown(self):
        for _ in self._workers:
            self._queue.put(None)
        for t in self._workers:
            t.join()

def concurrent_downloads_solution(urls: list[str]) -> dict[str, str]:
    results = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        fut_to_url = {ex.submit(fake_download, u): u for u in urls}
        for fut in as_completed(fut_to_url):
            url = fut_to_url[fut]
            results[url] = fut.result()
    return results

def squares_via_submit_solution(numbers: list[int]) -> list[int]:
    with ThreadPoolExecutor(max_workers=4) as ex:
        futures = [ex.submit(square, n) for n in numbers]
        return [f.result() for f in futures]

def squares_via_map_solution(numbers: list[int]) -> list[int]:
    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(square, numbers))

def graceful_shutdown_demo_solution() -> tuple[int, int]:
    completed, cancelled = 0, 0
    futures: list[Future] = []
    executor = ThreadPoolExecutor(max_workers=2)
    for i in range(20):
        futures.append(executor.submit(slow_task, i))
    time.sleep(0.5)
    for f in futures:
        if not f.done():
            f.cancel()
    executor.shutdown(wait=True)
    for f in futures:
        if f.cancelled():
            cancelled += 1
        elif f.done() and not f.exception():
            completed += 1
    return (completed, cancelled)


# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_simple_thread_pool():
    """
    Implement a simple thread pool with a work queue from scratch.

    Your pool should:
      1. Accept a max_workers parameter (number of worker threads).
      2. Start that many daemon threads, each pulling tasks from a Queue.
      3. Have a submit(fn, *args) method that enqueues work.
      4. Have a shutdown() method that sends one sentinel (None) per worker
         and joins all worker threads.

    Test it by submitting 12 tasks that each append their task_id * 10
    to a shared list (protected by a Lock). After shutdown, verify the
    list contains all 12 expected values.

    Hint: See Day 19, Section 2 (Building a pool from scratch) -- each
    worker thread runs a loop: get item from queue, if None break,
    otherwise call fn(*args).
    """
    import threading
    from queue import Queue

    class MyThreadPool:
        def __init__(self, max_workers=4):
            self._queue = Queue()
            self._workers = []
            for _ in range(max_workers):
                # TODO: Create and start a daemon thread running self._worker
                pass  # Replace with your implementation

        def _worker(self):
            while True:
                item = self._queue.get()
                # TODO: If item is None, break (shutdown signal)
                # TODO: Otherwise, unpack (fn, args) and call fn(*args)
                pass  # Replace with your implementation

        def submit(self, fn, *args):
            # TODO: Put (fn, args) onto the queue
            pass  # Replace with your implementation

        def shutdown(self):
            # TODO: Put one None per worker onto the queue
            # TODO: Join all worker threads
            pass  # Replace with your implementation

    # --- Test the pool ---
    results = []
    lock = threading.Lock()

    def task(task_id):
        with lock:
            results.append(task_id * 10)

    pool = MyThreadPool(max_workers=3)
    for i in range(12):
        pool.submit(task, i)
    pool.shutdown()

    assert sorted(results) == [i * 10 for i in range(12)], (
        f"Expected {[i*10 for i in range(12)]}, got {sorted(results)}"
    )
    print(f"PASSED: Thread pool processed 12 tasks, results = {sorted(results)}")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║             STOP — CODING-EXERCISE SOLUTIONS BELOW               ║
# ║   Try the coding exercises above before scrolling past here.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_coding_exercise_1_simple_thread_pool():
    """Reference solution for coding_exercise_1_simple_thread_pool."""
    import threading
    from queue import Queue

    class MyThreadPool:
        def __init__(self, max_workers=4):
            self._queue = Queue()
            self._workers = []
            for _ in range(max_workers):
                t = threading.Thread(target=self._worker, daemon=True)
                t.start()
                self._workers.append(t)

        def _worker(self):
            while True:
                item = self._queue.get()
                if item is None:
                    self._queue.task_done()
                    break
                fn, args = item
                try:
                    fn(*args)
                finally:
                    self._queue.task_done()

        def submit(self, fn, *args):
            self._queue.put((fn, args))

        def shutdown(self):
            for _ in self._workers:
                self._queue.put(None)
            for t in self._workers:
                t.join()

    # --- Test the pool ---
    results = []
    lock = threading.Lock()

    def task(task_id):
        with lock:
            results.append(task_id * 10)

    pool = MyThreadPool(max_workers=3)
    for i in range(12):
        pool.submit(task, i)
    pool.shutdown()

    assert sorted(results) == [i * 10 for i in range(12)], (
        f"Expected {[i*10 for i in range(12)]}, got {sorted(results)}"
    )
    print(f"PASSED: Thread pool processed 12 tasks, results = {sorted(results)}")


# ============================================================
if __name__ == "__main__":
    print("=" * 56)
    print("Day 15: Thread Pool -- running solution demos")
    print("=" * 56)

    print("\n--- Quiz Answers ---")
    for k, v in _solution_quiz.items():
        print(f"  {k}: {v}")

    print("\n--- Exercise 1: SimpleThreadPool ---")
    collected = []
    lock = threading.Lock()
    pool = SimpleThreadPoolSolution(max_workers=3)
    for i in range(6):
        def task(x):
            time.sleep(0.1)
            with lock:
                collected.append(x * 10)
        pool.submit(task, i)
    pool.shutdown()
    print(f"  Results (sorted): {sorted(collected)}")

    print("\n--- Exercise 2: Concurrent Downloads ---")
    urls = ["https://example.com/a", "https://example.com/b", "https://example.com/c"]
    t0 = time.perf_counter()
    dl = concurrent_downloads_solution(urls)
    dt = time.perf_counter() - t0
    for u, c in dl.items():
        print(f"  {u} -> {c}")
    print(f"  Done in {dt:.2f}s (sequential ~ {0.3*len(urls):.1f}s)")

    print("\n--- Exercise 3: submit() vs map() ---")
    nums = list(range(1, 9))
    r1 = squares_via_submit_solution(nums)
    r2 = squares_via_map_solution(nums)
    print(f"  submit: {r1}")
    print(f"  map:    {r2}")
    print(f"  Match:  {r1 == r2}")

    print("\n--- Exercise 4: Graceful Shutdown ---")
    done, canc = graceful_shutdown_demo_solution()
    print(f"  Completed: {done}, Cancelled: {canc}")

    print("\n" + "=" * 56)
    print("CODING EXERCISES")
    print("=" * 56)
    print("Uncomment to run:")
    print("  coding_exercise_1_simple_thread_pool()")
    # coding_exercise_1_simple_thread_pool()
    print("\n--- Coding Exercise 1 Solution ---")
    solution_coding_exercise_1_simple_thread_pool()

    print("\n" + "=" * 56)
    print("All demos finished.")
