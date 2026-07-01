"""
Exercise -- Day 43: Coroutine Internals
=======================================

Topics: generators as coroutines, send/throw, yield from, __await__,
        mini event loop, async/await equivalence.

Instructions:
  - Answer the 5 multiple-choice questions (print your answers).
  - Complete the 4 coding exercises below the quiz.
  - Compare your work against the solutions at the bottom of this file.

Prerequisites:
  Python 3.10+  (asyncio is in the standard library)
"""

import asyncio
import heapq
import time
import types
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ  (print the letter of the correct answer)
# ============================================================================

# Q1: When you call gen.send(value), what happens inside the generator?
#   a) The generator restarts from the beginning with `value` as an argument
#   b) `value` is appended to an internal queue that yield reads from later
#   c) The yield expression that suspended the generator evaluates to `value`
#   d) `value` replaces the generator's return value

# Q2: What does `yield from sub_gen` do that a manual for-loop does NOT?
#   a) It runs sub_gen in a separate thread
#   b) It passes send() and throw() through to the sub-generator
#   c) It makes sub_gen run faster via C-level optimization
#   d) It converts sub_gen into an async coroutine

# Q3: What must __await__() return?
#   a) A coroutine object
#   b) A Future object
#   c) An iterator
#   d) An awaitable

# Q4: In a mini event loop, when a task yields ("sleep", 2.0), what
#     should the loop do?
#   a) Call time.sleep(2.0) immediately and then resume the task
#   b) Remove the task from the ready queue and schedule it for wake-up
#      after 2.0 seconds, then continue running other ready tasks
#   c) Create a new thread that sleeps for 2.0 seconds
#   d) Discard the task because it is blocking

# Q5: What is the relationship between `await x` and `yield from`?
#   a) They are unrelated -- await uses a completely different mechanism
#   b) await x compiles to yield from x.__await__() (plus type checks)
#   c) yield from is faster because it avoids the __await__ protocol
#   d) await works only with asyncio, while yield from works everywhere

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
# EXERCISE 1 -- Running Total Coroutine with send()
# ============================================================================
# Goal: Build a generator-coroutine that accumulates a running total.
#
#   1. `running_total()` -- a generator that:
#      - Starts with total = 0
#      - On each send(value), adds value to total and yields the current total
#      - When the generator is closed (via .close(), which raises
#        GeneratorExit), it should return the final total
#
#   2. `demo_running_total()` -- drives the coroutine:
#      - Create the coroutine and prime it with next()
#      - Send values 10, 20, 30, 5 and print each running total
#      - Close the coroutine
#      - Print the expected final total (65)
#
# Hint: Catch GeneratorExit in a try/except. Note that after catching
#       GeneratorExit you must NOT yield -- just return.
#
# Expected output:
#   send(10) -> total = 10
#   send(20) -> total = 30
#   send(30) -> total = 60
#   send( 5) -> total = 65
#   Final total: 65

def running_total():
    """TODO: Implement the running total coroutine."""
    # YOUR CODE HERE
    pass


def demo_running_total():
    """TODO: Drive the running_total coroutine with send()."""
    # YOUR CODE HERE
    pass


# ============================================================================
# EXERCISE 2 -- Custom Awaitable with __await__
# ============================================================================
# Goal: Implement a custom awaitable class that simulates a delayed value.
#
#   1. `SimulatedDelay(value, seconds)` -- a class that:
#      - Stores value and seconds
#      - Implements __await__() which:
#        a) Delegates to asyncio.sleep(self.seconds) using yield from
#           on its __await__() iterator
#        b) Returns self.value after the sleep completes
#
#   2. `demo_simulated_delay()` -- an async function that:
#      - Creates a SimulatedDelay("result_A", 0.3)
#      - Awaits it and prints the result
#      - Creates two SimulatedDelay objects and runs them concurrently
#        with asyncio.gather, printing both results
#      - Prints total elapsed time to show concurrency
#
# Expected output (approximate):
#   Single: result_A (elapsed: 0.30s)
#   Concurrent: ['result_B', 'result_C'] (elapsed: 0.30s)

class SimulatedDelay:
    """TODO: Implement the custom awaitable."""

    def __init__(self, value, seconds):
        self.value = value
        self.seconds = seconds

    def __await__(self):
        # YOUR CODE HERE
        pass


async def demo_simulated_delay():
    """TODO: Demonstrate the custom awaitable."""
    # YOUR CODE HERE
    pass


