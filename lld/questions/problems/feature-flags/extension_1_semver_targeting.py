"""
Extension 1 — semantic-version and scheduled-window targeting *(SDE-1)*.

What it adds
------------
Two new `Condition` implementations that drop straight into the existing targeting seam:

* `SemVerCondition` — compares an attribute as a *semantic version* rather than as a string.
  `AttributeCondition("app_version", Operator.GREATER_THAN, ("2.9.0",))` is the classic mobile
  rollout bug: string ordering says "2.10.0" < "2.9.0", so the users on the newest build are the
  ones excluded from the fix flagged for them.
* `ScheduleCondition` — matches only inside a wall-clock window, with the clock injected, so a
  flag can be armed ahead of a launch without anyone staying up for it.

Client-contract delta
---------------------
None. `Condition` already promises exactly two things — `matches` must never raise on user data
(bad or missing data means "no match") and `describe` must render the rule for the audit trail —
and both classes honour them. `Evaluator`, `Flag`, `FlagStore` and `FeatureFlagClient` are
untouched and unaware. `ScheduleCondition` takes its clock as a constructor argument rather than
calling `time.time()`, which keeps evaluation a pure function of (flag, context, injected clock).

One caveat worth stating out loud: a scheduled condition makes evaluation depend on something the
`FeatureFlagClient` cache does not key on. The cache is invalidated by flag updates, not by the
passage of time, so a memoised evaluation can outlive its window. That is a real limit of tier 1
and it is asserted below rather than papered over — the fix belongs in the cache, not in the rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable

from solution import (
    AttributeCondition,
    Condition,
    EvaluationContext,
    FeatureFlagClient,
    Flag,
    FlagStore,
    Operator,
    Reason,
    StreamingSource,
    TargetingRule,
)

# Semantic versions
# -----------------------------------------------------------------------------

# A release sorts above any prerelease of the same triple, so releases carry rank 1.
_RELEASE_RANK = 1
_PRERELEASE_RANK = 0


def _identifier_key(part: str) -> tuple[int, int, str]:
    """Numeric identifiers compare numerically and sort below alphanumeric ones."""
    if part.isdigit():
        return (0, int(part), "")
    return (1, 0, part)


def parse_semver(raw: object) -> tuple | None:
    """Parse `major.minor.patch[-prerelease][+build]` into a sortable key, or None.

    Returning None rather than raising is deliberate: `Condition.matches` promises never to blow up
    on user data, and an app reporting `app_version="unknown"` is user data.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if text.startswith("v"):
        text = text[1:]
    text = text.split("+", 1)[0]  # build metadata is ignored for ordering, per the spec
    core, _, prerelease = text.partition("-")
    pieces = core.split(".")
    if not 1 <= len(pieces) <= 3 or not all(p.isdigit() for p in pieces if p != ""):
        return None
    if any(p == "" for p in pieces):
        return None
    numbers = tuple(int(p) for p in pieces) + (0,) * (3 - len(pieces))
    if not prerelease:
        return (*numbers, _RELEASE_RANK, ())
    tags = tuple(_identifier_key(p) for p in prerelease.split("."))
    return (*numbers, _PRERELEASE_RANK, tags)


class VersionOp(Enum):
    LT = "<"
    LTE = "<="
    GT = ">"
    GTE = ">="
    EQ = "=="
    NE = "!="


_COMPARE: dict[VersionOp, Callable[[tuple, tuple], bool]] = {
    VersionOp.LT: lambda a, b: a < b,
    VersionOp.LTE: lambda a, b: a <= b,
    VersionOp.GT: lambda a, b: a > b,
    VersionOp.GTE: lambda a, b: a >= b,
    VersionOp.EQ: lambda a, b: a == b,
    VersionOp.NE: lambda a, b: a != b,
}


@dataclass(frozen=True, slots=True)
class SemVerCondition(Condition):
    """Compare `attribute` against `version` under semantic-version ordering."""

    attribute: str
    op: VersionOp
    version: str

    def matches(self, context: EvaluationContext) -> bool:
        actual = parse_semver(context.attribute(self.attribute))
        expected = parse_semver(self.version)
        if actual is None or expected is None:
            return False  # unparseable on either side is a no-match, never a crash
        return _COMPARE[self.op](actual, expected)

    def describe(self) -> str:
        return f"semver({self.attribute}) {self.op.value} {self.version}"


# Scheduled windows
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScheduleCondition(Condition):
    """Matches while `clock()` is inside [start, end). `end=None` means "from start onwards"."""

    clock: Callable[[], float]
    start: float
    end: float | None = None

    def matches(self, context: EvaluationContext) -> bool:
        now = self.clock()
        if now < self.start:
            return False
        return self.end is None or now < self.end

    def describe(self) -> str:
        tail = "onwards" if self.end is None else f"until t={self.end:g}"
        return f"schedule t>={self.start:g} {tail}"


