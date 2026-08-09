"""
Hotel Management — a property system that sells room *types* but hands out a specific *room*.

Central abstraction: the split between `NightlyAllotment` (how many rooms of a type are sold for
each night — pure counting, this is what the booking engine touches) and `RoomPool` (the physical
rooms with housekeeping state, touched only at check-in). Patterns: Strategy
(`RoomAssignmentPolicy`, `RatePlan`), State (`HousekeepingState`, `ReservationState`), and a night
audit that turns no-shows back into inventory. Clock is injected so the demo is deterministic.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class HotelError(Exception):
    """Base class for deliberate failures in the property domain."""


class SoldOutError(HotelError):
    pass


class NoRoomReadyError(HotelError):
    pass


class InvalidTransitionError(HotelError):
    pass


class HoldExpiredError(HotelError):
    pass


# ---------------------------------------------------------------------------
# Value objects and closed sets
# ---------------------------------------------------------------------------


class RoomType(Enum):
    """Ordered cheapest to grandest so an upgrade is `> requested`."""

    STANDARD = 1
    DELUXE = 2
    SUITE = 3


class HousekeepingState(Enum):
    """A room is only sellable-at-the-desk in INSPECTED; the rest are why upgrades happen."""

    INSPECTED = "inspected"
    DIRTY = "dirty"
    CLEANING = "cleaning"
    OUT_OF_ORDER = "out_of_order"


class ReservationState(Enum):
    HELD = "held"
    BOOKED = "booked"
    IN_HOUSE = "in_house"
    CHECKED_OUT = "checked_out"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class Stay:
    """Half-open [arrival, departure). The night of the departure date is not sold."""

    arrival: date
    departure: date

    def __post_init__(self) -> None:
        if self.departure <= self.arrival:
            raise ValueError("departure must be after arrival")

    @property
    def nights(self) -> int:
        return (self.departure - self.arrival).days

    def night_dates(self) -> list[date]:
        return [self.arrival + timedelta(days=offset) for offset in range(self.nights)]

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.arrival:%m-%d}..{self.departure:%m-%d} ({self.nights}n)"


@dataclass(slots=True)
class Room:
    number: str
    floor: int
    room_type: RoomType
    features: frozenset[str] = field(default_factory=frozenset)
    housekeeping: HousekeepingState = HousekeepingState.INSPECTED
    occupied_by: str | None = None

    @property
    def assignable(self) -> bool:
        return self.occupied_by is None and self.housekeeping is HousekeepingState.INSPECTED


# ---------------------------------------------------------------------------
# Inventory: counting, not rooms
# ---------------------------------------------------------------------------


class NightlyAllotment:
    """Sold-count per (room type, night), with a per-type capacity ceiling.

    This is the whole booking engine. It never knows a room number, which is what lets the
    hotel sell 40 standards while housekeeping shuffles which physical rooms those are.
    """

    __slots__ = ("_capacity", "_sold")

    def __init__(self, capacity: dict[RoomType, int]) -> None:
        self._capacity: dict[RoomType, int] = dict(capacity)
        self._sold: dict[RoomType, dict[date, int]] = defaultdict(lambda: defaultdict(int))

    def capacity(self, room_type: RoomType) -> int:
        return self._capacity.get(room_type, 0)

    def set_capacity(self, room_type: RoomType, rooms: int) -> None:
        """Taking a room out of order for a month lowers the ceiling; already-sold nights are
        allowed to stay oversold rather than silently cancelling a guest."""
        self._capacity[room_type] = rooms

    def sold(self, room_type: RoomType, night: date) -> int:
        return self._sold[room_type][night]

    def free(self, room_type: RoomType, stay: Stay) -> int:
        return min(
            (self.capacity(room_type) - self.sold(room_type, night) for night in stay.night_dates()),
            default=0,
        )

    def sell(self, room_type: RoomType, stay: Stay, rooms: int = 1) -> None:
        if self.free(room_type, stay) < rooms:
            raise SoldOutError(f"{room_type.name} sold out for {stay}")
        for night in stay.night_dates():
            self._sold[room_type][night] += rooms

    def unsell(self, room_type: RoomType, nights: Iterable[date], rooms: int = 1) -> None:
        for night in nights:
            self._sold[room_type][night] = max(0, self._sold[room_type][night] - rooms)


# ---------------------------------------------------------------------------
# Physical rooms
# ---------------------------------------------------------------------------


class RoomPool:
    """The physical inventory and its housekeeping state machine."""

    def __init__(self, rooms: Iterable[Room]) -> None:
        self._rooms: dict[str, Room] = {room.number: room for room in rooms}

    def __iter__(self):
        return iter(self._rooms.values())

    def get(self, number: str) -> Room:
        return self._rooms[number]

    def of_type(self, room_type: RoomType) -> list[Room]:
        return [room for room in self._rooms.values() if room.room_type is room_type]

    def physical_count(self, room_type: RoomType) -> int:
        return sum(
            1
            for room in self.of_type(room_type)
            if room.housekeeping is not HousekeepingState.OUT_OF_ORDER
        )

    def start_cleaning(self, number: str) -> Room:
        room = self._rooms[number]
        if room.housekeeping is not HousekeepingState.DIRTY:
            raise InvalidTransitionError(f"room {number} is {room.housekeeping.value}, not dirty")
        room.housekeeping = HousekeepingState.CLEANING
        return room

    def mark_inspected(self, number: str) -> Room:
        room = self._rooms[number]
        if room.housekeeping is HousekeepingState.OUT_OF_ORDER:
            raise InvalidTransitionError(f"room {number} is out of order")
        room.housekeeping = HousekeepingState.INSPECTED
        return room

    def take_out_of_order(self, number: str) -> Room:
        room = self._rooms[number]
        if room.occupied_by is not None:
            raise InvalidTransitionError(f"room {number} has a guest in it")
        room.housekeeping = HousekeepingState.OUT_OF_ORDER
        return room


# ---------------------------------------------------------------------------
# Extensibility seam 1: which physical room does this guest get?
# ---------------------------------------------------------------------------


class RoomAssignmentPolicy(ABC):
    """Given the assignable rooms for a reservation, pick one. Front-office preference is the
    single most-tweaked rule in a property system, so it is an interface, not an if-chain."""

    @abstractmethod
    def choose(self, candidates: Sequence[Room], reservation: Reservation) -> Room: ...


class LowestFloorFirst(RoomAssignmentPolicy):
    """Keep guests near the lobby; simple, and it clusters housekeeping routes."""

    def choose(self, candidates: Sequence[Room], reservation: Reservation) -> Room:
        return min(candidates, key=lambda room: (room.floor, room.number))


class PreferenceMatchPolicy(RoomAssignmentPolicy):
    """Maximise satisfied guest preferences, then take the least-grand room so the suites stay
    available for guests who actually paid for one."""

    def choose(self, candidates: Sequence[Room], reservation: Reservation) -> Room:
        wanted = reservation.preferences
        return max(
            candidates,
            key=lambda room: (
                len(wanted & room.features),
                -room.room_type.value,
                -room.floor,
            ),
        )


# ---------------------------------------------------------------------------
# Extensibility seam 2: rate plans
# ---------------------------------------------------------------------------


class RatePlan(ABC):
    @property
    @abstractmethod
    def code(self) -> str: ...

    @abstractmethod
    def total_cents(self, room_type: RoomType, stay: Stay) -> int: ...

    @abstractmethod
    def cancellation_fee_cents(self, total_cents: int, days_before_arrival: int) -> int: ...


class FlexibleRate(RatePlan):
    """Full price, free cancellation until the day before arrival."""

    BASE = {RoomType.STANDARD: 18_000, RoomType.DELUXE: 26_000, RoomType.SUITE: 45_000}

    @property
    def code(self) -> str:
        return "FLEX"

    def total_cents(self, room_type: RoomType, stay: Stay) -> int:
        return self.BASE[room_type] * stay.nights

    def cancellation_fee_cents(self, total_cents: int, days_before_arrival: int) -> int:
        return 0 if days_before_arrival >= 1 else round(total_cents / max(1, days_before_arrival + 1))


class AdvancePurchaseRate(RatePlan):
    """15% off, and the money is gone the moment you book."""

    def __init__(self, base: RatePlan = FlexibleRate(), discount: float = 0.15) -> None:
        self._base = base
        self._discount = discount

    @property
    def code(self) -> str:
        return "ADV"

    def total_cents(self, room_type: RoomType, stay: Stay) -> int:
        return round(self._base.total_cents(room_type, stay) * (1 - self._discount))

    def cancellation_fee_cents(self, total_cents: int, days_before_arrival: int) -> int:
        return total_cents


# ---------------------------------------------------------------------------
# Reservation
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Reservation:
    confirmation: str
    guest: str
    booked_type: RoomType
    stay: Stay
    rate_code: str
    total_cents: int
    state: ReservationState
    expires_at: float
    preferences: frozenset[str] = field(default_factory=frozenset)
    assigned_room: str | None = None
    assigned_type: RoomType | None = None
    remaining_nights: list[date] = field(default_factory=list)

    @property
    def upgraded(self) -> bool:
        return self.assigned_type is not None and self.assigned_type.value > self.booked_type.value


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class HotelService:
    """Reserve a type, assign a room at the desk, check out, run the night audit.

    Locking: `_inventory_lock` guards the allotment (every booking touches it, and it is a
    handful of dict updates), `_pool_lock` guards physical rooms and housekeeping. Booking takes
    only the first; check-in takes both, always inventory-then-pool, so the order is fixed.
    """

    def __init__(
        self,
        rooms: Iterable[Room],
        assignment: RoomAssignmentPolicy | None = None,
        default_rate: RatePlan | None = None,
        hold_ttl: float = 1_200.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._pool = RoomPool(rooms)
        self._allotment = NightlyAllotment(
            {room_type: self._pool.physical_count(room_type) for room_type in RoomType}
        )
        self._assignment = assignment or LowestFloorFirst()
        self._default_rate = default_rate or FlexibleRate()
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._reservations: dict[str, Reservation] = {}
        self._inventory_lock = threading.RLock()
        self._pool_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- availability and booking -----------------------------------------

    def availability(self, room_type: RoomType, stay: Stay) -> int:
        self._sweep_expired()
        with self._inventory_lock:
            return self._allotment.free(room_type, stay)

    def hold(
        self,
        guest: str,
        room_type: RoomType,
        stay: Stay,
        rate: RatePlan | None = None,
        preferences: Iterable[str] = (),
    ) -> Reservation:
        self._sweep_expired()
        plan = rate or self._default_rate
        with self._inventory_lock:
            self._allotment.sell(room_type, stay)
            reservation = Reservation(
                confirmation=f"CNF{next(self._ids):04d}",
                guest=guest,
                booked_type=room_type,
                stay=stay,
                rate_code=plan.code,
                total_cents=plan.total_cents(room_type, stay),
                state=ReservationState.HELD,
                expires_at=self._clock() + self._hold_ttl,
                preferences=frozenset(preferences),
                remaining_nights=stay.night_dates(),
            )
            self._reservations[reservation.confirmation] = reservation
        return reservation

    def confirm(self, confirmation: str) -> Reservation:
        self._sweep_expired()
        with self._inventory_lock:
            res = self._reservations[confirmation]
            if res.state is ReservationState.EXPIRED:
                raise HoldExpiredError(f"{confirmation} expired before deposit cleared")
            self._require(res, ReservationState.HELD)
            res.state = ReservationState.BOOKED
            return res

    def cancel(self, confirmation: str, today: date, rate: RatePlan | None = None) -> int:
        plan = rate or self._default_rate
        with self._inventory_lock:
            res = self._reservations[confirmation]
            if res.state not in (ReservationState.HELD, ReservationState.BOOKED):
                raise InvalidTransitionError(f"cannot cancel a {res.state.value} reservation")
            res.state = ReservationState.CANCELLED
            self._allotment.unsell(res.booked_type, res.remaining_nights)
            res.remaining_nights = []
            return plan.cancellation_fee_cents(res.total_cents, (res.stay.arrival - today).days)

    # -- the front desk ----------------------------------------------------

    def check_in(self, confirmation: str) -> Reservation:
        """Where types become rooms. If nothing of the booked type is inspected and vacant, walk
        up the ladder — an upgrade is cheaper than a guest standing in the lobby."""
        with self._inventory_lock:
            res = self._reservations[confirmation]
            self._require(res, ReservationState.BOOKED)
        with self._pool_lock:
            for room_type in sorted(RoomType, key=lambda rt: rt.value):
                if room_type.value < res.booked_type.value:
                    continue
                candidates = [room for room in self._pool.of_type(room_type) if room.assignable]
                if not candidates:
                    continue
                room = self._assignment.choose(candidates, res)
                room.occupied_by = res.confirmation
                res.assigned_room = room.number
                res.assigned_type = room_type
                res.state = ReservationState.IN_HOUSE
                return res
        raise NoRoomReadyError(
            f"{confirmation}: no inspected {res.booked_type.name} or better is vacant"
        )

    def check_out(self, confirmation: str) -> Room:
        with self._pool_lock:
            res = self._reservations[confirmation]
            self._require(res, ReservationState.IN_HOUSE)
            room = self._pool.get(res.assigned_room or "")
            room.occupied_by = None
            room.housekeeping = HousekeepingState.DIRTY
            res.state = ReservationState.CHECKED_OUT
            return room

    def housekeeping_cycle(self, number: str) -> Room:
        with self._pool_lock:
            self._pool.start_cleaning(number)
            return self._pool.mark_inspected(number)

    def close_room(self, number: str) -> Room:
        """Out-of-order lowers the sellable ceiling for that type going forward."""
        with self._pool_lock:
            room = self._pool.take_out_of_order(number)
            with self._inventory_lock:
                self._allotment.set_capacity(
                    room.room_type, self._pool.physical_count(room.room_type)
                )
            return room

    # -- the night audit ---------------------------------------------------

    def night_audit(self, business_date: date) -> list[Reservation]:
        """Run once at 3am: anyone booked for tonight who never showed becomes a no-show, and
        their remaining nights go back on sale. In-house guests keep their room."""
        no_shows: list[Reservation] = []
        with self._inventory_lock:
            for res in self._reservations.values():
                if res.state is ReservationState.BOOKED and res.stay.arrival <= business_date:
                    res.state = ReservationState.NO_SHOW
                    self._allotment.unsell(res.booked_type, res.remaining_nights)
                    res.remaining_nights = []
                    no_shows.append(res)
        return no_shows

    def occupancy(self, night: date) -> dict[str, str]:
        with self._inventory_lock:
            return {
                room_type.name: f"{self._allotment.sold(room_type, night)}/{self._allotment.capacity(room_type)}"
                for room_type in RoomType
            }

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _require(res: Reservation, expected: ReservationState) -> None:
        if res.state is not expected:
            raise InvalidTransitionError(
                f"{res.confirmation} is {res.state.value}, expected {expected.value}"
            )

    def _sweep_expired(self) -> list[Reservation]:
        now = self._clock()
        with self._inventory_lock:
            stale = [
                res
                for res in self._reservations.values()
                if res.state is ReservationState.HELD and res.expires_at <= now
            ]
            for res in stale:
                res.state = ReservationState.EXPIRED
                self._allotment.unsell(res.booked_type, res.remaining_nights)
                res.remaining_nights = []
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_property() -> list[Room]:
    return [
        Room("101", 1, RoomType.STANDARD, frozenset({"accessible"})),
        Room("102", 1, RoomType.STANDARD),
        Room("201", 2, RoomType.STANDARD, frozenset({"quiet"})),
        Room("301", 3, RoomType.DELUXE, frozenset({"view", "quiet"})),
        Room("401", 4, RoomType.SUITE, frozenset({"view"})),
    ]


def demo() -> None:
    fake_now = [0.0]
    hotel = HotelService(build_property(), assignment=LowestFloorFirst(),
                         hold_ttl=300.0, clock=lambda: fake_now[0])
    stay = Stay(date(2026, 3, 10), date(2026, 3, 13))
    print(f"property: 3 standard, 1 deluxe, 1 suite; stay {stay}")
    assert hotel.availability(RoomType.STANDARD, stay) == 3

    walkers = [hotel.hold(f"guest-{name}", RoomType.STANDARD, stay) for name in ("ana", "bo", "cy")]
    for res in walkers:
        hotel.confirm(res.confirmation)
    print(f"sold 3 standards: {[res.confirmation for res in walkers]}, free now {hotel.availability(RoomType.STANDARD, stay)}")
    assert hotel.availability(RoomType.STANDARD, stay) == 0

    try:
        hotel.hold("guest-di", RoomType.STANDARD, stay)
    except SoldOutError as exc:
        print(f"fourth standard refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the allotment must not oversell")

    # Shoulder nights are still sellable: the ceiling is per night, not per stay.
    shoulder = hotel.hold("guest-di", RoomType.STANDARD, Stay(date(2026, 3, 13), date(2026, 3, 15)))
    hotel.confirm(shoulder.confirmation)
    print(f"{shoulder.confirmation} booked the 13th-15th on the same rooms (departure night is free)")

    # Nobody has a room number yet — that is the point of the type/room split.
    assert all(res.assigned_room is None for res in walkers)

    hotel.close_room("102")
    print("room 102 goes out of order: physical standards now 2, allotment ceiling lowered")
    assert hotel.availability(RoomType.STANDARD, Stay(date(2026, 4, 1), date(2026, 4, 2))) == 2

    a, b, c = walkers
    hotel.check_in(a.confirmation)
    hotel.check_in(b.confirmation)
    print(f"{a.confirmation} -> room {a.assigned_room}, {b.confirmation} -> room {b.assigned_room}")
    assert (a.assigned_room, b.assigned_room) == ("101", "201")

    # Three standards were sold, only two are physically usable: the third guest gets upgraded.
    hotel.check_in(c.confirmation)
    print(f"{c.confirmation} upgraded {c.booked_type.name}->{c.assigned_type.name} into room {c.assigned_room}, still billed {c.total_cents}")
    assert c.upgraded and c.assigned_room == "301"
    assert c.total_cents == FlexibleRate().total_cents(RoomType.STANDARD, stay)

    hotel.check_out(a.confirmation)
    print(f"room 101 after checkout: {hotel._pool.get('101').housekeeping.value} (not assignable)")
    assert not hotel._pool.get("101").assignable

    vip = hotel.hold("guest-vi", RoomType.SUITE, Stay(date(2026, 3, 13), date(2026, 3, 15)))
    hotel.confirm(vip.confirmation)
    hotel.check_in(vip.confirmation)
    assert vip.assigned_room == "401"

    late = hotel.hold("guest-ed", RoomType.STANDARD, Stay(date(2026, 3, 13), date(2026, 3, 15)))
    hotel.confirm(late.confirmation)
    try:
        hotel.check_in(late.confirmation)
    except NoRoomReadyError as exc:
        print(f"check-in blocked while housekeeping catches up: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a dirty room is not a room")

    hotel.housekeeping_cycle("101")
    hotel.check_in(late.confirmation)
    print(f"after housekeeping, {late.confirmation} -> room {late.assigned_room}")
    assert late.assigned_room == "101"

    # Preferences change the answer without changing the front desk code.
    picky = HotelService(build_property(), assignment=PreferenceMatchPolicy(),
                         clock=lambda: fake_now[0])
    quiet = picky.hold("guest-fi", RoomType.STANDARD, stay, preferences={"quiet"})
    picky.confirm(quiet.confirmation)
    picky.check_in(quiet.confirmation)
    print(f"PreferenceMatchPolicy sent the quiet-room request to {quiet.assigned_room} (LowestFloorFirst said 101)")
    assert quiet.assigned_room == "201"

    # Night audit: guest-di never arrived, so their nights go back on sale.
    print(f"occupancy on 03-13 before audit: {hotel.occupancy(date(2026, 3, 13))}")
    no_shows = hotel.night_audit(date(2026, 3, 13))
    print(f"night audit marked {[res.confirmation for res in no_shows]} as no-show")
    assert [res.confirmation for res in no_shows] == [shoulder.confirmation]
    print(f"occupancy on 03-13 after audit:  {hotel.occupancy(date(2026, 3, 13))}")

    # Rate plans differ in price and in what cancelling costs.
    flex, adv = FlexibleRate(), AdvancePurchaseRate()
    flex_total = flex.total_cents(RoomType.DELUXE, stay)
    adv_total = adv.total_cents(RoomType.DELUXE, stay)
    print(f"deluxe 3 nights: FLEX {flex_total} cents, ADV {adv_total} cents")
    assert adv_total < flex_total
    saver = hotel.hold("guest-gu", RoomType.DELUXE, Stay(date(2026, 5, 1), date(2026, 5, 4)), rate=adv)
    hotel.confirm(saver.confirmation)
    fee = hotel.cancel(saver.confirmation, today=date(2026, 4, 1), rate=adv)
    print(f"cancelling the advance-purchase booking 30 days out still costs {fee} cents")
    assert fee == saver.total_cents

    fake_now[0] += 301.0
    unpaid = hotel.hold("guest-hu", RoomType.SUITE, Stay(date(2026, 6, 1), date(2026, 6, 3)))
    fake_now[0] += 301.0
    expired = hotel._sweep_expired()
    print(f"TTL sweep returned {[res.confirmation for res in expired]} to inventory")
    assert expired == [unpaid] and hotel.availability(RoomType.SUITE, unpaid.stay) == 1
    print("all invariants held")


if __name__ == "__main__":
    demo()
