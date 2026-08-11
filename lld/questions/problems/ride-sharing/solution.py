"""Ride Sharing (Uber) — matching riders to nearby drivers and running the trip to completion.

Central abstraction: `Trip`, the unit of work that moves through a strict state machine from
REQUESTED to COMPLETED. Supply lives in a `DriverIndex` that buckets drivers by grid cell so a
match is a scan of nine cells rather than the whole city. Patterns: Strategy for both
`MatchingStrategy` and `FarePolicy`, State machine guarded by an explicit transition table,
Observer for trip lifecycle notifications, and Repository-ish `RideService` as the facade.
"""

from __future__ import annotations

import itertools
import math
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Iterator, Protocol

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class RideError(Exception):
    """Base class for every failure this module raises."""


class UnknownDriverError(RideError):
    """No driver registered under that id."""


class NoDriverAvailableError(RideError):
    """No driver in the search radius satisfied the matching strategy."""


class IllegalTripTransitionError(RideError):
    """A trip state transition the state machine forbids."""


class DriverBusyError(RideError):
    """Tried to reserve a driver who is no longer AVAILABLE."""


# ---------------------------------------------------------------------------
# Geo primitives
# ---------------------------------------------------------------------------

_EARTH_KM_PER_DEGREE = 111.0


@dataclass(frozen=True, slots=True)
class Location:
    """A latitude/longitude pair. Frozen so it can safely be shared and hashed."""

    lat: float
    lng: float

    def distance_km(self, other: Location) -> float:
        # Equirectangular approximation: plenty accurate at city scale and far cheaper than
        # haversine, which matters when we score dozens of candidates per request.
        dx = (self.lng - other.lng) * math.cos(math.radians((self.lat + other.lat) / 2))
        dy = self.lat - other.lat
        return math.hypot(dx, dy) * _EARTH_KM_PER_DEGREE


@dataclass(frozen=True, slots=True)
class CellId:
    """Integer coordinates of a fixed-size grid cell — our stand-in for a geohash prefix."""

    x: int
    y: int


class GridIndex:
    """Maps locations to fixed-size cells. A real system would use geohash or H3; the interface
    is the same, and swapping it out touches only this class."""

    __slots__ = ("cell_km",)

    def __init__(self, cell_km: float = 2.0) -> None:
        self.cell_km = cell_km

    def cell_of(self, loc: Location) -> CellId:
        step = self.cell_km / _EARTH_KM_PER_DEGREE
        return CellId(int(math.floor(loc.lng / step)), int(math.floor(loc.lat / step)))

    def neighbours(self, loc: Location, rings: int = 1) -> Iterator[CellId]:
        """Yield the (2*rings+1)^2 cells around `loc`, closest ring first."""
        centre = self.cell_of(loc)
        for r in range(rings + 1):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if max(abs(dx), abs(dy)) == r:
                        yield CellId(centre.x + dx, centre.y + dy)


# ---------------------------------------------------------------------------
# Domain entities
# ---------------------------------------------------------------------------


class DriverStatus(Enum):
    OFFLINE = "OFFLINE"
    AVAILABLE = "AVAILABLE"
    ON_TRIP = "ON_TRIP"


class VehicleClass(Enum):
    ECONOMY = "ECONOMY"
    PREMIUM = "PREMIUM"


@dataclass(slots=True)
class Driver:
    driver_id: str
    name: str
    vehicle: VehicleClass
    rating: float
    location: Location
    status: DriverStatus = DriverStatus.OFFLINE
    completed_trips: int = 0


@dataclass(frozen=True, slots=True)
class Rider:
    rider_id: str
    name: str


class TripState(Enum):
    REQUESTED = "REQUESTED"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


# The whole state machine in one place. Reading this table is the fastest way to understand
# what the system can and cannot do, and it makes illegal transitions a data question.
_LEGAL_TRANSITIONS: dict[TripState, frozenset[TripState]] = {
    TripState.REQUESTED: frozenset({TripState.ASSIGNED, TripState.CANCELLED}),
    TripState.ASSIGNED: frozenset({TripState.IN_PROGRESS, TripState.CANCELLED}),
    TripState.IN_PROGRESS: frozenset({TripState.COMPLETED}),
    TripState.COMPLETED: frozenset(),
    TripState.CANCELLED: frozenset(),
}


