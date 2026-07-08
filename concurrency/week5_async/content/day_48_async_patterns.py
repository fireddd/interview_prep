"""Day 48: Advanced Async Patterns

Four patterns that turn basic asyncio into production-quality code:

    Async Generators (PEP 525)
        Like regular generators but can await between yields. Perfect for
        streaming data from async sources without loading everything into
        memory. Define with `async def` + `yield`, consume with `async for`.

    Async Context Managers (PEP 492)
        `async with` calls __aenter__ and __aexit__ (both coroutines).
        Use for resources needing async setup/teardown: DB connections,
        HTTP sessions, file locks. Also available via the decorator
        contextlib.asynccontextmanager.

    Timeouts with asyncio.wait_for
        Wraps a coroutine with a deadline. If it exceeds the timeout,
        the coroutine is cancelled and asyncio.TimeoutError is raised.
        Essential for preventing hangs with external services.

    Retry with Exponential Backoff
        Retry failed async operations with increasing delays (1s, 2s, 4s...).
        Add random jitter to prevent thundering herds. Not built into asyncio
        but trivial to build on top of it.

    INTERVIEW: "What async patterns do you use in production?" -->
    Four essential patterns: (1) Async generators for streaming pipelines
    that process data lazily without loading everything into memory.
    (2) Async context managers for resources needing async setup/teardown
    (DB connections, HTTP sessions).  (3) Timeouts via `asyncio.wait_for`
    or `asyncio.timeout` to prevent hangs from unresponsive services.
    (4) Retry with exponential backoff and jitter for transient failures,
    always passing a coroutine factory (not a coroutine object) since a
    coroutine can only be awaited once.

    INTERVIEW: "Why do you add jitter to exponential backoff?" -->
    Without jitter, all clients that failed at the same time will retry
    at the same time (thundering herd), overloading the server again.
    Adding `random.uniform(0, delay)` spreads retries across the backoff
    window, reducing peak contention on the recovering service.
"""

import asyncio
import random
import time
from contextlib import asynccontextmanager


# ---------------------------------------------------------------------------
# Async Generator -- streaming data pipeline
# ---------------------------------------------------------------------------

async def sensor_readings(sensor_id: str, count: int):
    """Async generator that simulates streaming sensor data."""
    for i in range(count):
        await asyncio.sleep(random.uniform(0.05, 0.1))
        value = round(20.0 + random.gauss(0, 2.5), 2)
        yield {"sensor": sensor_id, "seq": i, "temp_c": value}


async def filter_anomalies(source, threshold: float):
    """Async generator that filters another async generator.

    Demonstrates composition: one async generator consuming another,
    forming a lazy pipeline. Only readings beyond the threshold pass.
    """
    async for reading in source:
        if abs(reading["temp_c"] - 20.0) > threshold:
            yield reading


async def demo_async_generator() -> None:
    """Build an async data pipeline: sensor_readings -> filter_anomalies -> print.

    Data flows lazily -- each stage only does work when the consumer asks
    for the next item. No intermediate lists are created.
    """
    print("=== demo_async_generator ===\n")

    # Show the full stream
    print("  Full sensor stream:")
    total = 0
    async for reading in sensor_readings("TEMP-01", count=8):
        total += 1
        flag = " <-- anomaly" if abs(reading["temp_c"] - 20.0) > 3.0 else ""
        print(f"    seq={reading['seq']}  temp={reading['temp_c']:>6.2f}C{flag}")

    # Show the filtered pipeline
    print(f"\n  Filtered anomalies only (|temp - 20| > 3.0):")
    raw = sensor_readings("TEMP-01", count=10)
    anomalies = 0
    async for anomaly in filter_anomalies(raw, threshold=3.0):
        anomalies += 1
        print(f"    {anomaly['sensor']} seq={anomaly['seq']}  "
              f"temp={anomaly['temp_c']:>6.2f}C")

    print(f"\n  {total} readings streamed, {anomalies} anomalies found.\n")


# ---------------------------------------------------------------------------
# Async Context Manager -- resource management
# ---------------------------------------------------------------------------

