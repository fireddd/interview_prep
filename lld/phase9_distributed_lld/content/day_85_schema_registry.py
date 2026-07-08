"""
=============================================================================
Day 85 — Schema Registry with Compatibility Checks (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Confluent, and across the Kafka ecosystem.

This is a 90-minute "machine coding" round. We simulate the core of a Confluent-
style SCHEMA REGISTRY IN-PROCESS: producers register evolving schemas under a
SUBJECT, and the registry enforces a COMPATIBILITY rule so a new schema version
can't break the consumers (or producers) already deployed. There is NO real
Kafka, no HTTP, no Avro parser — a schema is modeled as a simple set of fields
so the compatibility logic is the star and the whole thing is testable instantly.

Marks are for a running demo, clean SRP-respecting classes, and being able to
bolt on the mid-round "live extension" (a new compatibility mode such as
BACKWARD_TRANSITIVE) without touching the registry core.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build a schema registry. Schemas are registered under a string SUBJECT (e.g.
"orders-value") and are VERSIONED (v1, v2, ...). Each schema is a set of fields;
a field has a name, a type, a required/optional flag, and an optional default.
On register, the registry runs a COMPATIBILITY CHECK of the candidate against
the existing version(s) under a configurable MODE:

  BACKWARD  — a NEW-schema reader can read data written by the OLD schema.
              Allowed evolutions: delete a field, add an OPTIONAL field.
  FORWARD   — an OLD-schema reader can read data written by the NEW schema.
              Allowed evolutions: add a field, delete an OPTIONAL field.
  FULL      — both BACKWARD and FORWARD hold.
  NONE      — no check; anything registers.

An incompatible register is REJECTED with a clear, human-readable reason and
does NOT create a version. Lookups: by (subject, version), by global schema id,
and list all versions of a subject.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. register(subject, schema): compatibility-check against the latest version of
   the subject under the subject's mode; on pass, assign the next version number
   and a globally-unique schema id; on fail, raise with a clear reason.
2. Schema = a set of Fields; Field = (name, type, required, default). Field
   equality respects all four attributes so a type change is detected.
3. Compatibility MODE is a Strategy (BACKWARD / FORWARD / FULL / NONE),
   configurable PER SUBJECT (settable, default BACKWARD).
4. get(subject, version) and get_by_id(id) return the stored schema; latest()
   returns the highest version; list_versions(subject) lists version numbers.
5. Registering an identical schema is idempotent-ish: it passes the check and
   creates a new version only if it differs from the latest (dedupe identical).
6. The FIRST schema under a subject always registers (nothing to break yet).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory SIMULATION only. Python 3, standard library only. No Kafka, no Avro
  library, no HTTP server — the registry is a plain object.
- Deterministic and unattended: no input(), no randomness. Version numbers and
  schema ids are assigned by monotonic counters so runs are reproducible.
- A schema is a SET of fields (order-independent), matching Avro-record semantics
  where a reader matches writer fields by name, not position.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Check against just the latest version, or all prior versions? Confluent's
  default modes check the LATEST; the *_TRANSITIVE modes check ALL. We do latest
  by default and add BACKWARD_TRANSITIVE as the live extension.
- Does a field need a default to be "optional"? In Avro, a field with a default
  is what lets a reader fill in a missing value. We model required/optional
  explicitly and treat "optional" as "reader can supply a default."
- Is a type change compatible? No — changing a field's type is treated as delete
  + add of a differently-typed field, which fails unless the mode permits both.
- Who owns the mode — the subject or a global default? Per-subject, so different
  topics can have different evolution policies; default BACKWARD (Confluent's).
- Do we store data records? No — the registry only stores schemas and enforces
  evolution rules; actual serialization is out of scope.

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Real Avro/Protobuf/JSON-Schema parsing, references, logical types, enums.
- Nested records, unions, aliases, field-order/default coercion subtleties.
- Persistence, the Kafka `_schemas` log, HTTP REST API, auth, caching.
- Concurrency (single-threaded model).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add a BACKWARD_TRANSITIVE mode that checks the candidate against ALL prior
  versions, not just the latest." Enabled by the Strategy design: a compatibility
  mode is asked "is candidate compatible with this list of existing schemas?",
  so a transitive mode just iterates every prior version through the same
  pairwise rule. Zero changes to register()/storage — a new Strategy class only.
- (Others they might throw:) FORWARD_TRANSITIVE / FULL_TRANSITIVE; per-field
  type-promotion rules (int -> long); a "canRead" simulation over sample records.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Field/Schema (value objects), CompatibilityMode (rule),
  SchemaRegistry (storage + orchestration) each own one concern.
- Extensibility & OCP: a new compatibility mode is a new Strategy class with no
  edits to the registry or storage.
- Correctness & edge cases: first register always ok, compatible evolution
  versioned, incompatible rejected with reason, identical schema deduped, mode
  swap flips the verdict, unknown subject/version/id errors.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Field                             — value object: name, type, required, default.
  Schema                            — an immutable set of Fields; helpers to diff.
  CompatibilityError                — raised on a rejected register (clear reason).
  CompatibilityMode (Strategy)      — check(candidate, existing_list) -> ok/why.
    NoneMode / BackwardMode / ForwardMode / FullMode / BackwardTransitiveMode.
  RegisteredSchema                  — stored schema + subject + version + id.
  SchemaRegistry                    — subjects -> versions, id index, per-subject
                                      mode, register/lookup orchestration.

Patterns & why:
  Strategy            — each compatibility mode is a swappable rule object; adding
                        a mode never touches the registry (OCP). FULL composes
                        BACKWARD + FORWARD (composition over duplication).
  Value objects       — Field/Schema are immutable and compared by content so the
                        diff (added/removed fields) is trivial and reliable.
  Facade/orchestrator — SchemaRegistry is the one public surface; it assigns
                        versions/ids and delegates the verdict to the mode.

Why a Strategy for compatibility: the modes differ ONLY in which direction(s) of
readability they demand and how many prior versions they inspect. Encoding each
as a class asked the same question ("is candidate compatible with these existing
schemas, and why not?") means register() stays a fixed skeleton and new policies
(transitive, type-promotion) slot in without reopening it.

TIME BUDGET (90 min):
  10 read/clarify + nail the BACKWARD/FORWARD rules on paper
  15 Field + Schema value objects (equality, added/removed diff)
  20 CompatibilityMode Strategy: Backward, Forward, Full, None
  20 SchemaRegistry: register (version/id assign), lookups, per-subject mode
  10 dedupe identical + clear rejection reasons
  15 main() demo + asserts + BACKWARD_TRANSITIVE live extension
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


# --- Value objects: Field and Schema ----------------------------------------

@dataclass(frozen=True)
class Field:
    """One record field. Frozen so schemas are hashable/comparable by content.

    `required` means a reader MUST find this field in the data; an optional field
    can be absent because the reader supplies `default`.
    """

    name: str
    type: str
    required: bool = True
    default: object = None

    def with_required(self, required: bool) -> "Field":
        return Field(self.name, self.type, required, self.default)


class Schema:
    """An immutable set of fields, matched by NAME (Avro-record semantics).

    Two fields with the same name but different type/required/default are
    considered DIFFERENT — that is how a type change is detected as incompatible.
    """

    def __init__(self, fields: list[Field]):
        by_name: dict[str, Field] = {}
        for f in fields:
            if f.name in by_name:
                raise ValueError(f"duplicate field name {f.name!r}")
            by_name[f.name] = f
        self._by_name = by_name

    def field(self, name: str) -> Optional[Field]:
        return self._by_name.get(name)

    def names(self) -> set[str]:
        return set(self._by_name)

    def fields(self) -> list[Field]:
        return sorted(self._by_name.values(), key=lambda f: f.name)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Schema) and self._by_name == other._by_name

    def __hash__(self) -> int:
        return hash(frozenset(self._by_name.values()))

    def __repr__(self) -> str:
        body = ", ".join(f"{f.name}:{f.type}{'' if f.required else '?'}"
                         for f in self.fields())
        return f"Schema({body})"


# --- Compatibility errors & modes (Strategy) --------------------------------

class CompatibilityError(Exception):
    """Raised when a candidate schema is rejected; message states why."""


@dataclass
class Verdict:
    ok: bool
    reason: str = ""


class CompatibilityMode(ABC):
    """A compatibility rule. Asked: is `candidate` compatible with the already-
    registered `existing` schemas (latest-first), and if not, why?"""

    name = "ABSTRACT"

    @abstractmethod
    def check(self, candidate: Schema, existing: list[Schema]) -> Verdict: ...


def _backward_ok(new: Schema, old: Schema) -> Verdict:
    """A NEW reader reading OLD data. NEW must not add a REQUIRED field (old data
    lacks it) and must not change a surviving field's type."""
    for name in new.names() - old.names():
        f = new.field(name)
        if f.required:
            return Verdict(False, f"BACKWARD: new required field {name!r} would be "
                                  f"missing from data written by the old schema")
    for name in new.names() & old.names():
        if new.field(name) != old.field(name):
            return Verdict(False, f"BACKWARD: field {name!r} changed type/flags "
                                  f"({old.field(name).type} -> {new.field(name).type})")
    return Verdict(True)


