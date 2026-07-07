"""
Exercise -- Day 44: Async Fundamentals
=======================================

Topics: coroutines, await, asyncio.run, asyncio.gather, event loop basics.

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

# Q1: What does the `async def` keyword combination create?
#   a) A generator function
#   b) A coroutine function
#   c) A thread
#   d) A regular function that returns a Future

# Q2: What happens if you call a coroutine function WITHOUT `await`?
#   a) It runs immediately and returns the result
#   b) It raises a SyntaxError
#   c) It returns a coroutine object that is never executed
#   d) It runs in a background thread automatically

# Q3: Which function is the standard way to start the async event loop
#     from synchronous code?
#   a) asyncio.start()
#   b) asyncio.run()
#   c) asyncio.loop()
#   d) asyncio.execute()

# Q4: What does `asyncio.gather(*coroutines)` do?
#   a) Runs coroutines one after another in order
#   b) Runs coroutines concurrently and waits for all to finish
#   c) Cancels all coroutines after the first one completes
#   d) Returns only the fastest coroutine's result

# Q5: Inside an async function, what does `await asyncio.sleep(1)` do?
#   a) Blocks the entire thread for 1 second
#   b) Yields control to the event loop for ~1 second, then resumes
#   c) Creates a new thread that sleeps for 1 second
#   d) Raises a RuntimeError because sleep is synchronous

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
# EXERCISE 1 -- Create and Run Coroutines
# ============================================================================
# Goal: Write three coroutine functions and run them with asyncio.run().
#
#   1. `greet(name)` -- awaits asyncio.sleep(0.5), then returns
#      the string f"Hello, {name}!"
#
#   2. `count_to(n)` -- loops from 1 to n, printing each number and
#      awaiting asyncio.sleep(0.1) between prints. Returns n.
#
#   3. `main_ex1()` -- calls greet("Async") and count_to(5),
#      prints the greeting, and prints the final count.
#
# Run it:  asyncio.run(main_ex1())

# YOUR CODE HERE


# ============================================================================
# EXERCISE 2 -- Sequential vs Concurrent Timing
# ============================================================================
# Goal: Prove that gather runs tasks concurrently by measuring wall-clock time.
#
#   1. `slow_task(label, seconds)` -- awaits asyncio.sleep(seconds),
#      then returns f"{label} done".
#
#   2. `run_sequential()` -- awaits slow_task("A", 1) then slow_task("B", 1)
#      then slow_task("C", 1) one after another. Returns elapsed time.
#
#   3. `run_concurrent()` -- uses asyncio.gather to run the same three
#      tasks at once. Returns elapsed time.
#
#   4. `main_ex2()` -- runs both approaches, prints their elapsed times,
#      and asserts that concurrent is at least 2x faster than sequential.
#
# Run it:  asyncio.run(main_ex2())

# YOUR CODE HERE


# ============================================================================
# EXERCISE 3 -- Fix a Blocking Mistake
# ============================================================================
# The code below tries to run two jobs concurrently, but one of them
# uses time.sleep (a BLOCKING call) instead of asyncio.sleep.
# This defeats concurrency -- the total time is ~3 seconds instead of ~2.
#
# Task: Fix the bug so both jobs truly run concurrently and the total
#       wall-clock time is close to 2 seconds (the slower task).
#
# Hint: Replace the blocking call with its async equivalent.

async def job_fast():
    """Simulates a 1-second async task."""
    await asyncio.sleep(1)
    return "fast done"

async def job_slow():
    """Simulates a 2-second task -- BUT has a blocking bug!"""
    time.sleep(2)  # BUG: this blocks the entire event loop
    return "slow done"

async def main_ex3_buggy():
    start = time.perf_counter()
    results = await asyncio.gather(job_fast(), job_slow())
    elapsed = time.perf_counter() - start
    print(f"Results: {results}")
    print(f"Elapsed: {elapsed:.2f}s  (should be ~2s, not ~3s)")
    return elapsed

# YOUR FIXED VERSION HERE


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
    solutions = {"Q1": "b", "Q2": "c", "Q3": "b", "Q4": "b", "Q5": "b"}
    for q, a in solutions.items():
        print(f"  {q}: {a}")
    print()

    # -- Exercise 1 Solution --
    print("=" * 50)
    print("EXERCISE 1 SOLUTION")
    print("=" * 50)

    async def greet(name):
        await asyncio.sleep(0.5)
        return f"Hello, {name}!"

    async def count_to(n):
        for i in range(1, n + 1):
            print(f"  count: {i}")
            await asyncio.sleep(0.1)
        return n

    async def main_ex1():
        greeting = await greet("Async")
        print(f"  {greeting}")
        total = await count_to(5)
        print(f"  Counted to {total}")

    asyncio.run(main_ex1())
    print()

    # -- Exercise 2 Solution --
    print("=" * 50)
    print("EXERCISE 2 SOLUTION")
    print("=" * 50)

    async def slow_task(label, seconds):
        await asyncio.sleep(seconds)
        return f"{label} done"

    async def run_sequential():
        start = time.perf_counter()
        await slow_task("A", 1)
        await slow_task("B", 1)
        await slow_task("C", 1)
        return time.perf_counter() - start

    async def run_concurrent():
        start = time.perf_counter()
        await asyncio.gather(
            slow_task("A", 1),
            slow_task("B", 1),
            slow_task("C", 1),
        )
        return time.perf_counter() - start

    async def main_ex2():
        seq_time = await run_sequential()
        print(f"  Sequential: {seq_time:.2f}s  (expected ~3s)")
        con_time = await run_concurrent()
        print(f"  Concurrent: {con_time:.2f}s  (expected ~1s)")
        assert con_time < seq_time / 2, "Concurrent should be 2x+ faster"
        print("  Assertion passed: concurrent is at least 2x faster")

    asyncio.run(main_ex2())
    print()

    # -- Exercise 3 Solution --
    print("=" * 50)
    print("EXERCISE 3 SOLUTION")
    print("=" * 50)

    async def job_fast_fixed():
        await asyncio.sleep(1)
        return "fast done"

    async def job_slow_fixed():
        await asyncio.sleep(2)  # FIX: replaced time.sleep with asyncio.sleep
        return "slow done"

    async def main_ex3_fixed():
        start = time.perf_counter()
        results = await asyncio.gather(job_fast_fixed(), job_slow_fixed())
        elapsed = time.perf_counter() - start
        print(f"  Results: {results}")
        print(f"  Elapsed: {elapsed:.2f}s  (should be ~2s)")
        assert elapsed < 2.5, f"Still too slow: {elapsed:.2f}s"
        print("  Assertion passed: total time is close to 2s")
        return elapsed

    asyncio.run(main_ex3_fixed())
    print()

    print("All solutions executed successfully.")


# Uncomment the line below to run all solutions:
# _run_solutions()


# ===================================================================
# CODING EXERCISES
# ===================================================================
# These exercises ask you to write code, not just answer questions.
# Try to solve each one before looking at the content file for hints.

def coding_exercise_1_async_task_scheduler():
    """
    Implement an async task scheduler that runs 3 coroutines concurrently
    using asyncio.gather, then prints results and total elapsed time.

    Steps:
      1. Define 3 async functions:
         - fetch_user(): await asyncio.sleep(1.0), return "User: Alice"
         - fetch_orders(): await asyncio.sleep(1.5), return "Orders: 3 items"
         - fetch_recommendations(): await asyncio.sleep(0.8), return "Recs: 5 items"

      2. Define an async main() function that:
         - Records the start time with time.perf_counter()
         - Uses asyncio.gather to run all 3 concurrently
         - Records the elapsed time
         - Asserts elapsed time < 2.0 seconds (proves concurrency --
           sequential would take 1.0 + 1.5 + 0.8 = 3.3s)
         - Returns the list of results

      3. Run it with asyncio.run(main()) and print results.

    Hint: See Day 44, Section 4 (asyncio.gather) -- gather schedules all
    coroutines onto the event loop and awaits them concurrently. The total
    time equals the SLOWEST coroutine, not the sum.
    """
    import asyncio
    import time

    # TODO: Define the 3 async functions
    # async def fetch_user():
    #     await asyncio.sleep(1.0)
    #     return "User: Alice"
    #
    # async def fetch_orders():
    #     await asyncio.sleep(1.5)
    #     return "Orders: 3 items"
    #
    # async def fetch_recommendations():
    #     await asyncio.sleep(0.8)
    #     return "Recs: 5 items"

    async def main():
        start = time.perf_counter()

        # TODO: Use asyncio.gather to run all 3 concurrently
        # results = await asyncio.gather(???)
        results = []  # Replace with gather call

        elapsed = time.perf_counter() - start

        print(f"Results: {results}")
        print(f"Elapsed: {elapsed:.2f}s (should be ~1.5s, not ~3.3s)")

        assert elapsed < 2.0, (
            f"Too slow ({elapsed:.2f}s) -- are you running sequentially?"
        )
        assert len(results) == 3, f"Expected 3 results, got {len(results)}"

        print("PASSED: Async scheduler ran 3 tasks concurrently!")
        return results

    asyncio.run(main())


# ╔═══════════════════════════════════════════════════════════════════╗
# ║             STOP — CODING-EXERCISE SOLUTIONS BELOW               ║
# ║   Try the coding exercises above before scrolling past here.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_coding_exercise_1_async_task_scheduler():
    """Reference solution for coding_exercise_1_async_task_scheduler."""
    import asyncio
    import time

    async def fetch_user():
        await asyncio.sleep(1.0)
        return "User: Alice"

    async def fetch_orders():
        await asyncio.sleep(1.5)
        return "Orders: 3 items"

    async def fetch_recommendations():
        await asyncio.sleep(0.8)
        return "Recs: 5 items"

    async def main():
        start = time.perf_counter()

        results = await asyncio.gather(
            fetch_user(),
            fetch_orders(),
            fetch_recommendations(),
        )

        elapsed = time.perf_counter() - start

        print(f"Results: {results}")
        print(f"Elapsed: {elapsed:.2f}s (should be ~1.5s, not ~3.3s)")

        assert elapsed < 2.0, (
            f"Too slow ({elapsed:.2f}s) -- are you running sequentially?"
        )
        assert len(results) == 3, f"Expected 3 results, got {len(results)}"

        print("PASSED: Async scheduler ran 3 tasks concurrently!")
        return results

    return asyncio.run(main())


if __name__ == "__main__":
    print("=" * 60)
    print("CODING EXERCISES")
    print("=" * 60)
    print("Uncomment to run:")
    print("  coding_exercise_1_async_task_scheduler()")
    # coding_exercise_1_async_task_scheduler()
    print("\n--- Coding Exercise 1 Solution ---")
    solution_coding_exercise_1_async_task_scheduler()
