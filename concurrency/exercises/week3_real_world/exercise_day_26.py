"""
Exercise -- Day 26: Thread-Local Storage and Context Variables
==============================================================

threading.local() gives each thread its own namespace, perfect for
per-thread DB connections and request context in synchronous web
servers. But in async code many coroutines share one thread, so
threading.local() collapses -- all tasks see the same data.

contextvars.ContextVar solves this: asyncio gives each Task its own
context copy, so coroutines stay isolated. copy_context() lets you
snapshot the current context and propagate it to thread pool workers.

In this exercise you will build:
  1. A request-scoped context manager using threading.local()
  2. A fix for threading.local() breakage in async via ContextVar
  3. A logging adapter that auto-includes request_id from context
  4. Context propagation to ThreadPoolExecutor via copy_context()

---------------------------------------------------------------------
QUIZ -- 5 Multiple Choice Questions
---------------------------------------------------------------------

Q1: What does threading.local() provide?
    a) A lock that is automatically acquired per-thread
    b) A namespace where each thread sees its own copy of attributes
    c) A way to restrict a variable to the local scope of a function
    d) Thread-safe shared storage with built-in synchronization

Q2: Why does threading.local() break in asyncio?
    a) asyncio does not support threading.local() at all and raises
       an error
    b) Many coroutines share the same thread, so they all read/write
       the same threading.local() namespace
    c) asyncio runs each coroutine in a separate process
    d) threading.local() is too slow for the event loop

Q3: What does ContextVar.set() return?
    a) The previous value of the variable
    b) None
    c) A Token that can be used to reset the variable to its prior value
    d) A boolean indicating if the set was successful

Q4: When you call asyncio.create_task(), what happens to ContextVars?
    a) The new task shares the same context as the parent -- changes
       in one are visible in the other
    b) The new task gets a shallow copy of the current context -- its
       set() calls do not affect the parent
    c) All ContextVars are reset to their defaults in the new task
    d) ContextVars are not available inside tasks

Q5: What is the purpose of contextvars.copy_context()?
    a) To create a deep copy of all thread-local variables
    b) To snapshot the current context so it can be passed to another
       thread or used with Context.run()
    c) To copy context from one ContextVar to another
    d) To serialize the context for network transmission

ANSWERS: Q1=b, Q2=b, Q3=c, Q4=b, Q5=b
"""

import threading
import asyncio
import contextvars
import time
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ===================================================================
# EXERCISE 1: Request-scoped context manager with threading.local()
# ===================================================================
# Build a RequestContext class backed by threading.local() that acts as
# a context manager. On __enter__, it stores request_id and user for
# the current thread. On __exit__, it clears them. A class method
# get_current() returns the current (request_id, user) tuple.
#
# Requirements:
#   - Uses threading.local() internally
#   - __init__(self, request_id: str, user: str)
#   - __enter__ stores request_id and user on the thread-local
#   - __exit__ clears request_id and user from the thread-local
#   - Class method get_current() -> tuple[str, str] returns
#     (request_id, user) for the calling thread, or ("N/A", "N/A")
#     if no context is active
# ===================================================================

class RequestContext:
    _local = threading.local()

    def __init__(self, request_id: str, user: str):
        # TODO: store request_id and user as instance attrs
        pass

    def __enter__(self):
        # TODO: set request_id and user on self._local
        pass

    def __exit__(self, exc_type, exc_val, exc_tb):
        # TODO: clear request_id and user from self._local
        pass

    @classmethod
    def get_current(cls):
        # TODO: return (request_id, user) from _local, or ("N/A", "N/A")
        pass


# ===================================================================
# EXERCISE 2: Fix threading.local() breakage in async with ContextVar
# ===================================================================
# The function `broken_async_handler` uses threading.local() to store
# a request_id, which breaks because all tasks share one thread.
#
# Your job: implement `fixed_async_handler` using a ContextVar instead,
# so that each task retains its own request_id even after awaiting.
#
# Requirements:
#   - Declare a ContextVar named "request_id" at module level
#   - In fixed_async_handler(request_id):
#       1. Set the ContextVar to request_id
#       2. await asyncio.sleep(0.01) to simulate I/O
#       3. Read the ContextVar back
#       4. Return a tuple (expected, actual) where expected is the
#          original request_id and actual is what you read back
# ===================================================================

# This is the BROKEN version -- for reference only
_broken_local = threading.local()

async def broken_async_handler(request_id: str):
    """Broken: threading.local() is shared across all async tasks."""
    _broken_local.request_id = request_id
    await asyncio.sleep(0.01)
    actual = _broken_local.request_id
    return (request_id, actual)


# TODO: declare a ContextVar named "request_id" with default "<unset>"
# _request_id_var = ...

