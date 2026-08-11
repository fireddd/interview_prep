"""Extension 3 (Staff) — Half a document is already in the tray.

`_requeue` is one of the calmest methods in `solution.py`: a started job that did not finish goes
back on the heap and is tried again. It is calm because it reasons about a *job*, and a job is a
record in a dict. The thing it is actually retrying is thirty-seven sheets of paper that are
physically lying in an output tray on floor 2, and a retry prints them again.

For a payroll run that is thirty-seven wasted sheets. For a disciplinary letter it is a second copy
of a confidential document, in a tray, in a corridor, that nobody is expecting and nobody will
collect. The core file's contract never mentions this, because from inside the spooler it is
invisible: `Printer.finish` returns `(job, ok, error)` and a bool cannot describe a page.

What this adds:
  * `PageOracle` — the driver's honesty about how far it got, in three grades. EXACT reports a page
    number. BOUNDED reports a window ("somewhere between 33 and 41" — the engine committed pages
    the formatter had already handed over). OPAQUE reports nothing, which is what a network printer
    with a proprietary driver actually gives you.
  * `TrackingPrinter` — a `Printer` subclass that consults the oracle on every finish and appends an
    `Emission` to a shared ledger. `finish` is the only place the physical outcome is known, and it
    belongs to `Printer`, so this is a subclass and not a wrapper.
  * `Recovery` — a per-job declaration of which promise the owner wants, and `AccountableSpooler`,
    which enforces it in `_requeue`.

THE TENSION. Two promises a print system is expected to make:
  (A) *Completeness* — the document that ends up in the tray contains every page.
  (B) *No duplicates* — no page is ever emitted twice, because a second copy of page 12 is a
      confidentiality incident, not an inefficiency.
When a device dies mid-document and the driver cannot say where, these are not both satisfiable.
Restart from a page at or below the true last-good page and you get (A) at the cost of (B).
Restart above it and you get (B) at the cost of (A). The size of the trade is exactly the driver's
uncertainty window: zero for EXACT, `2w` for BOUNDED, the whole document for OPAQUE.

`solution.py` resolves this silently and always the same way — full reprint, completeness first,
duplicates unbounded and unreported. That is the right default for the memo and the wrong one for
the letter, and the client is never told which one it got.

THE RESOLUTION. The spooler stops promising an outcome it cannot observe and starts promising an
*accounting*. Concretely:
  1. The trade-off becomes the caller's, declared at submit as a `Recovery` policy, because only the
     caller knows whether the document is a memo or a dismissal.
  2. The spooler refuses what it cannot support. `Recovery.RESUME` in a room whose capable devices
     all have opaque drivers raises `UnprovableRecoveryError` at submit — the same shape as the
     core's `NoCapablePrinterError`, extended from a capability of the happy path (colour, duplex,
     paper) to a capability of the *failure* path. A spooler that accepted it would be promising
     page-level recovery on hardware that cannot do page-level anything.
  3. Every attempt appends an emission record with a trusted lower bound and a possible upper bound.
     `ABANDON` failures name the device and the page range a human has to go and shred. The ledger
     is the deliverable: "we do not know" is an acceptable answer, "we did not record it" is not.

Client contract delta:
  * `submit(..., recovery=...)` is new and defaults to `Recovery.REPRINT`, which is bit-for-bit the
    core behaviour. Existing callers see no change.
  * A `RESUME` job's `requirements.pages` is rewritten to the *remaining* pages while it waits for
    its retry, and restored when the job reaches a terminal state. `original_requirements(job_id)`
    is authoritative throughout. This is the ugly part of the design and it is deliberate: dispatch,
    `can_print` and `seconds_for` all read `requirements`, and a resumed job genuinely is smaller.
  * An `ABANDON` job can reach FAILED on attempt 1, before `MAX_ATTEMPTS`. Bounded retries became
    an upper bound rather than a target.
  * `spooler.ledger(job_id)` is part of the contract now: a completed job says how many pages were
    emitted twice, and a failed one says what is sitting in which tray.

Scope: the ledger counts pages of a single copy (`copies=1`) and simplex sheets. Multi-copy resume
needs a per-copy cursor — the same design with a second index, and out of scope here.

    python3 problems/printer-spooler/extension_3_partial_output.py
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, replace
from enum import Enum
from typing import Callable, Iterable

from solution import (
    FastestPrinterSelector,
    JobRequirements,
    JobStatus,
    MutableClock,
    PrintJob,
    PrintSpooler,
    Printer,
    PrinterCapabilities,
    PrinterSelector,
    PrinterState,
    Priority,
    SpoolerError,
)


class UnprovableRecoveryError(SpoolerError):
    """The room cannot support the recovery the caller asked for — reject at submit time."""


# ---------------------------------------------------------------------------
# How honest is the driver?
# ---------------------------------------------------------------------------


class Fidelity(Enum):
    EXACT = "exact"        # the driver names the last page it committed
    BOUNDED = "bounded"    # the driver names a window containing it
    OPAQUE = "opaque"      # the driver says nothing


class PageOracle(ABC):
    """Translates 'the device stopped' into 'pages [low, high] may have reached the tray'.

    `emitted` is the ground truth, which only the demo knows. An oracle models how much of that
    truth the driver is willing to state, which is the whole problem.
    """

    fidelity: Fidelity

    @abstractmethod
    def report(self, emitted: int, total: int) -> tuple[int, int]: ...


class ExactOracle(PageOracle):
    fidelity = Fidelity.EXACT

    def report(self, emitted: int, total: int) -> tuple[int, int]:
        return emitted, emitted


class BoundedOracle(PageOracle):
    """A window of +/- `window` pages: the engine and the formatter disagree by a buffer's worth."""

    fidelity = Fidelity.BOUNDED

    def __init__(self, window: int) -> None:
        self.window = window

    def report(self, emitted: int, total: int) -> tuple[int, int]:
        return max(0, emitted - self.window), min(total, emitted + self.window)


