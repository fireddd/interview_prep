"""Hospital Management — appointment slots, bed allocation under triage, and a patient record.

Central abstractions: `AppointmentService` allocates a doctor's `TimeSlot`s exactly once, and
`AdmissionService` allocates `Bed`s under a `BedAllocationPolicy` that decides what happens when
the ward is full and a critical patient arrives. Everything that happens to a patient is appended
to their `PatientRecord`, which is the audit trail the clinicians actually read.

Patterns: Strategy (bed allocation policy, doctor matcher), Repository (`PatientRegistry`),
Facade (`Hospital`), injected clock, and a lock per contended resource pool.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, IntEnum
from typing import Callable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class HospitalError(Exception):
    """Base class for anything this hospital refuses to do."""


class SlotUnavailableError(HospitalError):
    """The requested slot is already booked, or no longer bookable."""


class DoubleBookingError(HospitalError):
    """The patient already has an appointment overlapping this one."""


class UnknownEntityError(HospitalError):
    """No such patient, doctor, appointment or bed."""


class NoBedAvailableError(HospitalError):
    """The ward is full and nothing in it may be preempted by this arrival."""


class InvalidStateError(HospitalError):
    """A transition the state machine does not allow (discharging twice, cancelling a past visit)."""


# ---------------------------------------------------------------------------
# Clock
# ---------------------------------------------------------------------------

Clock = Callable[[], datetime]


class ManualClock:
    """Injected clock. Appointments and admissions are all about *when*, so the tests own time."""

    __slots__ = ("_now",)

    def __init__(self, start: datetime) -> None:
        self._now = start

    def __call__(self) -> datetime:
        return self._now

    def advance(self, **kwargs: float) -> None:
        self._now += timedelta(**kwargs)


# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------


class Specialty(Enum):
    GENERAL = "general practice"
    CARDIOLOGY = "cardiology"
    ORTHOPAEDICS = "orthopaedics"
    PAEDIATRICS = "paediatrics"


class Triage(IntEnum):
    """Acuity, ordered so that a bigger number outranks a smaller one.

    An IntEnum rather than an Enum because the whole point of triage is that it is comparable:
    `arriving > occupant` is the preemption test, and it should read exactly like that.
    """

    ELECTIVE = 1        # a planned procedure; can be rescheduled
    STANDARD = 2        # needs a bed today
    URGENT = 3          # deteriorating
    CRITICAL = 4        # will die without a bed now


class WardType(Enum):
    GENERAL = "general"
    ICU = "intensive care"
    MATERNITY = "maternity"


class BedState(Enum):
    FREE = "free"
    OCCUPIED = "occupied"
    CLEANING = "cleaning"       # a discharged bed is not immediately allocatable


class AppointmentStatus(Enum):
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no-show"


# ---------------------------------------------------------------------------
# Time slots
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class TimeSlot:
    """A half-open interval [start, end). Half-open is what makes back-to-back slots not overlap."""

    start: datetime
    minutes: int = 30

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.minutes)

    def overlaps(self, other: TimeSlot) -> bool:
        return self.start < other.end and other.start < self.end

    def __str__(self) -> str:
        return f"{self.start:%a %H:%M}-{self.end:%H:%M}"


@dataclass(slots=True)
class Availability:
    """One bookable slot on one doctor's calendar, and who holds it."""

    slot_id: str
    slot: TimeSlot
    appointment_id: str | None = None

    @property
    def is_free(self) -> bool:
        return self.appointment_id is None


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VisitEntry:
    """One immutable line in a patient's history. Records are appended to, never edited."""

    at: datetime
    kind: str
    detail: str

    def __str__(self) -> str:
        return f"{self.at:%d %b %H:%M}  {self.kind:<12} {self.detail}"


@dataclass(slots=True)
class PatientRecord:
    """Demographics plus an append-only visit history.

    Append-only is not fussiness: a medical record that can be rewritten is not evidence, and
    every real system keeps corrections as new entries rather than mutations of old ones.
    """

    patient_id: str
    name: str
    born: datetime
    allergies: tuple[str, ...] = ()
    history: list[VisitEntry] = field(default_factory=list)

    def append(self, at: datetime, kind: str, detail: str) -> VisitEntry:
        entry = VisitEntry(at, kind, detail)
        self.history.append(entry)
        return entry

    def entries_of(self, kind: str) -> list[VisitEntry]:
        return [e for e in self.history if e.kind == kind]

    def age_at(self, when: datetime) -> int:
        years = when.year - self.born.year
        if (when.month, when.day) < (self.born.month, self.born.day):
            years -= 1
        return years


