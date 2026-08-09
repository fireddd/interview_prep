"""Extension 2 (Senior) — Quarantining a sick device, and the starvation that creates.

A device that jams does not leave the rotation: `Printer.finish` sets it back to IDLE precisely so
the job can be retried, and the core file says so. The consequence is that one broken printer eats
every job in the room, three attempts at a time. So: count consecutive failures per device, and
after a threshold take it out of rotation for a cooldown. Quarantine is not new machinery — it is
the existing operator pause with an expiry attached, so a quarantined printer is simply PAUSED and
every existing query about availability keeps working.

That is the easy half. The half that makes this Senior is what quarantine *breaks*.

`dispatch` deliberately does not skip: when the head of the queue has no eligible printer it stops,
because skipping it is how you starve it. That decision is safe in the core file because "no
eligible printer" is nearly always transient — the devices are busy and will free up. Quarantine
makes it *durable*: pull the only colour device out for five minutes and the colour job at the head
holds a room full of idle mono printers hostage for five minutes. The two rules are individually
correct and jointly a stalled print room.

The resolution is to bound the overtaking rather than allow or forbid it. A blocked head is
*parked* — held, using the existing `hold`/`release` pair, which the core already guarantees keeps
a job's queue position because the sequence number is never reassigned. Work behind it flows. The
parked job is released the moment a device that can serve it is idle again. And a job may be parked
at most `max_parks` times: after that the spooler refuses to overtake it and the room stalls
instead. That is the honest end state — the alternative is a job that is politely deferred forever,
which is the starvation we were avoiding.

Composition where it fits (quarantine rides the printer's own pause state, parking rides the
existing hold/release path) and a subclass where it does not: `dispatch` and `_complete` are the
only places the new state can observe outcomes and influence assignment, and both are the core's,
so `HealthAwareSpooler` extends `PrintSpooler` and calls `super()` for every decision it does not
own. No line of `solution.py` changes.

Client contract delta:
  * A job may be HELD without its owner asking. `queued_ids()`/`queue_depth` omit parked jobs while
    they are parked; `parked_ids()` reports them and every parked job is released again.
  * A printer may be PAUSED without an operator asking. `resume_printer` still means "an engineer
    fixed it" and clears the quarantine, including its probation.
  * Ordering is now "priority order, except that a head with no eligible device may be overtaken at
    most max_parks times". Unchanged: bounded retries, capability filtering, submit-time rejection.

    python3 problems/printer-spooler/extension_2_quarantine.py
"""

from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    ColourMode,
    JobRequirements,
    JobStatus,
    MutableClock,
    PaperSize,
    PrintJob,
    PrintSpooler,
    Printer,
    PrinterCapabilities,
    PrinterSelector,
    PrinterState,
)


@dataclass(slots=True)
class DeviceHealth:
    """Per-printer failure state. Reset by a success, by cooldown, or by an engineer."""

    consecutive_failures: int = 0
    quarantined_until: float | None = None
    quarantines: int = 0

    @property
    def quarantined(self) -> bool:
        return self.quarantined_until is not None


@dataclass(slots=True)
class ParkRecord:
    """A job the spooler is holding on its owner's behalf so the queue behind it can move."""

    job: PrintJob
    parked_at: float
    parks: int = field(default=1)


