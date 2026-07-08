"""
Day 31: Asyncio -- Cooperative Concurrency
==========================================

Asyncio is Python's built-in framework for writing concurrent code using a
single thread. Instead of OS-level preemptive scheduling (threads), asyncio
uses cooperative scheduling: coroutines voluntarily yield control at "await"
points, and an event loop decides which coroutine to resume next.

1) THE EVENT LOOP
   --------------
   The event loop is the heart of asyncio. It maintains a queue of ready-to-
   run coroutines and watches for I/O events (sockets, timers, signals).
   On each iteration ("tick") it:
     a) Runs all ready callbacks/coroutines until they hit an "await".
     b) Polls the OS for I/O readiness (using epoll/kqueue/IOCP).
     c) Wakes up coroutines whose I/O or timer is ready.
   Because everything runs on ONE thread, there are no race conditions on
   shared state -- no locks needed! The tradeoff: a coroutine that blocks
   without awaiting will freeze the entire loop.

    INTERVIEW: "What is asyncio and when do you use it?" → asyncio is
    Python's single-threaded cooperative concurrency framework. Coroutines
    yield control at await points, and an event loop schedules them. Use it
    for I/O-bound workloads with many concurrent connections (web scrapers,
    API gateways) where thread-per-connection would waste memory. Since
    everything runs on one thread, there are no data races on shared state.

2) COROUTINES AND async/await
   --------------------------
   A coroutine is defined with "async def". Calling it returns a coroutine
   object (not a result). You must "await" it to actually execute it.
     - "await" suspends the current coroutine, returns control to the loop,
       and resumes when the awaited thing is done.
     - Only coroutines, tasks, and futures are awaitable.

    INTERVIEW: "What is the difference between concurrency and parallelism?"
    → Concurrency is about managing multiple tasks that can make progress
    independently -- asyncio does this on a single thread by interleaving at
    await points. Parallelism is about running tasks simultaneously on
    multiple CPU cores -- multiprocessing achieves this. asyncio is
    concurrent but not parallel; multiprocessing is both.

3) asyncio.gather() -- CONCURRENT EXECUTION
   -----------------------------------------
   gather(*coroutines) schedules all of them concurrently and returns a list
   of their results in the same order. If any raises an exception, the
   others keep running (unless return_exceptions=False, the default, which
   re-raises the first exception).

4) asyncio.create_task() -- BACKGROUND TASKS
   ------------------------------------------
   create_task(coro) wraps a coroutine in a Task and schedules it to run
   "in the background." The calling coroutine can continue doing other
   work. The task runs whenever the caller awaits something else. You must
   eventually await (or cancel) each task, or its exceptions will be lost.

5) asyncio.Queue -- ASYNC PRODUCER/CONSUMER
   -----------------------------------------
   asyncio.Queue is the async equivalent of queue.Queue. Producers call
   "await queue.put(item)" and consumers call "await queue.get()". The
   queue is NOT thread-safe -- it is designed for coroutines sharing a
   single thread within the same event loop.

6) asyncio.Semaphore -- LIMITING CONCURRENCY
   ------------------------------------------
   A semaphore limits how many coroutines can enter a critical section
   concurrently. Use it as "async with sem:" to acquire/release. This is
   essential for rate-limiting API calls, database connections, etc.
"""

import asyncio
import time
import random


# ---------------------------------------------------------------------------
# Demo 1: Basics of async/await
# ---------------------------------------------------------------------------

async def _greet(name: str, delay: float) -> str:
    """A simple coroutine that simulates async work."""
    print(f"    [{name}] starting (will take {delay:.1f}s)")
    await asyncio.sleep(delay)  # Yields control to the event loop
    msg = f"Hello from {name}!"
    print(f"    [{name}] done")
    return msg


async def demo_basics():
    """Show how async def and await work."""
    print("=" * 60)
    print("DEMO 1: async/await basics")
    print("=" * 60)

    # Calling an async function returns a coroutine object, not the result.
    coro = _greet("Alice", 0.1)
    print(f"  Type of coro: {type(coro)}")

    # You MUST await it to get the actual result.
    result = await coro
    print(f"  Result: {result}")

    # Without await, these two run sequentially because each await blocks
    # the current coroutine until the sleep finishes.
    print("\n  Sequential execution (await one, then the other):")
    start = time.perf_counter()
    r1 = await _greet("Bob", 0.15)
    r2 = await _greet("Carol", 0.15)
    elapsed = time.perf_counter() - start
    print(f"  Total time: {elapsed:.3f}s (sequential ~ 0.30s)")
    print()


# ---------------------------------------------------------------------------
# Demo 2: asyncio.gather() -- run coroutines concurrently
# ---------------------------------------------------------------------------