class Doctor:
    """A doctor and the slots they publish. The slots are the bookable resource, not the doctor."""

    __slots__ = ("doctor_id", "name", "specialty", "_slots")

    def __init__(self, doctor_id: str, name: str, specialty: Specialty) -> None:
        self.doctor_id = doctor_id
        self.name = name
        self.specialty = specialty
        self._slots: dict[str, Availability] = {}

    def publish(self, start: datetime, count: int, minutes: int = 30) -> list[Availability]:
        """Open `count` consecutive slots. This is how availability enters the system."""
        opened: list[Availability] = []
        for index in range(count):
            slot = TimeSlot(start + timedelta(minutes=minutes * index), minutes)
            slot_id = f"{self.doctor_id}:{slot.start:%Y%m%d%H%M}"
            availability = Availability(slot_id, slot)
            self._slots[slot_id] = availability
            opened.append(availability)
        return opened

    def slot(self, slot_id: str) -> Availability:
        try:
            return self._slots[slot_id]
        except KeyError:
            raise UnknownEntityError(f"no slot {slot_id!r} for {self.name}") from None

    def free_slots(self, after: datetime) -> list[Availability]:
        return sorted((a for a in self._slots.values() if a.is_free and a.slot.start >= after),
                      key=lambda a: a.slot.start)

    @property
    def booked_count(self) -> int:
        return sum(1 for a in self._slots.values() if not a.is_free)

    def __repr__(self) -> str:
        return f"Doctor({self.name!r}, {self.specialty.value})"


@dataclass(slots=True)
class Appointment:
    appointment_id: str
    patient_id: str
    doctor_id: str
    slot_id: str
    slot: TimeSlot
    status: AppointmentStatus = AppointmentStatus.SCHEDULED

    @property
    def is_active(self) -> bool:
        return self.status is AppointmentStatus.SCHEDULED


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


class PatientRegistry:
    """The record store. Small on purpose: one place that knows how to find a patient."""

    def __init__(self) -> None:
        self._records: dict[str, PatientRecord] = {}
        self._lock = threading.Lock()

    def register(self, name: str, born: datetime, allergies: Sequence[str] = ()) -> PatientRecord:
        with self._lock:
            patient_id = f"P{len(self._records) + 1:04d}"
            record = PatientRecord(patient_id, name, born, tuple(allergies))
            self._records[patient_id] = record
            return record

    def get(self, patient_id: str) -> PatientRecord:
        try:
            return self._records[patient_id]
        except KeyError:
            raise UnknownEntityError(f"no patient {patient_id!r}") from None

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self) -> Iterator[PatientRecord]:
        return iter(self._records.values())


# ---------------------------------------------------------------------------
# Strategy seam 1: which doctor gets the booking
# ---------------------------------------------------------------------------


class DoctorMatcher(ABC):
    """Given the doctors who can treat this patient, pick one and a slot on their calendar."""

    @abstractmethod
    def match(self, doctors: Sequence[Doctor], after: datetime) -> tuple[Doctor, Availability] | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class EarliestAvailableMatcher(DoctorMatcher):
    """Whoever can see the patient soonest. What a patient wants; ignores how loaded anyone is."""

    def match(self, doctors: Sequence[Doctor], after: datetime) -> tuple[Doctor, Availability] | None:
        best: tuple[Doctor, Availability] | None = None
        for doctor in doctors:
            free = doctor.free_slots(after)
            if free and (best is None or free[0].slot.start < best[1].slot.start):
                best = (doctor, free[0])
        return best


class LeastLoadedMatcher(DoctorMatcher):
    """Level the clinic: the doctor with the fewest bookings, then their earliest slot.

    Different answer from `EarliestAvailableMatcher` whenever the busiest doctor also happens to
    have the earliest gap, which in a real clinic is most mornings.
    """

    def match(self, doctors: Sequence[Doctor], after: datetime) -> tuple[Doctor, Availability] | None:
        candidates = [(d, d.free_slots(after)) for d in doctors]
        viable = [(d, free) for d, free in candidates if free]
        if not viable:
            return None
        doctor, free = min(viable, key=lambda pair: (pair[0].booked_count, pair[1][0].slot.start))
        return doctor, free[0]