@dataclass(slots=True)
class Trip:
    trip_id: str
    rider: Rider
    pickup: Location
    dropoff: Location
    vehicle: VehicleClass
    state: TripState = TripState.REQUESTED
    driver: Driver | None = None
    requested_at: float = 0.0
    started_at: float | None = None
    ended_at: float | None = None
    fare: float | None = None

    def transition_to(self, target: TripState) -> None:
        if target not in _LEGAL_TRANSITIONS[self.state]:
            raise IllegalTripTransitionError(
                f"trip {self.trip_id}: cannot go {self.state.value} -> {target.value}"
            )
        self.state = target

    @property
    def distance_km(self) -> float:
        return self.pickup.distance_km(self.dropoff)


# ---------------------------------------------------------------------------
# Supply index — drivers bucketed by cell
# ---------------------------------------------------------------------------


class DriverIndex:
    """Spatial index over available drivers.

    Contended state: the cell -> driver-id buckets and the status of each driver. One lock
    guards both, because a location update has to move a driver between two buckets atomically
    and a reservation has to flip status and unpublish in one step.
    """

    def __init__(self, grid: GridIndex | None = None) -> None:
        self._grid = grid or GridIndex()
        self._drivers: dict[str, Driver] = {}
        self._cells: dict[CellId, set[str]] = {}
        self._cell_of_driver: dict[str, CellId] = {}
        self._lock = threading.RLock()

    def register(self, driver: Driver) -> None:
        with self._lock:
            self._drivers[driver.driver_id] = driver

    def _require_driver(self, driver_id: str) -> Driver:
        """Caller holds the lock. A miss is a client error, not a dict miss."""
        try:
            return self._drivers[driver_id]
        except KeyError as exc:
            raise UnknownDriverError(driver_id) from exc

    def go_online(self, driver_id: str) -> None:
        with self._lock:
            driver = self._require_driver(driver_id)
            driver.status = DriverStatus.AVAILABLE
            self._publish(driver)

    def go_offline(self, driver_id: str) -> None:
        with self._lock:
            driver = self._require_driver(driver_id)
            driver.status = DriverStatus.OFFLINE
            self._unpublish(driver_id)

    def update_location(self, driver_id: str, loc: Location) -> None:
        with self._lock:
            driver = self._require_driver(driver_id)
            driver.location = loc
            if driver.status is DriverStatus.AVAILABLE:
                self._unpublish(driver_id)
                self._publish(driver)

    def candidates(self, near: Location, vehicle: VehicleClass, rings: int = 1) -> list[Driver]:
        """Drivers available in the cells around `near`, filtered by vehicle class."""
        with self._lock:
            out: list[Driver] = []
            for cell in self._grid.neighbours(near, rings):
                for driver_id in self._cells.get(cell, ()):
                    driver = self._require_driver(driver_id)
                    if driver.status is DriverStatus.AVAILABLE and driver.vehicle is vehicle:
                        out.append(driver)
            return out

    def reserve(self, driver_id: str) -> Driver:
        """Atomically flip AVAILABLE -> ON_TRIP. This is the compare-and-swap that stops two
        concurrent riders from being matched to the same car."""
        with self._lock:
            driver = self._require_driver(driver_id)
            if driver.status is not DriverStatus.AVAILABLE:
                raise DriverBusyError(f"driver {driver_id} is {driver.status.value}")
            driver.status = DriverStatus.ON_TRIP
            self._unpublish(driver_id)
            return driver

    def release(self, driver_id: str, at: Location) -> None:
        with self._lock:
            driver = self._require_driver(driver_id)
            driver.location = at
            driver.status = DriverStatus.AVAILABLE
            self._publish(driver)

    def available_count(self) -> int:
        with self._lock:
            return sum(len(ids) for ids in self._cells.values())

    # -- internals (all callers already hold the lock) ----------------------

    def _publish(self, driver: Driver) -> None:
        cell = self._grid.cell_of(driver.location)
        self._cells.setdefault(cell, set()).add(driver.driver_id)
        self._cell_of_driver[driver.driver_id] = cell

    def _unpublish(self, driver_id: str) -> None:
        cell = self._cell_of_driver.pop(driver_id, None)
        if cell is not None:
            bucket = self._cells.get(cell)
            if bucket is not None:
                bucket.discard(driver_id)
                if not bucket:
                    del self._cells[cell]


# ---------------------------------------------------------------------------
# Strategy seam 1: matching
# ---------------------------------------------------------------------------


class MatchingStrategy(ABC):
    """Picks one driver out of a candidate set. This is the axis that changes most often —
    marketplace teams ship a new ranker every quarter — so it is an interface, not an if-else."""

    @abstractmethod
    def choose(self, pickup: Location, candidates: Iterable[Driver]) -> Driver | None: ...


