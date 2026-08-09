"""Extension 1 (SDE-1) — two new bed-allocation rules behind the existing policy seam.

Adds:

* `MinimumDwellPolicy` — a *decorator* over any `BedAllocationPolicy`. An admission is not
  preemptible until it has held its bed for a minimum dwell time. This is hysteresis: it stops a
  ward where arrivals interleave from moving the same patient twice in five minutes, and it is
  the rule the README's follow-up question 2 asks for.
* `PlannedStepDownPolicy` — among the occupants the clinical rules already allow to be displaced,
  prefer the one closest to a *planned* step-down, on the theory that the patient who was leaving
  at 10:00 loses least by leaving at 09:00. Planned step-down times live in a side table owned by
  this extension, because the core `Admission` has no field for them and does not need one.

Client-contract delta: **none**. Both classes implement the published `BedAllocationPolicy`
interface — `choose_victim(arriving, occupants) -> Admission | None` — and are passed to
`Hospital(clock, policy)` exactly where `TriagePreemptionPolicy` goes today. `admissions.admit`
keeps every guarantee it makes: one critical section, the displaced patient relocated by the call,
`NoBedAvailableError` when the policy nominates nobody and nothing has moved. All that changes is
*who* the policy nominates, which the contract already declines to promise.

Run: python3 problems/hospital-management/extension_1_dwell_hysteresis.py
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from solution import (
    Admission,
    AdmissionService,
    BedAllocationPolicy,
    Clock,
    Hospital,
    ManualClock,
    NoBedAvailableError,
    Triage,
    TriagePreemptionPolicy,
    Ward,
    WardType,
)

# ---------------------------------------------------------------------------
# Rule 1: hysteresis — a bed you have only just been given is not up for grabs
# ---------------------------------------------------------------------------


class MinimumDwellPolicy(BedAllocationPolicy):
    """Wrap a policy so that recently-placed occupants are invisible to it.

    Composition rather than a subclass: the dwell rule is orthogonal to *whose* bed may be taken,
    so it should stack on `TriagePreemptionPolicy`, on a future consultant-sign-off policy, or on
    `NoPreemptionPolicy` (where it is a no-op, correctly). The decorator filters the candidate
    list and delegates the judgement, so the strict-acuity and preemptible-floor rules stay in one
    place instead of being restated here and drifting.
    """

    __slots__ = ("_inner", "_dwell", "_clock")

    def __init__(self, inner: BedAllocationPolicy, dwell: timedelta, clock: Clock) -> None:
        self._inner = inner
        self._dwell = dwell
        self._clock = clock

    @property
    def name(self) -> str:
        return f"MinimumDwellPolicy({self._inner.name}, {self._dwell})"

    def settled(self, occupants: Sequence[Admission], now: datetime) -> list[Admission]:
        """Occupants that have been in the bed long enough to be moved. Exposed for tests."""
        return [a for a in occupants if now - a.admitted_at >= self._dwell]

    def choose_victim(self, arriving: Triage, occupants: Sequence[Admission]) -> Admission | None:
        return self._inner.choose_victim(arriving, self.settled(occupants, self._clock()))


# ---------------------------------------------------------------------------
# Rule 2: among the movable, move the one who was nearly leaving anyway
# ---------------------------------------------------------------------------


class StepDownPlan:
    """Side table of planned step-down times, keyed by admission id.

    It lives here rather than on `Admission` because a planned discharge time is a ward-round
    estimate that changes twice a day, and the core record is append-only history, not a place to
    park a mutable forecast.
    """

    __slots__ = ("_planned",)

    def __init__(self) -> None:
        self._planned: dict[str, datetime] = {}

    def expect(self, admission_id: str, when: datetime) -> None:
        self._planned[admission_id] = when

    def planned(self, admission_id: str) -> datetime | None:
        return self._planned.get(admission_id)


class PlannedStepDownPolicy(BedAllocationPolicy):
    """Strictly-higher acuity may displace an occupant at or below a floor — nearest exit first.

    The two safety rules are unchanged and deliberately restated as the first line of the filter:
    strict inequality, so equals never displace each other and the ward cannot thrash, and a floor,
    so an urgent patient is never bumped for a critical one. Only the *tie-break* differs from
    `TriagePreemptionPolicy`: instead of "lowest acuity, then most recently admitted", it is
    "lowest acuity, then the earliest planned step-down". An occupant with no plan sorts last,
    because an unknown discharge date is not evidence that the patient is nearly done.
    """

    __slots__ = ("_floor", "_plan")

    def __init__(self, plan: StepDownPlan, preemptible_at: Triage = Triage.ELECTIVE) -> None:
        self._plan = plan
        self._floor = preemptible_at

    def choose_victim(self, arriving: Triage, occupants: Sequence[Admission]) -> Admission | None:
        candidates = [a for a in occupants if a.triage <= self._floor and a.triage < arriving]
        if not candidates:
            return None
        far_future = datetime.max

        def cost(admission: Admission) -> tuple[int, datetime, str]:
            planned = self._plan.planned(admission.admission_id) or far_future
            return (int(admission.triage), planned, admission.admission_id)

        return min(candidates, key=cost)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _dt(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute)


def _bed_of(service: AdmissionService, patient_id: str) -> str | None:
    for admission in service.active_admissions():
        if admission.patient_id == patient_id:
            return admission.bed_id
    return None


def _dwell_demo() -> None:
    print("== A bed you were given five minutes ago is not up for grabs ==")
    clock = ManualClock(_dt(2, 8, 0))
    inner = TriagePreemptionPolicy()
    hospital = Hospital(clock, MinimumDwellPolicy(inner, timedelta(hours=1), clock))
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=1))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=2))

    elective = hospital.register_patient("Bo Nilsson", datetime(1990, 4, 2))
    arriving = hospital.register_patient("Ada Lovelace", datetime(1975, 12, 10))

    placed = hospital.admissions.admit(elective.patient_id, WardType.ICU, Triage.ELECTIVE)
    assert placed.bed_id == "ICU-01", placed.bed_id

    clock.advance(minutes=5)
    try:
        hospital.admissions.admit(arriving.patient_id, WardType.ICU, Triage.CRITICAL)
        raise AssertionError("a 5-minute-old admission is inside the dwell window")
    except NoBedAvailableError as exc:
        print(f"  08:05 critical arrival refused: {exc}")
    assert hospital.admissions.preemptions == 0, hospital.admissions.preemptions
    assert hospital.admissions.census()["ICU"] == (1, 1)
    assert _bed_of(hospital.admissions, elective.patient_id) == "ICU-01"
    assert _bed_of(hospital.admissions, arriving.patient_id) is None
    hospital.admissions.check_invariants()

    # The undecorated policy would have taken the bed at 08:05: same occupants, same arrival.
    occupants = [hospital.admissions.admission(placed.admission_id)]
    assert inner.choose_victim(Triage.CRITICAL, occupants) is placed, "the inner rule says yes"

    clock.advance(minutes=56)          # 09:01 — one hour and one minute after admission
    critical = hospital.admissions.admit(arriving.patient_id, WardType.ICU, Triage.CRITICAL)
    assert critical.bed_id == "ICU-01", critical.bed_id
    assert hospital.admissions.preemptions == 1, hospital.admissions.preemptions
    assert not hospital.admissions.admission(placed.admission_id).is_active
    relocated = _bed_of(hospital.admissions, elective.patient_id)
    assert relocated == "Nightingale-01", relocated
    hospital.admissions.check_invariants()
    print(f"  09:01, same arrival, dwell elapsed: preempted for {critical.bed_id}, "
          f"Bo relocated to {relocated}")
    assert [e.kind for e in elective.history] == [
        "registered", "admitted", "preempted", "admitted"], [e.kind for e in elective.history]

    # Hysteresis is not "never move anyone": the relocated patient is protected too, and only
    # while the window lasts.
    now = clock()
    dwell = MinimumDwellPolicy(inner, timedelta(hours=1), clock)
    moved = hospital.admissions.active_admissions()
    assert dwell.settled(moved, now) == [], "everyone in the hospital was placed just now"
    assert len(dwell.settled(moved, now + timedelta(hours=2))) == len(moved)
    print(f"  {len(moved)} active admissions, {len(dwell.settled(moved, now))} of them movable now, "
          f"{len(dwell.settled(moved, now + timedelta(hours=2)))} in two hours")


def _step_down_demo() -> None:
    print("== Among the movable, move the one who was nearly leaving anyway ==")
    clock = ManualClock(_dt(2, 8, 0))
    plan = StepDownPlan()
    hospital = Hospital(clock, PlannedStepDownPolicy(plan))
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=3))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=2))

    leaving = hospital.register_patient("Cai Wen", datetime(1958, 7, 19))
    staying = hospital.register_patient("Dee Okafor", datetime(2001, 1, 30))
    urgent = hospital.register_patient("Eve Adjei", datetime(1980, 5, 5))
    arriving = hospital.register_patient("Fay Duarte", datetime(1966, 9, 9))

    early = hospital.admissions.admit(leaving.patient_id, WardType.ICU, Triage.ELECTIVE)
    clock.advance(minutes=30)
    late = hospital.admissions.admit(staying.patient_id, WardType.ICU, Triage.ELECTIVE)
    clock.advance(minutes=30)
    sick = hospital.admissions.admit(urgent.patient_id, WardType.ICU, Triage.URGENT)
    plan.expect(early.admission_id, _dt(2, 10, 0))
    plan.expect(late.admission_id, _dt(2, 18, 0))
    assert hospital.admissions.census()["ICU"] == (3, 3)

    # Same shaped arrival as the core demo, decided on a different axis. `TriagePreemptionPolicy`
    # breaks the elective tie by "most recently admitted", which would take Dee's bed.
    baseline = TriagePreemptionPolicy().choose_victim(
        Triage.CRITICAL, [early, late, sick])
    assert baseline is late, baseline

    critical = hospital.admissions.admit(arriving.patient_id, WardType.ICU, Triage.CRITICAL)
    assert critical.bed_id == early.bed_id, (critical.bed_id, early.bed_id)
    assert not hospital.admissions.admission(early.admission_id).is_active
    assert hospital.admissions.admission(late.admission_id).is_active, "Dee keeps her bed"
    assert hospital.admissions.admission(sick.admission_id).is_active, "urgent is above the floor"
    assert _bed_of(hospital.admissions, leaving.patient_id) == "Nightingale-01"
    hospital.admissions.check_invariants()
    print(f"  two electives, step-down 10:00 and 18:00: the 10:00 patient gave up "
          f"{critical.bed_id} (the other policy would have taken {late.bed_id})")

    # The floor still holds when there is nobody below it: an urgent-only ward refuses a critical.
    solo = Hospital(clock, PlannedStepDownPolicy(plan))
    solo.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=1))
    holder = solo.register_patient("Gus Aturo", datetime(1971, 2, 2))
    incoming = solo.register_patient("Hana Ito", datetime(1988, 3, 3))
    held = solo.admissions.admit(holder.patient_id, WardType.ICU, Triage.URGENT)
    plan.expect(held.admission_id, _dt(2, 9, 0))            # leaving in an hour, still not movable
    try:
        solo.admissions.admit(incoming.patient_id, WardType.ICU, Triage.CRITICAL)
        raise AssertionError("an urgent patient is above the preemptible floor")
    except NoBedAvailableError as exc:
        print(f"  nearest-exit never overrides the floor: {exc}")
    assert solo.admissions.preemptions == 0


def main() -> None:
    _dwell_demo()
    _step_down_demo()
    print("extension 1 ok")


if __name__ == "__main__":
    main()