class HealthAwareSpooler(PrintSpooler):
    """`PrintSpooler` plus device health, quarantine, and bounded head-of-line overtaking."""

    def __init__(self, printers, selector: PrinterSelector | None = None, clock=None, *,
                 failure_threshold: int = 2, cooldown: float = 300.0,
                 patience: float = 0.0, max_parks: int = 2,
                 park_seconds: float = 900.0) -> None:
        super().__init__(printers, selector, clock)
        self._threshold = failure_threshold
        self._cooldown = cooldown
        self._patience = patience
        self._max_parks = max_parks
        self._park_seconds = park_seconds
        self._health = {pid: DeviceHealth() for pid in self._printers}
        self._parked: dict[str, ParkRecord] = {}
        self._park_history: dict[str, int] = {}
        self._blocked_since: dict[str, float] = {}
        self.quarantines = 0
        self.parks = 0
        self.parks_refused = 0

    # -- new introspection --------------------------------------------------
    def health(self, printer_id: str) -> DeviceHealth:
        self.printer(printer_id)                       # raises UnknownPrinterError
        return self._health[printer_id]

    def parked_ids(self) -> list[str]:
        with self._lock:
            return sorted(self._parked)

    def parks_for(self, job_id: str) -> int:
        return self._park_history.get(job_id, 0)

    # -- health bookkeeping -------------------------------------------------
    def _complete(self, printer: Printer, now: float) -> None:
        job = printer.current
        super()._complete(printer, now)
        if job is None or job.status is JobStatus.CANCELLED:
            return
        health = self._health[printer.printer_id]
        if job.status is JobStatus.COMPLETED:
            health.consecutive_failures = 0
            return
        if printer.state is not PrinterState.IDLE:
            # Out of paper takes itself out of rotation and a human has to intervene anyway.
            # Quarantine exists for the failure that leaves the device *available* — the jam.
            return
        health.consecutive_failures += 1
        if health.consecutive_failures >= self._threshold and not health.quarantined:
            self._quarantine(printer, now)

    def _quarantine(self, printer: Printer, now: float) -> None:
        printer.pause()
        health = self._health[printer.printer_id]
        health.quarantined_until = now + self._cooldown
        health.quarantines += 1
        self.quarantines += 1
        self._log(f"{printer.printer_id} quarantined until t={health.quarantined_until:.0f}s "
                  f"after {health.consecutive_failures} consecutive failures")

    def _expire_quarantines(self, now: float) -> None:
        for printer_id, health in self._health.items():
            if health.quarantined_until is None or health.quarantined_until > now:
                continue
            health.quarantined_until = None
            # Probation: one more failure and it goes straight back out of rotation.
            health.consecutive_failures = max(self._threshold - 1, 0)
            printer = self.printer(printer_id)
            if printer.state is PrinterState.PAUSED:
                printer.resume()
                self._log(f"{printer_id} out of quarantine, on probation")

    def resume_printer(self, printer_id: str) -> None:
        """An engineer says it is fixed. That outranks the cooldown and clears the probation."""
        with self._lock:
            health = self._health[printer_id] if printer_id in self._health else None
            if health is not None:
                health.quarantined_until = None
                health.consecutive_failures = 0
            super().resume_printer(printer_id)

    # -- parking ------------------------------------------------------------
    def _servable_now(self, job: PrintJob) -> bool:
        return any(p.available and p.can_print(job) for p in self._printers.values())

    def _unpark_ready(self, now: float) -> None:
        for job_id, record in list(self._parked.items()):
            job = record.job
            if job.status is not JobStatus.HELD:
                del self._parked[job_id]        # cancelled, or released by its owner
                continue
            expired = now - record.parked_at >= self._park_seconds
            if self._servable_now(job) or expired:
                del self._parked[job_id]
                self.release(job_id)
                self._log(f"{job_id} unparked ({'deadline' if expired else 'device available'})")

    def _escape_head_of_line(self, now: float) -> int:
        """Park a durably blocked head so the queue behind it can move. Returns jobs dispatched."""
        dispatched = 0
        while True:
            queued = self.queued_ids()
            if not queued:
                self._blocked_since.clear()
                return dispatched
            head = self.job(queued[0])
            if not any(p.available for p in self._printers.values()):
                return dispatched                       # nothing to gain: the room is busy
            if self._servable_now(head):
                self._blocked_since.pop(head.job_id, None)
                return dispatched                       # super().dispatch() would have taken it
            if not any(self._servable_now(self.job(j)) for j in queued[1:]):
                return dispatched                       # nobody behind it can run either
            since = self._blocked_since.setdefault(head.job_id, now)
            if now - since < self._patience:
                return dispatched                       # a transient block is not worth a park
            if self._park_history.get(head.job_id, 0) >= self._max_parks:
                self.parks_refused += 1
                self._log(f"{head.job_id} blocked and out of park budget: the queue waits")
                return dispatched
            self.hold(head.job_id)
            parks = self._park_history.get(head.job_id, 0) + 1
            self._park_history[head.job_id] = parks
            self._parked[head.job_id] = ParkRecord(head, now, parks)
            self._blocked_since.pop(head.job_id, None)
            self.parks += 1
            self._log(f"{head.job_id} parked (#{parks}): no device can serve it")
            dispatched += super().dispatch()

    def dispatch(self) -> int:
        with self._lock:
            now = self._clock()
            self._expire_quarantines(now)
            self._unpark_ready(now)
            assigned = super().dispatch()
            return assigned + self._escape_head_of_line(now)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def colour_room(**kwargs) -> tuple[HealthAwareSpooler, MutableClock]:
    """One colour device (the only one that can print the poster) and two mono workhorses."""
    printers = [
        Printer("colour-a3", PrinterCapabilities(
            colour=True, duplex=True,
            paper_sizes=frozenset({PaperSize.A4, PaperSize.A3}), pages_per_minute=10),
            paper=500, location="floor-2"),
        Printer("mono-1", PrinterCapabilities(pages_per_minute=60), paper=500),
        Printer("mono-2", PrinterCapabilities(pages_per_minute=60), paper=500),
    ]
    printers[0].fault = "fuser jam"
    clock = MutableClock()
    return HealthAwareSpooler(printers, clock=clock, **kwargs), clock


