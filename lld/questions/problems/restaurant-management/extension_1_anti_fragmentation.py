"""Extension 1 (SDE-1) — Anti-fragmentation seating.

The floor fragments. Seat a party of four on T3 and it is the *bridge* table between T2 and T4,
so every eight-seat combination in the main room dies with it: T3+T4, T1+T2+T3 and T2+T3+T4 all
contained it. Seat the same four on T4 instead — identical waste, identical table count — and
T1+T2+T3 survives, so the party of eight that walks in at 19:30 can still be seated.

Which of the feasible combinations you take is exactly the floor-management opinion that
`CombinationRanker` exists to carry, so this extension is a ranker and nothing else. It is a
*decorator*: it takes any inner ranker, keeps that ranker's primary criterion in first position
(waste for `LeastWastedSeats`, zone for `PreferZoneThenFewestTables`) and inserts the
preservation term immediately after it as a tie-break. Waste still wins — a two-top is never
pushed onto a six-top to protect a combination — the lookahead only decides between options the
inner ranker already considered equally good.

The approximation, stated on purpose: the penalty is *structural*. It is computed from adjacency
and seat counts alone and ignores who happens to be sitting where, which keeps `sort_key` a pure
function of `(tables, party_size)` as the seam declares. A schedule-aware version would need the
window threaded into the ranker interface; that is a different, larger change.

Client contract delta: none. Every method behaves exactly as documented; the same party simply
lands on a different table. That is the tell that the seam was in the right place.

    python3 problems/restaurant-management/extension_1_anti_fragmentation.py
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from solution import (
    CombinationRanker,
    FloorPlan,
    LeastWastedSeats,
    SeatingService,
    SlotUnavailableError,
    Table,
    build_floor,
)


class PreserveLargeCombos(CombinationRanker):
    """Decorator: break the inner ranker's ties in favour of the combination that leaves the
    largest connected group still formable.

    `protect_up_to` is the largest party the house wants to stay able to seat. Residual capacity
    is clamped to it, so preserving room for twelve is worth nothing extra once you can already
    seat eight — without the clamp the ranker would chase capacity it will never sell.
    """

    def __init__(
        self,
        floor: FloorPlan,
        inner: CombinationRanker | None = None,
        protect_up_to: int = 8,
    ) -> None:
        self._inner = inner or LeastWastedSeats()
        self._cap = protect_up_to
        # Every legal combination on this floor, asked for via the public search with a party
        # size of one so nothing is filtered out. The floor is static, so this is startup work.
        self._universe: list[tuple[frozenset[str], int]] = [
            (frozenset(t.table_id for t in combo), sum(t.seats for t in combo))
            for combo in floor.candidate_combos(1, self._inner)
        ]
        self._memo: dict[frozenset[str], int] = {}

    def residual_capacity(self, consumed: frozenset[str]) -> int:
        """Seats in the largest legal combination that avoids every table in `consumed`."""
        if consumed not in self._memo:
            self._memo[consumed] = max(
                (seats for tables, seats in self._universe if not tables & consumed),
                default=0,
            )
        return self._memo[consumed]

    def sort_key(self, tables: Sequence[Table], party_size: int) -> tuple:
        inner = self._inner.sort_key(tables, party_size)
        consumed = frozenset(table.table_id for table in tables)
        preserved = min(self.residual_capacity(consumed), self._cap)
        return (inner[0], -preserved, *inner[1:])


def main() -> None:
    at = lambda h, m: datetime(2026, 5, 8, h, m)  # noqa: E731 - terse demo helper
    frozen = lambda: 0.0  # noqa: E731 - hold TTL never fires in this demo

    # Main room adjacency is a path: T1-T2-T3-T4, seats 2-2-4-4.
    # Legal eight-seat groups: T3+T4, T1+T2+T3, T2+T3+T4. Every one of them needs T3.
    baseline = SeatingService(build_floor(), clock=frozen)
    four_a = baseline.hold("ana", 4, at(19, 0))
    print(f"LeastWastedSeats      party of 4 -> {four_a.seating.tables}")
    assert four_a.seating.tables == ("T3",), four_a.seating.tables

    floor = build_floor()
    ranker = PreserveLargeCombos(floor, LeastWastedSeats(), protect_up_to=8)
    aware = SeatingService(floor, ranker=ranker, clock=frozen)
    four_b = aware.hold("ana", 4, at(19, 0))
    print(f"PreserveLargeCombos   party of 4 -> {four_b.seating.tables}")
    assert four_b.seating.tables == ("T4",), four_b.seating.tables

    # The lookahead is a real number, not a vibe: taking T3 strands the main room at the
    # patio pair's six seats; taking T4 leaves T1+T2+T3 intact at eight.
    assert ranker.residual_capacity(frozenset({"T3"})) == 6
    assert ranker.residual_capacity(frozenset({"T4"})) == 8
    print("residual capacity after seating: T3 -> 6 seats, T4 -> 8 seats")

    # The payoff: the party of eight that arrives half an hour later.
    try:
        baseline.hold("bo", 8, at(19, 30))
    except SlotUnavailableError as exc:
        print(f"baseline  party of 8 at 19:30 refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("T3 was consumed, so no eight-seat combination survives")

    eight = aware.hold("bo", 8, at(19, 30))
    print(f"aware     party of 8 at 19:30 seated on {'+'.join(eight.seating.tables)}")
    assert eight.seating.tables == ("T1", "T2", "T3"), eight.seating.tables

    # Waste still outranks preservation: a two-top is not parked on a four-top to protect
    # anything, and the estimator, window and clean-down are all untouched.
    two = aware.hold("cy", 2, at(21, 0))
    assert two.seating.seats == 2, two.seating
    assert aware.window_for(2, at(21, 0)) == (at(21, 0), at(22, 10))
    print(f"party of 2 -> {two.seating} (waste still beats the lookahead)")

    # It decorates *any* ranker, keeping that ranker's own primary criterion in front.
    patio_floor = build_floor()
    from solution import PreferZoneThenFewestTables

    patio = SeatingService(
        patio_floor,
        ranker=PreserveLargeCombos(patio_floor, PreferZoneThenFewestTables(), protect_up_to=8),
        clock=frozen,
    )
    patio_four = patio.hold("di", 4, at(19, 0))
    print(f"zone-first + lookahead party of 4 -> {patio_four.seating.tables} (patio still wins)")
    assert patio_four.seating.tables == ("P2",), patio_four.seating.tables

    assert aware.quote_wait(8, at(19, 30)) > timedelta(0)
    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
