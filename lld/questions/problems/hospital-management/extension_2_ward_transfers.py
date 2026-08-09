"""Extension 2 (Senior) — ward transfers, timed turnaround, and the queue that drains them.

Adds three pieces of state the core does not have:

* `TransferCoordinator.transfer(...)` — move a patient from the bed they are in to a bed in
  another ward, as one operation. The order is **claim the target, then release the source**. The
  reverse order is the bug: it puts the patient in no bed at all for the width of the window, and
  if the second half fails they stay there.
* A **turnaround clock** on cleaning. The core's `discharge` leaves a bed `CLEANING` and someone
  must call `mark_cleaned`. Here a bed becomes free only once `turnaround` has elapsed on the
  injected clock, and the coordinator *discovers* dirty beds by scanning rather than being told,
  so a discharge issued straight against the service is still handled.
* A **transfer queue**, drained every time a bed comes back. This is the missing collaborator the
  README names: today a patient displaced by preemption with no general bed lands on a waiting
  list with nothing that ever retries them. Displaced patients are picked up automatically by way
  of a `WatchfulPolicy` decorator that records whom the policy nominated.

The invariant this extension exists to protect: **a bed between two patients belongs to neither.**
It is not capacity (the ward cannot use it) and it is not an allocation (nobody is in it), and
both the transfer path and the turnaround path have to keep it out of both sets.

Client-contract delta.
* New operation `transfer(admission_id, ward_type, reason) -> Admission | TransferRequest`. It
  **does not raise** `NoBedAvailableError`: a transfer that cannot happen now is queued, because
  unlike an admission there is no "turn the patient away" branch — they are already inside the
  hospital. Callers must therefore branch on the return type.
* A transfer **ends one admission and starts another**. `admission_id` is not stable across a
  transfer; the old admission's `outcome` names the new bed and the record carries a `transfer`
  entry. Anything holding an admission id across a transfer is holding a discharged one.
* Every guarantee `admit`, `discharge` and `mark_cleaned` make is untouched. The coordinator
  borrows `AdmissionService`'s reentrant lock so its composite operations sit in the *same*
  critical section as the allocation they are made of — the one deliberate reach past a private
  name, taken because the alternative is a second lock and a lock ordering.
* `census()` is still a snapshot, and now has one more reason to be: a bed in turnaround counts
  as neither occupied nor available.

Run: python3 problems/hospital-management/extension_2_ward_transfers.py
"""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

from solution import (
    Admission,
    AdmissionService,
    Bed,
    BedAllocationPolicy,
    BedState,
    Clock,
    Hospital,
    InvalidStateError,
    ManualClock,
    PatientRegistry,
    Triage,
    TriagePreemptionPolicy,
    Ward,
    WardType,
)

# ---------------------------------------------------------------------------
# Watching the policy, so a displaced patient is never forgotten
# ---------------------------------------------------------------------------


class WatchfulPolicy(BedAllocationPolicy):
    """Records every victim the wrapped policy nominates.

    The core relocates a displaced patient itself and falls back to a waiting-list *history
    entry* when there is no general bed. A history entry is evidence, not a work queue — nothing
    reads it and nothing retries it. Rather than change the core to publish a preemption event,
    this decorator sits in the existing policy seam and remembers who was nominated; the
    coordinator reconciles that list against who actually ended up in a bed.
    """

    __slots__ = ("_inner", "nominated")

    def __init__(self, inner: BedAllocationPolicy) -> None:
        self._inner = inner
        self.nominated: list[Admission] = []

    @property
    def name(self) -> str:
        return f"WatchfulPolicy({self._inner.name})"

    def choose_victim(self, arriving: Triage, occupants: Sequence[Admission]) -> Admission | None:
        victim = self._inner.choose_victim(arriving, occupants)
        if victim is not None:
            self.nominated.append(victim)
        return victim


