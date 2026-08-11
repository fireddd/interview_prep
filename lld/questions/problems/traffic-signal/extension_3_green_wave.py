"""Extension 3 — coordinating a corridor into a green wave, and what that does to the contract.

Three intersections on one arterial. A `CorridorPlan` gives every intersection the same cycle
length and a different offset, so the coordinated green opens just as the platoon from upstream
arrives. Each junction is still an unmodified `IntersectionController`; the plan reaches it only
through the `PhaseSelector` seam, by answering the two questions the controller already asks —
should this green be extended, and which phase runs next.

Client-contract delta, and it is not small. At a coordinated intersection `Phase.max_green` no
longer bounds the coordinated phase: a green that is holding the wave open runs to the plan's
force-off even if that is longer than `max_green`, and a green that gaps out early does *not*
hand the time to the next phase — it hands it back to the coordinated phase (early return to
green). In exchange the client gets a bound it did not have before: every calling phase is served
at least once per `cycle` seconds, which is a stronger and more useful fairness statement than a
per-green cap. `min_green`, `amber`, `all_red`, the per-head transition table and the conflict
monitor are untouched, and the demo asserts the invariant at all three junctions on every tick.

The tension is named and defended in `extensions.md`; the short version is that "serve whoever is
waiting here" and "hold this green so the platoon flows" are both correct, they disagree, and the
resolution is to let them disagree inside a window whose edges are fixed by the plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from solution import (
    ActuatedSelector,
    IntersectionController,
    ManualClock,
    Movement,
    Phase,
    PhaseSelector,
    PhaseStage,
    SignalState,
    Simulation,
    conflicting_pairs,
)

ARTERIAL = Movement.EW_THROUGH
SIDE = Movement.NS_THROUGH

#: Two phases, shared by every intersection in the corridor. `Phase` is a frozen dataclass, so one
#: instance can safely serve three cabinets — and sharing it makes `phase is plan.coordinated` a
#: legitimate identity test rather than a name comparison.
CORRIDOR_PHASES: tuple[Phase, ...] = (
    Phase("arterial", frozenset({Movement.EW_THROUGH, Movement.PED_EW}),
          min_green=6, max_green=15, amber=3, all_red=2),
    Phase("side", frozenset({Movement.NS_THROUGH, Movement.PED_NS}),
          min_green=6, max_green=15, amber=3, all_red=2),
)
COORDINATED = CORRIDOR_PHASES[0]
CLEARANCE = COORDINATED.amber + COORDINATED.all_red      # lost time at every phase change


@dataclass(frozen=True, slots=True)
class CorridorPlan:
    """A common cycle, one offset per intersection, and the point where the wave closes.

    `split` is the local time at which the coordinated green force-offs. Everything after it —
    clearance, the side street, clearance again — has to fit in `cycle - split`, which is the
    arithmetic that makes coordination a corridor-wide decision rather than a local one.
    """

    cycle: int
    split: int
    travel: int
    offsets: tuple[int, ...]

    def __post_init__(self) -> None:
        side_slot = self.cycle - self.split - 2 * CLEARANCE
        if side_slot < CORRIDOR_PHASES[1].min_green:
            raise ValueError(
                f"cycle {self.cycle} with split {self.split} leaves {side_slot}s for the side "
                f"street, less than its {CORRIDOR_PHASES[1].min_green}s minimum green")

    def local(self, node: int, now: float) -> float:
        """Where `now` falls in this intersection's own cycle. 0 is when the wave opens here."""
        return (now - self.offsets[node]) % self.cycle

    @staticmethod
    def progressive(nodes: int, cycle: int, split: int, travel: int) -> CorridorPlan:
        """Offsets that step by the travel time: the classic forward progression."""
        return CorridorPlan(cycle, split, travel,
                            tuple((node * travel) % cycle for node in range(nodes)))

    @staticmethod
    def simultaneous(nodes: int, cycle: int, split: int, travel: int) -> CorridorPlan:
        """Every intersection green at the same instant. A common cycle, and no wave at all."""
        return CorridorPlan(cycle, split, travel, tuple(0 for _ in range(nodes)))


