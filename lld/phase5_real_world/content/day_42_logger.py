"""
=============================================================================
PROBLEM 8: Logger Library — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Client/application uses the logger library to log messages to a sink
  - Message: content (string), level, destination (sink), namespace (identifies part of app)
  - Sink: destination for messages (e.g. text file, database, console)
  - Sink is tied to one or more message levels; multiple levels can share the same sink
  - Logger library: accepts messages, routes to appropriate sinks
  - Message levels: DEBUG, INFO, WARN, ERROR, FATAL
  - Logger enriches message with current timestamp when directing to sink
  - Configuration required during setup
  - When sending: specify content, level, namespace only (sink not mentioned; routing by level)

Configuration (sample):
  - Time format (e.g. dd-mm-yyyy hh-mm-ss)
  - Logging level (min level to accept)
  - Sink type and sink-specific details (e.g. file_location for FILE sink)

Sample Config (text file as sink):
  ts_format: dd-mm-yyyy hh-mm-ss
  log_level: INFO
  sink_type: FILE
  file_location: /var/log/app/info.log

=============================================================================
KEY CLASSES
=============================================================================

  Logger          → Facade: configure(config), log(level, namespace, content)
  LogLevel        → Enum: DEBUG, INFO, WARN, ERROR, FATAL
  Message         → content, level, namespace, timestamp (enriched by logger)
  Sink (ABC)      → write(formatted_message)
  FileSink        → writes to file
  ConsoleSink     → writes to stdout/stderr
  LoggerConfig    → ts_format, log_level, list of SinkConfig
  SinkConfig      → sink_type, levels, file_location / other sink-specific params
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from pathlib import Path
from typing import Any, Optional, Type
import sys


class LogLevel(Enum):
    """Message levels. Higher ordinal = more severe."""
    DEBUG = auto()
    INFO = auto()
    WARN = auto()
    ERROR = auto()
    FATAL = auto()

    def __ge__(self, other: "LogLevel") -> bool:
        if not isinstance(other, LogLevel):
            return NotImplemented
        return self.value >= other.value


@dataclass
class Message:
    """Log message: content, level, namespace; timestamp added by logger."""
    content: str
    level: LogLevel
    namespace: str
    timestamp: datetime = field(default_factory=datetime.now)


class Sink(ABC):
    """Destination for log messages. Tied to one or more levels (configured externally).

    WHY DO WE NEED THIS?
    Where a log line ends up is chosen at CONFIG time, not compile time — console
    while developing, a file in production, a database for audit, syslog/HTTP
    later. The logging core must not import file or DB machinery just to route a
    message, and one level may fan out to several destinations at once. This
    single write() contract is the seam that makes both true: the router simply
    hands the line to whichever sinks the config bound to that level, and a new
    destination is a new subclass with ZERO changes to routing or formatting.
    Note it receives BOTH the formatted string and the original Message — text
    sinks write the line, structured sinks (DB) read the fields. ConsoleSink and
    FileSink below are just the first two implementations.
    """

    @abstractmethod
    def write(self, formatted: str, message: Message) -> None:
        """Write the formatted log line. May use message for structured data."""
        pass


class ConsoleSink(Sink):
    """Writes to stderr (or stdout). Options: stream."""
    def __init__(self, stream=None, **kwargs: Any):
        self._stream = stream or kwargs.get("stream") or sys.stderr

    def write(self, formatted: str, message: Message) -> None:
        print(formatted, file=self._stream, flush=True)


class FileSink(Sink):
    """Writes to a file. Opens on first write. Options: file_location (required)."""
    def __init__(self, file_location: str = "", **kwargs: Any):
        loc = file_location or kwargs.get("file_location")
        if not loc:
            raise ValueError("FILE sink requires options['file_location']")
        self._path = Path(loc)
        self._file = None

    def _ensure_open(self):
        if self._file is None or self._file.closed:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(self._path, "a", encoding="utf-8")

    def write(self, formatted: str, message: Message) -> None:
        self._ensure_open()
        self._file.write(formatted + "\n")
        self._file.flush()

    def close(self):
        if self._file and not self._file.closed:
            self._file.close()


@dataclass
class SinkConfig:
    """
    Per-sink configuration. Stays fixed when you add new sink types.
    - sink_type: which sink (FILE, CONSOLE, DATABASE, ...)
    - levels: which log levels this sink accepts (problem: "one or more" per sink).
      To have one level per sink, use a single-element list and route accordingly.
    - options: all sink-specific params (file_location, stream, host, port, ...).
    """
    sink_type: str
    levels: list[LogLevel]
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class LoggerConfig:
    """Global logger configuration."""
    ts_format: str = "%d-%m-%Y %H-%M-%S"
    log_level: LogLevel = LogLevel.INFO  # minimum level to process
    sinks: list[SinkConfig] = field(default_factory=list)


class Logger:
    """
    Logger library: accepts messages from clients, enriches with timestamp,
    routes to sinks based on level. Configure once at setup.
    Singleton: one Logger instance per process (get_instance()).

    TRADE-OFF — global singleton state is HARD TO TEST (name this, don't hide
    it). The single cached instance lives in the class attribute `_instance`
    and PERSISTS across everything in the process, including across tests. That
    convenience has real costs:
      - No isolation between tests: test A calls configure() and mutates the
        shared logger; test B inherits that config (and its file sinks). Tests
        leak into each other and pass/fail depending on ORDER.
      - No clean reset: because __init__ self-guards with _initialized (see the
        gotcha below), you can't just do `Logger()` to get a fresh one — you
        must reach in and reset the class internals (Logger._instance = None)
        between tests, which is exactly the kind of global-state poking that
        makes suites brittle.
      - No injection: code that calls Logger.get_instance() deep inside can't be
        handed a fake/spy logger; you can't easily assert "this function logged
        an ERROR" without capturing global sinks.
      The testable alternative is dependency injection: construct a Logger
      normally and PASS it to the components that need it (or a module-level
      default that tests can swap). Singleton buys one-line global access at the
      cost of the seams that make unit testing clean — a deliberate trade, not a
      free win.
    """
    _instance: Optional["Logger"] = None

    def __new__(cls) -> "Logger":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        # GOTCHA — the Singleton double-__init__ trap (this guard is the fix).
        # Intuition says "__new__ returns the cached instance, so __init__ won't
        # re-run." WRONG. Python's object construction is TWO steps on EVERY
        # `Logger()` call: it calls __new__ to GET an instance, then ALWAYS
        # calls __init__ on whatever __new__ returned — it does not check
        # whether that object is brand new. So the 2nd, 3rd, ... `Logger()` each
        # hand back the same cached object but then run __init__ on it AGAIN,
        # wiping self._config / self._sinks back to empty and silently
        # de-configuring an already-configured logger.
        # The `_initialized` flag is the standard defense: __new__ stamps it
        # False on the real object the first time; the first __init__ does the
        # setup and flips it True; every later __init__ sees True and bails out
        # BEFORE clobbering state. (Set in __new__, not here, so it exists on
        # the very first __init__ call — hence the getattr default too.)
        if getattr(self, "_initialized", False):
            return
        self._initialized = True
        self._config = None
        self._sinks = []  # list[tuple[Sink, set[LogLevel]]]: (sink, levels it accepts)

    @classmethod
    def get_instance(cls) -> "Logger":
        """Return the single Logger instance (singleton)."""
        return cls()

    def configure(self, config: LoggerConfig) -> None:
        """Setup: build sinks from config and store format / min level."""
        self._config = config
        self._sinks.clear()
        for sc in config.sinks:
            sink = self._create_sink(sc)
            self._sinks.append((sink, set(sc.levels)))

    def _create_sink(self, sc: SinkConfig) -> Sink:
        return _SINK_REGISTRY.create(sc.sink_type, sc.options)

    def log(self, level: LogLevel, namespace: str, content: str) -> None:
        """
        Send a message: content, level, namespace. Sink is not specified;
        routing is by level (and config). Timestamp added here.
        """
        if self._config is None:
            raise RuntimeError("Logger not configured. Call configure() first.")
        # Drop messages below configured log_level (e.g. INFO => DEBUG is not logged)
        if level.value < self._config.log_level.value:
            return
        message = Message(content=content, level=level, namespace=namespace)
        ts_str = message.timestamp.strftime(self._config.ts_format)
        formatted = f"{ts_str} [{level.name}] [{namespace}] {content}"
        for sink, levels in self._sinks:
            if level in levels:
                try:
                    sink.write(formatted, message)
                except Exception:
                    pass  # optionally log to fallback or re-raise


# ---------------------------------------------------------------------------
# Sink registry: sink_type -> Sink class. Create with SinkClass(**options).
# ---------------------------------------------------------------------------

class SinkRegistry:
    """Maps sink_type to a Sink class. Register the class; create() calls it with **options."""
    def __init__(self):
        self._sink_classes: dict[str, Type[Sink]] = {}

    def register(self, sink_type: str, sink_class: Type[Sink]) -> None:
        self._sink_classes[sink_type.upper()] = sink_class

    def create(self, sink_type: str, options: dict[str, Any]) -> Sink:
        key = sink_type.upper()
        if key not in self._sink_classes:
            raise ValueError(f"Unknown sink_type: {sink_type}. Registered: {list(self._sink_classes)}")
        return self._sink_classes[key](**options)


_SINK_REGISTRY = SinkRegistry()
_SINK_REGISTRY.register("FILE", FileSink)
_SINK_REGISTRY.register("CONSOLE", ConsoleSink)


# ---------------------------------------------------------------------------
# Config from dict (e.g. YAML-loaded). Sample: single file sink.
# ---------------------------------------------------------------------------

def _levels_from_min(min_level: LogLevel) -> list[LogLevel]:
    """All levels at or above min_level (e.g. INFO -> INFO, WARN, ERROR, FATAL)."""
    return [lev for lev in LogLevel if lev.value >= min_level.value]


# Keys that are global or sink-type/levels, not sink-specific options
_GLOBAL_KEYS = {"ts_format", "log_level", "sink_type", "levels"}


def config_from_dict(d: dict) -> LoggerConfig:
    """
    Build LoggerConfig from a dict (e.g. from YAML).
    Single sink: flat keys. Global: ts_format, log_level. Sink: sink_type, levels.
    Everything else (file_location, stream, host, port, ...) goes into options.
    If 'levels' is omitted, sink accepts log_level and above.
    """
    ts_format = d.get("ts_format", "%d-%m-%Y %H-%M-%S")
    log_level_name = d.get("log_level", "INFO").upper()
    log_level = LogLevel[log_level_name]
    sinks: list[SinkConfig] = []
    if "sink_type" in d:
        raw = d.get("levels")
        if raw is None:
            levels = _levels_from_min(log_level)
        elif isinstance(raw, str):
            levels = _levels_from_min(LogLevel[raw.upper()])
        else:
            levels = [LogLevel[s.upper()] for s in raw]
        options = {k: v for k, v in d.items() if k not in _GLOBAL_KEYS}
        sinks.append(SinkConfig(sink_type=d["sink_type"], levels=levels, options=options))
    return LoggerConfig(ts_format=ts_format, log_level=log_level, sinks=sinks)


"""
=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Singleton → One Logger instance per process (Logger.get_instance() or Logger())
  Strategy  → Different Sink implementations (File, Console)
  Facade    → Logger is single entry for clients
  Builder   → LoggerConfig / config_from_dict for setup
  Registry  → SinkRegistry for sink types

