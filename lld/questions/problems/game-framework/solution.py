"""Game Framework -- the engine contract: fixed-timestep loop, scenes, entities, systems, input.

Central abstraction: Game is a Template Method that owns the frame - poll input, run zero or more
fixed-timestep updates from an accumulator, then present once with an interpolation alpha. State
lives in Scenes made of Entities and Components; behaviour lives in Systems; input arrives as
Commands resolved from a binding table. Patterns: Template Method, Strategy (System, Presenter),
Command (input actions), Composite/Registry (SceneStack). No sleeps: the clock is injected.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Iterator, Sequence, TypeVar

C = TypeVar("C", bound="Component")

NS = 1_000_000_000

# ---------------------------------------------------------------------------
# Components -- pure data, no behaviour
# ---------------------------------------------------------------------------


class Component(ABC):
    """Marker base. Components are data; all behaviour lives in Systems."""

    __slots__ = ()


@dataclass(slots=True)
class Transform(Component):
    x: float = 0.0
    y: float = 0.0


@dataclass(slots=True)
class Velocity(Component):
    dx: float = 0.0
    dy: float = 0.0


@dataclass(slots=True)
class Bounds(Component):
    """Axis-aligned limits this entity bounces off."""

    min_x: float
    max_x: float
    min_y: float
    max_y: float


@dataclass(slots=True)
class Health(Component):
    hp: int
    decay_per_second: float = 0.0


# ---------------------------------------------------------------------------
# Entities and scenes
# ---------------------------------------------------------------------------


class Entity:
    """An id, a name, and a bag of components keyed by type. Nothing else."""

    __slots__ = ("id", "name", "_components")

    def __init__(self, entity_id: int, name: str) -> None:
        self.id = entity_id
        self.name = name
        self._components: dict[type[Component], Component] = {}

    def add(self, *components: Component) -> Entity:
        for component in components:
            self._components[type(component)] = component
        return self

    def get(self, kind: type[C]) -> C:
        return self._components[kind]  # type: ignore[return-value]

    def has(self, *kinds: type[Component]) -> bool:
        return all(k in self._components for k in kinds)

    def __repr__(self) -> str:
        return f"Entity({self.id}, {self.name})"


class System(ABC):
    """A slice of behaviour applied to every entity matching a component signature.

    Systems are ordered: movement must run before collision, or entities tunnel through walls.
    """

    order: int = 100

    @abstractmethod
    def update(self, scene: Scene, dt: float) -> None: ...


class Scene:
    """A world: entities plus the systems that act on them, and a paused flag."""

    def __init__(self, name: str, *systems: System) -> None:
        self.name = name
        self.paused = False
        self._entities: dict[int, Entity] = {}
        self._systems = sorted(systems, key=lambda s: s.order)
        self._next_id = 1

    def spawn(self, name: str, *components: Component) -> Entity:
        entity = Entity(self._next_id, name)
        self._next_id += 1
        entity.add(*components)
        self._entities[entity.id] = entity
        return entity

    def destroy(self, entity_id: int) -> None:
        self._entities.pop(entity_id, None)

    def query(self, *kinds: type[Component]) -> Iterator[Entity]:
        """Iterate a snapshot: a system may spawn or destroy while iterating."""
        return (e for e in tuple(self._entities.values()) if e.has(*kinds))

    def entities(self) -> Sequence[Entity]:
        return tuple(self._entities.values())

    def update(self, dt: float) -> None:
        if self.paused:
            return
        for system in self._systems:
            system.update(self, dt)


class MovementSystem(System):
    """Integrates velocity into position. Runs first, hence the low order."""

    order = 10

    def update(self, scene: Scene, dt: float) -> None:
        for entity in scene.query(Transform, Velocity):
            transform, velocity = entity.get(Transform), entity.get(Velocity)
            transform.x += velocity.dx * dt
            transform.y += velocity.dy * dt


class BounceSystem(System):
    """Reflects anything that has left its bounds. Must run after movement."""

    order = 20

    def __init__(self) -> None:
        self.bounces = 0

    def update(self, scene: Scene, dt: float) -> None:
        for entity in scene.query(Transform, Velocity, Bounds):
            t, v, b = entity.get(Transform), entity.get(Velocity), entity.get(Bounds)
            if t.x < b.min_x or t.x > b.max_x:
                t.x = min(max(t.x, b.min_x), b.max_x)
                v.dx = -v.dx
                self.bounces += 1
            if t.y < b.min_y or t.y > b.max_y:
                t.y = min(max(t.y, b.min_y), b.max_y)
                v.dy = -v.dy
                self.bounces += 1


class DecaySystem(System):
    """Drains health over time and reaps the dead. Shows a system mutating the entity set."""

    order = 30

    def __init__(self) -> None:
        self.reaped: list[str] = []

    def update(self, scene: Scene, dt: float) -> None:
        for entity in scene.query(Health):
            health = entity.get(Health)
            if health.decay_per_second:
                health.hp -= health.decay_per_second * dt
            if health.hp <= 0:
                self.reaped.append(entity.name)
                scene.destroy(entity.id)


class SceneStack:
    """Scenes stack: pushing a pause menu suspends the level without destroying it.

    Only the top scene updates; every scene from the topmost opaque one up renders, which is
    what makes a translucent overlay work.
    """

    def __init__(self) -> None:
        self._stack: list[Scene] = []

    def push(self, scene: Scene) -> None:
        self._stack.append(scene)

    def pop(self) -> Scene | None:
        return self._stack.pop() if self._stack else None

    @property
    def current(self) -> Scene | None:
        return self._stack[-1] if self._stack else None

    def visible(self) -> Sequence[Scene]:
        return tuple(self._stack)

    def update(self, dt: float) -> None:
        if self._stack:
            self._stack[-1].update(dt)


# ---------------------------------------------------------------------------
# Input -- bindings resolve raw keys to Commands
# ---------------------------------------------------------------------------


class Command(ABC):
    """One player intent, decoupled from the key that produced it."""

    __slots__ = ()

    @abstractmethod
    def execute(self, game: Game) -> None: ...


@dataclass(frozen=True, slots=True)
class ImpulseCommand(Command):
    """Adds to an entity's velocity. Rebindable because the key is not baked in."""

    entity_name: str
    dx: float
    dy: float

    def execute(self, game: Game) -> None:
        scene = game.scenes.current
        if scene is None:
            return
        for entity in scene.query(Velocity):
            if entity.name == self.entity_name:
                velocity = entity.get(Velocity)
                velocity.dx += self.dx
                velocity.dy += self.dy


