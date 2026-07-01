"""
Exercise -- Day 25: Thread-Safe Logger
=======================================

Logging from multiple threads is one of the most common real-world
concurrency tasks. If two threads write to the same file or buffer at
the same time without coordination, log lines interleave and corrupt
each other. A thread-safe logger serialises writes so every message
appears intact, in a well-defined order.

In this exercise you will build:
  1. A ThreadSafeLogger that guards every write with a lock
  2. A BufferedLogger that batches messages and flushes periodically
  3. A thread-local context system that tags each log line with
     per-thread metadata (request-id, user, etc.)

---------------------------------------------------------------------
QUIZ -- 5 Multiple Choice Questions
---------------------------------------------------------------------

Q1: What happens when two threads call file.write() at the same time
    without any synchronization?
    a) Python raises a ConcurrentWriteError
    b) The GIL guarantees writes never overlap, so nothing bad happens
    c) Log lines can interleave or partially overwrite each other
    d) The operating system serialises all file writes automatically

Q2: Which threading primitive is BEST for protecting a shared log
    buffer that many threads append to?
    a) threading.Event
    b) threading.Lock
    c) threading.Barrier
    d) threading.Timer

Q3: What does threading.local() provide?
    a) A lock that is local to the current module
    b) Per-thread storage where each thread sees its own copy of data
    c) A thread that only runs on a single CPU core
    d) A way to pin a thread to a specific memory address

Q4: Why would a logger buffer messages instead of writing each one
    immediately?
    a) Buffering makes messages arrive in random order
    b) Buffering reduces the number of I/O operations, improving
       throughput when many threads log rapidly
    c) Buffering prevents threads from blocking on the lock
    d) Buffering is required by the Python logging specification

Q5: When a BufferedLogger flushes on a background timer, what extra
    care is needed at program shutdown?
    a) Nothing; Python flushes all buffers automatically
    b) A final flush must be performed so buffered messages are not lost
    c) The timer thread must be converted to a daemon thread
    d) Each worker thread must call flush() individually

ANSWERS: Q1=c, Q2=b, Q3=b, Q4=b, Q5=b
"""

import threading
import time
import io
from typing import List, Optional
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ===================================================================
# EXERCISE 1: ThreadSafeLogger
# ===================================================================
# Create a logger that writes timestamped, formatted messages to a
# stream (e.g. a StringIO or sys.stdout). Every write must be
# protected so that concurrent threads never produce garbled output.
#
# Requirements:
#   - __init__(self, stream) stores the output stream
#   - log(self, level, message) writes a line in the format:
#         "[<timestamp>] [<level>] [<thread-name>] <message>\n"
#     The timestamp can come from time.strftime("%H:%M:%S").
#   - All writes are guarded by a Lock
#   - get_output(self) returns everything written so far (only
#     meaningful when the stream is a StringIO)
# ===================================================================

class ThreadSafeLogger:
    def __init__(self, stream: io.StringIO):
        # TODO: store stream, create lock
        pass

    def log(self, level: str, message: str) -> None:
        """Write one formatted log line, protected by the lock."""
        # TODO: implement
        pass

    def get_output(self) -> str:
        """Return all text written to the stream so far."""
        # TODO: implement
        pass


# ===================================================================
# EXERCISE 2: BufferedLogger
# ===================================================================
# Writing to disk on every log call is expensive when threads log at
# high rates. Build a logger that accumulates messages in memory and
# flushes them to the underlying stream in one batch.
#
# Requirements:
#   - __init__(self, stream, capacity) -- flush when the internal
#     buffer reaches *capacity* messages
#   - log(self, level, message) appends to the buffer and triggers
#     a flush when the buffer is full
#   - flush(self) writes all buffered messages to the stream at once
#     and clears the buffer (must be thread-safe)
#   - get_output(self) returns everything written to the stream
# ===================================================================

class BufferedLogger:
    def __init__(self, stream: io.StringIO, capacity: int = 5):
        # TODO: store stream, capacity, create buffer list and lock
        pass

    def log(self, level: str, message: str) -> None:
        """Buffer a message; flush when capacity is reached."""
        # TODO: implement
        pass

    def flush(self) -> None:
        """Write all buffered messages to the stream and clear buffer."""
        # TODO: implement
        pass

    def get_output(self) -> str:
        # TODO: implement
        pass


# ===================================================================
# EXERCISE 3: Thread-local context logging
# ===================================================================
# In web servers each request is handled by a different thread. It is
# useful to attach context (request_id, user) to every log line from
# that thread without passing the context explicitly through every
# function call. Use threading.local() to achieve this.
#
# Requirements:
#   - ContextLogger wraps a ThreadSafeLogger (or similar)
#   - set_context(**kwargs) stores arbitrary key=value pairs for the
#     CURRENT thread only (using threading.local)
#   - clear_context() removes all context for the current thread
#   - log(level, message) includes the context in each line:
#         "[HH:MM:SS] [LEVEL] [thread] {key=val, ...} message\n"
# ===================================================================

