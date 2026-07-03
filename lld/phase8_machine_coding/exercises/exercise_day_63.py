"""
Machine Coding Exercise — Day 63: Ride-Hailing / Cab Booking
Time limit: 90 minutes

=============================================================================
PROBLEM
=============================================================================
Model a cab-booking backend (Ola / Uber / Rapido / Namma Yatri). Riders and
drivers sit on a 2D grid. A rider requests a ride; the system matches an
available driver, runs the ride through its lifecycle, computes the fare, and
manages driver availability.

REQUIREMENTS
  1. Location(x, y) with a Manhattan-distance helper. Driver has a location,
     rating, and an `available` flag.
  2. request_ride(rider, pickup, drop) matches a driver via a pluggable
     MatchingStrategy (implement nearest and highest-rated). Adding a strategy
     must not edit the service (OCP).
  3. Ride lifecycle is a state machine:
       REQUESTED -> ASSIGNED -> STARTED -> COMPLETED, with CANCELLED reachable
       from REQUESTED/ASSIGNED/STARTED. Illegal transitions must raise.
  4. Fare via a PricingStrategy: StandardPricing = base + per_km*km +
     per_min*min. Assume speed 0.5 km/min to turn distance into minutes.
  5. On assignment the driver goes busy; on complete/cancel it is freed.
  6. Raise NoDriverAvailableError when no driver is available.

CONSTRAINTS
  - In-memory, stdlib only. No DB / UI / network / threads. No input().

EXTENSION (attempt if time remains)
  - SurgePricing: a decorator wrapping any PricingStrategy, multiplying its
    output by a demand factor. Prove a 2x surge doubles the fare.

RUBRIC
  - Working demo (tests pass)................... 30%
  - Class design & SRP......................... 20%
  - Extensibility & OCP (new strategy).......... 20%
  - Correctness & edge cases (transitions)...... 20%
  - Cleanliness................................ 10%

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1: Which pattern makes "nearest vs highest-rated" matching swappable without
    editing the booking service?
    A) Singleton  B) Strategy  C) Adapter  D) Observer

Q2: Which pattern lets SurgePricing scale ANY pricing without subclassing each
    concrete pricing type?
    A) Decorator  B) Template Method  C) Prototype  D) Bridge

Q3: Completing a ride that was never STARTED should...
    A) silently charge the base fare
    B) raise an illegal-transition error
    C) put the ride back to REQUESTED
    D) free the driver and do nothing

Q4: A trip of Manhattan distance 7 km at 0.5 km/min takes how many minutes?
    A) 3.5  B) 7  C) 14  D) 0.5

Q5: After a ride is cancelled, the assigned driver should be...
    A) deleted  B) still busy  C) available again  D) rated down

Answers: Q1-B, Q2-A, Q3-B, Q4-C, Q5-C
=============================================================================
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, auto


# ---------------------------------------------------------------------------
# Given scaffolding (do not change).
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Location:
    x: float
    y: float

    def manhattan(self, other: "Location") -> float:
        return abs(self.x - other.x) + abs(self.y - other.y)


@dataclass
class Rider:
    rider_id: str
    location: Location


@dataclass
class Driver:
    driver_id: str
    location: Location
    rating: float = 5.0
    available: bool = True


class RideState(Enum):
    REQUESTED = auto()
    ASSIGNED = auto()
    STARTED = auto()
    COMPLETED = auto()
    CANCELLED = auto()


_SPEED_KM_PER_MIN = 0.5


class NoDriverAvailableError(Exception):
    pass


# ---------------------------------------------------------------------------
# TODO(you): implement pricing, matching, the Ride state machine, and service.
# ---------------------------------------------------------------------------

class PricingStrategy(ABC):
    @abstractmethod
    def price(self, distance_km: float, minutes: float) -> float: ...


class StandardPricing(PricingStrategy):
    def __init__(self, base=30.0, per_km=12.0, per_min=1.5):
        self._base = base
        self._per_km = per_km
        self._per_min = per_min

    def price(self, distance_km: float, minutes: float) -> float:
        # TODO(you): base + per_km*distance + per_min*minutes.
        raise NotImplementedError


class SurgePricing(PricingStrategy):
    def __init__(self, inner: PricingStrategy, multiplier: float):
        self._inner = inner
        self._multiplier = multiplier

    def price(self, distance_km: float, minutes: float) -> float:
        # TODO(you): scale the inner strategy's price by multiplier.
        raise NotImplementedError


class MatchingStrategy(ABC):
    @abstractmethod
    def choose(self, pickup: Location, drivers: list[Driver]) -> Driver | None: ...


class NearestDriverStrategy(MatchingStrategy):
    def choose(self, pickup, drivers):
        # TODO(you): among available drivers, the one closest to pickup.
        raise NotImplementedError


class HighestRatedStrategy(MatchingStrategy):
    def choose(self, pickup, drivers):
        # TODO(you): among available drivers, the top rating.
        raise NotImplementedError


@dataclass
class Ride:
    ride_id: str
    rider: Rider
    pickup: Location
    drop: Location
    pricing: PricingStrategy
    driver: Driver | None = None
    state: RideState = RideState.REQUESTED
    fare: float = 0.0

    @property
    def trip_distance_km(self) -> float:
        return self.pickup.manhattan(self.drop)

    @property
    def trip_minutes(self) -> float:
        return self.trip_distance_km / _SPEED_KM_PER_MIN

    def assign(self, driver: Driver) -> None:
        # TODO(you): REQUESTED -> ASSIGNED, store driver; else raise ValueError.
        raise NotImplementedError

    def start(self) -> None:
        # TODO(you): ASSIGNED -> STARTED; else raise ValueError.
        raise NotImplementedError

    def complete(self) -> float:
        # TODO(you): STARTED -> COMPLETED, compute + store rounded fare, return it.
        raise NotImplementedError

    def cancel(self) -> None:
        # TODO(you): any non-terminal state -> CANCELLED; terminal raises.
        raise NotImplementedError


class RideBookingService:
    def __init__(self, drivers, matcher, default_pricing):
        self._drivers = list(drivers)
        self._matcher = matcher
        self._default_pricing = default_pricing
        self._rides: dict[str, Ride] = {}
        self._counter = 0

    def set_matcher(self, matcher) -> None:
        self._matcher = matcher

    def request_ride(self, rider, pickup, drop, pricing=None) -> Ride:
        # TODO(you): create Ride; match a driver; if none -> cancel + raise
        # NoDriverAvailableError; else mark driver busy and assign.
        raise NotImplementedError

    def start_ride(self, ride_id) -> None:
        raise NotImplementedError

    def complete_ride(self, ride_id) -> float:
        # TODO(you): complete the ride and free the driver.
        raise NotImplementedError

    def cancel_ride(self, ride_id) -> None:
        # TODO(you): cancel the ride and free the driver.
        raise NotImplementedError

    def available_driver_count(self) -> int:
        return sum(1 for d in self._drivers if d.available)


# ===========================================================================
# REFERENCE SOLUTION (don't peek until done)
# ===========================================================================

_REF_LEGAL = {
    RideState.REQUESTED: {RideState.ASSIGNED, RideState.CANCELLED},
    RideState.ASSIGNED: {RideState.STARTED, RideState.CANCELLED},
    RideState.STARTED: {RideState.COMPLETED, RideState.CANCELLED},
    RideState.COMPLETED: set(),
    RideState.CANCELLED: set(),
}


class RefStandardPricing(PricingStrategy):
    def __init__(self, base=30.0, per_km=12.0, per_min=1.5):
        self._base, self._per_km, self._per_min = base, per_km, per_min

    def price(self, distance_km, minutes):
        return self._base + self._per_km * distance_km + self._per_min * minutes


class RefSurgePricing(PricingStrategy):
    def __init__(self, inner, multiplier):
        if multiplier < 1.0:
            raise ValueError("surge must be >= 1.0")
        self._inner, self._multiplier = inner, multiplier

    def price(self, distance_km, minutes):
        return self._inner.price(distance_km, minutes) * self._multiplier


class RefNearest(MatchingStrategy):
    def choose(self, pickup, drivers):
        avail = [d for d in drivers if d.available]
        return min(avail, key=lambda d: d.location.manhattan(pickup)) if avail else None


class RefHighestRated(MatchingStrategy):
    def choose(self, pickup, drivers):
        avail = [d for d in drivers if d.available]
        return max(avail, key=lambda d: d.rating) if avail else None


@dataclass
class RefRide:
    ride_id: str
    rider: Rider
    pickup: Location
    drop: Location
    pricing: PricingStrategy
    driver: Driver | None = None
    state: RideState = RideState.REQUESTED
    fare: float = 0.0

    @property
    def trip_distance_km(self):
        return self.pickup.manhattan(self.drop)

    @property
    def trip_minutes(self):
        return self.trip_distance_km / _SPEED_KM_PER_MIN

    def _transition(self, target):
        if target not in _REF_LEGAL[self.state]:
            raise ValueError(f"illegal transition {self.state.name} -> {target.name}")
        self.state = target

    def assign(self, driver):
        self._transition(RideState.ASSIGNED)
        self.driver = driver

    def start(self):
        self._transition(RideState.STARTED)

    def complete(self):
        self._transition(RideState.COMPLETED)
        self.fare = round(self.pricing.price(self.trip_distance_km, self.trip_minutes), 2)
        return self.fare

    def cancel(self):
        self._transition(RideState.CANCELLED)


class RefService:
    def __init__(self, drivers, matcher, default_pricing):
        self._drivers = list(drivers)
        self._matcher = matcher
        self._default_pricing = default_pricing
        self._rides = {}
        self._counter = 0

    def set_matcher(self, matcher):
        self._matcher = matcher

    def request_ride(self, rider, pickup, drop, pricing=None):
        self._counter += 1
        ride = RefRide(f"R-{self._counter:04d}", rider, pickup, drop,
                       pricing or self._default_pricing)
        self._rides[ride.ride_id] = ride
        driver = self._matcher.choose(pickup, self._drivers)
        if driver is None:
            ride.cancel()
            raise NoDriverAvailableError("no available driver")
        driver.available = False
        ride.assign(driver)
        return ride

    def start_ride(self, ride_id):
        self._rides[ride_id].start()

    def complete_ride(self, ride_id):
        ride = self._rides[ride_id]
        fare = ride.complete()
        self._free(ride)
        return fare

    def cancel_ride(self, ride_id):
        ride = self._rides[ride_id]
        ride.cancel()
        self._free(ride)

    def _free(self, ride):
        if ride.driver is not None:
            ride.driver.available = True

    def available_driver_count(self):
        return sum(1 for d in self._drivers if d.available)


# ===========================================================================
# TESTS — exercise the REFERENCE solution so the file ships green.
# Repoint at YOUR classes (drop the Ref prefix) to grade your work.
# ===========================================================================

def tests() -> None:
    drivers = [
        Driver("D1", Location(0, 0), rating=4.2),
        Driver("D2", Location(2, 1), rating=4.9),
        Driver("D3", Location(10, 10), rating=4.5),
    ]
    svc = RefService(drivers, RefNearest(), RefStandardPricing())
    rider = Rider("U1", Location(1, 1))

    # Happy path: nearest driver + full lifecycle + fare.
    ride = svc.request_ride(rider, Location(1, 1), Location(4, 5))
    assert ride.driver.driver_id == "D2", ride.driver.driver_id   # dist 1 < D1's 2
    assert ride.state is RideState.ASSIGNED
    assert svc.available_driver_count() == 2
    svc.start_ride(ride.ride_id)
    fare = svc.complete_ride(ride.ride_id)
    # 7km, 14min => 30 + 84 + 21 = 135.0
    assert fare == 135.0, fare
    assert ride.state is RideState.COMPLETED
    assert svc.available_driver_count() == 3

    # Illegal transition: complete without start.
    r2 = svc.request_ride(rider, Location(1, 1), Location(2, 2))
    try:
        svc.complete_ride(r2.ride_id)
        raise AssertionError("expected illegal transition")
    except ValueError:
        pass
    svc.cancel_ride(r2.ride_id)
    assert r2.state is RideState.CANCELLED

    # Cancellation frees the driver.
    r3 = svc.request_ride(rider, Location(1, 1), Location(9, 9))
    assert not r3.driver.available
    svc.cancel_ride(r3.ride_id)
    assert r3.driver.available
    assert svc.available_driver_count() == 3

    # No driver available.
    for d in drivers:
        d.available = False
    try:
        svc.request_ride(rider, Location(0, 0), Location(1, 1))
        raise AssertionError("expected NoDriverAvailableError")
    except NoDriverAvailableError:
        pass
    for d in drivers:
        d.available = True

    # Strategy swap: highest-rated picks D2 even when far.
    svc.set_matcher(RefHighestRated())
    r4 = svc.request_ride(rider, Location(5, 5), Location(6, 6))
    assert r4.driver.driver_id == "D2", r4.driver.driver_id
    svc.cancel_ride(r4.ride_id)

    # EXTENSION: surge decorator doubles the fare.
    surge = RefSurgePricing(RefStandardPricing(), 2.0)
    svc.set_matcher(RefNearest())
    r5 = svc.request_ride(rider, Location(1, 1), Location(4, 5), pricing=surge)
    svc.start_ride(r5.ride_id)
    assert svc.complete_ride(r5.ride_id) == 270.0   # 135.0 * 2


if __name__ == "__main__":
    tests()
    print("All tests passed.")
