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
            # Arrival opens the doors; DoorOpenState decides Idle-vs-Move
            # next. Don't fall through to the idle check below or we'd
            # clobber DoorOpen when this was the last destination.
            return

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


def _verify():
    """Self-verifying asserts of elevator state machine and dispatch vs spec."""
    # Single elevator, deterministic: request floor 5 from floor 0.
    e = Elevator(0, total_floors=10)
    logger = ArrivalLogger()
    e.add_observer(logger)

    assert isinstance(e.state, IdleState)
    e.request_floor(5)
    assert e.direction == Direction.UP
    assert isinstance(e.state, MovingState)
    assert 5 in e.destinations

    # Step upward; after 5 ticks it reaches floor 5 and opens doors.
    for _ in range(5):
        e.step()
    assert e.current_floor == 5, e.current_floor
    assert isinstance(e.state, DoorOpenState)
    # Observer fired exactly once on arrival.
    assert logger.log == [(0, 5)], logger.log
    assert 5 not in e.destinations

    # Doors close after 2 ticks; with no pending destinations -> Idle.
    e.step()
    e.step()
    assert isinstance(e.state, IdleState)
    assert e.direction == Direction.IDLE

    # Serves multiple requests in travel order (both above current floor).
    e2 = Elevator(1, total_floors=10)
    log2 = ArrivalLogger()
    e2.add_observer(log2)
    e2.request_floor(3)   # sets direction UP
    e2.request_floor(6)
    # Run enough ticks to serve both, accounting for door-open pauses.
    for _ in range(20):
        e2.step()
    served = [floor for _id, floor in log2.log]
    assert served == [3, 6], served  # arrives at 3 before 6

    # Dispatch Strategy: nearest elevator wins.
    a = Elevator("A"); a.current_floor = 2
    b = Elevator("B"); b.current_floor = 9
    chosen = NearestElevatorStrategy().select_elevator([a, b], target_floor=3)
    assert chosen is a
    # Least-busy strategy picks the elevator with fewer destinations.
    a.destinations = {1, 2, 3}
    b.destinations = {8}
    assert LeastBusyStrategy().select_elevator([a, b], 5) is b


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

    _verify()
    print("[OK] exercise_day_37.py verification passed")