@dataclass(frozen=True, slots=True)
class TogglePauseCommand(Command):
    def execute(self, game: Game) -> None:
        if scene := game.scenes.current:
            scene.paused = not scene.paused


@dataclass(frozen=True, slots=True)
class QuitCommand(Command):
    def execute(self, game: Game) -> None:
        game.stop()


class InputDispatcher:
    """Key -> action name -> Command. Two indirections, and both earn their keep.

    Keys map to actions so rebinding is a config change; actions map to commands so the same
    action can mean different things in different scenes.
    """

    def __init__(self) -> None:
        self._bindings: dict[str, str] = {}
        self._commands: dict[str, Command] = {}
        self._pending: list[str] = []
        self.unbound: list[str] = []

    def bind(self, key: str, action: str) -> InputDispatcher:
        self._bindings[key] = action
        return self

    def on(self, action: str, command: Command) -> InputDispatcher:
        self._commands[action] = command
        return self

    def queue(self, *keys: str) -> None:
        """Raw device events land here; they are drained once per frame, not mid-update."""
        self._pending.extend(keys)

    def drain(self, game: Game) -> list[str]:
        keys, self._pending = self._pending, []
        fired: list[str] = []
        for key in keys:
            action = self._bindings.get(key)
            command = self._commands.get(action or "")
            if command is None:
                self.unbound.append(key)
                continue
            fired.append(action or "")
            command.execute(game)
        return fired


# ---------------------------------------------------------------------------
# Presentation
# ---------------------------------------------------------------------------


class Presenter(ABC):
    """Where a frame goes. Headless is a first-class implementation, not an afterthought."""

    @abstractmethod
    def present(self, scenes: Sequence[Scene], alpha: float, frame: int) -> None: ...


class HeadlessPresenter(Presenter):
    """Counts frames and nothing else. This is what the test suite and the server use."""

    def __init__(self) -> None:
        self.frames = 0
        self.last_alpha = 0.0

    def present(self, scenes: Sequence[Scene], alpha: float, frame: int) -> None:
        self.frames += 1
        self.last_alpha = alpha


class TextPresenter(Presenter):
    """Prints one line per frame. Alpha is shown because interpolation is the loop's payoff."""

    def __init__(self, sink: Callable[[str], None] = print, every: int = 1) -> None:
        self._sink = sink
        self._every = every
        self.frames = 0

    def present(self, scenes: Sequence[Scene], alpha: float, frame: int) -> None:
        self.frames += 1
        if frame % self._every:
            return
        top = scenes[-1] if scenes else None
        parts = []
        for entity in (top.entities() if top else ()):
            if entity.has(Transform):
                t = entity.get(Transform)
                parts.append(f"{entity.name}@({t.x:5.2f},{t.y:5.2f})")
        stack = "+".join(s.name for s in scenes)
        self._sink(f"frame {frame:>3} alpha={alpha:4.2f} [{stack}] {' '.join(parts)}")


# ---------------------------------------------------------------------------
# The loop and the lifecycle
# ---------------------------------------------------------------------------


