# Extensions — Game Framework

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Time is integer
nanoseconds and the simulation advances in whole steps** — the loop hands `System.update` the
same `dt` forever, and any float the framework touches is a consequence of that step count, not
a cause of it. And **the frame is not the tick** — a frame may owe zero updates or sixteen, so
anything that thinks in frames is thinking about the machine, not about the game.

## Extension 1 — A spawner system and a stats presenter *(SDE-1)*

**Ask.** Add a turret: an entity that emits a bullet every N fixed updates, up to a budget. Then
add a `Presenter` that draws nothing and instead records one structured sample per frame —
entity count, alpha, scene stack — so a test can assert on what was presented without a screen.

**Requirements.**
1. `Spawner` is a `Component` (data only) and `SpawnSystem` is a `System` (behaviour only). The
   split is the framework's, not a suggestion.
2. `SpawnSystem.order` must place it before `MovementSystem` so a bullet born on step *k* is
   integrated on step *k*, not step *k+1*.
3. The spawn schedule counts **steps**, not seconds. A `seconds_left -= dt` timer would drift
   against the loop's integer accumulator and make the spawn step depend on frame pacing.
4. Neither class costs the core file anything: no new hook, no change to `Scene` or `Game`.

**Contract delta.** None. `Component`, `System.update(scene, dt)` and
`Presenter.present(scenes, alpha, frame)` are unchanged, `Scene(name, *systems)` already sorts by
`order`, and `Game(presenter, loop)` already accepts any `Presenter`. Purely additive.

**Why this tier.** This is the seam working exactly as advertised — "adding behaviour is one
`System` and touches no entity" — and the point of doing it is what you notice on the way.
Spawning *while* a query is running is safe only because `Scene.query` iterates a snapshot; that
line in the core docstring is the whole reason `SpawnSystem` is three lines instead of a deferred
command buffer. And the demo runs the same game twice, once on steady frames and once on frames
of 1/7/3/11/5/6 steps, and gets a byte-identical spawn schedule — which is the fixed timestep's
promise, and also the setup for extension 2 breaking it on purpose.

Solution: [`extension_1_spawner.py`](extension_1_spawner.py)

## Extension 2 — Pause, resume, and time scaling *(Senior)*

**Ask.** Add slow motion, fast forward, a global pause, and single-step frame advance — without
any system noticing. A spring tuned for 1/64 s must behave identically at quarter speed.

**Requirements.**
1. `System.update` receives exactly `step_seconds` at every scale. Slow motion changes *how many*
   steps a frame owes, never *how long* a step is.
2. Pause discards time; it never accrues a debt that gets repaid as a burst of catch-up updates
   on resume.
3. A scale change is not retroactive — time already banked keeps the rate it was banked at.
4. Scaling arithmetic stays exact. A rational scale over integer nanoseconds, for the same reason
   the loop refuses a float accumulator.

**Contract delta.** `FixedStepLoop`'s clock is now permitted to run slow, fast, or not at all, so
`loop.updates * step_seconds` is elapsed *simulated* time and no longer elapsed wall time — it
always was, and now the two visibly differ. The consequence, and it is deliberate:
**`max_frame_seconds` clamps simulated frame time.** At 1/16 speed the README's 3-second stall
becomes 0.1875 s of simulation and is not clamped at all; at 4x a 0.1-second hiccup becomes 0.4 s
and *is*. Pause is the second lever next to `Scene.paused`, one level lower: the scene flag
freezes the world while the loop keeps burning steps, the time flag stops the steps.

**Why this tier.** Time scaling is where naive implementations reach for `dt * 0.25` — and that
one multiplication silently revokes the framework's central guarantee, because every system that
counted steps, tuned a constant, or sized a collision sweep to one step is now wrong, and wrong
in a way that only shows up as jitter. Putting the scale in the *clock* instead of the *step*
keeps the fixed timestep intact and pushes the whole question up into the accumulator, which was
already built to answer it. `FixedStepAuditSystem` exists to assert the point directly: at
quarter speed it sees 8 updates and the set of distinct `dt` values it was handed is `{1/64}`.

The interesting fallout is the stall clamp. Once time is scaled, "0.25 seconds" has two possible
meanings and the code has to pick one. Clamping real frame time would make slow motion useless —
the clamp would fire on frames the simulation barely noticed. Clamping simulated time means the
spiral-of-death budget is denominated in the units the simulation actually spends, which is the
only reading under which the number stays meaningful at every scale.

