"""Extension 3 -- deterministic replay: what the framework guarantees, and what it refuses to.

Adds a recorder/player pair and a state checksum:

* `RecordingDispatcher` wraps `Game.input`, delegates every bind/on/queue/drain to the real
  dispatcher, and stamps each action that actually fired with the number of fixed steps the
  loop had already run when it fired.
* `ActionTape` is the resulting artifact: a step-denominated action log plus the total step
  count and the closing state checksum.
* `TapePlayer` replaces `Game.input` on a fresh game and re-fires those actions at the same
  step indices, driven by a uniform clock.
* `checksum(scene)` canonicalises entity and component state into a digest, so "did it
  desync" is one comparison rather than an eyeball.

Client-contract delta -- three clauses, one of which takes something away:

1. `Game.input` becomes a replaceable collaborator. `run` already calls `self.input.drain(self)`
   and nothing else touches it, so any object with `bind/on/queue/drain(game)` may be swapped in
   before `on_start`. This was implicit; replay makes it load-bearing.
2. **Replay reproduces simulation state, not timing.** A tape guarantees that the final scene
   checksum, entity positions, bounce counts and reap order match the recording. It explicitly
   does *not* guarantee frame count, `alpha`, `dropped_ns`, `InputDispatcher.unbound`, or that
   any given action lands on the same *frame*. Those are properties of the machine that ran the
   game, not of the game.
3. **New obligation on System implementors:** a System must be order-deterministic given the
   scene's entity order. `Scene._entities` is insertion-ordered on monotonically increasing ids,
   so `query` is stable -- but a system that iterates a `set`, or resolves pairs without an
   explicit sort key, forfeits the guarantee. `ShoveSystem` below shows two orderings of the
   same entities producing two different worlds.

Deterministic here means: same interpreter, same build. IEEE-754 arithmetic replayed in the
same order gives the same bits; replayed in a different *grouping* it does not, which is
exactly why the tape counts steps instead of seconds.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, fields
from typing import Callable, Iterable, Sequence

from solution import (
    NS,
    STEP,
    BounceSystem,
    Bounds,
    Command,
    Component,
    DecaySystem,
    Entity,
    FixedStepLoop,
    Game,
    Health,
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
# Canonical state digest
# ---------------------------------------------------------------------------


def canonical(scene: Scene | None) -> str:
    """A total, order-fixed textual rendering of a scene's state.

    Entities in `Scene.entities()` order (insertion order over monotonic ids); components
    sorted by type name so the per-entity component dict's ordering never leaks in; floats via
    `repr`, which round-trips exactly.
    """
    if scene is None:
        return "<empty>"
    lines = [f"scene:{scene.name} paused={scene.paused}"]
    for entity in scene.entities():
        parts = []
        for kind_name, component in sorted(
            ((type(c).__name__, c) for c in _components_of(entity)), key=lambda p: p[0]
        ):
            values = ",".join(f"{f.name}={getattr(component, f.name)!r}" for f in fields(component))
            parts.append(f"{kind_name}({values})")
        lines.append(f"  {entity.id}:{entity.name} " + " ".join(parts))
    return "\n".join(lines)


def _components_of(entity: Entity) -> Iterable[Component]:
    """Recover an entity's components without reaching past the public `get`/`has` pair."""
    for kind in (Transform, Velocity, Bounds, Health):
        if entity.has(kind):
            yield entity.get(kind)


def checksum(scene: Scene | None) -> str:
    return hashlib.blake2b(canonical(scene).encode(), digest_size=8).hexdigest()


# ---------------------------------------------------------------------------
# The tape
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ActionTape:
    """(step_index, action) pairs, the step count they were recorded over, and the closing hash.

    `step_index` is "how many fixed updates the loop had completed when this action fired".
    That is the only clock the simulation can see, so it is the only clock worth recording.
    """

    entries: tuple[tuple[int, str], ...]
    steps: int
    final_checksum: str

    def at_or_before(self, step_index: int, start: int) -> int:
        cut = start
        while cut < len(self.entries) and self.entries[cut][0] <= step_index:
            cut += 1
        return cut


@dataclass(frozen=True, slots=True)
class FrameTape:
    """The tempting, wrong artifact: actions stamped with the frame they arrived on.

    Kept only so `main` can show it desyncing.
    """

    entries: tuple[tuple[int, str], ...]


