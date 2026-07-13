"""
=============================================================================
PROBLEM 1: Parking Lot System — Design Guide
=============================================================================

A classic LLD interview problem. Design an object-oriented parking lot.

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Parking lot has multiple floors, each with multiple spots
  - Spot types: Compact, Regular, Large (for motorcycles, cars, trucks)
  - Vehicle types: Motorcycle, Car, Truck
  - Vehicles get assigned the nearest available spot matching their type
  - Track entry/exit times and calculate fees
  - Display available spots per floor/type

Non-Functional:
  - Thread-safe (concurrent entry/exit)
  - Extensible (new vehicle/spot types)

=============================================================================
KEY CLASSES & RELATIONSHIPS
=============================================================================

  ParkingLot (Singleton or DI)
    └── Floor[] (Composite-like)
         └── ParkingSpot[] (Strategy for assignment)
              └── Vehicle (parked here)

  Vehicle (ABC) → Motorcycle, Car, Truck
  ParkingSpot (ABC) → CompactSpot, RegularSpot, LargeSpot
  Ticket → links vehicle, spot, entry time
  PricingStrategy → hourly, flat rate, etc.
  ParkingLot → facade for the whole system

=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Strategy      → pricing (hourly, flat, weekend)
  Factory       → create spots/vehicles
  Singleton     → ParkingLot instance (or use DI)
  Observer      → notify when lot is full/available
  Enum          → VehicleType, SpotType

=============================================================================
CLASS DESIGN
=============================================================================
"""

from abc import ABC, abstractmethod
from enum import Enum, auto
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


# --- Enums ---

class VehicleType(Enum):
    MOTORCYCLE = auto()
    CAR = auto()
    TRUCK = auto()


class SpotType(Enum):
    COMPACT = auto()
    REGULAR = auto()
    LARGE = auto()


# Mapping: which vehicle fits which spot
VEHICLE_SPOT_MAP = {
    VehicleType.MOTORCYCLE: [SpotType.COMPACT, SpotType.REGULAR, SpotType.LARGE],
    VehicleType.CAR: [SpotType.REGULAR, SpotType.LARGE],
    VehicleType.TRUCK: [SpotType.LARGE],
}


# --- Vehicle ---

@dataclass
class Vehicle:
    license_plate: str
    vehicle_type: VehicleType


# --- Parking Spot ---

@dataclass
class ParkingSpot:
    spot_id: str
    spot_type: SpotType
    floor: int
    vehicle: Optional[Vehicle] = None

    @property
    def is_available(self) -> bool:
        return self.vehicle is None

    def park(self, vehicle: Vehicle):
        if not self.is_available:
            raise ValueError(f"Spot {self.spot_id} is occupied")
        if self.spot_type not in VEHICLE_SPOT_MAP.get(vehicle.vehicle_type, []):
            raise ValueError(f"{vehicle.vehicle_type} cannot fit in {self.spot_type}")
        self.vehicle = vehicle

    def unpark(self) -> Vehicle:
        if self.is_available:
            raise ValueError(f"Spot {self.spot_id} is empty")
        vehicle = self.vehicle
        self.vehicle = None
        return vehicle


# --- Ticket ---

@dataclass
class Ticket:
    ticket_id: str
    vehicle: Vehicle
    spot: ParkingSpot
    entry_time: datetime = field(default_factory=datetime.now)
    exit_time: Optional[datetime] = None

    @property
    def duration_hours(self) -> float:
        end = self.exit_time or datetime.now()
        delta = end - self.entry_time
        return delta.total_seconds() / 3600


# --- Pricing Strategy ---

class PricingStrategy(ABC):
    """
    WHY DO WE NEED THIS?
    Pricing is a policy that changes independently of parking: hourly today, a
    flat weekend rate tomorrow, event surge pricing later. Bake the formula into
    ParkingLot and every new scheme edits the core class and risks breaking
    unpark(). Behind this interface the lot only calls calculate(ticket); the
    HourlyPricing and FlatRatePricing below are swapped in at construction, so a
    new policy is a new subclass, not a lot rewrite.
    """
    @abstractmethod
    def calculate(self, ticket: Ticket) -> float:
        pass


class HourlyPricing(PricingStrategy):
    RATES = {
        SpotType.COMPACT: 2.0,
        SpotType.REGULAR: 3.0,
        SpotType.LARGE: 5.0,
    }

    def calculate(self, ticket):
        rate = self.RATES.get(ticket.spot.spot_type, 3.0)
        hours = max(1, ticket.duration_hours)  # minimum 1 hour
        return rate * hours


class FlatRatePricing(PricingStrategy):
    def __init__(self, rate: float = 10.0):
        self._rate = rate

    def calculate(self, ticket):
        return self._rate


# --- Parking Floor ---

class ParkingFloor:
    def __init__(self, floor_number: int, spots: list[ParkingSpot]):
        self.floor_number = floor_number
        self._spots = spots

    def find_available_spot(self, vehicle_type: VehicleType) -> Optional[ParkingSpot]:
        valid_types = VEHICLE_SPOT_MAP.get(vehicle_type, [])
        for spot in self._spots:
            if spot.is_available and spot.spot_type in valid_types:
                return spot
        return None

    def available_count(self, spot_type: SpotType = None) -> int:
        return sum(1 for s in self._spots
                   if s.is_available and (spot_type is None or s.spot_type == spot_type))

    def display(self):
        for st in SpotType:
            count = self.available_count(st)
            total = sum(1 for s in self._spots if s.spot_type == st)
            print(f"    {st.name}: {count}/{total} available")


# --- Parking Lot (Facade) ---

