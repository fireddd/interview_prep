"""
=============================================================================
Day 63 — Machine Coding Round: Ride-Hailing / Cab Booking
=============================================================================

The cab-booking round is a machine-coding staple at Ola, Uber, Rapido and
Namma Yatri. ~90 minutes, in-memory, clean OOP. The classic trap is to bake
"nearest driver" and "base + per-km fare" as if-statements deep inside a God
class; the grader then asks you to switch matching to "highest rated" or add
surge pricing, and a rigid design collapses. Push both behind Strategy up
front.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Model riders and drivers on a 2D grid. A rider requests a ride (pickup, drop).
The system MATCHES an available driver, moves the ride through its lifecycle
(REQUESTED -> ASSIGNED -> STARTED -> COMPLETED, with CANCELLED as an off-ramp),
and computes the fare. Driver availability flips on assignment and back on
completion/cancellation.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Riders and drivers have a 2D location. Drivers have a rating and a
   busy/available flag.
2. request_ride(rider, pickup, drop) MATCHES an available driver using a
   pluggable strategy: nearest / highest-rated / soonest (lowest ETA). Adding
   a strategy must not touch the booking service (OCP).
3. Ride lifecycle is an explicit state machine. Illegal transitions raise
   (e.g. you cannot START a ride that was never ASSIGNED).
4. Fare = pricing strategy over distance and estimated time. Provide a
   standard (base + per-km + per-min) strategy and a SURGE decorator that
   multiplies it by a demand factor.
5. On assignment the driver becomes busy; on COMPLETE or CANCEL the driver is
   freed and can be matched again.
6. Handle "no driver available" and cancellation cleanly.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. stdlib only. No DB, UI, network, threads, external libs.
- No input(); the demo is fully scripted and unattended.
- Distance is grid geometry (Manhattan or Euclidean) — no maps API.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask in the first 5 minutes)
-----------------------------------------------------------------------------
- Grid distance: Manhattan (city blocks) or Euclidean? Any speed assumption
  for ETA?
- Matching radius cap, or match the globally nearest driver regardless?
- Can a rider have more than one active ride at a time?
- On cancellation after START, is there a cancellation fee?
- Is surge global, or per-zone / per-time? Is there a surge ceiling?
- Should a rejected match retry the next-best driver, or fail immediately?

-----------------------------------------------------------------------------
OUT OF SCOPE (state explicitly)
-----------------------------------------------------------------------------
- Real routing / road network / traffic; payments and settlements.
- Persistence, auth, driver onboarding, ratings write-back after the trip.
- Real-time driver movement between requests (drivers are stationary here).

-----------------------------------------------------------------------------
LIVE EXTENSIONS the interviewer commonly adds mid-round
-----------------------------------------------------------------------------
- "Add a SCHEDULED ride" -> a ride with a future pickup time held in a queue
  and matched when activated. Supported here because matching is decoupled
  from request time (a scheduled ride just calls the same matcher later).
- "Add ride POOLING" -> a PooledRide that references multiple riders and a
  PoolPricing that splits the fare. Supported because Ride is composed with a
  PricingStrategy rather than hard-coding solo pricing.
- "Switch matching to highest-rated" -> pass a different MatchingStrategy to
  the service; nothing else changes (demonstrated at the end).

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo (lifecycle + fare + edge cases run green)... 30%
- Class design & SRP (rider/driver/ride/service split)..... 20%
- Extensibility & OCP (new strategy w/o service edits)..... 20%
- Correctness & edge cases (illegal transitions, no driver) 20%
- Cleanliness (naming, no dead code, readable).............. 10%

-----------------------------------------------------------------------------
DESIGN (entities + patterns + why)
-----------------------------------------------------------------------------
Entities:
  Location            — (x, y) with distance helpers (value object)
  Rider               — id + location
  Driver              — id + location + rating + available flag
  Ride                — rider, driver, pickup, drop, state, fare, pricing
  RideState(Enum)     — REQUESTED/ASSIGNED/STARTED/COMPLETED/CANCELLED
  RideBookingService  — Facade coordinating matching + lifecycle

Patterns:
  Strategy   — MatchingStrategy (nearest / highest-rated / soonest) and
               PricingStrategy (standard, surge decorator). Both pluggable.
  Decorator  — SurgePricing wraps any PricingStrategy and scales its output;
               composes with future pricing without subclass explosion.
  State (lightweight) — Ride enforces legal transitions via a transition map.
  Facade     — RideBookingService is the one object the demo talks to.

Why: matching policy and pricing policy are the two things interviewers mutate
live. Each lives behind an interface, so the service's flow never changes.

-----------------------------------------------------------------------------
TIME BUDGET (90 minutes)
-----------------------------------------------------------------------------
  00-08  Clarify + agree scope + sketch entities.
  08-20  Location + Rider + Driver + RideState + Ride skeleton.
  20-32  Ride state machine (legal transitions, guards).
  32-50  MatchingStrategy interface + nearest / highest-rated / soonest.
  50-65  PricingStrategy standard + SurgePricing decorator.
  65-78  RideBookingService: request/start/complete/cancel + availability.
  78-88  main(): happy path + no-driver + cancel + strategy swap, asserts.
  88-90  KEY TAKEAWAYS talk-through.
=============================================================================
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Location:
    x: float
    y: float

    def manhattan(self, other: "Location") -> float:
        return abs(self.x - other.x) + abs(self.y - other.y)

    def euclidean(self, other: "Location") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)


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


# ---------------------------------------------------------------------------
# Ride lifecycle — explicit state machine.
# ---------------------------------------------------------------------------

class RideState(Enum):
    REQUESTED = auto()
    ASSIGNED = auto()
    STARTED = auto()
    COMPLETED = auto()
    CANCELLED = auto()


# Legal transitions. Anything not listed is illegal and raises.
_LEGAL_TRANSITIONS: dict[RideState, set[RideState]] = {
    RideState.REQUESTED: {RideState.ASSIGNED, RideState.CANCELLED},
    RideState.ASSIGNED: {RideState.STARTED, RideState.CANCELLED},
    RideState.STARTED: {RideState.COMPLETED, RideState.CANCELLED},
    RideState.COMPLETED: set(),
    RideState.CANCELLED: set(),
}


# ---------------------------------------------------------------------------
# Pricing — Strategy + Decorator.
# ---------------------------------------------------------------------------

class PricingStrategy(ABC):
    @abstractmethod
    def price(self, distance_km: float, minutes: float) -> float: ...


class StandardPricing(PricingStrategy):
    def __init__(self, base: float = 30.0, per_km: float = 12.0,
                 per_min: float = 1.5):
        self._base = base
        self._per_km = per_km
        self._per_min = per_min

    def price(self, distance_km: float, minutes: float) -> float:
        return self._base + self._per_km * distance_km + self._per_min * minutes


class SurgePricing(PricingStrategy):
    """Decorator: wraps any PricingStrategy and scales it by a demand factor.

    Composes with any base pricing, so 'surge on pool fare' needs no new class.
    """

    def __init__(self, inner: PricingStrategy, multiplier: float):
        if multiplier < 1.0:
            raise ValueError("surge multiplier must be >= 1.0")
        self._inner = inner
        self._multiplier = multiplier

    def price(self, distance_km: float, minutes: float) -> float:
        return self._inner.price(distance_km, minutes) * self._multiplier


# ---------------------------------------------------------------------------
# Ride entity — composed with a PricingStrategy; guards its own transitions.
# ---------------------------------------------------------------------------

# Assumed average speed to turn distance into an ETA (km per minute).
_SPEED_KM_PER_MIN = 0.5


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

    def _transition(self, target: RideState) -> None:
        if target not in _LEGAL_TRANSITIONS[self.state]:
            raise ValueError(
                f"illegal transition {self.state.name} -> {target.name}")
        self.state = target

    def assign(self, driver: Driver) -> None:
        self._transition(RideState.ASSIGNED)
        self.driver = driver

    def start(self) -> None:
        self._transition(RideState.STARTED)

    def complete(self) -> float:
        self._transition(RideState.COMPLETED)
        self.fare = round(
            self.pricing.price(self.trip_distance_km, self.trip_minutes), 2)
        return self.fare

    def cancel(self) -> None:
        self._transition(RideState.CANCELLED)


# ---------------------------------------------------------------------------
# Matching — Strategy. Each policy ranks available drivers differently.
# ---------------------------------------------------------------------------

class MatchingStrategy(ABC):
    @abstractmethod
    def choose(self, pickup: Location,
               drivers: list[Driver]) -> Driver | None: ...


class NearestDriverStrategy(MatchingStrategy):
    def choose(self, pickup, drivers):
        available = [d for d in drivers if d.available]
        if not available:
            return None
        return min(available, key=lambda d: d.location.manhattan(pickup))


class HighestRatedStrategy(MatchingStrategy):
    def choose(self, pickup, drivers):
        available = [d for d in drivers if d.available]
        if not available:
            return None
        return max(available, key=lambda d: d.rating)


class SoonestArrivalStrategy(MatchingStrategy):
    """Lowest ETA = distance / speed. With a single speed this ties to
    nearest, but it's a distinct policy: ETA could weigh traffic per driver."""

    def choose(self, pickup, drivers):
        available = [d for d in drivers if d.available]
        if not available:
            return None
        return min(
            available,
            key=lambda d: d.location.manhattan(pickup) / _SPEED_KM_PER_MIN)


