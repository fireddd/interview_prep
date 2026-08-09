"""Extension 1 (SDE-1) — Retry somewhere else, and stop feeding the nearly-empty tray.

Two new `PrinterSelector` policies. Both drop into the seam the core file already opened: dispatch
filters the pool by capability and consumables, then asks the selector which survivor gets the job.
Neither policy needs a line of `solution.py` to change.

`PaperHeadroomSelector` picks the candidate with the most sheets left *after* the job. The core
demo's step 7 shows why: `FastestPrinterSelector` hands a ten-page document to a device with two
sheets in the tray, which is a legal choice — `can_print` was true when the decision was made — and
the job comes back requeued after burning those two sheets. Headroom is the policy that would
rather wait a bit than half-print.

`RetryElsewhereSelector` is the interesting one, and it is aimed at the README's starvation case.
`_requeue` puts a jammed job back in the queue, and dispatch immediately offers it to the same
idle, tie-breaking-by-id, still-jamming device. Three attempts later the job is FAILED without ever
having been shown to a healthy printer. The selector remembers which devices it has already handed
each job to and prefers one it has not tried yet, falling back to the full candidate list when it
has run out of fresh devices — a selector must always return a printer, so "avoid" is a preference,
never a veto.

The memory is bounded by in-flight work, not by history: entries hold the `PrintJob` itself and are
dropped lazily once that job reaches a terminal state.

Client contract delta: none. Both are `PrinterSelector` implementations, constructed by the caller
and passed to `PrintSpooler(...)` or `set_selector`. Every existing guarantee — capability
filtering, priority order, bounded retries — is untouched. What changes is only *which* eligible
device a job lands on, which the core file already documents as the selector's business.

    python3 problems/printer-spooler/extension_1_retry_elsewhere.py
"""

from __future__ import annotations

from typing import Sequence

from solution import (
    FastestPrinterSelector,
    JobStatus,
    JobRequirements,
    MutableClock,
    PrintJob,
    PrintSpooler,
    Printer,
    PrinterCapabilities,
    PrinterSelector,
)

TERMINAL = (JobStatus.COMPLETED, JobStatus.CANCELLED, JobStatus.FAILED)


class PaperHeadroomSelector(PrinterSelector):
    """Most sheets left after the job wins; ties broken by id so the choice is reproducible.

    `can_print` only asks whether the tray holds enough *right now*. Between the decision and
    `finish` somebody can pull sheets out, and the core file's own demo does exactly that. Choosing
    the roomiest tray does not make that impossible, it makes it unlikely, and it costs nothing
    when every device is well stocked.
    """

    def select(self, candidates: Sequence[Printer], job: PrintJob) -> Printer:
        return max(candidates,
                   key=lambda p: (p.paper - job.requirements.sheets, p.printer_id))


class RetryElsewhereSelector(PrinterSelector):
    """Prefer a device this job has not been tried on yet; delegate the choice among those.

    Composition rather than a subclass: the delegate keeps deciding what "best" means, and this
    class only narrows the candidate list first. Wrapping `FastestPrinterSelector` gives you
    "fastest healthy-so-far device"; wrapping `PaperHeadroomSelector` gives you "roomiest one I
    have not already jammed on".
    """

    def __init__(self, delegate: PrinterSelector | None = None) -> None:
        self._delegate = delegate or FastestPrinterSelector()
        self._tried: dict[str, tuple[PrintJob, list[str]]] = {}

    @property
    def name(self) -> str:
        return f"RetryElsewhere({self._delegate.name})"

    def select(self, candidates: Sequence[Printer], job: PrintJob) -> Printer:
        self._prune()
        _job, tried = self._tried.setdefault(job.job_id, (job, []))
        fresh = [p for p in candidates if p.printer_id not in tried]
        chosen = self._delegate.select(fresh or candidates, job)
        tried.append(chosen.printer_id)
        return chosen

    def history(self, job_id: str) -> list[str]:
        """Devices this job has been handed to, oldest first. Empty once the job is terminal."""
        entry = self._tried.get(job_id)
        return list(entry[1]) if entry else []

    def _prune(self) -> None:
        for job_id in [jid for jid, (job, _) in self._tried.items() if job.status in TERMINAL]:
            del self._tried[job_id]


def uniform_room(fault_on: str | None, selector: PrinterSelector,
                 ppm: int = 60, paper: int = 100) -> tuple[PrintSpooler, MutableClock]:
    """Three interchangeable printers, so the selector is the only thing deciding anything."""
    printers = [Printer(f"p{i}", PrinterCapabilities(pages_per_minute=ppm), paper=paper)
                for i in range(3)]
    if fault_on is not None:
        next(p for p in printers if p.printer_id == fault_on).fault = "paper jam in tray 2"
    clock = MutableClock()
    return PrintSpooler(printers, selector, clock), clock


