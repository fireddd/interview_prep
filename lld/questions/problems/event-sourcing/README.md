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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `DomainEvent` | Base for immutable past-tense facts; `AccountOpened`, `MoneyDeposited`, `MoneyWithdrawn`, `OverdraftLimitChanged`, `AccountClosed` are the concrete ones. |
| `RecordedEvent` | An event as it sits in the log: stream, per-stream version, global position, timestamp. |
| `EventStore` | The abstract log: `append`, `read_stream`, `read_all`, `stream_version`. |
| `InMemoryEventStore` | Streams plus a global log behind one lock; the version check and append are one critical section. |
| `Snapshot` | An aggregate's state at a version — a cache of a replay, never the source of truth. |
| `SnapshotStore` | Latest snapshot per stream, with monotonic-version writes and a `drop` for invalidation. |
| `SnapshotPolicy` | Strategy deciding whether a just-saved aggregate is worth snapshotting. |
| `NeverSnapshot` | The correct default: most aggregates are short and a cache you do not need is a liability. |
| `EveryNEvents` | Snapshot when the version crosses a multiple of N, for long-lived aggregates. |
| `Aggregate` | Replay-rebuilt entity: `_apply` mutates without validating, commands validate then emit. |
| `BankAccount` | The concrete aggregate — a balance nobody stores, derived by folding its stream. |
| `Repository` | The only class that knows about the store, snapshots and policy; loads by replay, saves with optimistic concurrency. |
| `Projection` | A read model built by folding the log, idempotent by global position and resettable. |
| `BalanceProjection` | account to balance, the "list my accounts" screen. |
| `StatementProjection` | account to ordered human-readable lines, denormalised for one view. |
| `FraudMonitorProjection` | A read model invented after the events were written, to prove the point. |
| `ProjectionEngine` | Catch-up subscription: replay history on register, then follow live appends. |
| `EventStoreError` | Base exception; `ConcurrencyError`, `StreamNotFoundError` and the `DomainError` family specialise it. |
| `with_retry` | The standard response to a conflict: reload, re-decide, retry. |
| `FakeClock` | Injected time source, so recorded timestamps are deterministic and no test sleeps. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a balance column plus an audit table

`BankAccount` stores `balance`. Every command validates against it, mutates it, and writes an
audit row describing what happened. This is what most systems ship.

**What breaks.** The two can disagree and nothing notices. A withdrawal that updates the balance
but dies before the audit row leaves a number nobody can explain, and nothing ever checks that
folding the rows reproduces the column. "What was this balance on the 3rd?" is unanswerable — the
log records what happened, not what the state was.

### V2 — the log is the only state

`BankAccount` has no stored balance. `_apply` mutates without validating, commands validate then
`_raise` a past-tense fact, and `Repository.load` folds the stream from zero. There is nothing to
disagree with, and `load(stream_id, at_version=12)` gives you history for free.

**What breaks.** Two withdrawals arrive together. Both replay to version 7, both find ₹500, both
decide their ₹400 is legal, and both append a version 8. The invariant the aggregate enforces was
checked against state that was stale by the time it was written.

### V3 — check the version and append in one critical section

`InMemoryEventStore.append` compares `len(stream)` with `expected_version` inside the lock and
raises `ConcurrencyError` carrying both numbers, so the loser knows what it missed. `with_retry`
reloads, re-decides and retries — safe *only* because the command re-validates: the withdrawal
that was legal against the stale balance is now correctly refused.

**What breaks.** Cost. A busy account with 200,000 events replays all of them on every load, and
a "list my accounts" screen loads every aggregate to read one number off each.

### V4 — snapshots as a cache, projections as the read side

`SnapshotPolicy` is injected — `NeverSnapshot` is the default, because a cache you do not need is
a liability — and `load` restores the latest snapshot then replays only the tail. `rebuild` makes
deleting a read model boring, and `FraudMonitorProjection` is registered long after its events
were written and still sees every one of them.

**What it costs.** Reads are eventually consistent: `BalanceProjection` can trail the aggregate,
so read-your-writes across the two is not on offer. The catch-up read and the live subscription
overlap by construction, which is why `Projection.handle` must be idempotent by global position. A
snapshot is a second thing that can be wrong — hence `drop`. And nothing truncates the log.

## Design patterns

