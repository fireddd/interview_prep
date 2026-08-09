# Video Conferencing

> A meeting is a state machine with a lobby, a permission table and a routing plan — and the
> routing plan is where SFU, mesh and MCU stop being acronyms.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/video-conferencing)

## Problem

You are designing the server side of a meeting product. A host schedules a meeting and starts it.
People arrive, and depending on configuration they either walk straight in or wait in a lobby until
someone lets them through. Inside, roles matter: a host can mute anyone and end the meeting, a
co-host can moderate but not end it, an attendee can only mute themselves — and in webinar mode
they cannot even do that. One person shares their screen at a time. The tile layout follows
whoever is speaking.

Most candidates model the roster and stop, and the interviewer's next question is the real one:
what actually happens to the media? There are three answers and they are structurally different.
Mesh has every client send a copy of its stream to every other client — no server media cost, and
an uplink bill that grows with the room until a laptop on home broadband gives up around five
people. An MCU decodes everything server-side and composites one stream per meeting — the cheapest
possible client, paid for with enormous server CPU and a layout nobody can customise. An SFU sits
in between and is what every modern product ships: each client publishes once, in several simulcast
layers, and the server forwards a per-subscriber selection — the active speaker in high quality, a
phone on a hotel connection getting the same speaker in the low layer.

That selection logic is the hard part worth writing. It needs the answer to "who is speaking," and
that answer cannot be "whoever is loudest right now," because a cough, a keyboard or a half-second
"mhm" would yank the spotlight mid-sentence. It needs hysteresis: lead by a margin, for several
consecutive windows, before the switch happens. And a host pin has to override all of it without
the detector growing a special case.

## Requirements

### Functional

1. Model the meeting lifecycle SCHEDULED to LIVE to LOCKED to ENDED with an explicit transition
   table; every illegal move raises rather than silently no-ops.
2. Hold non-host joiners in a waiting room until an authorised participant admits or denies them.
3. Enforce role-based permissions on every moderation action, with the role-to-permission mapping
   swappable so a webinar and a meeting share all code.
4. Allow exactly one screen share at a time, and let it be handed over rather than stolen.
5. Detect the active speaker from per-window audio energy, with a margin and a consecutive-window
   hold, and let a host pin override it.
6. Produce a routing plan: which subscriber receives which stream at which simulcast layer, plus
   the uplink and downlink every participant pays.
7. Support at least three topologies (SFU, mesh, MCU) behind one router interface.
8. Respect a per-subscriber downlink budget and a maximum visible tile count, degrading layers and
   dropping tiles rather than oversubscribing the connection.
9. Reassign the host when the current host leaves, so a meeting is never left unmoderated.

### Non-functional

Every state mutation is guarded, and the roster must never be observed half-updated — the routing
plan is computed from a snapshot, not from live iteration. Concurrent admits must respect capacity
exactly: four threads racing to fill four seats admit four people, not five. Listener callbacks and
routing computation happen outside the meeting lock, because a recorder or a transcription hook is
allowed to be slow. The routing plan is a pure function of the roster, with no cached incremental
state to go stale.

### Out of scope

