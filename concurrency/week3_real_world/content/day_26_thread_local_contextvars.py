"""
Day 26: Thread-Local Storage and Context Variables

Theory
------
1. threading.local() BASICS
   A threading.local() instance is a namespace where each thread sees its
   own independent copy of every attribute. Under the hood, the object
   maintains a dictionary keyed by thread ID:

       internal structure (simplified)
       +-------------------------------+
       | threading.local() instance    |
       |  _local__impl.dicts = {       |
       |    thread-140234: {"x": 1},   |
       |    thread-140567: {"x": 99},  |
       |    thread-140890: {},          |
       |  }                            |
       +-------------------------------+

   When thread-140234 reads `tls.x`, Python looks up the dict for that
   thread's ID and returns 1. Thread-140567 reading the same attribute
   gets 99. There is no sharing, no locking needed -- each thread has
   its own dict.

    INTERVIEW: "What is thread-local storage?" → A per-thread namespace
    keyed internally by thread ID. Each thread reads and writes its own
    independent copy of every attribute, so no locking is needed. It is ideal
    for storing per-thread resources like database connections or request
    context in synchronous web servers.

2. USE CASES FOR THREAD-LOCAL
   - Database connection per thread: each thread keeps its own connection
     so you avoid sharing a non-thread-safe DB handle.
   - Request context in web servers: Flask stores its `g` and `request`
     objects in a Werkzeug LocalStack (backed by threading.local).
   - Recursion guards: `reprlib.recursive_repr` uses thread-local to
     track which objects are currently being repr'd.
   - Logging context: attach a request_id once and have it appear in
     every log line from that thread automatically.

3. THE PROBLEM WITH THREAD-LOCAL IN ASYNC CODE
   In asyncio, many coroutines (Tasks) share the SAME thread. That means
   threading.local() gives them ALL the same namespace:

       Thread "MainThread"
       +------------------------------------------+
       |  threading.local() => one shared dict     |
       |                                           |
       |  Task A writes tls.user = "alice"         |
       |  Task B writes tls.user = "bob"           |
       |  Task A reads  tls.user => "bob"  !!!     |
       +------------------------------------------+

   This is a classic bug in async web frameworks that try to reuse
   thread-local patterns from synchronous code.

4. contextvars MODULE (Python 3.7+)
   The `contextvars` module solves this. Its key abstractions:

   - ContextVar(name, default=...)  -- declares a context variable
   - var.get()                      -- read current value
   - var.set(value) -> Token        -- set value, get a Token back
   - var.reset(token)               -- revert to value before set()

   asyncio natively integrates contextvars: each asyncio.Task gets its
   own COPY of the context at creation time. So Task A and Task B each
   see their own value without interfering.

    INTERVIEW: "Why can't you use threading.local() with asyncio?" → In
    asyncio, many coroutines (Tasks) run on the same thread, so they all
    share the same threading.local() namespace -- one Task's write clobbers
    another's value. The contextvars module solves this: each asyncio.Task
    gets its own copy of the context at creation time, giving per-Task
    isolation without per-thread isolation.

       asyncio event loop (single thread)
       +------------------------------------------+
       |  ContextVar "user"                        |
       |                                           |
       |  Task A context: user = "alice"           |
       |  Task B context: user = "bob"             |
       |  Task A reads user.get() => "alice"  OK   |
       +------------------------------------------+

5. copy_context() AND Context.run()
   - copy_context() snapshots ALL current ContextVars into a Context obj
   - ctx.run(fn, *args) executes fn inside that snapshot -- any set()
     calls inside run() are isolated to that copy
   - This is how you pass context to thread pools from async code:
     capture the context before submitting work, then run the work
     function inside that captured context.

6. PRACTICAL PATTERNS
   - Request ID propagation: set a ContextVar once at the edge of a
     request, and every function in the call chain can read it --
     no need to pass request_id as an argument through every layer.
   - OpenTelemetry uses this pattern for trace/span propagation.
   - Logging filters that read from ContextVar to automatically tag
     every log record with the current request ID.
"""

import threading
import asyncio
import contextvars
import time
import logging
import sys
from concurrent.futures import ThreadPoolExecutor


# ---------------------------------------------------------------------------
# Demo 1 -- threading.local() basics
# ---------------------------------------------------------------------------