def _forward_ok(new: Schema, old: Schema) -> Verdict:
    """An OLD reader reading NEW data. NEW must not remove a REQUIRED field (old
    reader still expects it) and must not change a surviving field's type."""
    for name in old.names() - new.names():
        f = old.field(name)
        if f.required:
            return Verdict(False, f"FORWARD: required field {name!r} was removed, but "
                                  f"the old schema's reader still expects it")
    for name in new.names() & old.names():
        if new.field(name) != old.field(name):
            return Verdict(False, f"FORWARD: field {name!r} changed type/flags "
                                  f"({old.field(name).type} -> {new.field(name).type})")
    return Verdict(True)


class NoneMode(CompatibilityMode):
    name = "NONE"

    def check(self, candidate: Schema, existing: list[Schema]) -> Verdict:
        return Verdict(True)


class BackwardMode(CompatibilityMode):
    """New schema can read data written by the LATEST old schema."""
    name = "BACKWARD"

    def check(self, candidate: Schema, existing: list[Schema]) -> Verdict:
        if not existing:
            return Verdict(True)
        return _backward_ok(candidate, existing[0])  # existing[0] = latest


class ForwardMode(CompatibilityMode):
    """LATEST old schema's reader can read data written by the new schema."""
    name = "FORWARD"

    def check(self, candidate: Schema, existing: list[Schema]) -> Verdict:
        if not existing:
            return Verdict(True)
        return _forward_ok(candidate, existing[0])


