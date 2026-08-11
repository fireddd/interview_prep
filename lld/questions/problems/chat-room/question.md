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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