**Event Sourcing** itself is the architecture rather than a pattern in the GoF sense, and its
concrete expression here is that `BankAccount` has a `balance` attribute but nothing ever persists
it. `Repository.load` constructs an empty aggregate and calls `load_from_history`; the balance
appears as a consequence. The discipline that makes it work is the split inside the aggregate:
`_apply` may only mutate and must never validate, because it runs over events that already
happened, while commands validate against current state and then call `_raise`. Mixing the two is
the mistake that makes an aggregate un-replayable the first time a business rule changes.

**Repository** hides the store, the snapshot store and the policy behind `load`/`save`. The
aggregate is a pure domain object that has never heard of persistence — it has no store reference,
no version bump logic beyond `mark_committed`, and it is trivially unit-testable by feeding it
events. That separation is what lets the demo swap a snapshotting repository for a
`NeverSnapshot` one over the same store and get identical state back.

**Strategy** is `SnapshotPolicy`, with `NeverSnapshot` and `EveryNEvents` as the two
implementations. The interesting part is the signature: `should_snapshot(version,
events_appended)` takes the batch size, so a save that jumps from version eighteen to
twenty-three still triggers at the twenty boundary. A time-based or size-based policy drops in
without touching `Repository`.

**Memento** is `Snapshot` together with `Aggregate.snapshot_state` / `restore`. The aggregate
externalises its state and takes it back without exposing its internals to the repository, and the
methods raise `NotImplementedError` by default so an aggregate can opt out of snapshotting entirely
and everything else still works — `Repository.save` catches it and moves on.

**Observer** is how the read side is fed. `InMemoryEventStore.subscribe` registers a handler and
every append notifies it; `ProjectionEngine` is the single subscriber that fans out to registered
projections. The store knows nothing about projections and projections know nothing about each
other, which is why registering `FraudMonitorProjection` after the fact requires no change on the
write side at all. Notification happens outside the store lock precisely because a subscriber may
be slow.

## Key decisions and trade-offs

I chose optimistic concurrency on the stream version over pessimistic locking of the aggregate.
Contention on a single aggregate is rare in practice — that is a design smell about aggregate
boundaries, not a load problem — and optimistic control costs nothing on the happy path and never
holds a lock across the caller's thinking time. The cost is that the caller must handle
`ConcurrencyError`, which is why `with_retry` exists and why the demo shows the retry re-running
the whole command rather than replaying the pending events. I would flip to pessimistic locking
only if a single stream were genuinely hot and the retry loop started to livelock, and the better
answer there is almost always to split the aggregate.

I chose to make the snapshot a pure cache and to prove it, rather than to assert it. Step nine of
the demo loads a sixty-event aggregate through the snapshotting repository, checks that the store
served zero events, then loads the same stream through a repository with snapshots disabled and
asserts that the full state dictionary and the version match exactly. That is the invariant the
whole feature rests on: if a snapshot can disagree with a replay, you have two sources of truth
and no way to know which is right. It also means dropping every snapshot is a performance incident
and never a correctness one, which is what makes `SnapshotStore.drop` a safe operation.

I chose to have projections checkpoint on the global position rather than on the per-stream
version. A projection spans streams — `BalanceProjection` holds every account — so a per-stream
cursor would need one integer per stream and would still not order events across streams. The
global position is a single integer per projection and makes `handle` idempotent with a one-line
guard. The cost is that the global log becomes an ordering bottleneck, and it is exactly what you
have to give up to partition the store; the honest answer to "how do you shard this" starts by
admitting that the total order goes away.

I chose to notify subscribers outside the store lock, accepting that a projection can observe
events slightly out of order relative to another thread's append. Holding the lock during dispatch
would make one slow projection block every writer in the process, which is a far worse property
than eventual consistency in a read model that is already eventually consistent by design. The
consequence is real and named below: a reader can see a `ConcurrencyError`-free append and query a
projection that has not caught up yet.

I chose to keep the events minimal — `MoneyDeposited(amount, reference)` rather than
`MoneyDeposited(amount, resulting_balance)`. Storing the derived result in the event feels
convenient and makes projections trivial, but it freezes the fold into history: the day the
overdraft rule changes, every stored balance is retroactively wrong and unfixable. Events carry
what happened, never what it meant.

## Concurrency and failure modes

