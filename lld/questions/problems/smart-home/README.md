# Smart Home Controller

> Devices that declare what they can do, scenes that are all-or-nothing, and automations that
> cannot chase their own tail.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/smart-home)

## Problem

You are building the hub that sits in the middle of a house full of devices from different
manufacturers. Some are switchable, some are also dimmable, one is a thermostat, several are
sensors, and a few are more than one of those at once. The hub has to expose a uniform way to
command them, refuse commands a device cannot honour, and turn what the sensors observe into
things that happen.

Three problems make this more than a device registry. The first is scenes: "movie night" sets four
devices at once, and if the third one is offline you have to decide what "half a scene" means. The
honest answer is that it means nothing good, so the hub snapshots every device it is about to
touch and rolls the whole thing back on the first failure. The second is automations, which users
write as "when the motion sensor fires, if it is after ten and the hall light is off, turn the hall
light on" — a trigger, a condition and an action, with the trigger arriving as an event rather
than being polled. Schedules are the same shape with the clock as the event source.

The third is the one that separates a toy from a hub people trust. Automations act on devices, and
acting on a device produces an event, and events fire automations. A rule that dims a light when
the light's brightness changes is a perfectly natural thing for a user to write and it recurses
until the stack runs out. So the engine has to carry causality with every event, refuse to fire a
rule that is already responsible for the event it is looking at, cap the depth of any cascade, and
be able to tell you afterwards which of those defences stopped what. Getting that right is the
whole design.

## Requirements

### Functional

1. Devices declare capabilities — switchable, dimmable, thermostat, sensor — and the hub rejects
   any command outside them, along with out-of-range values.
2. Command a device by attribute, returning only what actually changed, and publish one event per
   changed attribute.
3. Sensors report readings that become events; nothing polls.
4. Define scenes as a set of device states and apply them atomically: if any device fails, every
   device the scene already touched is restored and the caller gets an error naming both.
5. Define rules in trigger-condition-action form, with sensor, device-state and schedule triggers,
   and composable conditions.
6. Fire schedule triggers from an injected clock, once per due time rather than on every tick.
7. Rate-limit a rule with a cooldown, so a corridor full of motion does not fire an automation
   fifty times.
8. Prevent automation loops: a self-triggering rule must fire at most once per cascade, a cycle of
   rules must terminate, and both must be visible in the engine's statistics.
9. Report what the engine did — events seen, rules fired, loops suppressed, depth caps hit,
   cooldown and condition skips.

### Non-functional

Event delivery is synchronous and ordered: a motion event that turns on a light should be done
when the call returns, because "did the automation run yet" is otherwise unanswerable. One
subscriber raising must not stop the others. Every state-changing path — direct sets, sensor
reports, scene application and the rule cascades they provoke — must be serialised, since a scene
half-applied by one thread while another reads device state is what makes a smart home feel
haunted. Everything time-dependent reads an injected clock, so the demo can cross 07:00 without
sleeping. Rule evaluation is linear in the number of rules and runs on every event, so it must stay
cheap.

### Out of scope