# Demo
# -----------------------------------------------------------------------------


class FakeClock:
    """An explicit clock so a time-dependent rule is still a deterministic test."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def main() -> None:
    clock = FakeClock(now=100.0)
    store = FlagStore()
    client = FeatureFlagClient(StreamingSource(store))

    # --- 1. the bug this rule exists to kill ----------------------------------
    # String ordering puts "2.9.0" above "2.10.0", so the plain attribute rule lets in exactly the
    # wrong cohort. Assert the wrong answer first, so the right one below means something.
    naive = AttributeCondition("app_version", Operator.GREATER_THAN, ("2.9.0",))
    old_build = EvaluationContext("phone-old", {"app_version": "2.10.0"})
    assert naive.matches(old_build) is False, "string compare wrongly excludes 2.10.0"

    modern = SemVerCondition("app_version", VersionOp.GTE, "2.9.0")
    assert modern.matches(old_build) is True
    assert modern.matches(EvaluationContext("phone-older", {"app_version": "2.8.9"})) is False

    # --- 2. ordering details the spec cares about ------------------------------
    assert parse_semver("1.2.3") is not None
    assert parse_semver("1.2") == parse_semver("1.2.0"), "a missing patch means .0"
    assert parse_semver("v3.0.0+build.77") == parse_semver("3.0.0"), "build metadata is not ordering"
    assert parse_semver("nightly") is None
    assert parse_semver("1.2.3.4") is None

    prerelease = SemVerCondition("app_version", VersionOp.LT, "2.0.0")
    assert prerelease.matches(EvaluationContext("rc", {"app_version": "2.0.0-rc.1"})) is True
    assert prerelease.matches(EvaluationContext("ga", {"app_version": "2.0.0"})) is False
    ordered = SemVerCondition("app_version", VersionOp.GT, "2.0.0-alpha.2")
    assert ordered.matches(EvaluationContext("a", {"app_version": "2.0.0-alpha.10"})) is True, \
        "prerelease identifiers that are numeric compare numerically: alpha.10 > alpha.2"

    # --- 3. bad data never raises ----------------------------------------------
    for junk in ("", "unknown", "2..1", None, 210, ["2.10.0"]):
        ctx = EvaluationContext("junk", {"app_version": junk})
        assert modern.matches(ctx) is False, f"{junk!r} must be a quiet no-match"
    assert modern.matches(EvaluationContext("absent")) is False, "a missing attribute never matches"

    # --- 4. wired into a real flag through the untouched seam -------------------
    store.upsert(Flag.boolean(
        "offline-sync",
        fallthrough_variation=0,
        rules=(
            TargetingRule(
                "shipped-clients",
                conditions=(
                    SemVerCondition("app_version", VersionOp.GTE, "2.9.0"),
                    ScheduleCondition(clock, start=200.0, end=400.0),
                ),
                variation=1,
            ),
        ),
    ))
    new_phone = EvaluationContext("nina", {"app_version": "2.10.0"})
    stale_phone = EvaluationContext("otto", {"app_version": "2.8.0"})

    early = client.evaluate("offline-sync", new_phone)
    assert early.value is False and early.reason is Reason.FALLTHROUGH, early

    clock.now = 250.0  # the launch window opens
    store.upsert(store.snapshot()["offline-sync"])  # a no-op write, purely to drop the memo
    armed = client.evaluate("offline-sync", new_phone)
    assert armed.value is True and armed.reason is Reason.RULE_MATCH, armed
    assert armed.detail == (
        "shipped-clients: semver(app_version) >= 2.9.0 and schedule t>=200 until t=400"
    ), armed.detail
    assert client.variation("offline-sync", stale_phone) is False, "old build stays out in the window"

    clock.now = 500.0  # the window closes
    store.upsert(store.snapshot()["offline-sync"])
    closed = client.evaluate("offline-sync", new_phone)
    assert closed.value is False and closed.reason is Reason.FALLTHROUGH, closed

    # --- 5. the honest limit: the memo cache does not key on the clock ----------
    # Warm the cache inside a fresh window, advance past its end, and the client keeps serving the
    # cached answer because nothing invalidated it. The rule is correct; the cache is time-blind.
    clock.now = 250.0
    store.upsert(store.snapshot()["offline-sync"])
    inside = client.evaluate("offline-sync", new_phone)
    assert inside.value is True and inside.cached is False
    clock.now = 900.0
    stale = client.evaluate("offline-sync", new_phone)
    assert stale.value is True and stale.cached is True, "a memoised evaluation outlives its window"
    assert SemVerCondition("app_version", VersionOp.GTE, "2.9.0").matches(new_phone) is True
    # Any write to the flag republishes it and the stale entry is gone.
    store.upsert(store.snapshot()["offline-sync"])
    assert client.variation("offline-sync", new_phone) is False

    client.close()
    print("extension 1 ok")


if __name__ == "__main__":
    main()