async def _fetch_page(url: str) -> dict:
    """Simulate fetching a web page asynchronously."""
    delay = random.uniform(0.05, 0.2)
    await asyncio.sleep(delay)
    return {"url": url, "status": 200, "latency": round(delay, 3)}


async def demo_gather():
    """Show how gather() runs coroutines concurrently."""
    print("=" * 60)
    print("DEMO 2: asyncio.gather() -- concurrent coroutines")
    print("=" * 60)

    urls = [f"https://api.example.com/data/{i}" for i in range(8)]

    # --- Sequential for comparison ---
    print("\n  Sequential fetches:")
    start = time.perf_counter()
    sequential_results = []
    for url in urls:
        result = await _fetch_page(url)
        sequential_results.append(result)
    seq_time = time.perf_counter() - start
    print(f"    {len(urls)} pages in {seq_time:.3f}s")

    # --- Concurrent with gather ---
    print("\n  Concurrent fetches with gather():")
    start = time.perf_counter()
    concurrent_results = await asyncio.gather(*[_fetch_page(u) for u in urls])
    gather_time = time.perf_counter() - start
    print(f"    {len(urls)} pages in {gather_time:.3f}s")
    print(f"    Speedup: {seq_time / gather_time:.1f}x")

    # gather preserves order
    for r in concurrent_results[:3]:
        print(f"    {r['url']} -> status={r['status']}, latency={r['latency']}s")
    print(f"    ... and {len(concurrent_results) - 3} more")

    # --- gather with return_exceptions=True ---
    print("\n  gather with return_exceptions=True (errors don't kill others):")

    async def _maybe_fail(n: int) -> str:
        await asyncio.sleep(0.02)
        if n == 3:
            raise ValueError(f"Task {n} exploded!")
        return f"ok-{n}"

    results = await asyncio.gather(
        *[_maybe_fail(i) for i in range(5)],
        return_exceptions=True
    )
    for i, r in enumerate(results):
        label = "ERROR" if isinstance(r, Exception) else "OK"
        print(f"    Task {i}: [{label}] {r}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: asyncio.create_task() -- background tasks
# ---------------------------------------------------------------------------

async def _heartbeat(interval: float, count: int):
    """Send periodic heartbeats (runs in the background)."""
    for i in range(count):
        await asyncio.sleep(interval)
        print(f"    [heartbeat] pulse {i + 1}/{count}")


async def _long_computation() -> int:
    """Simulate a long computation broken into async-friendly chunks."""
    total = 0
    for chunk in range(5):
        await asyncio.sleep(0.08)  # Yield control between chunks
        total += (chunk + 1) * 10
    return total


async def demo_create_task():
    """Show how create_task() runs coroutines in the background."""
    print("=" * 60)
    print("DEMO 3: asyncio.create_task() -- background tasks")
    print("=" * 60)

    # create_task schedules the heartbeat to run in the background.
    # It will execute whenever the main coroutine awaits something.
    heartbeat_task = asyncio.create_task(_heartbeat(0.1, 4))

    print("  Main coroutine: starting long computation...")
    result = await _long_computation()
    print(f"  Main coroutine: computation result = {result}")

    # IMPORTANT: always await tasks to collect results or exceptions.
    await heartbeat_task
    print("  Heartbeat task finished.")

    # --- Cancelling a task ---
    print("\n  Cancelling a background task:")
    endless_task = asyncio.create_task(_heartbeat(0.05, 100))
    await asyncio.sleep(0.18)  # Let a few heartbeats fire
    endless_task.cancel()
    try:
        await endless_task
    except asyncio.CancelledError:
        print("    Task was cancelled successfully.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: asyncio.Queue -- async producer/consumer
# ---------------------------------------------------------------------------

async def _async_producer(queue: asyncio.Queue, producer_id: int, count: int):
    """Produce items and put them on the async queue."""
    for i in range(count):
        item = f"P{producer_id}-item-{i}"
        await asyncio.sleep(random.uniform(0.01, 0.05))
        await queue.put(item)
        print(f"    [producer-{producer_id}] put: {item}")
    print(f"    [producer-{producer_id}] finished producing")


async def _async_consumer(queue: asyncio.Queue, consumer_id: int,
                          processed: list):
    """Consume items from the async queue until cancelled."""
    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=0.3)
            await asyncio.sleep(random.uniform(0.02, 0.06))
            processed.append(item)
            print(f"    [consumer-{consumer_id}] processed: {item}")
            queue.task_done()
        except asyncio.TimeoutError:
            print(f"    [consumer-{consumer_id}] timed out, exiting")
            break


async def demo_async_producer_consumer():
    """Producer/consumer pattern using asyncio.Queue."""
    print("=" * 60)
    print("DEMO 4: asyncio.Queue -- async producer/consumer")
    print("=" * 60)

    q: asyncio.Queue = asyncio.Queue(maxsize=5)
    processed: list = []

    # Launch 2 producers and 3 consumers as concurrent tasks
    producers = [
        asyncio.create_task(_async_producer(q, pid, 4))
        for pid in range(2)
    ]
    consumers = [
        asyncio.create_task(_async_consumer(q, cid, processed))
        for cid in range(3)
    ]

    # Wait for all producers to finish
    await asyncio.gather(*producers)
    print("  All producers finished.")

    # Wait for the queue to be fully processed
    await q.join()
    print("  Queue fully drained.")

    # Consumers will exit on their own via timeout; await them
    await asyncio.gather(*consumers)

    print(f"  Total items processed: {len(processed)}")
    assert len(processed) == 8, f"Expected 8, got {len(processed)}"
    print()


# ---------------------------------------------------------------------------
# Demo 5: asyncio.Semaphore -- limiting concurrency
# ---------------------------------------------------------------------------

async def _rate_limited_request(sem: asyncio.Semaphore, request_id: int,
                                results: list):
    """Simulate an API call that respects a concurrency limit."""
    async with sem:
        print(f"    [req-{request_id:02d}] started  (active slots used)")
        await asyncio.sleep(random.uniform(0.05, 0.15))
        results.append(request_id)
        print(f"    [req-{request_id:02d}] finished (slot released)")


async def demo_semaphore():
    """Show how Semaphore limits the number of concurrent coroutines."""
    print("=" * 60)
    print("DEMO 5: asyncio.Semaphore -- limiting concurrency")
    print("=" * 60)

    max_concurrent = 3
    total_requests = 10
    sem = asyncio.Semaphore(max_concurrent)
    results: list = []

    print(f"\n  Launching {total_requests} requests with "
          f"max {max_concurrent} concurrent:\n")

    start = time.perf_counter()
    tasks = [
        asyncio.create_task(_rate_limited_request(sem, i, results))
        for i in range(total_requests)
    ]
    await asyncio.gather(*tasks)
    elapsed = time.perf_counter() - start

    print(f"\n  Completed {len(results)} requests in {elapsed:.3f}s")

    # With max 3 concurrent and ~0.1s average per request, 10 requests
    # should take roughly ceil(10/3) * 0.1 = ~0.4s, not 10 * 0.1 = 1.0s
    theoretical_sequential = total_requests * 0.1
    print(f"  Sequential estimate:   ~{theoretical_sequential:.1f}s")
    print(f"  Actual (bounded):       {elapsed:.3f}s")
    print(f"  Without semaphore, all {total_requests} would run at once.")
    print(f"  Semaphore ensures at most {max_concurrent} run concurrently.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  Day 24: Asyncio -- Cooperative Concurrency")
    print("*" * 60)
    print()

    async def main():
        await demo_basics()
        await demo_gather()
        await demo_create_task()
        await demo_async_producer_consumer()
        await demo_semaphore()

    asyncio.run(main())

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. Asyncio uses ONE thread with cooperative scheduling. Coroutines
     yield control at "await" points; the event loop picks the next
     coroutine to resume. No OS context switches, no locks needed.

  2. "async def" creates a coroutine function. Calling it returns a
     coroutine object. You MUST await it to execute it.

  3. asyncio.gather(*coros) runs coroutines concurrently and returns
     results in order. Use return_exceptions=True to prevent one
     failure from losing the results of the others.

  4. asyncio.create_task(coro) schedules a coroutine to run in the
     background. Always await your tasks -- un-awaited tasks can
     silently swallow exceptions.

  5. asyncio.Queue is the async equivalent of queue.Queue for the
     producer/consumer pattern. It is NOT thread-safe -- it is meant
     for coroutines within a single event loop.

  6. asyncio.Semaphore limits how many coroutines can enter a section
     concurrently. Essential for rate-limiting API calls, DB connections,
     or any shared resource with a capacity limit.

  7. NEVER call time.sleep() inside async code -- it blocks the entire
     event loop. Always use "await asyncio.sleep()" instead.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: asyncio event loop — the loop, callbacks, and OS I/O polling
#   https://docs.python.org/3/library/asyncio-eventloop.html
# - Python docs: Coroutines and Tasks — async def, await, run, gather, and
#   tasks
#   https://docs.python.org/3/library/asyncio-task.html
# - PEP 3156 — the asyncio design and event-loop rationale
#   https://peps.python.org/pep-3156/
# =============================================================================