Signalling, ICE, SDP negotiation, DTLS and every other real WebRTC concern — `MediaStream` here is
a description of a track, not a track. Actual encoding, decoding or forwarding of packets. Jitter
buffers, congestion control and bandwidth estimation, which is what really produces the downlink
budget this design takes as an input. Recording storage, transcription, chat and reactions. Meeting
scheduling, calendars and invitations. Multi-server cascading for geographically distributed
meetings, though the follow-ups discuss it.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `MeetingState` | Closed lifecycle set, with `_ALLOWED_TRANSITIONS` as the transition table. |
| `Role` | Host, co-host, presenter, attendee. |
| `Permission` | The closed set of moderation actions a policy can grant. |
| `StreamKind` | Camera, mic or screen — the ranking input for tile selection. |
| `Quality` | Simulcast layers with their bitrates. |
| `MediaStream` | One publisher's track and the layers it produces. |
| `Subscription` | One subscriber receiving one stream at one chosen layer. |
| `RoutingPlan` | The value object a router returns: subscriptions, uplink, downlink, mix cost. |
| `PermissionPolicy` | Interface mapping role to permitted actions. |
| `StandardMeetingPolicy` | Everyone may unmute; hosts and co-hosts moderate. |
| `WebinarPolicy` | Same roles, attendees reduced to an audience. |
| `MediaRouter` | Interface producing a `RoutingPlan` from streams and subscribers. |
| `SfuRouter` | Publish once, forward a per-subscriber layer within a downlink budget. |
| `MeshRouter` | Peer-to-peer copies; uplink grows with the room. |
| `McuRouter` | One composited stream per subscriber, paid for in server mix units. |
| `ActiveSpeakerPolicy` | Interface turning audio energy windows into a spotlight id. |
| `LoudestSpeakerPolicy` | Loudest wins after leading by a margin for N consecutive windows. |
| `PinnedSpeakerPolicy` | Decorator: a host pin overrides detection, which keeps running beneath. |
| `Participant` | Identity, role, media state and downlink budget; produces its streams. |
| `MeetingListener` | Observer interface for meeting events. |
| `EventLog` | In-memory listener the demo asserts against. |
| `Meeting` | Lifecycle, roster, lobby, moderation, screen share and media, behind one lock. |
| `FakeClock` | Monotonic test clock for join ordering and speaker windows. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every mutation below is guarded, and no caller ever observes a half-updated roster. Listener
callbacks and routing computation happen **outside** the lock, so both are allowed to be slow — and
both are called after the state change has already committed.

### `start(actor) / lock(actor) / unlock(actor) / end(actor)`
- **Guarantees** an explicit transition table. Every illegal move — ending twice, locking a
  scheduled meeting, joining after the end — **raises** `InvalidTransitionError` naming both
  states. Nothing silently no-ops.
- `lock` stops **new** admissions. It does **not** roll back one that completed a microsecond
  earlier; that is the design, not a race to fix.
- `end` clears the roster and the lobby, and it checks **state before permission** on purpose: an
  ended meeting has no roster to authorise against, and "you are not in this meeting" is a
  misleading way to say "it is over".
- **Raises** `PermissionDeniedError`, `InvalidTransitionError`.

### `join(participant) -> bool`
Returns **`True` for admitted, `False` for parked in the lobby**. A `False` is a normal outcome, not
a failure — do not treat the boolean as success.
- **Guarantees** the host bypasses the waiting room and is assigned `Role.HOST` regardless of the
  role on the object handed in.
- **Raises** `MeetingFullError` against capacity, `MeetingError` when the meeting is locked,
  `InvalidTransitionError` when it has ended. Three distinct conditions, three distinct errors — a
  client retries on the first, gives up on the third.

### `admit(actor, user) / deny(actor, user)`
- **Guarantees** the capacity check and the roster insert are one critical section: four threads
  racing to fill four seats admit exactly four people and nobody twice.
- **Guarantees** a capacity refusal **returns the person to the lobby** rather than dropping them,
  so a failed admit is recoverable once a seat frees.
- **Raises** `UnknownParticipantError` if the user is not in the lobby (already admitted, denied, or
  never there), `PermissionDeniedError`, `MeetingError` while locked.

### `leave(user) / remove(actor, user)`
- **Guarantees** a departing screen sharer releases the share, so the exclusive slot cannot be
  orphaned by a disconnect.
- **Guarantees** the meeting is never left unmoderated: if the host leaves and anyone remains, the
  host role is reassigned **deterministically** — the longest-present co-host, falling back to the
  longest-present participant, ties broken by id. The new host id is observable and an event is
  emitted.
- **Raises** `UnknownParticipantError`.

### `mute(actor, user) / unmute(actor, user) / promote(actor, user, role)`
- **Guarantees** self-actions and other-actions are authorised differently. Muting yourself needs
  nothing; muting someone else needs `MUTE_OTHERS`. **Unmuting yourself needs `UNMUTE_SELF`**,
  which is precisely the permission a webinar audience does not have — so "mute all" in a webinar
  is not undoable by the attendee.
- `promote` cannot grant `HOST`. Transferring the meeting is a different operation with different
  consequences, and conflating them is how a co-host accidentally becomes the only person who can
  end the call. **Raises** `MeetingError`.