class FixedStepLoop:
    """Accumulator in integer nanoseconds, so step counts are exactly reproducible.

    Floating-point accumulation is the classic source of "the replay desynced on my machine";
    integer time removes the whole class of bug. Frame time is clamped so that one long stall
    cannot queue a hundred catch-up updates and stall even harder -- the spiral of death.
    """

    def __init__(
        self,
        step_seconds: float = 1 / 60,
        max_frame_seconds: float = 0.25,
        clock: Callable[[], float] = None,  # type: ignore[assignment]
    ) -> None:
        import time as _time

        self.step_ns = round(step_seconds * NS)
        self.max_frame_ns = round(max_frame_seconds * NS)
        self._clock = clock or _time.monotonic
        self._accumulator_ns = 0
        self._last_ns: int | None = None
        self.dropped_ns = 0
        self.updates = 0

    @property
    def step_seconds(self) -> float:
        return self.step_ns / NS

    def begin_frame(self) -> int:
        """Advance wall time and return how many fixed updates this frame owes."""
        now_ns = round(self._clock() * NS)
        if self._last_ns is None:
            self._last_ns = now_ns
            return 0
        frame_ns = now_ns - self._last_ns
        self._last_ns = now_ns
        if frame_ns > self.max_frame_ns:
            self.dropped_ns += frame_ns - self.max_frame_ns
            frame_ns = self.max_frame_ns
        self._accumulator_ns += frame_ns
        steps, self._accumulator_ns = divmod(self._accumulator_ns, self.step_ns)
        self.updates += steps
        return steps

    @property
    def alpha(self) -> float:
        """Fraction of a step left over: how far to interpolate the render between states."""
        return self._accumulator_ns / self.step_ns


class Game(ABC):
    """Template Method: `run` fixes the frame order; subclasses fill in the hooks.

    The order is not negotiable and that is the point -- input before simulation so a key
    press affects this frame, simulation in whole fixed steps so physics is reproducible,
    presentation once per frame with an alpha so rendering is decoupled from tick rate.
    """

    def __init__(
        self,
        presenter: Presenter | None = None,
        loop: FixedStepLoop | None = None,
    ) -> None:
        self.scenes = SceneStack()
        self.input = InputDispatcher()
        self.presenter = presenter or HeadlessPresenter()
        self.loop = loop or FixedStepLoop()
        self.frame = 0
        self.running = False

    # -- the fixed skeleton --------------------------------------------------

    def run(self, frames: int) -> None:
        self.running = True
        self.on_start()
        while self.running and self.frame < frames:
            self.frame += 1
            self.input.drain(self)
            for _ in range(self.loop.begin_frame()):
                self.scenes.update(self.loop.step_seconds)
                self.on_update(self.loop.step_seconds)
            self.presenter.present(self.scenes.visible(), self.loop.alpha, self.frame)
        self.running = False
        self.on_stop()

    def stop(self) -> None:
        self.running = False

    # -- hooks ---------------------------------------------------------------

    def on_start(self) -> None:
        """Load content and push the first scene."""

    def on_update(self, dt: float) -> None:
        """Per fixed step, after the scene's systems have run."""

    def on_stop(self) -> None:
        """Release whatever on_start acquired."""


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class ScriptedClock:
    """Replays a list of frame durations, then holds. Makes the loop testable without sleeping."""

    def __init__(self, deltas: Sequence[float]) -> None:
        self._deltas = list(deltas)
        self._i = 0
        self.now = 0.0

    def __call__(self) -> float:
        if self._i < len(self._deltas):
            self.now += self._deltas[self._i]
            self._i += 1
        return self.now


class BounceGame(Game):
    """A ball in a box, a decaying power-up, and a rebindable nudge. Enough to exercise everything."""

    def __init__(self, presenter: Presenter | None = None, loop: FixedStepLoop | None = None):
        super().__init__(presenter, loop)
        self.bounce = BounceSystem()
        self.decay = DecaySystem()
        self.started = 0
        self.stopped = 0

    def on_start(self) -> None:
        self.started += 1
        level = Scene("level", MovementSystem(), self.bounce, self.decay)
        level.spawn(
            "ball",
            Transform(2.0, 1.0),
            Velocity(30.0, 20.0),
            Bounds(0.0, 10.0, 0.0, 6.0),
        )
        level.spawn("powerup", Transform(5.0, 5.0), Health(hp=10, decay_per_second=40.0))
        self.scenes.push(level)
        self.input.bind("space", "pause").on("pause", TogglePauseCommand())
        self.input.bind("x", "quit").on("quit", QuitCommand())
        self.input.bind("w", "nudge").on("nudge", ImpulseCommand("ball", 0.0, -2.0))

    def on_stop(self) -> None:
        self.stopped += 1

    def ball(self) -> Entity:
        scene = self.scenes.current
        assert scene is not None
        return next(e for e in scene.entities() if e.name == "ball")


