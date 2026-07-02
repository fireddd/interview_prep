"""
Exercise -- Day 48: Async Patterns
===================================
Topics: async generators, async context managers, retry with backoff.

QUIZ (5 MCQs)
-------------
Q1: What keyword combination produces values lazily from an async generator?
    a) return await
    b) yield await
    c) async yield
    d) yield (inside an async def)

Q2: Which dunder methods must an async context manager implement?
    a) __enter__ and __exit__
    b) __aenter__ and __aexit__
    c) __aopen__ and __aclose__
    d) __async_enter__ and __async_exit__

Q3: In exponential backoff, if the base delay is 1s and the factor is 2,
    what is the delay before the 4th retry (0-indexed: retry 3)?
    a) 3 seconds
    b) 6 seconds
    c) 8 seconds
    d) 16 seconds

Q4: What statement iterates over an async generator?
    a) for item in gen():
    b) async for item in gen():
    c) await for item in gen():
    d) for await item in gen():

Q5: If __aexit__ returns True, what happens to an exception raised
    inside the async with block?
    a) It propagates normally
    b) It is suppressed
    c) It is logged and re-raised
    d) The program exits

ANSWERS: Q1-d, Q2-b, Q3-c, Q4-b, Q5-b
"""

import asyncio
import time

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# Exercise 1: Async Generator Pipeline
#
# Stage 1 -- async_number_stream(n): yield 0..n-1, sleep 0.01s each.
# Stage 2 -- async_square_filter(source, threshold): consume async
#     iterable, square each value, yield only squares > threshold.
# collect_results(n, threshold): chain both stages, return list.
# ---------------------------------------------------------------------------

async def async_number_stream(n: int):
    """Yield integers 0 through n-1 with a small async delay."""
    # TODO: implement
    pass


async def async_square_filter(source, threshold: int):
    """Consume an async iterable, square each value, yield if > threshold."""
    # TODO: implement
    pass


async def collect_results(n: int, threshold: int) -> list[int]:
    """Chain the two stages and return the collected list."""
    # TODO: implement
    pass


# ---------------------------------------------------------------------------
# Exercise 2: Async Context Manager for a Simulated Database
#
# __aenter__: print "Connecting...", sleep 0.05s, connected=True, return self.
# __aexit__: print "Disconnecting...", sleep 0.02s, connected=False. No suppress.
# query(sql): raise RuntimeError if not connected; else sleep 0.01s,
#     return f"Result({sql})".
# ---------------------------------------------------------------------------

class AsyncDatabase:
    """Simulated async database connection."""

    def __init__(self):
        self.connected = False

    async def __aenter__(self):
        # TODO: implement
        pass

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        # TODO: implement
        pass

    async def query(self, sql: str) -> str:
        # TODO: implement
        pass


# ---------------------------------------------------------------------------
# Exercise 3: Retry with Exponential Backoff
#
# async_retry(coro_func, *args, max_retries=3, base_delay=0.1, factor=2)
# On exception: sleep base_delay * (factor ** attempt), retry.
# attempt starts at 0. Exhaust retries -> re-raise last exception.
# ---------------------------------------------------------------------------

async def async_retry(coro_func, *args, max_retries=3, base_delay=0.1,
                      factor=2):
    """Call coro_func(*args) with exponential-backoff retries."""
    # TODO: implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

async def _sol_async_number_stream(n: int):
    for i in range(n):
        await asyncio.sleep(0.01)
        yield i


async def _sol_async_square_filter(source, threshold: int):
    async for value in source:
        sq = value * value
        if sq > threshold:
            yield sq


async def _sol_collect_results(n: int, threshold: int) -> list[int]:
    results = []
    stream = _sol_async_number_stream(n)
    async for sq in _sol_async_square_filter(stream, threshold):
        results.append(sq)
    return results


class _SolAsyncDatabase:
    def __init__(self):
        self.connected = False

    async def __aenter__(self):
        print("Connecting...")
        await asyncio.sleep(0.05)
        self.connected = True
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        print("Disconnecting...")
        await asyncio.sleep(0.02)
        self.connected = False
        return False

    async def query(self, sql: str) -> str:
        if not self.connected:
            raise RuntimeError("Not connected")
        await asyncio.sleep(0.01)
        return f"Result({sql})"


async def _sol_async_retry(coro_func, *args, max_retries=3, base_delay=0.1,
                           factor=2):
    last_exc = None
    for attempt in range(max_retries + 1):
        try:
            return await coro_func(*args)
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = base_delay * (factor ** attempt)
                await asyncio.sleep(delay)
    raise last_exc


# ========================== SELF-TEST ======================================

async def _run_tests():
    print("=" * 60)
    print("Day 34 -- Async Patterns: Self-Test")
    print("=" * 60)

    # --- Exercise 1 ---
    print("\n[Exercise 1] Async Generator Pipeline")
    result = await _sol_collect_results(10, 20)
    expected = [sq for sq in (i * i for i in range(10)) if sq > 20]
    assert result == expected, f"Expected {expected}, got {result}"
    print(f"  Squares from 0..9 exceeding 20: {result}")
    print("  PASSED")

    # --- Exercise 2 ---
    print("\n[Exercise 2] Async Context Manager (Simulated DB)")
    async with _SolAsyncDatabase() as db:
        assert db.connected, "Should be connected inside context"
        res = await db.query("SELECT 1")
        assert res == "Result(SELECT 1)", f"Unexpected: {res}"
        print(f"  Query result: {res}")
    assert not db.connected, "Should be disconnected after context"
    print("  Connection properly opened and closed")

    try:
        await db.query("SELECT 2")
        assert False, "Should have raised RuntimeError"
    except RuntimeError:
        print("  RuntimeError raised when querying after disconnect")
    print("  PASSED")

    # --- Exercise 3 ---
    print("\n[Exercise 3] Retry with Exponential Backoff")

    call_count = 0

    async def flaky_operation(succeed_on: int):
        nonlocal call_count
        call_count += 1
        if call_count < succeed_on:
            raise ConnectionError(f"Fail #{call_count}")
        return f"ok after {call_count} calls"

    call_count = 0
    t0 = time.monotonic()
    outcome = await _sol_async_retry(flaky_operation, 3, max_retries=4,
                                     base_delay=0.05, factor=2)
    elapsed = time.monotonic() - t0
    print(f"  Result: {outcome}  (elapsed ~{elapsed:.2f}s)")
    assert "ok" in outcome
    print("  PASSED")

    # Exhausted retries
    call_count = 0
    try:
        await _sol_async_retry(flaky_operation, 99, max_retries=2,
                               base_delay=0.01, factor=2)
        assert False, "Should have raised"
    except ConnectionError:
        print("  Correctly raised after exhausting retries")
    print("  PASSED")

    print("\n" + "=" * 60)
    print("All exercises verified successfully.")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(_run_tests())
