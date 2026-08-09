"""Extension 2 - line of sight, remembered sightings, and a query that knows when it is stale.

Adds sight to a world that until now only knew about movement:

* `Opaque` (a `Component`) and `VisionRules` (which tile names block sight) separate *blocks
  movement* from *blocks sight*. Water is impassable and see-through; a wall is neither.
* `SightQuery` composes over `World`: a symmetric Bresenham walk, and `visible_from`, which
  narrows with the spatial index first (`world.nearby`) and only then pays for line tests.
* `Vision` and `Memory` (components) plus `VisionSystem` give entities a remembered picture of
  the world - the first state in this problem that can *disagree* with the world.

Client-contract delta. Nothing in `solution.py` changes; a world with no `Vision` behaves exactly
as before. Three new obligations land on the client:

1. `VisionSystem` must be registered at a chosen point in `World.systems`, and that point is part
   of the observed answer. Look before the patrol system and you see where everyone started;
   look after it and you see where they ended. Neither is wrong, but silence is: `Sighting.tick`
   and the system's documented slot make the choice legible.
2. `Memory` stores values (name, position, tick), never `Entity` references, so a despawned
   entity stays remembered without staying alive.
3. A `SightQuery` is valid only as long as nothing it depends on has moved. Reusing one across a
   mutation raises `StaleViewError` instead of returning a confidently wrong answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    Collider,
    Component,
    Entity,
    Health,
    Patrol,
    PatrolSystem,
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


class StaleViewError(WorldError):
    """A cached view was consulted after the world it was built from moved."""


# ---------------------------------------------------------------------------
# What blocks sight
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Opaque(Component):
    """This entity blocks line of sight. Orthogonal to `Collider`: a pane of glass is solid and
    transparent, a smoke cloud is passable and opaque."""

    reason: str = "solid"


@dataclass(frozen=True, slots=True)
class VisionRules:
    """Injected, not hardcoded: which terrain blocks sight is a game-design decision.

    `walkable=False` deliberately does *not* imply opaque - water stops a footstep and not a
    glance - so the two properties are named separately and can disagree.
    """

    opaque_tiles: frozenset[str] = frozenset({"wall"})

    def blocks_sight(self, tile_name: str) -> bool:
        return tile_name in self.opaque_tiles


@dataclass(frozen=True, slots=True)
class Sighting:
    """A value, not a reference. Remembering an entity must not keep it in the world."""

    entity_id: int
    name: str
    position: Vec2
    tick: int

    def __str__(self) -> str:
        return f"{self.name}@{self.position} (t{self.tick})"


@dataclass(slots=True)
class Vision(Component):
    radius: int


@dataclass(slots=True)
class Memory(Component):
    """Last-known sightings, keyed by entity id. May be arbitrarily out of date."""

    sightings: dict[int, Sighting] = field(default_factory=dict)

    def record(self, sighting: Sighting) -> None:
        self.sightings[sighting.entity_id] = sighting

    def known(self) -> list[Sighting]:
        return sorted(self.sightings.values(), key=lambda s: s.entity_id)

    def last_seen(self, name: str) -> Sighting | None:
        for sighting in self.known():
            if sighting.name == name:
                return sighting
        return None


# ---------------------------------------------------------------------------
# The query
# ---------------------------------------------------------------------------


class SightQuery:
    """Line-of-sight and visibility over a `World`, with a cache and a freshness guard.

    The cache is keyed by the unordered cell pair, so the guard only has to watch what the cache
    actually depends on: opaque *entities*. Terrain is mutable too (`TileMap.set_tile`), and the
    stamp covers it by counting the opaque tiles - cheap, and enough to catch a wall being
    bridged. Two entities swapping non-opaque positions do not invalidate anything, which is the
    point: invalidate on the dependency, not on any change at all.
    """

    def __init__(self, world: World, rules: VisionRules | None = None) -> None:
        self.world = world
        self.rules = rules or VisionRules()
        self._cache: dict[tuple[Vec2, Vec2], bool] = {}
        self._stamp = self.stamp()
        self.line_walks = 0

    # -- freshness ----------------------------------------------------------

    def stamp(self) -> tuple[object, ...]:
        opaque_entities = frozenset(
            (entity.id, entity.position) for entity in self.world.with_components(Opaque, Transform)
        )
        opaque_tiles = sum(
            self.rules.blocks_sight(self.world.map.tile_at(Vec2(x, y)).name)
            for y in range(self.world.map.height)
            for x in range(self.world.map.width)
        )
        return (opaque_entities, opaque_tiles)

    def is_fresh(self) -> bool:
        return self.stamp() == self._stamp

    def check_fresh(self) -> None:
        if not self.is_fresh():
            raise StaleViewError(
                "the world's occluders moved since this SightQuery was built; build a new one"
            )

    # -- opacity ------------------------------------------------------------

    def transparent(self, position: Vec2) -> bool:
        if not self.world.map.contains(position):
            return False
        if self.rules.blocks_sight(self.world.map.tile_at(position).name):
            return False
        return not any(e.get(Opaque) is not None for e in self.world.entities_at(position))

    # -- lines --------------------------------------------------------------

    def _walk(self, origin: Vec2, target: Vec2) -> bool:
        """Bresenham from origin to target; endpoints exempt, everything between must be clear."""
        self.line_walks += 1
        x, y = origin.x, origin.y
        dx, dy = abs(target.x - x), abs(target.y - y)
        sx = 1 if target.x > x else -1
        sy = 1 if target.y > y else -1
        err = dx - dy
        while True:
            if (x, y) != (origin.x, origin.y) and (x, y) != (target.x, target.y):
                if not self.transparent(Vec2(x, y)):
                    return False
            if (x, y) == (target.x, target.y):
                return True
            err2 = 2 * err
            if err2 > -dy:
                err -= dy
                x += sx
            if err2 < dx:
                err += dx
                y += sy

    def clear_line(self, origin: Vec2, target: Vec2) -> bool:
        """Symmetric by construction: both walks must succeed.

        A single Bresenham walk is not symmetric - it rounds toward its start - so A could see B
        while B could not see A. That asymmetry is invisible until someone builds shooting on top
        of it, so it is paid for here, once, at two walks per pair.
        """
        self.check_fresh()
        key = (origin, target) if origin <= target else (target, origin)
        cached = self._cache.get(key)
        if cached is None:
            cached = self._walk(key[0], key[1]) and self._walk(key[1], key[0])
            self._cache[key] = cached
        return cached

    # -- area queries -------------------------------------------------------

    def visible_from(self, origin: Vec2, radius: int, observer: Entity | None = None
                     ) -> list[Entity]:
        """Index first, lines second: `nearby` is O(r^2/c^2), a line test is O(r)."""
        self.check_fresh()
        found = [
            entity
            for entity in self.world.nearby(origin, radius)
            if entity is not observer and self.clear_line(origin, entity.position)
        ]
        return sorted(found, key=lambda e: e.id)


# ---------------------------------------------------------------------------
# The system
# ---------------------------------------------------------------------------


class VisionSystem(System):
    """Writes what each `Vision` entity can see into its `Memory`.

    Registration order is the contract: this system observes the world *at the moment it runs*.
    Put it first in `World.systems` for "everyone acts on last tick's picture", last for "everyone
    sees the outcome of this tick". It reads nothing but positions, so it is safe either way -
    what is not safe is not deciding.
    """

    def __init__(self, rules: VisionRules | None = None) -> None:
        self.rules = rules or VisionRules()
        self.observations = 0

    def update(self, world: World, tick: int) -> None:
        query = SightQuery(world, self.rules)
        for observer in sorted(world.with_components(Vision, Memory, Transform),
                               key=lambda e: e.id):
            if observer.id not in world.entities:
                continue  # despawned earlier in this same tick
            memory = observer.require(Memory)
            radius = observer.require(Vision).radius
            for seen in query.visible_from(observer.position, radius, observer=observer):
                memory.record(Sighting(seen.id, seen.name, seen.position, tick))
                self.observations += 1


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

MAP = [
    "############",
    "#..........#",
    "#....#.....#",
    "#WWW.#.....#",
    "#....#.....#",
    "#..........#",
    "############",
]


def build_world() -> World:
    return World(TileMap.from_ascii(MAP, TileRegistry.standard()), cell_size=4)


def main() -> None:
    print("== 1. Blocking movement and blocking sight are different questions ==")
    world = build_world()
    query = SightQuery(world)
    scout = world.spawn(Entity("scout", [Renderable("s"), Vision(9), Memory()]), Vec2(2, 4))
    print(f"  water at (2,3): walkable={world.map.tile_at(Vec2(2, 3)).walkable} "
          f"transparent={query.transparent(Vec2(2, 3))}")
    print(f"  wall  at (5,3): walkable={world.map.tile_at(Vec2(5, 3)).walkable} "
          f"transparent={query.transparent(Vec2(5, 3))}")
    assert world.map.tile_at(Vec2(2, 3)).walkable is False
    assert query.transparent(Vec2(2, 3)) is True
    assert query.transparent(Vec2(5, 3)) is False
    assert world.move_to(scout, Vec2(2, 3)).moved is False, "still cannot swim"
    assert query.clear_line(Vec2(2, 4), Vec2(2, 2)) is True, "sees straight over the water"
    assert query.clear_line(Vec2(3, 3), Vec2(7, 3)) is False, "the wall column stops it"

    print("\n== 2. Line of sight is symmetric because it is made symmetric ==")
    pairs = [(Vec2(1, 1), Vec2(10, 5)), (Vec2(4, 2), Vec2(6, 4)), (Vec2(7, 1), Vec2(10, 5))]
    for a, b in pairs:
        forward, backward = query.clear_line(a, b), query.clear_line(b, a)
        print(f"  {a} <-> {b}: {forward}")
        assert forward == backward
    assert [query.clear_line(a, b) for a, b in pairs] == [False, False, True]

    print("\n== 3. An opaque entity occludes, and the index answers where it is ==")
    barrel = world.spawn(
        Entity("barrel", [Renderable("o"), Opaque("wooden"), Collider(SolidCollision())]),
        Vec2(6, 4),
    )
    fresh = SightQuery(world)
    print(f"  (5,5) -> (7,3) with a barrel at (6,4): {fresh.clear_line(Vec2(5, 5), Vec2(7, 3))}")
    assert fresh.clear_line(Vec2(5, 5), Vec2(7, 3)) is False
    assert fresh.clear_line(Vec2(5, 5), Vec2(6, 4)) is True, "you can see the thing occluding you"

    print("\n== 4. A stale query refuses to answer instead of answering wrongly ==")
    assert fresh.is_fresh() is True
    world.move_to(barrel, Vec2(7, 4))
    assert fresh.is_fresh() is False
    try:
        fresh.clear_line(Vec2(5, 5), Vec2(7, 3))
    except StaleViewError as exc:
        print(f"  {type(exc).__name__}: {exc}")
    else:  # pragma: no cover - demo guard
        raise AssertionError("a moved occluder must invalidate the cached view")
    after = SightQuery(world)
    assert after.clear_line(Vec2(5, 5), Vec2(7, 3)) is True, "the barrel is out of the way"

    print("\n== 5. Moving a non-occluder does not invalidate anything ==")
    valid = SightQuery(world)
    assert world.move_to(scout, Vec2(3, 4)).moved is True
    assert valid.is_fresh() is True, "the scout is not opaque, so nothing sight-related changed"
    world.map.set_tile(Vec2(5, 2), TileRegistry.standard().by_name("grass"))
    assert valid.is_fresh() is False, "bridging a wall does invalidate it"

    print("\n== 6. Where you put VisionSystem is part of the answer ==")
    def watched_world(look_first: bool) -> tuple[World, Entity, Entity]:
        w = build_world()
        watcher = w.spawn(Entity("watcher", [Renderable("W"), Vision(9), Memory()]), Vec2(1, 1))
        guard = w.spawn(
            Entity("guard", [Renderable("G"), Health(10, 10), Collider(SolidCollision()),
                             Patrol([Vec2(7, 4), Vec2(7, 1)])]),
            Vec2(7, 1),
        )
        systems = [VisionSystem(), PatrolSystem()] if look_first else [PatrolSystem(), VisionSystem()]
        for system in systems:
            w.add_system(system)
        return w, watcher, guard

    look_first_world, early_watcher, early_guard = watched_world(look_first=True)
    look_last_world, late_watcher, late_guard = watched_world(look_first=False)
    look_first_world.step()
    look_last_world.step()
    early = early_watcher.require(Memory).last_seen("guard")
    late = late_watcher.require(Memory).last_seen("guard")
    print(f"  look-then-patrol: {early}   (guard actually at {early_guard.position})")
    print(f"  patrol-then-look: {late}   (guard actually at {late_guard.position})")
    assert early is not None and early.position == Vec2(7, 1) and early.tick == 1
    assert early_guard.position == Vec2(7, 2), "the guard moved after being seen"
    assert late is None, "after stepping to (7,2) the guard is behind the wall column"
    assert late_guard.position == Vec2(7, 2)

    print("\n== 7. Memory outlives the entity, and the index does not ==")
    world = look_first_world
    watcher = early_watcher
    guard = early_guard
    for _ in range(3):
        world.step()
    remembered = watcher.require(Memory).last_seen("guard")
    print(f"  after {world.tick} ticks the watcher last saw {remembered}; "
          f"the guard is at {guard.position}")
    assert remembered is not None
    assert remembered.tick == 1 and remembered.position == Vec2(7, 1)
    assert guard.position != remembered.position, "memory is allowed to be out of date"

    world.despawn(guard)
    stale = watcher.require(Memory).last_seen("guard")
    print(f"  after despawn: remembered {stale}, in world={guard.id in world.entities}, "
          f"index at {guard.position}={world.entities_at(guard.position)}")
    assert stale is not None and stale.entity_id == guard.id
    assert guard.id not in world.entities
    assert world.entities_at(guard.position) == [], "despawn cleared the index"
    assert world.nearby(guard.position, radius=3) == []
    world.step()
    assert watcher.require(Memory).last_seen("guard") is stale, "nothing re-sighted a dead guard"

    print("\n== 8. The index does the narrowing; lines only run on what survives it ==")
    arena = build_world()
    watcher = arena.spawn(Entity("eye", [Renderable("W"), Vision(2), Memory()]), Vec2(1, 1))
    for i in range(6):
        arena.spawn(Entity(f"mote{i}", [Renderable("m")]), Vec2(9, 1 + (i % 5)))
    near = arena.spawn(Entity("moth", [Renderable("x")]), Vec2(2, 2))
    probe = SightQuery(arena)
    seen = probe.visible_from(watcher.position, 2, observer=watcher)
    print(f"  eye at (1,1) r=2 sees {[e.name for e in seen]} "
          f"after {probe.line_walks} line walks over {len(arena.entities)} entities")
    assert [e.name for e in seen] == ["moth"]
    assert near.position == Vec2(2, 2)
    assert probe.line_walks == 2, "one pair tested, walked both ways"

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
