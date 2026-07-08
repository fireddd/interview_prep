"""
Day 25: Thread-Safe Logger

Theory
------
1. Python's `logging` module is already thread-safe -- it acquires a
   per-handler lock before every emit() call, so concurrent logging.info()
   calls from different threads never produce garbled output.

    INTERVIEW: "How do you build a thread-safe logger?" → Python's logging
    module acquires a per-handler lock inside every emit() call, so concurrent
    logging calls are serialized per handler and never produce garbled output.
    If building a custom logger, protect any shared mutable state (buffers,
    file handles) with a Lock and acquire it before every write.

2. Custom thread-safe loggers -- when you need structured fields, custom
   sinks, or filtering beyond the stdlib, build your own logger and protect
   shared state with a Lock.

3. Buffered logging -- writing on every call is expensive. Collect messages
   in memory and flush periodically or when a threshold is reached. The
   buffer is shared mutable state and needs a Lock; a daemon thread handles
   the periodic flush.

    INTERVIEW: "Why use buffered logging?" → Writing to disk on every log call
    is expensive due to system-call overhead. Buffered logging collects
    messages in an in-memory list and flushes them in a single batch when a
    count threshold is reached or a timer fires. The buffer is shared mutable
    state so it requires a Lock, and a daemon thread handles periodic flushes
    to bound worst-case latency.

4. Per-thread context -- threading.local() gives each thread its own
   namespace so you can attach a request-id once and have it appear in
   every log line from that thread automatically.
"""

import logging
import threading
import time
import sys
from datetime import datetime


# ---------------------------------------------------------------------------
# Demo 1 -- stdlib logging is already thread-safe
# ---------------------------------------------------------------------------

def demo_logging_module():
    """Show that Python's logging module handles concurrent writers safely."""
    print("=" * 60)
    print("DEMO 1: stdlib logging is thread-safe")
    print("=" * 60)

    logger = logging.getLogger("demo1")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("[%(threadName)s] %(levelname)s: %(message)s")
    )
    logger.addHandler(handler)

    def worker(thread_id: int) -> None:
        for i in range(5):
            logger.info("thread=%d iteration=%d", thread_id, i)

    threads = [
        threading.Thread(target=worker, args=(tid,), name=f"Worker-{tid}")
        for tid in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    logger.handlers.clear()
    print("  -> All lines are intact; no garbled output.\n")


# ---------------------------------------------------------------------------
# Demo 2 -- custom ThreadSafeLogger with a Lock
# ---------------------------------------------------------------------------

class ThreadSafeLogger:
    """Custom logger protecting writes with a Lock. Supports level filtering."""

    LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}

    def __init__(self, name: str, stream=None, min_level: str = "DEBUG"):
        self.name = name
        self._stream = stream or sys.stdout
        self._lock = threading.Lock()
        self._min_level = self.LEVELS.get(min_level, 0)

    def _emit(self, level: str, message: str) -> None:
        if self.LEVELS.get(level, 0) < self._min_level:
            return
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        thread_name = threading.current_thread().name
        line = f"[{timestamp}] [{thread_name}] {level}: {message}\n"
        with self._lock:
            self._stream.write(line)
            self._stream.flush()

    def debug(self, msg: str) -> None:
        self._emit("DEBUG", msg)

    def info(self, msg: str) -> None:
        self._emit("INFO", msg)

    def warning(self, msg: str) -> None:
        self._emit("WARNING", msg)

    def error(self, msg: str) -> None:
        self._emit("ERROR", msg)