class AsyncDatabaseConnection:
    """Simulates an async DB connection via __aenter__/__aexit__."""

    def __init__(self, dsn: str):
        self.dsn = dsn
        self.connected = False

    async def __aenter__(self):
        print(f"  Connecting to {self.dsn}...")
        await asyncio.sleep(0.1)
        self.connected = True
        print(f"  Connected.")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        print(f"  Closing connection...")
        await asyncio.sleep(0.05)
        self.connected = False
        print(f"  Connection closed.")
        return False  # do not suppress exceptions

    async def execute(self, query: str) -> str:
        if not self.connected:
            raise RuntimeError("not connected")
        await asyncio.sleep(0.05)
        return f"result of '{query}'"


@asynccontextmanager
async def managed_resource(name: str):
    """Decorator-based async context manager.

    Everything before yield is __aenter__, everything after is __aexit__.
    """
    print(f"  Creating resource '{name}'...")
    await asyncio.sleep(0.05)
    resource = {"name": name, "data": []}
    try:
        yield resource
    finally:
        print(f"  Cleaning up '{name}' ({len(resource['data'])} items)...")
        await asyncio.sleep(0.05)
        resource["data"].clear()
        print(f"  Cleanup done.")


async def demo_async_context_manager() -> None:
    """Two approaches to async context managers: class-based and decorator."""
    print("=== demo_async_context_manager ===\n")

    # Class-based
    print("  --- Class-based (manual protocol) ---")
    async with AsyncDatabaseConnection("postgres://localhost/mydb") as db:
        result = await db.execute("SELECT count(*) FROM users")
        print(f"  Query result: {result}")
    print()

    # Decorator-based
    print("  --- Decorator-based (asynccontextmanager) ---")
    async with managed_resource("scratch_buffer") as tmp:
        tmp["data"].extend([1, 2, 3])
        print(f"  Wrote {len(tmp['data'])} items to '{tmp['name']}'")
    print()


# ---------------------------------------------------------------------------
# Timeout with asyncio.wait_for
# ---------------------------------------------------------------------------

async def slow_api_call(endpoint: str, delay: float) -> str:
    """Simulate an API call that takes a variable amount of time."""
    print(f"  Calling {endpoint} (will take {delay:.1f}s)...")
    await asyncio.sleep(delay)
    return f"200 OK from {endpoint}"


async def demo_timeout() -> None:
    """asyncio.wait_for enforces deadlines. If exceeded, the coroutine
    is cancelled and TimeoutError is raised."""
    print("=== demo_timeout ===\n")

    # Case 1: completes in time
    print("  Case 1: 0.2s call with 1.0s timeout")
    try:
        result = await asyncio.wait_for(
            slow_api_call("/fast", delay=0.2), timeout=1.0)
        print(f"  Success: {result}\n")
    except asyncio.TimeoutError:
        print(f"  Timed out!\n")

    # Case 2: exceeds timeout
    print("  Case 2: 2.0s call with 0.5s timeout")
    try:
        result = await asyncio.wait_for(
            slow_api_call("/slow", delay=2.0), timeout=0.5)
        print(f"  Success: {result}\n")
    except asyncio.TimeoutError:
        print(f"  Timed out! (coroutine was cancelled after 0.5s)\n")

    # Case 3: multiple endpoints with per-call timeout
    print("  Case 3: multiple endpoints, 0.5s timeout each")
    for endpoint, delay in [("/health", 0.1), ("/users", 0.3), ("/reports", 1.5)]:
        try:
            result = await asyncio.wait_for(
                slow_api_call(endpoint, delay), timeout=0.5)
            print(f"    OK: {result}")
        except asyncio.TimeoutError:
            print(f"    TIMEOUT: {endpoint} exceeded 0.5s limit")
    print()


# ---------------------------------------------------------------------------
# Retry with exponential backoff
# ---------------------------------------------------------------------------