class OpaqueOracle(PageOracle):
    """'Somewhere between nothing and everything.' Not a joke — this is the common case."""

    fidelity = Fidelity.OPAQUE

    def report(self, emitted: int, total: int) -> tuple[int, int]:
        return 0, total


# ---------------------------------------------------------------------------
# The ledger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Emission:
    """One device's contribution to one document, in the *original* document's page numbers."""

    printer_id: str
    attempt: int
    first_page: int
    emitted_to: int      # ground truth; recorded for the demo to grade policies, never read by
                         # the spooler, because no real driver would supply it
    trusted_to: int      # the driver will stand behind pages first_page..trusted_to
    possible_to: int     # pages up to here may be in the tray

    @property
    def certain(self) -> bool:
        return self.trusted_to == self.possible_to

    def describe(self) -> str:
        if self.possible_to < self.first_page:
            return f"{self.printer_id}: nothing emitted"
        if self.certain:
            return f"{self.printer_id}: pages {self.first_page}-{self.trusted_to}"
        if self.trusted_to < self.first_page:
            return f"{self.printer_id}: nothing certain, up to page {self.possible_to} possible"
        return (f"{self.printer_id}: pages {self.first_page}-{self.trusted_to} certain, "
                f"up to {self.possible_to} possible")


@dataclass(slots=True)
class Ledger:
    """Every page that any device may have put in a tray for one job."""

    total_pages: int
    emissions: list[Emission]

    @property
    def trusted_pages(self) -> int:
        return max((e.trusted_to for e in self.emissions), default=0)

    def _counts(self) -> Counter[int]:
        counts: Counter[int] = Counter()
        for emission in self.emissions:
            counts.update(range(emission.first_page, emission.emitted_to + 1))
        return counts

    @property
    def duplicated(self) -> int:
        """Pages that physically came out of a device more than once."""
        return sum(1 for page, n in self._counts().items() if n > 1)

    @property
    def missing(self) -> int:
        """Pages of the original document that never came out at all."""
        counts = self._counts()
        return sum(1 for page in range(1, self.total_pages + 1) if counts[page] == 0)

    @property
    def sheets_used(self) -> int:
        return sum(self._counts().values())

    def shred_list(self) -> list[str]:
        return [e.describe() for e in self.emissions if e.possible_to >= e.first_page]


