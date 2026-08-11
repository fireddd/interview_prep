"""Extension 2 (Senior) — Seating a party of six in a room with four-seat segments.

`hold` promises one run: adjacent, one row, inside one aisle segment. That promise is exactly why a
party of six is told "sold out" in a half-empty auditorium whose aisles cut every row into fours.
The box office's answer has always been "two of you sit in the row behind" — this extension teaches
the system to say it.

What is new is not the search, it is the *unit of work*. A booking stops being one `SeatRun` and
becomes several, and every invariant that quietly assumed one run has to be re-examined:

* **Atomicity.** Three runs must be taken all-or-nothing. Under the show lock the plan cannot go
  stale, but the explicit-seats path can still fail on its second run, and a partial take there
  would leave seats sold to nobody. Every take path rolls back what it already took.
* **Release.** `_release` frees `booking.run`. A split booking released through that path leaks
  every run but the first — and it is reached from `cancel` *and* from the TTL sweep, so the leak is
  silent and permanent.
* **Pricing.** Runs now live in different rows and therefore different tiers, so price becomes a sum
  over runs rather than one call. This is precisely why `PricingStrategy` takes a run and not a seat.

`SplitPolicy` is the new opinion: which splits are acceptable at all. Splitting six into 5+1 puts a
child on their own three rows away, which is worse than refusing. The policy here demands parts of
at least two, in consecutive rows, with overlapping columns — so the group is a block, front to
back, and everyone can pass the popcorn.

Client contract delta: `hold_group(customer, show_id, party) -> GroupBooking` is new and returns a
booking whose seats may span rows; `hold` is untouched and still guarantees a single run. Callers
holding a group booking must read `.runs` / `.seat_ids()` rather than `.run`, which now names only
the first part. `cancel` and the TTL sweep return every run.

    python3 problems/movie-ticket-booking/extension_2_split_groups.py
"""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterator, Sequence

from solution import (
    Booking,
    BookingState,
    CinemaService,
    Movie,
    NoContiguousBlockError,
    RowTier,
    Screen,
    SeatMap,
    SeatRun,
    SeatUnavailableError,
)


@dataclass(slots=True)
class GroupBooking(Booking):
    """A booking whose party did not fit in one run.

    `run` stays the first part so that every existing reader keeps working; `runs` is the truth.
    """

    extra_runs: tuple[SeatRun, ...] = ()

    @property
    def runs(self) -> tuple[SeatRun, ...]:
        return (self.run, *self.extra_runs)

    @property
    def is_split(self) -> bool:
        return bool(self.extra_runs)

    def seat_ids(self) -> tuple[str, ...]:
        return tuple(itertools.chain.from_iterable(run.seat_ids() for run in self.runs))


class SplitPolicy:
    """Which splits the house is willing to sell.

    Not every partition of six is a seating plan. 5+1 seats someone alone; two parts in rows A and E
    are not a group. The rule here: every part at least `min_part`, at most `max_parts` parts, parts
    in consecutive rows front to back, and each part's columns overlapping the part in front of it.
    """

    def __init__(self, min_part: int = 2, max_parts: int = 3) -> None:
        self.min_part = min_part
        self.max_parts = max_parts

    def partitions(self, party: int) -> list[tuple[int, ...]]:
        """Splits worth trying, best shape first: fewest parts, then most even."""
        found: list[tuple[int, ...]] = []

        def walk(remaining: int, cap: int, parts: list[int]) -> None:
            if remaining == 0:
                if len(parts) >= 2:
                    found.append(tuple(parts))
                return
            if len(parts) == self.max_parts:
                return
            for size in range(min(cap, remaining), self.min_part - 1, -1):
                rest = remaining - size
                if rest and rest < self.min_part:
                    continue
                walk(rest, size, parts + [size])

        walk(party, party, [])
        found.sort(key=lambda p: (len(p), max(p) - min(p)))
        return found

    @staticmethod
    def overlaps(a: SeatRun, b: SeatRun) -> bool:
        return a.start_col < b.start_col + b.length and b.start_col < a.start_col + a.length


