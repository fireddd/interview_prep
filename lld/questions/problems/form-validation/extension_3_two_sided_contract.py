"""Extension 3 -- the same form, validated in two runtimes that can never be the same code.

The browser must reject a bad email before the user clicks submit. The server must reject it
again, because a browser is an attacker-controlled runtime and its verdict is worth nothing. So
the rules exist twice. The client cannot run the server's rules (it must not hold the breached-
password corpus, the licence table, or the retired-plan list) and the server cannot trust the
client's (it never sees whether they ran). Sharing a *library* does not fix this: a Python
``FormValidator`` cannot run in a browser, and even where the language matches, deployment is not
atomic -- there is always a window where the shipped client is one schema version behind.

The tension
-----------
``validate`` guarantees "same input always produces the same violations in the same sequence".
That guarantee is what makes result assertions worth writing, and it is scoped to *one*
``FormValidator``. The moment there are two of them, in two runtimes, at two versions, the
cross-boundary version of that guarantee -- "client and server agree" -- is not merely unproven,
it is **false by construction**: the server has rules the client does not, so the two results
differ on every submission that touches one.

Resolution
----------
Stop trying to make the results equal and make the *disagreement* typed and directional.

1. The shared artefact is a **declaration**, not code: ``SharedSchema`` is a list of
   ``RuleSpec``s, each of which both runtimes know how to compile. Each side compiles its own
   ``FormValidator`` from it -- the client compiles the ``SHARED`` specs, the server compiles all
   of them.
2. The shared artefact is also a **vocabulary**: the set of codes a ``SHARED`` spec can emit. The
   contract is stated over codes, not over rules, because codes are the only thing that actually
   crosses the wire.
3. The contract is one-directional containment on that vocabulary:
   **for every submission, every shared-vocabulary violation the server produces, the client
   produces too.** A client that is stricter is a UX bug. A client that is laxer is a false accept
   -- the user is told they are fine and then rejected, which is the failure worth a CI gate.
4. Two declaration-time rules make (3) checkable rather than aspirational:
   * a ``SHARED`` spec must use a **portable** kind -- ``Satisfies`` with a Python lambda is the
     escape hatch the core provides and precisely the thing that cannot cross the wire, so
     declaring one as shared raises at startup;
   * a ``SERVER_ONLY`` spec must emit codes **outside** the shared vocabulary, otherwise a
     divergence is unattributable -- you cannot tell a legitimately server-side rejection from a
     client that failed to run.
5. What CI runs is ``conform(client_schema, server_schema, corpus)`` at the **skew pair** the
   deployment actually has (client N-1 against server N). That turns rule (3) into a release rule:
   *a shared rule may only be loosened; a tightening ships as SERVER_ONLY under a new code first,
   and is promoted to SHARED only once every client carries it.* Expand/contract, for validation.
6. The client must therefore be able to render a code it has never seen. It already can: the
   ``CatalogResolver`` fallback chain degrades to ``"plan: plan_retired"`` instead of raising, and
   records the miss -- which doubles as the metric that says a client fleet is out of date.

Client-contract delta
---------------------
``FormValidator``, ``Rule`` and ``validate`` are untouched and keep every guarantee. What is
renegotiated is the *scope* of the determinism guarantee: a ``ValidationResult`` is meaningful
only relative to a ``(side, schema_version)`` pair, the server's is authoritative, and the
cross-boundary promise is downgraded from equality of results to containment on a declared shared
vocabulary -- plus a conformance corpus that proves it for a given skew pair.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

from solution import (
    EN,
    CatalogResolver,
    CrossFieldRule,
    FieldsMatch,
    FormValidator,
    InRange,
    Length,
    Matches,
    OneOf,
    Required,
    RequiredIf,
    Rule,
    Satisfies,
    ValidationResult,
)

# ---------------------------------------------------------------------------
# Placement and the two kind registries
# ---------------------------------------------------------------------------


class Placement(Enum):
    SHARED = "shared"
    SERVER_ONLY = "server_only"


class Side(Enum):
    CLIENT = "client"
    SERVER = "server"


# Portable kinds: declarative enough that a browser can reimplement them from the same JSON.
PORTABLE: dict[str, tuple[Callable[[Mapping[str, Any]], Rule], tuple[str, ...]]] = {
    "required": (lambda p: Required(), ("required",)),
    "length": (lambda p: Length(**p), ("too_short", "too_long")),
    "matches": (lambda p: Matches(p["pattern"], p["label"]), ("malformed",)),
    "one_of": (lambda p: OneOf(tuple(p["allowed"])), ("not_allowed",)),
    "in_range": (lambda p: InRange(**p), ("not_a_number", "too_small", "too_large")),
}

# Server-only kinds: an opaque predicate over data the client must never hold.
OPAQUE: dict[str, Callable[[Mapping[str, Any]], Rule]] = {
    "not_among": lambda p: Satisfies(
        lambda v: str(v).casefold() not in {b.casefold() for b in p["banned"]}, p["code"]
    ),
    "at_most": lambda p: Satisfies(lambda v: float(v) <= p["limit"], p["code"]),
}

PORTABLE_CROSS: dict[str, tuple[Callable[[Mapping[str, Any]], CrossFieldRule], tuple[str, ...]]] = {
    "fields_match": (lambda p: FieldsMatch(p["left"], p["right"]), ("must_match",)),
    "required_if": (
        lambda p: RequiredIf(p["field_name"], p["when"], tuple(p["values"])),
        ("required_if",),
    ),
}


# ---------------------------------------------------------------------------
# The shared declaration
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RuleSpec:
    field: str
    kind: str
    params: Mapping[str, Any]
    placement: Placement
    codes: tuple[str, ...]
    cross: bool = False


class SchemaError(ValueError):
    """Raised at declaration time -- startup, not on a user's screen."""


