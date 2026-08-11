"""Printer Spooler — one priority queue, a pool of unequal printers, and jobs that fail mid-page.

Central abstraction: `PrintSpooler` holds a priority queue of `PrintJob`s and matches each one to
a `Printer` whose `PrinterCapabilities` actually satisfy the job's `JobRequirements` — colour,
duplex, paper size. Assignment among the eligible printers is a `PrinterSelector` strategy.
Printers run out of paper and jam, so a job can come back to the queue after it has started.

Patterns: Strategy (printer selection), Command (`PrintJob`), State machine (job and printer
states), Facade (`PrintSpooler`), plus an injected clock so the whole print room runs in
microseconds.
"""

from __future__ import annotations

import heapq
import itertools
import math
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SpoolerError(Exception):
    """Base class for spooler failures."""


class NoCapablePrinterError(SpoolerError):
    """No printer in the pool can satisfy the job's requirements — reject at submit time."""


class UnknownJobError(SpoolerError):
    """The job id is not in the spool."""


class UnknownPrinterError(SpoolerError):
    """The printer id is not in the pool."""


class InvalidJobStateError(SpoolerError):
    """The requested transition is not legal from the job's current state."""


# ---------------------------------------------------------------------------
# Capability vocabulary
# ---------------------------------------------------------------------------


class PaperSize(Enum):
    A5 = "A5"
    A4 = "A4"
    A3 = "A3"
    LETTER = "Letter"


class ColourMode(Enum):
    MONO = "mono"
    COLOUR = "colour"


class Priority(Enum):
    """Higher value wins. Named rather than numeric so callers cannot invent a priority 7."""

    BULK = 0        # overnight batches
    LOW = 1
    NORMAL = 2
    HIGH = 3
    URGENT = 4      # the thing somebody is standing at the printer waiting for


@dataclass(frozen=True, slots=True)
class JobRequirements:
    """What the document needs. A printer either satisfies all of it or is not a candidate."""

    pages: int
    copies: int = 1
    colour: ColourMode = ColourMode.MONO
    duplex: bool = False
    paper: PaperSize = PaperSize.A4

    @property
    def sheets(self) -> int:
        """Duplex halves the paper, rounding up: a 3-page duplex document still eats 2 sheets."""
        per_copy = math.ceil(self.pages / 2) if self.duplex else self.pages
        return per_copy * self.copies

    @property
    def total_pages(self) -> int:
        return self.pages * self.copies


@dataclass(frozen=True, slots=True)
class PrinterCapabilities:
    """What a device can do. Deliberately data, not subclasses — the axes are independent."""

    colour: bool = False
    duplex: bool = False
    paper_sizes: frozenset[PaperSize] = frozenset({PaperSize.A4})
    pages_per_minute: int = 20

    def satisfies(self, need: JobRequirements) -> bool:
        if need.colour is ColourMode.COLOUR and not self.colour:
            return False
        if need.duplex and not self.duplex:
            return False
        return need.paper in self.paper_sizes


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


class JobStatus(Enum):
    QUEUED = "queued"        # waiting for a printer
    HELD = "held"            # paused by its owner; not a candidate for dispatch
    PRINTING = "printing"    # assigned to a printer and running
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"        # out of retries


@dataclass(slots=True)
class PrintJob:
    """One spooled document. The unit of work, and the thing whose state machine matters."""

    job_id: str
    owner: str
    document: str
    requirements: JobRequirements
    priority: Priority = Priority.NORMAL
    submitted_at: float = 0.0
    sequence: int = 0
    status: JobStatus = JobStatus.QUEUED
    attempts: int = 0
    printer_id: str | None = None
    started_at: float | None = None
    finished_at: float | None = None
    pages_printed: int = 0
    error: str | None = None

    def sort_key(self) -> tuple[int, int]:
        """Higher priority first; FIFO within a priority via the submission sequence.

        Using the sequence rather than the timestamp keeps the order total even when two jobs are
        spooled in the same clock tick, which is exactly what happens under a burst.
        """
        return (-self.priority.value, self.sequence)


# ---------------------------------------------------------------------------
# Printers
# ---------------------------------------------------------------------------


class PrinterState(Enum):
    IDLE = "idle"
    BUSY = "busy"
    PAUSED = "paused"            # taken out of rotation by an operator
    OUT_OF_PAPER = "out-of-paper"
    OFFLINE = "offline"


