"""Extension 3 (Staff) — Withholding contiguous blocks so groups can still be seated.

By 19:40 on a Friday the auditorium is a comb: couples and singles have taken the middle of every
row and a family of four is turned away from a house with thirty free seats. The commercial fix is
the airline one — protect some inventory. Reserve a few group-sized blocks, refuse to sell them to
parties of one and two, and release them an hour before the show if no group has claimed them.

**The tension.** Two requirements collide head-on, and both are real:

* *Sell every seat.* A withheld seat that goes unsold is money the cinema will never see again — a
  showing is the most perishable inventory there is.
* *A family of four can sit together.* Which is impossible to promise if the map is allowed to
  fragment freely, because the seats a family needs are destroyed by the couples who arrive first.

There is no allocation rule that satisfies both, because the conflict is about *time*: you have to
refuse a customer with money now to serve a customer who may never arrive. So the resolution cannot
be a better ranking — it has to be an explicit, bounded bet, and the design is in the bounds:

1. **Time-boxed.** Protection lifts at `starts_at - release_before`, automatically. The worst case
   is therefore *delayed* revenue, not lost revenue: the withheld block is sold to whoever wants it
   in the last hour. The demo asserts this — it is the whole defence of the feature.
2. **Capped.** Never more than `max_share` of the house, so a wrong guess about group demand costs
   a bounded amount of late-selling risk rather than the evening.
3. **Chosen by the allocator itself.** The protected blocks are literally the runs the house's own
   `SeatAllocator` would hand a group, so what is withheld is what a group would actually want.

The contract also has to be renegotiated, and this is the part worth arguing about in an interview.
`hold` documents `NoContiguousBlockError` as firing when "a run of that length does not exist". With
protection on, a party of two can be refused while a run of two is sitting right there, so that
sentence becomes a lie — and a lying error is worse than a missing feature, because the caller's UI
says "sold out" when the honest answer is "come back at 18:00". The resolution: a new
`SeatsWithheldError` that **subclasses** `NoContiguousBlockError`. Every existing `except` clause
keeps working and keeps meaning "I could not seat this party", while callers that care can catch the
subclass and say something true. The restated promise:

    `hold` raises `NoContiguousBlockError` when it cannot seat the party. The subclass
    `SeatsWithheldError` means the seats exist but are withheld until a stated time; plain
    `NoContiguousBlockError` keeps its original meaning. `free_seats` therefore stops answering
    "which seats can I book" for small parties — it never did, but protection makes the gap visible.

Two clocks, deliberately. `CinemaService` takes a monotonic float clock for hold TTLs; the
protection window is relative to `show.starts_at`, a wall-clock `datetime`. You cannot derive one
from the other, and pretending you can is how protections release at the wrong moment after a
process restart. So `wall_clock` is injected separately and its only job is answering "has this
showing's protection lifted".

Client contract delta: `hold` may now refuse a small party while adjacent seats are free, raising
`SeatsWithheldError` (a subclass of the documented error) naming the release time; `hold_specific`
does the same for clicked seats. `protected_runs(show_id)` is new. Parties of `group_size` or more
see no change at all.

    python3 problems/movie-ticket-booking/extension_3_group_inventory.py
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable, Sequence

from solution import (
    Booking,
    CentredAllocator,
    CinemaService,
    Movie,
    NoContiguousBlockError,
    RowTier,
    Screen,
    SeatAllocator,
    SeatMap,
    SeatRun,
    Show,
)


class SeatsWithheldError(NoContiguousBlockError):
    """The seats exist and are adjacent — they are being kept for a group until a stated time.

    A subclass so that every caller already writing `except NoContiguousBlockError` keeps working
    with its meaning intact, while a caller who wants to say something true to the customer can
    catch this instead.
    """

    def __init__(self, message: str, release_at: datetime) -> None:
        super().__init__(message)
        self.release_at = release_at


class GroupProtection:
    """How much of the house is withheld, for whom, and until when."""

    def __init__(
        self,
        blocks: int = 2,
        group_size: int = 4,
        release_before: timedelta = timedelta(minutes=60),
        max_share: float = 0.25,
    ) -> None:
        self.blocks = blocks
        self.group_size = group_size
        self.release_before = release_before
        self.max_share = max_share

    def pick(
        self, seat_map: SeatMap, allocator: SeatAllocator, tiers: dict[str, RowTier]
    ) -> tuple[SeatRun, ...]:
        """Withhold exactly the runs this house's allocator would give a group.

        Taking each block before choosing the next stops all of them landing on top of each other;
        the map is restored before returning, so nothing here is visible to a caller.
        """
        budget = int(len(seat_map.rows) * seat_map.cols * self.max_share)
        picked: list[SeatRun] = []
        while len(picked) < self.blocks and (len(picked) + 1) * self.group_size <= budget:
            try:
                run = allocator.choose(seat_map, self.group_size, tiers)
            except NoContiguousBlockError:
                break
            seat_map.take(run)
            picked.append(run)
        for run in picked:
            seat_map.free(run)
        return tuple(picked)


class ProtectingAllocator(SeatAllocator):
    """Strategy decorator: hide the withheld runs from parties too small to deserve them.

    It keys its zones off the `SeatMap` object rather than the show id, because that is exactly what
    `choose` is handed — which keeps the decorator ignorant of `Show`, `CinemaService` and the
    booking lifecycle. `choose` is overridden rather than `rank` because this is a hard filter, and
    a ranking cannot express "never".
    """

    def __init__(
        self,
        inner: SeatAllocator,
        protection: GroupProtection,
        wall_clock: Callable[[], datetime],
    ) -> None:
        self.inner = inner
        self._protection = protection
        self._wall_clock = wall_clock
        self._zones: dict[SeatMap, tuple[datetime, tuple[SeatRun, ...]]] = {}

    # -- registration ------------------------------------------------------

    def protect(self, seat_map: SeatMap, release_at: datetime, runs: tuple[SeatRun, ...]) -> None:
        self._zones[seat_map] = (release_at, runs)

    def release_at(self, seat_map: SeatMap) -> datetime | None:
        entry = self._zones.get(seat_map)
        return entry[0] if entry else None

    def all_runs(self, seat_map: SeatMap) -> tuple[SeatRun, ...]:
        entry = self._zones.get(seat_map)
        return entry[1] if entry else ()

    def active_runs(self, seat_map: SeatMap) -> tuple[SeatRun, ...]:
        entry = self._zones.get(seat_map)
        if entry is None or self._wall_clock() >= entry[0]:
            return ()
        return entry[1]

    # -- allocation --------------------------------------------------------

    def rank(self, run: SeatRun, seat_map: SeatMap, tiers: dict[str, RowTier]) -> tuple:
        return self.inner.rank(run, seat_map, tiers)

    def choose(self, seat_map: SeatMap, party: int, tiers: dict[str, RowTier]) -> SeatRun:
        blocked = self.active_runs(seat_map)
        if party >= self._protection.group_size or not blocked:
            return self.inner.choose(seat_map, party, tiers)

        best: SeatRun | None = None
        best_key: tuple | None = None
        withheld = False
        for run in seat_map.runs_of(party):
            if any(overlaps(run, zone) for zone in blocked):
                withheld = True
                continue
            key = self.inner.rank(run, seat_map, tiers)
            if best_key is None or key < best_key:
                best, best_key = run, key
        if best is not None:
            return best
        if withheld:  # the honest error: the seats are there, they are just not for sale yet
            release_at = self._zones[seat_map][0]
            raise SeatsWithheldError(
                f"{party} adjacent seats exist but are withheld for groups of "
                f"{self._protection.group_size} until {release_at:%H:%M}",
                release_at,
            )
        raise NoContiguousBlockError(
            f"no block of {party} adjacent seats inside one aisle segment "
            f"({seat_map.free_count()} seats free)"
        )


def overlaps(a: SeatRun, b: SeatRun) -> bool:
    return (
        a.row == b.row
        and a.start_col < b.start_col + b.length
        and b.start_col < a.start_col + a.length
    )


class ProtectedCinemaService(CinemaService):
    """`CinemaService` that withholds group blocks on every showing it schedules.

    Only two overrides: `schedule`, to compute the zones while the map is still empty, and
    `hold_specific`, which never consults the allocator and so would otherwise be a hole straight
    through the protection.
    """

    def __init__(
        self,
        *args,
        wall_clock: Callable[[], datetime],
        protection: GroupProtection | None = None,
        allocator: SeatAllocator | None = None,
        **kwargs,
    ) -> None:
        self._protection = protection or GroupProtection()
        self._protector = ProtectingAllocator(
            allocator or CentredAllocator(), self._protection, wall_clock
        )
        super().__init__(*args, allocator=self._protector, **kwargs)
        self._wall_clock = wall_clock

    def schedule(self, screen_id: str, movie: Movie, starts_at: datetime) -> Show:
        show = super().schedule(screen_id, movie, starts_at)
        tiers = self._screens[screen_id].tiers
        with show.lock:
            runs = self._protection.pick(show.seat_map, self._protector.inner, tiers)
        self._protector.protect(show.seat_map, starts_at - self._protection.release_before, runs)
        return show

    def hold_specific(
        self, customer: str, show_id: str, row: str, start_col: int, party: int
    ) -> Booking:
        show = self._shows[show_id]
        if party < self._protection.group_size:
            wanted = SeatRun(row, start_col, party)
            blocked = self._protector.active_runs(show.seat_map)
            # Read outside the show lock on purpose: the zone set is fixed at schedule time and the
            # window only ever opens, so a stale read can refuse a click for one clock tick past the
            # release and can never sell a protected seat early.
            if any(overlaps(wanted, zone) for zone in blocked):
                release_at = self._protector.release_at(show.seat_map)
                raise SeatsWithheldError(
                    f"{wanted} is withheld for groups until {release_at:%H:%M}", release_at
                )
        return super().hold_specific(customer, show_id, row, start_col, party)

    # -- views -------------------------------------------------------------

    def protected_runs(self, show_id: str) -> tuple[SeatRun, ...]:
        return self._protector.all_runs(self._shows[show_id].seat_map)

    def bookable_seats(self, show_id: str, party: int) -> list[str]:
        """What `free_seats` cannot answer once inventory is protected."""
        seat_map = self._shows[show_id].seat_map
        blocked = self._protector.active_runs(seat_map)
        if party >= self._protection.group_size:
            blocked = ()
        return sorted(
            {
                seat
                for run in seat_map.runs_of(party)
                if not any(overlaps(run, zone) for zone in blocked)
                for seat in run.seat_ids()
            }
        )


def main() -> None:
    now = [0.0]
    wall = [datetime(2026, 5, 1, 17, 0)]
    service = ProtectedCinemaService(
        hold_ttl=10_000.0,
        clock=lambda: now[0],
        wall_clock=lambda: wall[0],
        protection=GroupProtection(blocks=2, group_size=4, release_before=timedelta(minutes=60),
                                   max_share=0.25),
    )
    # Rows A-D, 8 seats, aisle down the middle: 32 seats, every segment four wide.
    service.add_screen(
        Screen("S1", "ABCD", 8, aisles=frozenset({4}),
               tiers={"A": RowTier.FRONT, "B": RowTier.STANDARD,
                      "C": RowTier.STANDARD, "D": RowTier.RECLINER})
    )
    show = service.schedule("S1", Movie("The Long Weekend", timedelta(minutes=110)),
                            datetime(2026, 5, 1, 19, 0))

    protected = service.protected_runs(show.show_id)
    seats_held_back = sum(run.length for run in protected)
    assert [str(run) for run in protected] == ["B1-B4", "B5-B8"], [str(r) for r in protected]
    assert seats_held_back == 8 and seats_held_back <= 0.25 * 32, seats_held_back
    print(f"19:00 showing: withholding {[str(r) for r in protected]} "
          f"({seats_held_back}/32 seats, cap 25%) until 18:00")

    # Small parties are steered away from the protected blocks without noticing.
    couple = service.hold("ana", show.show_id, 2)
    assert not any(overlaps(couple.run, zone) for zone in protected), couple.run
    print(f"couple seated at {couple.run}, clear of the withheld blocks")

    # Fill everything except the protected blocks. 8 seats free, all of them adjacent.
    for row, start, size in (("A", 0, 4), ("A", 4, 4), ("D", 0, 4), ("D", 4, 4),
                             ("C", 0, 2), ("C", 4, 4)):
        service.hold_specific("walkup", show.show_id, row, start, size)
    free = service.free_seats(show.show_id)
    assert free == ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8"], free
    assert service.bookable_seats(show.show_id, 2) == [], "free, but not bookable by a couple"

    # The renegotiated error: adjacent seats exist, and the message says so.
    try:
        service.hold("bo", show.show_id, 2)
    except SeatsWithheldError as exc:
        assert isinstance(exc, NoContiguousBlockError), "old except clauses must keep working"
        assert exc.release_at == datetime(2026, 5, 1, 18, 0)
        print(f"couple at 17:00 with 8 seats free: {exc}")
    else:  # pragma: no cover
        raise AssertionError("protection must actually withhold")

    # Clicking the seats directly is the same answer — hold_specific never sees the allocator.
    try:
        service.hold_specific("bo", show.show_id, "B", 0, 2)
    except SeatsWithheldError as exc:
        print(f"clicked seats get the same answer: {exc}")
    else:  # pragma: no cover
        raise AssertionError("hold_specific is not a hole in the protection")

    # The party the whole thing is for.
    family = service.hold("family", show.show_id, 4)
    assert str(family.run) == "B1-B4", family.run
    print(f"the family the block was held for: {family.run} at 17:00")

    # And the defence of the bet: at 18:00 the rest goes on general sale automatically. The worst
    # case of a wrong guess is a late sale, not an empty seat.
    wall[0] = datetime(2026, 5, 1, 18, 0)
    assert service.bookable_seats(show.show_id, 2) == ["B5", "B6", "B7", "B8"]
    late = service.hold("cy", show.show_id, 2)
    assert str(late.run) == "B5-B6", late.run
    print(f"18:00, protection lifts: the couple that was refused now gets {late.run}")

    # With the block gone, the error goes back to meaning what it always meant.
    service.hold("di", show.show_id, 2)
    try:
        service.hold("ed", show.show_id, 2)
    except SeatsWithheldError:  # pragma: no cover
        raise AssertionError("nothing is withheld any more")
    except NoContiguousBlockError as exc:
        print(f"genuinely sold out, and it says so: {exc}")
    assert service.free_seats(show.show_id) == []

    # The cap is a real bound, not a comment: a small house withholds less, or nothing.
    tiny = ProtectedCinemaService(
        hold_ttl=10_000.0, clock=lambda: now[0], wall_clock=lambda: wall[0],
        protection=GroupProtection(blocks=2, group_size=4, max_share=0.25),
    )
    tiny.add_screen(Screen("S2", "AB", 6))  # 12 seats, budget 3 -> not even one block
    small_show = tiny.schedule("S2", Movie("Short", timedelta(minutes=80)),
                               datetime(2026, 5, 1, 21, 0))
    assert tiny.protected_runs(small_show.show_id) == (), tiny.protected_runs(small_show.show_id)
    print("12-seat house at a 25% cap withholds nothing: the bet is never bigger than the room")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