class FullMode(CompatibilityMode):
    """Both directions against the latest. Composes the two rules (no dup)."""
    name = "FULL"

    def check(self, candidate: Schema, existing: list[Schema]) -> Verdict:
        if not existing:
            return Verdict(True)
        b = _backward_ok(candidate, existing[0])
        if not b.ok:
            return b
        return _forward_ok(candidate, existing[0])


class BackwardTransitiveMode(CompatibilityMode):
    """LIVE EXTENSION: new schema must be backward-compatible with EVERY prior
    version, not just the latest. Same pairwise rule, iterated over all — proof
    that a new policy needs zero registry changes."""
    name = "BACKWARD_TRANSITIVE"

    def check(self, candidate: Schema, existing: list[Schema]) -> Verdict:
        for old in existing:
            v = _backward_ok(candidate, old)
            if not v.ok:
                return Verdict(False, v.reason + " (transitive)")
        return Verdict(True)


# --- Stored schema & registry -----------------------------------------------

@dataclass(frozen=True)
class RegisteredSchema:
    subject: str
    version: int
    schema_id: int
    schema: Schema


class SchemaRegistry:
    """Stores versioned schemas per subject and enforces compatibility on
    register. Orchestrates; the verdict itself belongs to the mode Strategy.
    """

    def __init__(self, default_mode: Optional[CompatibilityMode] = None):
        self._default_mode = default_mode or BackwardMode()
        self._versions: dict[str, list[RegisteredSchema]] = {}   # subject -> [v1..vn]
        self._by_id: dict[int, RegisteredSchema] = {}
        self._modes: dict[str, CompatibilityMode] = {}
        self._next_id = 1

    # -- configuration -------------------------------------------------------

    def set_mode(self, subject: str, mode: CompatibilityMode) -> None:
        self._modes[subject] = mode

    def mode_of(self, subject: str) -> CompatibilityMode:
        return self._modes.get(subject, self._default_mode)

    # -- register ------------------------------------------------------------

    def register(self, subject: str, schema: Schema) -> RegisteredSchema:
        """Compatibility-check then version the schema. Raises on rejection;
        returns the existing record if the schema is identical to the latest.
        """
        history = self._versions.get(subject, [])
        # Newest-first list of raw schemas for the mode to inspect.
        existing = [rs.schema for rs in reversed(history)]

        # Dedupe: identical to the current latest -> return it, no new version.
        if existing and existing[0] == schema:
            return history[-1]

        verdict = self.mode_of(subject).check(schema, existing)
        if not verdict.ok:
            raise CompatibilityError(
                f"schema rejected for subject {subject!r} under "
                f"{self.mode_of(subject).name}: {verdict.reason}")

        version = len(history) + 1
        record = RegisteredSchema(subject, version, self._next_id, schema)
        self._next_id += 1
        self._versions.setdefault(subject, []).append(record)
        self._by_id[record.schema_id] = record
        return record

    # -- lookups -------------------------------------------------------------

    def get(self, subject: str, version: int) -> RegisteredSchema:
        history = self._versions.get(subject)
        if not history:
            raise KeyError(f"unknown subject {subject!r}")
        if not (1 <= version <= len(history)):
            raise KeyError(f"subject {subject!r} has no version {version}")
        return history[version - 1]

    def get_by_id(self, schema_id: int) -> RegisteredSchema:
        if schema_id not in self._by_id:
            raise KeyError(f"unknown schema id {schema_id}")
        return self._by_id[schema_id]

    def latest(self, subject: str) -> RegisteredSchema:
        history = self._versions.get(subject)
        if not history:
            raise KeyError(f"unknown subject {subject!r}")
        return history[-1]

    def list_versions(self, subject: str) -> list[int]:
        return [rs.version for rs in self._versions.get(subject, [])]

    def subjects(self) -> list[str]:
        return list(self._versions)