The shared mutable state is the store's stream dictionary and global log, each snapshot entry, and
each projection's checkpoint. The store's lock covers the version comparison and the append
together — that is the entire optimistic-concurrency mechanism, and splitting it into two lock
scopes reintroduces the lost update it exists to prevent. A real database gets the same guarantee
from a unique index on `(stream_id, version)` and translates the duplicate-key violation into
`ConcurrencyError`; the mutex here is standing in for that index. `SnapshotStore.save` compares
versions under its own lock so a slow writer cannot overwrite a newer snapshot with an older one.
`Projection.handle` takes a per-projection lock so a live dispatch and a catch-up read cannot
interleave halfway through an apply.

The demo proves the write-side race rather than describing it: four threads each run twenty-five
reload-deposit-save cycles against one stream, with a barrier on the first round forcing all four
to hold the same version simultaneously. Exactly three of them must lose, and the final assertions
are that the balance is one hundred, the stream has one hundred and one events, and the version
sequence is dense and gapless from one. A lost update would show up as a short balance; a
duplicated version would show up as a hole in the sequence.

What still breaks. Projections are eventually consistent, so a client that writes and immediately
reads the read model can observe its own write missing — the standard fix is to return the new
version from the write and have the read wait for the projection to reach it. A projection that
raises inside `_dispatch` will not advance its checkpoint but also will not stop the append that
triggered it, so the read model silently falls behind until someone rebuilds it; production
systems need a dead-letter path and a lag metric per projection, neither of which is here. Snapshot
writes are not transactional with the append, so a crash between the two leaves a stream with no
snapshot — harmless by design, since the next load simply replays more. The retry loop in
`with_retry` gives up after a fixed number of attempts and will livelock under sustained contention
on one stream, which is a signal that the aggregate boundary is wrong. And there is no compaction
or archival at all: the log grows forever, which is the honest cost of the model.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two withdrawals against one account, both loaded at version seven, both
> deciding they are affordable, both appending version eight. One must lose — and the loser cannot
> simply re-send its event, because the withdrawal that was legal against the stale balance may
> overdraw the account against the current one. It has to reload and decide again.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline

- Events are immutable past-tense fact objects appended to a stream; state is rebuilt by folding
  them rather than stored in a mutable field.
- Commands validate and then emit; a refused command writes nothing.

### Senior — expected

- The version check and the append are one atomic step, and the candidate can say what a split
  produces: two writers both at version eight and a history that is a lie.
- The aggregate separates applying an event, which may only mutate, from handling a command, which
  may only validate — because `_apply` runs over things that already happened.
- Snapshots are a cache with a proof: loading from a snapshot plus the tail is asserted equal to a
  full replay, so a snapshot can never become a second source of truth.
- Projections checkpoint on a position and are idempotent, because catch-up and live subscription
  overlap by construction.

### Staff — differentiators

- Keeps derived values out of events — deposit amount, not resulting balance — and explains that
  storing the result freezes the fold and makes every historical balance retroactively wrong the
  day a rule changes.
- Says out loud that read-your-own-writes does not hold, and names the fix as returning the written
  version and having the reader wait for the projection to reach it.
- Notices that the global position is what makes projections cheap and is exactly what you give up
  to shard the store, and that a projection which throws falls behind silently with no lag metric
  to notice it.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×3 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Validating inside the apply method. It looks harmless — the check passes for every event you have
written so far — and then the withdrawal limit changes, and every account whose history contains a
now-illegal withdrawal becomes unloadable. Events already happened; applying them is not a decision
point.

Storing derived state in the event. `MoneyDeposited(amount=50, balance_after=430)` makes today's
projection a one-liner and makes every future change to how the balance is computed impossible.
The event records the fact; the fold computes the meaning.

Treating the snapshot as the source of truth, usually by writing the snapshot and then trimming the
events it covers. The moment a bug in `snapshot_state` ships, the history needed to fix it is gone.
Snapshots must always be deletable.

Using the aggregate as the read model. Loading every account to render a list is O(all events) per
page view. Projections exist because the shape you write is not the shape you read, and refusing to
maintain a second model is refusing the main benefit of the split.

Forgetting that a losing writer must re-decide, not re-submit. Catching `ConcurrencyError` and
re-appending the same pending events with a bumped version defeats the whole mechanism — the
withdrawal that was legal against a stale balance may be illegal against the current one, which is
precisely why the write was rejected.

Making projections non-idempotent. The catch-up read and the live subscription overlap; if `handle`
adds to a counter without checking the position, every event in the overlap is counted twice and
the read model is quietly wrong.

Putting a `ConcurrencyError` retry inside the aggregate. The aggregate does not know about the
store and must not learn; the retry belongs at the application-service boundary where reloading is
meaningful.

