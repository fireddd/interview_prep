"""Logging Framework -- logger hierarchy, pluggable handlers, and an async appender.

Central abstraction: a Logger is a node in a dotted-name hierarchy that decides whether a
LogRecord survives level filtering, then passes it to its Handlers and up to its parent.
Patterns: Composite (the logger tree), Chain of Responsibility (propagation to ancestors),
Strategy (Formatter, Filter), Decorator (AsyncHandler wraps any Handler), Registry
(LoggerManager interns loggers by name). The clock is injected so output is deterministic.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable, Mapping, Sequence

# ---------------------------------------------------------------------------
# Levels and records
# ---------------------------------------------------------------------------


class Level(IntEnum):
    """Ordered severities. IntEnum so `record.level >= handler.level` is the whole filter."""

    TRACE = 5
    DEBUG = 10
    INFO = 20
    WARNING = 30
    ERROR = 40
    FATAL = 50


@dataclass(frozen=True, slots=True)
class LogRecord:
    """An immutable event. Structured context is kept separate from the message on purpose."""

    timestamp: float
    level: Level
    logger: str
    message: str
    context: Mapping[str, object] = field(default_factory=dict)
    thread: str = "main"


# ---------------------------------------------------------------------------
# Formatters -- how a record becomes text
# ---------------------------------------------------------------------------


class Formatter(ABC):
    """Record to string. Formatting happens in the handler, never at the call site."""

    __slots__ = ()

    @abstractmethod
    def format(self, record: LogRecord) -> str: ...


@dataclass(frozen=True, slots=True)
class PatternFormatter(Formatter):
    """Human-readable line assembled from a str.format template."""

    template: str = "{ts:8.3f} {level:<7} {logger:<14} {message}{context}"

    def format(self, record: LogRecord) -> str:
        ctx = ""
        if record.context:
            ctx = " " + " ".join(f"{k}={v}" for k, v in sorted(record.context.items()))
        return self.template.format(
            ts=record.timestamp,
            level=record.level.name,
            logger=record.logger,
            message=record.message,
            context=ctx,
            thread=record.thread,
        )


@dataclass(frozen=True, slots=True)
class JsonFormatter(Formatter):
    """One JSON object per line, for ingestion by a log pipeline."""

    def format(self, record: LogRecord) -> str:
        payload = {
            "ts": round(record.timestamp, 3),
            "level": record.level.name,
            "logger": record.logger,
            "message": record.message,
            **record.context,
        }
        return json.dumps(payload, sort_keys=True, default=str)


# ---------------------------------------------------------------------------
# Filters -- predicates beyond the level check
# ---------------------------------------------------------------------------


class Filter(ABC):
    """Attached to a handler; a record must pass every filter to be emitted."""

    __slots__ = ()

    @abstractmethod
    def allows(self, record: LogRecord) -> bool: ...


@dataclass(frozen=True, slots=True)
class NameFilter(Filter):
    """Accept only records whose logger name starts with one of the given prefixes."""

    prefixes: tuple[str, ...]

    def allows(self, record: LogRecord) -> bool:
        return any(record.logger.startswith(p) for p in self.prefixes)


class RateLimitFilter(Filter):
    """Cap records per logger per window, so one hot loop cannot drown the sink.

    Uses the injected clock, so the demo does not have to sleep to prove it works.
    """

    def __init__(
        self,
        max_per_window: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max = max_per_window
        self._window = window_seconds
        self._clock = clock
        self._buckets: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()
        self.suppressed = 0

    def allows(self, record: LogRecord) -> bool:
        now = self._clock()
        with self._lock:  # counters are shared across the emitting threads
            start, count = self._buckets.get(record.logger, (now, 0))
            if now - start >= self._window:
                start, count = now, 0
            if count >= self._max:
                self.suppressed += 1
                return False
            self._buckets[record.logger] = (start, count + 1)
            return True


# ---------------------------------------------------------------------------
# Handlers -- where a record goes
# ---------------------------------------------------------------------------


class Handler(ABC):
    """Base appender. `handle` owns policy (level, filters); `emit` owns delivery."""

    def __init__(self, level: Level = Level.TRACE, formatter: Formatter | None = None) -> None:
        self.level = level
        self.formatter = formatter or PatternFormatter()
        self._filters: list[Filter] = []
        self.errors = 0

    def add_filter(self, flt: Filter) -> Handler:
        self._filters.append(flt)
        return self

    def handle(self, record: LogRecord) -> bool:
        if record.level < self.level or not all(f.allows(record) for f in self._filters):
            return False
        try:
            self.emit(record)
        except Exception:  # a broken sink must never break the caller's request path
            self.errors += 1
            return False
        return True

    @abstractmethod
    def emit(self, record: LogRecord) -> None: ...

    def flush(self) -> None:
        """No-op for synchronous handlers; meaningful for buffered ones."""

    def close(self) -> None:
        self.flush()


class StreamHandler(Handler):
    """Writes formatted lines to any callable sink -- stdout, a socket, a test list."""

    def __init__(
        self,
        sink: Callable[[str], None] = print,
        level: Level = Level.TRACE,
        formatter: Formatter | None = None,
    ) -> None:
        super().__init__(level, formatter)
        self._sink = sink
        self._lock = threading.Lock()

    def emit(self, record: LogRecord) -> None:
        line = self.formatter.format(record)
        with self._lock:  # serialise writes so two threads cannot interleave one line
            self._sink(line)


class CollectingHandler(Handler):
    """Keeps records in memory. Useful in tests and as the tail buffer of a crash dump."""

    def __init__(self, level: Level = Level.TRACE, capacity: int | None = None) -> None:
        super().__init__(level)
        self.records: list[LogRecord] = []
        self._capacity = capacity
        self._lock = threading.Lock()

    def emit(self, record: LogRecord) -> None:
        with self._lock:
            self.records.append(record)
            if self._capacity is not None and len(self.records) > self._capacity:
                del self.records[0]

    def messages(self) -> list[str]:
        return [r.message for r in self.records]


_SHUTDOWN = object()


class AsyncHandler(Handler):
    """Decorator: hands records to a background worker so the caller never blocks on I/O.

    Bounded queue with an explicit drop policy. Dropping under pressure is a deliberate
    choice -- blocking the request thread to guarantee a log line is almost always wrong.
    """

    def __init__(
        self,
        delegate: Handler,
        capacity: int = 1024,
        batch_size: int = 16,
        autostart: bool = True,
    ) -> None:
        super().__init__(delegate.level, delegate.formatter)
        self.delegate = delegate
        self.dropped = 0
        self._queue: queue.Queue[object] = queue.Queue(maxsize=capacity)
        self._batch_size = batch_size
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()
        if autostart:
            self.start()

    def start(self) -> None:
        if self._worker is None:
            self._worker = threading.Thread(target=self._run, name="log-worker", daemon=True)
            self._worker.start()

    def emit(self, record: LogRecord) -> None:
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            with self._lock:
                self.dropped += 1

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is _SHUTDOWN:
                self._queue.task_done()
                return
            batch: list[LogRecord] = [item]  # type: ignore[list-item]
            while len(batch) < self._batch_size:
                try:
                    nxt = self._queue.get_nowait()
                except queue.Empty:
                    break
                if nxt is _SHUTDOWN:
                    self._drain(batch)
                    self._queue.task_done()
                    return
                batch.append(nxt)  # type: ignore[arg-type]
            self._drain(batch)

    def _drain(self, batch: Sequence[LogRecord]) -> None:
        for record in batch:
            self.delegate.handle(record)
            self._queue.task_done()

    def flush(self) -> None:
        """Block until the worker has drained everything queued so far."""
        self._queue.join()
        self.delegate.flush()

    def close(self) -> None:
        if self._worker is not None:
            self._queue.put(_SHUTDOWN)
            self._worker.join(timeout=1.0)
            self._worker = None
        self.delegate.close()


# ---------------------------------------------------------------------------
# Logger hierarchy
# ---------------------------------------------------------------------------

ROOT = ""


class Logger:
    """A node in the dotted-name tree. Level `None` means "inherit from my parent".

    Records travel up the chain: each ancestor's handlers get a chance, which is what makes a
    single root handler enough to capture the whole application.
    """

    def __init__(self, name: str, parent: Logger | None, manager: LoggerManager) -> None:
        self.name = name
        self.parent = parent
        self.level: Level | None = Level.INFO if parent is None else None
        self.additive = True
        self.handlers: list[Handler] = []
        self._manager = manager

    # -- configuration -------------------------------------------------------

    def set_level(self, level: Level | None) -> Logger:
        self.level = level
        return self

    def add_handler(self, handler: Handler) -> Logger:
        self.handlers.append(handler)
        return self

    @property
    def effective_level(self) -> Level:
        node: Logger | None = self
        while node is not None:
            if node.level is not None:
                return node.level
            node = node.parent
        return Level.INFO

    def is_enabled_for(self, level: Level) -> bool:
        return level >= self.effective_level

    # -- emission ------------------------------------------------------------

    def log(self, level: Level, message: str, **context: object) -> None:
        if not self.is_enabled_for(level):
            return  # cheap guard: no record is built for a suppressed call
        record = LogRecord(
            timestamp=self._manager.clock(),
            level=level,
            logger=self.name or "root",
            message=message,
            context=dict(context),
            thread=threading.current_thread().name,
        )
        self._dispatch(record)

    def _dispatch(self, record: LogRecord) -> None:
        node: Logger | None = self
        while node is not None:
            for handler in node.handlers:
                handler.handle(record)
            node = node.parent if node.additive else None

    def trace(self, message: str, **ctx: object) -> None:
        self.log(Level.TRACE, message, **ctx)

    def debug(self, message: str, **ctx: object) -> None:
        self.log(Level.DEBUG, message, **ctx)

    def info(self, message: str, **ctx: object) -> None:
        self.log(Level.INFO, message, **ctx)

    def warning(self, message: str, **ctx: object) -> None:
        self.log(Level.WARNING, message, **ctx)

    def error(self, message: str, **ctx: object) -> None:
        self.log(Level.ERROR, message, **ctx)

    def fatal(self, message: str, **ctx: object) -> None:
        self.log(Level.FATAL, message, **ctx)


class LoggerManager:
    """Interns loggers by name and materialises the ancestors implied by a dotted name.

    Asking for `app.db.pool` creates `app`, `app.db` and `app.db.pool` if they do not exist,
    so configuring `app` later affects children that were created first.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._lock = threading.RLock()
        self.root = Logger(ROOT, None, self)
        self._loggers: dict[str, Logger] = {ROOT: self.root}

    def get(self, name: str) -> Logger:
        with self._lock:  # two threads racing to create the same logger must get one object
            return self._get_locked(name)

    def _get_locked(self, name: str) -> Logger:
        existing = self._loggers.get(name)
        if existing is not None:
            return existing
        parent_name = name.rpartition(".")[0]
        parent = self._get_locked(parent_name) if name else self.root
        logger = Logger(name, parent, self)
        self._loggers[name] = logger
        return logger

    def names(self) -> list[str]:
        return sorted(n for n in self._loggers if n)

    def shutdown(self) -> None:
        """Flush and close every handler once, even if it is attached to several loggers."""
        seen: set[int] = set()
        for logger in list(self._loggers.values()):
            for handler in logger.handlers:
                if id(handler) not in seen:
                    seen.add(id(handler))
                    handler.close()


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class ManualClock:
    """Deterministic monotonic clock; every read advances by a fixed tick."""

    def __init__(self, start: float = 0.0, tick: float = 0.25) -> None:
        self.now = start
        self._tick = tick

    def __call__(self) -> float:
        self.now += self._tick
        return self.now


