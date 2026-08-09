# Chat Room

> Participants who know nothing about each other, a mediator that knows everything, and the three
> ticks that say whether the message arrived.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/chat-room)

## Problem

You are designing the server side of a chat product. Users join rooms, post messages that everyone
else in the room sees, and send one-to-one direct messages. The client shows a tick when the server
took the message, two ticks when it reached the other device, and blue ticks when it was read.
Scrolling up loads older history a page at a time. Someone is always offline, and when they come
back they expect to find what they missed.

The structural question is who holds the references. If every participant keeps a list of the other
participants in the room, then joining a room of fifty people is fifty mutations, leaving is fifty
more, and a bug in one participant's list means one person silently stops receiving messages. The
Mediator pattern exists for exactly this shape: participants hold a reference to the server and to
nothing else, the server owns membership, and adding a bot or an audit logger is adding one more
colleague rather than editing everyone.

Two things then get interesting. Delivery receipts are per (message, recipient), not per message —
a room message of thirty people has thirty independent states, and they advance monotonically, so a
`DELIVERED` ack that arrives late over a flaky connection must not undo a `READ`. And history
pagination has to be cursor-based rather than offset-based, because a chat room is the canonical
case of new rows arriving at the head while a reader is paging backwards, and offsets in that
situation produce duplicates that users see and report.

## Requirements

### Functional

1. Register participants and route all traffic through a single mediator; participants hold no
   references to each other.
2. Create rooms, join and leave them, and broadcast a message to every member except the sender.
3. Send direct messages between two users, in a thread created on first use, invisible to everyone
   else and reachable by either ordering of the pair.
4. Track a delivery receipt per (message, recipient) advancing SENT to DELIVERED to READ, and never
   backwards.
5. Queue messages for offline participants and replay them on reconnect, without losing receipts.
6. Enforce membership on both writes and reads: a non-member can neither post to a room nor page
   its history.
7. Paginate history newest-first with a cursor, stable against concurrent appends.
8. Run every message through an ordered interceptor chain that may rewrite it, reject it loudly, or
   drop it silently.

### Non-functional

Fan-out must not serialise: two busy rooms have independent locks, and the registry lock is held
only for dictionary work. Callbacks into participants happen outside every server lock, because
clients legitimately call back into the server — an auto-ack, a bot reply — and holding a lock
across that is an immediate deadlock with an `RLock` merely hiding it. Sequence numbers must be
unique and monotonic per thread under concurrent senders. Message objects are immutable once
accepted, so a receipt referring to one by id can never be looking at rewritten text.

### Out of scope

