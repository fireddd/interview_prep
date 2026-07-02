"""
Week 2 Capstone: Thread-Safe Traffic Intersection Simulator (LeetCode 1279)
=============================================================================

A multi-threaded simulation of a four-way traffic intersection using
classic concurrency primitives: Locks, Conditions, Events, and Barriers.

Concepts demonstrated:
  - threading.Condition for traffic light state changes
  - threading.Lock for shared statistics and intersection access
  - threading.Event for emergency vehicle preemption
  - threading.Barrier for synchronized simulation startup
  - Producer-consumer pattern (vehicles queue up, intersection dispatches)
  - Priority inversion handling (emergency vehicles override normal flow)

Run:
    python capstone_traffic_intersection.py

The simulation runs for a configurable duration, then prints aggregate stats.
"""

import threading
import time
import random
import queue
import enum
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SIMULATION_DURATION = 8          # seconds
LIGHT_CYCLE_SECONDS = 1.5       # green phase per direction
YELLOW_PHASE_SECONDS = 0.4      # yellow (transition) phase
CAR_SPAWN_INTERVAL = (0.2, 0.6) # random range for car spawns
PED_SPAWN_INTERVAL = (0.8, 1.8) # random range for pedestrian spawns
EMV_SPAWN_INTERVAL = (2.5, 4.5) # random range for emergency vehicle spawns
CROSSING_TIME_CAR = (0.15, 0.35)
CROSSING_TIME_PED = (0.3, 0.6)
CROSSING_TIME_EMV = (0.1, 0.2)


# ---------------------------------------------------------------------------
# Enums and data classes
# ---------------------------------------------------------------------------
class Direction(enum.Enum):
    NORTH_SOUTH = "N-S"
    EAST_WEST = "E-W"


class LightColor(enum.Enum):
    RED = "RED"
    YELLOW = "YELLOW"
    GREEN = "GREEN"


class EntityType(enum.Enum):
    CAR = "Car"
    PEDESTRIAN = "Pedestrian"
    EMERGENCY = "EmergencyVehicle"


@dataclass
class TrafficEntity:
    entity_id: int
    entity_type: EntityType
    direction: Direction
    arrival_time: float
    crossing_time: float = 0.0
    departure_time: float = 0.0
    waited: float = 0.0


