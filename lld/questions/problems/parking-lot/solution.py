"""Parking Lot — multi-level spot allocation, ticketing, and pluggable pricing.

Central abstraction: `ParkingLot` owns a list of `Level`s, each of which keeps a free-spot index
(a heap per spot class, keyed by walking distance) so allocation is O(log n) rather than a scan.
A `Vehicle` is fitted to the smallest `SpotSize` that accepts it; a `Ticket` records the holding
and is closed in two phases (checkout, then exit) the way a real barrier works.

Patterns: Strategy (`AllocationStrategy` picks where to park, `FeeStrategy` prices the stay),
Facade (`ParkingLot` is the only class the gate software talks to), Value Object (`Ticket`,
`Receipt`, `Money`), injected clock so the demo is deterministic and instant.
"""

from __future__ import annotations

import heapq
import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors — specific enough that a caller can branch on them
# ---------------------------------------------------------------------------


class ParkingError(Exception):
    """Base class for every failure this lot can produce."""


class LotFullError(ParkingError):
    """No spot in the lot can accept this vehicle."""


class DuplicateVehicleError(ParkingError):
    """A plate that is already parked tried to enter again."""


class UnknownTicketError(ParkingError):
    """The ticket id is not one we issued, or it has already been closed."""


class UnpaidTicketError(ParkingError):
    """The barrier was asked to open for a ticket that has not been paid."""


# ---------------------------------------------------------------------------
# Domain vocabulary
# ---------------------------------------------------------------------------


class VehicleType(Enum):
    """Closed set of things that can enter. The rank is what drives spot fitting."""

    MOTORCYCLE = ("motorcycle", 0)
    CAR = ("car", 1)
    VAN = ("van", 2)

    def __init__(self, label: str, rank: int) -> None:
        self.label = label
        self.rank = rank


class SpotSize(Enum):
    """Physical spot classes, ordered by what they can swallow."""

    SMALL = ("small", 0)
    COMPACT = ("compact", 1)
    LARGE = ("large", 2)

    def __init__(self, label: str, rank: int) -> None:
        self.label = label
        self.rank = rank

    def accepts(self, vehicle_type: VehicleType) -> bool:
        """A spot fits anything its own rank or smaller. A van never fits a compact bay."""
        return vehicle_type.rank <= self.rank


class TicketStatus(Enum):
    ACTIVE = "active"      # parked, meter running
    PAID = "paid"          # fee settled, barrier will open
    CLOSED = "closed"      # vehicle left, spot returned to the index


@dataclass(frozen=True, slots=True)
class Vehicle:
    """Value object. `needs_charging` is a request, not a property of the metal."""

    plate: str
    kind: VehicleType
    needs_charging: bool = False


@dataclass(frozen=True, slots=True)
class Money:
    """Integer cents. Never price anything in floats — 0.1 + 0.2 is not 0.3."""

    cents: int

    def __add__(self, other: Money) -> Money:
        return Money(self.cents + other.cents)

    def __str__(self) -> str:
        return f"${self.cents / 100:.2f}"


ZERO = Money(0)


@dataclass(slots=True)
class ParkingSpot:
    """One bay. `distance` is metres from the lift, and is what makes allocation a heap."""

    spot_id: str
    level_index: int
    size: SpotSize
    distance: int
    has_charger: bool = False
    occupied_by: str | None = None   # plate, for reconciliation against a camera sweep

    @property
    def is_free(self) -> bool:
        return self.occupied_by is None

    def key(self) -> tuple[SpotSize, bool]:
        """The bucket this spot lives in inside a level's free index."""
        return (self.size, self.has_charger)


# ---------------------------------------------------------------------------
# Level — the free-spot index that keeps allocation off the linear scan
# ---------------------------------------------------------------------------


