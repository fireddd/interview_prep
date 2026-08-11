"""Extension 3 (Staff) — Overbooking, and choosing who gets walked.

Revenue management wants to sell more rooms than the property has, because roughly one booking in
seven never arrives and an empty room earns nothing. The arithmetic is trivial — `NightlyAllotment`
already counts, so raising the ceiling is one method. Everything hard here is contract work.

**The tension.** The README says this design "deliberately does not oversell", and `hold` promises
*"inventory of that type is committed for every night of the stay"*. A guest reads that as "a room
of the type I paid for will be waiting". Overbooking makes that promise false by construction: the
whole point is to sell rooms that may not exist. Meanwhile `availability` already says it "may
exceed physical count if overbooking is configured" — so the contract was written expecting this
fight and left the resolution to whoever turned the feature on.

**The resolution.** Keep the counting guarantee exactly as it is — the sold counter stays truthful,
`SoldOutError` still fires at the (raised) ceiling, and nothing sells past it. Renegotiate the
*implied* promise instead, and write down the three things that make the weaker promise honest:

1. **A bounded exposure.** The allowance is `floor(physical * no_show_rate)` — deliberately the
   floor, so we oversell strictly less than the no-shows we expect. Worst case (nobody no-shows)
   the number of guests we cannot house is exactly the allowance. That bound holds only while the
   physical count does not fall after the sale; a room going out of order at 4pm blows straight
   through it, and `main` demonstrates that rather than hiding it. The honest statement is
   `walks <= oversell allowance + rooms lost after sale`.
2. **Never oversell a type with no upward slack.** The suite is the top of the upgrade ladder;
   an oversold suite has no absorption mechanism at all and goes straight to a walk. The policy
   returns 0 for the grandest type, always.
3. **Choose the victim in advance, and never from the protected list.** A guest walked at the desk
   at 11pm is an ambush. Tonight's shortfall is computable at audit time, so pick who gets walked
   while there is still a phone call to make — shortest stay, lowest rate, latest booking — and
   never someone already in-house, on a long stay, or loyalty-tiered.

So the new promise is: *a confirmed reservation gets a room at this property, or a comparable room
nearby at our expense plus compensation, and we will tell you before you arrive whenever we can.*
That is weaker than what the README claims today, and it is the promise every real hotel makes.

Client contract delta: `hold`'s guarantee weakens from "inventory committed" to "inventory
committed at a ceiling that may exceed the physical room count"; `availability` may return more
than the property owns (already permitted); `check_in` may end in a walk (extension 2's
`Placement`) even for a guest who did everything right. `night_audit` gains a companion,
`prewalk`, that must run *before* arrivals rather than at 3am.

Implementation note: `HotelService` builds its own `NightlyAllotment` in `__init__` with no seam to
inject one, so `OverbookedHotel` subclasses it and swaps the allotment before anything is sold. The
missing seam is an `allotment=` constructor parameter; that is the one core edit worth making.

    python3 problems/hotel-management/extension_3_overbooking.py
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import Iterable, Sequence

from extension_2_walking import FrontDesk, Outcome, PartnerHotel, WalkRecord
from solution import (
    HotelService,
    NightlyAllotment,
    ReservationState,
    Reservation,
    Room,
    RoomType,
    SoldOutError,
    Stay,
)

TOP_TYPE = max(RoomType, key=lambda rt: rt.value)


class OversellPolicy(ABC):
    @abstractmethod
    def allowance(self, room_type: RoomType, physical: int) -> int: ...


class HistoricalNoShowPolicy(OversellPolicy):
    """Oversell by the floor of the historical no-show rate, and never at the top of the ladder.

    Floor rather than round: the estimate is an average over a year and tonight is one sample, so
    the error is paid in walked guests. Rounding down means a normal night ends with an empty room
    instead of a guest in the lobby, which is the cheaper mistake.
    """

    def __init__(self, no_show_rate: float = 0.15) -> None:
        self._rate = no_show_rate

    def allowance(self, room_type: RoomType, physical: int) -> int:
        if room_type is TOP_TYPE:
            return 0  # nothing to upgrade into: an oversold suite is a guaranteed walk
        return int(physical * self._rate)


class OversellAllotment(NightlyAllotment):
    """Physical capacity plus an allowance, applied *on read*.

    The trap: `close_room` writes `set_capacity(type, physical_count)`. Storing an inflated
    capacity would be silently wiped the first time a room goes out of order — and it would be
    wiped by exactly the event that makes overselling most dangerous. So the stored number stays
    physical and the allowance is recomputed every read.
    """

    def __init__(self, physical: dict[RoomType, int], policy: OversellPolicy) -> None:
        super().__init__(physical)
        self._policy = policy

    def physical(self, room_type: RoomType) -> int:
        return super().capacity(room_type)

    def allowance(self, room_type: RoomType) -> int:
        return self._policy.allowance(room_type, self.physical(room_type))

    def capacity(self, room_type: RoomType) -> int:
        return self.physical(room_type) + self.allowance(room_type)


class OverbookedHotel(HotelService):
    def __init__(self, rooms: Iterable[Room], policy: OversellPolicy, **kwargs) -> None:
        super().__init__(rooms, **kwargs)
        self._allotment = OversellAllotment(
            {rt: self._pool.physical_count(rt) for rt in RoomType}, policy
        )

    @property
    def allotment(self) -> OversellAllotment:
        return self._allotment  # type: ignore[return-value]


class WalkSelection(ABC):
    """Given the guests arriving tonight for an oversold type, who gets the phone call?"""

    @abstractmethod
    def rank(self, candidates: Sequence[Reservation]) -> list[Reservation]: ...


class CheapestShortestLatest(WalkSelection):
    """Walk the one-nighter on the cheapest rate who booked most recently.

    Every term is chosen for a reason: a long stay costs more to relocate and we would have to
    walk them again tomorrow; a high rate is a guest we cannot afford to lose; and the guest who
    booked first has held the promise longest.
    """

    def rank(self, candidates: Sequence[Reservation]) -> list[Reservation]:
        return sorted(
            candidates,
            key=lambda r: (len(r.remaining_nights), r.total_cents, -int(r.confirmation[3:])),
        )


class RevenueDesk(FrontDesk):
    """Extension 2's front desk plus a pre-arrival walk decision."""

    def __init__(
        self,
        hotel: OverbookedHotel,
        partners: Iterable[PartnerHotel],
        protected_guests: Iterable[str] = (),
        selection: WalkSelection | None = None,
        protect_stays_over: int = 2,
        **kwargs,
    ) -> None:
        super().__init__(hotel, partners, **kwargs)
        self._hotel = hotel
        self._protected = set(protected_guests)
        self._selection = selection or CheapestShortestLatest()
        self._protect_stays_over = protect_stays_over

    def shortfall(self, night: date) -> dict[RoomType, int]:
        """Guests we cannot house tonight, per type, after the upgrade ladder absorbs what it can.

        Walks the ladder top-down so unsold grander rooms cover deficits below them and never the
        other way round — the same directionality `check_in` uses. Dirty rooms count as available:
        housekeeping is assumed to finish before arrivals, which is the assumption that makes this
        a forecast rather than a fact.
        """
        deficits: dict[RoomType, int] = {}
        carry = 0
        for room_type in sorted(RoomType, key=lambda rt: rt.value, reverse=True):
            net = self._hotel._pool.physical_count(room_type) - self._hotel._allotment.sold(
                room_type, night
            )
            if net >= 0:
                carry += net
                deficits[room_type] = 0
            else:
                absorbed = min(carry, -net)
                carry -= absorbed
                deficits[room_type] = -net - absorbed
        return deficits

    def _arrivals(self, night: date, room_type: RoomType) -> list[Reservation]:
        return [
            res
            for res in self._hotel._reservations.values()
            if res.state is ReservationState.BOOKED
            and res.booked_type is room_type
            and res.stay.arrival <= night < res.stay.departure
        ]

    def is_protected(self, res: Reservation) -> bool:
        return res.guest in self._protected or res.stay.nights > self._protect_stays_over

    def prewalk(self, night: date) -> list[WalkRecord]:
        """Settle tonight's shortfall before anyone arrives. Returns the walks arranged."""
        arranged: list[WalkRecord] = []
        for room_type, deficit in self.shortfall(night).items():
            if deficit <= 0:
                continue
            eligible = [r for r in self._arrivals(night, room_type) if not self.is_protected(r)]
            for res in self._selection.rank(eligible)[:deficit]:
                placement = self._walk(res.confirmation, night)
                assert placement.walk is not None
                arranged.append(placement.walk)
        return arranged


