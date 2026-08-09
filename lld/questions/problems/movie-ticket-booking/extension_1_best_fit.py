"""Extension 1 (SDE-1) — A best-fit allocator that stops the map fragmenting.

The hard case in this problem is an auditorium with forty free seats and no four of them together.
`CentredAllocator` optimises for the party in front of it: middle row, centred in the segment. Two
people dropped in the middle of an empty ten-seat row get a lovely view and cut the row into two
stretches of four, so the party of five that arrives at 19:50 is told the show is sold out while
twenty-six seats sit empty.

`BestFitAllocator` optimises for the *map*: of every legal run, take the one sitting in the tightest
free stretch, and push it against an end of that stretch so the leftover is one usable gap rather
than two small ones. Classic best-fit packing, applied to a row of seats.

This costs nothing in the cinema. `SeatAllocator` is a template method — `choose` is fixed, `rank`
varies — so a new house policy is exactly one method. If you found yourself editing `SeatMap`,
`CinemaService.hold`, or adding an `if` to `CentredAllocator`, the Strategy seam was not being used.

Client contract delta: none. `hold` still returns a `Booking` whose run is adjacent, in one row and
inside one aisle segment, and still raises `NoContiguousBlockError` when no such run exists. Only
*which* legal run a party is offered changes — which the contract never promised.

    python3 problems/movie-ticket-booking/extension_1_best_fit.py
"""
from __future__ import annotations

from datetime import datetime, timedelta

from solution import (
    CentredAllocator,
    CinemaService,
    Movie,
    NoContiguousBlockError,
    RowTier,
    Screen,
    SeatAllocator,
    SeatMap,
    SeatRun,
)


class BestFitAllocator(SeatAllocator):
    """Rank runs by the damage they do to the rest of the row, not by the view they give.

    The free stretch containing a run is found by walking outward to the segment edges. From it:

    * `orphans`   — a leftover gap of exactly one seat on either side. Nobody buys those.
    * `fragments` — how many leftover gaps the placement creates. Zero (exact fit) beats one
                    (pushed against an end) beats two (dropped in the middle).
    * `waste`     — total leftover in the chosen stretch. This is the best-fit term: prefer a
                    party of two in a stretch of two over the same party in a stretch of ten.

    Only after all three does the house get an opinion about the view, so ties still land in the
    middle of the auditorium.
    """

    def rank(self, run: SeatRun, seat_map: SeatMap, tiers: dict[str, RowTier]) -> tuple:
        left_gap, right_gap = self._gaps(run, seat_map)
        orphans = (left_gap == 1) + (right_gap == 1)
        fragments = (left_gap > 0) + (right_gap > 0)
        waste = left_gap + right_gap
        row_index = seat_map.rows.index(run.row)
        row_distance = abs(row_index - (len(seat_map.rows) - 1) / 2)
        centre = (run.start_col + (run.length - 1) / 2) - (seat_map.cols - 1) / 2
        return (
            orphans,
            fragments,
            waste,
            round(row_distance, 3),
            round(abs(centre), 3),
            run.row,
            run.start_col,
        )

    @staticmethod
    def _gaps(run: SeatRun, seat_map: SeatMap) -> tuple[int, int]:
        """Free seats left and right of this run, up to the first taken seat or aisle."""
        seg_start, seg_end = seat_map.segment_of(run.start_col)
        left = run.start_col - 1
        while left >= seg_start and seat_map.is_free(run.row, left):
            left -= 1
        right = run.start_col + run.length
        while right < seg_end and seat_map.is_free(run.row, right):
            right += 1
        return run.start_col - 1 - left, right - (run.start_col + run.length)


def _fresh_service(allocator: SeatAllocator, clock) -> tuple[CinemaService, str]:
    """Three rows of ten, no aisle, one showing. Identical for both allocators."""
    service = CinemaService(allocator=allocator, hold_ttl=10_000.0, clock=clock)
    service.add_screen(Screen("S1", "ABC", 10))
    show = service.schedule("S1", Movie("The Fragmenter", timedelta(minutes=90)),
                            datetime(2026, 3, 1, 19, 0))
    return service, show.show_id


