"""Extension 1 (SDE-1) — Major-restricted and honours-only sections.

The registrar wants some sections closed to everyone outside a set of declared majors: the
honours seminar is for CS majors, the nursing clinical is for nursing students. This is exactly
the case the README names when it says new refusal reasons arrive every few years.

The whole point is that it costs *nothing* in the core. `RegistrationRule` is already the seam and
`RegistrationService` takes the chain as a constructor argument, so a major restriction is one more
class appended to a tuple. If you found yourself editing `RegistrationService`, `hold`, or
`RegistrationContext`, the Chain-of-validation-rules seam was not being used. Note what falls out
for free because the service walks the *same* list everywhere: `join_waitlist` refuses a non-major
rather than letting them queue for a seat they can never take, and `_promote` skips a waitlisted
student who changed major while waiting — neither needed a line of code here.

Client contract delta: `hold`, `join_waitlist` and promotion can now refuse for a sixth reason,
`MajorRestrictionError`. It subclasses `RegistrationError`, so a caller that catches the base class
is unaffected; a caller that enumerates the five documented types must add one. Everything else —
seat semantics, atomicity, the guarantee that a rejected registration leaves the roster untouched —
is unchanged, which is the tell that this was a well-placed extension point.

    python3 problems/course-registration/extension_1_major_restriction.py
"""
from __future__ import annotations

from datetime import time as clock_time

from solution import (
    Course,
    CreditLimitRule,
    DuplicateRule,
    EnrollmentState,
    Grade,
    MeetingPattern,
    NoPrerequisite,
    PrerequisiteRule,
    RegistrationContext,
    RegistrationError,
    RegistrationRule,
    RegistrationService,
    Section,
    TimeConflictRule,
    Transcript,
)


class MajorRestrictionError(RegistrationError):
    """Refused because the section is reserved for other majors."""


class MajorRestrictionRule(RegistrationRule):
    """Only students in an allowed major may register for a restricted section.

    The rule owns its own two registries rather than widening `RegistrationContext`: a student's
    major and a section's allowlist are this rule's business and nobody else's. `RegistrationContext`
    already carries the transcript (which knows the student) and the section (which knows its id),
    which is all the rule needs to look both up.

    Both registries are live: the registrar declares majors and opens sections up mid-registration,
    and because promotion re-runs the chain, a change is respected by the waitlist immediately.
    """

    def __init__(self) -> None:
        self._major_of: dict[str, str] = {}
        self._restricted: dict[str, frozenset[str]] = {}

    # -- registrar operations ---------------------------------------------

    def declare(self, student_id: str, major: str) -> None:
        self._major_of[student_id] = major

    def restrict(self, section_id: str, *majors: str) -> None:
        self._restricted[section_id] = frozenset(majors)

    def open_up(self, section_id: str) -> None:
        self._restricted.pop(section_id, None)

    # -- the rule ----------------------------------------------------------

    def check(self, ctx: RegistrationContext) -> None:
        allowed = self._restricted.get(ctx.section.section_id)
        if allowed is None:
            return
        major = self._major_of.get(ctx.transcript.student_id)
        if major not in allowed:
            wanted = ", ".join(sorted(allowed))
            raise MajorRestrictionError(
                f"{ctx.section.section_id} is restricted to {wanted} "
                f"(student is {major or 'undeclared'})"
            )


def main() -> None:
    now = [0.0]
    majors = MajorRestrictionRule()
    # The one and only integration point: the new rule joins the chain.
    service = RegistrationService(
        rules=(majors, DuplicateRule(), PrerequisiteRule(), TimeConflictRule(), CreditLimitRule()),
        clock=lambda: now[0],
    )

    seminar = Course("CS480", "Honours Seminar", 3, NoPrerequisite())
    tr_15 = MeetingPattern(frozenset({1, 3}), clock_time(15, 0), clock_time(16, 30))
    section = service.offer(Section("CS480-A", seminar, capacity=1, meets=tr_15, instructor="lamport"))
    majors.restrict("CS480-A", "CS")

    for student, major in (("ana", "CS"), ("bo", "MATH"), ("cy", "CS"), ("dee", "CS")):
        service.admit(Transcript(student, {"CS101": Grade.A}))
        majors.declare(student, major)
    print("CS480-A: 1 seat, restricted to CS majors")

    ana = service.hold("ana", "CS480-A")
    service.confirm(ana.enrollment_id)
    assert section.seats_taken == 1
    print(f"ana (CS) enrolled: {section}")

    # A refused registration leaves the roster untouched — the core guarantee still holds for a
    # rule the core has never heard of, because the chain runs before any seat is touched.
    try:
        service.hold("bo", "CS480-A")
    except MajorRestrictionError as exc:
        print(f"bo (MATH) refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a MATH major must not get into a CS-restricted section")
    assert section.seats_taken == 1 and "bo" not in section.roster

    # Free: join_waitlist walks the same chain, so bo cannot queue for a seat he can never take.
    try:
        service.join_waitlist("bo", "CS480-A")
    except MajorRestrictionError as exc:
        print(f"bo cannot even queue: {exc}")
    else:  # pragma: no cover
        raise AssertionError("waitlisting must not skip a check enrolment performs")
    assert service.waitlist_of("CS480-A") == []

    cy = service.join_waitlist("cy", "CS480-A")
    dee = service.join_waitlist("dee", "CS480-A")
    assert service.waitlist_of("CS480-A") == ["cy", "dee"]
    assert (cy.waitlist_position, dee.waitlist_position) == (1, 2)
    print(f"waitlist: {service.waitlist_of('CS480-A')}")

    # Also free: cy switches out of CS while waiting. Promotion re-runs the chain against current
    # state, so the seat skips past him rather than enrolling someone now ineligible.
    majors.declare("cy", "ECON")
    promoted = service.drop(ana.enrollment_id)
    assert promoted is not None
    assert promoted.student_id == "dee", promoted.student_id
    assert promoted.state is EnrollmentState.ENROLLED
    assert promoted.enrollment_id == dee.enrollment_id
    print(f"ana dropped; cy (now ECON) skipped, {promoted.student_id} promoted")

    # The skip is silent and terminal, exactly as the base contract says: cy is off the queue while
    # his enrolment record still reads waitlisted. Notifying him is a production concern.
    assert service.waitlist_of("CS480-A") == []
    assert cy.state is EnrollmentState.WAITLISTED
    assert section.roster == {"dee"}

    # The registry is live in both directions: opening the section up lets bo queue after all.
    majors.open_up("CS480-A")
    bo = service.join_waitlist("bo", "CS480-A")
    assert service.waitlist_of("CS480-A") == ["bo"] and bo.waitlist_position == 1
    print(f"restriction lifted; waitlist: {service.waitlist_of('CS480-A')}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
