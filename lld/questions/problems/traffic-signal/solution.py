"""Traffic Signal — an intersection state machine where the safety invariant is the whole point.

Central abstraction: `IntersectionController` cycles through `Phase`s, each granting green to a
set of `Movement`s known not to conflict. Every phase change runs green -> amber -> all-red, and
after every tick the controller re-checks the one invariant that matters: no two conflicting
movements are showing anything other than red at the same time.

Patterns: State machine (per signal head and per phase), Strategy (`PhaseSelector`: fixed-time,
actuated, pedestrian-priority), a conflict matrix that is data rather than code, and an injected
clock driving a deterministic stepped `Simulation` so the whole junction is reproducible.
"""

from __future__ import annotations

import itertools
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Sequence

TICK_SECONDS = 1.0

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class TrafficError(Exception):
    """Base class for intersection faults."""


class SafetyViolationError(TrafficError):
    """Two conflicting movements were not both red at the same instant. This must never happen."""


class ConflictingPhaseError(TrafficError):
    """A phase was defined granting green to movements that conflict with each other."""


class IllegalTransitionError(TrafficError):
    """A signal head was asked to make a transition its state machine does not allow."""


class UnknownMovementError(TrafficError):
    """A movement this intersection does not have, or does not serve in any phase."""


# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------


class Movement(Enum):
    """One stream of traffic through the box. Pedestrian crossings are movements too."""

    NS_THROUGH = "north-south through"
    NS_LEFT = "north-south protected left"
    EW_THROUGH = "east-west through"
    EW_LEFT = "east-west protected left"
    PED_NS = "pedestrians walking north-south"   # crosses the east-west roadway
    PED_EW = "pedestrians walking east-west"     # crosses the north-south roadway

    @property
    def is_pedestrian(self) -> bool:
        return self in (Movement.PED_NS, Movement.PED_EW)


class SignalState(Enum):
    RED = "red"
    GREEN = "green"
    AMBER = "amber"
    FLASHING = "flashing-amber"   # fault mode: the junction degrades to give-way


#: The conflict matrix, written once as unordered pairs and expanded symmetrically below.
#: Keeping it as data rather than a chain of ifs is what lets `_assert_safe` be four lines, and
#: what makes adding a movement a one-line change that is checked automatically everywhere.
_CONFLICT_PAIRS: tuple[tuple[Movement, Movement], ...] = (
    (Movement.NS_THROUGH, Movement.EW_THROUGH),
    (Movement.NS_THROUGH, Movement.EW_LEFT),
    (Movement.NS_THROUGH, Movement.NS_LEFT),      # protected-only left: never with the through
    (Movement.NS_THROUGH, Movement.PED_EW),       # pedestrians crossing the north-south roadway
    (Movement.NS_LEFT, Movement.EW_THROUGH),
    (Movement.NS_LEFT, Movement.EW_LEFT),
    (Movement.NS_LEFT, Movement.PED_NS),          # the left turn sweeps across the crossing
    (Movement.NS_LEFT, Movement.PED_EW),
    (Movement.EW_THROUGH, Movement.EW_LEFT),
    (Movement.EW_THROUGH, Movement.PED_NS),
    (Movement.EW_LEFT, Movement.PED_NS),
    (Movement.EW_LEFT, Movement.PED_EW),
)


def _build_conflicts() -> dict[Movement, frozenset[Movement]]:
    table: dict[Movement, set[Movement]] = {m: set() for m in Movement}
    for left, right in _CONFLICT_PAIRS:
        table[left].add(right)
        table[right].add(left)
    return {movement: frozenset(others) for movement, others in table.items()}


CONFLICTS: dict[Movement, frozenset[Movement]] = _build_conflicts()


def conflicting_pairs(live: Sequence[Movement]) -> list[tuple[Movement, Movement]]:
    """Every conflicting pair among the movements that are not red. Empty is the only legal answer."""
    return [(a, b) for a, b in itertools.combinations(live, 2) if b in CONFLICTS[a]]


# ---------------------------------------------------------------------------
# One signal head
# ---------------------------------------------------------------------------

_LEGAL_TRANSITIONS: dict[SignalState, frozenset[SignalState]] = {
    SignalState.RED: frozenset({SignalState.GREEN, SignalState.FLASHING, SignalState.RED}),
    SignalState.GREEN: frozenset({SignalState.AMBER, SignalState.FLASHING, SignalState.GREEN}),
    SignalState.AMBER: frozenset({SignalState.RED, SignalState.FLASHING, SignalState.AMBER}),
    SignalState.FLASHING: frozenset({SignalState.RED, SignalState.FLASHING}),
}


