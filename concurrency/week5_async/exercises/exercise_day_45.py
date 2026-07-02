"""
Exercise -- Day 45: Tasks and Gather
=====================================
Topics: asyncio.create_task, asyncio.gather, TaskGroup, task cancellation.

QUIZ (5 MCQs)
-------------
Q1: What does asyncio.create_task(coro) return?
    a) A coroutine object
    b) A Future object
    c) A Task object that is scheduled to run
    d) A Thread object

Q2: With asyncio.gather(*coros, return_exceptions=True), if one coroutine
    raises an exception, what happens?
    a) All coroutines are cancelled immediately
    b) The exception propagates and gather raises it
    c) The exception is returned as a value in the results list
    d) The exception is silently ignored

Q3: What is the key difference between asyncio.gather and asyncio.TaskGroup?
    a) TaskGroup runs tasks sequentially, gather runs them concurrently
    b) TaskGroup cancels remaining tasks on first failure; gather does not
    c) gather supports cancellation but TaskGroup does not
    d) There is no meaningful difference

Q4: After calling task.cancel(), what exception is raised inside the task?
    a) TaskError               b) KeyboardInterrupt
    c) asyncio.CancelledError  d) asyncio.TaskCancelled

Q5: What happens if you await a task that has already completed?
    a) It runs the coroutine again
    b) It raises RuntimeError
    c) It returns the previously computed result immediately
    d) It blocks until the event loop restarts

ANSWERS: Q1=c, Q2=c, Q3=b, Q4=c, Q5=c
"""

import asyncio
import time

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: gather vs create_task -- timing comparison
# ---------------------------------------------------------------------------
# Implement 'timed_work' -- async sleep for *duration*, return
#   "task-<label> done in <dur>s".
# In 'with_gather', launch three calls (0.3s, 0.5s, 0.2s) via gather.
# In 'with_create_task', use create_task for each, await individually.
# Both must finish in ~0.5s (longest sleep), NOT ~1.0s.
# ---------------------------------------------------------------------------

async def timed_work(label: str, duration: float) -> str:
    """Simulate async work by sleeping for *duration* seconds."""
    # TODO: implement
    pass

async def with_gather() -> list[str]:
    """Launch three timed_work calls concurrently using asyncio.gather."""
    # TODO: implement
    pass

async def with_create_task() -> list[str]:
    """Launch three timed_work calls concurrently using asyncio.create_task."""
    # TODO: implement
    pass

# ---------------------------------------------------------------------------
# Exercise 2: TaskGroup exception handling
# ---------------------------------------------------------------------------
# Implement 'reliable_worker' -- sleep *delay*, return "reliable-<name> ok".
# Implement 'faulty_worker' -- sleep *delay*, raise ValueError
#   "faulty-<name> exploded".
# In 'run_task_group', use asyncio.TaskGroup to start:
#   reliable_worker("A", 0.3), faulty_worker("B", 0.1),
#   reliable_worker("C", 0.4).
# Catch ExceptionGroup and return:
#   {"completed": [names that finished], "errors": [str(e) for each]}
# ---------------------------------------------------------------------------

async def reliable_worker(name: str, delay: float) -> str:
    # TODO: implement
    pass

async def faulty_worker(name: str, delay: float) -> str:
    # TODO: implement
    pass

async def run_task_group() -> dict:
    """Run a TaskGroup with one faulty task and report outcomes."""
    # TODO: implement
    pass

# ---------------------------------------------------------------------------
# Exercise 3: Cancel running tasks gracefully
# ---------------------------------------------------------------------------
# Implement 'cancellable_job' -- loop *iterations* times, sleep 0.1s each.
#   On CancelledError, append *name* to *registry* list and re-raise.
# In 'cancel_after', create three jobs (iterations=50, ~5s each).
#   After *timeout* seconds, cancel all undone tasks.  Await with
#   return_exceptions=True.  Return the registry list.
# ---------------------------------------------------------------------------

async def cancellable_job(
    name: str, iterations: int, registry: list[str]
) -> str:
    """Long-running job that cleans up on cancellation."""
    # TODO: implement
    pass

