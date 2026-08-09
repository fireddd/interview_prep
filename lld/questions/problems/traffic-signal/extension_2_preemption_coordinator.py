"""Extension 2 — prioritised preemption with a hold and a recovery.

`solution.py` has a one-slot preemption: set a movement, and the next phase serves it. That is
enough for a single ambulance and nothing else. This adds the state a real cabinet keeps around
it — a priority-ordered call queue (emergency outranks transit), a bounded *hold* that keeps the
serving green up until the vehicle has actually passed, and a *recovery* that returns to the phase
the call interrupted instead of letting the rotation swallow it.

Client-contract delta: the client stops calling `controller.request_preemption` directly and calls
`coordinator.call(movement, Priority.EMERGENCY, "ambulance-7")` instead; it must give the
coordinator one tick of input time per second, which is exactly the existing `on_second` hook:
`sim.step(on_second=coordinator.on_second)`. The controller is unmodified; the coordinator drives
it through the same two public levers a client already has (`request_preemption`, and a
`PhaseSelector`). One rule of the old contract is deliberately bent: `max_green` no longer caps a
green that is being held for an emergency. It is replaced by a second, explicit cap — `max_hold` —
so the exception is bounded rather than open, and the demo proves a stuck detector cannot own the
junction.

What cannot be bent, and the point of the exercise: you can never go green without first taking
every conflicting movement through amber and all-red, so a preemption costs at least
`amber + all_red` seconds, plus whatever is left of the running minimum green. The coordinator
measures that floor and asserts nothing ever beats it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Sequence

from solution import (
    ActuatedSelector,
    IntersectionController,
    ManualClock,
    Movement,
    Phase,
    PhaseStage,
    SignalState,
    Simulation,
    conflicting_pairs,
    standard_phases,
)


class Priority(IntEnum):
    """Higher wins. Transit priority is a courtesy; an emergency call is not."""

    TRANSIT = 1
    EMERGENCY = 3


@dataclass(slots=True)
class Call:
    movement: Movement
    priority: Priority
    label: str
    requested_at: float
    granted_at: float | None = None      # when the movement actually showed green
    released_at: float | None = None     # when the hold ended and normal service resumed

    @property
    def latency(self) -> float:
        if self.granted_at is None:
            raise ValueError(f"call {self.label!r} has not been granted")
        return self.granted_at - self.requested_at


@dataclass(slots=True)
class PreemptionStats:
    calls: int = 0
    granted: int = 0
    upgrades: int = 0            # a live call displaced by a higher-priority one
    hold_seconds: float = 0.0
    recoveries: int = 0
    capped_holds: int = 0        # holds cut short by max_hold rather than by the vehicle passing


class PriorityAwareSelector(ActuatedSelector):
    """Actuated, with two questions delegated to the coordinator.

    Composition over inheritance would be nicer still, but `should_extend`/`next_phase` *is* the
    seam the controller consults, so the honest implementation is a selector that forwards. It
    keeps working with no coordinator attached, which is what makes it safe to install by default.
    """

    def __init__(self, gap_threshold: float = 3.0) -> None:
        super().__init__(gap_threshold)
        self.coordinator: PreemptionCoordinator | None = None

    def should_extend(self, phase: Phase, controller: IntersectionController) -> bool:
        coord = self.coordinator
        if coord is not None and coord.holding and phase.serves(coord.held_movement):
            # The one place max_green is overruled. `hold_until` is already capped by max_hold,
            # so this cannot become an unbounded green however long the detector stays stuck.
            return controller.now < coord.hold_until
        return super().should_extend(phase, controller)

    def next_phase(self, phases: Sequence[Phase], current: int,
                   controller: IntersectionController) -> int:
        coord = self.coordinator
        if coord is not None:
            target = coord.take_recovery()
            if target is not None and target != current:
                return target
        return super().next_phase(phases, current, controller)


class PreemptionCoordinator:
    """Call queue, hold timer and recovery target — all outside the controller.

    Runs once per second, immediately after the cabinet's tick. That ordering is not an accident:
    the coordinator has to *observe* the heads the tick just produced, and every lever it then
    pulls (`request_preemption`, the hold flag the selector reads) is consumed by the next tick —
    the same input-card discipline the controller docstring describes for buttons and loops.
    """

    def __init__(self, controller: IntersectionController, phases: Sequence[Phase],
                 selector: PriorityAwareSelector, dwell: float = 6.0,
                 max_hold: float = 12.0) -> None:
        self.controller = controller
        self.phases = list(phases)
        self.dwell = dwell
        self.max_hold = max_hold
        self.stats = PreemptionStats()
        self.history: list[Call] = []
        self._queue: list[Call] = []
        self._active: Call | None = None
        self._hold_started: float | None = None
        self._hold_until: float | None = None
        self._interrupted: int | None = None
        self._recover_to: int | None = None
        selector.coordinator = self
        self._selector = selector

    # -- client surface -----------------------------------------------------
    def call(self, movement: Movement, priority: Priority, label: str) -> Call:
        """Place a call. Validated immediately, exactly like `request_preemption` would."""
        if not any(phase.serves(movement) for phase in self.phases):
            raise ValueError(f"no phase serves {movement.name}")
        entry = Call(movement, priority, label, self.controller.now)
        self._queue.append(entry)
        self.stats.calls += 1
        return entry

    def extend_dwell(self, seconds: float = 2.0) -> None:
        """The vehicle still has not passed. Bounded by max_hold, so this cannot run forever."""
        if self._hold_until is None or self._hold_started is None:
            return
        self._hold_until = min(self._hold_until + seconds, self._hold_started + self.max_hold)

    @property
    def holding(self) -> bool:
        return self._hold_until is not None

    @property
    def hold_until(self) -> float:
        if self._hold_until is None:
            raise ValueError("not holding")
        return self._hold_until

    @property
    def held_movement(self) -> Movement:
        if self._active is None:
            raise ValueError("no active call")
        return self._active.movement

    @property
    def active(self) -> Call | None:
        return self._active

    def pending(self) -> list[str]:
        return [c.label for c in sorted(self._queue, key=self._rank)]

    def take_recovery(self) -> int | None:
        target, self._recover_to = self._recover_to, None
        if target is not None:
            self.stats.recoveries += 1
        return target

    # -- the once-a-second step ---------------------------------------------
    def on_second(self, controller: IntersectionController) -> None:
        now = controller.now
        self._promote(now)
        if self._active is None:
            return
        green = controller.state_of(self._active.movement) is SignalState.GREEN
        if self._hold_until is None:
            if green:
                self._begin_hold(now)
        elif now >= self._hold_until or not green:
            # Either the dwell expired, or the green went away underneath us — a max-out, a fault,
            # anything. A hold is a request to keep a green that exists; it is never a claim on
            # one that has already stepped down to amber.
            self._end_hold(now)

    # -- internals ----------------------------------------------------------
    @staticmethod
    def _rank(call: Call) -> tuple[int, float]:
        return (-int(call.priority), call.requested_at)

    def _promote(self, now: float) -> None:
        if not self._queue:
            return
        self._queue.sort(key=self._rank)
        best = self._queue[0]
        if self._active is None:
            self._queue.pop(0)
            self._activate(best, now)
        elif best.priority > self._active.priority:
            # A higher call displaces a live one. The displaced call goes back in the queue and
            # will be re-served afterwards; the junction pays a second full clearance for this,
            # which is the honest price and the reason priority levels are few.
            self._queue.pop(0)
            self._queue.append(self._active)
            self.stats.upgrades += 1
            self._clear_hold()
            self._activate(best, now)

    def _activate(self, call: Call, now: float) -> None:
        current = self._index_of(self.controller.phase)
        if not self.controller.phase.serves(call.movement):
            self._interrupted = current
        self._active = call
        self.controller.request_preemption(call.movement)

    def _begin_hold(self, now: float) -> None:
        assert self._active is not None
        self._hold_started = now
        self._hold_until = now + min(self.dwell, self.max_hold)
        self._active.granted_at = now
        self.stats.granted += 1

    def _end_hold(self, now: float) -> None:
        assert self._active is not None and self._hold_started is not None
        held = now - self._hold_started
        self.stats.hold_seconds += held
        if held >= self.max_hold:
            self.stats.capped_holds += 1
        self._active.released_at = now
        self.history.append(self._active)
        self._active = None
        self._clear_hold()
        self._recover_to = self._interrupted
        self._interrupted = None

    def _clear_hold(self) -> None:
        self._hold_started = None
        self._hold_until = None

    def _index_of(self, phase: Phase) -> int:
        for index, candidate in enumerate(self.phases):
            if candidate is phase:
                return index
        raise ValueError(f"phase {phase.name!r} is not in this plan")


def build(dwell: float = 6.0, max_hold: float = 12.0, min_green: int = 8, max_green: int = 30
          ) -> tuple[IntersectionController, Simulation, PreemptionCoordinator]:
    clock = ManualClock()
    phases = standard_phases(min_green, max_green)
    selector = PriorityAwareSelector()
    controller = IntersectionController(phases, selector, clock)
    sim = Simulation(controller, clock)
    return controller, sim, PreemptionCoordinator(controller, phases, selector, dwell, max_hold)


def _run(sim: Simulation, coord: PreemptionCoordinator, seconds: int,
         extra=None) -> None:
    for _ in range(seconds):
        sim.step(on_second=extra)          # arrivals and calls land before the cabinet ticks
        coord.on_second(sim.controller)    # the coordinator reads the heads the tick produced
        assert not conflicting_pairs(sim.controller.live_movements()), sim.controller.snapshot()


def _run_until(sim: Simulation, coord: PreemptionCoordinator, predicate, limit: int = 200,
               extra=None) -> int:
    for elapsed in range(limit):
        if predicate():
            return elapsed
        _run(sim, coord, 1, extra)
    raise AssertionError(f"condition not reached within {limit}s")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    print("== Preemption has a floor: the rest of min-green, a full amber, a full all-red ==")
    ctrl, sim, coord = build(min_green=8, max_green=30)
    ctrl.vehicle_arrives(Movement.NS_THROUGH, 60)
    _run_until(sim, coord, lambda: ctrl.phase.name == "NS-through"
               and ctrl.stage is PhaseStage.GREEN)
    _run(sim, coord, 2)
    elapsed_at_call = ctrl.green_elapsed
    assert elapsed_at_call == 2.0, elapsed_at_call
    phase = ctrl.phase
    ambulance = coord.call(Movement.EW_THROUGH, Priority.EMERGENCY, "ambulance-7")
    latency = _run_until(sim, coord,
                         lambda: ctrl.state_of(Movement.EW_THROUGH) is SignalState.GREEN)
    expected = (phase.min_green - elapsed_at_call) + phase.amber + phase.all_red
    assert latency == expected, (latency, expected)
    assert ambulance.latency == float(latency), (ambulance.latency, latency)
    assert ctrl.state_of(Movement.NS_THROUGH) is SignalState.RED
    print(f"  call at green_elapsed={elapsed_at_call:.0f}s of a {phase.min_green}s minimum: "
          f"green in {latency}s = {phase.min_green - elapsed_at_call:.0f} left of min-green "
          f"+ {phase.amber} amber + {phase.all_red} all-red")

    floor = phase.amber + phase.all_red
    print(f"  the irreducible part is {floor}s: no phase change can be faster, because the "
          f"conflicting movements must clear the box first")

    print("== The hold keeps the green up until the vehicle has passed ==")
    green_at = ctrl.now
    assert coord.holding, "the hold starts the second the call goes green"
    _run_until(sim, coord, lambda: not coord.holding, limit=40)
    held = ctrl.now - green_at
    assert held == coord.dwell, (held, coord.dwell)
    assert ambulance.released_at == green_at + coord.dwell
    assert coord.stats.granted == 1 and coord.stats.capped_holds == 0, coord.stats
    print(f"  held {held:.0f}s of dwell after the ambulance got green, then normal service")

    print("== Recovery: the interrupted phase is re-served, not swallowed by the rotation ==")
    ctrl.vehicle_arrives(Movement.NS_LEFT, 40)         # what the rotation would pick next
    nxt = _run_until(sim, coord, lambda: ctrl.phase.name != "EW-through", limit=40)
    assert ctrl.phase.name == "NS-through", ctrl.phase.name
    assert coord.stats.recoveries == 1, coord.stats
    print(f"  {nxt}s later the junction returned to NS-through (interrupted at 2s of its green), "
          f"ahead of NS-left which had {ctrl.detector(Movement.NS_LEFT).queue} waiting")

    print("== A stuck detector cannot own the junction: max_hold caps the hold ==")
    ctrl2, sim2, coord2 = build(dwell=6.0, max_hold=10.0, min_green=6, max_green=8)
    ctrl2.vehicle_arrives(Movement.NS_THROUGH, 60)
    ctrl2.vehicle_arrives(Movement.EW_THROUGH, 60)
    _run_until(sim2, coord2, lambda: ctrl2.phase.name == "NS-through"
               and ctrl2.stage is PhaseStage.GREEN)
    coord2.call(Movement.EW_THROUGH, Priority.EMERGENCY, "fire-2")
    _run_until(sim2, coord2, lambda: coord2.holding, limit=40)
    start = ctrl2.now
    held_phase = ctrl2.phase
    green_started = ctrl2.green_elapsed
    _run_until(sim2, coord2, lambda: not coord2.holding, limit=60,
               extra=lambda c: coord2.extend_dwell(3.0))   # detector never releases
    stuck_hold = ctrl2.now - start
    assert stuck_hold == coord2.max_hold, (stuck_hold, coord2.max_hold)
    assert coord2.stats.capped_holds == 1, coord2.stats
    total_green = green_started + stuck_hold
    assert total_green > held_phase.max_green, (total_green, held_phase.max_green)
    assert total_green <= held_phase.max_green + coord2.max_hold, total_green
    print(f"  dwell extended every second, hold still ended at max_hold={coord2.max_hold:.0f}s; "
          f"green ran {total_green:.0f}s, past max_green={held_phase.max_green} but inside "
          f"max_green+max_hold — the cap is replaced, not removed")

    print("== Priority: an emergency call jumps a transit call, and displaces a live one ==")
    ctrl3, sim3, coord3 = build(dwell=4.0, max_hold=8.0, min_green=6, max_green=20)
    for movement in (Movement.NS_THROUGH, Movement.EW_THROUGH, Movement.NS_LEFT):
        ctrl3.vehicle_arrives(movement, 60)
    _run_until(sim3, coord3, lambda: ctrl3.phase.name == "NS-through"
               and ctrl3.stage is PhaseStage.GREEN)
    bus = coord3.call(Movement.NS_LEFT, Priority.TRANSIT, "route-12")
    medic = coord3.call(Movement.EW_THROUGH, Priority.EMERGENCY, "medic-3")
    assert coord3.pending() == ["medic-3", "route-12"], coord3.pending()
    _run(sim3, coord3, 1)
    assert coord3.active is medic, coord3.active
    _run_until(sim3, coord3, lambda: medic.granted_at is not None, limit=60)
    assert bus.granted_at is None, "the bus waits its turn"
    _run_until(sim3, coord3, lambda: bus.granted_at is not None, limit=90)
    assert bus.granted_at > medic.granted_at, (bus.granted_at, medic.granted_at)
    _run_until(sim3, coord3, lambda: len(coord3.history) == 2, limit=60)
    assert [c.label for c in coord3.history] == ["medic-3", "route-12"], coord3.history
    print(f"  medic-3 green at t{medic.granted_at:.0f}, route-12 at t{bus.granted_at:.0f}; "
          f"served in priority order, both paying the full clearance")

    print("== The displacement costs a second full clearance — and it is worth naming ==")
    ctrl4, sim4, coord4 = build(dwell=10.0, max_hold=20.0, min_green=6, max_green=20)
    for movement in (Movement.NS_LEFT, Movement.EW_THROUGH, Movement.NS_THROUGH):
        ctrl4.vehicle_arrives(movement, 60)
    _run_until(sim4, coord4, lambda: ctrl4.phase.name == "NS-through"
               and ctrl4.stage is PhaseStage.GREEN)
    tram = coord4.call(Movement.NS_LEFT, Priority.TRANSIT, "tram-4")
    _run_until(sim4, coord4, lambda: tram.granted_at is not None, limit=60)
    _run(sim4, coord4, 2)
    assert coord4.holding and coord4.held_movement is Movement.NS_LEFT
    rescue = coord4.call(Movement.EW_THROUGH, Priority.EMERGENCY, "rescue-1")
    _run(sim4, coord4, 1)
    assert coord4.active is rescue, coord4.active
    assert not coord4.holding, "the displaced hold is dropped the instant it is outranked"
    switch = _run_until(sim4, coord4,
                        lambda: ctrl4.state_of(Movement.EW_THROUGH) is SignalState.GREEN, limit=60)
    assert switch >= ctrl4.phase.amber + ctrl4.phase.all_red, switch
    assert coord4.stats.upgrades == 1, coord4.stats
    assert ctrl4.state_of(Movement.NS_LEFT) is SignalState.RED
    print(f"  rescue-1 displaced tram-4 mid-hold; the switch still took {switch}s "
          f"(>= {ctrl4.phase.amber} amber + {ctrl4.phase.all_red} all-red). Priority reorders "
          f"phases; it never shortens a clearance.")

    print("== 15 minutes of traffic with calls arriving throughout ==")
    ctrl5, sim5, coord5 = build(dwell=5.0, max_hold=10.0, min_green=6, max_green=25)
    placed = 0

    def traffic(c: IntersectionController) -> None:
        nonlocal placed
        second = int(c.now)
        for period, movement in ((2, Movement.NS_THROUGH), (3, Movement.EW_THROUGH),
                                 (17, Movement.NS_LEFT), (23, Movement.EW_LEFT)):
            if second % period == 0:
                c.vehicle_arrives(movement)
        if second % 120 == 60:
            coord5.call(Movement.EW_LEFT, Priority.EMERGENCY, f"ems-{second}")
            placed += 1
        elif second % 90 == 30:
            coord5.call(Movement.NS_LEFT, Priority.TRANSIT, f"bus-{second}")
            placed += 1

    _run(sim5, coord5, 900, extra=traffic)
    assert coord5.stats.calls == placed and placed >= 15, (coord5.stats, placed)
    assert len(coord5.history) >= placed - 2, (len(coord5.history), placed)
    latencies = [c.latency for c in coord5.history]
    floor5 = standard_phases()[0].amber + standard_phases()[0].all_red
    # Every call either found its movement already green (latency 0) or paid the clearance in
    # full. Nothing in between is reachable, whatever the priority.
    assert all(lat == 0.0 or lat >= floor5 for lat in latencies), latencies
    assert coord5.stats.recoveries >= 10, coord5.stats
    assert ctrl5.stats.safety_checks >= 900
    print(f"  {coord5.stats.calls} calls placed, {len(coord5.history)} served, "
          f"latency {min(latencies):.0f}-{max(latencies):.0f}s, "
          f"{coord5.stats.recoveries} recoveries, {coord5.stats.hold_seconds:.0f}s held")
    print(f"  {ctrl5.stats.safety_checks} conflict-monitor checks, 0 violations")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