class Level:
    """One floor, with a heap of free spots per (size, charger) bucket.

    The naive lot scans every spot on every arrival, which is O(spots) with a terrible constant
    on a Saturday afternoon. Here each bucket is a min-heap on walking distance, so picking the
    nearest fitting bay is O(log n) and freeing one is O(log n). A spot is pushed exactly once
    per release, so there are no stale heap entries to filter.

    Not thread-safe on its own: `ParkingLot` holds the lock across select-and-reserve.
    """

    def __init__(self, index: int, spots: Iterable[ParkingSpot]) -> None:
        self.index = index
        self._spots: dict[str, ParkingSpot] = {}
        self._free: dict[tuple[SpotSize, bool], list[tuple[int, str]]] = defaultdict(list)
        for spot in spots:
            self._spots[spot.spot_id] = spot
            heapq.heappush(self._free[spot.key()], (spot.distance, spot.spot_id))

    # -- introspection ------------------------------------------------------
    @property
    def capacity(self) -> int:
        return len(self._spots)

    @property
    def free_count(self) -> int:
        return sum(len(bucket) for bucket in self._free.values())

    def availability(self) -> dict[SpotSize, int]:
        counts: dict[SpotSize, int] = {size: 0 for size in SpotSize}
        for (size, _charger), bucket in self._free.items():
            counts[size] += len(bucket)
        return counts

    def _buckets_for(self, vehicle: Vehicle) -> list[tuple[SpotSize, bool]]:
        """Candidate buckets, best fit first.

        Two preferences encoded here, in priority order: take the smallest spot that fits (so a
        motorcycle does not burn a van bay), and among equal sizes prefer a bay without a charger
        (so chargers stay available for cars that actually asked for one).
        """
        sizes = [size for size in SpotSize if size.accepts(vehicle.kind)]
        sizes.sort(key=lambda s: s.rank)
        chargers = [True] if vehicle.needs_charging else [False, True]
        return [(size, charger) for size in sizes for charger in chargers]

    def can_fit(self, vehicle: Vehicle) -> bool:
        return any(self._free[key] for key in self._buckets_for(vehicle))

    def reserve(self, vehicle: Vehicle) -> ParkingSpot | None:
        """Pop the best fitting, nearest free spot, or None if this level cannot take it."""
        for key in self._buckets_for(vehicle):
            bucket = self._free[key]
            if bucket:
                _distance, spot_id = heapq.heappop(bucket)
                spot = self._spots[spot_id]
                spot.occupied_by = vehicle.plate
                return spot
        return None

    def release(self, spot: ParkingSpot) -> None:
        if spot.is_free:  # defensive: releasing twice would corrupt the index with a duplicate
            raise ParkingError(f"spot {spot.spot_id} is already free")
        spot.occupied_by = None
        heapq.heappush(self._free[spot.key()], (spot.distance, spot.spot_id))


# ---------------------------------------------------------------------------
# Strategy seam 1 — where to park
# ---------------------------------------------------------------------------


class AllocationStrategy(ABC):
    """Chooses the level. The level itself chooses the bay (best fit, then nearest).

    Called with the lot's lock held, so implementations may reserve directly.
    """

    @abstractmethod
    def allocate(self, levels: Sequence[Level], vehicle: Vehicle) -> ParkingSpot | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NearestFirstAllocation(AllocationStrategy):
    """Fill the ground floor before sending anyone upstairs. What drivers want."""

    def allocate(self, levels: Sequence[Level], vehicle: Vehicle) -> ParkingSpot | None:
        for level in levels:
            spot = level.reserve(vehicle)
            if spot is not None:
                return spot
        return None


class LeastOccupiedLevelAllocation(AllocationStrategy):
    """Spread arrivals across floors so no single ramp queues up.

    Worse for the driver, better for throughput at peak — which is exactly the sort of policy
    that gets swapped by time of day, and the reason it is an interface rather than an if.
    """

    def allocate(self, levels: Sequence[Level], vehicle: Vehicle) -> ParkingSpot | None:
        candidates = [lv for lv in levels if lv.can_fit(vehicle)]
        if not candidates:
            return None
        # Ties broken by level index so the choice is deterministic.
        best = min(candidates, key=lambda lv: (-lv.free_count, lv.index))
        return best.reserve(vehicle)


