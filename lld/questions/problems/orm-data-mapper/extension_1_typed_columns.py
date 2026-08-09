"""Extension 1 (SDE-1) — Typed columns for values a table cannot store natively.

A `Publisher` has a `date` and a tuple of imprints. The table has one text column each. Something
has to encode `date(1935, 7, 30)` as `"1935-07-30"` and `("Pelican", "Puffin")` as
`"Pelican|Puffin"` on the way down, and decode them on the way up — and that something must not be
the domain class, because a `Publisher` that knows how it is serialised is no longer
persistence-ignorant and the whole Data Mapper argument collapses.

So the conversion goes in the metadata: `TypedColumn` carries `to_db`/`from_db` alongside the
column name, and `ConvertingMapper` is a nine-line `ReflectiveMapper` subclass that applies them.
That is the escape hatch the design already advertises — "a table needing bespoke translation can
still be hand-written" — and adding `Publisher` costs one `EntityMapping` and zero core edits.

One honest wart, and it is worth saying out loud rather than hiding: `Session.mapper_for`
hard-codes `ReflectiveMapper`, so there is no seam for choosing a mapper per entity. Rather than
edit the core, `MappingDrivenSession` overrides that single method to honour a `mapper_factory`
declared on the mapping. In the real file that factory belongs on `EntityMapping` and
`mapper_for` becomes two lines — the fact that a framework needs a *mapper factory* hook, not just
a mapping registry, is the lesson here.

Client contract delta: none for existing callers. `Publisher` behaves like any other entity —
identity map, unit of work, query builder all unchanged. The one caller-visible subtlety is that
`QueryBuilder.where` filters *rows*, so predicates are expressed in column space
(`where("founded", "<", "1950-01-01")`), not attribute space. ISO-8601 and the pipe-packed list
are chosen so ordering in column space matches ordering in attribute space.

    python3 problems/orm-data-mapper/extension_1_typed_columns.py
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from solution import (
    Author,
    Column,
    DataMapper,
    Database,
    EntityMapping,
    MapperRegistry,
    ReflectiveMapper,
    Session,
    build_registry,
    seed,
)

# ---------------------------------------------------------------------------
# Domain — still a plain dataclass with no idea a database exists
# ---------------------------------------------------------------------------


@dataclass
class Publisher:
    name: str
    founded: date
    imprints: tuple[str, ...]
    id: int | None = None
    version: int = 0


# ---------------------------------------------------------------------------
# Metadata: a column that knows its own encoding
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TypedColumn(Column):
    """A `Column` plus the pair of functions that move a value across the type boundary."""

    to_db: Callable[[Any], Any]
    from_db: Callable[[Any], Any]


@dataclass(frozen=True, slots=True)
class TypedMapping(EntityMapping):
    """An `EntityMapping` that names the mapper class to build for it."""

    mapper_factory: Callable[[EntityMapping, Database], DataMapper] = ReflectiveMapper


class ConvertingMapper(ReflectiveMapper):
    """Applies `TypedColumn` converters on the way out and on the way in.

    Nothing else changes: `super()` still does the attribute/column shuffle, so this stays
    correct if `ReflectiveMapper` grows a feature.
    """

    def to_row(self, entity: Any) -> dict[str, Any]:
        row = super().to_row(entity)
        for column in self.mapping.columns:
            if isinstance(column, TypedColumn):
                row[column.column] = column.to_db(row[column.column])
        return row

    def to_entity(self, row: dict[str, Any]) -> Any:
        decoded = dict(row)
        for column in self.mapping.columns:
            if isinstance(column, TypedColumn):
                decoded[column.column] = column.from_db(row[column.column])
        return super().to_entity(decoded)


class MappingDrivenSession(Session):
    """`Session` whose only change is that `mapper_for` asks the mapping which mapper to build."""

    def __init__(self, db: Database, registry: MapperRegistry) -> None:
        super().__init__(db, registry)
        self._registry_ref = registry
        self._by_entity: dict[type, DataMapper] = {}

    def mapper_for(self, entity: type) -> DataMapper:
        if entity not in self._by_entity:
            mapping = self._registry_ref.mapping_for(entity)
            factory = getattr(mapping, "mapper_factory", ReflectiveMapper)
            self._by_entity[entity] = factory(mapping, self.db)
        return self._by_entity[entity]


# ---------------------------------------------------------------------------
# Wiring: one registry call, no new code paths
# ---------------------------------------------------------------------------


def pack(imprints: tuple[str, ...]) -> str:
    return "|".join(imprints)


def unpack(packed: str) -> tuple[str, ...]:
    return tuple(packed.split("|")) if packed else ()


def register_publisher(registry: MapperRegistry) -> None:
    registry.register(TypedMapping(
        entity=Publisher,
        table="publishers",
        columns=(
            Column("name", "name"),
            TypedColumn("founded", "founded", to_db=date.isoformat, from_db=date.fromisoformat),
            TypedColumn("imprints", "imprints", to_db=pack, from_db=unpack),
        ),
        mapper_factory=ConvertingMapper,
    ))


def main() -> None:
    db = Database()
    seed(db)
    db.create_table("publishers")
    registry = build_registry()
    register_publisher(registry)

    print("== write: domain types become column types ==")
    writer = MappingDrivenSession(db, registry)
    penguin = Publisher("Penguin Books", date(1935, 7, 30), ("Pelican", "Puffin"))
    faber = Publisher("Faber & Faber", date(1929, 1, 1), ("Faber Poetry",))
    no_starch = Publisher("No Starch Press", date(1994, 1, 1), ("No Starch",))
    for publisher in (penguin, faber, no_starch):
        writer.add(publisher)
    writer.flush()
    assert (penguin.id, faber.id, no_starch.id) == (1, 2, 3), (penguin.id, faber.id, no_starch.id)

    raw = db.select_one("publishers", 1)
    assert raw is not None
    assert raw["founded"] == "1935-07-30", raw["founded"]
    assert raw["imprints"] == "Pelican|Puffin", raw["imprints"]
    assert raw["version"] == 1, raw["version"]
    print(f"  stored row: founded={raw['founded']!r} imprints={raw['imprints']!r}")

    print("\n== read: column types become domain types ==")
    reader = MappingDrivenSession(db, registry)
    loaded = reader.get(Publisher, 1)
    assert loaded.founded == date(1935, 7, 30), loaded.founded
    assert loaded.imprints == ("Pelican", "Puffin"), loaded.imprints
    assert reader.get(Publisher, 2).imprints == ("Faber Poetry",)  # single element, not a char split
    print(f"  loaded: {loaded.name} founded={loaded.founded!r} imprints={loaded.imprints}")

    print("\n== the query builder filters in column space ==")
    old = reader.query(Publisher).where("founded", "<", "1950-01-01").order_by("founded").all()
    assert [p.name for p in old] == ["Faber & Faber", "Penguin Books"], [p.name for p in old]
    print(f"  founded < '1950-01-01', asc -> {[p.name for p in old]}")
    # ISO text sorts the same way dates do, which is why this encoding and not '30/07/1935'.
    assert old[0].founded < old[1].founded

    print("\n== identity map still fronts every path ==")
    same = reader.query(Publisher).where("id", "=", 1).first()
    assert same is loaded, "query must not fork the entity"
    assert reader.identity_map.hits >= 1
    print(f"  query().first() is get(Publisher, 1): {same is loaded}")

    print("\n== update round-trips through the converters ==")
    db.statements.clear()
    loaded.imprints = loaded.imprints + ("Ladybird",)
    reader.mark_dirty(loaded)
    reader.flush()
    assert len(db.statements) == 1 and db.statements[0].startswith("UPDATE publishers")
    assert db.select_one("publishers", 1)["imprints"] == "Pelican|Puffin|Ladybird"
    assert loaded.version == 2, loaded.version
    print(f"  {db.statements[0]}")
    print(f"  stored imprints now {db.select_one('publishers', 1)['imprints']!r}")

    print("\n== untouched entities keep the plain mapper ==")
    assert type(reader.mapper_for(Author)) is ReflectiveMapper
    assert type(reader.mapper_for(Publisher)) is ConvertingMapper
    assert reader.get(Author, 1).name == "Ada Lovelace"
    print("  Author -> ReflectiveMapper, Publisher -> ConvertingMapper")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
