# Event Sourcing System

> An append-only log is the only thing you store; every balance, screen and report is a fold over
> it that you can throw away and recompute.

**Archetype:** Pub/Sub & Notification · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/event-sourcing)

## Problem


You are building the persistence core for a system where the audit trail is not a feature bolted
on afterwards but the storage model itself. Instead of a row holding a bank account's current
balance, you keep the ordered list of things that happened to that account — opened, deposited,
withdrawn, closed — and you compute the balance by replaying them. Nothing is ever updated in
place and nothing is ever deleted. The write path appends; the read path folds.

The immediate payoff is that questions you did not anticipate become answerable. What was this
balance on the fourth of March? Replay to that version. Which accounts had a withdrawal over a
thousand last year? Write a new projection today and replay the whole log through it; the write
side does not change and nobody has to have thought of fraud detection when the schema was
designed. The reason people reach for this model is almost never performance — it is that the
history exists, it is complete, and it is not reconstructable-from-a-changelog but primary.

Three things make it non-trivial, and they are the three the interviewer will push on. Replay cost
grows with stream length, so you need snapshots — and a snapshot is a cache, which means the design
has to make it provably indistinguishable from a full replay or it becomes a second source of truth
that can drift. Concurrent writers to one aggregate cannot both append version eight, so you need
optimistic concurrency on the stream version and a caller who reloads and re-decides rather than
forcing the write. And the read models are eventually consistent by construction: a projection lags
the log, may see the same event twice during catch-up, and has to be idempotent about it. Getting
those three right is the whole exercise.

## Requirements


### Functional

1. Append a batch of events to a stream atomically, assigning dense gapless per-stream versions
   and a monotonic global position.
2. Reject an append whose `expected_version` does not match the stream's current version, with an
   error carrying both numbers so the caller can retry intelligently.
3. Rebuild an aggregate by replaying its stream from zero, with no stored state of any kind.
4. Load an aggregate as of an arbitrary past version, so historical state is queryable.
5. Take snapshots under a pluggable policy and load from the latest snapshot plus the tail, with
   the result identical to a full replay.
6. Refuse invalid commands at the domain layer and emit no events when refused.
7. Drive read models off the log via catch-up subscription: replay history, then follow live
   appends, with per-projection checkpoints.
8. Rebuild any projection from scratch at any time, and register a brand-new projection against
   events that were written before it existed.
9. Provide a reload-and-retry helper so a losing writer re-validates against fresh state.

### Non-functional

The version check and the append must be one atomic step; if they are not, two writers both read
version seven, both write version eight, and the stream's history is a lie. Events are immutable
value objects, which makes them safe to hand to any number of subscribers without copying. Loading
must be O(events since snapshot) rather than O(stream length), because a hot aggregate accumulates
events forever. Projections are eventually consistent and must be idempotent by position, since
the catch-up read and the live subscription necessarily overlap. Everything is deterministic and
testable without sleeping: the store takes an injected clock and the demo never touches wall time.

### Out of scope

Durable storage — this is an in-memory store, and the real thing is a table with a unique index on
`(stream_id, version)` where the duplicate-key violation *is* the concurrency error. Event schema
versioning and upcasting, which is the hardest long-term problem in this model and deserves its own
session. Full CQRS with a separate command bus and process managers. Cross-aggregate transactions,
which event sourcing deliberately does not offer — one aggregate is the consistency boundary.
Distribution, partitioning of the global log, and exactly-once delivery to downstream consumers.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

The log is the only thing stored. Every balance, screen and report below is a fold over it, and any
of them may be deleted and recomputed without losing information. Nothing is ever updated in place
and nothing is ever deleted.

### `append(stream_id, events, expected_version) -> list[RecordedEvent]`
- **Guarantees** the version comparison and the append are **one atomic step**. This is the entire
  optimistic-concurrency mechanism: splitting it into two lock scopes reintroduces the lost update
  it exists to prevent.
