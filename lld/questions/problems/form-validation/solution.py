"""Form Validation Engine -- composable rules, a chain per field, and accumulated violations.

Central abstraction: a Rule maps a value to zero or one Violation carrying a message *code* and
parameters, never a rendered string. FieldValidator runs its rules as a chain that short-circuits
on a blocking failure; FormValidator runs every field and then the cross-field rules, accumulating
everything into one ValidationResult. Patterns: Chain of Responsibility (per field), Composite
(AnyOf/Each wrap rules), Strategy (MessageResolver), fluent Builder assembly on FormValidator.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping

# ---------------------------------------------------------------------------
# Violations -- codes and parameters, never rendered text
# ---------------------------------------------------------------------------


class Severity(Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Violation:
    """A machine-readable failure. The message is resolved later, per locale, per audience."""

    field: str
    code: str
    params: Mapping[str, Any] = field(default_factory=dict)
    severity: Severity = Severity.ERROR


MISSING = object()  # distinguishes "absent" from "present and empty"


@dataclass(frozen=True, slots=True)
class FieldContext:
    """What a rule may look at: its own value plus the whole submission for cross-checks."""

    name: str
    value: Any
    data: Mapping[str, Any]


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


class Rule(ABC):
    """One check. Returns a Violation or None; never raises, never renders a message.

    `blocking` marks a rule whose failure makes later rules meaningless -- there is no point
    telling the user their empty email is badly formatted.
    """

    blocking: bool = False

    @abstractmethod
    def check(self, ctx: FieldContext) -> Violation | None: ...

    def _fail(self, ctx: FieldContext, code: str, **params: Any) -> Violation:
        return Violation(ctx.name, code, params)


def _is_blank(value: Any) -> bool:
    return value is MISSING or value is None or (isinstance(value, str) and not value.strip())


class Required(Rule):
    blocking = True  # everything downstream assumes a value exists

    def check(self, ctx: FieldContext) -> Violation | None:
        return self._fail(ctx, "required") if _is_blank(ctx.value) else None


@dataclass(slots=True)
class Length(Rule):
    minimum: int = 0
    maximum: int | None = None

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None  # absence is Required's job, not ours
        size = len(str(ctx.value))
        if size < self.minimum:
            return self._fail(ctx, "too_short", minimum=self.minimum, actual=size)
        if self.maximum is not None and size > self.maximum:
            return self._fail(ctx, "too_long", maximum=self.maximum, actual=size)
        return None


@dataclass(slots=True)
class Matches(Rule):
    """Regex rule. `label` names the shape so the message stays human ('an email address')."""

    pattern: str
    label: str

    def __post_init__(self) -> None:
        self._compiled = re.compile(self.pattern)

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None
        if not self._compiled.fullmatch(str(ctx.value)):
            return self._fail(ctx, "malformed", expected=self.label)
        return None


@dataclass(slots=True)
class InRange(Rule):
    minimum: float | None = None
    maximum: float | None = None

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None
        try:
            number = float(ctx.value)
        except (TypeError, ValueError):
            return self._fail(ctx, "not_a_number")
        if self.minimum is not None and number < self.minimum:
            return self._fail(ctx, "too_small", minimum=self.minimum)
        if self.maximum is not None and number > self.maximum:
            return self._fail(ctx, "too_large", maximum=self.maximum)
        return None


@dataclass(slots=True)
class OneOf(Rule):
    allowed: tuple[Any, ...]

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None
        if ctx.value not in self.allowed:
            return self._fail(ctx, "not_allowed", allowed=", ".join(map(str, self.allowed)))
        return None


@dataclass(slots=True)
class Satisfies(Rule):
    """Escape hatch: an arbitrary predicate with its own code. Keeps one-off checks out of core."""

    predicate: Callable[[Any], bool]
    code: str
    severity: Severity = Severity.ERROR

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value) or self.predicate(ctx.value):
            return None
        return Violation(ctx.name, self.code, {}, self.severity)


# -- combinators: Composite over Rule ---------------------------------------


@dataclass(slots=True)
class AnyOf(Rule):
    """Passes if any branch passes. Reports one violation, not the union of the branches'."""

    rules: tuple[Rule, ...]
    code: str = "no_alternative_matched"

    def check(self, ctx: FieldContext) -> Violation | None:
        failures = [r.check(ctx) for r in self.rules]
        if any(f is None for f in failures):
            return None
        codes = ", ".join(f.code for f in failures if f)
        return self._fail(ctx, self.code, tried=codes)