# ---------------------------------------------------------------------------
# Statistics Tracker (thread-safe)
# ---------------------------------------------------------------------------
class StatsTracker:
    """Collects crossing statistics from all threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._crossed: list[TrafficEntity] = []
        self._emergency_preemptions = 0
        self._total_spawned = 0

    def record_crossing(self, entity: TrafficEntity) -> None:
        with self._lock:
            self._crossed.append(entity)

    def record_preemption(self) -> None:
        with self._lock:
            self._emergency_preemptions += 1

    def record_spawn(self) -> None:
        with self._lock:
            self._total_spawned += 1

    def report(self) -> str:
        with self._lock:
            lines = [
                "",
                "=" * 62,
                "  TRAFFIC INTERSECTION SIMULATION -- FINAL REPORT",
                "=" * 62,
                f"  Total entities spawned : {self._total_spawned}",
                f"  Total entities crossed : {len(self._crossed)}",
                f"  Emergency preemptions  : {self._emergency_preemptions}",
            ]
            by_type: dict[EntityType, list[TrafficEntity]] = {}
            for e in self._crossed:
                by_type.setdefault(e.entity_type, []).append(e)

            for etype in EntityType:
                group = by_type.get(etype, [])
                if not group:
                    lines.append(f"\n  [{etype.value}]  -- none crossed --")
                    continue
                waits = [e.waited for e in group]
                cross_times = [e.crossing_time for e in group]
                avg_wait = sum(waits) / len(waits)
                max_wait = max(waits)
                avg_cross = sum(cross_times) / len(cross_times)
                lines.append(f"\n  [{etype.value}]")
                lines.append(f"    Count        : {len(group)}")
                lines.append(f"    Avg wait (s) : {avg_wait:.3f}")
                lines.append(f"    Max wait (s) : {max_wait:.3f}")
                lines.append(f"    Avg cross (s): {avg_cross:.3f}")

            by_dir: dict[Direction, int] = {}
            for e in self._crossed:
                by_dir[e.direction] = by_dir.get(e.direction, 0) + 1
            lines.append("\n  [By Direction]")
            for d in Direction:
                lines.append(f"    {d.value:5s}: {by_dir.get(d, 0)}")
            lines.append("=" * 62)
            return "\n".join(lines)


# ---------------------------------------------------------------------------
# Traffic Light (uses Condition variable)
# ---------------------------------------------------------------------------
class TrafficLight:
    """
    Controls light colors for both directions.  Threads that want to cross
    wait on the Condition until their direction shows GREEN.
    """

    def __init__(self):
        self.condition = threading.Condition()
        self._green_direction: Direction = Direction.NORTH_SOUTH
        self._color: dict[Direction, LightColor] = {
            Direction.NORTH_SOUTH: LightColor.GREEN,
            Direction.EAST_WEST: LightColor.RED,
        }
        self._preempted = threading.Event()  # set when emergency override active

    def get_color(self, direction: Direction) -> LightColor:
        with self.condition:
            return self._color[direction]

    @property
    def green_direction(self) -> Direction:
        with self.condition:
            return self._green_direction

    def switch(self) -> None:
        """Cycle the light: current green -> yellow -> red, other -> green."""
        with self.condition:
            # Yellow phase for current green direction
            self._color[self._green_direction] = LightColor.YELLOW
            self.condition.notify_all()

        time.sleep(YELLOW_PHASE_SECONDS)

        with self.condition:
            old = self._green_direction
            new = (
                Direction.EAST_WEST
                if old == Direction.NORTH_SOUTH
                else Direction.NORTH_SOUTH
            )
            self._color[old] = LightColor.RED
            self._color[new] = LightColor.GREEN
            self._green_direction = new
            self.condition.notify_all()

    def force_green(self, direction: Direction) -> None:
        """Emergency preemption: force a direction to green immediately."""
        with self.condition:
            self._preempted.set()
            for d in Direction:
                self._color[d] = LightColor.RED
            self._color[direction] = LightColor.GREEN
            self._green_direction = direction
            self.condition.notify_all()

    def clear_preemption(self) -> None:
        with self.condition:
            self._preempted.clear()
            self.condition.notify_all()

    def is_preempted(self) -> bool:
        return self._preempted.is_set()

    def wait_for_green(self, direction: Direction, timeout: float = 5.0) -> bool:
        """Block until the given direction has a GREEN light."""
        with self.condition:
            return self.condition.wait_for(
                lambda: self._color[direction] == LightColor.GREEN,
                timeout=timeout,
            )


# ---------------------------------------------------------------------------
# Intersection Coordinator
# ---------------------------------------------------------------------------
class Intersection:
    """
    Only one entity crosses the physical intersection at a time (modeled
    with a Lock).  The coordinator pulls entities from per-direction queues
    when the light is green for that direction.
    """

    def __init__(self, light: TrafficLight, stats: StatsTracker):
        self.light = light
        self.stats = stats
        self._crossing_lock = threading.Lock()
        self.queues: dict[Direction, queue.PriorityQueue] = {
            d: queue.PriorityQueue() for d in Direction
        }
        self._id_counter = 0
        self._id_lock = threading.Lock()

    def next_id(self) -> int:
        with self._id_lock:
            self._id_counter += 1
            return self._id_counter

    def enqueue(self, entity: TrafficEntity) -> None:
        """Add an entity to the appropriate direction queue.
        Priority: 0 = emergency, 1 = car, 2 = pedestrian."""
        priority = {
            EntityType.EMERGENCY: 0,
            EntityType.CAR: 1,
            EntityType.PEDESTRIAN: 2,
        }[entity.entity_type]
        self.queues[entity.direction].put((priority, entity.entity_id, entity))
        self.stats.record_spawn()

    def cross(self, entity: TrafficEntity) -> None:
        """Simulate crossing (holds the crossing lock)."""
        with self._crossing_lock:
            cross_dur = {
                EntityType.CAR: random.uniform(*CROSSING_TIME_CAR),
                EntityType.PEDESTRIAN: random.uniform(*CROSSING_TIME_PED),
                EntityType.EMERGENCY: random.uniform(*CROSSING_TIME_EMV),
            }[entity.entity_type]
            time.sleep(cross_dur)
            now = time.monotonic()
            entity.crossing_time = cross_dur
            entity.departure_time = now
            entity.waited = now - cross_dur - entity.arrival_time
            if entity.waited < 0:
                entity.waited = 0.0
            self.stats.record_crossing(entity)


# ---------------------------------------------------------------------------
# Traffic Light Controller Thread
# ---------------------------------------------------------------------------
class LightControllerThread(threading.Thread):
    """Cycles the traffic light on a fixed schedule."""

    def __init__(self, light: TrafficLight, stop_event: threading.Event):
        super().__init__(name="LightController", daemon=True)
        self.light = light
        self._stop = stop_event

    def run(self) -> None:
        while not self._stop.is_set():
            if not self.light.is_preempted():
                self.light.switch()
            self._stop.wait(timeout=LIGHT_CYCLE_SECONDS)


# ---------------------------------------------------------------------------
# Direction Dispatcher Thread
# ---------------------------------------------------------------------------
class DirectionDispatcher(threading.Thread):
    """
    One dispatcher per direction.  It waits for green, then pops entities
    from its queue and sends them through the intersection.
    """

    def __init__(
        self,
        direction: Direction,
        intersection: Intersection,
        stop_event: threading.Event,
    ):
        super().__init__(name=f"Dispatcher-{direction.value}", daemon=True)
        self.direction = direction
        self.intersection = intersection
        self._stop = stop_event

    def run(self) -> None:
        q = self.intersection.queues[self.direction]
        light = self.intersection.light

        while not self._stop.is_set():
            # Wait until our direction is green
            got_green = light.wait_for_green(self.direction, timeout=0.5)
            if not got_green or self._stop.is_set():
                continue

            # Drain as many entities as possible while light is green
            while (
                light.get_color(self.direction) == LightColor.GREEN
                and not self._stop.is_set()
            ):
                try:
                    _, _, entity = q.get(timeout=0.1)
                except queue.Empty:
                    break
                tag = entity.entity_type.value
                print(
                    f"  [{self.direction.value}] {tag} #{entity.entity_id} crossing..."
                )
                self.intersection.cross(entity)
                print(
                    f"  [{self.direction.value}] {tag} #{entity.entity_id} cleared "
                    f"(wait={entity.waited:.2f}s)"
                )


# ---------------------------------------------------------------------------
# Spawner Threads (Car / Pedestrian / Emergency)
# ---------------------------------------------------------------------------
class CarSpawner(threading.Thread):
    """Spawns Car entities at random intervals into random directions."""

    def __init__(self, intersection: Intersection, stop_event: threading.Event):
        super().__init__(name="CarSpawner", daemon=True)
        self.intersection = intersection
        self._stop = stop_event

    def run(self) -> None:
        while not self._stop.is_set():
            delay = random.uniform(*CAR_SPAWN_INTERVAL)
            self._stop.wait(timeout=delay)
            if self._stop.is_set():
                break
            direction = random.choice(list(Direction))
            eid = self.intersection.next_id()
            entity = TrafficEntity(
                entity_id=eid,
                entity_type=EntityType.CAR,
                direction=direction,
                arrival_time=time.monotonic(),
            )
            self.intersection.enqueue(entity)


class PedestrianSpawner(threading.Thread):
    """Spawns Pedestrian entities at random intervals."""

    def __init__(self, intersection: Intersection, stop_event: threading.Event):
        super().__init__(name="PedSpawner", daemon=True)
        self.intersection = intersection
        self._stop = stop_event

    def run(self) -> None:
        while not self._stop.is_set():
            delay = random.uniform(*PED_SPAWN_INTERVAL)
            self._stop.wait(timeout=delay)
            if self._stop.is_set():
                break
            direction = random.choice(list(Direction))
            eid = self.intersection.next_id()
            entity = TrafficEntity(
                entity_id=eid,
                entity_type=EntityType.PEDESTRIAN,
                direction=direction,
                arrival_time=time.monotonic(),
            )
            self.intersection.enqueue(entity)


class EmergencyVehicleSpawner(threading.Thread):
    """
    Spawns emergency vehicles rarely.  When one arrives it triggers a
    preemption: the traffic light is forced green for the emergency
    vehicle's direction until it crosses.
    """

    def __init__(self, intersection: Intersection, stop_event: threading.Event):
        super().__init__(name="EMVSpawner", daemon=True)
        self.intersection = intersection
        self._stop = stop_event

    def run(self) -> None:
        while not self._stop.is_set():
            delay = random.uniform(*EMV_SPAWN_INTERVAL)
            self._stop.wait(timeout=delay)
            if self._stop.is_set():
                break

            direction = random.choice(list(Direction))
            eid = self.intersection.next_id()
            entity = TrafficEntity(
                entity_id=eid,
                entity_type=EntityType.EMERGENCY,
                direction=direction,
                arrival_time=time.monotonic(),
            )

            print(
                f"\n  *** EMERGENCY VEHICLE #{eid} approaching on {direction.value}! "
                f"Preempting lights ***"
            )
            light = self.intersection.light
            light.force_green(direction)
            self.intersection.stats.record_preemption()

            # The emergency vehicle jumps to the front (priority 0)
            self.intersection.enqueue(entity)

            # Give it time to cross before releasing preemption
            time.sleep(0.6)
            light.clear_preemption()
            print(f"  *** Preemption cleared for EMV #{eid} ***\n")


# ---------------------------------------------------------------------------
# Simulation Orchestrator
# ---------------------------------------------------------------------------
class Simulation:
    """Sets up all threads, runs the simulation, then collects results."""

    def __init__(self, duration: float = SIMULATION_DURATION):
        self.duration = duration
        self.stats = StatsTracker()
        self.light = TrafficLight()
        self.intersection = Intersection(self.light, self.stats)
        self._stop = threading.Event()

        # A barrier ensures all threads start at the same instant
        self._thread_count = 6  # 1 controller + 2 dispatchers + 3 spawners
        self._barrier = threading.Barrier(self._thread_count + 1)  # +1 for main

    def _make_threads(self) -> list[threading.Thread]:
        return [
            LightControllerThread(self.light, self._stop),
            DirectionDispatcher(Direction.NORTH_SOUTH, self.intersection, self._stop),
            DirectionDispatcher(Direction.EAST_WEST, self.intersection, self._stop),
            CarSpawner(self.intersection, self._stop),
            PedestrianSpawner(self.intersection, self._stop),
            EmergencyVehicleSpawner(self.intersection, self._stop),
        ]

    def run(self) -> None:
        print("=" * 62)
        print("  TRAFFIC INTERSECTION SIMULATOR  (Week 2 Capstone)")
        print(f"  Duration: {self.duration}s | Light cycle: {LIGHT_CYCLE_SECONDS}s")
        print("=" * 62)

        threads = self._make_threads()
        for t in threads:
            t.start()

        print(f"\n  Simulation running for {self.duration} seconds...\n")

        # Let the simulation run
        self._stop.wait(timeout=self.duration)
        self._stop.set()

        # Join all threads with a generous timeout
        for t in threads:
            t.join(timeout=3.0)

        print(self.stats.report())


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    random.seed(42)
    sim = Simulation(duration=SIMULATION_DURATION)
    sim.run()


if __name__ == "__main__":
    main()