class NearestDriverStrategy(MatchingStrategy):
    """Minimise pickup ETA. The default: it is what riders actually feel."""

    def choose(self, pickup: Location, candidates: Iterable[Driver]) -> Driver | None:
        return min(candidates, key=lambda d: pickup.distance_km(d.location), default=None)


class HighestRatedNearbyStrategy(MatchingStrategy):
    """Prefer rating among drivers within `radius_km`, breaking ties by distance. Used for
    premium products where a two-minute-longer wait is cheaper than a bad ride."""

    def __init__(self, radius_km: float = 3.0) -> None:
        self.radius_km = radius_km

    def choose(self, pickup: Location, candidates: Iterable[Driver]) -> Driver | None:
        near = [d for d in candidates if pickup.distance_km(d.location) <= self.radius_km]
        return max(near, key=lambda d: (d.rating, -pickup.distance_km(d.location)), default=None)


class SurgeAwareStrategy(MatchingStrategy):
    """When a zone is surging, supply is the binding constraint. Refuse to pull a car more than
    `max_pull_km` out of the hot zone, and among the rest prefer the least-utilised driver so
    scarce supply is spread instead of one car soaking up every request."""

    def __init__(
        self, surge_fn: Callable[[Location], float], max_pull_km: float = 1.5
    ) -> None:
        self._surge_fn = surge_fn
        self.max_pull_km = max_pull_km

    def choose(self, pickup: Location, candidates: Iterable[Driver]) -> Driver | None:
        surging = self._surge_fn(pickup) > 1.2
        pool = [
            d
            for d in candidates
            if not surging or pickup.distance_km(d.location) <= self.max_pull_km
        ]
        key = (lambda d: (d.completed_trips, pickup.distance_km(d.location))) if surging else (
            lambda d: (0, pickup.distance_km(d.location))
        )
        return min(pool, key=key, default=None)


# ---------------------------------------------------------------------------
# Strategy seam 2: fares
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FareBreakdown:
    base: float
    distance: float
    time: float
    surge_multiplier: float

    @property
    def total(self) -> float:
        return round((self.base + self.distance + self.time) * self.surge_multiplier, 2)


class FarePolicy(ABC):
    @abstractmethod
    def quote(self, trip: Trip, duration_s: float) -> FareBreakdown: ...


class StandardFarePolicy(FarePolicy):
    def __init__(self, base: float = 2.5, per_km: float = 1.2, per_minute: float = 0.3) -> None:
        self.base, self.per_km, self.per_minute = base, per_km, per_minute

    def quote(self, trip: Trip, duration_s: float) -> FareBreakdown:
        return FareBreakdown(
            base=self.base,
            distance=round(trip.distance_km * self.per_km, 2),
            time=round(duration_s / 60.0 * self.per_minute, 2),
            surge_multiplier=1.0,
        )


class SurgeFarePolicy(FarePolicy):
    """Decorates a base policy with a demand multiplier. Demand is supplied by a callable so the
    pricing service, not the fare maths, owns the definition of 'busy'."""

    def __init__(self, inner: FarePolicy, surge_fn: Callable[[Location], float]) -> None:
        self._inner = inner
        self._surge_fn = surge_fn

    def quote(self, trip: Trip, duration_s: float) -> FareBreakdown:
        base = self._inner.quote(trip, duration_s)
        multiplier = max(1.0, min(3.0, self._surge_fn(trip.pickup)))
        return FareBreakdown(base.base, base.distance, base.time, round(multiplier, 2))


# ---------------------------------------------------------------------------
# Observer seam: trip lifecycle
# ---------------------------------------------------------------------------


class TripObserver(Protocol):
    def on_trip_event(self, trip: Trip, event: str) -> None: ...


class AuditLog:
    """In-process observer. Real deployments would push onto a queue; the seam is identical."""

    def __init__(self) -> None:
        self.entries: list[tuple[str, str]] = []

    def on_trip_event(self, trip: Trip, event: str) -> None:
        self.entries.append((trip.trip_id, event))