class SharedSchema:
    """A versioned declaration both runtimes compile. Immutable once built; safe to share."""

    def __init__(self, version: str) -> None:
        self.version = version
        self._specs: list[RuleSpec] = []

    # -- declaration ---------------------------------------------------------

    def rule(
        self, field: str, kind: str, *, placement: Placement = Placement.SHARED, **params: Any
    ) -> SharedSchema:
        if placement is Placement.SHARED:
            if kind not in PORTABLE:
                raise SchemaError(
                    f"{kind!r} cannot be SHARED: it has no portable definition, so a browser "
                    f"cannot compile it from this schema"
                )
            codes = PORTABLE[kind][1]
        else:
            if kind not in OPAQUE:
                raise SchemaError(f"{kind!r} is not a server-only kind")
            codes = (params["code"],)
        return self._add(RuleSpec(field, kind, dict(params), placement, codes))

    def cross(
        self, kind: str, *, placement: Placement = Placement.SHARED, **params: Any
    ) -> SharedSchema:
        if kind not in PORTABLE_CROSS:
            raise SchemaError(f"{kind!r} is not a portable cross-field kind")
        codes = PORTABLE_CROSS[kind][1]
        return self._add(RuleSpec("", kind, dict(params), placement, codes, cross=True))

    def _add(self, spec: RuleSpec) -> SharedSchema:
        shared = self.shared_codes()
        private = self.server_codes()
        if spec.placement is Placement.SHARED and set(spec.codes) & private:
            raise SchemaError(
                f"shared spec {spec.kind!r} emits {sorted(set(spec.codes) & private)}, already "
                f"claimed by a server-only rule; divergence would be unattributable"
            )
        if spec.placement is Placement.SERVER_ONLY and set(spec.codes) & shared:
            raise SchemaError(
                f"server-only spec {spec.kind!r} emits {sorted(set(spec.codes) & shared)}, which "
                f"is in the shared vocabulary; a client that never ran would look identical to a "
                f"legitimate server rejection"
            )
        self._specs.append(spec)
        return self

    # -- inspection ----------------------------------------------------------

    def shared_codes(self) -> frozenset[str]:
        return frozenset(
            c for s in self._specs if s.placement is Placement.SHARED for c in s.codes
        )

    def server_codes(self) -> frozenset[str]:
        return frozenset(
            c for s in self._specs if s.placement is Placement.SERVER_ONLY for c in s.codes
        )

    # -- compilation ---------------------------------------------------------

    def compile(self, side: Side) -> FormValidator:
        form = FormValidator()
        for spec in self._specs:
            if side is Side.CLIENT and spec.placement is Placement.SERVER_ONLY:
                continue
            if spec.cross:
                form.cross(PORTABLE_CROSS[spec.kind][0](spec.params))
            elif spec.placement is Placement.SHARED:
                form.field(spec.field, PORTABLE[spec.kind][0](spec.params))
            else:
                form.field(spec.field, OPAQUE[spec.kind](spec.params))
        return form


# ---------------------------------------------------------------------------
# Conformance -- the artefact that makes the contract testable
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Divergence:
    index: int
    kind: str  # "false_accept" | "client_stricter" | "server_only"
    field: str
    code: str


@dataclass(frozen=True, slots=True)
class ConformanceReport:
    client_version: str
    server_version: str
    divergences: tuple[Divergence, ...]

    def of(self, kind: str) -> tuple[Divergence, ...]:
        return tuple(d for d in self.divergences if d.kind == kind)

    @property
    def safe(self) -> bool:
        """The only gating condition: the client never said 'fine' where the server says 'no'."""
        return not self.of("false_accept")