def _seat_parties(service: CinemaService, show_id: str, parties: list[int]) -> tuple[int, list[str]]:
    seated, placements = 0, []
    for index, party in enumerate(parties):
        try:
            booking = service.hold(f"group{index}", show_id, party)
        except NoContiguousBlockError:
            placements.append(f"{party}:REFUSED")
            continue
        seated += 1
        placements.append(f"{party}:{booking.run}")
    return seated, placements


def _fragment(service: CinemaService, show_id: str) -> None:
    """Walk-ups have already clicked seats on the map, leaving stretches of 5, 3 and 2."""
    service.hold_specific("walkup", show_id, "A", 0, 3)
    service.hold_specific("walkup", show_id, "A", 8, 2)   # row A free: A4-A8  (5 seats, centred)
    service.hold_specific("walkup", show_id, "B", 3, 7)   # row B free: B1-B3  (3 seats)
    service.hold_specific("walkup", show_id, "C", 2, 8)   # row C free: C1-C2  (2 seats)


def main() -> None:
    now = [0.0]
    clock = lambda: now[0]  # noqa: E731 - injected clock, deterministic demo

    # The evening's remaining stock is one stretch of 5, one of 3 and one of 2 — and the queue is
    # a couple, a trio and a group of five. Every party fits, if you place them in the right order.
    arrivals = [2, 3, 5]

    centred, centred_show = _fresh_service(CentredAllocator(), clock)
    _fragment(centred, centred_show)
    centred_seated, centred_where = _seat_parties(centred, centred_show, arrivals)
    print(f"CentredAllocator  {centred_where}")

    best, best_show = _fresh_service(BestFitAllocator(), clock)
    _fragment(best, best_show)
    best_seated, best_where = _seat_parties(best, best_show, arrivals)
    print(f"BestFitAllocator  {best_where}")

    # Centred puts the couple in the middle of the only stretch that could hold the group of five.
    assert centred_where[0] == "2:A4-A5", centred_where[0]
    assert centred_seated == 2 and centred_where[2] == "5:REFUSED", centred_where
    assert len(centred.free_seats(centred_show)) == 5, centred.free_seats(centred_show)
    # Best-fit gives the couple the two-seat stretch and the whole queue is seated.
    assert best_where == ["2:C1-C2", "3:B1-B3", "5:A4-A8"], best_where
    assert best_seated == 3 and best.free_seats(best_show) == []
    print(f"same 10 free seats, same queue: centred seats {centred_seated}/3 and strands "
          f"{len(centred.free_seats(centred_show))} seats; best-fit seats {best_seated}/3 and "
          f"empties the house")

    # Best-fit packs against an end of the stretch rather than into the middle of it.
    first = BestFitAllocator().choose(SeatMap("ABC", 10), 2, {})
    assert first == SeatRun("B", 0, 2), first
    print(f"first couple into an empty house: {first} (one gap of 8, not two gaps of 4)")

    # An exact-fit stretch beats a roomier one even when the roomier one is a better seat.
    fresh, show_id = _fresh_service(BestFitAllocator(), clock)
    fresh.hold_specific("filler", show_id, "B", 0, 4)
    fresh.hold_specific("filler", show_id, "B", 6, 4)  # leaves exactly B5-B6 free
    pair = fresh.hold("couple", show_id, 2)
    assert pair.run == SeatRun("B", 4, 2), pair.run
    assert BestFitAllocator()._gaps(pair.run, fresh._shows[show_id].seat_map) == (0, 0)
    print(f"exact fit wins: {pair.run} (waste 0) rather than an untouched row")

    # And it still refuses honestly — best-fit is a ranking, not a new guarantee.
    try:
        best.hold("latecomer", best_show, 2)
    except NoContiguousBlockError as exc:
        print(f"no magic: {exc}")
    else:  # pragma: no cover
        raise AssertionError("ranking cannot invent a run that does not exist")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
