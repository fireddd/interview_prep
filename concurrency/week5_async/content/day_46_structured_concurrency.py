"""Day 46: Structured Concurrency -- TaskGroup and ExceptionGroup (Python 3.11+)

Day 32 introduced asyncio.gather() for running tasks concurrently. It works,
but has a fundamental problem: task lifetimes are UNSTRUCTURED. When things go
wrong, gather leaves you wrestling with half-cancelled tasks, mixed result
lists, and orphaned background work. Python 3.11 introduced TaskGroup and
ExceptionGroup to fix this with STRUCTURED CONCURRENCY.

==========================================================================
1. THE PROBLEM WITH asyncio.gather()
==========================================================================

gather() has two error-handling modes, both awkward:

    return_exceptions=False (default)
        First exception cancels remaining tasks and propagates. But you
        lose all successful results. And you can only see ONE exception
        even if multiple tasks failed.

    return_exceptions=True
        No exception is raised -- you get a mixed list of results and
        exceptions. You must iterate and isinstance-check every element.
        Easy to miss errors silently.

The deeper problem: UNSTRUCTURED TASK LIFETIME.

    async def fetch_all():
        task_a = asyncio.create_task(fetch("a"))    # Who owns this?
        task_b = asyncio.create_task(fetch("b"))    # Who cleans this up?
        # If we return early or raise, task_a and task_b are ORPHANED.
        # They keep running in the background with no parent.

==========================================================================
2. STRUCTURED CONCURRENCY CONCEPT
==========================================================================

The core idea: a task should have a CLEAR OWNER and a BOUNDED LIFETIME,
just like a local variable has a scope.

    Analogy:
        with open(f) as fh:     # file is opened, guaranteed to close
            fh.read()

        async with TaskGroup() as tg:   # scope is opened
            tg.create_task(work())      # task is owned by the group
        # scope exits: ALL tasks are done or cancelled. No orphans.

    UNSTRUCTURED                     STRUCTURED (TaskGroup)
    -------------------------------- --------------------------------
    main ----+                       main ----+
             |                                |
       create_task(A)                   async with TaskGroup():
       create_task(B)                     tg.create_task(A)
             |                            tg.create_task(B)
       ... A runs somewhere ...           |           |
       ... B runs somewhere ...           A runs      B runs
       ... who waits for them? ...        |           |
       ... who cancels on error? ...    +-+-----------+-+
             |                          | all done/cancelled |
             v                          +--------------------+
    (tasks may be orphaned)                     |
                                                v
                                          (clean exit)

    Key guarantee: when the `async with` block exits, every task created
    inside it has finished -- either successfully, with an exception, or
    by cancellation. No task escapes the scope.

    INTERVIEW: "What is structured concurrency and why does it matter?" -->
    Structured concurrency means every concurrent task has a clear owner
    and a bounded lifetime -- just like a local variable has a scope.  A
    TaskGroup owns all child tasks; when the `async with` block exits,
    every child is guaranteed done or cancelled.  This prevents orphaned
    background tasks, makes cancellation reliable, and ensures exceptions
    propagate instead of being silently swallowed.  It is the async
    equivalent of replacing `goto` with structured control flow.

    INTERVIEW: "How does ExceptionGroup differ from a normal exception?" -->
    An ExceptionGroup bundles multiple exceptions into one object, allowing
    a TaskGroup to report ALL failures, not just the first.  The `except*`
    syntax lets you catch specific types from the group -- multiple
    `except*` clauses can each handle different types from the same group,
    and unhandled exceptions are automatically re-raised.  You cannot mix
    `except` and `except*` in the same try block.

==========================================================================
3. asyncio.TaskGroup (Python 3.11+)
==========================================================================

    async with asyncio.TaskGroup() as tg:
        task1 = tg.create_task(coro1())
        task2 = tg.create_task(coro2())
    # Here: task1 and task2 are BOTH done.

    Behavior:
    - All tasks run concurrently (same as gather).
    - If ANY task raises an exception, ALL other tasks in the group
      are cancelled immediately.
    - The group collects ALL exceptions (not just the first) and
      raises them as an ExceptionGroup.
    - If no task raises, you access results via task.result().

==========================================================================
4. ExceptionGroup AND except*
==========================================================================

An ExceptionGroup bundles multiple exceptions into one:

    ExceptionGroup("msg", [ValueError("x"), TimeoutError("y")])

The new `except*` syntax (PEP 654) lets you catch SPECIFIC types:

    try:
        async with asyncio.TaskGroup() as tg:
            ...
    except* ValueError as eg:
        # eg is an ExceptionGroup containing ONLY the ValueErrors
        for e in eg.exceptions:
            print(e)
    except* TimeoutError as eg:
        # eg contains ONLY the TimeoutErrors
        for e in eg.exceptions:
            print(e)

    Rules:
    - except* matches a SUBSET of the group by type.
    - Multiple except* clauses can each handle different types from
      the SAME ExceptionGroup (unlike regular except, which is
      first-match-wins).
    - Handled exceptions are REMOVED from the group.
    - UNHANDLED exceptions are automatically re-raised.
    - You CANNOT mix except and except* in the same try block.

==========================================================================
5. NESTING TaskGroups
==========================================================================

TaskGroups can nest. An inner group failure cancels the inner group first,
then propagates to the outer group, which cancels its other tasks:

    async with TaskGroup() as outer:
        outer.create_task(monitor())
        async with TaskGroup() as inner:
            inner.create_task(download_a())
            inner.create_task(download_b())   # <-- this fails
        # inner group cancels download_a, raises ExceptionGroup
    # outer group catches it, cancels monitor(), raises ExceptionGroup

==========================================================================
6. MIGRATION: gather() TO TaskGroup
==========================================================================

    BEFORE (gather):                      AFTER (TaskGroup):
    -----------------------------------   -----------------------------------
    results = await asyncio.gather(       async with asyncio.TaskGroup() as tg:
        fetch("a"),                           ta = tg.create_task(fetch("a"))
        fetch("b"),                           tb = tg.create_task(fetch("b"))
        fetch("c"),                           tc = tg.create_task(fetch("c"))
    )                                     results = [ta.result(),
    # results is a list                              tb.result(),
                                                     tc.result()]

    Error handling comparison:
    GATHER:  return_exceptions=True --> mixed list, manual checking
    GROUP:   except* ValueError    --> clean, type-safe error handling

    Note: TaskGroup has NO equivalent of return_exceptions=True.
    Instead, handle errors either:
    (a) Inside each task (wrap the coroutine body in try/except)
    (b) Outside with except* (catch from the ExceptionGroup)

==========================================================================
7. WHEN TO USE WHAT
==========================================================================

    Use gather() when:
    - All tasks must succeed (simple fan-out)
    - You want a quick one-liner for parallel work
    - You need return_exceptions=True for "best effort" collection
    - Backward compatibility with Python < 3.11

    Use TaskGroup when:
    - You need proper error handling with except*
    - You want automatic cancellation on failure
    - You have nested scopes of concurrent work
    - You want to prevent orphaned tasks
    - You are writing new code on Python 3.11+

    In new code, prefer TaskGroup. It is safer by default.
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


async def flaky_work(label: str, delay: float = 0.1, fail: bool = False,
                     error_type: type = ValueError) -> str:
    """Simulate work that might raise a specific exception type."""
    await asyncio.sleep(delay)
    if fail:
        raise error_type(f"{label} exploded!")
    return f"{label}: ok"


# ---------------------------------------------------------------------------
# Demo 1: The problem with asyncio.gather()
# ---------------------------------------------------------------------------

async def demo_gather_problems() -> None:
    """Show both modes of gather and why both are awkward.

    return_exceptions=False: you only see the first exception and lose results.
    return_exceptions=True: you get a mixed list you must manually sift through.
    """
    print("=== demo_gather_problems ===\n")

    # --- Mode 1: return_exceptions=False (default) ---
    print("return_exceptions=False -- first error propagates, rest cancelled:")
    try:
        results = await asyncio.gather(
            flaky_work("A", delay=0.2),
            flaky_work("B", delay=0.1, fail=True),      # fails first
            flaky_work("C", delay=0.15, fail=True),      # also fails
        )
    except ValueError as e:
        print(f"  Caught: {e}")
        print("  Problem: we only see ONE exception.")
        print("  Problem: we lost all successful results.\n")

    # --- Mode 2: return_exceptions=True ---
    print("return_exceptions=True -- mixed list of results and exceptions:")
    results = await asyncio.gather(
        flaky_work("A", delay=0.2),
        flaky_work("B", delay=0.1, fail=True),
        flaky_work("C", delay=0.15, fail=True),
        return_exceptions=True,
    )
    for i, r in enumerate(results):
        kind = "EXCEPTION" if isinstance(r, Exception) else "result"
        print(f"  [{i}] ({kind}) {r!r}")
    print("  Problem: must isinstance-check every element.\n")

    # --- The orphan problem ---
    print("Orphan task demo:")
    print("  (create_task outside of any scope -- task outlives its creator)")
    orphan = asyncio.create_task(do_work("orphan", 0.3))
    # Normally you'd forget to await this. We clean up for the demo.
    await orphan
    print()


# ---------------------------------------------------------------------------
# Demo 2: TaskGroup -- basic usage
# ---------------------------------------------------------------------------

async def demo_taskgroup_basics() -> None:
    """Show TaskGroup happy path and single-failure behavior.

    Happy path: all tasks succeed, results collected via task.result().
    Failure: one task raises, group cancels siblings, raises ExceptionGroup.
    """
    print("=== demo_taskgroup_basics ===\n")

    # --- Happy path ---
    print("Happy path (all succeed):")
    start = time.monotonic()
    async with asyncio.TaskGroup() as tg:
        t1 = tg.create_task(do_work("A", 0.2))
        t2 = tg.create_task(do_work("B", 0.15))
        t3 = tg.create_task(do_work("C", 0.1))
    # All tasks are done here -- safe to call .result()
    results = [t1.result(), t2.result(), t3.result()]
    elapsed = time.monotonic() - start
    print(f"  Results: {results}")
    print(f"  Elapsed: {elapsed:.2f}s  (concurrent: ~0.2s)\n")

    # --- One task fails ---
    print("One task fails -- group cancels all others:")
    try:
        async with asyncio.TaskGroup() as tg:
            t_ok = tg.create_task(do_work("slow-ok", 0.5))
            t_fail = tg.create_task(flaky_work("fast-fail", delay=0.1, fail=True))
    except* ValueError as eg:
        for exc in eg.exceptions:
            print(f"  Caught: {exc}")
        print(f"  slow-ok was cancelled: {t_ok.cancelled()}")
    print()

    # --- Multiple tasks fail ---
    print("Multiple tasks fail -- ExceptionGroup collects ALL errors:")
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(flaky_work("X", delay=0.1, fail=True))
            tg.create_task(flaky_work("Y", delay=0.1, fail=True))
            tg.create_task(do_work("Z", 0.5))  # will be cancelled
    except* ValueError as eg:
        print(f"  ExceptionGroup has {len(eg.exceptions)} exceptions:")
        for exc in eg.exceptions:
            print(f"    - {exc}")
    print()


# ---------------------------------------------------------------------------
# Demo 3: ExceptionGroup and except*
# ---------------------------------------------------------------------------

async def demo_except_star() -> None:
    """Show except* catching different exception types from one group.

    except* matches a subset of exceptions by type. Multiple except* clauses
    can handle different types from the same ExceptionGroup. Handled exceptions
    are removed; unhandled ones are re-raised automatically.
    """
    print("=== demo_except_star ===\n")

    # --- Catch different types separately ---
    # Note: all failing tasks use the same delay so they all complete
    # before TaskGroup can cancel any of them.
    print("Catching ValueError and TimeoutError separately:")
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(flaky_work("val-err", delay=0.1, fail=True,
                                      error_type=ValueError))
            tg.create_task(flaky_work("timeout-err", delay=0.1, fail=True,
                                      error_type=TimeoutError))
            tg.create_task(do_work("healthy", 0.5))
    except* ValueError as eg:
        print(f"  except* ValueError caught {len(eg.exceptions)} exception(s):")
        for exc in eg.exceptions:
            print(f"    - {type(exc).__name__}: {exc}")
    except* TimeoutError as eg:
        print(f"  except* TimeoutError caught {len(eg.exceptions)} exception(s):")
        for exc in eg.exceptions:
            print(f"    - {type(exc).__name__}: {exc}")
    print()

    # --- Unhandled exceptions are re-raised ---
    print("Unhandled exceptions are re-raised automatically:")
    try:
        try:
            async with asyncio.TaskGroup() as tg:
                tg.create_task(flaky_work("val", delay=0.1, fail=True,
                                          error_type=ValueError))
                tg.create_task(flaky_work("rt", delay=0.1, fail=True,
                                          error_type=RuntimeError))
        except* ValueError as eg:
            print(f"  Handled ValueError: {eg.exceptions}")
            # RuntimeError is NOT handled here -- it will be re-raised
    except* RuntimeError as eg:
        print(f"  Re-raised RuntimeError caught in outer handler: {eg.exceptions}")
    print()


# ---------------------------------------------------------------------------
# Demo 4: Nesting TaskGroups
# ---------------------------------------------------------------------------

async def download(name: str, duration: float, fail: bool = False) -> str:
    """Simulate a download."""
    print(f"    [download-{name}] started")
    await asyncio.sleep(duration)
    if fail:
        raise ConnectionError(f"download-{name} failed!")
    print(f"    [download-{name}] finished")
    return f"data-{name}"


async def process(name: str, data: str, duration: float) -> str:
    """Simulate processing downloaded data."""
    print(f"    [process-{name}] processing {data}")
    await asyncio.sleep(duration)
    print(f"    [process-{name}] finished")
    return f"processed-{data}"


async def monitor(interval: float = 0.1) -> None:
    """Background monitor that logs progress."""
    step = 0
    while True:
        await asyncio.sleep(interval)
        step += 1
        print(f"    [monitor] heartbeat {step}")


async def demo_nested_taskgroups() -> None:
    """Show nested TaskGroups with cancellation cascade.

    Outer group owns a monitor task and an inner group.
    Inner group has two downloads -- one fails.
    The failure cancels the inner group, which propagates to the outer group,
    which cancels the monitor.
    """
    print("=== demo_nested_taskgroups ===\n")

    print("Nested groups -- inner download failure cascades outward:")
    try:
        async with asyncio.TaskGroup() as outer:
            monitor_task = outer.create_task(monitor(interval=0.15))

            async with asyncio.TaskGroup() as inner:
                inner.create_task(download("A", duration=0.5))
                inner.create_task(download("B", duration=0.1, fail=True))
                # B fails fast, A gets cancelled

    except* ConnectionError as eg:
        print(f"  Outer caught ConnectionError: {eg.exceptions}")
        print(f"  Monitor was cancelled: {monitor_task.cancelled()}")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Migration from gather() to TaskGroup
# ---------------------------------------------------------------------------

async def fetch_url(url: str, delay: float = 0.1) -> str:
    """Simulate fetching a URL."""
    await asyncio.sleep(delay)
    return f"<html from {url}>"


async def demo_migration() -> None:
    """Side-by-side comparison of gather() vs TaskGroup for the same job."""
    print("=== demo_migration ===\n")

    urls = ["site-a.com", "site-b.com", "site-c.com"]

    # --- gather version ---
    print("gather() version:")
    start = time.monotonic()
    results_gather = await asyncio.gather(
        fetch_url(urls[0], 0.2),
        fetch_url(urls[1], 0.15),
        fetch_url(urls[2], 0.1),
    )
    elapsed = time.monotonic() - start
    for r in results_gather:
        print(f"  {r}")
    print(f"  Elapsed: {elapsed:.2f}s\n")

    # --- TaskGroup version ---
    print("TaskGroup version:")
    start = time.monotonic()
    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(fetch_url(url, 0.2 - i * 0.05))
                 for i, url in enumerate(urls)]
    results_tg = [t.result() for t in tasks]
    elapsed = time.monotonic() - start
    for r in results_tg:
        print(f"  {r}")
    print(f"  Elapsed: {elapsed:.2f}s\n")

    # --- Error handling comparison ---
    print("Error handling -- gather vs TaskGroup:")

    print("  gather (return_exceptions=True):")
    results = await asyncio.gather(
        fetch_url("good.com"),
        flaky_work("bad.com", fail=True),
        return_exceptions=True,
    )
    for r in results:
        if isinstance(r, Exception):
            print(f"    ERROR: {r!r}")
        else:
            print(f"    OK: {r}")

    print("  TaskGroup (except*):")
    successes = []
    try:
        async with asyncio.TaskGroup() as tg:
            t_good = tg.create_task(fetch_url("good.com"))
            t_bad = tg.create_task(flaky_work("bad.com", fail=True))
    except* ValueError as eg:
        for exc in eg.exceptions:
            print(f"    ERROR: {exc!r}")
        # Note: t_good was cancelled because t_bad failed.
        # If you need partial results, handle errors INSIDE each task.
    print()


# ---------------------------------------------------------------------------
# Demo 6: Collecting partial results with TaskGroup
# ---------------------------------------------------------------------------

async def safe_fetch(url: str, results: list, delay: float = 0.1,
                     fail: bool = False) -> None:
    """Fetch that stores its own result -- errors handled internally.

    This pattern is useful when you want TaskGroup cancellation semantics
    but also want to collect partial results from tasks that succeeded
    before the failure.
    """
    try:
        await asyncio.sleep(delay)
        if fail:
            raise ValueError(f"{url} failed")
        results.append(f"<html from {url}>")
    except ValueError:
        results.append(None)  # sentinel for failure
        raise  # re-raise so TaskGroup knows about it


async def demo_partial_results() -> None:
    """Show how to collect partial results when using TaskGroup.

    Since TaskGroup cancels all tasks on failure, tasks that haven't
    completed yet won't produce results. To capture what DID complete,
    have tasks store results in a shared collection as they finish.
    """
    print("=== demo_partial_results ===\n")

    results: list = []
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(safe_fetch("fast.com", results, delay=0.05))
            tg.create_task(safe_fetch("bad.com", results, delay=0.1,
                                      fail=True))
            tg.create_task(safe_fetch("slow.com", results, delay=0.5))
    except* ValueError as eg:
        print(f"  Caught {len(eg.exceptions)} error(s)")

    print(f"  Partial results: {results}")
    print("  (slow.com was cancelled before it could finish)\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def _main() -> None:
    await demo_gather_problems()
    await demo_taskgroup_basics()
    await demo_except_star()
    await demo_nested_taskgroups()
    await demo_migration()
    await demo_partial_results()

    print("=" * 60)
    print("Key takeaways:")
    print("  - gather() has awkward error handling: you either lose")
    print("    results or get a mixed list of results + exceptions.")
    print("  - TaskGroup enforces structured concurrency: all tasks")
    print("    must finish before the scope exits. No orphans.")
    print("  - If any task fails, TaskGroup cancels ALL siblings")
    print("    and raises an ExceptionGroup.")
    print("  - except* lets you catch specific types from an")
    print("    ExceptionGroup -- multiple clauses can handle")
    print("    different types from the same group.")
    print("  - TaskGroups can nest; inner failures cascade outward.")
    print("  - In new Python 3.11+ code, prefer TaskGroup over gather.")


if __name__ == "__main__":
    asyncio.run(_main())

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: Task Groups — structured concurrency with TaskGroup (Python
#   3.11+)
#   https://docs.python.org/3/library/asyncio-task.html#task-groups
# - PEP 654 — ExceptionGroup and except* for aggregated failures
#   https://peps.python.org/pep-0654/
# - Nathaniel Smith — "Notes on structured concurrency" -- the nursery idea
#   https://vorpus.org/blog/notes-on-structured-concurrency-or-go-statement-considered-harmful/
# =============================================================================
