# Game Framework

> Build the engine contract, not the game: a fixed-timestep loop, a scene stack of entities and
> systems, an input dispatcher, and a lifecycle a game subclasses rather than reimplements.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/game-framework)

## Problem


Ten teams are going to ship games on top of this. None of them should write a game loop, and none
of them should be able to get one wrong. Your job is the frame: what happens, in what order,
between the moment the operating system hands you control and the moment you hand back a rendered
image. Everything a specific game cares about - what the entities are, how they behave, what the
screen looks like - has to be a plug-in point.

The heart of it is timing. The naive loop advances the simulation by however long the last frame
took, and it is wrong in ways that only show up later: physics behaves differently at 30 and 144
frames per second, a debugger breakpoint delivers a two-second delta that teleports every entity
through a wall, and two machines running the same inputs diverge, which kills replays and
lockstep multiplayer. The fix is a fixed timestep with an accumulator: wall time goes into a
bucket, the simulation drains it in identical-sized steps, and rendering happens once per frame
with an interpolation factor for whatever is left over. Then the physics is a pure function of
step count, and the frame rate is free to vary.

The second half is structure. Game state wants to be data - a bag of components per entity - and
behaviour wants to be code that sweeps over everything matching a component signature. That is the
entity-component-system shape, and its value here is not cache locality (this is Python) but the
fact that adding a behaviour is adding a `System`, with no base class to modify and no god object
to thread it through. Scenes stack so a pause menu can suspend a level without destroying it, and
input arrives as commands resolved through a binding table so that rebinding a key is
configuration rather than code.

This is deliberately not a game. There is no tile map, no pathfinding, no combat - the deliverable
is the contract that a game plugs into, and the demo's "game" exists only to prove the contract
holds.

## Requirements


### Functional

1. A `Game` subclass supplies content and behaviour through lifecycle hooks; it never writes a
   loop, and the frame order is fixed by the framework.
2. The loop drives simulation in fixed-size steps from an accumulator, and presents once per
   frame with an interpolation alpha for the leftover time.
3. A single long frame is clamped, and the discarded time is reported rather than silently
   swallowed.
4. Entities are identity plus a typed component bag; components carry data and no behaviour.
5. Systems declare an order and sweep entities matching a component signature; a system may spawn
   or destroy entities while running.
6. Scenes stack: only the top scene updates, all scenes present, and a scene can be paused
   independently of the loop.
7. Input is queued from the device, drained exactly once per frame before simulation, and
   resolved through key to action to command, so rebinding is data.
8. Presentation is an interface with a headless implementation, so a game can run with no display
   at full speed in tests.
9. The clock is injectable, so a whole run is reproducible without sleeping.

### Non-functional

Determinism is the top requirement: the same starting state plus the same input sequence plus the
same number of steps must give bit-identical results, regardless of how the frames were paced.
Frame time is bounded - one slow frame must not cascade into a death spiral of catch-up updates.
The loop is single-threaded by construction; systems mutate scene state with no locking, which is
correct precisely because there is exactly one thread. Rendering must never be able to influence
simulation, which is why `present` receives a read-only view and a float.

### Out of scope

Everything a specific game owns: tile maps, collision broad-phase, pathfinding, AI, audio, asset
loading and streaming, networking and rollback, save games, and the platform layer that turns real
keyboard events into the strings the dispatcher consumes. Also out of scope: render interpolation
itself - the framework computes and passes alpha, and it is the presenter's job to use it.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The caller here is a game team subclassing `Game`. They never write a loop; what they get in
exchange is a set of promises about when their code runs.

### `run(frames) -> None`
The frame order is fixed by the framework and a subclass cannot reorder it: **drain input, run
however many whole fixed steps this frame owes, present once.**
- **Guarantees `on_update` is called once per fixed step, not once per frame.** A fast frame calls
  it zero times; a slow frame calls it several. This is the contract most engines get wrong in
  their own documentation, and a game written assuming per-frame will drift.
- **Guarantees determinism.** The same starting state, the same input sequence and the same total
  elapsed time produce **bit-identical** results no matter how the frames were paced. Six wildly
  uneven frames and twenty-four even ones covering the same span end with the entities in the same
  positions to the last digit.
- **Guarantees a bounded frame.** One long stall is clamped, and the excess time is **discarded,
  not queued** — the world runs in slow motion for a moment rather than spiralling into a hundred
  catch-up updates that make the next frame later still. The loss is observable on the loop's
  `dropped_ns`, never silent.
- The first frame establishes the time origin and therefore owes **zero** steps. Twenty-four frames
  at one step each run twenty-three updates. Do not write an assertion that assumes otherwise.
- **Guarantees `on_start` runs exactly once before the first frame and `on_stop` exactly once after
  the last**, including when the run ends early — *provided nothing raised*. An exception from a
  system or a hook propagates out of `run` and `on_stop` does **not** run. There is no error
  isolation on the simulation path.

### `stop() -> None`
- **Not immediate.** The current frame completes: its remaining fixed updates run and its frame is
  presented. The loop exits at the top of the next one. A quit command pressed on frame 1 ends the
  run after frame 1, not partway through it.
- Idempotent; calling it outside a run is harmless.

### `scene.spawn(name, *components) -> Entity` / `destroy(entity_id)` / `query(*kinds)`
- **Guarantees `query` is safe to mutate under.** A system may spawn or destroy entities during its
  own sweep. The iteration is over a snapshot taken when `query` was called, with the consequence
  worth stating plainly: **a system can observe an entity that an earlier system destroyed in the
  same step.** Destruction is immediate in the data and deferred in effect, which is the standard
  ECS answer and not an accident.
- `destroy` on an unknown id is a no-op, not an error.
- **Caller must** keep components data-only. A component with behaviour breaks the one property
  that makes adding a behaviour cost one `System` and no edits anywhere else.

### `scenes.push(scene)` / `pop()` / `current` / `visible()`
- **Guarantees only the top scene updates, while every scene presents.** That is what makes a pause
  menu suspend a level without destroying it, and a translucent overlay draw over a frozen world.
- `scene.paused` is independent of the loop: a paused scene stops updating and **keeps being
  presented**. Pausing is not stopping.
- **Caller must** not empty the stack while running. `current` becomes `None` and nothing enforces
  the invariant.

### `input.bind(key, action)` / `on(action, command)` / `queue(*keys)`
- **Guarantees input is drained exactly once per frame, before any simulation.** A frame's input is
  therefore atomic: a key pressed and released within one frame is still seen, and no system ever
  observes input changing halfway through a step.
- **Guarantees rebinding is data.** A key resolves to an action and an action to a command, so
  changing a key touches no game code — and the same indirection is what lets a replay record the
  action stream rather than the key stream, and lets an AI feed commands directly.
- An unbound key is **recorded, not raised**: it lands on `unbound` and the frame continues.
- `queue` is the one method a platform layer may call from another thread; everything else is
  single-threaded by construction.

### Implementing a `Presenter`
`present(scenes, alpha, frame)` is called exactly once per frame, after simulation.
- `alpha` is the fraction of a step left unconsumed — how far to interpolate between the last two
  simulated states. The framework computes it and hands it over; using it is the presenter's job.
- **Caller must not mutate anything reachable from `scenes`.** Rendering influencing simulation
  destroys the determinism guarantee above. The sequence is a snapshot; the scenes inside it are
  live objects, and nothing enforces this.

### Read-only views
`loop.updates`, `loop.dropped_ns`, `loop.alpha`, `loop.step_seconds`, `game.frame`,
`game.running`, `input.unbound`. All are live counters on a running simulation — read them between
frames, not from inside a system.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
