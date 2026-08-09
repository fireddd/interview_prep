"""Extension 2 (Senior) — Waitlist claim windows.

Today a drop enrols the top waitlisted student instantly, whether or not they still want the
course; the README also notes the mirror-image unfairness, that a freed seat is a race between the
waitlist and whoever happens to be clicking refresh. Registrars ask for the middle path: when a
seat frees, *offer* it to the waitlist for a fixed window. The student has that window to accept.
Until they do, the seat is withheld from walk-ins; if the window lapses, the offer cascades to the
next eligible student, and only when the queue is exhausted does the seat go back on sale.

The design insight is that the claim already exists in this codebase under another name. A claim is
a seat that is *taken but not yet confirmed, on a stored deadline* — which is precisely `HELD`, the
shopping cart. So this extension adds no state to the enum and no field to `Enrollment`; it
subclasses the service, overrides `_promote` to hand out a short-TTL `HELD` enrolment instead of an
`ENROLLED` one, and inherits the rest: `confirm` becomes accept, `drop` becomes decline, and
`_sweep_expired` already reclaims the seat and re-promotes, which makes the cascade fall out for
free. Capacity is withheld correctly for the same reason — `occupies_seat` is true for `HELD`, so
the section reports the seat as gone without any change to `hold`'s critical section.

Client contract delta — three, all on `drop`:
  * `drop` used to return an **enrolled** student. It now returns a **claim**: state `HELD`, with
    `expires_at` set. The promotion is not final until `accept_claim`, so a caller that read
    `promoted.state is ENROLLED` breaks.
  * A claimant is briefly in neither place: off the waitlist (the base `_promote` removes them
    before validating) and not yet enrolled. `waitlist_of` therefore no longer shows them.
  * A lapsed claim does **not** return the student to the queue. Re-queueing at the tail invites
    endless churn and at the head stalls the queue behind one absent student, which is the failure
    the base design deliberately avoids. Declining or ignoring an offer forfeits the place.

The fairness cost is stated rather than hidden: a walk-in can be locked out of a freed seat for
`claim_ttl x (number of eligible waitlisted students)` in the worst case. The hook for bounding it
is a per-seat total reservation window, not a shorter per-student one.

    python3 problems/course-registration/extension_2_claim_window.py
"""
from __future__ import annotations

from datetime import time as clock_time

from solution import (
    Course,
    Enrollment,
    EnrollmentState,
    Grade,
    MeetingPattern,
    Passed,
    RegistrationService,
    Section,
    SectionFullError,
    Transcript,
)