- **Guarantees** per-stream versions are **dense and gapless from 1**, and global positions are
  monotonic. A hole in either sequence means the guarantee was broken.
- **Guarantees** the batch is all-or-nothing: a rejected append writes no events at all.
- **Raises** `ConcurrencyError` carrying **both** the expected and the actual version, so the caller
  can decide whether to retry rather than just knowing that it failed.

### `load(stream_id, at_version=None) -> Aggregate`
- **Guarantees** the returned state is **indistinguishable from a full replay**, whether or not a
  snapshot was used. A snapshot is a cache: dropping every snapshot in the system is a performance
  incident, never a correctness one.
- **`at_version` is a historical query** and deliberately bypasses snapshots — it replays from zero
  and stops. Use it to ask what the state was, not as a faster load.
- **Raises** `StreamNotFoundError` when the stream has never been written.

### `save(aggregate) -> list[RecordedEvent]`
- **Guarantees** nothing is written when the aggregate has no uncommitted events; the call is a
  no-op returning `[]`.
- **On `ConcurrencyError` the aggregate is left stale, with its uncommitted events still pending.**
  Do **not** call `save` again — that would force a write decided against a version that no longer
  exists. Reload, re-run the command, and save the fresh aggregate.
- Snapshot writes are **not transactional with the append**. A crash between the two leaves a
  stream with no snapshot, which is harmless: the next load simply replays more.

### `with_retry(operation, attempts=5) -> int`
Reload, re-decide, retry — and note the order. It re-runs **the whole command**, not the append.
- **Guarantees** the retried command re-validates against freshly replayed state. That matters
  because a withdrawal legal against a stale balance may be illegal against the current one; a
  design that replays the pending events instead would push the account overdrawn.
- **Raises** the last `ConcurrencyError` after the attempt budget. It will livelock under sustained
  contention on one stream, which is a signal that the aggregate boundary is wrong, not that the
  budget should be raised.

### Aggregate commands — `open` / `deposit` / `withdraw` / `set_overdraft` / `close`
- **Guarantees** a refused command emits **no events**. Validation happens against current state,
  before anything is recorded, so an invalid command leaves nothing in the log to explain away.
- **Guarantees** events record **what happened, never what it meant**: a deposit carries the
  amount, not the resulting balance. Storing derived results would freeze the fold into history and
  retroactively falsify every stored balance the day a rule changes.
- **Raises** `InvalidAmountError`, `InsufficientFundsError`, `AccountClosedError` — all under
  `DomainError`, and all distinct from `ConcurrencyError`, which is the difference between "you may
  not do this" and "try again".

### `register(projection)` / `rebuild(projection)`
- **Guarantees** catch-up then follow: registering a projection replays the whole log through it
  first and then receives live appends — so a read model invented **today** sees events written
  last year, with no change on the write side.
- **Guarantees** projections are idempotent by global position, because the catch-up read and the
  live subscription necessarily overlap and will hand over the same event twice.
- **Guarantees** `rebuild` is safe at any time: reset the model, replay the log, and it is exactly
  what it was.
- Subscribers are notified **outside** the store lock, so a slow projection cannot block a writer.

### Read-only views

Projections are **eventually consistent** — a caller that writes and immediately reads its own
write can legitimately observe it missing. To read your own write, take the version returned by
`save` and wait for the projection to reach it; do not assume the read model is current.

A projection that raises while handling an event does **not** advance its checkpoint and does
**not** fail the append, so it silently falls behind until someone rebuilds it. There is no
dead-letter path and no lag metric in this contract.

`read_stream` and `read_all` return recorded events in order, and a `RecordedEvent` is immutable —
it can be handed to any number of subscribers without copying. `stream_version` is a point-in-time
read and is **not** a reservation: never read it and then append against it as a separate step,
which is precisely the race `expected_version` exists to catch. The log grows forever; there is no
compaction or archival, and that is the honest cost of the model.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
