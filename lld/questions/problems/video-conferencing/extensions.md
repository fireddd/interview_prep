# Extensions — Video Conferencing

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **`MediaRouter.plan()` is a
pure function** — inputs to a `RoutingPlan` value object, no sockets, no mutation — which is why
a new topology is a class and not a refactor. And **the `Meeting` is the only mutable truth**:
the roster, the lobby and the share slot live behind one lock, and `routing_plan()` is recomputed
from them on demand, so anything that wants to know "what is happening right now" must ask the
meeting rather than keep a copy.

## Extension 1 — Gallery layout and an interpreter seat *(SDE-1)*

**Ask.** Ship a gallery view: equal-sized tiles, paged, where the active speaker changing does
*not* re-render the grid. Then reserve a slot in that grid for a sign-language interpreter who
must stay visible no matter who is talking, and give that seat a permission table of its own.

**Requirements.**
1. Every camera tile a subscriber receives is at the **same** quality layer — chosen as the best
   layer that fits `remaining_budget / tiles`. No tile is HIGH while its neighbour is LOW.
2. A tight downlink degrades all tiles together rather than dropping some and keeping others at
   full quality. Audio is never paged out and never dropped.
3. `always_visible` ids sort ahead of everyone and survive paging, even when the page is full.
4. The spotlight may reorder tiles inside a page; it must not change a single layer.
5. Uplink accounting stays SFU-shaped: publish once, forward N times.

**Contract delta.** None for existing callers. `Meeting.__init__` already takes any `MediaRouter`
and any `PermissionPolicy`, and both new classes satisfy those ABCs unchanged. The only
observable difference is `RoutingPlan.topology == "GALLERY"`, and only for meetings that asked
for it.

**Why this tier.** This is the strategy seam working exactly as advertised, and the point of
doing it is what you notice on the way. `Role` is a **closed enum** you may not touch, so
"sign-language interpreter" has nowhere to live as a role — the extension models it as a pinned
participant the layout honours plus a reinterpreted `PRESENTER` row in a new table. That is the
honest answer at this tier: you get the behaviour without pretending you extended a sealed set.
The second thing you notice is that the core `SfuRouter`'s hysteresis fix is a *detection* fix,
not a *rendering* fix — under the core router a settled spotlight change still re-encodes the
grid. Gallery makes that a non-event by decoupling layer from spotlight entirely.

Solution: [`extension_1_gallery_layout.py`](extension_1_gallery_layout.py)

## Extension 2 — Breakout rooms *(Senior)*

**Ask.** Split a live meeting into child rooms and merge them back. A participant belongs to
**exactly one** room at a time, and every invariant the main room already enforces must survive
both the split and the merge.

**Requirements.**
1. A breakout room is a `Meeting` — same state machine, same policy, same router. Compose; do not
   subclass, do not fork the roster.
2. Moving is `main.leave(uid)` then `room.join(p)`, in that order, because `leave()` is what
   releases the share slot and triggers the core's successor promotion. A second assignment for
   the same person is refused.
3. The **host must not orphan the main room**: refuse to break the host out unless a successor is
   present, and let the core's own promotion rule do the handover when one is.
4. Roles are **room-scoped**. A room lead gets CO_HOST inside the child meeting only; merge
   restores the main-room role snapshotted at split time.
5. Screen share is per room: four simultaneous shares in four rooms is legal, two in one is not,
   and a sharer who breaks out leaves no stale flag behind in either room.
6. Mute state and capacity are exact across the round trip.

**Contract delta.** Additive — `Meeting` is untouched. New callers wrap a live meeting in a
`BreakoutManager`. Two things a caller must now understand. **`main.roster` is no longer
"everyone in the call"**: a broken-out participant is genuinely absent from it, and their streams
are absent from `main.routing_plan()`; ask `manager.everyone()` or `manager.room_of(uid)` instead.
And **`merge()` is not total** — it returns the ids it could not return to the main room, because
the main room can fill up during the split, and callers must handle a partial merge.

