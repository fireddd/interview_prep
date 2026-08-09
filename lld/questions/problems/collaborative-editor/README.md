# Collaborative Editor

> Two people type into the same document at the same time, and both screens end up identical —
> which is one function, `transform(a, b)`, and a great deal of care around it.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/collaborative-editor)

## Problem

Alice and Bob have the same document open. The text is `the quick fox`. Alice puts her cursor
after `quick ` and types `brown `; at the same instant Bob selects `quick ` and deletes it. Both
edits were composed against the same document, both are legitimate, and neither user is going to
accept a spinner while the other one finishes. What has to be true is that after the dust settles
both screens show `the brown fox` — the same string, on every replica, no matter what order the
messages arrived in.

The naive approaches all fail in a way worth naming. Sending the whole document and last-writer-
wins loses one person's work. Locking the paragraph is the design people actually shipped in 2005
and it is why nobody used it. Sending diffs does not help, because a diff computed against one
state cannot be applied to another. What works is sending *intentions* — "insert `brown ` at offset
10", "delete the character at offset 4" — and rewriting an intention so it still means the same
thing on a document that has moved underneath it. That rewriting is operational transformation, and
`transform(a, b)` is the entire idea: return the version of `a` that, applied after `b`, produces
the same document that `b` applied after `a` would.

The property to state out loud is TP1: for any two concurrent operations, `apply(apply(S, b),
transform(a, b))` equals `apply(apply(S, a), transform(b, a))`. There are nine cases to get right
(insert/insert, insert/delete, delete/insert, delete/delete, and the identity cases), and a bug in
any one of them produces divergence that shows up only under a race you will never reproduce by
hand. So the demo does not assert convergence in prose — it applies two thousand randomised
concurrent pairs in both orders and checks the strings match, and then it builds three replicas,
delivers their traffic in three different interleavings, and checks all four documents agree.

## Requirements

### Functional

1. Represent edits as intention-carrying operations: insert text at an offset, delete a character
   at an offset, plus an explicit identity operation.
2. Implement `transform(a, b)` satisfying TP1 for every combination of operation types.
3. Extend transformation to sequences, so a client with several unsent edits can rebase them past
   an incoming remote edit and vice versa.
4. Provide a server that imposes a total order: transform each submission past everything
   committed since its base revision, apply it, and broadcast the transformed form.
5. Provide a replica that applies local edits immediately, keeps at most one operation in flight,
   buffers the rest, and reconciles incoming operations against both.
6. Converge: after all messages are delivered, every replica and the server hold the same text,
   regardless of delivery interleaving.
7. Move cursors across remote edits without transforming them as operations.
8. Support offline editing with a local buffer that flushes and rebases on reconnect.
9. Support undo by inverting the last local operation and transforming that inverse past
   everything applied since, and raise when undo runs past the beginning.

### Non-functional

Local edits must never block on the network: the local document is updated synchronously and
reconciliation happens later. The server must serialise transform-and-append atomically, because
two submissions transformed against the same history produce a document neither client will ever
agree with. Operations are immutable value objects, so a transformed operation is a new object and
the original stays valid for other transforms. Everything is deterministic — the randomised
convergence check is seeded — so a failure is reproducible.

### Out of scope