def load(room: HealthAwareSpooler, memos: int = 6) -> tuple[PrintJob, list[PrintJob]]:
    """The poster is submitted first, so it owns the head of the queue. Each memo takes 60s."""
    poster = room.submit("ada", "poster.pdf",
                         JobRequirements(pages=2, colour=ColourMode.COLOUR, paper=PaperSize.A3))
    mono = [room.submit("bob", f"memo-{i}.txt", JobRequirements(pages=60)) for i in range(memos)]
    return poster, mono


def main() -> None:
    print("== Quarantine: two jams and the device is out of rotation ==")
    room, clock = colour_room(failure_threshold=2, cooldown=300.0, patience=float("inf"))
    poster, mono = load(room)
    room.advance_to(60, clock)
    health = room.health("colour-a3")
    assert health.quarantines == 1, health
    assert health.quarantined_until == 300.0 + 0.0 + 12.0 * 2, health.quarantined_until
    assert room.printer("colour-a3").state is PrinterState.PAUSED
    assert poster.attempts == 2 and poster.status is JobStatus.QUEUED, (poster.attempts,
                                                                        poster.status)
    print(f"  colour-a3 failed {health.consecutive_failures} jobs in a row -> "
          f"{room.printer('colour-a3').state.value} until t="
          f"{health.quarantined_until:.0f}s; {poster.document} back in the queue")

    print("== ...and the starvation it creates: patience=inf never overtakes ==")
    room.advance_to(200, clock)
    stuck = [j for j in mono if j.status is JobStatus.QUEUED]
    assert room.queued_ids()[0] == poster.job_id, room.queued_ids()
    assert len(stuck) == 4, [j.document for j in stuck]
    assert room.stats.completed == 2, room.stats
    assert room.parks == 0 and room.queue_depth == 5, (room.parks, room.queue_depth)
    print(f"  t={clock.now:.0f}s: 2 idle mono printers, {len(stuck)} mono jobs they could take, "
          f"and {poster.document} at the head blocking all of it")

    print("== Parking: the blocked head is held, the queue behind it moves ==")
    room2, clock2 = colour_room(failure_threshold=2, cooldown=300.0, patience=0.0, max_parks=2)
    poster2, mono2 = load(room2)
    room2.advance_to(200, clock2)
    assert room2.parks == 1, room2.parks
    assert room2.parked_ids() == [poster2.job_id], room2.parked_ids()
    assert poster2.status is JobStatus.HELD, poster2.status
    assert all(j.status is JobStatus.COMPLETED for j in mono2), [j.status for j in mono2]
    assert room2.stats.completed == 6, room2.stats
    assert room2.queue_depth == 0 and room2.queued_ids() == []
    print(f"  all 6 mono jobs done by t={clock2.now:.0f}s while {poster2.document} sits parked "
          f"(status={poster2.status.value}, invisible to queued_ids)")

    # The engineer clears the jam while the device is in quarantine; cooldown still governs when
    # it comes back, and the parked job is released the moment it can actually be served.
    room2.printer("colour-a3").fault = None
    room2.advance_to(330, clock2)
    assert room2.parked_ids() == [], room2.parked_ids()
    assert room2.printer("colour-a3").state is not PrinterState.PAUSED
    assert poster2.status is JobStatus.PRINTING, poster2.status
    assert poster2.started_at == 330.0, poster2.started_at
    room2.advance_to(400, clock2)
    assert poster2.status is JobStatus.COMPLETED, poster2.status
    assert poster2.attempts == 3, poster2.attempts
    assert poster2.finished_at == 342.0, poster2.finished_at
    assert poster2.printer_id == "colour-a3" and poster2.pages_printed == 2
    assert room2.parks_for(poster2.job_id) == 1, room2.parks_for(poster2.job_id)
    assert room2.stats.completed == 7 and room2.stats.failed == 0, room2.stats
    print(f"  quarantine expired at t=324s: {poster2.document} unparked, started at "
          f"t={poster2.started_at:.0f}s and finished its third attempt at "
          f"t={poster2.finished_at:.0f}s — parked once, never lost")

    print("== The park budget is finite: after max_parks the room stalls instead ==")
    room3, clock3 = colour_room(failure_threshold=1, cooldown=60.0, patience=0.0, max_parks=1)
    poster3, mono3 = load(room3, memos=8)
    room3.advance_to(60, clock3)
    assert room3.parks == 1 and poster3.status is JobStatus.HELD, (room3.parks, poster3.status)
    room3.advance_to(180, clock3)         # quarantine expires, it jams again, quarantines again
    assert room3.health("colour-a3").quarantines == 2, room3.health("colour-a3")
    assert room3.parks == 1 and room3.parks_refused >= 1, (room3.parks, room3.parks_refused)
    assert poster3.status is JobStatus.QUEUED and room3.queued_ids()[0] == poster3.job_id
    assert poster3.attempts == 2, poster3.attempts
    waiting = [j for j in mono3 if j.status is JobStatus.QUEUED]
    assert len(waiting) == 2, [j.document for j in waiting]
    print(f"  {poster3.document} refused a second park; {waiting[0].document} waits behind it "
          f"rather than the poster being deferred forever")

    # An engineer outranks the cooldown: resume clears quarantine *and* probation.
    room3.printer("colour-a3").fault = None
    room3.resume_printer("colour-a3")
    assert room3.health("colour-a3").consecutive_failures == 0
    assert room3.health("colour-a3").quarantined_until is None
    room3.advance_to(900, clock3)
    assert poster3.status is JobStatus.COMPLETED, (poster3.status, poster3.attempts)
    assert all(j.status is JobStatus.COMPLETED for j in mono3), [j.status for j in mono3]
    assert room3.queue_depth == 0 and room3.parked_ids() == []
    assert room3.stats.completed == 9, room3.stats
    print(f"  engineer resumed colour-a3: everything drains, {room3.stats.completed} completed, "
          f"{room3.stats.failed} failed, {room3.stats.requeued} requeues along the way")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