async def cancel_after(timeout: float) -> list[str]:
    """Start three jobs, cancel after *timeout* seconds, return registry."""
    # TODO: implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

async def _sol_timed_work(label: str, duration: float) -> str:
    await asyncio.sleep(duration)
    return f"task-{label} done in {duration}s"

async def _sol_with_gather() -> list[str]:
    results = await asyncio.gather(
        _sol_timed_work("X", 0.3),
        _sol_timed_work("Y", 0.5),
        _sol_timed_work("Z", 0.2),
    )
    return list(results)

async def _sol_with_create_task() -> list[str]:
    t1 = asyncio.create_task(_sol_timed_work("X", 0.3))
    t2 = asyncio.create_task(_sol_timed_work("Y", 0.5))
    t3 = asyncio.create_task(_sol_timed_work("Z", 0.2))
    r1 = await t1
    r2 = await t2
    r3 = await t3
    return [r1, r2, r3]

async def _sol_reliable_worker(name: str, delay: float) -> str:
    await asyncio.sleep(delay)
    return f"reliable-{name} ok"

async def _sol_faulty_worker(name: str, delay: float) -> str:
    await asyncio.sleep(delay)
    raise ValueError(f"faulty-{name} exploded")

async def _sol_run_task_group() -> dict:
    completed, errors = [], []
    try:
        async with asyncio.TaskGroup() as tg:
            t_a = tg.create_task(_sol_reliable_worker("A", 0.3))
            t_b = tg.create_task(_sol_faulty_worker("B", 0.1))
            t_c = tg.create_task(_sol_reliable_worker("C", 0.4))
    except* ValueError as eg:
        errors = [str(e) for e in eg.exceptions]
        for t, name in [(t_a, "A"), (t_c, "C")]:
            if t.done() and not t.cancelled() and t.exception() is None:
                completed.append(name)
    return {"completed": completed, "errors": errors}

async def _sol_cancellable_job(
    name: str, iterations: int, registry: list[str]
) -> str:
    try:
        for i in range(iterations):
            await asyncio.sleep(0.1)
    except asyncio.CancelledError:
        registry.append(name)
        raise
    return f"{name} finished"

async def _sol_cancel_after(timeout: float) -> list[str]:
    registry: list[str] = []
    tasks = [
        asyncio.create_task(_sol_cancellable_job("job-1", 50, registry)),
        asyncio.create_task(_sol_cancellable_job("job-2", 50, registry)),
        asyncio.create_task(_sol_cancellable_job("job-3", 50, registry)),
    ]
    await asyncio.sleep(timeout)
    for t in tasks:
        if not t.done():
            t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    return registry


# ===================== MAIN =====================

async def _run_solutions():
    print("=" * 60)
    print("Exercise 1a -- gather concurrency")
    print("=" * 60)
    start = time.perf_counter()
    res = await _sol_with_gather()
    elapsed = time.perf_counter() - start
    for r in res:
        print(f"  {r}")
    print(f"  Wall time: {elapsed:.2f}s (expect ~0.5s)\n")

    print("=" * 60)
    print("Exercise 1b -- create_task concurrency")
    print("=" * 60)
    start = time.perf_counter()
    res = await _sol_with_create_task()
    elapsed = time.perf_counter() - start
    for r in res:
        print(f"  {r}")
    print(f"  Wall time: {elapsed:.2f}s (expect ~0.5s)\n")

    print("=" * 60)
    print("Exercise 2 -- TaskGroup exception handling")
    print("=" * 60)
    report = await _sol_run_task_group()
    print(f"  Completed: {report['completed']}")
    print(f"  Errors:    {report['errors']}\n")

    print("=" * 60)
    print("Exercise 3 -- graceful cancellation")
    print("=" * 60)
    cleaned = await _sol_cancel_after(0.25)
    print(f"  Cleaned up: {cleaned}")
    print(f"  Expected 3 jobs (all cancelled).\n")

if __name__ == "__main__":
    asyncio.run(_run_solutions())
