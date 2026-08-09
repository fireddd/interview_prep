"""Game World: a tile grid, component-based entities, spatial queries and collision.

Central abstraction: `World`, which owns three things that are deliberately kept apart - a
`TileMap` of shared `TileType` flyweights, a set of `Entity` objects that are bags of
components, and a `SpatialIndex` that answers "what is near here" without scanning them all.
Collision is a `CollisionPolicy` carried by an entity's collider, and behaviour lives in
`System` objects that run once per tick.
Patterns: Flyweight (tile types), Component/ECS-lite (entities), Strategy (collision policy),
Systems as pluggable behaviour, Value Object (`Vec2`, `MoveResult`), spatial hashing.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Iterator, Sequence, TypeVar

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class WorldError(Exception):
    """Base class for world-building and simulation errors."""


class OutOfBoundsError(WorldError):
    """The position is outside the map."""


class UnknownTileError(WorldError):
    """No tile type is registered under that name or symbol."""


class MissingComponentError(WorldError):
    """An entity was asked for a component it does not have."""


class SpawnError(WorldError):
    """The entity cannot be placed there."""


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class Vec2:
    x: int
    y: int

    def __add__(self, other: Vec2) -> Vec2:
        return Vec2(self.x + other.x, self.y + other.y)

    def chebyshev(self, other: Vec2) -> int:
        """King-move distance: the right metric on a grid where diagonals cost the same."""
        return max(abs(self.x - other.x), abs(self.y - other.y))

    def manhattan(self, other: Vec2) -> int:
        return abs(self.x - other.x) + abs(self.y - other.y)

    def __str__(self) -> str:
        return f"({self.x},{self.y})"


NORTH, SOUTH, EAST, WEST = Vec2(0, -1), Vec2(0, 1), Vec2(1, 0), Vec2(-1, 0)


# ---------------------------------------------------------------------------
# Flyweight: tile types are shared, tile instances do not exist
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TileType:
    """Intrinsic state only: what every grass tile has in common.

    There is no `Tile` object per cell. A 1000x1000 map is a million references to a handful of
    these, not a million objects - which is the entire point of the pattern here.
    """

    name: str
    symbol: str
    walkable: bool = True
    move_cost: int = 1
    hazard: int = 0


class TileRegistry:
    """Flyweight factory: one instance per tile type, looked up by name or map symbol."""

    def __init__(self) -> None:
        self._by_name: dict[str, TileType] = {}
        self._by_symbol: dict[str, TileType] = {}

    def register(self, tile: TileType) -> TileType:
        if tile.name in self._by_name:
            return self._by_name[tile.name]  # idempotent: the shared instance wins
        self._by_name[tile.name] = tile
        self._by_symbol[tile.symbol] = tile
        return tile

    def by_name(self, name: str) -> TileType:
        try:
            return self._by_name[name]
        except KeyError as exc:
            raise UnknownTileError(f"no tile type named {name!r}") from exc

    def by_symbol(self, symbol: str) -> TileType:
        try:
            return self._by_symbol[symbol]
        except KeyError as exc:
            raise UnknownTileError(f"no tile type for symbol {symbol!r}") from exc

    def __len__(self) -> int:
        return len(self._by_name)

    @classmethod
    def standard(cls) -> TileRegistry:
        registry = cls()
        for tile in (
            TileType("grass", ".", walkable=True, move_cost=1),
            TileType("road", "=", walkable=True, move_cost=1),
            TileType("swamp", "~", walkable=True, move_cost=3, hazard=1),
            TileType("lava", "!", walkable=True, move_cost=2, hazard=5),
            TileType("wall", "#", walkable=False),
            TileType("water", "W", walkable=False),
        ):
            registry.register(tile)
        return registry


class TileMap:
    """A rectangle of references to shared `TileType`s. Owns terrain, knows nothing of entities."""

    def __init__(self, width: int, height: int, fill: TileType) -> None:
        if width < 1 or height < 1:
            raise WorldError("a map needs positive dimensions")
        self.width, self.height = width, height
        self._cells: list[TileType] = [fill] * (width * height)

    @classmethod
    def from_ascii(cls, rows: Sequence[str], registry: TileRegistry) -> TileMap:
        height, width = len(rows), len(rows[0])
        if any(len(r) != width for r in rows):
            raise WorldError("all map rows must be the same width")
        world_map = cls(width, height, registry.by_symbol(rows[0][0]))
        for y, row in enumerate(rows):
            for x, symbol in enumerate(row):
                world_map._cells[y * width + x] = registry.by_symbol(symbol)
        return world_map

    def contains(self, position: Vec2) -> bool:
        return 0 <= position.x < self.width and 0 <= position.y < self.height

    def tile_at(self, position: Vec2) -> TileType:
        if not self.contains(position):
            raise OutOfBoundsError(f"{position} is outside {self.width}x{self.height}")
        return self._cells[position.y * self.width + position.x]

    def set_tile(self, position: Vec2, tile: TileType) -> None:
        if not self.contains(position):
            raise OutOfBoundsError(f"{position} is outside {self.width}x{self.height}")
        self._cells[position.y * self.width + position.x] = tile

    def distinct_types(self) -> int:
        return len({id(t) for t in self._cells})

    def render(self, overlay: dict[Vec2, str] | None = None) -> str:
        overlay = overlay or {}
        lines = []
        for y in range(self.height):
            row = [overlay.get(Vec2(x, y)) or self._cells[y * self.width + x].symbol
                   for x in range(self.width)]
            lines.append("".join(row))
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Components and entities
# ---------------------------------------------------------------------------


class Component:
    """Marker base. Components are data; behaviour belongs to systems."""

    __slots__ = ()


@dataclass(slots=True)
class Transform(Component):
    position: Vec2


@dataclass(slots=True)
class Health(Component):
    hp: int
    max_hp: int

    @property
    def alive(self) -> bool:
        return self.hp > 0

    def damage(self, amount: int) -> int:
        self.hp = max(0, self.hp - amount)
        return self.hp


@dataclass(slots=True)
class Renderable(Component):
    glyph: str


@dataclass(slots=True)
class Patrol(Component):
    waypoints: list[Vec2]
    index: int = 0


@dataclass(slots=True)
class Collider(Component):
    policy: CollisionPolicy


C = TypeVar("C", bound=Component)


class Entity:
    """An id, a name, and a bag of components. No behaviour, no inheritance tree of monsters."""

    __slots__ = ("id", "name", "_components")
    _next_id = 0

    def __init__(self, name: str, components: Iterable[Component] = ()) -> None:
        Entity._next_id += 1
        self.id = Entity._next_id
        self.name = name
        self._components: dict[type[Component], Component] = {}
        for component in components:
            self.add(component)

    def add(self, component: Component) -> Entity:
        self._components[type(component)] = component
        return self

    def get(self, kind: type[C]) -> C | None:
        return self._components.get(kind)  # type: ignore[return-value]

    def require(self, kind: type[C]) -> C:
        component = self.get(kind)
        if component is None:
            raise MissingComponentError(f"{self.name} has no {kind.__name__}")
        return component

    def has(self, *kinds: type[Component]) -> bool:
        return all(k in self._components for k in kinds)

    @property
    def position(self) -> Vec2:
        return self.require(Transform).position

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"Entity#{self.id}({self.name})"


# ---------------------------------------------------------------------------
# Strategy: what happens when two entities want the same cell
# ---------------------------------------------------------------------------


class CollisionPolicy(ABC):
    @abstractmethod
    def blocks(self, mover: Entity, occupant: Entity) -> bool: ...

    def on_enter(self, world: World, mover: Entity, occupant: Entity) -> None:
        """Called when a mover ends up sharing a cell with this occupant."""


class SolidCollision(CollisionPolicy):
    """A wall, a crate, another creature: you do not get to be in the same cell."""

    def blocks(self, mover: Entity, occupant: Entity) -> bool:
        return True


class TriggerCollision(CollisionPolicy):
    """A pressure plate, a pickup, a damage zone: you may enter, and something happens."""

    def __init__(self, damage: int = 0) -> None:
        self.damage = damage
        self.triggered: list[tuple[str, str]] = []

    def blocks(self, mover: Entity, occupant: Entity) -> bool:
        return False

    def on_enter(self, world: World, mover: Entity, occupant: Entity) -> None:
        self.triggered.append((mover.name, occupant.name))
        health = mover.get(Health)
        if self.damage and health is not None:
            health.damage(self.damage)
            if not health.alive:
                world.despawn(mover)


# ---------------------------------------------------------------------------
# Spatial index: the reason queries are not O(entities)
# ---------------------------------------------------------------------------


class SpatialIndex:
    """Uniform-grid spatial hash. Buckets of `cell_size`, so a radius query touches O(r^2/c^2).

    A dict from cell to entity set beats a list scan as soon as there are more than a few dozen
    entities, and unlike a quadtree it needs no rebalancing when everything moves every tick.
    """

    def __init__(self, cell_size: int = 4) -> None:
        if cell_size < 1:
            raise WorldError("cell size must be positive")
        self.cell_size = cell_size
        self._buckets: dict[tuple[int, int], set[Entity]] = defaultdict(set)
        self._at: dict[Vec2, set[Entity]] = defaultdict(set)
        self.queries = 0
        self.buckets_scanned = 0

    def _bucket(self, position: Vec2) -> tuple[int, int]:
        return position.x // self.cell_size, position.y // self.cell_size

    def insert(self, entity: Entity, position: Vec2) -> None:
        self._buckets[self._bucket(position)].add(entity)
        self._at[position].add(entity)

    def remove(self, entity: Entity, position: Vec2) -> None:
        self._buckets[self._bucket(position)].discard(entity)
        self._at[position].discard(entity)

    def move(self, entity: Entity, old: Vec2, new: Vec2) -> None:
        self.remove(entity, old)
        self.insert(entity, new)

    def at(self, position: Vec2) -> set[Entity]:
        return set(self._at[position])

    def within(self, centre: Vec2, radius: int) -> list[Entity]:
        self.queries += 1
        found: list[Entity] = []
        cs = self.cell_size
        for bx in range((centre.x - radius) // cs, (centre.x + radius) // cs + 1):
            for by in range((centre.y - radius) // cs, (centre.y + radius) // cs + 1):
                self.buckets_scanned += 1
                for entity in self._buckets.get((bx, by), ()):
                    if entity.position.chebyshev(centre) <= radius:
                        found.append(entity)
        return sorted(found, key=lambda e: e.id)


# ---------------------------------------------------------------------------
# Move results and the world
# ---------------------------------------------------------------------------


class BlockReason(Enum):
    NONE = "none"
    OUT_OF_BOUNDS = "out_of_bounds"
    TERRAIN = "terrain"
    ENTITY = "entity"


@dataclass(frozen=True, slots=True)
class MoveResult:
    moved: bool
    position: Vec2
    reason: BlockReason = BlockReason.NONE
    blocker: str | None = None
    triggered: tuple[str, ...] = ()

    def __str__(self) -> str:
        if self.moved:
            extra = f" triggering {', '.join(self.triggered)}" if self.triggered else ""
            return f"moved to {self.position}{extra}"
        return f"blocked by {self.reason.value}" + (f" ({self.blocker})" if self.blocker else "")


class System(ABC):
    """Behaviour, kept out of the entities. Each system reads the components it cares about."""

    @abstractmethod
    def update(self, world: World, tick: int) -> None: ...


class World:
    def __init__(self, tile_map: TileMap, cell_size: int = 4) -> None:
        self.map = tile_map
        self.index = SpatialIndex(cell_size)
        self.entities: dict[int, Entity] = {}
        self.systems: list[System] = []
        self.tick = 0
        self.log: list[str] = []

    # -- population ---------------------------------------------------------

    def spawn(self, entity: Entity, position: Vec2) -> Entity:
        if not self.map.contains(position):
            raise SpawnError(f"{entity.name}: {position} is outside the map")
        if not self.map.tile_at(position).walkable:
            raise SpawnError(f"{entity.name}: {position} is {self.map.tile_at(position).name}")
        blocker = self._blocker_at(entity, position)
        if blocker is not None:
            raise SpawnError(f"{entity.name}: {position} is occupied by {blocker.name}")
        entity.add(Transform(position))
        self.entities[entity.id] = entity
        self.index.insert(entity, position)
        return entity

    def despawn(self, entity: Entity) -> None:
        if entity.id in self.entities:
            self.index.remove(entity, entity.position)
            del self.entities[entity.id]
            self.log.append(f"t{self.tick}: {entity.name} removed")

    def _blocker_at(self, mover: Entity, position: Vec2) -> Entity | None:
        for occupant in self.index.at(position):
            if occupant is mover:
                continue
            collider = occupant.get(Collider)
            if collider is not None and collider.policy.blocks(mover, occupant):
                return occupant
        return None

    # -- movement -----------------------------------------------------------

    def move(self, entity: Entity, delta: Vec2) -> MoveResult:
        return self.move_to(entity, entity.position + delta)

    def move_to(self, entity: Entity, target: Vec2) -> MoveResult:
        origin = entity.position
        if not self.map.contains(target):
            return MoveResult(False, origin, BlockReason.OUT_OF_BOUNDS)
        if not self.map.tile_at(target).walkable:
            return MoveResult(False, origin, BlockReason.TERRAIN,
                              self.map.tile_at(target).name)
        blocker = self._blocker_at(entity, target)
        if blocker is not None:
            return MoveResult(False, origin, BlockReason.ENTITY, blocker.name)

        occupants = [e for e in self.index.at(target) if e is not entity]
        transform = entity.require(Transform)
        transform.position = target
        self.index.move(entity, origin, target)
        triggered: list[str] = []
        for occupant in occupants:
            collider = occupant.get(Collider)
            if collider is not None:
                collider.policy.on_enter(self, entity, occupant)
                triggered.append(occupant.name)
        return MoveResult(True, target, triggered=tuple(triggered))

    # -- queries ------------------------------------------------------------

    def entities_at(self, position: Vec2) -> list[Entity]:
        return sorted(self.index.at(position), key=lambda e: e.id)

    def nearby(self, centre: Vec2, radius: int) -> list[Entity]:
        return self.index.within(centre, radius)

    def with_components(self, *kinds: type[Component]) -> Iterator[Entity]:
        return (e for e in list(self.entities.values()) if e.has(*kinds))

    # -- simulation ---------------------------------------------------------

    def add_system(self, system: System) -> World:
        self.systems.append(system)
        return self

    def step(self, ticks: int = 1) -> None:
        for _ in range(ticks):
            self.tick += 1
            for system in self.systems:
                system.update(self, self.tick)

    def render(self) -> str:
        # Draw order is spawn order, so a later entity paints over an earlier one in the same
        # cell. A real renderer would sort by a z-index component; this is the placeholder.
        overlay = {}
        for entity in sorted(self.entities.values(), key=lambda e: e.id):
            glyph = entity.get(Renderable)
            if glyph is not None:
                overlay[entity.position] = glyph.glyph
        return self.map.render(overlay)


# ---------------------------------------------------------------------------
# Systems
# ---------------------------------------------------------------------------


class PatrolSystem(System):
    """Advances anything with a `Patrol` toward its next waypoint, one step per tick."""

    def update(self, world: World, tick: int) -> None:
        for entity in world.with_components(Patrol, Transform):
            patrol = entity.require(Patrol)
            if not patrol.waypoints:
                continue
            target = patrol.waypoints[patrol.index]
            if entity.position == target:
                patrol.index = (patrol.index + 1) % len(patrol.waypoints)
                target = patrol.waypoints[patrol.index]
            step = Vec2(
                (target.x > entity.position.x) - (target.x < entity.position.x),
                (target.y > entity.position.y) - (target.y < entity.position.y),
            )
            result = world.move(entity, step)
            if not result.moved:
                world.log.append(f"t{tick}: {entity.name} {result}")


class HazardSystem(System):
    """Applies the tile's hazard to whatever is standing on it, and buries the dead."""

    def update(self, world: World, tick: int) -> None:
        for entity in list(world.with_components(Health, Transform)):
            hazard = world.map.tile_at(entity.position).hazard
            if not hazard:
                continue
            health = entity.require(Health)
            health.damage(hazard)
            world.log.append(f"t{tick}: {entity.name} takes {hazard} ({health.hp} hp left)")
            if not health.alive:
                world.despawn(entity)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