PARTNERS = [
    PartnerHotel("Riverside Inn", 21_000, 0.8, rooms_tonight=6),
    PartnerHotel("Airport Lodge", 15_000, 9.4, rooms_tonight=20),
]


def build_big_property() -> list[Room]:
    rooms = [Room(f"{floor}{i:02d}", floor, RoomType.STANDARD) for floor in (1, 2) for i in range(1, 11)]
    rooms += [Room(f"3{i:02d}", 3, RoomType.DELUXE) for i in range(1, 11)]
    rooms += [Room(f"4{i:02d}", 4, RoomType.SUITE) for i in range(1, 3)]
    return rooms


def main() -> None:
    policy = HistoricalNoShowPolicy(no_show_rate=0.15)
    hotel = OverbookedHotel(build_big_property(), policy, clock=lambda: 0.0)
    empty = Stay(date(2026, 9, 1), date(2026, 9, 2))

    # 20 standards -> +3, 10 deluxe -> +1, 2 suites -> +0 (no upward slack, never oversold).
    assert (hotel.allotment.allowance(RoomType.STANDARD),
            hotel.allotment.allowance(RoomType.DELUXE),
            hotel.allotment.allowance(RoomType.SUITE)) == (3, 1, 0)
    assert hotel.availability(RoomType.STANDARD, empty) == 23
    assert hotel.availability(RoomType.SUITE, empty) == 2
    print(f"ceilings: standard {hotel.availability(RoomType.STANDARD, empty)} on 20 rooms, "
          f"suite {hotel.availability(RoomType.SUITE, empty)} on 2 (top of ladder, never oversold)")

    # The trap: close_room writes back the physical count. The allowance must survive it.
    hotel.close_room("101")
    assert hotel.allotment.physical(RoomType.STANDARD) == 19
    assert hotel.allotment.allowance(RoomType.STANDARD) == 2      # floor(19 * 0.15)
    assert hotel.availability(RoomType.STANDARD, empty) == 21
    print("after 101 goes out of order: ceiling 21 = 19 physical + 2 allowance (not wiped)")

    # ---- a real night, on a clean property -------------------------------------------
    hotel = OverbookedHotel(build_big_property(), policy, clock=lambda: 0.0)
    desk = RevenueDesk(hotel, PARTNERS, protected_guests={"corp-omega"})
    tonight = date(2026, 10, 5)
    one_night = Stay(tonight, date(2026, 10, 6))
    long_stay = Stay(tonight, date(2026, 10, 9))

    def book(guest: str, room_type: RoomType, stay: Stay) -> Reservation:
        res = hotel.hold(guest, room_type, stay)
        hotel.confirm(res.confirmation)
        return res

    for i in range(20):
        book(f"std-{i:02d}", RoomType.STANDARD, one_night)
    book("corp-omega", RoomType.STANDARD, one_night)        # loyalty: protected
    book("std-long", RoomType.STANDARD, long_stay)          # 3 nights: protected
    book("std-late", RoomType.STANDARD, one_night)          # 23rd standard, booked last
    assert hotel.availability(RoomType.STANDARD, one_night) == 0
    try:
        book("std-24", RoomType.STANDARD, one_night)
    except SoldOutError:
        print("the 24th standard is still refused: overbooking raises the ceiling, it has no roof")
    else:  # pragma: no cover
        raise AssertionError("the allotment must not sell past the oversold ceiling")

    # With deluxe slack, an oversold standard night costs nothing: the ladder absorbs it.
    assert desk.shortfall(tonight) == {RoomType.SUITE: 0, RoomType.DELUXE: 0, RoomType.STANDARD: 0}
    print(f"23 standards sold on 20 rooms, but 10 deluxe + 2 suites are empty: "
          f"shortfall {sum(desk.shortfall(tonight).values())}")

    # Now fill the ladder: 11 deluxe (10 + allowance) and both suites.
    for i in range(11):
        book(f"dlx-{i:02d}", RoomType.DELUXE, one_night)
    for i in range(2):
        book(f"ste-{i}", RoomType.SUITE, one_night)
    deficits = desk.shortfall(tonight)
    assert deficits == {RoomType.SUITE: 0, RoomType.DELUXE: 1, RoomType.STANDARD: 3}, deficits
    total_allowance = sum(hotel.allotment.allowance(rt) for rt in RoomType)
    assert sum(deficits.values()) == total_allowance == 4
    print(f"ladder full: shortfall {deficits} — exactly the {total_allowance} rooms we oversold")

    # Pre-walk: choose the victims tonight, by policy, before anyone arrives.
    walks = desk.prewalk(tonight)
    walked = {w.guest for w in walks}
    assert len(walks) == 4, walks
    assert "corp-omega" not in walked, "loyalty guests are never walked"
    assert "std-long" not in walked, "a long stay would have to be walked again tomorrow"
    assert "std-late" in walked, "cheapest-shortest-latest: the last booking goes first"
    assert all(w.compensation_cents >= 21_000 for w in walks)
    print(f"pre-walked {sorted(walked)} to partners, "
          f"{sum(w.compensation_cents for w in walks)}c compensation")

    # The shortfall is settled, so nobody is ambushed at the desk.
    assert desk.shortfall(tonight) == {RoomType.SUITE: 0, RoomType.DELUXE: 0, RoomType.STANDARD: 0}
    arriving = [
        res for res in hotel._reservations.values() if res.state is ReservationState.BOOKED
    ]
    placements = [desk.check_in(res.confirmation, tonight=tonight) for res in arriving]
    desk_walks = [p for p in placements if p.outcome is Outcome.WALKED]
    upgrades = [p for p in placements if p.outcome is Outcome.UPGRADED]
    assert len(placements) == 32 and not desk_walks
    # Walking exactly the shortfall leaves every remaining guest in their own booked type, so the
    # upgrade ladder is not even needed: pre-walking spends compensation instead of inventory.
    assert len(upgrades) == 0, len(upgrades)
    assert len(desk.ledger) == 4               # every walk was arranged in advance
    print(f"{len(placements)} arrivals checked in, {len(upgrades)} upgraded, "
          f"{len(desk_walks)} walked at the desk")

    # ---- and the bound's precondition, stated honestly --------------------------------
    hotel2 = OverbookedHotel(build_big_property(), policy, clock=lambda: 0.0)
    desk2 = RevenueDesk(hotel2, PARTNERS)
    for i in range(23):
        res = hotel2.hold(f"g-{i:02d}", RoomType.STANDARD, one_night)
        hotel2.confirm(res.confirmation)
    for i in range(11):
        res = hotel2.hold(f"d-{i:02d}", RoomType.DELUXE, one_night)
        hotel2.confirm(res.confirmation)
    for i in range(2):
        res = hotel2.hold(f"s-{i}", RoomType.SUITE, one_night)
        hotel2.confirm(res.confirmation)
    assert sum(desk2.shortfall(tonight).values()) == 4
    hotel2.close_room("201")   # burst pipe at 4pm, after the rooms were sold
    hotel2.close_room("202")
    assert sum(desk2.shortfall(tonight).values()) == 6 > 4
    print("two rooms lost at 4pm: shortfall 6 against an allowance of 4 — the bound is "
          "walks <= allowance + rooms lost after sale, not walks <= allowance")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