### `start_share(user) / stop_share(user)`
- **Guarantees** at most one active sharer when exclusivity is on, and that a share is **handed
  over, not stolen**: a second sharer gets `ScreenShareConflictError` and the incumbent keeps the
  slot until they call `stop_share`.
- `start_share` by the current sharer is idempotent.

### `observe_audio(energies) -> str | None`
Feed one window of per-participant audio energy; get back the current spotlight, or `None`.
- **Guarantees** muted participants are excluded before the policy ever sees them.
- **Guarantees hysteresis, not raw loudness.** The spotlight moves only after a participant leads
  by a margin for several consecutive windows and clears a silence floor. A cough, a keystroke or a
  half-second "mhm" will **not** take the spotlight — that latency is the feature.
- **Guarantees** a host pin overrides the result while detection keeps running underneath, so
  unpinning snaps to the correct current speaker rather than to a stale or reset one.
- **Energies are caller-supplied and untrusted.** Nothing here validates them; a client that
  claims to be loud takes the spotlight. Server-side measurement or clamping is the missing piece.

### `routing_plan() -> RoutingPlan`
- **Guarantees** it is a **pure function of a roster snapshot** — no side effects on connections,
  no incremental cache to go stale. Call it as often as you like; the answer depends only on the
  roster at the instant of the call.
- **Guarantees** it never oversubscribes a subscriber's downlink budget or the visible tile cap: it
  degrades simulcast layers and drops tiles instead.
- **Snapshot, not live.** A participant who leaves immediately after still appears in the plan you
  are holding. Recompute on change events; do not diff a plan against a roster you read separately.
- The topology is a constructor choice, and the plan reports uplink, downlink and mix cost, so the
  cost difference between mesh, SFU and MCU is a number you can assert rather than an argument.

### Read-only views

`roster`, `lobby` and `sharer` return copies taken under the lock and are point-in-time — never
check `lobby` and then admit, because `admit` already refuses correctly and the two-step version
loses the race. `add_listener` registers an observer that is called **outside** the lock, after the
change has committed: a listener that raises aborts the remaining listeners for that event and
propagates into the caller, so a recorder must swallow its own errors.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — everyone sends to everyone, `is_host` is a bool

A roster dict, a peer connection per pair, one boolean for who is in charge. This is what
`MeshRouter` still models, and for a three-person standup it is the right answer.

**What breaks.** Uplink. With eight cameras, every publisher sends seven copies of a 2500 kbps
stream — 17.5 Mbps out of a domestic connection that has 10. And one boolean cannot express
"co-host may admit but not end" or "webinar attendee may not unmute", so both become `if` chains
at every call site.

### V2 — forward through a server, map role to permission

`SfuRouter` has each publisher upload once and the server forward. `PermissionPolicy` turns role
into a `frozenset[Permission]`, so `StandardMeetingPolicy` and `WebinarPolicy` differ by a table
rather than a branch, and `_require` is the single authorisation site.

**What breaks.** The server forwards *everything* to everyone at full quality. A phone with a 1500
kbps downlink in a twelve-person meeting is offered twelve HIGH streams and the connection
collapses. A bitrate per publisher is not enough; it has to be per subscriber.

### V3 — per-subscriber layer selection inside a budget

`SfuRouter.plan` ranks each subscriber's incoming streams — screen share, then spotlight, then by
id — gives audio `Quality.LOW` and never drops it, and `_fit` takes the best video layer fitting
the remaining downlink. Past `max_visible_tiles`, tiles are dropped rather than the link
oversubscribed.

**What breaks.** Everything now hinges on who the spotlight is, and "loudest this window" means a
cough, a keyboard or a half-second "mhm" yanks it away mid-sentence. The layout flickers.

### V4 — hysteresis, a pin that decorates, a plan off a snapshot

`LoudestSpeakerPolicy` ignores anything under `floor` and switches only when a challenger leads by
`margin` for `hold_windows` consecutive windows. `PinnedSpeakerPolicy` wraps it rather than
replacing it, so detection keeps running underneath and unpinning lands on whoever is actually
talking. `routing_plan` snapshots the roster under the lock and computes outside it.

