"""
Exercise -- Day 47: Async Sync Primitives
==========================================

Topics: asyncio.Lock, asyncio.Semaphore, asyncio.Queue, protecting shared
        state across await points, throttling concurrency, producer-consumer.

Instructions:
  - Answer the 5 multiple-choice questions (print your answers).
  - Complete the 3 coding exercises below the quiz.
  - Compare your work against the solutions at the bottom of this file.

Prerequisites:
  Python 3.10+  (asyncio is in the standard library)
"""

import asyncio
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ  (print the letter of the correct answer)
# ============================================================================

# Q1: Why do you need asyncio.Lock even though Python has the GIL?
#   a) The GIL does not exist in async code
#   b) The GIL prevents race conditions between await points, so no lock needed
#   c) An await yields control; another task can modify shared state before
#      the first task resumes, causing a race condition
#   d) asyncio.Lock is only needed for thread safety, not task safety

# Q2: What happens if you do `lock.acquire()` without `await`?
#   a) It blocks the event loop until the lock is free
#   b) It returns a coroutine object without actually acquiring the lock
#   c) It raises a TypeError immediately
#   d) It acquires the lock synchronously and returns True

# Q3: A Semaphore initialized with `asyncio.Semaphore(3)` allows:
#   a) Only 3 tasks to exist in the event loop at once
#   b) Up to 3 tasks to hold the semaphore concurrently
#   c) A task to acquire the semaphore at most 3 times
#   d) 3 items to be stored in the internal queue

# Q4: In an asyncio.Queue producer-consumer pattern, what does
#     `await queue.join()` do?
#   a) Waits until the queue object is garbage collected
#   b) Merges two queues into one
#   c) Blocks until every item put into the queue has been marked done
#      via task_done()
#   d) Waits until at least one consumer has started