=============================================================================
EXTENSIONS
=============================================================================
  - DatabaseSink, SyslogSink
  - Async writing
  - Namespace-based filtering
  - Multiple sinks per level from config (list of sink configs)
"""

if __name__ == "__main__":
    print("=== Logger Library Demo ===\n", flush=True)

    # Sample Config 1: text file as sink (sample from problem statement)
    sample_config = {
        "ts_format": "dd-mm-yyyy hh-mm-ss",  # example format; we use strftime: %d-%m-%Y %H-%M-%S
        "log_level": "INFO",
        "sink_type": "FILE",
        "file_location": "/var/log/app/info.log",
    }
    # Use a local path for demo so we don't require /var/log
    import os
    sample_config["file_location"] = os.path.join(os.path.dirname(__file__), "demo_app_info.log")
    sample_config["ts_format"] = "%d-%m-%Y %H-%M-%S"

    config = config_from_dict(sample_config)
    config.sinks.append(SinkConfig(sink_type="CONSOLE", levels=[LogLevel.INFO, LogLevel.WARN, LogLevel.ERROR], options={}))

    logger = Logger.get_instance()
    logger.configure(config)
    assert Logger() is logger, "Singleton: Logger() returns same instance"

    logger.log(LogLevel.DEBUG, "app.startup", "This is debug (filtered when min level is INFO)")
    logger.log(LogLevel.INFO, "app.startup", "Application started")
    logger.log(LogLevel.WARN, "app.config", "Missing key 'theme', using default")
    logger.log(LogLevel.ERROR, "app.db", "Connection timeout")

    print("\n  (File sink wrote to demo_app_info.log in this directory)")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Singleton: one logger per process, and the
#   testability caveats of global state
#   https://refactoring.guru/design-patterns/singleton
# - Refactoring.Guru -- Strategy: pluggable sinks (file, console)
#   https://refactoring.guru/design-patterns/strategy
# - Python docs -- logging: levels, handlers, and formatters as the
#   real-world reference design
#   https://docs.python.org/3/library/logging.html
# =============================================================================