# ---------------------------------------------------------------------------
# The queue
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TransferRequest:
    """A patient who should be in a different bed than the one they are in, or in any bed at all."""

    request_id: str
    patient_id: str
    ward_type: WardType
    triage: Triage
    requested_at: datetime
    reason: str
    displaced: bool          # True => the patient currently has no bed at all

    @property
    def sort_key(self) -> tuple[int, datetime, str]:
        """Sickest first, then longest wait. The id only breaks exact ties, for determinism."""
        return (-int(self.triage), self.requested_at, self.request_id)


# ---------------------------------------------------------------------------
# The coordinator
# ---------------------------------------------------------------------------


class TransferCoordinator:
    """Moves patients between wards, ages dirty beds, and re-places whoever is waiting.

    Composition, not a subclass of `AdmissionService`: every state change still goes through the
    service's own `admit` / `discharge` / `mark_cleaned`, so the bed-to-admission invariant is
    maintained in exactly one place. What this class owns is the *sequencing* — and the ordering
    of those calls is the whole design.
    """

    __slots__ = ("_service", "_registry", "_clock", "_turnaround", "_watch",
                 "_pending", "_dirty_since", "_seen_victims", "_ids", "transfers", "requeues")

    def __init__(self, service: AdmissionService, registry: PatientRegistry, clock: Clock,
                 turnaround: timedelta, watch: WatchfulPolicy | None = None) -> None:
        self._service = service
        self._registry = registry
        self._clock = clock
        self._turnaround = turnaround
        self._watch = watch
        self._pending: dict[str, TransferRequest] = {}
        self._dirty_since: dict[str, datetime] = {}
        self._seen_victims: set[str] = set()
        self._ids = itertools.count(1)
        self.transfers = 0
        self.requeues = 0

    # -- the borrowed lock ---------------------------------------------------
    @property
    def _lock(self) -> threading.RLock:
        """`AdmissionService` guards every bed in the hospital with one reentrant lock.

        A transfer is two allocations that must not be observed half-done, exactly like the
        preemption path the service already runs, so it belongs *inside* that lock rather than
        beside it. Taking a second lock here would need a documented ordering between the two and
        would buy nothing: the beds it protects are the same beds.
        """
        return self._service._lock                       # noqa: SLF001 - deliberate, see docstring

    # -- reads ---------------------------------------------------------------
    def pending(self) -> list[TransferRequest]:
        with self._lock:
            return sorted(self._pending.values(), key=lambda r: r.sort_key)

    def beds_in_turnaround(self) -> list[str]:
        with self._lock:
            return sorted(b.bed_id for b in self._all_beds() if b.state is BedState.CLEANING)

    def _all_beds(self) -> list[Bed]:
        return [bed for ward_type in WardType
                for ward in self._service.wards_of(ward_type)
                for bed in ward.beds.values()]

    def _current(self, patient_id: str) -> Admission | None:
        for admission in self._service.active_admissions():
            if admission.patient_id == patient_id:
                return admission
        return None

    def _has_free_bed(self, ward_type: WardType) -> bool:
        return any(ward.free_beds() for ward in self._service.wards_of(ward_type))

    # -- transfer ------------------------------------------------------------
    def transfer(self, admission_id: str, ward_type: WardType,
                 reason: str = "clinical transfer") -> Admission | TransferRequest:
        """Move a patient to another ward now, or queue the move for the next free bed.

        Returns the new `Admission` on success and a `TransferRequest` when it had to be queued.
        It does not raise `NoBedAvailableError`, and that asymmetry with `admit` is deliberate:
        refusing an admission leaves the patient outside the hospital, which is an answer, while
        refusing a transfer leaves them in a bed that is wrong for them, which is not.
        """
        with self._lock:
            admission = self._service.admission(admission_id)
            if not admission.is_active:
                raise InvalidStateError(f"{admission_id} was discharged at {admission.discharged_at}")
            if self._service.ward(admission.ward_name).ward_type is ward_type:
                raise InvalidStateError(
                    f"{admission.patient_id} is already in a {ward_type.value} ward")
            if not self._has_free_bed(ward_type):
                return self._enqueue(admission.patient_id, ward_type, admission.triage,
                                     reason, displaced=False)
            return self._move(admission, ward_type, reason)

    def _move(self, admission: Admission, ward_type: WardType, reason: str) -> Admission:
        """Claim the target, then release the source. Called under the lock, with a bed known free.

        Claiming first means the patient briefly holds two beds. Releasing first would mean they
        briefly hold none, and "briefly" is doing a lot of work in a system where the second step
        can fail: a full target ward would leave a discharged patient standing in the corridor
        with no admission to their name. Over-counting a bed for the width of a critical section
        is recoverable; losing a patient is not.

        The free-bed check happened under this same lock, so the `admit` below takes the free-bed
        branch and cannot preempt anybody. A transfer must never displace a third patient.
        """
        now = self._clock()
        record = self._registry.get(admission.patient_id)
        moved = self._service.admit(admission.patient_id, ward_type, admission.triage)
        self._service.discharge(admission.admission_id, f"transferred to {moved.bed_id}: {reason}")
        record.append(now, "transfer", f"{admission.bed_id} -> {moved.bed_id} ({reason})")
        self.transfers += 1
        return moved

    # -- queueing ------------------------------------------------------------
    def _enqueue(self, patient_id: str, ward_type: WardType, triage: Triage,
                 reason: str, displaced: bool) -> TransferRequest:
        existing = next((r for r in self._pending.values() if r.patient_id == patient_id), None)
        if existing is not None:
            return existing                              # one outstanding move per patient
        now = self._clock()
        request = TransferRequest(f"TR{next(self._ids):04d}", patient_id, ward_type, triage,
                                  now, reason, displaced)
        self._pending[request.request_id] = request
        self._registry.get(patient_id).append(
            now, "transfer-queued", f"waiting for a {ward_type.value} bed: {reason}")
        self.requeues += 1
        return request

    def reconcile(self) -> int:
        """Queue anyone the policy displaced who did not land in a bed. Idempotent.

        The core tries a general ward and, failing that, writes a waiting-list line. This turns
        that line into an actual outstanding request. It is reconciliation rather than an event
        hook because a victim may have been relocated successfully, in which case there is nothing
        to do, and because `admit` can be called without going through this class at all.
        """
        if self._watch is None:
            return 0
        queued = 0
        with self._lock:
            for victim in self._watch.nominated:
                if victim.admission_id in self._seen_victims:
                    continue
                self._seen_victims.add(victim.admission_id)
                if self._current(victim.patient_id) is not None:
                    continue                             # the core relocated them; nothing owed
                self._enqueue(victim.patient_id, WardType.GENERAL, victim.triage,
                              "displaced by preemption, no bed at the time", displaced=True)
                queued += 1
        return queued

    # -- turnaround and draining --------------------------------------------
    def sweep(self) -> tuple[int, int]:
        """Free every bed whose turnaround has elapsed, then place whoever is waiting.

        Returns (beds freed, patients placed). Dirty beds are discovered by scanning rather than
        registered on discharge, so a `discharge` or a preemption that never went through this
        object still ages correctly — the coordinator stamps a bed the first time it sees it
        dirty, which is the honest answer when you are not the only writer.
        """
        with self._lock:
            now = self._clock()
            freed = 0
            for bed in self._all_beds():
                if bed.state is not BedState.CLEANING:
                    self._dirty_since.pop(bed.bed_id, None)
                    continue
                since = self._dirty_since.setdefault(bed.bed_id, now)
                if now - since >= self._turnaround:
                    self._service.mark_cleaned(bed.bed_id)
                    del self._dirty_since[bed.bed_id]
                    freed += 1
            self.reconcile()
            return freed, self._drain()

    def _drain(self) -> int:
        """Place waiting patients, sickest first then longest wait, while beds last."""
        placed = 0
        for request in sorted(self._pending.values(), key=lambda r: r.sort_key):
            current = self._current(request.patient_id)
            if current is not None and \
                    self._service.ward(current.ward_name).ward_type is request.ward_type:
                del self._pending[request.request_id]    # already where they asked to be
                continue
            if not self._has_free_bed(request.ward_type):
                continue
            if current is None:
                self._service.admit(request.patient_id, request.ward_type, request.triage)
            else:
                self._move(current, request.ward_type, request.reason)
            del self._pending[request.request_id]
            placed += 1
        return placed

    # -- self-check ----------------------------------------------------------
    def check_invariants(self) -> None:
        """The core invariant, plus the two this extension introduces."""
        with self._lock:
            self._service.check_invariants()
            beds_per_patient: dict[str, list[str]] = {}
            for admission in self._service.active_admissions():
                beds_per_patient.setdefault(admission.patient_id, []).append(admission.bed_id)
            doubled = {p: beds for p, beds in beds_per_patient.items() if len(beds) > 1}
            if doubled:
                raise InvalidStateError(f"patient in two beds at once: {doubled}")
            for request in self._pending.values():
                if request.displaced and self._current(request.patient_id) is not None:
                    raise InvalidStateError(
                        f"{request.request_id} says {request.patient_id} is bedless, but they are not")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _dt(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute)


