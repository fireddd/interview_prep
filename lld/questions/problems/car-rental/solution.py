"""
Car Rental — a multi-branch fleet where a one-way rental physically moves a car between branches.

Central abstraction: `InventoryTimeline`, a signed event log per (branch, vehicle class). Renting
subtracts a car from the origin from pickup time *onwards* and adds it back at the destination
after a turnaround buffer, so availability is "min balance over the suffix", not "count today".
Patterns: Strategy (`RateCard`, `UpgradePolicy`), Value Object (`RentalWindow`), ordered two-phase
locking across the origin and destination timelines, and a hold -> confirm -> pickup -> return
state machine with an injectable clock.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Callable

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class RentalError(Exception):
    """Base class for deliberate failures in the rental domain."""


class NoVehicleAvailableError(RentalError):
    pass


class UnknownBranchError(RentalError):
    pass


class InvalidTransitionError(RentalError):
    pass


class HoldExpiredError(RentalError):
    pass


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


class VehicleClass(Enum):
    """Ordered from cheapest to roomiest; the order is what makes upgrades expressible."""

    ECONOMY = 1
    SEDAN = 2
    SUV = 3
    VAN = 4

    def __lt__(self, other: VehicleClass) -> bool:
        return self.value < other.value


@dataclass(frozen=True, slots=True)
class RentalWindow:
    """Half-open [pickup, dropoff). Billed days round up: 25 hours is two days."""

    pickup_at: datetime
    dropoff_at: datetime

    def __post_init__(self) -> None:
        if self.dropoff_at <= self.pickup_at:
            raise ValueError("dropoff must be after pickup")

    @property
    def hours(self) -> float:
        return (self.dropoff_at - self.pickup_at).total_seconds() / 3600.0

    @property
    def billable_days(self) -> int:
        return max(1, -(-int(self.hours * 60) // (24 * 60)))

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.pickup_at:%m-%d %H:%M}->{self.dropoff_at:%m-%d %H:%M}"


class ReservationState(Enum):
    HELD = "held"
    CONFIRMED = "confirmed"
    PICKED_UP = "picked_up"
    RETURNED = "returned"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(slots=True)
class Branch:
    code: str
    city: str
    one_way_partners: frozenset[str] = field(default_factory=frozenset)

    def accepts_return_from(self, origin: Branch) -> bool:
        return origin.code == self.code or self.code in origin.one_way_partners


# ---------------------------------------------------------------------------
# The inventory core
# ---------------------------------------------------------------------------


class InventoryTimeline:
    """Signed deltas over time for one (branch, class) bucket.

    A rental is not "one day of a car" — it is a permanent -1 at the origin from the pickup
    instant, matched by a +1 at whichever branch the car is dropped at. So feasibility is
    `min(balance(t) for t >= pickup) >= 1`, which is why this class exposes `min_balance_from`
    rather than a point-in-time count.
    """

    __slots__ = ("baseline", "_stamps", "_deltas")

    def __init__(self, baseline: int) -> None:
        self.baseline = baseline
        self._stamps: list[datetime] = []
        self._deltas: list[int] = []

    def balance_at(self, when: datetime) -> int:
        idx = bisect_right(self._stamps, when)
        return self.baseline + sum(self._deltas[:idx])

    def min_balance_from(self, when: datetime) -> int:
        """Worst-case stock at this branch at any point from `when` to the planning horizon."""
        running = self.balance_at(when)
        worst = running
        for stamp, delta in zip(self._stamps, self._deltas):
            if stamp > when:
                running += delta
                worst = min(worst, running)
        return worst

    def apply(self, when: datetime, delta: int) -> None:
        idx = bisect_right(self._stamps, when)
        self._stamps.insert(idx, when)
        self._deltas.insert(idx, delta)

    def revert(self, when: datetime, delta: int) -> None:
        for idx, (stamp, existing) in enumerate(zip(self._stamps, self._deltas)):
            if stamp == when and existing == delta:
                del self._stamps[idx], self._deltas[idx]
                return
        raise KeyError(f"no {delta:+d} event at {when}")


# ---------------------------------------------------------------------------
# Extensibility seam 1: pricing
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Quote:
    base_cents: int
    one_way_fee_cents: int

    @property
    def total_cents(self) -> int:
        return self.base_cents + self.one_way_fee_cents


class RateCard(ABC):
    """How a window plus a class becomes money. Rates are repriced far more often than the
    fleet model changes, so they live behind an interface."""

    @abstractmethod
    def base_cents(self, klass: VehicleClass, window: RentalWindow) -> int: ...

    @abstractmethod
    def one_way_fee_cents(self, origin: Branch, destination: Branch, klass: VehicleClass) -> int: ...


class DailyRateCard(RateCard):
    """Per-day pricing with a flat repositioning fee on one-way returns."""

    def __init__(self, per_day_cents: dict[VehicleClass, int], one_way_cents: int = 9_900) -> None:
        self._per_day = per_day_cents
        self._one_way = one_way_cents

    def base_cents(self, klass: VehicleClass, window: RentalWindow) -> int:
        return self._per_day[klass] * window.billable_days

    def one_way_fee_cents(self, origin: Branch, destination: Branch, klass: VehicleClass) -> int:
        return 0 if origin.code == destination.code else self._one_way


class WeeklyTaperRateCard(RateCard):
    """Daily rate that tapers after six days, and a one-way fee scaled by vehicle class
    because repositioning a van costs more than repositioning a hatchback."""

    def __init__(self, per_day_cents: dict[VehicleClass, int], one_way_base_cents: int = 6_000) -> None:
        self._per_day = per_day_cents
        self._one_way_base = one_way_base_cents

    def base_cents(self, klass: VehicleClass, window: RentalWindow) -> int:
        rate = self._per_day[klass]
        days = window.billable_days
        cheap_days = max(0, days - 6)
        return rate * (days - cheap_days) + round(rate * 0.7) * cheap_days

    def one_way_fee_cents(self, origin: Branch, destination: Branch, klass: VehicleClass) -> int:
        return 0 if origin.code == destination.code else self._one_way_base * klass.value


# ---------------------------------------------------------------------------
# Extensibility seam 2: what to do when the requested class is sold out
# ---------------------------------------------------------------------------


class UpgradePolicy(ABC):
    @abstractmethod
    def candidates(self, requested: VehicleClass) -> list[VehicleClass]: ...


class ExactClassOnly(UpgradePolicy):
    def candidates(self, requested: VehicleClass) -> list[VehicleClass]:
        return [requested]


class FreeUpgradeLadder(UpgradePolicy):
    """Walk up the class ladder, charging the customer the class they asked for."""

    def candidates(self, requested: VehicleClass) -> list[VehicleClass]:
        return [klass for klass in sorted(VehicleClass, key=lambda k: k.value) if klass.value >= requested.value]


# ---------------------------------------------------------------------------
# Reservation
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Reservation:
    reservation_id: str
    customer_id: str
    origin: str
    destination: str
    requested_class: VehicleClass
    assigned_class: VehicleClass
    window: RentalWindow
    quote: Quote
    state: ReservationState
    expires_at: float
    return_credit_at: datetime

    @property
    def upgraded(self) -> bool:
        return self.assigned_class is not self.requested_class


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class RentalService:
    """Search, hold, confirm, pick up, return.

    Locking: one lock per (branch, class) bucket. A one-way rental touches two buckets, so
    `_locked_pair` always acquires them in sorted key order — that fixed order is the only thing
    standing between this design and a deadlock when SFO->LAX and LAX->SFO book concurrently.
    """

    def __init__(
        self,
        rate_card: RateCard,
        upgrade_policy: UpgradePolicy | None = None,
        turnaround: timedelta = timedelta(hours=2),
        hold_ttl: float = 900.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._rates = rate_card
        self._upgrades = upgrade_policy or ExactClassOnly()
        self._turnaround = turnaround
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._branches: dict[str, Branch] = {}
        self._timelines: dict[tuple[str, VehicleClass], InventoryTimeline] = {}
        self._locks: dict[tuple[str, VehicleClass], threading.Lock] = {}
        self._reservations: dict[str, Reservation] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- fleet setup -------------------------------------------------------

    def open_branch(self, branch: Branch, fleet: dict[VehicleClass, int]) -> Branch:
        with self._registry_lock:
            self._branches[branch.code] = branch
            for klass, count in fleet.items():
                key = (branch.code, klass)
                self._timelines[key] = InventoryTimeline(count)
                self._locks[key] = threading.Lock()
        return branch

    def stock(self, branch_code: str, klass: VehicleClass, when: datetime) -> int:
        return self._timeline(branch_code, klass).balance_at(when)

    # -- search ------------------------------------------------------------

    def availability(
        self, origin: str, klass: VehicleClass, window: RentalWindow
    ) -> int:
        """Cars of this class that can leave `origin` at pickup without stranding a later
        confirmed rental from the same branch."""
        self._sweep_expired()
        key = (origin, klass)
        with self._locks[key]:
            return max(0, self._timelines[key].min_balance_from(window.pickup_at))

    def quote(self, origin: str, destination: str, klass: VehicleClass, window: RentalWindow) -> Quote:
        src, dst = self._branch(origin), self._branch(destination)
        return Quote(
            base_cents=self._rates.base_cents(klass, window),
            one_way_fee_cents=self._rates.one_way_fee_cents(src, dst, klass),
        )

    # -- lifecycle ---------------------------------------------------------

    def hold(
        self,
        customer_id: str,
        origin: str,
        destination: str,
        klass: VehicleClass,
        window: RentalWindow,
    ) -> Reservation:
        src, dst = self._branch(origin), self._branch(destination)
        if not dst.accepts_return_from(src):
            raise RentalError(f"{src.code} does not permit one-way returns to {dst.code}")
        self._sweep_expired()
        credit_at = window.dropoff_at + self._turnaround
        for candidate in self._upgrades.candidates(klass):
            if (origin, candidate) not in self._timelines:
                continue
            if self._try_move(origin, destination, candidate, window.pickup_at, credit_at):
                reservation = Reservation(
                    reservation_id=f"rr-{next(self._ids):04d}",
                    customer_id=customer_id,
                    origin=origin,
                    destination=destination,
                    requested_class=klass,
                    assigned_class=candidate,
                    window=window,
                    quote=self.quote(origin, destination, klass, window),
                    state=ReservationState.HELD,
                    expires_at=self._clock() + self._hold_ttl,
                    return_credit_at=credit_at,
                )
                with self._registry_lock:
                    self._reservations[reservation.reservation_id] = reservation
                return reservation
        raise NoVehicleAvailableError(
            f"no {klass.name} (or permitted upgrade) at {origin} for {window}"
        )

    def confirm(self, reservation_id: str) -> Reservation:
        self._sweep_expired()
        with self._registry_lock:
            res = self._reservations[reservation_id]
            if res.state is ReservationState.EXPIRED:
                raise HoldExpiredError(f"{reservation_id} expired before payment settled")
            self._require_state(res, ReservationState.HELD)
            res.state = ReservationState.CONFIRMED
            return res

    def pick_up(self, reservation_id: str) -> Reservation:
        with self._registry_lock:
            res = self._reservations[reservation_id]
            self._require_state(res, ReservationState.CONFIRMED)
            res.state = ReservationState.PICKED_UP
            return res

    def drop_off(self, reservation_id: str, actual_return: datetime) -> Reservation:
        """Returns re-credit the destination. An early return moves the +1 earlier, which can
        unblock a rental that was previously rejected; a late return moves it later."""
        with self._registry_lock:
            res = self._reservations[reservation_id]
            self._require_state(res, ReservationState.PICKED_UP)
            new_credit = actual_return + self._turnaround
            key = (res.destination, res.assigned_class)
            with self._locks[key]:
                self._timelines[key].revert(res.return_credit_at, +1)
                self._timelines[key].apply(new_credit, +1)
            res.return_credit_at = new_credit
            res.state = ReservationState.RETURNED
            return res

    def cancel(self, reservation_id: str) -> Reservation:
        with self._registry_lock:
            res = self._reservations[reservation_id]
            if res.state not in (ReservationState.HELD, ReservationState.CONFIRMED):
                raise InvalidTransitionError(f"cannot cancel a {res.state.value} reservation")
            res.state = ReservationState.CANCELLED
        self._undo_move(res)
        return res

    # -- internals ---------------------------------------------------------

    def _branch(self, code: str) -> Branch:
        try:
            return self._branches[code]
        except KeyError as exc:
            raise UnknownBranchError(code) from exc

    def _timeline(self, branch_code: str, klass: VehicleClass) -> InventoryTimeline:
        try:
            return self._timelines[(branch_code, klass)]
        except KeyError as exc:
            raise UnknownBranchError(f"{branch_code}/{klass.name}") from exc

    def _locked_pair(self, origin_key, destination_key) -> list[threading.Lock]:
        keys = sorted({origin_key, destination_key}, key=lambda k: (k[0], k[1].value))
        locks = []
        for code, klass in keys:
            try:
                locks.append(self._locks[(code, klass)])
            except KeyError as exc:
                # A one-way rental to a branch that stocks no vehicles of this class. The
                # caller asked about branches, so they get the branch error every other lookup
                # raises — not a bare KeyError carrying an internal bucket tuple.
                raise UnknownBranchError(f"{code}/{klass.name}") from exc
        return locks

    def _try_move(
        self,
        origin: str,
        destination: str,
        klass: VehicleClass,
        pickup_at: datetime,
        credit_at: datetime,
    ) -> bool:
        out_key, in_key = (origin, klass), (destination, klass)
        locks = self._locked_pair(out_key, in_key)
        for lock in locks:
            lock.acquire()
        try:
            if self._timelines[out_key].min_balance_from(pickup_at) < 1:
                return False
            self._timelines[out_key].apply(pickup_at, -1)
            self._timelines.setdefault(in_key, InventoryTimeline(0)).apply(credit_at, +1)
            return True
        finally:
            for lock in reversed(locks):
                lock.release()

    def _undo_move(self, res: Reservation) -> None:
        out_key = (res.origin, res.assigned_class)
        in_key = (res.destination, res.assigned_class)
        locks = self._locked_pair(out_key, in_key)
        for lock in locks:
            lock.acquire()
        try:
            self._timelines[out_key].revert(res.window.pickup_at, -1)
            self._timelines[in_key].revert(res.return_credit_at, +1)
        finally:
            for lock in reversed(locks):
                lock.release()

    @staticmethod
    def _require_state(res: Reservation, expected: ReservationState) -> None:
        if res.state is not expected:
            raise InvalidTransitionError(
                f"{res.reservation_id} is {res.state.value}, expected {expected.value}"
            )

    def _sweep_expired(self) -> list[Reservation]:
        now = self._clock()
        with self._registry_lock:
            stale = [
                res
                for res in self._reservations.values()
                if res.state is ReservationState.HELD and res.expires_at <= now
            ]
            for res in stale:
                res.state = ReservationState.EXPIRED
        for res in stale:
            self._undo_move(res)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    fake_now = [500.0]
    rates = DailyRateCard(
        {VehicleClass.ECONOMY: 4_500, VehicleClass.SEDAN: 6_000,
         VehicleClass.SUV: 9_000, VehicleClass.VAN: 12_000}
    )
    service = RentalService(
        rate_card=rates,
        upgrade_policy=FreeUpgradeLadder(),
        hold_ttl=600.0,
        clock=lambda: fake_now[0],
    )
    service.open_branch(
        Branch("SFO", "San Francisco", frozenset({"LAX", "SJC"})),
        {VehicleClass.ECONOMY: 2, VehicleClass.SUV: 1, VehicleClass.VAN: 0},
    )
    service.open_branch(
        Branch("LAX", "Los Angeles", frozenset({"SFO"})),
        {VehicleClass.ECONOMY: 0, VehicleClass.SUV: 1, VehicleClass.VAN: 1},
    )
    service.open_branch(Branch("SJC", "San Jose"), {VehicleClass.ECONOMY: 1})

    day = lambda d, h: datetime(2026, 4, d, h, 0)  # noqa: E731 - terse demo helper
    trip = RentalWindow(day(10, 9), day(12, 17))  # 2 days 8 hours -> 3 billable days

    print(f"SFO economy stock at pickup: {service.stock('SFO', VehicleClass.ECONOMY, trip.pickup_at)}")
    print(f"LAX economy stock at pickup: {service.stock('LAX', VehicleClass.ECONOMY, trip.pickup_at)}")

    one_way = service.hold("cust-ana", "SFO", "LAX", VehicleClass.ECONOMY, trip)
    service.confirm(one_way.reservation_id)
    print(
        f"{one_way.reservation_id}: SFO->LAX {trip} {one_way.assigned_class.name} "
        f"base={one_way.quote.base_cents} one-way fee={one_way.quote.one_way_fee_cents}"
    )
    assert one_way.quote.base_cents == 13_500 and one_way.quote.one_way_fee_cents == 9_900

    # The car is gone from SFO from pickup onwards, and shows up at LAX after turnaround.
    assert service.stock("SFO", VehicleClass.ECONOMY, trip.pickup_at) == 1
    assert service.stock("LAX", VehicleClass.ECONOMY, trip.dropoff_at) == 0
    after_turnaround = service.stock("LAX", VehicleClass.ECONOMY, day(12, 20))
    print(f"LAX economy stock after the 2h turnaround: {after_turnaround}")
    assert after_turnaround == 1

    # A rental that only exists because someone else drove the car south.
    onward = service.hold("cust-bo", "LAX", "LAX", VehicleClass.ECONOMY, RentalWindow(day(13, 8), day(14, 8)))
    print(f"{onward.reservation_id}: LAX economy booked on inventory delivered by {one_way.reservation_id}")
    assert onward.assigned_class is VehicleClass.ECONOMY
    service.confirm(onward.reservation_id)

    # Suffix-minimum, not point-in-time count: taking the last SFO economy on the 9th would
    # strand a rental that leaves on the 10th, so it is refused even though today looks fine.
    long_haul = RentalWindow(day(9, 8), day(20, 8))
    print(f"SFO economy availability for a long haul from 04-09: {service.availability('SFO', VehicleClass.ECONOMY, long_haul)}")
    second = service.hold("cust-cy", "SFO", "SJC", VehicleClass.ECONOMY, long_haul)
    service.confirm(second.reservation_id)
    print(f"{second.reservation_id} took the last SFO economy ({second.assigned_class.name})")
    same_day = RentalWindow(day(9, 9), day(9, 18))
    print(
        "SFO economy on 04-09 looks free today but availability="
        f"{service.availability('SFO', VehicleClass.ECONOMY, same_day)} "
        f"(stock today={service.stock('SFO', VehicleClass.ECONOMY, day(9, 9))})"
    )
    assert service.stock("SFO", VehicleClass.ECONOMY, day(9, 9)) == 1
    assert service.availability("SFO", VehicleClass.ECONOMY, same_day) == 0

    # Upgrade ladder: economy is stranded at SFO, so the customer gets an SUV at the economy price.
    upgraded = service.hold("cust-di", "SFO", "SFO", VehicleClass.ECONOMY, same_day)
    print(
        f"{upgraded.reservation_id} upgraded {upgraded.requested_class.name}->"
        f"{upgraded.assigned_class.name}, still billed {upgraded.quote.total_cents} cents"
    )
    assert upgraded.upgraded and upgraded.quote.base_cents == 4_500

    try:
        service.hold("cust-ev", "SFO", "SFO", VehicleClass.ECONOMY, same_day)
    except NoVehicleAvailableError as exc:
        print(f"branch now empty at every class, request refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("SFO has nothing left to rent on 04-09")

    strict = RentalService(rate_card=rates, upgrade_policy=ExactClassOnly(), clock=lambda: fake_now[0])
    strict.open_branch(Branch("BOS", "Boston"), {VehicleClass.ECONOMY: 0, VehicleClass.SUV: 3})
    try:
        strict.hold("cust-ed", "BOS", "BOS", VehicleClass.ECONOMY, trip)
    except NoVehicleAvailableError as exc:
        print(f"ExactClassOnly refuses the same request an upgrade ladder would satisfy: {exc}")

    # An early return re-credits the destination sooner and unblocks a tighter booking.
    service.pick_up(one_way.reservation_id)
    service.drop_off(one_way.reservation_id, day(12, 9))
    print(f"early return moved the LAX credit to {one_way.return_credit_at:%m-%d %H:%M}")
    assert service.stock("LAX", VehicleClass.ECONOMY, day(12, 12)) == 1

    # A hold nobody pays for goes back on the lot.
    fake_now[0] += 601.0
    expired = service._sweep_expired()
    print(f"TTL sweep expired {[res.reservation_id for res in expired]}")
    assert [res.reservation_id for res in expired] == [upgraded.reservation_id]
    assert service.stock("SFO", VehicleClass.SUV, day(9, 12)) == 1

    service.cancel(second.reservation_id)
    print(f"cancelled {second.reservation_id}; SFO economy back to {service.availability('SFO', VehicleClass.ECONOMY, long_haul)}")
    assert service.availability("SFO", VehicleClass.ECONOMY, long_haul) == 1
    try:
        service.cancel(second.reservation_id)
    except InvalidTransitionError as exc:
        print(f"double cancel rejected: {exc}")

    try:
        service.hold("cust-fi", "SJC", "LAX", VehicleClass.ECONOMY, trip)
    except RentalError as exc:
        print(f"unsupported one-way lane rejected: {exc}")

    taper = WeeklyTaperRateCard({VehicleClass.ECONOMY: 4_500, VehicleClass.SEDAN: 6_000,
                                 VehicleClass.SUV: 9_000, VehicleClass.VAN: 12_000})
    ten_days = RentalWindow(day(1, 9), day(11, 9))
    print(
        f"10-day economy: flat={rates.base_cents(VehicleClass.ECONOMY, ten_days)} cents, "
        f"tapered={taper.base_cents(VehicleClass.ECONOMY, ten_days)} cents"
    )
    assert taper.base_cents(VehicleClass.ECONOMY, ten_days) < rates.base_cents(VehicleClass.ECONOMY, ten_days)
    print("all invariants held")


if __name__ == "__main__":
    demo()