# ---------------------------------------------------------------------------
# Dispatcher proxies -- composition over the real InputDispatcher
# ---------------------------------------------------------------------------


class _DispatcherProxy:
    """Shared plumbing: mirror the binding tables locally while delegating to the real one.

    Mirroring is what lets the player resolve an action to a Command without ever touching
    `InputDispatcher`'s privates -- the game registers commands through this object.
    """

    def __init__(self, inner: InputDispatcher) -> None:
        self._inner = inner
        self._commands: dict[str, Command] = {}
        self.unbound: list[str] = []

    def bind(self, key: str, action: str):
        self._inner.bind(key, action)
        return self

    def on(self, action: str, command: Command):
        self._commands[action] = command
        self._inner.on(action, command)
        return self

    def queue(self, *keys: str) -> None:
        self._inner.queue(*keys)


class RecordingDispatcher(_DispatcherProxy):
    """Records what fired and when, in fixed steps."""

    def __init__(self, inner: InputDispatcher) -> None:
        super().__init__(inner)
        self.entries: list[tuple[int, str]] = []
        self.frame_entries: list[tuple[int, str]] = []

    def drain(self, game: Game) -> list[str]:
        step_index = game.loop.updates
        fired = self._inner.drain(game)
        for action in fired:
            self.entries.append((step_index, action))
            self.frame_entries.append((game.frame, action))
        self.unbound = self._inner.unbound
        return fired

    def tape(self, game: Game) -> ActionTape:
        return ActionTape(
            entries=tuple(self.entries),
            steps=game.loop.updates,
            final_checksum=checksum(game.scenes.current),
        )

    def frame_tape(self) -> FrameTape:
        return FrameTape(entries=tuple(self.frame_entries))


class TapePlayer(_DispatcherProxy):
    """Re-fires a step-denominated tape. Raw keys are not part of replay; actions are."""

    def __init__(self, inner: InputDispatcher, tape: ActionTape) -> None:
        super().__init__(inner)
        self._tape = tape
        self._cursor = 0
        self.fired: list[tuple[int, str]] = []

    def queue(self, *keys: str) -> None:
        """Live input is refused during playback: a tape is a closed world."""
        raise RuntimeError("cannot queue live input while replaying a tape")

    def drain(self, game: Game) -> list[str]:
        step_index = game.loop.updates
        cut = self._tape.at_or_before(step_index, self._cursor)
        fired: list[str] = []
        for index, action in self._tape.entries[self._cursor : cut]:
            command = self._commands.get(action)
            if command is None:
                continue
            self.fired.append((index, action))
            fired.append(action)
            command.execute(game)
        self._cursor = cut
        return fired


class FrameTapePlayer(_DispatcherProxy):
    """The wrong player, for contrast: fires by frame number."""

    def __init__(self, inner: InputDispatcher, tape: FrameTape) -> None:
        super().__init__(inner)
        self._tape = tape

    def drain(self, game: Game) -> list[str]:
        fired: list[str] = []
        for frame, action in self._tape.entries:
            if frame != game.frame:
                continue
            command = self._commands.get(action)
            if command is not None:
                fired.append(action)
                command.execute(game)
        return fired


# ---------------------------------------------------------------------------
# Order-sensitivity: the obligation clause 3 puts on System authors
# ---------------------------------------------------------------------------


class ShoveSystem(System):
    """A 1-D separation pass: walk entities in some order, push each clear of the previous one.

    The result depends on the walk order. `key` makes that dependence explicit rather than
    accidental -- which is the whole point of the clause.
    """

    order = 40

    def __init__(self, gap: float, key: Callable[[Entity], object]) -> None:
        self.gap = gap
        self._key = key

    def update(self, scene: Scene, dt: float) -> None:
        previous: float | None = None
        for entity in sorted(scene.query(Transform), key=self._key):
            t = entity.get(Transform)
            if previous is not None and t.x - previous < self.gap:
                t.x = previous + self.gap
            previous = t.x


# ---------------------------------------------------------------------------
# The game being recorded
# ---------------------------------------------------------------------------