def _build(clock: ManualClock) -> tuple[Hospital, TransferCoordinator, WatchfulPolicy]:
    watch = WatchfulPolicy(TriagePreemptionPolicy())
    hospital = Hospital(clock, watch)
    coordinator = TransferCoordinator(hospital.admissions, hospital.patients, clock,
                                      turnaround=timedelta(minutes=45), watch=watch)
    return hospital, coordinator, watch


def _transfer_demo() -> None:
    print("== A transfer is two allocations, and the order of them is the design ==")
    clock = ManualClock(_dt(2, 8, 0))
    hospital, coordinator, _ = _build(clock)
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=2))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=1))

    ada = hospital.register_patient("Ada Lovelace", datetime(1975, 12, 10))
    bo = hospital.register_patient("Bo Nilsson", datetime(1990, 4, 2))
    stepping = hospital.admissions.admit(ada.patient_id, WardType.ICU, Triage.URGENT)
    staying = hospital.admissions.admit(bo.patient_id, WardType.ICU, Triage.URGENT)
    assert hospital.admissions.census() == {"ICU": (2, 2), "Nightingale": (0, 1)}

    clock.advance(hours=6)
    moved = coordinator.transfer(stepping.admission_id, WardType.GENERAL, "stepped down")
    assert isinstance(moved, Admission), moved
    assert moved.bed_id == "Nightingale-01", moved.bed_id
    assert moved.admission_id != stepping.admission_id, "a transfer starts a new admission"
    assert not hospital.admissions.admission(stepping.admission_id).is_active
    assert hospital.admissions.admission(stepping.admission_id).outcome == \
        "transferred to Nightingale-01: stepped down"
    icu = hospital.admissions.ward("ICU")
    assert icu.beds["ICU-01"].state is BedState.CLEANING, icu.beds["ICU-01"].state
    assert coordinator.beds_in_turnaround() == ["ICU-01"]
    coordinator.check_invariants()
    print(f"  Ada ICU-01 -> {moved.bed_id}; ICU-01 is in turnaround, held by nobody")

    # The bed belongs to neither patient: it is not occupied and it is not available.
    census = hospital.admissions.census()
    assert census["ICU"] == (1, 2), census
    assert len(icu.free_beds()) == 0, "a dirty bed is not a free bed"
    print("  census says ICU 1/2 but free beds are 0 — the gap is the bed in turnaround")

    # The record reads admitted-then-discharged, which is exactly the order the beds moved in.
    kinds = [e.kind for e in ada.history]
    assert kinds == ["registered", "admitted", "admitted", "discharged", "transfer"], kinds
    assert ada.entries_of("transfer")[0].detail == "ICU-01 -> Nightingale-01 (stepped down)"

    # A transfer with nowhere to go changes nothing at all.
    queued = coordinator.transfer(staying.admission_id, WardType.GENERAL, "also ready")
    assert isinstance(queued, TransferRequest), queued
    assert queued.displaced is False
    assert hospital.admissions.admission(staying.admission_id).is_active, "Bo did not move"
    assert hospital.admissions.admission(staying.admission_id).bed_id == "ICU-02"
    assert [r.request_id for r in coordinator.pending()] == [queued.request_id]
    coordinator.check_invariants()
    print(f"  Bo's transfer refused a bed: queued as {queued.request_id}, still in ICU-02")

    try:
        coordinator.transfer(stepping.admission_id, WardType.GENERAL)
        raise AssertionError("a discharged admission cannot be transferred")
    except InvalidStateError as exc:
        print(f"  {exc}")


