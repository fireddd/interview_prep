"""ORM with the Data Mapper pattern: identity map, unit of work, lazy relations, query builder.

The central abstraction is the Session: it owns an IdentityMap so a row maps to exactly one
object, a UnitOfWork that batches inserts/updates/deletes into one ordered flush, and LazyList
proxies that fetch a relation only when touched.
Patterns: Data Mapper, Identity Map, Unit of Work, Virtual Proxy (lazy loading), Builder
(QueryBuilder), Registry (MapperRegistry), Metadata Mapping (Column/EntityMapping).
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class OrmError(Exception):
    """Base for everything this ORM raises."""


class EntityNotFoundError(OrmError):
    """No row with that primary key."""


class UnmappedEntityError(OrmError):
    """No mapping registered for this class."""


class StaleObjectError(OrmError):
    """Optimistic lock failed: the row changed under us."""


class DetachedInstanceError(OrmError):
    """Lazy relation touched after its session was closed."""


# ---------------------------------------------------------------------------
# Fake database: a dict of tables, each a dict of pk -> row
# ---------------------------------------------------------------------------


class Database:
    """Stands in for a DBAPI connection. Rows are plain dicts; the ORM never leaks them.
    A single lock serialises statements, mimicking one connection per transaction."""

    def __init__(self) -> None:
        self._tables: dict[str, dict[int, dict[str, Any]]] = {}
        self._sequences: dict[str, int] = {}
        self._lock = threading.Lock()
        self.statements: list[str] = []

    def create_table(self, name: str) -> None:
        self._tables.setdefault(name, {})
        self._sequences.setdefault(name, 0)

    def next_id(self, table: str) -> int:
        with self._lock:
            self._sequences[table] += 1
            return self._sequences[table]

    def insert(self, table: str, row: dict[str, Any]) -> None:
        with self._lock:
            self.statements.append(f"INSERT INTO {table} (id={row['id']})")
            self._tables[table][int(row["id"])] = dict(row)

    def update(self, table: str, row: dict[str, Any], expected_version: int) -> None:
        with self._lock:
            current = self._tables[table].get(int(row["id"]))
            if current is None:
                raise EntityNotFoundError(f"{table}#{row['id']}")
            # Optimistic concurrency: the UPDATE carries the version it read.
            if current["version"] != expected_version:
                raise StaleObjectError(f"{table}#{row['id']} version {expected_version}")
            self.statements.append(f"UPDATE {table} SET ... WHERE id={row['id']} "
                                   f"AND version={expected_version}")
            self._tables[table][int(row["id"])] = dict(row)

    def delete(self, table: str, pk: int) -> None:
        with self._lock:
            self.statements.append(f"DELETE FROM {table} WHERE id={pk}")
            self._tables[table].pop(pk, None)

    def select(self, table: str, predicate: Callable[[dict[str, Any]], bool] | None = None,
               ) -> list[dict[str, Any]]:
        with self._lock:
            self.statements.append(f"SELECT * FROM {table}")
            rows = list(self._tables[table].values())
        return [dict(r) for r in rows if predicate is None or predicate(r)]

    def select_one(self, table: str, pk: int) -> dict[str, Any] | None:
        with self._lock:
            self.statements.append(f"SELECT * FROM {table} WHERE id={pk}")
            row = self._tables[table].get(pk)
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Domain model — persistence-ignorant, which is the whole point of Data Mapper
# ---------------------------------------------------------------------------


@dataclass
class Author:
    name: str
    country: str
    id: int | None = None
    version: int = 0
    books: Sequence["Book"] = field(default_factory=list, repr=False)


@dataclass
class Book:
    title: str
    year: int
    author_id: int | None = None
    id: int | None = None
    version: int = 0


# ---------------------------------------------------------------------------
# Metadata mapping
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Column:
    attr: str
    column: str


@dataclass(frozen=True, slots=True)
class Relation:
    """One-to-many: `attr` on the parent holds children of `target` joined on `foreign_key`."""

    attr: str
    target: type
    foreign_key: str


@dataclass(frozen=True, slots=True)
class EntityMapping:
    """Declarative description of how one class becomes one table."""

    entity: type
    table: str
    columns: tuple[Column, ...]
    relations: tuple[Relation, ...] = ()


class MapperRegistry:
    """Registry of mappings, keyed by class. Lets any mapper find another's metadata."""

    def __init__(self) -> None:
        self._by_entity: dict[type, EntityMapping] = {}

    def register(self, mapping: EntityMapping) -> None:
        self._by_entity[mapping.entity] = mapping

    def mapping_for(self, entity: type) -> EntityMapping:
        try:
            return self._by_entity[entity]
        except KeyError as exc:
            raise UnmappedEntityError(entity.__name__) from exc