def _pairs(result: ValidationResult) -> set[tuple[str, str]]:
    return {(v.field, v.code) for v in result.violations}


def conform(
    client: SharedSchema, server: SharedSchema, corpus: Sequence[Mapping[str, Any]]
) -> ConformanceReport:
    """Run a corpus through both sides at a fixed skew pair and classify every disagreement.

    The reference vocabulary is the *client's*, deliberately: it is what the deployed fleet knows,
    and the question being asked is whether that fleet can mislead a user.
    """
    client_form = client.compile(Side.CLIENT)
    server_form = server.compile(Side.SERVER)
    vocabulary = client.shared_codes()
    found: list[Divergence] = []
    for index, data in enumerate(corpus):
        seen_by_client = _pairs(client_form.validate(data))
        seen_by_server = _pairs(server_form.validate(data))
        for field, code in sorted(seen_by_server - seen_by_client):
            kind = "false_accept" if code in vocabulary else "server_only"
            found.append(Divergence(index, kind, field, code))
        for field, code in sorted(seen_by_client - seen_by_server):
            if code in vocabulary:
                found.append(Divergence(index, "client_stricter", field, code))
    return ConformanceReport(client.version, server.version, tuple(found))


# ---------------------------------------------------------------------------
# Three versions of one signup schema
# ---------------------------------------------------------------------------

BREACHED = ("lovelace1", "hunter2000")


def _base(version: str) -> SharedSchema:
    return (
        SharedSchema(version)
        .rule("email", "required")
        .rule("email", "matches", pattern=r"[^@\s]+@[^@\s]+\.\w+", label="an email address")
        .rule("password", "required")
        .rule("password", "length", minimum=8)
        .rule("confirm", "required")
        .cross("fields_match", left="password", right="confirm")
        .rule("password", "not_among", placement=Placement.SERVER_ONLY,
              banned=BREACHED, code="breached_password")
    )


def v1() -> SharedSchema:
    """Shipped to the browser fleet. `team` is a legal plan."""
    return _base("v1").rule("plan", "one_of", allowed=("free", "pro", "team"))


def v2_tightened() -> SharedSchema:
    """The tempting change: retire `team` by editing the shared rule in place."""
    return _base("v2-tightened").rule("plan", "one_of", allowed=("free", "pro"))


def v2_safe() -> SharedSchema:
    """The disciplined change: leave the shared rule alone, reject server-side under a new code."""
    return (
        _base("v2-safe")
        .rule("plan", "one_of", allowed=("free", "pro", "team"))
        .rule("plan", "not_among", placement=Placement.SERVER_ONLY,
              banned=("team",), code="plan_retired")
    )


