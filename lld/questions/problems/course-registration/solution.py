"""
Course Registration — enrolling students under capacity, prerequisites and a waitlist.

Central abstraction: `Requirement`, a composite boolean expression over a transcript, so
"CS201 with a C or better, and either MATH200 or STAT200" is a tree that can both evaluate itself
and explain why it failed. Around it sits a rule chain (`RegistrationRule`) that every enrolment
passes through, and a waitlist whose promotion order is a policy.
Patterns: Composite (`Requirement`), Chain of validation rules, Strategy (`WaitlistPolicy`),
hold -> confirm -> drop state machine with an injectable clock.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from datetime import time as clock_time
from enum import Enum
from typing import Callable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class RegistrationError(Exception):
    """Base class for deliberate failures in the registration domain."""


class PrerequisiteError(RegistrationError):
    pass


class UnknownEnrollmentError(RegistrationError):
    pass


class UnknownSectionError(RegistrationError):
    pass


class SectionFullError(RegistrationError):
    pass


class ScheduleConflictError(RegistrationError):
    pass


class CreditLimitError(RegistrationError):
    pass


class DuplicateEnrollmentError(RegistrationError):
    pass


class InvalidTransitionError(RegistrationError):
    pass


class HoldExpiredError(RegistrationError):
    pass


# ---------------------------------------------------------------------------
# Value objects and closed sets
# ---------------------------------------------------------------------------


class Grade(Enum):
    A = 4.0
    B = 3.0
    C = 2.0
    D = 1.0
    F = 0.0

    def __ge__(self, other: Grade) -> bool:
        return self.value >= other.value


class EnrollmentState(Enum):
    HELD = "held"
    ENROLLED = "enrolled"
    WAITLISTED = "waitlisted"
    DROPPED = "dropped"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class MeetingPattern:
    """Weekdays plus a daily time range. Two sections clash if they share a day and overlap."""

    days: frozenset[int]
    start: clock_time
    end: clock_time

    def conflicts(self, other: MeetingPattern) -> bool:
        return bool(self.days & other.days) and self.start < other.end and other.start < self.end

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        names = "MTWRF"
        return f"{''.join(names[d] for d in sorted(self.days))} {self.start:%H:%M}-{self.end:%H:%M}"


@dataclass(frozen=True, slots=True)
class Course:
    code: str
    title: str
    credits: int
    requirement: Requirement


@dataclass(slots=True)
class Transcript:
    """What the student has already done. `standing` is total credits earned."""

    student_id: str
    completed: dict[str, Grade] = field(default_factory=dict)

    def grade_in(self, code: str) -> Grade | None:
        return self.completed.get(code)

    @property
    def standing(self) -> int:
        return len(self.completed) * 3


# ---------------------------------------------------------------------------
# Prerequisites as a composite expression
# ---------------------------------------------------------------------------


class Requirement(ABC):
    """A boolean expression over a transcript.

    Prerequisites are naturally recursive — "CS201 with a C, and one of MATH200 or STAT200" — so
    the model is a tree, not a list of course codes. Every node can also explain itself, which is
    what turns a rejection into an actionable message instead of "not eligible".
    """

    @abstractmethod
    def satisfied_by(self, transcript: Transcript) -> bool: ...

    @abstractmethod
    def explain(self, transcript: Transcript) -> list[str]:
        """The unmet leaves, from this node down. Empty when satisfied."""

    def __and__(self, other: Requirement) -> Requirement:
        return AllOf(self, other)

    def __or__(self, other: Requirement) -> Requirement:
        return AnyOf(self, other)


class NoPrerequisite(Requirement):
    def satisfied_by(self, transcript: Transcript) -> bool:
        return True

    def explain(self, transcript: Transcript) -> list[str]:
        return []


class Passed(Requirement):
    """Leaf: a course completed at or above a minimum grade."""

    def __init__(self, code: str, minimum: Grade = Grade.D) -> None:
        self._code = code
        self._minimum = minimum

    def satisfied_by(self, transcript: Transcript) -> bool:
        grade = transcript.grade_in(self._code)
        return grade is not None and grade >= self._minimum

    def explain(self, transcript: Transcript) -> list[str]:
        if self.satisfied_by(transcript):
            return []
        grade = transcript.grade_in(self._code)
        got = f"got {grade.name}" if grade else "not taken"
        return [f"{self._code} >= {self._minimum.name} ({got})"]


class AllOf(Requirement):
    def __init__(self, *parts: Requirement) -> None:
        self._parts = parts

    def satisfied_by(self, transcript: Transcript) -> bool:
        return all(part.satisfied_by(transcript) for part in self._parts)

    def explain(self, transcript: Transcript) -> list[str]:
        return [reason for part in self._parts for reason in part.explain(transcript)]


class AnyOf(Requirement):
    def __init__(self, *parts: Requirement) -> None:
        self._parts = parts

    def satisfied_by(self, transcript: Transcript) -> bool:
        return any(part.satisfied_by(transcript) for part in self._parts)

    def explain(self, transcript: Transcript) -> list[str]:
        if self.satisfied_by(transcript):
            return []
        inner = [reason for part in self._parts for reason in part.explain(transcript)]
        return [f"one of [{'; '.join(inner)}]"]


class ClassStanding(Requirement):
    """Leaf that is not about a course at all — which is the point of the abstraction."""

    def __init__(self, minimum_credits: int) -> None:
        self._minimum = minimum_credits

    def satisfied_by(self, transcript: Transcript) -> bool:
        return transcript.standing >= self._minimum

    def explain(self, transcript: Transcript) -> list[str]:
        if self.satisfied_by(transcript):
            return []
        return [f"{self._minimum} credits of standing (has {transcript.standing})"]


# ---------------------------------------------------------------------------
# Sections and enrolments
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Enrollment:
    enrollment_id: str
    student_id: str
    section_id: str
    state: EnrollmentState
    expires_at: float
    waitlist_position: int | None = None

    @property
    def occupies_seat(self) -> bool:
        return self.state in (EnrollmentState.HELD, EnrollmentState.ENROLLED)


class Section:
    """One offering of a course: capacity, roster, waitlist, meeting pattern."""

    def __init__(self, section_id: str, course: Course, capacity: int,
                 meets: MeetingPattern, instructor: str) -> None:
        self.section_id = section_id
        self.course = course
        self.capacity = capacity
        self.meets = meets
        self.instructor = instructor
        self.roster: set[str] = set()
        self.waitlist: deque[str] = deque()
        self.lock = threading.RLock()

    @property
    def seats_taken(self) -> int:
        return len(self.roster)

    @property
    def seats_free(self) -> int:
        return self.capacity - self.seats_taken

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.section_id} {self.course.code} {self.meets} {self.seats_taken}/{self.capacity}"


# ---------------------------------------------------------------------------
# Extensibility seam 1: registration rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RegistrationContext:
    transcript: Transcript
    section: Section
    current_sections: tuple[Section, ...]
    credit_cap: int


class RegistrationRule(ABC):
    """One reason a registration can be refused. The registrar adds new ones every few years —
    holds for unpaid fees, major restrictions, honours-only sections — so they are a list the
    service walks, not a method that grows."""

    @abstractmethod
    def check(self, ctx: RegistrationContext) -> None: ...


class PrerequisiteRule(RegistrationRule):
    def check(self, ctx: RegistrationContext) -> None:
        requirement = ctx.section.course.requirement
        if not requirement.satisfied_by(ctx.transcript):
            unmet = "; ".join(requirement.explain(ctx.transcript))
            raise PrerequisiteError(f"{ctx.section.course.code} needs {unmet}")


class DuplicateRule(RegistrationRule):
    """You may not sit the same course twice at once, nor retake one you already passed."""

    def check(self, ctx: RegistrationContext) -> None:
        code = ctx.section.course.code
        if any(sec.course.code == code for sec in ctx.current_sections):
            raise DuplicateEnrollmentError(f"already registered for {code}")
        grade = ctx.transcript.grade_in(code)
        if grade is not None and grade >= Grade.D:
            raise DuplicateEnrollmentError(f"{code} already passed with a {grade.name}")


class TimeConflictRule(RegistrationRule):
    def check(self, ctx: RegistrationContext) -> None:
        for other in ctx.current_sections:
            if other.meets.conflicts(ctx.section.meets):
                raise ScheduleConflictError(
                    f"{ctx.section.section_id} ({ctx.section.meets}) clashes with "
                    f"{other.section_id} ({other.meets})"
                )


class CreditLimitRule(RegistrationRule):
    def check(self, ctx: RegistrationContext) -> None:
        load = sum(sec.course.credits for sec in ctx.current_sections)
        if load + ctx.section.course.credits > ctx.credit_cap:
            raise CreditLimitError(
                f"{load + ctx.section.course.credits} credits exceeds the {ctx.credit_cap} cap"
            )


# ---------------------------------------------------------------------------
# Extensibility seam 2: who gets the freed seat
# ---------------------------------------------------------------------------


class WaitlistPolicy(ABC):
    @abstractmethod
    def next_up(self, waiting: Sequence[str], transcripts: dict[str, Transcript]) -> str | None: ...


class FifoWaitlist(WaitlistPolicy):
    """Queue order. Easy to explain to a student, which matters more than it sounds."""

    def next_up(self, waiting: Sequence[str], transcripts: dict[str, Transcript]) -> str | None:
        return waiting[0] if waiting else None


class SeniorityWaitlist(WaitlistPolicy):
    """Seniors first — the registrar's answer when a course is required for graduation."""

    def next_up(self, waiting: Sequence[str], transcripts: dict[str, Transcript]) -> str | None:
        if not waiting:
            return None
        return max(waiting, key=lambda sid: (transcripts[sid].standing, -waiting.index(sid)))


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class RegistrationService:
    """Hold a seat, confirm it, drop it, and promote the waitlist.

    Locking: one `RLock` per section, because a seat is contended only with other students
    wanting that section. Cross-section invariants (credit cap, time conflicts) read a student's
    other sections without holding their locks — a deliberate weakening, see the README.
    """

    CREDIT_CAP = 18

    def __init__(
        self,
        rules: Sequence[RegistrationRule] | None = None,
        waitlist_policy: WaitlistPolicy | None = None,
        hold_ttl: float = 900.0,
        clock: Callable[[], float] = time.monotonic,
        credit_cap: int = CREDIT_CAP,
    ) -> None:
        self._rules = tuple(rules or (DuplicateRule(), PrerequisiteRule(),
                                      TimeConflictRule(), CreditLimitRule()))
        self._waitlist_policy = waitlist_policy or FifoWaitlist()
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._credit_cap = credit_cap
        self._sections: dict[str, Section] = {}
        self._transcripts: dict[str, Transcript] = {}
        self._enrollments: dict[str, Enrollment] = {}
        self._by_student: dict[str, list[Enrollment]] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- catalogue ---------------------------------------------------------

    def offer(self, section: Section) -> Section:
        with self._registry_lock:
            self._sections[section.section_id] = section
        return section

    def admit(self, transcript: Transcript) -> Transcript:
        with self._registry_lock:
            self._transcripts[transcript.student_id] = transcript
        return transcript

    def schedule_of(self, student_id: str) -> list[Section]:
        with self._registry_lock:
            return [
                self._sections[enr.section_id]
                for enr in self._by_student.get(student_id, [])
                if enr.occupies_seat
            ]

    def eligible(self, student_id: str, section_id: str) -> tuple[bool, list[str]]:
        """Used by the catalogue UI: can this student take this, and if not, why not."""
        transcript = self._transcripts[student_id]
        requirement = self._sections[section_id].course.requirement
        return requirement.satisfied_by(transcript), requirement.explain(transcript)

    # -- registration ------------------------------------------------------

    def hold(self, student_id: str, section_id: str) -> Enrollment:
        """Put a seat in the cart. Every rule runs before any seat is touched."""
        self._sweep_expired()
        transcript = self._transcripts[student_id]
        section = self._sections[section_id]
        ctx = RegistrationContext(
            transcript=transcript,
            section=section,
            current_sections=tuple(self.schedule_of(student_id)),
            credit_cap=self._credit_cap,
        )
        for rule in self._rules:
            rule.check(ctx)
        with section.lock:
            if section.seats_free <= 0:
                raise SectionFullError(f"{section_id} is full ({section.capacity} seats)")
            section.roster.add(student_id)
        return self._record(student_id, section_id, EnrollmentState.HELD)


    def _require_enrollment(self, enrollment_id: str) -> Enrollment:
        """Caller holds the lock. A miss is a client error, not a dict miss."""
        try:
            return self._enrollments[enrollment_id]
        except KeyError as exc:
            raise UnknownEnrollmentError(enrollment_id) from exc

    def confirm(self, enrollment_id: str) -> Enrollment:
        self._sweep_expired()
        with self._registry_lock:
            enrollment = self._require_enrollment(enrollment_id)
            if enrollment.state is EnrollmentState.EXPIRED:
                raise HoldExpiredError(f"{enrollment_id} expired before the student submitted")
            if enrollment.state is not EnrollmentState.HELD:
                raise InvalidTransitionError(f"{enrollment_id} is {enrollment.state.value}")
            enrollment.state = EnrollmentState.ENROLLED
            return enrollment

    def join_waitlist(self, student_id: str, section_id: str) -> Enrollment:
        """Waitlisting still runs the rules: a student who cannot take the course should not be
        told to wait for it."""
        transcript = self._transcripts[student_id]
        section = self._sections[section_id]
        ctx = RegistrationContext(transcript, section, tuple(self.schedule_of(student_id)),
                                  self._credit_cap)
        for rule in self._rules:
            rule.check(ctx)
        with section.lock:
            if student_id not in section.waitlist:
                section.waitlist.append(student_id)
            position = list(section.waitlist).index(student_id) + 1
        enrollment = self._record(student_id, section_id, EnrollmentState.WAITLISTED)
        enrollment.waitlist_position = position
        return enrollment

    def drop(self, enrollment_id: str) -> Enrollment | None:
        """Returns the promoted enrolment, if the freed seat went to someone waiting."""
        with self._registry_lock:
            enrollment = self._require_enrollment(enrollment_id)
            if enrollment.state in (EnrollmentState.DROPPED, EnrollmentState.EXPIRED):
                raise InvalidTransitionError(f"cannot drop a {enrollment.state.value} enrolment")
            was_seated = enrollment.occupies_seat
            enrollment.state = EnrollmentState.DROPPED
        section = self._sections[enrollment.section_id]
        with section.lock:
            section.roster.discard(enrollment.student_id)
            if enrollment.student_id in section.waitlist:
                section.waitlist.remove(enrollment.student_id)
            return self._promote(section) if was_seated else None

    def waitlist_of(self, section_id: str) -> list[str]:
        try:
            section = self._sections[section_id]
        except KeyError as exc:
            raise UnknownSectionError(section_id) from exc
        return list(section.waitlist)

    # -- internals ---------------------------------------------------------

    def _record(self, student_id: str, section_id: str, state: EnrollmentState) -> Enrollment:
        enrollment = Enrollment(
            enrollment_id=f"enr-{next(self._ids):04d}",
            student_id=student_id,
            section_id=section_id,
            state=state,
            expires_at=self._clock() + self._hold_ttl,
        )
        with self._registry_lock:
            self._enrollments[enrollment.enrollment_id] = enrollment
            self._by_student.setdefault(student_id, []).append(enrollment)
        return enrollment

    def _promote(self, section: Section) -> Enrollment | None:
        """Called with the section lock held. Promotion re-runs the rules, because a student's
        schedule may have changed while they waited."""
        while section.seats_free > 0 and section.waitlist:
            candidate = self._waitlist_policy.next_up(list(section.waitlist), self._transcripts)
            if candidate is None:
                return None
            section.waitlist.remove(candidate)
            ctx = RegistrationContext(self._transcripts[candidate], section,
                                      tuple(self.schedule_of(candidate)), self._credit_cap)
            try:
                for rule in self._rules:
                    rule.check(ctx)
            except RegistrationError:
                continue  # no longer eligible; skip them rather than blocking the queue
            section.roster.add(candidate)
            with self._registry_lock:
                for enrollment in self._by_student.get(candidate, []):
                    if (enrollment.section_id == section.section_id
                            and enrollment.state is EnrollmentState.WAITLISTED):
                        enrollment.state = EnrollmentState.ENROLLED
                        enrollment.waitlist_position = None
                        return enrollment
            return self._record(candidate, section.section_id, EnrollmentState.ENROLLED)
        return None

    def _sweep_expired(self) -> list[Enrollment]:
        now = self._clock()
        with self._registry_lock:
            stale = [
                enr for enr in self._enrollments.values()
                if enr.state is EnrollmentState.HELD and enr.expires_at <= now
            ]
            for enrollment in stale:
                enrollment.state = EnrollmentState.EXPIRED
        for enrollment in stale:
            section = self._sections[enrollment.section_id]
            with section.lock:
                section.roster.discard(enrollment.student_id)
                self._promote(section)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    fake_now = [0.0]
    service = RegistrationService(hold_ttl=500.0, clock=lambda: fake_now[0], credit_cap=10)

    cs101 = Course("CS101", "Intro to CS", 4, NoPrerequisite())
    math200 = Course("MATH200", "Discrete Maths", 3, NoPrerequisite())
    phys100 = Course("PHYS100", "Mechanics", 4, NoPrerequisite())
    eng150 = Course("ENG150", "Technical Writing", 3, NoPrerequisite())
    cs201 = Course("CS201", "Data Structures", 4, Passed("CS101", Grade.C))
    cs301 = Course("CS301", "Algorithms", 4,
                   AllOf(Passed("CS201", Grade.C), AnyOf(Passed("MATH200"), Passed("STAT200")),
                         ClassStanding(9)))

    mwf_9 = MeetingPattern(frozenset({0, 2, 4}), clock_time(9, 0), clock_time(10, 0))
    mwf_930 = MeetingPattern(frozenset({0, 2, 4}), clock_time(9, 30), clock_time(10, 30))
    tr_11 = MeetingPattern(frozenset({1, 3}), clock_time(11, 0), clock_time(12, 30))
    tr_14 = MeetingPattern(frozenset({1, 3}), clock_time(14, 0), clock_time(15, 30))

    service.offer(Section("CS201-A", cs201, capacity=2, meets=mwf_9, instructor="knuth"))
    service.offer(Section("CS301-A", cs301, capacity=3, meets=tr_11, instructor="dijkstra"))
    service.offer(Section("MATH200-A", math200, capacity=10, meets=mwf_930, instructor="euler"))
    service.offer(Section("PHYS100-A", phys100, capacity=10, meets=tr_14, instructor="newton"))
    service.offer(Section("ENG150-A", eng150, capacity=10, meets=mwf_930, instructor="orwell"))

    service.admit(Transcript("ana", {"CS101": Grade.A, "MATH200": Grade.B, "CS201": Grade.B}))
    service.admit(Transcript("bo", {"CS101": Grade.C}))
    service.admit(Transcript("cy", {"CS101": Grade.D}))
    service.admit(Transcript("dee", {"CS101": Grade.A}))
    print("catalogue: CS201 needs CS101>=C; CS301 needs CS201>=C, MATH200 or STAT200, 9 credits")

    ok, why = service.eligible("bo", "CS301-A")
    print(f"is bo eligible for CS301? {ok} because {why}")
    assert not ok and len(why) == 3

    ana = service.hold("ana", "CS301-A")
    service.confirm(ana.enrollment_id)
    print(f"ana enrolled in CS301-A ({service._sections['CS301-A'].seats_taken}/3 seats)")
    assert ana.state is EnrollmentState.ENROLLED

    try:
        service.hold("cy", "CS201-A")
    except PrerequisiteError as exc:
        print(f"cy refused with a reason, not a shrug: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a D in CS101 does not satisfy CS101 >= C")

    bo = service.hold("bo", "CS201-A")
    service.confirm(bo.enrollment_id)
    dee = service.hold("dee", "CS201-A")
    service.confirm(dee.enrollment_id)
    print(f"CS201-A now {service._sections['CS201-A']}")
    assert service._sections["CS201-A"].seats_free == 0

    try:
        service.hold("ana", "CS201-A")
    except DuplicateEnrollmentError as exc:
        print(f"duplicate rejected: {exc}")

    # A full section pushes students onto the waitlist, still checking prerequisites.
    service.admit(Transcript("eli", {"CS101": Grade.B, "MATH200": Grade.A, "STAT200": Grade.B}))
    service.admit(Transcript("fay", {"CS101": Grade.B}))
    waiting_eli = service.join_waitlist("eli", "CS201-A")
    waiting_fay = service.join_waitlist("fay", "CS201-A")
    print(f"CS201-A waitlist: {service.waitlist_of('CS201-A')} "
          f"(eli #{waiting_eli.waitlist_position}, fay #{waiting_fay.waitlist_position})")
    assert service.waitlist_of("CS201-A") == ["eli", "fay"]

    try:
        service.join_waitlist("cy", "CS201-A")
    except PrerequisiteError as exc:
        print(f"waitlisting also enforces prerequisites: {exc}")

    # A drop frees a seat and the queue moves by itself.
    promoted = service.drop(bo.enrollment_id)
    assert promoted is not None
    print(f"bo dropped; {promoted.student_id} promoted off the waitlist into {promoted.section_id}")
    assert promoted.student_id == "eli" and promoted.state is EnrollmentState.ENROLLED
    assert service.waitlist_of("CS201-A") == ["fay"]

    # Schedule conflicts and credit caps are just more rules in the chain.
    try:
        service.hold("dee", "MATH200-A")
    except ScheduleConflictError as exc:
        print(f"schedule conflict rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("MWF 09:30 overlaps MWF 09:00")

    service.admit(Transcript("gus", {"CS101": Grade.A, "MATH200": Grade.A, "CS201": Grade.A}))
    gus_one = service.hold("gus", "CS301-A")
    service.confirm(gus_one.enrollment_id)
    gus_two = service.hold("gus", "PHYS100-A")
    service.confirm(gus_two.enrollment_id)
    try:
        service.hold("gus", "ENG150-A")
    except CreditLimitError as exc:
        print(f"credit cap enforced: {exc}")
    else:  # pragma: no cover
        raise AssertionError("8 credits plus a 3-credit course exceeds the 10-credit cap")

    # Seniority policy answers the same waitlist differently.
    senior_service = RegistrationService(waitlist_policy=SeniorityWaitlist(),
                                         clock=lambda: fake_now[0])
    senior_service.offer(Section("CS201-B", cs201, capacity=1, meets=mwf_9, instructor="knuth"))
    for name, transcript in (("hal", {"CS101": Grade.B}),
                             ("ivy", {"CS101": Grade.A, "MATH200": Grade.A, "CS301": Grade.B})):
        senior_service.admit(Transcript(name, transcript))
    senior_service.admit(Transcript("jo", {"CS101": Grade.B}))
    seated = senior_service.hold("jo", "CS201-B")
    senior_service.confirm(seated.enrollment_id)
    senior_service.join_waitlist("hal", "CS201-B")
    senior_service.join_waitlist("ivy", "CS201-B")
    senior_promoted = senior_service.drop(seated.enrollment_id)
    assert senior_promoted is not None
    print(f"SeniorityWaitlist promoted {senior_promoted.student_id} (FIFO would have taken hal)")
    assert senior_promoted.student_id == "ivy"

    # A seat sitting in an unsubmitted cart is not a seat.
    parked = service.hold("fay", "MATH200-A")
    print(f"fay parked {parked.section_id} in the cart; MATH200-A has "
          f"{service._sections['MATH200-A'].seats_taken} seats taken")
    fake_now[0] += 501.0
    expired = service._sweep_expired()
    print(f"TTL sweep expired {[e.enrollment_id for e in expired]} and released their seats")
    assert parked in expired and "fay" not in service._sections["MATH200-A"].roster
    assert ana.state is EnrollmentState.ENROLLED, "confirmed enrolments survive the sweep"

    try:
        service.drop(bo.enrollment_id)
    except InvalidTransitionError as exc:
        print(f"double drop rejected: {exc}")
    print("all invariants held")


if __name__ == "__main__":
    demo()
