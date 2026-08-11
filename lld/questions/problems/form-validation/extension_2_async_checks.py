"""Extension 2 -- remote checks whose answers arrive after the user has typed more.

"Is this username taken?" cannot be a ``Rule``. The README's contract is explicit about why: the
assembled validator "holds no mutable state and performs no I/O, so one instance is safe to share
across every request thread with no locking. This is the property that makes rules synchronous-only".
A rule that calls a database breaks sharing, breaks purity, and breaks the promise that
``validate`` never raises.

So this extension does not put I/O behind the rule seam. It wraps the pure validator in a
stateful, single-user ``ValidationSession`` that:

* runs ``FormValidator.validate`` unchanged, as a pure function, and never edits its result;
* emits ``Probe`` records for the remote questions the submission raises -- the I/O itself is the
  application's job, not this module's, which is what keeps the whole extension deterministic;
* caches answers keyed by ``(field, token)`` where the token is the exact value that was *asked
  about*, not the field it came from;
* overlays the cached answers onto the pure result to produce the final ``ValidationResult``.

The state that matters
----------------------
Between asking "is 'ada' taken?" and hearing back, the user types "adalovelace". The late answer
is about a value nobody is proposing any more. Keying the cache by the value rather than by the
field makes staleness a *read-time* question instead of an invalidation problem: a verdict for a
token that is not the field's current token is simply never consulted, and it stays in the cache,
so a user who backspaces to "ada" gets the old answer instantly with no second round trip.

Client-contract delta
---------------------
1. ``FormValidator`` keeps every guarantee it had. ``ValidationSession`` has none of them: it is
   mutable, per-user, and must not be shared across sessions. The split is the point.
2. A third state exists. A submission is no longer valid-or-invalid but valid / invalid /
   *not yet known*, and the unknown case is reported as an ERROR-severity ``pending_check``
   violation. Severity is the decision: as a WARNING, ``result.ok`` would be true and the submit
   button would light up while uniqueness was still in flight. Pending means not yet valid.
3. ``ValidationSession.settle`` returns a bool -- whether the answer was still current. Callers
   that want to know they raced can look; callers that do not can ignore it. Either way the stale
   answer never reaches the user.
4. Determinism and ordering survive: per-field violations first in declaration order, then
   cross-field, then async overlay in check-registration order.
5. Suppression is reused deliberately. An async violation is dropped when its field already
   failed -- and unlike ``FieldsMatch``, these checks report on the very field they read, so the
   README's "keyed on the reported field" heuristic is exact here rather than approximate. No
   probe is even issued for a field that failed locally, which is also the cheap thing to do.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from solution import (
    EN,
    MISSING,
    CatalogResolver,
    FormValidator,
    Length,
    Matches,
    Required,
    Severity,
    ValidationResult,
    Violation,
)

# ---------------------------------------------------------------------------
# Declaration -- immutable, shareable, exactly like FormValidator
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RemoteCheck:
    """A question only a server can answer. `code` is the violation raised when the answer is no."""

    field: str
    name: str
    code: str


class RemoteChecks:
    """Registry of remote checks, in registration order. Holds no answers, so it is shareable."""

    def __init__(self) -> None:
        self._checks: list[RemoteCheck] = []

    def check(self, field: str, name: str, code: str) -> RemoteChecks:
        self._checks.append(RemoteCheck(field, name, code))
        return self

    def __iter__(self) -> Any:
        return iter(self._checks)


@dataclass(frozen=True, slots=True)
class Probe:
    """An outstanding question. `token` is the exact value asked about -- its identity."""

    check: RemoteCheck
    token: str

    @property
    def field(self) -> str:
        return self.check.field


PENDING = "pending_check"


def _is_blank(value: Any) -> bool:
    return value is MISSING or value is None or (isinstance(value, str) and not value.strip())


def _token(value: Any) -> str:
    return str(value).strip().casefold()


# ---------------------------------------------------------------------------
# The stateful half -- one per user, never shared
# ---------------------------------------------------------------------------


class ValidationSession:
    """One user editing one form. Mutable; not thread-safe; do not share across users.

    Composition, not modification: `form` is the untouched pure validator and this class only
    ever reads its result.
    """

    def __init__(self, form: FormValidator, checks: RemoteChecks) -> None:
        self._form = form
        self._checks = checks
        self._verdicts: dict[tuple[str, str], bool] = {}
        self._current: dict[str, str] = {}
        self._outstanding: list[Probe] = []
        self.probes_issued = 0

    # -- the read path ------------------------------------------------------

    def submit(self, data: Mapping[str, Any]) -> ValidationResult:
        """Pure result, plus whatever the remote checks currently have to say about it."""
        base = self._form.validate(data)
        failed = {v.field for v in base.violations}
        extra: list[Violation] = []
        self._outstanding = []

        for check in self._checks:
            value = data.get(check.field, MISSING)
            if _is_blank(value):
                self._current.pop(check.field, None)
                continue
            token = _token(value)
            self._current[check.field] = token
            if check.field in failed:
                continue  # same suppression rule as cross-field: do not pile on a broken field
            verdict = self._verdicts.get((check.field, token))
            if verdict is None:
                probe = Probe(check, token)
                self._outstanding.append(probe)
                self.probes_issued += 1
                extra.append(Violation(check.field, PENDING, {"check": check.name}, Severity.ERROR))
            elif verdict is False:
                extra.append(Violation(check.field, check.code, {"value": token}))

        return ValidationResult(base.violations + tuple(extra))

    def probes(self) -> tuple[Probe, ...]:
        """What the last `submit` needs answered. The caller does the I/O; this module does not."""
        return tuple(self._outstanding)

    # -- the write path -----------------------------------------------------

    def settle(self, probe: Probe, available: bool) -> bool:
        """Record an answer. Returns True if it is still about the field's current value.

        A stale answer is still *cached* -- it is a true fact about that value -- it simply is not
        about anything the user is currently proposing.
        """
        self._verdicts[(probe.field, probe.token)] = available
        return self._current.get(probe.field) == probe.token

    def known(self, field: str, value: Any) -> bool | None:
        return self._verdicts.get((field, _token(value)))


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

ASYNC_EN = {
    **EN,
    PENDING: "Checking {field}...",
    "already_taken": "{field} '{value}' is already registered.",
    "unknown_coupon": "{field} '{value}' is not a valid coupon.",
}


def account_form() -> FormValidator:
    return (
        FormValidator()
        .field(
            "username",
            Required(),
            Length(minimum=3, maximum=20),
            Matches(r"[a-z0-9_]+", "lower case letters, digits and underscores"),
        )
        .field("coupon", Length(minimum=4, maximum=12))
    )


def account_checks() -> RemoteChecks:
    return (
        RemoteChecks()
        .check("username", "username_available", "already_taken")
        .check("coupon", "coupon_exists", "unknown_coupon")
    )


# A stand-in for the server. The session never calls it -- main() does, at the moment it chooses.
TAKEN = {"ada", "grace", "alan"}
COUPONS = {"launch2026"}


def main() -> None:
    english = CatalogResolver("en", ASYNC_EN, labels={"username": "Username"})
    session = ValidationSession(account_form(), account_checks())

    print("a field that already failed locally raises no probe at all")
    blank = session.submit({"username": "", "coupon": "launch2026"})
    assert [v.code for v in blank.violations if v.field == "username"] == ["required"]
    assert [p.field for p in session.probes()] == ["coupon"], [p.field for p in session.probes()]
    assert session.probes_issued == 1
    print(f"  username='' -> local codes {blank.codes()[:1]}, probes {[p.field for p in session.probes()]}")

    print("\nsettle the coupon so it stops muddying the rest of the demo")
    (coupon_probe,) = session.probes()
    assert session.settle(coupon_probe, coupon_probe.token in COUPONS) is True

    print("\nan unanswered check is an ERROR, not a warning -- unknown is not the same as fine")
    typed = session.submit({"username": "ada", "coupon": "launch2026"})
    assert typed.codes() == [PENDING], typed.codes()
    assert typed.violations[0].severity is Severity.ERROR
    assert typed.ok is False
    assert typed.render(english) == ["Checking Username..."]
    print(f"  'ada' -> {typed.codes()}, ok={typed.ok} (submit stays disabled)")

    print("\nthe user keeps typing while the answer is in flight")
    (in_flight,) = session.probes()
    assert in_flight.token == "ada"
    moved_on = session.submit({"username": "adalovelace", "coupon": "launch2026"})
    assert moved_on.codes() == [PENDING], moved_on.codes()
    (second,) = session.probes()
    assert second.token == "adalovelace"

    print("\n...and the answer to the old question arrives: 'ada' is taken")
    still_current = session.settle(in_flight, in_flight.token not in TAKEN)
    assert still_current is False, "an answer about 'ada' is not an answer about 'adalovelace'"
    after = session.submit({"username": "adalovelace", "coupon": "launch2026"})
    assert "already_taken" not in after.codes(), after.codes()
    assert after.codes() == [PENDING], after.codes()
    print(f"  settle('ada', taken) returned current={still_current}; screen still shows {after.codes()}")

    print("\nthe answer to the question actually being asked lands and the form goes green")
    assert session.settle(second, second.token not in TAKEN) is True
    green = session.submit({"username": "adalovelace", "coupon": "launch2026"})
    assert green.codes() == [] and green.ok is True
    print(f"  'adalovelace' -> ok={green.ok}, codes={green.codes()}")

    print("\nbacktracking is free: the stale verdict was cached, not discarded")
    before = session.probes_issued
    back = session.submit({"username": "ada", "coupon": "launch2026"})
    assert session.probes_issued == before, "no second round trip for a value already answered"
    assert back.codes() == ["already_taken"], back.codes()
    assert back.violations[0].params == {"value": "ada"}
    assert back.render(english) == ["Username 'ada' is already registered."]
    print(f"  'ada' -> {back.render(english)[0]} (probes issued still {session.probes_issued})")

    print("\ncasing and whitespace are one question, not three")
    assert session.known("username", "  ADA  ") is False
    same = session.submit({"username": "ada", "coupon": "launch2026"})
    assert same.codes() == ["already_taken"] and session.probes_issued == before
    print("  '  ADA  ' resolves to the same token as 'ada'")

    print("\na local failure re-suppresses the remote verdict we already hold")
    bad_shape = session.submit({"username": "Ada!", "coupon": "launch2026"})
    assert bad_shape.codes() == ["malformed"], bad_shape.codes()
    assert "already_taken" not in bad_shape.codes()
    print(f"  'Ada!' -> {bad_shape.codes()} only; no point ranking a name that cannot exist")

    print("\nboth checks report independently, in registration order")
    fresh = ValidationSession(account_form(), account_checks())
    fresh.submit({"username": "grace", "coupon": "nope1234"})
    for probe in fresh.probes():
        if probe.field == "username":
            fresh.settle(probe, probe.token not in TAKEN)
        else:
            fresh.settle(probe, probe.token in COUPONS)
    both = fresh.submit({"username": "grace", "coupon": "nope1234"})
    assert both.codes() == ["already_taken", "unknown_coupon"], both.codes()
    assert list(both.by_field()) == ["username", "coupon"], list(both.by_field())
    for message in both.render(english):
        print(f"  - {message}")

    print("\nthe pure validator underneath never learned any of this")
    pure = account_form().validate({"username": "ada", "coupon": "launch2026"})
    assert pure.ok is True and pure.codes() == [], pure.codes()
    assert english.misses == [], english.misses
    print(f"  FormValidator.validate({{'username': 'ada', ...}}) -> ok={pure.ok}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