class RiderNotifier:
    """Second observer: turns the same events into rider-facing copy."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    def on_trip_event(self, trip: Trip, event: str) -> None:
        if event == "ASSIGNED" and trip.driver is not None:
            self.messages.append(f"{trip.rider.name}: {trip.driver.name} is on the way")
        elif event == "COMPLETED":
            self.messages.append(f"{trip.rider.name}: trip done, fare {trip.fare:.2f}")


# ---------------------------------------------------------------------------
# Service facade
# ---------------------------------------------------------------------------


class RideService:
    """Orchestrates request -> match -> ride -> fare. Owns no geometry and no pricing maths; it
    only sequences the collaborators and enforces the state machine."""

    def __init__(
        self,
        index: DriverIndex,
        matcher: MatchingStrategy,
        fares: FarePolicy,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._index = index
        self._matcher = matcher
        self._fares = fares
        self._clock = clock
        self._trips: dict[str, Trip] = {}
        self._observers: list[TripObserver] = []
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def subscribe(self, observer: TripObserver) -> None:
        self._observers.append(observer)

    def set_matcher(self, matcher: MatchingStrategy) -> None:
        """Hot-swap the ranker — this is the whole point of the strategy seam."""
        self._matcher = matcher

    def request_trip(
        self, rider: Rider, pickup: Location, dropoff: Location, vehicle: VehicleClass
    ) -> Trip:
        with self._lock:
            trip = Trip(
                trip_id=f"trip-{next(self._ids)}",
                rider=rider,
                pickup=pickup,
                dropoff=dropoff,
                vehicle=vehicle,
                requested_at=self._clock(),
            )
            self._trips[trip.trip_id] = trip
        self._emit(trip, "REQUESTED")
        return trip

    def assign(self, trip: Trip, max_rings: int = 2) -> Driver:
        """Expanding-ring search. Retries on DriverBusyError because between `candidates` and
        `reserve` another request may have taken the same car."""
        for rings in range(1, max_rings + 1):
            candidates = self._index.candidates(trip.pickup, trip.vehicle, rings)
            while candidates:
                choice = self._matcher.choose(trip.pickup, candidates)
                if choice is None:
                    break
                try:
                    driver = self._index.reserve(choice.driver_id)
                except DriverBusyError:
                    candidates = [d for d in candidates if d.driver_id != choice.driver_id]
                    continue
                trip.transition_to(TripState.ASSIGNED)
                trip.driver = driver
                self._emit(trip, "ASSIGNED")
                return driver
        raise NoDriverAvailableError(f"no {trip.vehicle.value} driver near {trip.pickup}")

    def start_trip(self, trip: Trip) -> None:
        trip.transition_to(TripState.IN_PROGRESS)
        trip.started_at = self._clock()
        self._emit(trip, "IN_PROGRESS")

    def complete_trip(self, trip: Trip) -> FareBreakdown:
        trip.transition_to(TripState.COMPLETED)
        trip.ended_at = self._clock()
        duration = (trip.ended_at or 0.0) - (trip.started_at or trip.ended_at or 0.0)
        breakdown = self._fares.quote(trip, duration)
        trip.fare = breakdown.total
        if trip.driver is not None:
            trip.driver.completed_trips += 1
            self._index.release(trip.driver.driver_id, trip.dropoff)
        self._emit(trip, "COMPLETED")
        return breakdown

    def cancel_trip(self, trip: Trip) -> None:
        driver = trip.driver
        trip.transition_to(TripState.CANCELLED)
        if driver is not None:
            self._index.release(driver.driver_id, driver.location)
        self._emit(trip, "CANCELLED")

    def _emit(self, trip: Trip, event: str) -> None:
        for observer in self._observers:
            observer.on_trip_event(trip, event)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    # Injectable clock: each call advances the world by 4 minutes, so fares are reproducible.
    ticks = iter([240.0 * i for i in range(1, 500)])
    clock: Callable[[], float] = lambda: next(ticks)

    index = DriverIndex(GridIndex(cell_km=2.0))
    fleet = [
        Driver("d1", "Asha", VehicleClass.ECONOMY, 4.9, Location(12.9740, 77.5968)),
        Driver("d2", "Bala", VehicleClass.ECONOMY, 4.3, Location(12.9717, 77.5947)),
        Driver("d3", "Chen", VehicleClass.ECONOMY, 4.7, Location(12.9990, 77.6300)),
        Driver("d4", "Dara", VehicleClass.PREMIUM, 4.8, Location(12.9712, 77.5961)),
        Driver("d5", "Esha", VehicleClass.ECONOMY, 4.0, Location(12.9718, 77.5949)),
    ]
    for driver in fleet:
        index.register(driver)
        index.go_online(driver.driver_id)
    print(f"fleet online: {index.available_count()} drivers indexed by 2km grid cell")

    audit, notifier = AuditLog(), RiderNotifier()
    service = RideService(index, NearestDriverStrategy(), StandardFarePolicy(), clock)
    service.subscribe(audit)
    service.subscribe(notifier)

    rider = Rider("r1", "Priya")
    pickup, dropoff = Location(12.9716, 77.5946), Location(12.9352, 77.6245)

    # --- happy path: nearest driver wins -----------------------------------
    trip = service.request_trip(rider, pickup, dropoff, VehicleClass.ECONOMY)
    driver = service.assign(trip)
    print(f"nearest-driver match -> {driver.name} at {pickup.distance_km(driver.location):.2f} km")
    assert driver.driver_id == "d2", "d2 is the closest economy car to the pickup"
    assert driver.status is DriverStatus.ON_TRIP, "matching must reserve the driver"

    service.start_trip(trip)
    fare = service.complete_trip(trip)
    print(f"trip {trip.trip_id} {trip.distance_km:.1f} km -> fare {fare.total:.2f} "
          f"(base {fare.base} + dist {fare.distance} + time {fare.time})")
    assert trip.state is TripState.COMPLETED and trip.fare == fare.total
    assert index.available_count() == 5, "driver returns to the pool at the dropoff cell"

    # --- swap the strategy: same supply, different pick ---------------------
    service.set_matcher(HighestRatedNearbyStrategy(radius_km=3.0))
    trip2 = service.request_trip(rider, pickup, dropoff, VehicleClass.ECONOMY)
    driver2 = service.assign(trip2)
    print(f"highest-rated match -> {driver2.name} rated {driver2.rating}")
    assert driver2.driver_id == "d1", "d1 outranks d2 and is still inside the radius"

    # --- contention: the last economy car is taken mid-flight ---------------
    service.set_matcher(NearestDriverStrategy())
    trip3 = service.request_trip(Rider("r2", "Kabir"), pickup, dropoff, VehicleClass.ECONOMY)
    stolen = index.candidates(pickup, VehicleClass.ECONOMY, rings=1)
    index.reserve(stolen[0].driver_id)  # simulate a racing request winning the CAS
    driver3 = service.assign(trip3, max_rings=3)
    print(f"after losing the race, expanding-ring search found {driver3.name}")
    assert driver3.driver_id == "d3", "search widened to the next ring instead of failing"

    # --- surge pricing on the same geometry ---------------------------------
    surge = SurgeFarePolicy(StandardFarePolicy(), surge_fn=lambda loc: 1.8)
    quiet = StandardFarePolicy().quote(trip3, duration_s=600)
    busy = surge.quote(trip3, duration_s=600)
    print(f"surge x{busy.surge_multiplier}: {quiet.total:.2f} -> {busy.total:.2f}")
    assert busy.total > quiet.total and busy.surge_multiplier == 1.8

    # --- surge-aware matching refuses to drag a car out of the hot zone -------
    hot = SurgeAwareStrategy(surge_fn=lambda loc: 1.8, max_pull_km=1.0)
    far_only = [fleet[2]]  # Chen, ~4.9 km away
    assert NearestDriverStrategy().choose(pickup, far_only) is fleet[2], "off-peak we send him"
    assert hot.choose(pickup, far_only) is None, "under surge the car stays in its own zone"
    print("surge-aware matcher declines the 4.9 km pull that nearest-driver accepts")

    # --- illegal transition is refused, not silently tolerated ---------------
    try:
        service.complete_trip(trip3)  # still ASSIGNED, never started
    except IllegalTripTransitionError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("completing an unstarted trip must fail")

    # --- cancellation puts the driver back in the index ----------------------
    service.cancel_trip(trip3)
    assert trip3.state is TripState.CANCELLED
    assert index.available_count() == 3, "d3 is back; d1 and the stolen d5 are still on trips"
    print(f"cancelled {trip3.trip_id}; {index.available_count()} drivers back in the pool")

    # --- no supply at all ----------------------------------------------------
    stranded = service.request_trip(rider, Location(1.0, 1.0), dropoff, VehicleClass.ECONOMY)
    try:
        service.assign(stranded)
    except NoDriverAvailableError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("empty grid cell must raise NoDriverAvailableError")

    print(f"audit log recorded {len(audit.entries)} lifecycle events")
    print(f"rider notifications: {notifier.messages[0]}")
    assert any(e == "CANCELLED" for _, e in audit.entries)
    assert len(notifier.messages) == 4, "three assignments plus one completion"
    print("all ride-sharing invariants hold")


if __name__ == "__main__":
    demo()