# ============================================================================
# EXERCISE 3 -- Extend the Mini Event Loop with Spawn
# ============================================================================
# Goal: Build a mini event loop (generator-based, no asyncio) that supports
#       both "sleep" and "spawn" requests.
#
#   1. `mini_sleep(seconds)` -- yields ("sleep", seconds)
#
#   2. `mini_spawn(coro)` -- yields ("spawn", coro)
#
#   3. `mini_loop(tasks)` -- the event loop that:
#      - Maintains a ready queue and a sleeping heap
#      - Processes "sleep" requests: moves the task to the sleeping heap
#        with wake_time = now + seconds
#      - Processes "spawn" requests: adds the new coroutine to the ready
#        queue AND puts the spawning task back on the ready queue
#      - Runs until all tasks are done
#
#   4. `worker(name, steps, delay)` -- a generator-task that prints
#      `name: step i/steps` for each step, sleeping `delay` between steps
#
#   5. `spawner_task()` -- a generator-task that:
#      - Prints a message
#      - Sleeps 0.1s
#      - Spawns a new worker("spawned", 3, 0.1)
#      - Sleeps 0.1s
#      - Prints "spawner done"
#
#   6. `demo_mini_loop()` -- creates initial tasks [worker("A", 3, 0.2),
#      spawner_task()] and runs them on mini_loop.
#
# Expected behavior: "A" and "spawner" run concurrently. Partway through,
# "spawner" dynamically adds "spawned" which also runs concurrently.

def mini_sleep(seconds):
    """TODO: Yield a sleep request."""
    # YOUR CODE HERE
    pass


def mini_spawn(coro):
    """TODO: Yield a spawn request."""
    # YOUR CODE HERE
    pass


def mini_loop(tasks):
    """TODO: Implement the mini event loop with sleep + spawn support."""
    # YOUR CODE HERE
    pass


def worker(name, steps, delay):
    """TODO: A generator-task that prints and sleeps."""
    # YOUR CODE HERE
    pass


def spawner_task():
    """TODO: A task that spawns a new worker dynamically."""
    # YOUR CODE HERE
    pass


def demo_mini_loop():
    """TODO: Run the mini event loop demo."""
    # YOUR CODE HERE
    pass


# ============================================================================
# EXERCISE 4 -- Convert yield-from Coroutines to async/await
# ============================================================================
# Goal: Prove that yield-from coroutines and async/await coroutines
#       produce identical behavior by implementing both styles.
#
#   PART A -- yield-from style:
#
#   1. `old_fetch(url, delay)` -- a @types.coroutine-decorated generator:
#      - Prints f"[old] Fetching {url}..."
#      - yield from asyncio.sleep(delay).__await__()
#      - Prints f"[old] Got {url}"
#      - Returns f"data_from_{url}"
#
#   2. `old_pipeline()` -- a @types.coroutine-decorated generator:
#      - Calls old_fetch for "api/users" (0.2s) and "api/posts" (0.3s)
#        concurrently using asyncio.gather (via yield from gather.__await__())
#      - Returns both results
#
#   PART B -- async/await style:
#
#   3. `new_fetch(url, delay)` -- async def that does the same as old_fetch
#      but using await instead of yield from
#
#   4. `new_pipeline()` -- async def that does the same as old_pipeline
#      but using await instead of yield from
#
#   PART C -- verification:
#
#   5. `demo_equivalence()` -- runs both pipelines with asyncio.run(),
#      prints the results and elapsed times, and asserts the results match.
#
# Expected output:
#   Old-style results: ['data_from_api/users', 'data_from_api/posts']
#   New-style results: ['data_from_api/users', 'data_from_api/posts']
#   Results match: True

@types.coroutine
def old_fetch(url, delay):
    """TODO: Implement the old-style fetch coroutine."""
    # YOUR CODE HERE
    pass


@types.coroutine
def old_pipeline():
    """TODO: Implement the old-style pipeline coroutine."""
    # YOUR CODE HERE
    pass


async def new_fetch(url, delay):
    """TODO: Implement the new-style fetch coroutine."""
    # YOUR CODE HERE
    pass


async def new_pipeline():
    """TODO: Implement the new-style pipeline coroutine."""
    # YOUR CODE HERE
    pass


