"""Extension 1 -- a real password policy, built entirely behind the existing Rule seam.

Adds four things and changes nothing in the core:

* ``CharClasses``   -- a field rule: the value must mix at least N of {lower, upper, digit, symbol}.
* ``NotAmong``      -- a field rule: the value must not appear in a blocklist (case-insensitive).
* ``Normalized``    -- a *composite* rule, a Rule holding a Rule, in the same family as ``Each``
                       and ``AnyOf``. It rewrites the value before delegating, so a blocklist
                       lookup can see through "P@ssw0rd" without the blocklist knowing leetspeak.
* ``DiffersFrom``   -- a cross-field rule: a password must not contain the local part of the email.

Client-contract delta
---------------------
None structurally. Every addition implements ``Rule`` or ``CrossFieldRule`` and is installed with
the existing ``FormValidator.field`` / ``.cross`` builder, which *appends* to a chain rather than
replacing it -- so the stock ``signup_form()`` is specialised in place, with no copy of solution.py.

The only delta is vocabulary: three new codes (``too_few_classes``, ``banned_value``,
``resembles_field``) that a catalog must carry or the resolver falls back to rendering the raw
code. Adding codes is the cost the codes-plus-parameters design charges for every new rule, and
this extension pays it explicitly rather than smuggling a sentence into a rule.

Two consequences worth naming:

1. This policy is strictly tighter than the base form's, so a password the stock demo accepts
   ("lovelace1") is now rejected. That is the point of a policy change, and the demo asserts it
   rather than quietly picking inputs that hide it.
2. Adding ``DiffersFrom`` walks straight into the engine's suppression heuristic, and turns up an
   edge the README does not spell out: ``FormValidator.validate`` marks a field as failed if it
   produced *any* violation, warnings included. So a password carrying only the non-blocking
   ``weak_password`` warning still suppresses ``resembles_field`` -- the submission is ``ok`` and
   the user is never told their password contains their email address. The demo asserts both
   halves of that. It is arguably a bug in the core; it is not this extension's to fix.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from solution import (
    EN,
    MISSING,
    CatalogResolver,
    CrossFieldRule,
    FieldContext,
    FormValidator,
    Length,
    Required,
    Rule,
    Violation,
    signup_form,
)

# ---------------------------------------------------------------------------
# New field rules -- each one a plain Rule, blank-tolerant by the house convention
# ---------------------------------------------------------------------------


def _is_blank(value: Any) -> bool:
    """Same convention as the core: absence is Required's job, not any other rule's."""
    return value is MISSING or value is None or (isinstance(value, str) and not value.strip())


class CharClasses(Rule):
    """The value must draw on at least `minimum` of the four character classes."""

    def __init__(self, minimum: int) -> None:
        self.minimum = minimum

    @staticmethod
    def _classes(text: str) -> int:
        return sum(
            (
                any(c.islower() for c in text),
                any(c.isupper() for c in text),
                any(c.isdigit() for c in text),
                any(not c.isalnum() and not c.isspace() for c in text),
            )
        )

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None
        found = self._classes(str(ctx.value))
        if found < self.minimum:
            return self._fail(ctx, "too_few_classes", minimum=self.minimum, actual=found)
        return None


class NotAmong(Rule):
    """The value must not be in a blocklist. Comparison is case-folded, membership is O(1)."""

    def __init__(self, banned: frozenset[str], code: str = "banned_value") -> None:
        self.banned = frozenset(b.casefold() for b in banned)
        self.code = code

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return None
        if str(ctx.value).casefold() in self.banned:
            return self._fail(ctx, self.code)
        return None


class Normalized(Rule):
    """Composite: rewrite the value, then delegate to an inner rule that never learns about it.

    Same shape as ``Each`` -- a Rule holding a Rule, rebuilding the FieldContext for its child.
    The inner rule's ``blocking`` flag is propagated, because whether a failure invalidates the
    rest of the chain is a property of the *check*, and wrapping it does not change the check.
    """

    def __init__(self, rule: Rule, transform: Callable[[str], str]) -> None:
        self.rule = rule
        self.transform = transform
        self.blocking = rule.blocking

    def check(self, ctx: FieldContext) -> Violation | None:
        if _is_blank(ctx.value):
            return self.rule.check(ctx)
        rewritten = self.transform(str(ctx.value))
        return self.rule.check(FieldContext(ctx.name, rewritten, ctx.data))


_LEET = str.maketrans({"@": "a", "0": "o", "1": "l", "3": "e", "$": "s", "!": "i", "5": "s"})


def deleet(text: str) -> str:
    """"P@ssw0rd" -> "password". Cheap, deterministic, and enough to defeat naive substitution."""
    return text.translate(_LEET).casefold()


# ---------------------------------------------------------------------------
# New cross-field rule
# ---------------------------------------------------------------------------


class DiffersFrom(CrossFieldRule):
    """`field_name` must not contain a meaningful chunk of `other` (e.g. the email local part).

    Reported *on* `field_name`, which is deliberate: by the engine's suppression heuristic a
    cross-field violation is dropped when the field it is reported against already failed. Here
    the reporting field is also the field the user must edit, so the heuristic is exact -- a blank
    password is told "required" and is not additionally told it resembles the email.
    """

    def __init__(self, field_name: str, other: str, minimum_chunk: int = 3) -> None:
        self.field_name = field_name
        self.other = other
        self.minimum_chunk = minimum_chunk

    @staticmethod
    def _chunk(value: Any) -> str:
        return str(value).split("@", 1)[0].casefold()

    def check(self, data: Mapping[str, Any]) -> Violation | None:
        mine = data.get(self.field_name, MISSING)
        theirs = data.get(self.other, MISSING)
        if _is_blank(mine) or _is_blank(theirs):
            return None
        chunk = self._chunk(theirs)
        if len(chunk) >= self.minimum_chunk and chunk in str(mine).casefold():
            return Violation(self.field_name, "resembles_field", {"other": self.other})
        return None


# ---------------------------------------------------------------------------
# Wiring -- the stock form, specialised in place
# ---------------------------------------------------------------------------

BANNED = frozenset({"password", "letmein", "iloveyou", "qwertyuiop", "administrator"})
RESERVED = frozenset({"admin", "root", "support", "billing"})

POLICY_EN = {
    **EN,
    "too_few_classes": "{field} must mix at least {minimum} of upper case, lower case, digits and "
    "symbols (found {actual}).",
    "banned_value": "{field} is one of the most commonly used passwords.",
    "reserved_name": "{field} is reserved.",
    "resembles_field": "{field} must not contain your {other}.",
}


def hardened_signup_form() -> FormValidator:
    """The stock signup form, with a password policy, a new field, and one cross-field rule.

    Three seams, all pre-existing: ``.field`` appends to the password chain, ``.field`` declares a
    brand new chain for ``username``, and ``.cross`` registers a cross-field rule.
    """
    form = signup_form()
    form.field("password", CharClasses(minimum=3), Normalized(NotAmong(BANNED), deleet))
    form.field(
        "username", Required(), Length(minimum=3, maximum=20), NotAmong(RESERVED, "reserved_name")
    )
    form.cross(DiffersFrom("password", other="email"))
    return form


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def main() -> None:
    form = hardened_signup_form()
    english = CatalogResolver("en", POLICY_EN, labels={"confirm": "Password confirmation"})

    base = {"email": "ada@example.com", "plan": "free", "username": "ada_l"}

    def submit(password: str, **overrides: Any) -> Any:
        data = {**base, "password": password, "confirm": password, **overrides}
        return form.validate(data)

    print("the tightened policy rejects a password the stock form accepted")
    stock_ok = signup_form().validate({**base, "password": "lovelace1", "confirm": "lovelace1"})
    assert stock_ok.ok is True and stock_ok.codes() == [], stock_ok.codes()
    now = submit("lovelace1")
    assert now.ok is False
    assert now.codes() == ["too_few_classes"], now.codes()
    assert now.violations[0].params == {"minimum": 3, "actual": 2}, now.violations[0].params
    print(f"  'lovelace1': stock ok={stock_ok.ok}, hardened codes={now.codes()}")

    print("\nfour character classes is not the same thing as a good password")
    strong = submit("Vx7#quartz")
    assert strong.ok is True and strong.codes() == [], strong.codes()
    print(f"  'Vx7#quartz' -> {strong.codes()} (passes everything)")

    assert CharClasses(minimum=3)._classes("P@ssw0rd") == 4
    leet = submit("P@ssw0rd")
    assert leet.codes() == ["banned_value"], leet.codes()
    print(f"  'P@ssw0rd'   -> {leet.codes()} (4 classes, but Normalized de-leets to 'password')")

    print("\nthe same NotAmong rule, a different field, a different code")
    reserved = submit("Vx7#quartz", username="Admin")
    assert reserved.codes() == ["reserved_name"], reserved.codes()
    assert reserved.violations[0].field == "username"
    print(f"  username='Admin' -> {reserved.codes()} (case-folded against the reserved set)")

    print("\nNormalized is a Rule holding a Rule, and it forwards `blocking`")
    assert Required().blocking is True
    assert NotAmong(BANNED).blocking is False
    assert Normalized(Required(), str.strip).blocking is True
    assert Normalized(NotAmong(BANNED), deleet).blocking is False
    print("  Normalized(Required()).blocking == True, Normalized(NotAmong()).blocking == False")

    print("\nthe cross-field rule reports on the field the user must edit")
    resembles = submit("Ada99#zebra")
    assert resembles.codes() == ["resembles_field"], resembles.codes()
    assert resembles.violations[0].field == "password"
    assert resembles.render(english) == ["password must not contain your email."]
    print(f"  email=ada@example.com, password='Ada99#zebra' -> {resembles.render(english)[0]}")

    print("\n...so suppression keyed on the reported field works in our favour here")
    blank = form.validate({**base, "password": "", "confirm": ""})
    by_field = blank.by_field()
    assert [v.code for v in by_field["password"]] == ["required"], by_field["password"]
    assert "resembles_field" not in blank.codes(), blank.codes()
    print(f"  blank password reports {[v.code for v in by_field['password']]}, not a second guess")

    print("\nsharper: a *warning* also counts as 'this field failed' for suppression")
    warned = submit("Ada#Zebra")
    assert warned.codes() == ["weak_password"], warned.codes()
    assert [v.severity.value for v in warned.violations] == ["warning"]
    assert warned.ok is True
    print(f"  'Ada#Zebra' -> {warned.codes()} (warning only, so ok={warned.ok})")
    print("  ...and 'resembles_field' never appears, suppressed by a violation that did not block")
    assert "resembles_field" not in warned.codes(), warned.codes()
    fixed = submit("Ada9#Zebra")
    assert fixed.codes() == ["resembles_field"], fixed.codes()
    assert fixed.ok is False
    print(f"  add one digit and the suppressed rule surfaces: {fixed.codes()}, ok={fixed.ok}")

    print("\nevery new code renders, and the catalog has no gaps")
    everything = submit("adaada")
    assert sorted(everything.codes()) == ["too_few_classes", "too_short", "weak_password"], (
        sorted(everything.codes())
    )
    for message in everything.render(english):
        print(f"  - {message}")
    assert english.misses == [], english.misses
    assert everything.ok is False

    print("\nthe base form is untouched -- a fresh signup_form() has none of this")
    fresh = signup_form().validate({**base, "password": "P@ssw0rd", "confirm": "P@ssw0rd"})
    assert fresh.ok is True and fresh.codes() == [], fresh.codes()
    print(f"  fresh signup_form() on 'P@ssw0rd': ok={fresh.ok}, codes={fresh.codes()}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