async def fixed_async_handler(request_id: str):
    """Fixed: ContextVar is isolated per asyncio Task."""
    # TODO: implement using _request_id_var
    pass


# ===================================================================
# EXERCISE 3: Logging adapter with automatic request_id from context
# ===================================================================
# Build a ContextAwareLogger that wraps Python's logging module and
# automatically prepends the current request_id (from a ContextVar)
# to every message. The caller never passes request_id explicitly.
#
# Requirements:
#   - __init__(self, name: str, stream: io.StringIO)
#     Creates a stdlib logger with a StreamHandler writing to stream
#   - A module-level ContextVar `_log_ctx_request_id` with default "-"
#   - Uses a custom logging.Filter subclass to inject request_id
#     into every log record as record.request_id
#   - Log format: "[%(request_id)s] %(message)s"
#   - info(self, message) and error(self, message) delegate to the
#     underlying stdlib logger
#   - get_output(self) -> str returns everything written to stream
# ===================================================================

# TODO: declare ContextVar _log_ctx_request_id with default "-"
# _log_ctx_request_id = ...

class RequestIDFilter(logging.Filter):
    """Injects request_id from ContextVar into log records."""
    # TODO: implement filter(self, record) method
    pass


class ContextAwareLogger:
    def __init__(self, name: str, stream: io.StringIO):
        # TODO: create logger, handler, formatter, add RequestIDFilter
        pass

    def info(self, message: str) -> None:
        # TODO: delegate to underlying logger
        pass

    def error(self, message: str) -> None:
        # TODO: delegate to underlying logger
        pass

    def get_output(self) -> str:
        # TODO: return stream contents
        pass


# ===================================================================
# EXERCISE 4: Propagate context to ThreadPoolExecutor
# ===================================================================
# When you submit work to a ThreadPoolExecutor from async code, the
# worker thread does NOT inherit the caller's ContextVars by default.
# Use copy_context() to capture the caller's context and Context.run()
# to execute the work inside that snapshot.
#
# Requirements:
#   - Module-level ContextVars: _worker_user (default "unknown") and
#     _worker_trace_id (default "no-trace")
#   - cpu_work(data: str) -> str is a sync function that reads both
#     ContextVars and returns a formatted string:
#       f"processed '{data}' user={user} trace={trace_id}"
#   - async def dispatch(user, trace_id, data) -> str:
#       1. Sets both ContextVars
#       2. Captures context with copy_context()
#       3. Submits cpu_work to a ThreadPoolExecutor using
#          loop.run_in_executor, wrapped in ctx.run
#       4. Returns the result string
# ===================================================================

# TODO: declare _worker_user and _worker_trace_id ContextVars
# _worker_user = ...
# _worker_trace_id = ...

def cpu_work(data: str) -> str:
    """Sync function that reads ContextVars. Runs in a thread pool."""
    # TODO: read _worker_user and _worker_trace_id, return formatted string
    pass


async def dispatch(user: str, trace_id: str, data: str) -> str:
    """Set context, capture it, and run cpu_work in a thread pool."""
    # TODO: implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class RequestContextSolution:
    _local = threading.local()

    def __init__(self, request_id: str, user: str):
        self._request_id = request_id
        self._user = user

    def __enter__(self):
        self._local.request_id = self._request_id
        self._local.user = self._user
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if hasattr(self._local, "request_id"):
            del self._local.request_id
        if hasattr(self._local, "user"):
            del self._local.user
        return False

    @classmethod
    def get_current(cls):
        rid = getattr(cls._local, "request_id", "N/A")
        user = getattr(cls._local, "user", "N/A")
        return (rid, user)


_fixed_request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="<unset>"
)

async def fixed_async_handler_solution(request_id: str):
    _fixed_request_id_var.set(request_id)
    await asyncio.sleep(0.01)
    actual = _fixed_request_id_var.get()
    return (request_id, actual)


_log_ctx_request_id_sol: contextvars.ContextVar[str] = contextvars.ContextVar(
    "log_request_id_sol", default="-"
)


class RequestIDFilterSolution(logging.Filter):
    def filter(self, record):
        record.request_id = _log_ctx_request_id_sol.get()
        return True


class ContextAwareLoggerSolution:
    def __init__(self, name: str, stream: io.StringIO):
        self._stream = stream
        self._logger = logging.getLogger(name)
        self._logger.setLevel(logging.DEBUG)
        self._logger.handlers.clear()
        self._logger.propagate = False
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("[%(request_id)s] %(message)s"))
        handler.addFilter(RequestIDFilterSolution())
        self._logger.addHandler(handler)

    def info(self, message: str) -> None:
        self._logger.info(message)

    def error(self, message: str) -> None:
        self._logger.error(message)

    def get_output(self) -> str:
        return self._stream.getvalue()