class GroupSeater:
    """Finds a seating plan for a party that does not fit in one run.

    Parts are assigned to consecutive rows front to back, so row adjacency holds by construction and
    the search only has to check the column overlap with the part in front. Disjointness is free:
    two parts never share a row.
    """

    def __init__(self, policy: SplitPolicy | None = None) -> None:
        self._policy = policy or SplitPolicy()

    def plan(self, seat_map: SeatMap, party: int) -> list[SeatRun]:
        for shape in self._policy.partitions(party):
            plans = [
                plan
                for order in sorted(set(itertools.permutations(shape)))
                for plan in self._plans_for(seat_map, order)
            ]
            if plans:
                return min(plans, key=lambda plan: self._score(plan, seat_map))
        raise NoContiguousBlockError(
            f"no seating plan for {party} even allowing a split "
            f"({seat_map.free_count()} seats free)"
        )

    def _plans_for(self, seat_map: SeatMap, order: Sequence[int]) -> Iterator[list[SeatRun]]:
        rows = seat_map.rows
        for top in range(len(rows) - len(order) + 1):
            yield from self._extend(seat_map, order, rows[top : top + len(order)], [])

    def _extend(
        self,
        seat_map: SeatMap,
        order: Sequence[int],
        rows: Sequence[str],
        chosen: list[SeatRun],
    ) -> Iterator[list[SeatRun]]:
        if len(chosen) == len(order):
            yield list(chosen)
            return
        depth = len(chosen)
        for run in seat_map.runs_of(order[depth]):
            if run.row != rows[depth]:
                continue
            if chosen and not self._policy.overlaps(chosen[-1], run):
                continue
            yield from self._extend(seat_map, order, rows, chosen + [run])

    @staticmethod
    def _score(plan: Sequence[SeatRun], seat_map: SeatMap) -> tuple:
        centre = sum(
            abs((run.start_col + (run.length - 1) / 2) - (seat_map.cols - 1) / 2) for run in plan
        )
        rows = sum(
            abs(seat_map.rows.index(run.row) - (len(seat_map.rows) - 1) / 2) for run in plan
        )
        return (round(rows, 3), round(centre, 3), tuple((r.row, r.start_col) for r in plan))