class Book:
    """Job id -> ledger. Owned by the spooler, written by the printers."""

    def __init__(self) -> None:
        self._ledgers: dict[str, Ledger] = {}

    def record(self, job: PrintJob, emission: Emission, total_pages: int) -> None:
        ledger = self._ledgers.setdefault(job.job_id, Ledger(total_pages, []))
        ledger.emissions.append(emission)

    def ledger(self, job_id: str) -> Ledger:
        return self._ledgers.setdefault(job_id, Ledger(0, []))


# ---------------------------------------------------------------------------
# A printer that admits what it did
# ---------------------------------------------------------------------------


class TrackingPrinter(Printer):
    """`Printer` plus a driver oracle and a ledger entry per finish.

    Subclass rather than wrapper: `finish` is the only moment at which the physical outcome exists,
    and it is a `Printer` method that the spooler calls directly.
    """

    def __init__(self, printer_id: str, capabilities: PrinterCapabilities, oracle: PageOracle,
                 paper: int = 500, location: str = "floor-1",
                 jam_after: int = 0) -> None:
        super().__init__(printer_id, capabilities, paper=paper, location=location)
        self.oracle = oracle
        self.jam_after = jam_after      # pages already out when the injected fault bites
        self._book: Book | None = None
        self._offset_of: Callable[[PrintJob], int] = lambda job: 0

    @property
    def fidelity(self) -> Fidelity:
        return self.oracle.fidelity

    def attach(self, book: Book, offset_of: Callable[[PrintJob], int]) -> None:
        self._book, self._offset_of = book, offset_of

    def finish(self, now: float) -> tuple[PrintJob, bool, str | None]:
        job = self.current
        assert job is not None, "finish called on an idle printer"
        paper_before = self.paper
        offset = self._offset_of(job)
        remaining = job.requirements.total_pages
        result = super().finish(now)
        _job, ok, _error = result
        if ok:
            emitted = remaining
        elif self.state is PrinterState.OUT_OF_PAPER:
            emitted = min(paper_before, job.requirements.sheets)
        else:
            # A jam. The core leaves the tray untouched because it cannot know; this device can,
            # so charge the paper that physically went through.
            emitted = min(self.jam_after, remaining, self.paper)
            self.paper -= emitted
            self.stats.pages_printed += emitted
        low, high = self.oracle.report(emitted, remaining)
        emission = Emission(
            printer_id=self.printer_id,
            attempt=job.attempts,
            first_page=offset + 1,
            emitted_to=offset + emitted,
            trusted_to=offset + low,
            possible_to=offset + high,
        )
        if self._book is not None:
            self._book.record(job, emission, offset + remaining)
        return result


# ---------------------------------------------------------------------------
# What the owner wants us to promise
# ---------------------------------------------------------------------------


class Recovery(Enum):
    """Which of the two unsatisfiable promises this document would rather have.

    REPRINT  — completeness first. Retry the whole document; duplicates are accepted and counted.
               The core file's behaviour, now written down and measured.
    RESUME   — completeness *and* a bounded duplicate count. Restart from the last page the driver
               will stand behind, so the overlap is exactly the driver's uncertainty window: zero
               on an EXACT device. Requires such a device to exist, or submit refuses.
    ABANDON  — no duplicates, ever. If anything may already be in a tray the job fails on the spot
               with a shred list, and the owner resubmits by hand once the paper is destroyed.
               The document may be incomplete; that is the price and it is stated up front.
    """

    REPRINT = "reprint"
    RESUME = "resume"
    ABANDON = "abandon"


