"""Extension 2 (Senior) — Walking a guest when the upgrade ladder runs out.

`HotelService.check_in` climbs the upgrade ladder and then raises `NoRoomReadyError`. That is the
right core behaviour — the service cannot decide on its own to spend money at a competitor — but
it leaves the guest standing in the lobby holding an exception. The README names the missing piece
directly: the property with no upward slack (the suite is out of order, there is nothing to upgrade
into) needs *walking* to be a modelled outcome, not a failure.

This adds a `FrontDesk` around the service:

* `check_in` returns a `Placement` (PLACED / UPGRADED / WALKED) instead of raising;
* walking books a partner hotel via a `WalkPolicy`, pays compensation, and releases every
  remaining night back into inventory so the room can be resold tonight;
* the ladder is always exhausted first — an upgrade is cheaper than a walk, and a walk only
  happens when there is genuinely nothing above the booked type either.

Three things make this senior rather than SDE-1:

1. **Atomicity.** "Is there a room? No — then walk" must be one decision. If the wrapper let go
   between the failed check-in and the walk, a housekeeping completion in that window means we pay
   a competitor for a room we had. The wrapper therefore holds the service's `_pool_lock` across
   both, which is why it reaches for a private lock: the seam the core is missing is
   `check_in(on_unavailable=...)`, and holding the lock is the honest wrapper-side stand-in.
2. **Lock order.** Walking is pool -> inventory (the walk cancels, which takes `_inventory_lock`),
   the same order `close_room` uses and the reverse of what the class docstring advertises. It is
   safe only because `check_in` *releases* the inventory lock before it takes the pool lock, so no
   path nests inventory -> pool and there is no cycle. In a bigger system I would normalise the
   order rather than rely on that.
3. **Exactly-once release.** Two walks of the same reservation must not credit inventory twice.
   `cancel` is the release path precisely because it is state-guarded, so the second attempt
   raises instead of double-crediting.

Client contract delta: `check_in` no longer raises `NoRoomReadyError` at this boundary — callers
of `FrontDesk.check_in` must handle a `Placement` whose outcome is WALKED, in which case the guest
is not in the building and the reservation is terminal. `ReservationState` is a closed enum and
cannot gain a WALKED member without editing the core, so a walked reservation lands in CANCELLED
(same inventory effect, honest terminal meaning: the hotel did not house this guest) and the
`WalkLedger` carries the truth. Adding `ReservationState.WALKED` is the one core edit worth making.

    python3 problems/hotel-management/extension_2_walking.py
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Iterable, Sequence

from solution import (
    HotelService,
    NoRoomReadyError,
    RatePlan,
    Reservation,
    Room,
    RoomType,
    Stay,
    build_property,
)


class Outcome(Enum):
    PLACED = "placed"
    UPGRADED = "upgraded"
    WALKED = "walked"


@dataclass(frozen=True, slots=True)
class PartnerHotel:
    name: str
    nightly_cents: int
    km: float
    rooms_tonight: int


@dataclass(frozen=True, slots=True)
class WalkRecord:
    confirmation: str
    guest: str
    night: date
    partner: str
    nights_released: int
    compensation_cents: int


@dataclass(frozen=True, slots=True)
class Placement:
    outcome: Outcome
    reservation: Reservation
    room: Room | None = None
    walk: WalkRecord | None = None


class _NoFee(RatePlan):
    """A walked guest is never charged a penalty; the hotel broke the deal, not the guest."""

    @property
    def code(self) -> str:
        return "WALK"

    def total_cents(self, room_type: RoomType, stay: Stay) -> int:
        return 0

    def cancellation_fee_cents(self, total_cents: int, days_before_arrival: int) -> int:
        return 0


class WalkPolicy(ABC):
    """Where does the walked guest sleep, and what do we pay? Front office rewrites this
    constantly (nearest, cheapest, the chain we have a reciprocal deal with), so it is a
    Strategy for the same reason `RoomAssignmentPolicy` is."""

    @abstractmethod
    def choose(self, partners: Sequence[PartnerHotel], res: Reservation) -> PartnerHotel: ...

    @abstractmethod
    def compensation_cents(self, partner: PartnerHotel, res: Reservation) -> int: ...


class NearestPartnerWalk(WalkPolicy):
    """Closest partner with a room; pay their rate, refund our first night, add a fixed sorry."""

    def __init__(self, inconvenience_cents: int = 5_000) -> None:
        self._inconvenience = inconvenience_cents

    def choose(self, partners: Sequence[PartnerHotel], res: Reservation) -> PartnerHotel:
        available = [p for p in partners if p.rooms_tonight > 0]
        if not available:
            raise NoRoomReadyError(f"{res.confirmation}: no partner has a room tonight")
        return min(available, key=lambda p: (p.km, p.nightly_cents))

    def compensation_cents(self, partner: PartnerHotel, res: Reservation) -> int:
        our_first_night = res.total_cents // max(1, res.stay.nights)
        return partner.nightly_cents + our_first_night + self._inconvenience


class FrontDesk:
    """Composition over `HotelService`: same service, one more possible ending."""

    def __init__(
        self,
        service: HotelService,
        partners: Iterable[PartnerHotel],
        policy: WalkPolicy | None = None,
    ) -> None:
        self._service = service
        self._partners = list(partners)
        self._policy = policy or NearestPartnerWalk()
        self._ledger: list[WalkRecord] = []
        self._ledger_lock = threading.Lock()

    @property
    def ledger(self) -> list[WalkRecord]:
        with self._ledger_lock:
            return list(self._ledger)

    def check_in(self, confirmation: str, tonight: date) -> Placement:
        # One decision, one lock hold: nothing may become assignable between the failed
        # check-in and the walk, or we would pay a competitor for a room we owned.
        with self._service._pool_lock:
            try:
                res = self._service.check_in(confirmation)
            except NoRoomReadyError:
                return self._walk(confirmation, tonight)
            room = self._service._pool.get(res.assigned_room or "")
            outcome = Outcome.UPGRADED if res.upgraded else Outcome.PLACED
            return Placement(outcome, res, room=room)

    def _walk(self, confirmation: str, tonight: date) -> Placement:
        res = self._service._reservations[confirmation]
        partner = self._policy.choose(self._partners, res)
        nights = len(res.remaining_nights)
        # `cancel` is the release path on purpose: it is state-guarded, so a second walk of the
        # same reservation raises instead of crediting the allotment twice.
        self._service.cancel(confirmation, today=tonight, rate=_NoFee())
        record = WalkRecord(
            confirmation=confirmation,
            guest=res.guest,
            night=tonight,
            partner=partner.name,
            nights_released=nights,
            compensation_cents=self._policy.compensation_cents(partner, res),
        )
        with self._ledger_lock:
            self._ledger.append(record)
        return Placement(Outcome.WALKED, res, walk=record)


PARTNERS = [
    PartnerHotel("Riverside Inn", 21_000, 0.8, rooms_tonight=4),
    PartnerHotel("Airport Lodge", 15_000, 9.4, rooms_tonight=9),
]


def main() -> None:
    stay = Stay(date(2026, 3, 10), date(2026, 3, 13))
    hotel = HotelService(build_property(), clock=lambda: 0.0)
    desk = FrontDesk(hotel, PARTNERS)

    # The ladder is tried first: three standards sold, one out of order, third guest upgraded.
    guests = [hotel.hold(f"guest-{n}", RoomType.STANDARD, stay) for n in ("ana", "bo", "cy")]
    for res in guests:
        hotel.confirm(res.confirmation)
    hotel.close_room("102")
    placements = [desk.check_in(res.confirmation, tonight=stay.arrival) for res in guests]
    assert [p.outcome for p in placements] == [Outcome.PLACED, Outcome.PLACED, Outcome.UPGRADED]
    assert placements[2].reservation.assigned_type is RoomType.DELUXE
    assert desk.ledger == [], "an upgrade is cheaper than a walk; never walk with slack above"
    print(f"ladder first: {[(p.outcome.value, p.reservation.assigned_room) for p in placements]}")

    # No upward slack: a suite guest with the suite out of order has nothing to be upgraded into.
    vip = hotel.hold("guest-vi", RoomType.SUITE, stay)
    hotel.confirm(vip.confirmation)
    hotel.close_room("401")
    before = hotel.availability(RoomType.SUITE, stay)
    walked = desk.check_in(vip.confirmation, tonight=stay.arrival)
    assert walked.outcome is Outcome.WALKED and walked.room is None
    record = walked.walk
    assert record is not None
    assert record.partner == "Riverside Inn"          # nearest, not cheapest
    assert record.nights_released == 3
    # partner night 21000 + our comped night 135000//3 = 45000 + 5000 inconvenience
    assert record.compensation_cents == 21_000 + 45_000 + 5_000 == 71_000, record
    print(f"walked {record.guest} to {record.partner}: {record.compensation_cents}c, "
          f"{record.nights_released} nights released")

    # The property was one suite oversold the moment 401 closed — close_room lowers the ceiling
    # without cancelling a sold night, which is exactly the documented choice. The walk is what
    # settles that debt: availability climbs from -1 back to a truthful 0.
    assert before == -1 and hotel.availability(RoomType.SUITE, stay) == 0
    assert hotel.occupancy(stay.arrival)["SUITE"] == "0/0"
    print(f"suite counter after the walk: {hotel.occupancy(stay.arrival)['SUITE']}")

    # Exactly-once: walking the same reservation twice must not credit inventory again.
    try:
        desk.check_in(vip.confirmation, tonight=stay.arrival)
    except Exception as exc:
        print(f"second walk refused: {type(exc).__name__}")
    else:  # pragma: no cover
        raise AssertionError("a walked reservation is terminal")
    assert len(desk.ledger) == 1

    # ---- the race: five clerks, two ready rooms, no double-assignment and no phantom walk ----
    only_standards = [Room(f"{100 + i}", 1, RoomType.STANDARD) for i in range(5)]
    race_hotel = HotelService(only_standards, clock=lambda: 0.0)
    race_desk = FrontDesk(race_hotel, PARTNERS)
    early = Stay(date(2026, 4, 1), date(2026, 4, 2))
    tonight = Stay(date(2026, 4, 2), date(2026, 4, 4))

    # Dirty three of the five rooms the honest way: check three guests in and out again.
    for name in ("d1", "d2", "d3"):
        res = race_hotel.hold(name, RoomType.STANDARD, early)
        race_hotel.confirm(res.confirmation)
        race_hotel.check_in(res.confirmation)
        race_hotel.check_out(res.confirmation)

    arrivals = [race_hotel.hold(f"r{i}", RoomType.STANDARD, tonight) for i in range(5)]
    for res in arrivals:
        race_hotel.confirm(res.confirmation)
    assert race_hotel.availability(RoomType.STANDARD, tonight) == 0

    results: list[Placement] = []
    results_lock = threading.Lock()
    start = threading.Barrier(len(arrivals))

    def clerk(confirmation: str) -> None:
        start.wait()
        placement = race_desk.check_in(confirmation, tonight=tonight.arrival)
        with results_lock:
            results.append(placement)

    threads = [threading.Thread(target=clerk, args=(r.confirmation,)) for r in arrivals]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    placed = [p for p in results if p.outcome is Outcome.PLACED]
    walks = [p for p in results if p.outcome is Outcome.WALKED]
    assert len(results) == 5
    assert len(placed) == 2, [p.outcome for p in results]   # exactly the two inspected rooms
    assert len(walks) == 3
    assert len({p.reservation.assigned_room for p in placed}) == 2, "two guests, one room"
    # Every walked guest's nights went back on sale, exactly once each.
    assert race_hotel.availability(RoomType.STANDARD, tonight) == 3
    assert sum(w.walk.nights_released for w in walks if w.walk) == 3 * tonight.nights
    assert len(race_desk.ledger) == 3
    print(f"race: {len(placed)} placed, {len(walks)} walked, "
          f"{race_hotel.availability(RoomType.STANDARD, tonight)} standards resellable tonight")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