@dataclass(slots=True)
class Each(Rule):
    """Applies a rule to every element of a sequence value, reporting the first bad index."""

    rule: Rule

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None
        if not isinstance(ctx.value, (list, tuple)):
            return self._fail(ctx, "not_a_list")
        for index, item in enumerate(ctx.value):
            if failure := self.rule.check(FieldContext(ctx.name, item, ctx.data)):
                return Violation(
                    ctx.name, failure.code, {**failure.params, "index": index}, failure.severity
                )
        return None


# ---------------------------------------------------------------------------
# Cross-field rules
# ---------------------------------------------------------------------------


class CrossFieldRule(ABC):
    """Sees the whole submission. Reported against a nominated field so the UI can place it."""

    @abstractmethod
    def check(self, data: Mapping[str, Any]) -> Violation | None: ...


@dataclass(slots=True)
class FieldsMatch(CrossFieldRule):
    left: str
    right: str

    def check(self, data: Mapping[str, Any]) -> Violation | None:
        if data.get(self.left) != data.get(self.right):
            return Violation(self.right, "must_match", {"other": self.left})
        return None


@dataclass(slots=True)
class RequiredIf(CrossFieldRule):
    """`field` becomes mandatory when `when` holds one of `values`."""

    field_name: str
    when: str
    values: tuple[Any, ...]

    def check(self, data: Mapping[str, Any]) -> Violation | None:
        if data.get(self.when) in self.values and _is_blank(data.get(self.field_name, MISSING)):
            return Violation(self.field_name, "required_if", {"other": self.when})
        return None


@dataclass(slots=True)
class AtLeastOneOf(CrossFieldRule):
    fields: tuple[str, ...]
    report_on: str

    def check(self, data: Mapping[str, Any]) -> Violation | None:
        if any(not _is_blank(data.get(f, MISSING)) for f in self.fields):
            return None
        return Violation(self.report_on, "at_least_one", {"fields": ", ".join(self.fields)})


# ---------------------------------------------------------------------------
# Field and form validators
# ---------------------------------------------------------------------------


