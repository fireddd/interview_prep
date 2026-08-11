# Game World (Tile Engine)

> Design the runtime for a tile-based game world: shared tile types, entities assembled from
> components, spatial queries that do not scan everything, and collision that is a policy.

**Archetype:** Game & Simulation · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/game-world)

## Problem


A tile-based game has a grid of terrain and a population of things standing on it: the player,
guards, crates, pressure plates, pickups, damage zones. The engine has to answer three questions
every frame. What terrain is at this cell? What entities are near this point? Can this entity move
there, and what happens if it does? None of the three is hard on its own, and all three are easy to
implement in a way that stops working at the third feature request.

The first trap is memory. A thousand-by-thousand map is a million cells, and if each cell is a `Tile`
object with a name, a walkability flag and a movement cost, you have allocated a million objects that
differ in nothing. Tile types are shared - the grass at (3,1) and the grass at (7,4) should be
literally the same object - which is the textbook case for Flyweight and, more importantly, the
observation that a cell has no per-cell state at all in most games.

The second trap is the entity hierarchy. It starts as `Entity -> Character -> Enemy -> Guard` and
collapses the moment you want a crate that can be damaged, or a guard that is also a trigger. The
composition answer - an entity is an id plus a bag of components, and behaviour lives in systems that
query for the components they care about - is not fashion, it is the only structure where "a chest
that also patrols" is expressible.

The third is the query. `for entity in all_entities: if distance(entity, here) < r` is O(n) per
query and is executed per entity per frame, which is where a naive engine dies at a few hundred
entities. A uniform grid spatial hash makes it proportional to the area queried instead of to the
population, and it is roughly twenty lines.

## Requirements


### Functional

1. Build a map from an ASCII layout with a registry of named tile types, sharing one instance per
   type.
2. Report terrain properties per cell - walkability, movement cost, hazard - and allow terrain to be
   changed at runtime.
3. Compose entities from components (transform, health, renderable, patrol, collider) with no
   inheritance hierarchy.
4. Spawn entities with validation: inside the map, on walkable terrain, not inside a solid occupant.
5. Move an entity, refusing the move for out-of-bounds, unwalkable terrain, or a solid occupant, and
   reporting which.
6. Let non-solid entities be entered, firing a trigger that may damage or consume the mover.
7. Answer "what is at this cell" and "what is within radius r" without scanning every entity.
8. Keep the spatial index consistent as entities move, spawn and despawn.
9. Run behaviour as systems on a tick, with at least two implementations.

### Non-functional

Queries must be proportional to the area searched, not to the entity count. Tile storage must be one
reference per cell, not one object per cell. Everything is deterministic - no randomness and no wall
clock, so a tick sequence replays exactly. Single-threaded: the world is mutated by the tick loop,
which is how real engines run their simulation phase, and the concurrency discussion below is about
what would have to change rather than about locks sprinkled now.

### Out of scope

Rendering beyond an ASCII dump, pathfinding (A* over `move_cost` is the obvious next layer), a
serialisation format, networking, animation and sub-tile movement - positions are integers, so an
entity is in a cell or it is not. Continuous physics is explicitly not modelled; this is a grid.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `TileRegistry.register(tile) -> TileType`
- **Guarantees idempotency by name**: registering a second tile with a name already taken returns the
  **existing** instance rather than creating a twin. That is what makes tile identity meaningful.
- **Raises** `UnknownTileError` from `by_name` / `by_symbol` for anything never registered.

### `TileMap.from_ascii(layout, registry) -> TileMap` / `tile_at(pos)` / `set_tile(pos, tile)`
- **Guarantees** one shared reference per cell, not one object per cell: two grass cells are
  `is`-identical, and eighty cells cost six objects. A million-cell map still costs six.
- **Guarantees** terrain is mutable at runtime — bridging a water tile is a `set_tile` — and that
  there is **no per-cell state** to go with it. A door's open flag, a scorch mark, an item on the
  ground are entities, not terrain.
- **Raises** `OutOfBoundsError` on either call for a position off the rectangle; `WorldError` on a
  ragged or empty layout.

### `Entity.add(component) / get(kind) / require(kind) / has(*kinds)`
Components are keyed by type, so `get(Health)` is statically typed rather than a string lookup.
`get` returns `None`; `require` **raises** `MissingComponentError`, so a system's assumption about
what an entity carries fails at the point of the bug rather than three frames later.

### `World.spawn(entity, position) -> Entity`
- **Raises** `SpawnError` for three separate reasons — outside the map, unwalkable terrain, or a solid
  occupant — and validates **before** touching anything, so a rejected spawn leaves the world
  unchanged.
- **Guarantees** on success that the entity is in the entity table **and** the spatial index, and that
  it has a `Transform`. The two are never updated separately.

### `World.move(entity, delta)` / `World.move_to(entity, target) -> MoveResult`
- **Returns, never raises, on a blocked move.** Walking into a wall is the most common outcome in a
  game loop, not an error — and the result carries *why* (`OUT_OF_BOUNDS`, `TERRAIN`, `ENTITY`) plus
  the blocker's name, which is what lets a UI choose between a bump sound and "the door is locked".
  A bool would throw that away.
- **Guarantees** terrain and occupancy are checked as two separate questions with two separate
  reasons; the order is bounds, then terrain, then occupants.
- **Guarantees** that on a successful move the transform and the spatial index are updated together,
  so no query can observe the entity at a cell it is not standing in.
- **Guarantees** triggers fire **after** the move lands, and that a trigger may damage or even despawn
  the mover — so the returned position is where it went, not necessarily where it still is. The
  `triggered` tuple names every non-blocking occupant that reacted.
- Collision policy lives on the **occupant**, not the mover, which is why the same entity walks
  through a pressure plate and bounces off a crate with no branching at the call site.

### `World.entities_at(pos)` / `World.nearby(centre, radius)`
- **Guarantees** the radius query costs the **area searched**, not the population: it scans only the
  buckets overlapping the radius. It uses Chebyshev distance, which is the metric that matches
  eight-way movement — Euclidean would make "within 2" a strange shape on a grid.
- Both return fresh lists ordered by entity id, so iterating them while mutating the world is safe.

### `World.add_system(system) -> World` / `World.step(ticks=1) -> None`
- **Guarantees** systems run in registration order, every tick, and that order is **load-bearing and
  visible**: a guard that patrols into lava dies on the same tick under one order and the next tick
  under the reverse. Choosing it is a design decision, not an accident.
- **Guarantees nothing about isolation between systems.** A system sees the world as the systems
  before it left it, and one that mutates while iterating a live collection is the caller's bug — the
  shipped systems materialise their candidate list first.
- `despawn` is tolerant of an entity already removed, because a system killing something another
  system is about to touch is normal.

### Read-only views
`entity.position`, `entity.has(...)`, `world.with_components(*kinds)` (an O(entities) scan — the one
linear query left), `tile_map.render(overlay)`, `world.render()`, `vec.chebyshev`, `vec.manhattan`.
- **Snapshot vs live:** `Transform` is a live, mutable component. Writing `transform.position`
  directly instead of going through `move_to` leaves the entity indexed at a cell it has left, and
  queries then return a phantom that blocks movement where nothing stands.
- **Single-threaded by design.** The world is mutated by the tick loop and is not safe to share; the
  scaling answer is region ownership with cross-region handoff, or an immutable end-of-tick snapshot
  for read-only systems — not a lock.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