**What it costs.** The plan has no incremental cache, so every call redoes O(streams ×
subscribers) work — a 200-person all-hands is 40,000 decisions per recompute. Deliberate: a stale
cache in the media path is worse than the arithmetic. The snapshot also means a returned plan can
already be one join out of date.

## Design patterns

**State** is the meeting lifecycle, expressed as `_ALLOWED_TRANSITIONS`, a dictionary from state to
the frozen set of states reachable from it. `_transition` is three lines and every illegal move —
ending twice, joining after the end, locking a scheduled meeting — raises `InvalidTransitionError`
with both states in the message. A table beats an if-chain here because the legal moves are the
specification, and putting them in one literal means the reviewer can check them without reading
any methods.

**Strategy** appears three times, once per axis that genuinely varies. `PermissionPolicy` turns
"meeting versus webinar" into one table swap while `mute`, `unmute`, `admit` and `promote` stay
byte-identical. `MediaRouter` turns the topology decision into a constructor argument, and because
`plan()` returns a `RoutingPlan` value object rather than performing side effects, the demo can
compute the same roster under all three and assert the cost differences instead of asserting
prose. `ActiveSpeakerPolicy` isolates the one piece of signal processing in the design.

**Decorator** is `PinnedSpeakerPolicy`, which wraps any other `ActiveSpeakerPolicy` and returns the
pinned id when one is set, while still feeding energies to the inner policy so detection continues
underneath the pin. That is the difference between a decorator and an if-statement: when the host
unpins, the detector is already tracking the room and the spotlight is correct immediately rather
than reset.

**Observer** is `MeetingListener`, with `EventLog` as the concrete implementation. Recording,
transcription, analytics and the client UI are all things that want to know about admits, mutes and
role changes without the `Meeting` knowing they exist. `_emit` snapshots the listener list under the
lock and calls out to them outside it, because a recorder writing to disk must not hold up an
admit.

## Key decisions and trade-offs

I chose to make the routing plan a value object returned by a pure function rather than a set of
side effects on connection objects. Every real SFU mutates transceivers, and that design is
untestable without a media stack. Computing `RoutingPlan` from the roster means the layer-selection
logic — the part actually worth interviewing about — is a pure function you can assert on, and it
means the demo can put SFU, mesh and MCU side by side at three participants and at eight and show
that the SFU publisher's uplink is flat while mesh grows linearly. The cost is that a real
implementation needs a diff step between the previous plan and the new one, which is real work I
have deliberately not written.

I chose to recompute the plan on demand instead of maintaining it incrementally. An incremental
plan is faster and it is a cache, with all the invalidation bugs that implies — a mute that forgets
to trigger a recompute means someone keeps receiving a dead stream. Recomputation is O(publishers x
subscribers) which at meeting scale is microseconds, and it is called on change events, not per
frame. At webinar scale, with ten thousand view-only subscribers, this flips: the plan for a viewer
is identical for all viewers and should be computed once per cohort.

I chose hysteresis over raw loudness for active speaker detection, with three parameters — margin,
hold windows and a silence floor — rather than a single threshold. Each one blocks a specific
failure: the floor stops a silent room from spotlighting background noise, the margin stops two
people at similar volume from oscillating, and the hold stops a cough. The cost is roughly a
hundred and fifty milliseconds of latency before the spotlight moves, which users read as stability
rather than lag. I would tune the hold down for a two-person call, where oscillation is impossible.

I chose one lock for the whole meeting rather than per-participant locks. Every mutation here
touches the roster, the roster is what the routing plan reads, and the critical sections contain no
I/O — so finer granularity would buy lock-acquisition overhead and a lock-ordering problem in
exchange for nothing. A meeting is also naturally small; the contended object in a real deployment
is the server-wide meeting registry, not one meeting.

I chose to reassign the host on departure rather than letting a meeting run unmoderated. A meeting
whose host dropped off has nobody who can admit the person still in the lobby, mute the person
whose dog is barking, or end it. Promotion prefers a co-host and falls back to the longest-present
participant, which is deterministic and explainable to a user. The alternative — ending the meeting
when the host leaves — is defensible for a webinar and hostile for a stand-up.

