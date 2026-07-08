"""Day 45: Tasks, Gather, and Concurrent Execution

A coroutine by itself is just a recipe -- it does nothing until the event loop
drives it. To run multiple coroutines concurrently you need to schedule them as
Tasks on the event loop. This lesson covers every major way to do that.

Key concepts:

    await coro() vs create_task(coro())
        Awaiting a coroutine directly is SEQUENTIAL. The caller suspends until
        the coroutine finishes. create_task() schedules it to run concurrently
        in the background and returns a Task (a Future subclass) immediately.
        You can await the Task later to collect its result.

    asyncio.gather(*aws)
        Takes multiple awaitables, runs them concurrently, and returns a list
        of results in the SAME ORDER as the inputs. If any raises and
        return_exceptions=False (default), gather cancels the remaining tasks
        and propagates the first exception. With return_exceptions=True,
        exceptions appear in the results list instead.

    asyncio.TaskGroup (Python 3.11+)
        A structured concurrency primitive. All tasks created inside the group
        are guaranteed to finish (or be cancelled) before the `async with`
        block exits. If any task raises, the group cancels all siblings and
        re-raises an ExceptionGroup. This prevents orphaned background tasks.

    Task cancellation
        task.cancel() injects a CancelledError into the task at its next await
        point. The task can catch it to run cleanup, but should generally
        re-raise. task.cancelled() tells you if it was actually cancelled.

    asyncio.shield(aw)
        Wraps an awaitable so that cancelling the outer (shielded) future does
        NOT cancel the inner work. Useful for protecting critical operations
        (e.g., a database commit) from upstream cancellation. Note: shield
        only protects one level -- if the entire event loop shuts down, the
        inner task is still cancelled.

    INTERVIEW: "What is the difference between a coroutine and a task?" -->
    A coroutine is a suspended function (created by calling an async def).
    It does nothing until someone drives it.  A Task wraps a coroutine
    and schedules it on the event loop so it runs concurrently in the
    background.  `await coro()` is sequential -- the caller suspends
    until coro finishes.  `asyncio.create_task(coro())` is concurrent --
    the coroutine starts running on the next loop iteration and the
    caller continues immediately.  A Task is also a Future, so you can
    check `.done()`, `.result()`, or `.cancel()` it.

    INTERVIEW: "When would you use gather vs TaskGroup?" -->
    Use `asyncio.gather()` for simple fan-out where you trust all tasks
    to succeed, or need `return_exceptions=True` for best-effort
    collection.  Use `asyncio.TaskGroup` (3.11+) when you need
    structured concurrency: automatic cancellation of siblings on
    failure, clean `except*` error handling, and the guarantee that no
    orphan tasks escape the scope.
"""

import asyncio
import time


# ---------------------------------------------------------------------------
# Helper -- simulate async work
# ---------------------------------------------------------------------------

async def do_work(label: str, duration: float) -> str:
    """Simulate an async operation that takes `duration` seconds."""
    print(f"  [{label}] started  (will take {duration:.1f}s)")
    await asyncio.sleep(duration)
    print(f"  [{label}] finished")
    return f"{label}: done"


# ---------------------------------------------------------------------------
# Demo 1: create_task -- background scheduling
# ---------------------------------------------------------------------------

async def demo_create_task() -> None:
    """Show the difference between sequential await and create_task.

    Sequential: total time = sum of all durations.
    Concurrent: total time = max of all durations.
    """
    print("=== demo_create_task ===\n")

    # --- Sequential ---
    print("Sequential (await each directly):")
    start = time.monotonic()
    r1 = await do_work("A", 0.3)
    r2 = await do_work("B", 0.2)
    r3 = await do_work("C", 0.1)
    elapsed = time.monotonic() - start
    print(f"  Results: {[r1, r2, r3]}")
    print(f"  Elapsed: {elapsed:.2f}s  (sum: ~0.6s)\n")

    # --- Concurrent via create_task ---
    print("Concurrent (create_task + await):")
    start = time.monotonic()
    task_a = asyncio.create_task(do_work("A", 0.3))
    task_b = asyncio.create_task(do_work("B", 0.2))
    task_c = asyncio.create_task(do_work("C", 0.1))

    # All three are now running in the background. Await each to collect
    # results -- the total wall time is the duration of the slowest task.
    r1 = await task_a
    r2 = await task_b
    r3 = await task_c
    elapsed = time.monotonic() - start
    print(f"  Results: {[r1, r2, r3]}")
    print(f"  Elapsed: {elapsed:.2f}s  (max: ~0.3s)\n")


