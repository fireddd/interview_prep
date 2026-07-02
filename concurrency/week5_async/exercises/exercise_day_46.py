"""
Exercise -- Day 46: Structured Concurrency -- TaskGroup and ExceptionGroup
==========================================================================
Topics: asyncio.TaskGroup, ExceptionGroup, except*, migration from gather().

QUIZ (5 MCQs)
-------------
Q1: What happens when a task inside an asyncio.TaskGroup raises an exception?
    a) Only that task is cancelled; others continue running
    b) The exception is silently ignored
    c) All other tasks in the group are cancelled, and the group raises
       an ExceptionGroup
    d) The event loop shuts down immediately

Q2: Which syntax is used to catch specific exception types from an
    ExceptionGroup?
    a) except ExceptionGroup as eg:
    b) except* ValueError as eg:
    c) except ValueError from ExceptionGroup:
    d) catch* ValueError as eg:

Q3: If a TaskGroup raises an ExceptionGroup containing both ValueError and
    TimeoutError, and you only have `except* ValueError`, what happens to
    the TimeoutError?
    a) It is silently discarded
    b) It is caught by the same except* clause
    c) It is automatically re-raised as an unhandled ExceptionGroup
    d) It causes a RuntimeError

Q4: What is the TaskGroup equivalent of gather(return_exceptions=True)?
    a) TaskGroup(return_exceptions=True)
    b) tg.create_task(coro, return_exceptions=True)
    c) There is no direct equivalent; handle errors inside each task
       or use except*
    d) TaskGroup(suppress_errors=True)

Q5: In a nested TaskGroup setup, if an inner group's task fails, what happens?
    a) Only the inner group's tasks are cancelled; the outer group is
       unaffected
    b) The inner group cancels its tasks and raises an ExceptionGroup,
       which propagates to the outer group, cancelling its tasks too
    c) The outer group catches the error and continues running
    d) Both groups silently suppress the error

ANSWERS: Q1=c, Q2=b, Q3=c, Q4=c, Q5=b
"""

import asyncio
import time
import random


# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: Convert gather() to TaskGroup
# ---------------------------------------------------------------------------
# You have a gather-based fetcher. Convert it to use TaskGroup with proper
# error handling using except*.
#
# Implement 'fetch_page' -- sleep *delay* seconds, return
#   "<html>{url}</html>".  If *fail* is True, raise ConnectionError
#   with message "Failed to fetch {url}".
#
# Implement 'fetch_all_taskgroup':
#   - Use asyncio.TaskGroup to concurrently fetch these URLs:
#       ("page-1", 0.2, False),
#       ("page-2", 0.15, True),   # this one fails
#       ("page-3", 0.1, False),
#   - Catch ConnectionError via except* and collect error messages.
#   - Return dict: {"errors": [str(e) for each ConnectionError]}
# ---------------------------------------------------------------------------

async def fetch_page(url: str, delay: float, fail: bool = False) -> str:
    """Fetch a page (simulated). Raise ConnectionError if fail=True."""
    # TODO: implement
    pass


async def fetch_all_taskgroup() -> dict:
    """Fetch pages with TaskGroup, handle errors via except*."""
    # TODO: implement
    pass


# ---------------------------------------------------------------------------
# Exercise 2: except* with multiple exception types
# ---------------------------------------------------------------------------
# Implement 'multi_error_task' -- sleep *delay*, then raise error_type
#   with message "{label} failed".
#
# Implement 'handle_multiple_errors':
#   - Use TaskGroup to launch these tasks (all with same delay so they
#     all complete before cancellation can propagate):
#       multi_error_task("auth", 0.05, ValueError)
#       multi_error_task("network", 0.05, TimeoutError)
#       multi_error_task("parse", 0.05, TypeError)
#   - Use SEPARATE except* clauses for each type.
#   - Return dict: {"ValueError": [...msgs], "TimeoutError": [...msgs],
#                    "TypeError": [...msgs]}
#     where each list has the str() of caught exceptions for that type.
# ---------------------------------------------------------------------------

async def multi_error_task(label: str, delay: float,
                           error_type: type) -> None:
    """Task that always fails with the given exception type."""
    # TODO: implement
    pass


async def handle_multiple_errors() -> dict:
    """Launch tasks that fail with different types, catch each separately."""
    # TODO: implement
    pass