I chose to check meeting state before permissions in `end`. An ended meeting has an empty roster, so
the permission check would raise "you are not in this meeting", which is technically true and a
terrible error message for "the meeting is over."

## Concurrency and failure modes

The shared mutable state is the roster, the lobby, the current sharer, the state field and the
listener list, all guarded by the meeting's `RLock`. It is re-entrant because `remove` calls
`leave`, both of which need the lock; the alternative is an underscore-prefixed unlocked twin of
every method, which is a real option and more code. Admission is the contended operation, and the
capacity check and the roster insert are in the same critical section — the demo runs four threads
racing to admit twelve guests into a four-seat meeting and asserts exactly three are admitted (the
host holds the fourth seat) and nobody twice, which fails immediately if the check and the insert
are split.

Callbacks and routing both happen outside the lock. `_emit` copies the listener list under the lock
and iterates outside it; `routing_plan` snapshots participants and streams under the lock and calls
the router outside. Both matter because listeners and routers are extension points and extension
points are eventually slow.

What still breaks. A participant who leaves between the roster snapshot and the plan's use still
appears in that plan — harmless, since the next recompute fixes it, but a real system has to
tolerate forwarding to a departed subscriber for one interval. Audio energies come from clients, so
a malicious client can claim to be loud and steal the spotlight; the mitigation is server-side
measurement or at least clamping, and it is worth naming. The downlink budget is a static
per-participant number here — in reality it is an estimate that changes every few seconds, and a
plan computed against a stale estimate is exactly how a call degrades. Lock-then-unlock races
around `lock()` and `admit()` mean an admit can be accepted a microsecond before a lock, which is
by design: the lock stops new admissions, it does not roll back completed ones.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Somebody coughs, or puts down a mug, while another person is mid-sentence.
> "Spotlight whoever is loudest right now" passes every demo with two people taking clean turns and
> yanks the tile layout on every real call — the switch needs a margin, a consecutive-window hold
> and a silence floor, and a host pin has to override all of it without the detector going blind
> underneath.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- The meeting lifecycle is a state enum with a transition table, and roles and permissions are
  closed sets, not strings compared with `==` in each method.
- Join, lobby, admit and leave work, and an illegal action raises rather than quietly doing
  nothing.

### Senior — expected

- Active speaker detection has hysteresis, and the candidate can name what each parameter blocks:
  the floor stops a silent room spotlighting noise, the margin stops oscillation, the hold stops a
  cough.
- The capacity check and the roster insert are one critical section, so concurrent admits cannot
  overfill; a refused admit puts the person back in the lobby.
- Permissions are a swappable table, so webinar and meeting share every moderation method
  byte-for-byte — including the subtle one, that unmuting *yourself* is a permission a webinar
  audience lacks.
- The host leaving triggers a deterministic reassignment; a meeting is never left with nobody who
  can admit or end it.

### Staff — differentiators

- Can compare mesh, SFU and MCU in terms of who pays what — client uplink, server CPU, per-viewer
  customisation — and says why an SFU with simulcast is what ships.
- Recomputes the routing plan as a pure function rather than maintaining it incrementally, and
  states the reason as cache invalidation: a mute that forgets to recompute leaves someone
  receiving a dead stream. Also names where that flips — ten thousand identical webinar viewers.
- Points out that audio energies come from clients and are therefore attacker-controlled, and that
  the downlink budget is really a bandwidth estimate that moves every few seconds.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Modelling the roster and stopping. Membership is the easy half; the interviewer wants to know what
happens to the media, and "the server forwards it" without an SFU-versus-MCU-versus-mesh comparison
is not an answer.

Scattering permission checks as `if role == HOST` through every method. Roles change, products
differ (meeting versus webinar), and a table lookup behind an interface is both shorter and the
thing that makes the second product free.

Making the active speaker whoever is loudest in the current window. It flickers constantly, and
anyone who has used a conferencing product will recognise the bug from the description alone.

Forgetting that a screen share must be exclusive and handed over deliberately. Two simultaneous
shares is a UI with no answer for which one to display, and silently stealing a share from a
colleague mid-presentation is worse than an error.