# ---------------------------------------------------------------------------
# Demo 2: asyncio.gather -- run many concurrently
# ---------------------------------------------------------------------------

async def flaky_work(label: str, fail: bool = False) -> str:
    """Simulate work that might raise."""
    await asyncio.sleep(0.1)
    if fail:
        raise ValueError(f"{label} exploded!")
    return f"{label}: ok"


async def demo_gather() -> None:
    """Show asyncio.gather with and without return_exceptions.

    gather() is the workhorse for running a batch of coroutines concurrently
    and collecting all results in order.
    """
    print("=== demo_gather ===\n")

    # --- Happy path ---
    print("All succeed:")
    results = await asyncio.gather(
        do_work("X", 0.2),
        do_work("Y", 0.15),
        do_work("Z", 0.1),
    )
    print(f"  Results: {results}\n")

    # --- With a failure (return_exceptions=True) ---
    print("One fails (return_exceptions=True):")
    results = await asyncio.gather(
        flaky_work("P"),
        flaky_work("Q", fail=True),
        flaky_work("R"),
        return_exceptions=True,
    )
    for i, r in enumerate(results):
        status = repr(r) if isinstance(r, Exception) else r
        print(f"  [{i}] {status}")

    # --- With a failure (return_exceptions=False -- default) ---
    print("\nOne fails (return_exceptions=False -- propagates first exception):")
    try:
        await asyncio.gather(
            flaky_work("P"),
            flaky_work("Q", fail=True),
            flaky_work("R"),
        )
    except ValueError as e:
        print(f"  Caught: {e}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: TaskGroup -- structured concurrency (Python 3.11+)
# ---------------------------------------------------------------------------

async def demo_task_group() -> None:
    """Show TaskGroup guarantees: all tasks finish before the block exits.

    If any task raises, TaskGroup cancels siblings and raises ExceptionGroup.
    This prevents fire-and-forget orphan tasks that silently fail.
    """
    print("=== demo_task_group ===\n")

    # --- Happy path ---
    print("All tasks succeed:")
    start = time.monotonic()
    results = []
    async with asyncio.TaskGroup() as tg:
        # create_task inside the group -- the group owns these tasks
        t1 = tg.create_task(do_work("TG-A", 0.2))
        t2 = tg.create_task(do_work("TG-B", 0.15))
        t3 = tg.create_task(do_work("TG-C", 0.1))
    # By this point ALL tasks have completed (or been cancelled)
    results = [t1.result(), t2.result(), t3.result()]
    elapsed = time.monotonic() - start
    print(f"  Results: {results}")
    print(f"  Elapsed: {elapsed:.2f}s\n")

    # --- One task fails ---
    print("One task fails (ExceptionGroup):")
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(do_work("TG-OK", 0.3))
            tg.create_task(flaky_work("TG-FAIL", fail=True))
    except* ValueError as eg:
        # except* catches individual exception types from the group
        for exc in eg.exceptions:
            print(f"  Caught from group: {exc}")

    print(f"  (The healthy task was cancelled by the group)\n")


# ---------------------------------------------------------------------------
# Demo 4: Task cancellation
# ---------------------------------------------------------------------------

async def long_running(label: str) -> str:
    """A task that takes a long time and handles cancellation gracefully."""
    try:
        print(f"  [{label}] started long work...")
        await asyncio.sleep(5.0)
        print(f"  [{label}] finished")
        return f"{label}: done"
    except asyncio.CancelledError:
        print(f"  [{label}] was cancelled -- running cleanup")
        # Perform cleanup here (close connections, flush buffers, etc.)
        raise  # Always re-raise CancelledError after cleanup


async def demo_cancellation() -> None:
    """Show how to cancel running tasks and handle CancelledError.

    cancel() requests cancellation -- it does not kill the task instantly.
    The CancelledError is raised at the task's next await point, giving
    it a chance to run cleanup code.
    """
    print("=== demo_cancellation ===\n")

    task = asyncio.create_task(long_running("Worker"))

    # Let the task run briefly, then cancel it
    await asyncio.sleep(0.2)
    print("  Requesting cancellation...")
    task.cancel()

    try:
        await task
    except asyncio.CancelledError:
        print(f"  Task.cancelled() = {task.cancelled()}")

    # --- Cancel with a message (Python 3.9+) ---
    print("\nCancel with a custom message:")
    task2 = asyncio.create_task(long_running("Worker-2"))
    await asyncio.sleep(0.1)
    task2.cancel(msg="timeout exceeded")

    try:
        await task2
    except asyncio.CancelledError as e:
        # The message is available as the first arg
        print(f"  Cancel message: {e.args[0] if e.args else 'none'}")

    print()


# ---------------------------------------------------------------------------
# Demo 5: asyncio.shield -- protect from cancellation
# ---------------------------------------------------------------------------

async def critical_save(label: str) -> str:
    """Simulate a critical operation that must not be interrupted."""
    print(f"  [{label}] saving data (critical, 0.3s)...")
    await asyncio.sleep(0.3)
    result = f"{label}: saved successfully"
    print(f"  [{label}] {result}")
    return result


async def demo_shield() -> None:
    """Show how shield() protects inner work from outer cancellation.

    When the outer future is cancelled, the shielded inner coroutine
    continues running. The caller sees CancelledError, but the work
    completes in the background.
    """
    print("=== demo_shield ===\n")

    # --- Without shield: cancellation kills the work ---
    print("Without shield (work is cancelled):")
    task = asyncio.create_task(critical_save("unshielded"))
    await asyncio.sleep(0.1)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("  Outer: task was cancelled")
    # Give time to confirm the work did NOT complete
    await asyncio.sleep(0.4)

    # --- With shield: inner work survives cancellation ---
    print("\nWith shield (work continues despite cancel):")

    # We need to keep a reference to the inner task so it is not
    # garbage-collected when the outer shield-future is cancelled.
    inner_task = asyncio.create_task(critical_save("shielded"))
    shielded = asyncio.shield(inner_task)

    # Schedule a wrapper coroutine that awaits the shielded future
    async def await_shielded():
        return await shielded

    outer = asyncio.create_task(await_shielded())
    await asyncio.sleep(0.1)
    outer.cancel()

    try:
        await outer
    except asyncio.CancelledError:
        print("  Outer: shielded future was cancelled")

    # But the inner task is STILL running -- wait for it
    result = await inner_task
    print(f"  Inner result: {result}")

    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def _main() -> None:
    await demo_create_task()
    await demo_gather()
    await demo_task_group()
    await demo_cancellation()
    await demo_shield()

    print("=" * 55)
    print("Key takeaways:")
    print("  - await coro() is sequential; create_task() is concurrent.")
    print("  - gather() runs a batch and returns results in order.")
    print("  - TaskGroup (3.11+) ensures no orphan tasks -- structured")
    print("    concurrency with automatic cancellation on failure.")
    print("  - cancel() injects CancelledError at the next await point.")
    print("  - Always re-raise CancelledError after cleanup.")
    print("  - shield() protects inner work from outer cancellation,")
    print("    but keep a reference to the inner task.")


if __name__ == "__main__":
    asyncio.run(_main())

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: asyncio.gather — run awaitables concurrently, results in
#   input order
#   https://docs.python.org/3/library/asyncio-task.html#asyncio.gather
# - Python docs: asyncio.create_task — schedule a coroutine to run in the
#   background
#   https://docs.python.org/3/library/asyncio-task.html#asyncio.create_task
# - Python docs: asyncio.as_completed — iterate results as each task finishes
#   https://docs.python.org/3/library/asyncio-task.html#asyncio.as_completed
# =============================================================================