Transport: websockets, reconnection, heartbeats, and the fact that a real `on_message` is a socket
write that can block. Persistence — history here is a list in memory, and a real one is a paginated
table with an index on (thread_id, seq). Media attachments, threading/replies, reactions, edits and
deletes (the design note is that an edit is a new message superseding an old one, which is why
`Message` is frozen). End-to-end encryption, which would move the interceptor chain to the client.
Typing indicators and presence propagation to other users.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Presence` | Closed set: online, away, offline. Offline is what triggers queueing. |
| `MessageKind` | Room, direct or system message. |
| `DeliveryState` | The three ticks: SENT, DELIVERED, READ. |
| `Message` | Immutable accepted message with a per-thread sequence number and parsed mentions. |
| `Receipt` | Mutable per-recipient state with a monotonic `advance`. |
| `Page` | A slice of history plus the cursor for the slice before it. |
| `Participant` | Abstract colleague: knows its id and the server, nothing about other users. |
| `InMemoryClient` | Concrete participant that stores its inbox and auto-acks delivery. |
| `EchoBot` | Second participant implementation; replies to mentions through the mediator. |
| `MessageInterceptor` | Interface run before acceptance: rewrite, reject or drop. |
| `MentionAnnotator` | Parses `@name` tokens into structure the server can route on. |
| `ProfanityMask` | Rewrites offending text in place rather than rejecting. |
| `MaxLengthPolicy` | Rejects oversize messages with `MessageRejectedError`. |
| `BlockList` | Silently drops a blocked sender's messages (shadow-ban). |
| `Thread` | Append-only history, per-thread sequence counter, cursor pagination, own lock. |
| `ChatServer` | The mediator: users, threads, receipts, offline queues, fan-out. |
| `direct_thread_id` | Canonical order-independent id for a DM pair. |
| `FakeClock` | Monotonic test clock so every message has a distinct timestamp. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

A participant's only outbound edge is the server. It never learns who else is in a room and never
learns when membership changes, so nothing below hands a caller a reference to another participant.

**One obligation on the caller's side, up front:** `Participant.on_message` is invoked **on the
sender's thread**, outside every server lock. It may re-enter the server (an auto-ack, a bot
reply) and that is supported. It must **not block** — a real socket write to a stalled client
stalls the sender — and it must **not raise**: an exception escapes into the middle of fan-out, so
recipients after the thrower silently receive nothing and the sender's `send_to_room` fails for a
message that some people already have. There is no per-recipient isolation here.

### `register(participant) -> Participant` / `set_presence(user_id, presence) -> int`
`set_presence` returns how many queued messages were flushed. It is **non-zero only on the
offline-to-online edge** — going online from `AWAY` flushes nothing, because nothing was queued.
Flushed messages are replayed through `on_message` exactly as if they had arrived live, so their
receipts advance normally and nothing is lost.

### `create_room(room_id) -> Thread` / `join(user_id, room_id)` / `leave(user_id, room_id)`
- `join` is **idempotent** — joining a room you are already in is a silent no-op. `leave`
  is **not**, and **raises** `NotAMemberError`. The asymmetry is deliberate: a duplicate join is a
  retried client, a duplicate leave is a client that has lost track of its own state.
- **Guarantees** join and leave each post a system message into the thread, so membership changes
  appear in history and occupy sequence numbers.
- **Raises** `DuplicateRoomError`, `UnknownRoomError`, `UnknownUserError`.

### `send_to_room(sender_id, room_id, text, *, intercept=True) -> Message | None`
- **Caller must** be a member. **Raises** `NotAMemberError` — enforced on the write, not just the
  read.
- **Guarantees** delivery to every member **except the sender**. The sender gets no callback and no
  receipt row of their own.
- **Guarantees** a receipt row exists for every recipient **before** any delivery is attempted, so
  an offline recipient reads `SENT` rather than being absent from the sender's UI.
- **Guarantees** the accepted `Message` is frozen. A receipt referring to it by id can never be
  pointing at text that was later rewritten.
- **Returns `None` when an interceptor dropped the message.** That is a shadow-ban and it is
  deliberately indistinguishable from success on the sender's side — do not treat `None` as an
  error, and do not surface it. Contrast with `MessageRejectedError`, which is a contract violation
  the sender is *meant* to see.
- **Recipients are snapshotted at send time.** Someone who joins a millisecond later gets nothing
  and has no receipt row for that message; someone who leaves in the same window may still get one
  callback.
- A dropped message still burns its sequence number. Gaps in a thread's sequence are legal and
  cursors tolerate them.

### `send_direct(sender_id, recipient_id, text) -> Message | None`
- **Guarantees** the thread id is derived from the sorted pair, so `(ada, bob)` and `(bob, ada)`
  are the same conversation with one shared history and one sequence counter. The thread is created
  on first use.
- **Guarantees** it is a two-member thread: nobody else can read it, page it, or receive it.

### `mark_delivered(user_id, message_id) -> bool` / `mark_read(user_id, message_id) -> bool`
- **Guarantees** receipts advance **monotonically** — `SENT` to `DELIVERED` to `READ` — and never
  backwards. A `DELIVERED` ack that overtakes a `READ` over a flaky connection is discarded, not
  applied. This is the whole reason receipts have an `advance` method rather than a settable field.
- **Returns `False` for two different situations** that share one signal: there is no such receipt
  (unknown message, or a user who was not a recipient), and the advance was refused as a
  regression. If you need to tell them apart, read `receipts(message_id)` first — but do not
  check-then-act, because another ack can land between the two calls.

### `history(user_id, thread_id, limit=20, before=None) -> Page`
- **Caller must** be a member. **Raises** `NotAMemberError` — membership is enforced on reads as
  well as writes, so leaving a room ends access to its past.
- **Guarantees** newest-first, and **cursor** paging rather than offsets: pass the previous page's
  `next_cursor` as `before`. A message arriving mid-scroll does **not** shift the meaning of a
  cursor, so page two is byte-identical whether or not the room was busy. `has_more` and a `None`
  cursor mark exhaustion.

### Read-only views

`members(room_id)` and `receipts(message_id)` return fresh copies and are point-in-time snapshots
of a moving room — never check membership and then send; let `send_to_room` do the refusing.
`receipt_summary` is a display string, not a parseable interface. `unread(user_id)` scans every
receipt in the server and is O(total receipts) — it is a demo affordance, not something to call per
keystroke. `pending_offline(user_id)` reports the offline backlog, which is **unbounded**: a user
away for a week accumulates every message addressed to them.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — rooms are sets of participants, broadcast inline

`rooms: dict[str, set[Participant]]`, and `broadcast` loops the set calling
`participant.on_message(text)`. Nobody holds a reference to anyone else, which is already the
mediator's main win.

**What breaks.** A `str` has no identity and no order. Two members' clients render the same two
lines in opposite orders, and "delivered to 3 of 5" cannot be expressed because there is nothing
to key a receipt on. An offline member simply misses the message.

### V2 — frozen `Message`, per-thread `seq`, receipts

`Thread` is append-only with its own counter, so ordering is per thread and pagination never has
to filter. `_fan_out` creates a `Receipt` for *every* recipient before delivering — an offline
user is `SENT`, not missing — and queues offline members for `set_presence` to replay.

**What breaks.** The fan-out loop calls `on_message` while holding the server lock, and
`InMemoryClient.on_message` auto-acks straight back into `mark_delivered`. An `RLock` lets that
same-thread re-entry pass and hides the bug, right up until `EchoBot` replies through the mediator
and a second room's fan-out is stuck behind one slow client.

### V3 — resolve under the lock, deliver outside it

`_fan_out` builds its `targets` list under the server lock, writes the receipts there, then loops
`on_message` with the lock released; `set_presence` pops the backlog inside and replays outside.
Each `Thread` carries its own lock, so two busy rooms do not serialise.

**What breaks.** Delivery is fine; reads are not. Paging history by offset shows a duplicate the
moment a message arrives between page one and page two — the bug every infinite scroll ships once.

### V4 — cursor pages and an interceptor chain

`Thread.page` walks backwards from `before` exclusive, using `bisect` over a parallel `_seqs` list
to find the cursor in O(log n), so a concurrent append cannot shift the window. `_publish` runs an
ordered `MessageInterceptor` chain before acceptance: `ProfanityMask` rewrites, `MaxLengthPolicy`
raises, `BlockList` returns `None` and the sender is never told.

**What it costs.** `Message` is frozen, so every rewrite allocates a new one, and a dropped
message burns its sequence number — history legitimately jumps from seq 6 to seq 8. The offline
queue and the receipt table are both unbounded in memory, and fan-out outside the lock means a
member who joins mid-broadcast may or may not receive that message.

## Design patterns

**Mediator** is the reason this problem exists. `ChatServer` is the mediator and `Participant` is
the colleague. A participant's only outbound edge is `self.server`; it never learns who else is in
the room, and it never learns when membership changes. Joining a room of fifty is one set insert
rather than fifty list mutations, and the routing rule — "everyone in the room except the sender" —
lives in exactly one method. The demo makes the payoff concrete by registering an `EchoBot`
alongside three human clients: the bot receives and replies through the same two methods the humans
use, and no existing class knows a bot exists.

**Observer** is the delivery half. `_fan_out` pushes to each recipient's `on_message`, with the
deliberate refinement that offline participants get a queue entry instead of a callback and their
receipt is still created. That is what makes an offline user's message read `SENT` in the sender's
UI rather than being absent entirely.

**Chain of Responsibility** is the interceptor pipeline. Each `MessageInterceptor` sees the message
the previous one produced and returns a possibly rewritten message, raises to reject, or returns
`None` to drop. The three behaviours are genuinely different products — masking keeps the message,
a length cap is a contract that should fail loudly, and a shadow-ban must look like success to the
sender — and having all three expressible in one interface is the test that the seam is right.
Order is explicit at construction: reject before rewriting, so a long message is refused before
anyone spends CPU masking it.

**Composite-free reuse of one history type.** Rooms and direct conversations are both `Thread`. A
DM is a two-member thread with a canonical id derived from the sorted pair, which means pagination,
sequence numbers, receipts and system messages are written once. Making DMs a separate code path is
the most common way this design doubles in size for no benefit.

## Key decisions and trade-offs

I chose the Mediator over participants holding peer references, and it is not a close call for a
chat product. Peer references make membership changes O(members) mutations across objects with
independent locks, which is where the "one user stopped receiving messages" bug lives. The cost is
that `ChatServer` is a large class and a single point of contention — which is why its locking is
two-tier and why the fan-out loop runs outside the registry lock. If the room count grew past what
one process could hold, the mediator would shard by thread id, and the participant API would not
change.

I chose per-recipient receipts over a single per-message status. A room message has as many states
as it has members and a sender's UI genuinely wants "delivered to 12 of 30." The cost is a receipt
row per (message, recipient), which for a large room is the dominant memory term — real systems cap
it, showing exact ticks in DMs and small rooms and aggregate counts in large ones. I would make
that switch at the point where a room crosses a few hundred members.

I chose cursor pagination over offsets, keyed on a per-thread sequence number rather than a global
one or a timestamp. Offsets shift when a message arrives mid-scroll and the reader sees a
duplicate; timestamps collide and are not unique under concurrency. A per-thread counter is
monotonic, dense enough for `bisect` to find in O(log n), and stays valid as other threads grow.
The demo asserts this directly: it posts a new message between two page requests and shows page two
is byte-identical either way.

I chose to call back into participants outside every server lock. `InMemoryClient.on_message` calls
`server.mark_delivered`, and `EchoBot.on_message` calls `server.send_to_room` — both re-enter the
server from inside the delivery loop. Holding `_lock` across the callback would deadlock on the
bot's re-entrant send from another thread, and using an `RLock` to make it "work" on one thread
would merely hide the problem until it happened in production. The cost is a window where a
participant unregisters between the snapshot and the callback, which is the standard fan-out race
and is benign here.

I chose to burn a sequence number when an interceptor drops a message. The alternative is
allocating the sequence after the chain, which is tidier but means the id and the sequence come
from different points in time and a rewrite that inspects `seq` cannot. Gaps in the sequence are
harmless for a cursor — `bisect` does not care — and a gap is honest: something was there and was
removed.

## Concurrency and failure modes

The shared mutable state is the four registries on the server (users, threads, receipts, offline
queues) and, inside each `Thread`, the history list and its sequence counter. The server lock
guards the first group; each thread's own `RLock` guards the second. That split is what lets two
busy rooms append concurrently — the demo runs three threads posting a hundred messages each into
one room and asserts three hundred and three unique, monotonically ordered sequence numbers, which
would fail immediately if `next_seq` and `append` were not each atomic.

`Receipt.advance` is monotonic by construction, so the ordering of acks over an unreliable network
does not matter: a `DELIVERED` that overtakes a `READ` is dropped rather than regressing the state.
The demo asserts exactly that case, because it is the one real-world race that a naive
`receipt.state = state` assignment gets wrong every time.

What still breaks. A participant that unregisters between `_fan_out`'s snapshot and the callback
still receives one message; the alternative is holding the lock across delivery, which is worse. An
`on_message` that blocks — a real socket write to a stalled client — blocks the sender's thread,
which is why the docstring says it must not, and why production puts a per-connection outbound
queue behind it. The offline queue is unbounded: a user offline for a week accumulates every
message, and the fix is a cap plus a "load from history since seq" path on reconnect, which
`Thread.since` already supports. Everything is in memory, so a restart loses history and every
undelivered queue. And `unread` scans all receipts, which is fine for a demo and is a per-user
index in anything real.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A `DELIVERED` ack for a message the recipient has already read, arriving late
> over a reconnecting mobile connection. A plain `receipt.state = state` turns the blue ticks back
> to grey, in front of the user, and it happens on every flaky network — not in a test.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Rooms, membership and broadcast work, and participants route through the server rather than
  holding references to each other.
- Messages are objects with a kind and a state enum, not tuples with a `read` flag.

### Senior — expected

- Receipts are per (message, recipient), not per message, and advance monotonically so an
  out-of-order ack cannot regress the state.
- Offline recipients get a queue entry and **still get a receipt row**, so the sender's UI shows
  `SENT` rather than nothing.
- Pagination is cursor-based on a per-thread sequence number, so a message arriving mid-scroll does
  not duplicate a row for the reader.
- Callbacks into participants happen outside every server lock, and the candidate can say why: a
  bot replying from inside the delivery loop re-enters the server.

### Staff — differentiators

- Notices that a DM is just a two-member thread with a canonical pair id, and refuses to write a
  second code path for it.
- Names the fan-out snapshot race — a participant that leaves between the snapshot and the callback
  still receives one message — and argues that holding the lock across delivery is worse.
- Points at the two unbounded structures, the offline queue and the per-recipient receipt table,
  and says where they stop working: a week-long absence, and a room of a few hundred members where
  exact ticks have to become aggregate counts.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Giving every participant a list of its peers. It works for three users in an interview and it is
the wrong shape: membership changes become fan-out, and the routing rule ends up duplicated in
every client.

Calling participant callbacks while holding the server lock. It works right up until a client calls
back into the server — an ack, a bot reply, a read receipt — and then it deadlocks, or it silently
serialises the whole server behind the slowest client.

One delivery status per message. It cannot express "delivered to 12 of 30," and it forces a wrong
answer the moment one recipient is offline.

Letting receipts move backwards. Acks arrive out of order on mobile networks constantly; without a
monotonic `advance`, blue ticks flicker back to grey and users file bugs.

Offset pagination. `LIMIT 20 OFFSET 40` against a table that is growing at the head is the standard
duplicate-messages-while-scrolling bug.

Building direct messages as a separate subsystem. They need the same history, the same receipts,
the same pagination and the same sequence numbers; making a DM a two-member thread is a few lines
and removes an entire parallel code path.

Dropping messages for offline users, or queueing them without creating a receipt. Both produce a
sender UI that is lying — the first about delivery, the second about the message existing at all.

Making the interceptor a boolean `is_allowed`. Masking and shadow-banning are both real
requirements and neither is expressible; returning a message, raising, or returning `None` covers
all three cases in one signature.

## Follow-up questions

1. **How do you scale past one process?** Shard threads across servers by thread id and put a
   session registry in front, so a message routes to the server owning the room and then to the
   servers holding each recipient's connection. The `Participant` interface becomes a remote proxy
   and everything else survives; the hard part is that presence and offline queues become shared
   state.
2. **How would you support read receipts in a thousand-member room?** Stop storing per-recipient
   rows and store a per-user "last read seq" per thread instead. Unread count becomes
   `latest_seq - last_read_seq`, which is O(1) and constant space, at the cost of not knowing
   exactly who read a specific message.
3. **What happens when a user is offline for a week?** The queue must be capped. Store a per-user
   last-delivered sequence per thread and, on reconnect, replay from history via `Thread.since`
   rather than from a queue — the queue becomes an optimisation for short disconnects.
4. **How do you handle message ordering between two senders?** The server assigns the sequence, so
   there is a total order per thread and all clients converge on it. What you cannot do is preserve
   causal order across threads, which is why `seq` is per thread and any cross-thread ordering has
   to come from timestamps and be treated as approximate.
5. **How would you add edit and delete?** Keep `Message` immutable and append a tombstone or a
   revision that names the superseded id; clients render the latest revision. That preserves the
   cursor, the receipts and the audit trail, all of which mutation in place destroys.
6. **How do you add typing indicators without hammering the room?** They are ephemeral events that
   never touch history: a separate fan-out path with no receipt, no sequence number and client-side
   debouncing. The important design point is that they must not go through `Thread.append`.
7. **How do you rate limit a spammer?** Add a rate-limiting interceptor to the chain — it already
   has the sender id and can raise `MessageRejectedError`. That is the test of whether the chain is
   the right abstraction, and it is: no other class changes.
8. **How do you deliver a message exactly once to a reconnecting client?** You cannot, so make
   redelivery harmless: the client dedupes by message id, and the server replays from the last
   acked sequence. That is the same at-least-once conversation as any queue, with the id playing
   the role of the idempotency key.

## Complexity

Sending to a room is O(M) in members — one receipt insert and one callback each — with the thread
lock held only for the O(1) append. Direct messages are O(1). A page of history is O(log n) to
locate the cursor by `bisect` plus O(limit) to slice. Join, leave and presence changes are O(1)
apart from the offline drain, which is O(queued). `unread` is O(total receipts), which is the one
operation that should be an index in production. Space is O(messages) per thread, O(recipients) per
message for receipts, and O(queued) per offline user.

## Run it

```bash
python3 problems/chat-room/solution.py
```

The demo builds a four-member room including a bot, broadcasts through the mediator and watches
receipts advance to READ while rejecting a late DELIVERED, takes a user offline and replays their
backlog on reconnect, exchanges direct messages invisible to the room, runs the interceptor chain
through masking, loud rejection and a shadow-ban, pages a twenty-five message history three ways
with a cursor that survives a concurrent append, and finishes with three threads posting into one
room to prove sequence numbers stay unique and ordered.