class CorridorSelector(PhaseSelector):
    """The plan, expressed entirely through the two questions the controller already asks.

    Composition on both sides: it holds the plan, and it holds an `ActuatedSelector` it delegates
    the side street to. Local actuation still decides when the side street has had enough; what it
    no longer decides is when the arterial gives way.
    """

    def __init__(self, plan: CorridorPlan, node: int, gap_threshold: float = 3.0) -> None:
        self.plan = plan
        self.node = node
        self._local_actuated = ActuatedSelector(gap_threshold)

    @property
    def name(self) -> str:
        return f"CorridorSelector(node={self.node}, offset={self.plan.offsets[self.node]})"

    def force_off(self, now: float) -> bool:
        """True once the coordinated window has closed for this cycle at this intersection."""
        return self.plan.local(self.node, now) >= self.plan.split

    def should_extend(self, phase: Phase, controller: IntersectionController) -> bool:
        if phase is COORDINATED:
            # The whole coordination decision, in one line. Note what is *not* consulted: the
            # arterial detectors, and `phase.max_green`. The green is being held for traffic that
            # has not arrived yet, so local demand cannot answer the question.
            return not self.force_off(controller.now)
        # The side street is actuated, but inside a slot with a hard right-hand edge: it must be
        # off the air in time for the clearance to finish before the wave opens again.
        local = self.plan.local(self.node, controller.now)
        if local >= self.plan.cycle - CLEARANCE:
            return False
        return self._local_actuated.should_extend(phase, controller)

    def next_phase(self, phases: Sequence[Phase], current: int,
                   controller: IntersectionController) -> int:
        coordinated = phases.index(COORDINATED)
        if current != coordinated:
            return coordinated          # always return to the arterial: early return to green
        side = 1 - coordinated
        if controller.demand_for(phases[side]) > 0:
            return side
        return current                  # nobody on the side street: rest in the coordinated phase


# ---------------------------------------------------------------------------
# The corridor
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Probe:
    """A vehicle riding the arterial. It observes the signals; it never influences them.

    Keeping the probe out of the detectors is what makes the comparison between two plans fair:
    both runs see byte-identical background traffic, so every difference in the stop count is
    attributable to the offsets and to nothing else.
    """

    label: str
    node: int = 0
    due: float = 0.0
    stops: int = 0
    delay: float = 0.0
    finished_at: float | None = None
    _stopped_here: bool = False