class FieldValidator:
    """The chain: rules run in order, and a blocking failure ends the chain for this field.

    Non-blocking failures accumulate, so one submission can report 'too short' and 'malformed'
    together rather than making the user fix one thing per round trip.
    """

    def __init__(self, name: str, *rules: Rule) -> None:
        self.name = name
        self.rules = list(rules)

    def add(self, *rules: Rule) -> FieldValidator:
        self.rules.extend(rules)
        return self

    def validate(self, data: Mapping[str, Any]) -> list[Violation]:
        ctx = FieldContext(self.name, data.get(self.name, MISSING), data)
        found: list[Violation] = []
        for rule in self.rules:
            violation = rule.check(ctx)
            if violation is None:
                continue
            found.append(violation)
            if rule.blocking:
                break
        return found


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Every violation from one submission, grouped and queryable."""

    violations: tuple[Violation, ...]

    @property
    def ok(self) -> bool:
        return not any(v.severity is Severity.ERROR for v in self.violations)

    @property
    def warnings(self) -> tuple[Violation, ...]:
        return tuple(v for v in self.violations if v.severity is Severity.WARNING)

    def by_field(self) -> dict[str, list[Violation]]:
        grouped: dict[str, list[Violation]] = {}
        for violation in self.violations:
            grouped.setdefault(violation.field, []).append(violation)
        return grouped

    def codes(self) -> list[str]:
        return [v.code for v in self.violations]

    def render(self, resolver: MessageResolver) -> list[str]:
        return [resolver.resolve(v) for v in self.violations]


class FormValidator:
    """Runs every field chain, then the cross-field rules, and accumulates everything.

    Cross-field rules run last and only over fields that individually passed -- comparing two
    passwords when one of them is missing produces a second, confusing error.
    """

    def __init__(self) -> None:
        self._fields: dict[str, FieldValidator] = {}
        self._cross: list[CrossFieldRule] = []

    def field(self, name: str, *rules: Rule) -> FormValidator:
        self._fields.setdefault(name, FieldValidator(name)).add(*rules)
        return self

    def cross(self, *rules: CrossFieldRule) -> FormValidator:
        self._cross.extend(rules)
        return self

    def validate(self, data: Mapping[str, Any]) -> ValidationResult:
        violations: list[Violation] = []
        failed: set[str] = set()
        for name, validator in self._fields.items():
            found = validator.validate(data)
            violations.extend(found)
            if found:
                failed.add(name)
        for rule in self._cross:
            violation = rule.check(data)
            if violation is not None and violation.field not in failed:
                violations.append(violation)
        return ValidationResult(tuple(violations))


# ---------------------------------------------------------------------------
# Message resolution -- the i18n seam
# ---------------------------------------------------------------------------


class MessageResolver(ABC):
    """Turns a Violation into text. Rules never do this, which is what makes i18n possible."""

    @abstractmethod
    def resolve(self, violation: Violation) -> str: ...


class CatalogResolver(MessageResolver):
    """Locale catalog with a fallback catalog and a last-resort rendering of the raw code."""

    def __init__(
        self,
        locale: str,
        catalog: Mapping[str, str],
        labels: Mapping[str, str] | None = None,
        fallback: CatalogResolver | None = None,
    ) -> None:
        self.locale = locale
        self._catalog = dict(catalog)
        self._labels = dict(labels or {})
        self._fallback = fallback
        self.misses: list[str] = []

    def resolve(self, violation: Violation) -> str:
        template = self._catalog.get(violation.code)
        if template is None:
            self.misses.append(violation.code)
            if self._fallback is not None:
                return self._fallback.resolve(violation)
            return f"{violation.field}: {violation.code}"
        label = self._labels.get(violation.field, violation.field)
        return template.format(field=label, **violation.params)


class CodeResolver(MessageResolver):
    """For API responses and logs: stable identifiers, no prose, no locale."""

    def resolve(self, violation: Violation) -> str:
        params = ",".join(f"{k}={v}" for k, v in sorted(violation.params.items()))
        return f"{violation.field}.{violation.code}" + (f"[{params}]" if params else "")


EN = {
    "required": "{field} is required.",
    "required_if": "{field} is required when {other} is set.",
    "too_short": "{field} must be at least {minimum} characters (got {actual}).",
    "too_long": "{field} must be at most {maximum} characters (got {actual}).",
    "malformed": "{field} must be {expected}.",
    "too_small": "{field} must be at least {minimum}.",
    "too_large": "{field} must be at most {maximum}.",
    "not_allowed": "{field} must be one of: {allowed}.",
    "must_match": "{field} must match {other}.",
    "at_least_one": "Provide at least one of: {fields}.",
    "weak_password": "{field} is easy to guess.",
    "not_a_list": "{field} must be a list.",
}
FR = {
    "required": "{field} est obligatoire.",
    "too_short": "{field} doit contenir au moins {minimum} caracteres (actuel : {actual}).",
    "malformed": "{field} doit etre {expected}.",
    "must_match": "{field} doit correspondre a {other}.",
}


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def signup_form() -> FormValidator:
    return (
        FormValidator()
        .field("email", Required(), Length(maximum=254), Matches(r"[^@\s]+@[^@\s]+\.\w+", "an email address"))
        .field(
            "password",
            Required(),
            Length(minimum=8),
            Satisfies(lambda v: any(c.isdigit() for c in str(v)), "weak_password", Severity.WARNING),
        )
        .field("confirm", Required())
        .field("age", InRange(minimum=13, maximum=130))
        .field("plan", Required(), OneOf(("free", "pro", "team")))
        .field("seats", InRange(minimum=1, maximum=500))
        .field("tags", Each(Length(minimum=2, maximum=12)))
        .cross(
            FieldsMatch("password", "confirm"),
            RequiredIf("seats", when="plan", values=("team",)),
            AtLeastOneOf(("phone", "email"), report_on="email"),
        )
    )


def demo() -> None:
    form = signup_form()
    english = CatalogResolver("en", EN, labels={"confirm": "Password confirmation"})

    print("a good submission")
    good = {
        "email": "ada@example.com",
        "password": "lovelace1",
        "confirm": "lovelace1",
        "age": 36,
        "plan": "pro",
        "tags": ["math", "engine"],
    }
    result = form.validate(good)
    assert result.ok and not result.violations
    print(f"  ok={result.ok}, {len(result.violations)} violations")

    print("\nevery problem is reported at once, not one per round trip")
    bad = {
        "email": "ada.example.com",
        "password": "short",
        "confirm": "shorter",
        "age": 9,
        "plan": "enterprise",
        "tags": ["ok", "x"],
    }
    result = form.validate(bad)
    for message in result.render(english):
        print(f"  - {message}")
    assert not result.ok
    assert sorted(result.codes()) == [
        "malformed",
        "must_match",
        "not_allowed",
        "too_short",
        "too_short",
        "too_small",
        "weak_password",
    ], sorted(result.codes())
    assert len(result.by_field()) == 6, result.by_field().keys()

    print("\na blocking rule short-circuits its own field only")
    blank = form.validate({"email": "   ", "password": "", "confirm": "", "plan": "free"})
    by_field = blank.by_field()
    assert [v.code for v in by_field["email"]] == ["required"], by_field["email"]
    print("  blank email reports only 'required', not 'malformed' as well")
    assert "password" in by_field and "plan" not in by_field
    print(f"  other fields still ran: {sorted(by_field)}")

    print("\ncross-field rules see the whole submission")
    mismatch = form.validate(
        {"email": "ada@example.com", "password": "lovelace1", "confirm": "lovelace2", "plan": "free"}
    )
    assert mismatch.codes() == ["must_match"], mismatch.codes()
    print(f"  {mismatch.render(english)[0]}")
    team = form.validate(
        {"email": "ada@example.com", "password": "lovelace1", "confirm": "lovelace1", "plan": "team"}
    )
    assert team.codes() == ["required_if"], team.codes()
    print(f"  seats became mandatory because plan=team: {team.codes()}")

    print("\ncross-field rules stay quiet when the field already failed")
    both = form.validate({"email": "ada@example.com", "password": "", "confirm": "", "plan": "free"})
    assert "must_match" not in both.codes(), both.codes()
    print(f"  empty passwords report {sorted(set(both.codes()))}, not a spurious mismatch")

    print("\nwarnings do not block the submission")
    weak = form.validate(
        {"email": "ada@example.com", "password": "password", "confirm": "password", "plan": "free"}
    )
    assert weak.ok and [v.code for v in weak.warnings] == ["weak_password"]
    print(f"  ok={weak.ok} with warning {weak.warnings[0].code!r}")

    print("\nthe same violations, three audiences")
    french = CatalogResolver("fr", FR, fallback=english)
    print(f"  en: {mismatch.render(english)[0]}")
    print(f"  fr: {mismatch.render(french)[0]}")
    print(f"  api: {mismatch.render(CodeResolver())[0]}")
    assert mismatch.render(CodeResolver()) == ["confirm.must_match[other=password]"]

    print("\na code missing from a locale falls back instead of crashing")
    partial = form.validate({"email": "ada@example.com", "password": "lovelace1",
                             "confirm": "lovelace1", "plan": "enterprise"})
    rendered = partial.render(french)
    assert french.misses == ["not_allowed"] and rendered[0].startswith("plan must be one of")
    print(f"  'not_allowed' has no French entry -> {rendered[0]}")

    print("\nlist fields validate element by element")
    tags = form.validate({"email": "a@b.co", "password": "lovelace1", "confirm": "lovelace1",
                          "plan": "free", "tags": ["fine", "x"]})
    assert tags.codes() == ["too_short"] and tags.violations[0].params["index"] == 1
    print(f"  tags[1] too short: {tags.render(english)[0]}")

    print("\nall form-validation assertions passed")


if __name__ == "__main__":
    demo()
