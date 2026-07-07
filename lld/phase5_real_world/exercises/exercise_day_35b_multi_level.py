"""
Phase 5, Problem 1 (Variant): Multi-Level Parking Lot System
Key Patterns: Strategy, Singleton, Factory, Composite (Lot → Floors → Spots)

Design a multi-level parking lot that:
- Models each level/floor as a first-class entity with its own spots
- Has multiple floors, each with spots of different sizes (small, medium, large)
- Supports different vehicle types (motorcycle, car, bus)
- Assigns spots by level (e.g. lowest floor first, or configurable strategy)
- Tracks available/occupied spots per floor and globally
- Calculates parking fees based on duration
"""

# ============================================================================
# MULTI-LEVEL PARKING LOT DESIGN
# ============================================================================
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, Protocol


class VehicleSize(Enum):
    MOTORCYCLE = 1
    CAR = 2
    BUS = 3


class SpotSize(Enum):
    SMALL = 1
    MEDIUM = 2
    LARGE = 3


SIZE_MAPPING = {
    VehicleSize.MOTORCYCLE: [SpotSize.SMALL, SpotSize.MEDIUM, SpotSize.LARGE],
    VehicleSize.CAR: [SpotSize.MEDIUM, SpotSize.LARGE],
    VehicleSize.BUS: [SpotSize.LARGE],
}


# ---------------------------------------------------------------------------
# Core entities
# ---------------------------------------------------------------------------

@dataclass
class Vehicle:
    license_plate: str
    size: VehicleSize


@dataclass
class ParkingSpot:
    spot_id: str
    size: SpotSize
    vehicle: Optional[Vehicle] = None

    @property
    def is_available(self) -> bool:
        return self.vehicle is None

    def park(self, vehicle: Vehicle) -> None:
        if not self.is_available:
            raise ValueError(f"Spot {self.spot_id} is occupied")
        self.vehicle = vehicle

    def remove_vehicle(self) -> Optional[Vehicle]:
        v = self.vehicle
        self.vehicle = None
        return v


# ---------------------------------------------------------------------------
# Level / Floor (multi-level core)
# ---------------------------------------------------------------------------

class ParkingFloor:
    """One level in the parking lot with its own set of spots."""

    def __init__(self, floor_number: int, name: Optional[str] = None):
        self.floor_number = floor_number
        self.name = name or f"Floor-{floor_number}"
        self._spots: list[ParkingSpot] = []

    def add_spots(self, small: int = 0, medium: int = 0, large: int = 0) -> None:
        base = f"F{self.floor_number}"
        for i in range(small):
            self._spots.append(ParkingSpot(f"{base}-S{i}", SpotSize.SMALL))
        for i in range(medium):
            self._spots.append(ParkingSpot(f"{base}-M{i}", SpotSize.MEDIUM))
        for i in range(large):
            self._spots.append(ParkingSpot(f"{base}-L{i}", SpotSize.LARGE))

    def find_spot(self, vehicle: Vehicle) -> Optional[ParkingSpot]:
        allowed = SIZE_MAPPING.get(vehicle.size, [])
        for spot in self._spots:
            if spot.is_available and spot.size in allowed:
                return spot
        return None

    def available_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for spot in self._spots:
            if spot.is_available:
                key = spot.size.name
                counts[key] = counts.get(key, 0) + 1
        return counts

    @property
    def spots(self) -> list[ParkingSpot]:
        return self._spots

    @property
    def total_spots(self) -> int:
        return len(self._spots)

    @property
    def available_count(self) -> int:
        return sum(1 for s in self._spots if s.is_available)

    def __repr__(self) -> str:
        return f"ParkingFloor({self.floor_number}, {self.available_count}/{self.total_spots} available)"


# ---------------------------------------------------------------------------
# Spot selection strategy (which floor to use when multiple have space)
# ---------------------------------------------------------------------------

class SpotSelectionStrategy(Protocol):
    """Strategy for choosing which floor to assign a vehicle to."""

    def select_floor(self, vehicle: Vehicle, floors: list[ParkingFloor]) -> Optional[ParkingFloor]:
        ...


class LowestFloorFirstStrategy:
    """Fill from ground floor upward."""

    def select_floor(self, vehicle: Vehicle, floors: list[ParkingFloor]) -> Optional[ParkingFloor]:
        for f in sorted(floors, key=lambda x: x.floor_number):
            if f.find_spot(vehicle) is not None:
                return f
        return None