# ---------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------


class AppointmentService:
    """Books, cancels and completes appointments against doctors' published slots.

    The contended resource is a slot, and the race is the classic one: two receptionists read the
    same slot as free and both write a booking. One lock guards the whole check-and-claim, which
    is coarse but correct — a clinic books a few appointments a second, not a few thousand, and
    the honest scaling answer is a lock per doctor rather than optimistic retries.
    """

    def __init__(self, registry: PatientRegistry, clock: Clock) -> None:
        self._registry = registry
        self._clock = clock
        self._doctors: dict[str, Doctor] = {}
        self._appointments: dict[str, Appointment] = {}
        self._by_patient: dict[str, list[str]] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    # -- registration -------------------------------------------------------
    def add_doctor(self, doctor: Doctor) -> Doctor:
        self._doctors[doctor.doctor_id] = doctor
        return doctor

    def doctor(self, doctor_id: str) -> Doctor:
        try:
            return self._doctors[doctor_id]
        except KeyError:
            raise UnknownEntityError(f"no doctor {doctor_id!r}") from None

    def doctors_for(self, specialty: Specialty) -> list[Doctor]:
        return [d for d in self._doctors.values() if d.specialty is specialty]

    # -- booking ------------------------------------------------------------
    def book(self, patient_id: str, doctor_id: str, slot_id: str) -> Appointment:
        record = self._registry.get(patient_id)
        doctor = self.doctor(doctor_id)
        with self._lock:
            availability = doctor.slot(slot_id)
            if not availability.is_free:
                raise SlotUnavailableError(f"{doctor.name} is already booked at {availability.slot}")
            if self._patient_busy(patient_id, availability.slot):
                raise DoubleBookingError(
                    f"{record.name} already has an appointment overlapping {availability.slot}")
            appointment = Appointment(
                appointment_id=f"A{next(self._ids):04d}",
                patient_id=patient_id, doctor_id=doctor_id,
                slot_id=slot_id, slot=availability.slot)
            availability.appointment_id = appointment.appointment_id
            self._appointments[appointment.appointment_id] = appointment
            self._by_patient.setdefault(patient_id, []).append(appointment.appointment_id)
        record.append(self._clock(), "booked",
                      f"{doctor.name} ({doctor.specialty.value}) at {availability.slot}")
        return appointment

    def book_next(self, patient_id: str, specialty: Specialty,
                  matcher: DoctorMatcher | None = None) -> Appointment:
        """Book with whichever doctor the matcher picks. The seam for clinic-level policy."""
        matcher = matcher or EarliestAvailableMatcher()
        found = matcher.match(self.doctors_for(specialty), self._clock())
        if found is None:
            raise SlotUnavailableError(f"no {specialty.value} slots after {self._clock():%a %H:%M}")
        doctor, availability = found
        return self.book(patient_id, doctor.doctor_id, availability.slot_id)

    def _patient_busy(self, patient_id: str, slot: TimeSlot) -> bool:
        """Called under the lock. A patient cannot be in two consulting rooms at once."""
        for appointment_id in self._by_patient.get(patient_id, ()):
            existing = self._appointments[appointment_id]
            if existing.is_active and existing.slot.overlaps(slot):
                return True
        return False

    # -- lifecycle ----------------------------------------------------------
    def cancel(self, appointment_id: str) -> Appointment:
        """Cancelling returns the slot to the pool, which is the whole point of cancelling."""
        appointment = self.appointment(appointment_id)
        with self._lock:
            if not appointment.is_active:
                raise InvalidStateError(
                    f"{appointment_id} is {appointment.status.value}, not cancellable")
            appointment.status = AppointmentStatus.CANCELLED
            self.doctor(appointment.doctor_id).slot(appointment.slot_id).appointment_id = None
        self._registry.get(appointment.patient_id).append(
            self._clock(), "cancelled", f"{appointment.slot} with {self.doctor(appointment.doctor_id).name}")
        return appointment

    def complete(self, appointment_id: str, notes: str) -> Appointment:
        appointment = self.appointment(appointment_id)
        if not appointment.is_active:
            raise InvalidStateError(f"{appointment_id} is {appointment.status.value}")
        appointment.status = AppointmentStatus.COMPLETED
        self._registry.get(appointment.patient_id).append(self._clock(), "consult", notes)
        return appointment

    def mark_no_show(self, appointment_id: str) -> Appointment:
        """A no-show does not free the slot: the time is gone, and the record should say so."""
        appointment = self.appointment(appointment_id)
        if not appointment.is_active:
            raise InvalidStateError(f"{appointment_id} is {appointment.status.value}")
        appointment.status = AppointmentStatus.NO_SHOW
        self._registry.get(appointment.patient_id).append(
            self._clock(), "no-show", f"missed {appointment.slot}")
        return appointment

    def appointment(self, appointment_id: str) -> Appointment:
        try:
            return self._appointments[appointment_id]
        except KeyError:
            raise UnknownEntityError(f"no appointment {appointment_id!r}") from None

    def for_patient(self, patient_id: str) -> list[Appointment]:
        return [self._appointments[a] for a in self._by_patient.get(patient_id, ())]

    def schedule_of(self, doctor_id: str) -> list[Appointment]:
        return sorted((a for a in self._appointments.values()
                       if a.doctor_id == doctor_id and a.is_active), key=lambda a: a.slot.start)


