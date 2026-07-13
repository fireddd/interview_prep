"""
=============================================================================
PROBLEM 3: Elevator System — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Building with N floors and M elevators
  - Users can request an elevator from any floor (up/down)
  - Users inside select destination floor
  - Elevator moves to serve requests efficiently
  - Display current state of all elevators

Non-Functional:
  - Efficient scheduling (minimize wait time)
  - Handle concurrent requests
  - Extensible scheduling strategies

=============================================================================
KEY CLASSES
=============================================================================

  ElevatorSystem (Facade)
    ├── Elevator[] → id, current floor, direction, state
    ├── Scheduler (Strategy) → assigns requests to elevators
    │    ├── NearestElevator
    │    ├── SCAN (elevator algorithm)
    │    └── LOOK algorithm
    └── Request → source floor, direction
"""

from abc import ABC, abstractmethod
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Optional


class Direction(Enum):
    UP = auto()
    DOWN = auto()
    IDLE = auto()


class DoorState(Enum):
    OPEN = auto()
    CLOSED = auto()


@dataclass
class Request:
    floor: int
    direction: Direction = Direction.IDLE
    destination: Optional[int] = None


class Elevator:
    def __init__(self, elevator_id: int, min_floor: int = 0, max_floor: int = 10):
        self.id = elevator_id
        self.current_floor = 0
        self.direction = Direction.IDLE
        self.door = DoorState.CLOSED
        self.min_floor = min_floor
        self.max_floor = max_floor
        self._destinations: set[int] = set()

    def add_destination(self, floor: int):
        if self.min_floor <= floor <= self.max_floor:
            self._destinations.add(floor)
            self._update_direction()

    def _update_direction(self):
        """
        Pick a travel direction from the pending destinations.

        GOTCHA (why the naive version stalls): an earlier version only set UP
        when ALL destinations were above and DOWN when ALL were below:

            elif all(d > cur ...): UP
            elif all(d < cur ...): DOWN

        When destinations STRADDLE the current floor (some above AND some below),
        neither `all(...)` holds, so both branches are skipped and `direction`
        silently keeps its previous value. There is a reachable sequence where
        that stale value is IDLE (add the current floor, then floors on both
        sides) — the elevator then sits at IDLE forever with destinations it
        never serves. A latent deadlock hiding behind an `elif`.

        FIX: branch on `above`/`below` independently. In the straddle case, a
        real elevator commits to its current sweep (SCAN): keep going the way it
        was already heading — there's a destination that way — and it will pick
        up the others on the return leg. Only if we're not yet committed to a
        direction do we head toward the nearest destination.
        """
        if not self._destinations:
            self.direction = Direction.IDLE
            return

        above = any(d > self.current_floor for d in self._destinations)
        below = any(d < self.current_floor for d in self._destinations)

        if above and not below:
            self.direction = Direction.UP
        elif below and not above:
            self.direction = Direction.DOWN
        elif above and below:
            # Straddling — commit to the current sweep; if idle, aim at nearest.
            if self.direction not in (Direction.UP, Direction.DOWN):
                nearest = min(self._destinations,
                              key=lambda d: abs(d - self.current_floor))
                self.direction = (Direction.UP if nearest > self.current_floor
                                  else Direction.DOWN)
        # else: the only destination(s) equal the current floor — nothing to
        # travel; step() will serve it this tick, so leaving direction as-is is fine.

    def step(self) -> Optional[int]:
        """Move one floor in current direction. Returns floor if stopped."""
        if not self._destinations:
            return None

        if self.direction == Direction.UP:
            self.current_floor += 1
        elif self.direction == Direction.DOWN:
            self.current_floor -= 1

        if self.current_floor in self._destinations:
            self._destinations.discard(self.current_floor)
            self._update_direction()
            return self.current_floor
        return None

    @property
    def is_idle(self):
        return self.direction == Direction.IDLE

    def distance_to(self, floor: int) -> int:
        return abs(self.current_floor - floor)

    def __repr__(self):
        dest = sorted(self._destinations) if self._destinations else "none"
        return (f"Elevator-{self.id}(floor={self.current_floor}, "
                f"dir={self.direction.name}, dest={dest})")


# --- Scheduling Strategy ---

