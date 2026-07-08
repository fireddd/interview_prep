"""Day 44: Async Fundamentals -- Event Loop and Coroutines

Before threads, before multiprocessing, there is another model for
concurrency: cooperative multitasking with an event loop. Instead of
the OS deciding when to switch between threads, YOUR CODE decides when
to yield control -- at every `await` expression.

The idea is simple:
    - One thread runs a loop (the "event loop").
    - That loop maintains a queue of ready-to-run tasks (coroutines).
    - When a coroutine hits `await`, it suspends and returns control
      to the loop, which picks the next ready task.
    - Nothing runs in parallel (single thread!), but I/O-bound work
      overlaps beautifully because we are waiting on the network /
      disk / timer, not burning CPU.

=============================================================================
THE EVENT LOOP -- HOW IT WORKS
=============================================================================

    Think of it as a post-office clerk handling many customers. Only one
    customer is served at a time, but while waiting for a package to be
    fetched from the back room, the clerk moves to the next customer.

    ┌─────────────────────────────────────────────────────────────────┐
    │                      EVENT LOOP CYCLE                          │
    │                                                                │
    │   ┌───────────┐     ┌──────────────────┐     ┌─────────────┐  │
    │   │  Ready    │────>│  Run next         │────>│ Coroutine   │  │
    │   │  Queue    │     │  coroutine until  │     │ hits await  │  │
    │   │           │     │  it awaits        │     │ or finishes │  │
    │   └───────────┘     └──────────────────┘     └──────┬──────┘  │
    │        ^                                            │         │
    │        │            ┌──────────────────┐            │         │
    │        │            │ I/O completes?   │            v         │
    │        └────────────│ Timer fires?     │<───── [suspended]    │
    │     (move back to   │ Data arrives?    │   (registered with   │
    │      ready queue)   └──────────────────┘    OS selector)      │
    │                                                               │
    │   RULE: NEVER block the loop thread. If you call              │
    │   time.sleep(5) instead of await asyncio.sleep(5),            │
    │   the ENTIRE loop freezes for 5 seconds. No other             │
    │   coroutine can run.                                          │
    └─────────────────────────────────────────────────────────────────┘

=============================================================================
KEY VOCABULARY
=============================================================================

    async def f():      Defines a coroutine FUNCTION. Calling f() does NOT
                        run its body -- it creates a coroutine OBJECT.

    await expr          Suspends this coroutine until `expr` (an awaitable)
                        produces a result. Control returns to the event loop.

    asyncio.run(coro)   Entry point from synchronous code. Creates an event
                        loop, runs the coroutine to completion, closes the
                        loop. Call this ONCE at the top level.

    asyncio.create_task(coro)
                        Schedules a coroutine to run concurrently. Returns a
                        Task (a Future subclass). The coroutine starts on the
                        NEXT iteration of the loop, not immediately.

    asyncio.gather(*coros)
                        Run multiple awaitables concurrently, wait for all.

    INTERVIEW: "What is the event loop and how does it drive coroutines?" -->
    The event loop is a single-threaded scheduler that maintains a ready
    queue of coroutines and a set of I/O watchers (via OS-level selectors
    like epoll/kqueue).  It repeatedly picks a ready coroutine, calls
    `send()` to resume it until the next `await`, then checks the OS
    selector for completed I/O and moves the corresponding coroutines
    back to the ready queue.  Because there is no preemption between
    await points, code between two awaits runs atomically with respect
    to other coroutines -- eliminating most data races without locks.

    INTERVIEW: "Why is calling time.sleep() inside a coroutine a bug?" -->
    time.sleep() is a blocking syscall that freezes the entire thread --
    and since asyncio runs on one thread, the event loop itself freezes.
    No other coroutine can run, no I/O can be dispatched.  The fix is
    `await asyncio.sleep()`, which yields control to the loop and
    registers a timer callback, or `await asyncio.to_thread()` for any
    unavoidable blocking call.
"""

import asyncio
import time
import warnings


# ---------------------------------------------------------------------------
# Demo 1: Coroutine objects -- what happens when you forget await
# ---------------------------------------------------------------------------

async def greet(name: str) -> str:
    """A simple coroutine that returns a greeting after a short sleep."""
    await asyncio.sleep(0.1)
    return f"Hello, {name}!"


