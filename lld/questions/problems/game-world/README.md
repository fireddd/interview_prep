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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Vec2` | Frozen integer grid coordinate with addition and both grid distance metrics |
| `TileType` | Shared, immutable terrain description: symbol, walkability, movement cost, hazard |
| `TileRegistry` | Flyweight factory: one instance per tile type, addressable by name or map symbol |
| `TileMap` | Rectangle of `TileType` references; bounds checks, lookup, mutation, ASCII rendering |
| `Component` | Marker base; components carry data only |
| `Transform` | Where an entity is |
| `Health` | Hit points, damage application, liveness |
| `Renderable` | The glyph to draw |
| `Patrol` | A waypoint list and the current target index |
| `Collider` | Binds a collision policy to an entity |
| `Entity` | An id, a name and a typed component bag with `get`, `require`, `has` |
| `CollisionPolicy` | Abstract answer to "does this occupant block, and what happens on entry" |
| `SolidCollision` | Blocks unconditionally |
| `TriggerCollision` | Never blocks; records the entry and optionally damages or kills the mover |
| `SpatialIndex` | Uniform-grid spatial hash: per-cell occupancy plus bucketed radius queries |
| `BlockReason` | Enum of why a move failed |
| `MoveResult` | Frozen outcome of a move: whether it happened, where, why not, what it triggered |
| `System` | Abstract per-tick behaviour |
| `PatrolSystem` | Steps patrolling entities toward their next waypoint |
| `HazardSystem` | Applies tile hazards to whatever stands on them and despawns the dead |
| `World` | Owns map, entities, index and systems; the only place that mutates position |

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

## Design evolution

### V1 — a `Tile` object per cell, a `Monster` subclass per creature

The map is a grid of `Tile(x, y, walkable, move_cost)` instances; creatures are a hierarchy under
`Monster`. Both are the shapes the domain suggests.

**What breaks.** A 1000x1000 map is a million objects whose entire content is four fields
identical across every grass cell. Nothing varies per cell except which kind of terrain it is.

### V2 — tile types shared, cells are references

`TileType` is frozen intrinsic state, `TileRegistry` hands back one instance per name, and
`TileMap` is a flat list of references into it.

**What breaks.** The creature hierarchy. A crate has a glyph and blocks; a plate has a glyph, does
not block, and fires on contact; a guard has all of it plus a patrol route. Four independent axes
means a class per combination, and "a guard that is also a trigger" has nowhere to live.

### V3 — entities are bags of components, behaviour lives in systems

`Entity` is an id and a dict keyed by component type. `PatrolSystem` selects on
`with_components(Patrol, Transform)` and never asks what an entity *is*. Even blocking is data:
`Collider` carries a `CollisionPolicy`, so solid versus trigger is a field.

**What breaks.** Every query is a full scan. "What is within two cells of the hero" walks all
entities, once per interested entity per tick. A few dozen hides it; a few thousand and the scan
*is* the frame.

### V4 — a uniform-grid spatial hash

`SpatialIndex` buckets entities by `cell_size`, so `within(centre, radius)` touches roughly
`r²/c²` buckets instead of N entities — the demo asserts a radius-1 query scans at most four. A
grid rather than a quadtree, because everything moves every tick.

**What it costs.** Position now exists twice, in `Transform` and in the index, and they stay in
step only because `World.move_to` is the single writer of both. And draw order is spawn order — a
z-index component is the obvious fix, deliberately not built.

## Design patterns

**Flyweight** for tile types, which is the pattern this problem exists to teach. `TileType` holds
only intrinsic state - everything true of *every* grass tile - and the extrinsic state, the
coordinate, is the index into `TileMap`. The demo asserts `tile_at(1,1) is tile_at(3,1)`, identity
rather than equality, because that identity is the whole claim: eighty cells here, six objects; a
million cells in a real map, still six objects. `TileRegistry` is the factory that enforces it, and
its `register` is idempotent so a second registration returns the existing instance rather than
creating a twin.

**Component composition (ECS-lite)** for entities. `Entity` has no subclasses and no behaviour; it
is an id and a `dict[type, Component]`. A crate is a renderable with a solid collider, a guard adds
health and a patrol, a pressure plate is a collider with a different policy. `require` raises
`MissingComponentError` rather than returning `None` so that a system's assumptions fail loudly at
the point of the bug. This is not a full ECS - components are not stored in contiguous arrays and
there is no archetype packing - and the README says so, because claiming ECS performance
characteristics from a dict-of-dicts would be dishonest.

**Strategy** for collision. `CollisionPolicy` answers two questions - do you block, and what happens
when someone shares your cell - and the two implementations are genuinely different behaviours, not
different data: `SolidCollision` refuses, `TriggerCollision` admits and reacts. Adding a one-way
platform, a door that opens for keyholders, or an ice tile that keeps you sliding is a third class.
Crucially the policy lives on the *occupant*, not on the mover, which is what lets the same hero walk
through a plate and bounce off a crate with no branching in `World.move_to`.

**Systems** as pluggable behaviour. `PatrolSystem` and `HazardSystem` both implement one method and
are appended to a list the world iterates each tick. Order is explicit, which matters - hazards
applying before or after movement is a design decision, not an accident - and adding AI, regeneration
or spawning is a new class with no edits.

**Spatial hashing** for queries. `SpatialIndex` keeps two maps: exact cell occupancy for "who is
here", and coarse buckets for "who is near here". The demo prints how many buckets a radius-one query
touched (one) against how many entities exist, which is the point in one line.

## Key decisions and trade-offs

I chose a flyweight tile type with no per-cell object over a `Tile` class per cell. It costs the
ability to store per-cell mutable state - a door's open flag, a scorch mark, an item on the ground -
and my answer to all three is that they are entities, not terrain. If a game genuinely needed dense
per-cell mutable data I would keep the flyweight for the type and add parallel arrays for the mutable
fields, which is what tile engines actually do, rather than inflate every cell to an object.

I chose a uniform grid spatial hash over a quadtree. A quadtree is better for wildly non-uniform
distributions and worse for the thing this workload does constantly - moving every entity every tick,
which forces rebalancing. The grid's insert, remove and move are all O(1) dictionary operations, and
its weakness (a query radius much larger than the cell size touches many buckets) is tunable with
`cell_size`. I would flip to a quadtree or a BVH if entities had sizes rather than being points, or
if the world were sparse over a huge area.

I chose to keep an exact per-cell map *and* the coarse buckets. It is duplicated bookkeeping, and the
alternative is deriving "who is at exactly this cell" by filtering a bucket. I took the duplication
because collision checks happen on every move and must be O(occupants of one cell), while radius
queries happen less often and can afford the bucket scan. The risk is the two structures drifting,
which is why every mutation goes through `insert`/`remove`/`move` and nothing else touches them.

I chose to put the collision policy on the occupant rather than resolving pairs in a table. A pair
table (`solid` versus `ghost`, `player` versus `pickup`) is more expressive and is what a physics
engine uses; it is also O(types squared) to fill in and it centralises knowledge that naturally
belongs to the object. For a tile game the occupant's own policy covers the cases, and the escape
hatch is that `blocks` receives the mover, so a policy that wants to discriminate can.

I chose `MoveResult` as a frozen result object over a bool or an exception. A blocked move is not an
error - it is the single most common outcome in a game loop, happening whenever a player walks into a
wall - so raising would be wrong, and a bool throws away the reason that the UI needs to decide
between a bump sound and a "the door is locked" message.

I chose to have `Entity` own its components in a dict keyed by type rather than by string. It gives
`get(Health)` a real static type through the `TypeVar`, which means a system that asks for the wrong
component is a type error rather than a runtime `None`.

## Concurrency and failure modes

The world is single-threaded by design, and that is the honest answer rather than a limitation to
apologise for: every real engine runs its simulation phase on one thread and parallelises *within* a
system, not across the world. The shared mutable state is large and highly connected - the tile map,
the entity table, two index structures and every component - so a lock around `World` would serialise
everything anyway and a finer-grained scheme would deadlock on the first system that moves an entity
while iterating.

If this had to scale, the shape is well known: split the world into regions, give each region its own
thread with entities owned by exactly one region at a time, and make cross-region movement a handoff
message rather than a shared write. Alternatively keep one thread for mutation and let read-only
systems (rendering, AI sensing) run against an immutable snapshot produced at the end of each tick,
which is double-buffering and is what most engines do.

The failure modes that exist today are ordering and consistency ones. Systems mutate the world while
other systems are yet to run in the same tick, so `HazardSystem` iterating a list that `PatrolSystem`
just changed is a real hazard - which is why both systems materialise their candidate list with
`list(...)` before mutating, and why `despawn` is tolerant of an entity already gone. Iteration order
of systems is deliberate and load-bearing: a guard that patrols into lava dies on the same tick under
the current order and on the next tick under the reverse. The index is the other fragile invariant:
`move_to` updates `Transform` and `SpatialIndex` in the same breath, and any future code path that
sets `Transform.position` directly would leave an entity indexed at a cell it is not standing in -
queries would then return ghosts. Making `Transform.position` read-only from outside `World` is the
obvious hardening, and is the first thing I would do before letting anyone else write a system.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Keeping the spatial index and the entity's transform in step. Any path that
> writes a position without updating the index — a system that nudges `Transform` directly, a
> `despawn` that forgets to remove — leaves a phantom: an entity indexed at a cell it has left, which
> then blocks movement where nothing stands and is invisible where it does. Its sibling is a system
> mutating the entity collection another system is mid-iteration over, which a hazard killing a guard
> triggers on an ordinary tick.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A grid of terrain, entities standing on it, movement that respects walls and map edges, and a tick
  loop that makes something happen.
- Tile types are shared instances with intrinsic data only, not one object allocated per cell.

### Senior — expected
- Entities are an id plus a component bag with behaviour in systems — no `Entity → Character → Enemy`
  hierarchy, because the third request (a destructible crate, a patrolling chest) breaks it totally.
- Proximity queries go through a spatial structure proportional to the area searched, not a scan of
  every entity, and the index stays consistent through spawn, move and despawn because those are the
  only three paths that touch it.
- A blocked move returns a result object naming the reason, not a bool and not an exception —
  bumping a wall is the commonest outcome in a game loop, not an error.
- Terrain passability and entity occupancy are two distinct checks with two distinct reasons, and the
  collision policy sits on the occupant so the mover needs no branching.

### Staff — differentiators
- States plainly that single-threaded is the *correct* answer rather than a limitation — every real
  engine simulates on one thread — and gives the real scaling shape: region ownership with
  cross-region movement as a handoff message, or double-buffering for read-only systems.
- Says system execution order is a design decision with observable consequences (hazard before or
  after movement changes which tick a guard dies on) and makes it explicit rather than incidental.
- Is honest about what this is not: components in a dict-of-dicts do not buy ECS cache behaviour, and
  claiming otherwise is the dishonest part — naming the storage change that would, without changing
  a single interface.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Allocating a `Tile` object per cell. It works at 20x20 and is a hundred megabytes at 1000x1000 for
data that is six distinct values.

Storing walkability in the entity layer, or terrain checks inside the collision policy. Terrain and
occupancy are two different questions with two different failure reasons, and `MoveResult` reports
them separately for a reason.

Building a monster class hierarchy. The third feature request - a destructible crate, a patrolling
chest, a trap that is also an enemy - breaks it, and the refactor is total.

Making components carry behaviour. Once `Health.update()` exists, two components need to coordinate
and the entity becomes a mediator; systems exist precisely so that cross-component logic has a home.

Scanning every entity for a proximity query. It is the definitional performance bug in this problem
and it hides until the entity count grows.

Forgetting to update the spatial index on despawn, or updating position without updating the index.
Both produce phantom entities that block movement at cells where nothing stands.

Returning a bool from `move`. The reason for the failure is the interesting part.

Mutating a collection while a system iterates it - a hazard that kills an entity mid-loop is the
common trigger, and the fix is to snapshot before iterating.

Using Euclidean distance on a grid where diagonal movement costs the same as orthogonal. Chebyshev is
the metric that matches the movement rules; using the wrong one makes "within 2" a strange shape.

## Follow-up questions

1. **How would you add pathfinding?** A* over the grid, with `TileType.move_cost` as the edge weight
   and `walkable` plus solid-entity occupancy as the passability test. The `Vec2` metrics are already
   the admissible heuristics: Manhattan for four-way movement, Chebyshev for eight-way.
2. **How do you support entities larger than one tile?** The transform becomes a position plus a
   footprint, the index has to insert an entity into every cell it covers, and collision checks a
   rectangle rather than a point. That is the change that would push me from a spatial hash toward a
   structure that stores extents.
3. **How would you make this multiplayer-authoritative?** The world lives on the server and clients
   send intents, not positions. Movement becomes a validated command with a sequence number so
   duplicates are idempotent, and clients predict locally and reconcile against the server's tick.
4. **How would you save and load a world?** The map is the ASCII layout plus the registry, and
   entities serialise as a list of component records - which is a direct benefit of components being
   pure data. A component registry keyed by type name is all the deserialiser needs.
5. **How would you add field-of-view or line of sight?** Bresenham from the observer to each cell in
   range, stopping at the first tile whose type blocks sight - which means `TileType` grows an
   `opaque` flag, and note it is a *different* flag from `walkable` (water blocks movement, not
   sight).
6. **How would you handle a hundred thousand entities?** Store components in contiguous arrays keyed
   by entity id so systems iterate linearly with good cache behaviour, which is what a real ECS buys
   and what the dict-of-dicts here does not. The interfaces would not change; the storage would.
7. **How would you let two entities occupy one cell conditionally - a ghost that passes through
   walls?** The policy already receives the mover, so `blocks(mover, occupant)` can consult a
   component on the mover. Terrain would need the same treatment, which argues for terrain
   passability becoming a query on the mover rather than a flag on the tile.
8. **How would you decouple systems from the world object?** Give systems an explicit query interface
   rather than the whole `World`, so a system can declare what it reads and writes. That declaration
   is also what lets a scheduler run non-conflicting systems in parallel.

## Complexity

Let n be the entity count, c the cell count, and k the cell size of the index. `TileMap.tile_at` and
`set_tile` are O(1), and map storage is O(c) references plus O(tile types) objects.
`SpatialIndex.insert`, `remove` and `move` are O(1); `at` is O(occupants of that cell); `within(r)`
is O((2r/k + 1)^2) buckets plus the entities in them, which is proportional to the queried area
rather than to n. `World.move_to` is O(occupants of the target cell) - one bounds check, one tile
lookup, one index probe - so it is O(1) in practice. `with_components` is O(n) and is the one linear
scan left; a component-indexed store would make it O(matching entities), which is the first
optimisation to make if the systems start to dominate. A tick is O(systems x entities they match).
Space is O(c + n).

## Run it

```bash
python3 problems/game-world/solution.py
```

The demo builds an eighty-cell map backed by six shared tile objects, assembles five entities from
components, shows a move refused by a wall, by a crate and by the map edge with a distinct reason for
each, walks the hero onto a pressure plate that fires without blocking, proves the spatial index
follows the entity and that a radius query touches one bucket rather than every entity, runs a patrol
and a hazard system over several ticks until a scout dies in lava and is despawned, kills six hit
points off the hero with a damaging trigger, rejects three invalid spawns, and finally bridges a water
tile at runtime and spawns on it.
