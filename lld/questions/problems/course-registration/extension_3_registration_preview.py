"""Extension 3 (Staff) — A registration preview that is honest about what it cannot promise.

The catalogue team wants the green tick to mean something. Today `eligible()` answers the
*prerequisite* question and the README says so in capital letters: it "guarantees nothing about
whether `hold` will succeed", because duplicates, timetable clashes, the credit cap and seat
availability are all checked later. Students see "eligible", click, and get an error. The ask is
"make the preview tell me whether registration will work".

**The tension.** That request cannot be granted as stated, and the interesting work is deciding
what to promise instead.

  1. Widening `eligible()` breaks a contract that is load-bearing. It is documented as pure,
     prerequisite-only and safe to call in a loop over the whole catalogue; a full-chain version
     reads mutable shared state (seat counts, the student's own roster), goes from O(expression) to
     O(rules + sections), and — worse — *looks* like a gate, so callers start trusting it as one.
     So `eligible()` is left exactly as it is. This extension adds a differently-named call with a
     deliberately weaker promise.
  2. No preview can be exact, even a new one. Seats are contended by thousands of students, so a
     seat count is stale the moment it is read. And the README's own weakness applies here: the
     credit cap and the timetable are evaluated against a snapshot of the student's *other*
     sections with no per-student lock, so two concurrent holds can both pass. A preview that
     returns "yes" therefore cannot be a reservation — and neither, in the cross-section case, can
     `hold` itself. `main()` demonstrates both failures rather than asserting them away.

**The resolution: a one-sided guarantee.** `preview` classifies every blocker it finds as STICKY or
VOLATILE, and promises only in the direction that survives concurrency:

  * **STICKY blockers are binding.** If `preview` reports one, `hold` *will* refuse, for as long as
    the student's transcript and the course's requirement tree are unchanged — the only inputs a
    sticky rule reads, and neither moves during registration week. The UI can grey the button out.
  * **VOLATILE blockers, and a clear preview, promise nothing.** They are advice: "drop the 09:00
    lab and this clears". The button stays live and `hold` remains the only authority.
  * Anything unrecognised is classified VOLATILE. A one-sided guarantee must fail towards the side
    that promises nothing, so an unknown third-party rule can never manufacture a false certainty.

Classification belongs on the rule, exactly as the README argues an override's waivability does:
a rule may declare `volatility` and `preview` will trust it. The table here is a fallback for the
four shipped rules, plus the one case that needs real judgement — `DuplicateRule` is *sticky* when
you already passed the course (nothing you can do this term) and *volatile* when you are merely
registered for another section of it (drop it and try again). Collapsing those two into one answer
is what turns a preview into a shrug.

Client contract delta:
  * `eligible()` — unchanged, deliberately. Still prerequisites only, still not a gate.
  * New `preview(student_id, section_id) -> Preview`: side-effect free, and unlike `hold` it does
    *not* run the expiry sweep, so it is conservative about seats — it may report a section full
    that a sweep would open. Conservative on volatile facts, exact on sticky ones.
  * `hold` is untouched and remains the only call that can grant a seat.

    python3 problems/course-registration/extension_3_registration_preview.py
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import time as clock_time
from enum import Enum

from solution import (
    AllOf,
    AnyOf,
    ClassStanding,
    Course,
    CreditLimitRule,
    DuplicateEnrollmentError,
    DuplicateRule,
    Grade,
    MeetingPattern,
    NoPrerequisite,
    Passed,
    PrerequisiteRule,
    RegistrationContext,
    RegistrationError,
    RegistrationRule,
    RegistrationService,
    Section,
    SectionFullError,
    TimeConflictRule,
    Transcript,
)


class Volatility(Enum):
    """Whether a blocker can clear on its own between the preview and the click."""

    STICKY = "sticky"      # binding: hold will refuse
    VOLATILE = "volatile"  # advisory: may clear, may appear, promises nothing


@dataclass(frozen=True, slots=True)
class Blocker:
    rule: str
    volatility: Volatility
    reason: str

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"[{self.volatility.value}] {self.rule}: {self.reason}"


@dataclass(frozen=True, slots=True)
class Preview:
    student_id: str
    section_id: str
    blockers: tuple[Blocker, ...]

    @property
    def clear(self) -> bool:
        """Nothing blocking *right now*. Not a promise, not a reservation."""
        return not self.blockers

    @property
    def certainly_refused(self) -> bool:
        """The only load-bearing answer this class gives."""
        return any(b.volatility is Volatility.STICKY for b in self.blockers)

    @property
    def sticky(self) -> tuple[Blocker, ...]:
        return tuple(b for b in self.blockers if b.volatility is Volatility.STICKY)

    @property
    def volatile(self) -> tuple[Blocker, ...]:
        return tuple(b for b in self.blockers if b.volatility is Volatility.VOLATILE)


class PreviewingRegistrationService(RegistrationService):
    """Adds `preview`. Subclasses rather than wraps because it needs the *same* rule chain the
    service walks — a wrapper holding its own copy would drift, and a preview that checks a
    different set of rules than `hold` is worse than no preview at all."""

    def preview(self, student_id: str, section_id: str) -> Preview:
        """Run the whole chain in collect-all mode instead of fail-fast.

        Running each rule independently is only safe because the rules are pure functions of the
        context with no ordering between them — which is what the Chain-of-validation-rules seam
        buys and what makes `hold`, `join_waitlist` and `_promote` interchangeable users of it.
        """
        transcript = self._transcripts[student_id]
        section = self._sections[section_id]
        ctx = RegistrationContext(
            transcript=transcript,
            section=section,
            current_sections=tuple(self.schedule_of(student_id)),
            credit_cap=self._credit_cap,
        )
        blockers: list[Blocker] = []
        for rule in self._rules:
            try:
                rule.check(ctx)
            except RegistrationError as exc:
                blockers.append(Blocker(type(rule).__name__, self._volatility(rule, ctx), str(exc)))

        # Seat availability is not a rule: `hold` checks it under the section lock, after the
        # chain. Always volatile — it is the single most contended fact in the system.
        with section.lock:
            free = section.seats_free
        if free <= 0:
            blockers.append(Blocker(
                "SeatAvailability", Volatility.VOLATILE,
                f"{section_id} is full ({section.capacity} seats); waitlist is open",
            ))
        return Preview(student_id, section_id, tuple(blockers))

    def _volatility(self, rule: RegistrationRule, ctx: RegistrationContext) -> Volatility:
        declared = getattr(rule, "volatility", None)
        if isinstance(declared, Volatility):
            return declared  # the rule knows best; this is where the answer belongs
        if isinstance(rule, PrerequisiteRule):
            # Reads only the transcript and the requirement tree. Neither moves this term.
            return Volatility.STICKY
        if isinstance(rule, DuplicateRule):
            # Two different refusals wearing one exception type. Already passed it: sticky.
            # Merely registered for another section: drop that section and this clears.
            grade = ctx.transcript.grade_in(ctx.section.course.code)
            if grade is not None and grade >= Grade.D:
                return Volatility.STICKY
        return Volatility.VOLATILE  # including every rule we have never heard of


# --- two third-party rules, to show the classification seam ------------------


class SectionCancelledRule(RegistrationRule):
    """Administratively closed. Nothing the student can do, and the rule says so itself."""

    volatility = Volatility.STICKY

    def __init__(self) -> None:
        self.cancelled: set[str] = set()

    def check(self, ctx: RegistrationContext) -> None:
        if ctx.section.section_id in self.cancelled:
            raise RegistrationError(f"{ctx.section.section_id} has been cancelled")


class UnpaidFeesRule(RegistrationRule):
    """Declares nothing, so it is classified VOLATILE by default — which is also correct here,
    since paying the bill clears it. The default is safe, not lucky: it never over-promises."""

    def __init__(self) -> None:
        self.owing: set[str] = set()

    def check(self, ctx: RegistrationContext) -> None:
        if ctx.transcript.student_id in self.owing:
            raise RegistrationError(f"{ctx.transcript.student_id} has an unpaid balance")


class BarrierRule(RegistrationRule):
    """Demo instrument, not a feature: parks every `hold` until N of them have finished evaluating
    the chain, which turns the README's documented cross-section race into a deterministic test."""

    def __init__(self, parties: int) -> None:
        self._barrier = threading.Barrier(parties, timeout=5.0)
        self.armed = False

    def check(self, ctx: RegistrationContext) -> None:
        if self.armed:
            self._barrier.wait()


