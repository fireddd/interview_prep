"""Extension 3 - when is a spatial query true? Tick-start, or right now?

`SpatialIndex` is a cache of a fact that lives somewhere else: the fact is `Transform.position`,
the cache is `_at` and `_buckets`, and `World.move_to` is the only thing that keeps them equal.
That is fine until a client writes `transform.position = target` directly - the README's phantom
blocker - after which `entities_at` is wrong in *both* directions at once, and every query built
on it (collision, `nearby`, line of sight) is confidently wrong with no exception raised anywhere.

This file makes three renegotiations and defends them:

* **The index is a cache, checked at boundaries, not trusted per query.** `audit_index` compares
  the cache against the entities and names every drift; `Phase` runs it once per tick, so a rogue
  write is a `IndexDriftError` at the tick that caused it rather than a bug report three features
  later.
* **A query declares its `as_of`.** `LiveView` answers about right now and is cheap and
  order-dependent. `SnapshotView` answers about tick start, is reproducible, and can be stale.
  Both are `WorldView`s, so a system names the one it wants instead of inheriting whichever the
  scheduler happened to give it.
* **Reads may be stale; writes may not.** Staged intents are resolved through `World.move_to`,
  where the *live* index arbitrates - so two entities planning into the same empty cell from the
  same snapshot do not both get it. The loser gets `BlockReason.ENTITY`, not a broken invariant.

Client-contract delta (this is the tier-3 part - the contract gets *narrower*):

1. `Transform.position` is now documented as read-only to clients. Writing it is a bug unless
   followed by `reindex`. Code that was legal before is now a defect - detectable, but a defect.
2. A system that mutates during iteration may observe **only** a `LiveView`, and it accepts that
   its answers depend on its position in `World.systems`. A system that wants order-independence
   must plan against a `SnapshotView` and stage its writes; in exchange it gives up seeing its own
   effects within the phase.
3. `World.nearby` / `entities_at` are unchanged and keep live semantics, so nothing already
   written breaks.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Sequence

from solution import (
    BlockReason,
    Collider,
    CollisionPolicy,
    Entity,
    Health,
    MoveResult,
    Renderable,
    SolidCollision,
    System,
    TileMap,
    TileRegistry,
    Transform,
    Vec2,
    World,
    WorldError,
)

# ---------------------------------------------------------------------------
# The index is a cache. Caches get audited.
# ---------------------------------------------------------------------------


class IndexDriftError(WorldError):
    """The spatial index disagrees with the entities it indexes."""


class NotInViewError(WorldError):
    """The view was taken before this entity existed, so it cannot answer about it."""


class DriftKind(Enum):
    MISSING = "missing"   # the entity's own cell does not list it
    PHANTOM = "phantom"   # a cell lists an entity that is not there


@dataclass(frozen=True, slots=True)
class Drift:
    kind: DriftKind
    entity_id: int
    name: str
    cell: Vec2
    truth: Vec2 | None

    def __str__(self) -> str:
        if self.kind is DriftKind.MISSING:
            return f"{self.name}#{self.entity_id} stands at {self.cell} but is not indexed there"
        return f"{self.name}#{self.entity_id} is indexed at {self.cell} but stands at {self.truth}"


def audit_index(world: World) -> list[Drift]:
    """Full sweep: every entity must be indexed where it stands, and nowhere else.

    This is O(cells + entities) and is the honest price of not trusting the cache. It is
    deliberately *not* run per query - that would cost more than the index saves, which is the
    whole tension. It is run at tick boundaries, where one sweep covers every query in the tick.
    """
    drifts: list[Drift] = []
    for entity in sorted(world.entities.values(), key=lambda e: e.id):
        here = entity.position
        if entity not in world.entities_at(here):
            drifts.append(Drift(DriftKind.MISSING, entity.id, entity.name, here, here))
    for y in range(world.map.height):
        for x in range(world.map.width):
            cell = Vec2(x, y)
            for entity in world.entities_at(cell):
                if entity.id not in world.entities:
                    drifts.append(Drift(DriftKind.PHANTOM, entity.id, entity.name, cell, None))
                elif entity.position != cell:
                    drifts.append(
                        Drift(DriftKind.PHANTOM, entity.id, entity.name, cell, entity.position)
                    )
    return sorted(drifts, key=lambda d: (d.entity_id, d.kind.value, d.cell))


def assert_indexed(world: World, where: str = "") -> None:
    drifts = audit_index(world)
    if drifts:
        prefix = f"{where}: " if where else ""
        raise IndexDriftError(prefix + "; ".join(str(d) for d in drifts))


def reindex(world: World, entity: Entity, old: Vec2) -> None:
    """The supported escape hatch for code that really must write a position itself."""
    world.index.move(entity, old, entity.position)


def repair_index(world: World) -> int:
    """Rebuild the cache from the entities. Returns how many drifts it healed."""
    drifts = audit_index(world)
    for drift in drifts:
        entity = world.entities.get(drift.entity_id)
        if drift.kind is DriftKind.PHANTOM:
            stray = entity or next(
                (e for e in world.entities_at(drift.cell) if e.id == drift.entity_id), None
            )
            if stray is not None:
                world.index.remove(stray, drift.cell)
        elif entity is not None:
            world.index.insert(entity, entity.position)
    return len(drifts)


# ---------------------------------------------------------------------------
# Two answers to "where is everyone", each honest about which one it is
# ---------------------------------------------------------------------------


class WorldView(ABC):
    """A read-only picture of positions, with a declared `as_of` tick."""

    as_of: int
    label: str

    @abstractmethod
    def entities_at(self, position: Vec2) -> list[Entity]: ...

    @abstractmethod
    def nearby(self, centre: Vec2, radius: int) -> list[Entity]: ...

    @abstractmethod
    def position_of(self, entity: Entity) -> Vec2: ...


class LiveView(WorldView):
    """Right now. Cheap - it is the index itself - and it changes under you mid-tick."""

    label = "live"

    def __init__(self, world: World) -> None:
        self.world = world

    @property
    def as_of(self) -> int:  # type: ignore[override]
        return self.world.tick  # always now, by construction

    def entities_at(self, position: Vec2) -> list[Entity]:
        return self.world.entities_at(position)

    def nearby(self, centre: Vec2, radius: int) -> list[Entity]:
        return self.world.nearby(centre, radius)

    def position_of(self, entity: Entity) -> Vec2:
        if entity.id not in self.world.entities:
            raise NotInViewError(f"{entity.name} is not in the world")
        return entity.position


class SnapshotView(WorldView):
    """Tick start. O(n) once, then every reader in the phase gets the same answers.

    It cannot answer about an entity spawned after it was taken - that raises rather than
    silently reporting "nowhere", because "I did not exist yet" and "I am not here" are different
    facts and only one of them is safe to plan against.
    """

    label = "snapshot"

    def __init__(self, world: World) -> None:
        self.as_of = world.tick
        self._positions: dict[int, Vec2] = {}
        self._cells: dict[Vec2, list[Entity]] = {}
        for entity in sorted(world.entities.values(), key=lambda e: e.id):
            position = entity.position
            self._positions[entity.id] = position
            self._cells.setdefault(position, []).append(entity)

    def entities_at(self, position: Vec2) -> list[Entity]:
        return list(self._cells.get(position, ()))

    def nearby(self, centre: Vec2, radius: int) -> list[Entity]:
        found: list[Entity] = []
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                found.extend(self._cells.get(Vec2(centre.x + dx, centre.y + dy), ()))
        return sorted(found, key=lambda e: e.id)

    def position_of(self, entity: Entity) -> Vec2:
        try:
            return self._positions[entity.id]
        except KeyError as exc:
            raise NotInViewError(
                f"{entity.name} did not exist when this view was taken at t{self.as_of}"
            ) from exc


# ---------------------------------------------------------------------------
# Intents: reads may be stale, writes may not
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MoveIntent:
    entity: Entity
    target: Vec2
    why: str = ""


@dataclass(frozen=True, slots=True)
class Resolution:
    intent: MoveIntent
    result: MoveResult | None
    dropped: str | None = None

    @property
    def applied(self) -> bool:
        return self.result is not None and self.result.moved

    def __str__(self) -> str:
        if self.dropped:
            return f"{self.intent.entity.name} -> {self.intent.target}: dropped ({self.dropped})"
        return f"{self.intent.entity.name} -> {self.intent.target}: {self.result}"


class Planner(ABC):
    """Behaviour that reads a view and proposes moves instead of performing them."""

    @abstractmethod
    def plan(self, view: WorldView, tick: int) -> Iterable[MoveIntent]: ...


class TickMode(Enum):
    IMMEDIATE = "immediate"  # legacy: mutate during iteration, observe a LiveView
    STAGED = "staged"        # plan against one SnapshotView, apply afterwards


class Phase(System):
    """Runs planners under a declared mode, then audits the index.

    IMMEDIATE reproduces what `PatrolSystem` already does: each planner sees a fresh `LiveView`
    and its moves land before the next planner looks. Order-dependent by construction.

    STAGED gives every planner the same `SnapshotView` and applies the intents afterwards, in
    entity-id order, through `World.move_to`. Planning is order-independent; application is still
    arbitrated by the live index, so a stale plan can be refused but can never corrupt the world.
    """

    def __init__(self, planners: Sequence[Planner], mode: TickMode = TickMode.STAGED,
                 audit: bool = True) -> None:
        self.planners = list(planners)
        self.mode = mode
        self.audit = audit
        self.resolutions: list[Resolution] = []
        self.view_label = ""

    def update(self, world: World, tick: int) -> None:
        self.resolutions = []
        if self.mode is TickMode.STAGED:
            view: WorldView = SnapshotView(world)
            self.view_label = view.label
            intents: list[MoveIntent] = []
            for planner in self.planners:
                intents.extend(planner.plan(view, tick))
            self._apply(world, intents)
        else:
            self.view_label = LiveView(world).label
            for planner in self.planners:
                self._apply(world, list(planner.plan(LiveView(world), tick)))
        if self.audit:
            assert_indexed(world, f"t{tick} after {self.mode.value} phase")

    def _apply(self, world: World, intents: list[MoveIntent]) -> None:
        for intent in sorted(intents, key=lambda i: i.entity.id):
            if intent.entity.id not in world.entities:
                self.resolutions.append(Resolution(intent, None, "despawned before it moved"))
                continue
            self.resolutions.append(Resolution(intent, world.move_to(intent.entity, intent.target)))

    def report(self) -> list[str]:
        return [str(r) for r in self.resolutions]


# ---------------------------------------------------------------------------
# Planners and a policy for the demo
# ---------------------------------------------------------------------------


class DriftPlanner(Planner):
    """Walks one entity one step in a fixed direction, every tick."""

    def __init__(self, entity: Entity, step: Vec2) -> None:
        self.entity, self.step = entity, step

    def plan(self, view: WorldView, tick: int) -> Iterable[MoveIntent]:
        return [MoveIntent(self.entity, view.position_of(self.entity) + self.step, "drift")]


class ChasePlanner(Planner):
    """Steps toward the nearest other entity *as the view reports it*, if inside its radius."""

    def __init__(self, entity: Entity, radius: int) -> None:
        self.entity, self.radius = entity, radius
        self.last_seen: Vec2 | None = None

    def plan(self, view: WorldView, tick: int) -> Iterable[MoveIntent]:
        here = view.position_of(self.entity)
        targets = [e for e in view.nearby(here, self.radius) if e is not self.entity]
        if not targets:
            self.last_seen = None
            return []
        prey = min(targets, key=lambda e: (view.position_of(e).chebyshev(here), e.id))
        there = view.position_of(prey)
        self.last_seen = there
        step = Vec2((there.x > here.x) - (there.x < here.x),
                    (there.y > here.y) - (there.y < here.y))
        return [MoveIntent(self.entity, here + step, f"chasing {prey.name}")]


class FixedPlanner(Planner):
    """Proposes one predetermined move. Used to build a deliberate conflict."""

    def __init__(self, entity: Entity, target: Vec2) -> None:
        self.entity, self.target = entity, target

    def plan(self, view: WorldView, tick: int) -> Iterable[MoveIntent]:
        return [MoveIntent(self.entity, self.target, "fixed")]


class LeverCollision(CollisionPolicy):
    """Stepping here removes a named entity from the world - mid-phase, mid-iteration."""

    def __init__(self, victim: str) -> None:
        self.victim = victim
        self.pulled: list[str] = []

    def blocks(self, mover: Entity, occupant: Entity) -> bool:
        return False

    def on_enter(self, world: World, mover: Entity, occupant: Entity) -> None:
        self.pulled.append(mover.name)
        for entity in list(world.entities.values()):
            if entity.name == self.victim:
                world.despawn(entity)


class RogueTeleportSystem(System):
    """The README's bug, wearing a badge: it writes a Transform and never tells the index."""

    def __init__(self, entity: Entity, target: Vec2) -> None:
        self.entity, self.target = entity, target
        self.fired = False

    def update(self, world: World, tick: int) -> None:
        if self.fired:
            return
        self.fired = True
        self.entity.require(Transform).position = self.target


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

