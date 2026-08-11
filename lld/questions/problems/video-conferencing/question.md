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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