class Signal:
    """One head, and the rule that green never goes straight to red.

    Enforcing the transition table here rather than in the controller means that no controller
    bug, however creative, can produce a head that jumps from green to red: the head refuses.
    """

    __slots__ = ("movement", "state", "since")

    def __init__(self, movement: Movement) -> None:
        self.movement = movement
        self.state = SignalState.RED
        self.since = 0.0

    def set(self, state: SignalState, now: float) -> None:
        if state not in _LEGAL_TRANSITIONS[self.state]:
            raise IllegalTransitionError(
                f"{self.movement.name}: {self.state.value} -> {state.value} is not allowed")
        if state is not self.state:
            self.state = state
            self.since = now

    @property
    def is_red(self) -> bool:
        """Flashing amber counts as red for conflict purposes: nobody has right of way."""
        return self.state in (SignalState.RED, SignalState.FLASHING)

    def display(self) -> str:
        """Pedestrian heads say WALK, not green. Same state machine, different faceplate."""
        if not self.movement.is_pedestrian:
            return self.state.value
        return {SignalState.GREEN: "WALK", SignalState.AMBER: "FLASH-DONT-WALK",
                SignalState.RED: "DONT-WALK", SignalState.FLASHING: "DONT-WALK"}[self.state]


# ---------------------------------------------------------------------------
# Phases
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Phase:
    """A set of movements that may run together, plus its timing envelope.

    `min_green` is a safety and expectation floor — nobody crosses in two seconds, and a driver
    who sees green expects to move. `max_green` is the fairness ceiling that stops one heavy
    approach owning the junction. `extension` is how much green a single detected vehicle buys.
    """

    name: str
    movements: frozenset[Movement]
    min_green: int = 8
    max_green: int = 45
    extension: int = 3
    amber: int = 3
    all_red: int = 2
    walk: int = 6              # WALK is displayed for this long, then the clearance starts
    ped_clear: int = 4         # FLASH-DONT-WALK: long enough to finish crossing at 1.2 m/s

    def __post_init__(self) -> None:
        if not self.movements:
            raise ConflictingPhaseError(f"phase {self.name!r} grants green to nothing")
        if self.min_green > self.max_green:
            raise ConflictingPhaseError(
                f"phase {self.name!r}: min_green {self.min_green} exceeds max_green {self.max_green}")
        clashes = conflicting_pairs(sorted(self.movements, key=lambda m: m.name))
        if clashes:
            first, second = clashes[0]
            raise ConflictingPhaseError(
                f"phase {self.name!r}: {first.name} conflicts with {second.name}")

    def serves(self, movement: Movement) -> bool:
        return movement in self.movements

    @property
    def vehicle_movements(self) -> frozenset[Movement]:
        return frozenset(m for m in self.movements if not m.is_pedestrian)


class PhaseStage(Enum):
    """Where inside a phase the controller is. The clearance stages are not optional."""

    GREEN = "green"
    AMBER = "amber"
    ALL_RED = "all-red"


# ---------------------------------------------------------------------------
# Demand — what the loops and the buttons see
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Detector:
    """One approach's sensor state: queue length and the time of the last vehicle over the loop.

    Real detectors are inductive loops or radar reporting presence; this is the same information
    reduced to the two numbers an actuated controller actually consumes.
    """

    queue: int = 0
    last_arrival: float = float("-inf")
    served: int = 0

    def gap(self, now: float) -> float:
        """Seconds since the last arrival. A large gap is the signal to end the green."""
        return now - self.last_arrival


# ---------------------------------------------------------------------------
# Strategy seam — which phase runs next, and when this one ends
# ---------------------------------------------------------------------------


class PhaseSelector(ABC):
    """Chooses the next phase, and decides whether the current green should be extended."""

    @abstractmethod
    def next_phase(self, phases: Sequence[Phase], current: int,
                   controller: IntersectionController) -> int: ...

    def should_extend(self, phase: Phase, controller: IntersectionController) -> bool:
        """Fixed-time control never extends. Actuated control overrides this."""
        return False

    @property
    def name(self) -> str:
        return type(self).__name__