def demo() -> None:
    clock = ManualClock()
    manager = LoggerManager(clock=clock)
    console = StreamHandler(sink=lambda line: print("  " + line))
    manager.root.add_handler(console).set_level(Level.INFO)

    api = manager.get("app.api")
    db = manager.get("app.db.pool")
    print(f"loggers materialised: {manager.names()}")
    assert manager.names() == ["app", "app.api", "app.db", "app.db.pool"]

    print("\nroot at INFO -- children inherit")
    api.info("request accepted", path="/orders", status=200)
    db.debug("checked out connection", pool_size=8)
    assert api.effective_level is Level.INFO and db.effective_level is Level.INFO
    print("  (the db DEBUG line above was suppressed by the inherited level)")

    print("\nlower one subtree to DEBUG without touching its siblings")
    manager.get("app.db").set_level(Level.DEBUG)
    db.debug("checked out connection", pool_size=8)
    assert db.effective_level is Level.DEBUG and api.effective_level is Level.INFO

    print("\na second handler on a subtree, with its own level and formatter")
    audit = CollectingHandler(level=Level.WARNING)
    audit.formatter = JsonFormatter()
    manager.get("app.api").add_handler(audit)
    api.warning("slow response", path="/orders", ms=1400)
    api.error("upstream refused", path="/orders", upstream="billing")
    api.info("request accepted", path="/health", status=200)
    assert audit.messages() == ["slow response", "upstream refused"], audit.messages()
    print(f"  audit handler kept {len(audit.records)} of 3 records (WARNING and above)")
    print(f"  as JSON: {JsonFormatter().format(audit.records[0])}")

    print("\nfilters: a hot loop is rate limited, not muted")
    limiter = RateLimitFilter(max_per_window=3, window_seconds=10.0, clock=lambda: clock.now)
    noisy = CollectingHandler()
    noisy.add_filter(limiter).add_filter(NameFilter(("app.db",)))
    manager.get("app.db").add_handler(noisy).additive = False  # stop the console echo
    for i in range(10):
        db.warning("retrying query", attempt=i)
    api.warning("unrelated", path="/x")
    assert len(noisy.records) == 3 and limiter.suppressed == 7
    print(f"  {len(noisy.records)} kept, {limiter.suppressed} suppressed, api records excluded")

    print("\na handler that throws is isolated")

    class BrokenHandler(Handler):
        def emit(self, record: LogRecord) -> None:
            raise RuntimeError("disk full")

    broken = BrokenHandler()
    manager.get("app.api").add_handler(broken)
    api.error("still delivered elsewhere", path="/orders")
    assert broken.errors == 1 and audit.messages()[-1] == "still delivered elsewhere"
    print(f"  broken handler recorded {broken.errors} error; the audit handler still got the line")

    print("\nasync handler: producers never block on the sink")
    backing = CollectingHandler()
    async_handler = AsyncHandler(backing, capacity=256, batch_size=8)
    worker_log = manager.get("app.worker").add_handler(async_handler)
    worker_log.additive = False  # keep the demo output clean
    for i in range(200):
        worker_log.info("job finished", job=i)
    async_handler.flush()
    assert len(backing.records) == 200, len(backing.records)
    print(f"  200 records queued and drained; sink received {len(backing.records)}")

    print("\nbounded queue drops rather than blocking the caller")
    stalled = AsyncHandler(CollectingHandler(), capacity=5, autostart=False)
    for i in range(12):
        stalled.emit(LogRecord(clock(), Level.INFO, "app.worker", f"burst {i}"))
    assert stalled.dropped == 7, stalled.dropped
    print(f"  capacity 5, 12 offered, {stalled.dropped} dropped -- and no producer stalled")
    stalled.start()
    stalled.flush()

    manager.shutdown()
    print("\nall logging assertions passed")


if __name__ == "__main__":
    demo()
