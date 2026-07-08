"""Day 49: Cancellation, Timeouts, and Graceful Shutdown

When you start concurrent work, you need a plan for stopping it. Tasks hang,
networks stall, users hit Ctrl-C, and ops sends SIGTERM. This lesson covers
the full stack of stopping things cleanly -- from cancelling a single
coroutine to orchestrating the orderly shutdown of an entire application.


1. asyncio.CancelledError
=========================

When you call task.cancel(), asyncio schedules a CancelledError to be raised
at the next `await` point inside that task's coroutine. The coroutine CAN
catch CancelledError (e.g., to release resources), but it SHOULD re-raise it.
If you catch it and do not re-raise, the cancellation is silently swallowed
and the task continues running -- almost always a bug.

    task = asyncio.create_task(some_work())
    task.cancel()          # request cancellation
    await task             # raises CancelledError (or catches it internally)

The CancelledError is NOT raised immediately. It waits for the coroutine to
hit an `await` expression, then gets thrown into it. If the coroutine is stuck
in a non-async blocking call (like time.sleep), it will never see the cancel.

    try:
        await long_running_work()
    except asyncio.CancelledError:
        # Clean up resources here
        print("Cleaning up...")
        raise                 # <-- ALWAYS re-raise unless you have a reason


2. Timeouts
===========

asyncio.wait_for(coro, timeout)
-------------------------------
Wraps a coroutine in a new task. If the task does not finish within `timeout`
seconds, it is cancelled, and wait_for raises asyncio.TimeoutError.

    try:
        result = await asyncio.wait_for(slow_operation(), timeout=3.0)
    except asyncio.TimeoutError:
        print("Timed out!")

Key detail: wait_for creates a NEW internal task for the coroutine. If the
timeout fires, that internal task is cancelled.

asyncio.timeout(seconds)  [Python 3.11+]
-----------------------------------------
A context manager that applies a deadline to a block of code. Unlike
wait_for, it does NOT create a new task -- it operates on the current task.
This makes it more composable: you can nest timeout contexts, and the
tightest deadline wins.

    async with asyncio.timeout(3.0):
        await step_one()         # all three steps share
        await step_two()         # the 3-second budget
        await step_three()

If the deadline expires, TimeoutError is raised. You can also reschedule:

    async with asyncio.timeout(5.0) as cm:
        await fast_part()
        cm.reschedule(asyncio.get_event_loop().time() + 10.0)
        await slow_part()       # gets extra time


3. Shielding from Cancellation
==============================

asyncio.shield(aw) protects an awaitable from cancellation. If the outer
task is cancelled, the shielded inner coroutine keeps running.

    async def critical_save(data):
        await db.commit(data)

    async def worker():
        try:
            result = await asyncio.shield(critical_save(important_data))
        except asyncio.CancelledError:
            # The outer task was cancelled, but critical_save is still running.
            # We should await it somehow, or accept that its result is lost.
            print("Outer cancelled, but save continues in background")
            raise

WARNING: shield is subtle.
  - The shielded coroutine keeps running, but if nobody awaits it, its result
    (or exception) is silently discarded.
  - If the shielded coroutine itself fails, that exception propagates normally.
  - shield does NOT protect against event loop shutdown. If the loop stops,
    everything stops.


4. Graceful Shutdown -- Async
=============================

Pattern: use an asyncio.Event as a shutdown signal. Workers check the event
and drain their work queues before exiting.

    shutdown_event = asyncio.Event()

    async def worker(queue, shutdown_event):
        while not shutdown_event.is_set():
            try:
                item = await asyncio.wait_for(queue.get(), timeout=0.5)
                await process(item)
            except asyncio.TimeoutError:
                continue       # check shutdown flag again
        # Drain remaining items
        while not queue.empty():
            item = queue.get_nowait()
            await process(item)
        print("Worker drained and exiting")


5. Graceful Shutdown -- Threading
=================================

For threaded code, use threading.Event as the stop signal:

    stop = threading.Event()

    def worker(stop_event):
        while not stop_event.is_set():
            try:
                item = queue.get(timeout=0.5)
                process(item)
            except queue.Empty:
                continue
        print("Worker exiting cleanly")

    stop.set()    # signal all workers to stop
    thread.join() # wait for them to finish

Daemon threads (daemon=True) are killed automatically when the main thread
exits -- but they get NO cleanup. Non-daemon threads block exit until they
finish. Use daemon=False (the default) and an explicit stop event for clean
shutdown.


6. Signal Handling
==================

Synchronous code:
    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)

    The handler runs in the main thread. It should be fast -- set a flag or
    an Event and return. Do not do I/O or acquire locks in the handler.

Async code:
    loop.add_signal_handler(signal.SIGTERM, callback)

    The callback is called by the event loop. It can set an asyncio.Event
    to trigger graceful shutdown across all tasks.

atexit:
    atexit.register(cleanup_function)

    Runs on normal interpreter exit (sys.exit, end of script). Does NOT run
    on SIGKILL (which cannot be caught) or os._exit().

SIGKILL (signal 9):
    Cannot be caught, blocked, or ignored. Your process simply stops. Design
    for this by using persistent queues, write-ahead logs, or idempotent
    operations so interrupted work can be retried.


7. Shutdown Ordering
====================

The correct order for shutting down a server or worker pool:

    +--------------------------------------------------------------+
    |  1. STOP ACCEPTING NEW WORK                                  |
    |     - Close listening sockets                                |
    |     - Stop pulling from external queues                      |
    +--------------------------------------------------------------+
              |
              v
    +--------------------------------------------------------------+
    |  2. DRAIN IN-FLIGHT WORK                                     |
    |     - Let running tasks finish (with a timeout)              |
    |     - Cancel tasks that exceed the grace period              |
    +--------------------------------------------------------------+
              |
              v
    +--------------------------------------------------------------+
    |  3. FLUSH / COMMIT                                           |
    |     - Write buffered data to disk                            |
    |     - Commit pending database transactions                   |
    +--------------------------------------------------------------+
              |
              v
    +--------------------------------------------------------------+
    |  4. CLOSE CONNECTIONS                                        |
    |     - Close database connections                             |
    |     - Close network sockets                                  |
    |     - Release file handles                                   |
    +--------------------------------------------------------------+
              |
              v
    +--------------------------------------------------------------+
    |  5. EXIT                                                     |
    |     - Log final status                                       |
    |     - Return exit code                                       |
    +--------------------------------------------------------------+

If you skip steps or do them out of order, you risk data loss (unflushed
writes), resource leaks (unclosed connections), or zombie processes (workers
that never got the memo).

    INTERVIEW: "How do you gracefully shut down an async application?" -->
    Follow the five-phase ordering: (1) stop accepting new work (close
    listening sockets), (2) drain in-flight tasks with a timeout, cancelling
    any that exceed the grace period, (3) flush buffered writes and commit
    pending transactions, (4) close connections and release resources,
    (5) exit with a status code.  Use `asyncio.Event` as the shutdown
    signal -- workers check it between tasks.  Register OS signal handlers
    via `loop.add_signal_handler(SIGTERM, callback)` to trigger the event
    on SIGTERM.

    INTERVIEW: "What happens if you catch CancelledError and don't re-raise?" -->
    The cancellation is silently swallowed.  The task continues running as
    if nothing happened and eventually returns a normal result.  This is
    almost always a bug -- the caller who requested cancellation will see
    a completed task instead of a cancelled one.  Always re-raise
    CancelledError after performing cleanup, unless you have an explicit
    reason to absorb the cancellation (e.g., a supervisor that converts
    cancellation into a sentinel return value).
"""