def _turnaround_demo() -> None:
    print("== Turnaround is time, not a button, and the queue drains when it elapses ==")
    clock = ManualClock(_dt(2, 8, 0))
    hospital, coordinator, _ = _build(clock)
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=1))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=1))

    cai = hospital.register_patient("Cai Wen", datetime(1958, 7, 19))
    dee = hospital.register_patient("Dee Okafor", datetime(2001, 1, 30))
    in_icu = hospital.admissions.admit(cai.patient_id, WardType.ICU, Triage.URGENT)
    in_general = hospital.admissions.admit(dee.patient_id, WardType.GENERAL, Triage.STANDARD)

    request = coordinator.transfer(in_icu.admission_id, WardType.GENERAL, "stepped down")
    assert isinstance(request, TransferRequest), request

    clock.advance(hours=2)
    hospital.admissions.discharge(in_general.admission_id, "home")
    assert coordinator.beds_in_turnaround() == ["Nightingale-01"]

    freed, placed = coordinator.sweep()
    assert (freed, placed) == (0, 0), (freed, placed)
    print(f"  bed dirty at 10:00, swept at 10:00: {freed} freed, {placed} placed")

    clock.advance(minutes=44)
    assert coordinator.sweep() == (0, 0), "44 minutes is not 45"
    clock.advance(minutes=1)
    freed, placed = coordinator.sweep()
    assert (freed, placed) == (1, 1), (freed, placed)
    assert coordinator.pending() == []
    now_in = coordinator._current(cai.patient_id)
    assert now_in is not None and now_in.bed_id == "Nightingale-01", now_in
    assert coordinator.beds_in_turnaround() == ["ICU-01"], coordinator.beds_in_turnaround()
    coordinator.check_invariants()
    print(f"  10:45 sweep: 1 bed freed, Cai's queued transfer completed into "
          f"{now_in.bed_id}; ICU-01 now takes its own 45 minutes")


