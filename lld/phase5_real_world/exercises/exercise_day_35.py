"""
Phase 5, Problem 1: Parking Lot System
Key Patterns: Strategy, Singleton, Factory

Design a parking lot system that:
- Has multiple floors, each with spots of different sizes (small, medium, large)
- Supports different vehicle types (motorcycle, car, bus)
- Assigns spots based on vehicle size (Strategy)
- Tracks available/occupied spots
- Calculates parking fees based on duration
"""
from __future__ import annotations

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: Which pattern is best for different parking fee calculations (hourly, daily, monthly)?
# A) Observer   B) Strategy   C) Singleton   D) Composite

# Q2: Which pattern ensures a single ParkingLot manager instance?
# A) Factory    B) Builder    C) Singleton    D) Adapter

# Q3: Which pattern creates the right Ticket based on vehicle type?
# A) Strategy   B) Observer   C) Singleton    D) Factory Method

# Answers: Q1-B, Q2-C, Q3-D


# ============================================================================
# SOLUTION
# ============================================================================
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Protocol


class VehicleSize(Enum):
    MOTORCYCLE = 1
    CAR = 2
    BUS = 3


class SpotSize(Enum):
    SMALL = 1
    MEDIUM = 2
    LARGE = 3


@dataclass
class Vehicle:
    license_plate: str
    size: VehicleSize


@dataclass
class ParkingSpot:
    spot_id: str
    floor: int
    size: SpotSize
    vehicle: Vehicle | None = None

    @property
    def is_available(self):
        return self.vehicle is None

    def park(self, vehicle):
        if not self.is_available:
            raise ValueError(f"Spot {self.spot_id} is occupied")
        self.vehicle = vehicle

    def remove_vehicle(self):
        vehicle = self.vehicle
        self.vehicle = None
        return vehicle


class PricingStrategy(Protocol):
    def calculate(self, hours: float) -> float:
        ...


class HourlyPricing:
    def __init__(self, rate_per_hour=5.0):
        self._rate = rate_per_hour

    def calculate(self, hours: float) -> float:
        return max(1, hours) * self._rate


class FlatDailyPricing:
    def __init__(self, daily_rate=30.0):
        self._rate = daily_rate

    def calculate(self, hours: float) -> float:
        days = max(1, -(-int(hours) // 24))
        return days * self._rate


@dataclass
class ParkingTicket:
    ticket_id: str
    vehicle: Vehicle
    spot: ParkingSpot
    entry_time: datetime = field(default_factory=datetime.now)
    exit_time: datetime | None = None

    @property
    def duration_hours(self):
        end = self.exit_time or datetime.now()
        return (end - self.entry_time).total_seconds() / 3600


SIZE_MAPPING = {
    VehicleSize.MOTORCYCLE: [SpotSize.SMALL, SpotSize.MEDIUM, SpotSize.LARGE],
    VehicleSize.CAR: [SpotSize.MEDIUM, SpotSize.LARGE],
    VehicleSize.BUS: [SpotSize.LARGE],
}


class ParkingLot:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, name="Main Lot", pricing=None):
        if self._initialized:
            return
        self._name = name
        self._spots = []
        self._active_tickets = {}
        self._pricing = pricing or HourlyPricing()
        self._ticket_counter = 0
        self._initialized = True

    def add_floor(self, floor_num, small=10, medium=10, large=5):
        for i in range(small):
            self._spots.append(ParkingSpot(f"F{floor_num}-S{i}", floor_num, SpotSize.SMALL))
        for i in range(medium):
            self._spots.append(ParkingSpot(f"F{floor_num}-M{i}", floor_num, SpotSize.MEDIUM))
        for i in range(large):
            self._spots.append(ParkingSpot(f"F{floor_num}-L{i}", floor_num, SpotSize.LARGE))

    def _find_spot(self, vehicle):
        allowed_sizes = SIZE_MAPPING.get(vehicle.size, [])
        for spot in self._spots:
            if spot.is_available and spot.size in allowed_sizes:
                return spot
        return None

    def park_vehicle(self, vehicle):
        spot = self._find_spot(vehicle)
        if not spot:
            raise ValueError(f"No available spot for {vehicle.size.name}")

        spot.park(vehicle)
        self._ticket_counter += 1
        ticket = ParkingTicket(
            ticket_id=f"TKT-{self._ticket_counter:04d}",
            vehicle=vehicle,
            spot=spot,
        )
        self._active_tickets[vehicle.license_plate] = ticket
        return ticket

    def remove_vehicle(self, license_plate):
        ticket = self._active_tickets.pop(license_plate, None)
        if not ticket:
            raise ValueError(f"No active ticket for {license_plate}")

        ticket.exit_time = datetime.now()
        ticket.spot.remove_vehicle()
        fee = self._pricing.calculate(ticket.duration_hours)
        return ticket, fee

    def available_spots(self):
        counts = {}
        for spot in self._spots:
            if spot.is_available:
                counts[spot.size.name] = counts.get(spot.size.name, 0) + 1
        return counts

    def __repr__(self):
        total = len(self._spots)
        available = sum(1 for s in self._spots if s.is_available)
        return f"ParkingLot('{self._name}', {available}/{total} available)"


if __name__ == "__main__":
    ParkingLot._instance = None
    lot = ParkingLot("City Center", HourlyPricing(rate_per_hour=3.0))
    lot.add_floor(1, small=5, medium=5, large=2)
    lot.add_floor(2, small=5, medium=5, large=2)

    print(f"{lot}")
    print(f"Available: {lot.available_spots()}")

    vehicles = [
        Vehicle("ABC-123", VehicleSize.CAR),
        Vehicle("DEF-456", VehicleSize.MOTORCYCLE),
        Vehicle("GHI-789", VehicleSize.BUS),
    ]

    for v in vehicles:
        ticket = lot.park_vehicle(v)
        print(f"Parked {v.license_plate} ({v.size.name}) at {ticket.spot.spot_id}")

    print(f"\n{lot}")
    print(f"Available: {lot.available_spots()}")

    for v in vehicles:
        ticket, fee = lot.remove_vehicle(v.license_plate)
        print(f"Removed {v.license_plate}: ${fee:.2f} (duration: {ticket.duration_hours:.2f}h)")
