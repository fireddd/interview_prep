"""Extension 3 -- a logger that stays bounded when the sink is down, and proves it.

What this adds
--------------
``FailsafeHandler``: a Handler decorator for the failure path. It replaces "deliver every
record, block until you have" with an explicit, weaker, testable promise:

    1. ``emit`` returns in O(1) with no I/O, no formatting and no unbounded allocation --
       the caller's latency does not depend on the sink's health.
    2. Nothing raises out of the handler, ever.
    3. Memory is bounded: a fixed-capacity buffer that sheds the *oldest* records first,
       plus a fixed-size tail of the most recent records for the post-mortem.
    4. Everything not delivered is counted, by category, and the counters obey a
       conservation law you can assert on: ``accepted == delivered + rejected + shed +
       overflowed + pending``.
    5. Every blocking operation -- flush, close, even the delegate's own close -- takes a
       deadline and returns a report instead of hanging.

Client-contract delta
---------------------
This is where the base contract is renegotiated rather than extended.

* ``Handler.flush()`` in solution.py means "block until everything queued is drained"
  (``AsyncHandler.flush`` is literally ``queue.join()``). ``FailsafeHandler.flush()`` means
  "spend at most ``flush_deadline`` seconds trying, then return". Completeness is traded for
  boundedness. Callers that need the count use ``drain(deadline)``, which returns a
  ``DrainReport``.
* ``FailsafeHandler.flush()`` deliberately does **not** call ``delegate.flush()``. A
  delegate flush is exactly the unbounded operation this handler exists to contain.
  ``close()`` still closes the delegate, but on a quarantined daemon thread that it is
  willing to abandon after ``close_deadline``; ``delegate_close_timed_out`` records that it
  happened. ``LoggerManager.shutdown()`` keeps working unchanged and can no longer wedge.
* There is no shutdown sentinel in the record channel. Control (stop, wake, idle) travels on
  ``threading.Event``s; records travel on a deque; progress is measured with monotone
  counters instead of ``Queue.task_done``. That is the direct fix for the accounting bug the
  base ``AsyncHandler`` invites -- see ``_show_the_wedge`` below, which reproduces the
  forever-hanging ``flush()``.
* New failure mode surfaced to the client: after ``failure_threshold`` consecutive sink
  errors the circuit opens for ``cool_off`` seconds (injected clock) and records are shed
  without touching the sink at all. During that window the sink is *guaranteed* to receive
  nothing. That is a feature -- an unavailable sink should not be re-probed once per log
  line while an incident is in progress -- but it means "the line is missing" no longer
  implies "the sink lost it"; check ``shed`` and ``tail()``.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from solution import (
    AsyncHandler,
    CollectingHandler,
    Handler,
    Level,
    LoggerManager,
    LogRecord,
    ManualClock,
)


@dataclass(frozen=True, slots=True)
class DrainReport:
    """What a bounded drain achieved. Returned instead of blocking until it is all true."""

    delivered: int
    pending: int
    timed_out: bool


class FailsafeHandler(Handler):
    """Bounded-latency, bounded-memory, never-raising decorator around any Handler."""

    def __init__(
        self,
        delegate: Handler,
        capacity: int = 256,
        tail_size: int = 8,
        failure_threshold: int = 3,
        cool_off: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
        batch_size: int = 16,
        flush_deadline: float = 0.25,
        close_deadline: float = 0.25,
        autostart: bool = True,
    ) -> None:
        super().__init__(delegate.level, delegate.formatter)
        self.delegate = delegate
        self._capacity = capacity
        self._batch_size = batch_size
        self._threshold = failure_threshold
        self._cool_off = cool_off
        self._clock = clock
        self.flush_deadline = flush_deadline
        self.close_deadline = close_deadline

        self._buf: deque[LogRecord] = deque()
        self._tail: deque[LogRecord] = deque(maxlen=tail_size)
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        self._stopping = threading.Event()
        self._worker: threading.Thread | None = None

        self._failures = 0
        self._open_until = 0.0

        self.accepted = 0
        self.delivered = 0
        self.rejected = 0  # handed to the sink, the sink errored
        self.shed = 0  # never offered: the circuit was open
        self.overflowed = 0  # evicted from a full buffer
        self.trips = 0
        self.delegate_close_timed_out = False

        if autostart:
            self.start()

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        if self._worker is None:
            self._stopping.clear()
            self._worker = threading.Thread(target=self._run, name="failsafe-log", daemon=True)
            self._worker.start()

    def stop(self, deadline: float | None = None) -> DrainReport:
        """Drain what we can inside the deadline, stop the worker, close the delegate."""
        budget = self.close_deadline if deadline is None else deadline
        report = self.drain(budget)
        self._stopping.set()
        self._wake.set()
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.join(timeout=budget)
        closer = threading.Thread(target=self._close_delegate, name="failsafe-close", daemon=True)
        closer.start()
        closer.join(timeout=budget)
        # The delegate is arbitrary code; it may block forever. We abandon the thread rather
        # than hold the process hostage, and we say so out loud in a counter.
        self.delegate_close_timed_out = closer.is_alive()
        return report

    def close(self) -> None:
        """Base-contract close: bounded, never raises. LoggerManager.shutdown() calls this."""
        self.stop()

    def _close_delegate(self) -> None:
        try:
            self.delegate.close()
        except Exception:
            self.errors += 1

    # -- producer side (must stay O(1)) --------------------------------------

    def emit(self, record: LogRecord) -> None:
        with self._lock:
            self.accepted += 1
            if len(self._buf) >= self._capacity:
                # Shed the oldest: during an incident the newest lines are the ones that
                # explain it, and the oldest have usually already been delivered elsewhere.
                self._buf.popleft()
                self.overflowed += 1
            self._buf.append(record)
            self._idle.clear()
        self._wake.set()

    # -- consumer side -------------------------------------------------------

    def _run(self) -> None:
        while True:
            batch = self._take()
            if batch:
                self._deliver(batch)
                continue
            self._idle.set()
            if self._stopping.is_set():
                return
            self._wake.wait(0.005)
            self._wake.clear()

    def _take(self) -> list[LogRecord]:
        with self._lock:
            n = min(self._batch_size, len(self._buf))
            return [self._buf.popleft() for _ in range(n)]

    def _deliver(self, batch: list[LogRecord]) -> None:
        for record in batch:
            if not self._attempt_allowed():
                with self._lock:
                    self.shed += 1
                    self._tail.append(record)
                continue
            before = self.delegate.errors
            failed = False
            try:
                self.delegate.handle(record)
            except Exception:
                failed = True
            # Handler.handle already swallows sink exceptions and bumps `errors`; a False
            # return only means "filtered out", which is not a failure. The errors counter
            # is the honest signal.
            failed = failed or self.delegate.errors > before
            with self._lock:
                if failed:
                    self.rejected += 1
                    self._failures += 1
                    self._tail.append(record)
                    if self._failures >= self._threshold and self._open_until == 0.0:
                        self._open_until = self._clock() + self._cool_off
                        self.trips += 1
                else:
                    self.delivered += 1
                    self._failures = 0

    def _attempt_allowed(self) -> bool:
        with self._lock:
            if self._open_until == 0.0:
                return True
            if self._clock() >= self._open_until:
                self._open_until = 0.0
                # half-open: one probe, and a single failure re-trips immediately
                self._failures = self._threshold - 1
                return True
            return False

    # -- bounded flush -------------------------------------------------------

    def drain(self, deadline: float) -> DrainReport:
        """Wait at most ``deadline`` seconds for the buffer to empty. Never longer."""
        started = self.delivered
        end = time.monotonic() + deadline
        while True:
            with self._lock:
                pending = len(self._buf)
            if pending == 0 or self._worker is None:
                break
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            self._wake.set()
            self._idle.wait(remaining)
        with self._lock:
            pending = len(self._buf)
        return DrainReport(self.delivered - started, pending, pending > 0)

    def flush(self) -> None:
        """Bounded reinterpretation of Handler.flush -- and no delegate.flush() call."""
        self.drain(self.flush_deadline)

    # -- observability -------------------------------------------------------

    def tail(self) -> list[LogRecord]:
        with self._lock:
            return list(self._tail)

    def balanced(self) -> bool:
        with self._lock:
            return self.accepted == (
                self.delivered + self.rejected + self.shed + self.overflowed + len(self._buf)
            )


class HangingHandler(Handler):
    """A sink whose close() never returns until the test releases it."""

    def __init__(self) -> None:
        super().__init__()
        self.released = threading.Event()
        self.emitted = 0

    def emit(self, record: LogRecord) -> None:
        self.emitted += 1

    def close(self) -> None:
        self.released.wait()


class FlakySink:
    """A callable sink that raises until it is repaired, and can be stalled on demand."""

    def __init__(self) -> None:
        self.healthy = False
        self.gate: threading.Event | None = None
        self.lines: list[str] = []

    def __call__(self, line: str) -> None:
        if self.gate is not None:
            self.gate.wait()
        if not self.healthy:
            raise OSError("log volume unmounted")
        self.lines.append(line)


def _show_the_wedge() -> None:
    """Reproduce the base AsyncHandler hang: flush() after close() never returns.

    close() puts the sentinel, the worker retires and stops calling task_done. Any record
    queued afterwards leaves `unfinished_tasks` at 1 forever, so `queue.join()` -- which is
    the entire body of flush() -- blocks for the life of the process. This is the accounting
    bug FailsafeHandler avoids by keeping control off the record channel entirely.
    """
    handler = AsyncHandler(CollectingHandler(), capacity=8)
    handler.close()
    handler.emit(LogRecord(1.0, Level.ERROR, "app", "after shutdown"))

    flusher = threading.Thread(target=handler.flush, name="doomed-flush", daemon=True)
    flusher.start()
    flusher.join(timeout=0.2)
    assert flusher.is_alive() is True, "expected the base flush() to hang"

    handler._queue.task_done()  # unwedge the doomed thread so this demo leaves nothing behind
    flusher.join(timeout=1.0)
    assert flusher.is_alive() is False


def main() -> None:
    _show_the_wedge()

    clock = ManualClock(start=0.0, tick=0.0)  # frozen; the test moves it by hand
    manager = LoggerManager(clock=lambda: clock.now)

    # -- 1. the caller never blocks, even with the sink wedged shut ------------
    sink = FlakySink()
    sink.healthy = True
    sink.gate = threading.Event()  # sink blocks here until released
    from solution import StreamHandler  # noqa: PLC0415 -- kept local to the demo

    stalled = FailsafeHandler(
        StreamHandler(sink=sink), capacity=64, clock=lambda: clock.now, cool_off=5.0
    )
    app = manager.get("app.request")
    app.additive = False
    app.add_handler(stalled)

    worst = 0.0
    for i in range(200):
        t0 = time.perf_counter()
        app.error("payment declined", attempt=i)
        worst = max(worst, time.perf_counter() - t0)
    assert stalled.accepted == 200, stalled.accepted
    assert worst < 0.05, worst  # ~microseconds in practice; the bound is the contract
    sink.gate.set()
    stalled.drain(1.0)
    assert stalled.balanced() is True
    assert stalled.delivered + stalled.rejected + stalled.shed + stalled.overflowed == 200
    stalled.stop(deadline=0.5)

    # -- 2. overflow sheds the oldest and counts every loss -------------------
    small = FailsafeHandler(CollectingHandler(), capacity=4, autostart=False)
    for i in range(10):
        small.emit(LogRecord(float(i), Level.INFO, "app", f"burst {i}"))
    assert small.accepted == 10 and small.overflowed == 6, (small.accepted, small.overflowed)
    assert small.balanced() is True
    small.start()
    report = small.drain(1.0)
    # `delivered` in the report counts what *this* drain saw land; the worker may have
    # beaten us to some of it, so the durable assertion is on the handler's own counters.
    assert small.delivered == 4, small.delivered
    assert report.pending == 0 and report.timed_out is False, report
    kept = small.delegate.messages()  # type: ignore[attr-defined]
    assert kept == ["burst 6", "burst 7", "burst 8", "burst 9"], kept
    small.stop(deadline=0.5)

    # -- 3. circuit breaker: stop hammering a dead sink, keep the tail --------
    broken = FlakySink()  # healthy == False -> every write raises
    backing = StreamHandler(sink=broken)
    guard = FailsafeHandler(
        backing,
        capacity=32,
        tail_size=8,
        failure_threshold=3,
        cool_off=5.0,
        clock=lambda: clock.now,
        autostart=False,
    )
    for i in range(5):
        guard.emit(LogRecord(float(i), Level.ERROR, "app.pay", f"charge {i}"))
    guard.start()
    guard.drain(1.0)
    assert guard.rejected == 3 and guard.shed == 2, (guard.rejected, guard.shed)
    assert guard.trips == 1 and backing.errors == 3, (guard.trips, backing.errors)
    assert guard.delivered == 0 and guard.balanced() is True
    # nothing was lost silently: the last 5 records are still available for the post-mortem
    assert [r.message for r in guard.tail()] == [f"charge {i}" for i in range(5)]

    # while the circuit is open the sink is not touched at all
    for i in range(20):
        guard.emit(LogRecord(9.0, Level.ERROR, "app.pay", f"more {i}"))
    guard.drain(1.0)
    assert backing.errors == 3, backing.errors  # still 3 -- no re-probing during cool-off
    assert guard.shed == 22 and guard.rejected == 3

    # -- 4. half-open probe closes the circuit once the sink is repaired ------
    clock.now = 100.0  # past the cool-off
    broken.healthy = True
    guard.emit(LogRecord(100.0, Level.ERROR, "app.pay", "charge retry"))
    guard.drain(1.0)
    assert guard.delivered == 1 and guard.trips == 1
    assert broken.lines[-1].endswith("charge retry"), broken.lines[-1]
    for i in range(3):
        guard.emit(LogRecord(101.0, Level.INFO, "app.pay", f"ok {i}"))
    guard.drain(1.0)
    assert guard.delivered == 4 and guard.shed == 22 and guard.balanced() is True

    # -- 5. close is bounded even when the delegate's close() hangs ----------
    hanging = HangingHandler()
    quarantined = FailsafeHandler(hanging, close_deadline=0.1)
    quarantined.emit(LogRecord(1.0, Level.FATAL, "app", "last words"))
    t0 = time.perf_counter()
    quarantined.close()
    elapsed = time.perf_counter() - t0
    assert quarantined.delegate_close_timed_out is True
    assert elapsed < 1.0, elapsed
    assert hanging.emitted == 1, hanging.emitted
    hanging.released.set()  # let the abandoned thread finish so the demo leaks nothing

    # -- 6. shutdown through the manager still works, and cannot wedge -------
    guard.close()
    stalled.close()
    manager.shutdown()
    assert guard.balanced() is True and stalled.balanced() is True

    print("extension 3 ok")


if __name__ == "__main__":
    main()
