"""
Exercise — Day 31: Asyncio
============================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_24.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What does `await` do inside an async function?
    A) It blocks the entire thread until the awaited coroutine finishes
    B) It yields control back to the event loop, which can run other tasks
    C) It creates a new OS thread for the coroutine
    D) It cancels the current coroutine

Q2: What is the key difference between asyncio.gather() and asyncio.TaskGroup?
    A) gather() runs tasks sequentially; TaskGroup runs them concurrently
    B) TaskGroup propagates the first exception and cancels siblings;
       gather() by default lets remaining tasks continue
    C) gather() is faster because it uses multiple threads
    D) TaskGroup can only run two tasks at a time

Q3: What does asyncio.Semaphore(5) do?
    A) Creates 5 event loops
    B) Limits concurrent access so at most 5 coroutines hold the
       semaphore at once
    C) Runs exactly 5 coroutines in parallel on separate threads
    D) Queues exactly 5 coroutines and discards the rest

Q4: How does asyncio.Queue differ from queue.Queue?
    A) asyncio.Queue uses locks internally; queue.Queue does not
    B) asyncio.Queue.get() is a coroutine that yields to the event
       loop when the queue is empty; queue.Queue.get() blocks the thread
    C) asyncio.Queue is faster because it runs on multiple cores
    D) There is no difference; they are interchangeable

Q5: What happens if you call a coroutine function without `await`?
    A) It runs immediately and returns the result
    B) It raises a SyntaxError
    C) It returns a coroutine object that is never scheduled, and
       Python emits a "coroutine was never awaited" warning
    D) It blocks the event loop forever

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  await yields control to the event loop for cooperative scheduling.
Q2 = B  TaskGroup cancels siblings on first error; gather continues by default.
Q3 = B  Semaphore limits the number of concurrent holders.
Q4 = B  asyncio.Queue.get() is awaitable and non-blocking to the loop.
Q5 = C  The coroutine object is created but never executed.
"""

import asyncio
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Run 100 concurrent sleeps
# =============================================================================
# Create 100 coroutines that each sleep for 0.1 seconds. Run them all
# concurrently using asyncio.gather(). Measure the total wall-clock time
# and verify it is well under 10 seconds (i.e., they ran concurrently,
# not sequentially).

async def exercise_1_concurrent_sleeps():
    """
    TODO:
    1. Create a coroutine `sleeper(task_id)` that sleeps for 0.1s and
       returns task_id.
    2. Use asyncio.gather() to run 100 sleepers concurrently.
    3. Record start/end time and print elapsed time and result count.
    """
    pass


# =============================================================================
# EXERCISE 2: Async producer-consumer
# =============================================================================
# Build a producer-consumer pipeline using asyncio.Queue.
# - One producer pushes 20 items (integers 0..19) into the queue with a
#   small delay (0.02s) between each.
# - Two consumers pull items from the queue and "process" each by sleeping
#   0.05s, collecting results in a shared list.
# - Use a sentinel (None) to signal consumers to stop.

async def exercise_2_async_producer_consumer():
    """
    TODO:
    1. Create an asyncio.Queue with maxsize=5.
    2. Write async def producer(q) that puts 0..19, then puts None
       once per consumer.
    3. Write async def consumer(q, name, results) that gets items,
       sleeps 0.05s per item, and appends (name, item) to results.
    4. Run producer + 2 consumers concurrently with gather().
    5. Print results and total elapsed time.
    """
    pass


# =============================================================================
# EXERCISE 3: Semaphore-limited concurrent operations
# =============================================================================
# Simulate hitting a rate-limited API: you have 15 requests to make,
# but the "server" only allows 3 concurrent connections. Use an
# asyncio.Semaphore to enforce the limit. Each request sleeps 0.1s.
# Verify that the total time is roughly ceil(15/3) * 0.1 = 0.5s,
# not 0.1s (no limit) or 1.5s (sequential).

async def exercise_3_semaphore_limit():
    """
    TODO:
    1. Create asyncio.Semaphore(3).
    2. Write async def limited_request(sem, request_id) that acquires
       the semaphore, sleeps 0.1s, and returns request_id.
    3. Use asyncio.gather() to run 15 limited_requests concurrently.
    4. Print elapsed time and verify it is around 0.5s.
    """
    pass