MAP = [
    "##########",
    "#........#",
    "#........#",
    "#........#",
    "#........#",
    "#........#",
    "##########",
]


def build_world() -> World:
    return World(TileMap.from_ascii(MAP, TileRegistry.standard()), cell_size=4)


def main() -> None:
    print("== 1. The phantom blocker: one direct write, two lies ==")
    world = build_world()
    crate = world.spawn(Entity("crate", [Renderable("O"), Collider(SolidCollision())]), Vec2(4, 2))
    hero = world.spawn(Entity("hero", [Renderable("@"), Health(9, 9),
                                       Collider(SolidCollision())]), Vec2(1, 1))
    assert audit_index(world) == [], "a world built through spawn/move_to is consistent"

    crate.require(Transform).position = Vec2(7, 2)  # the bug, in one line
    print(f"  crate.position says {crate.position}; "
          f"index at (4,2) says {world.entities_at(Vec2(4, 2))}; "
          f"index at (7,2) says {world.entities_at(Vec2(7, 2))}")
    blocked = world.move_to(hero, Vec2(4, 2))
    print(f"  hero into the empty cell (4,2): {blocked}")
    assert blocked.moved is False and blocked.reason is BlockReason.ENTITY
    assert blocked.blocker == "crate", "a phantom refuses a legal move"
    sneaked = world.move_to(hero, Vec2(7, 2))
    print(f"  hero onto the occupied cell (7,2):  {sneaked}")
    assert sneaked.moved is True, "and the real crate blocks nothing"
    assert world.entities_at(Vec2(7, 2)) == [hero], "two solids in one cell, no error anywhere"

    print("\n== 2. The audit names both halves of the same drift ==")
    drifts = audit_index(world)
    for drift in drifts:
        print(f"  {drift.kind.value}: {drift}")
    assert [d.kind for d in drifts] == [DriftKind.MISSING, DriftKind.PHANTOM]
    assert {d.entity_id for d in drifts} == {crate.id}
    assert drifts[0].cell == Vec2(7, 2) and drifts[1].cell == Vec2(4, 2)
    try:
        assert_indexed(world, "after the rogue write")
    except IndexDriftError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("the audit must raise")
    healed = repair_index(world)
    print(f"  repaired {healed} drifts; audit now returns {audit_index(world)}")
    assert healed == 2 and audit_index(world) == []
    assert world.entities_at(Vec2(7, 2)) == [crate, hero], (
        "the repair restores the cache, not the invariant the drift let you break"
    )
    assert world.move_to(hero, Vec2(4, 2)).moved is True
    hero.require(Transform).position = Vec2(4, 3)  # a direct write, done honestly
    reindex(world, hero, Vec2(4, 2))
    print(f"  after a direct write followed by reindex: {audit_index(world)}")
    assert audit_index(world) == [], "the escape hatch exists; it just has to be used"

    print("\n== 3. The cost of the two positions on 'authoritative' ==")
    cells = world.map.width * world.map.height
    before = world.index.buckets_scanned
    for _ in range(20):
        world.nearby(hero.position, radius=2)
    scanned = world.index.buckets_scanned - before
    print(f"  20 radius-2 queries touched {scanned} buckets ({len(world.entities)} entities)")
    print(f"  auditing per query would cost 20 x {cells} cell lookups; "
          f"once per tick costs {cells}")
    assert scanned == 80, "the index is doing its job: 4 buckets a query, not 20 full scans"

    print("\n== 4. A rogue system is caught at the tick that caused it ==")
    world = build_world()
    ghost = world.spawn(Entity("ghost", [Renderable("g")]), Vec2(2, 2))
    world.add_system(RogueTeleportSystem(ghost, Vec2(8, 5)))
    world.add_system(Phase([], mode=TickMode.STAGED, audit=True))
    try:
        world.step()
    except IndexDriftError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("the phase audit must catch the teleport")
    assert world.tick == 1, "it failed on the tick that did it, not three features later"

    print("\n== 5. Live vs snapshot: what a mutating system is allowed to observe ==")
    def run(mode: TickMode, chaser_first: bool) -> tuple[Vec2, Vec2, Vec2 | None]:
        w = build_world()
        chaser = w.spawn(Entity("chaser", [Renderable("C")]), Vec2(1, 1))
        runner = w.spawn(Entity("runner", [Renderable("r")]), Vec2(4, 1))
        chase = ChasePlanner(chaser, radius=2)
        drift = DriftPlanner(runner, Vec2(-1, 0))
        order = [chase, drift] if chaser_first else [drift, chase]
        w.add_system(Phase(order, mode=mode))
        w.step()
        return chaser.position, runner.position, chase.last_seen

    print(f"  {'mode':<10}{'order':<16}{'chaser':<10}{'runner':<10}saw")
    results = {}
    for mode in (TickMode.IMMEDIATE, TickMode.STAGED):
        for chaser_first in (True, False):
            key = (mode, chaser_first)
            results[key] = run(mode, chaser_first)
            order = "chaser first" if chaser_first else "runner first"
            chaser_at, runner_at, saw = results[key]
            print(f"  {mode.value:<10}{order:<16}{str(chaser_at):<10}{str(runner_at):<10}{saw}")

    immediate_a = results[(TickMode.IMMEDIATE, True)]
    immediate_b = results[(TickMode.IMMEDIATE, False)]
    staged_a = results[(TickMode.STAGED, True)]
    staged_b = results[(TickMode.STAGED, False)]
    assert immediate_a[0] == Vec2(1, 1) and immediate_a[2] is None, "looked before the runner moved"
    assert immediate_b[0] == Vec2(2, 1) and immediate_b[2] == Vec2(3, 1), "looked after"
    assert immediate_a[0] != immediate_b[0], "IMMEDIATE: the answer is the system order"
    assert staged_a == staged_b, "STAGED: planning cannot see the phase's own effects"
    assert staged_a[0] == Vec2(1, 1) and staged_a[1] == Vec2(3, 1)
    assert staged_a[2] is None, "the snapshot put the runner 3 away, outside radius 2"

    print("\n== 6. A stale plan may be refused; it may not corrupt the world ==")
    world = build_world()
    north = world.spawn(Entity("north", [Renderable("n"), Collider(SolidCollision())]), Vec2(5, 1))
    south = world.spawn(Entity("south", [Renderable("s"), Collider(SolidCollision())]), Vec2(5, 3))
    contested = Vec2(5, 2)
    phase = Phase([FixedPlanner(north, contested), FixedPlanner(south, contested)])
    world.add_system(phase)
    world.step()
    for line in phase.report():
        print("  " + line)
    assert world.entities_at(contested) == [north], "the lower id got there first"
    assert phase.resolutions[0].applied is True
    loser = phase.resolutions[1]
    assert loser.applied is False
    assert loser.result is not None and loser.result.reason is BlockReason.ENTITY
    assert loser.result.blocker == "north"
    assert south.position == Vec2(5, 3), "a refused intent leaves the entity where it was"
    assert audit_index(world) == []

    print("\n== 7. An entity despawned mid-phase is dropped, not moved ==")
    world = build_world()
    walker = world.spawn(Entity("walker", [Renderable("w")]), Vec2(2, 2))
    doomed = world.spawn(Entity("doomed", [Renderable("d")]), Vec2(8, 5))
    lever = LeverCollision(victim="doomed")
    world.spawn(Entity("lever", [Renderable("^"), Collider(lever)]), Vec2(3, 2))
    phase = Phase([FixedPlanner(walker, Vec2(3, 2)), FixedPlanner(doomed, Vec2(8, 4))])
    world.add_system(phase)
    world.step()
    for line in phase.report():
        print("  " + line)
    assert lever.pulled == ["walker"]
    assert doomed.id not in world.entities
    assert phase.resolutions[1].applied is False
    assert phase.resolutions[1].dropped == "despawned before it moved"
    assert world.entities_at(Vec2(8, 4)) == [], "no corpse was moved into the cell it wanted"
    assert world.entities_at(Vec2(8, 5)) == [], "and despawn left no phantom behind"
    assert audit_index(world) == [], "the phase audit agrees"
    assert doomed.position == Vec2(8, 5), "the component still holds its last position"

    print("\n== 8. Views declare their as_of, and refuse questions they cannot answer ==")
    world = build_world()
    old_timer = world.spawn(Entity("old", [Renderable("o")]), Vec2(1, 1))
    snapshot = SnapshotView(world)
    live = LiveView(world)
    newcomer = world.spawn(Entity("new", [Renderable("N")]), Vec2(2, 2))
    world.move_to(old_timer, Vec2(1, 2))
    print(f"  snapshot(as_of=t{snapshot.as_of}) puts old at {snapshot.position_of(old_timer)}; "
          f"live(as_of=t{live.as_of}) puts it at {live.position_of(old_timer)}")
    assert snapshot.position_of(old_timer) == Vec2(1, 1)
    assert live.position_of(old_timer) == Vec2(1, 2)
    assert snapshot.nearby(Vec2(1, 1), 1) == [old_timer]
    assert live.nearby(Vec2(1, 1), 1) == [old_timer, newcomer]
    try:
        snapshot.position_of(newcomer)
    except NotInViewError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a snapshot must not invent a position for a later spawn")
    assert audit_index(world) == []

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