# A 64 Hz step is exactly representable in binary floating point, so the scripted clock and
# the loop's integer-nanosecond accounting agree to the nanosecond.
STEP = 1 / 64


def demo() -> None:
    print("fixed-timestep loop at 64 Hz, steady frames")
    text = TextPresenter(sink=lambda line: print("  " + line), every=6)
    game = BounceGame(text, FixedStepLoop(STEP, clock=ScriptedClock([STEP] * 24)))
    game.run(frames=24)
    ball = game.ball().get(Transform)
    steady_pos = (round(ball.x, 9), round(ball.y, 9))
    assert game.started == 1 and game.stopped == 1, "lifecycle hooks run exactly once"
    assert game.loop.updates == 23, game.loop.updates
    print(f"  {game.loop.updates} updates over 24 frames, {game.bounce.bounces} bounces")

    print("\nsame simulated time, wildly uneven frames -- identical physics")
    jitter = [STEP, 5 * STEP, 2 * STEP, 9 * STEP, STEP, 6 * STEP]
    jittery = BounceGame(HeadlessPresenter(), FixedStepLoop(STEP, clock=ScriptedClock(jitter)))
    jittery.run(frames=len(jitter))
    jball = jittery.ball().get(Transform)
    jitter_pos = (round(jball.x, 9), round(jball.y, 9))
    print(f"  {len(jitter)} frames, {jittery.loop.updates} updates, ball at {jitter_pos}")
    assert jittery.loop.updates == game.loop.updates, "equal elapsed time means equal step count"
    assert jitter_pos == steady_pos, "fixed timestep decouples physics from frame pacing"
    partial = FixedStepLoop(STEP, clock=ScriptedClock([STEP, STEP * 1.5]))
    partial.begin_frame()
    steps = partial.begin_frame()
    assert steps == 1 and round(partial.alpha, 6) == 0.5
    print(f"  a 1.5-step frame owes {steps} update and leaves alpha={partial.alpha:.2f} to render")

    print("\na system reaped an entity mid-simulation")
    assert game.decay.reaped == ["powerup"], game.decay.reaped
    print(f"  DecaySystem destroyed {game.decay.reaped} without disturbing the running query")

    print("\ninput: keys resolve to actions, actions to commands")
    sandbox = BounceGame(HeadlessPresenter(), FixedStepLoop(STEP, clock=ScriptedClock([STEP])))
    sandbox.on_start()
    sandbox.input.queue("w", "w", "q")
    fired = sandbox.input.drain(sandbox)
    assert fired == ["nudge", "nudge"] and sandbox.input.unbound == ["q"]
    assert sandbox.ball().get(Velocity).dy == 16.0, sandbox.ball().get(Velocity).dy
    print(f"  fired {fired}, ignored unbound {sandbox.input.unbound}, ball dy is now 16.0")
    sandbox.input.bind("up", "nudge")
    sandbox.input.queue("up")
    assert sandbox.input.drain(sandbox) == ["nudge"]
    print("  rebinding 'up' to the same action touched no game code")

    print("\npause: the scene stops updating but keeps rendering")
    paused = BounceGame(HeadlessPresenter(), FixedStepLoop(STEP, clock=ScriptedClock([STEP] * 10)))
    paused.input.queue("space")
    paused.run(frames=10)
    scene = paused.scenes.current
    assert scene is not None and scene.paused
    frozen = paused.ball().get(Transform).x
    assert frozen == 2.0, frozen
    assert paused.presenter.frames == 10  # type: ignore[attr-defined]
    print(f"  ball never moved (x={frozen}) yet the presenter still drew 10 frames")

    print("\none 3-second stall is clamped, not queued as 192 catch-up updates")
    stalled = BounceGame(
        HeadlessPresenter(),
        FixedStepLoop(STEP, max_frame_seconds=0.25, clock=ScriptedClock([STEP, 3.0])),
    )
    stalled.run(frames=2)
    assert stalled.loop.updates == 16, stalled.loop.updates
    assert round(stalled.loop.dropped_ns / NS, 3) == 2.75, stalled.loop.dropped_ns
    print(f"  {stalled.loop.updates} updates ran and {stalled.loop.dropped_ns / NS:.2f}s was dropped")

    print("\nthe quit command ends the loop early")
    quitter = BounceGame(HeadlessPresenter(), FixedStepLoop(STEP, clock=ScriptedClock([STEP] * 50)))
    quitter.input.queue("x")
    quitter.run(frames=50)
    assert quitter.frame == 1 and not quitter.running and quitter.stopped == 1
    print(f"  stopped after {quitter.frame} frame instead of 50, and on_stop still ran")

    print("\nall game-framework assertions passed")


if __name__ == "__main__":
    demo()