def main() -> None:
    print("== Baseline: the core selector retries the jam onto the device that caused it ==")
    room, clock = uniform_room("p0", FastestPrinterSelector())
    doomed = room.submit("ada", "report.pdf", JobRequirements(pages=5))
    room.advance_to(300, clock)
    assert doomed.status is JobStatus.FAILED, doomed.status
    assert doomed.attempts == 3, doomed.attempts
    assert room.printer("p0").stats.jobs_failed == 3, room.printer("p0").stats.jobs_failed
    assert room.printer("p1").stats.jobs_completed == 0
    assert room.stats.requeued == 2 and room.stats.failed == 1, room.stats
    print(f"  {doomed.document}: {doomed.attempts} attempts, all on p0, ending {doomed.status.value}"
          f" — p1 and p2 were idle and healthy the whole time")

    print("== RetryElsewhereSelector: attempt two goes to a device we have not jammed on ==")
    selector = RetryElsewhereSelector(FastestPrinterSelector())
    room2, clock2 = uniform_room("p0", selector)
    survivor = room2.submit("ada", "report.pdf", JobRequirements(pages=5))
    room2.advance_to(300, clock2)
    assert survivor.status is JobStatus.COMPLETED, survivor.status
    assert survivor.attempts == 2, survivor.attempts
    assert survivor.printer_id == "p1", survivor.printer_id
    assert room2.printer("p0").stats.jobs_failed == 1, room2.printer("p0").stats.jobs_failed
    assert room2.printer("p1").stats.jobs_completed == 1
    assert room2.stats.requeued == 1 and room2.stats.failed == 0, room2.stats
    assert survivor.pages_printed == 5, survivor.pages_printed
    print(f"  {survivor.document}: p0 jammed once, then p1 printed it — "
          f"attempts={survivor.attempts}, status={survivor.status.value}")

    # The memory is dropped as soon as the job is terminal, so it tracks in-flight work only.
    assert selector.history(survivor.job_id) == ["p0", "p1"], selector.history(survivor.job_id)
    room2.submit("bob", "next.txt", JobRequirements(pages=1))
    room2.advance_to(360, clock2)
    assert selector.history(survivor.job_id) == [], "completed job should be forgotten"
    print("  memory pruned once the job completed: it is bounded by in-flight jobs, not history")

    print("== Preference, not veto: when every device has jammed, the job is still dispatched ==")
    all_bad = RetryElsewhereSelector(FastestPrinterSelector())
    room3, clock3 = uniform_room(None, all_bad)
    for printer in room3.printers:
        printer.fault = "fuser fault"
    lost = room3.submit("cara", "invoice.pdf", JobRequirements(pages=3))
    room3.advance_to(300, clock3)
    assert lost.status is JobStatus.FAILED, lost.status
    assert lost.attempts == 3, lost.attempts
    tried = [p.printer_id for p in room3.printers if p.stats.jobs_failed == 1]
    assert tried == ["p0", "p1", "p2"], tried
    assert room3.stats.failed == 1, room3.stats
    print(f"  three attempts spread over {tried}, then FAILED — bounded retries still bound it")

    print("== PaperHeadroomSelector: the roomiest tray, not the alphabetically first one ==")
    clock4 = MutableClock()
    almost_empty = Printer("almost-empty", PrinterCapabilities(pages_per_minute=60), paper=12)
    big = Printer("big", PrinterCapabilities(pages_per_minute=60), paper=500)
    fast_room = PrintSpooler([almost_empty, big], FastestPrinterSelector(), clock4)
    fast_pick = fast_room.submit("dan", "deck.pdf", JobRequirements(pages=10))
    fast_room.dispatch()
    assert fast_pick.printer_id == "almost-empty", fast_pick.printer_id

    clock5 = MutableClock()
    roomy_room = PrintSpooler(
        [Printer("almost-empty", PrinterCapabilities(pages_per_minute=60), paper=12),
         Printer("big", PrinterCapabilities(pages_per_minute=60), paper=500)],
        PaperHeadroomSelector(), clock5)
    roomy_pick = roomy_room.submit("dan", "deck.pdf", JobRequirements(pages=10))
    roomy_room.dispatch()
    assert roomy_pick.printer_id == "big", roomy_pick.printer_id
    roomy_room.advance_to(60, clock5)
    assert roomy_pick.status is JobStatus.COMPLETED
    assert roomy_room.printer("big").paper == 490, roomy_room.printer("big").paper
    assert roomy_room.printer("almost-empty").paper == 12
    print("  equal speed, equal capability: fastest picks 'almost-empty' (2 sheets spare), "
          "headroom picks 'big' (490 spare)")

    print("== The two compose: roomiest device that has not already jammed this job ==")
    combined = RetryElsewhereSelector(PaperHeadroomSelector())
    assert combined.name == "RetryElsewhere(PaperHeadroomSelector)", combined.name
    room4, clock6 = uniform_room("p2", combined, paper=100)
    room4.printer("p2").paper = 400          # roomiest, and jamming
    stubborn = room4.submit("eve", "manual.pdf", JobRequirements(pages=8))
    room4.dispatch()
    assert stubborn.printer_id == "p2", stubborn.printer_id
    room4.advance_to(300, clock6)
    assert stubborn.status is JobStatus.COMPLETED, stubborn.status
    assert stubborn.attempts == 2 and stubborn.printer_id == "p1", (stubborn.attempts,
                                                                    stubborn.printer_id)
    print(f"  headroom sent it to p2 (400 sheets), p2 jammed, retry avoided p2 and chose "
          f"{stubborn.printer_id}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
