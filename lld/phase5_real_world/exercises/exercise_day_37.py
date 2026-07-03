"""
Phase 5, Problem 3: Elevator System
Key Patterns: State, Strategy, Observer

Design an elevator system that:
- Manages multiple elevators in a building
- Each elevator has states: Idle, MovingUp, MovingDown, DoorOpen
- Dispatches the nearest available elevator (Strategy)
- Notifies when elevator arrives at a floor (Observer)
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: Which pattern manages elevator states (Idle, Moving, DoorOpen)?
# A) Strategy   B) State     C) Observer   D) Command

# Q2: Which pattern selects the best elevator for a request?
# A) State      B) Observer  C) Strategy   D) Singleton

# Q3: Which pattern notifies passengers when elevator arrives?
# A) Strategy   B) Command   C) Mediator   D) Observer

# Answers: Q1-B, Q2-C, Q3-D


# ============================================================================
# SOLUTION
# ============================================================================
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class Direction(Enum):
    UP = "UP"
    DOWN = "DOWN"
    IDLE = "IDLE"


@dataclass
class FloorRequest:
    floor: int
    direction: Direction


class ElevatorState(ABC):
    @abstractmethod
    def handle_request(self, elevator, floor):
        pass

    @abstractmethod
    def update(self, elevator):
        pass


class IdleState(ElevatorState):
    def handle_request(self, elevator, floor):
        if floor == elevator.current_floor:
            elevator.state = DoorOpenState()
        elif floor > elevator.current_floor:
            elevator.direction = Direction.UP
            elevator.state = MovingState()
            elevator.destinations.add(floor)
        else:
            elevator.direction = Direction.DOWN
            elevator.state = MovingState()
            elevator.destinations.add(floor)

    def update(self, elevator):
        pass

    def __str__(self):
        return "Idle"


class MovingState(ElevatorState):
    def handle_request(self, elevator, floor):
        elevator.destinations.add(floor)

    def update(self, elevator):
        if elevator.direction == Direction.UP:
            elevator.current_floor += 1
        elif elevator.direction == Direction.DOWN:
            elevator.current_floor -= 1

        if elevator.current_floor in elevator.destinations:
            elevator.destinations.discard(elevator.current_floor)
            elevator.state = DoorOpenState()
            elevator.notify_arrival()

        if not elevator.destinations:
            elevator.direction = Direction.IDLE
            elevator.state = IdleState()

    def __str__(self):
        return "Moving"


class DoorOpenState(ElevatorState):
    def __init__(self):
        self._ticks = 0

    def handle_request(self, elevator, floor):
        elevator.destinations.add(floor)

    def update(self, elevator):
        self._ticks += 1
        if self._ticks >= 2:
            if elevator.destinations:
                next_floor = min(elevator.destinations) if elevator.direction == Direction.UP else max(elevator.destinations)
                if next_floor > elevator.current_floor:
                    elevator.direction = Direction.UP
                elif next_floor < elevator.current_floor:
                    elevator.direction = Direction.DOWN
                elevator.state = MovingState()
            else:
                elevator.direction = Direction.IDLE
                elevator.state = IdleState()

    def __str__(self):
        return "DoorOpen"


class Elevator:
    def __init__(self, elevator_id, total_floors=10):
        self.elevator_id = elevator_id
        self.current_floor = 0
        self.direction = Direction.IDLE
        self.destinations = set()
        self.state = IdleState()
        self._observers = []

    def add_observer(self, observer):
        self._observers.append(observer)

    def notify_arrival(self):
        for observer in self._observers:
            observer.on_arrival(self.elevator_id, self.current_floor)

    def request_floor(self, floor):
        self.state.handle_request(self, floor)

    def step(self):
        self.state.update(self)

    def __repr__(self):
        return f"Elevator({self.elevator_id}, floor={self.current_floor}, state={self.state}, dir={self.direction.value})"


class DispatchStrategy(Protocol):
    def select_elevator(self, elevators: list[Elevator], target_floor: int) -> Elevator:
        ...


class NearestElevatorStrategy:
    def select_elevator(self, elevators, target_floor):
        return min(elevators, key=lambda e: abs(e.current_floor - target_floor))


class LeastBusyStrategy:
    def select_elevator(self, elevators, target_floor):
        return min(elevators, key=lambda e: len(e.destinations))


class ArrivalLogger:
    def __init__(self):
        self.log = []

    def on_arrival(self, elevator_id, floor):
        self.log.append((elevator_id, floor))
        print(f"  [Arrival] Elevator {elevator_id} arrived at floor {floor}")


class ElevatorSystem:
    def __init__(self, num_elevators=3, total_floors=10, strategy=None):
        self._elevators = [Elevator(i, total_floors) for i in range(num_elevators)]
        self._strategy = strategy or NearestElevatorStrategy()
        self._logger = ArrivalLogger()
        for e in self._elevators:
            e.add_observer(self._logger)

    def request(self, floor):
        elevator = self._strategy.select_elevator(self._elevators, floor)
        elevator.request_floor(floor)
        print(f"  [Dispatch] Floor {floor} → Elevator {elevator.elevator_id}")

    def step(self):
        for e in self._elevators:
            e.step()

    def status(self):
        for e in self._elevators:
            print(f"    {e}")


if __name__ == "__main__":
    print("=== Elevator System ===\n")
    system = ElevatorSystem(num_elevators=3, total_floors=10)

    print("Initial status:")
    system.status()

    print("\nRequests:")
    system.request(5)
    system.request(3)
    system.request(8)

    print("\nSimulating steps:")
    for step in range(12):
        system.step()
        if step % 3 == 0:
            print(f"\n  Step {step}:")
            system.status()