class ClaimWindowService(RegistrationService):
    """Promotion offers a seat instead of granting it.

    Subclassing rather than wrapping, because the behaviour being changed is `_promote`, which the
    base calls from two places (`drop` and the expiry sweep) that a wrapper cannot intercept. The
    override is four lines; everything else is inherited on purpose.
    """

    def __init__(self, *args, claim_ttl: float = 60.0, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._claim_ttl = claim_ttl
        self._claims: dict[str, str] = {}  # section_id -> enrollment_id of the open offer

    # -- the whole extension ----------------------------------------------

    def _promote(self, section: Section) -> Enrollment | None:
        """Called with the section lock held. The base picks the candidate, re-runs the rule
        chain, skips the ineligible and puts the winner on the roster — all of which we want. We
        only downgrade the outcome from `ENROLLED` to a `HELD` claim on a short deadline."""
        promoted = super()._promote(section)
        if promoted is None:
            self._claims.pop(section.section_id, None)
            return None
        promoted.state = EnrollmentState.HELD
        promoted.expires_at = self._clock() + self._claim_ttl
        self._claims[section.section_id] = promoted.enrollment_id
        return promoted

    # -- vocabulary for the caller ----------------------------------------

    def accept_claim(self, enrollment_id: str) -> Enrollment:
        """Take the offered seat. `HoldExpiredError` if the window lapsed — the seat is already
        someone else's by then, which is exactly what `confirm` already promises for a cart."""
        return self.confirm(enrollment_id)

    def decline_claim(self, enrollment_id: str) -> Enrollment | None:
        """Give the seat up now rather than making the queue wait out the window. Returns the next
        claim, because declining frees a seat and `drop` already promotes into it."""
        return self.drop(enrollment_id)

    def open_claim(self, section_id: str) -> Enrollment | None:
        """The offer currently outstanding on this section, if any."""
        enrollment_id = self._claims.get(section_id)
        if enrollment_id is None:
            return None
        enrollment = self._enrollments[enrollment_id]
        return enrollment if enrollment.state is EnrollmentState.HELD else None

    def sweep(self) -> list[Enrollment]:
        """The registrar's cron: lapse stale carts and claims, cascading each freed seat."""
        return self._sweep_expired()


def main() -> None:
    now = [0.0]
    service = ClaimWindowService(hold_ttl=1000.0, claim_ttl=60.0, clock=lambda: now[0])

    cs201 = Course("CS201", "Data Structures", 4, Passed("CS101", Grade.C))
    mwf_9 = MeetingPattern(frozenset({0, 2, 4}), clock_time(9, 0), clock_time(10, 0))
    section = service.offer(Section("CS201-A", cs201, capacity=1, meets=mwf_9, instructor="knuth"))

    for name in ("eli", "fay", "gus", "hal", "ivy"):
        service.admit(Transcript(name, {"CS101": Grade.B}))

    eli = service.hold("eli", "CS201-A")
    service.confirm(eli.enrollment_id)
    fay = service.join_waitlist("fay", "CS201-A")
    gus = service.join_waitlist("gus", "CS201-A")
    hal = service.join_waitlist("hal", "CS201-A")
    assert service.waitlist_of("CS201-A") == ["fay", "gus", "hal"]
    print(f"{section}; waitlist {service.waitlist_of('CS201-A')}")

    # A drop no longer enrols anyone — it makes an offer.
    claim = service.drop(eli.enrollment_id)
    assert claim is not None
    assert claim is fay, "the claim reuses fay's waitlist record rather than minting a new one"
    assert claim.state is EnrollmentState.HELD, claim.state
    assert claim.expires_at == 60.0, claim.expires_at
    assert service.waitlist_of("CS201-A") == ["gus", "hal"]
    print(f"eli dropped -> fay claims until t={claim.expires_at:.0f} (state {claim.state.value})")

    # The seat is withheld for the whole window. This is the hard part: the walk-in must not be
    # able to take a seat that is reserved for someone who has not answered yet.
    assert section.seats_free == 0 and section.roster == {"fay"}
    try:
        service.hold("ivy", "CS201-A")
    except SectionFullError as exc:
        print(f"walk-in ivy blocked during fay's window: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a claimed seat must not be available to walk-ins")

    # fay never answers. The sweep lapses her claim and cascades the offer to gus, unprompted.
    now[0] = 61.0
    lapsed = service.sweep()
    assert [e.enrollment_id for e in lapsed] == [fay.enrollment_id]
    assert fay.state is EnrollmentState.EXPIRED
    gus_claim = service.open_claim("CS201-A")
    assert gus_claim is gus and gus_claim.state is EnrollmentState.HELD
    assert gus_claim.expires_at == 121.0, gus_claim.expires_at
    assert section.roster == {"gus"}, section.roster
    print(f"fay's window lapsed -> gus claims until t={gus_claim.expires_at:.0f}")

    # A lapsed claim forfeits the place in the queue: fay is not at the head, or anywhere.
    assert "fay" not in service.waitlist_of("CS201-A")
    assert service.waitlist_of("CS201-A") == ["hal"]

    # Declining is the polite path — it hands the seat on immediately instead of burning 60s.
    hal_claim = service.decline_claim(gus_claim.enrollment_id)
    assert gus.state is EnrollmentState.DROPPED
    assert hal_claim is hal and hal_claim.state is EnrollmentState.HELD
    assert hal_claim.expires_at == 121.0, hal_claim.expires_at
    assert section.roster == {"hal"} and service.waitlist_of("CS201-A") == []
    print(f"gus declined at t={now[0]:.0f} -> hal claims immediately (no 60s dead time)")

    # hal accepts inside the window, and the offer becomes a real enrolment.
    accepted = service.accept_claim(hal_claim.enrollment_id)
    assert accepted.state is EnrollmentState.ENROLLED
    assert service.open_claim("CS201-A") is None
    print(f"hal accepted -> {section}")

    # Once the queue is exhausted, a freed seat goes back on sale to walk-ins.
    assert service.drop(accepted.enrollment_id) is None
    assert section.seats_free == 1 and service.open_claim("CS201-A") is None
    walk_in = service.hold("ivy", "CS201-A")
    service.confirm(walk_in.enrollment_id)
    assert section.roster == {"ivy"}
    print(f"empty waitlist -> seat released; ivy walks in: {section}")

    # An accepted seat is a normal enrolment: the 1000s cart TTL never touches it.
    now[0] = 5000.0
    assert service.sweep() == []
    assert walk_in.state is EnrollmentState.ENROLLED
    print("confirmed enrolments survive every sweep")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