class HighestFloorFirstStrategy:
    """Fill from top floor downward (e.g. to keep ground floor free)."""

    def select_floor(self, vehicle: Vehicle, floors: list[ParkingFloor]) -> Optional[ParkingFloor]:
        for f in sorted(floors, key=lambda x: x.floor_number, reverse=True):
            if f.find_spot(vehicle) is not None:
                return f
        return None


# ---------------------------------------------------------------------------
# Pricing strategy (same idea as flat design)
# ---------------------------------------------------------------------------

class PricingStrategy(Protocol):
    def calculate(self, hours: float) -> float:
        ...


class HourlyPricing:
    def __init__(self, rate_per_hour: float = 5.0):
        self._rate = rate_per_hour

    def calculate(self, hours: float) -> float:
        return max(1.0, hours) * self._rate


class FlatDailyPricing:
    def __init__(self, daily_rate: float = 30.0):
        self._rate = daily_rate

    def calculate(self, hours: float) -> float:
        days = max(1, -(-int(hours) // 24))
        return days * self._rate


# ---------------------------------------------------------------------------
# Ticket
# ---------------------------------------------------------------------------

@dataclass
class ParkingTicket:
    ticket_id: str
    vehicle: Vehicle
    spot: ParkingSpot
    floor: ParkingFloor
    entry_time: datetime = field(default_factory=datetime.now)
    exit_time: Optional[datetime] = None

    @property
    def duration_hours(self) -> float:
        end = self.exit_time or datetime.now()
        return (end - self.entry_time).total_seconds() / 3600


# ---------------------------------------------------------------------------
# Multi-level parking lot (Singleton)
# ---------------------------------------------------------------------------

class MultiLevelParkingLot:
    """Parking lot composed of multiple floors. Uses Strategy for pricing and spot selection."""

    _instance: Optional["MultiLevelParkingLot"] = None

    def __new__(cls, *args, **kwargs) -> "MultiLevelParkingLot":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(
        self,
        name: str = "Multi-Level Lot",
        pricing: Optional[PricingStrategy] = None,
        spot_strategy: Optional[SpotSelectionStrategy] = None,
    ):
        if getattr(self, "_initialized", False):
            return
        self._name = name
        self._floors: list[ParkingFloor] = []
        self._active_tickets: dict[str, ParkingTicket] = {}
        self._pricing = pricing or HourlyPricing()
        self._spot_strategy = spot_strategy or LowestFloorFirstStrategy()
        self._ticket_counter = 0
        self._initialized = True

    def add_floor(self, floor_number: int, small: int = 10, medium: int = 10, large: int = 5) -> ParkingFloor:
        floor = ParkingFloor(floor_number)
        floor.add_spots(small=small, medium=medium, large=large)
        self._floors.append(floor)
        return floor

    def park_vehicle(self, vehicle: Vehicle) -> ParkingTicket:
        floor = self._spot_strategy.select_floor(vehicle, self._floors)
        if floor is None:
            raise ValueError(f"No available spot for {vehicle.size.name} on any floor")

        spot = floor.find_spot(vehicle)
        if spot is None:
            raise ValueError(f"No spot on {floor.name} for {vehicle.size.name}")

        spot.park(vehicle)
        self._ticket_counter += 1
        ticket = ParkingTicket(
            ticket_id=f"TKT-{self._ticket_counter:04d}",
            vehicle=vehicle,
            spot=spot,
            floor=floor,
        )
        self._active_tickets[vehicle.license_plate] = ticket
        return ticket

    def remove_vehicle(self, license_plate: str) -> tuple[ParkingTicket, float]:
        ticket = self._active_tickets.pop(license_plate, None)
        if not ticket:
            raise ValueError(f"No active ticket for {license_plate}")

        ticket.exit_time = datetime.now()
        ticket.spot.remove_vehicle()
        fee = self._pricing.calculate(ticket.duration_hours)
        return ticket, fee

    def available_spots_global(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for floor in self._floors:
            for size, cnt in floor.available_counts().items():
                counts[size] = counts.get(size, 0) + cnt
        return counts

    def available_spots_per_floor(self) -> dict[int, dict[str, int]]:
        return {f.floor_number: f.available_counts() for f in self._floors}

    def __repr__(self) -> str:
        total = sum(f.total_spots for f in self._floors)
        available = sum(f.available_count for f in self._floors)
        return f"MultiLevelParkingLot('{self._name}', {len(self._floors)} floors, {available}/{total} available)"


# ============================================================================
# DEMO
# ============================================================================

def _verify():
    """Self-verifying asserts of multi-level parking behavior vs spec."""
    MultiLevelParkingLot._instance = None
    lot = MultiLevelParkingLot(
        "Verify Multi",
        pricing=HourlyPricing(rate_per_hour=3.0),
        spot_strategy=LowestFloorFirstStrategy(),
    )
    # Floor 1 has a single car-capable spot (MEDIUM); floor 2 has the rest.
    lot.add_floor(1, small=1, medium=1, large=0)
    lot.add_floor(2, small=1, medium=1, large=1)

    # Singleton.
    assert MultiLevelParkingLot("Other") is lot

    # Global vs per-floor accounting.
    assert lot.available_spots_global() == {"SMALL": 2, "MEDIUM": 2, "LARGE": 1}
    per = lot.available_spots_per_floor()
    assert per[1] == {"SMALL": 1, "MEDIUM": 1}
    assert per[2] == {"SMALL": 1, "MEDIUM": 1, "LARGE": 1}

    # LowestFloorFirst: first car goes to floor 1's only MEDIUM spot.
    t1 = lot.park_vehicle(Vehicle("C-1", VehicleSize.CAR))
    assert t1.floor.floor_number == 1, t1.floor.floor_number
    assert t1.spot.size == SpotSize.MEDIUM
    # Floor 1 has no car-capable spot left -> second car spills to floor 2.
    t2 = lot.park_vehicle(Vehicle("C-2", VehicleSize.CAR))
    assert t2.floor.floor_number == 2, t2.floor.floor_number

    # Motorcycle takes smallest available spot on lowest floor (floor 1 SMALL).
    t3 = lot.park_vehicle(Vehicle("M-1", VehicleSize.MOTORCYCLE))
    assert t3.floor.floor_number == 1 and t3.spot.size == SpotSize.SMALL

    # Global count reflects three parked vehicles (5 total - 3 = 2 free).
    g = lot.available_spots_global()
    assert sum(g.values()) == 5 - 3, g

    # Removal frees the spot and returns the hourly fee.
    _, fee = lot.remove_vehicle("C-1")
    assert abs(fee - 3.0) < 1e-6, fee
    assert lot.available_spots_per_floor()[1].get("MEDIUM", 0) == 1

    # HighestFloorFirst strategy prefers the top floor.
    MultiLevelParkingLot._instance = None
    top_lot = MultiLevelParkingLot("Top", spot_strategy=HighestFloorFirstStrategy())
    top_lot.add_floor(1, small=1)
    top_lot.add_floor(2, small=1)
    t = top_lot.park_vehicle(Vehicle("M-9", VehicleSize.MOTORCYCLE))
    assert t.floor.floor_number == 2, t.floor.floor_number

    MultiLevelParkingLot._instance = None


if __name__ == "__main__":
    MultiLevelParkingLot._instance = None
    lot = MultiLevelParkingLot(
        "City Center Multi-Level",
        pricing=HourlyPricing(rate_per_hour=3.0),
        spot_strategy=LowestFloorFirstStrategy(),
    )
    lot.add_floor(1, small=5, medium=5, large=2)
    lot.add_floor(2, small=5, medium=5, large=2)
    lot.add_floor(3, small=3, medium=4, large=1)

    print(lot)
    print("Available (global):", lot.available_spots_global())
    print("Available per floor:", lot.available_spots_per_floor())

    vehicles = [
        Vehicle("ABC-123", VehicleSize.CAR),
        Vehicle("DEF-456", VehicleSize.MOTORCYCLE),
        Vehicle("GHI-789", VehicleSize.BUS),
    ]

    for v in vehicles:
        ticket = lot.park_vehicle(v)
        print(f"Parked {v.license_plate} ({v.size.name}) at {ticket.spot.spot_id} on {ticket.floor.name}")

    print(f"\n{lot}")
    print("Available per floor:", lot.available_spots_per_floor())

    for v in vehicles:
        ticket, fee = lot.remove_vehicle(v.license_plate)
        print(f"Removed {v.license_plate}: ${fee:.2f} (duration: {ticket.duration_hours:.2f}h)")

    _verify()
    print("[OK] exercise_day_35b_multi_level.py verification passed")