class FixedCycleSelector(PhaseSelector):
    """Round robin: every phase every cycle, whether anyone is waiting or not.

    Predictable, and coordinatable with neighbouring junctions into a green wave. Also wasteful:
    at 3am it will hold a red against an empty approach for the whole cycle.
    """

    def next_phase(self, phases: Sequence[Phase], current: int,
                   controller: IntersectionController) -> int:
        return (current + 1) % len(phases)


class ActuatedSelector(PhaseSelector):
    """Skip phases with no demand, and extend a green while vehicles keep arriving.

    The classic vehicle-actuated controller. A green terminates either because a gap appeared in
    the arriving traffic (gap-out) or because it hit its maximum (max-out); the max-green cap is
    what stops a saturated approach starving the cross street forever. Skipping phases nobody has
    called is what makes a junction feel intelligent at night.
    """

    def __init__(self, gap_threshold: float = 3.0) -> None:
        self._gap = gap_threshold

    @property
    def name(self) -> str:
        return type(self).__name__

    def should_extend(self, phase: Phase, controller: IntersectionController) -> bool:
        if controller.green_elapsed >= phase.max_green:
            return False                       # max-out: fairness beats throughput
        if controller.preemption is not None:
            return False                       # an emergency call ends the extension immediately
        return any(controller.detector(m).gap(controller.now) < self._gap
                   for m in phase.vehicle_movements)

    def next_phase(self, phases: Sequence[Phase], current: int,
                   controller: IntersectionController) -> int:
        for offset in range(1, len(phases) + 1):
            index = (current + offset) % len(phases)
            if controller.demand_for(phases[index]) > 0:
                return index
        return current                         # nobody waiting anywhere: rest in the current phase


class PedestrianPrioritySelector(ActuatedSelector):
    """Actuated, but a waiting pedestrian outranks a vehicle queue.

    Whether that is correct is a policy question with a different answer outside a school and on
    a ring road, which is exactly why it is a subclass rather than a boolean flag.
    """

    def next_phase(self, phases: Sequence[Phase], current: int,
                   controller: IntersectionController) -> int:
        rotated = [(current + offset) % len(phases) for offset in range(1, len(phases) + 1)]
        walking = [i for i in rotated
                   if any(controller.detector(m).queue > 0
                          for m in phases[i].movements if m.is_pedestrian)]
        if walking:
            return walking[0]
        return super().next_phase(phases, current, controller)


# ---------------------------------------------------------------------------
# The controller
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class IntersectionStats:
    cycles: int = 0
    phase_changes: int = 0
    vehicles_served: int = 0
    pedestrians_served: int = 0
    max_outs: int = 0
    gap_outs: int = 0
    preemptions: int = 0
    safety_checks: int = 0