# ---------------------------------------------------------------------------
# Wards and beds
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Bed:
    bed_id: str
    ward_name: str
    state: BedState = BedState.FREE
    admission_id: str | None = None


@dataclass(slots=True)
class Admission:
    admission_id: str
    patient_id: str
    ward_name: str
    bed_id: str
    triage: Triage
    admitted_at: datetime
    discharged_at: datetime | None = None
    outcome: str = ""

    @property
    def is_active(self) -> bool:
        return self.discharged_at is None


class Ward:
    """A named set of beds of one type. Beds are the contended resource; the ward is the pool."""

    __slots__ = ("name", "ward_type", "beds")

    def __init__(self, name: str, ward_type: WardType, bed_count: int) -> None:
        self.name = name
        self.ward_type = ward_type
        self.beds: dict[str, Bed] = {
            f"{name}-{i + 1:02d}": Bed(f"{name}-{i + 1:02d}", name) for i in range(bed_count)
        }

    def free_beds(self) -> list[Bed]:
        return [b for b in self.beds.values() if b.state is BedState.FREE]

    def occupied_beds(self) -> list[Bed]:
        return [b for b in self.beds.values() if b.state is BedState.OCCUPIED]

    @property
    def capacity(self) -> int:
        return len(self.beds)

    def __repr__(self) -> str:
        return f"Ward({self.name!r}, {len(self.free_beds())}/{self.capacity} free)"


# ---------------------------------------------------------------------------
# Strategy seam 2: what happens when the ward is full
# ---------------------------------------------------------------------------


class BedAllocationPolicy(ABC):
    """Decides whether a full ward may be made non-full for this arrival, and at whose expense.

    Returning `None` means "no bed": the caller raises. Returning an admission means "displace
    this patient", and the service then has to find them somewhere else to go.
    """

    @abstractmethod
    def choose_victim(self, arriving: Triage,
                      occupants: Sequence[Admission]) -> Admission | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NoPreemptionPolicy(BedAllocationPolicy):
    """First come, first served. Simple, defensible, and it turns away critical patients."""

    def choose_victim(self, arriving: Triage, occupants: Sequence[Admission]) -> Admission | None:
        return None


class TriagePreemptionPolicy(BedAllocationPolicy):
    """A higher-acuity arrival may displace the lowest-acuity occupant, subject to a floor.

    Two rules make this safe rather than merely aggressive. Strictly greater acuity is required,
    so equals never displace each other and the policy cannot thrash. And only occupants at or
    below `preemptible_at` may be moved at all, so an urgent patient is never bumped for a
    critical one — the elective admission is what gives way, which is exactly the clinical rule.
    """

    def __init__(self, preemptible_at: Triage = Triage.ELECTIVE) -> None:
        self._floor = preemptible_at

    def choose_victim(self, arriving: Triage, occupants: Sequence[Admission]) -> Admission | None:
        candidates = [a for a in occupants if a.triage <= self._floor and a.triage < arriving]
        if not candidates:
            return None
        # Lowest acuity first; among equals, the one admitted most recently has least invested.
        return max(candidates, key=lambda a: (-int(a.triage), a.admitted_at))


# ---------------------------------------------------------------------------
# Admissions
# ---------------------------------------------------------------------------