class Corridor:
    """Three cabinets, one plan, and a platoon of probes travelling between them."""

    def __init__(self, plan: CorridorPlan, nodes: int = 3, coordinated: bool = True,
                 seed_offsets: Sequence[int] = (0, 3, 7),
                 side_period: int | None = 3) -> None:
        self.plan = plan
        self.nodes = nodes
        self.side_period = side_period       # None models a side street with no traffic at all
        self.clock = ManualClock()
        self.controllers: list[IntersectionController] = []
        self.sims: list[Simulation] = []
        for node in range(nodes):
            selector: PhaseSelector = (CorridorSelector(plan, node) if coordinated
                                       else ActuatedSelector())
            controller = IntersectionController(CORRIDOR_PHASES, selector, self.clock)
            self.controllers.append(controller)
            self.sims.append(Simulation(controller, self.clock))
        self.probes: list[Probe] = []
        self.side_queue_seconds = 0.0
        self.seed_offsets = tuple(seed_offsets)
        self._seed()

    def _seed(self) -> None:
        # Different starting queues per junction, so the uncoordinated corridor is not accidentally
        # synchronised by having been handed identical inputs.
        for node, extra in enumerate(self.seed_offsets):
            self.controllers[node].vehicle_arrives(SIDE, 2 + extra)
            self.controllers[node].vehicle_arrives(ARTERIAL, 2 + node)

    def release(self, labels: Sequence[str], at: float, headway: int = 2) -> None:
        for index, label in enumerate(labels):
            self.probes.append(Probe(label, node=0, due=at + index * headway))

    def background(self, controller: IntersectionController) -> None:
        second = int(controller.now)
        if second % 2 == 0:
            controller.vehicle_arrives(ARTERIAL)
        if self.side_period is not None and second % self.side_period == 0:
            controller.vehicle_arrives(SIDE)

    def step(self) -> None:
        """One second: advance the clock once, tick every cabinet, then move the platoon."""
        self.clock.advance()
        now = self.clock()
        for controller in self.controllers:
            self.background(controller)
            controller.tick()
            assert not conflicting_pairs(controller.live_movements()), controller.snapshot()
            self.side_queue_seconds += controller.detector(SIDE).queue
        self._move(now)

    def run(self, seconds: int) -> None:
        for _ in range(seconds):
            self.step()

    def _move(self, now: float) -> None:
        for probe in self.probes:
            if probe.finished_at is not None or now < probe.due:
                continue
            controller = self.controllers[probe.node]
            if controller.state_of(ARTERIAL) is SignalState.GREEN:
                probe._stopped_here = False
                probe.node += 1
                if probe.node == self.nodes:
                    probe.finished_at = now
                else:
                    probe.due = now + self.plan.travel
            else:
                if not probe._stopped_here:
                    probe.stops += 1
                    probe._stopped_here = True
                probe.delay += 1.0
                probe.due = now + 1.0

    # -- reporting ----------------------------------------------------------
    @property
    def stops(self) -> int:
        return sum(p.stops for p in self.probes)

    @property
    def probe_delay(self) -> float:
        return sum(p.delay for p in self.probes)

    def arrived(self) -> int:
        return sum(1 for p in self.probes if p.finished_at is not None)

    def side_served(self) -> int:
        return sum(c.detector(SIDE).served for c in self.controllers)