class IntersectionController:
    """The signal cabinet: phase sequence, timers, and the safety check.

    Time is read from an injected clock and never advanced by the controller itself, so a test
    can place the junction at any instant and a fault is reproducible from the tick number. A
    real cabinet works the same way, driven by a hardware timer rather than a `Simulation`.

    There is no lock in this class, deliberately. A signal controller is single-threaded by
    design: concurrency here would be a safety hazard rather than a throughput win. External
    input (buttons, loops, preemption requests) mutates counters that are only ever read on the
    next tick, which is the same discipline a cabinet applies to its input card.
    """

    def __init__(self, phases: Sequence[Phase], selector: PhaseSelector | None = None,
                 clock: Callable[[], float] = time.monotonic, saturation_flow: int = 1) -> None:
        if not phases:
            raise ValueError("an intersection needs at least one phase")
        self._phases = list(phases)
        self._selector = selector or FixedCycleSelector()
        self._clock = clock
        self._saturation = saturation_flow           # vehicles discharged per second of green
        self.signals: dict[Movement, Signal] = {m: Signal(m) for m in Movement}
        self._detectors: dict[Movement, Detector] = {m: Detector() for m in Movement}
        self._index = 0
        self._next_index = 0
        self._stage = PhaseStage.GREEN
        self._stage_started = self._clock()
        self._min_green = self._phases[0].min_green
        self._last_tick = self._clock()
        self._last_green_ended: float | None = None
        self.preemption: Movement | None = None
        self.fault = False
        self.stats = IntersectionStats()
        self.log: list[str] = []
        self._enter_green(0)

    # -- introspection ------------------------------------------------------
    @property
    def now(self) -> float:
        return self._clock()

    @property
    def phase(self) -> Phase:
        return self._phases[self._index]

    @property
    def stage(self) -> PhaseStage:
        return self._stage

    @property
    def green_elapsed(self) -> float:
        return self.now - self._stage_started

    def detector(self, movement: Movement) -> Detector:
        try:
            return self._detectors[movement]
        except KeyError:
            raise UnknownMovementError(str(movement)) from None

    def state_of(self, movement: Movement) -> SignalState:
        return self.signals[movement].state

    def greens(self) -> set[Movement]:
        return {m for m, s in self.signals.items() if s.state is SignalState.GREEN}

    def live_movements(self) -> list[Movement]:
        """Everything not showing red — green *or* amber. Amber is still someone in the box."""
        return [m for m, s in self.signals.items() if not s.is_red]

    def demand_for(self, phase: Phase) -> int:
        return sum(self._detectors[m].queue for m in phase.movements)

    def snapshot(self) -> str:
        active = ", ".join(sorted(m.name for m in self.greens())) or "-"
        return f"t{self.now:04.0f} {self.phase.name:<11} {self._stage.value:<8} green=[{active}]"

    # -- inputs -------------------------------------------------------------
    def vehicle_arrives(self, movement: Movement, count: int = 1) -> None:
        """A detector trip: `count` vehicles joined the queue on this approach."""
        if movement.is_pedestrian:
            raise UnknownMovementError(f"{movement.name} is a crossing, not a vehicle approach")
        detector = self.detector(movement)
        detector.queue += count
        detector.last_arrival = self.now

    def press_button(self, crossing: Movement) -> None:
        """A pedestrian pressed the button. Idempotent: pressing twice does not call twice."""
        if not crossing.is_pedestrian:
            raise UnknownMovementError(f"{crossing.name} is not a pedestrian crossing")
        detector = self.detector(crossing)
        detector.queue = max(detector.queue, 1)
        detector.last_arrival = self.now

    def request_preemption(self, movement: Movement) -> None:
        """Emergency vehicle approaching: truncate the current green legally, then serve it.

        'Legally' is the whole content of preemption. The running green still gets its minimum,
        the amber still runs its full length, and the all-red clearance still happens. Preemption
        reorders phases; it never shortens a safety interval.
        """
        self._index_serving(movement)          # fails fast if no phase can serve the call
        self.preemption = movement
        self.stats.preemptions += 1
        self._note(f"preemption requested for {movement.name}")

    def enter_fault_mode(self) -> None:
        """Lamp monitor failure, conflict monitor trip, cabinet fault: flash amber everywhere."""
        self.fault = True
        for signal in self.signals.values():
            if signal.state is SignalState.GREEN:
                signal.set(SignalState.AMBER, self.now)
            signal.set(SignalState.FLASHING, self.now)
        self._note("FAULT: flashing amber on every head")

    # -- the tick -----------------------------------------------------------
    def tick(self) -> None:
        """One step of the cabinet, at whatever time the injected clock now reports."""
        now = self._clock()
        if now < self._last_tick:
            raise TrafficError(f"clock moved backwards: {self._last_tick:.1f} -> {now:.1f}")
        self._last_tick = now
        if self.fault:
            self._assert_safe(now)
            return
        self._discharge(now)
        self._advance_stage(now)
        self._assert_safe(now)

    def _discharge(self, now: float) -> None:
        """Green movements clear their queue at the saturation flow rate, one tick's worth."""
        for movement in self.phase.movements:
            if self.signals[movement].state is not SignalState.GREEN:
                continue
            detector = self._detectors[movement]
            if movement.is_pedestrian:
                if detector.queue:
                    self.stats.pedestrians_served += detector.queue
                    detector.served += detector.queue
                    detector.queue = 0          # a walk interval clears everybody waiting
                continue
            leaving = min(detector.queue, self._saturation)
            detector.queue -= leaving
            detector.served += leaving
            self.stats.vehicles_served += leaving

    def _advance_stage(self, now: float) -> None:
        elapsed = now - self._stage_started
        if self._stage is PhaseStage.GREEN:
            self._advance_walk(now)
            self._maybe_end_green(now, elapsed)
        elif self._stage is PhaseStage.AMBER:
            if elapsed < self.phase.amber:
                return
            for movement in self.phase.movements:
                self.signals[movement].set(SignalState.RED, now)
            self._last_green_ended = now
            self._enter_stage(PhaseStage.ALL_RED, now)
        else:                                   # ALL_RED
            if elapsed < self.phase.all_red:
                return
            self._enter_green(self._next_index)

    def _advance_walk(self, now: float) -> None:
        """The crossing runs its own timer inside the vehicle green.

        WALK is short; the flashing clearance that follows is sized for the slowest pedestrian.
        Both finish before the vehicle green does, which is why a phase that grants a walk raises
        its own minimum green to `walk + ped_clear`.
        """
        for movement in self.phase.movements:
            if not movement.is_pedestrian:
                continue
            head = self.signals[movement]
            if head.state is SignalState.GREEN and now - head.since >= self.phase.walk:
                head.set(SignalState.AMBER, now)
            elif head.state is SignalState.AMBER and now - head.since >= self.phase.ped_clear:
                head.set(SignalState.RED, now)

    def _maybe_end_green(self, now: float, elapsed: float) -> None:
        if elapsed < self._min_green:
            return                              # the floor is non-negotiable, even for an ambulance
        if self._selector.should_extend(self.phase, self):
            return                              # a vehicle is still arriving: buy more green
        if self.preemption is not None:
            nxt = self._index_serving(self.preemption)
        else:
            nxt = self._selector.next_phase(self._phases, self._index, self)
            if nxt == self._index and not self._unserved_walk_here():
                return                          # rest in phase: nobody else has called
        if elapsed >= self.phase.max_green:
            self.stats.max_outs += 1
        else:
            self.stats.gap_outs += 1
        self._next_index = nxt
        for movement in self.phase.movements:
            # Only heads that are actually green step down; a crossing that was never called is
            # already red and RED -> AMBER is not a transition any head will accept.
            if self.signals[movement].state is SignalState.GREEN:
                self.signals[movement].set(SignalState.AMBER, now)
        self._enter_stage(PhaseStage.AMBER, now)

    def _unserved_walk_here(self) -> bool:
        """A button pressed after this phase went green. It cannot be served mid-green — the
        crossing needs the whole walk plus clearance — so the controller recycles the phase."""
        return any(self._detectors[m].queue > 0 and self.signals[m].is_red
                   for m in self.phase.movements if m.is_pedestrian)

    def _enter_stage(self, stage: PhaseStage, now: float) -> None:
        self._stage = stage
        self._stage_started = now

    def _enter_green(self, index: int) -> None:
        now = self._clock()
        previous = self._index
        phase = self._phases[index]
        # The clearance interval is what makes conflicting greens impossible in *time* as well as
        # in space. Assert it here rather than trusting the stage machine to have run correctly.
        if self._last_green_ended is not None:
            gap = now - self._last_green_ended
            if gap < phase.all_red:
                raise SafetyViolationError(
                    f"green for {phase.name} only {gap:.0f}s after the previous green ended; "
                    f"{phase.all_red}s of all-red clearance is required")
        self._index = index
        walk_granted = False
        for movement in phase.movements:
            # A crossing shows WALK only when somebody called it. Vehicle heads always run.
            if movement.is_pedestrian and self._detectors[movement].queue == 0:
                continue
            walk_granted = walk_granted or movement.is_pedestrian
            self.signals[movement].set(SignalState.GREEN, now)
        # Granting a walk lengthens the green floor: the crossing must finish inside this phase.
        self._min_green = max(phase.min_green, phase.walk + phase.ped_clear) if walk_granted \
            else phase.min_green
        self._enter_stage(PhaseStage.GREEN, now)
        self._next_index = index
        self.stats.phase_changes += 1
        if index <= previous:
            self.stats.cycles += 1
        if self.preemption is not None and phase.serves(self.preemption):
            self.preemption = None              # the call has been answered
        self._note(f"green: {phase.name} [{', '.join(sorted(m.name for m in phase.movements))}]")

    def _index_serving(self, movement: Movement) -> int:
        for index, phase in enumerate(self._phases):
            if phase.serves(movement):
                return index
        raise UnknownMovementError(f"no phase serves {movement.name}")

    # -- the invariant ------------------------------------------------------
    def _assert_safe(self, now: float) -> None:
        """No two conflicting movements may show anything other than red at the same instant.

        Amber counts as not-red: a driver clearing the junction on amber is still in the box, so
        starting a conflicting green during someone else's amber is precisely the collision this
        method exists to prevent. This is the conflict monitor, in software.
        """
        self.stats.safety_checks += 1
        clashes = conflicting_pairs(self.live_movements())
        if clashes:
            first, second = clashes[0]
            raise SafetyViolationError(
                f"t{now:.0f}: {first.name} ({self.signals[first].state.value}) and "
                f"{second.name} ({self.signals[second].state.value}) are both live")

    def _note(self, line: str) -> None:
        self.log.append(f"t{self._clock():04.0f} {line}")