# Q5: Which statement about `async with lock:` is TRUE?
#   a) It acquires the lock, runs the body, and releases even on exception
#   b) It only releases the lock if the body succeeds without error
#   c) It is slower than manual acquire/release and should be avoided
#   d) It creates a new lock each time the block is entered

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
# EXERCISE 1 -- Async Lock for Shared State
# ============================================================================
# Goal: Multiple tasks increment a shared counter. Without a lock the final
#       value can be wrong because an `await` sits between reading and writing.
#
#   1. Create a dict `state = {"counter": 0}` and an `asyncio.Lock`.
#
#   2. `unsafe_increment(state, n)` -- loops n times: reads the counter,
#      awaits asyncio.sleep(0) (simulates yielding), then writes counter + 1.
#      Do NOT use the lock here.
#
#   3. `safe_increment(state, lock, n)` -- same logic, but wraps the
#      read-yield-write section inside `async with lock:`.
#
#   4. `main_ex1()` -- runs 5 concurrent unsafe_increment tasks (n=20 each),
#      prints the counter (likely less than 100), resets it to 0, then runs
#      5 concurrent safe_increment tasks and asserts counter == 100.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 2 -- Semaphore to Limit Concurrent Calls
# ============================================================================
# Goal: Simulate an API that allows at most 3 concurrent requests.
#
#   1. `fake_api_call(request_id, sem, log)` -- acquires the semaphore,
#      appends request_id to the `log` list (tracks concurrent entries),
#      awaits asyncio.sleep(0.3) to simulate latency, then removes
#      request_id from `log`. Before sleeping, assert len(log) <= 3.
#
#   2. `main_ex2()` -- creates Semaphore(3) and a shared log list,
#      launches 10 fake_api_call tasks via gather, measures wall time.
#      With 10 calls at 3 concurrent, each 0.3s, expect ~1.2s total.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 3 -- Async Queue Producer-Consumer
# ============================================================================
# Goal: A producer puts items onto an asyncio.Queue; multiple consumers
#       process them concurrently.
#
#   1. `producer(queue, count)` -- puts integers 0..count-1 onto the queue,
#      awaiting asyncio.sleep(0.05) between puts. Print each item produced.
#
#   2. `consumer(name, queue, results)` -- loops forever: gets an item,
#      awaits asyncio.sleep(0.1), appends (name, item) to results, calls
#      queue.task_done(). The task will be cancelled after join().
#
#   3. `main_ex3()` -- creates Queue(maxsize=5), starts the producer
#      (12 items) and 3 consumers as tasks, awaits queue.join(), cancels
#      consumers, prints per-worker counts, asserts len(results) == 12.

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _run_solutions():
    """Uncomment the call at the bottom of the file to verify."""

    print("=" * 50, "QUIZ SOLUTIONS", "=" * 50, sep="\n")
    solutions = {"Q1": "c", "Q2": "b", "Q3": "b", "Q4": "c", "Q5": "a"}
    for q, a in solutions.items():
        print(f"  {q}: {a}")

    # -- Exercise 1 --
    print("\n" + "=" * 50, "EXERCISE 1 SOLUTION", "=" * 50, sep="\n")

    async def unsafe_increment(state, n):
        for _ in range(n):
            value = state["counter"]
            await asyncio.sleep(0)
            state["counter"] = value + 1

    async def safe_increment(state, lock, n):
        for _ in range(n):
            async with lock:
                value = state["counter"]
                await asyncio.sleep(0)
                state["counter"] = value + 1

    async def main_ex1():
        state = {"counter": 0}
        lock = asyncio.Lock()
        await asyncio.gather(*(unsafe_increment(state, 20) for _ in range(5)))
        print(f"  Unsafe counter: {state['counter']}  (expected < 100)")
        state["counter"] = 0
        await asyncio.gather(*(safe_increment(state, lock, 20) for _ in range(5)))
        print(f"  Safe counter:   {state['counter']}  (expected 100)")
        assert state["counter"] == 100, f"Expected 100, got {state['counter']}"
        print("  Assertion passed: lock protected the shared state")

    asyncio.run(main_ex1())

    # -- Exercise 2 --
    print("\n" + "=" * 50, "EXERCISE 2 SOLUTION", "=" * 50, sep="\n")

    async def fake_api_call(request_id, sem, log):
        async with sem:
            log.append(request_id)
            assert len(log) <= 3, f"Too many concurrent: {len(log)}"
            await asyncio.sleep(0.3)
            log.remove(request_id)

    async def main_ex2():
        sem = asyncio.Semaphore(3)
        log = []
        start = time.perf_counter()
        await asyncio.gather(*(fake_api_call(i, sem, log) for i in range(10)))
        elapsed = time.perf_counter() - start
        print(f"  10 calls, 3 at a time: {elapsed:.2f}s  (expected ~1.2s)")
        assert elapsed < 2.0, f"Took too long: {elapsed:.2f}s"
        print("  Assertion passed: semaphore throttled concurrency")

    asyncio.run(main_ex2())

    # -- Exercise 3 --
    print("\n" + "=" * 50, "EXERCISE 3 SOLUTION", "=" * 50, sep="\n")

    async def producer(queue, count):
        for i in range(count):
            await queue.put(i)
            print(f"  Produced: {i}")
            await asyncio.sleep(0.05)

    async def consumer(name, queue, results):
        while True:
            item = await queue.get()
            await asyncio.sleep(0.1)
            results.append((name, item))
            queue.task_done()
            print(f"  {name} consumed: {item}")

    async def main_ex3():
        queue = asyncio.Queue(maxsize=5)
        results = []
        prod = asyncio.create_task(producer(queue, 12))
        workers = [
            asyncio.create_task(consumer(f"Worker-{i}", queue, results))
            for i in range(3)
        ]
        await prod
        await queue.join()
        for w in workers:
            w.cancel()
        counts = {}
        for name, _ in results:
            counts[name] = counts.get(name, 0) + 1
        for name, cnt in sorted(counts.items()):
            print(f"  {name} handled {cnt} items")
        assert len(results) == 12, f"Expected 12, got {len(results)}"
        print("  Assertion passed: all 12 items processed")

    asyncio.run(main_ex3())
    print("\nAll solutions executed successfully.")


if __name__ == "__main__":
    print("Day 33 -- Async Sync Primitives\n")
    print("Uncomment _run_solutions() below to check your answers.\n")
    # _run_solutions()
