"""
Machine Coding Exercise — Day 85: Schema Registry with Compatibility Checks
Time limit: 90 minutes

Asked (in various forms) at: Confluent, and across the Kafka ecosystem.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a schema registry. Schemas are registered under a string SUBJECT and are
VERSIONED (v1, v2, ...). A schema is a set of Fields; a Field has name, type, a
required/optional flag, and an optional default. On register, run a COMPATIBILITY
CHECK of the candidate against existing version(s) under a configurable MODE:

  BACKWARD  — new reader can read OLD data: may delete fields / add OPTIONAL ones.
  FORWARD   — old reader can read NEW data: may add fields / delete OPTIONAL ones.
  FULL      — both hold.
  NONE      — no check.

Reject an incompatible register with a CLEAR reason and create NO version. Look
up by (subject, version) and by global schema id; list versions of a subject.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. register(subject, schema): check vs. the LATEST version under the subject's
   mode; on pass assign next version + a unique id; on fail raise with a reason.
2. Field equality respects (name, type, required, default) so a type change is
   caught. Schema is a SET of fields matched by name.
3. Compatibility MODE is a Strategy, settable per subject (default BACKWARD).
4. get(subject, version), get_by_id(id), latest(subject), list_versions(subject).
5. Registering a schema identical to the latest is deduped (no new version).
6. The first schema under a subject always registers.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
In-memory only, Python 3 stdlib only, deterministic (monotonic version/id
counters), no input(), no Kafka/Avro libs.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add BACKWARD_TRANSITIVE: check the candidate against ALL prior versions, not just
the latest — a new Strategy class with NO change to register() or storage.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (Field/Schema value objects, CompatibilityMode
rule, SchemaRegistry storage/orchestration) | extensibility & OCP (new mode =
new Strategy, no registry edits) | correctness & edge cases (first register ok,
compatible versioned, incompatible rejected with reason, dedupe, mode swap flips
verdict, unknown subject/version/id) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. In one line each, what do BACKWARD and FORWARD compatibility guarantee?
Q2. Under BACKWARD, why is adding a REQUIRED field rejected but adding an
    OPTIONAL field allowed?
Q3. Why model a schema as a SET of fields matched by name rather than an ordered
    list?
Q4. How does making the compatibility mode a Strategy let you add
    BACKWARD_TRANSITIVE without editing register()?
Q5. What is the difference between BACKWARD and BACKWARD_TRANSITIVE?

--- ANSWERS ---
A1. BACKWARD: a consumer on the NEW schema can read data produced with the OLD
    schema. FORWARD: a consumer on the OLD schema can read data produced with the
    NEW schema.
A2. Old data was written WITHOUT the new field. A new reader that requires it has
    no value to read and no default to fall back on -> breakage. An OPTIONAL
    field carries a default, so the reader fills it in for old records -> safe.
A3. Avro records match reader/writer fields by NAME, not position; field order is
    irrelevant. A set (dict by name) makes the added/removed diff trivial and
    avoids false "changes" from reordering.
A4. Every mode answers the same question — "is candidate compatible with this
    list of existing schemas?" register() calls that one method. A transitive
    mode just iterates all prior versions through the same pairwise rule; the
    registry skeleton is untouched (Open/Closed).
A5. Plain BACKWARD checks the candidate only against the LATEST version.
    BACKWARD_TRANSITIVE checks it against EVERY prior version, catching a change
    that is compatible with the latest but not with an older one.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Field:
    name: str
    type: str
    required: bool = True
    default: object = None


class Schema:
    def __init__(self, fields: list[Field]):
        # TODO(you): store fields by name; reject duplicate names
        raise NotImplementedError

    def field(self, name: str) -> Optional[Field]:
        raise NotImplementedError

    def names(self) -> set:
        raise NotImplementedError


class CompatibilityError(Exception):
    pass


class CompatibilityMode(ABC):
    name = "ABSTRACT"

    @abstractmethod
    def check(self, candidate: "Schema", existing: list) -> "Verdict":
        # TODO(you): return Verdict(ok, reason) — existing is newest-first
        ...


class SchemaRegistry:
    def __init__(self, default_mode: Optional[CompatibilityMode] = None):
        # TODO(you): per-subject versions, id index, per-subject mode, id counter
        raise NotImplementedError

    def set_mode(self, subject: str, mode: CompatibilityMode) -> None:
        raise NotImplementedError

    def register(self, subject: str, schema: Schema):
        # TODO(you): dedupe identical; run mode.check vs existing; version + id
        raise NotImplementedError

    def get(self, subject: str, version: int):
        raise NotImplementedError

    def latest(self, subject: str):
        raise NotImplementedError

    def list_versions(self, subject: str) -> list:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

@dataclass
class Verdict:
    ok: bool
    reason: str = ""


class _RefSchema:
    def __init__(self, fields: list[Field]):
        by_name: dict[str, Field] = {}
        for f in fields:
            if f.name in by_name:
                raise ValueError(f"duplicate field {f.name!r}")
            by_name[f.name] = f
        self._by_name = by_name

    def field(self, name):
        return self._by_name.get(name)

    def names(self):
        return set(self._by_name)

    def __eq__(self, other):
        return isinstance(other, _RefSchema) and self._by_name == other._by_name

    def __hash__(self):
        return hash(frozenset(self._by_name.values()))


def _backward_ok(new: _RefSchema, old: _RefSchema) -> Verdict:
    for name in new.names() - old.names():
        if new.field(name).required:
            return Verdict(False, f"BACKWARD: new required field {name!r} missing from old data")
    for name in new.names() & old.names():
        if new.field(name) != old.field(name):
            return Verdict(False, f"BACKWARD: field {name!r} changed type/flags")
    return Verdict(True)


def _forward_ok(new: _RefSchema, old: _RefSchema) -> Verdict:
    for name in old.names() - new.names():
        if old.field(name).required:
            return Verdict(False, f"FORWARD: required field {name!r} removed, old reader expects it")
    for name in new.names() & old.names():
        if new.field(name) != old.field(name):
            return Verdict(False, f"FORWARD: field {name!r} changed type/flags")
    return Verdict(True)


class _NoneMode(CompatibilityMode):
    name = "NONE"

    def check(self, candidate, existing):
        return Verdict(True)


class _BackwardMode(CompatibilityMode):
    name = "BACKWARD"

    def check(self, candidate, existing):
        return _backward_ok(candidate, existing[0]) if existing else Verdict(True)


class _ForwardMode(CompatibilityMode):
    name = "FORWARD"

    def check(self, candidate, existing):
        return _forward_ok(candidate, existing[0]) if existing else Verdict(True)


class _FullMode(CompatibilityMode):
    name = "FULL"

    def check(self, candidate, existing):
        if not existing:
            return Verdict(True)
        b = _backward_ok(candidate, existing[0])
        return b if not b.ok else _forward_ok(candidate, existing[0])


class _BackwardTransitiveMode(CompatibilityMode):
    name = "BACKWARD_TRANSITIVE"

    def check(self, candidate, existing):
        for old in existing:
            v = _backward_ok(candidate, old)
            if not v.ok:
                return Verdict(False, v.reason + " (transitive)")
        return Verdict(True)


@dataclass(frozen=True)
class _RegisteredSchema:
    subject: str
    version: int
    schema_id: int
    schema: _RefSchema


class _RefRegistry:
    def __init__(self, default_mode=None):
        self._default_mode = default_mode or _BackwardMode()
        self._versions: dict[str, list[_RegisteredSchema]] = {}
        self._by_id: dict[int, _RegisteredSchema] = {}
        self._modes: dict[str, CompatibilityMode] = {}
        self._next_id = 1

    def set_mode(self, subject, mode):
        self._modes[subject] = mode

    def mode_of(self, subject):
        return self._modes.get(subject, self._default_mode)

    def register(self, subject, schema):
        history = self._versions.get(subject, [])
        existing = [rs.schema for rs in reversed(history)]
        if existing and existing[0] == schema:
            return history[-1]
        verdict = self.mode_of(subject).check(schema, existing)
        if not verdict.ok:
            raise CompatibilityError(
                f"rejected for {subject!r} under {self.mode_of(subject).name}: {verdict.reason}")
        record = _RegisteredSchema(subject, len(history) + 1, self._next_id, schema)
        self._next_id += 1
        self._versions.setdefault(subject, []).append(record)
        self._by_id[record.schema_id] = record
        return record

    def get(self, subject, version):
        history = self._versions.get(subject)
        if not history:
            raise KeyError(f"unknown subject {subject!r}")
        if not (1 <= version <= len(history)):
            raise KeyError(f"{subject!r} has no version {version}")
        return history[version - 1]

    def get_by_id(self, schema_id):
        if schema_id not in self._by_id:
            raise KeyError(f"unknown id {schema_id}")
        return self._by_id[schema_id]

    def latest(self, subject):
        history = self._versions.get(subject)
        if not history:
            raise KeyError(f"unknown subject {subject!r}")
        return history[-1]

    def list_versions(self, subject):
        return [rs.version for rs in self._versions.get(subject, [])]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    reg = _RefRegistry()  # default BACKWARD

    v1 = _RefSchema([Field("id", "long"), Field("amount", "double")])
    assert reg.register("orders", v1).version == 1
    assert reg.list_versions("orders") == [1]

    # first register under a new subject always ok
    assert reg.register("other", _RefSchema([Field("x", "int")])).version == 1

    # backward-compatible: add optional field
    v2 = _RefSchema([Field("id", "long"), Field("amount", "double"),
                     Field("currency", "string", required=False, default="USD")])
    assert reg.register("orders", v2).version == 2

    # incompatible under BACKWARD: add required field -> rejected, no new version
    v3_bad = _RefSchema([Field("id", "long"), Field("amount", "double"),
                         Field("currency", "string", required=False, default="USD"),
                         Field("region", "string")])
    try:
        reg.register("orders", v3_bad)
        assert False
    except CompatibilityError as e:
        assert "region" in str(e) and "BACKWARD" in str(e)
    assert reg.list_versions("orders") == [1, 2]

    # mode swap flips verdict: FORWARD accepts adding the field
    reg.set_mode("orders", _ForwardMode())
    assert reg.register("orders", v3_bad).version == 3

    # FORWARD rejects removing a required field (drop 'amount')
    v4_bad = _RefSchema([Field("id", "long"),
                         Field("currency", "string", required=False, default="USD"),
                         Field("region", "string")])
    try:
        reg.register("orders", v4_bad)
        assert False
    except CompatibilityError as e:
        assert "amount" in str(e) and "FORWARD" in str(e)

    # lookups
    assert reg.get("orders", 1).schema == v1
    assert reg.get_by_id(reg.get("orders", 2).schema_id).schema == v2
    assert reg.latest("orders").version == 3
    try:
        reg.get("orders", 99)
        assert False
    except KeyError:
        pass
    try:
        reg.latest("nope")
        assert False
    except KeyError:
        pass

    # dedupe identical latest -> no new version
    assert reg.register("orders", reg.latest("orders").schema).version == 3
    assert reg.list_versions("orders") == [1, 2, 3]

    # NONE mode accepts anything
    reg.set_mode("free", _NoneMode())
    reg.register("free", _RefSchema([Field("a", "int")]))
    reg.register("free", _RefSchema([Field("b", "string")]))  # unrelated, ok
    assert reg.list_versions("free") == [1, 2]

    # EXTENSION: BACKWARD_TRANSITIVE catches a change vs. an older version
    reg.set_mode("events", _BackwardMode())
    s1 = _RefSchema([Field("k", "string"), Field("a", "int", required=False, default=0)])
    s2 = _RefSchema([Field("k", "string")])                 # drop optional 'a' (backward ok)
    reg.register("events", s1)
    reg.register("events", s2)
    s3 = _RefSchema([Field("k", "string"), Field("a", "long", required=False, default=0)])
    # vs latest (s2) it's just an added optional field -> BACKWARD ok
    assert _BackwardMode().check(s3, [s2, s1]).ok
    # vs all prior, v1 had a:int -> transitive rejects the type change
    reg.set_mode("events", _BackwardTransitiveMode())
    try:
        reg.register("events", s3)
        assert False
    except CompatibilityError as e:
        assert "transitive" in str(e) and "'a'" in str(e)


if __name__ == "__main__":
    tests()
    print("All tests passed.")