# ---------------------------------------------------------------------------
# Data Mapper: the only object that knows both the class and the table
# ---------------------------------------------------------------------------


class DataMapper(ABC):
    """Translates between domain objects and rows. The domain class stays clean."""

    def __init__(self, mapping: EntityMapping, db: Database) -> None:
        self.mapping = mapping
        self._db = db

    @abstractmethod
    def to_row(self, entity: Any) -> dict[str, Any]: ...

    @abstractmethod
    def to_entity(self, row: dict[str, Any]) -> Any: ...

    def insert(self, entity: Any) -> None:
        if getattr(entity, "id", None) is None:
            entity.id = self._db.next_id(self.mapping.table)
        entity.version = 1
        self._db.insert(self.mapping.table, self.to_row(entity))

    def update(self, entity: Any) -> None:
        expected = entity.version
        entity.version = expected + 1
        try:
            self._db.update(self.mapping.table, self.to_row(entity), expected)
        except StaleObjectError:
            entity.version = expected  # roll the in-memory bump back
            raise

    def delete(self, entity: Any) -> None:
        self._db.delete(self.mapping.table, int(entity.id))


class ReflectiveMapper(DataMapper):
    """Generic mapper driven entirely by `EntityMapping` metadata — no per-class code.
    A hand-written subclass is still possible when a table needs bespoke translation."""

    def to_row(self, entity: Any) -> dict[str, Any]:
        row = {c.column: getattr(entity, c.attr) for c in self.mapping.columns}
        row["id"], row["version"] = entity.id, entity.version
        return row

    def to_entity(self, row: dict[str, Any]) -> Any:
        kwargs = {c.attr: row[c.column] for c in self.mapping.columns}
        entity = self.mapping.entity(**kwargs)
        entity.id, entity.version = row["id"], row["version"]
        return entity


# ---------------------------------------------------------------------------
# Identity map
# ---------------------------------------------------------------------------


class IdentityMap:
    """Guarantees one in-memory object per (class, pk) inside a session. Two loads of the
    same row return the *same* object, so edits cannot diverge."""

    def __init__(self) -> None:
        self._objects: dict[tuple[type, int], Any] = {}
        self.hits = 0
        self.misses = 0

    def get(self, entity_type: type, pk: int) -> Any | None:
        found = self._objects.get((entity_type, pk))
        if found is None:
            self.misses += 1
        else:
            self.hits += 1
        return found

    def put(self, entity: Any) -> Any:
        key = (type(entity), int(entity.id))
        return self._objects.setdefault(key, entity)

    def remove(self, entity: Any) -> None:
        if getattr(entity, "id", None) is not None:  # never persisted, never indexed
            self._objects.pop((type(entity), int(entity.id)), None)

    def __len__(self) -> int:
        return len(self._objects)


# ---------------------------------------------------------------------------
# Unit of work
# ---------------------------------------------------------------------------


class Op(Enum):
    NEW = "new"
    DIRTY = "dirty"
    REMOVED = "removed"


