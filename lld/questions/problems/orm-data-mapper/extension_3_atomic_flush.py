"""Extension 3 (Staff) — Atomic flush, and the session it cannot save.

The contract is blunt about the hole: "**Not atomic.** There is no transaction boundary: a flush
that fails partway leaves the earlier statements applied while the session's in-memory state no
longer matches the database." Ops now has the receipts — a nightly job died between the INSERT and
the UPDATE and left orphan `books` rows pointing at an author that was never re-parented. The ask
is one line: make flush all-or-nothing.

THE TENSION. "All-or-nothing" is two promises wearing one word, and only one of them is
deliverable. The database side is easy: keep an undo log per statement, replay it backwards on
failure. The object side is not. By the time the flush raises:

* the new `Book` already has `id = 5` and `version = 1`, assigned by `DataMapper.insert` before
  the statement ran, and nothing hands ids back;
* the identity map has been polluted with entities whose rows no longer exist;
* and the caller's own edits — `author.country = "England"` — are still sitting on the object.
  Undoing *those* means an entity-wide snapshot, which is a different feature with a different
  cost, and even then a domain object the caller still holds a reference to cannot be un-edited
  from underneath them.

So a flush that is atomic in the database and silently non-atomic in memory is worse than no
atomicity at all: it looks retryable and is not. `session.flush()` a second time and the in-memory
`Book` — which already has a primary key — is re-inserted under an id no sequence will ever hand
out again, or the version check rejects an update whose in-memory version was already bumped.

THE RESOLUTION. Deliver database atomicity, and turn the contract's *advice* ("discard the
session") into an *enforced* postcondition. On failure the session is poisoned: every subsequent
call raises `SessionPoisonedError`. Atomicity buys a clean database, not a reusable session, and
saying so in the type system is the difference between a guarantee and a trap. Retry means opening
a new session and redoing the work from the domain layer, which is exactly what a real ORM's
"rollback invalidates the session" rule means.

Client contract delta (the parts a caller must re-read):
* `Session.flush()` is now **atomic in the database**: on failure no statement from that flush
  survives. The insert-then-update-then-delete ordering is unchanged, now bracketed by
  BEGIN/COMMIT in the statement log.
* `Session.flush()` on failure **poisons the session**. Previously the failed flush left pending
  changes registered and further calls were merely unwise; now `get`, `query`, `add`,
  `mark_dirty`, `remove` and `flush` all raise `SessionPoisonedError`. `close()` is still allowed,
  because you must always be able to let go.
* **Primary keys and sequence values are not rolled back.** A rolled-back insert burns its id,
  exactly like a real `SEQUENCE`, and the in-memory entity keeps the id it was given. The demo
  asserts both, because that orphaned-id-on-a-live-object is the single fact that forces the
  poisoning.
* **Not isolation.** Rollback restores before-images, so it undoes a row this transaction touched
  regardless of who else wrote it in between. Real engines hold row locks for the transaction's
  life; here `Session` is single-threaded and any interleaved write to a row we also update is
  caught by the version check first, so the exposure is narrow — but it is real, and "atomic" must
  not be read as "serialisable".

    python3 problems/orm-data-mapper/extension_3_atomic_flush.py
"""
from __future__ import annotations

from typing import Any

from solution import (
    Author,
    Book,
    Database,
    MapperRegistry,
    OrmError,
    QueryBuilder,
    Session,
    StaleObjectError,
    build_registry,
    seed,
)


class SessionPoisonedError(OrmError):
    """A flush failed and rolled back; this session no longer describes any consistent state."""


class TransactionalDatabase(Database):
    """`Database` plus BEGIN/COMMIT/ROLLBACK, implemented as a per-statement undo log.

    Subclassing rather than wrapping, so the base keeps ownership of the lock and of the table
    dicts — an undo entry is captured just before the statement runs and applied in reverse on
    rollback. Sequence values are deliberately *not* restored: burned ids are how real sequences
    behave, and pretending otherwise would hide the fact that a rolled-back entity is still
    carrying a primary key.
    """

    def __init__(self) -> None:
        super().__init__()
        self._undo: list[tuple[str, str, int, dict[str, Any] | None]] | None = None

    # -- transaction control ----------------------------------------------
    def begin(self) -> None:
        if self._undo is not None:
            raise OrmError("transaction already open")
        self._undo = []
        self.statements.append("BEGIN")

    def commit(self) -> None:
        self._undo = None
        self.statements.append("COMMIT")

    def rollback(self) -> None:
        undo = self._undo or []
        self._undo = None
        with self._lock:
            for _kind, table, pk, before in reversed(undo):
                if before is None:
                    self._tables[table].pop(pk, None)
                else:
                    self._tables[table][pk] = before
        self.statements.append("ROLLBACK")

    def _capture(self, kind: str, table: str, pk: int) -> None:
        if self._undo is None:
            return  # autocommit: unchanged behaviour for callers that never begin
        with self._lock:
            row = self._tables[table].get(pk)
        self._undo.append((kind, table, pk, dict(row) if row is not None else None))

    # -- statements --------------------------------------------------------
    def insert(self, table: str, row: dict[str, Any]) -> None:
        self._capture("insert", table, int(row["id"]))
        super().insert(table, row)

    def update(self, table: str, row: dict[str, Any], expected_version: int) -> None:
        self._capture("update", table, int(row["id"]))
        super().update(table, row, expected_version)

    def delete(self, table: str, pk: int) -> None:
        self._capture("delete", table, pk)
        super().delete(table, pk)


