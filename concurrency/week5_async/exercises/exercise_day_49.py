"""
Exercise -- Day 49: Cancellation, Timeouts, and Graceful Shutdown
=================================================================

Topics: asyncio.CancelledError, asyncio.wait_for, asyncio.timeout,
        asyncio.shield, graceful shutdown with events, signal handling,
        daemon vs non-daemon threads.

Instructions:
  - Answer the 5 multiple-choice questions (print your answers).
  - Complete the 4 coding exercises below the quiz.
  - Compare your work against the solutions at the bottom of this file.

Prerequisites:
  Python 3.11+  (asyncio.timeout requires 3.11)

ANSWERS: Q1=c, Q2=b, Q3=d, Q4=c, Q5=b
"""

import asyncio
import threading
import signal
import time
import queue as thread_queue
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ  (print the letter of the correct answer)
# ============================================================================

# Q1: What happens if a coroutine catches asyncio.CancelledError but does
#     NOT re-raise it?
#   a) The event loop raises RuntimeError
#   b) The task is cancelled anyway -- CancelledError cannot be suppressed
#   c) The cancellation is silently swallowed and the task appears to
#      complete normally
#   d) The task enters a "zombie" state and blocks the event loop

# Q2: What is the key difference between asyncio.wait_for(coro, timeout)
#     and asyncio.timeout(seconds)?
#   a) wait_for uses threading; timeout uses async
#   b) wait_for wraps the coroutine in a new internal task; timeout
#      operates on the current task as a context manager
#   c) wait_for raises CancelledError; timeout raises TimeoutError
#   d) wait_for is synchronous; timeout is asynchronous

# Q3: What happens to a daemon thread (daemon=True) when the main thread
#     exits?
#   a) It continues running in the background until it finishes
#   b) Its finally blocks are executed, then it is terminated
#   c) It raises SystemExit and runs cleanup handlers
#   d) It is killed immediately with no cleanup

# Q4: Which signal CANNOT be caught by a signal handler in Python?
#   a) SIGINT (Ctrl-C)
#   b) SIGTERM (terminate)
#   c) SIGKILL (kill -9)
#   d) SIGHUP (hangup)

# Q5: What does asyncio.shield(coro) do when the outer task is cancelled?
#   a) It cancels the inner coroutine but delays the CancelledError
#   b) It lets the inner coroutine keep running, but the outer task
#      still receives CancelledError
#   c) It prevents both the inner and outer tasks from being cancelled
#   d) It moves the inner coroutine to a different thread

quiz_answers = {
    "Q1": "?",
    "Q2": "?",
    "Q3": "?",
    "Q4": "?",
    "Q5": "?",
}

# Uncomment to print your answers:
# for q, a in quiz_answers.items():
#     print(f"{q}: {a}")