import asyncio
import threading
import signal
import time
import os
import queue as thread_queue


# ---------------------------------------------------------------------------
# Demo 1: CancelledError -- proper cleanup and swallowed cancellation
# ---------------------------------------------------------------------------

async def _resource_holder(name: str) -> None:
    """Simulate a coroutine that holds a resource and needs cleanup."""
    print(f"  [{name}] Acquired resource")
    try:
        await asyncio.sleep(10)  # simulate long work
    except asyncio.CancelledError:
        print(f"  [{name}] CancelledError caught -- cleaning up resource")
        await asyncio.sleep(0.01)  # simulate cleanup work
        print(f"  [{name}] Resource released")
        raise  # re-raise so the task actually cancels


async def _swallowing_coroutine() -> str:
    """BAD: catches CancelledError but does not re-raise."""
    try:
        await asyncio.sleep(10)
    except asyncio.CancelledError:
        print("  [swallower] Caught CancelledError but NOT re-raising (BUG!)")
        # Swallowed! The task will appear to complete normally.
        return "I swallowed the cancel"


async def demo_cancelled_error() -> None:
    """Demonstrate CancelledError, proper cleanup, and swallowed cancellation.

    First, we cancel a well-behaved task that does cleanup in a try/finally
    pattern. Then we show what happens when a task swallows the CancelledError
    -- it keeps running as if nothing happened.
    """
    print("=== demo_cancelled_error ===\n")

    # --- Proper cancellation with cleanup ---
    print("  -- Proper cancellation with cleanup --")
    task = asyncio.create_task(_resource_holder("good"))
    await asyncio.sleep(0.05)  # let it start
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print(f"  [main] Task was cancelled (task.cancelled() = {task.cancelled()})")

    # --- Swallowed cancellation ---
    print("\n  -- Swallowed cancellation (BUG) --")
    task2 = asyncio.create_task(_swallowing_coroutine())
    await asyncio.sleep(0.05)
    task2.cancel()
    try:
        result = await task2
        print(f"  [main] Task returned: {result!r} (cancelled() = {task2.cancelled()})")
        print("  [main] The cancel was SWALLOWED -- the task thinks it completed!")
    except asyncio.CancelledError:
        print("  [main] Task was properly cancelled")

    print()


