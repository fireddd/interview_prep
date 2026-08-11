"""Extension 1 — an exclusive pedestrian phase (a "scramble" / Barnes dance).

Adds a phase plan in which pedestrians never cross beside moving traffic. Every vehicle phase is
vehicles-only, and one extra phase grants WALK to both crossings at once with every vehicle head
red. A `ScrambleSelector` calls that phase the moment any button is pressed.

Client-contract delta: none. `Phase`, the phase list and `PhaseSelector` are already the seam —
`IntersectionController(scramble_phases(), ScrambleSelector(), clock)` is the whole change, and a
client that keeps passing `standard_phases()` behaves exactly as before. The interesting part is
what the existing machinery does for free: `Phase.__post_init__` accepts PED_NS + PED_EW together
because the conflict matrix says they do not conflict, and `_enter_green` still only lights a
crossing that was actually called, so an uncalled scramble phase costs nothing but is also skipped
by the actuated selector before it can cost anything.
"""

from __future__ import annotations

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
    standard_phases,
)

# ---------------------------------------------------------------------------
# The phase plan: data only, no new types
# ---------------------------------------------------------------------------


def scramble_phases(min_green: int = 6, max_green: int = 20) -> list[Phase]:
    """Four vehicles-only phases plus one all-pedestrian phase.

    The pedestrian movements are deliberately absent from the vehicle phases. That single edit to
    the data is what turns a conventional junction into a scramble: there is now no phase in which
    a walking pedestrian and a turning vehicle are both live, so the crossing risk that the
    conflict matrix cannot express (a permitted right turn nosing across a WALK) cannot arise.
    """
    return [
        Phase("NS-left", frozenset({Movement.NS_LEFT}),
              min_green=min_green, max_green=max(min_green, max_green // 2)),
        Phase("NS-through", frozenset({Movement.NS_THROUGH}),
              min_green=min_green, max_green=max_green),
        Phase("EW-left", frozenset({Movement.EW_LEFT}),
              min_green=min_green, max_green=max(min_green, max_green // 2)),
        Phase("EW-through", frozenset({Movement.EW_THROUGH}),
              min_green=min_green, max_green=max_green),
        Phase("scramble", frozenset({Movement.PED_NS, Movement.PED_EW}),
              min_green=min_green, max_green=max_green, walk=6, ped_clear=4),
    ]


# ---------------------------------------------------------------------------
# The selector: one override, on the existing seam
# ---------------------------------------------------------------------------


class ScrambleSelector(ActuatedSelector):
    """Actuated for vehicles; any pressed button jumps straight to the exclusive phase.

    Finding the scramble phase structurally — the phase whose movements are all pedestrian — keeps
    this class working for any plan that has one, rather than binding it to the name "scramble".
    """

    @staticmethod
    def _scramble_index(phases) -> int | None:
        for index, phase in enumerate(phases):
            if phase.movements and all(m.is_pedestrian for m in phase.movements):
                return index
        return None

    def next_phase(self, phases, current: int, controller: IntersectionController) -> int:
        index = self._scramble_index(phases)
        if index is not None and index != current:
            waiting = any(controller.detector(m).queue > 0 for m in phases[index].movements)
            if waiting:
                return index
        return super().next_phase(phases, current, controller)


def build_scramble(selector: PhaseSelector | None = None, min_green: int = 6, max_green: int = 20
                   ) -> tuple[IntersectionController, Simulation]:
    clock = ManualClock()
    controller = IntersectionController(
        scramble_phases(min_green, max_green), selector or ScrambleSelector(), clock)
    return controller, Simulation(controller, clock)


def build_standard(min_green: int = 6, max_green: int = 20
                   ) -> tuple[IntersectionController, Simulation]:
    clock = ManualClock()
    controller = IntersectionController(
        standard_phases(min_green, max_green), ActuatedSelector(), clock)
    return controller, Simulation(controller, clock)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    print("== The scramble phase is legal because the conflict matrix says so ==")
    scramble = scramble_phases()[-1]
    assert scramble.movements == frozenset({Movement.PED_NS, Movement.PED_EW}), scramble.movements
    assert conflicting_pairs(sorted(scramble.movements, key=lambda m: m.name)) == []
    assert scramble.vehicle_movements == frozenset()
    for phase in scramble_phases()[:4]:
        assert all(not m.is_pedestrian for m in phase.movements), phase.name
    print(f"  {len(scramble_phases())} phases: 4 vehicles-only, 1 pedestrians-only "
          f"({', '.join(sorted(m.name for m in scramble.movements))})")

    print("== Both crossings walk together, with every vehicle head red ==")
    ctrl, sim = build_scramble(min_green=6, max_green=20)
    ctrl.vehicle_arrives(Movement.NS_THROUGH, 30)
    ctrl.vehicle_arrives(Movement.EW_THROUGH, 30)
    sim.run(8)
    ctrl.press_button(Movement.PED_NS)
    ctrl.press_button(Movement.PED_EW)
    waited = sim.run_until(lambda: ctrl.phase.name == "scramble"
                           and ctrl.stage is PhaseStage.GREEN, limit=120)
    assert ctrl.greens() == {Movement.PED_NS, Movement.PED_EW}, ctrl.greens()
    assert ctrl.state_of(Movement.NS_THROUGH) is SignalState.RED
    assert ctrl.state_of(Movement.EW_THROUGH) is SignalState.RED
    assert ctrl.signals[Movement.PED_NS].display() == "WALK"
    print(f"  buttons answered {waited}s later; greens={sorted(m.name for m in ctrl.greens())}, "
          f"NS traffic {ctrl.state_of(Movement.NS_THROUGH).value}, "
          f"EW traffic {ctrl.state_of(Movement.EW_THROUGH).value}")

    # The walk timer is the phase's own, and the green floor rose to cover it.
    walked = sim.run_until(lambda: ctrl.signals[Movement.PED_NS].state is SignalState.AMBER,
                           limit=30)
    assert walked == scramble.walk, walked
    assert ctrl.signals[Movement.PED_NS].display() == "FLASH-DONT-WALK"
    assert ctrl.stage is PhaseStage.GREEN, "the clearance runs inside the phase green"
    cleared = sim.run_until(lambda: ctrl.signals[Movement.PED_NS].state is SignalState.RED,
                            limit=30)
    assert cleared == scramble.ped_clear, cleared
    assert ctrl.stats.pedestrians_served >= 2, ctrl.stats.pedestrians_served
    print(f"  WALK {walked}s then FLASH-DONT-WALK {cleared}s, both inside the phase "
          f"(green floor rose to walk+ped_clear = {scramble.walk + scramble.ped_clear}s)")

    print("== An uncalled scramble phase is skipped, not waited out ==")
    quiet, qsim = build_scramble(min_green=5, max_green=15)
    quiet.vehicle_arrives(Movement.NS_THROUGH, 40)
    qsim.run(90)
    assert quiet.detector(Movement.PED_NS).served == 0
    assert quiet.state_of(Movement.PED_NS) is SignalState.RED
    assert quiet.stats.vehicles_served == 40, quiet.stats.vehicles_served
    assert quiet.phase.name == "NS-through", quiet.phase.name
    print(f"  90s of vehicles-only traffic: {quiet.stats.vehicles_served} served, scramble never "
          f"lit, controller resting in {quiet.phase.name}")

    print("== What the scramble costs: an exclusive phase is a whole phase of lost time ==")
    results: dict[str, tuple[int, int]] = {}
    for label, (junction, jsim) in (("standard", build_standard(min_green=6, max_green=20)),
                                    ("scramble", build_scramble(min_green=6, max_green=20))):
        def traffic(c: IntersectionController) -> None:
            second = int(c.now)
            for period, movement in ((2, Movement.NS_THROUGH), (2, Movement.EW_THROUGH),
                                     (11, Movement.NS_LEFT), (13, Movement.EW_LEFT)):
                if second % period == 0:
                    c.vehicle_arrives(movement)
            if second % 40 == 0:
                c.press_button(Movement.PED_NS)
                c.press_button(Movement.PED_EW)

        for _ in range(600):
            jsim.step(on_second=traffic)
            assert not conflicting_pairs(junction.live_movements()), junction.snapshot()
        results[label] = (junction.stats.vehicles_served, junction.stats.phase_changes)
        print(f"  {label:<9} {junction.stats.vehicles_served:3d} vehicles served, "
              f"{junction.stats.phase_changes:2d} phase changes, "
              f"{junction.stats.pedestrians_served:2d} pedestrians served")

    standard_served, _ = results["standard"]
    scramble_served, _ = results["scramble"]
    assert scramble_served < standard_served, results
    assert standard_served - scramble_served >= 10, results
    print(f"  same 600s of traffic: the scramble discharged {standard_served - scramble_served} "
          f"fewer vehicles — that is the price of never mixing a walk with a turn")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