class GroupCinemaService(CinemaService):
    """`CinemaService` that can sell a party more than one run.

    A subclass rather than a wrapper because `_release` is reached from the TTL sweep, which no
    wrapper can intercept: a decorator could free both runs on `cancel` and would still leak the
    second run of every hold that simply expired.
    """

    def __init__(self, *args, split_policy: SplitPolicy | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._seater = GroupSeater(split_policy)

    # -- new capability ----------------------------------------------------

    def hold_group(self, customer: str, show_id: str, party: int) -> GroupBooking:
        """One run if the party fits in one, otherwise the best legal split."""
        self._sweep_expired()
        show = self._shows[show_id]
        tiers = self._screens[show.screen_id].tiers
        with show.lock:
            try:
                runs = [self._allocator.choose(show.seat_map, party, tiers)]
            except NoContiguousBlockError:
                runs = self._seater.plan(show.seat_map, party)
            self._take_all(show, runs)
        return self._record(customer, show, runs, tiers)

    def hold_group_specific(
        self, customer: str, show_id: str, runs: Sequence[SeatRun]
    ) -> GroupBooking:
        """The party clicked seats in two rows themselves. Same all-or-nothing promise."""
        self._sweep_expired()
        show = self._shows[show_id]
        tiers = self._screens[show.screen_id].tiers
        with show.lock:
            self._take_all(show, list(runs))
        return self._record(customer, show, list(runs), tiers)

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _take_all(show, runs: list[SeatRun]) -> None:
        """All runs or none. Caller holds the show lock."""
        taken: list[SeatRun] = []
        try:
            for run in runs:
                show.seat_map.take(run)
                taken.append(run)
        except SeatUnavailableError:
            for run in reversed(taken):
                show.seat_map.free(run)
            raise

    def _record(self, customer: str, show, runs: list[SeatRun], tiers) -> GroupBooking:
        booking = GroupBooking(
            booking_id=f"bkg-{next(self._ids):04d}",
            customer=customer,
            show_id=show.show_id,
            run=runs[0],
            # Runs live in different rows and therefore different tiers: price per run and sum.
            price_cents=sum(self._pricing.price_cents(show, r, tiers[r.row]) for r in runs),
            state=BookingState.HELD,
            expires_at=self._clock() + self._hold_ttl,
            extra_runs=tuple(runs[1:]),
        )
        with self._registry_lock:
            self._bookings[booking.booking_id] = booking
        return booking

    def _release(self, booking: Booking) -> None:
        """Every run comes back — from `cancel` and from the TTL sweep alike."""
        show = self._shows[booking.show_id]
        runs = booking.runs if isinstance(booking, GroupBooking) else (booking.run,)
        with show.lock:
            for run in runs:
                show.seat_map.free(run)


def _build(clock, hold_ttl: float = 300.0) -> tuple[GroupCinemaService, str]:
    """Rows A-D, 8 seats, aisle down the middle: every segment is four wide."""
    service = GroupCinemaService(hold_ttl=hold_ttl, clock=clock)
    service.add_screen(
        Screen("S1", "ABCD", 8, aisles=frozenset({4}),
               tiers={"A": RowTier.FRONT, "B": RowTier.STANDARD,
                      "C": RowTier.STANDARD, "D": RowTier.RECLINER})
    )
    show = service.schedule("S1", Movie("Dune Part Four", timedelta(minutes=150)),
                            datetime(2026, 4, 4, 19, 0))
    return service, show.show_id


def main() -> None:
    now = [0.0]
    clock = lambda: now[0]  # noqa: E731 - injected clock, deterministic demo
    service, show_id = _build(clock)

    # The base promise, unchanged: six adjacent seats do not exist in a 4+4 room.
    try:
        service.hold("bo", show_id, 6)
    except NoContiguousBlockError as exc:
        print(f"single-run hold still refuses honestly: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an aisle is a hard boundary")

    # The new capability: 4+2 in consecutive rows, columns overlapping.
    six = service.hold_group("ana", show_id, 6)
    assert six.is_split and len(six.runs) == 2, six.runs
    assert [str(run) for run in six.runs] == ["B2-B4", "C2-C4"], [str(r) for r in six.runs]
    assert len(six.seat_ids()) == 6 and six.seat_ids()[0] == "B2"
    assert SplitPolicy.overlaps(*six.runs), "the two parts sit front to back, not across the room"
    print(f"party of 6 -> {[str(run) for run in six.runs]} = {list(six.seat_ids())}")

    # Price is a sum over runs because the parts can sit in different tiers.
    tiers = service._screens["S1"].tiers
    expected = sum(
        service._pricing.price_cents(service._shows[show_id], run, tiers[run.row])
        for run in six.runs
    )
    assert six.price_cents == expected == 9_360, six.price_cents
    print(f"priced per run across tiers: {six.price_cents} cents")

    # A party that fits in one run is never split.
    four = service.hold_group("bo", show_id, 4)
    assert not four.is_split and len(four.runs) == 1
    print(f"party of 4 still gets one run: {four.run}")

    # Cancelling a split booking returns every part, not just the first.
    before = len(service.free_seats(show_id))
    service.cancel(six.booking_id)
    assert len(service.free_seats(show_id)) == before + 6, "all six seats came back"
    assert "C4" in service.free_seats(show_id), "the second run is not leaked"
    print(f"cancel returned all 6 seats ({before} -> {len(service.free_seats(show_id))} free)")

    # ...and so does the TTL sweep, which is the path a wrapper could not have intercepted.
    doomed = service.hold_group("cy", show_id, 6)
    now[0] += 301.0
    swept = service._sweep_expired()
    assert doomed in swept and doomed.state is BookingState.EXPIRED
    for seat in doomed.seat_ids():
        assert seat in service.free_seats(show_id), f"{seat} leaked through the sweep"
    print(f"TTL sweep returned all {len(doomed.seat_ids())} seats of an abandoned split hold")

    # Partial takes roll back: the second run is gone, so the first must not be consumed.
    blocked, blocked_show = _build(clock)
    blocked.hold_specific("walkup", blocked_show, "C", 4, 2)
    try:
        blocked.hold_group_specific(
            "di", blocked_show, [SeatRun("B", 4, 4), SeatRun("C", 4, 2)]
        )
    except SeatUnavailableError as exc:
        print(f"partial take rolled back: {exc}")
    else:  # pragma: no cover
        raise AssertionError("all runs or none")
    assert "B5" in blocked.free_seats(blocked_show), "the first run was released again"
    assert len(blocked.free_seats(blocked_show)) == 30

    # The race: one plan's worth of seats, two parties of six, eight threads.
    arena, arena_show = _build(clock)
    for row in "AD":  # leave only rows B and C usable, so exactly one plan of 6 exists
        arena.hold_specific("walkup", arena_show, row, 0, 4)
        arena.hold_specific("walkup", arena_show, row, 4, 4)
    arena.hold_specific("walkup", arena_show, "B", 0, 4)
    arena.hold_specific("walkup", arena_show, "C", 0, 4)
    assert len(arena.free_seats(arena_show)) == 8

    barrier = threading.Barrier(8)
    winners: list[GroupBooking] = []
    winners_lock = threading.Lock()

    def grab(name: str) -> None:
        barrier.wait()
        try:
            booking = arena.hold_group(name, arena_show, 6)
        except NoContiguousBlockError:
            return
        with winners_lock:
            winners.append(booking)

    threads = [threading.Thread(target=grab, args=(f"group{i}",)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(winners) == 1, f"{len(winners)} groups seated into one plan"
    assert len(arena.free_seats(arena_show)) == 2, arena.free_seats(arena_show)
    print(f"8 threads raced for the last plan of 6: 1 winner ({winners[0].booking_id}), "
          f"{len(arena.free_seats(arena_show))} seats left over and none stranded")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
