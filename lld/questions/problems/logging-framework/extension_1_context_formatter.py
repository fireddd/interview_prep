"""Extension 1 -- a redacting formatter and a level-range filter, both behind existing seams.

What this adds
--------------
* ``RedactingFormatter``: a Formatter decorator that wraps any other Formatter and masks
  values of sensitive context keys (and any substring matching a secret literal) before the
  line reaches a sink. Redaction belongs in the formatter, not at the call site: the call
  site should be free to attach ``token=...`` as structured context, and the sink policy
  decides what is safe to write.
* ``LevelRangeFilter``: accept only records whose level falls in ``[low, high]``. The base
  Handler already has a floor (``handler.level``); a ceiling is what lets you route
  INFO-and-below to a cheap sink while ERROR goes somewhere expensive.

Client-contract delta
---------------------
None. ``Formatter.format`` and ``Filter.allows`` are unchanged, and both classes are
constructed and attached through the existing ``handler.formatter = ...`` /
``handler.add_filter(...)`` seams. Nothing in solution.py is touched. A record that a
handler would have emitted still gets emitted, byte-identical, unless a key is configured
as sensitive or the level ceiling excludes it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    CollectingHandler,
    Filter,
    Formatter,
    JsonFormatter,
    Level,
    LoggerManager,
    LogRecord,
    ManualClock,
    PatternFormatter,
    StreamHandler,
)


@dataclass(frozen=True, slots=True)
class RedactingFormatter(Formatter):
    """Wrap a Formatter; mask sensitive context values and known secret literals.

    Two independent mechanisms, because leaks arrive two ways:
      * ``keys``   -- structured context keys whose value is always masked.
      * ``secrets`` -- literal strings (an API key read from config) masked wherever they
        appear in the rendered line, including inside a free-text message.
    """

    inner: Formatter = field(default_factory=PatternFormatter)
    keys: frozenset[str] = frozenset()
    secrets: tuple[str, ...] = ()
    mask: str = "***"

    def format(self, record: LogRecord) -> str:
        if self.keys and record.context:
            scrubbed = {
                k: (self.mask if k in self.keys else v) for k, v in record.context.items()
            }
            # LogRecord is frozen, so rebuild rather than mutate: the original record is
            # still intact for every other handler downstream of this one.
            record = LogRecord(
                timestamp=record.timestamp,
                level=record.level,
                logger=record.logger,
                message=record.message,
                context=scrubbed,
                thread=record.thread,
            )
        line = self.inner.format(record)
        for secret in self.secrets:
            if secret:
                line = line.replace(secret, self.mask)
        return line


@dataclass(frozen=True, slots=True)
class LevelRangeFilter(Filter):
    """Accept records with ``low <= record.level <= high`` (both inclusive)."""

    low: Level
    high: Level

    def allows(self, record: LogRecord) -> bool:
        return self.low <= record.level <= self.high


def main() -> None:
    clock = ManualClock(tick=1.0)
    manager = LoggerManager(clock=clock)

    lines: list[str] = []
    console = StreamHandler(sink=lines.append)
    console.formatter = RedactingFormatter(
        inner=PatternFormatter("{level} {logger} {message}{context}"),
        keys=frozenset({"token", "password"}),
        secrets=("sk-live-9931",),
    )
    manager.root.add_handler(console)

    api = manager.get("app.api")
    api.info("login ok", user="ada", token="t-abc-123")
    assert lines == ["INFO app.api login ok token=*** user=ada"], lines

    # the secret literal is masked even when it is baked into the message text
    api.warning("upstream rejected key sk-live-9931 twice")
    assert lines[1] == "WARNING app.api upstream rejected key *** twice", lines[1]

    # the underlying record is untouched: a second handler sees the real value
    audit = CollectingHandler()
    api.add_handler(audit)
    api.error("charge failed", token="t-abc-123", amount=17)
    assert audit.records[0].context["token"] == "t-abc-123"
    assert lines[2] == "ERROR app.api charge failed amount=17 token=***", lines[2]

    # redaction composes with JsonFormatter -- it is a decorator, not a subclass
    json_view = RedactingFormatter(inner=JsonFormatter(), keys=frozenset({"token"}))
    rendered = json_view.format(audit.records[0])
    assert rendered == (
        '{"amount": 17, "level": "ERROR", "logger": "app.api", '
        '"message": "charge failed", "token": "***", "ts": 3.0}'
    ), rendered

    # LevelRangeFilter: a ceiling the base Handler does not offer
    routine = CollectingHandler()
    routine.add_filter(LevelRangeFilter(Level.DEBUG, Level.WARNING))
    pager = CollectingHandler(level=Level.ERROR)
    worker = manager.get("app.worker")
    worker.additive = False
    worker.set_level(Level.TRACE).add_handler(routine).add_handler(pager)

    worker.trace("too fine")
    worker.debug("cache miss")
    worker.info("job started")
    worker.warning("retrying")
    worker.error("job failed")
    worker.fatal("worker lost")

    assert routine.messages() == ["cache miss", "job started", "retrying"], routine.messages()
    assert pager.messages() == ["job failed", "worker lost"], pager.messages()
    # exactly one of the two sinks claimed each record above TRACE; TRACE went nowhere
    assert len(routine.records) + len(pager.records) == 5

    manager.shutdown()
    print("extension 1 ok")


if __name__ == "__main__":
    main()