# ---------------------------------------------------------------------------
# Exercise 3: Nested TaskGroup pipeline
# ---------------------------------------------------------------------------
# Build a two-stage pipeline: download -> process.
# The download stage has 3 tasks; the process stage processes results.
# If any download fails, everything should cancel cleanly.
#
# Implement 'download_item' -- sleep *delay*, return "data-{name}".
#   If *fail* is True, raise ConnectionError("download {name} failed").
#
# Implement 'process_item' -- sleep *delay*, return "processed-{data}".
#
# Implement 'pipeline':
#   - Use an OUTER TaskGroup.
#   - Inside it, use an INNER TaskGroup for downloads:
#       download_item("A", 0.1, fail=False)
#       download_item("B", 0.05, fail=fail_download)  # controlled by param
#       download_item("C", 0.15, fail=False)
#   - If downloads succeed, use another inner TaskGroup for processing
#     each downloaded result (delay=0.1 each).
#   - On success, set outcome to {"status": "ok", "results": [...]}
#   - On ConnectionError (via except*), set outcome to
#     {"status": "error", "errors": [str(e) for e]}
#   - Return outcome after the try/except* block.
#   NOTE: 'return' is not allowed inside except* blocks.
# ---------------------------------------------------------------------------

async def download_item(name: str, delay: float,
                        fail: bool = False) -> str:
    """Download an item. Raise ConnectionError if fail=True."""
    # TODO: implement
    pass


async def process_item(data: str, delay: float) -> str:
    """Process downloaded data."""
    # TODO: implement
    pass


async def pipeline(fail_download: bool = False) -> dict:
    """Two-stage pipeline with nested TaskGroups."""
    # TODO: implement
    pass


# ---------------------------------------------------------------------------
# Exercise 4: "Best of N" with TaskGroup
# ---------------------------------------------------------------------------
# Start N tasks that each produce a result after a random delay.
# Keep the FIRST result, cancel the rest.
#
# Implement 'competitor' -- sleep for a random duration between
#   *min_delay* and *max_delay*, then set the shared asyncio.Event
#   *done_event* and store (name, result_string) into *winner* list
#   (only if it is the first -- check len(winner) == 0 before appending).
#   Return "result-{name}".
#
# Implement 'best_of_n':
#   - Create an asyncio.Event and a shared winner list.
#   - Launch *n* competitor tasks in a TaskGroup with names
#     "racer-0", "racer-1", ...
#   - Also launch a "watcher" task inside the same group that:
#       (a) awaits the done_event
#       (b) cancels all competitor tasks
#       (c) returns (so the group can exit)
#   - Catch CancelledError exceptions from the cancelled competitors
#     (they appear in the ExceptionGroup -- use except*).
#   - Return the winner: (name, result_string)
#
# Hint: The watcher task is the key trick -- it waits for any competitor
# to signal, then cancels the rest, allowing the group to exit.
# ---------------------------------------------------------------------------

async def competitor(name: str, min_delay: float, max_delay: float,
                     done_event: asyncio.Event,
                     winner: list) -> str:
    """Race to be first. Signal done_event when finished."""
    # TODO: implement
    pass


async def best_of_n(n: int = 5, min_delay: float = 0.1,
                    max_delay: float = 0.5) -> tuple[str, str]:
    """Start n competitors, return the first to finish, cancel the rest."""
    # TODO: implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

async def _sol_fetch_page(url: str, delay: float,
                          fail: bool = False) -> str:
    await asyncio.sleep(delay)
    if fail:
        raise ConnectionError(f"Failed to fetch {url}")
    return f"<html>{url}</html>"


async def _sol_fetch_all_taskgroup() -> dict:
    errors = []
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(_sol_fetch_page("page-1", 0.2, False))
            tg.create_task(_sol_fetch_page("page-2", 0.15, True))
            tg.create_task(_sol_fetch_page("page-3", 0.1, False))
    except* ConnectionError as eg:
        errors = [str(e) for e in eg.exceptions]
    return {"errors": errors}


async def _sol_multi_error_task(label: str, delay: float,
                                error_type: type) -> None:
    await asyncio.sleep(delay)
    raise error_type(f"{label} failed")