# ---------------------------------------------------------------------------
# Booking service (Facade) — coordinates matching + lifecycle + availability.
# Closed for modification: it only talks to the Strategy interfaces.
# ---------------------------------------------------------------------------

class NoDriverAvailableError(Exception):
    pass


class RideBookingService:
    def __init__(self, drivers: list[Driver],
                 matcher: MatchingStrategy,
                 default_pricing: PricingStrategy):
        self._drivers = list(drivers)
        self._matcher = matcher
        self._default_pricing = default_pricing
        self._rides: dict[str, Ride] = {}
        self._counter = 0

    def set_matcher(self, matcher: MatchingStrategy) -> None:
        """Swap the matching policy at runtime (interviewer's favourite ask)."""
        self._matcher = matcher

    def request_ride(self, rider: Rider, pickup: Location, drop: Location,
                     pricing: PricingStrategy | None = None) -> Ride:
        self._counter += 1
        ride = Ride(
            ride_id=f"R-{self._counter:04d}",
            rider=rider, pickup=pickup, drop=drop,
            pricing=pricing or self._default_pricing,
        )
        self._rides[ride.ride_id] = ride

        driver = self._matcher.choose(pickup, self._drivers)
        if driver is None:
            ride.cancel()   # nothing to serve it; close it out
            raise NoDriverAvailableError("no available driver near pickup")

        driver.available = False
        ride.assign(driver)
        return ride

    def start_ride(self, ride_id: str) -> None:
        self._rides[ride_id].start()

    def complete_ride(self, ride_id: str) -> float:
        ride = self._rides[ride_id]
        fare = ride.complete()
        self._free_driver(ride)
        return fare

    def cancel_ride(self, ride_id: str) -> None:
        ride = self._rides[ride_id]
        ride.cancel()
        self._free_driver(ride)

    def _free_driver(self, ride: Ride) -> None:
        if ride.driver is not None:
            ride.driver.available = True

    def available_driver_count(self) -> int:
        return sum(1 for d in self._drivers if d.available)


