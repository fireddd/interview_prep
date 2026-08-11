# Extensions — Chat Room

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Slow mode *(SDE-1)*

**Ask.** A moderator turns on "one message every 30 seconds" for a room — the feature every large
chat product ships.

**Requirements.**
1. Per-room, per-sender cooldown, configurable by a moderator.
2. A rejected message tells the sender how long is left.
3. No new dependencies: no injected clock, no new state on `Thread` or `Participant`.

**Contract delta.** None. Rejection is `MessageRejectedError`, which `send_to_room` already
documents as the loud failure a sender is meant to see.

**Why this tier.** It is a fifteen-line `MessageInterceptor` — the chain already hands each
interceptor the sender id and thread id, which is exactly the key a per-room cooldown is scoped by.
It needs no clock either: `Message.sent_at` is stamped by the server before the chain runs, so the
cooldown reads the message's own timestamp.

What makes it more than a dictionary lookup is *where in the chain it goes*, and both placements
are observable:

- **Slow mode runs last**, so a message rejected by `MaxLengthPolicy` never reaches it — a typo
  that blows the length cap does not burn the sender's 30 seconds.
- **`BlockList` runs before it**, so a shadow-banned sender never sees a slow-mode rejection. If it
  did, slow mode would be an oracle: post twice, and the error tells you whether your first message
  was silently dropped. A shadow-ban that can be detected is not a shadow-ban.

Solution: [`extension_1_slow_mode.py`](extension_1_slow_mode.py)

## Extension 2 — Bounded backlog and resume-from-sequence *(Senior)*

**Ask.** The offline queue is the design's one unbounded structure: a user away for a week
accumulates every message addressed to them, in server memory. Cap it, and let a reconnecting
client recover what it missed.

**Requirements.**
1. Bound the memory a disconnected user can consume.
2. On reconnect, deliver everything missed, exactly once, in order.
3. Do not replay history when nothing was actually lost.

**Contract delta.** None on the server — `pending_offline` behaves exactly as before.

**Why this tier.** The interesting judgement is *where the bound goes*. A dropped TCP connection is
not a presence change: the server keeps calling `on_message` because as far as it knows the
participant is `ONLINE`. Presence lags reality by however long a heartbeat takes to fail, and every
message in that window is handed to a socket nobody is reading. So the memory to bound is the
**client's inbound buffer**, not `ChatServer._offline` — and `Participant` is the seam.

Then two recovery paths, chosen by whether anything was genuinely lost: a short blip fits in the
buffer and is flushed from it (no I/O, no history read); a long one overflows, and the overflow is
recorded *per thread*, so only threads that actually lost something pay for a replay. Replay walks
`history()` backwards with the cursor until it reaches the client's last sequence — pagination used
for its real purpose rather than for scrollback.

Solution: [`extension_2_resume.py`](extension_2_resume.py)

## Extension 3 — One merged timeline *(Staff)*

**Ask.** A single scrolling feed of everything that happened to you — rooms, DMs, system notices —
the way a phone's notification list reads.

**Requirements.**
1. One list across all threads.
2. It must feel chronological.
3. It must not reorder under the reader.

**The tension.** `solution.py` is explicit that a total order exists *per thread and nowhere else*:
`seq` is per thread, and any cross-thread ordering "has to come from timestamps and be treated as
approximate". Cursor pagination is built on that per-thread counter precisely because timestamps
are not unique under concurrency.

So a merged timeline must key on `sent_at` — a field the contract stamps but never promises is
comparable across threads. Worse, `sent_at` order is not *arrival* order: fan-out is one thread of
control per send, one room's channel can fall behind while another keeps up, and the offline flush
replays a week of messages carrying week-old timestamps. The client is therefore handed two
requirements that cannot both hold:

1. **Chronological** — sorted by time.
2. **Append-only** — nothing is ever inserted above what the reader has already seen. A feed that
   splices a row in above the thumb is the bug users describe as *"it jumped"*.

Sorting on every render satisfies (1) and breaks (2). Appending in arrival order satisfies (2) and
breaks (1). Waiting until every thread has been heard from satisfies both and never terminates.
Pick a resolution, state the window you are willing to reorder within, and make the late arrival
that falls outside it visible rather than silently misplaced.

Solution: [`extension_3_merged_timeline.py`](extension_3_merged_timeline.py)