Rich text: attributes, formatting spans and the retain-based operation model that real editors
(Quill, ProseMirror) use, where an operation is a sequence of retain/insert/delete components
rather than a single positioned edit. Compression of operation sequences. Persistence, snapshots
and log truncation. Access control, presence UI, comments and suggestions. Peer-to-peer operation
without a central sequencer, which is the case where OT gets genuinely hard (TP2) and where CRDTs
are the better answer.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Operation` | Abstract intention with `apply` and `inverse`, carrying its offset and site. |
| `Insert` | Insert text at an offset; inverts to one delete per inserted character. |
| `Delete` | Delete one character, remembering it so the operation can be inverted. |
| `Noop` | Explicit identity, produced when concurrent deletes annihilate. |
| `InsertTieBreaker` | Interface deciding which of two same-offset inserts goes left. |
| `SiteOrderTieBreaker` | Lexicographic site id: total, clock-free, slightly unfair. |
| `LamportTieBreaker` | Logical timestamp then site id: fairer, needs a counter per operation. |
| `transform` | The nine-case transformation function; the whole design in forty lines. |
| `transform_sequences` | Sequence form: rebases two concurrent op lists past each other. |
| `transform_position` | Moves a cursor across an operation without transforming it as one. |
| `Document` | A string plus the ordered list of operations applied to it. |
| `Broadcast` | What the server sends: transformed operation, revision, origin site. |
| `OTServer` | Authoritative document, total-order history, per-site inboxes. |
| `Replica` | A client: local document, one in-flight op, a buffer, a cursor, an undo stack. |
| `settle` | Test helper that runs the network to quiescence before asserting convergence. |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

**The one guarantee everything else serves:** once every message has been delivered, the server and
every replica hold the **identical string**, regardless of the order or timing in which messages
were delivered. Not "eventually similar" — byte-identical.

Two obligations sit on the caller before any method below means anything:

- **A `Replica` is single-threaded.** It carries no lock, deliberately: one replica belongs to one
  user, driven by that user's keystrokes and that user's socket. Sharing one across threads is not
  slow, it is wrong. The server is the only object here that is safe under concurrency.
- **Broadcasts must be processed in the order the server produced them.** Delivery *timing* is
  entirely free — batch them, delay them, interleave replicas however you like. Delivery *order*
  per replica is load-bearing, because revision numbers and the acknowledgement-means-caught-up
  invariant both depend on it.

### `insert(pos, text) -> Operation`
- **Guarantees** the local document is updated **synchronously, before the call returns**. Typing
  never waits on the network; that is the entire premise.
- **The returned operation is the local form**, not what the server committed. Your op may be
  transformed on the way in, so do not compare it against what comes back on the wire — the echo of
  your own operation is an acknowledgement, not a diff.

### `delete(pos, length=1) -> list[Operation]`
- **Returns one operation per character**, all at the same offset — after the character at `pos` is
  removed its successor slides into `pos`. That is not an implementation leak, it is the contract:
  a ranged delete concurrent with an insert *inside* the range would have to split into two
  operations, and unit deletes make that case arithmetically impossible.
- **Cost you are opting into:** deleting a paragraph sends one message per character.
- **Raises** `InvalidPositionError` when the offset is past the end of the local document.

### `go_offline() / go_online() -> int`
`go_online` returns how many operations were composed while offline and starts draining them.
- **Guarantees** offline edits apply locally and are rebased past everything that happened
  meanwhile when the connection returns — no work is lost and no spinner appears.
- **The offline buffer is unbounded.** An hour of typing offline is an operation per keystroke, all
  resident. Nothing here caps it.

### `sync(count=None) -> int`
Pulls broadcasts and folds them into local state; returns how many were processed.
- **Guarantees** at most one operation is in flight at a time. This is **not** an optimisation you
  may tune away: an operation must be submitted against a revision the client has fully caught up
  to, and the acknowledgement of the previous one is the only proof of that. The API gives the
  caller no way to violate it.
- **There is no gap detection.** A lost broadcast is not detected and everything downstream of it
  is wrong. This contract assumes a reliable, ordered channel per replica.

### `undo() -> list[Operation]`
- **Guarantees** it is inverse-and-transform, **not** a snapshot restore. Undoing your insert
  removes exactly the characters you added and leaves everything a collaborator did in the meantime
  intact — the difference between a working undo and one that silently discards someone else's
  paragraph.
- **Returns the inverse operations actually applied**, which may be fewer than expected: an inverse
  that annihilates against a concurrent edit becomes an identity and is skipped.
- **Raises** `NothingToUndoError` when the local history is exhausted.
- **Not itself undoable.** An undo does not push onto the undo stack, so there is no redo in this
  contract.

### `submit(op, base_revision) -> Broadcast`
The server's whole job: impose a total order.
- **Guarantees** validate-transform-apply-append-broadcast is **one atomic step**. Two submissions
  transformed against the same history and then both appended is the failure that makes the
  server's document something no client will ever agree with.
- **Guarantees** the broadcast goes to **every** inbox including the originating site. Your own
  operation coming back is the acknowledgement.
- **Raises** `RevisionError` when `base_revision` is outside `[0, revision]`.

### Read-only views

`text` on a replica is its live local document — it is *ahead* of the server whenever anything is
outstanding, and that is correct, not a bug. `outstanding` is in-flight plus buffered in composition
order. `settled()` reports whether this replica has nothing in flight, nothing buffered and nothing
waiting in its inbox; it is a predicate for a test loop, **not** a barrier — it does not wait, and
another replica's traffic can unsettle it a moment later. `revision` and `text` on the server are
snapshots of a moving total order.

`cursor` is moved across remote edits by position mapping, never by transforming it as an
operation. A selection spanning a remote delete is **not** collapsed correctly here — a real and
visible gap, named rather than hidden.

## Design evolution

Start naive and let each version break under real pressure.

### V1 — send `(offset, text)`, server applies in arrival order

Each keystroke becomes an edit with an offset. The server applies whatever arrives to the
authoritative string and broadcasts it; clients apply what they receive.

**What breaks.** Take `"abc"`. Alice inserts `"X"` at 0; Bob concurrently deletes offset 2 — the
`c`. The server applies Alice, then Bob's *raw* delete at 2, which in `"Xabc"` is the `b`, giving
`"Xac"` while Bob's own client shows `"Xab"`. He deleted the wrong character and the documents
disagree forever, with nothing detecting it.

### V2 — transform each submission past the history since its base

`transform(a, b)` rewrites an operation for a state where `b` has already landed — nine cases,
including two deletes of the same character annihilating into `Noop`. `OTServer.submit` transforms
past `history[base:]`, applies, appends and broadcasts under one lock, so transform-and-append is
atomic.

**What breaks.** The client. Wait for the round trip and typing feels dead at 80 ms; apply locally
*and* apply the broadcast and your own operation lands twice.

### V3 — one operation in flight, buffer and rebase the rest

`_apply_local` updates the document synchronously and appends to `_buffer`; `_send_next` keeps at
most one operation on the wire, and your own operation coming back *is* the ack. A remote
broadcast goes through `transform_sequences` against `outstanding`, rebasing the unsent operations
in place.

**What breaks.** Two sites insert at offset 4 of the same revision. Both transforms must agree
which goes left, or client and server end up one swap apart — and a caret transformed as an
operation jumps on every remote keystroke.

### V4 — a total tie-break, position mapping, offline and undo

`InsertTieBreaker` is injected: `SiteOrderTieBreaker` compares site ids, total and clock-free but
systematically seating `alice` left of `bob`; `LamportTieBreaker` is fairer for a counter per
operation. Cursors move by `transform_position`, never by transform, and `undo` transforms the
inverse of the last local operation past everything applied since.

**What it costs.** Nothing truncates: `OTServer.history` and every `_undo` stack grow for the life
of the session, and `Delete` retains the character it removed so it can be inverted — deleted text
stays in the log. The single lock makes the server a sequencer by construction; peer-to-peer needs
TP2, which is where CRDTs win. Name that; do not build it unprompted.

## Design patterns

**Command** is the `Operation` hierarchy. Each operation knows how to apply itself to a string and
how to invert itself, which is what makes undo a transformation problem rather than a snapshot
problem: `Insert.inverse()` returns the deletes that remove exactly what it added, and
`Delete.inverse()` returns the insert that puts the character back — which is why `Delete` carries
the character it removed. Operations are frozen dataclasses, so `transform` returns new objects
with `dataclasses.replace` and the original stays valid for other transforms.

**Strategy** is `InsertTieBreaker`. When two replicas insert at the same offset, somebody has to go
first, and every replica must reach the same verdict using only local information — otherwise every
individual transform is correct and the documents still diverge. `SiteOrderTieBreaker` uses the
site id; `LamportTieBreaker` prefers the earlier logical timestamp and falls back to the site id.
Making this an interface rather than an inline comparison is not gold-plating: it is the one
decision where a plausible-looking change silently breaks convergence, and it deserves a name.

**Observer** is the server's broadcast. `OTServer` holds an inbox per connected site and appends
every committed operation to all of them, including the originating site — the echo of your own
operation is the acknowledgement, and it is what tells the replica it may send the next buffered
edit. Making the inbox explicit rather than calling replicas directly is what lets the demo deliver
messages in deliberately different orders per replica.

**Undo without a Memento.** The obvious undo implementation snapshots the document before each
edit, which costs memory proportional to history and, worse, is wrong in a collaborative editor:
restoring a snapshot discards everything the other users did in the meantime. Inverse-and-transform
inverts the operation and moves that inverse past everything applied since, so undoing your own
insert removes exactly your characters and leaves your colleague's paragraph intact. The demo
proves this by landing a remote insert *before* the undo and checking the result.

## Key decisions and trade-offs

I chose operational transformation over a CRDT. Both converge; they differ in where the complexity
sits. OT keeps the document as a plain string with integer offsets — which is exactly what an
editor buffer already is — and puts all the difficulty in the transform function and the control
algorithm. A CRDT (RGA or LSEQ) makes the transform trivial by giving every character a unique
immutable identifier, and pays for it in per-character metadata, tombstones that are never
collected, and identifiers that grow under adversarial editing patterns. With a central server
available, which is the premise here, OT is the smaller system. Peer-to-peer with no sequencer, and
I flip immediately: OT then needs TP2 as well as TP1, and TP2 is genuinely hard to satisfy.

I chose unit deletes over ranged deletes, and this is the trade-off I would raise before the
interviewer does. A ranged delete concurrent with an insert *inside* the range must split into two
operations, which means `transform` returns a list, which means `transform_sequences` has to handle
one-to-many fan-out in both directions — and that is where most hand-written OT implementations are
subtly wrong. With unit deletes the split case is arithmetically impossible, so `transform` always
returns exactly one operation and the sequence algorithm is eight lines I can convince myself are
right. The cost is message volume: deleting a paragraph sends one operation per character. The
production answer is a retain-based operation model where a single operation describes the whole
document as a sequence of components, which removes the split problem by construction.

I chose the Jupiter constraint — at most one operation in flight per replica — over letting a
client fire everything it has. It is not an optimisation, it is what makes the algorithm correct:
an operation must be submitted against a revision the client has fully caught up to, and the only
proof of that is the acknowledgement of the previous operation. Firing three operations at once
means operations two and three were composed against a state that includes operation one in its
*local* form, while the server holds its *transformed* form, and the server has no way to bridge
that. The cost is one round trip of latency between batches, which is why real implementations
compose the buffer into a single operation before sending — the reason the retain-based model wins
again.

I chose an explicit `Noop` over returning `None` from `transform`. Two replicas deleting the same
character is common — it happens every time two people fix the same typo — and the second delete
must become nothing. An identity operation keeps every transformed list the same length as its
input, which is what makes `transform_sequences` readable, and it keeps `None` out of a hot path
where a missing check produces a crash rather than a wrong document.

I chose to keep the server's history untruncated and the document rebuilt by application rather
than reloaded. It makes `submit` trivially correct — transform past `history[base:]` — and it grows
without bound. The production shape is a snapshot every N operations plus history retention long
enough to cover the worst offline client, and a client that falls further behind than that has to
resynchronise from a snapshot rather than by catching up.

## Concurrency and failure modes

The server is the only shared object and it takes one lock across the whole of `submit`: validate
the base revision, transform past everything since, apply, append, and enqueue to every inbox. That
whole sequence must be atomic — if two threads transform against the same `history[base:]` and then
both append, the second operation was transformed past a state that no longer exists, and the
server's document diverges from what both clients will compute. The demo runs four threads typing
twenty-five characters each and asserts the settled document has exactly a hundred characters,
twenty-five of each letter, and is identical on every replica.

Replicas are single-threaded by construction — one per user, driven by that user's keystrokes and
that user's socket — so `Document` deliberately takes no lock. Saying which objects are *not*
thread-safe, and why that is a design decision rather than an oversight, is part of the answer.

Delivery order matters in exactly one way: a replica must process broadcasts in the order the
server sent them, because the revision numbers and the acknowledgement-implies-caught-up invariant
both depend on it. Delivery *timing* does not matter at all, which is what `settle` demonstrates by
draining replicas in uneven batches and different orders before asserting.

What still breaks. A dropped message breaks everything downstream of it — there is no gap detection
here, and a real implementation numbers messages and requests a resend or a resynchronisation. A
client that is offline long enough for the server to truncate history cannot be caught up
incrementally. Cursor positions are transformed but selections spanning a remote delete are not
collapsed properly, which is a visible bug in real editors and a genuinely fiddly one. And nothing
bounds `_buffer`: a user typing for an hour offline accumulates one operation per keystroke, which
is the volume argument for composing the buffer before sending it.

## Expectations by level

Target level: **Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two replicas insert different text at the **same offset**, concurrently. Every
> individual transform is locally correct and the documents still diverge, because each side put
> the other's text first. Somebody has to lose, both sides have to reach the same verdict using
> only information they already hold, and no clock is available to arbitrate.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Edits are intention-carrying operation objects with an offset — insert, delete, identity — not
  document snapshots or diffs, and applying one to a string works.
- The candidate can state why sending whole documents with last-writer-wins loses work.

### Senior — expected

- `transform(a, b)` covers all the type combinations and the candidate can state TP1 as a property
  rather than describe it in prose: applying `a` then `transform(b, a)` gives the same string as
  `b` then `transform(a, b)`.
- The server serialises transform-and-append atomically, and the candidate can say what breaks
  otherwise — the second submission was transformed past a state that no longer exists.
- Local edits apply immediately and reconcile later; the client never blocks on the network.
- Concurrent deletes of the same character annihilate into an explicit identity rather than a
  `None` that a missing check turns into a crash.

### Staff — differentiators

- Names the same-offset tie-break as the one decision where a plausible-looking change silently
  breaks convergence, and makes it an explicit, total, clock-free rule rather than an inline
  comparison.
- Chooses unit deletes over ranged ones *and* says what it costs, or handles the one-to-many
  transform fan-out that a ranged delete forces — and knows a retain-based operation model is what
  production editors use to make the split case disappear.
- Explains at-most-one-in-flight as a correctness constraint rather than a throttle, and can say
  when they would pick a CRDT instead: no central sequencer, where OT needs TP2 as well as TP1.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×1 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Sending diffs or whole-document states instead of intentions. A diff is relative to a state, so it
cannot be applied to a different one, and last-writer-wins on the document silently deletes
somebody's paragraph.

Getting the delete/delete case wrong. Two people fixing the same typo is the single most common
concurrent edit in practice, and if the second delete is not annihilated the document loses an
extra character every time.

Breaking insert/insert ties with something that is not identical on both replicas — a wall-clock
timestamp, arrival order, or "whoever the server saw first" evaluated locally. Every individual
transform looks right and the documents drift apart.

Letting a client have several operations in flight. It appears to work in a two-client demo with no
latency and it is incorrect: the second operation's base state includes the first in its local
form, which is not what the server holds.

Transforming the cursor as if it were an operation. A cursor has no intention and no width, so
running it through `transform` gives it delete-like or insert-like semantics it should not have;
`transform_position` is a separate three-line function for a reason.

Implementing undo as a snapshot restore. It throws away everything other users did since, which in
a collaborative editor is the worst possible failure — silent, invisible and permanent.

Claiming convergence because a hand-written scenario passed. There are nine transform cases and the
interactions compound; randomised pair testing takes ten lines and finds the case you did not think
of.

Forgetting that the transformed operation, not the original, is what gets broadcast and stored. The
history is the sequence of operations as applied to the server document, and storing the raw
submissions makes every subsequent transform wrong.

## Follow-up questions

1. **Why not a CRDT?** With a central server, OT keeps the document as a plain string and needs
   only TP1. A CRDT gives every character an immutable id, which makes merging trivial and
   commutative but costs per-character metadata and tombstones that are hard to reclaim. I would
   choose RGA the moment the topology becomes peer-to-peer or offline-first for days at a time.
2. **What is TP2 and when do you need it?** TP2 requires that transforming an operation past two
   concurrent operations gives the same result in either order. A central sequencer means every
   client transforms past the same total order, so TP1 suffices; without one, you need TP2, and
   satisfying it for insert/delete is notoriously difficult.
3. **How would you support rich text?** Move to a retain-based operation model: an operation is a
   sequence of retain(n)/insert(text)/delete(n) components covering the whole document, with
   attributes attached to retains and inserts. Transformation becomes a merge of two component
   streams, which also removes the delete-splitting problem and makes composition natural.
4. **How do you keep the history from growing forever?** Snapshot the document every N operations
   and retain history back to the oldest connected client's revision. A client behind the retention
   window resynchronises from a snapshot instead of catching up, which is why the snapshot must
   include enough state to rebase that client's buffered edits — or those edits are lost.
5. **How would you handle a client that reconnects after an hour offline?** Compose its buffer into
   a single operation, submit it against its last acknowledged revision, and let the server
   transform it past the intervening history — or, if that history has been truncated, present a
   merge rather than pretending. The honest answer is that hour-long offline editing is where OT's
   weakness against CRDTs is real.
6. **How do you show other people's cursors?** Broadcast cursor positions as ephemeral messages
   that never enter the history, and run every received position through `transform_position`
   against local unacknowledged operations. They must not be sequenced, because a cursor that
   arrives late is stale, not wrong.
7. **What happens if the server crashes mid-broadcast?** Some replicas have the operation and some
   do not, which is fine as long as the history is durable: on reconnect, each replica asks for
   everything after its last known revision. Durability of the history before the acknowledgement
   is the property that matters; the broadcast itself can be lossy.
8. **How would you test this beyond the demo?** Property-based testing with random operation
   sequences across random interleavings, asserting convergence and that no character is created or
   destroyed. That is what the two-thousand-pair TP1 loop here is a compact version of, and it is
   the only testing approach that finds the transform bug you did not anticipate.

## Complexity

`transform` is O(1) — a handful of comparisons and an offset adjustment. `transform_sequences` is
O(|a| x |b|), which is why the client buffer wants to be small or composed. A server submission is
O(k) in the number of operations committed since the submitter's base revision, so a client that is
far behind pays proportionally. Applying an operation to a Python string is O(n) because strings are
immutable; a real editor uses a rope or a piece table to make it O(log n), and nothing else in the
design changes. Undo is O(m) in the operations applied since the undone edit. Space is O(history) on
the server, which is the term that needs snapshots, plus O(document) per replica.

## Run it

```bash
python3 problems/collaborative-editor/solution.py
```

The demo checks TP1 by hand and then on two thousand randomised concurrent pairs; makes three
replicas edit `the quick fox` simultaneously, delivers their traffic in three different
interleavings, and asserts all four documents converge; annihilates two concurrent deletes of the
same character; resolves two inserts at the same offset by tie-break; takes a replica offline for
two edits and reconciles it on reconnect; rides a cursor across two remote edits; undoes an
operation across a concurrent remote insert and then undoes past the beginning; and finishes with
four threads typing concurrently into one document.