def demo_threading_local_basics():
    """Each thread sees its own copy of attributes on a threading.local()."""
    print("=" * 60)
    print("DEMO 1: threading.local() basics")
    print("=" * 60)

    tls = threading.local()
    results = {}
    lock = threading.Lock()

    def worker(thread_id: int) -> None:
        # Each thread sets its own value on the SAME tls object
        tls.value = thread_id * 100
        tls.name = f"worker-{thread_id}"
        time.sleep(0.05)  # let other threads run and set their values

        # Read back -- we still see OUR value, not another thread's
        with lock:
            results[thread_id] = (tls.value, tls.name)

    threads = [
        threading.Thread(target=worker, args=(i,), name=f"T-{i}")
        for i in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for tid in sorted(results):
        val, name = results[tid]
        print(f"  Thread {tid}: tls.value={val}, tls.name={name}")

    print("  -> Each thread saw its own value despite sharing one object.\n")


# ---------------------------------------------------------------------------
# Demo 2 -- thread-local DB connection pool pattern
# ---------------------------------------------------------------------------

class FakeDBConnection:
    """Simulates a database connection (not thread-safe)."""

    _counter = 0
    _counter_lock = threading.Lock()

    def __init__(self):
        with FakeDBConnection._counter_lock:
            FakeDBConnection._counter += 1
            self.conn_id = FakeDBConnection._counter
        self.thread_name = threading.current_thread().name

    def query(self, sql: str) -> str:
        return f"[conn-{self.conn_id}/{self.thread_name}] result of: {sql}"

    def close(self):
        pass


class ThreadLocalConnectionPool:
    """Each thread gets its own DB connection via threading.local().

    This avoids passing a connection object through every function call
    and ensures non-thread-safe connections are never shared.
    """

    def __init__(self):
        self._local = threading.local()

    def get_connection(self) -> FakeDBConnection:
        if not hasattr(self._local, "conn"):
            self._local.conn = FakeDBConnection()
        return self._local.conn

    def close_all(self):
        # Note: in real code you'd track all connections for cleanup.
        if hasattr(self._local, "conn"):
            self._local.conn.close()
            del self._local.conn


def demo_thread_local_db_pool():
    """Thread-local pattern for per-thread database connections."""
    print("=" * 60)
    print("DEMO 2: Thread-local DB connection pool")
    print("=" * 60)

    pool = ThreadLocalConnectionPool()
    output_lock = threading.Lock()

    def handle_request(request_id: int) -> None:
        conn = pool.get_connection()
        result1 = conn.query(f"SELECT * FROM users WHERE id={request_id}")
        # Get connection again -- should be the SAME one for this thread
        conn2 = pool.get_connection()
        result2 = conn2.query(f"SELECT * FROM orders WHERE user={request_id}")
        with output_lock:
            print(f"  {result1}")
            print(f"  {result2}")
            print(f"  same connection? {conn is conn2}")

    threads = [
        threading.Thread(target=handle_request, args=(i,), name=f"Handler-{i}")
        for i in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("  -> Each thread reuses its own connection; threads never share.\n")


# ---------------------------------------------------------------------------
# Demo 3 -- threading.local() breaks in async code
# ---------------------------------------------------------------------------

def demo_threading_local_breaks_async():
    """Show that threading.local() gives all coroutines the same namespace."""
    print("=" * 60)
    print("DEMO 3: threading.local() BREAKS in async code")
    print("=" * 60)

    tls = threading.local()

    async def handle(request_id: str):
        tls.request_id = request_id
        # Simulate async I/O -- control yields to another task
        await asyncio.sleep(0.01)
        # By now another task may have overwritten tls.request_id
        actual = tls.request_id
        match = "OK" if actual == request_id else "WRONG!"
        print(f"  Task {request_id}: expected={request_id}, got={actual} {match}")

    async def main():
        # Run tasks concurrently -- they all share the same thread
        await asyncio.gather(
            handle("req-A"),
            handle("req-B"),
            handle("req-C"),
        )

    asyncio.run(main())
    print("  -> Tasks overwrote each other's data because they share a thread.\n")


# ---------------------------------------------------------------------------
# Demo 4 -- contextvars fixes the async problem
# ---------------------------------------------------------------------------

# Declare a ContextVar at module level (like a global, but per-context)
_request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="<none>"
)


def demo_contextvars_async():
    """Each asyncio Task gets its own copy of ContextVars."""
    print("=" * 60)
    print("DEMO 4: contextvars with asyncio -- each Task is isolated")
    print("=" * 60)

    async def handle(request_id: str):
        _request_id_var.set(request_id)
        await asyncio.sleep(0.01)
        actual = _request_id_var.get()
        match = "OK" if actual == request_id else "WRONG!"
        print(f"  Task {request_id}: expected={request_id}, got={actual} {match}")

    async def main():
        # asyncio.create_task copies the current context for each task
        tasks = [
            asyncio.create_task(handle(f"req-{i}"))
            for i in range(5)
        ]
        await asyncio.gather(*tasks)

    asyncio.run(main())

    # Also demonstrate Token-based reset
    print()
    print("  Token-based reset:")
    token = _request_id_var.set("temporary-value")
    print(f"    After set: {_request_id_var.get()}")
    _request_id_var.reset(token)
    print(f"    After reset: {_request_id_var.get()}")
    print("  -> Each task kept its own value; Token allows clean rollback.\n")


# ---------------------------------------------------------------------------
# Demo 5 -- copy_context() and Context.run()
# ---------------------------------------------------------------------------

_user_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "user", default="anonymous"
)
_trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "trace_id", default="no-trace"
)