class ArenaGame(Game):
    """Two balls in a box and a decaying pickup -- movement, reflection, and entity death."""

    def __init__(self, presenter: Presenter, loop: FixedStepLoop) -> None:
        super().__init__(presenter, loop)
        self.bounce = BounceSystem()
        self.decay = DecaySystem()

    def on_start(self) -> None:
        level = Scene("level", MovementSystem(), self.bounce, self.decay)
        level.spawn("ball", Transform(2.0, 1.0), Velocity(30.0, 20.0), Bounds(0.0, 10.0, 0.0, 6.0))
        level.spawn("puck", Transform(8.0, 4.0), Velocity(-17.0, 11.0), Bounds(0.0, 10.0, 0.0, 6.0))
        level.spawn("pickup", Transform(5.0, 5.0), Health(hp=9, decay_per_second=32.0))
        self.scenes.push(level)
        self.input.bind("w", "nudge").on("nudge", ImpulseCommand("ball", 0.0, -2.0))
        self.input.bind("a", "shove").on("shove", ImpulseCommand("puck", 3.0, 0.0))
        self.input.bind("space", "pause").on("pause", TogglePauseCommand())

    def scene(self) -> Scene:
        scene = self.scenes.current
        assert scene is not None
        return scene

    def position(self, name: str) -> tuple[float, float]:
        entity = next(e for e in self.scene().entities() if e.name == name)
        t = entity.get(Transform)
        return (t.x, t.y)


class KeyScheduler(Presenter):
    """Presenter decorator used as the only per-frame client hook `run` leaves open."""

    def __init__(self, inner: Presenter, schedule: dict[int, tuple[str, ...]]) -> None:
        self._inner = inner
        self._schedule = dict(schedule)
        self._sink: RecordingDispatcher | None = None

    def attach(self, sink: RecordingDispatcher) -> None:
        self._sink = sink
        for key in self._schedule.get(1, ()):
            sink.queue(key)

    def present(self, scenes: Sequence[Scene], alpha: float, frame: int) -> None:
        self._inner.present(scenes, alpha, frame)
        keys = self._schedule.get(frame + 1)
        if keys and self._sink is not None:
            self._sink.queue(*keys)


# ---------------------------------------------------------------------------


def record(deltas: Sequence[float], schedule: dict[int, tuple[str, ...]]) -> ArenaGame:
    loop = FixedStepLoop(STEP, max_frame_seconds=0.25, clock=ScriptedClock(list(deltas)))
    presenter = KeyScheduler(HeadlessPresenter(), schedule)
    game = ArenaGame(presenter, loop)
    recorder = RecordingDispatcher(game.input)
    game.input = recorder  # type: ignore[assignment]
    presenter.attach(recorder)
    game.run(frames=len(deltas))
    return game


def replay(tape: ActionTape) -> ArenaGame:
    """One step per frame, no jitter, no stall: the tape supplies the only timeline that matters."""
    frames = tape.steps + 1
    loop = FixedStepLoop(STEP, clock=ScriptedClock([STEP] * frames))
    game = ArenaGame(HeadlessPresenter(), loop)
    game.input = TapePlayer(game.input, tape)  # type: ignore[assignment]
    game.run(frames=frames)
    return game


