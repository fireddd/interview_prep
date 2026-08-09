# Extensions — ORM Data Mapper

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Typed columns for values a table cannot store natively *(SDE-1)*

**Ask.** We are adding publishers. A publisher has a founding date and a list of imprints, and the
`publishers` table has one text column for each — the date as `1935-07-30`, the imprints as
`Pelican|Puffin`. Add the entity without teaching `Publisher` anything about how it is stored, and
without a hand-written mapper method per table.

**Requirements.**
1. `Publisher` stays a plain dataclass: no `save()`, no base class, no import from the persistence
   layer, no knowledge of the pipe separator or the date format.
2. The encode/decode pair is declared as *metadata*, next to the column name.
3. `Author` and `Book` keep using the generic reflective mapper — no per-entity code for tables
   that do not need it.
4. `Publisher` participates in everything else unchanged: identity map, unit of work, version
   column, query builder.

**Contract delta.** None for existing callers. The one thing worth writing down is that
`QueryBuilder.where` filters rows, so predicates are in column space
(`where("founded", "<", "1950-01-01")`), which is why ISO-8601 and not `30/07/1935` — the encoding
must preserve ordering if you want `order_by` to mean anything.

**Why this tier.** `EntityMapping` + `Column` is already the seam, and `ReflectiveMapper` is
already documented as subclassable "when a table needs bespoke translation". The only friction is
that `Session.mapper_for` hard-codes `ReflectiveMapper`, so there is no hook for choosing a mapper
per entity — noticing that missing hook, and adding it by override rather than by editing the
core, is the exercise.

Solution: [`extension_1_typed_columns.py`](extension_1_typed_columns.py)

## Extension 2 — Automatic dirty checking *(Senior)*

**Ask.** Users keep forgetting `session.mark_dirty(entity)`, and a forgotten call is a silently
dropped update — the worst failure mode there is, because nothing raises. Make the session work out
for itself which loaded entities changed, without changing the number of statements a flush emits.

**Requirements.**
1. Snapshot each entity's mapped column values when it is materialised; diff at flush; anything
   different joins the dirty bucket.
2. Detection must never read a relation attribute. `author.books` is a `LazyList`; touching it
   fires a `SELECT`, so a careless snapshot turns every flush into an N+1 storm.
3. Re-materialising a row you already hold — a query that hits the identity map — must not
   re-baseline the snapshot, or your pending edit is erased.
4. Refresh baselines after a *successful* flush only, so a clean second flush emits zero
   statements and does not burn a version.
5. `remove` wins over dirty (one `DELETE`, no `UPDATE`), and create-then-delete still emits
   nothing.
6. `mark_dirty` keeps working for callers that still call it, without producing a double update.

**Contract delta.** `mark_dirty` becomes optional — accepted, idempotent, now a hint. Flush gains
O(loaded entities x columns) *comparisons* while keeping O(changed entities) *statements*; the
statement guarantee is the one that mattered. Detection is by shallow value comparison, so
mutating a mutable column value in place stays invisible — state that limit rather than let a user
discover it.

**Why this tier.** The diff is ten lines; the lifecycle is the interview. Snapshot-once versus
re-baseline, refresh-on-success versus refresh-always, and the interaction with the identity map
and the lazy proxy are four independent ways to get a plausible-looking implementation that loses
data.

Solution: [`extension_2_dirty_checking.py`](extension_2_dirty_checking.py)

## Extension 3 — Atomic flush *(Staff)*

**Ask.** A nightly job died between the `INSERT` and the `UPDATE` of one flush and left orphan
`books` rows pointing at an author that was never re-parented. The contract already admits this:
the flush is ordered but not atomic. Close it — a flush either fully happens or fully does not.

**Requirements.**
1. Bracket the flush in a real transaction: on any failure, no statement from that flush survives
   in the database.
2. Keep the insert-then-update-then-delete ordering and the O(changed) statement count.
3. Decide — and enforce — what the session is allowed to do after a rolled-back flush.
4. Say precisely what "atomic" does *not* cover here.

**Contract delta.** `flush()` gains database atomicity and loses the pretence that a failed flush
is survivable: it now poisons the session, so `get`, `query`, `add`, `mark_dirty`, `remove` and
`flush` all raise `SessionPoisonedError`. `close()` still works. Primary keys and sequence values
are *not* rolled back — a rolled-back insert burns its id, like a real `SEQUENCE`, and the
in-memory entity keeps the id it was handed. The statement log gains `BEGIN`/`COMMIT`/`ROLLBACK`.

**The tension.** "All-or-nothing" is two promises wearing one word. The database half is a
per-statement undo log. The object half is not deliverable: when the flush raises, the new `Book`
already carries `id = 5` and `version = 1` assigned before the statement ran, the identity map
holds entities whose rows no longer exist, and the caller's own field edits are still on objects
they hold references to. Rolling *those* back needs a full entity snapshot, and even that cannot
un-edit an object someone else is holding. A flush that is atomic in the database and quietly
non-atomic in memory is worse than no atomicity, because it looks retryable and is not — retry and
you re-insert an entity that already has a primary key. Resolution: deliver database atomicity
only, and promote the contract's advice ("discard the session") into an enforced postcondition.
Atomicity buys a clean database, not a reusable session. The separate limit, stated rather than
implied: rollback restores before-images, so this is atomicity, not isolation — a concurrent write
to a row we also touched would be undone with us, and it is only the version check and the
single-threaded session that keep that window narrow.

Solution: [`extension_3_atomic_flush.py`](extension_3_atomic_flush.py)