# --- Demo -------------------------------------------------------------------

def main() -> None:
    reg = SchemaRegistry()  # default mode BACKWARD (Confluent's default)

    # ---- First register always succeeds (nothing to break yet) -------------
    v1 = Schema([
        Field("id", "long"),
        Field("amount", "double"),
    ])
    r1 = reg.register("orders-value", v1)
    assert r1.version == 1
    assert reg.list_versions("orders-value") == [1]
    print("[ok] first register creates v1")

    # ---- Compatible BACKWARD evolution: add an OPTIONAL field ---------------
    # A new reader can still read old data (the new field is optional w/ default).
    v2 = Schema([
        Field("id", "long"),
        Field("amount", "double"),
        Field("currency", "string", required=False, default="USD"),
    ])
    r2 = reg.register("orders-value", v2)
    assert r2.version == 2
    assert reg.list_versions("orders-value") == [1, 2]
    print("[ok] backward-compatible evolution (add optional field) -> v2")

    # ---- Incompatible under BACKWARD: add a REQUIRED field -----------------
    # Old data has no 'region', so a new reader that requires it would break.
    v3_bad = Schema([
        Field("id", "long"),
        Field("amount", "double"),
        Field("currency", "string", required=False, default="USD"),
        Field("region", "string"),  # required, no default -> BACKWARD violation
    ])
    try:
        reg.register("orders-value", v3_bad)
        assert False, "adding a required field should be rejected under BACKWARD"
    except CompatibilityError as e:
        assert "region" in str(e) and "BACKWARD" in str(e)
        print(f"[ok] rejected required-field add: {e}")
    # Rejection created NO new version.
    assert reg.list_versions("orders-value") == [1, 2]

    # ---- Mode swap flips the verdict ---------------------------------------
    # Under FORWARD, ADDING a field is fine (old reader ignores unknown data).
    reg.set_mode("orders-value", ForwardMode())
    r3 = reg.register("orders-value", v3_bad)  # same schema, now accepted
    assert r3.version == 3
    print("[ok] mode swap BACKWARD->FORWARD accepts the same schema -> v3")

    # ...but under FORWARD, DELETING a required field is rejected. Latest (v3) is
    # id, amount, currency?, region; drop only the required 'amount'.
    v4_bad = Schema([
        Field("id", "long"),
        Field("currency", "string", required=False, default="USD"),
        Field("region", "string"),
    ])
    try:
        reg.register("orders-value", v4_bad)
        assert False, "dropping a required field should fail under FORWARD"
    except CompatibilityError as e:
        assert "amount" in str(e) and "FORWARD" in str(e)
        print(f"[ok] FORWARD rejects required-field removal: {e}")

    # ---- Lookups: by version, by id, latest --------------------------------
    assert reg.get("orders-value", 1).schema == v1
    assert reg.get_by_id(r2.schema_id).schema == v2
    assert reg.latest("orders-value").version == 3
    try:
        reg.get("orders-value", 99)
        assert False
    except KeyError:
        pass
    print("[ok] lookups by version / id / latest")

    # ---- Dedupe: registering the identical latest schema is a no-op --------
    same = reg.register("orders-value", reg.latest("orders-value").schema)
    assert same.version == 3                       # no new version created
    assert reg.list_versions("orders-value") == [1, 2, 3]
    print("[ok] identical schema deduped (no new version)")

    # ---- LIVE EXTENSION: BACKWARD_TRANSITIVE (check ALL prior versions) ----
    # Fresh subject. Under BACKWARD (latest-only), a change can sneak past an
    # older version; TRANSITIVE checks every prior version and catches it.
    reg.set_mode("events-value", BackwardMode())
    s1 = Schema([Field("k", "string"), Field("a", "int", required=False, default=0)])
    s2 = Schema([Field("k", "string")])                    # dropped optional 'a'
    reg.register("events-value", s1)                        # v1
    reg.register("events-value", s2)                        # v2 (backward ok: delete)
    # Now re-add 'a' but as a *different type*. Vs. latest (s2) it's an added
    # optional field (fine). Vs. v1 (which had 'a:int') it's a TYPE CHANGE.
    s3 = Schema([Field("k", "string"), Field("a", "long", required=False, default=0)])
    # Latest-only BACKWARD accepts it:
    assert BackwardMode().check(s3, [s2, s1]).ok
    # TRANSITIVE (all prior) rejects it because of v1:
    reg.set_mode("events-value", BackwardTransitiveMode())
    try:
        reg.register("events-value", s3)
        assert False, "transitive check should catch the type change vs v1"
    except CompatibilityError as e:
        assert "transitive" in str(e) and "'a'" in str(e)
        print(f"[ok] BACKWARD_TRANSITIVE catches vs. an older version: {e}")
    # The registry core never changed — only a new Strategy class was added.

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Compatibility is a DIRECTION-of-readability rule. BACKWARD = new reader reads
#   old data (safe to delete fields / add optional ones). FORWARD = old reader
#   reads new data (safe to add fields / delete optional ones). FULL = both.
#   NONE = anything goes. Get these four rules right and the rest is plumbing.
# - Each mode is a Strategy asked one question: "is candidate compatible with
#   these existing schemas, and why not?" That single seam lets FULL compose
#   BACKWARD+FORWARD and lets BACKWARD_TRANSITIVE iterate all prior versions with
#   ZERO changes to register()/storage — Open/Closed in action.
# - Model a schema as a SET of fields matched by NAME (Avro-record semantics),
#   with Field a frozen value object compared on (name, type, required, default).
#   A type change is then just "field present in both but not equal" -> detected.
# - The registry OWNS versioning and id assignment (monotonic counters =
#   deterministic) and delegates the VERDICT to the mode. SRP: value objects hold
#   data, the mode holds policy, the registry holds storage + orchestration.
# - Reject loudly with a reason and create NO version on failure; dedupe an
#   identical re-register. "*_TRANSITIVE checks all versions, the plain modes
#   check only the latest" is the exact Confluent distinction worth naming aloud.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Confluent docs: Schema Registry — the subject/version registry model
#   you're rebuilding —
#   https://docs.confluent.io/platform/current/schema-registry/index.html
# - Confluent docs: Schema evolution & compatibility — BACKWARD/FORWARD/FULL
#   compatibility rules that gate registration —
#   https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html
# - Avro spec: Schema resolution — the exact reader/writer resolution rules
#   compatibility depends on —
#   https://avro.apache.org/docs/1.11.1/specification/
# =============================================================================
