"""Elevator System — a bank of cars, a pluggable dispatcher, and a deterministic simulation.

Central abstraction: `ElevatorCar` runs collective control (the LOOK sweep) over three sets of
pending stops — cabin calls, up hall calls, down hall calls — and advances exactly one floor per
tick. `ElevatorBank` owns the cars, routes hall calls through a `DispatchStrategy`, and moves
passengers on and off at each stop.

Patterns: Strategy (nearest-car, LOOK/collective, destination dispatch), State machine (the car's
direction and doors), Facade (`ElevatorBank`), Value Object (`HallCall`, `Passenger`). The clock
is a tick counter driven by the caller, so the whole simulation is reproducible and instant.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ElevatorError(Exception):
    """Base class for elevator faults."""


class InvalidFloorError(ElevatorError):
    """A call was placed for a floor this building does not have."""


class NoCarAvailableError(ElevatorError):
    """Every car is out of service, so the call cannot be assigned."""


class CarUnavailableError(ElevatorError):
    """The addressed car is in maintenance and will not accept calls."""


# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------


class Direction(Enum):
    UP = 1
    DOWN = -1
    IDLE = 0

    def __str__(self) -> str:
        return {Direction.UP: "up", Direction.DOWN: "down", Direction.IDLE: "idle"}[self]


class DoorState(Enum):
    OPEN = "open"
    CLOSED = "closed"


class CarMode(Enum):
    IN_SERVICE = "in-service"
    MAINTENANCE = "maintenance"


class TickEvent(Enum):
    """What a car did during one tick. The bank reacts to STOPPED by exchanging passengers."""

    STOPPED = "stopped"      # arrived at a stop and opened its doors
    CLOSED = "closed"        # dwell finished, doors shut again
    MOVED = "moved"          # travelled one floor
    IDLE = "idle"            # nothing pending


@dataclass(frozen=True, slots=True)
class HallCall:
    """A button pressed on a landing. `destination` is set only in destination-dispatch mode."""

    floor: int
    direction: Direction
    destination: int | None = None


@dataclass(slots=True)
class Passenger:
    """One rider. Tracks the ticks it took so the demo can talk about service quality."""

    pid: str
    origin: int
    destination: int
    requested_at: int
    boarded_at: int | None = None
    arrived_at: int | None = None

    @property
    def direction(self) -> Direction:
        return Direction.UP if self.destination > self.origin else Direction.DOWN

    @property
    def wait_ticks(self) -> int:
        """Ticks spent on the landing. The number a building manager actually complains about."""
        return (self.boarded_at or self.requested_at) - self.requested_at


@dataclass(slots=True)
class CarStats:
    floors_travelled: int = 0
    stops: int = 0
    boarded: int = 0
    delivered: int = 0


# ---------------------------------------------------------------------------
# The car: a state machine running collective control
# ---------------------------------------------------------------------------


class ElevatorCar:
    """One shaft. Position, direction, doors, and three sets of pending stops.

    Collective control (what lift engineers call the LOOK algorithm) is the rule that a car
    committed to a direction serves every stop ahead of it in that direction before reversing.
    That is why hall calls are kept in two separate sets: a car sweeping up serves up calls as it
    passes and leaves down calls for the return leg, so a passenger who wants to go down is not
    dragged to the top of the building.

    The car is deliberately passive about people: it knows which floors it must visit and who is
    aboard, and `ElevatorBank` performs the boarding at each stop.
    """

    def __init__(self, car_id: str, min_floor: int, max_floor: int, capacity: int = 8,
                 start_floor: int | None = None) -> None:
        self.car_id = car_id
        self.min_floor = min_floor
        self.max_floor = max_floor
        self.capacity = capacity
        self.floor = start_floor if start_floor is not None else min_floor
        self.direction = Direction.IDLE
        self.door = DoorState.CLOSED
        self.mode = CarMode.IN_SERVICE
        self.stats = CarStats()
        self._cabin: set[int] = set()      # buttons pressed inside
        self._hall_up: set[int] = set()    # landing calls to travel up
        self._hall_down: set[int] = set()  # landing calls to travel down
        self._onboard: list[Passenger] = []
        self._serving: Direction = Direction.IDLE  # direction of the stop we just opened for

    # -- queries ------------------------------------------------------------
    @property
    def load(self) -> int:
        return len(self._onboard)

    @property
    def free_space(self) -> int:
        return self.capacity - self.load

    @property
    def available(self) -> bool:
        return self.mode is CarMode.IN_SERVICE

    @property
    def serving_direction(self) -> Direction:
        return self._serving

    def pending(self) -> set[int]:
        return self._cabin | self._hall_up | self._hall_down

    @property
    def busy(self) -> bool:
        return bool(self.pending()) or self.door is DoorState.OPEN

    def cabin_calls(self) -> frozenset[int]:
        return frozenset(self._cabin)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"<Car {self.car_id} f{self.floor} {self.direction} "
                f"{self.door.value} load={self.load}>")

    # -- accepting work -----------------------------------------------------
    def accept_hall_call(self, call: HallCall) -> None:
        self._check_floor(call.floor)
        if not self.available:
            raise CarUnavailableError(f"{self.car_id} is in maintenance")
        target = self._hall_up if call.direction is Direction.UP else self._hall_down
        target.add(call.floor)

    def press(self, floor: int) -> None:
        """A cabin button. Internal requests never go through dispatch — you are already inside."""
        self._check_floor(floor)
        if not self.available:
            raise CarUnavailableError(f"{self.car_id} is in maintenance")
        if floor != self.floor or self.door is DoorState.CLOSED:
            self._cabin.add(floor)

    def _check_floor(self, floor: int) -> None:
        if not self.min_floor <= floor <= self.max_floor:
            raise InvalidFloorError(
                f"floor {floor} outside {self.min_floor}..{self.max_floor}")

    # -- maintenance --------------------------------------------------------
    def take_out_of_service(self) -> list[Passenger]:
        """Drop pending hall calls (the bank re-dispatches them) and return anyone aboard."""
        self.mode = CarMode.MAINTENANCE
        self._hall_up.clear()
        self._hall_down.clear()
        self._cabin.clear()
        stranded, self._onboard = self._onboard, []
        self.direction = Direction.IDLE
        return stranded

    def return_to_service(self) -> None:
        self.mode = CarMode.IN_SERVICE

    # -- the tick -----------------------------------------------------------
    def step(self) -> TickEvent:
        """Advance one tick. Doors dwell for exactly one tick, movement is one floor.

        Safety invariant, asserted by the bank every tick: the car never changes floor while the
        doors are open. Encoding that as an ordering constraint inside one method is much easier
        to defend than scattering door checks through the movement code.
        """
        if self.door is DoorState.OPEN:
            self.door = DoorState.CLOSED
            self._serving = Direction.IDLE
            return TickEvent.CLOSED
        if not self.available:
            self.direction = Direction.IDLE
            return TickEvent.IDLE

        serving = self._stop_direction_here()
        if serving is not None:
            self._open_for(serving)
            return TickEvent.STOPPED

        heading = self._next_direction()
        if heading is Direction.IDLE:
            self.direction = Direction.IDLE
            return TickEvent.IDLE
        self.direction = heading
        self.floor += heading.value
        self.stats.floors_travelled += 1
        return TickEvent.MOVED

    def _stop_direction_here(self) -> Direction | None:
        """Should we open here, and if so for which travel direction?

        A cabin call always stops the car. A hall call stops it when the call's direction matches
        the sweep, or when there is nothing further ahead — the turnaround, which is where the
        LOOK algorithm differs from a naive 'visit every request in order'.
        """
        floor = self.floor
        ahead_up = any(f > floor for f in self.pending())
        ahead_down = any(f < floor for f in self.pending())
        if floor in self._cabin:
            # Keep sweeping in the current direction if there is more to do that way.
            if self.direction is Direction.UP and (ahead_up or floor in self._hall_up):
                return Direction.UP
            if self.direction is Direction.DOWN and (ahead_down or floor in self._hall_down):
                return Direction.DOWN
            if floor in self._hall_up and not ahead_down:
                return Direction.UP
            if floor in self._hall_down and not ahead_up:
                return Direction.DOWN
            return self.direction if self.direction is not Direction.IDLE else Direction.UP
        if floor in self._hall_up and (self.direction is not Direction.DOWN or not ahead_down):
            return Direction.UP
        if floor in self._hall_down and (self.direction is not Direction.UP or not ahead_up):
            return Direction.DOWN
        return None

    def _open_for(self, serving: Direction) -> None:
        self.door = DoorState.OPEN
        self._serving = serving
        self.direction = serving
        self._cabin.discard(self.floor)
        (self._hall_up if serving is Direction.UP else self._hall_down).discard(self.floor)
        self.stats.stops += 1

    def _next_direction(self) -> Direction:
        pending = self.pending()
        if not pending:
            return Direction.IDLE
        above = any(f > self.floor for f in pending)
        below = any(f < self.floor for f in pending)
        if self.direction is Direction.UP and above:
            return Direction.UP
        if self.direction is Direction.DOWN and below:
            return Direction.DOWN
        if above and below:
            # Idle car with work on both sides: go to the nearer one.
            nearest = min(pending, key=lambda f: (abs(f - self.floor), f))
            return Direction.UP if nearest > self.floor else Direction.DOWN
        return Direction.UP if above else Direction.DOWN

    # -- passenger exchange, driven by the bank -----------------------------
    def alight(self) -> list[Passenger]:
        leaving = [p for p in self._onboard if p.destination == self.floor]
        if leaving:
            self._onboard = [p for p in self._onboard if p.destination != self.floor]
            self.stats.delivered += len(leaving)
        return leaving

    def board(self, passenger: Passenger) -> bool:
        if self.free_space <= 0:
            return False
        self._onboard.append(passenger)
        self._cabin.add(passenger.destination)
        self.stats.boarded += 1
        return True

    # -- dispatch support ---------------------------------------------------
    def distance_to(self, floor: int) -> int:
        return abs(self.floor - floor)

    def moving_towards(self, call: HallCall) -> bool:
        """True when the car will pass this landing, in this direction, on its current sweep."""
        if self.direction is Direction.IDLE:
            return True
        if self.direction is not call.direction:
            return False
        return (call.floor >= self.floor) if self.direction is Direction.UP else (
            call.floor <= self.floor)


# ---------------------------------------------------------------------------
# Strategy seam — which car answers a hall call
# ---------------------------------------------------------------------------


class DispatchStrategy(ABC):
    """Chooses the car for a hall call. The single most consequential policy in the system."""

    @abstractmethod
    def select(self, cars: Sequence[ElevatorCar], call: HallCall) -> ElevatorCar | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__

    @staticmethod
    def _serviceable(cars: Sequence[ElevatorCar]) -> list[ElevatorCar]:
        return [c for c in cars if c.available and c.free_space > 0]


class NearestCarDispatch(DispatchStrategy):
    """Pure Euclidean greed: fewest floors away wins, ties broken by car id.

    Simple, explainable, and wrong under load — it will send a car that is about to sweep past in
    the opposite direction, and it herds cars into a clump around the busy floors.
    """

    def select(self, cars: Sequence[ElevatorCar], call: HallCall) -> ElevatorCar | None:
        candidates = self._serviceable(cars)
        if not candidates:
            return None
        return min(candidates, key=lambda c: (c.distance_to(call.floor), c.car_id))


class LookDispatch(DispatchStrategy):
    """Estimated-time-to-arrival scoring on top of each car's LOOK sweep.

    A car already moving towards the landing in the requested direction pays only the distance.
    A car heading the other way pays the distance plus the length of the leg it must finish, which
    is exactly what the passenger experiences. Idle cars take a small penalty so a moving car that
    is passing anyway gets the call and total travel drops.
    """

    def __init__(self, idle_penalty: int = 1, reverse_penalty: int = 4) -> None:
        self._idle_penalty = idle_penalty
        self._reverse_penalty = reverse_penalty

    def _cost(self, car: ElevatorCar, call: HallCall) -> int:
        distance = car.distance_to(call.floor)
        if car.direction is Direction.IDLE:
            return distance + self._idle_penalty
        if car.moving_towards(call):
            return distance + len(car.pending())
        # Must finish the current leg, turn round, then come back.
        pending = car.pending()
        extreme = max(pending) if car.direction is Direction.UP else min(pending)
        detour = abs(extreme - car.floor) + abs(extreme - call.floor)
        return detour + self._reverse_penalty

    def select(self, cars: Sequence[ElevatorCar], call: HallCall) -> ElevatorCar | None:
        candidates = self._serviceable(cars)
        if not candidates:
            return None
        return min(candidates, key=lambda c: (self._cost(c, call), c.car_id))


class DestinationDispatch(DispatchStrategy):
    """Modern lobby control: the rider declares the destination at the landing panel.

    Knowing the destination up front lets the dispatcher group riders going to the same floor into
    the same car, which removes stops rather than merely re-ordering them. The cost function
    rewards a car that is already stopping at the destination; it falls back to LOOK scoring when
    a call arrives without a destination, which is what happens on a floor with an old panel.
    """

    def __init__(self, shared_stop_bonus: int = 6) -> None:
        self._bonus = shared_stop_bonus
        self._fallback = LookDispatch()

    def select(self, cars: Sequence[ElevatorCar], call: HallCall) -> ElevatorCar | None:
        if call.destination is None:
            return self._fallback.select(cars, call)
        candidates = self._serviceable(cars)
        if not candidates:
            return None

        def cost(car: ElevatorCar) -> tuple[int, str]:
            base = self._fallback._cost(car, call)
            if call.destination in car.cabin_calls():
                base -= self._bonus  # this car already stops there: no new stop is added
            if car.direction is not Direction.IDLE and car.direction is not call.direction:
                base += 2
            return (base, car.car_id)

        return min(candidates, key=cost)


# ---------------------------------------------------------------------------
# The bank: routing, boarding, and the simulation loop
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class BankStats:
    calls_placed: int = 0
    calls_reissued: int = 0
    calls_deferred: int = 0
    delivered: int = 0
    ticks: int = 0


class ElevatorBank:
    """Facade over a group of cars. Holds the hall queues and runs the stepped simulation.

    Thread safety: hall buttons are pressed by people, which in software means several threads
    may call `request` at once. One lock covers call assignment and the waiting queues, because
    the dangerous interleaving is two calls being assigned against the same stale view of car
    positions. `step` takes the same lock, so a tick never observes a half-assigned call.
    """

    def __init__(self, cars: Iterable[ElevatorCar], strategy: DispatchStrategy,
                 min_floor: int = 0, max_floor: int = 10) -> None:
        self._cars = list(cars)
        if not self._cars:
            raise ValueError("a bank needs at least one car")
        self._strategy = strategy
        self.min_floor = min_floor
        self.max_floor = max_floor
        self._waiting: dict[int, list[Passenger]] = defaultdict(list)
        self._unassigned: list[HallCall] = []   # every car was full; retried next tick
        self._delivered: list[Passenger] = []
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self.now = 0
        self.stats = BankStats()
        self.log: list[str] = []

    # -- introspection ------------------------------------------------------
    @property
    def cars(self) -> tuple[ElevatorCar, ...]:
        return tuple(self._cars)

    def car(self, car_id: str) -> ElevatorCar:
        for c in self._cars:
            if c.car_id == car_id:
                return c
        raise KeyError(car_id)

    @property
    def waiting_count(self) -> int:
        with self._lock:
            return sum(len(q) for q in self._waiting.values())

    @property
    def delivered(self) -> tuple[Passenger, ...]:
        return tuple(self._delivered)

    def snapshot(self) -> str:
        return "  ".join(
            f"{c.car_id}@{c.floor}{'*' if c.door is DoorState.OPEN else ''}"
            f"{ {Direction.UP: '^', Direction.DOWN: 'v', Direction.IDLE: '-'}[c.direction] }"
            f"({c.load})"
            for c in self._cars
        ).replace(" (", "(")

    def set_strategy(self, strategy: DispatchStrategy) -> None:
        """Buildings switch to destination dispatch for the morning peak and back at ten."""
        with self._lock:
            self._strategy = strategy

    # -- requests -----------------------------------------------------------
    def request(self, origin: int, destination: int) -> Passenger:
        """External request: somebody on a landing wants to go somewhere.

        The passenger's destination is passed into the dispatcher, which only
        `DestinationDispatch` looks at — the other two see a plain up/down call.
        """
        with self._lock:
            self._check_floor(origin)
            self._check_floor(destination)
            if origin == destination:
                raise InvalidFloorError("origin and destination are the same floor")
            passenger = Passenger(f"P{next(self._ids)}", origin, destination, self.now)
            self._waiting[origin].append(passenger)
            call = HallCall(origin, passenger.direction, destination)
            self._assign(call)
            self.stats.calls_placed += 1
            return passenger

    def press_inside(self, car_id: str, floor: int) -> None:
        """Internal request: a button inside the cabin. No dispatch decision to make."""
        with self._lock:
            self.car(car_id).press(floor)

    def _assign(self, call: HallCall) -> ElevatorCar | None:
        """Assign now, or park the call until a car has room.

        Two different failures hide behind 'no car': every car is full, which is temporary and
        must not lose the call, and every car is out of service, which is a real outage the
        caller has to hear about.
        """
        car = self._strategy.select(self._cars, call)
        if car is None:
            if not any(c.available for c in self._cars):
                raise NoCarAvailableError(f"no car can serve {call.floor} going {call.direction}")
            self._unassigned.append(call)
            self.stats.calls_deferred += 1
            return None
        car.accept_hall_call(call)
        return car

    def _check_floor(self, floor: int) -> None:
        if not self.min_floor <= floor <= self.max_floor:
            raise InvalidFloorError(f"floor {floor} outside {self.min_floor}..{self.max_floor}")

    # -- maintenance --------------------------------------------------------
    def take_out_of_service(self, car_id: str) -> int:
        """Strand nobody: passengers aboard go back to the landing and are re-dispatched."""
        with self._lock:
            car = self.car(car_id)
            stranded = car.take_out_of_service()
            for passenger in stranded:
                passenger.origin = car.floor
                passenger.boarded_at = None
                self._waiting[car.floor].append(passenger)
                self._assign(HallCall(car.floor, passenger.direction, passenger.destination))
                self.stats.calls_reissued += 1
            return len(stranded)

    # -- the simulation -----------------------------------------------------
    def step(self) -> None:
        """One tick for every car, then the passenger exchange for cars that just opened."""
        with self._lock:
            self.now += 1
            self.stats.ticks += 1
            self._retry_deferred()
            for car in self._cars:
                before = car.floor
                event = car.step()
                # Safety invariant: doors and motion are mutually exclusive.
                assert not (event is TickEvent.MOVED and car.door is DoorState.OPEN), \
                    f"{car.car_id} moved with its doors open"
                assert car.min_floor <= car.floor <= car.max_floor, "car left the shaft"
                assert abs(car.floor - before) <= 1, "a car may travel at most one floor per tick"
                if event is TickEvent.STOPPED:
                    self._exchange(car)

    def _retry_deferred(self) -> None:
        """Calls parked because every car was full get another go each tick."""
        if not self._unassigned:
            return
        pending, self._unassigned = self._unassigned, []
        for call in pending:
            self._assign(call)

    def _exchange(self, car: ElevatorCar) -> None:
        """Alight, then board in the direction the car stopped for, respecting capacity."""
        for passenger in car.alight():
            passenger.arrived_at = self.now
            self._delivered.append(passenger)
            self.stats.delivered += 1
        queue = self._waiting[car.floor]
        serving = car.serving_direction
        remaining: list[Passenger] = []
        boarded = 0
        for passenger in queue:
            if passenger.direction is serving and car.board(passenger):
                passenger.boarded_at = self.now
                boarded += 1
            else:
                remaining.append(passenger)
        self._waiting[car.floor] = remaining
        # Anyone left in this direction was squeezed out by capacity: re-press the button, or the
        # call is silently lost and they wait forever. This is the classic full-car bug.
        left_behind = [p for p in remaining if p.direction is serving]
        if left_behind:
            self.stats.calls_reissued += 1
            self._assign(HallCall(car.floor, serving, left_behind[0].destination))
        self.log.append(
            f"t{self.now:02d} {car.car_id} stop f{car.floor} {serving} "
            f"+{boarded} load={car.load}")

    def run(self, ticks: int, trace: bool = False) -> None:
        for _ in range(ticks):
            self.step()
            if trace:
                print(f"    t{self.now:02d} {self.snapshot()}  waiting={self.waiting_count}")

    def run_until_idle(self, max_ticks: int = 200) -> int:
        """Run until nobody is waiting and every car is idle. Bounded, so it cannot hang."""
        for tick in range(max_ticks):
            if (self.waiting_count == 0 and not self._unassigned
                    and not any(c.busy for c in self._cars)):
                return tick
            self.step()
        raise ElevatorError(f"simulation did not settle within {max_ticks} ticks")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_bank(strategy: DispatchStrategy, cars: int = 3, top: int = 10,
               starts: Sequence[int] | None = None, capacity: int = 8) -> ElevatorBank:
    positions = list(starts) if starts else [0] * cars
    return ElevatorBank(
        [ElevatorCar(f"C{i + 1}", 0, top, capacity=capacity, start_floor=positions[i])
         for i in range(cars)],
        strategy, 0, top,
    )


def demo() -> None:
    # --- 1. one car, collective control: the LOOK sweep --------------------
    print("== A single car sweeping up, then down (collective control) ==")
    bank = build_bank(NearestCarDispatch(), cars=1, top=10)
    solo = bank.car("C1")
    bank.request(origin=2, destination=8)   # up
    bank.request(origin=5, destination=9)   # up, picked up on the way past
    bank.request(origin=7, destination=1)   # down, must wait for the return leg
    bank.run(6, trace=True)
    assert solo.direction is Direction.UP, solo.direction
    down_rider = [p for p in bank.delivered if p.destination == 1]
    assert not down_rider, "the down passenger must not be served on the up leg"
    settled = bank.run_until_idle()
    assert bank.waiting_count == 0 and len(bank.delivered) == 3, bank.delivered
    print(f"  settled after {bank.stats.ticks} ticks; {solo.stats.stops} stops, "
          f"{solo.stats.floors_travelled} floors travelled")
    order = bank.log
    assert order[0].endswith("C1 stop f2 up +1 load=1"), order[0]
    assert order[1].endswith("C1 stop f5 up +1 load=2"), order[1]
    print(f"  first three stops: {order[:3]}")

    # --- 2. internal versus external requests -----------------------------
    print("== Internal requests skip dispatch entirely ==")
    bank2 = build_bank(NearestCarDispatch(), cars=2, top=10, starts=[0, 9])
    bank2.press_inside("C2", 4)             # someone already inside C2 presses 4
    assert 4 in bank2.car("C2").cabin_calls() and not bank2.car("C1").pending()
    bank2.request(origin=1, destination=6)  # a landing call goes through the strategy
    assert 1 in bank2.car("C1").pending(), "nearest car to floor 1 is C1 at floor 0"
    print(f"  cabin button on C2 -> {sorted(bank2.car('C2').cabin_calls())}, "
          f"hall call at f1 -> C1 ({sorted(bank2.car('C1').pending())})")

    # --- 3. the dispatch seam: three strategies, one traffic pattern -------
    print("== The same traffic through three dispatchers ==")
    # Requests arrive over time, not all at t=0 — with every car idle the three policies would
    # agree by construction, and the whole point is what they do while cars are already moving.
    schedule = [(0, 1, 10), (1, 2, 10), (2, 3, 10), (2, 9, 0),
                (3, 5, 10), (4, 6, 0), (5, 4, 10)]  # a morning peak towards the top floor
    results: dict[str, tuple[int, int, int]] = {}
    for strategy in (NearestCarDispatch(), LookDispatch(), DestinationDispatch()):
        sim = build_bank(strategy, cars=3, top=10, starts=[0, 5, 9])
        pending = list(schedule)
        for _ in range(200):
            due = [item for item in pending if item[0] == sim.now]
            for _at, origin, destination in due:
                sim.request(origin, destination)
            pending = [item for item in pending if item[0] != sim.now]
            if not pending and sim.waiting_count == 0 and not any(c.busy for c in sim.cars):
                break
            sim.step()
        floors = sum(c.stats.floors_travelled for c in sim.cars)
        stops = sum(c.stats.stops for c in sim.cars)
        results[strategy.name] = (sim.stats.ticks, floors, stops)
        assert len(sim.delivered) == len(schedule), sim.delivered
        assert sim.waiting_count == 0
        print(f"  {strategy.name:<22} ticks={sim.stats.ticks:3d} "
              f"floors={floors:3d} stops={stops:2d}")
    assert len(set(results.values())) == 3, \
        "if the policies score identically the seam is not doing anything"
    assert results["LookDispatch"][0] < results["NearestCarDispatch"][0], \
        "sending the car that is already heading your way should clear the peak sooner"
    assert results["DestinationDispatch"][1] < results["LookDispatch"][1], \
        "pooling riders by destination should cut total travel"
    assert results["DestinationDispatch"][2] <= results["LookDispatch"][2], \
        "pooling riders by destination should not add stops"
    print("  nearest-car clumps and back-tracks; LOOK clears the peak fastest; destination "
          "dispatch travels least")

    # --- 4. destination dispatch groups riders who share a destination -----
    print("== Destination dispatch pools riders heading to the same floor ==")
    pooled = build_bank(DestinationDispatch(), cars=2, top=12, starts=[0, 6])
    first = pooled.request(3, 12)
    pooled.run(4)                     # let the assigned car pick the first rider up
    assert first.boarded_at is not None, "first rider should be aboard by now"
    carrier = next(c for c in pooled.cars if 12 in c.cabin_calls())
    pooled.request(5, 12)             # same destination: the loaded car should win
    assert 5 in carrier.pending(), "a car already stopping at 12 should take the second rider"
    print(f"  {carrier.car_id} already stops at f12, so the second rider joins it "
          f"(pending={sorted(carrier.pending())})")
    pooled.run_until_idle()
    assert len(pooled.delivered) == 2

    # --- 5. capacity: a full car cannot swallow the whole lobby ------------
    print("== A full car re-issues the call for whoever is left behind ==")
    small = build_bank(NearestCarDispatch(), cars=2, top=6, starts=[0, 6], capacity=2)
    for _ in range(5):
        small.request(1, 5)
    small.run(4)
    aboard = sum(c.load for c in small.cars)
    assert aboard <= 4, aboard
    assert small.stats.calls_reissued >= 1, "leftovers must re-press the button"
    print(f"  5 riders, cars hold 2 each: {aboard} aboard after 4 ticks, "
          f"{small.stats.calls_reissued} call(s) re-issued")
    small.run_until_idle()
    assert len(small.delivered) == 5 and small.waiting_count == 0
    print(f"  everyone delivered in {small.stats.ticks} ticks")

    # --- 6. maintenance: a car withdrawn mid-journey strands nobody --------
    print("== Taking a car out of service re-dispatches its passengers ==")
    fleet = build_bank(LookDispatch(), cars=3, top=10, starts=[0, 4, 8])
    for origin, destination in [(1, 7), (2, 9), (5, 0)]:
        fleet.request(origin, destination)
    fleet.run(5)
    loaded = max(fleet.cars, key=lambda c: c.load)
    moved = fleet.take_out_of_service(loaded.car_id)
    assert loaded.mode is CarMode.MAINTENANCE and loaded.load == 0
    print(f"  {loaded.car_id} withdrawn at f{loaded.floor}, {moved} passenger(s) re-dispatched")
    fleet.run_until_idle()
    assert len(fleet.delivered) == 3, fleet.delivered
    assert loaded.stats.floors_travelled >= 0 and not loaded.busy
    print(f"  all 3 delivered by the remaining cars in {fleet.stats.ticks} ticks")

    # --- 7. every car out of service -> the call cannot be placed ----------
    for car in fleet.cars:
        fleet.take_out_of_service(car.car_id)
    try:
        fleet.request(2, 8)
        raise AssertionError("a bank with no serviceable car must reject the call")
    except NoCarAvailableError as exc:
        print(f"  NoCarAvailableError: {exc}")

    # --- 8. invalid floors are rejected at the boundary --------------------
    try:
        bank2.request(3, 99)
        raise AssertionError("floor 99 does not exist")
    except InvalidFloorError as exc:
        print(f"  InvalidFloorError: {exc}")
    try:
        bank2.request(3, 3)
        raise AssertionError("a call to your own floor is not a call")
    except InvalidFloorError as exc:
        print(f"  InvalidFloorError: {exc}")

    # --- 9. the safety invariant, checked on every tick of every run -------
    stress = build_bank(LookDispatch(), cars=3, top=12, starts=[0, 6, 12], capacity=4)
    plan = [(0, 12), (12, 0), (5, 11), (11, 2), (3, 8), (8, 3), (1, 9), (9, 1)]
    for origin, destination in plan:
        stress.request(origin, destination)
    stress.run_until_idle(max_ticks=300)
    assert len(stress.delivered) == len(plan), len(stress.delivered)
    assert all(p.arrived_at is not None and p.arrived_at > p.requested_at
               for p in stress.delivered)
    assert all(c.door is DoorState.CLOSED and c.load == 0 for c in stress.cars)
    longest = max(p.arrived_at - p.requested_at for p in stress.delivered)  # type: ignore[operator]
    worst_wait = max(p.wait_ticks for p in stress.delivered)
    print(f"== Mixed traffic: {len(plan)} riders delivered in {stress.stats.ticks} ticks, "
          f"worst wait {worst_wait}, worst journey {longest} ==")
    print(f"  per car: " + ", ".join(
        f"{c.car_id} {c.stats.floors_travelled}f/{c.stats.stops}s" for c in stress.cars))

    print("all elevator invariants hold")


if __name__ == "__main__":
    demo()
