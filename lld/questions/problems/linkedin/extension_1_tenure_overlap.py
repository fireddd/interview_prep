"""Extension 1 — tenure overlap scoring, and an invitation funnel. *(SDE-1)*

Adds two objects that drop into seams `solution.py` already publishes:

* `TenureOverlapScorer` — a `RecommendationScorer` that *decorates* another scorer and adds a
  bonus for candidates whose employment at a shared company actually overlapped the viewer's in
  time. The shipped `ProfileAffinityScorer` compares `Profile.companies`, a set of names with the
  years thrown away, so a colleague you sat beside and a stranger who left the same company a
  decade before you arrived score identically. `Position` already carries `start_year`/`end_year`;
  nothing but the scorer needed to change.
* `InvitationFunnel` — a `NetworkObserver` that turns the existing event stream into sent /
  accepted / ignored / withdrawn counts and an acceptance rate.

Client-contract delta: none. `service.set_scorer(...)` and `service.subscribe(...)` are the
documented seams; no core class, method, signature, or exception changes. A caller who installs
neither object sees byte-identical behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass

from solution import (
    ActivityLog,
    LinkedInService,
    Position,
    Profile,
    ProfileAffinityScorer,
    RecommendationScorer,
    Suggestion,
)

# ---------------------------------------------------------------------------
# Tenure overlap
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Overlap:
    """How long two people were at one company at the same time, in whole years."""

    company: str
    years: int


def _span(position: Position, horizon_year: int) -> tuple[int, int]:
    """Inclusive [start, end] year span. A current role runs to the injected horizon, never to
    `datetime.now()` — the horizon is a parameter so scores are reproducible in tests and in
    replayed ranking logs."""
    return position.start_year, position.end_year if position.end_year is not None else horizon_year


def tenure_overlaps(viewer: Profile, candidate: Profile, horizon_year: int) -> list[Overlap]:
    """Longest overlapping stint per shared company, sorted longest first.

    Per company rather than per position pair: two stints at the same employer with a gap in
    between would otherwise double-count, and the product claim is "you were there together",
    which is about the company, not the reporting line.
    """
    best: dict[str, int] = {}
    for mine in viewer.positions:
        my_start, my_end = _span(mine, horizon_year)
        for theirs in candidate.positions:
            if theirs.company != mine.company:
                continue
            their_start, their_end = _span(theirs, horizon_year)
            years = min(my_end, their_end) - max(my_start, their_start) + 1
            if years > 0:
                best[mine.company] = max(best.get(mine.company, 0), years)
    return [Overlap(company, years) for company, years in sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))]


class TenureOverlapScorer(RecommendationScorer):
    """Wraps any other scorer and adds `overlap_weight` per overlapping year.

    Composition, not a subclass of `ProfileAffinityScorer`: the bonus is orthogonal to whatever
    the delegate weighs, so it composes over `MutualConnectionScorer` just as happily, and a
    future scorer inherits the behaviour without being rewritten.
    """

    def __init__(
        self,
        delegate: RecommendationScorer,
        horizon_year: int,
        overlap_weight: float = 2.0,
        max_credited_years: int = 5,
    ) -> None:
        self._delegate = delegate
        self._horizon_year = horizon_year
        self._overlap_weight = overlap_weight
        # A 20-year co-tenure is not 20x the signal of a 1-year one; cap it so one long-serving
        # candidate cannot crowd out the whole list.
        self._max_credited_years = max_credited_years

    def score(self, viewer: Profile, candidate: Profile, mutuals: frozenset[str]) -> Suggestion:
        base = self._delegate.score(viewer, candidate, mutuals)
        overlaps = tenure_overlaps(viewer, candidate, self._horizon_year)
        if not overlaps:
            return base
        credited = sum(min(o.years, self._max_credited_years) for o in overlaps)
        top = overlaps[0]
        return Suggestion(
            base.member_id,
            round(base.score + self._overlap_weight * credited, 2),
            f"{base.reason}, overlapped {top.years} yrs at {top.company}",
        )


# ---------------------------------------------------------------------------
# Invitation funnel
# ---------------------------------------------------------------------------


class InvitationFunnel:
    """Third observer alongside `ActivityLog` and `InvitationInbox`.

    Reads the same four event names the service already emits, so it needs no hook of its own.
    Withdrawals are counted but deliberately excluded from the acceptance-rate denominator: an
    invitation the sender took back was never the recipient's decision to make.
    """

    def __init__(self) -> None:
        self.sent = 0
        self.accepted = 0
        self.ignored = 0
        self.withdrawn = 0

    def on_event(self, event: str, subject: str, other: str) -> None:
        if event == "INVITED":
            self.sent += 1
        elif event == "ACCEPTED":
            self.accepted += 1
        elif event == "IGNORED":
            self.ignored += 1
        elif event == "WITHDRAWN":
            self.withdrawn += 1

    @property
    def decided(self) -> int:
        return self.accepted + self.ignored

    @property
    def acceptance_rate(self) -> float:
        return round(self.accepted / self.decided, 4) if self.decided else 0.0

    @property
    def outstanding(self) -> int:
        return self.sent - self.accepted - self.ignored - self.withdrawn


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    ticks = iter(float(i) for i in range(1, 500))
    base = ProfileAffinityScorer()
    service = LinkedInService(base, clock=lambda: next(ticks))
    log, funnel = ActivityLog(), InvitationFunnel()
    service.subscribe(log)
    service.subscribe(funnel)

    asha = service.join("asha", "Asha Rao", location="Bengaluru", skills={"python", "kafka"})
    bala = service.join("bala", "Bala Iyer", location="Bengaluru", skills={"python"})
    dev = service.join("dev", "Dev Menon", location="Bengaluru", skills={"python", "kafka"})
    gus = service.join("gus", "Gus Haan", location="Bengaluru", skills={"python", "kafka"})

    # dev and gus are constructed to be indistinguishable to the shipped scorer: same city, same
    # skills, same employer, one mutual each. Only the years differ.
    asha.add_position(Position("SRE", "Northwind", 2019, 2022))
    dev.add_position(Position("SRE", "Northwind", 2020))          # current — overlaps 2020..2022
    gus.add_position(Position("SRE", "Northwind", 2005, 2008))    # long gone before asha arrived
    bala.add_position(Position("Analyst", "Contoso", 2021))

    for sender, recipient in [("asha", "bala"), ("bala", "dev"), ("bala", "gus")]:
        service.accept(service.invite(sender, recipient).invitation_id)

    # --- the gap the shipped scorer cannot see --------------------------------
    flat = {s.member_id: s.score for s in service.people_you_may_know("asha", limit=5)}
    print(f"PYMK (affinity only): {flat}")
    assert flat == {"dev": 6.0, "gus": 6.0}, f"set-of-companies scoring cannot tell them apart: {flat}"

    # --- same candidates, tenure-aware ----------------------------------------
    horizon = 2026
    service.set_scorer(TenureOverlapScorer(base, horizon_year=horizon, overlap_weight=2.0))
    ranked = service.people_you_may_know("asha", limit=5)
    print(f"PYMK (tenure overlap): {[(s.member_id, s.score) for s in ranked]}")
    assert [s.member_id for s in ranked] == ["dev", "gus"], "co-tenure now breaks the tie"
    assert ranked[0].score == 12.0, f"6.0 base + 2.0 * 3 overlapping years, got {ranked[0].score}"
    assert ranked[1].score == 6.0, "gus keeps exactly his old score — no overlap, no bonus"
    print(f"  reason for dev: {ranked[0].reason}")
    assert ranked[0].reason == "1 mutual, worked at Northwind, shares 2 skills, in Bengaluru, overlapped 3 yrs at Northwind"

    # --- the overlap arithmetic itself ----------------------------------------
    assert tenure_overlaps(asha, dev, horizon) == [Overlap("Northwind", 3)], "2020,2021,2022"
    assert tenure_overlaps(asha, gus, horizon) == [], "2005-2008 vs 2019-2022 is disjoint"
    assert tenure_overlaps(asha, bala, horizon) == [], "different employers entirely"
    # A boundary year still counts as overlap: gus staying one more year touches asha's 2019.
    gus_stayed = Profile("gus2", "Gus Longer", positions=[Position("SRE", "Northwind", 2005, 2019)])
    assert tenure_overlaps(asha, gus_stayed, horizon) == [Overlap("Northwind", 1)], "2019 alone"
    # The cap bites: a 20-year co-tenure is credited as 5.
    lifer = Profile("lifer", "Lifer", positions=[Position("SRE", "Northwind", 2000)])
    assert tenure_overlaps(asha, lifer, horizon) == [Overlap("Northwind", 4)], "2019..2022"
    capped = TenureOverlapScorer(base, horizon_year=horizon, overlap_weight=2.0, max_credited_years=2)
    assert capped.score(asha, dev, frozenset({"bala"})).score == 10.0, "6.0 + 2.0 * min(3, 2)"

    # --- the funnel, off the same event stream --------------------------------
    pending = service.invite("asha", "gus", note="hi Gus")
    service.ignore(pending.invitation_id)
    withdrawn = service.invite("asha", "gus", note="second try")
    service.withdraw(withdrawn.invitation_id)
    print(f"funnel: sent={funnel.sent} accepted={funnel.accepted} ignored={funnel.ignored} "
          f"withdrawn={funnel.withdrawn} rate={funnel.acceptance_rate}")
    assert (funnel.sent, funnel.accepted, funnel.ignored, funnel.withdrawn) == (5, 3, 1, 1)
    assert funnel.decided == 4 and funnel.acceptance_rate == 0.75, "withdrawals stay out of the denominator"
    assert funnel.outstanding == 0
    assert len(log.events) == 10, "ActivityLog is untouched and still sees every event"

    print("extension 1 ok")


if __name__ == "__main__":
    main()