def main() -> None:
    # A hostile recording session: uneven frames, a 3-second stall, an unbound key.
    deltas = [STEP, 3 * STEP, STEP, 3.0, 2 * STEP, STEP, STEP, 4 * STEP, STEP, STEP]
    schedule = {2: ("w",), 5: ("a", "q", "w"), 8: ("a",)}
    live = record(deltas, schedule)
    recorder: RecordingDispatcher = live.input  # type: ignore[assignment]
    tape = recorder.tape(live)

    # The stall was clamped, so 2.75 s of wall time never became simulation.
    assert live.loop.dropped_ns == 2_750_000_000, live.loop.dropped_ns
    assert live.frame == 10, live.frame
    assert live.loop.updates == 30, live.loop.updates
    assert tape.steps == 30, tape.steps
    # Actions are stamped with steps, not frames. Frame 5's two keys share a step index; 'q'
    # was never bound and so is not on the tape at all -- it had no effect to reproduce.
    assert tape.entries == ((0, "nudge"), (20, "shove"), (20, "nudge"), (24, "shove")), tape.entries
    assert recorder.frame_tape().entries == (
        (2, "nudge"),
        (5, "shove"),
        (5, "nudge"),
        (8, "shove"),
    ), recorder.frame_tape().entries
    assert recorder.unbound == ["q"], recorder.unbound

    # -- the guarantee ---------------------------------------------------------------------
    echo = replay(tape)
    assert checksum(echo.scenes.current) == tape.final_checksum, canonical(echo.scenes.current)
    assert echo.position("ball") == live.position("ball"), (echo.position("ball"), live.position("ball"))
    assert echo.position("puck") == live.position("puck"), echo.position("puck")
    assert echo.bounce.bounces == live.bounce.bounces == 3, (echo.bounce.bounces, live.bounce.bounces)
    assert echo.decay.reaped == live.decay.reaped == ["pickup"], echo.decay.reaped
    assert echo.loop.updates == live.loop.updates == 30

    # -- and the explicit non-guarantees ----------------------------------------------------
    assert echo.frame == 31 and live.frame == 10, (echo.frame, live.frame)
    assert echo.loop.dropped_ns == 0 and live.loop.dropped_ns == 2_750_000_000
    assert round(echo.loop.alpha, 9) == 0.0 and round(live.loop.alpha, 9) == 0.0
    player: TapePlayer = echo.input  # type: ignore[assignment]
    assert player.fired == list(tape.entries), player.fired
    assert player.unbound == [], player.unbound
    try:
        player.queue("w")
    except RuntimeError as exc:
        assert str(exc) == "cannot queue live input while replaying a tape", exc
    else:  # pragma: no cover
        raise AssertionError("a tape must refuse live input")

    # -- why the tape is denominated in steps: the frame tape desyncs ------------------------
    frames = tape.steps + 1
    wrong = ArenaGame(HeadlessPresenter(), FixedStepLoop(STEP, clock=ScriptedClock([STEP] * frames)))
    wrong.input = FrameTapePlayer(wrong.input, recorder.frame_tape())  # type: ignore[assignment]
    wrong.run(frames=frames)
    assert wrong.loop.updates == 30, wrong.loop.updates
    assert wrong.position("ball") != live.position("ball"), wrong.position("ball")
    assert checksum(wrong.scenes.current) != tape.final_checksum
    # Same actions, same step count -- only the step each impulse landed on changed.
    assert wrong.position("puck") != live.position("puck"), wrong.position("puck")
    drift = round(abs(wrong.position("ball")[1] - live.position("ball")[1]), 9)
    assert drift == 1.1875, drift

    # -- and why it is denominated in steps rather than seconds ------------------------------
    # Replaying "0.46875 simulated seconds" as one big update instead of 30 small ones is a
    # different computation: it skips every intermediate reflection the ball performed.
    lumped = ArenaGame(
        HeadlessPresenter(),
        FixedStepLoop(30 * STEP, max_frame_seconds=1.0, clock=ScriptedClock([STEP * 30] * 2)),
    )
    lumped.run(frames=2)
    assert lumped.loop.updates == 1, lumped.loop.updates
    assert lumped.bounce.bounces == 3, lumped.bounce.bounces
    assert lumped.position("ball") != live.position("ball"), lumped.position("ball")

    # -- clause 3: a System that walks entities in a different order builds a different world --
    def shoved(key: Callable[[Entity], object]) -> tuple[float, ...]:
        scene = Scene("shove", ShoveSystem(gap=2.0, key=key))
        scene.spawn("zulu", Transform(1.0, 0.0))
        scene.spawn("alpha", Transform(2.0, 0.0))
        scene.spawn("mike", Transform(2.5, 0.0))
        scene.update(STEP)
        return tuple(e.get(Transform).x for e in scene.entities())

    by_id = shoved(lambda e: e.id)
    by_name = shoved(lambda e: e.name)
    assert by_id == (1.0, 3.0, 5.0), by_id
    assert by_name == (6.0, 2.0, 4.0), by_name
    assert by_id != by_name

    print(f"  recorded 10 jittery frames ({live.loop.dropped_ns / NS:.2f}s stalled away) as {tape.entries}")
    print(f"  replayed over {echo.frame} uniform frames: checksum {tape.final_checksum} matched")
    print(f"  ball ended at {live.position('ball')} both times; frame counts 10 vs {echo.frame} did not")
    print(f"  the frame-denominated tape desynced to {wrong.position('ball')}")
    print(f"  ShoveSystem by id gives {by_id}, by name {by_name} -- order is the system's to fix")
    print("extension 3 ok")


if __name__ == "__main__":
    main()