async def _sol_handle_multiple_errors() -> dict:
    result = {"ValueError": [], "TimeoutError": [], "TypeError": []}
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(_sol_multi_error_task("auth", 0.05, ValueError))
            tg.create_task(_sol_multi_error_task("network", 0.05, TimeoutError))
            tg.create_task(_sol_multi_error_task("parse", 0.05, TypeError))
    except* ValueError as eg:
        result["ValueError"] = [str(e) for e in eg.exceptions]
    except* TimeoutError as eg:
        result["TimeoutError"] = [str(e) for e in eg.exceptions]
    except* TypeError as eg:
        result["TypeError"] = [str(e) for e in eg.exceptions]
    return result


async def _sol_download_item(name: str, delay: float,
                             fail: bool = False) -> str:
    await asyncio.sleep(delay)
    if fail:
        raise ConnectionError(f"download {name} failed")
    return f"data-{name}"


async def _sol_process_item(data: str, delay: float) -> str:
    await asyncio.sleep(delay)
    return f"processed-{data}"


async def _sol_pipeline(fail_download: bool = False) -> dict:
    outcome = None
    try:
        # Stage 1: downloads
        download_tasks = []
        async with asyncio.TaskGroup() as dl_group:
            download_tasks.append(
                dl_group.create_task(_sol_download_item("A", 0.1, False)))
            download_tasks.append(
                dl_group.create_task(_sol_download_item(
                    "B", 0.05, fail_download)))
            download_tasks.append(
                dl_group.create_task(_sol_download_item("C", 0.15, False)))
        # Download group is done -- all downloads succeeded
        downloaded = [t.result() for t in download_tasks]

        # Stage 2: processing
        process_tasks = []
        async with asyncio.TaskGroup() as proc_group:
            for data in downloaded:
                process_tasks.append(
                    proc_group.create_task(
                        _sol_process_item(data, 0.1)))
        results = [t.result() for t in process_tasks]
        outcome = {"status": "ok", "results": results}

    except* ConnectionError as eg:
        outcome = {"status": "error",
                   "errors": [str(e) for e in eg.exceptions]}
    return outcome


async def _sol_competitor(name: str, min_delay: float, max_delay: float,
                          done_event: asyncio.Event,
                          winner: list) -> str:
    delay = random.uniform(min_delay, max_delay)
    await asyncio.sleep(delay)
    result = f"result-{name}"
    if len(winner) == 0:
        winner.append((name, result))
        done_event.set()
    return result


async def _sol_best_of_n(n: int = 5, min_delay: float = 0.1,
                         max_delay: float = 0.5) -> tuple[str, str]:
    done_event = asyncio.Event()
    winner: list = []
    competitor_tasks = []

    async def watcher():
        await done_event.wait()
        for t in competitor_tasks:
            if not t.done():
                t.cancel()

    try:
        async with asyncio.TaskGroup() as tg:
            for i in range(n):
                task = tg.create_task(
                    _sol_competitor(f"racer-{i}", min_delay, max_delay,
                                   done_event, winner))
                competitor_tasks.append(task)
            tg.create_task(watcher())
    except* asyncio.CancelledError:
        pass  # expected -- the cancelled competitors raise this

    return winner[0]


# ===================== MAIN =====================

async def _run_solutions():
    print("=" * 60)
    print("Exercise 1 -- gather to TaskGroup migration")
    print("=" * 60)
    result = await _sol_fetch_all_taskgroup()
    print(f"  Errors: {result['errors']}")
    print()

    print("=" * 60)
    print("Exercise 2 -- except* with multiple types")
    print("=" * 60)
    result = await _sol_handle_multiple_errors()
    for etype, msgs in result.items():
        print(f"  {etype}: {msgs}")
    print()

    print("=" * 60)
    print("Exercise 3a -- pipeline (success)")
    print("=" * 60)
    result = await _sol_pipeline(fail_download=False)
    print(f"  Status: {result['status']}")
    if result["status"] == "ok":
        for r in result["results"]:
            print(f"    {r}")
    print()

    print("=" * 60)
    print("Exercise 3b -- pipeline (download failure)")
    print("=" * 60)
    result = await _sol_pipeline(fail_download=True)
    print(f"  Status: {result['status']}")
    if result["status"] == "error":
        print(f"  Errors: {result['errors']}")
    print()

    print("=" * 60)
    print("Exercise 4 -- best of N")
    print("=" * 60)
    name, res = await _sol_best_of_n(n=5, min_delay=0.1, max_delay=0.5)
    print(f"  Winner: {name}")
    print(f"  Result: {res}")
    print(f"  (other 4 racers were cancelled)")
    print()


if __name__ == "__main__":
    asyncio.run(_run_solutions())
