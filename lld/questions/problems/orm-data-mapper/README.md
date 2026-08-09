# ORM Data Mapper

> Map plain domain classes onto table rows without the domain classes ever learning that a
> database exists.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/orm-data-mapper)

## Problem

An ORM is where object-oriented design meets relational storage, and the interesting part is not
the SQL generation — it is the bookkeeping. If your application loads author 7 twice and edits
both copies, which edit wins? If a request creates three books and updates an author, do you issue
four round trips as you go, or one batch at the end in an order the foreign keys tolerate? If an
`Author` has a `books` collection, does loading one author drag the entire library into memory?

The Data Mapper pattern answers the first question by insisting the domain object knows nothing.
`Author` is a dataclass with a name and a country. A separate `DataMapper` knows both `Author` and
the `authors` table and translates between them. Contrast this with Active Record, where `Author`
inherits `save()` and `find()` and is therefore untestable without a database and unmovable
between schemas. The trade is more moving parts for a domain model you can unit test in
microseconds.

Around the mapper sits a `Session`: an identity map so one row is one object, a unit of work so
writes batch and order themselves, and lazy proxies so a relation costs nothing until touched.
Those three collaborators are the actual subject of this interview. Get them wrong and you get the
two classic ORM bugs — a lost update because two copies of the same row diverged, and an N+1 query
storm because every relation access hit the database.

## Requirements

### Functional

1. Declare the mapping from a class to a table as metadata, without touching the domain class.
2. Load an entity by primary key, returning the same instance for repeat loads inside a session.
3. Register new, dirty and removed entities and persist them all in a single ordered flush.
4. Order the flush inserts, then updates, then deletes, and skip an entity created and deleted in
   the same unit of work.
5. Expose to-many relations as proxies that issue their query on first access and never again.
6. Provide a fluent query builder supporting `where`, `order_by` and `limit`, whose results still
   go through the identity map.
7. Detect concurrent modification with an optimistic version column and fail the second writer.
8. Fail loudly when a lazy relation is touched after its session is closed.

### Non-functional

A `Session` is single-threaded by contract — one session per request or per transaction — so it
holds no locks. Contention lives in the shared `Database`, which serialises statements under one
lock the way a single connection would. Flush must issue O(changed entities) statements, not
O(loaded entities). Adding a new persistent class must require only a new `EntityMapping`, no new
code.

### Out of scope