class UnitOfWork:
    """Accumulates intent and replays it in one ordered flush: inserts, then updates, then
    deletes. Ordering matters — children must exist before a parent references them, and
    deletes go last so a delete-then-insert of the same key does not resurrect a row."""

    def __init__(self) -> None:
        self._new: list[Any] = []
        self._dirty: list[Any] = []
        self._removed: list[Any] = []

    @staticmethod
    def _contains(bucket: list[Any], entity: Any) -> bool:
        # Identity, not equality: two distinct unsaved rows can be `==` as dataclasses.
        return any(e is entity for e in bucket)

    def register(self, entity: Any, op: Op) -> None:
        if op is Op.REMOVED and self._contains(self._new, entity):
            # Created and deleted before flush: the database must never hear about it.
            self._new[:] = [e for e in self._new if e is not entity]
            self._dirty[:] = [e for e in self._dirty if e is not entity]
            return
        bucket = {Op.NEW: self._new, Op.DIRTY: self._dirty, Op.REMOVED: self._removed}[op]
        if not self._contains(bucket, entity):
            bucket.append(entity)

    @property
    def pending(self) -> int:
        return len(self._new) + len(self._dirty) + len(self._removed)

    def commit(self, mapper_for: Callable[[type], DataMapper]) -> list[Any]:
        """Returns the entities that were inserted, so the session can index them."""
        inserted = list(self._new)
        for entity in self._new:
            mapper_for(type(entity)).insert(entity)
        for entity in self._dirty:
            if self._contains(self._new, entity) or self._contains(self._removed, entity):
                continue  # already persisted by the insert pass, or about to disappear
            mapper_for(type(entity)).update(entity)
        for entity in self._removed:
            mapper_for(type(entity)).delete(entity)
        self.clear()
        return inserted

    def clear(self) -> None:
        self._new.clear()
        self._dirty.clear()
        self._removed.clear()


# ---------------------------------------------------------------------------
# Lazy loading proxy
# ---------------------------------------------------------------------------


class LazyList(Sequence[Any]):
    """Virtual Proxy for a to-many relation. Behaves like a list, but issues the SELECT the
    first time anything reads it — and exactly once thereafter."""

    __slots__ = ("_loader", "_items", "loaded")

    def __init__(self, loader: Callable[[], list[Any]]) -> None:
        self._loader = loader
        self._items: list[Any] | None = None
        self.loaded = False

    def _resolve(self) -> list[Any]:
        if self._items is None:
            self._items = self._loader()
            self.loaded = True
        return self._items

    def __getitem__(self, index: int) -> Any:  # type: ignore[override]
        return self._resolve()[index]

    def __len__(self) -> int:
        return len(self._resolve())

    def __iter__(self) -> Iterator[Any]:
        return iter(self._resolve())

    def __repr__(self) -> str:
        return "LazyList(<unloaded>)" if not self.loaded else f"LazyList({self._items!r})"


# ---------------------------------------------------------------------------
# Query builder
# ---------------------------------------------------------------------------


class QueryBuilder:
    """Fluent Builder producing a filtered, sorted, limited result set. Deliberately tiny:
    it composes Python predicates, but the shape is the shape a SQL builder has."""

    def __init__(self, session: "Session", entity: type) -> None:
        self._session = session
        self._entity = entity
        self._predicates: list[Callable[[dict[str, Any]], bool]] = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def where(self, column: str, op: str, value: Any) -> "QueryBuilder":
        ops: dict[str, Callable[[Any, Any], bool]] = {
            "=": lambda a, b: a == b,
            "!=": lambda a, b: a != b,
            "<": lambda a, b: a < b,
            ">": lambda a, b: a > b,
        }
        compare = ops[op]
        self._predicates.append(lambda row: compare(row[column], value))
        return self

    def order_by(self, column: str, descending: bool = False) -> "QueryBuilder":
        self._order = (column, descending)
        return self

    def limit(self, n: int) -> "QueryBuilder":
        self._limit = n
        return self

    def all(self) -> list[Any]:
        mapper = self._session.mapper_for(self._entity)
        checks = list(self._predicates)
        predicate = (lambda row: all(p(row) for p in checks)) if checks else None
        rows = self._session.db.select(mapper.mapping.table, predicate)
        if self._order:
            column, descending = self._order
            rows.sort(key=lambda r: r[column], reverse=descending)
        if self._limit is not None:
            rows = rows[: self._limit]
        # Route every row through the session so the identity map still holds.
        return [self._session.materialise(self._entity, row) for row in rows]

    def first(self) -> Any | None:
        results = self.limit(1).all()
        return results[0] if results else None


