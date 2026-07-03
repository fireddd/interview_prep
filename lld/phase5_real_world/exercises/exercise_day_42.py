"""
Phase 5, Problem 8: Logger Library
Key Patterns: Singleton, Strategy (sinks), Facade, Registry

Design a logger that:
- Accepts (level, namespace, content) from clients
- Enriches each message with a timestamp
- Routes to sinks based on level (a sink subscribes to one or more levels)
- Drops messages below a configured minimum level

============================================================================
QUIZ
============================================================================
Q1: The client calls log(level, namespace, content) but NOT which sink to use.
    How does the message reach the right destination?
    A) The client picks the file    B) The logger routes by level to the sinks
    subscribed to that level    C) Random    D) It always goes to stdout

Q2: Which pattern lets you add a DatabaseSink without changing the Logger?
    A) Singleton    B) Strategy (Sink is an interface; add a new implementation)
    C) Observer    D) Adapter

Q3: With min level = WARN, which of DEBUG/INFO/WARN/ERROR are emitted?
    A) All four    B) Only DEBUG    C) WARN and ERROR    D) None

Q4: Why is the Logger often a Singleton?
    A) To save memory    B) So the whole app shares one configured instance /
    routing table    C) It must be    D) To avoid imports

Answers: Q1-B, Q2-B, Q3-C, Q4-B

============================================================================
YOUR TASK
============================================================================
Implement the methods marked `# --- YOUR CODE HERE ---`:
  1) LogLevel comparison so levels can be ordered by severity
  2) Logger.log(level, namespace, content) -> filter by min level, enrich with a
     timestamp, and dispatch to every sink subscribed to `level`

Reference solution shown below each stub. `tests()` validates behaviour.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto


class LogLevel(Enum):
    DEBUG = auto()
    INFO = auto()
    WARN = auto()
    ERROR = auto()
    FATAL = auto()


@dataclass
class Message:
    content: str
    level: LogLevel
    namespace: str
    timestamp: datetime = field(default_factory=datetime.now)


class Sink(ABC):
    @abstractmethod
    def write(self, formatted: str, message: Message) -> None:
        raise NotImplementedError


class MemorySink(Sink):
    """Test sink: keeps formatted lines in a list instead of a file/console."""
    def __init__(self):
        self.lines: list = []

    def write(self, formatted: str, message: Message) -> None:
        self.lines.append(formatted)


# ============================================================================
# REFERENCE SOLUTION
# ============================================================================

def severity(level: LogLevel) -> int:
    """Rank a level by severity (DEBUG lowest, FATAL highest)."""
    # --- YOUR CODE HERE ---
    return level.value


class Logger:
    def __init__(self, min_level: LogLevel = LogLevel.INFO,
                 ts_format: str = "%Y-%m-%d %H:%M:%S"):
        self._min = min_level
        self._ts_format = ts_format
        self._routes: list = []   # list[(Sink, set[LogLevel])]

    def add_sink(self, sink: Sink, levels) -> None:
        self._routes.append((sink, set(levels)))

    def log(self, level: LogLevel, namespace: str, content: str) -> None:
        """Filter below min level, enrich with timestamp, dispatch by level."""
        # --- YOUR CODE HERE ---
        if severity(level) < severity(self._min):
            return
        message = Message(content=content, level=level, namespace=namespace)
        ts = message.timestamp.strftime(self._ts_format)
        formatted = f"{ts} [{level.name}] [{namespace}] {content}"
        for sink, levels in self._routes:
            if level in levels:
                sink.write(formatted, message)


# ============================================================================
# TESTS
# ============================================================================

def tests() -> None:
    assert severity(LogLevel.DEBUG) < severity(LogLevel.INFO) < severity(LogLevel.FATAL)

    all_sink = MemorySink()
    err_sink = MemorySink()

    logger = Logger(min_level=LogLevel.INFO)
    logger.add_sink(all_sink, [LogLevel.INFO, LogLevel.WARN, LogLevel.ERROR, LogLevel.FATAL])
    logger.add_sink(err_sink, [LogLevel.ERROR, LogLevel.FATAL])

    logger.log(LogLevel.DEBUG, "app", "debug msg")   # dropped (below INFO)
    logger.log(LogLevel.INFO, "app", "started")
    logger.log(LogLevel.WARN, "cfg", "missing key")
    logger.log(LogLevel.ERROR, "db", "timeout")

    # all_sink saw INFO, WARN, ERROR (not DEBUG).
    assert len(all_sink.lines) == 3
    assert "DEBUG" not in "".join(all_sink.lines)
    assert "[INFO] [app] started" in all_sink.lines[0]

    # err_sink only saw ERROR.
    assert len(err_sink.lines) == 1
    assert "[ERROR] [db] timeout" in err_sink.lines[0]

    print("All tests passed.")


if __name__ == "__main__":
    print("=== Exercise: Logger Library ===\n")
    tests()