class ContextLogger:
    def __init__(self, stream: io.StringIO):
        # TODO: store stream, create lock and threading.local instance
        pass

    def set_context(self, **kwargs) -> None:
        """Store context key-value pairs for the calling thread."""
        # TODO: implement
        pass

    def clear_context(self) -> None:
        """Remove all context for the calling thread."""
        # TODO: implement
        pass

    def log(self, level: str, message: str) -> None:
        """Write a log line that includes the thread-local context."""
        # TODO: implement
        pass

    def get_output(self) -> str:
        # TODO: implement
        pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class ThreadSafeLoggerSolution:
    """Solution for Exercise 1."""

    def __init__(self, stream: io.StringIO):
        self._stream = stream
        self._lock = threading.Lock()

    def log(self, level: str, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        thread_name = threading.current_thread().name
        line = f"[{timestamp}] [{level}] [{thread_name}] {message}\n"
        with self._lock:
            self._stream.write(line)

    def get_output(self) -> str:
        with self._lock:
            return self._stream.getvalue()


class BufferedLoggerSolution:
    """Solution for Exercise 2."""

    def __init__(self, stream: io.StringIO, capacity: int = 5):
        self._stream = stream
        self._capacity = capacity
        self._buffer: List[str] = []
        self._lock = threading.Lock()

    def log(self, level: str, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        thread_name = threading.current_thread().name
        line = f"[{timestamp}] [{level}] [{thread_name}] {message}\n"
        with self._lock:
            self._buffer.append(line)
            if len(self._buffer) >= self._capacity:
                self._flush_unlocked()

    def _flush_unlocked(self) -> None:
        """Flush without acquiring the lock (caller must hold it)."""
        if self._buffer:
            self._stream.write("".join(self._buffer))
            self._buffer.clear()

    def flush(self) -> None:
        with self._lock:
            self._flush_unlocked()

    def get_output(self) -> str:
        with self._lock:
            return self._stream.getvalue()


class ContextLoggerSolution:
    """Solution for Exercise 3."""

    def __init__(self, stream: io.StringIO):
        self._stream = stream
        self._lock = threading.Lock()
        self._local = threading.local()

    def set_context(self, **kwargs) -> None:
        if not hasattr(self._local, "ctx"):
            self._local.ctx = {}
        self._local.ctx.update(kwargs)

    def clear_context(self) -> None:
        self._local.ctx = {}

    def log(self, level: str, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        thread_name = threading.current_thread().name
        ctx = getattr(self._local, "ctx", {})
        ctx_str = ", ".join(f"{k}={v}" for k, v in sorted(ctx.items()))
        ctx_part = f" {{{ctx_str}}}" if ctx_str else ""
        line = f"[{timestamp}] [{level}] [{thread_name}]{ctx_part} {message}\n"
        with self._lock:
            self._stream.write(line)

    def get_output(self) -> str:
        with self._lock:
            return self._stream.getvalue()


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("Exercise 1: ThreadSafeLogger")
    print("=" * 60)
    stream = io.StringIO()
    logger = ThreadSafeLoggerSolution(stream)
    barrier = threading.Barrier(4)

    def worker(worker_id: int):
        barrier.wait()
        for i in range(3):
            logger.log("INFO", f"worker-{worker_id} msg-{i}")

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    output = logger.get_output()
    lines = [ln for ln in output.splitlines() if ln.strip()]
    assert len(lines) == 12, f"Expected 12 log lines, got {len(lines)}"
    for line in lines:
        assert line.startswith("["), f"Malformed line: {line}"
    print(f"  Logged {len(lines)} lines from 4 threads -- all intact")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 2: BufferedLogger")
    print("=" * 60)
    stream2 = io.StringIO()
    blog = BufferedLoggerSolution(stream2, capacity=4)
    for i in range(3):
        blog.log("DEBUG", f"msg-{i}")
    assert stream2.getvalue() == "", "Buffer should not have flushed yet"

    blog.log("DEBUG", "msg-3")  # 4th message triggers flush
    flushed = stream2.getvalue()
    assert flushed.count("\n") == 4, "Expected 4 lines after auto-flush"
    print("  Auto-flush at capacity verified")

    blog.log("DEBUG", "msg-4")
    blog.flush()  # manual flush for the remaining message
    assert stream2.getvalue().count("\n") == 5
    print("  Manual flush verified")
    print("PASSED\n")

    print("=" * 60)
    print("Exercise 3: Thread-local context")
    print("=" * 60)
    stream3 = io.StringIO()
    clog = ContextLoggerSolution(stream3)
    ready = threading.Barrier(2)

    def request_handler(req_id: str, user: str):
        clog.set_context(request_id=req_id, user=user)
        ready.wait()
        clog.log("INFO", "handling request")
        clog.log("INFO", "request complete")
        clog.clear_context()

    t1 = threading.Thread(target=request_handler, args=("R1", "alice"))
    t2 = threading.Thread(target=request_handler, args=("R2", "bob"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    output3 = clog.get_output()
    lines3 = output3.splitlines()
    assert len(lines3) == 4, f"Expected 4 lines, got {len(lines3)}"
    r1_lines = [ln for ln in lines3 if "request_id=R1" in ln]
    r2_lines = [ln for ln in lines3 if "request_id=R2" in ln]
    assert all("user=alice" in ln for ln in r1_lines), "R1 must show alice"
    assert all("user=bob" in ln for ln in r2_lines), "R2 must show bob"
    print("  Each thread kept its own context -- no cross-contamination")
    print("PASSED\n")

    print("All exercises verified successfully.")


if __name__ == "__main__":
    main()