def _displaced_demo() -> None:
    print("== The patient preemption left on a list is now a patient the queue owns ==")
    clock = ManualClock(_dt(2, 8, 0))
    hospital, coordinator, watch = _build(clock)
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=1))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=1))

    bumped = hospital.register_patient("Eve Adjei", datetime(1980, 5, 5))
    holder = hospital.register_patient("Fay Duarte", datetime(1966, 9, 9))
    arriving = hospital.register_patient("Gus Aturo", datetime(1971, 2, 2))

    elective = hospital.admissions.admit(bumped.patient_id, WardType.ICU, Triage.ELECTIVE)
    blocked = hospital.admissions.admit(holder.patient_id, WardType.GENERAL, Triage.STANDARD)

    clock.advance(hours=1)
    critical = hospital.admissions.admit(arriving.patient_id, WardType.ICU, Triage.CRITICAL)
    assert critical.bed_id == elective.bed_id == "ICU-01"
    assert watch.nominated == [elective], watch.nominated
    assert [e.kind for e in bumped.history] == ["registered", "admitted", "preempted", "waitlist"], \
        [e.kind for e in bumped.history]
    assert coordinator._current(bumped.patient_id) is None, "Eve is in the hospital with no bed"

    assert coordinator.reconcile() == 1
    assert coordinator.reconcile() == 0, "reconciliation is idempotent"
    waiting = coordinator.pending()
    assert len(waiting) == 1 and waiting[0].displaced is True, waiting
    assert waiting[0].ward_type is WardType.GENERAL
    coordinator.check_invariants()
    print(f"  Eve was preempted with no general bed: core wrote a waitlist line, "
          f"reconcile turned it into {waiting[0].request_id}")

    clock.advance(hours=3)
    hospital.admissions.discharge(blocked.admission_id, "home")
    assert coordinator.sweep() == (0, 0), "the bed is still in turnaround"
    clock.advance(minutes=45)
    freed, placed = coordinator.sweep()
    assert (freed, placed) == (1, 1), (freed, placed)
    settled = coordinator._current(bumped.patient_id)
    assert settled is not None and settled.bed_id == "Nightingale-01", settled
    assert settled.triage is Triage.ELECTIVE, "the queue does not re-triage anybody"
    assert coordinator.pending() == []
    coordinator.check_invariants()
    kinds = [e.kind for e in bumped.history]
    assert kinds == ["registered", "admitted", "preempted", "waitlist",
                     "transfer-queued", "admitted"], kinds
    print(f"  next discharge + turnaround placed her in {settled.bed_id}, 3h45 after she lost "
          f"her bed; her record shows every step")