_worker_user_sol: contextvars.ContextVar[str] = contextvars.ContextVar(
    "worker_user_sol", default="unknown"
)
_worker_trace_id_sol: contextvars.ContextVar[str] = contextvars.ContextVar(
    "worker_trace_id_sol", default="no-trace"
)


def cpu_work_solution(data: str) -> str:
    user = _worker_user_sol.get()
    trace_id = _worker_trace_id_sol.get()
    return f"processed '{data}' user={user} trace={trace_id}"


async def dispatch_solution(user: str, trace_id: str, data: str) -> str:
    _worker_user_sol.set(user)
    _worker_trace_id_sol.set(trace_id)
    ctx = contextvars.copy_context()
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        None, ctx.run, cpu_work_solution, data
    )
    return result


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def main():
    # --- Exercise 1 ---
    print("=" * 60)
    print("Exercise 1: Request-scoped context manager")
    print("=" * 60)

    results = {}
    lock = threading.Lock()

    def worker(req_id: str, user: str):
        with RequestContextSolution(req_id, user):
            current = RequestContextSolution.get_current()
            time.sleep(0.02)  # let other threads run
            after_sleep = RequestContextSolution.get_current()
            with lock:
                results[req_id] = (current, after_sleep)
        outside = RequestContextSolution.get_current()
        with lock:
            results[req_id + "_outside"] = outside

    threads = [
        threading.Thread(target=worker, args=(f"R-{i}", f"user-{i}"))
        for i in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for i in range(3):
        rid = f"R-{i}"
        inside, after = results[rid]
        outside = results[rid + "_outside"]
        assert inside == (rid, f"user-{i}"), f"Inside context wrong: {inside}"
        assert after == (rid, f"user-{i}"), f"After sleep wrong: {after}"
        assert outside == ("N/A", "N/A"), f"Outside context wrong: {outside}"
        print(f"  {rid}: inside={inside}, after_sleep={after}, outside={outside}")

    print("PASSED\n")

    # --- Exercise 2 ---
    print("=" * 60)
    print("Exercise 2: ContextVar fixes async breakage")
    print("=" * 60)

    async def test_broken():
        tasks = [
            asyncio.create_task(broken_async_handler(f"req-{i}"))
            for i in range(5)
        ]
        return await asyncio.gather(*tasks)

    broken_results = asyncio.run(test_broken())
    mismatches = sum(1 for exp, act in broken_results if exp != act)
    print(f"  Broken handler: {mismatches}/{len(broken_results)} mismatched")

    async def test_fixed():
        tasks = [
            asyncio.create_task(fixed_async_handler_solution(f"req-{i}"))
            for i in range(5)
        ]
        return await asyncio.gather(*tasks)

    fixed_results = asyncio.run(test_fixed())
    all_match = all(exp == act for exp, act in fixed_results)
    for exp, act in fixed_results:
        status = "OK" if exp == act else "MISMATCH"
        print(f"  Fixed handler: expected={exp}, actual={act} {status}")
    assert all_match, "Fixed handler should never mismatch"
    print("PASSED\n")

    # --- Exercise 3 ---
    print("=" * 60)
    print("Exercise 3: Context-aware logger")
    print("=" * 60)

    stream = io.StringIO()
    clog = ContextAwareLoggerSolution("test_ex3", stream)

    async def log_test():
        _log_ctx_request_id_sol.set("REQ-ABC")
        clog.info("handling request")
        clog.error("something went wrong")

    asyncio.run(log_test())
    output = clog.get_output()
    lines = [ln for ln in output.strip().splitlines() if ln.strip()]
    assert len(lines) == 2, f"Expected 2 lines, got {len(lines)}"
    assert all("[REQ-ABC]" in ln for ln in lines), f"Missing request_id: {lines}"
    for ln in lines:
        print(f"  {ln}")
    print("PASSED\n")

    # --- Exercise 4 ---
    print("=" * 60)
    print("Exercise 4: Context propagation to ThreadPoolExecutor")
    print("=" * 60)

    async def test_dispatch():
        results = await asyncio.gather(
            dispatch_solution("alice", "trace-001", "data-A"),
            dispatch_solution("bob", "trace-002", "data-B"),
            dispatch_solution("charlie", "trace-003", "data-C"),
        )
        return results

    dispatch_results = asyncio.run(test_dispatch())
    expected = [
        "processed 'data-A' user=alice trace=trace-001",
        "processed 'data-B' user=bob trace=trace-002",
        "processed 'data-C' user=charlie trace=trace-003",
    ]
    for result, exp in zip(dispatch_results, expected):
        assert result == exp, f"Expected '{exp}', got '{result}'"
        print(f"  {result}")
    print("PASSED\n")

    print("All exercises verified successfully.")


if __name__ == "__main__":
    main()