@dataclass(slots=True)
class PrinterStats:
    jobs_completed: int = 0
    jobs_failed: int = 0
    pages_printed: int = 0
    busy_seconds: float = 0.0


class Printer:
    """A device with capabilities, consumables and a one-job-at-a-time state machine.

    Printing is modelled as an interval: `start` computes when the job will finish from the
    device's pages-per-minute, and `finish` decides whether it actually did. That is what lets the
    spooler run a whole print room deterministically without threads or sleeps.
    """

    def __init__(self, printer_id: str, capabilities: PrinterCapabilities,
                 paper: int = 500, location: str = "floor-1") -> None:
        self.printer_id = printer_id
        self.capabilities = capabilities
        self.paper = paper
        self.location = location
        self.state = PrinterState.IDLE
        self.current: PrintJob | None = None
        self.busy_until: float | None = None
        self.fault: str | None = None   # injected hardware fault: the next job will jam
        self.stats = PrinterStats()

    # -- queries ------------------------------------------------------------
    @property
    def available(self) -> bool:
        return self.state is PrinterState.IDLE

    def can_print(self, job: PrintJob) -> bool:
        """Capability *and* consumables. A printer with two sheets cannot take a 40-page job."""
        return (self.capabilities.satisfies(job.requirements)
                and self.paper >= job.requirements.sheets)

    def seconds_for(self, job: PrintJob) -> float:
        return job.requirements.total_pages * 60.0 / self.capabilities.pages_per_minute

    # -- lifecycle ----------------------------------------------------------
    def start(self, job: PrintJob, now: float) -> float:
        if self.state is not PrinterState.IDLE:
            raise InvalidJobStateError(f"{self.printer_id} is {self.state.value}")
        self.current = job
        self.state = PrinterState.BUSY
        self.busy_until = now + self.seconds_for(job)
        return self.busy_until

    def finish(self, now: float) -> tuple[PrintJob, bool, str | None]:
        """Complete the current job. Consumables are checked here, not at the start.

        Modelling the failure at the end is the interesting case: the job has already been taken
        off the queue and half printed, so 'requeue' has to mean something.
        """
        job = self.current
        assert job is not None, "finish called on an idle printer"
        needed = job.requirements.sheets
        self.stats.busy_seconds += self.seconds_for(job)
        self.current = None
        self.busy_until = None
        if self.fault is not None:
            # A jam: the device clears itself and stays in rotation, so the job can be retried
            # here or elsewhere. This is the failure that makes bounded retries necessary.
            self.state = PrinterState.IDLE
            self.stats.jobs_failed += 1
            return job, False, f"{self.printer_id}: {self.fault}"
        if self.paper < needed:
            printed = self.paper
            self.paper = 0
            self.state = PrinterState.OUT_OF_PAPER
            self.stats.jobs_failed += 1
            self.stats.pages_printed += printed
            return job, False, f"{self.printer_id} ran out of paper after {printed} sheet(s)"
        self.paper -= needed
        self.state = PrinterState.IDLE
        self.stats.jobs_completed += 1
        self.stats.pages_printed += job.requirements.total_pages
        return job, True, None

    def abort(self) -> PrintJob | None:
        """Stop whatever is running — used by cancel and by taking a printer offline."""
        job, self.current, self.busy_until = self.current, None, None
        if self.state is PrinterState.BUSY:
            self.state = PrinterState.IDLE
        return job

    def load_paper(self, sheets: int) -> None:
        self.paper += sheets
        if self.state is PrinterState.OUT_OF_PAPER:
            self.state = PrinterState.IDLE

    def pause(self) -> None:
        self.state = PrinterState.PAUSED if self.state is not PrinterState.BUSY else self.state

    def resume(self) -> None:
        if self.state in (PrinterState.PAUSED, PrinterState.OFFLINE):
            self.state = PrinterState.IDLE

    def take_offline(self) -> PrintJob | None:
        job = self.abort()
        self.state = PrinterState.OFFLINE
        return job

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Printer {self.printer_id} {self.state.value} paper={self.paper}>"


# ---------------------------------------------------------------------------
# Strategy seam — which eligible printer gets the job
# ---------------------------------------------------------------------------