class AdmissionService:
    """Allocates beds across wards, with preemption when the policy allows it.

    One reentrant lock guards every bed in the hospital. That is coarse — two unrelated wards
    serialise against each other — but bed allocation is a hospital-wide decision the moment
    preemption and spill-over exist: a critical arrival in the ICU may move an elective patient
    into a general ward, so the two pools cannot be locked independently without risking a
    deadlock or a lost bed. It is reentrant because `admit` calls back into `_place` when it
    relocates the displaced patient.
    """

    def __init__(self, registry: PatientRegistry, clock: Clock,
                 policy: BedAllocationPolicy | None = None) -> None:
        self._registry = registry
        self._clock = clock
        self._policy = policy or NoPreemptionPolicy()
        self._wards: dict[str, Ward] = {}
        self._admissions: dict[str, Admission] = {}
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self.preemptions = 0

    def add_ward(self, ward: Ward) -> Ward:
        self._wards[ward.name] = ward
        return ward

    def ward(self, name: str) -> Ward:
        try:
            return self._wards[name]
        except KeyError:
            raise UnknownEntityError(f"no ward {name!r}") from None

    def wards_of(self, ward_type: WardType) -> list[Ward]:
        return [w for w in self._wards.values() if w.ward_type is ward_type]

    # -- allocation ---------------------------------------------------------
    def admit(self, patient_id: str, ward_type: WardType, triage: Triage) -> Admission:
        """Place a patient, preempting a lower-acuity occupant if the policy permits it."""
        record = self._registry.get(patient_id)
        now = self._clock()
        with self._lock:
            bed = self._free_bed(ward_type)
            if bed is None:
                bed = self._preempt(ward_type, triage, now)
            if bed is None:
                raise NoBedAvailableError(
                    f"no {ward_type.value} bed for a {triage.name.lower()} patient")
            return self._place(record, bed, triage, now)

    def _free_bed(self, ward_type: WardType) -> Bed | None:
        for ward in self.wards_of(ward_type):
            free = ward.free_beds()
            if free:
                return free[0]
        return None

    def _preempt(self, ward_type: WardType, triage: Triage, now: datetime) -> Bed | None:
        """Ask the policy for a victim, then find the victim somewhere else to go."""
        for ward in self.wards_of(ward_type):
            occupants = [self._admissions[b.admission_id] for b in ward.occupied_beds()
                         if b.admission_id is not None]
            victim = self._policy.choose_victim(triage, occupants)
            if victim is None:
                continue
            bed = ward.beds[victim.bed_id]
            self._release(bed)
            victim.discharged_at = now
            victim.outcome = f"preempted by a {triage.name.lower()} admission"
            self.preemptions += 1
            record = self._registry.get(victim.patient_id)
            record.append(now, "preempted", f"moved out of {bed.bed_id}: {victim.outcome}")
            self._relocate(record, victim, now)
            bed.state = BedState.FREE           # the displaced patient's bed, ready to reissue
            return bed
        return None

    def _relocate(self, record: PatientRecord, victim: Admission, now: datetime) -> None:
        """A displaced patient is not discharged into the car park: try a general ward first."""
        spare = self._free_bed(WardType.GENERAL)
        if spare is None:
            record.append(now, "waitlist", "no bed available after preemption; on the ward list")
            return
        moved = self._place(record, spare, victim.triage, now)
        moved.outcome = "relocated after preemption"

    def _place(self, record: PatientRecord, bed: Bed, triage: Triage, now: datetime) -> Admission:
        admission = Admission(
            admission_id=f"ADM{next(self._ids):04d}", patient_id=record.patient_id,
            ward_name=bed.ward_name, bed_id=bed.bed_id, triage=triage, admitted_at=now)
        bed.state = BedState.OCCUPIED
        bed.admission_id = admission.admission_id
        self._admissions[admission.admission_id] = admission
        record.append(now, "admitted", f"{bed.bed_id} ({triage.name.lower()})")
        return admission

    def _release(self, bed: Bed) -> None:
        bed.state = BedState.CLEANING
        bed.admission_id = None

    # -- lifecycle ----------------------------------------------------------
    def discharge(self, admission_id: str, outcome: str = "discharged") -> Admission:
        """Discharge leaves the bed in CLEANING, not FREE. Turnaround is a real constraint."""
        with self._lock:
            admission = self.admission(admission_id)
            if not admission.is_active:
                raise InvalidStateError(f"{admission_id} was discharged at {admission.discharged_at}")
            now = self._clock()
            admission.discharged_at = now
            admission.outcome = outcome
            self._release(self.ward(admission.ward_name).beds[admission.bed_id])
            stay = now - admission.admitted_at
            self._registry.get(admission.patient_id).append(
                now, "discharged", f"{admission.bed_id} after {stay.total_seconds() / 3600:.0f}h: {outcome}")
            return admission

    def mark_cleaned(self, bed_id: str) -> Bed:
        with self._lock:
            bed = self._bed(bed_id)
            if bed.state is not BedState.CLEANING:
                raise InvalidStateError(f"{bed_id} is {bed.state.value}, not awaiting cleaning")
            bed.state = BedState.FREE
            return bed

    def clean_all(self) -> int:
        with self._lock:
            dirty = [b for w in self._wards.values() for b in w.beds.values()
                     if b.state is BedState.CLEANING]
            for bed in dirty:
                bed.state = BedState.FREE
            return len(dirty)

    def admission(self, admission_id: str) -> Admission:
        try:
            return self._admissions[admission_id]
        except KeyError:
            raise UnknownEntityError(f"no admission {admission_id!r}") from None

    def _bed(self, bed_id: str) -> Bed:
        for ward in self._wards.values():
            if bed_id in ward.beds:
                return ward.beds[bed_id]
        raise UnknownEntityError(f"no bed {bed_id!r}")

    # -- observability ------------------------------------------------------
    def active_admissions(self) -> list[Admission]:
        return [a for a in self._admissions.values() if a.is_active]

    def census(self) -> dict[str, tuple[int, int]]:
        """Occupied over capacity, per ward. The number the bed manager stares at all day."""
        return {name: (len(w.occupied_beds()), w.capacity) for name, w in self._wards.items()}

    def check_invariants(self) -> None:
        """Every occupied bed has exactly one active admission, and vice versa."""
        occupied = {b.admission_id for w in self._wards.values() for b in w.beds.values()
                    if b.state is BedState.OCCUPIED}
        active = {a.admission_id for a in self.active_admissions()}
        if occupied != active:
            raise InvalidStateError(f"bed/admission mismatch: {occupied ^ active}")