# ---------------------------------------------------------------------------
# Session — the façade the application actually uses
# ---------------------------------------------------------------------------


class Session:
    """Owns the identity map and the unit of work for one logical transaction. Not thread
    safe by design: a session belongs to one thread, the way SQLAlchemy's does. The lock
    lives in Database, where the real contention is."""

    def __init__(self, db: Database, registry: MapperRegistry) -> None:
        self.db = db
        self._registry = registry
        self._identity = IdentityMap()
        self._uow = UnitOfWork()
        self._mappers: dict[type, DataMapper] = {}
        self._closed = False

    # -- infrastructure ----------------------------------------------------
    def mapper_for(self, entity: type) -> DataMapper:
        if entity not in self._mappers:
            self._mappers[entity] = ReflectiveMapper(self._registry.mapping_for(entity), self.db)
        return self._mappers[entity]

    @property
    def identity_map(self) -> IdentityMap:
        return self._identity

    @property
    def pending(self) -> int:
        return self._uow.pending

    def materialise(self, entity_type: type, row: dict[str, Any]) -> Any:
        """Row -> object, via the identity map so a pk always yields the same instance."""
        existing = self._identity.get(entity_type, int(row["id"]))
        if existing is not None:
            return existing
        entity = self.mapper_for(entity_type).to_entity(row)
        self._attach_relations(entity)
        return self._identity.put(entity)

    def _attach_relations(self, entity: Any) -> None:
        for relation in self._registry.mapping_for(type(entity)).relations:
            setattr(entity, relation.attr, self._lazy_relation(entity, relation))

    def _lazy_relation(self, parent: Any, relation: Relation) -> LazyList:
        parent_id = int(parent.id)

        def load() -> list[Any]:
            if self._closed:
                raise DetachedInstanceError(
                    f"{type(parent).__name__}#{parent_id}.{relation.attr}")
            return self.query(relation.target).where(relation.foreign_key, "=", parent_id).all()

        return LazyList(load)

    # -- public API --------------------------------------------------------
    def get(self, entity_type: type, pk: int) -> Any:
        cached = self._identity.get(entity_type, pk)
        if cached is not None:
            return cached
        row = self.db.select_one(self._registry.mapping_for(entity_type).table, pk)
        if row is None:
            raise EntityNotFoundError(f"{entity_type.__name__}#{pk}")
        return self.materialise(entity_type, row)

    def query(self, entity_type: type) -> QueryBuilder:
        return QueryBuilder(self, entity_type)

    def add(self, entity: Any) -> None:
        self._uow.register(entity, Op.NEW)

    def mark_dirty(self, entity: Any) -> None:
        self._uow.register(entity, Op.DIRTY)

    def remove(self, entity: Any) -> None:
        self._uow.register(entity, Op.REMOVED)
        self._identity.remove(entity)

    def flush(self) -> None:
        """The one place where writes hit the database, in a deterministic order.
        Newly inserted entities join the identity map now that they have a primary key."""
        for entity in self._uow.commit(self.mapper_for):
            self._identity.put(entity)

    def close(self) -> None:
        self._uow.clear()
        self._closed = True


# ---------------------------------------------------------------------------
# Wiring helpers
# ---------------------------------------------------------------------------


def build_registry() -> MapperRegistry:
    registry = MapperRegistry()
    registry.register(EntityMapping(
        entity=Author,
        table="authors",
        columns=(Column("name", "name"), Column("country", "country")),
        relations=(Relation("books", Book, "author_id"),),
    ))
    registry.register(EntityMapping(
        entity=Book,
        table="books",
        columns=(Column("title", "title"), Column("year", "year"),
                 Column("author_id", "author_id")),
    ))
    return registry


