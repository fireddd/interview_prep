# Extensions — Game World

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **`SpatialIndex` is a cache**
— the fact is `Transform.position`, and `World.move_to` is the only thing that keeps the cache
equal to it. And **behaviour lives in systems, which run in list order**, so "what does this
entity see" always has a hidden second half: *when*.

## Extension 1 — Pathfinding, and a collider that reads the mover *(SDE-1)*

**Ask.** Give entities somewhere to be. Add a `Goal` component and a `SeekSystem` that walks it
there one cell per tick, routing around walls and around other entities. Then add a `Faction`
component and a `FactionCollision` policy: you block strangers and let your own side through.

**Requirements.**
1. Every step goes through `World.move_to`. No system writes a `Transform`.
2. The route respects the *mover's* view of what is passable — a blue seeker walks through blue
   allies, a factionless crate is solid to everyone.
3. An unreachable goal is reported once per tick and does not move anything.
4. Zero changes to `solution.py`: two components, one system, one policy, one helper class.

**Contract delta.** None. Both seams — `Component` + `System`, and `CollisionPolicy` — already
exist and are used as documented. A world with no `Goal` and no `Faction` behaves identically.
Two conventions are new and local: `SeekSystem` steps in cardinals only, and it re-plans from
scratch every tick rather than caching a route.

**Why this tier.** This is the seam working as advertised, and the point of doing it is what you
notice on the way. `CollisionPolicy.blocks(mover, occupant)` takes two arguments and
`SolidCollision` ignores one of them — the signature was already shaped for a decision the core
never needed to make, and `FactionCollision` is what it was shaped *for*. The pathfinder is the
other half: it is composed over the public surface (`entities_at`, `map.tile_at`) rather than
reaching into the index, so it sees exactly what a move would see, and a route it plans is a route
`move_to` will accept. The result is a system that can never desynchronise the index, because it
never touches it — which is precisely the property extension 3 takes away.

Solution: [`extension_1_seek_and_factions.py`](extension_1_seek_and_factions.py)

## Extension 2 — Line of sight, memory, and a query that knows it is stale *(Senior)*

**Ask.** Entities should be able to see. Add line of sight over the tile map and over occluding
entities, an area query that finds what an observer can see, and a `Memory` component holding
last-known sightings. Keep all of it consistent with the spatial index while entities move.

**Requirements.**
1. Blocking movement and blocking sight are different properties: water is impassable and
   transparent, and which tiles are opaque is injected, not hardcoded.
2. Line of sight is symmetric. If A can see B, B can see A.
3. The area query narrows with the index *first* and only then pays for line tests.
4. A despawned entity must leave the index and stay in memory — without keeping itself alive.
5. A cached query that outlives a change to what it depends on must refuse to answer.

**Contract delta.** Nothing in `solution.py` changes; a world with no `Vision` behaves as before.
Three obligations land on the client. `VisionSystem`'s slot in `World.systems` is part of the
answer it produces, and `Sighting.tick` records which slot was chosen. `Memory` stores values —
name, position, tick — never `Entity` references. And a `SightQuery` is valid only while its
occluders are where they were; reuse across a mutation raises `StaleViewError`.

**Why this tier.** Memory is the first state in this problem that is *allowed to be wrong*. Every
existing invariant is "the index equals the transforms"; a sighting is "this is where I last saw
it", which is deliberately not that, and mixing the two up is how a phantom enemy ends up on a
minimap forever. Holding an `Entity` in `Memory` would make it worse than wrong — it would make
memory a resurrection mechanism, keeping despawned objects reachable from live state.

The sharp edge is the cache. Line-of-sight results are worth caching within a tick and are
invalidated by movement — but not by *all* movement. The stamp covers opaque entities and the
count of opaque tiles, and nothing else, because that is the actual dependency: two entities
swapping open ground cannot change any line. Guarding on the dependency rather than on "the world
changed" is the difference between a cache and a cache that is never valid. And the ordering demo
is the reason extension 3 exists: run `VisionSystem` before the patrol and the watcher records the
guard at `(7,1)`; run it after and the guard has stepped behind a wall and is recorded *nowhere*.
Same world, same tick, same code — a list order decided whether an enemy was ever seen.