class ParkingLot:
    def __init__(self, name: str, floors: list[ParkingFloor],
                 pricing: PricingStrategy):
        self.name = name
        self._floors = floors
        self._pricing = pricing
        self._active_tickets: dict[str, Ticket] = {}
        self._ticket_counter = 0

    def park_vehicle(self, vehicle: Vehicle) -> Ticket:
        for floor in self._floors:
            spot = floor.find_available_spot(vehicle.vehicle_type)
            if spot:
                spot.park(vehicle)
                self._ticket_counter += 1
                ticket = Ticket(
                    ticket_id=f"T-{self._ticket_counter:04d}",
                    vehicle=vehicle,
                    spot=spot,
                )
                self._active_tickets[ticket.ticket_id] = ticket
                return ticket
        raise ValueError("No available spot for this vehicle")

    def unpark_vehicle(self, ticket_id: str) -> float:
        ticket = self._active_tickets.pop(ticket_id, None)
        if not ticket:
            raise ValueError(f"Invalid ticket: {ticket_id}")
        ticket.exit_time = datetime.now()
        ticket.spot.unpark()
        return self._pricing.calculate(ticket)

    def display_availability(self):
        print(f"\n{self.name} — Availability:")
        for floor in self._floors:
            print(f"  Floor {floor.floor_number}:")
            floor.display()


"""
=============================================================================
DESIGN DECISIONS EXPLAINED
=============================================================================

1. VehicleType enum + VEHICLE_SPOT_MAP → avoids instanceof checks
2. PricingStrategy (Strategy pattern) → swap pricing without touching ParkingLot
3. ParkingLot is a Facade → single entry point for park/unpark
4. Spots hold vehicle reference → simple state tracking
5. Ticket as a data class → immutable-ish record of the transaction

TWO HONEST CAVEATS (the requirements above promise more than this code delivers —
in an interview, SAY this out loud; hand-waving the gap is what loses points):

  A. "NEAREST spot" is actually FIRST-FIT, not nearest.
     `find_available_spot` returns the first available matching spot in list
     order, scanning floors in list order. That's only "nearest" if you PRE-SORT
     each floor's `_spots` by walking distance from the entrance/elevator and
     order `_floors` ground-first — then first-fit == nearest-fit for free. True
     distance-aware assignment would instead score every candidate spot by a
     distance function and take the min (a Strategy, like pricing) — worth it
     only if spots aren't cleanly orderable up front. This file takes the
     pre-sorted shortcut; the demo's spot lists are already in that order.

  B. "THREAD-SAFE (concurrent entry/exit)" is a stated NFR that is NOT
     implemented. `park_vehicle` does a check-then-act: it finds an available
     spot, then calls `spot.park()`. With two threads, BOTH can see the same
     spot as available before either parks — a classic TOCTOU race. The loser
     hits `park()`'s `ValueError` (occupied) at best, or silently overwrites
     `spot.vehicle` if that guard were absent. The fix is to make find-and-claim
     ATOMIC: hold a `threading.Lock` (one per lot, or finer-grained per floor)
     around the find→park section, or CAS the spot's `vehicle` field. We leave
     it single-threaded here for clarity; the concurrency-safe version of exactly
     this pattern is built in phase 10 (see the thread-safe pool days).

EXTENSIONS:
  - Add Observer for "lot full" notifications
  - Add handicapped spots with priority
  - Add EV charging spots
  - Add multi-level spot assignment strategies
  - Add payment integration
"""

if __name__ == "__main__":
    spots_f1 = [
        ParkingSpot(f"F1-C{i}", SpotType.COMPACT, 1) for i in range(5)
    ] + [
        ParkingSpot(f"F1-R{i}", SpotType.REGULAR, 1) for i in range(10)
    ] + [
        ParkingSpot(f"F1-L{i}", SpotType.LARGE, 1) for i in range(3)
    ]

    spots_f2 = [
        ParkingSpot(f"F2-R{i}", SpotType.REGULAR, 2) for i in range(10)
    ] + [
        ParkingSpot(f"F2-L{i}", SpotType.LARGE, 2) for i in range(5)
    ]

    lot = ParkingLot(
        "Downtown Parking",
        [ParkingFloor(1, spots_f1), ParkingFloor(2, spots_f2)],
        HourlyPricing(),
    )

    lot.display_availability()

    car = Vehicle("ABC-123", VehicleType.CAR)
    truck = Vehicle("XYZ-789", VehicleType.TRUCK)
    bike = Vehicle("MOT-001", VehicleType.MOTORCYCLE)

    t1 = lot.park_vehicle(car)
    t2 = lot.park_vehicle(truck)
    t3 = lot.park_vehicle(bike)
    print(f"\nParked: {t1.ticket_id} ({car.license_plate}) at {t1.spot.spot_id}")
    print(f"Parked: {t2.ticket_id} ({truck.license_plate}) at {t2.spot.spot_id}")
    print(f"Parked: {t3.ticket_id} ({bike.license_plate}) at {t3.spot.spot_id}")

    lot.display_availability()

    fee = lot.unpark_vehicle(t1.ticket_id)
    print(f"\nUnparked {car.license_plate}: fee = ${fee:.2f}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: swap pricing policies (hourly, flat,
#   weekend) without touching the lot
#   https://refactoring.guru/design-patterns/strategy
# - Refactoring.Guru -- Factory Method: create spot/vehicle objects
#   behind a factory seam
#   https://refactoring.guru/design-patterns/factory-method
# - Refactoring.Guru -- Singleton: one lot instance, and why DI is
#   often the better choice
#   https://refactoring.guru/design-patterns/singleton
# =============================================================================
