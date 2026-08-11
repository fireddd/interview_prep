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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