# ---------------------------------------------------------------------------
# Demo 2: Timeouts -- wait_for vs asyncio.timeout
# ---------------------------------------------------------------------------

async def _slow_operation(seconds: float) -> str:
    """A coroutine that takes a while to complete."""
    await asyncio.sleep(seconds)
    return f"finished after {seconds}s"


async def demo_timeouts() -> None:
    """Demonstrate asyncio.wait_for and asyncio.timeout (3.11+).

    We show both timing out and completing within the deadline. The key
    difference: wait_for wraps the coroutine in a new task, while
    asyncio.timeout operates on the current task as a context manager.
    """
    print("=== demo_timeouts ===\n")

    # --- wait_for: timeout fires ---
    print("  -- wait_for: 5s operation with 0.2s timeout --")
    try:
        result = await asyncio.wait_for(_slow_operation(5.0), timeout=0.2)
    except asyncio.TimeoutError:
        print("  TimeoutError raised -- operation cancelled by wait_for")

    # --- wait_for: completes in time ---
    print("\n  -- wait_for: 0.05s operation with 1.0s timeout --")
    result = await asyncio.wait_for(_slow_operation(0.05), timeout=1.0)
    print(f"  Result: {result!r}")

    # --- asyncio.timeout (Python 3.11+) ---
    print("\n  -- asyncio.timeout: multiple steps sharing a budget --")
    try:
        async with asyncio.timeout(0.3):
            print("  Step 1: starting (takes 0.1s)...")
            await asyncio.sleep(0.1)
            print("  Step 1: done")
            print("  Step 2: starting (takes 0.1s)...")
            await asyncio.sleep(0.1)
            print("  Step 2: done")
            print("  Step 3: starting (takes 5.0s -- will bust the budget)...")
            await asyncio.sleep(5.0)
            print("  Step 3: done")  # never reached
    except TimeoutError:
        print("  TimeoutError raised -- budget exhausted during step 3")

    print()


# ---------------------------------------------------------------------------
# Demo 3: Shielding from cancellation
# ---------------------------------------------------------------------------

