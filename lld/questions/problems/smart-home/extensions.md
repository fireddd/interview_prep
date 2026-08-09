# Extensions — Smart Home Controller

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Capabilities, not classes,
decide what a device accepts** — a new device type is a `Device` subclass that declares a set and
overrides `initial_state`, and the hub's validation is unchanged data lookup. And **every write is
either a change or nothing**: `Hub.set` publishes one event per attribute that actually moved, a
scene commits every device or none, and the causal chain on each event is what stops rules eating
each other.

## Extension 1 — A lock, a disjunction, and a trigger that waits *(SDE-1)*

**Ask.** Add a `SmartLock` device, the `AnyOf` / `NotCondition` combinators the core never shipped,
and an `AbsenceTrigger` that fires once when the occupancy sensor has read empty for twenty
minutes — then wire them into an away-mode rule. Change nothing in `solution.py`.

**Requirements.**
1. The lock must be refused a `brightness` by the *existing* capability check, and refused a
   non-boolean by its own `validate` — no new error types, no new hub code path.
2. The lock must take part in scenes, including rollback, without `Scene` knowing it exists.
3. `AbsenceTrigger` fires once per departure, not once per empty reading, and gets its notion of
   "twenty minutes" from the injected clock only.

**Contract delta.** None that breaks anything. Three new public names (`SmartLock`, `AnyOf` /
`NotCondition` / `DeviceIsOffline`, `AbsenceTrigger`) and one new device attribute, `tamper`,
which is readable via `device.get` and deliberately *not* writable through `apply` — no capability
owns that name, so the core's own rule keeps it read-only without a special case.

**Why this tier.** This is the seam working exactly as advertised, and the interesting decision is
one of restraint. The obvious move is a `Capability.LOCKABLE`, which means editing
`CAPABILITY_ATTRIBUTES` in the core — and buys nothing, because that table maps capabilities to
*writable attribute names* and a deadbolt's only writable attribute is genuinely two-state. Model
it as `SWITCHABLE` and `{"lock.front": {"power": True}}` in a scene reads correctly on day one.

The other thing worth noticing is where the lock's tamper reading has to go. `Hub.report` insists
on a `Sensor` instance, so a lock that senses cannot use it; the extension publishes the reading on
the bus directly, in the identical event shape, and every downstream `SensorTrigger` is none the
wiser. That is either an acceptable use of a public seam or a sign that `report` is typed too
narrowly — worth having an opinion about before extension 2.

Solution: [`extension_1_presence_and_vacation.py`](extension_1_presence_and_vacation.py)

## Extension 2 — Two automations, one device, opposite directions *(Senior)*

**Ask.** At 17:00 the dusk schedule takes the living room to 70%. At 20:00 the movie scene takes it
to 10%. At 20:01 the dusk schedule runs again. Today both writes succeed, the house ends up in
whichever state the last writer chose, and *nothing anywhere records that a fight happened*. Add
priority arbitration so the winner is decided and the loser is knowable.

**Requirements.**
1. A claim table keyed by `(device_id, attribute)` holding source, priority, value and an optional
   lease read off the injected clock. Higher priority wins; equal priority is last-writer-wins;
   lower priority is *refused*, not silently dropped.
2. Refusal must be atomic per command: if one attribute of `{power, brightness}` is blocked,
   neither lands.
3. Refusal must be atomic per scene: pre-flight every attribute before the first write.
4. A `SceneApplyError` after arbitration said yes must roll the claim table back with the devices.
5. Every decision — applied, refused, preempted, expired-takeover, released — lands in a journal
   that can answer "who owns the ceiling light, and who lost it".

**Contract delta.** Additive and opt-in. `Hub.set` and `Hub.apply_scene` are untouched and still
work; direct callers bypass arbitration entirely, which is deliberate — the physical-button path
and the test path both need an unarbitrated write, and closing that door would mean changing `Hub`.
For callers who opt in, one type changes: `Arbiter.request` returns a `Verdict`
(`accepted`, `changed`, `blocked_by`, `reason`) rather than a changed-dict, because "your write was
refused" is not expressible as a delta and must not arrive as a silent `{}`.

**Why this tier.** The state is easy; what it collides with is not. Three existing invariants have
to be re-checked against it.

*No-op suppression.* A refused write never reaches `Hub.set`, so it publishes no event and provokes
no cascade. Refusals are invisible to `AutomationEngine` — zero chain depth, and they cannot start
a loop. The demo asserts `events_seen` is unchanged across a refusal, because the alternative
design (refuse *inside* `set`, after the event is formed) quietly makes arbitration a source of
traffic.

*Scene atomicity.* The core promises a scene is all of it or none of it, and arbitration adds a
second way for it to be neither. Pre-flighting the whole scene handles the outranked case; the
harder one is a scene that passes arbitration and *then* fails on an offline device. The hub rolls
the devices back, so the claim table has to roll back too, or the house ends up owned by a scene
that never happened — a stuck high-priority claim on a device nobody ever wrote is worse than the
original problem, because nothing will ever clear it.