# ---------------------------------------------------------------------------
# Strategy seam 2 — what to charge
# ---------------------------------------------------------------------------


class FeeStrategy(ABC):
    """Prices a completed stay. Pure function of (vehicle, duration) — no clock inside."""

    @abstractmethod
    def compute(self, vehicle: Vehicle, seconds: float) -> Money: ...

    @property
    def name(self) -> str:
        return type(self).__name__

    @staticmethod
    def _hours(seconds: float) -> int:
        """Part hours are charged as whole hours, which is how every real lot works."""
        return max(1, -(-int(seconds) // 3600))


class HourlyRate(FeeStrategy):
    """Flat per-hour rate with a per-vehicle-type multiplier, a grace period and a daily cap."""

    def __init__(
        self,
        cents_per_hour: dict[VehicleType, int],
        grace_seconds: int = 900,
        daily_cap_cents: int | None = None,
    ) -> None:
        self._rates = dict(cents_per_hour)
        self._grace = grace_seconds
        self._cap = daily_cap_cents

    def compute(self, vehicle: Vehicle, seconds: float) -> Money:
        if seconds <= self._grace:  # 15 minutes to drop someone off, free
            return ZERO
        hours = self._hours(seconds)
        total = self._rates[vehicle.kind] * hours
        if self._cap is not None:
            days = max(1, -(-int(seconds) // 86400))
            total = min(total, self._cap * days)
        return Money(total)


class FlatRate(FeeStrategy):
    """One price per entry regardless of duration. Airports, events, valet."""

    def __init__(self, cents: int) -> None:
        self._cents = cents

    def compute(self, vehicle: Vehicle, seconds: float) -> Money:
        return Money(self._cents)


class TieredRate(FeeStrategy):
    """Bands of (hours, cents per hour), the last one repeating forever.

    Malls price the first hour cheap to pull people in and the fifth hour dear to push them out.
    Expressing that as data rather than an if-chain is the whole point of the interface.
    """

    def __init__(self, bands: Sequence[tuple[int, int]], daily_cap_cents: int | None = None) -> None:
        if not bands:
            raise ValueError("at least one band is required")
        self._bands = list(bands)
        self._cap = daily_cap_cents

    def compute(self, vehicle: Vehicle, seconds: float) -> Money:
        remaining = self._hours(seconds)
        total = 0
        for width, rate in self._bands:
            billed = min(remaining, width)
            total += billed * rate
            remaining -= billed
            if remaining == 0:
                break
        if remaining:  # past the last band: it repeats
            total += remaining * self._bands[-1][1]
        if self._cap is not None:
            days = max(1, -(-int(seconds) // 86400))
            total = min(total, self._cap * days)
        return Money(total)


# ---------------------------------------------------------------------------
# Ticketing
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Ticket:
    """The holding. Mutable only in `status` and `paid`; everything else is set at entry."""

    ticket_id: str
    vehicle: Vehicle
    spot_id: str
    level_index: int
    issued_at: float
    status: TicketStatus = TicketStatus.ACTIVE
    paid: Money = ZERO


@dataclass(frozen=True, slots=True)
class Receipt:
    """What checkout produced: the amount, the arithmetic behind it, and who computed it."""

    ticket_id: str
    plate: str
    seconds: float
    amount: Money
    priced_by: str

    @property
    def hours(self) -> float:
        return self.seconds / 3600


@dataclass(slots=True)
class LotStats:
    """Counters worth having when someone asks why the lot 'feels' full."""

    admitted: int = 0
    rejected_full: int = 0
    revenue_cents: int = 0
    abandoned_reclaimed: int = 0


# ---------------------------------------------------------------------------
# The lot itself
# ---------------------------------------------------------------------------


class ParkingLot:
    """Facade over levels, tickets and pricing. The gate software calls only this.

    Concurrency: entry gates run in parallel and two arrivals must never be handed the same bay.
    One `RLock` covers the whole select-reserve-issue sequence and the whole
    lookup-price-release sequence, because those are the only two critical sections and they are
    microseconds long. Per-level locks would allow more parallelism but buy nothing at the scale
    of a car park — the contention here is measured in arrivals per minute, not per microsecond.
    """

    def __init__(
        self,
        levels: Sequence[Level],
        fee_strategy: FeeStrategy,
        allocation: AllocationStrategy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not levels:
            raise ValueError("a lot needs at least one level")
        self._levels = list(levels)
        self._fees = fee_strategy
        self._allocation = allocation or NearestFirstAllocation()
        self._clock = clock
        self._lock = threading.RLock()
        self._tickets: dict[str, Ticket] = {}
        self._by_plate: dict[str, str] = {}          # plate -> ticket id, blocks double entry
        self._spots: dict[str, tuple[Level, ParkingSpot]] = {
            spot_id: (level, spot)
            for level in self._levels
            for spot_id, spot in level._spots.items()
        }
        self._ids = itertools.count(1)
        self.stats = LotStats()

    # -- entry --------------------------------------------------------------
    def park(self, vehicle: Vehicle) -> Ticket:
        """Admit a vehicle, or raise. The whole check-and-take is one critical section."""
        with self._lock:
            if vehicle.plate in self._by_plate:
                raise DuplicateVehicleError(f"{vehicle.plate} is already inside")
            spot = self._allocation.allocate(self._levels, vehicle)
            if spot is None:
                self.stats.rejected_full += 1
                what = "charging bay" if vehicle.needs_charging else f"{vehicle.kind.label} bay"
                raise LotFullError(f"no free {what} for {vehicle.plate}")
            ticket = Ticket(
                ticket_id=f"T{next(self._ids):04d}",
                vehicle=vehicle,
                spot_id=spot.spot_id,
                level_index=spot.level_index,
                issued_at=self._clock(),
            )
            self._tickets[ticket.ticket_id] = ticket
            self._by_plate[vehicle.plate] = ticket.ticket_id
            self.stats.admitted += 1
            return ticket

    # -- exit, in two phases ------------------------------------------------
    def checkout(self, ticket_id: str) -> Receipt:
        """Price the stay and mark the ticket paid. Idempotent: paying twice costs once."""
        with self._lock:
            ticket = self._active_ticket(ticket_id)
            if ticket.status is TicketStatus.PAID:
                # A driver who taps the pay station twice must not be billed twice.
                return Receipt(ticket.ticket_id, ticket.vehicle.plate, 0.0, ticket.paid,
                               self._fees.name)
            seconds = max(0.0, self._clock() - ticket.issued_at)
            amount = self._fees.compute(ticket.vehicle, seconds)
            ticket.paid = amount
            ticket.status = TicketStatus.PAID
            self.stats.revenue_cents += amount.cents
            return Receipt(ticket.ticket_id, ticket.vehicle.plate, seconds, amount, self._fees.name)

    def exit_gate(self, ticket_id: str) -> ParkingSpot:
        """Open the barrier and return the bay to the index. Requires a paid ticket."""
        with self._lock:
            ticket = self._active_ticket(ticket_id)
            if ticket.status is not TicketStatus.PAID:
                raise UnpaidTicketError(f"{ticket_id} has not been paid")
            return self._release(ticket)

    def _release(self, ticket: Ticket) -> ParkingSpot:
        level, spot = self._spots[ticket.spot_id][0], self._spots[ticket.spot_id][1]
        level.release(spot)
        ticket.status = TicketStatus.CLOSED
        del self._by_plate[ticket.vehicle.plate]
        return spot

    def _active_ticket(self, ticket_id: str) -> Ticket:
        ticket = self._tickets.get(ticket_id)
        if ticket is None or ticket.status is TicketStatus.CLOSED:
            raise UnknownTicketError(f"no open ticket {ticket_id!r}")
        return ticket

    # -- housekeeping -------------------------------------------------------
    def reclaim_abandoned(self, older_than_seconds: float) -> list[str]:
        """Free bays whose ticket has been open far too long.

        The two-phase exit has a hole: a car that pays and then never drives out holds its bay
        forever. Real lots reconcile against a camera sweep; here the age of the ticket stands in.
        """
        with self._lock:
            now = self._clock()
            stale = [
                t for t in self._tickets.values()
                if t.status is not TicketStatus.CLOSED and now - t.issued_at >= older_than_seconds
            ]
            for ticket in stale:
                self._release(ticket)
            self.stats.abandoned_reclaimed += len(stale)
            return [t.ticket_id for t in stale]

    def set_fee_strategy(self, strategy: FeeStrategy) -> None:
        """Weekend pricing at midnight on Friday is a setter, not a redeploy."""
        with self._lock:
            self._fees = strategy

    def quote(self, ticket_id: str, seconds: float) -> Money:
        """What the stay would cost at that duration. Used by the app, and by the demo."""
        with self._lock:
            return self._fees.compute(self._active_ticket(ticket_id).vehicle, seconds)

    def spot(self, spot_id: str) -> ParkingSpot:
        """Read-only view of a bay, for reconciliation and for the demo's assertions."""
        return self._spots[spot_id][1]

    # -- display board ------------------------------------------------------
    def availability(self) -> dict[SpotSize, int]:
        with self._lock:
            totals: dict[SpotSize, int] = {size: 0 for size in SpotSize}
            for level in self._levels:
                for size, count in level.availability().items():
                    totals[size] += count
            return totals

    @property
    def free_spots(self) -> int:
        with self._lock:
            return sum(level.free_count for level in self._levels)

    @property
    def capacity(self) -> int:
        return sum(level.capacity for level in self._levels)

    def display_board(self) -> str:
        with self._lock:
            per_level = " | ".join(
                f"L{lv.index}: {lv.free_count}/{lv.capacity}" for lv in self._levels
            )
            return f"free {self.free_spots}/{self.capacity}  [{per_level}]"


# ---------------------------------------------------------------------------
# Construction helper
# ---------------------------------------------------------------------------


def build_lot(
    layout: Sequence[dict[SpotSize, int]],
    fee_strategy: FeeStrategy,
    allocation: AllocationStrategy | None = None,
    chargers_per_level: int = 0,
    clock: Callable[[], float] = time.monotonic,
) -> ParkingLot:
    """Build `len(layout)` levels from a per-level {size: count} map.

    Walking distance increases with the bay number, so the free-spot heaps have something real to
    order on. The first `chargers_per_level` compact bays get a charger.
    """
    levels: list[Level] = []
    for index, counts in enumerate(layout):
        spots: list[ParkingSpot] = []
        chargers_left = chargers_per_level
        for size in SpotSize:
            for n in range(counts.get(size, 0)):
                charger = size is SpotSize.COMPACT and chargers_left > 0
                if charger:
                    chargers_left -= 1
                spots.append(ParkingSpot(
                    spot_id=f"L{index}-{size.label[:1].upper()}{n:02d}",
                    level_index=index,
                    size=size,
                    distance=10 * n + 5 * size.rank,
                    has_charger=charger,
                ))
        levels.append(Level(index, spots))
    return ParkingLot(levels, fee_strategy, allocation, clock)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Time is an argument, not a global. This is what makes the fee assertions exact."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    clock = FakeClock()
    hourly = HourlyRate(
        cents_per_hour={VehicleType.MOTORCYCLE: 100, VehicleType.CAR: 250, VehicleType.VAN: 400},
        grace_seconds=900,
        daily_cap_cents=2000,
    )
    lot = build_lot(
        layout=[
            {SpotSize.SMALL: 2, SpotSize.COMPACT: 3, SpotSize.LARGE: 2},
            {SpotSize.SMALL: 1, SpotSize.COMPACT: 2, SpotSize.LARGE: 1},
        ],
        fee_strategy=hourly,
        chargers_per_level=1,
        clock=clock,
    )
    print(f"== Lot opens: {lot.display_board()} ==")
    assert lot.capacity == 11 and lot.free_spots == 11

    # --- 1. fitting: each vehicle lands in the smallest bay that takes it ---
    bike = lot.park(Vehicle("MOTO-1", VehicleType.MOTORCYCLE))
    car = lot.park(Vehicle("CAR-1", VehicleType.CAR))
    van = lot.park(Vehicle("VAN-1", VehicleType.VAN))
    assert bike.spot_id.startswith("L0-S"), bike.spot_id
    assert car.spot_id.startswith("L0-C"), car.spot_id
    assert van.spot_id.startswith("L0-L"), van.spot_id
    print(f"  bike -> {bike.spot_id}, car -> {car.spot_id}, van -> {van.spot_id} (best fit, nearest)")
    print(f"  {lot.display_board()}")

    # --- 2. an EV asks for a charger and gets the charging bay -------------
    ev = lot.park(Vehicle("EV-1", VehicleType.CAR, needs_charging=True))
    assert lot.spot(ev.spot_id).has_charger, "an EV that asked to charge must not get a plain bay"
    assert not lot.spot(car.spot_id).has_charger, "a plain car should not squat a charger"
    print(f"  EV-1 -> {ev.spot_id} (charger), plain car took {car.spot_id} (no charger)")

    # --- 3. upgrade: a car overflows into a large bay once compacts run out --
    lot.park(Vehicle("CAR-2", VehicleType.CAR))          # last compact on L0
    spill = lot.park(Vehicle("CAR-3", VehicleType.CAR))  # only large bays left on this floor
    assert spill.spot_id == "L0-L01", spill.spot_id
    print(f"  compacts exhausted on L0, CAR-3 upgraded into {spill.spot_id}")

    # --- 4. no van bay left on L0 -> the strategy walks up a level ----------
    van2 = lot.park(Vehicle("VAN-2", VehicleType.VAN))
    assert van2.level_index == 1, van2.level_index
    print(f"  VAN-2 found nothing on L0 and parked at {van2.spot_id}")

    # --- 5. the lot fills, and the next van is turned away -----------------
    for filler in (
        Vehicle("MOTO-2", VehicleType.MOTORCYCLE),
        Vehicle("CAR-4", VehicleType.CAR),
        Vehicle("CAR-5", VehicleType.CAR),
        Vehicle("MOTO-3", VehicleType.MOTORCYCLE),
    ):
        lot.park(filler)
    assert lot.free_spots == 0, lot.availability()
    try:
        lot.park(Vehicle("VAN-3", VehicleType.VAN))
        raise AssertionError("a full lot must reject")
    except LotFullError as exc:
        print(f"  LotFullError: {exc} (rejected={lot.stats.rejected_full})")

    # --- 6. the same plate cannot be inside twice --------------------------
    try:
        lot.park(Vehicle("CAR-1", VehicleType.CAR))
        raise AssertionError("duplicate plate must be rejected")
    except DuplicateVehicleError as exc:
        print(f"  DuplicateVehicleError: {exc}")

    # --- 7. pricing: 2h05m for a car rounds up to three hours --------------
    clock.advance(2 * 3600 + 300)
    receipt = lot.checkout(car.ticket_id)
    assert receipt.amount == Money(750), receipt.amount
    print(f"  {receipt.plate} stayed {receipt.hours:.2f}h -> {receipt.amount} "
          f"({receipt.priced_by}, part hours round up)")

    # --- 8. paying twice does not charge twice -----------------------------
    again = lot.checkout(car.ticket_id)
    assert again.amount == receipt.amount and lot.stats.revenue_cents == 750
    print(f"  second tap at the pay station: still {again.amount}, revenue still "
          f"${lot.stats.revenue_cents / 100:.2f}")

    # --- 9. the barrier will not open on an unpaid ticket ------------------
    try:
        lot.exit_gate(bike.ticket_id)
        raise AssertionError("unpaid ticket must not open the barrier")
    except UnpaidTicketError as exc:
        print(f"  UnpaidTicketError: {exc}")

    freed = lot.exit_gate(car.ticket_id)
    assert freed.is_free and lot.free_spots == 1
    print(f"  CAR-1 left; {freed.spot_id} back in the index, {lot.display_board()}")

    # --- 10. a closed ticket is not a ticket -------------------------------
    try:
        lot.exit_gate(car.ticket_id)
        raise AssertionError("a closed ticket must not re-open the barrier")
    except UnknownTicketError as exc:
        print(f"  UnknownTicketError: {exc}")

    # --- 11. the grace period is free --------------------------------------
    short = lot.park(Vehicle("DROP-OFF", VehicleType.CAR))
    clock.advance(600)  # ten minutes
    assert lot.checkout(short.ticket_id).amount == ZERO
    lot.exit_gate(short.ticket_id)
    print("  a ten-minute drop-off inside the 15-minute grace period paid nothing")

    # --- 12. the pricing seam: three strategies, one stay -------------------
    stay = 5 * 3600 + 100
    tiered = TieredRate(bands=[(1, 100), (3, 300), (1, 500)], daily_cap_cents=2000)
    quotes = {s.name: s.compute(Vehicle("X", VehicleType.CAR), stay)
              for s in (hourly, FlatRate(1200), tiered)}
    assert quotes["HourlyRate"] == Money(1500)      # 6h x $2.50, under the $20 cap
    assert quotes["FlatRate"] == Money(1200)
    assert quotes["TieredRate"] == Money(2000)      # 100 + 900 + 500 + 500, capped at $20
    print(f"  same {stay / 3600:.1f}h stay priced three ways: "
          + ", ".join(f"{k}={v}" for k, v in quotes.items()))

    # --- 13. the allocation seam: spread instead of stack ------------------
    spread = build_lot(
        layout=[{SpotSize.COMPACT: 4}, {SpotSize.COMPACT: 4}],
        fee_strategy=FlatRate(500),
        allocation=LeastOccupiedLevelAllocation(),
        clock=FakeClock(),
    )
    placements = [spread.park(Vehicle(f"S-{i}", VehicleType.CAR)).level_index for i in range(4)]
    assert placements == [0, 1, 0, 1], placements
    print(f"  LeastOccupiedLevelAllocation alternates floors: {placements}")

    # --- 14. abandoned cars are reclaimed so the lot cannot bleed capacity --
    clock.advance(72 * 3600)
    reclaimed = lot.reclaim_abandoned(older_than_seconds=48 * 3600)
    assert len(reclaimed) >= 1 and lot.stats.abandoned_reclaimed == len(reclaimed)
    print(f"  reclaimed {len(reclaimed)} bay(s) held for over 48h; {lot.display_board()}")

    # --- 15. contention: 40 threads, 12 bays, exactly 12 tickets -----------
    contended = build_lot(
        layout=[{SpotSize.COMPACT: 6}, {SpotSize.COMPACT: 6}],
        fee_strategy=FlatRate(500),
        clock=FakeClock(),
    )
    issued: list[str] = []
    issued_lock = threading.Lock()

    def rush(worker: int) -> None:
        for attempt in range(5):
            try:
                ticket = contended.park(Vehicle(f"W{worker}-{attempt}", VehicleType.CAR))
            except LotFullError:
                return
            with issued_lock:
                issued.append(ticket.spot_id)

    threads = [threading.Thread(target=rush, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2.0)
    assert not any(t.is_alive() for t in threads), "worker threads must finish"
    assert len(issued) == 12, f"expected 12 admissions, got {len(issued)}"
    assert len(set(issued)) == 12, "two cars were assigned the same bay"
    assert contended.free_spots == 0
    print(f"  8 threads racing for 12 bays -> {len(issued)} tickets, "
          f"{len(set(issued))} distinct spots, 0 double-parks")

    print("all parking lot invariants hold")


if __name__ == "__main__":
    demo()