# ============================================================================
# EXERCISE 1 -- Cancellation with Resource Cleanup
# ============================================================================
# Goal: Write a coroutine that holds a resource (simulated) and cleans up
#       properly when cancelled.
#
#   1. Write `async def resource_worker(name, resource_log)`:
#      - `resource_log` is a list that you append strings to for tracking.
#      - Append f"{name}:acquired" to the log.
#      - Use try/except/finally:
#        - In the try block, await asyncio.sleep(10) to simulate long work.
#        - Catch asyncio.CancelledError:
#          - Append f"{name}:cancel_caught" to the log.
#          - Re-raise the CancelledError.
#        - In finally:
#          - Append f"{name}:released" to the log.
#
#   2. Write `async def test_resource_cleanup()`:
#      - Create a resource_log list.
#      - Create a task running resource_worker("db-conn", resource_log).
#      - Wait 0.05s (let it start), then cancel the task.
#      - Await the task (catching CancelledError).
#      - Assert resource_log == ["db-conn:acquired", "db-conn:cancel_caught",
#                                 "db-conn:released"]
#      - Print the log and a success message.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 2 -- Timeout Decorator Using asyncio.timeout
# ============================================================================
# Goal: Build a decorator that adds a timeout to any async function.
#
#   1. Write a decorator `with_timeout(seconds)` that:
#      - Returns a wrapper that calls the decorated async function inside
#        an `async with asyncio.timeout(seconds):` block.
#      - If the function exceeds the timeout, let TimeoutError propagate.
#      - If it finishes in time, return its result normally.
#
#   2. Write `async def test_timeout_decorator()`:
#      - Define a decorated function:
#          @with_timeout(0.2)
#          async def slow_fetch(delay):
#              await asyncio.sleep(delay)
#              return "data"
#      - Call slow_fetch(0.05) and assert it returns "data".
#      - Call slow_fetch(5.0) and assert it raises TimeoutError.
#      - Print success messages for both cases.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 3 -- Graceful Shutdown for a Threaded Worker Pool
# ============================================================================
# Goal: Build a multi-threaded worker pool that shuts down gracefully on
#       a signal (simulated).
#
#   1. Write `def pool_worker(worker_id, task_queue, stop_event, completed)`:
#      - `completed` is a list to append completed task names to.
#      - Loop while not stop_event.is_set():
#        - Try to get from task_queue with timeout=0.1.
#        - If got an item, simulate work with time.sleep(0.05), then append
#          the item to `completed`.
#        - On queue.Empty, continue the loop.
#      - After the loop, drain remaining items from the queue the same way.
#
#   2. Write `def test_threaded_pool_shutdown()`:
#      - Create a Queue and put 15 items: "task-0" through "task-14".
#      - Create a threading.Event for stop signal.
#      - Start 4 non-daemon worker threads.
#      - Sleep 0.3s (let some work happen), then set the stop event.
#      - Join all threads.
#      - Assert len(completed) == 15 (all tasks were processed or drained).
#      - Print the completed list and success message.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 4 -- Async Server with SIGTERM Drain
# ============================================================================
# Goal: Build an async task that handles a shutdown signal by draining its
#       work queue before exiting.
#
#   1. Write `async def draining_server(work_queue, shutdown_event, log)`:
#      - `log` is a list for tracking events.
#      - Append "server:started" to log.
#      - Loop while not shutdown_event.is_set():
#        - Use asyncio.wait_for(work_queue.get(), timeout=0.1) to get items.
#        - On success, append f"processed:{item}" to log.
#        - On TimeoutError, continue.
#      - After the loop, append "server:draining" to log.
#      - Drain all remaining items: get_nowait() in a loop, appending
#        f"drained:{item}" to log for each.
#      - Append "server:stopped" to log.
#
#   2. Write `async def test_draining_server()`:
#      - Create an asyncio.Queue and put 10 items: "req-0" through "req-9".
#      - Create an asyncio.Event for shutdown.
#      - Start draining_server as a task.
#      - Wait 0.3s, then set the shutdown event.
#      - Await the task.
#      - Assert "server:started" is in log.
#      - Assert "server:draining" is in log.
#      - Assert "server:stopped" is in log.
#      - Count processed + drained items in log and assert total == 10.
#      - Print the log and success message.

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _run_solutions():
    """Uncomment the call at the bottom of the file to verify."""

    # -- Quiz Answers --
    print("=" * 50)
    print("QUIZ SOLUTIONS")
    print("=" * 50)
    solutions = {"Q1": "c", "Q2": "b", "Q3": "d", "Q4": "c", "Q5": "b"}
    for q, a in solutions.items():
        print(f"  {q}: {a}")
    print()

    # -- Exercise 1 Solution --
    print("=" * 50)
    print("EXERCISE 1 SOLUTION -- Cancellation with Resource Cleanup")
    print("=" * 50)

    async def resource_worker(name, resource_log):
        resource_log.append(f"{name}:acquired")
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            resource_log.append(f"{name}:cancel_caught")
            raise
        finally:
            resource_log.append(f"{name}:released")

    async def test_resource_cleanup():
        resource_log = []
        task = asyncio.create_task(resource_worker("db-conn", resource_log))
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        expected = ["db-conn:acquired", "db-conn:cancel_caught", "db-conn:released"]
        assert resource_log == expected, f"Expected {expected}, got {resource_log}"
        print(f"  Log: {resource_log}")
        print("  Assertion passed: resource was properly cleaned up")

    asyncio.run(test_resource_cleanup())
    print()

    # -- Exercise 2 Solution --
    print("=" * 50)
    print("EXERCISE 2 SOLUTION -- Timeout Decorator")
    print("=" * 50)

    def with_timeout(seconds):
        def decorator(func):
            async def wrapper(*args, **kwargs):
                async with asyncio.timeout(seconds):
                    return await func(*args, **kwargs)
            return wrapper
        return decorator

    async def test_timeout_decorator():
        @with_timeout(0.2)
        async def slow_fetch(delay):
            await asyncio.sleep(delay)
            return "data"

        # Should succeed
        result = await slow_fetch(0.05)
        assert result == "data", f"Expected 'data', got {result!r}"
        print("  slow_fetch(0.05) returned 'data' -- OK")

        # Should time out
        try:
            await slow_fetch(5.0)
            assert False, "Should have raised TimeoutError"
        except TimeoutError:
            print("  slow_fetch(5.0) raised TimeoutError -- OK")

        print("  All assertions passed")

    asyncio.run(test_timeout_decorator())
    print()

    # -- Exercise 3 Solution --
    print("=" * 50)
    print("EXERCISE 3 SOLUTION -- Threaded Pool Shutdown")
    print("=" * 50)

    def pool_worker(worker_id, task_queue, stop_event, completed):
        while not stop_event.is_set():
            try:
                item = task_queue.get(timeout=0.1)
                time.sleep(0.05)
                completed.append(item)
            except thread_queue.Empty:
                continue
        # Drain
        while True:
            try:
                item = task_queue.get_nowait()
                time.sleep(0.05)
                completed.append(item)
            except thread_queue.Empty:
                break

    def test_threaded_pool_shutdown():
        q = thread_queue.Queue()
        for i in range(15):
            q.put(f"task-{i}")

        stop = threading.Event()
        completed = []

        threads = []
        for i in range(4):
            t = threading.Thread(
                target=pool_worker,
                args=(i, q, stop, completed),
                daemon=False,
            )
            t.start()
            threads.append(t)

        time.sleep(0.3)
        stop.set()

        for t in threads:
            t.join()

        assert len(completed) == 15, f"Expected 15, got {len(completed)}"
        print(f"  Completed: {sorted(completed)}")
        print(f"  Total: {len(completed)}")
        print("  Assertion passed: all 15 tasks processed")

    test_threaded_pool_shutdown()
    print()

    # -- Exercise 4 Solution --
    print("=" * 50)
    print("EXERCISE 4 SOLUTION -- Async Server with SIGTERM Drain")
    print("=" * 50)

    async def draining_server(work_queue, shutdown_event, log):
        log.append("server:started")
        while not shutdown_event.is_set():
            try:
                item = await asyncio.wait_for(work_queue.get(), timeout=0.1)
                log.append(f"processed:{item}")
            except asyncio.TimeoutError:
                continue
        log.append("server:draining")
        while not work_queue.empty():
            try:
                item = work_queue.get_nowait()
                log.append(f"drained:{item}")
            except asyncio.QueueEmpty:
                break
        log.append("server:stopped")

    async def test_draining_server():
        work_queue = asyncio.Queue()
        for i in range(10):
            await work_queue.put(f"req-{i}")

        shutdown = asyncio.Event()
        log = []

        task = asyncio.create_task(draining_server(work_queue, shutdown, log))
        await asyncio.sleep(0.3)
        shutdown.set()
        await task

        assert "server:started" in log
        assert "server:draining" in log
        assert "server:stopped" in log

        processed = sum(1 for e in log if e.startswith("processed:"))
        drained = sum(1 for e in log if e.startswith("drained:"))
        total = processed + drained
        assert total == 10, f"Expected 10 items handled, got {total}"

        print(f"  Log: {log}")
        print(f"  Processed: {processed}, Drained: {drained}, Total: {total}")
        print("  All assertions passed")

    asyncio.run(test_draining_server())
    print()

    print("All solutions executed successfully.")


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    print("Day 72 -- Cancellation, Timeouts, and Graceful Shutdown\n")
    print("Uncomment _run_solutions() below to check your answers.\n")
    # _run_solutions()