# ---------------------------------------------------------------------------
# Demo driver: happy path + no-driver + cancel + strategy swap. Assert-checked.
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 70)
    print("Day 63 — Ride-Hailing / Cab Booking (Ola / Uber / Rapido style)")
    print("=" * 70)

    drivers = [
        Driver("D1", Location(0, 0), rating=4.2),
        Driver("D2", Location(2, 1), rating=4.9),
        Driver("D3", Location(10, 10), rating=4.5),
    ]
    service = RideBookingService(
        drivers,
        matcher=NearestDriverStrategy(),
        default_pricing=StandardPricing(),
    )
    rider = Rider("U1", Location(1, 1))

    # --- Case 1: happy path, nearest driver, full lifecycle ------------------
    ride = service.request_ride(rider, pickup=Location(1, 1),
                                drop=Location(4, 5))
    print(f"\nCase 1: requested {ride.ride_id}, assigned {ride.driver.driver_id}")
    # Nearest to (1,1): D1 dist=2, D2 dist=1 -> D2 wins.
    assert ride.driver.driver_id == "D2", ride.driver.driver_id
    assert ride.state is RideState.ASSIGNED
    assert not ride.driver.available          # driver went busy
    assert service.available_driver_count() == 2

    service.start_ride(ride.ride_id)
    assert ride.state is RideState.STARTED
    fare = service.complete_ride(ride.ride_id)
    print(f"  completed {ride.ride_id}, fare={fare}")
    # distance = |1-4|+|1-5| = 7km; minutes = 7/0.5 = 14.
    # fare = 30 + 12*7 + 1.5*14 = 30 + 84 + 21 = 135.0
    assert ride.state is RideState.COMPLETED
    assert fare == 135.0, fare
    assert ride.driver.available              # freed on completion
    assert service.available_driver_count() == 3

    # --- Case 2: illegal transition is rejected ------------------------------
    ride2 = service.request_ride(rider, Location(1, 1), Location(2, 2))
    try:
        service.complete_ride(ride2.ride_id)  # STARTED never happened
        raise AssertionError("expected illegal-transition error")
    except ValueError as e:
        print(f"\nCase 2: illegal transition correctly blocked -> {e}")
    service.cancel_ride(ride2.ride_id)        # clean up, frees the driver
    assert ride2.state is RideState.CANCELLED

    # --- Case 3: cancellation frees the driver -------------------------------
    ride3 = service.request_ride(rider, Location(1, 1), Location(9, 9))
    busy_driver = ride3.driver.driver_id
    assert not ride3.driver.available
    service.cancel_ride(ride3.ride_id)
    print(f"\nCase 3: cancelled {ride3.ride_id}, driver {busy_driver} freed")
    assert ride3.state is RideState.CANCELLED
    assert ride3.driver.available
    assert service.available_driver_count() == 3

    # --- Case 4: no driver available -----------------------------------------
    for d in drivers:
        d.available = False
    try:
        service.request_ride(rider, Location(1, 1), Location(3, 3))
        raise AssertionError("expected NoDriverAvailableError")
    except NoDriverAvailableError as e:
        print(f"\nCase 4: no-driver case handled -> {e}")
    for d in drivers:
        d.available = True

    # --- Case 5: SURGE pricing decorator -------------------------------------
    surge = SurgePricing(StandardPricing(), multiplier=2.0)
    ride5 = service.request_ride(rider, Location(1, 1), Location(4, 5),
                                 pricing=surge)
    service.start_ride(ride5.ride_id)
    surged = service.complete_ride(ride5.ride_id)
    print(f"\nCase 5: surge x2 fare={surged} (base was 135.0)")
    assert surged == 270.0, surged     # 135.0 * 2.0

    # --- Case 6: swap matching strategy to highest-rated (OCP) ---------------
    service.set_matcher(HighestRatedStrategy())
    ride6 = service.request_ride(rider, Location(5, 5), Location(6, 6))
    print(f"\nCase 6: highest-rated matcher picked {ride6.driver.driver_id} "
          f"(rating {ride6.driver.rating})")
    # D2 has the top rating (4.9) even though it isn't the closest to (5,5).
    assert ride6.driver.driver_id == "D2", ride6.driver.driver_id
    service.cancel_ride(ride6.ride_id)

    # Soonest-arrival strategy also resolves without any service change.
    service.set_matcher(SoonestArrivalStrategy())
    ride7 = service.request_ride(rider, Location(0, 0), Location(1, 0))
    assert ride7.driver.driver_id == "D1", ride7.driver.driver_id
    service.cancel_ride(ride7.ride_id)
    print("Case 6b: soonest-arrival matcher works via the same service. OK")

    print("\n" + "=" * 70)
    print("All ride-hailing assertions passed.")
    print("=" * 70)


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# 1. The two things interviewers mutate live — matching policy and pricing —
#    are each behind a Strategy interface. set_matcher() and passing a pricing
#    object prove the service is closed for modification (OCP).
# 2. SurgePricing is a Decorator, not a subclass of StandardPricing. It wraps
#    ANY PricingStrategy, so "surge on a pooled fare" composes for free instead
#    of exploding into StandardSurge / PoolSurge / ... classes.
# 3. The ride lifecycle is a real state machine with a transition table;
#    completing an un-started ride raises instead of silently charging. Encoding
#    legality in data (_LEGAL_TRANSITIONS) beats scattered if-checks.
# 4. Driver availability is flipped in exactly two places (assign / free), and
#    both COMPLETE and CANCEL route through _free_driver — so a cancelled ride
#    can never strand a driver as permanently busy.
# 5. The design already accommodates the common live extensions: scheduled
#    rides reuse the same matcher later; pooling adds a PooledRide + pool
#    pricing because Ride is composed with a PricingStrategy, not welded to one.

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru: State pattern — ride lifecycle
#   (requested->matched->ongoing->done) as a state machine —
#   https://refactoring.guru/design-patterns/state
# - Refactoring.Guru: Observer pattern — pushing status changes to rider and
#   driver as events —
#   https://refactoring.guru/design-patterns/observer
# =============================================================================