class PrinterSelector(ABC):
    """Chooses among the printers that *can* do the job. Capability filtering happens first."""

    @abstractmethod
    def select(self, candidates: Sequence[Printer], job: PrintJob) -> Printer: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class FastestPrinterSelector(PrinterSelector):
    """Shortest predicted print time wins; ties broken by id so the choice is reproducible.

    Optimises the latency of the job in hand, which is what you want when somebody is standing at
    the device. It will hammer the fast printer and leave the slow one idle.
    """

    def select(self, candidates: Sequence[Printer], job: PrintJob) -> Printer:
        return min(candidates, key=lambda p: (p.seconds_for(job), p.printer_id))


class LeastLoadedSelector(PrinterSelector):
    """Fewest pages printed so far wins — crude wear levelling across the pool.

    Optimises for the pool rather than the job: toner and drums wear out per page, and a print room
    where one device does eighty percent of the work needs eighty percent of the service visits.
    """

    def select(self, candidates: Sequence[Printer], job: PrintJob) -> Printer:
        return min(candidates, key=lambda p: (p.stats.pages_printed, p.printer_id))


class NearestPrinterSelector(PrinterSelector):
    """Same floor as the owner if possible, then fastest. People do not like stairs."""

    def __init__(self, owner_location: Callable[[str], str]) -> None:
        self._location_of = owner_location

    def select(self, candidates: Sequence[Printer], job: PrintJob) -> Printer:
        home = self._location_of(job.owner)
        return min(candidates,
                   key=lambda p: (p.location != home, p.seconds_for(job), p.printer_id))


# ---------------------------------------------------------------------------
# The spooler
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class SpoolerStats:
    submitted: int = 0
    completed: int = 0
    cancelled: int = 0
    failed: int = 0
    requeued: int = 0
    rejected: int = 0


