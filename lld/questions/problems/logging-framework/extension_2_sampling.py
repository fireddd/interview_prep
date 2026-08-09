"""Extension 2 -- deterministic sampling with drop accounting that reaches the sink.

What this adds
--------------
* ``SamplingFilter``: keep 1 record in N per (logger, message) key, with a severity escape
  hatch so anything at ERROR or above is never sampled away. Deterministic by construction
  -- a per-key counter, not a random draw -- so a test can assert exact numbers.
* ``SummarizingHandler``: a Handler decorator that owns a sampler and periodically emits a
  synthetic ``"records suppressed by sampling"`` record into its delegate, carrying the
  per-key drop counts. Dropping records is the point; silently dropping them is not. A
  sampled log stream is only trustworthy if the reader can tell 1 line meant 50 events.
* ``take_drops()``: an atomic read-and-reset of the drop ledger, so a summary can never
  double-count and never lose a drop that arrived mid-read.

Client-contract delta
---------------------
Additive but non-trivial. ``SummarizingHandler`` is a ``Handler``, so it attaches with the
existing ``logger.add_handler(...)`` and nests inside ``AsyncHandler`` unchanged. Three new
obligations for the client:

1. The sink now receives records the client never logged. Synthetic summaries carry
   ``synthetic=True`` in their context so a downstream pipeline can tell them apart, and
   their ``logger`` name is the ``SummarizingHandler``'s configured reporter name.
2. Summaries are time-driven off the injected clock, so their arrival is tied to logging
   traffic, not to wall time; a stream that goes quiet emits its last summary on
   ``flush()``/``close()``. ``LoggerManager.shutdown()`` already calls ``close()``, so the
   default path loses nothing.
3. A ``SamplingFilter`` instance must not be shared across handlers on the same logger
   chain. Each handler in the chain calls the filter for the same record, so a shared
   sampler would count one event twice and desynchronise every key's phase. One sampler per
   handler; ``SummarizingHandler`` owns its sampler privately to make that the default.
"""

from __future__ import annotations

import threading
from typing import Callable, Hashable

from solution import (
    AsyncHandler,
    CollectingHandler,
    Filter,
    Handler,
    Level,
    LoggerManager,
    LogRecord,
)