Solution: [`extension_2_line_of_sight.py`](extension_2_line_of_sight.py)

## Extension 3 — When is a spatial query true? *(Staff)*

**Ask.** Decide, executably, whether a query reflects the world at tick start or right now — and
what a system that mutates during iteration is allowed to observe. Then make the README's phantom
blocker a detectable defect instead of a mystery.

**Requirements.**
1. Reproduce the drift and show it is wrong in both directions at once.
2. Detect it, name it, repair it, and be honest about what repair cannot undo.
3. Give a query a declared `as_of`, and make a question it cannot honestly answer raise.
4. Make a stale plan refusable but never corrupting.

**The tension.** The index cannot be both authoritative and cheap. It is authoritative only if
every read validates it, which costs a full sweep per query and deletes the reason it exists —
`SpatialIndex` is there so a radius query touches four buckets instead of every entity. It is
cheap only if reads trust it, and then one line of client code, `transform.position = target`,
makes `entities_at` lie twice: a phantom at the old cell refuses a legal move, and the real cell
reports empty, so a solid entity walks straight into an occupied square. `move_to` returns
`moved=True`. Nothing raises. The invariant the whole collision system rests on is gone, and the
first symptom will surface somewhere else entirely.

There is a second, quieter half. Even a perfectly consistent index does not fix extension 2's
ordering problem, because "consistent" does not say *when*. A query answered right now is correct
and irreproducible — its answer is the system list order. A query answered as of tick start is
reproducible and stale, and acting on stale data is how two entities plan into the same empty
cell.

Three answers exist to the first half. Make `Transform` immutable or private: correct, and it
breaks every client that reads `.position`, including the renderer, the hazard system, and both
earlier extensions. Drop the index and scan: authoritative and O(n) per query, which is the
performance claim in the class docstring thrown away. Or keep the cache and *check it at declared
boundaries* — `audit_index` at the end of each phase, O(cells + entities) once per tick instead of
per query. That is the one that scales, and the reason is worth saying plainly: the first two
options try to make the bug impossible and pay for it in the contract; the third accepts that a
mutable field on a public dataclass will eventually be written, and makes the write *loud*.
`RogueTeleportSystem` fails at tick 1 with the entity, both drifted cells, and the phase named.

For the second half the answer is a split, not a winner. `LiveView` and `SnapshotView` both
implement `WorldView`, and a system names the one it wants. `TickMode.IMMEDIATE` is the status quo
— `PatrolSystem` already works this way — and it gets a `LiveView`, because handing a snapshot to
code that mutates as it iterates would be a lie about the world it is changing. `TickMode.STAGED`
gives every planner the same `SnapshotView` and applies intents afterwards; planning becomes
order-independent, and the price is that a planner cannot see its own phase's effects. The demo
runs both modes in both orders: `IMMEDIATE` yields two different chaser positions, `STAGED` yields
one.

The rule that makes staleness safe is the last piece: **reads may be stale, writes may not.**
Intents are applied through `World.move_to` in entity-id order, so the *live* index arbitrates.
Two entities planning into the same cell from the same snapshot do not both get it — the loser
gets a `MoveResult` with `BlockReason.ENTITY` and stays where it was. An entity despawned by an
earlier intent's trigger has its own intent dropped rather than applied to a corpse. Staleness
degrades a plan; it never degrades an invariant.

One thing the audit deliberately does not claim: `repair_index` restores the cache, not the world.
After the phantom let two solid entities into one cell, repairing leaves them both there, correctly
indexed and still illegal. A cache audit can only tell you the cache is now true — the damage the
lie authorised while it stood is not its to undo, and pretending otherwise would be the more
dangerous API.

Solution: [`extension_3_tick_views.py`](extension_3_tick_views.py)
