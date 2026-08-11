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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Component` | Marker base; components are data only |
| `Transform` | Position |
| `Velocity` | Per-second delta applied by `MovementSystem` |
| `Bounds` | Axis-aligned limits used by `BounceSystem` |
| `Health` | Hit points and an optional decay rate |
| `Entity` | Id, name, and a component bag keyed by type |
| `System` | Abstract behaviour sweep with an explicit `order` |
| `MovementSystem` | Integrates velocity into position |
| `BounceSystem` | Reflects entities that left their bounds |
| `DecaySystem` | Drains health and destroys dead entities mid-frame |
| `Scene` | Entities plus systems plus a paused flag; owns spawn, destroy and query |
| `SceneStack` | Push/pop scenes; top updates, all present |
| `Command` | Abstract player intent |
| `ImpulseCommand` | Adds to a named entity's velocity |
| `TogglePauseCommand` | Flips the current scene's paused flag |
| `QuitCommand` | Ends the loop |
| `InputDispatcher` | Queues raw keys, maps key to action to command, drains once per frame |
| `Presenter` | Abstract frame sink |
| `HeadlessPresenter` | Counts frames; used by tests and servers |
| `TextPresenter` | Prints entity positions and the interpolation alpha |
| `FixedStepLoop` | Integer-nanosecond accumulator, frame clamp, alpha |
| `Game` | Template Method: fixes the frame order, exposes `on_start`/`on_update`/`on_stop` |
| `ScriptedClock` | Replays a list of frame durations for deterministic demos |
| `BounceGame` | The demo game: a ball, a decaying pickup, three bindings |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — one loop, real elapsed time

`while running:` take `dt` from the clock, call `world.update(dt)`, draw. A `Ball` object moves and
bounces itself. Everyone writes this, and on a machine holding 60 fps it looks perfect.

**What breaks.** Frame pacing becomes physics. The ball travels at 30 units/s inside
`Bounds(0, 10)`; a frame that runs long by nine ticks advances it 4.2 units in one jump, straight
through the wall, and it reflects from a position it never occupied. Two machines given identical
input produce different worlds, so replays and netplay are impossible.

### V2 — accumulate time, step at a fixed rate

`FixedStepLoop` banks elapsed time and pays it out in whole 1/64 s steps, keeping the remainder as
`alpha`. Six wildly uneven frames now put the ball exactly where twenty-four steady ones did. The
accumulator is integer nanoseconds, because float accumulation is where replays desync, and a frame
over `max_frame_seconds` is clamped: a 3-second stall runs 16 updates and drops 2.75 s rather than
queueing 192 catch-up steps into a spiral.

**What breaks.** The loop is right and its body is a monolith. Bounce logic must run *after*
movement or it clamps against last frame's position, and a single `update()` gives you nowhere to
state that. Adding a decaying power-up edits the same method; pausing sprinkles `if paused`.

### V3 — entities, components, ordered systems

An `Entity` is an id plus a bag of components; behaviour lives in `System`s selected by signature
and sorted by `order` — `MovementSystem` at 10, `BounceSystem` at 20, `DecaySystem` at 30. `Scene`
owns both, and `SceneStack` lets a pause menu suspend a level without destroying it.

**What breaks.** Input is still `if key == "w"`. Rebinding to the arrow keys edits game code, and a
device event arriving mid-tick mutates entities halfway through a system pass.

### V4 — intents, not keys; and a fixed frame

`InputDispatcher` maps key → action → `Command`, drained once per frame before any update, so
`bind("up", "nudge")` is config. `Game.run` fixes the order and subclasses only fill hooks;
`Presenter` makes headless a first-class target.

**What it costs.** Two lookups per keypress, and a frame shape nobody can override — anything
wanting to render mid-tick has no seat. `alpha` is handed out but nothing here interpolates; the
renderer must, and this deliberately stops at supplying the number.

## Design patterns

**Template Method** is `Game.run`. The sequence - drain input, run N fixed updates, present once -
is written once in the base class and cannot be reordered by a subclass, which is the entire point:
a framework's value is the mistakes it makes impossible. Subclasses fill `on_start`, `on_update`
and `on_stop`, and `on_start` is where scenes get pushed and bindings registered. Note that
`on_update` is called per fixed step, not per frame, which is the contract most engines get wrong
in their documentation.

**Strategy** appears twice. `System` is the behaviour strategy - `MovementSystem`, `BounceSystem`
and `DecaySystem` are unrelated to each other and compose only through the ordered list on the
scene. `Presenter` is the output strategy: `HeadlessPresenter` and `TextPresenter` prove that the
loop does not care whether anything is drawn, which is what makes headless testing free rather than
a special mode.

**Command** is the input path. `ImpulseCommand`, `TogglePauseCommand` and `QuitCommand` capture the
intent without capturing the key that triggered it, so the binding table is pure data. This is what
makes rebinding, replay (record the action stream, not the key stream) and AI-driven input (feed
commands directly, bypassing the dispatcher) all the same mechanism.

**Composite** in a shallow form is `SceneStack`, which treats a list of scenes as one updatable and
presentable unit while giving the top scene special status. The stack, rather than a single current
scene, is what makes pause menus and modal overlays possible without the level knowing they exist.

**Registry** describes `Entity`'s component bag and the dispatcher's binding table: type-keyed and
name-keyed lookups that let new kinds be added without touching the lookup code.

## Key decisions and trade-offs

I chose a fixed timestep with an accumulator over a variable timestep. Variable is one line shorter
and it makes the simulation non-reproducible forever: physics integrates differently at different
frame rates, so a jump height becomes machine-dependent, and no replay or lockstep netcode can be
built on it later. The cost is real - the loop can run zero updates in a fast frame and several in a
slow one, so rendering must interpolate or it will judder, and `on_update` firing a variable number
of times per frame surprises people. I would only use variable timestep for something with no
physics at all, like a menu-driven app.

I chose integer nanoseconds for the accumulator rather than floating-point seconds. Float
accumulation drifts: adding 1/60 repeatedly does not give the exact number of steps you expect, and
the error is machine and order dependent, which is precisely the desync that ruins replays.
Integers make `divmod` exact, and the demo relies on this - a run of six wildly uneven frames
produces bit-identical positions to a run of twenty-four even ones. The trade-off is a conversion at
the clock boundary and slightly noisier code; it is worth it, and it is the kind of detail that
separates a design that works from one that works on your laptop.

I chose to clamp long frames and count the dropped time rather than let the accumulator absorb it.
Absorbing it produces the spiral of death: a two-second stall queues 128 updates, running them takes
longer than a frame, which queues more. Clamping means the simulation loses time - the game world
runs slower than the wall clock during a stall, which is visible as slow motion - and I think that
is strictly better than a hang. Exposing `dropped_ns` matters because silent time loss is
undebuggable. A fancier engine would also cap the number of catch-up steps and adaptively lengthen
the step, and would surface the drop as a telemetry event.

I chose components as a type-keyed dict rather than archetype arrays or bitmask signatures. A real
ECS stores components in contiguous arrays per archetype so a system sweeps memory linearly; that is
the entire performance argument for ECS, and it is meaningless in Python where every object is a
pointer anyway. The dict gives the same composition benefits - `Entity` has no subclasses and
behaviour is added by adding systems - with code you can read. If this were C++ I would flip
immediately, and the interface (`query`, `has`, `get`) is deliberately the one an archetype store
could implement unchanged.

I chose to have `query` iterate a snapshot rather than the live dictionary. Systems legitimately
spawn and destroy - `DecaySystem` reaps entities during its own sweep - and iterating a mutating
dict raises. Snapshotting costs an allocation per system per step and means a system observes an
entity that was destroyed earlier in the same step, which is the standard ECS answer: destruction is
deferred in effect even when it is immediate in the data. The alternative, a deferred command buffer
applied at end of frame, is more correct and more machinery.

## Concurrency and failure modes

There are no locks here and that is a decision, not an oversight. Simulation, input drain and
presentation all run on one thread, and every system mutates scene state freely. Introducing a
second thread that touches entities means either locking every component access - which destroys
the performance argument for ECS - or partitioning systems by the components they read and write and
running non-overlapping sets in parallel, which is what real parallel ECS schedulers do and which
requires declaring those sets up front. The seam for that exists: `System.order` would become a
read/write signature and the scene would build a dependency graph.

Input is queued from whatever thread the platform delivers it on and drained once per frame. That
boundary is the only place a real implementation needs synchronisation, and a lock-free queue is the
standard answer. Draining before simulation rather than during is what makes a frame's input
atomic - a key pressed and released within one frame is still seen, and no system observes input
changing halfway through a step.

The failure modes worth naming: a system that throws propagates out of `run` and the game dies,
with no `on_stop`; wrapping the update in a try block and pushing an error scene is the shippable
behaviour. A clock that moves backwards - which happens with `time.time` across an NTP correction -
produces a negative frame delta and a negative accumulator, which is why `time.monotonic` is the
default and why an assertion on non-negative deltas belongs in production code. And a scene that
pushes itself, or a command that pops the last scene, leaves `current` as `None`; every consumer
here checks, but the invariant "the stack is never empty while running" would be better enforced by
the stack itself.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A three-second stall — a breakpoint, a GC pause, a window drag. Handing that
> delta straight to the simulation teleports every entity through a wall; letting the accumulator
> absorb it queues 192 catch-up updates that take longer than a frame and queue more, which is the
> spiral of death. The clamp has to discard time *and* say how much it discarded. The quieter
> version of the same bug is a floating-point accumulator: adding 1/60 repeatedly does not yield
> the step count you expect, the error is machine-dependent, and the replay that desyncs is the
> only symptom you ever see.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A loop runs, entities move, and a game subclass supplies content without rewriting the loop.
- Entities are identity plus components rather than a `Player`/`Enemy`/`Bullet` inheritance tree, and input is a bound action rather than a key compared inside a system.

### Senior — expected
- Simulation advances in fixed steps drained from an accumulator, and presentation happens once per frame with the leftover fraction handed to the renderer.
- The frame order is fixed by the base class — input before simulation, present after — so a subclass cannot get it wrong.
- A system may spawn and destroy while sweeping, and the query survives it.
- Scenes stack rather than replace, so pausing suspends a level instead of tearing it down, and a paused scene still renders.

### Staff — differentiators
- Argues integer time over float accumulation on the grounds of reproducibility, not tidiness, and can name the symptom (a replay that desyncs only on someone else's machine).
- Treats the clamp as a deliberate loss of simulated time — slow motion, not a hang — and insists the dropped amount be reported because silent time loss is undebuggable.
- Says what a second thread would actually cost: either locking every component access, which throws away the reason to use ECS at all, or declaring each system's read/write component sets so a scheduler can run non-overlapping ones in parallel.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Using the frame delta as the simulation delta. It is the default in every tutorial and it makes
determinism impossible. If someone says "I multiply by dt so it is frame-rate independent," ask
what happens at 5 fps: the answer is entities passing through walls.

Rendering inside the update loop, so a frame that owes three updates draws three times. Present
exactly once per frame, after the updates, with alpha.

Forgetting the clamp. It is two lines and it is the difference between a hitch and a hang.

Putting behaviour on components. The moment `Velocity` has an `update` method, systems lose their
reason to exist and you are back to an inheritance hierarchy with a different vocabulary.

Iterating the live entity collection while a system destroys entities. It either raises or silently
skips, and the skip is the bug you find three months later.

Binding keys directly to behaviour. `if key == "w": player.jump()` works until someone wants to
rebind, or replay, or let an AI drive the same character, and each of those is a rewrite.

Making the scene stack a single current scene. Then pausing means destroying and recreating the
level, and the pause menu has to know how to serialise everything.

Letting the presenter mutate scene state. It looks harmless - "I'll just cache the sprite on the
entity" - and it makes headless runs behave differently from rendered ones, which is the worst class
of bug to chase.

## Follow-up questions

1. **How would you add replay?** Record the action stream from `InputDispatcher.drain` with the
   frame number it fired on, then replay it against the same seed. It works only because the
   simulation is deterministic and input is drained at a fixed point - which is the payoff for both
   earlier decisions.
2. **How would you parallelise systems?** Give each system a declared read set and write set of
   component types, build a dependency graph, and run independent systems concurrently within a
   step. Anything that spawns or destroys must go through a deferred command buffer applied between
   stages.
3. **How does render interpolation actually work?** Keep the previous and current `Transform` and
   have the presenter draw `prev + (curr - prev) * alpha`. That requires the framework to
   double-buffer transforms, which is the natural next change to `MovementSystem`.
4. **What if a system needs to run at a different rate - AI at 10 Hz, physics at 120 Hz?** Give
   systems an interval and a per-system accumulator, or run multiple loops with different steps and
   a shared scene. The first is simpler; the second is what engines with a separate physics thread
   do.
5. **How would you handle a scene transition with a fade?** Push a transition scene that renders
   over the level and owns its own timer, popping itself and pushing the next level when done. The
   stack already supports it; the missing piece is a per-scene "renders below me" flag.
6. **How do you test a game built on this?** Headless presenter, scripted clock, scripted input:
   run N steps and assert on component values. The demo is that test. Property tests over random
   frame pacing asserting identical end state are the strongest determinism check available.
7. **How would you add lockstep multiplayer?** Every client runs the identical fixed-step
   simulation and exchanges only action streams, delayed by a fixed input lag. This is why
   determinism was requirement one; retrofitting it is a rewrite.
8. **Where does this design break down at scale?** The `query` linear scan over all entities per
   system per step is O(entities * systems). At tens of thousands of entities you need component
   indices - a set of entity ids per component type, intersected - or full archetype storage.

## Complexity

`FixedStepLoop.begin_frame` is O(1): one clock read, one clamp, one `divmod`. The number of updates
per frame is bounded by `max_frame_seconds / step_seconds`, which is 16 with the demo's settings, so
worst-case frame cost is bounded rather than unbounded.

A step costs O(systems * entities) because each system scans the scene for matching signatures, plus
O(entities) for the snapshot tuple `query` builds. With a component index this becomes O(systems *
matching entities). Presentation is O(entities) for the text presenter and O(1) for the headless
one. Input drain is O(queued keys) with O(1) dictionary lookups per key.

Space is O(entities * components) for the scene, O(scenes) for the stack, O(queued keys) for the
input buffer, and O(1) for the loop itself - the accumulator is two integers.

## Run it

```bash
python3 problems/game-framework/solution.py
```

The demo runs the same bouncing-ball game twice: once with twenty-four evenly paced frames and once
with six wildly uneven ones totalling the same elapsed time, and asserts the ball ends at exactly
the same coordinates after exactly the same number of fixed updates. It then shows a system reaping
an entity mid-sweep, keys resolving through actions to commands and being rebound, a paused scene
that still renders ten frames, a three-second stall clamped to sixteen updates with the dropped time
reported, and a quit command ending a fifty-frame run after one frame with `on_stop` still called.