def demo_copy_context():
    """Snapshot context and run a function inside that snapshot."""
    print("=" * 60)
    print("DEMO 5: copy_context() and Context.run()")
    print("=" * 60)

    def cpu_bound_work(data: str) -> str:
        """Runs in a thread pool but needs access to the calling context."""
        user = _user_var.get()
        trace = _trace_id_var.get()
        return f"processed '{data}' for user={user}, trace={trace}"

    async def handle_request(user: str, trace_id: str):
        _user_var.set(user)
        _trace_id_var.set(trace_id)

        # Capture the current context before offloading to a thread
        ctx = contextvars.copy_context()

        loop = asyncio.get_running_loop()
        # ctx.run() executes the function inside the captured context
        result = await loop.run_in_executor(
            None,
            ctx.run, cpu_bound_work, "heavy-computation"
        )
        print(f"  {result}")

    async def main():
        await asyncio.gather(
            handle_request("alice", "trace-001"),
            handle_request("bob", "trace-002"),
            handle_request("charlie", "trace-003"),
        )

    asyncio.run(main())
    print("  -> Each thread pool task saw the context from its caller.\n")


# ---------------------------------------------------------------------------
# Demo 6 -- practical pattern: request ID propagation for logging
# ---------------------------------------------------------------------------

_log_request_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "log_request_id", default="-"
)


class RequestIDFilter(logging.Filter):
    """Logging filter that reads request_id from ContextVar."""

    def filter(self, record):
        record.request_id = _log_request_id.get()
        return True


def demo_request_id_logging():
    """Automatic request ID in every log line via ContextVar + logging."""
    print("=" * 60)
    print("DEMO 6: Request ID propagation for logging")
    print("=" * 60)

    logger = logging.getLogger("demo6")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    logger.propagate = False

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(
        "  [%(request_id)s] %(message)s"
    ))
    handler.addFilter(RequestIDFilter())
    logger.addHandler(handler)

    async def fetch_user(user_id: int):
        logger.info(f"Fetching user {user_id} from database")
        await asyncio.sleep(0.01)
        logger.info(f"User {user_id} fetched successfully")

    async def validate_input(data: str):
        logger.info(f"Validating input: {data}")
        await asyncio.sleep(0.01)
        logger.info("Validation passed")

    async def handle_request(request_id: str, user_id: int):
        _log_request_id.set(request_id)
        logger.info(f"--- Request started ---")
        # Call helper functions -- they do NOT receive request_id
        # as an argument, yet it appears in their log lines automatically
        await fetch_user(user_id)
        await validate_input(f"order-for-user-{user_id}")
        logger.info(f"--- Request complete ---")

    async def main():
        tasks = [
            asyncio.create_task(handle_request(f"REQ-{i:04d}", i))
            for i in range(3)
        ]
        await asyncio.gather(*tasks)

    asyncio.run(main())
    logger.handlers.clear()
    print("  -> request_id appeared in every log line without being passed.\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demo_threading_local_basics()
    demo_thread_local_db_pool()
    demo_threading_local_breaks_async()
    demo_contextvars_async()
    demo_copy_context()
    demo_request_id_logging()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("1. threading.local() gives each thread its own attribute")
    print("   namespace -- no locks needed, no cross-thread leakage.")
    print("2. Common uses: per-thread DB connections, request context,")
    print("   recursion guards, logging context in web servers.")
    print("3. threading.local() BREAKS in async code because many")
    print("   coroutines share one thread and thus one namespace.")
    print("4. contextvars.ContextVar works correctly with asyncio --")
    print("   each Task gets its own copy of the context automatically.")
    print("5. copy_context() snapshots all ContextVars; Context.run()")
    print("   executes a function inside that snapshot, which is how")
    print("   you propagate context to thread pool workers.")
    print("6. Use ContextVar + logging.Filter for automatic request ID")
    print("   propagation -- zero argument passing, works everywhere.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — threading.local — per-thread storage where each thread sees
#   its own attribute values —
#   https://docs.python.org/3/library/threading.html#thread-local-data
# - Python docs — contextvars — context-local state that works correctly
#   across asyncio tasks, not just threads —
#   https://docs.python.org/3/library/contextvars.html
# =============================================================================
