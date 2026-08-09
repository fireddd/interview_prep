"""Extension 2 -- global pause and time scaling (slow motion, fast forward) without breaking
the fixed timestep.

Adds a `TimeController`: a callable that wraps the injected clock and re-times it. It can be
paused (real time passes, simulated time does not) and scaled by an exact rational factor
(1/4 = slow motion, 4 = fast forward). `FixedStepLoop` is constructed with the controller in
the `clock` slot, so nothing in the loop, the scenes or the systems changes.

The design rule this extension defends: **time scaling changes how many fixed steps a frame
owes, never how long a step is.** `System.update(scene, dt)` still receives exactly
`step_seconds` on every call at every scale. A system holding a fixed-timestep assumption
(an integer countdown, a spring constant tuned for 1/64 s, a collision sweep sized to one
step) is untouched by slow motion. `FixedStepAuditSystem` below asserts this directly.

Also adds three Commands (`PauseTimeCommand`, `SetScaleCommand`, `StepOnceCommand`) and
`ScriptedInputPresenter`, a Presenter decorator that feeds keys to the dispatcher on a frame
schedule -- `present` is the only per-frame hook a client owns, since `on_update` is per fixed
step and `run` is the sealed template.

Client-contract delta:

* `FixedStepLoop`'s clock is now permitted to run slower or faster than wall time, and to
  stop. Callers that treated `loop.updates * step_seconds` as elapsed *wall* time are wrong;
  it was always elapsed *simulated* time and now the two differ.
* Consequence, and it is deliberate: `max_frame_seconds` clamps **simulated** frame time. At
  1/16 speed a 3-second stall becomes 0.1875 s of simulation and is not clamped at all; at 4x
  a 0.1-second hiccup becomes 0.4 s and *is* clamped. The spiral-of-death budget is measured
  in the units the simulation actually consumes.
* Pause accrues no time debt. Time spent paused is discarded, not replayed on resume -- the
  same choice `Scene.paused` makes, but one level lower, so `loop.updates` also stops rising.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

from solution import (
    NS,
    STEP,
    BounceSystem,
    Bounds,
    Command,
    Entity,
    FixedStepLoop,
    Game,
    HeadlessPresenter,
    ImpulseCommand,
    InputDispatcher,
    MovementSystem,
    Presenter,
    Scene,
    ScriptedClock,
    System,
    TogglePauseCommand,
    Transform,
    Velocity,
)


# ---------------------------------------------------------------------------
# The controller: a clock decorator
# ---------------------------------------------------------------------------


class TimeController:
    """Wraps a clock and re-times it. Composition, not a FixedStepLoop subclass.

    Internally integer nanoseconds with a rational scale, for the same reason the loop keeps
    an integer accumulator: `sim += delta * 0.25` in float would drift and the drift would
    depend on frame pacing, which is exactly the property the fixed timestep exists to remove.
    """

    def __init__(self, source: Callable[[], float]) -> None:
        self._source = source
        self._last_source_ns: int | None = None
        self._sim_ns = 0
        self._num = 1
        self._den = 1
        self.paused = False
        self.paused_ns = 0
        self.scaled_away_ns = 0
        self._pending_step_ns = 0

    # -- controls ------------------------------------------------------------

    def set_scale(self, numerator: int, denominator: int = 1) -> None:
        """Scale from here on. Never retroactive: time already banked keeps its old rate."""
        if numerator < 0 or denominator <= 0:
            raise ValueError("scale must be non-negative over positive")
        self._num, self._den = numerator, denominator

    @property
    def scale(self) -> float:
        return self._num / self._den

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def toggle(self) -> None:
        self.paused = not self.paused

    def nudge_steps(self, step_ns: int, count: int = 1) -> None:
        """Inject simulated time while paused -- frame advance for a debugger."""
        self._pending_step_ns += step_ns * count

    @property
    def simulated_seconds(self) -> float:
        return self._sim_ns / NS

    # -- the clock interface the loop sees -----------------------------------

    def __call__(self) -> float:
        now_ns = round(self._source() * NS)
        if self._last_source_ns is None:
            self._last_source_ns = now_ns
            return self._sim_ns / NS
        delta_ns = now_ns - self._last_source_ns
        self._last_source_ns = now_ns
        if self.paused:
            self.paused_ns += delta_ns
        else:
            scaled_ns = delta_ns * self._num // self._den
            self.scaled_away_ns += delta_ns - scaled_ns
            self._sim_ns += scaled_ns
        self._sim_ns += self._pending_step_ns
        self._pending_step_ns = 0
        return self._sim_ns / NS


# ---------------------------------------------------------------------------
# Commands over the controller
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PauseTimeCommand(Command):
    controller: TimeController

    def execute(self, game: Game) -> None:
        self.controller.toggle()


@dataclass(frozen=True, slots=True)
class SetScaleCommand(Command):
    controller: TimeController
    numerator: int
    denominator: int = 1

    def execute(self, game: Game) -> None:
        self.controller.set_scale(self.numerator, self.denominator)


@dataclass(frozen=True, slots=True)
class StepOnceCommand(Command):
    """Advance exactly one fixed step while paused."""

    controller: TimeController

    def execute(self, game: Game) -> None:
        self.controller.nudge_steps(game.loop.step_ns, 1)


# ---------------------------------------------------------------------------
# A system that proves the fixed-timestep assumption survives scaling
# ---------------------------------------------------------------------------


class FixedStepAuditSystem(System):
    """Records every distinct dt it was handed, and counts steps."""

    order = 90

    def __init__(self) -> None:
        self.dts: set[float] = set()
        self.steps = 0

    def update(self, scene: Scene, dt: float) -> None:
        self.dts.add(dt)
        self.steps += 1


# ---------------------------------------------------------------------------
# A Presenter decorator used as the per-frame client hook
# ---------------------------------------------------------------------------


class ScriptedInputPresenter(Presenter):
    """Delegates drawing, then queues the keys scheduled for the *next* frame.

    `Game.run` drains input at the top of a frame, so keys queued at the end of frame N are
    consumed at the start of frame N + 1.
    """

    def __init__(self, inner: Presenter, schedule: dict[int, tuple[str, ...]]) -> None:
        self._inner = inner
        self._schedule = dict(schedule)
        self._dispatcher: InputDispatcher | None = None

    def attach(self, dispatcher: InputDispatcher) -> None:
        self._dispatcher = dispatcher
        for key in self._schedule.get(1, ()):
            dispatcher.queue(key)

    def present(self, scenes: Sequence[Scene], alpha: float, frame: int) -> None:
        self._inner.present(scenes, alpha, frame)
        keys = self._schedule.get(frame + 1)
        if keys and self._dispatcher is not None:
            self._dispatcher.queue(*keys)


# ---------------------------------------------------------------------------
# The game under test
# ---------------------------------------------------------------------------


class ChronoGame(Game):
    """A ball in a box plus an audit system, with time controls bound to keys."""

    def __init__(self, presenter: Presenter, loop: FixedStepLoop, controller: TimeController):
        super().__init__(presenter, loop)
        self.controller = controller
        self.bounce = BounceSystem()
        self.audit = FixedStepAuditSystem()

    def on_start(self) -> None:
        level = Scene("level", MovementSystem(), self.bounce, self.audit)
        level.spawn("ball", Transform(2.0, 1.0), Velocity(30.0, 20.0), Bounds(0.0, 10.0, 0.0, 6.0))
        self.scenes.push(level)
        self.input.bind("p", "pause_time").on("pause_time", PauseTimeCommand(self.controller))
        self.input.bind("s", "slow").on("slow", SetScaleCommand(self.controller, 1, 4))
        self.input.bind("f", "fast").on("fast", SetScaleCommand(self.controller, 4, 1))
        self.input.bind(".", "step").on("step", StepOnceCommand(self.controller))
        self.input.bind("w", "nudge").on("nudge", ImpulseCommand("ball", 0.0, -2.0))
        self.input.bind("space", "scene_pause").on("scene_pause", TogglePauseCommand())

    def ball(self) -> Entity:
        scene = self.scenes.current
        assert scene is not None
        return next(e for e in scene.entities() if e.name == "ball")

    def position(self) -> tuple[float, float]:
        t = self.ball().get(Transform)
        return (round(t.x, 9), round(t.y, 9))


def build(
    frames: int,
    schedule: dict[int, tuple[str, ...]] | None = None,
    max_frame_seconds: float = 0.25,
    deltas: Sequence[float] | None = None,
) -> ChronoGame:
    controller = TimeController(ScriptedClock(list(deltas) if deltas else [STEP] * frames))
    loop = FixedStepLoop(STEP, max_frame_seconds=max_frame_seconds, clock=controller)
    presenter = ScriptedInputPresenter(HeadlessPresenter(), schedule or {})
    game = ChronoGame(presenter, loop, controller)
    presenter.attach(game.input)
    return game


def main() -> None:
    # -- reference: 33 frames, 1x, one step each (frame 1 only primes the clock) -----------
    reference = build(33)
    reference.run(frames=33)
    assert reference.loop.updates == 32, reference.loop.updates
    assert reference.audit.steps == 32, reference.audit.steps
    assert reference.audit.dts == {STEP}, reference.audit.dts

    # -- slow motion: quarter speed, same real frames, a quarter of the steps ---------------
    slow = build(33)
    slow.controller.set_scale(1, 4)
    slow.run(frames=33)
    assert slow.loop.updates == 8, slow.loop.updates
    # The invariant that matters: dt is still exactly one fixed step, never a quarter of one.
    assert slow.audit.dts == {STEP}, slow.audit.dts
    assert slow.audit.steps == 8, slow.audit.steps
    assert slow.position() == (5.75, 3.5), slow.position()
    assert slow.controller.simulated_seconds == 0.125, slow.controller.simulated_seconds
    assert slow.controller.scaled_away_ns == 375_000_000, slow.controller.scaled_away_ns

    # ...and 8 slow-motion steps land exactly where 8 real-time steps would.
    eight = build(9)
    eight.run(frames=9)
    assert eight.loop.updates == 8, eight.loop.updates
    assert eight.position() == slow.position(), (eight.position(), slow.position())

    # -- pause: real time passes, simulated time does not, and no debt is repaid ------------
    paused = build(33, schedule={9: ("p",), 17: ("p",)})
    paused.run(frames=33)
    # Frames 9..16 are drained-then-paused: 8 frames of real time discarded.
    assert paused.loop.updates == 24, paused.loop.updates
    assert paused.controller.paused_ns == 125_000_000, paused.controller.paused_ns
    twenty_four = build(25)
    twenty_four.run(frames=25)
    assert twenty_four.loop.updates == 24, twenty_four.loop.updates
    assert paused.position() == twenty_four.position(), (paused.position(), twenty_four.position())
    assert paused.bounce.bounces == twenty_four.bounce.bounces
    assert paused.presenter._inner.frames == 33  # type: ignore[attr-defined]

    # -- frame advance while paused: exactly one step per '.' -------------------------------
    stepped = build(20, schedule={3: ("p",), 6: (".",), 9: (".",), 12: (".",)})
    stepped.run(frames=20)
    # Frame 1 primes, frame 2 gives 1 step, frame 3 drains 'p' before its own clock read and
    # is already frozen; the three '.' presses add exactly one step each.
    assert stepped.loop.updates == 4, stepped.loop.updates
    assert stepped.controller.paused is True
    assert stepped.audit.dts == {STEP}, stepped.audit.dts

    # -- scale change is not retroactive ----------------------------------------------------
    shifted = build(33, schedule={17: ("s",)})
    shifted.run(frames=33)
    # Frames 2..16 at 1x = 15 steps; frames 17..33 at 1/4 = 66.40625 ms = 4 steps + 25% over.
    assert shifted.loop.updates == 19, shifted.loop.updates
    assert round(shifted.loop.alpha, 9) == 0.25, shifted.loop.alpha
    nineteen = build(20)
    nineteen.run(frames=20)
    assert shifted.position() == nineteen.position(), (shifted.position(), nineteen.position())

    # -- the clamp is denominated in simulated seconds --------------------------------------
    # 1x: a 3 s stall is clamped to 0.25 s, exactly as the core documents.
    at_1x = build(2, deltas=[STEP, 3.0])
    at_1x.run(frames=2)
    assert at_1x.loop.updates == 16, at_1x.loop.updates
    assert at_1x.loop.dropped_ns == 2_750_000_000, at_1x.loop.dropped_ns

    # 1/16 speed: the same 3 s stall is 0.1875 s of simulation and is never clamped.
    at_16th = build(2, deltas=[STEP, 3.0])
    at_16th.controller.set_scale(1, 16)
    at_16th.run(frames=2)
    assert at_16th.loop.updates == 12, at_16th.loop.updates
    assert at_16th.loop.dropped_ns == 0, at_16th.loop.dropped_ns
    assert at_16th.controller.scaled_away_ns == 2_812_500_000, at_16th.controller.scaled_away_ns

    # 4x: a 0.1 s hiccup becomes 0.4 s of simulation and *is* clamped, where 1x sails through.
    hiccup_1x = build(2, deltas=[STEP, 0.1])
    hiccup_1x.run(frames=2)
    assert hiccup_1x.loop.updates == 6 and hiccup_1x.loop.dropped_ns == 0, hiccup_1x.loop.updates
    hiccup_4x = build(2, deltas=[STEP, 0.1])
    hiccup_4x.controller.set_scale(4, 1)
    hiccup_4x.run(frames=2)
    assert hiccup_4x.loop.updates == 16, hiccup_4x.loop.updates
    assert hiccup_4x.loop.dropped_ns == 150_000_000, hiccup_4x.loop.dropped_ns

    # -- Scene.paused and TimeController.pause are different levers -------------------------
    scene_paused = build(11, schedule={1: ("space",)})
    scene_paused.run(frames=11)
    time_paused = build(11, schedule={1: ("p",)})
    time_paused.run(frames=11)
    # Both freeze the world; only the time lever stops the loop from burning steps.
    assert scene_paused.position() == (2.0, 1.0) == time_paused.position()
    assert scene_paused.loop.updates == 10, scene_paused.loop.updates
    assert time_paused.loop.updates == 0, time_paused.loop.updates

    print(f"  1x ran {reference.loop.updates} steps; 1/4 speed ran {slow.loop.updates}, dt still {STEP}")
    print(f"  pausing 8 frames discarded {paused.controller.paused_ns / NS:.3f}s and repaid no debt")
    print(f"  a 3s stall drops {at_1x.loop.dropped_ns / NS:.2f}s at 1x and {at_16th.loop.dropped_ns}ns at 1/16")
    print(f"  a 0.1s hiccup drops nothing at 1x and {hiccup_4x.loop.dropped_ns / NS:.2f}s at 4x")
    print("extension 2 ok")


if __name__ == "__main__":
    main()