async def _critical_save(tag: str) -> str:
    """Simulate a critical operation that must not be interrupted."""
    print(f"  [critical-save:{tag}] Starting critical write...")
    await asyncio.sleep(0.2)  # simulate I/O
    print(f"  [critical-save:{tag}] Write committed!")
    return f"saved-{tag}"


async def _shielded_worker() -> None:
    """Worker that shields a critical section from cancellation."""
    print("  [worker] Starting work...")
    try:
        # Shield the critical save from outer cancellation
        result = await asyncio.shield(_critical_save("important"))
        print(f"  [worker] Got result: {result}")
    except asyncio.CancelledError:
        print("  [worker] Outer task cancelled, but critical_save continues!")
        # Note: we can't await the result here because we're being cancelled.
        # The shielded coroutine runs to completion in the background.
        raise


async def demo_shield() -> None:
    """Show asyncio.shield protecting an inner coroutine from cancellation.

    We start a worker that shields a critical save operation. When we cancel
    the worker, the save still runs to completion in the background.
    """
    print("=== demo_shield ===\n")

    task = asyncio.create_task(_shielded_worker())
    await asyncio.sleep(0.05)  # let it start
    print("  [main] Cancelling worker task...")
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("  [main] Worker task cancelled")

    # Give the shielded save time to complete in the background
    print("  [main] Waiting 0.3s for shielded save to finish...")
    await asyncio.sleep(0.3)
    print("  [main] (The critical save completed above despite cancellation)")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Graceful shutdown -- async workers with asyncio.Event
# ---------------------------------------------------------------------------

async def _async_worker(
    worker_id: int,
    work_queue: asyncio.Queue,
    shutdown: asyncio.Event,
) -> int:
    """Async worker that processes items until shutdown is signaled."""
    processed = 0
    while not shutdown.is_set():
        try:
            item = await asyncio.wait_for(work_queue.get(), timeout=0.1)
            print(f"  [worker-{worker_id}] Processing: {item}")
            await asyncio.sleep(0.02)  # simulate work
            processed += 1
        except asyncio.TimeoutError:
            continue  # check shutdown flag again

    # Drain remaining items
    drained = 0
    while not work_queue.empty():
        try:
            item = work_queue.get_nowait()
            print(f"  [worker-{worker_id}] Draining: {item}")
            await asyncio.sleep(0.02)
            processed += 1
            drained += 1
        except asyncio.QueueEmpty:
            break

    print(f"  [worker-{worker_id}] Exiting (processed={processed}, drained={drained})")
    return processed


async def demo_async_graceful_shutdown() -> None:
    """Demonstrate graceful shutdown with asyncio.Event.

    We start several async workers consuming from a queue, then signal
    shutdown. Workers finish their current item, drain any remaining
    items, and exit cleanly.
    """
    print("=== demo_async_graceful_shutdown ===\n")

    work_queue: asyncio.Queue = asyncio.Queue()
    shutdown = asyncio.Event()

    # Enqueue work
    for i in range(12):
        await work_queue.put(f"task-{i}")
    print(f"  [main] Enqueued 12 tasks")

    # Start workers
    num_workers = 3
    worker_tasks = [
        asyncio.create_task(_async_worker(i, work_queue, shutdown))
        for i in range(num_workers)
    ]
    print(f"  [main] Started {num_workers} workers\n")

    # Let workers run for a bit, then signal shutdown
    await asyncio.sleep(0.25)
    print(f"\n  [main] Signaling shutdown...")
    shutdown.set()

    # Wait for workers to finish draining
    results = await asyncio.gather(*worker_tasks)
    total = sum(results)
    print(f"\n  [main] All workers exited. Total processed: {total}")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Graceful shutdown -- threading with threading.Event
# ---------------------------------------------------------------------------