MAP = [
    "##########",
    "#....=...#",
    "#.##.=.~~#",
    "#.##.=.~!#",
    "#....=...#",
    "#.WWW....#",
    "#.WWW..#.#",
    "##########",
]


def demo() -> None:
    print("== 1. A tile map is references to a handful of shared flyweights ==")
    registry = TileRegistry.standard()
    tile_map = TileMap.from_ascii(MAP, registry)
    print(tile_map.render())
    cells = tile_map.width * tile_map.height
    print(f"  {cells} cells, {tile_map.distinct_types()} distinct TileType objects, "
          f"{len(registry)} registered")
    assert tile_map.distinct_types() <= len(registry)
    assert tile_map.tile_at(Vec2(1, 1)) is tile_map.tile_at(Vec2(3, 1)), "grass is one object"
    assert registry.by_name("wall") is registry.by_symbol("#")
    try:
        registry.by_symbol("?")
    except UnknownTileError as exc:
        print(f"  unknown symbol: {type(exc).__name__}: {exc}")

    print("\n== 2. Entities are bags of components, not a monster class hierarchy ==")
    world = World(tile_map, cell_size=4)
    hero = world.spawn(Entity("hero", [Renderable("@"), Health(20, 20), Collider(SolidCollision())]),
                       Vec2(1, 1))
    crate = world.spawn(Entity("crate", [Renderable("O"), Collider(SolidCollision())]), Vec2(2, 1))
    plate_policy = TriggerCollision()
    plate = world.spawn(Entity("plate", [Renderable("^"), Collider(plate_policy)]), Vec2(1, 2))
    spikes = TriggerCollision(damage=6)
    world.spawn(Entity("spikes", [Renderable("x"), Collider(spikes)]), Vec2(3, 4))
    guard = world.spawn(
        Entity("guard", [Renderable("G"), Health(10, 10), Collider(SolidCollision()),
                         Patrol([Vec2(5, 1), Vec2(5, 4)])]),
        Vec2(5, 1),
    )
    print(f"  hero components: Health={hero.require(Health).hp} "
          f"glyph={hero.require(Renderable).glyph} has Patrol={hero.has(Patrol)}")
    assert hero.has(Health, Renderable, Collider, Transform)
    try:
        crate.require(Health)
    except MissingComponentError as exc:
        print(f"  a crate has no health: {type(exc).__name__}: {exc}")

    print("\n== 3. Movement is refused by terrain and by solid entities ==")
    print(f"  into the wall at (0,1):  {world.move_to(hero, Vec2(0, 1))}")
    print(f"  into the crate at (2,1): {world.move_to(hero, Vec2(2, 1))}")
    print(f"  off the map:             {world.move_to(hero, Vec2(-1, 1))}")
    assert world.move_to(hero, Vec2(0, 1)).reason is BlockReason.TERRAIN
    assert world.move_to(hero, Vec2(2, 1)).reason is BlockReason.ENTITY
    assert world.move_to(hero, Vec2(-1, 1)).reason is BlockReason.OUT_OF_BOUNDS
    assert hero.position == Vec2(1, 1), "a blocked move must not move anything"

    print("\n== 4. A trigger lets you in and fires ==")
    result = world.move(hero, SOUTH)
    print(f"  hero steps onto the pressure plate: {result}")
    assert result.moved and result.triggered == ("plate",)
    assert plate_policy.triggered == [("hero", "plate")]
    assert world.entities_at(Vec2(1, 2)) == sorted([hero, plate], key=lambda e: e.id)

    print("\n== 5. The spatial index moves with the entity ==")
    assert world.entities_at(Vec2(1, 1)) == [], "the old cell must be empty"
    near = world.nearby(hero.position, radius=2)
    far = world.nearby(Vec2(8, 6), radius=1)
    print(f"  within 2 of {hero.position}: {[e.name for e in near]}")
    print(f"  within 1 of (8,6): {[e.name for e in far]}")
    assert {e.name for e in near} == {"hero", "crate", "plate", "spikes"}, "guard is 4 cells away"
    assert far == []
    before = world.index.buckets_scanned
    world.nearby(hero.position, radius=1)
    print(f"  a radius-1 query touched {world.index.buckets_scanned - before} buckets, "
          f"not all {len(world.entities)} entities")
    assert world.index.buckets_scanned - before <= 4

    print("\n== 6. Systems drive behaviour; entities stay data ==")
    world.add_system(PatrolSystem()).add_system(HazardSystem())
    positions = []
    for _ in range(6):
        world.step()
        positions.append(guard.position)
    print(f"  guard patrol: {' -> '.join(str(p) for p in positions)}")
    assert positions[0] == Vec2(5, 2) and positions[3] == Vec2(5, 3), "walks down then turns"
    assert guard.require(Health).hp == 10, "the road is not a hazard"

    print("\n== 7. Hazard tiles hurt whatever stands on them ==")
    scout = world.spawn(Entity("scout", [Renderable("s"), Health(4, 4)]), Vec2(8, 2))  # swamp
    world.step(2)
    print(f"  scout in the swamp: {scout.require(Health).hp} hp after two ticks")
    assert scout.require(Health).hp == 2
    world.move_to(scout, Vec2(8, 3))  # lava
    world.step()
    print(f"  after one tick in lava: alive={scout.id in world.entities}")
    assert scout.id not in world.entities, "the hazard system buries the dead"
    print("  world log:", "; ".join(world.log[-3:]))

    print("\n== 8. A damaging trigger can kill on contact ==")
    world.move_to(hero, Vec2(2, 4))
    result = world.move(hero, EAST)  # onto the spikes at (3,4)
    print(f"  hero onto spikes: {result}, hp now {hero.require(Health).hp}")
    assert hero.require(Health).hp == 14 and spikes.triggered == [("hero", "spikes")]

    print("\n== 9. Spawning is validated, and terrain can change at runtime ==")
    for label, position in (("on water", Vec2(2, 5)), ("off map", Vec2(50, 50)),
                            ("on the crate", Vec2(2, 1))):
        try:
            world.spawn(Entity("intruder"), position)
        except SpawnError as exc:
            print(f"  {label}: {type(exc).__name__}: {exc}")
        else:  # pragma: no cover - demo guard
            raise AssertionError(f"spawning {label} must fail")
    tile_map.set_tile(Vec2(2, 5), registry.by_name("road"))
    bridge_walker = world.spawn(Entity("engineer", [Renderable("E")]), Vec2(2, 5))
    print(f"  after bridging the water, engineer stands at {bridge_walker.position}")
    assert tile_map.tile_at(Vec2(2, 5)).name == "road"
    world.move(hero, EAST)  # step off the spikes so every glyph is visible
    print(world.render())

    print("\nAll game-world invariants held.")


if __name__ == "__main__":
    demo()