class StepClock:
    """A clock the test drives explicitly. Reading it does not advance it."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def __call__(self) -> float:
        return self.now


class SamplingFilter(Filter):
    """Keep 1 in ``one_in`` records per key; never sample away high severities.

    The counter is per key so a chatty message cannot steal the budget of a rare one, and
    the first occurrence of any key is always kept -- the interesting event is usually the
    first, and a sample that hides it is worse than no sampling.
    """

    def __init__(
        self,
        one_in: int,
        always_from: Level = Level.ERROR,
        key: Callable[[LogRecord], Hashable] = lambda r: (r.logger, r.message),
    ) -> None:
        if one_in < 1:
            raise ValueError("one_in must be >= 1")
        self._one_in = one_in
        self._always_from = always_from
        self._key = key
        self._lock = threading.Lock()
        self._seen: dict[Hashable, int] = {}
        self._drops: dict[Hashable, int] = {}
        self.offered = 0
        self.kept = 0
        self.dropped = 0

    def allows(self, record: LogRecord) -> bool:
        k = self._key(record)
        with self._lock:
            self.offered += 1
            if record.level >= self._always_from:
                self.kept += 1
                return True
            n = self._seen.get(k, 0)
            self._seen[k] = n + 1
            if n % self._one_in == 0:
                self.kept += 1
                return True
            self._drops[k] = self._drops.get(k, 0) + 1
            self.dropped += 1
            return False

    def take_drops(self) -> dict[Hashable, int]:
        """Atomically read and reset the per-key drop ledger."""
        with self._lock:
            taken, self._drops = self._drops, {}
            return taken

    def pending_drops(self) -> int:
        with self._lock:
            return sum(self._drops.values())


class SummarizingHandler(Handler):
    """Sample records into a delegate, and report the drops the delegate never saw.

    The summary is delivered by calling ``delegate.handle`` directly rather than by logging
    through a ``Logger``. Going back through the tree would re-enter this handler (and every
    other handler on the chain), so a summary could be sampled away, duplicated, or -- if
    the sampler dropped it -- recorded as a drop that then needs its own summary. Bypassing
    the tree makes the summary path finite and unconditional.
    """

    def __init__(
        self,
        delegate: Handler,
        sampler: SamplingFilter,
        clock: Callable[[], float],
        window_seconds: float = 1.0,
        reporter: str = "logging.sampler",
    ) -> None:
        super().__init__(delegate.level, delegate.formatter)
        self.delegate = delegate
        self.sampler = sampler
        self._clock = clock
        self._window = window_seconds
        self._reporter = reporter
        self._lock = threading.Lock()
        self._window_start = clock()
        self._in_summary = False
        self.summaries = 0

    def emit(self, record: LogRecord) -> None:
        if self.sampler.allows(record):
            self.delegate.handle(record)
        self._maybe_summarize(force=False)

    def flush(self) -> None:
        self._maybe_summarize(force=True)
        self.delegate.flush()

    def close(self) -> None:
        self.flush()
        self.delegate.close()

    def _maybe_summarize(self, force: bool) -> None:
        with self._lock:
            if self._in_summary:
                return  # re-entrancy guard: a summary never triggers a summary
            now = self._clock()
            if not force and now - self._window_start < self._window:
                return
            self._in_summary = True
            self._window_start = now
        try:
            drops = self.sampler.take_drops()
            if not drops:
                return
            total = sum(drops.values())
            detail = ",".join(f"{k[1]}={v}" for k, v in sorted(drops.items(), key=repr))
            self.summaries += 1
            self.delegate.handle(
                LogRecord(
                    timestamp=self._clock(),
                    level=Level.WARNING,
                    logger=self._reporter,
                    message="records suppressed by sampling",
                    context={"suppressed": total, "detail": detail, "synthetic": True},
                )
            )
        finally:
            with self._lock:
                self._in_summary = False


def main() -> None:
    clock = StepClock()
    manager = LoggerManager(clock=clock)

    sink = CollectingHandler()
    sampler = SamplingFilter(one_in=5)
    summarizing = SummarizingHandler(sink, sampler, clock=clock, window_seconds=10.0)
    worker = manager.get("app.worker")
    worker.additive = False
    worker.add_handler(summarizing)

    for i in range(12):
        worker.info("poll tick", n=i)
    assert sampler.offered == 12 and sampler.kept == 3 and sampler.dropped == 9
    assert sink.messages() == ["poll tick"] * 3, sink.messages()
    assert [r.context["n"] for r in sink.records] == [0, 5, 10]

    # a second key gets its own budget: the rare message is not starved by the chatty one
    worker.info("cache rebuilt", size=4)
    assert sink.messages()[-1] == "cache rebuilt"
    assert sampler.kept == 4 and sampler.dropped == 9

    # severity escape hatch: errors are never sampled away
    for i in range(4):
        worker.error("upstream refused", attempt=i)
    assert sink.messages()[-4:] == ["upstream refused"] * 4
    assert sampler.kept == 8 and sampler.dropped == 9
    assert sampler.offered == sampler.kept + sampler.dropped == 17

    # nothing has crossed the window yet, so no summary has been emitted
    assert summarizing.summaries == 0 and sampler.pending_drops() == 9

    # cross the window: the next record pays for the report (it is itself sampled away,
    # which is exactly why the summary cannot be piggy-backed onto a kept record only)
    clock.advance(10.0)
    worker.info("poll tick", n=99)
    summary = sink.records[-1]
    assert summarizing.summaries == 1, summarizing.summaries
    assert summary.logger == "logging.sampler"
    assert summary.message == "records suppressed by sampling"
    assert summary.context["suppressed"] == 10, summary.context
    assert summary.context["detail"] == "poll tick=10", summary.context
    assert summary.context["synthetic"] is True
    assert summary.level is Level.WARNING
    # the ledger was reset, not re-read: a second window reports only new drops
    assert sampler.pending_drops() == 0

    # the summary itself was never offered to the sampler -- no recursion, no double count
    assert sampler.offered == 18 and sampler.kept + sampler.dropped == 18
    assert sampler.kept == 8 and sampler.dropped == 10

    # conservation so far: every offered record is kept, reported, or still pending
    reported = sum(
        int(r.context["suppressed"]) for r in sink.records if r.context.get("synthetic")
    )
    real = [r for r in sink.records if not r.context.get("synthetic")]
    assert len(real) == sampler.kept == 8, (len(real), sampler.kept)
    assert reported + sampler.pending_drops() == sampler.dropped == 10

    # flush forces the tail out even though the window has not elapsed
    for i in range(3):
        worker.info("poll tick", n=200 + i)  # keys 13, 14, 15 -> only 15 survives
    assert sampler.kept == 9 and sampler.pending_drops() == 2
    summarizing.flush()
    assert summarizing.summaries == 2
    assert sink.records[-1].context["suppressed"] == 2
    assert sampler.pending_drops() == 0
    # flushing again with an empty ledger emits nothing: no summary spam on a quiet stream
    summarizing.flush()
    assert summarizing.summaries == 2

    # composition: the whole thing nests inside the async decorator untouched
    async_sink = CollectingHandler()
    async_sampler = SamplingFilter(one_in=4)
    async_summary = SummarizingHandler(
        async_sink, async_sampler, clock=clock, window_seconds=1000.0
    )
    batched = AsyncHandler(async_summary, capacity=256, batch_size=8)
    bg = manager.get("app.batch")
    bg.additive = False
    bg.add_handler(batched)
    for i in range(20):
        bg.info("row written", row=i)
    batched.flush()  # drains the queue, then flushes the summarizer beneath it
    assert async_sampler.offered == 20 and async_sampler.kept == 5
    assert len(async_sink.records) == 6, len(async_sink.records)
    assert async_sink.records[-1].context["suppressed"] == 15
    batched.close()

    manager.shutdown()
    print("extension 2 ok")


if __name__ == "__main__":
    main()