def _thread_worker(
    worker_id: int,
    work_queue: thread_queue.Queue,
    stop_event: threading.Event,
    results: list,
) -> None:
    """Thread worker that processes items until stop is signaled."""
    processed = 0
    while not stop_event.is_set():
        try:
            item = work_queue.get(timeout=0.1)
            print(f"  [thread-{worker_id}] Processing: {item}")
            time.sleep(0.03)  # simulate work
            processed += 1
        except thread_queue.Empty:
            continue

    # Drain remaining items
    drained = 0
    while True:
        try:
            item = work_queue.get_nowait()
            print(f"  [thread-{worker_id}] Draining: {item}")
            time.sleep(0.03)
            processed += 1
            drained += 1
        except thread_queue.Empty:
            break

    print(f"  [thread-{worker_id}] Exiting (processed={processed}, drained={drained})")
    results.append(processed)


def demo_threaded_graceful_shutdown() -> None:
    """Demonstrate graceful shutdown for threaded workers.

    Uses threading.Event as the stop signal. Workers are non-daemon threads
    so they block main thread exit -- but they check the stop event and
    drain remaining work before exiting.
    """
    print("=== demo_threaded_graceful_shutdown ===\n")

    work_queue: thread_queue.Queue = thread_queue.Queue()
    stop_event = threading.Event()
    results: list = []

    # Enqueue work
    for i in range(10):
        work_queue.put(f"job-{i}")
    print(f"  [main] Enqueued 10 jobs")

    # Start non-daemon threads
    num_workers = 3
    threads = []
    for i in range(num_workers):
        t = threading.Thread(
            target=_thread_worker,
            args=(i, work_queue, stop_event, results),
            daemon=False,  # explicit: non-daemon blocks exit until done
        )
        t.start()
        threads.append(t)
    print(f"  [main] Started {num_workers} non-daemon worker threads\n")

    # Let threads work, then signal stop
    time.sleep(0.2)
    print(f"\n  [main] Setting stop event...")
    stop_event.set()

    # Wait for all threads to finish
    for t in threads:
        t.join()

    total = sum(results)
    print(f"\n  [main] All threads joined. Total processed: {total}")

    # Show daemon thread behavior
    print("\n  -- Daemon thread behavior --")
    print("  Daemon threads (daemon=True) are killed when main exits.")
    print("  They get NO cleanup -- no finally blocks, no flush, nothing.")
    print("  Use daemon=False (default) + stop event for reliable shutdown.")
    print()


# ---------------------------------------------------------------------------
# Demo 6: Signal handling
# ---------------------------------------------------------------------------

def demo_signal_handling() -> None:
    """Demonstrate signal handler registration and atexit.

    We register a SIGTERM handler that sets a stop event, and an atexit
    handler that runs on normal exit. We do not actually send SIGTERM in
    this demo (to avoid killing the process), but we show the wiring.

    NOTE: On Windows, only SIGINT and SIGTERM are partially supported.
    """
    print("=== demo_signal_handling ===\n")

    import atexit

    # -- Synchronous signal handling --
    stop = threading.Event()

    original_sigterm = signal.getsignal(signal.SIGTERM)

    def handle_sigterm(signum, frame):
        print(f"  [handler] Received signal {signum} (SIGTERM) -- setting stop event")
        stop.set()

    signal.signal(signal.SIGTERM, handle_sigterm)
    print("  Registered SIGTERM handler (synchronous)")
    print(f"  Handler function: {handle_sigterm}")
    print(f"  Current SIGTERM handler: {signal.getsignal(signal.SIGTERM)}")

    # Simulate receiving the signal by calling the handler directly
    print("\n  -- Simulating SIGTERM (calling handler directly) --")
    handle_sigterm(signal.SIGTERM, None)
    print(f"  stop_event.is_set() = {stop.is_set()}")

    # Restore original handler
    signal.signal(signal.SIGTERM, original_sigterm)

    # -- atexit --
    print("\n  -- atexit registration --")

    def cleanup():
        # This runs on normal interpreter exit
        pass  # Suppressed to avoid noise at the end of the demo

    atexit.register(cleanup)
    print("  Registered atexit handler")
    print("  atexit runs on normal exit (sys.exit, end of script)")
    print("  atexit does NOT run on SIGKILL or os._exit()")
    atexit.unregister(cleanup)  # clean up so it does not fire later

    # -- Async signal handling --
    print("\n  -- Async signal handling (loop.add_signal_handler) --")
    print("  In async code, use:")
    print("    loop = asyncio.get_running_loop()")
    print("    loop.add_signal_handler(signal.SIGTERM, callback)")
    print("  The callback runs in the event loop thread, so it can safely")
    print("  set an asyncio.Event to trigger graceful shutdown.")
    print()


