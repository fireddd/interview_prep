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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