No real SQL generation, joins, transactions with rollback, connection pooling, migrations,
inheritance mapping, many-to-many relations, or eager-loading strategies. Dirty tracking is
explicit (`mark_dirty`) rather than automatic — snapshot-based change detection is discussed in
the follow-ups but not implemented, because it would double the file for no new pattern.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Database` | Stand-in for a connection: rows as dicts, sequences, and a statement log |
| `Author`, `Book` | Persistence-ignorant domain classes — plain dataclasses |
| `Column` | Maps one attribute name to one column name |
| `Relation` | Declares a to-many relation with its target class and foreign key |
| `EntityMapping` | Declarative description of how one class becomes one table |
| `MapperRegistry` | Registry of mappings, keyed by class |
| `DataMapper` | Abstract translator between objects and rows; owns insert/update/delete |
| `ReflectiveMapper` | Generic mapper driven entirely by `EntityMapping` metadata |
| `IdentityMap` | Guarantees one in-memory instance per (class, primary key) per session |
| `Op` | Closed set of pending operations: new, dirty, removed |
| `UnitOfWork` | Accumulates change intent and replays it in one ordered flush |
| `LazyList` | Virtual proxy for a to-many relation; loads on first read |
| `QueryBuilder` | Fluent builder for filtered, sorted, limited result sets |
| `Session` | Facade owning the identity map, unit of work and mapper instances |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

A `Session` is the whole surface application code touches. It belongs to **one thread** and to one
logical transaction; that is a contract, not an implementation detail, and it is why there is no
lock on it.

### `Session.get(entity_type, pk) -> entity`
- **Guarantees** the same object for repeat loads of the same class and primary key inside a
  session: `session.get(Book, 2) is session.get(Book, 2)`. A hit costs no `SELECT`.
- **Snapshot, not live.** The instance reflects the row as of the load. A change another session
  commits afterwards is invisible until you open a new session; there is no `refresh()`.
- **Raises** `EntityNotFoundError`. An unmapped class raises `UnmappedEntityError`.

### `Session.query(entity_type) -> QueryBuilder` — `.where(column, op, value)` / `.order_by(column, descending=False)` / `.limit(n)` / `.all()` / `.first()`
- **Caller must** call `all()` or `first()` to execute. Nothing runs until then, so a half-built
  query can be passed around and refined.
- **Guarantees** every row comes back through the identity map, so a row you already hold — even
  one with unflushed edits — is returned as the *same object*, not a second copy. This is the
  single guarantee that stops a query from silently forking your entity.
- **Guarantees** results reflect the database, **not** pending changes. An entity added but not
  flushed will not appear in a query, and a removed-but-unflushed one still will.

### `Session.add(entity)` / `mark_dirty(entity)` / `remove(entity)`
- **Guarantees** nothing reaches the database. These record intent; the statement count stays at
  zero until `flush`.
- **Caller must** call `mark_dirty` after editing a loaded entity. There is no automatic change
  detection, and a forgotten call is a silently dropped update — that is the deliberate cost of
  keeping the unit of work legible.
- **Guarantees** registration is by object *identity*, not equality, so two unsaved entities with
  identical field values are both inserted rather than deduplicated.
- Adding and then removing an entity before flush cancels: it never reaches the database at all.

### `Session.flush() -> None`
- **Guarantees** an ordering: all inserts, then all updates, then all deletes, and
  O(changed entities) statements rather than O(loaded entities).
- **Guarantees** entities inserted here receive their primary key and join the identity map, so a
  later `get` returns that same instance.
- **Raises** `StaleObjectError` when another session updated the row since you loaded it. The
  in-memory version bump is rolled back on failure, so the entity is re-readable and the operation
  retryable rather than permanently unsaveable.
- **Not atomic.** There is no transaction boundary: a flush that fails partway leaves the earlier
  statements applied while the session's in-memory state no longer matches the database. The
  correct response is to discard the session, not to retry the flush.

### `Session.close() -> None`
- **Guarantees** pending changes are **discarded**, not flushed. Closing is not committing.
- **Guarantees** that afterwards, touching a not-yet-loaded lazy relation raises
  `DetachedInstanceError` rather than quietly returning an empty list. Relations already loaded
  keep working.

### To-many relations
- A relation attribute behaves like a list but is a proxy. **Guarantees** the `SELECT` fires on the
  first `len`, iteration or index, and never again.
- **Guarantees nothing about batching**: iterating N parents' relations issues N queries. The N+1
  is a visible consequence of the lazy default, and avoiding it is the caller's problem until an
  eager strategy is added.

### Read-only views
`MapperRegistry.register(mapping)` declares an entity at startup. `Session.identity_map` and
`Session.pending` exist for assertions and diagnostics — treat them as instrumentation, not API.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — the object saves itself

`Author` gets `save()`, `find(pk)` and the SQL that goes with them. One class, one table, one
place to look. Rails ships this and it is not wrong.

**What breaks.** A request loads author 7 in a service and again in a validator, edits both, and
saves both — the second write clobbers the first with a stale country field, silently. The domain
class also cannot be constructed in a test without a database standing behind it, because the
persistence is *inside* it.

### V2 — a mapper per class, a session in front

`Author` and `Book` go back to being plain dataclasses; `AuthorMapper` and `BookMapper` know both
the class and the table. A `Session` holds an `IdentityMap`, so two loads of author 7 return the
identical object and the second `SELECT` never happens.

**What breaks.** The two mappers are the same forty lines with different strings, and the framework
exists precisely so users can add a persistent class without writing framework code. Adding a
column means editing a method body.

### V3 — the mapping is data, not code

`EntityMapping`, `Column` and `Relation` describe the correspondence declaratively, and one
`ReflectiveMapper` serves every class. The abstract `DataMapper` stays, so a JSON column or a
composite key can still be hand-written.

**What breaks.** Ordering and lifecycle. Writes still leave as you make them, so inserting a `Book`
before its `Author` exists fails on the foreign key, and delete-then-insert on the same primary key
resurrects the row. Meanwhile `author.books` re-queries on every touch, which is the N+1 storm.

### V4 — record intent, replay it in order

`UnitOfWork` accumulates `Op.NEW`/`DIRTY`/`REMOVED` and `commit` replays inserts, then updates,
then deletes, cancelling anything created and removed before flush. `LazyList` defers its `SELECT`
to the first `__len__`/`__iter__` and memoises it. A version column makes the second concurrent
writer fail rather than clobber.

**What this costs.** Lifecycle becomes explicit and unforgiving: a `LazyList` touched after its
session closes raises rather than quietly re-opening a connection, and dirty marking is manual, so
a forgotten `mark_dirty` is a lost update the framework will not catch. `QueryBuilder.all()` also
pays an identity-map lookup per row — the only thing stopping a query handing back a second copy of
an object you already have pending changes on.

## Design patterns

**Data Mapper.** `DataMapper` and `ReflectiveMapper` are the only objects that know both a class
and a table. `Author` has no `save()`, no base class, and no import from the persistence layer.
This buys you a domain model that is trivially constructible in tests and a schema you can reshape
without touching business logic.

**Metadata Mapping.** `EntityMapping`, `Column` and `Relation` describe the object-to-table
correspondence as data rather than code, which is why `ReflectiveMapper` works for every class
without a subclass per table. Adding a persistent entity is a registry call. The abstract
`DataMapper` base remains so that a table needing bespoke translation — a JSON column, a composite
key — can still be hand-written.

**Identity Map.** `IdentityMap` sits in front of every materialisation path, including the query
builder's. Two loads of author 2 return the identical object, so an edit through one reference is
visible through the other, and a `SELECT` for a row already in memory is skipped.

**Unit of Work.** `UnitOfWork` records intent instead of executing it. `commit` replays inserts,
then updates, then deletes — an ordering that matters because a parent's update may reference a
child that must exist first, and because deletes last prevents a delete-then-reinsert of the same
key from resurrecting a row. It also cancels an entity that was created and removed before flush.

**Virtual Proxy.** `LazyList` implements `Sequence` and looks like a list to the domain, but the
`SELECT` fires on the first `__len__`, `__iter__` or `__getitem__` and is memoised thereafter.
This is where an ORM either saves you or destroys you, which is why the demo prints the proxy's
`repr` before and after.

**Builder.** `QueryBuilder` accumulates predicates, ordering and limit through chained calls and
executes on the terminal `all()`/`first()`. Deferring execution is what lets a caller pass a
half-built query around and lets the builder route every result back through the session.

**Registry.** `MapperRegistry` lets any mapper find another's metadata, which is how the lazy
relation on `Author` knows how to query `Book` without `Author`'s mapper importing `Book`'s.

## Key decisions and trade-offs

I chose Data Mapper over Active Record because the domain classes here should be testable and
reusable without a database, and because one class mapping to two schemas (read model, write
model) is common in real systems. I would flip to Active Record for a small CRUD application where
the object model and the schema are the same shape and always will be — Rails is not wrong, it is
optimised for a different point on the curve.

I chose explicit dirty marking (`session.mark_dirty(entity)`) over automatic change detection.
Automatic tracking means snapshotting every loaded object's column values and diffing them at
flush, which is O(loaded rows x columns) per flush and hides a real cost from the reader.
Explicit marking is what JPA calls "detached merge" and it makes the unit of work legible in 40
lines. I would flip the moment users start forgetting to call it, because silent lost updates are
worse than a diffing cost — and then I would add the snapshot in `materialise` and diff in
`flush`, which is exactly one new collaborator.

I chose optimistic locking with a version column over pessimistic row locks. Web transactions are
short and read-mostly, conflicts are rare, and holding a database lock across a user's think time
is how you build a deadlock generator. The trade is that the loser of a conflict does work twice;
if I saw a hot row with genuinely concurrent writers — an inventory counter — I would move that
one operation to a database-side atomic update and leave the rest optimistic.

I chose to make `Session` single-threaded rather than lock it. Locking a session would let two
threads share an identity map and therefore share mutable domain objects, which just moves the
race into the application. Every mature ORM makes the same call: session per request, connection
pool shared. The lock in this file lives in `Database`, which is the thing genuinely shared.

I chose to have `QueryBuilder.all()` route rows through `Session.materialise` rather than through
the mapper directly. It costs an identity-map lookup per row, and it is the only thing preventing
a query from handing back a second copy of an object you already have pending changes on. That
bug is subtle, expensive, and the reason the assertion `session.get(Book, 2) is books[0]` is in
the demo.

## Concurrency and failure modes

Within a session there is no concurrency by construction. Across sessions, the race is the lost
update: two sessions load author 1, both edit, both flush. The version column turns the second
`UPDATE ... WHERE id = ? AND version = ?` into a zero-row update, which `Database.update` reports
as `StaleObjectError`. Note that `DataMapper.update` rolls the in-memory version bump back on
failure, so the caller can re-read and retry without the entity being permanently poisoned — a
detail that is easy to miss and produces a permanently unsaveable object when missed.

What still breaks. There is no transaction boundary: if the flush fails halfway, the inserts that
already ran are visible and the session's in-memory state no longer matches the database. A real
implementation wraps `commit` in `BEGIN`/`ROLLBACK` and discards the session on failure. A lazy
relation loaded after another session committed a change sees the newer data while its parent
object holds older data — the classic torn read across a lazy boundary, which is why serious ORMs
either load relations inside the same transaction snapshot or offer a `refresh()`. Deleting a
parent does not cascade to children, so the demo's `DELETE FROM books` is a deliberate leaf
delete; cascade rules belong on `Relation` as a follow-up. Finally, `LazyList` is not thread safe:
two threads touching an unloaded relation would both run the query.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** `session.query(Book).where(...).all()` handing back a *second* copy of a book
> you already loaded and have unflushed edits on. The identity map has to sit on the query path,
> not only on `get` — and a demo that only ever calls `get` will never show it.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Entities load and save, and the domain class has no `save()`, no base class and no import from
  the persistence layer.
- The class-to-table correspondence is declared as metadata rather than a hand-written method per
  table.

### Senior — expected
- The identity map fronts **every** materialisation path, the query builder included, so one row
  is one object for the life of the session.
- The unit of work records intent and replays it as one ordered flush — inserts, updates, deletes
  — and cancels an entity created and removed before flush.
- Pending entities are tracked by object identity, because two unsaved dataclasses with the same
  field values compare equal and would deduplicate each other.
- The optimistic version check rejects the second writer, and the in-memory version is rolled back
  so the loser can re-read and retry.

### Staff — differentiators
- Argues Data Mapper versus Active Record on what it buys — a domain model constructible in tests,
  one class over two schemas — rather than reciting which pattern was asked for.
- Names the missing transaction boundary: the flush is *ordered* but not *atomic*, so a half-failed
  flush poisons the session and the session must be discarded rather than retried.
- Raises the N+1 as a consequence of choosing lazy by default, and answers it with a batch
  strategy (`WHERE author_id IN (...)`) instead of flipping the default to eager.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Putting `save()` on the entity and calling it Data Mapper. If the domain object can persist
itself, you have Active Record, and the interviewer asked for the other one.

Flushing on every `add()`. It works and it is what beginners write, and it destroys the ability to
order statements, batch round trips, or cancel a create-then-delete. The whole value of the unit
of work is that nothing happens until `flush`.

Forgetting the identity map on the query path. Candidates route `get()` through the map and then
have `query().all()` construct fresh objects, so the same row now exists twice with divergent
edits. It passes every test until it does not.

Loading relations eagerly "for simplicity" and shipping the N+1. Or the opposite: making
everything lazy and then serialising a list of 500 authors, which fires 500 queries in the view
layer. Both are lazy-loading failures; the fix is a batch or join strategy on the relation, not a
different default.

Comparing entities with `==` inside the unit of work. Two distinct unsaved dataclasses with the
same field values are equal, so `entity in self._new` silently deduplicates rows that should both
be inserted. The code uses identity comparison for exactly this reason.

Bumping the version before the update succeeds and never rolling it back, which leaves a live
object whose version can never match the row again.

## Follow-up questions

1. **How would you add automatic dirty checking?** Snapshot each entity's column tuple in
   `materialise`, and at flush diff the current values against the snapshot; anything different
   joins the dirty bucket. Cost is one tuple per loaded entity and one comparison per flush.
2. **How would you support many-to-many relations?** A `ManyToMany` metadata type naming a join
   table plus both foreign keys, and a `LazyList` loader that does two selects (or one join). The
   proxy machinery does not change, only the loader closure.
3. **How would you avoid the N+1 problem on a list of parents?** Add an eager strategy: given N
   parents, issue one `WHERE author_id IN (...)` and distribute the children into each parent's
   `LazyList` pre-loaded. That is SQLAlchemy's `selectinload`, and it slots in as an alternative
   loader without touching `LazyList`.
4. **How do you make flush transactional?** Wrap `UnitOfWork.commit` in begin/commit/rollback and,
   on failure, mark the session unusable rather than clearing it — the in-memory graph no longer
   reflects any consistent database state, so reusing it is how you corrupt data.
5. **What ordering does flush need if inserts have foreign keys to each other?** Topologically sort
   the new entities by their declared relations rather than using registration order. The current
   insert-update-delete grouping is the coarse version of the same idea.
6. **How would you cache across sessions?** A second-level cache keyed by (class, pk) behind the
   identity map, invalidated on flush. It is a genuine win for reference data and a genuine
   correctness hazard for anything mutable, so it should be opt-in per mapping.
7. **How would you support composite primary keys?** Make the identity map key a tuple built from
   an `EntityMapping.pk_columns` list rather than a single `id`. Every `int(entity.id)` in the file
   becomes a call to a `key_of(entity)` helper, which is the refactor the metadata layer makes
   cheap.
8. **Where would you put soft deletes?** As a mapping-level predicate injected into every
   `QueryBuilder` for that entity, plus a `delete` that becomes an update. Doing it in the mapper
   rather than in application code is what stops one forgotten query from leaking deleted rows.

## Complexity

`Session.get` is O(1) on an identity-map hit and one indexed row read on a miss. `materialise` is
O(columns) plus O(relations) to install proxies. `UnitOfWork.register` is O(pending) because of
the identity scan — a dict keyed by `id(entity)` makes it O(1) and is the right change above a few
hundred pending entities. `flush` is O(N + D + R) statements for N new, D dirty and R removed, and
that count is the whole point. `QueryBuilder.all` is O(rows) to filter plus O(rows log rows) to
sort in this in-memory stand-in; against a real database it is whatever the index gives you.
Space is O(loaded entities) for the identity map plus O(pending) for the unit of work — which is
also why long-lived sessions leak memory and should be scoped to a request.

## Run it

```bash
python3 problems/orm-data-mapper/solution.py
```

The demo seeds two authors and four books, then shows the identity map returning the same instance
for two loads with only one `SELECT`, a `LazyList` staying unloaded until iterated, a chained
query surviving the identity map, and a unit of work holding three changes at zero statements
before emitting them in insert-update-delete order. It closes with the three failures the design
exists to catch: a create-then-delete that never reaches the database, a lost update rejected by
the version check, and a lazy relation touched after its session closed.