*Leases as the escape hatch.* Priority alone deadlocks the house: a manual hold with no expiry
means the schedule never runs again. Every claim can carry a lease, expiry is a clock read, and
the takeover is logged as its own outcome so "the schedule got it back" is distinguishable from
"the schedule outranked somebody".

The tie-break deserves a defence too. Equal priority is last-writer-wins rather than
first-writer-wins because two rules at the same priority represent the same *class* of intent, and
the newer one has strictly newer information — but it is logged as a preemption anyway, since a
same-priority fight that repeats is a rule-design bug the journal should make visible.

Solution: [`extension_2_arbitration.py`](extension_2_arbitration.py)

## Extension 3 — What does "the light is on" mean an hour later? *(Staff)*

**Ask.** Put a radio between the hub and the bulb. Somebody flips the wall switch; a command's
acknowledgement is lost; a device goes offline mid-cascade. Decide what `Device.get` means when the
hub last heard from the device an hour ago, and what a command returns when it cannot be confirmed
— then make both answers executable.

**Requirements.**
1. A `Belief` per attribute: value, last-confirmed value, the moment it was confirmed, and a
   `Confidence` of `CONFIRMED` / `STALE` / `PENDING` / `UNKNOWN` that decays on the injected clock.
2. Commands return a `Receipt` whose status is queryable later — `DELIVERED`, `PENDING`, `LOST`,
   `UNKNOWN`, `FAILED`.
3. A lost acknowledgement and a lost command must be indistinguishable at send time and told apart
   by a later poll, with the demo asserting both halves.
4. Retry must be refused for non-idempotent (relative) commands.
5. A wall-switch change must be discovered by polling, republished on the existing `EventBus`, and
   must not break loop prevention.

**The tension.** `solution.py` makes two promises a real house cannot keep.

The first is that **`Hub.set` returns exactly what changed**. That is a claim about the physical
world, and it is only true because `Device` is an in-process object. Across a radio there is a
third outcome besides "changed" and "raised": *sent, and we do not know*. A lost ack and a lost
command produce identical silence and opposite realities — the bulb is at 20% or it is at 60%, and
the hub has the same evidence either way.

The second is that **`Device.get` is the truth**, which `DeviceStateIs`, every condition and every
scene rollback rely on. But the hub is not the only writer. Someone uses the wall switch; a bulb
loses power and returns at 100%; a thermostat is turned down by hand. `Device._state` is then a
memory of the last command the hub *believes* landed, and calling that "the state" is precisely how
a house comes to feel haunted: a condition reads a value that has been false for an hour and acts
with total confidence.

Four resolutions are available, and three of them are wrong. Make `set` block until confirmed —
turns every offline bulb into a hung automation and does not help, because "confirmed" is itself
just a message that can be lost. Make `set` raise on ambiguity — forces every caller to guess, and
guessing wrong on a lock is a break-in. Poll everything continuously and pretend the state is live
— shortens the lie without removing it, and the demo's one-hour-old belief is only extreme, not
special. The fourth: **leave `Hub` exactly as it is and re-read it as what it always was** — the
model of *intent* — then add a shadow layer that owns *belief about the physical world* and is
where the honest, uglier types live.

That resolution forces four specific commitments.

**"On" is a boolean plus an age.** `believes(device, attr, expected)` is tri-state: `True`, `False`,
or `None` for "I do not currently know", and `None` is what a belief older than the freshness
window returns. The two-valued answer still exists, but you have to say `last_known(...)` to get it
— the assumption becomes visible at the call site instead of hidden in the hub.

**The stale-belief policy belongs to the rule, not the system.** `KnownToBe` is fail-closed and
`LastKnownToBe` is fail-open, and both ship, because the right default genuinely differs: do not
unlock a door because we *think* it is locked, but a porch light on a stale belief is a cheap
mistake. Any single global policy is wrong for half the house.

**A command returns a receipt, not a delta.** `PENDING` is first-class; the belief holds the
intended value at `PENDING` confidence while keeping the last confirmed value, so a later
contradiction is a reconciliation rather than a surprise. A pending receipt nobody resolves within
`ack_timeout` decays to `UNKNOWN` — it does not quietly become true, which is the failure mode of
every optimistic-write system. Retry is then gated on idempotence: resending `brightness = 40` is
free, resending the core's `AdjustDevice` is not, because the ambiguity *is* whether it already
applied.

**Physical reality wins, and the house reacts when it learns.** A poll that finds an uncommanded
value overwrites the belief, records a surprise, and republishes on the core `EventBus` with chain
`("wall",)` — a name no rule can have, so the engine's chain check and depth cap are untouched and
a wall-sourced cascade is still loop-suppressed exactly like any other. The event fires at poll
time, not at flip time, and saying that plainly is better than pretending polled devices produce
instantaneous events.

What breaks for adopters is stated rather than papered over: `command()` replaces `set()` with an
incompatible return type, `believes()` replaces `get() == x` with a value that can be `None`, and
`DeviceOfflineError` narrows to mean "we know the send failed" while ambiguity travels as receipt
status. Rules and scenes written against the core still run untouched — they simply act on intent,
and this extension is explicit that intent is what they act on.

Solution: [`extension_3_belief.py`](extension_3_belief.py)