Modelling with CRUD-shaped events. `AccountUpdated(fields={...})` is a row diff wearing an event's
clothes: it carries no intent, so no future projection can distinguish a salary deposit from a
refund, and you have paid the whole cost of event sourcing for none of the benefit.

## Follow-up questions

1. **How do you handle a change to an event's schema?** Version the event type and upcast on read:
   the store hands `RecordedEvent`s to a transformer chain that turns a `V1` payload into the shape
   `_apply` expects. The alternative, rewriting the log, is possible but gives up immutability and
   should be reserved for genuine corruption.
2. **When would you actually take a snapshot?** When replay latency is measurably hurting reads,
   not before. `NeverSnapshot` is the default for a reason — most aggregates have a dozen events in
   their lifetime, and a snapshot is a cache with an invalidation story you did not need.
3. **How do you rebuild a projection without downtime?** Build the new version alongside the old
   one from position zero, let it catch up, then flip the read path atomically. Because the log is
   the source of truth this is a routine operation rather than a migration.
4. **What is the consistency guarantee, exactly?** Strong consistency within one aggregate — the
   version check is the serialisation point — and eventual consistency across aggregates and into
   every read model. Any invariant spanning two aggregates needs a process manager and a
   compensating event, not a transaction.
5. **How does this scale past one process?** Move the store to a table with a unique index on
   `(stream_id, version)`; the `EventStore` interface survives unchanged and the concurrency error
   becomes a caught constraint violation. Projections then run as separate processes with their own
   checkpoints, polling or tailing the log.
6. **What happens to the global position when you shard the log?** It stops existing, and
   projections have to checkpoint per partition and accept that cross-partition ordering is
   undefined. That is the real cost of sharding an event store, and pretending otherwise is the
   trap.
7. **How do you delete a user's data when events are immutable?** Crypto-shredding: store the
   personal fields encrypted with a per-subject key and delete the key. The events survive, the
   fold still works structurally, and the payload becomes unreadable — which is what regulators
   actually require.
8. **How would you enforce an invariant across two aggregates, like a transfer?** You do not. Model
   the transfer as its own aggregate driving a saga: `TransferInitiated` triggers a withdrawal, the
   resulting event triggers a deposit, and a failure triggers a compensating `TransferReversed`.
9. **How do you know a projection is healthy?** Track lag as `store position minus projection
   position`, plus an error counter and a dead-letter for events that failed to apply. Without lag
   metrics, a stuck projection looks exactly like a quiet system.

## Complexity

Let `E` be the number of events in a stream, `S` the events since the latest snapshot, `N` the
total events in the log, and `P` the number of registered projections.

`InMemoryEventStore.append` is O(k) for a batch of k events, all under one lock; the version check
is O(1) because the stream list's length is the version. `read_stream` is O(E) or O(S) from a
snapshot, and `read_all` from a position is O(N minus position).

`Repository.load` is O(E) without snapshots and O(S) with them — that is the entire point, and the
demo makes it concrete: a sixty-event stream with a snapshot at version sixty replays zero events.
`load(at_version=...)` deliberately ignores snapshots and is O(E). `Repository.save` is O(k) plus
the snapshot write, which is O(state size) when the policy fires.

Dispatch on append is O(P) per event, each `Projection.handle` being O(1) for these projections;
`ProjectionEngine.rebuild` is O(N). `with_retry` is O(attempts times load cost) in the worst case.

Space is O(N) for the log — permanently, since nothing is ever deleted — plus O(streams) for the
per-stream index, O(snapshotted streams times state size) for snapshots, and whatever each
projection chooses to hold. The unbounded log is the honest cost of the model and the reason
archival policy is a real design question rather than an afterthought.

## Run it

```bash
python3 problems/event-sourcing/solution.py
```

The demo tells one account's story in eleven steps: three commands become three versioned events,
a fresh object replays them to the same balance, a refused withdrawal leaves no trace, two
concurrent writers collide and the loser reloads and retries, two projections agree with the
aggregate, a fraud monitor registered after the fact flags a withdrawal from history, a corrupted
read model is dropped and rebuilt from the log, a load at version three shows the old balance, a
sixty-event aggregate loads from a snapshot with zero replayed events and then again with snapshots
disabled to prove the two produce identical state, a close is refused and then honoured with the
terminal state surviving replay, and four threads race twenty-five deposits each to show a dense
gapless version sequence with every conflict detected and retried.
