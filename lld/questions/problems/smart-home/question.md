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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