# ---------------------------------------------------------------------------
# Demo 7: Full shutdown ordering demonstration
# ---------------------------------------------------------------------------

async def demo_shutdown_ordering() -> None:
    """Show the complete shutdown cascade in action.

    We build a small async "server" with workers, then walk through the
    five shutdown phases: stop accepting -> drain -> flush -> close -> exit.
    """
    print("=== demo_shutdown_ordering ===\n")

    work_queue: asyncio.Queue = asyncio.Queue()
    connections: list[str] = ["conn-A", "conn-B", "conn-C"]
    buffer: list[str] = []

    # Simulate some in-flight work
    for i in range(4):
        await work_queue.put(f"request-{i}")
    print(f"  Setup: {work_queue.qsize()} requests in queue, "
          f"{len(connections)} connections open\n")

    # Phase 1: Stop accepting new work
    print("  Phase 1: STOP ACCEPTING NEW WORK")
    accepting = False
    print(f"    Listening socket closed (accepting={accepting})")

    # Phase 2: Drain in-flight work
    print("\n  Phase 2: DRAIN IN-FLIGHT WORK")
    while not work_queue.empty():
        item = work_queue.get_nowait()
        result = f"result({item})"
        buffer.append(result)
        print(f"    Processed: {item} -> {result}")
    print(f"    All {len(buffer)} items drained")

    # Phase 3: Flush / commit
    print("\n  Phase 3: FLUSH / COMMIT")
    for item in buffer:
        print(f"    Flushed to disk: {item}")
    buffer.clear()
    print(f"    Write buffer empty")

    # Phase 4: Close connections
    print("\n  Phase 4: CLOSE CONNECTIONS")
    while connections:
        conn = connections.pop()
        print(f"    Closed: {conn}")
    print(f"    All connections closed")

    # Phase 5: Exit
    print("\n  Phase 5: EXIT")
    print(f"    Final status: clean shutdown, 0 data loss")
    print(f"    Exit code: 0")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def _async_main() -> None:
    await demo_cancelled_error()
    await demo_timeouts()
    await demo_shield()
    await demo_async_graceful_shutdown()
    await demo_shutdown_ordering()


def _main() -> None:
    # Run async demos
    asyncio.run(_async_main())

    # Run synchronous demos
    demo_threaded_graceful_shutdown()
    demo_signal_handling()

    print("=" * 60)
    print("Key takeaways:")
    print("  - task.cancel() raises CancelledError at the next await point.")
    print("  - Always re-raise CancelledError after cleanup (or it is swallowed).")
    print("  - wait_for wraps in a new task; asyncio.timeout reuses the current one.")
    print("  - asyncio.shield keeps inner work alive if outer task is cancelled.")
    print("  - Use asyncio.Event (async) or threading.Event (threads) for shutdown.")
    print("  - Register signal handlers to trigger graceful shutdown on SIGTERM.")
    print("  - Shutdown order: stop accepting -> drain -> flush -> close -> exit.")
    print("  - SIGKILL cannot be caught -- design for it with persistent state.")


if __name__ == "__main__":
    _main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Task cancellation — cancel() and the CancelledError contract
#   https://docs.python.org/3/library/asyncio-task.html#task-cancellation
# - Python docs: asyncio.CancelledError — why you must re-raise it rather than
#   swallow it
#   https://docs.python.org/3/library/asyncio-exceptions.html#asyncio.CancelledError
# - Python docs: asyncio.timeout — context-manager deadlines for graceful
#   shutdown (3.11+)
#   https://docs.python.org/3/library/asyncio-task.html#asyncio.timeout
# =============================================================================