# ---------------------------------------------------------------------------
# Facade
# ---------------------------------------------------------------------------


class Hospital:
    """One object the outside world talks to, delegating to the two services and the registry.

    A facade earns its place here because the three collaborators have to agree on a clock and a
    patient registry, and because the interesting operations (admit from a consultation) touch
    more than one of them.
    """

    def __init__(self, clock: Clock, policy: BedAllocationPolicy | None = None) -> None:
        self.clock = clock
        self.patients = PatientRegistry()
        self.appointments = AppointmentService(self.patients, clock)
        self.admissions = AdmissionService(self.patients, clock, policy)

    def register_patient(self, name: str, born: datetime,
                         allergies: Sequence[str] = ()) -> PatientRecord:
        record = self.patients.register(name, born, allergies)
        record.append(self.clock(), "registered", f"age {record.age_at(self.clock())}")
        return record

    def history(self, patient_id: str) -> list[VisitEntry]:
        return list(self.patients.get(patient_id).history)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def _dt(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute)


def demo() -> None:
    clock = ManualClock(_dt(2, 8, 0))
    hospital = Hospital(clock, TriagePreemptionPolicy())

    # --- 1. patients and published availability ----------------------------
    print("== A clinic is a set of published slots, and they are the contended resource ==")
    ada = hospital.register_patient("Ada Lovelace", datetime(1975, 12, 10), ("penicillin",))
    bo = hospital.register_patient("Bo Nilsson", datetime(1990, 4, 2))
    cai = hospital.register_patient("Cai Wen", datetime(1958, 7, 19))
    dee = hospital.register_patient("Dee Okafor", datetime(2001, 1, 30))

    heart = hospital.appointments.add_doctor(Doctor("D1", "Dr Chen", Specialty.CARDIOLOGY))
    heart2 = hospital.appointments.add_doctor(Doctor("D2", "Dr Okonkwo", Specialty.CARDIOLOGY))
    heart.publish(_dt(2, 9, 0), count=6)
    heart2.publish(_dt(2, 10, 30), count=4)
    print(f"  {len(hospital.patients)} patients registered; {heart.name} published 6 slots from "
          f"{heart.free_slots(clock())[0].slot}")

    # --- 2. booking, and the two ways it can be refused ---------------------
    first = heart.free_slots(clock())[0]
    booking = hospital.appointments.book(ada.patient_id, heart.doctor_id, first.slot_id)
    assert booking.status is AppointmentStatus.SCHEDULED
    try:
        hospital.appointments.book(bo.patient_id, heart.doctor_id, first.slot_id)
        raise AssertionError("the same slot cannot be sold twice")
    except SlotUnavailableError as exc:
        print(f"  double booking refused: {exc}")
    adjacent = heart.free_slots(clock())[0]          # 09:30: adjacent to Ada's slot, not overlapping
    same_time = Doctor("D3", "Dr Roy", Specialty.GENERAL)
    hospital.appointments.add_doctor(same_time)
    same_time.publish(_dt(2, 9, 0), count=1)
    try:
        hospital.appointments.book(ada.patient_id, "D3", same_time.free_slots(clock())[0].slot_id)
        raise AssertionError("a patient cannot be in two rooms at once")
    except DoubleBookingError as exc:
        print(f"  patient double-booking refused: {exc}")
    assert adjacent.is_free, "an adjacent slot is not an overlapping one"

    # --- 3. cancellation returns the slot to the pool -----------------------
    print("== Cancelling is only useful if the slot comes back ==")
    before = len(heart.free_slots(clock()))
    hospital.appointments.cancel(booking.appointment_id)
    after = len(heart.free_slots(clock()))
    assert after == before + 1, (before, after)
    rebooked = hospital.appointments.book(bo.patient_id, heart.doctor_id, first.slot_id)
    assert rebooked.slot == booking.slot
    print(f"  Ada cancelled {booking.slot}; free slots {before} -> {after}; "
          f"Bo took the same slot as {rebooked.appointment_id}")
    try:
        hospital.appointments.cancel(booking.appointment_id)
        raise AssertionError("cancelling twice must fail")
    except InvalidStateError as exc:
        print(f"  {exc}")

    # --- 4. the matcher decides which doctor, and the two disagree ----------
    print("== Same request, two matchers, two answers ==")
    # Dr Chen is the busier of the two but has the earlier gap, which is the case that separates
    # what the patient wants from what the clinic manager wants.
    hospital.appointments.book(cai.patient_id, heart.doctor_id,
                               heart.free_slots(clock())[0].slot_id)
    picks: dict[str, str] = {}
    for matcher in (EarliestAvailableMatcher(), LeastLoadedMatcher()):
        found = matcher.match(hospital.appointments.doctors_for(Specialty.CARDIOLOGY), clock())
        assert found is not None
        picks[matcher.name] = f"{found[0].name} at {found[1].slot}"
        print(f"  {matcher.name:<26} -> {picks[matcher.name]}")
    assert picks["EarliestAvailableMatcher"] != picks["LeastLoadedMatcher"], picks
    appointment = hospital.appointments.book_next(dee.patient_id, Specialty.CARDIOLOGY,
                                                  LeastLoadedMatcher())

    # --- 5. the consultation lands in the record ----------------------------
    clock.advance(hours=1)
    hospital.appointments.complete(rebooked.appointment_id, "ECG normal; review in 6 months")
    hospital.appointments.mark_no_show(appointment.appointment_id)
    assert len(bo.entries_of("consult")) == 1

    # --- 6. beds, and the last one in the ICU -------------------------------
    print("== Bed allocation: the interesting case is the last bed ==")
    hospital.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=2))
    hospital.admissions.add_ward(Ward("Nightingale", WardType.GENERAL, bed_count=3))
    urgent = hospital.admissions.admit(cai.patient_id, WardType.ICU, Triage.URGENT)
    elective = hospital.admissions.admit(bo.patient_id, WardType.ICU, Triage.ELECTIVE)
    assert hospital.admissions.census()["ICU"] == (2, 2)
    print(f"  ICU full: {urgent.bed_id} urgent (Cai), {elective.bed_id} elective (Bo)")

    critical = hospital.admissions.admit(ada.patient_id, WardType.ICU, Triage.CRITICAL)
    assert critical.bed_id == elective.bed_id, "the critical patient takes the elective bed"
    assert not hospital.admissions.admission(elective.admission_id).is_active
    assert hospital.admissions.admission(urgent.admission_id).is_active, "urgent is not preemptible"
    assert hospital.admissions.preemptions == 1
    hospital.admissions.check_invariants()
    print(f"  critical arrival preempted the elective admission for {critical.bed_id}; "
          f"the urgent patient in {urgent.bed_id} was untouched")
    relocated = [e for e in bo.history if e.kind in ("preempted", "admitted")][-2:]
    assert bo.entries_of("preempted"), bo.history
    assert any("Nightingale" in e.detail for e in relocated), relocated
    print(f"  Bo was not turned out: {relocated[-1]}")

    # --- 7. the same arrival under the strict policy ------------------------
    strict = Hospital(clock, NoPreemptionPolicy())
    strict.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=1))
    p1 = strict.register_patient("Eve Adjei", datetime(1980, 5, 5))
    p2 = strict.register_patient("Fay Duarte", datetime(1966, 9, 9))
    strict.admissions.admit(p1.patient_id, WardType.ICU, Triage.ELECTIVE)
    try:
        strict.admissions.admit(p2.patient_id, WardType.ICU, Triage.CRITICAL)
        raise AssertionError("the strict policy must refuse")
    except NoBedAvailableError as exc:
        print(f"  {NoPreemptionPolicy().name}: {exc} (the policy is the only difference)")

    # --- 8. discharge, cleaning, and reuse ----------------------------------
    print("== A discharged bed is not immediately a free bed ==")
    clock.advance(hours=30)
    hospital.admissions.discharge(critical.admission_id, "stepped down to the ward")
    icu = hospital.admissions.ward("ICU")
    assert icu.beds[critical.bed_id].state is BedState.CLEANING
    assert len(icu.free_beds()) == 0, "cleaning beds are not allocatable"
    cleaned = hospital.admissions.clean_all()
    assert icu.beds[critical.bed_id].state is BedState.FREE
    print(f"  discharged Ada after 30h; {cleaned} bed(s) cleaned; "
          f"census {hospital.admissions.census()}")
    hospital.admissions.check_invariants()

    # --- 9. the record is the story -----------------------------------------
    print("== The patient record is append-only, and it reads as a narrative ==")
    for entry in hospital.history(bo.patient_id):
        print(f"    {entry}")
    assert [e.kind for e in bo.history][:3] == ["registered", "booked", "consult"], bo.history

    # --- 10. contention: six threads, two ICU beds --------------------------
    print("== Contention is the whole reason the allocator holds a lock ==")
    racy = Hospital(clock, NoPreemptionPolicy())
    racy.admissions.add_ward(Ward("ICU", WardType.ICU, bed_count=2))
    contenders = [racy.register_patient(f"Patient {i}", datetime(1990, 1, 1)) for i in range(6)]
    won: list[str] = []
    lost: list[str] = []
    guard = threading.Lock()

    def rush(record: PatientRecord) -> None:
        try:
            admission = racy.admissions.admit(record.patient_id, WardType.ICU, Triage.CRITICAL)
        except NoBedAvailableError:
            with guard:
                lost.append(record.patient_id)
        else:
            with guard:
                won.append(admission.bed_id)

    threads = [threading.Thread(target=rush, args=(r,)) for r in contenders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    assert not any(t.is_alive() for t in threads), "every admitting thread must finish"
    assert len(won) == 2 and len(set(won)) == 2, (won, lost)
    assert len(lost) == 4, lost
    racy.admissions.check_invariants()
    print(f"  6 critical arrivals, 2 beds: {sorted(won)} allocated, {len(lost)} refused, "
          f"no bed issued twice")

    # --- 11. slot contention behaves the same way ---------------------------
    solo = racy.appointments.add_doctor(Doctor("D9", "Dr Singh", Specialty.GENERAL))
    solo.publish(_dt(4, 9, 0), count=1)
    slot_id = solo.free_slots(clock())[0].slot_id
    booked: list[str] = []
    refused: list[str] = []

    def grab(record: PatientRecord) -> None:
        try:
            racy.appointments.book(record.patient_id, "D9", slot_id)
        except SlotUnavailableError:
            with guard:
                refused.append(record.patient_id)
        else:
            with guard:
                booked.append(record.patient_id)

    threads = [threading.Thread(target=grab, args=(r,)) for r in contenders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    assert len(booked) == 1 and len(refused) == 5, (booked, refused)
    print(f"  6 patients, 1 slot: exactly {len(booked)} booking, {len(refused)} refusals")
    print("all hospital invariants hold")


if __name__ == "__main__":
    demo()