def seed(db: Database) -> None:
    db.create_table("authors")
    db.create_table("books")
    registry = build_registry()
    session = Session(db, registry)
    ada = Author("Ada Lovelace", "UK")
    knuth = Author("Donald Knuth", "US")
    session.add(ada)
    session.add(knuth)
    session.flush()
    for title, year, author in [("Notes on the Analytical Engine", 1843, ada),
                                ("TAOCP Vol 1", 1968, knuth),
                                ("TAOCP Vol 2", 1969, knuth),
                                ("Concrete Mathematics", 1989, knuth)]:
        session.add(Book(title, year, author.id))
    session.flush()
    session.close()


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    db = Database()
    seed(db)
    registry = build_registry()
    db.statements.clear()

    print("== identity map ==")
    session = Session(db, registry)
    knuth_a = session.get(Author, 2)
    knuth_b = session.get(Author, 2)
    assert knuth_a is knuth_b, "identity map must return the same instance"
    print(f"two get(Author, 2) calls -> same object: {knuth_a is knuth_b} "
          f"(hits={session.identity_map.hits}, misses={session.identity_map.misses})")
    assert sum(1 for s in db.statements if "authors WHERE id=2" in s) == 1
    print(f"  SQL issued: {db.statements}")

    print("\n== lazy relation ==")
    books = knuth_a.books
    assert isinstance(books, LazyList) and not books.loaded
    print(f"  before touch: {books!r}")
    titles = [b.title for b in books]
    assert books.loaded and len(titles) == 3, titles
    print(f"  after touch:  {titles}")
    # The relation went through the session, so books are in the identity map too.
    assert session.get(Book, 2) is books[0]
    print(f"  identity map now holds {len(session.identity_map)} objects")

    print("\n== query builder ==")
    recent = session.query(Book).where("year", ">", 1900).order_by("year", descending=True).limit(2)
    rows = recent.all()
    assert [b.title for b in rows] == ["Concrete Mathematics", "TAOCP Vol 2"], rows
    print(f"  year > 1900, desc, limit 2 -> {[b.title for b in rows]}")

    print("\n== unit of work batches writes ==")
    doomed = session.get(Book, 1)
    db.statements.clear()
    knuth_a.country = "USA"
    session.mark_dirty(knuth_a)
    session.add(Book("The Art of Computer Programming Vol 3", 1973, knuth_a.id))
    session.remove(doomed)
    assert session.pending == 3 and db.statements == [], db.statements
    print(f"  3 changes registered, {len(db.statements)} statements issued so far")
    session.flush()
    print("  after flush:")
    for stmt in db.statements:
        print(f"    {stmt}")
    assert db.statements[0].startswith("INSERT"), db.statements
    assert db.statements[1].startswith("UPDATE"), db.statements
    assert db.statements[-1].startswith("DELETE"), db.statements
    assert session.pending == 0

    print("\n== create-then-delete never reaches the database ==")
    db.statements.clear()
    ghost = Book("Retracted Paper", 2020, 2)
    session.add(ghost)
    session.remove(ghost)
    session.flush()
    assert db.statements == [], db.statements
    print("  registered NEW then REMOVED -> 0 statements")

    print("\n== optimistic lock catches a lost update ==")
    other = Session(db, registry)
    a1 = session.get(Author, 1)
    a2 = other.get(Author, 1)
    assert a1 is not a2, "different sessions must not share instances"
    a1.country = "England"
    session.mark_dirty(a1)
    session.flush()
    a2.country = "Britain"
    other.mark_dirty(a2)
    try:
        other.flush()
        raise AssertionError("expected StaleObjectError")
    except StaleObjectError as exc:
        print(f"  second writer rejected: {exc}")

    print("\n== detached instance ==")
    detached_session = Session(db, registry)
    author = detached_session.get(Author, 1)
    relation = author.books
    assert not relation.loaded
    detached_session.close()
    try:
        len(relation)
        raise AssertionError("expected DetachedInstanceError")
    except DetachedInstanceError as exc:
        print(f"  touching an unloaded relation after close() raised: {exc}")

    print("\nall assertions passed")


if __name__ == "__main__":
    demo()