**Why this tier.** The one-room-per-participant rule is easy to state and easy to violate in four
different ways, all of which are state interacting with existing invariants rather than new
features. Moving someone is not a pointer swap: it is a `leave` whose side effects (share slot,
host succession) are exactly the ones you need, which is why the order matters and why the naive
"just update a room_id field" version silently leaves the main room with a phantom sharer and a
`host_id` pointing at someone who is not in the roster. The merge is where the design earns its
keep — roles have to be *restored*, not recomputed, because the breakout deliberately handed out
powers that must not follow anyone home.

Solution: [`extension_2_breakout_rooms.py`](extension_2_breakout_rooms.py)

## Extension 3 — Recording under consent *(Staff)*

**Ask.** Record the meeting. Consent is per participant and the governing *rule* is per
jurisdiction. Someone who joins at minute 4 has not consented to minutes 0–4. Someone who revokes
at minute 59 cannot un-record the first 59. Decide what the recording promises and what it must
refuse to capture.

**Requirements.**
1. Consent lives in an **append-only ledger** that answers `state_at(user, t)`, not a mutable
   boolean map. A `dict[str, bool]` cannot answer the only question the recorder actually asks.
2. Three jurisdiction rules as strategy objects — all-party, one-party, notice-and-opt-out — that
   disagree about the default for someone who has said *nothing*.
3. One invariant, enforced in one place: at any instant, user U has an open capture interval iff
   U is present **and** the rule permits capturing U at that instant. Joining, leaving, muting,
   sharing and consent changes all just re-sync.
4. Capture is per stream and per interval. `grant`/`deny`/`revoke` open and close intervals at
   `now` and **never rewrite a closed one**.
5. The recorder installs through `Meeting.add_listener()`. No core class is modified or subclassed.
6. Deterministic: a stepping clock, no sleeps, and asserts on real timestamps.

**Contract delta.** Three renegotiations, all visible to callers.

* **`Permission.RECORD` becomes necessary but not sufficient.** In the core, a role holding RECORD
  can record. Here `start()` also demands the jurisdiction rule be satisfied by the current
  roster, so a host with RECORD gets `ConsentRequiredError` in an all-party room. Callers that
  assumed "permission check passed ⇒ recording started" must handle a new error.
* **There is no "recording duration".** The artefact is a set of per-user `[start, end)`
  intervals; `manifest().captured_seconds` is a mapping, because two people in the same recording
  were legitimately captured for different windows. Any UI showing one number is lying.
* **Revocation is forward-only and the API says so.** `revoke()` closes open intervals at `now`
  and refuses to touch the past. The only lever over the past is `export(redact=[...])`, which
  omits those users' media from the shipped artefact while the manifest keeps the record.

**The tension.** A recording is a **durable artefact**; consent is a **revocable permission**.
They cannot both be absolute, and the naive API pretends they can. If consent is authoritative
over the whole artefact, one revoker at minute 59 destroys an hour of four other people's lawfully
captured work — consent becomes a veto over other people's data. If durability is authoritative,
consent is decorative: "you may withdraw at any time" means nothing once bytes exist.

**The resolution.** *Consent governs capture and distribution; it does not govern history.*
Capture is gated at write time, so nothing enters the artefact without a live consent covering it
at that instant — this is the part that makes the promise real, and it is why the mid-recording
joiner has literally zero bytes from before they granted, rather than bytes we promise not to
look at. Revocation stops future capture immediately and closes intervals rather than deleting
them. The escape hatch for the past is redaction at export: the revoker is removed from what
ships, and the manifest still records that they were captured and later revoked.

That last clause is the deliberate, arguable part. Deleting the audit trail alongside the media
would leave the system unable to answer "was I recorded, and for how long?" — which is the single
question a revoker most deserves a true answer to, and the one a compliance officer will ask
next. The cost we accept in exchange is real and we state it rather than hide it: a revoker's
bytes exist on disk between revocation and export. Pretending otherwise — a "delete" button that
schedules a job — is the failure mode that actually harms people, because it converts a known
limitation into an unfounded belief.

Solution: [`extension_3_consent_recording.py`](extension_3_consent_recording.py)