The other fallout is smaller and worth flagging: `Game.run` seals the frame, so a client has no
per-frame hook — `on_update` is per fixed step. Scheduling a key press for frame 17 therefore goes
through a `Presenter` decorator, because `present` is the only thing called exactly once per
frame that a client owns.

Solution: [`extension_2_timescale.py`](extension_2_timescale.py)

## Extension 3 — Deterministic replay: what is reproducible, and what is not *(Staff)*

**Ask.** Record a session and play it back. State, precisely and executably, what the framework
guarantees a replay reproduces — and what it explicitly refuses to.

**Requirements.**
1. Record a run over hostile conditions: jittery frames, a 3-second stall, an unbound key.
2. Replay it on a completely different frame pacing and reproduce the simulation exactly.
3. Make a desync detectable in one comparison, not by eyeballing positions.
4. Name the non-guarantees, and show at least one plausible design that violates them.

**The tension.** "The replay must reproduce the run exactly" is not one requirement, it is three,
and they disagree about what "the run" *is*.

Record actions against **frames** and you have recorded the machine. The recording session's
frame 5 owed 16 updates because the process stalled for three seconds; the replay's frame 5 owes
one. Same action, same frame number, different step — the ball is 1.1875 units away by the end.
`FrameTapePlayer` is in the file for exactly this, and the demo asserts the divergence rather
than describing it.

Record against **simulated seconds** and you have recorded a number the simulation never uses.
Replaying 0.46875 s as one large update instead of thirty small ones is a different computation,
not a rounding difference: it skips every reflection the ball performed in between. Float
accumulation is usually blamed here, and it is a real hazard, but the direction of the hazard is
grouping, not precision — `x += v*dt` thirty times in the same order gives the same bits every
time, and gives different bits when the grouping changes.

And the stall clamp means **wall time is not conserved at all**. 2.75 seconds of the recording
session did not happen as far as the simulation is concerned. A replay that tried to honour it
would have to reproduce a stall.

So the tape is denominated in **fixed steps**: each action is stamped with `loop.updates` at the
moment it fired, which is the only clock a system can observe. That resolves all three at once.
Frame pacing drops out because frames are not on the tape. Grouping drops out because steps are
whole and uniform. The clamp drops out for free — dropped time produced no steps, so there is
nothing on the tape to reproduce, and the recording's 30 steps replay as 30 steps over 31 uniform
frames instead of 10 jittery ones.

That fixes the guarantee's shape, and the shape is: **replay reproduces simulation state, not
timing.** Guaranteed identical — the closing state checksum, every position, bounce count, and
the order entities were reaped in. Explicitly not guaranteed — frame count (10 vs 31), `alpha`,
`dropped_ns` (2.75 s vs 0), `InputDispatcher.unbound` (the recording swallowed a `q`; the replay
never sees raw keys at all), and the frame any given action lands on. Those are properties of the
machine. Promising them would mean promising to reproduce a stall, which is absurd, and the
absurdity is the tell that they were never part of the contract.

One clause is new work for everybody else, and it is the honest cost of the guarantee: **a System
must be order-deterministic given the scene's entity order.** `Scene._entities` is insertion
ordered over monotonically increasing ids, so `query` is stable and the framework can hold up its
end — but a system that iterates a `set`, or resolves pairs without an explicit sort key, breaks
replay from inside and no amount of care in the tape can detect it. `ShoveSystem` takes its `key`
as a constructor argument so the dependence is a decision rather than an accident; the demo runs
the same three entities sorted by id and by name and gets two different worlds, `(1.0, 3.0, 5.0)`
and `(6.0, 2.0, 4.0)`.

Two smaller things fall out. `Game.input` becomes a replaceable collaborator — `run` calls
`self.input.drain(self)` and nothing else touches it, which was incidental and is now
load-bearing; the recorder and player are proxies that mirror the binding tables as the game
registers them, so neither reaches past `InputDispatcher`'s public surface. And `TapePlayer.queue`
raises: a tape is a closed world, and live input during playback is the bug it looks like.

Determinism here means same interpreter, same build. Cross-platform bit-identical floats are not
on offer, which is why `checksum` exists — the framework's answer to "did we desync" is a digest
you can compare at any step, not a promise you have to trust.

Solution: [`extension_3_replay.py`](extension_3_replay.py)