# ---------------------------------------------------------------------------
# The clock and the stepped simulation
# ---------------------------------------------------------------------------


class ManualClock:
    """The injected clock. The only thing that moves time, and the caller moves it by hand."""

    __slots__ = ("_now",)

    def __init__(self, start: float = 0.0) -> None:
        self._now = start

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float = TICK_SECONDS) -> None:
        self._now += seconds


class Simulation:
    """Drives clock and controller together, one second at a time.

    Separating this from the controller keeps the cabinet honest: the controller never advances
    time, it only reads it, so in production the same class runs against `time.monotonic` with a
    real timer supplying the ticks.
    """

    def __init__(self, controller: IntersectionController, clock: ManualClock) -> None:
        self.controller = controller
        self.clock = clock

    def step(self, on_second: Callable[[IntersectionController], None] | None = None) -> None:
        self.clock.advance()
        if on_second is not None:
            on_second(self.controller)          # arrivals land before the cabinet reads the loops
        self.controller.tick()

    def run(self, seconds: int,
            on_second: Callable[[IntersectionController], None] | None = None,
            trace: bool = False) -> None:
        for _ in range(seconds):
            self.step(on_second)
            if trace:
                print(f"    {self.controller.snapshot()}")

    def run_until(self, predicate: Callable[[], bool], limit: int = 300,
                  on_second: Callable[[IntersectionController], None] | None = None) -> int:
        """Step until the predicate holds. Bounded, so a stuck controller fails loudly."""
        for elapsed in range(limit):
            if predicate():
                return elapsed
            self.step(on_second)
        raise TrafficError(f"condition not reached within {limit}s")


