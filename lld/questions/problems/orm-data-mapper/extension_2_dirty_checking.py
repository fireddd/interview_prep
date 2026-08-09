"""Extension 2 (Senior) — Automatic dirty checking by column snapshot.

`solution.py` makes the caller call `mark_dirty` after every edit, and says so in the contract: a
forgotten call is a silently dropped update. That is a fine trade until users start forgetting.
This extension removes the requirement by snapshotting each entity's mapped column values when it
is materialised and diffing at flush.

The hard parts are lifecycle, not diffing:

* **Never touch a relation.** The snapshot must read `mapping.columns` only. A naive
  `dataclasses.astuple(author)` walks `author.books`, which is a `LazyList`, which fires a
  `SELECT` — so change detection would turn every flush into an N+1 storm. The demo asserts the
  flush issues zero `SELECT`s and leaves the relation unloaded.
* **Snapshot once, refresh on success.** Re-materialising a row you already hold (a query hitting
  the identity map) must not re-baseline from the live object, or your pending edit is erased and
  the update is lost. Conversely the baseline *must* be refreshed after a successful flush, or the
  entity stays permanently dirty and every later flush re-issues its `UPDATE` and burns a version.
* **Failure must not refresh.** A flush that dies on `StaleObjectError` leaves the baseline stale
  on purpose, so the entity is still reported as changed and the work is not lost.
* **Removed beats dirty.** `remove` untracks, so an entity that was edited *and* removed emits one
  `DELETE` and no `UPDATE`. Create-then-delete still emits nothing at all.

Client contract delta:
* `Session.mark_dirty` becomes **optional**. It is still accepted and is still idempotent (the
  unit of work dedupes by identity), so existing code is unchanged; it is now a no-op hint.
* Flush cost changes from O(changed entities) to O(loaded entities x columns) *comparisons*. The
  statement count is unchanged at O(changed) — that guarantee is the one that mattered.
* New read-only view `TrackingSession.changed()` for assertions and diagnostics.
* Residual sharp edge, stated rather than hidden: detection is by value comparison against a
  shallow snapshot, so mutating a mutable column value *in place* (a list stored in one column) is
  invisible — snapshot and entity share the object. Columns holding mutable values need either an
  immutable domain type (a tuple) or a copying converter.

    python3 problems/orm-data-mapper/extension_2_dirty_checking.py
"""
from __future__ import annotations

from typing import Any

from solution import (
    Author,
    Book,
    Database,
    MapperRegistry,
    Session,
    StaleObjectError,
    build_registry,
    seed,
)


class TrackingSession(Session):
    """Session that discovers its own dirty entities instead of being told about them.

    Snapshots are keyed by `id(entity)` and hold a strong reference to the entity, which both
    keeps the key valid and matches the identity map's own lifetime — a session is request-scoped,
    so this leaks no more than the identity map already does.
    """

    def __init__(self, db: Database, registry: MapperRegistry) -> None:
        super().__init__(db, registry)
        self._registry_ref = registry
        self._snapshots: dict[int, tuple[Any, tuple[Any, ...]]] = {}
        self._added: list[Any] = []

    # -- snapshot plumbing -------------------------------------------------
    def _columns_of(self, entity: Any) -> tuple[Any, ...]:
        mapping = self._registry_ref.mapping_for(type(entity))
        # Columns only. Relations are proxies; reading one would fire its SELECT.
        return tuple(getattr(entity, column.attr) for column in mapping.columns)

    def _track(self, entity: Any, *, rebaseline: bool = False) -> None:
        key = id(entity)
        if rebaseline or key not in self._snapshots:
            self._snapshots[key] = (entity, self._columns_of(entity))

    def changed(self) -> list[Any]:
        """Tracked entities whose mapped columns differ from their baseline."""
        return [entity for entity, snap in self._snapshots.values()
                if self._columns_of(entity) != snap]

    # -- overridden seams --------------------------------------------------
    def materialise(self, entity_type: type, row: dict[str, Any]) -> Any:
        entity = super().materialise(entity_type, row)
        self._track(entity)  # first sighting only: never re-baseline a live, edited object
        return entity

    def add(self, entity: Any) -> None:
        super().add(entity)
        self._added.append(entity)

    def remove(self, entity: Any) -> None:
        super().remove(entity)
        self._snapshots.pop(id(entity), None)
        self._added = [e for e in self._added if e is not entity]

    def flush(self) -> None:
        for entity in self.changed():
            super().mark_dirty(entity)
        super().flush()  # may raise: baselines below are deliberately left stale on failure
        for entity, _ in list(self._snapshots.values()):
            self._track(entity, rebaseline=True)
        for entity in self._added:
            if getattr(entity, "id", None) is not None:  # a cancelled create never got one
                self._track(entity, rebaseline=True)
        self._added.clear()