def _contention_demo() -> None:
    print("== Four transfers, two beds: two move, two queue, nobody is in two beds ==")
    clock = ManualClock(_dt(2, 8, 0))
    hospital, coordinator, _ = _build(clock)
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=4))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=2))

    patients = [hospital.register_patient(f"Patient {i}", datetime(1990, 1, 1)) for i in range(4)]
    admissions = [hospital.admissions.admit(p.patient_id, WardType.ICU, Triage.URGENT)
                  for p in patients]

    clock.advance(hours=4)
    moved: list[str] = []
    queued: list[str] = []
    guard = threading.Lock()

    def step_down(admission: Admission) -> None:
        result = coordinator.transfer(admission.admission_id, WardType.GENERAL, "stepped down")
        with guard:
            (moved if isinstance(result, Admission) else queued).append(
                result.bed_id if isinstance(result, Admission) else result.request_id)

    threads = [threading.Thread(target=step_down, args=(a,)) for a in admissions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    assert not any(t.is_alive() for t in threads), "every transferring thread must finish"
    assert len(moved) == 2 and len(set(moved)) == 2, (moved, queued)
    assert sorted(moved) == ["Nightingale-01", "Nightingale-02"], moved
    assert len(queued) == 2, queued
    assert coordinator.transfers == 2 and len(coordinator.pending()) == 2
    assert hospital.admissions.census() == {"ICU": (2, 4), "Nightingale": (2, 2)}
    coordinator.check_invariants()
    print(f"  {sorted(moved)} allocated once each, {len(queued)} queued, invariants hold")

    # And the queue is not a leak: give it beds and it empties, sickest first.
    hospital.admissions.add_ward(Ward("Florence", WardType.GENERAL, bed_count=2))
    freed, placed = coordinator.sweep()
    assert placed == 2, placed
    assert coordinator.pending() == []
    assert hospital.admissions.census()["Florence"] == (2, 2)
    coordinator.check_invariants()
    print(f"  a second general ward opened: {placed} queued transfers completed on the next sweep")


def main() -> None:
    _transfer_demo()
    _turnaround_demo()
    _displaced_demo()
    _contention_demo()
    print("extension 2 ok")


if __name__ == "__main__":
    main()