class AccountableSpooler(PrintSpooler):
    """`PrintSpooler` that knows how far a failed job got and what it promised about it."""

    def __init__(self, printers: Iterable[Printer], selector: PrinterSelector | None = None,
                 clock: Callable[[], float] | None = None) -> None:
        super().__init__(printers, selector, clock)
        self._book = Book()
        self._policy: dict[str, Recovery] = {}
        self._offset: dict[str, int] = {}
        self._original: dict[str, JobRequirements] = {}
        for printer in self._printers.values():
            if isinstance(printer, TrackingPrinter):
                printer.attach(self._book, lambda job: self._offset.get(job.job_id, 0))

    # -- introspection ------------------------------------------------------
    def ledger(self, job_id: str) -> Ledger:
        return self._book.ledger(job_id)

    def policy(self, job_id: str) -> Recovery:
        return self._policy.get(job_id, Recovery.REPRINT)

    def original_requirements(self, job_id: str) -> JobRequirements:
        return self._original.get(job_id) or self.job(job_id).requirements

    def _can_resume(self, requirements: JobRequirements) -> bool:
        return any(isinstance(p, TrackingPrinter) and p.fidelity is not Fidelity.OPAQUE
                   and p.capabilities.satisfies(requirements)
                   for p in self._printers.values())

    # -- submission ---------------------------------------------------------
    def submit(self, owner: str, document: str, requirements: JobRequirements,
               priority: Priority = Priority.NORMAL,
               recovery: Recovery = Recovery.REPRINT) -> PrintJob:
        with self._lock:
            if recovery is Recovery.RESUME and not self._can_resume(requirements):
                self.stats.rejected += 1
                raise UnprovableRecoveryError(
                    "no capable printer reports page-level progress; "
                    "use REPRINT (duplicates) or ABANDON (gaps) and choose which you can live with")
            job = super().submit(owner, document, requirements, priority)
            self._policy[job.job_id] = recovery
            self._original[job.job_id] = requirements
            return job

    # -- the interesting method --------------------------------------------
    def _requeue(self, job: PrintJob, reason: str) -> None:
        ledger = self._book.ledger(job.job_id)
        last = ledger.emissions[-1] if ledger.emissions else None
        policy = self.policy(job.job_id)
        original = self._original.get(job.job_id, job.requirements)

        if last is None or policy is Recovery.REPRINT:
            super()._requeue(job, reason)                 # unchanged core behaviour
            return

        if policy is Recovery.ABANDON:
            if last.possible_to < last.first_page:
                super()._requeue(job, reason)             # nothing came out: a retry is safe
                return
            job.printer_id = None
            job.status = JobStatus.FAILED
            job.finished_at = self._clock()
            job.pages_printed = last.trusted_to
            job.error = (f"{reason}; abandoned to avoid reprinting confidential pages — "
                         f"collect and shred: {'; '.join(ledger.shred_list())}")
            self.stats.failed += 1
            self._log(f"{job.job_id} ABANDONED after attempt {job.attempts}: {job.error}")
            return

        # RESUME: believe the lower bound, never the upper one. Believing the upper bound would
        # drop the pages between them on the floor, and a missing page is silent while a duplicate
        # page is at least visible in the tray.
        trusted = max(self._offset.get(job.job_id, 0), last.trusted_to)
        remaining = original.total_pages - trusted
        if remaining <= 0:
            job.status = JobStatus.COMPLETED                # the driver says it all came out
            job.finished_at = self._clock()
            job.pages_printed = original.total_pages
            job.requirements = original
            self.stats.completed += 1
            self._log(f"{job.job_id} was already complete when {reason}")
            return
        self._offset[job.job_id] = trusted
        job.requirements = replace(original, pages=remaining)
        job.pages_printed = trusted
        self._log(f"{job.job_id} resuming at page {trusted + 1} of {original.total_pages} "
                  f"({reason})")
        super()._requeue(job, reason)

    def _complete(self, printer: Printer, now: float) -> None:
        job = printer.current
        super()._complete(printer, now)
        if job is None or job.status not in (JobStatus.COMPLETED, JobStatus.FAILED):
            return
        original = self._original.get(job.job_id)
        if original is None:
            return
        job.requirements = original                 # the caller asked for the whole document
        if job.status is JobStatus.COMPLETED:
            job.pages_printed = original.total_pages


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


PAGES = 80
FAILS_AT = 37