class PrintSpooler:
    """Priority queue in front of a pool of unequal printers.

    Dispatch is a two-step: filter the pool by capability and consumables, then ask the selector
    which of the survivors gets it. Keeping those steps apart is what stops selection policies
    from having to know about paper sizes, and it is why adding a new policy is a class rather
    than an edit.

    Thread safety: submissions arrive from many client threads while the dispatch loop assigns
    work. One `RLock` guards the queue, the job table and the printer states — the critical
    section is a heap operation and a few field writes, and the contention is a handful of
    submissions per second.
    """

    MAX_ATTEMPTS = 3

    def __init__(self, printers: Iterable[Printer], selector: PrinterSelector | None = None,
                 clock: Callable[[], float] | None = None) -> None:
        self._printers: dict[str, Printer] = {p.printer_id: p for p in printers}
        if not self._printers:
            raise ValueError("a spooler needs at least one printer")
        self._selector = selector or FastestPrinterSelector()
        self._clock = clock or (lambda: 0.0)
        self._queue: list[tuple[tuple[int, int], PrintJob]] = []
        self._jobs: dict[str, PrintJob] = {}
        self._sequence = itertools.count(1)
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self.stats = SpoolerStats()
        self.log: list[str] = []

    # -- introspection ------------------------------------------------------
    @property
    def printers(self) -> tuple[Printer, ...]:
        return tuple(self._printers.values())

    def printer(self, printer_id: str) -> Printer:
        try:
            return self._printers[printer_id]
        except KeyError:
            raise UnknownPrinterError(printer_id) from None

    def job(self, job_id: str) -> PrintJob:
        with self._lock:
            try:
                return self._jobs[job_id]
            except KeyError:
                raise UnknownJobError(job_id) from None

    @property
    def queue_depth(self) -> int:
        with self._lock:
            return sum(1 for _key, job in self._queue if job.status is JobStatus.QUEUED)

    def queued_ids(self) -> list[str]:
        """Queue order without consuming it — what the 'printer queue' dialog shows."""
        with self._lock:
            return [job.job_id for _key, job in sorted(self._queue, key=lambda item: item[0])
                    if job.status is JobStatus.QUEUED]

    def set_selector(self, selector: PrinterSelector) -> None:
        with self._lock:
            self._selector = selector

    # -- submission ---------------------------------------------------------
    def submit(self, owner: str, document: str, requirements: JobRequirements,
               priority: Priority = Priority.NORMAL) -> PrintJob:
        """Spool a document. Rejects work no printer could ever do, rather than queueing it."""
        with self._lock:
            if not any(p.capabilities.satisfies(requirements) for p in self._printers.values()):
                self.stats.rejected += 1
                raise NoCapablePrinterError(
                    f"no printer supports {requirements.paper.value} "
                    f"{requirements.colour.value}{'/duplex' if requirements.duplex else ''}")
            job = PrintJob(
                job_id=f"J{next(self._ids):03d}",
                owner=owner,
                document=document,
                requirements=requirements,
                priority=priority,
                submitted_at=self._clock(),
                sequence=next(self._sequence),
            )
            self._jobs[job.job_id] = job
            self._enqueue(job)
            self.stats.submitted += 1
            return job

    def _enqueue(self, job: PrintJob) -> None:
        job.status = JobStatus.QUEUED
        heapq.heappush(self._queue, (job.sort_key(), job))

    # -- job control --------------------------------------------------------
    def hold(self, job_id: str) -> None:
        """Pause a job. It keeps its place: the sequence number is never reassigned."""
        with self._lock:
            job = self.job(job_id)
            if job.status is not JobStatus.QUEUED:
                raise InvalidJobStateError(f"{job_id} is {job.status.value}, cannot hold")
            job.status = JobStatus.HELD          # stays in the heap, skipped on pop

    def release(self, job_id: str) -> None:
        with self._lock:
            job = self.job(job_id)
            if job.status is not JobStatus.HELD:
                raise InvalidJobStateError(f"{job_id} is {job.status.value}, cannot release")
            job.status = JobStatus.QUEUED

    def cancel(self, job_id: str) -> None:
        """Cancel queued, held or printing work. A printing job stops the device mid-page."""
        with self._lock:
            job = self.job(job_id)
            if job.status in (JobStatus.COMPLETED, JobStatus.CANCELLED, JobStatus.FAILED):
                raise InvalidJobStateError(f"{job_id} already {job.status.value}")
            if job.status is JobStatus.PRINTING and job.printer_id:
                self.printer(job.printer_id).abort()
            job.status = JobStatus.CANCELLED
            job.finished_at = self._clock()
            self.stats.cancelled += 1
            self._log(f"cancelled {job_id} ({job.document})")

    # -- printer control ----------------------------------------------------
    def pause_printer(self, printer_id: str) -> None:
        """Take a device out of rotation. A job already running on it is allowed to finish."""
        with self._lock:
            self.printer(printer_id).pause()

    def resume_printer(self, printer_id: str) -> None:
        with self._lock:
            self.printer(printer_id).resume()

    def take_offline(self, printer_id: str) -> None:
        """Hard failure: whatever was printing goes back to the queue."""
        with self._lock:
            printer = self.printer(printer_id)
            job = printer.take_offline()
            if job is not None:
                self._requeue(job, f"{printer_id} went offline")

    def load_paper(self, printer_id: str, sheets: int) -> None:
        with self._lock:
            self.printer(printer_id).load_paper(sheets)

    # -- dispatch and completion -------------------------------------------
    def _next_job(self) -> PrintJob | None:
        """Pop the highest-priority dispatchable job, skipping held and dead entries."""
        deferred: list[tuple[tuple[int, int], PrintJob]] = []
        chosen: PrintJob | None = None
        while self._queue:
            key, job = heapq.heappop(self._queue)
            if job.status is JobStatus.HELD:
                deferred.append((key, job))          # keep it, but it is not a candidate
                continue
            if job.status is not JobStatus.QUEUED:
                continue                              # cancelled or already handled: drop it
            chosen = job
            break
        for item in deferred:
            heapq.heappush(self._queue, item)
        return chosen

    def dispatch(self) -> int:
        """Assign as many queued jobs to free printers as capabilities allow. Returns the count."""
        assigned = 0
        with self._lock:
            now = self._clock()
            while True:
                job = self._next_job()
                if job is None:
                    return assigned
                candidates = [p for p in self._printers.values() if p.available and p.can_print(job)]
                if not candidates:
                    heapq.heappush(self._queue, (job.sort_key(), job))
                    return assigned          # head of queue cannot run: do not starve it by
                                             # skipping ahead — that is the fairness decision
                printer = self._selector.select(candidates, job)
                job.status = JobStatus.PRINTING
                job.printer_id = printer.printer_id
                job.started_at = now
                job.attempts += 1
                printer.start(job, now)
                assigned += 1
                self._log(f"{job.job_id} -> {printer.printer_id} "
                          f"({job.priority.name}, {job.requirements.total_pages}p)")

    def _requeue(self, job: PrintJob, reason: str) -> None:
        """A started job that did not finish. Retry, or give up after MAX_ATTEMPTS."""
        job.printer_id = None
        job.error = reason
        if job.attempts >= self.MAX_ATTEMPTS:
            job.status = JobStatus.FAILED
            job.finished_at = self._clock()
            self.stats.failed += 1
            self._log(f"{job.job_id} FAILED after {job.attempts} attempts: {reason}")
            return
        self.stats.requeued += 1
        self._enqueue(job)
        self._log(f"{job.job_id} requeued: {reason}")

    def _complete(self, printer: Printer, now: float) -> None:
        job, ok, error = printer.finish(now)
        if job.status is JobStatus.CANCELLED:
            return
        if ok:
            job.status = JobStatus.COMPLETED
            job.finished_at = now
            job.pages_printed = job.requirements.total_pages
            self.stats.completed += 1
            self._log(f"{job.job_id} done on {printer.printer_id} at t={now:.0f}s")
        else:
            self._requeue(job, error or "unknown failure")

    def next_event_at(self) -> float | None:
        with self._lock:
            times = [p.busy_until for p in self._printers.values() if p.busy_until is not None]
            return min(times) if times else None

    def advance_to(self, moment: float, clock: MutableClock) -> None:
        """Run the print room forward to `moment`, completing jobs at their exact finish times."""
        while True:
            self.dispatch()
            nxt = self.next_event_at()
            if nxt is None or nxt > moment:
                break
            clock.now = nxt
            with self._lock:
                for printer in self._printers.values():
                    if printer.busy_until is not None and printer.busy_until <= nxt:
                        self._complete(printer, nxt)
        clock.now = max(clock.now, moment)
        self.dispatch()

    def _log(self, line: str) -> None:
        self.log.append(f"t{self._clock():07.1f} {line}")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class MutableClock:
    """Injected time. Printing a hundred pages takes five minutes and zero real seconds."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def build_room(selector: PrinterSelector | None = None,
               clock: MutableClock | None = None) -> tuple[PrintSpooler, MutableClock]:
    clock = clock or MutableClock()
    printers = [
        Printer("mono-fast", PrinterCapabilities(
            colour=False, duplex=True, paper_sizes=frozenset({PaperSize.A4, PaperSize.A5}),
            pages_per_minute=60), paper=500, location="floor-1"),
        Printer("mono-slow", PrinterCapabilities(
            colour=False, duplex=False, paper_sizes=frozenset({PaperSize.A4}),
            pages_per_minute=20), paper=500, location="floor-2"),
        Printer("colour-a3", PrinterCapabilities(
            colour=True, duplex=True,
            paper_sizes=frozenset({PaperSize.A4, PaperSize.A3}),
            pages_per_minute=10), paper=500, location="floor-2"),
    ]
    return PrintSpooler(printers, selector, clock), clock


def demo() -> None:
    # --- 1. capability matching -------------------------------------------
    print("== Capability matching: the job picks the printer, not the other way round ==")
    spooler, clock = build_room()
    plain = spooler.submit("ada", "minutes.txt", JobRequirements(pages=4))
    poster = spooler.submit("ada", "poster.pdf",
                            JobRequirements(pages=1, colour=ColourMode.COLOUR,
                                            paper=PaperSize.A3))
    booklet = spooler.submit("bob", "handbook.pdf", JobRequirements(pages=40, duplex=True))
    spooler.dispatch()
    assert plain.printer_id == "mono-fast", plain.printer_id
    assert poster.printer_id == "colour-a3", poster.printer_id
    assert booklet.printer_id == "mono-slow" or booklet.status is JobStatus.QUEUED
    print(f"  {plain.document} -> {plain.printer_id}; {poster.document} -> {poster.printer_id} "
          f"(only A3 colour device)")
    assert booklet.status is JobStatus.QUEUED, "duplex needs mono-fast or colour-a3, both busy"
    print(f"  {booklet.document} needs duplex and waits: queue={spooler.queued_ids()}")
    spooler.advance_to(600, clock)
    assert all(j.status is JobStatus.COMPLETED for j in (plain, poster, booklet))
    print(f"  all three done by t={clock.now:.0f}s; {booklet.document} went to "
          f"{booklet.printer_id}")

    # --- 2. work nobody can do is rejected at submit ------------------------
    try:
        spooler.submit("eve", "banner.pdf",
                       JobRequirements(pages=1, paper=PaperSize.LETTER))
        raise AssertionError("Letter paper is not supported anywhere in this room")
    except NoCapablePrinterError as exc:
        print(f"  NoCapablePrinterError: {exc}")

    # --- 3. priority ordering ----------------------------------------------
    print("== Priority: urgent work jumps the queue, FIFO within a priority ==")
    room, clock2 = build_room()
    for printer in room.printers:                 # occupy the pool so the queue builds up
        room.submit("filler", f"warmup-{printer.printer_id}",
                    JobRequirements(pages=100), Priority.BULK)
    room.dispatch()
    first = room.submit("carol", "draft-1.doc", JobRequirements(pages=2), Priority.NORMAL)
    second = room.submit("carol", "draft-2.doc", JobRequirements(pages=2), Priority.NORMAL)
    rush = room.submit("dan", "contract.pdf", JobRequirements(pages=2), Priority.URGENT)
    low = room.submit("erin", "archive.pdf", JobRequirements(pages=2), Priority.LOW)
    assert room.queued_ids() == [rush.job_id, first.job_id, second.job_id, low.job_id], \
        room.queued_ids()
    print(f"  queue order: {[room.job(j).document for j in room.queued_ids()]}")

    # --- 4. hold and release keep the job's place --------------------------
    room.hold(first.job_id)
    assert room.queued_ids() == [rush.job_id, second.job_id, low.job_id]
    print(f"  held {first.document}: queue={[room.job(j).document for j in room.queued_ids()]}")
    room.release(first.job_id)
    assert room.queued_ids() == [rush.job_id, first.job_id, second.job_id, low.job_id]
    print(f"  released: {first.document} is back in its original position, not at the end")
    try:
        room.release(first.job_id)
        raise AssertionError("releasing a queued job is not a legal transition")
    except InvalidJobStateError as exc:
        print(f"  InvalidJobStateError: {exc}")

    # --- 5. cancel a queued job and a printing one -------------------------
    room.cancel(low.job_id)
    assert low.status is JobStatus.CANCELLED and low.job_id not in room.queued_ids()
    printing = next(p for p in room.printers if p.state is PrinterState.BUSY)
    victim = printing.current
    assert victim is not None
    room.cancel(victim.job_id)
    assert printing.state is PrinterState.IDLE and victim.status is JobStatus.CANCELLED
    print(f"  cancelled queued {low.document} and printing {victim.document} "
          f"({printing.printer_id} freed mid-job)")
    room.advance_to(3600, clock2)
    assert rush.status is JobStatus.COMPLETED and first.status is JobStatus.COMPLETED
    assert rush.started_at is not None and first.started_at is not None
    assert rush.started_at <= first.started_at, "urgent must start no later than normal"
    print(f"  urgent started at t={rush.started_at:.0f}s, normal at t={first.started_at:.0f}s")

    # --- 6. pausing a printer takes it out of rotation ---------------------
    print("== Pausing a device removes it from dispatch; running work finishes ==")
    room2, clock3 = build_room()
    room2.pause_printer("mono-fast")
    quick = room2.submit("frank", "note.txt", JobRequirements(pages=1))
    room2.dispatch()
    assert quick.printer_id == "mono-slow", quick.printer_id
    print(f"  mono-fast paused, so {quick.document} went to {quick.printer_id}")
    room2.resume_printer("mono-fast")
    after = room2.submit("frank", "note-2.txt", JobRequirements(pages=1))
    room2.dispatch()
    assert after.printer_id == "mono-fast"
    print(f"  resumed: the next job went back to {after.printer_id}")

    # --- 7. out of paper mid-job: requeue, not lose ------------------------
    print("== A printer that runs out of paper mid-job requeues it elsewhere ==")
    thin = Printer("thin", PrinterCapabilities(pages_per_minute=60), paper=10)
    spare = Printer("spare", PrinterCapabilities(pages_per_minute=30), paper=100)
    clock4 = MutableClock()
    room3 = PrintSpooler([thin, spare], FastestPrinterSelector(), clock4)
    big = room3.submit("grace", "thesis.pdf", JobRequirements(pages=10))
    room3.dispatch()
    assert big.printer_id == "thin", "the fast printer wins even though it is nearly out"
    thin.paper = 2                                  # somebody else took the last sheets
    room3.advance_to(60, clock4)
    assert big.status is JobStatus.COMPLETED and big.printer_id == "spare", (big.status,
                                                                            big.printer_id)
    assert thin.state is PrinterState.OUT_OF_PAPER and room3.stats.requeued == 1
    print(f"  thin ran dry, {big.document} requeued and finished on {big.printer_id} "
          f"(attempts={big.attempts})")
    room3.load_paper("thin", 200)
    assert room3.printer("thin").state is PrinterState.IDLE
    print(f"  paper loaded: thin is {room3.printer('thin').state.value} again")

    # --- 8. retries are bounded --------------------------------------------
    print("== Retries are bounded: three attempts and the job is failed, not looped ==")
    flaky = [Printer(f"flaky-{i}", PrinterCapabilities(pages_per_minute=60), paper=100)
             for i in range(3)]
    for printer in flaky:                          # every device in the room is jamming today
        printer.fault = "paper jam in tray 2"
    clock5 = MutableClock()
    room4 = PrintSpooler(flaky, LeastLoadedSelector(), clock5)
    doomed = room4.submit("hank", "report.pdf", JobRequirements(pages=5))
    room4.advance_to(120, clock5)
    assert doomed.status is JobStatus.FAILED, doomed.status
    assert doomed.attempts == PrintSpooler.MAX_ATTEMPTS, doomed.attempts
    print(f"  {doomed.document}: {doomed.attempts} attempts then {doomed.status.value} "
          f"— {doomed.error}")

    # --- 9. the selection seam ---------------------------------------------
    print("== The same batch through two selection policies ==")
    spreads: dict[str, list[int]] = {}
    for selector in (FastestPrinterSelector(), LeastLoadedSelector()):
        clock6 = MutableClock()
        # Three identical devices, and one job at a time so the whole pool is idle at each
        # decision. That is the only situation in which the selection policy is visible at all.
        uniform = [Printer(f"p{i}", PrinterCapabilities(pages_per_minute=60), paper=1000)
                   for i in range(3)]
        room5 = PrintSpooler(uniform, selector, clock6)
        for index in range(6):
            room5.submit("ivy", f"doc-{index}", JobRequirements(pages=10))
            room5.advance_to(clock6.now + 60, clock6)
        spreads[selector.name] = [p.stats.pages_printed for p in room5.printers]
        assert room5.stats.completed == 6, room5.stats
        print(f"  {selector.name:<24} pages per printer: {spreads[selector.name]}")
    assert spreads["FastestPrinterSelector"] == [60, 0, 0], spreads
    assert spreads["LeastLoadedSelector"] == [20, 20, 20], spreads
    print("  ties on speed always pick the same device; least-loaded spreads the wear evenly")

    # --- 10. nearest printer, which needs a lookup the pool does not have --
    directory = {"ada": "floor-1", "bob": "floor-2"}
    room6, clock7 = build_room(NearestPrinterSelector(lambda owner: directory.get(owner, "")))
    upstairs = room6.submit("bob", "slides.pdf", JobRequirements(pages=2))
    room6.dispatch()
    assert room6.printer(upstairs.printer_id or "").location == "floor-2"
    print(f"  NearestPrinterSelector sent bob's job to {upstairs.printer_id} "
          f"({room6.printer(upstairs.printer_id or '').location})")

    # --- 11. contention: 8 threads spooling, every job printed exactly once -
    print("== 8 threads spooling 40 documents into one pool ==")
    room7, clock8 = build_room()
    for printer in room7.printers:
        printer.paper = 10_000
    submitted: list[str] = []
    submit_lock = threading.Lock()

    def spool(worker: int) -> None:
        for index in range(5):
            job = room7.submit(f"w{worker}", f"w{worker}-{index}", JobRequirements(pages=2))
            with submit_lock:
                submitted.append(job.job_id)

    threads = [threading.Thread(target=spool, args=(w,)) for w in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2.0)
    assert not any(t.is_alive() for t in threads)
    assert len(submitted) == 40 and len(set(submitted)) == 40, len(set(submitted))
    room7.advance_to(7200, clock8)
    completed = [j for j in submitted if room7.job(j).status is JobStatus.COMPLETED]
    printed_pages = sum(p.stats.pages_printed for p in room7.printers)
    assert len(completed) == 40, len(completed)
    assert printed_pages == 80, printed_pages
    assert room7.queue_depth == 0
    print(f"  {len(set(submitted))} distinct job ids, {len(completed)} completed, "
          f"{printed_pages} pages — no job printed twice")

    print("all spooler invariants hold")


if __name__ == "__main__":
    demo()