class AtomicSession(Session):
    """Session whose flush is a transaction, and which refuses to be reused after one fails."""

    def __init__(self, db: TransactionalDatabase, registry: MapperRegistry) -> None:
        super().__init__(db, registry)
        self._tx_db = db
        self._poisoned = False

    @property
    def poisoned(self) -> bool:
        return self._poisoned

    def _check(self) -> None:
        if self._poisoned:
            raise SessionPoisonedError("flush rolled back; open a new session and redo the work")

    # -- guarded surface ---------------------------------------------------
    def get(self, entity_type: type, pk: int) -> Any:
        self._check()
        return super().get(entity_type, pk)

    def query(self, entity_type: type) -> QueryBuilder:
        self._check()
        return super().query(entity_type)

    def add(self, entity: Any) -> None:
        self._check()
        super().add(entity)

    def mark_dirty(self, entity: Any) -> None:
        self._check()
        super().mark_dirty(entity)

    def remove(self, entity: Any) -> None:
        self._check()
        super().remove(entity)

    def flush(self) -> None:
        self._check()
        if self.pending == 0:
            return  # an empty transaction is noise in the log, nothing else
        self._tx_db.begin()
        try:
            super().flush()
        except Exception:
            self._tx_db.rollback()
            self._poisoned = True
            raise
        self._tx_db.commit()

    # close() stays open on purpose: letting go must always be legal.


def kinds(statements: list[str]) -> list[str]:
    return [s.split()[0] for s in statements]


def stage_doomed_flush(db: Database, session: Session, registry: MapperRegistry) -> Book:
    """Load author 1, let a second session move it, then queue an insert plus a stale update."""
    author = session.get(Author, 1)
    rival = Session(db, registry)
    moved = rival.get(Author, 1)
    moved.country = "England"
    rival.mark_dirty(moved)
    rival.flush()  # author 1 is now at version 2; our `author` still believes version 1

    orphan = Book("Orphaned Chapter", 2024, author.id)
    session.add(orphan)
    author.country = "Britain"
    session.mark_dirty(author)
    db.statements.clear()
    return orphan


def main() -> None:
    registry = build_registry()

    print("== control: the flush as shipped, failing halfway ==")
    plain_db = Database()
    seed(plain_db)
    plain = Session(plain_db, registry)
    orphan = stage_doomed_flush(plain_db, plain, registry)
    try:
        plain.flush()
        raise AssertionError("expected StaleObjectError")
    except StaleObjectError as exc:
        print(f"  flush died on: {exc}")
    assert kinds(plain_db.statements) == ["INSERT"], plain_db.statements
    assert plain_db.select_one("books", 5) is not None, "the orphan row survived the failure"
    assert len(plain_db.select("books")) == 5
    print("  INSERT applied, UPDATE rejected -> orphan books#5 is now permanent")

    print("\n== atomic: same failure, nothing survives it ==")
    db = TransactionalDatabase()
    seed(db)
    session = AtomicSession(db, registry)
    orphan = stage_doomed_flush(db, session, registry)
    try:
        session.flush()
        raise AssertionError("expected StaleObjectError")
    except StaleObjectError as exc:
        print(f"  flush died on: {exc}")
    assert kinds(db.statements) == ["BEGIN", "INSERT", "ROLLBACK"], db.statements
    print(f"  statements: {db.statements}")
    assert db.select_one("books", 5) is None, "the insert must be gone"
    assert len(db.select("books")) == 4
    author_row = db.select_one("authors", 1)
    assert author_row["country"] == "England" and author_row["version"] == 2, author_row
    print("  books#5 rolled back; the rival's committed England/v2 is untouched")

    print("\n== why the session must still be discarded ==")
    # This is the fact that defeats "atomic therefore retryable".
    assert orphan.id == 5 and orphan.version == 1, (orphan.id, orphan.version)
    assert db.select_one("books", 5) is None
    print(f"  in memory: orphan.id={orphan.id} version={orphan.version}; in the database: no row")
    assert session.poisoned
    for call in (lambda: session.get(Author, 2),
                 lambda: session.query(Book).all(),
                 lambda: session.add(Book("Anything", 2025, 1)),
                 lambda: session.flush()):
        try:
            call()
            raise AssertionError("expected SessionPoisonedError")
        except SessionPoisonedError:
            pass
    print("  get / query / add / flush all raise SessionPoisonedError")
    session.close()  # still legal
    print("  close() still allowed")

    print("\n== the burned id is not reused, exactly like a real sequence ==")
    retry = AtomicSession(db, registry)
    redone = Book("Orphaned Chapter", 2024, 1)
    retry.add(redone)
    retry.flush()
    assert redone.id == 6, redone.id
    assert db.select_one("books", 6) is not None and db.select_one("books", 5) is None
    print(f"  retry in a fresh session inserted books#{redone.id} (id 5 stays burned)")

    print("\n== the happy path keeps its ordering guarantee ==")
    db.statements.clear()
    worker = AtomicSession(db, registry)
    knuth = worker.get(Author, 2)
    doomed = worker.get(Book, 1)
    db.statements.clear()
    worker.add(Book("Selected Papers", 1996, 2))
    knuth.country = "USA"
    worker.mark_dirty(knuth)
    worker.remove(doomed)
    assert worker.pending == 3 and db.statements == []
    worker.flush()
    flushed = list(db.statements)
    assert kinds(flushed) == ["BEGIN", "INSERT", "UPDATE", "DELETE", "COMMIT"], flushed
    assert not worker.poisoned and worker.pending == 0
    assert db.select_one("authors", 2)["country"] == "USA"
    assert db.select_one("books", 1) is None
    for stmt in flushed:
        print(f"    {stmt}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