def run_platoon(plan: CorridorPlan, coordinated: bool = True, warmup: int = 120,
                release_at: int = 0, size: int = 6, duration: int = 200) -> Corridor:
    """Warm the corridor up into its steady cycle, then release a platoon and watch it travel."""
    corridor = Corridor(plan, coordinated=coordinated)
    corridor.run(warmup)
    start = int(corridor.clock()) + release_at
    corridor.release([f"car-{i}" for i in range(size)], at=start)
    corridor.run(duration)
    return corridor


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    cycle, split, travel = 40, 20, 10
    progressive = CorridorPlan.progressive(3, cycle, split, travel)
    simultaneous = CorridorPlan.simultaneous(3, cycle, split, travel)

    print("== The plan is arithmetic before it is code ==")
    assert progressive.offsets == (0, 10, 20), progressive.offsets
    assert cycle - split - 2 * CLEARANCE == 10, "the side street's slot"
    try:
        CorridorPlan.progressive(3, cycle=30, split=22, travel=10)
        raise AssertionError("a split that starves the side street must be rejected")
    except ValueError as exc:
        print(f"  ValueError: {exc}")
    print(f"  cycle {cycle}s = arterial {split}s + {CLEARANCE}s clearance + side "
          f"{cycle - split - 2 * CLEARANCE}s + {CLEARANCE}s clearance; offsets "
          f"{progressive.offsets} step by the {travel}s travel time")

    print("== The corridor locks onto the plan, and stays locked ==")
    corridor = Corridor(progressive)
    starts: list[list[float]] = [[] for _ in range(3)]
    previous = [None] * 3
    for _ in range(400):
        corridor.step()
        for node, controller in enumerate(corridor.controllers):
            green = controller.phase is COORDINATED and controller.stage is PhaseStage.GREEN
            if green and previous[node] is False:
                starts[node].append(controller.now)
            previous[node] = green
    locked_after: list[int] = []
    for node in range(3):
        locals_ = [progressive.local(node, t) for t in starts[node]]
        assert len(locals_) >= 8, (node, locals_)
        first = next(i for i, value in enumerate(locals_) if value == 0.0)
        assert first <= 2, (node, locals_)       # lock-in inside two cycles, from a cold start
        assert all(value == 0.0 for value in locals_[first:]), (node, locals_)
        locked_after.append(first)
        settled = starts[node][first:]
        gaps = [b - a for a, b in zip(settled, settled[1:])]
        assert all(gap == cycle for gap in gaps), (node, gaps)
    print(f"  from a cold start the three junctions locked on after {locked_after} greens; "
          f"after that every arterial green opens at local time 0, every {cycle}s, forever")

    print("== max_green is overruled, and something better replaces it ==")
    ctrl0 = corridor.controllers[0]
    lengths: list[float] = []
    green_since: float | None = None
    was_green = True                    # the corridor is mid-green; only whole greens are measured
    for _ in range(200):
        corridor.step()
        arterial_green = (ctrl0.phase is COORDINATED and ctrl0.stage is PhaseStage.GREEN)
        if arterial_green and not was_green:
            green_since = ctrl0.now
        elif not arterial_green and green_since is not None:
            lengths.append(ctrl0.now - green_since)
            green_since = None
        was_green = arterial_green
    assert lengths, lengths
    assert all(length == split for length in lengths), lengths
    assert split > COORDINATED.max_green, (split, COORDINATED.max_green)
    print(f"  every coordinated green ran exactly {split}s — past max_green="
          f"{COORDINATED.max_green}, stopped dead on the plan's force-off")
    for node, controller in enumerate(corridor.controllers):
        assert controller.detector(SIDE).served > 0, node
    print(f"  and the side street was still served every cycle at all three junctions "
          f"({corridor.side_served()} vehicles) — a per-cycle guarantee instead of a per-green cap")

    print("== The wave: same traffic, same cycle, different offsets ==")
    wave = run_platoon(progressive)
    flat = run_platoon(simultaneous)
    assert wave.arrived() == 6 and flat.arrived() == 6, (wave.arrived(), flat.arrived())
    print(f"  progressive offsets {progressive.offsets}: {wave.stops} stops, "
          f"{wave.probe_delay:.0f}s of probe delay")
    print(f"  simultaneous offsets {simultaneous.offsets}: {flat.stops} stops, "
          f"{flat.probe_delay:.0f}s of probe delay")
    assert wave.stops < flat.stops, (wave.stops, flat.stops)
    assert wave.probe_delay < flat.probe_delay, (wave.probe_delay, flat.probe_delay)

    print("== Where the two optima actually collide ==")
    collision = Corridor(progressive)
    collision.run(120)
    node = 1
    ctrl = collision.controllers[node]
    # Wind to the middle of the coordinated green at this junction, with the side street queued.
    for _ in range(cycle * 2):
        collision.step()
        local = progressive.local(node, ctrl.now)
        if ctrl.phase is COORDINATED and ctrl.stage is PhaseStage.GREEN and local == split / 2:
            break
    local = progressive.local(node, ctrl.now)
    assert local == split / 2, local
    queued = ctrl.detector(SIDE).queue
    assert queued > 0, "the side street is waiting"
    assert ctrl.state_of(SIDE) is SignalState.RED
    # Local optimum: serve the queue now. Global optimum: hold, the platoon is still upstream.
    waited = 0
    while ctrl.state_of(SIDE) is not SignalState.GREEN:
        collision.step()
        waited += 1
        assert waited <= cycle, waited
    assert waited == split / 2 + CLEARANCE, waited
    print(f"  {queued} vehicles waiting on the side street at local t{local:.0f}; the junction "
          f"held the arterial green for another {split / 2:.0f}s to the force-off, then paid the "
          f"{CLEARANCE}s clearance — side green {waited}s later, inside one {cycle}s cycle")

    print("== Outside the window, the same selector yields immediately ==")
    # An empty side street: with nothing calling, the arterial rests green straight through the
    # force-off, which is the coordinated version of `ActuatedSelector`'s rest-in-phase.
    late = Corridor(progressive, side_period=None)
    late.run(160)
    ctrl = late.controllers[0]
    for _ in range(cycle * 2):
        if (ctrl.phase is COORDINATED and ctrl.stage is PhaseStage.GREEN
                and progressive.local(0, ctrl.now) >= split + 2):
            break
        late.step()
    resting_local = progressive.local(0, ctrl.now)
    assert resting_local >= split, resting_local
    assert ctrl.detector(SIDE).queue == 0, ctrl.detector(SIDE).queue
    ctrl.vehicle_arrives(SIDE)                       # one car, arriving past the force-off
    waited = 0
    while ctrl.state_of(SIDE) is not SignalState.GREEN:
        late.step()
        waited += 1
        assert waited <= cycle, waited
    # One tick for the cabinet to read the input card, then the clearance in full. Nothing else:
    # no hold, no waiting for the next cycle.
    assert waited == CLEARANCE + 1, waited
    print(f"  a call arriving at local t{resting_local:.0f} (past the force-off) cost 1s of input "
          f"latency plus the {CLEARANCE}s clearance and nothing more: the hold applies inside the "
          f"window, never outside it")

    print("== What coordination costs the side street ==")
    coordinated_run = Corridor(progressive)
    coordinated_run.run(400)
    independent_run = Corridor(progressive, coordinated=False)
    independent_run.run(400)
    print(f"  coordinated: {coordinated_run.side_queue_seconds:.0f} side-street queue-seconds, "
          f"{coordinated_run.side_served()} served")
    print(f"  independent: {independent_run.side_queue_seconds:.0f} side-street queue-seconds, "
          f"{independent_run.side_served()} served")
    assert coordinated_run.side_queue_seconds > independent_run.side_queue_seconds, (
        coordinated_run.side_queue_seconds, independent_run.side_queue_seconds)
    # Worth being precise about *why* the gap is so wide: the plan gives the side street 10s of
    # green per 40s cycle, which discharges 0.25 vehicles/s against an arrival rate of 0.33/s.
    # The approach is oversaturated by the split, so its queue grows without bound, while the
    # actuated corridor simply gives it the green it asks for.
    coord_queue = sum(c.detector(SIDE).queue for c in coordinated_run.controllers)
    free_queue = sum(c.detector(SIDE).queue for c in independent_run.controllers)
    assert coord_queue > 3 * free_queue, (coord_queue, free_queue)
    print(f"  the split hands the side street {cycle - split - 2 * CLEARANCE}s of green per "
          f"{cycle}s cycle — 0.25 veh/s against 0.33 arriving, so its queue grows without bound "
          f"({coord_queue} left standing vs {free_queue}). Fixing that means re-timing the whole "
          f"corridor, not this junction.")

    probe_wave = run_platoon(progressive)
    probe_free = run_platoon(progressive, coordinated=False)
    print(f"  arterial probes: {probe_wave.stops} stops coordinated vs {probe_free.stops} "
          f"independent — the corridor buys the arterial its wave with the side street's time")
    assert probe_wave.stops < probe_free.stops, (probe_wave.stops, probe_free.stops)

    print("== The invariant survived both optima ==")
    total_checks = sum(c.stats.safety_checks for c in coordinated_run.controllers)
    assert total_checks >= 1200, total_checks
    for controller in coordinated_run.controllers:
        assert not conflicting_pairs(controller.live_movements()), controller.snapshot()
    print(f"  {total_checks} conflict-monitor checks across the corridor, 0 violations: the plan "
          f"only ever chose a phase — it never touched a head")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