def room(oracle: PageOracle, *, jam: bool = False) -> tuple[AccountableSpooler, MutableClock]:
    """`p-doomed` dies partway through the first job; `p-ok` is healthy and slower to be picked.

    Ids matter: `FastestPrinterSelector` breaks its speed tie by id, so `p-doomed` gets the first
    attempt and the retry lands on `p-ok` because the failure took `p-doomed` out of rotation.
    """
    doomed = TrackingPrinter("p-doomed", PrinterCapabilities(pages_per_minute=60), oracle,
                             paper=500, jam_after=FAILS_AT)
    if jam:
        doomed.fault = "fuser jam"
    healthy = TrackingPrinter("p-ok", PrinterCapabilities(pages_per_minute=60), ExactOracle(),
                              paper=500)
    clock = MutableClock()
    return AccountableSpooler([doomed, healthy], FastestPrinterSelector(), clock), clock


def starve_the_tray(spooler: AccountableSpooler) -> None:
    """Somebody empties the tray after dispatch — the core file's own trick, step 7."""
    spooler.printer("p-doomed").paper = FAILS_AT


def main() -> None:
    print("== REPRINT (the core's silent default), now measured ==")
    spooler, clock = room(ExactOracle())
    memo = spooler.submit("ada", "memo.pdf", JobRequirements(pages=PAGES))
    spooler.dispatch()
    assert memo.printer_id == "p-doomed", memo.printer_id
    starve_the_tray(spooler)
    spooler.advance_to(600, clock)
    ledger = spooler.ledger(memo.job_id)
    assert memo.status is JobStatus.COMPLETED and memo.printer_id == "p-ok", memo.status
    assert memo.attempts == 2, memo.attempts
    assert ledger.duplicated == 37, ledger.duplicated
    assert ledger.missing == 0, ledger.missing
    assert ledger.sheets_used == 117, ledger.sheets_used
    assert spooler.printer("p-doomed").paper == 0 and spooler.printer("p-ok").paper == 420
    print(f"  {memo.document}: complete, but {ledger.duplicated} pages came out twice and "
          f"{ledger.sheets_used} sheets were used to print an {PAGES}-page document")
    print(f"    ledger: {ledger.shred_list()}")

    print("== RESUME on an EXACT driver: exactly once ==")
    spooler2, clock2 = room(ExactOracle())
    payroll = spooler2.submit("bob", "payroll.pdf", JobRequirements(pages=PAGES),
                              recovery=Recovery.RESUME)
    spooler2.dispatch()
    starve_the_tray(spooler2)
    spooler2.advance_to(90, clock2)          # p-doomed died at t=80s, the retry is already running
    assert payroll.status is JobStatus.PRINTING and payroll.printer_id == "p-ok"
    assert payroll.requirements.pages == 43, payroll.requirements.pages
    assert spooler2.original_requirements(payroll.job_id).pages == 80
    spooler2.advance_to(600, clock2)
    ledger2 = spooler2.ledger(payroll.job_id)
    assert payroll.status is JobStatus.COMPLETED, payroll.status
    assert payroll.attempts == 2 and payroll.printer_id == "p-ok"
    assert ledger2.duplicated == 0, ledger2.duplicated
    assert ledger2.missing == 0, ledger2.missing
    assert ledger2.sheets_used == 80, ledger2.sheets_used
    assert payroll.pages_printed == 80, payroll.pages_printed
    assert payroll.requirements.pages == 80, "the original requirements are restored"
    print(f"  {payroll.document}: p-doomed did 1-37, p-ok did 38-80 — {ledger2.sheets_used} sheets, "
          f"{ledger2.duplicated} duplicates, {ledger2.missing} missing")

    print("== RESUME on a BOUNDED driver: the overlap is the uncertainty window ==")
    spooler3, clock3 = room(BoundedOracle(window=4))
    report = spooler3.submit("cara", "board-pack.pdf", JobRequirements(pages=PAGES),
                             recovery=Recovery.RESUME)
    spooler3.dispatch()
    starve_the_tray(spooler3)
    spooler3.advance_to(600, clock3)
    ledger3 = spooler3.ledger(report.job_id)
    assert report.status is JobStatus.COMPLETED, report.status
    assert ledger3.duplicated == 4, ledger3.duplicated
    assert ledger3.missing == 0, ledger3.missing
    assert ledger3.sheets_used == 84, ledger3.sheets_used
    assert ledger3.emissions[0].trusted_to == 33 and ledger3.emissions[0].possible_to == 41
    print(f"  driver said 'pages 33-41, somewhere': resumed at 34, so pages 34-37 printed twice — "
          f"{ledger3.duplicated} duplicates, {ledger3.missing} missing")
    print("    believing the upper bound instead would have lost pages 38-41 silently; "
          "a duplicate is at least visible in the tray")

    print("== ABANDON on an OPAQUE driver: no second copy, and a shred list ==")
    spooler4, clock4 = room(OpaqueOracle(), jam=True)
    letter = spooler4.submit("dan", "dismissal.pdf", JobRequirements(pages=PAGES),
                             recovery=Recovery.ABANDON)
    spooler4.dispatch()
    spooler4.advance_to(600, clock4)
    ledger4 = spooler4.ledger(letter.job_id)
    assert letter.status is JobStatus.FAILED, letter.status
    assert letter.attempts == 1, letter.attempts          # not MAX_ATTEMPTS: it stopped on purpose
    assert spooler4.stats.failed == 1 and spooler4.stats.requeued == 0, spooler4.stats
    assert ledger4.duplicated == 0, ledger4.duplicated
    assert ledger4.missing == 43, ledger4.missing         # 37 of 80 pages physically emitted
    assert ledger4.trusted_pages == 0, ledger4.trusted_pages
    assert spooler4.printer("p-ok").stats.jobs_completed == 0, "it must not have been reprinted"
    assert ledger4.shred_list() == ["p-doomed: nothing certain, up to page 80 possible"], \
        ledger4.shred_list()
    assert "shred" in (letter.error or ""), letter.error
    print(f"  {letter.document}: {letter.status.value} on attempt {letter.attempts}, "
          f"{ledger4.duplicated} duplicates, {ledger4.missing} pages never printed")
    print(f"    told the owner: {letter.error}")

    print("== ABANDON only abandons when something may already be out ==")
    spooler5, clock5 = room(ExactOracle())
    clean = spooler5.submit("eve", "offer.pdf", JobRequirements(pages=PAGES),
                            recovery=Recovery.ABANDON)
    spooler5.dispatch()
    spooler5.printer("p-doomed").paper = 0               # empty before the first page landed
    spooler5.advance_to(600, clock5)
    ledger5 = spooler5.ledger(clean.job_id)
    assert clean.status is JobStatus.COMPLETED, clean.status
    assert clean.attempts == 2 and clean.printer_id == "p-ok"
    assert ledger5.duplicated == 0 and ledger5.missing == 0
    assert ledger5.sheets_used == 80, ledger5.sheets_used
    print(f"  an EXACT driver proved nothing came out, so the retry was safe: "
          f"{clean.document} completed with {ledger5.duplicated} duplicates")
    print("    the same job on the opaque device could not be retried — that is what the "
          "no-duplicate promise costs")

    print("== The room refuses a promise it cannot keep ==")
    spooler6, _clock6 = room(OpaqueOracle())
    spooler6.printer("p-ok").oracle = OpaqueOracle()
    try:
        spooler6.submit("frank", "contract.pdf", JobRequirements(pages=PAGES),
                        recovery=Recovery.RESUME)
        raise AssertionError("RESUME is not supportable with only opaque drivers")
    except UnprovableRecoveryError as exc:
        assert spooler6.stats.rejected == 1, spooler6.stats
        assert spooler6.stats.submitted == 0, spooler6.stats
        print(f"  UnprovableRecoveryError: {exc}")

    # ...and the default is untouched, so every existing caller keeps the core's behaviour.
    fallback = spooler6.submit("frank", "contract.pdf", JobRequirements(pages=PAGES))
    assert spooler6.policy(fallback.job_id) is Recovery.REPRINT
    assert spooler6.stats.submitted == 1, spooler6.stats
    print(f"  same document with the default policy is accepted: "
          f"{spooler6.policy(fallback.job_id).value}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