async def retry_with_backoff(
    coro_factory,
    max_retries: int = 4,
    base_delay: float = 0.1,
    max_delay: float = 5.0,
    jitter: bool = True,
):
    """Generic retry helper with exponential backoff.

    coro_factory must be a callable returning a fresh coroutine (not a
    coroutine itself, since a coroutine can only be awaited once).
    Backoff: delay = min(base_delay * 2^attempt, max_delay).
    With jitter: actual delay is uniform(0, computed_delay).
    """
    last_exception = None
    for attempt in range(1 + max_retries):
        try:
            return await coro_factory()
        except Exception as exc:
            last_exception = exc
            if attempt == max_retries:
                print(f"    Attempt {attempt + 1}/{max_retries + 1}: "
                      f"FAILED (no retries left)")
                break
            delay = min(base_delay * (2 ** attempt), max_delay)
            if jitter:
                delay = random.uniform(0, delay)
            print(f"    Attempt {attempt + 1}/{max_retries + 1}: "
                  f"FAILED ({exc}), retrying in {delay:.3f}s...")
            await asyncio.sleep(delay)
    raise last_exception


_flaky_call_count = 0


async def flaky_service(fail_until: int = 3) -> str:
    """Simulates a service that fails the first N calls, then succeeds."""
    global _flaky_call_count
    _flaky_call_count += 1
    await asyncio.sleep(0.05)
    if _flaky_call_count < fail_until:
        raise ConnectionError(f"server unavailable (call #{_flaky_call_count})")
    return f"success on call #{_flaky_call_count}"


async def demo_retry_backoff() -> None:
    """Exponential backoff retry for transient failures."""
    global _flaky_call_count
    print("=== demo_retry_backoff ===\n")

    # Case 1: recovers within retry budget
    _flaky_call_count = 0
    print("  Case 1: Service fails twice, then recovers")
    start = time.monotonic()
    try:
        result = await retry_with_backoff(
            coro_factory=lambda: flaky_service(fail_until=3),
            max_retries=4, base_delay=0.1)
        elapsed = time.monotonic() - start
        print(f"    Result: {result} (took {elapsed:.2f}s)\n")
    except Exception as exc:
        print(f"    Gave up: {exc}\n")

    # Case 2: never recovers -- exhausts retries
    _flaky_call_count = 0
    print("  Case 2: Service never recovers (exhausts retries)")
    start = time.monotonic()
    try:
        await retry_with_backoff(
            coro_factory=lambda: flaky_service(fail_until=999),
            max_retries=3, base_delay=0.1)
    except ConnectionError as exc:
        elapsed = time.monotonic() - start
        print(f"    Gave up after {elapsed:.2f}s: {exc}\n")

    # Case 3: retry + timeout combined
    _flaky_call_count = 0
    print("  Case 3: Retry + timeout (each attempt has a 0.2s deadline)")

    async def attempt_with_timeout():
        return await asyncio.wait_for(flaky_service(fail_until=3), timeout=0.2)

    try:
        result = await retry_with_backoff(
            coro_factory=attempt_with_timeout, max_retries=4, base_delay=0.1)
        print(f"    Result: {result}\n")
    except Exception as exc:
        print(f"    Gave up: {exc}\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def _main() -> None:
    await demo_async_generator()
    await demo_async_context_manager()
    await demo_timeout()
    await demo_retry_backoff()

    print("=" * 60)
    print("Key takeaways:")
    print("  - Async generators (async def + yield) enable lazy async")
    print("    pipelines. Compose them just like sync generators.")
    print("  - Async context managers (async with) guarantee cleanup")
    print("    for resources that need async setup/teardown.")
    print("  - asyncio.wait_for(coro, timeout) cancels slow coroutines.")
    print("    Always use timeouts for external service calls.")
    print("  - Exponential backoff + jitter prevents thundering herds.")
    print("    Pass a coroutine factory (not a coroutine) to retry helpers.")
    print("  - Combine retry + timeout for robust external service calls.")


if __name__ == "__main__":
    asyncio.run(_main())

# =============================================================================
# FURTHER READING
# =============================================================================
# - PEP 525 — asynchronous generators -- await between yields
#   https://peps.python.org/pep-0525/
# - PEP 492 — async with / async for -- the aiter and aenter protocols
#   https://peps.python.org/pep-0492/
# - Python docs: asyncio.wait_for — wrap a coroutine with a deadline and
#   TimeoutError
#   https://docs.python.org/3/library/asyncio-task.html#asyncio.wait_for
# - Python docs: asynccontextmanager — build async context managers from a
#   generator
#   https://docs.python.org/3/library/contextlib.html#contextlib.asynccontextmanager
# =============================================================================