# =============================================================================
# EXERCISE 4: TaskGroup error handling
# =============================================================================
# Use asyncio.TaskGroup (Python 3.11+) to run 5 tasks. Task #3 should
# raise a ValueError after 0.05s. Observe that TaskGroup cancels the
# remaining tasks and wraps errors in ExceptionGroup. Catch the
# ExceptionGroup and report which task failed.

async def exercise_4_taskgroup_errors():
    """
    TODO:
    1. Write async def worker(task_id) that sleeps 0.1s and returns
       task_id, but if task_id == 3, raise ValueError after 0.05s.
    2. Use `async with asyncio.TaskGroup() as tg:` to create 5 tasks.
    3. Wrap the TaskGroup in try/except ExceptionGroup (or
       BaseExceptionGroup) to catch the error.
    4. Print which task(s) failed and the error message.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝


async def solution_1():
    print("  --- Solution 1: 100 Concurrent Sleeps ---")

    async def sleeper(task_id):
        await asyncio.sleep(0.1)
        return task_id

    start = time.perf_counter()
    results = await asyncio.gather(*(sleeper(i) for i in range(100)))
    elapsed = time.perf_counter() - start

    print(f"  Completed {len(results)} tasks in {elapsed:.3f}s")
    print(f"  Concurrent (< 1s): {elapsed < 1.0}")
    print(f"  Sequential would take: ~10.0s")
    print()


async def solution_2():
    print("  --- Solution 2: Async Producer-Consumer ---")
    results = []
    num_consumers = 2

    async def producer(q):
        for i in range(20):
            await q.put(i)
            await asyncio.sleep(0.02)
        for _ in range(num_consumers):
            await q.put(None)

    async def consumer(q, name, out):
        while True:
            item = await q.get()
            if item is None:
                q.task_done()
                break
            await asyncio.sleep(0.05)
            out.append((name, item))
            q.task_done()

    q = asyncio.Queue(maxsize=5)
    start = time.perf_counter()
    await asyncio.gather(
        producer(q),
        consumer(q, "C1", results),
        consumer(q, "C2", results),
    )
    elapsed = time.perf_counter() - start

    print(f"  Items processed: {len(results)}")
    print(f"  By C1: {sum(1 for n, _ in results if n == 'C1')}")
    print(f"  By C2: {sum(1 for n, _ in results if n == 'C2')}")
    print(f"  Elapsed: {elapsed:.3f}s")
    print()


async def solution_3():
    print("  --- Solution 3: Semaphore-Limited Requests ---")
    sem = asyncio.Semaphore(3)

    async def limited_request(request_id):
        async with sem:
            await asyncio.sleep(0.1)
            return request_id

    start = time.perf_counter()
    results = await asyncio.gather(*(limited_request(i) for i in range(15)))
    elapsed = time.perf_counter() - start

    print(f"  Completed {len(results)} requests in {elapsed:.3f}s")
    print(f"  Expected ~0.5s (15 reqs / 3 concurrent * 0.1s each)")
    print(f"  Within range: {0.4 < elapsed < 0.8}")
    print()


async def solution_4():
    print("  --- Solution 4: TaskGroup Error Handling ---")

    async def worker(task_id):
        if task_id == 3:
            await asyncio.sleep(0.05)
            raise ValueError(f"Task {task_id} failed intentionally")
        await asyncio.sleep(0.1)
        return task_id

    try:
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(worker(i)) for i in range(5)]
    except* ValueError as eg:
        print(f"  Caught ExceptionGroup with {len(eg.exceptions)} error(s):")
        for exc in eg.exceptions:
            print(f"    - {type(exc).__name__}: {exc}")
    else:
        print("  No errors (unexpected)")

    cancelled = sum(1 for t in tasks if t.cancelled())
    print(f"  Tasks cancelled by TaskGroup: {cancelled}")
    print()


async def async_main():
    print("\n" + "=" * 60)
    print("  EXERCISE DAY 24: ASYNCIO")
    print("=" * 60 + "\n")

    print("Running solutions:\n")
    await solution_1()
    await solution_2()
    await solution_3()
    await solution_4()


if __name__ == "__main__":
    asyncio.run(async_main())
