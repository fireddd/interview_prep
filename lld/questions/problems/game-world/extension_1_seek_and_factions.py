"""Extension 1 - a pathfinding component/system pair and a faction-aware collision policy.

Adds two things through seams `solution.py` already advertises, and changes nothing in it:

* `Faction` (a `Component`) plus `FactionCollision` (a `CollisionPolicy`): an entity blocks
  strangers and lets its own side through. The policy reads the *mover* as well as the occupant,
  which is exactly what `blocks(mover, occupant)` was shaped for and what `SolidCollision` never
  needed.
* `Goal` (a `Component`) plus `SeekSystem` (a `System`): breadth-first search over walkable tiles
  and unblocked cells, one step per tick, every step going through `World.move` so the spatial
  index is updated by the same code path as everything else.

Client-contract delta: none. No signature in `solution.py` changes, no existing class is
subclassed for behaviour it did not already offer. A world with no `Goal` and no `Faction`
behaves identically. Two conventions are new and local to this file: `SeekSystem` walks in
cardinal steps only (no diagonal corner-cutting), and it re-plans from scratch every tick rather
than caching a route, because the obstacles are other entities and they move.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from solution import (
    BlockReason,
    Collider,
    Component,
    Entity,
    EAST,
    Health,
    NORTH,
    Renderable,
    SOUTH,
    SolidCollision,
    System,
    TileMap,
    TileRegistry,
    Transform,
    Vec2,
    WEST,
    World,
    CollisionPolicy,
)

# ---------------------------------------------------------------------------
# Factions: a component that only a collision policy reads
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Faction(Component):
    """Which side an entity is on. Data only, as components should be."""

    name: str


class FactionCollision(CollisionPolicy):
    """Blocks entities of a different faction; lets allies share a cell.

    An entity with no `Faction` counts as a stranger to everybody, which keeps the crate and the
    wall solid without giving them a side.
    """

    def blocks(self, mover: Entity, occupant: Entity) -> bool:
        mine = occupant.get(Faction)
        theirs = mover.get(Faction)
        if mine is None or theirs is None:
            return True
        return mine.name != theirs.name


# ---------------------------------------------------------------------------
# Seeking: a component and the system that reads it
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Goal(Component):
    """Where this entity wants to be, plus what the last plan looked like."""

    target: Vec2
    path: list[Vec2] = field(default_factory=list)
    steps_taken: int = 0
    reached: bool = False
    stuck: bool = False


CARDINALS = (NORTH, EAST, SOUTH, WEST)


class Pathfinder:
    """Breadth-first search over the world as a *mover* sees it.

    Composed over `World` rather than bolted onto it: it uses only the public surface
    (`map.contains`, `map.tile_at`, `entities_at`) and therefore sees exactly what the spatial
    index says, not a private copy of it.
    """

    def __init__(self, world: World) -> None:
        self.world = world
        self.nodes_expanded = 0

    def passable(self, mover: Entity, position: Vec2) -> bool:
        if not self.world.map.contains(position):
            return False
        if not self.world.map.tile_at(position).walkable:
            return False
        for occupant in self.world.entities_at(position):
            if occupant is mover:
                continue
            collider = occupant.get(Collider)
            if collider is not None and collider.policy.blocks(mover, occupant):
                return False
        return True

    def route(self, mover: Entity, target: Vec2) -> list[Vec2]:
        """Shortest cardinal route, excluding the start cell. Empty if there is none."""
        start = mover.position
        if start == target:
            return []
        frontier: deque[Vec2] = deque([start])
        came_from: dict[Vec2, Vec2] = {start: start}
        while frontier:
            current = frontier.popleft()
            self.nodes_expanded += 1
            for step in CARDINALS:
                neighbour = current + step
                if neighbour in came_from or not self.passable(mover, neighbour):
                    continue
                came_from[neighbour] = current
                if neighbour == target:
                    path = [neighbour]
                    while path[-1] != start:
                        path.append(came_from[path[-1]])
                    path.pop()  # drop the start cell
                    path.reverse()
                    return path
                frontier.append(neighbour)
        return []


class SeekSystem(System):
    """Moves every `Goal` one cell along a freshly planned route each tick."""

    def __init__(self) -> None:
        self.plans = 0

    def update(self, world: World, tick: int) -> None:
        finder = Pathfinder(world)
        for entity in list(world.with_components(Goal, Transform)):
            goal = entity.require(Goal)
            if goal.reached:
                continue
            if entity.position == goal.target:
                goal.reached, goal.path = True, []
                world.log.append(f"t{tick}: {entity.name} reached {goal.target}")
                continue
            goal.path = finder.route(entity, goal.target)
            self.plans += 1
            if not goal.path:
                goal.stuck = True
                world.log.append(f"t{tick}: {entity.name} has no route to {goal.target}")
                continue
            goal.stuck = False
            result = world.move_to(entity, goal.path[0])
            if result.moved:
                goal.steps_taken += 1
                if entity.position == goal.target:
                    goal.reached = True
                    world.log.append(f"t{tick}: {entity.name} reached {goal.target}")
            else:
                world.log.append(f"t{tick}: {entity.name} {result}")


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

MAP = [
    "##########",
    "#...#....#",
    "#.#.#.##.#",
    "#.#...#..#",
    "#.#####..#",
    "#........#",
    "##########",
]


def build_world() -> World:
    registry = TileRegistry.standard()
    return World(TileMap.from_ascii(MAP, registry), cell_size=4)


def main() -> None:
    print("== 1. A faction policy uses the mover argument SolidCollision ignores ==")
    world = build_world()
    hero = world.spawn(
        Entity("hero", [Renderable("@"), Health(20, 20), Faction("blue"),
                        Collider(FactionCollision())]),
        Vec2(1, 1),
    )
    ally = world.spawn(
        Entity("ally", [Renderable("a"), Faction("blue"), Collider(FactionCollision())]),
        Vec2(2, 1),
    )
    enemy = world.spawn(
        Entity("enemy", [Renderable("E"), Faction("red"), Collider(FactionCollision())]),
        Vec2(3, 1),
    )
    into_ally = world.move_to(hero, Vec2(2, 1))
    print(f"  hero onto the ally at (2,1):  {into_ally}")
    assert into_ally.moved is True
    assert into_ally.triggered == ("ally",), "a non-blocking occupant still gets on_enter"
    assert hero.position == Vec2(2, 1)
    assert world.entities_at(Vec2(2, 1)) == [hero, ally], "allies share a cell"

    into_enemy = world.move_to(hero, Vec2(3, 1))
    print(f"  hero onto the enemy at (3,1): {into_enemy}")
    assert into_enemy.moved is False
    assert into_enemy.reason is BlockReason.ENTITY
    assert into_enemy.blocker == "enemy"
    assert hero.position == Vec2(2, 1), "a refused move leaves the position alone"

    crate = world.spawn(Entity("crate", [Renderable("O"), Collider(SolidCollision())]), Vec2(1, 3))
    assert crate.get(Faction) is None
    into_crate = world.move_to(ally, Vec2(1, 3))
    print(f"  ally onto a factionless crate: {into_crate}")
    assert into_crate.reason is BlockReason.ENTITY and into_crate.blocker == "crate"
    world.despawn(crate)

    print("\n== 2. BFS routes around walls; every step goes through World.move_to ==")
    finder = Pathfinder(world)
    route = finder.route(hero, Vec2(8, 1))
    print(f"  hero {hero.position} -> (8,1): {len(route)} steps, "
          f"{finder.nodes_expanded} cells expanded")
    print("  " + " ".join(str(p) for p in route[:6]) + " ...")
    assert route[-1] == Vec2(8, 1)
    assert len(route) == 16, f"shortest cardinal route is 16 steps, got {len(route)}"
    assert Vec2(4, 1) not in route, "(4,1) is a wall"
    assert all(a.manhattan(b) == 1 for a, b in zip([hero.position, *route], route))
    assert route[0] == Vec2(1, 1), "the enemy at (3,1) is a wall as far as the hero is concerned"

    print("\n== 3. A Goal plus a SeekSystem is behaviour without touching the core ==")
    world.despawn(enemy)
    seeker = world.spawn(
        Entity("seeker", [Renderable("s"), Faction("blue"), Collider(FactionCollision()),
                          Goal(Vec2(8, 1))]),
        Vec2(1, 1),
    )
    seek = SeekSystem()
    world.add_system(seek)
    trail = []
    for _ in range(20):
        world.step()
        trail.append(seeker.position)
        if seeker.require(Goal).reached:
            break
    goal = seeker.require(Goal)
    print(f"  arrived at {seeker.position} on tick {world.tick} "
          f"after {goal.steps_taken} steps ({seek.plans} plans)")
    print("  trail: " + " ".join(str(p) for p in trail))
    assert goal.reached is True
    assert seeker.position == Vec2(8, 1)
    assert goal.steps_taken == 11
    assert world.tick == 11
    assert trail[0] == Vec2(2, 1), "step one walks straight through its own allies"
    assert trail[:4] == [Vec2(2, 1), Vec2(3, 1), Vec2(3, 2), Vec2(3, 3)]

    print("\n== 4. The index agrees with the walk, because the walk went through move_to ==")
    assert world.entities_at(Vec2(1, 1)) == [], "the start cell is empty again"
    assert world.entities_at(Vec2(8, 1)) == [seeker]
    assert world.nearby(Vec2(8, 1), radius=1) == [seeker]
    assert {e.name for e in world.nearby(Vec2(2, 1), radius=1)} == {"hero", "ally"}

    print("\n== 5. An unreachable goal is reported, not retried forever ==")
    world.spawn(Entity("plug", [Renderable("P"), Collider(SolidCollision())]), Vec2(1, 2))
    hermit = world.spawn(
        Entity("hermit", [Renderable("h"), Goal(Vec2(8, 5))]), Vec2(1, 1)
    )
    world.step()
    hermit_goal = hermit.require(Goal)
    print(f"  hermit at {hermit.position}: stuck={hermit_goal.stuck} path={hermit_goal.path}")
    print("  log: " + world.log[-1])
    assert hermit_goal.stuck is True
    assert hermit_goal.path == []
    assert hermit.position == Vec2(1, 1)
    assert world.log[-1].endswith("hermit has no route to (8,5)")

    print("\n" + world.render())
    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