def demo_custom_logger():
    """Build and exercise a custom ThreadSafeLogger."""
    print("=" * 60)
    print("DEMO 2: Custom ThreadSafeLogger with Lock")
    print("=" * 60)

    logger = ThreadSafeLogger("app", min_level="INFO")

    def worker(thread_id: int) -> None:
        logger.debug(f"debug from thread {thread_id}")       # filtered out
        logger.info(f"info from thread {thread_id}")
        logger.warning(f"warning from thread {thread_id}")

    threads = [
        threading.Thread(target=worker, args=(tid,), name=f"T-{tid}")
        for tid in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("  -> DEBUG lines were suppressed by min_level=INFO.\n")


# ---------------------------------------------------------------------------
# Demo 3 -- buffered logger with periodic flush
# ---------------------------------------------------------------------------

class BufferedLogger:
    """Accumulates log lines and flushes when buffer is full or on a timer.

    A daemon thread runs the periodic flush so callers never block on I/O.
    Call shutdown() for a clean final flush.
    """

    def __init__(self, stream=None, max_size: int = 10, interval: float = 0.5):
        self._stream = stream or sys.stdout
        self._buffer: list[str] = []
        self._lock = threading.Lock()
        self._max_size = max_size
        self._interval = interval
        self._stop = threading.Event()
        self._flusher = threading.Thread(
            target=self._periodic_flush, daemon=True, name="Flusher"
        )
        self._flusher.start()

    def log(self, message: str) -> None:
        thread_name = threading.current_thread().name
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"[{ts}] [{thread_name}] {message}"
        with self._lock:
            self._buffer.append(line)
            if len(self._buffer) >= self._max_size:
                self._flush_unlocked()

    def shutdown(self) -> None:
        self._stop.set()
        self._flusher.join(timeout=2.0)
        with self._lock:
            self._flush_unlocked()

    def _flush_unlocked(self) -> None:
        """Write buffered lines. Caller must hold self._lock."""
        if not self._buffer:
            return
        chunk = "\n".join(self._buffer) + "\n"
        self._stream.write(f"  --- flush ({len(self._buffer)} lines) ---\n")
        self._stream.write(chunk)
        self._stream.flush()
        self._buffer.clear()

    def _periodic_flush(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(timeout=self._interval)
            with self._lock:
                self._flush_unlocked()


def demo_buffered_logger():
    """Logger that buffers messages and flushes periodically."""
    print("=" * 60)
    print("DEMO 3: Buffered logger with periodic flush")
    print("=" * 60)

    blog = BufferedLogger(max_size=8, interval=0.3)

    def worker(thread_id: int) -> None:
        for i in range(5):
            blog.log(f"event from thread {thread_id}, seq {i}")
            time.sleep(0.05)

    threads = [
        threading.Thread(target=worker, args=(tid,), name=f"W-{tid}")
        for tid in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    blog.shutdown()
    print("  -> Messages arrived in bulk flushes, not one-by-one.\n")


# ---------------------------------------------------------------------------
# Demo 4 -- per-thread context via threading.local()
# ---------------------------------------------------------------------------

_thread_ctx = threading.local()


class ContextLogger:
    """Logger that includes per-thread context fields automatically.

    Each thread gets its own namespace via threading.local(), so setting
    context in one thread does not affect any other thread.
    """

    def __init__(self, stream=None):
        self._stream = stream or sys.stdout
        self._lock = threading.Lock()

    @staticmethod
    def set_context(**kwargs) -> None:
        if not hasattr(_thread_ctx, "fields"):
            _thread_ctx.fields = {}
        _thread_ctx.fields.update(kwargs)

    @staticmethod
    def clear_context() -> None:
        _thread_ctx.fields = {}

    def info(self, message: str) -> None:
        thread_name = threading.current_thread().name
        ctx = getattr(_thread_ctx, "fields", {})
        ctx_str = " ".join(f"{k}={v}" for k, v in ctx.items())
        prefix = f"[{thread_name}]"
        if ctx_str:
            prefix += f" ({ctx_str})"
        line = f"{prefix} {message}\n"
        with self._lock:
            self._stream.write(line)
            self._stream.flush()


def demo_per_thread_context():
    """Thread-local context automatically appears in log messages."""
    print("=" * 60)
    print("DEMO 4: Per-thread context via threading.local()")
    print("=" * 60)

    clog = ContextLogger()

    def handle_request(request_id: str, user: str) -> None:
        ContextLogger.set_context(request_id=request_id, user=user)
        clog.info("started processing")
        time.sleep(0.05)
        clog.info("fetched data from database")
        time.sleep(0.05)
        clog.info("finished processing")
        ContextLogger.clear_context()

    threads = [
        threading.Thread(
            target=handle_request,
            args=(f"req-{i}", f"user-{i}"),
            name=f"Handler-{i}",
        )
        for i in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("  -> Each thread's context (request_id, user) is independent.\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demo_logging_module()
    demo_custom_logger()
    demo_buffered_logger()
    demo_per_thread_context()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("1. Python's stdlib logging module is thread-safe by default.")
    print("2. Custom loggers need an explicit Lock around shared state.")
    print("3. Buffered logging amortises I/O cost; use a background")
    print("   flusher thread with a stop event for clean shutdown.")
    print("4. threading.local() lets each thread carry its own context")
    print("   without polluting other threads' log messages.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — logging — Thread Safety: the module serializes emit() with
#   per-handler locks —
#   https://docs.python.org/3/library/logging.html#thread-safety
# - Python docs — logging.handlers.QueueHandler — decoupling log producers
#   from slow I/O via a queue —
#   https://docs.python.org/3/library/logging.handlers.html#logging.handlers.QueueHandler
# =============================================================================