Device discovery and the transport layer — Zigbee, Z-Wave, Matter, and the fact that a real
command is an async round trip that can time out rather than a method call. Device firmware
state reconciliation after the hub restarts. User accounts, sharing and permissions. Cloud sync
and remote access. Voice assistants, which are a different front end onto the same commands.
Energy monitoring and tariff optimisation, which is a genuinely different scheduling problem.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Capability` | The closed set of things a device can do; declared, not inferred from the class. |
| `Device` | Base device: declared capabilities, validated writes, and snapshot/restore. |
| `Light` | Switchable and dimmable, with brightness range checking. |
| `SmartPlug` | Switchable only — the device that proves capabilities beat subclassing. |
| `Thermostat` | Thermostat and sensor at once, with a target range and modes. |
| `Sensor` | Read-only device whose `set_reading` is the source of sensor events. |
| `Event` | What happened, plus the `chain` of rules that caused it. |
| `EventBus` | Synchronous ordered publish/subscribe with subscriber failures isolated. |
| `Scene` | A named set of device states applied together. |
| `Trigger` | Strategy: when does a rule wake up. |
| `SensorTrigger` | Fires on a sensor reading matching a predicate. |
| `StateTrigger` | Fires when a device attribute changes — the trigger that can loop. |
| `ScheduleTrigger` | Fires on the first tick at or after a time of day, once per day. |
| `Condition` | Strategy: guard evaluated after the trigger. `Always`, `DeviceStateIs`, `TimeWindow`, `AllOf`. |
| `Action` | Command object. `SetDevice`, `AdjustDevice`, `ApplyScene`, `Notify`. |
| `Rule` | Trigger plus condition plus action, with a cooldown and a firing count. |
| `AutomationEngine` | Evaluates rules against events and enforces the three loop defences. |
| `EngineStats` | Why each event did or did not cause a firing. |
| `Hub` | Facade: device registry, scene application with rollback, and the one lock. |
| `ManualClock` | The injected clock the demo drives by hand. |
| `SmartHomeError` | Base exception; `UnsupportedCapabilityError`, `DeviceCommandError`, `DeviceOfflineError`, `SceneApplyError` and `UnknownDeviceError` specialise it. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`Hub` is the facade and the only object that publishes events. `Device`, `Scene`, `Rule`, `Event`
and the device-state mappings cross the boundary. The bus and the automation engine are wired
behind it.

### `add_device(device) -> Device` / `device(id)` / `devices_with(capability)`
- **Guarantees** a device's capabilities are **declared data**, not inferred from its class, so a
  device that is two things at once — a thermostat that is also a sensor — needs no lattice.
- **Raises** `UnknownDeviceError` for an unregistered id.

### `set(device_id, settings, chain=()) -> DeviceState`
Write to a device. Returns **only the attributes that actually changed**.

- **Guarantees** a write outside the device's declared capabilities, or a value outside its range,
  is refused before anything is written. **Raises** `UnsupportedCapabilityError`,
  `DeviceCommandError`, `DeviceOfflineError`.
- **Guarantees** exactly one event is published per **changed** attribute. Writing a device to the
  value it already holds publishes nothing — that is not an optimisation, it is the cheapest of the
  three loop defences.
- **Guarantees** delivery is **synchronous and ordered**: when this call returns, every automation
  the write provoked has already run. "Has the automation fired yet" is otherwise unanswerable.
- **Guarantees** the whole cascade — this write, the rules it fires, the writes those rules make —
  runs as one serialised unit. No other thread observes the house mid-automation.
- **Guarantees** a subscriber that raises is recorded and does not stop the remaining subscribers.
  One broken automation cannot take down the house.

### `report(device_id, value, chain=()) -> Event`
A sensor produced a reading. **Nothing polls.** **Raises** `UnsupportedCapabilityError` if the
device is not a sensor. Same cascade guarantees as `set`.

### `tick() -> Event`
Gives schedule triggers a chance to fire at whatever the clock now reads.

- **Guarantees** a schedule fires **once per due time**, not on every tick — so ticking a hundred
  times past 07:00 fires the 07:00 rule once.
- **Guarantees nothing across a restart or a backwards clock.** Schedule state is in memory: a
  clock that steps back re-fires, and a restart loses it entirely.

### `apply_scene(name, chain=()) -> dict[str, DeviceState]`
All devices, or none.

- **Guarantees** that on any device failing, every device the scene already touched is **restored**,
  in reverse order, and the caller gets one error naming both the failing device and what had
  already been applied.
- **Guarantees** the scene's events are published **only after every device has committed**, so an
  automation can never observe a scene that is about to be rolled back. The consequence you should
  expect: the events arrive as a burst carrying the same timestamp, so a rule that cares about
  ordering *within* a scene will not get it.
- **Raises** `SceneApplyError` carrying the device that failed and the list of devices that had
  been applied.
- **The atomicity is approximated, not achieved.** These are independent physical devices; if the
  rollback itself hits an offline device the house is left inconsistent, and no design inside this
  process fixes that. Say so rather than promising a transaction.

### Automation loop safety
A rule that writes a device it also watches is a natural thing for a user to write, and it recurses
until the stack dies. Three independent defences, and the contract is that **all three** apply:

- **Guarantees** an event carries the chain of rules that produced it, and a rule already in that
  chain does not fire. This kills both the direct self-trigger and the A-to-B-to-A cycle with no
  tuning.
- **Guarantees** cascade depth is capped, which catches what the chain check cannot: a ring of
  distinct rules long enough to be a runaway.
- **Guarantees** a no-op write publishes nothing, which stops the largest class of accidental loops
  before they start.
- **Guarantees** the statistics say **which** defence stopped what — loops suppressed, depth caps
  hit, cooldown skips, condition skips. Any one defence prevents infinite recursion; having three
  named ones is the difference between debugging an automation in ten minutes and in a weekend.
- The depth cap is **global, not per cascade root**, so a legitimate five-deep chain is
  indistinguishable from a runaway and gets cut.

### Cooldowns
**Guarantees** a rule with a cooldown fires at most once per window, measured on the injected
clock. A corridor full of motion produces one action, not fifty.

### Read-only views
`snapshot()`, `devices_with(...)`, `scene(name)`, `stats`, `bus.errors`. `snapshot()` is a
point-in-time copy of every device taken under the lock — the only read here that is genuinely
consistent.

### The cost you are accepting
Everything above runs under one lock held across the whole cascade, and event delivery is inline.
A rule whose action blocks — a real device call, a webhook — **blocks every other thread in the
house**. That is why a production hub puts device I/O behind a timeout and a queue rather than
calling it under the state lock.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a device hierarchy and an if/elif of automations

`Light`, `SmartPlug` and `Thermostat` subclass `Device`; the hub uses `isinstance` to decide whether
a brightness write is legal, and one `on_sensor` function holds the automations as an if/elif chain.

**What breaks.** `Thermostat` reports temperature *and* accepts a target, so it belongs under two
parents; a dimmable plug would fork the tree again. And the chain's branch order is load-bearing —
reordering two `elif`s silently changes behaviour, and no branch can be tested without standing up
the whole house.

### V2 — declared capabilities, and rules as objects

A device declares a `Capability` set, so `SmartPlug` refuses `brightness` because it never claimed
`DIMMABLE`, not because of its class. A `Rule` becomes `Trigger` + `Condition` + `Action`, and a
sensor reading, a state change and 07:00 are all just events on the `EventBus`.

**What breaks.** Rules now react to each other. A `StateTrigger` on `light.hall` whose action sets
`light.hall` re-enters immediately; two individually correct rules form an A→B→A cycle; and a
corridor sensor reporting motion fifty times in a minute fires its automation fifty times. Nothing
in an if/elif could loop — that was the one thing it had.

### V3 — the loop defences, made visible

Every `Event` carries the `chain` of rules that caused it, and a rule already in its own chain will
not fire — exact, not heuristic. A depth cap catches the long cycle of distinct rules the chain
check would happily walk. `Hub.set` publishes nothing for a no-op write. `Rule.ready(now)` handles
the corridor. Each defence increments its own `EngineStats` counter, because at 3am you need to
know *which* one stopped it.

**What breaks.** Scenes. "Movie night" touches six devices, the projector plug is offline at the
fifth, and four devices have already been written — and already published, so the automations have
reacted to a house state you are about to undo.

### V4 — snapshot, commit, then publish

Shipped. `apply_scene` snapshots each device before writing, restores in reverse order on failure,
and buffers `pending_events` so nothing is published until every device has committed — no rule can
observe a half-applied scene. `SceneApplyError` names both the failing device and what had already
been applied. One `RLock` covers the whole cascade, because a rule fired from inside `set` calls
`set` again.

**What it costs.** Rollback is best-effort: if the restore itself hits an offline device the house
is left inconsistent, and atomicity across independent physical devices is approximated, never
achieved. Deferred publishing means automations see a scene as one burst rather than in write
order. And one lock over the cascade serialises the house behind the slowest action in it.

## Design patterns

**Observer** is the spine. `EventBus` carries three kinds of event — sensor readings, device state
changes and clock ticks — and `AutomationEngine.on_event` is the only subscriber the hub installs
by default. Everything that reacts to the house reacts through the bus, which is why a schedule
trigger and a motion trigger are the same kind of object evaluated in the same loop. Delivery is
synchronous, ordered, and wraps each handler so a broken automation is recorded in `bus.errors`
rather than aborting the publish.

**Strategy**, twice inside a rule. `Trigger` answers when to look and has three implementations
that are genuinely different kinds of thing: a predicate over sensor values, an attribute-change
match, and a stateful time-of-day comparison. `Condition` answers whether to act, with `AllOf` as
the composite so the common two-condition rule needs no new class. Splitting trigger from
condition is what makes `Rule.describe` read like the sentence the user wrote.

**Command** is `Action`. Each action is an object holding its own parameters and a single
`execute(home, chain)`, which is what lets the engine pass causality through without every action
knowing about loop prevention. It is also the seam for the obvious extensions — a `Notify` that
sends a push, an action that calls a webhook — and `AdjustDevice` exists specifically because a
relative adjustment is the natural way for a user to write a rule that loops.

**Memento** is `Device.snapshot`/`Device.restore`, and it exists for exactly one caller:
`Hub.apply_scene` takes a snapshot of every device before writing it and restores in reverse order
on failure. `restore` deliberately skips validation and the online check, because it is replaying a
state the device was already in, and a rollback that can itself be refused is not a rollback.

**Facade** is `Hub`. It owns the registry, the bus, the engine and the lock, and it is the only
object that publishes events — devices do not know the bus exists, which keeps them dumb enough to
be worth wrapping around a real transport later.

**Injected clock.** `ScheduleTrigger`, `TimeWindow` and `Rule.cooldown` all read `Hub.clock`, so
the demo crosses 07:00, waits out a five-minute cooldown and skips a whole night in microseconds,
with exact assertions rather than statistical ones.

## Key decisions and trade-offs

I chose capabilities as declared data over a class hierarchy. A smart bulb is switchable and
dimmable; a thermostat is a thermostat and a sensor; a plug is switchable only. Modelling that
with inheritance needs a lattice and produces the diamond immediately, whereas
`frozenset[Capability]` plus a lookup table from attribute to owning capability makes validation
one dictionary lookup and makes "add a colour capability" three lines of data. The trade is that
capabilities are stringly-adjacent — the attribute names are the contract — and a typo in a scene
becomes a runtime error rather than a type error. I would accept a typed command object per
capability if this were a library with external authors.

I chose to make scenes atomic with rollback rather than best-effort. Best-effort is defensible for
a house — most users would rather three of four lights dimmed than none — but it makes the scene's
meaning depend on failure timing, and it silently accumulates drift between what the hub thinks
the house looks like and what it looks like. Rolling back gives the caller one error naming the
device that failed and a house in a known state. The honest caveat, in the docstring and worth
saying out loud, is that atomicity across independent physical devices is approximated, not
achieved: if the rollback itself hits an offline device the house is left inconsistent, and no
amount of design in this process fixes that.

I chose to publish a scene's events only after every device has committed. It costs a list of
pending events and it means an automation cannot observe a scene mid-application, which is exactly
what you want: a rule watching the ceiling light should not fire on a scene that is about to be
rolled back. The cost is that the events all carry the same timestamp and arrive in a burst, which
would matter if a rule cared about ordering within a scene.

I chose three independent loop defences rather than one. The causal chain is the exact one: an
event carries the rules that produced it, and a rule already in the chain does not fire, which
kills both the direct self-trigger and the A-to-B-to-A cycle without any tuning. The depth cap
catches what the chain cannot — a cycle of distinct rules long enough to be a runaway, which the
chain check alone would happily walk. Dropping no-op writes is nearly free and stops the largest
class of accidental loops before they start. Any one of the three prevents infinite recursion;
having all three means `EngineStats` can tell you *which* one fired, and that is the difference
between debugging an automation in ten minutes and in a weekend.

I chose one reentrant lock on the hub over per-device locks. Rule cascades re-enter `set` from
inside `set`, and a cascade touching four devices under four separate locks needs an ordering
discipline nobody will maintain. A house generates a few events a second, so the coarse lock costs
nothing real; a commercial building with thousands of sensors is where you would split the bus
into a queue with a single consumer thread, which is the same serialisation with better
throughput.

I chose synchronous event delivery. It makes causality observable and testing exact, and it means
a slow subscriber blocks the house — which is the real cost, and the reason a production hub puts
device I/O behind a timeout and a queue rather than calling it inline.

## Concurrency and failure modes

The shared mutable state is device state, and every path that mutates it goes through `Hub` under
one `RLock`: `set`, `report`, `tick` and `apply_scene`. The lock is reentrant because a rule fired
inside `set` calls `set` again, and holding it across the whole cascade is deliberate — the
cascade is one logical transaction, and releasing between hops would let another thread observe
the house mid-automation. The demo drives four threads reporting twenty-five door events each into
a rule that increments a brightness, and asserts exactly one hundred increments: a lost update
would show up immediately, because read-modify-write inside `AdjustDevice` is the classic race.

Failure isolation happens at two levels. `EventBus.publish` catches `SmartHomeError` per handler
so one broken automation cannot stop the rest of the house, and records it. `apply_scene` catches
per device and converts a partial application into a rollback plus one error.

What still breaks. The rollback is best-effort, as described above. Holding one lock across a
whole cascade means a rule whose action blocks — a real device call, a webhook — blocks every
other thread in the house, which is why real hubs never do device I/O under the state lock. The
depth cap is global rather than per-cascade-root, so a legitimate five-deep automation chain is
indistinguishable from a runaway and gets cut; the fix is a per-rule budget or explicit chaining.
`ScheduleTrigger` keeps its own last-fired timestamp, so a clock that steps backwards re-fires it
and a hub restart loses it entirely — schedule state belongs in persistence. And a rule that
triggers on a device it also writes with a *different* value each time is stopped by the chain
check within one cascade, but two external writes in quick succession still produce two cascades,
which is what the cooldown is for.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A user writes "when the hall light's brightness changes, dim the hall light" —
> a completely reasonable-looking rule. The action produces a state-change event, that event
> matches the trigger, and the cascade recurses until the stack dies. The same shape appears
> spread across two rules that each trigger the other, where no single rule looks suspicious at
> all.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Devices are commanded through one uniform entry point, and a command a device cannot honour is
  refused rather than ignored.
- Rules are trigger-condition-action objects, and sensor readings arrive as events instead of being
  polled.

### Senior — expected
- Capabilities are declared data, not a class hierarchy — the first device that is two things at
  once is where inheritance produces a diamond.
- Events carry causality, so a rule already responsible for an event does not fire on it, and a
  no-op write publishes nothing at all.
- A scene is all-or-nothing: snapshots before the first write, restore in reverse on failure, and
  events published only after every device commits so no automation sees a half-applied scene.
- The whole cascade is serialised, so a read-modify-write action under concurrent sensor reports
  cannot lose an update.

### Staff — differentiators
- Runs more than one loop defence and can say what each catches that the others miss — the causal
  chain kills self-triggers and cycles, the depth cap kills long rings, and the stats say which one
  fired.
- Admits the scene rollback is best-effort: atomicity across independent physical devices is
  approximated, and a rollback that hits an offline device leaves the house inconsistent.
- Names the cost of holding one lock across a cascade with synchronous delivery — a blocking device
  call stalls the whole house — and says where the queue and the timeout go.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Making device types a class hierarchy. It works until the first device that is two things at once,
and every real house has one.

Letting a command silently no-op when the device cannot honour it. A plug asked to dim should
raise, not shrug; the alternative is a scene that appears to work and a user who cannot tell why
the room is wrong.

Applying scenes device by device with no rollback. It is the same partial-failure problem as any
multi-resource write, and the reason it is worth solving here is that the resources are physical
and the user is standing in the room.

Publishing events as each device in a scene commits. An automation then observes a state the hub
is about to undo, and the resulting cascade is not reproducible.

Polling sensors instead of subscribing. It turns latency into a tuning parameter and burns CPU
proportional to the number of devices rather than to the number of things happening.

Writing the loop check as a global recursion counter. It stops the recursion and tells you
nothing: you cannot tell which rule cycled, and legitimate deep cascades are cut at the same
threshold as pathological ones. Carrying the causal chain costs one tuple per event and answers
the question exactly.

Forgetting that a rule's action produces events at all. This is the single most common design
miss in this problem — the engine is drawn as a one-way pipeline from sensors to devices, and the
feedback edge from devices back into the bus is only noticed when it recurses.

Omitting cooldowns. Motion sensors report continuously while someone is in the room, and an
automation with no rate limit will send fifty notifications before they sit down.

Reading the wall clock inside the schedule trigger. Every interesting test — does it fire once at
07:00, does it fire again on a second tick, does it not fire at 04:30 — becomes untestable.

## Follow-up questions

1. **How would you support a device whose command is an async round trip that can time out?**
   `Device.apply` becomes a request returning a future, the hub keeps a desired-state and a
   reported-state per attribute, and events fire on reported changes. Scenes then need a
   two-phase commit or an explicit reconciliation loop, which is the real reason production hubs
   do not promise atomic scenes.
2. **How do you make automations survive a restart?** Persist rules, the schedule triggers'
   last-fired timestamps and the cooldown state; device state is re-read from the devices on
   startup rather than restored, because the house may have changed while the hub was down.
3. **How would you let a user write rules without code?** The trigger/condition/action split is
   already a serialisable schema — each class becomes a tagged JSON object with a small registry
   for deserialisation. That is why `describe` exists on all three: it is the round trip back to
   something a human reads.
4. **How would you scale this to a commercial building with ten thousand sensors?** Replace the
   synchronous bus with a queue and a single consumer thread per zone, index rules by
   (kind, device_id) so evaluation is a dictionary lookup instead of a scan over every rule, and
   shard the device registry by zone.
5. **What if two rules both set the same device to different values?** Today the last one to fire
   wins, silently. The options are priority per rule, or a declarative desired-state model where
   rules contribute constraints and a resolver decides — which is how lighting control systems
   actually work, and it is a much bigger design.
6. **How would you add a colour-capable bulb?** Add `Capability.COLOUR`, add its attributes to
   `CAPABILITY_ATTRIBUTES`, add a device class with a `validate` override. No change to the hub,
   the bus, scenes or the engine — which is the argument for capabilities being data.
7. **How do you test that an automation does what the user meant?** Drive the injected clock and
   the sensor reports, then assert on device state and on `EngineStats`. The stats are what turn
   "it did not fire" into "it did not fire because the condition failed", which is the only
   version of that answer a user can act on.
8. **Should the depth cap be global or per rule?** Per cascade root with a budget is better: it
   lets a legitimate five-step chain run while still cutting a cycle. The global cap in this file
   is the simple version, and its weakness — cutting long legitimate chains — is real.

## Complexity

Let `D` be devices, `R` rules, `S` devices in a scene and `C` the length of a causal chain.

`Hub.set` is O(attributes) to validate and apply, plus O(R) per changed attribute for rule
evaluation, plus whatever the fired actions cost recursively. The engine scans every rule on every
event, which is O(R) and is the thing to fix first at scale: indexing rules by trigger kind and
device id makes it O(matching rules).

`apply_scene` is O(S) snapshots plus O(S) applies, and O(S) again on the rollback path, with event
publication deferred to the end. `AutomationEngine.on_event` is O(R · C) in the worst case, since
the chain membership test is a scan over a tuple that is bounded by `MAX_CHAIN_DEPTH` — four here,
so effectively O(R).

A cascade is bounded by `MAX_CHAIN_DEPTH` hops, and each hop is bounded by the rules that match,
so the total work per external event is bounded and the recursion cannot exceed the cap. That
bound is the point of the whole design.

Space is O(D) device states plus O(R) rules plus O(S) snapshots held only during a scene
application. The trace is append-only and would be a ring buffer in anything long-running.

## Run it

```bash
python3 problems/smart-home/solution.py
```

The demo builds a house on a manual clock. It shows a plug refusing to dim and a bulb refusing an
out-of-range brightness, applies a scene, then takes a bulb offline mid-scene and asserts the whole
house is byte-identical to where it started. It wires a motion sensor to a hallway light through a
trigger-condition-action rule, shows the same event doing nothing at midday because the condition
gates it, and shows five motion reports in a hundred seconds firing once because of the cooldown.
It then crosses 07:00 on the injected clock to fire a schedule trigger exactly once. The last three
scenarios are the loop defences: a rule that adjusts the brightness it triggers on, stopping after
one hop; a two-rule cycle stopping after two; and a five-rule relay cut by the depth cap. It
finishes with four threads racing sensor events through a read-modify-write rule and asserts every
increment landed.