def main() -> None:
    db = Database()
    seed(db)
    registry = build_registry()
    session = TrackingSession(db, registry)

    print("== an edit with no mark_dirty is no longer a lost update ==")
    ada = session.get(Author, 1)
    knuth = session.get(Author, 2)
    db.statements.clear()
    ada.country = "England"
    assert session.changed() == [ada], session.changed()
    assert session.pending == 0, "detection happens at flush, not at edit"
    session.flush()
    assert len(db.statements) == 1, db.statements
    assert db.statements[0].startswith("UPDATE authors SET ... WHERE id=1"), db.statements
    assert ada.version == 2, ada.version
    assert knuth.version == 1, "an untouched entity must not be written"
    print(f"  {db.statements[0]}")

    print("\n== detection never touches a lazy relation ==")
    assert not ada.books.loaded and not knuth.books.loaded
    db.statements.clear()
    knuth.country = "USA"
    session.flush()
    assert [s for s in db.statements if s.startswith("SELECT")] == [], db.statements
    assert not knuth.books.loaded, "diffing must read columns, never relations"
    print(f"  flush issued {len(db.statements)} statement(s), 0 SELECTs, relation still unloaded")

    print("\n== baselines refresh on success, so a clean flush is free ==")
    db.statements.clear()
    session.flush()
    assert db.statements == [], db.statements
    assert (ada.version, knuth.version) == (2, 2), (ada.version, knuth.version)
    print("  second flush with no edits -> 0 statements, versions unchanged")

    print("\n== an edit reverted before flush is not an update ==")
    db.statements.clear()
    ada.country = "Britain"
    ada.country = "England"
    assert session.changed() == []
    session.flush()
    assert db.statements == [], db.statements
    assert ada.version == 2, ada.version
    print("  set and unset -> 0 statements (explicit marking would have written)")

    print("\n== re-materialising an edited row must not erase the edit ==")
    db.statements.clear()
    ada.name = "Ada Byron"
    again = session.query(Author).where("id", "=", 1).all()
    assert again[0] is ada, "identity map must return the pending object"
    assert session.changed() == [ada], "the query must not re-baseline the snapshot"
    session.flush()
    assert db.select_one("authors", 1)["name"] == "Ada Byron"
    assert ada.version == 3, ada.version
    print("  query() through the identity map, then flush -> edit survived")

    print("\n== inserts join the tracker after they get a primary key ==")
    db.statements.clear()
    fresh = Book("Literate Programming", 1984, knuth.id)
    session.add(fresh)
    session.flush()
    assert fresh.id == 5 and fresh.version == 1, (fresh.id, fresh.version)
    assert len(db.statements) == 1 and db.statements[0].startswith("INSERT")
    db.statements.clear()
    fresh.year = 1992  # no mark_dirty, and it was never materialised from a row
    session.flush()
    assert len(db.statements) == 1 and db.statements[0].startswith("UPDATE books")
    assert db.select_one("books", 5)["year"] == 1992
    assert fresh.version == 2, fresh.version
    print("  inserted, then edited without mark_dirty -> INSERT then UPDATE")

    print("\n== removal wins over dirtiness, and a cancelled create writes nothing ==")
    doomed = session.get(Book, 1)
    db.statements.clear()
    doomed.title = "edited on the way to the shredder"
    session.remove(doomed)
    ghost = Book("Retracted Paper", 2020, 2)
    session.add(ghost)
    session.remove(ghost)
    session.flush()
    assert db.statements == ["DELETE FROM books WHERE id=1"], db.statements
    print(f"  {db.statements} (no UPDATE, no INSERT)")

    print("\n== a failed flush leaves the baseline stale on purpose ==")
    other = TrackingSession(db, registry)
    other.get(Author, 2).country = "United States"
    other.flush()  # bumps the row to version 3 under us
    db.statements.clear()
    knuth.country = "US of A"
    try:
        session.flush()
        raise AssertionError("expected StaleObjectError")
    except StaleObjectError as exc:
        print(f"  second writer rejected: {exc}")
    assert knuth.version == 2, "the in-memory bump must roll back"
    assert session.changed() == [knuth], "work must still be visible for a retry"
    print("  changed() still reports it, so the edit is not silently swallowed")
    print("  (the session itself is now unusable — see extension 3 for why)")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
