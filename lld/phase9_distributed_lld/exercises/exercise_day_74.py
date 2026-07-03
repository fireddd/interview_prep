"""
Machine Coding Exercise — Day 74: Feature Flag / A-B Experimentation System
Time limit: 90 minutes

Asked (in various forms) at: LinkedIn, Databricks, Uber, Atlassian, Optimizely.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the engine of a feature-flag / experimentation service (LaunchDarkly or
Optimizely without the network). A flag evaluates to a value for a given user
CONTEXT (user_id + attributes like country, plan). Flags are boolean or
MULTIVARIATE (weighted A/B/C variants). Evaluation walks an ordered list of
TARGETING RULES (first match wins) and falls back to a default. A percentage
ROLLOUT gates the default stage using STABLE bucketing. A kill-switch overrides
everything.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. Context: user_id + arbitrary attributes; evaluation is pure(flag, context).
2. Boolean and multivariate flags (weighted variants).
3. Ordered targeting rules with composable predicates (Equals / In / And / Or);
   first matching rule wins, else default.
4. Percentage rollout with DETERMINISTIC, STABLE bucketing:
   bucket = stable_hash(flag_key + user_id) % 100; in iff bucket < percent.
   Same user -> same bucket across calls/processes (use hashlib, not hash()).
   Raising the percent only moves the boundary => monotonic (in at 10% => in
   at 50%).
5. Kill-switch: a disabled flag returns its off_value regardless of rules.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic (stable hash, no RNG in
evaluation), no input(), no wall-clock reads.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add MUTUAL EXCLUSION between experiments: a shared traffic layer where each
experiment owns a disjoint bucket slice, so a user in experiment X is never in
experiment Y. Reuse the same stable bucketer keyed on a shared layer name.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (Bucketer / Predicate / Rule / Flag /
Evaluator) | extensibility & OCP (new predicate = new subclass) | correctness
& edge cases (stable bucketing, monotonicity, rule precedence, kill-switch,
missing attribute) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why hash with hashlib.sha256 instead of Python's builtin hash() for
    bucketing?
Q2. Why does "in iff bucket < rollout_percent" guarantee that a user who is in
    at 10% is still in at 50% (monotonicity)?
Q3. Why include the flag_key in the hash input rather than hashing user_id
    alone?
Q4. Which GoF patterns let you add a new rule condition (say Regex-matches)
    without editing the Evaluator?
Q5. For a multivariate flag, how do you keep each user's variant STABLE while
    still matching the configured weight distribution — without an RNG?

--- ANSWERS ---
A1. builtin hash() of a str is randomized per process via PYTHONHASHSEED, so
    buckets would change on every restart and across machines. sha256 is a
    fixed function: the same input always yields the same bucket, which is
    required for stable rollouts.
A2. The bucket is a fixed number for a given (flag, user); the only thing that
    changes with rollout is the threshold. Since 10 <= 50, every bucket < 10 is
    also < 50. The membership set only grows as the percent rises; nobody is
    ever dropped.
A3. Salting on flag_key buckets each user independently per experiment.
    Otherwise every 10% flag would target the exact same 10% of users
    (correlated exposure), ruining independent experiments.
A4. Strategy (Predicate is an interface; each condition is a subclass) plus
    Composite (And/Or hold child predicates). The Evaluator calls
    predicate.matches(ctx) and never grows an if-ladder — Open/Closed.
A5. Reuse the same stable 0..99 bucket and map it onto cumulative weight bands
    (control 0-49, A 50-79, B 80-99). Same bucket -> same band -> same variant;
    over many users the band widths reproduce the weights. No randomness.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Context:
    user_id: str
    attributes: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str) -> Any:
        # TODO(you): return user_id for "user_id", else attribute lookup
        raise NotImplementedError


class Bucketer:
    def __init__(self, seed: str = ""):
        # TODO(you): store seed
        raise NotImplementedError

    def bucket(self, salt: str, user_id: str) -> int:
        # TODO(you): stable hash of (seed, salt, user_id) -> 0..99
        raise NotImplementedError


class Predicate(ABC):
    @abstractmethod
    def matches(self, ctx: Context) -> bool: ...


class Equals(Predicate):
    def __init__(self, attr: str, value: Any):
        raise NotImplementedError

    def matches(self, ctx: Context) -> bool:
        raise NotImplementedError


class In(Predicate):
    def __init__(self, attr: str, values: list[Any]):
        raise NotImplementedError

    def matches(self, ctx: Context) -> bool:
        raise NotImplementedError


class And(Predicate):
    def __init__(self, *children: Predicate):
        raise NotImplementedError

    def matches(self, ctx: Context) -> bool:
        raise NotImplementedError


@dataclass
class Rule:
    predicate: Predicate
    value: Any


@dataclass
class Variant:
    value: Any
    weight: int


@dataclass
class Flag:
    key: str
    enabled: bool = True
    off_value: Any = False
    default_value: Any = True
    rules: list[Rule] = field(default_factory=list)
    rollout_percent: int = 100
    variants: list[Variant] = field(default_factory=list)


class Evaluator:
    def __init__(self, bucketer: Optional[Bucketer] = None):
        raise NotImplementedError

    def evaluate(self, flag: Flag, ctx: Context) -> Any:
        # TODO(you): kill-switch -> rules -> rollout gate -> variant/default
        raise NotImplementedError

    def is_in_rollout(self, flag: Flag, ctx: Context) -> bool:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _Ctx:
    def __init__(self, user_id: str, attributes: Optional[dict] = None):
        self.user_id = user_id
        self.attributes = attributes or {}

    def get(self, key: str) -> Any:
        if key == "user_id":
            return self.user_id
        return self.attributes.get(key)


class _Bucketer:
    def __init__(self, seed: str = ""):
        self._seed = seed

    def bucket(self, salt: str, user_id: str) -> int:
        raw = f"{self._seed}:{salt}:{user_id}".encode("utf-8")
        return int(hashlib.sha256(raw).hexdigest()[:8], 16) % 100


class _Pred(ABC):
    @abstractmethod
    def matches(self, ctx) -> bool: ...


class _True(_Pred):
    def matches(self, ctx) -> bool:
        return True


class _Equals(_Pred):
    def __init__(self, attr, value):
        self._attr, self._value = attr, value

    def matches(self, ctx) -> bool:
        return ctx.get(self._attr) == self._value


class _In(_Pred):
    def __init__(self, attr, values):
        self._attr, self._values = attr, set(values)

    def matches(self, ctx) -> bool:
        return ctx.get(self._attr) in self._values


class _And(_Pred):
    def __init__(self, *children):
        self._children = children

    def matches(self, ctx) -> bool:
        return all(c.matches(ctx) for c in self._children)


class _Or(_Pred):
    def __init__(self, *children):
        self._children = children

    def matches(self, ctx) -> bool:
        return any(c.matches(ctx) for c in self._children)


@dataclass
class _Rule:
    predicate: _Pred
    value: Any


@dataclass
class _Variant:
    value: Any
    weight: int


@dataclass
class _Flag:
    key: str
    enabled: bool = True
    off_value: Any = False
    default_value: Any = True
    rules: list = field(default_factory=list)
    rollout_percent: int = 100
    variants: list = field(default_factory=list)


class _Evaluator:
    def __init__(self, bucketer=None):
        self._bucketer = bucketer or _Bucketer()

    def evaluate(self, flag, ctx) -> Any:
        if not flag.enabled:
            return flag.off_value
        for rule in flag.rules:
            if rule.predicate.matches(ctx):
                return rule.value
        bucket = self._bucketer.bucket(flag.key, ctx.user_id)
        if bucket >= flag.rollout_percent:
            return flag.off_value
        if flag.variants:
            return self._pick_variant(flag, bucket)
        return flag.default_value

    def is_in_rollout(self, flag, ctx) -> bool:
        return self._bucketer.bucket(flag.key, ctx.user_id) < flag.rollout_percent

    def _pick_variant(self, flag, bucket) -> Any:
        total = sum(v.weight for v in flag.variants)
        if total <= 0:
            return flag.default_value
        scaled = bucket * total // 100
        cumulative = 0
        for variant in flag.variants:
            cumulative += variant.weight
            if scaled < cumulative:
                return variant.value
        return flag.variants[-1].value


class _ExclusionGroup:
    def __init__(self, key, bucketer):
        self._key = key
        self._bucketer = bucketer
        self._slices: dict[str, tuple[int, int]] = {}
        self._next = 0

    def add_experiment(self, name, width):
        if self._next + width > 100:
            raise ValueError("over-subscribed")
        self._slices[name] = (self._next, self._next + width)
        self._next += width

    def assigned_experiment(self, ctx):
        bucket = self._bucketer.bucket(self._key, ctx.user_id)
        for name, (lo, hi) in self._slices.items():
            if lo <= bucket < hi:
                return name
        return None


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    ev = _Evaluator(_Bucketer(seed="v1"))

    # targeting rules, first-match-wins
    checkout = _Flag(
        key="new_checkout",
        rules=[
            _Rule(_And(_In("country", ["IN", "US"]), _Equals("plan", "premium")), "new"),
            _Rule(_Equals("country", "DE"), "legacy_de"),
        ],
        rollout_percent=0,
        off_value="old",
        default_value="new",
    )
    assert ev.evaluate(checkout, _Ctx("u1", {"country": "IN", "plan": "premium"})) == "new"
    assert ev.evaluate(checkout, _Ctx("u2", {"country": "DE", "plan": "free"})) == "legacy_de"
    assert ev.evaluate(checkout, _Ctx("u3", {"country": "FR"})) == "old"
    # DE premium hits rule 2 (order matters)
    assert ev.evaluate(checkout, _Ctx("u4", {"country": "DE", "plan": "premium"})) == "legacy_de"

    # kill-switch
    killed = _Flag(key="beta", enabled=False, off_value="off",
                   rules=[_Rule(_True(), "on")])
    assert ev.evaluate(killed, _Ctx("u1")) == "off"

    # stable bucketing across calls
    f10 = _Flag(key="exp_a", rollout_percent=10, off_value="off", default_value="on")
    users = [_Ctx(f"user-{i}") for i in range(2000)]
    a = {u.user_id: ev.is_in_rollout(f10, u) for u in users}
    b = {u.user_id: ev.is_in_rollout(f10, u) for u in users}
    assert a == b

    # monotonicity: in at 10% => in at 50%
    f50 = _Flag(key="exp_a", rollout_percent=50, off_value="off", default_value="on")
    for u in users:
        if ev.is_in_rollout(f10, u):
            assert ev.is_in_rollout(f50, u)
    in10 = sum(1 for u in users if ev.is_in_rollout(f10, u))
    assert 150 <= in10 <= 250, in10

    # multivariate: stable + weighted distribution
    ab = _Flag(key="button", rollout_percent=100,
               variants=[_Variant("control", 50), _Variant("A", 30), _Variant("B", 20)])
    dist = {"control": 0, "A": 0, "B": 0}
    first = {}
    for u in users:
        v = ev.evaluate(ab, u)
        dist[v] += 1
        first[u.user_id] = v
    for u in users:
        assert ev.evaluate(ab, u) == first[u.user_id]
    assert 900 <= dist["control"] <= 1100, dist
    assert 500 <= dist["A"] <= 700, dist
    assert 300 <= dist["B"] <= 500, dist

    # missing attribute doesn't crash
    assert ev.evaluate(checkout, _Ctx("u-empty")) == "old"

    # EXTENSION: mutual exclusion
    grp = _ExclusionGroup("layer1", _Bucketer(seed="v1"))
    grp.add_experiment("x", 30)
    grp.add_experiment("y", 30)
    owners = [grp.assigned_experiment(u) for u in users]
    for u, owner in zip(users, owners):
        if owner == "x":
            assert grp.assigned_experiment(u) != "y"
    assert owners.count("x") + owners.count("y") + owners.count(None) == len(users)


if __name__ == "__main__":
    tests()
    print("All tests passed.")