CORPUS: tuple[Mapping[str, Any], ...] = (
    {"email": "ada@example.com", "password": "Vx7#quartz", "confirm": "Vx7#quartz", "plan": "pro"},
    {"email": "ada@example.com", "password": "Vx7#quartz", "confirm": "Vx7#quartz", "plan": "team"},
    {"email": "nope", "password": "short", "confirm": "", "plan": "free"},
    {"email": "ada@example.com", "password": "lovelace1", "confirm": "lovelace1", "plan": "free"},
)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    print("the two sides compile different validators from one declaration")
    schema = v1()
    client_form, server_form = schema.compile(Side.CLIENT), schema.compile(Side.SERVER)
    breached = CORPUS[3]
    assert client_form.validate(breached).codes() == [], client_form.validate(breached).codes()
    assert server_form.validate(breached).codes() == ["breached_password"]
    print(f"  same submission: client {client_form.validate(breached).codes()}, "
          f"server {server_form.validate(breached).codes()}")

    print("\nthe escape hatch that keeps one-off checks out of core cannot cross the wire")
    try:
        SharedSchema("bad").rule("password", "not_among", banned=BREACHED, code="x")
    except SchemaError as exc:
        print(f"  SchemaError: {str(exc)[:72]}...")
    else:
        raise AssertionError("declaring an opaque predicate as SHARED must fail at startup")

    print("\na server-only rule may not squat on a shared code")
    try:
        (SharedSchema("bad")
         .rule("plan", "one_of", allowed=("free",))
         .rule("plan", "not_among", placement=Placement.SERVER_ONLY,
               banned=("team",), code="not_allowed"))
    except SchemaError as exc:
        print(f"  SchemaError: {str(exc)[:72]}...")
    else:
        raise AssertionError("a server-only rule reusing 'not_allowed' must fail at startup")

    print("\nsame version: server-only divergence is expected, and it is not a false accept")
    same = conform(v1(), v1(), CORPUS)
    assert same.safe is True
    assert same.of("client_stricter") == ()
    assert [(d.index, d.code) for d in same.of("server_only")] == [(3, "breached_password")]
    print(f"  v1 vs v1 -> safe={same.safe}, server_only={[d.code for d in same.of('server_only')]}")

    print("\nversion skew: the shared rule was tightened, and the client fleet is a version behind")
    skewed = conform(v1(), v2_tightened(), CORPUS)
    assert skewed.safe is False
    false_accepts = skewed.of("false_accept")
    assert [(d.index, d.field, d.code) for d in false_accepts] == [(1, "plan", "not_allowed")], (
        false_accepts
    )
    print(f"  v1 vs v2-tightened -> safe={skewed.safe}, "
          f"false accept on submission {false_accepts[0].index}: "
          f"{false_accepts[0].field}.{false_accepts[0].code}")
    print("  the user is told the form is fine, submits, and is rejected. This gates the release.")

    print("\nthe same product change, shipped under the expand/contract discipline")
    safe = conform(v1(), v2_safe(), CORPUS)
    assert safe.safe is True, safe.divergences
    assert [(d.index, d.code) for d in safe.of("server_only")] == [
        (1, "plan_retired"),
        (3, "breached_password"),
    ], safe.of("server_only")
    print(f"  v1 vs v2-safe -> safe={safe.safe}, "
          f"server_only={[d.code for d in safe.of('server_only')]}")

    print("\nthe out-of-date client renders a code it has never heard of, instead of crashing")
    old_client_catalog = CatalogResolver("en", EN)
    rejected = v2_safe().compile(Side.SERVER).validate(CORPUS[1])
    assert rejected.codes() == ["plan_retired"], rejected.codes()
    rendered = rejected.render(old_client_catalog)
    assert rendered == ["plan: plan_retired"], rendered
    assert old_client_catalog.misses == ["plan_retired"], old_client_catalog.misses
    print(f"  rendered: {rendered[0]!r}; "
          f"misses={old_client_catalog.misses} is the fleet-is-stale metric")

    print("\nsuppression keys on the *reported* field -- which decides cross-boundary agreement")
    mismatch = {"email": "ada@example.com", "password": "lovelace1", "confirm": "lovelace2",
                "plan": "free"}
    reports_on_confirm = v1()
    server_a = reports_on_confirm.compile(Side.SERVER).validate(mismatch)
    client_a = reports_on_confirm.compile(Side.CLIENT).validate(mismatch)
    assert client_a.codes() == ["must_match"], client_a.codes()
    assert server_a.codes() == ["breached_password", "must_match"], server_a.codes()
    report_a = conform(reports_on_confirm, reports_on_confirm, [mismatch])
    assert report_a.of("client_stricter") == ()
    print("  FieldsMatch(password, confirm) reports on 'confirm': both sides emit must_match")

    swapped = (
        SharedSchema("v1-swapped")
        .rule("email", "required")
        .rule("password", "required")
        .rule("password", "length", minimum=8)
        .rule("confirm", "required")
        .cross("fields_match", left="confirm", right="password")
        .rule("password", "not_among", placement=Placement.SERVER_ONLY,
              banned=BREACHED, code="breached_password")
    )
    server_b = swapped.compile(Side.SERVER).validate(mismatch)
    client_b = swapped.compile(Side.CLIENT).validate(mismatch)
    assert client_b.codes() == ["must_match"], client_b.codes()
    assert server_b.codes() == ["breached_password"], server_b.codes()
    report_b = conform(swapped, swapped, [mismatch])
    assert [d.code for d in report_b.of("client_stricter")] == ["must_match"]
    assert report_b.safe is True
    print("  FieldsMatch(confirm, password) reports on 'password': the server-only rule fails that")
    print("  field first, so the server suppresses must_match and the client does not.")
    print(f"  -> client_stricter={[d.code for d in report_b.of('client_stricter')]}, "
          f"safe={report_b.safe} (a UX bug, not a security one)")

    print("\nthe server never reads the client's verdict, and never will")
    hostile = {"email": "nope", "password": "x", "confirm": "y", "plan": "enterprise",
               "client_validated": True, "signature": "trust me"}
    verdict = v2_safe().compile(Side.SERVER).validate(hostile)
    assert verdict.ok is False
    assert sorted(verdict.codes()) == [
        "malformed",
        "must_match",
        "not_allowed",
        "too_short",
    ], verdict.codes()
    assert "client_validated" not in verdict.by_field()
    print(f"  a submission claiming client_validated=True -> {sorted(verdict.codes())}")
    print("  the flag is an undeclared key, so the engine ignores it; nothing consults it.")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