class SchedulingStrategy(ABC):
    """
    WHY DO WE NEED THIS?
    "Which elevator serves this request?" is the one decision that genuinely
    varies — nearest-elevator today, SCAN tomorrow, an energy-saving policy at
    night, VIP-priority in a hotel. Bake that choice into ElevatorSystem and
    every new algorithm means editing the core dispatcher, re-testing the moving
    and door logic that never changed. It's also the hardest part to unit-test
    when it's tangled with real elevators. Behind this interface the system only
    calls assign(request, elevators) and takes back an Elevator; the algorithm is
    injected at construction. That's why "extensible scheduling strategies" is a
    stated requirement above — NearestElevatorStrategy below is just the first
    implementation, and a new one is a new subclass, not a system rewrite.
    """

    @abstractmethod
    def assign(self, request: Request, elevators: list[Elevator]) -> Elevator:
        pass


class NearestElevatorStrategy(SchedulingStrategy):
    """Assign to nearest idle or same-direction elevator."""
    def assign(self, request, elevators):
        best = None
        best_dist = float("inf")

        for elev in elevators:
            if elev.is_idle:
                dist = elev.distance_to(request.floor)
            elif (elev.direction == Direction.UP and
                  request.direction == Direction.UP and
                  elev.current_floor <= request.floor):
                dist = request.floor - elev.current_floor
            elif (elev.direction == Direction.DOWN and
                  request.direction == Direction.DOWN and
                  elev.current_floor >= request.floor):
                dist = elev.current_floor - request.floor
            else:
                dist = elev.distance_to(request.floor) + 10  # penalty

            if dist < best_dist:
                best_dist = dist
                best = elev
        return best


# --- Elevator System Facade ---

class ElevatorSystem:
    def __init__(self, num_elevators: int, num_floors: int,
                 strategy: SchedulingStrategy = None):
        self._elevators = [
            Elevator(i, 0, num_floors - 1) for i in range(num_elevators)
        ]
        self._strategy = strategy or NearestElevatorStrategy()
        self._num_floors = num_floors

    def request_elevator(self, floor: int, direction: Direction) -> Elevator:
        request = Request(floor, direction)
        elevator = self._strategy.assign(request, self._elevators)
        elevator.add_destination(floor)
        return elevator

    def select_floor(self, elevator_id: int, floor: int):
        self._elevators[elevator_id].add_destination(floor)

    def step_all(self):
        """Simulate one time step for all elevators."""
        for elev in self._elevators:
            arrived = elev.step()
            if arrived is not None:
                print(f"  🔔 {elev} arrived at floor {arrived}")

    def display(self):
        print("\n  Elevator Status:")
        for elev in self._elevators:
            print(f"    {elev}")


"""
=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Strategy   → SchedulingStrategy (nearest, SCAN, LOOK)
  State      → Elevator direction/door state
  Observer   → notify when elevator arrives
  Facade     → ElevatorSystem
  Command    → floor requests as command objects

=============================================================================
EXTENSIONS
=============================================================================
  - SCAN algorithm (serve all in one direction, then reverse)
  - Express elevators (skip certain floors)
  - Priority requests (fire/emergency)
  - Weight capacity
  - Door open/close timing
"""

if __name__ == "__main__":
    system = ElevatorSystem(num_elevators=3, num_floors=10)
    system.display()

    print("\n=== Requests ===")
    e = system.request_elevator(5, Direction.UP)
    print(f"  Elevator {e.id} assigned to floor 5")
    system.select_floor(e.id, 8)

    e2 = system.request_elevator(2, Direction.DOWN)
    print(f"  Elevator {e2.id} assigned to floor 2")
    system.select_floor(e2.id, 0)

    system.display()

    print("\n=== Simulation ===")
    for step in range(12):
        print(f"\n  Step {step + 1}:")
        system.step_all()
    system.display()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: swap elevator dispatch/scheduling
#   policies (nearest, direction-aware)
#   https://refactoring.guru/design-patterns/strategy
# - Refactoring.Guru -- State: model door and car lifecycle as states
#   https://refactoring.guru/design-patterns/state
# - Wikipedia -- Elevator algorithm (SCAN): the disk/elevator
#   scheduling idea behind direction-based dispatch
#   https://en.wikipedia.org/wiki/Elevator_algorithm
# =============================================================================