def demo_equivalence():
    """TODO: Run both pipelines and verify identical results."""
    # YOUR CODE HERE
    pass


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
    solutions = {"Q1": "c", "Q2": "b", "Q3": "c", "Q4": "b", "Q5": "b"}
    for q, a in solutions.items():
        print(f"  {q}: {a}")
    print()

    # -- Exercise 1 Solution --
    print("=" * 50)
    print("EXERCISE 1 SOLUTION")
    print("=" * 50)

    def running_total_sol():
        total = 0
        try:
            while True:
                value = yield total
                total += value
        except GeneratorExit:
            print(f"  Final total (from GeneratorExit): {total}")

    rt = running_total_sol()
    next(rt)  # prime
    for v in [10, 20, 30, 5]:
        result = rt.send(v)
        print(f"  send({v:2d}) -> total = {result}")
    rt.close()
    print()

    # -- Exercise 2 Solution --
    print("=" * 50)
    print("EXERCISE 2 SOLUTION")
    print("=" * 50)

    class SimulatedDelaySol:
        def __init__(self, value, seconds):
            self.value = value
            self.seconds = seconds

        def __await__(self):
            yield from asyncio.sleep(self.seconds).__await__()
            return self.value

    async def demo_simulated_delay_sol():
        t0 = time.perf_counter()
        result_a = await SimulatedDelaySol("result_A", 0.3)
        elapsed_a = time.perf_counter() - t0
        print(f"  Single: {result_a} (elapsed: {elapsed_a:.2f}s)")

        t0 = time.perf_counter()
        results = await asyncio.gather(
            SimulatedDelaySol("result_B", 0.3),
            SimulatedDelaySol("result_C", 0.3),
        )
        elapsed_bc = time.perf_counter() - t0
        print(f"  Concurrent: {results} (elapsed: {elapsed_bc:.2f}s)")

    asyncio.run(demo_simulated_delay_sol())
    print()

    # -- Exercise 3 Solution --
    print("=" * 50)
    print("EXERCISE 3 SOLUTION")
    print("=" * 50)

    def mini_sleep_sol(seconds):
        yield ("sleep", seconds)

    def mini_spawn_sol(coro):
        yield ("spawn", coro)

    def mini_loop_sol(tasks):
        ready = list(tasks)
        sleeping = []
        tid = 0

        while ready or sleeping:
            while sleeping and sleeping[0][0] <= time.monotonic():
                _, _, task = heapq.heappop(sleeping)
                ready.append(task)

            if not ready:
                if sleeping:
                    wait = sleeping[0][0] - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    _, _, task = heapq.heappop(sleeping)
                    ready.append(task)
                continue

            task = ready.pop(0)
            try:
                request = task.send(None)
                if request[0] == "sleep":
                    wake_time = time.monotonic() + request[1]
                    heapq.heappush(sleeping, (wake_time, tid, task))
                    tid += 1
                elif request[0] == "spawn":
                    ready.append(request[1])
                    ready.append(task)
            except StopIteration:
                pass

    def worker_sol(name, steps, delay):
        for i in range(steps):
            print(f"    [{name}] step {i + 1}/{steps}")
            yield from mini_sleep_sol(delay)
        print(f"    [{name}] DONE")

    def spawner_task_sol():
        print("    [spawner] starting...")
        yield from mini_sleep_sol(0.1)
        print("    [spawner] spawning 'spawned' worker")
        yield from mini_spawn_sol(worker_sol("spawned", 3, 0.1))
        yield from mini_sleep_sol(0.1)
        print("    [spawner] DONE")

    t0 = time.perf_counter()
    mini_loop_sol([worker_sol("A", 3, 0.2), spawner_task_sol()])
    elapsed = time.perf_counter() - t0
    print(f"  Elapsed: {elapsed:.2f}s")
    print()

    # -- Exercise 4 Solution --
    print("=" * 50)
    print("EXERCISE 4 SOLUTION")
    print("=" * 50)

    @types.coroutine
    def old_fetch_sol(url, delay):
        print(f"  [old] Fetching {url}...")
        yield from asyncio.sleep(delay).__await__()
        print(f"  [old] Got {url}")
        return f"data_from_{url}"

    @types.coroutine
    def old_pipeline_sol():
        coro = asyncio.gather(old_fetch_sol("api/users", 0.2),
                              old_fetch_sol("api/posts", 0.3))
        results = yield from coro.__await__()
        return results

    async def new_fetch_sol(url, delay):
        print(f"  [new] Fetching {url}...")
        await asyncio.sleep(delay)
        print(f"  [new] Got {url}")
        return f"data_from_{url}"

    async def new_pipeline_sol():
        results = await asyncio.gather(
            new_fetch_sol("api/users", 0.2),
            new_fetch_sol("api/posts", 0.3),
        )
        return results

    t0 = time.perf_counter()
    old_results = asyncio.run(old_pipeline_sol())
    old_elapsed = time.perf_counter() - t0
    print(f"  Old-style results: {old_results} (elapsed: {old_elapsed:.2f}s)")

    t0 = time.perf_counter()
    new_results = asyncio.run(new_pipeline_sol())
    new_elapsed = time.perf_counter() - t0
    print(f"  New-style results: {new_results} (elapsed: {new_elapsed:.2f}s)")

    print(f"  Results match: {old_results == new_results}")
    print()

    print("All solutions executed successfully.")


# Uncomment the line below to run all solutions:
# _run_solutions()
