"""Extension 3 (Staff) — what the bed queue actually promises, and what an override costs.

Adds a waiting list in front of `admissions.admit`, an explicit published promise about how long
each acuity band waits, two orderings that honour that promise differently, and a clinician
override that is *modelled* rather than pretended away.

The pieces:

* `Ticket` — an arrival that could not be given a bed. It carries the deadline the hospital
  promised it, not just the acuity it arrived with.
* `QueueOrder` — Strategy, alongside the existing `BedAllocationPolicy` and `DoctorMatcher` seams.
  `StrictAcuityOrder` is what everybody says they want: always serve the sickest. `DeadlineOrder`
  serves the earliest promise-deadline first, which is the same thing when the ward is calm and a
  very different thing when it is not.
* `WaitingList.override(ticket, clinician, reason)` — a clinician moves someone to the front. It
  is budgeted, it is audited in the overridden patient's record *and in the record of everyone it
  jumped*, and the breach it later causes is attributed to it rather than to bad luck.

Client-contract delta — this is the tier that renegotiates rather than extends.

* `admit` promises: allocate, or raise `NoBedAvailableError` with **nothing moved**. That is a
  final answer, and a caller may treat it as one. `WaitingList.arrive` returns `Admission |
  Ticket` and **never raises** `NoBedAvailableError`. "No" becomes "not yet", and the obligation
  moves from the caller to the hospital. Callers must branch on the return type, and a `Ticket`
  is a claim on the hospital that outlives the call.
* The queue publishes a **bounded wait per band**, not an order. It does *not* promise that a
  sicker patient is always served before a less sick one — under `DeadlineOrder` a patient who has
  waited out an elective promise is served ahead of an urgent arrival whose promise has not yet
  expired. Anyone reading a serve log as a triage ranking will misread it.
* Breaches are reported, not hidden: `breach_report()` splits them into `capacity` (the hospital
  did not have a bed) and `override` (a clinician spent someone else's wait). A queue that cannot
  say which is which cannot be argued with.
* Untouched: `admit` still does the allocation, still under its own lock, still with preemption
  as a policy decision. The queue only decides *who calls it next*.

Run: python3 problems/hospital-management/extension_3_queue_promise.py
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Sequence

from solution import (
    Admission,
    AdmissionService,
    Hospital,
    HospitalError,
    ManualClock,
    NoBedAvailableError,
    NoPreemptionPolicy,
    PatientRegistry,
    Clock,
    Triage,
    Ward,
    WardType,
)


class OverrideRefused(HospitalError):
    """A clinician has spent their override budget for this shift."""


# The promise, per band. Zero for CRITICAL is not decoration: it says a critical arrival is owed a
# bed *now*, so any wait at all is a breach the hospital has to answer for.
DEFAULT_PATIENCE: Mapping[Triage, timedelta] = {
    Triage.CRITICAL: timedelta(0),
    Triage.URGENT: timedelta(hours=1),
    Triage.STANDARD: timedelta(hours=4),
    Triage.ELECTIVE: timedelta(hours=8),
}


@dataclass(slots=True)
class Ticket:
    """A patient waiting for a bed, and the promise they are holding the hospital to."""

    ticket_id: str
    patient_id: str
    ward_type: WardType
    triage: Triage
    arrived_at: datetime
    deadline: datetime
    reason: str = ""
    served_at: datetime | None = None
    admission: Admission | None = None
    deferred_count: int = 0                 # times an override pushed this ticket back
    overridden_by: str | None = None
    override_seq: int | None = None

    @property
    def waiting(self) -> bool:
        return self.served_at is None

    def waited(self, now: datetime) -> timedelta:
        return (self.served_at or now) - self.arrived_at

    def overrun(self, now: datetime) -> timedelta:
        """How far past the promise this ticket went. Zero if it is still inside it."""
        end = self.served_at or now
        return max(end - self.deadline, timedelta(0))


# ---------------------------------------------------------------------------
# Strategy seam 3: what the queue serves next
# ---------------------------------------------------------------------------


class QueueOrder(ABC):
    """Given a waiting ticket, produce a sort key. Lowest key is served first."""

    @abstractmethod
    def key(self, ticket: Ticket, now: datetime) -> tuple[object, ...]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class StrictAcuityOrder(QueueOrder):
    """Always the sickest, ties broken by arrival. The rule everyone assumes is in force.

    It is defensible for exactly as long as the arrival rate of sick patients is below the rate
    beds come free. Above that line it does not degrade, it starves: a standard or elective
    patient is never served, at all, ever, and no single decision in the log looks wrong.
    """

    def key(self, ticket: Ticket, now: datetime) -> tuple[object, ...]:
        return (-int(ticket.triage), ticket.arrived_at, ticket.ticket_id)


class DeadlineOrder(QueueOrder):
    """Earliest promise-deadline first. Acuity becomes patience rather than rank.

    This is the resolution to the starvation problem and it is not free: it will sometimes serve a
    less sick patient before a sicker one, which is exactly the behaviour a clinician will call
    wrong when they see it. The defence is that the deadline *came from* the acuity — an urgent
    patient is owed a bed within an hour and an elective within eight — so a queue that jumps an
    elective ahead at hour eight has not stopped caring about acuity, it has finished paying the
    debt acuity created. Under any load the ward can survive, it is indistinguishable from strict
    acuity; the difference only appears where strict acuity would have abandoned somebody.
    """

    def key(self, ticket: Ticket, now: datetime) -> tuple[object, ...]:
        return (ticket.deadline, -int(ticket.triage), ticket.ticket_id)


# ---------------------------------------------------------------------------
# The waiting list
# ---------------------------------------------------------------------------


class WaitingList:
    """Turns `NoBedAvailableError` into a ticket, and decides who that ticket queues behind.

    Composition over `AdmissionService`: the allocation, its lock and its invariants are unchanged
    and every placement still goes through `admit`. What this owns is ordering, the promise, and
    the audit trail for overriding it. It borrows the service's reentrant lock so that
    "pick the next ticket" and "allocate the bed" cannot be split by another thread — choosing a
    winner and then racing to claim the bed for them is the same time-of-check bug the core
    already solved for a single admission.
    """

    __slots__ = ("_service", "_registry", "_clock", "_order", "_patience", "_budget",
                 "_tickets", "_ids", "_override_seq", "_spent", "overrides", "deferrals")

    def __init__(self, service: AdmissionService, registry: PatientRegistry, clock: Clock,
                 order: QueueOrder, patience: Mapping[Triage, timedelta] = DEFAULT_PATIENCE,
                 override_budget: int = 1) -> None:
        self._service = service
        self._registry = registry
        self._clock = clock
        self._order = order
        self._patience = dict(patience)
        self._budget = override_budget
        self._tickets: dict[str, Ticket] = {}
        self._ids = itertools.count(1)
        self._override_seq = itertools.count(1)
        self._spent: dict[str, int] = {}
        self.overrides = 0
        self.deferrals = 0

    @property
    def _lock(self) -> threading.RLock:
        return self._service._lock                       # noqa: SLF001 - see class docstring

    def promise(self) -> str:
        """The sentence the hospital is willing to have read back to it in a complaint."""
        bands = ", ".join(f"{t.name.lower()} within {int(p.total_seconds() // 60)}m"
                          for t, p in sorted(self._patience.items(), key=lambda kv: -int(kv[0])))
        return (f"{bands}. Not a serving order: a patient inside their promise may be passed. "
                f"Every breach is reported and attributed.")

    # -- arrival -------------------------------------------------------------
    def arrive(self, patient_id: str, ward_type: WardType, triage: Triage,
               reason: str = "") -> Admission | Ticket:
        """Admit now, or issue a ticket. Never raises `NoBedAvailableError`."""
        with self._lock:
            now = self._clock()
            try:
                return self._service.admit(patient_id, ward_type, triage)
            except NoBedAvailableError:
                pass
            ticket = Ticket(f"T{next(self._ids):04d}", patient_id, ward_type, triage, now,
                            now + self._patience[triage], reason)
            self._tickets[ticket.ticket_id] = ticket
            self._registry.get(patient_id).append(
                now, "bed-queued",
                f"{triage.name.lower()} {ward_type.value} bed promised by {ticket.deadline:%d %b %H:%M}")
            return ticket

    # -- reads ---------------------------------------------------------------
    def waiting(self) -> list[Ticket]:
        with self._lock:
            now = self._clock()
            return sorted((t for t in self._tickets.values() if t.waiting), key=self._key_of(now))

    def ticket(self, ticket_id: str) -> Ticket:
        return self._tickets[ticket_id]

    def _key_of(self, now: datetime):
        def key(ticket: Ticket) -> tuple[object, ...]:
            # An override is a separate lane, not a bigger number in the same lane. Folding it
            # into the acuity or the deadline would make the log unreadable afterwards: you could
            # no longer tell a genuinely sick patient from an overridden one.
            if ticket.override_seq is not None:
                return (0, ticket.override_seq)
            return (1, *self._order.key(ticket, now))
        return key

    # -- serving -------------------------------------------------------------
    def serve(self) -> list[Ticket]:
        """Fill every bed that is free right now, in queue order. Returns the tickets served."""
        with self._lock:
            now = self._clock()
            served: list[Ticket] = []
            for ticket in sorted((t for t in self._tickets.values() if t.waiting),
                                 key=self._key_of(now)):
                try:
                    admission = self._service.admit(ticket.patient_id, ticket.ward_type,
                                                    ticket.triage)
                except NoBedAvailableError:
                    continue                             # ward full for this one; try the next
                ticket.served_at = now
                ticket.admission = admission
                self._registry.get(ticket.patient_id).append(
                    now, "bed-served",
                    f"{admission.bed_id} after {ticket.waited(now).total_seconds() / 3600:.1f}h"
                    f"{' (past promise)' if ticket.overrun(now) else ''}")
                served.append(ticket)
            return served

    # -- the override --------------------------------------------------------
    def override(self, ticket_id: str, clinician: str, reason: str) -> Ticket:
        """Move a ticket to the front. Budgeted, audited, and charged to the people it passes.

        Modelling this at all is the decision. Clinicians override queues — the triage number was
        taken twenty minutes ago by someone who had not seen the latest bloods, and the registrar
        standing in front of the patient knows something the enum does not. A system that refuses
        to represent the override does not prevent it; it just moves it to a phone call, and then
        the queue's own log becomes fiction and nobody can audit anything.

        So it is legal, and it costs. The budget makes it scarce, the entry in *the passed
        patients'* records makes it visible to the people who paid for it, and the attribution in
        `breach_report` stops a ward blaming capacity for a wait it chose to create.
        """
        with self._lock:
            ticket = self._tickets[ticket_id]
            now = self._clock()
            record = self._registry.get(ticket.patient_id)
            if not ticket.waiting:
                raise HospitalError(f"{ticket_id} was already served at {ticket.served_at}")
            remaining = self._spent.get(clinician, self._budget)
            if remaining <= 0:
                record.append(now, "override-refused",
                              f"{clinician} has no override budget left: {reason}")
                raise OverrideRefused(
                    f"{clinician} has already used {self._budget} override(s) this shift")
            self._spent[clinician] = remaining - 1

            key = self._key_of(now)
            passed = [t for t in self._tickets.values()
                      if t.waiting and t.ticket_id != ticket_id and key(t) < key(ticket)]
            ticket.overridden_by = clinician
            ticket.override_seq = next(self._override_seq)
            self.overrides += 1
            record.append(now, "override", f"{clinician} moved to front of queue: {reason}")
            for other in passed:
                other.deferred_count += 1
                self.deferrals += 1
                self._registry.get(other.patient_id).append(
                    now, "deferred",
                    f"passed in the queue by {clinician}'s override "
                    f"(promise {other.deadline:%d %b %H:%M})")
            return ticket

    def override_budget(self, clinician: str) -> int:
        return self._spent.get(clinician, self._budget)

    # -- honesty about the promise ------------------------------------------
    def breaches(self) -> list[Ticket]:
        with self._lock:
            now = self._clock()
            return sorted((t for t in self._tickets.values() if t.overrun(now) > timedelta(0)),
                          key=lambda t: t.ticket_id)

    def breach_report(self) -> dict[str, int]:
        """Split breaches by cause. A queue that cannot say why it broke cannot be argued with."""
        report = {"capacity": 0, "override": 0}
        for ticket in self.breaches():
            report["override" if ticket.deferred_count else "capacity"] += 1
        return report

    def worst_overrun(self) -> timedelta:
        now = self._clock()
        return max((t.overrun(now) for t in self._tickets.values()), default=timedelta(0))


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, 2, hour, minute)


@dataclass(frozen=True, slots=True)
class Arrival:
    at: datetime
    name: str
    triage: Triage


#: One ward round, replayed identically against both orderings. Beds come free at 10:00, 12:00,
#: 14:00, 16:00 and 18:00 — one every two hours, while urgent patients arrive every two hours.
#: That is the load at which the two orderings stop agreeing.
ARRIVALS: Sequence[Arrival] = (
    Arrival(_dt(8, 0), "Elsie (elective)", Triage.ELECTIVE),
    Arrival(_dt(9, 0), "Umar (urgent)", Triage.URGENT),
    Arrival(_dt(11, 0), "Uma (urgent)", Triage.URGENT),
    Arrival(_dt(13, 0), "Ugo (urgent)", Triage.URGENT),
    Arrival(_dt(15, 30), "Ulla (urgent)", Triage.URGENT),
    Arrival(_dt(17, 0), "Uri (urgent)", Triage.URGENT),
)
BED_FREES: Sequence[datetime] = (_dt(10, 0), _dt(12, 0), _dt(14, 0), _dt(16, 0), _dt(18, 0))


def _replay(order: QueueOrder) -> tuple[WaitingList, dict[str, str], list[str]]:
    """Run the identical ward round against one ordering. Returns the queue and the serve log."""
    clock = ManualClock(_dt(8, 0))
    hospital = Hospital(clock, NoPreemptionPolicy())
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=1))
    queue = WaitingList(hospital.admissions, hospital.patients, clock, order)

    resident = hospital.register_patient("Resident", datetime(1970, 1, 1))
    holder = hospital.admissions.admit(resident.patient_id, WardType.GENERAL, Triage.STANDARD)
    names: dict[str, str] = {}
    served: list[str] = []
    pending = list(ARRIVALS)
    frees = list(BED_FREES)
    current = holder

    while pending or frees:
        next_at = min([a.at for a in pending] + [f for f in frees])
        # The demo owns time: it steps the clock to the next event. No sleeps anywhere.
        clock.advance(seconds=(next_at - clock()).total_seconds())
        for arrival in [a for a in pending if a.at == next_at]:
            pending.remove(arrival)
            record = hospital.register_patient(arrival.name, datetime(1980, 1, 1))
            names[record.patient_id] = arrival.name
            outcome = queue.arrive(record.patient_id, WardType.GENERAL, arrival.triage)
            assert isinstance(outcome, Ticket), f"{arrival.name} should have found the ward full"
        if next_at in frees:
            frees.remove(next_at)
            hospital.admissions.discharge(current.admission_id, "home")
            hospital.admissions.clean_all()
            for ticket in queue.serve():
                served.append(f"{next_at:%H:%M} {names[ticket.patient_id]}")
                current = ticket.admission                # the bed's new occupant
    return queue, names, served


def _starvation_demo() -> None:
    print("== One bed, two orderings, the same ward round ==")
    strict, strict_names, strict_log = _replay(StrictAcuityOrder())
    edf, edf_names, edf_log = _replay(DeadlineOrder())

    for label, log in (("StrictAcuityOrder", strict_log), ("DeadlineOrder", edf_log)):
        print(f"  {label:<18} {' | '.join(log)}")

    assert strict_log == ["10:00 Umar (urgent)", "12:00 Uma (urgent)", "14:00 Ugo (urgent)",
                          "16:00 Ulla (urgent)", "18:00 Uri (urgent)"], strict_log
    assert edf_log == ["10:00 Umar (urgent)", "12:00 Uma (urgent)", "14:00 Ugo (urgent)",
                       "16:00 Elsie (elective)", "18:00 Ulla (urgent)"], edf_log

    starved = [t for t in strict.waiting() if strict_names[t.patient_id].startswith("Elsie")]
    assert len(starved) == 1, starved
    assert starved[0].waited(_dt(18, 0)) == timedelta(hours=10), starved[0].waited(_dt(18, 0))
    assert starved[0].overrun(_dt(18, 0)) == timedelta(hours=2)
    assert strict.breach_report() == {"capacity": 1, "override": 0}, strict.breach_report()
    print(f"  strict acuity: the elective patient is still waiting after "
          f"{starved[0].waited(_dt(18, 0))}, and every individual decision looks correct")

    # The deadline order does not abolish breaches — it bounds and relocates them.
    served_late = [t for t in edf.breaches()]
    assert len(served_late) == 1 and served_late[0].triage is Triage.URGENT, served_late
    assert served_late[0].overrun(_dt(18, 0)) == timedelta(hours=1, minutes=30), served_late[0]
    assert edf.breach_report() == {"capacity": 1, "override": 0}, edf.breach_report()
    assert all(t.overrun(_dt(18, 0)) == timedelta(0) for t in edf.waiting()), edf.waiting()
    assert edf.worst_overrun() < strict.worst_overrun(), (edf.worst_overrun(),
                                                          strict.worst_overrun())
    print(f"  deadline order: one urgent patient served 1h30 late instead, worst overrun "
          f"{edf.worst_overrun()} against {strict.worst_overrun()}, and nobody is abandoned")
    print(f"  the promise: {edf.promise()}")


def _override_demo() -> None:
    print("== An override is legal, budgeted, and charged to the person it passes ==")
    clock = ManualClock(_dt(8, 0))
    hospital = Hospital(clock, NoPreemptionPolicy())
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=1))
    queue = WaitingList(hospital.admissions, hospital.patients, clock, DeadlineOrder(),
                        override_budget=1)

    resident = hospital.register_patient("Resident", datetime(1970, 1, 1))
    holder = hospital.admissions.admit(resident.patient_id, WardType.GENERAL, Triage.STANDARD)
    urgent = hospital.register_patient("Umar", datetime(1985, 6, 6))
    standard = hospital.register_patient("Sara", datetime(1992, 8, 8))

    u_ticket = queue.arrive(urgent.patient_id, WardType.GENERAL, Triage.URGENT)
    clock.advance(minutes=30)
    s_ticket = queue.arrive(standard.patient_id, WardType.GENERAL, Triage.STANDARD)
    assert isinstance(u_ticket, Ticket) and isinstance(s_ticket, Ticket)
    assert [t.ticket_id for t in queue.waiting()] == [u_ticket.ticket_id, s_ticket.ticket_id]
    assert u_ticket.deadline == _dt(9, 0) and s_ticket.deadline == _dt(12, 30)

    clock.advance(minutes=15)                            # 08:45
    queue.override(s_ticket.ticket_id, "Dr Chen", "deteriorating on review, bloods pending")
    assert [t.ticket_id for t in queue.waiting()] == [s_ticket.ticket_id, u_ticket.ticket_id]
    assert u_ticket.deferred_count == 1, u_ticket.deferred_count
    assert (queue.overrides, queue.deferrals) == (1, 1)
    deferred = urgent.entries_of("deferred")
    assert len(deferred) == 1 and "Dr Chen" in deferred[0].detail, deferred
    assert standard.entries_of("override")[0].detail == \
        "Dr Chen moved to front of queue: deteriorating on review, bloods pending"
    print(f"  Dr Chen moved Sara ahead of Umar; Umar's own record says so: {deferred[0]}")

    # An override does not conjure a bed. The ward is still full and nobody moves.
    assert queue.serve() == []
    assert hospital.admissions.census() == {"Nightingale": (1, 1)}

    clock.advance(minutes=15)                            # 09:00 — Umar's promise expires here
    hospital.admissions.discharge(holder.admission_id, "home")
    hospital.admissions.clean_all()
    served = queue.serve()
    assert [t.ticket_id for t in served] == [s_ticket.ticket_id], served
    assert s_ticket.waited(clock()) == timedelta(minutes=30)
    clock.advance(hours=1)                               # 10:00
    hospital.admissions.discharge(s_ticket.admission.admission_id, "home")
    hospital.admissions.clean_all()
    assert [t.ticket_id for t in queue.serve()] == [u_ticket.ticket_id]
    assert u_ticket.waited(clock()) == timedelta(hours=2)
    assert u_ticket.overrun(clock()) == timedelta(hours=1)
    assert queue.breach_report() == {"capacity": 0, "override": 1}, queue.breach_report()
    print(f"  Umar was served 1h past his promise, and the breach is booked to the override, "
          f"not to capacity: {queue.breach_report()}")

    # The budget is the whole reason the override is not just a second queue.
    third = hospital.register_patient("Tam", datetime(1999, 9, 9))
    t_ticket = queue.arrive(third.patient_id, WardType.GENERAL, Triage.STANDARD)
    assert isinstance(t_ticket, Ticket)
    assert queue.override_budget("Dr Chen") == 0
    try:
        queue.override(t_ticket.ticket_id, "Dr Chen", "family is upset")
        raise AssertionError("the second override on one shift must be refused")
    except OverrideRefused as exc:
        print(f"  {exc}")
    assert t_ticket.override_seq is None, "a refused override changes nothing about the order"
    assert (queue.overrides, queue.deferrals) == (1, 1)
    assert third.entries_of("override-refused"), third.history
    print(f"  and the refusal is in the record too: {third.entries_of('override-refused')[0]}")

    # A different clinician has their own budget — the scarcity is per person, per shift.
    fourth = queue.override(t_ticket.ticket_id, "Dr Okonkwo", "consultant review")
    assert fourth.overridden_by == "Dr Okonkwo"
    assert queue.override_budget("Dr Okonkwo") == 0
    assert queue.deferrals == 1, "nobody was waiting ahead of Tam, so nobody paid"
    print(f"  Dr Okonkwo's own budget still applies; Tam jumped a queue of one and cost nobody "
          f"anything ({queue.deferrals} deferral total)")


def _contention_demo() -> None:
    print("== The queue picks a winner and claims the bed in one critical section ==")
    clock = ManualClock(_dt(8, 0))
    hospital = Hospital(clock, NoPreemptionPolicy())
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=2))
    queue = WaitingList(hospital.admissions, hospital.patients, clock, DeadlineOrder())

    blockers = [hospital.register_patient(f"Blocker {i}", datetime(1970, 1, 1)) for i in range(2)]
    held = [hospital.admissions.admit(b.patient_id, WardType.GENERAL, Triage.STANDARD)
            for b in blockers]
    arrivals = [hospital.register_patient(f"Waiting {i}", datetime(1990, 1, 1)) for i in range(6)]
    tickets = [queue.arrive(a.patient_id, WardType.GENERAL, Triage.URGENT) for a in arrivals]
    assert all(isinstance(t, Ticket) for t in tickets), tickets

    clock.advance(hours=1)
    for admission in held:
        hospital.admissions.discharge(admission.admission_id, "home")
    hospital.admissions.clean_all()

    results: list[list[Ticket]] = []
    guard = threading.Lock()

    def sweep() -> None:
        served = queue.serve()
        with guard:
            results.append(served)

    threads = [threading.Thread(target=sweep) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    assert not any(t.is_alive() for t in threads), "every sweeping thread must finish"

    flat = [t for batch in results for t in batch]
    assert len(flat) == 2, flat
    assert len({t.ticket_id for t in flat}) == 2, flat
    assert len({t.admission.bed_id for t in flat if t.admission}) == 2, flat
    assert len(queue.waiting()) == 4
    hospital.admissions.check_invariants()
    print(f"  4 concurrent sweeps, 2 free beds, 6 tickets: {len(flat)} served into "
          f"{sorted(t.admission.bed_id for t in flat if t.admission)}, {len(queue.waiting())} "
          f"still waiting, no ticket served twice")


def main() -> None:
    _starvation_demo()
    _override_demo()
    _contention_demo()
    print("extension 3 ok")


if __name__ == "__main__":
    main()
