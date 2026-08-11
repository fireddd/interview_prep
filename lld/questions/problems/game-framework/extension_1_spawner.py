"""Extension 1 -- a Spawner component plus SpawnSystem, and a per-frame stats Presenter.

Adds two things that drop into seams the core already exposes:

* `Spawner`, a data-only Component, and `SpawnSystem`, an ordered System that consumes fixed
  steps and spawns entities into the Scene it was handed. It uses integer countdowns rather
  than a float timer, so its spawn schedule is exact -- the same reasoning the loop applies to
  its own accumulator.
* `StatsPresenter`, a Presenter that records one sample per frame (entity count, alpha, stack
  names) so a test can assert on what was drawn without a screen.

Client-contract delta: none. `Component`, `System.update(scene, dt)` and
`Presenter.present(scenes, alpha, frame)` are unchanged; `Scene(name, *systems)` already sorts
by `order`, and `Game(presenter, loop)` already accepts any Presenter. Existing games keep
working byte-for-byte -- this is purely additive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from solution import (
    BounceSystem,
    Component,
    DecaySystem,
    FixedStepLoop,
    Game,
    Health,
    MovementSystem,
    Presenter,
    Scene,
    ScriptedClock,
    System,
    Transform,
    Velocity,
)

STEP = 1 / 64


# ---------------------------------------------------------------------------
# New component + system, behind the existing seams
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Spawner(Component):
    """Emits a child every `period_steps` fixed updates, at most `budget` times.

    The countdown is in whole steps, not seconds. A float `seconds_until_next -= dt` would
    drift against the loop's integer accumulator and make the spawn frame depend on how the
    frames happened to be paced; counting steps cannot.
    """

    period_steps: int
    budget: int
    child_name: str = "spawn"
    dx: float = 0.0
    dy: float = 0.0
    _countdown: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if self.period_steps < 1:
            raise ValueError("period_steps must be >= 1")
        self._countdown = self.period_steps

    def tick(self) -> bool:
        """Advance one fixed step; True when this step should emit."""
        if self.budget <= 0:
            return False
        self._countdown -= 1
        if self._countdown > 0:
            return False
        self._countdown = self.period_steps
        self.budget -= 1
        return True


class SpawnSystem(System):
    """Runs before movement so a freshly spawned entity is integrated on its birth step.

    Order 5 puts it ahead of MovementSystem (10). `Scene.query` iterates a snapshot, so
    spawning while iterating is safe by the core's own documented contract.
    """

    order = 5

    def __init__(self) -> None:
        self.spawned: list[str] = []

    def update(self, scene: Scene, dt: float) -> None:
        for entity in scene.query(Transform, Spawner):
            spawner = entity.get(Spawner)
            if not spawner.tick():
                continue
            origin = entity.get(Transform)
            name = f"{spawner.child_name}{len(self.spawned) + 1}"
            scene.spawn(
                name,
                Transform(origin.x, origin.y),
                Velocity(spawner.dx, spawner.dy),
            )
            self.spawned.append(name)


# ---------------------------------------------------------------------------
# New presenter, behind the existing seam
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FrameSample:
    frame: int
    stack: tuple[str, ...]
    entities: int
    alpha: float


class StatsPresenter(Presenter):
    """Records structured samples instead of drawing. Assertable, no screen, no strings."""

    def __init__(self) -> None:
        self.samples: list[FrameSample] = []

    def present(self, scenes: Sequence[Scene], alpha: float, frame: int) -> None:
        top = scenes[-1] if scenes else None
        self.samples.append(
            FrameSample(
                frame=frame,
                stack=tuple(s.name for s in scenes),
                entities=len(top.entities()) if top else 0,
                alpha=round(alpha, 9),
            )
        )

    def peak_entities(self) -> int:
        return max((s.entities for s in self.samples), default=0)


# ---------------------------------------------------------------------------
# A game wired from the new parts only
# ---------------------------------------------------------------------------


class TurretGame(Game):
    """A stationary turret firing three shots, in a box, with the stock systems alongside."""

    def __init__(self, presenter: Presenter, loop: FixedStepLoop) -> None:
        super().__init__(presenter, loop)
        self.spawns = SpawnSystem()
        self.bounce = BounceSystem()
        self.decay = DecaySystem()

    def on_start(self) -> None:
        level = Scene("level", MovementSystem(), self.spawns, self.bounce, self.decay)
        level.spawn(
            "turret",
            Transform(1.0, 1.0),
            Spawner(period_steps=4, budget=3, child_name="bullet", dx=8.0, dy=0.0),
        )
        level.spawn("crate", Transform(9.0, 5.0), Health(hp=2, decay_per_second=32.0))
        self.scenes.push(level)


def main() -> None:
    # 33 frames of exactly one step each => 32 fixed updates (frame 1 only primes the clock).
    stats = StatsPresenter()
    loop = FixedStepLoop(STEP, clock=ScriptedClock([STEP] * 33))
    game = TurretGame(stats, loop)
    game.run(frames=33)

    assert game.loop.updates == 32, game.loop.updates

    # Spawner fires on steps 4, 8, 12 and then stops -- budget 3, period 4.
    assert game.spawns.spawned == ["bullet1", "bullet2", "bullet3"], game.spawns.spawned

    scene = game.scenes.current
    assert scene is not None
    names = sorted(e.name for e in scene.entities())
    # crate had 2 hp draining at 32/s: dead on the first step, so it is gone by the end.
    assert names == ["bullet1", "bullet2", "bullet3", "turret"], names
    assert game.decay.reaped == ["crate"], game.decay.reaped

    # Bullet 1 was born on step 4 and integrated on that same step (SpawnSystem.order < Movement).
    bullet1 = next(e for e in scene.entities() if e.name == "bullet1")
    travelled_steps = 32 - 4 + 1
    expected_x = 1.0 + 8.0 * STEP * travelled_steps
    assert round(bullet1.get(Transform).x, 9) == round(expected_x, 9), bullet1.get(Transform).x
    assert round(expected_x, 9) == 4.625, expected_x

    # The presenter drew every frame and saw the population grow and the crate vanish.
    assert len(stats.samples) == 33, len(stats.samples)
    assert stats.samples[0] == FrameSample(1, ("level",), 2, 0.0), stats.samples[0]
    assert stats.samples[-1].entities == 4, stats.samples[-1]
    assert stats.peak_entities() == 4, stats.peak_entities()
    assert stats.samples[-1].alpha == 0.0, stats.samples[-1].alpha

    # Same simulated time, wildly uneven frames: the spawn schedule is identical, because the
    # countdown is in steps and the loop hands out whole steps.
    jitter = [STEP, 7 * STEP, 3 * STEP, 11 * STEP, 5 * STEP, 6 * STEP]
    jittery = TurretGame(StatsPresenter(), FixedStepLoop(STEP, clock=ScriptedClock(jitter)))
    jittery.run(frames=len(jitter))
    assert jittery.loop.updates == 32, jittery.loop.updates
    assert jittery.spawns.spawned == game.spawns.spawned, jittery.spawns.spawned
    jscene = jittery.scenes.current
    assert jscene is not None
    jb1 = next(e for e in jscene.entities() if e.name == "bullet1")
    assert round(jb1.get(Transform).x, 9) == round(bullet1.get(Transform).x, 9)
    assert jittery.presenter.samples[-1].entities == 4  # type: ignore[attr-defined]

    print(f"  spawned {game.spawns.spawned} on steps 4/8/12, bullet1 ended at x={expected_x}")
    print(f"  {len(stats.samples)} frames sampled, peak population {stats.peak_entities()}")
    print("  6 jittery frames of equal total time produced an identical spawn schedule")
    print("extension 1 ok")


if __name__ == "__main__":
    main()