Sending every stream to every participant at full quality. That is mesh with extra steps: it
ignores that a phone on cellular cannot decode nine 2000 kbps streams, and it is why simulcast and
per-subscriber layer selection exist.

Treating the waiting room as a boolean on the participant instead of a separate collection. Then
every roster iteration has to remember to filter, and the one that forgets leaks an unadmitted
person into the routing plan.

Letting the meeting continue with no host after the host leaves. Nobody can admit, moderate or end
it, and it will sit there until the server times it out.

Allowing state transitions without a table. Ending an ended meeting, starting a live one, admitting
into a locked one — each of these becomes a separately-discovered bug rather than a single rule.

## Follow-up questions

1. **How would you scale one meeting past what a single SFU can forward?** Cascade: multiple SFUs
   peered together, each holding a subset of participants, forwarding only the streams remote nodes
   actually subscribe to. `MediaRouter` remains the interface; the plan gains a "which node owns
   this publisher" dimension, and the active speaker has to be agreed across nodes.
2. **How do you handle a participant whose bandwidth collapses mid-call?** The downlink budget is
   an input, so a congestion controller updating it and triggering a recompute is the whole
   mechanism — the SFU drops to a lower simulcast layer and then drops tiles. This is why the plan
   is recomputed rather than cached.
3. **How would you add breakout rooms?** A breakout is a child `Meeting` sharing the parent's
   participant identities, with membership moves between them and roles remapped on entry. The
   interesting part is that the host must be able to broadcast into all breakouts, which is a
   cross-meeting fan-out the current design does not have.
4. **How do you record the meeting?** A recorder is a `MeetingListener` for events plus a
   subscriber in the routing plan that receives every stream at high quality — effectively an MCU
   for one consumer. Modelling it as a participant rather than a special case means permissions,
   layouts and active speaker all apply to it for free.
5. **How do you stop a client from lying about its audio energy?** Measure server-side on the
   forwarded audio, or use the RTP audio-level header extension and treat the client value as a
   hint that is clamped and rate limited. Any spotlight algorithm driven purely by client claims is
   exploitable.
6. **What happens when the host's connection drops rather than them leaving deliberately?** You
   cannot distinguish the two immediately, so a disconnect starts a grace period before host
   reassignment; if they return within it, they get the role back. That grace period is why the
   reassignment rule must be deterministic and reversible.
7. **How would you implement "mute everyone on entry" and other meeting policies?** They are
   defaults applied at admit time, and they belong on the policy object rather than in `admit` —
   the same seam that already separates the webinar product from the meeting product.
8. **How do you support a phone dial-in participant?** They have no video and cannot decode
   multiple streams, so they need a per-participant topology: an MCU mix for them, an SFU for
   everyone else. Because the router is per-meeting today, that is the change I would make first —
   make the topology a property of the subscriber, not the room.

## Complexity

The SFU plan is O(P x S) where P is participants and S is streams, with a sort of S log S per
subscriber to rank screen share and spotlight first; mesh is the same shape without the ranking;
MCU is O(P + S). Admission, promotion, mute and screen share are O(1) under the lock, except host
reassignment which is O(P). Active speaker detection is O(P) per audio window with O(1) state — the
hysteresis is three scalars, not a history buffer. Space is O(P) for the roster and lobby and
O(P x S) for the materialised plan, which is the one term worth watching in a large webinar and the
reason the follow-ups suggest computing one plan per viewer cohort.

## Run it

```bash
python3 problems/video-conferencing/solution.py
```

The demo starts a meeting, parks three guests in the waiting room and admits two, refuses an
attendee's attempt to mute someone and then permits it after promotion to co-host, shows the same
code under `WebinarPolicy` refusing an attendee's self-unmute, hands a screen share from one person
to another, moves the spotlight only after a speaker leads for three consecutive windows and
ignores a one-window cough, prints the SFU's per-subscriber layer choices under a real downlink
budget, compares SFU, mesh and MCU costs at three and eight participants, reassigns the host on
departure, and races four threads to fill the last seats of a capacity-four meeting.