def standard_phases(min_green: int = 6, max_green: int = 20) -> list[Phase]:
    """NS left, NS through with the parallel walk, EW left, EW through with its walk."""
    return [
        Phase("NS-left", frozenset({Movement.NS_LEFT}),
              min_green=min_green, max_green=max(min_green, max_green // 2)),
        Phase("NS-through", frozenset({Movement.NS_THROUGH, Movement.PED_NS}),
              min_green=min_green, max_green=max_green),
        Phase("EW-left", frozenset({Movement.EW_LEFT}),
              min_green=min_green, max_green=max(min_green, max_green // 2)),
        Phase("EW-through", frozenset({Movement.EW_THROUGH, Movement.PED_EW}),
              min_green=min_green, max_green=max_green),
    ]


def build(selector: PhaseSelector, min_green: int = 6, max_green: int = 20,
          ) -> tuple[IntersectionController, Simulation]:
    """Wire a junction, its clock and its simulation driver in one line."""
    clock = ManualClock()
    controller = IntersectionController(standard_phases(min_green, max_green), selector, clock)
    return controller, Simulation(controller, clock)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    # --- 1. fixed-time cycling ---------------------------------------------
    print("== Fixed-time control: every phase, every cycle, in order ==")
    fixed, sim = build(FixedCycleSelector(), min_green=5, max_green=10)
    order: list[str] = []
    sim.run(5 * (5 + 3 + 2) + 2, on_second=lambda c: order.append(c.phase.name)
            if c.stage is PhaseStage.GREEN and (not order or order[-1] != c.phase.name) else None)
    assert order[:5] == ["NS-left", "NS-through", "EW-left", "EW-through", "NS-left"], order
    print(f"  phase order {order[:4]}, then it repeats")
    print(f"  every change costs {fixed.phase.amber}s amber + {fixed.phase.all_red}s all-red; "
          f"that lost time is why you do not want many phases")

    # --- 2. the safety invariant, checked externally on every tick ----------
    print("== The invariant: never two conflicting movements live, checked every second ==")
    for _ in range(600):
        sim.step()
        assert not conflicting_pairs(fixed.live_movements()), fixed.snapshot()
    assert fixed.stats.safety_checks >= 600
    print(f"  600 further ticks, {fixed.stats.phase_changes} phase changes, "
          f"{fixed.stats.safety_checks} conflict-monitor checks, 0 violations")

    # --- 3. two ways the design refuses to be unsafe ------------------------
    head = Signal(Movement.NS_THROUGH)
    head.set(SignalState.GREEN, 0.0)
    try:
        head.set(SignalState.RED, 1.0)
        raise AssertionError("green -> red must be refused")
    except IllegalTransitionError as exc:
        print(f"  IllegalTransitionError: {exc}")
    try:
        Phase("nonsense", frozenset({Movement.NS_THROUGH, Movement.EW_THROUGH}))
        raise AssertionError("a conflicting phase must be rejected at construction")
    except ConflictingPhaseError as exc:
        print(f"  ConflictingPhaseError: {exc}")

    # --- 4. actuated control skips approaches nobody has called -------------
    print("== Actuated control: empty approaches are skipped, not waited out ==")
    actuated, sim = build(ActuatedSelector(gap_threshold=3.0), min_green=5, max_green=20)
    actuated.vehicle_arrives(Movement.NS_THROUGH, 20)
    sim.run(60)
    served_ns = actuated.detector(Movement.NS_THROUGH).served
    served_ew = actuated.detector(Movement.EW_THROUGH).served
    assert served_ns > 0 and served_ew == 0, (served_ns, served_ew)
    assert actuated.phase.name == "NS-through", actuated.phase.name
    print(f"  60s of north-south-only traffic: {served_ns} vehicles served, EW never called, "
          f"controller resting in {actuated.phase.name}")

    # --- 5. adaptive extension: max-out versus gap-out -----------------------
    print("== A green ends because the traffic thinned, or because the cap ran out ==")
    steady, sim = build(ActuatedSelector(gap_threshold=3.0), min_green=5, max_green=12)
    steady.vehicle_arrives(Movement.EW_THROUGH, 10)     # someone waiting on the cross street
    steady.vehicle_arrives(Movement.NS_THROUGH, 5)
    green_started: float | None = None
    held = 0.0
    for _ in range(120):
        # A car every second on the north-south approach: the gap never opens, so only the
        # max-green cap can end this green.
        sim.step(on_second=lambda c: c.vehicle_arrives(Movement.NS_THROUGH))
        in_ns_green = steady.phase.name == "NS-through" and steady.stage is PhaseStage.GREEN
        if in_ns_green and green_started is None:
            green_started = steady.now
        elif not in_ns_green and green_started is not None:
            held = steady.now - green_started
            break
    assert steady.stats.max_outs >= 1, steady.stats
    assert 12 <= held <= 14, held
    print(f"  continuous arrivals extended the NS green to {held:.0f}s, then it hit the "
          f"max_green=12 cap ({steady.stats.max_outs} max-out)")

    thin, sim = build(ActuatedSelector(gap_threshold=3.0), min_green=5, max_green=30)
    thin.vehicle_arrives(Movement.EW_THROUGH, 5)
    thin.vehicle_arrives(Movement.NS_THROUGH, 2)
    sim.run_until(lambda: thin.phase.name == "NS-through" and thin.stage is PhaseStage.GREEN)
    start = thin.now
    sim.run_until(lambda: thin.stage is not PhaseStage.GREEN)
    assert thin.now - start <= 8, thin.now - start
    assert thin.stats.gap_outs >= 1
    print(f"  with no further arrivals the same green gapped out after {thin.now - start:.0f}s "
          f"(min_green=5, cap never reached)")

    # --- 6. pedestrians: a button is a call, and it must be answered --------
    print("== A pedestrian button is a call ==")
    walk, sim = build(ActuatedSelector(), min_green=6, max_green=20)
    walk.vehicle_arrives(Movement.EW_THROUGH, 30)
    sim.run(30)
    walk.press_button(Movement.PED_EW)
    waited = sim.run_until(lambda: walk.state_of(Movement.PED_EW) is SignalState.GREEN)
    assert waited <= 60, waited
    assert walk.state_of(Movement.NS_THROUGH) is SignalState.RED, "conflicting traffic must be red"
    assert Movement.EW_THROUGH in walk.greens(), "the parallel traffic runs with the walk"
    print(f"  button pressed, WALK granted {waited}s later; NS traffic "
          f"{walk.state_of(Movement.NS_THROUGH).value}, EW traffic "
          f"{walk.state_of(Movement.EW_THROUGH).value} (parallel, not conflicting)")
    ped = walk.signals[Movement.PED_EW]
    sim.run_until(lambda: ped.state is SignalState.AMBER)
    assert ped.display() == "FLASH-DONT-WALK", ped.display()
    assert walk.stats.pedestrians_served >= 1
    print(f"  WALK ran its full {walk.phase.walk}s, then {ped.display()} for "
          f"{walk.phase.ped_clear}s — the crossing clears before the vehicle green does")

    # --- 7. same button, two policies ---------------------------------------
    print("== Same button, two policies ==")
    waits: dict[str, int] = {}
    for selector in (ActuatedSelector(), PedestrianPrioritySelector()):
        junction, jsim = build(selector, min_green=6, max_green=25)
        for movement in (Movement.NS_THROUGH, Movement.EW_LEFT, Movement.NS_LEFT):
            junction.vehicle_arrives(movement, 25)
        jsim.run(10)
        junction.press_button(Movement.PED_EW)
        waits[selector.name] = jsim.run_until(
            lambda j=junction: j.state_of(Movement.PED_EW) is SignalState.GREEN, limit=400)
        print(f"  {selector.name:<28} pedestrian waited {waits[selector.name]:3d}s")
    assert waits["PedestrianPrioritySelector"] <= waits["ActuatedSelector"], waits

    # --- 8. preemption reorders phases but not the clearance times ----------
    print("== Preemption changes the order of phases, never the safety intervals ==")
    emergency, sim = build(ActuatedSelector(), min_green=8, max_green=30)
    emergency.vehicle_arrives(Movement.NS_THROUGH, 40)
    sim.run_until(lambda: emergency.phase.name == "NS-through"
                  and emergency.stage is PhaseStage.GREEN)
    sim.run(2)                                          # only 2s into the minimum green
    emergency.request_preemption(Movement.EW_THROUGH)
    to_amber = sim.run_until(
        lambda: emergency.state_of(Movement.NS_THROUGH) is SignalState.AMBER)
    assert to_amber >= 4, f"the minimum green must still be honoured, waited {to_amber}s"
    to_green = sim.run_until(
        lambda: emergency.state_of(Movement.EW_THROUGH) is SignalState.GREEN)
    assert emergency.state_of(Movement.NS_THROUGH) is SignalState.RED
    assert emergency.preemption is None, "the call clears once it has been served"
    assert to_green >= emergency.phase.amber + emergency.phase.all_red
    print(f"  emergency call served {to_amber + to_green}s later, after the rest of min-green, "
          f"a full amber and a full all-red")

    # --- 9. a fault degrades to give-way, it does not guess -----------------
    print("== A cabinet fault becomes a give-way junction, not a guess ==")
    emergency.enter_fault_mode()
    sim.run(20)
    assert emergency.greens() == set(), "a faulted junction must never grant green"
    assert all(s.state is SignalState.FLASHING for s in emergency.signals.values())
    print(f"  cabinet fault: every head {SignalState.FLASHING.value}, 0 greens for 20s after")

    # --- 10. 20 minutes of mixed traffic, invariant asserted every tick ------
    print("== 20 minutes of mixed traffic ==")
    busy, sim = build(PedestrianPrioritySelector(), min_green=6, max_green=25)
    arrivals = 0

    def traffic(controller: IntersectionController) -> None:
        nonlocal arrivals
        second = int(controller.now)
        for period, movement in ((2, Movement.NS_THROUGH), (3, Movement.EW_THROUGH),
                                 (23, Movement.NS_LEFT), (31, Movement.EW_LEFT)):
            if second % period == 0:
                controller.vehicle_arrives(movement)
                arrivals += 1
        if second % 97 == 0:
            controller.press_button(Movement.PED_NS)

    for _ in range(1200):
        sim.step(on_second=traffic)
        assert not conflicting_pairs(busy.live_movements()), busy.snapshot()
    queued = sum(busy.detector(m).queue for m in Movement if not m.is_pedestrian)
    # Conservation: every vehicle that arrived is either through the junction or still queued.
    assert busy.stats.vehicles_served + queued == arrivals, (busy.stats, queued, arrivals)
    assert busy.stats.pedestrians_served > 0 and busy.stats.phase_changes > 20
    print(f"  {arrivals} vehicles arrived, {busy.stats.vehicles_served} discharged, "
          f"{queued} still queued")
    print(f"  {busy.stats.phase_changes} phase changes, {busy.stats.gap_outs} gap-outs, "
          f"{busy.stats.max_outs} max-outs, {busy.stats.pedestrians_served} pedestrians served")
    print("all traffic signal invariants hold")


if __name__ == "__main__":
    demo()