def demo_coroutine_object() -> None:
    """Show that calling an async function WITHOUT await gives a coroutine object.

    A common beginner mistake: treating async functions like regular functions.
    You must either `await` them inside another coroutine or pass them to
    asyncio.run() / create_task().
    """
    print("=" * 60)
    print("DEMO 1: Coroutine Objects")
    print("=" * 60)

    # Calling greet() does NOT execute its body -- it returns a coroutine object.
    coro = greet("World")
    print(f"  type(greet)        = {type(greet)}")
    print(f"  type(greet('World')) = {type(coro)}")
    print(f"  repr               = {coro!r}")
    print()
    print("  The body has NOT run yet. No 'Hello, World!' printed.")
    print("  To actually run it, you must `await` it or use asyncio.run().")

    # Clean up: close the coroutine to suppress the RuntimeWarning
    coro.close()

    # Now actually run it properly
    result = asyncio.run(greet("World"))
    print(f"  asyncio.run(greet('World')) -> {result!r}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Sequential vs Concurrent -- the whole point of async
# ---------------------------------------------------------------------------

async def fake_io(label: str, seconds: float) -> str:
    """Simulate an I/O-bound operation (network call, file read, etc.)."""
    print(f"    [{label}] start (will take {seconds}s)")
    await asyncio.sleep(seconds)
    print(f"    [{label}] done")
    return f"{label} result"


async def _run_sequential() -> float:
    """Run three fake I/O operations one after another."""
    t0 = time.perf_counter()
    await fake_io("A", 1.0)
    await fake_io("B", 1.0)
    await fake_io("C", 1.0)
    return time.perf_counter() - t0


async def _run_concurrent() -> float:
    """Run the same three operations concurrently with gather."""
    t0 = time.perf_counter()
    await asyncio.gather(
        fake_io("A", 1.0),
        fake_io("B", 1.0),
        fake_io("C", 1.0),
    )
    return time.perf_counter() - t0


def demo_sequential_vs_concurrent() -> None:
    """Compare wall-clock time: sequential (~3s) vs concurrent (~1s).

    This is the payoff of async. Three 1-second I/O waits overlap,
    so the total wall time is ~1 second instead of ~3.
    """
    print("=" * 60)
    print("DEMO 2: Sequential vs Concurrent")
    print("=" * 60)

    print("  --- Sequential ---")
    elapsed_seq = asyncio.run(_run_sequential())
    print(f"  Sequential elapsed: {elapsed_seq:.2f}s  (expect ~3.0s)")
    print()

    print("  --- Concurrent (asyncio.gather) ---")
    elapsed_con = asyncio.run(_run_concurrent())
    print(f"  Concurrent elapsed: {elapsed_con:.2f}s  (expect ~1.0s)")
    print()
    print(f"  Speedup: {elapsed_seq / elapsed_con:.1f}x")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Low-level event loop usage
# ---------------------------------------------------------------------------

async def _tick(label: str, n: int) -> None:
    """Print a tick message n times, sleeping between each."""
    for i in range(n):
        print(f"    {label} tick {i}")
        await asyncio.sleep(0.2)


def demo_event_loop() -> None:
    """Show low-level loop creation and task scheduling.

    Normally you just use asyncio.run(). But understanding the lower
    level helps you reason about what run() does under the hood:
        1. Create a new event loop
        2. Schedule your coroutine as a Task
        3. Run until complete
        4. Close the loop

    Since Python 3.10+, asyncio.run() handles everything. The manual
    approach below is for educational purposes.
    """
    print("=" * 60)
    print("DEMO 3: Low-Level Event Loop")
    print("=" * 60)

    # Manual loop management (educational -- prefer asyncio.run in real code)
    loop = asyncio.new_event_loop()
    try:
        # Schedule two coroutines concurrently
        async def _both():
            t1 = asyncio.create_task(_tick("alpha", 3))
            t2 = asyncio.create_task(_tick("beta",  3))
            await t1
            await t2

        print("  Running two tickers concurrently on a manually created loop:")
        loop.run_until_complete(_both())
        print("  Loop completed.")
    finally:
        loop.close()
        print("  Loop closed.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: The blocking mistake -- time.sleep vs asyncio.sleep
# ---------------------------------------------------------------------------

async def _async_worker(name: str, delay: float) -> None:
    """A well-behaved coroutine that uses asyncio.sleep."""
    print(f"    [{name}] started")
    await asyncio.sleep(delay)
    print(f"    [{name}] finished after await asyncio.sleep({delay})")


async def _blocking_worker(name: str, delay: float) -> None:
    """A BADLY-behaved coroutine that uses time.sleep (blocks the loop!)."""
    print(f"    [{name}] started")
    time.sleep(delay)  # THIS FREEZES THE ENTIRE EVENT LOOP
    print(f"    [{name}] finished after time.sleep({delay})")


async def _demo_blocking_good() -> float:
    """Run two async workers concurrently -- they overlap."""
    t0 = time.perf_counter()
    await asyncio.gather(
        _async_worker("fast", 0.5),
        _async_worker("slow", 1.0),
    )
    return time.perf_counter() - t0


async def _demo_blocking_bad() -> float:
    """Run two blocking workers -- they do NOT overlap."""
    t0 = time.perf_counter()
    await asyncio.gather(
        _blocking_worker("fast", 0.5),
        _blocking_worker("slow", 1.0),
    )
    return time.perf_counter() - t0


def demo_blocking_mistake() -> None:
    """Demonstrate that time.sleep() inside a coroutine blocks everything.

    This is the #1 beginner mistake with asyncio. If you call any
    synchronous blocking function (time.sleep, requests.get, open().read()
    on a slow file), the event loop STOPS. No other coroutine can run.

    The fix: use the async equivalent (asyncio.sleep, aiohttp, aiofiles)
    or offload to a thread with asyncio.to_thread().
    """
    print("=" * 60)
    print("DEMO 4: The Blocking Mistake")
    print("=" * 60)

    print("  --- GOOD: asyncio.sleep (non-blocking) ---")
    elapsed_good = asyncio.run(_demo_blocking_good())
    print(f"  Elapsed: {elapsed_good:.2f}s  (expect ~1.0s, they overlap)")
    print()

    print("  --- BAD: time.sleep (blocks the loop) ---")
    elapsed_bad = asyncio.run(_demo_blocking_bad())
    print(f"  Elapsed: {elapsed_bad:.2f}s  (expect ~1.5s, they run serially!)")
    print()

    print("  The bad version takes 0.5 + 1.0 = 1.5s because time.sleep()")
    print("  freezes the loop. No other coroutine can run during the sleep.")
    print()
    print("  Fix options:")
    print("    1. await asyncio.sleep()      -- for timers")
    print("    2. await asyncio.to_thread()  -- offload blocking calls")
    print("    3. Use async libraries        -- aiohttp, aiofiles, etc.")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demo_coroutine_object()
    demo_sequential_vs_concurrent()
    demo_event_loop()
    demo_blocking_mistake()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. async def creates a coroutine FUNCTION. Calling it returns a
     coroutine OBJECT -- the body does NOT execute until you await it
     or schedule it with asyncio.run() / create_task().

  2. await suspends the current coroutine and returns control to the
     event loop. The loop then runs another ready coroutine. This is
     COOPERATIVE multitasking -- you choose when to yield.

  3. asyncio.run() is the bridge from sync to async. Call it once at
     the top level. It creates a loop, runs your coroutine, cleans up.

  4. asyncio.gather() runs multiple coroutines concurrently. Three
     1-second I/O waits complete in ~1 second total, not ~3.

  5. NEVER block the event loop with synchronous calls (time.sleep,
     requests.get, socket operations). Use async equivalents or
     asyncio.to_thread() to offload blocking work.

  6. There is NO parallelism here -- everything runs on ONE thread.
     Async is for I/O-bound concurrency, not CPU-bound parallelism.
     For CPU-bound work, use multiprocessing (Week 6).
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Coroutines and Tasks — async def, await, and asyncio.run from
#   the top
#   https://docs.python.org/3/library/asyncio-task.html
# - PEP 3156 — the event-loop model that underpins asyncio
#   https://peps.python.org/pep-3156/
# - David Beazley — "Python Concurrency From the Ground Up" -- build a loop
#   https://www.youtube.com/watch?v=MCs5OvhV9S4
# =============================================================================