def build_catalogue(service: RegistrationService) -> None:
    cs201 = Course("CS201", "Data Structures", 4, Passed("CS101", Grade.C))
    cs301 = Course("CS301", "Algorithms", 4, AllOf(
        Passed("CS201", Grade.C), AnyOf(Passed("MATH200"), Passed("STAT200")), ClassStanding(9)))
    mwf_9 = MeetingPattern(frozenset({0, 2, 4}), clock_time(9, 0), clock_time(10, 0))
    tr_11 = MeetingPattern(frozenset({1, 3}), clock_time(11, 0), clock_time(12, 30))
    tr_14 = MeetingPattern(frozenset({1, 3}), clock_time(14, 0), clock_time(15, 30))
    service.offer(Section("CS201-A", cs201, capacity=2, meets=mwf_9, instructor="knuth"))
    service.offer(Section("CS301-A", cs301, capacity=1, meets=tr_11, instructor="dijkstra"))
    service.offer(Section("CS301-B", cs301, capacity=2, meets=tr_14, instructor="hoare"))


def main() -> None:
    now = [0.0]
    svc = PreviewingRegistrationService(clock=lambda: now[0], credit_cap=10)
    build_catalogue(svc)
    for name, completed in (
        ("ana", {"CS101": Grade.A, "CS201": Grade.B, "MATH200": Grade.B}),
        ("bo", {"CS101": Grade.C}),
        ("cy", {"CS101": Grade.D}),
        ("dee", {"CS101": Grade.A, "CS201": Grade.A}),
        ("eve", {"CS101": Grade.A, "CS201": Grade.A, "STAT200": Grade.B}),
        ("fay", {"CS101": Grade.A, "CS201": Grade.B, "MATH200": Grade.A}),
    ):
        svc.admit(Transcript(name, completed))

    # --- the gap, in three lines -----------------------------------------
    # dee passed CS201 with an A. `eligible` says yes, because prerequisites are all it answers.
    ok, why = svc.eligible("dee", "CS201-A")
    assert ok is True and why == [], (ok, why)
    dee_preview = svc.preview("dee", "CS201-A")
    assert dee_preview.certainly_refused
    assert [b.rule for b in dee_preview.sticky] == ["DuplicateRule"]
    print(f"eligible('dee','CS201-A') = {ok}; preview says {dee_preview.sticky[0]}")

    # --- the guarantee: sticky means hold will refuse ---------------------
    checked = 0
    for student in ("ana", "bo", "cy", "dee"):
        for section_id in ("CS201-A", "CS301-A"):
            p = svc.preview(student, section_id)
            if not p.certainly_refused:
                continue
            checked += 1
            try:
                svc.hold(student, section_id)
            except RegistrationError as exc:
                assert str(exc), exc
            else:  # pragma: no cover
                raise AssertionError(f"sticky preview for {student}/{section_id} was not binding")
    assert checked == 6, checked
    print(f"{checked}/8 pairs previewed as certainly refused; every one of them raised from hold")

    # A sticky refusal is binding about *whether*, not about *which error* — an earlier rule in the
    # fail-fast chain may fire first. cy is short of CS201, the maths alternative and standing, and
    # all three survive into the one blocker rather than collapsing to "not eligible".
    cy_preview = svc.preview("cy", "CS301-A")
    assert cy_preview.certainly_refused and len(cy_preview.sticky) == 1
    assert "CS201 >= C (not taken)" in cy_preview.sticky[0].reason
    assert "9 credits of standing (has 3)" in cy_preview.sticky[0].reason
    assert "one of [MATH200" in cy_preview.sticky[0].reason
    print(f"cy's disjunction survives into the preview: {cy_preview.sticky[0].reason}")

    # --- volatile means advice, and the advice is actionable --------------
    ana = svc.hold("ana", "CS301-A")
    svc.confirm(ana.enrollment_id)
    same_course = svc.preview("ana", "CS301-B")
    assert not same_course.certainly_refused, "she can fix this herself; do not grey the button out"
    assert [(b.rule, b.volatility) for b in same_course.blockers] == [
        ("DuplicateRule", Volatility.VOLATILE)]
    try:
        svc.hold("ana", "CS301-B")
    except DuplicateEnrollmentError as exc:
        print(f"ana blocked now, but not forever: {exc}")
    else:  # pragma: no cover
        raise AssertionError("two sections of CS301 at once is still a duplicate")
    svc.drop(ana.enrollment_id)
    assert svc.preview("ana", "CS301-B").clear
    ana_b = svc.hold("ana", "CS301-B")
    assert ana_b.section_id == "CS301-B"
    print("ana dropped CS301-A as advised and the volatile blocker cleared")

    # --- a clear preview is not a reservation ------------------------------
    eve_preview = svc.preview("eve", "CS301-A")
    fay_preview = svc.preview("fay", "CS301-A")
    assert eve_preview.clear and fay_preview.clear
    svc.confirm(svc.hold("eve", "CS301-A").enrollment_id)  # eve clicks first
    try:
        svc.hold("fay", "CS301-A")
    except SectionFullError as exc:
        print(f"fay's preview was clear and her hold still failed: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the last seat cannot be sold twice")
    assert svc.preview("fay", "CS301-A").blockers[0].rule == "SeatAvailability"
    assert not svc.preview("fay", "CS301-A").certainly_refused  # a seat may free up; never sticky

    # --- third-party rules classify themselves ----------------------------
    cancelled, fees = SectionCancelledRule(), UnpaidFeesRule()
    svc2 = PreviewingRegistrationService(
        rules=(cancelled, fees, DuplicateRule(), PrerequisiteRule(),
               TimeConflictRule(), CreditLimitRule()),
        clock=lambda: now[0], credit_cap=10)
    build_catalogue(svc2)
    svc2.admit(Transcript("gus", {"CS101": Grade.A, "CS201": Grade.A, "MATH200": Grade.A}))
    cancelled.cancelled.add("CS301-A")
    fees.owing.add("gus")
    p = svc2.preview("gus", "CS301-A")
    assert [(b.rule, b.volatility) for b in p.blockers] == [
        ("SectionCancelledRule", Volatility.STICKY), ("UnpaidFeesRule", Volatility.VOLATILE)]
    print("declared rule -> sticky; undeclared rule -> volatile (the safe default)")
    cancelled.cancelled.clear()
    fees.owing.clear()
    assert svc2.preview("gus", "CS301-A").clear

    # --- what the preview honestly cannot fix ------------------------------
    # Two tabs, two sections, one student. Both holds evaluate the credit cap against a snapshot
    # taken before either wrote, so both pass and the cap is breached — with no preview involved.
    barrier = BarrierRule(2)
    race = PreviewingRegistrationService(
        rules=(DuplicateRule(), PrerequisiteRule(), TimeConflictRule(), CreditLimitRule(), barrier),
        clock=lambda: now[0], credit_cap=10)
    build_catalogue(race)
    phys = Course("PHYS100", "Mechanics", 4, NoPrerequisite())
    eng = Course("ENG150", "Technical Writing", 3, NoPrerequisite())
    race.offer(Section("PHYS100-A", phys, capacity=5,
                       meets=MeetingPattern(frozenset({1, 3}), clock_time(16, 0), clock_time(17, 0)),
                       instructor="newton"))
    race.offer(Section("ENG150-A", eng, capacity=5,
                       meets=MeetingPattern(frozenset({0, 2}), clock_time(13, 0), clock_time(14, 0)),
                       instructor="orwell"))
    race.admit(Transcript("hal", {"CS101": Grade.A, "CS201": Grade.A, "MATH200": Grade.A}))
    race.confirm(race.hold("hal", "CS301-A").enrollment_id)  # 4 credits of a 10-credit cap

    assert race.preview("hal", "PHYS100-A").clear and race.preview("hal", "ENG150-A").clear
    failures: list[BaseException] = []

    def grab(section_id: str) -> None:
        try:
            race.confirm(race.hold("hal", section_id).enrollment_id)
        except BaseException as exc:  # pragma: no cover - the race is supposed to succeed
            failures.append(exc)

    barrier.armed = True
    threads = [threading.Thread(target=grab, args=(sid,))
               for sid in ("PHYS100-A", "ENG150-A")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    barrier.armed = False
    assert not failures, failures

    load = sum(s.course.credits for s in race.schedule_of("hal"))
    assert load == 11, load
    assert len(race.schedule_of("hal")) == 3
    print(f"two concurrent holds, both previewed clear, both admitted: hal now has {load} "
          f"credits against a 10 cap")
    print("preview cannot close that gap because hold does not either — the fix is a per-student "
          "lock or the nightly audit, and the preview must not pretend otherwise")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
