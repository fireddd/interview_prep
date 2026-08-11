"""
Feature Flag System — targeting rules, sticky percentage rollouts, prerequisites, local cache.

Central abstraction: `Evaluator.evaluate(flag, context) -> Evaluation`, a pure function of an
immutable `Flag` snapshot and an `EvaluationContext`. Individual targets beat rules, rules beat
the fallthrough, and every percentage decision comes from a consistent hash of the bucketing
attribute, so a user never flips between two evaluations of the same configuration.

Patterns: Strategy/Composite (Condition), Observer (FlagStore -> FlagSource -> client cache),
Snapshot swap for lock-free reads, and value objects everywhere so a cached result cannot rot.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from abc import ABC, abstractmethod
from collections import Counter, OrderedDict
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Callable, Mapping

# Errors
# -----------------------------------------------------------------------------


class FlagError(Exception):
    """Base for every failure raised by this module."""


class UnknownFlagError(FlagError):
    """A flag key that is not in the store. Evaluation returns the caller's default instead."""


class InvalidFlagError(FlagError):
    """A flag whose own definition does not hold together: bad variation index, bad weights."""


class PrerequisiteCycleError(FlagError):
    """Flag A requires B which requires A. Rejected at write time, not discovered at read time."""


# Evaluation context
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EvaluationContext:
    """Who we are evaluating for. `key` is the stable identity the rollout hashes on."""

    key: str
    attributes: Mapping[str, Any] = field(default_factory=dict)

    def attribute(self, name: str) -> Any:
        """`key` is addressable as an attribute so rules and rollouts share one accessor."""
        if name == "key":
            return self.key
        return self.attributes.get(name)

    @property
    def fingerprint(self) -> str:
        """Cache identity. Attributes are part of it: the same user with a different plan is a
        different evaluation, and caching on the user key alone is the classic staleness bug."""
        items = ",".join(f"{k}={self.attributes[k]!r}" for k in sorted(self.attributes))
        return f"{self.key}|{items}"


# Conditions — the targeting seam
# -----------------------------------------------------------------------------


class Operator(Enum):
    EQUALS = "eq"
    NOT_EQUALS = "ne"
    IN = "in"
    GREATER_THAN = "gt"
    LESS_THAN = "lt"
    CONTAINS = "contains"
    STARTS_WITH = "starts_with"
    MATCHES = "matches"  # regex, compiled per evaluation call


class Condition(ABC):
    """A predicate over a context. Must never raise on user data — bad data means no match."""

    @abstractmethod
    def matches(self, context: EvaluationContext) -> bool: ...

    @abstractmethod
    def describe(self) -> str: ...


@dataclass(frozen=True, slots=True)
class AttributeCondition(Condition):
    """The workhorse: one attribute, one operator, a set of values."""

    attribute: str
    operator: Operator
    values: tuple[Any, ...]

    def matches(self, context: EvaluationContext) -> bool:
        actual = context.attribute(self.attribute)
        if actual is None:
            return False  # a missing attribute never matches, and never raises
        try:
            return any(self._compare(actual, expected) for expected in self.values)
        except TypeError:
            # "version > 3" against a string version is a config error, not a crash.
            return False

    def _compare(self, actual: Any, expected: Any) -> bool:
        match self.operator:
            case Operator.EQUALS:
                return bool(actual == expected)
            case Operator.NOT_EQUALS:
                return bool(actual != expected)
            case Operator.IN:
                return actual in expected
            case Operator.GREATER_THAN:
                return bool(actual > expected)
            case Operator.LESS_THAN:
                return bool(actual < expected)
            case Operator.CONTAINS:
                return expected in actual
            case Operator.STARTS_WITH:
                return str(actual).startswith(str(expected))
            case Operator.MATCHES:
                return re.search(str(expected), str(actual)) is not None
        raise InvalidFlagError(f"unhandled operator {self.operator}")

    def describe(self) -> str:
        return f"{self.attribute} {self.operator.value} {list(self.values)}"


@dataclass(frozen=True, slots=True)
class AnyOf(Condition):
    """Composite: disjunction, because a rule's own condition list is a conjunction."""

    conditions: tuple[Condition, ...]

    def matches(self, context: EvaluationContext) -> bool:
        return any(c.matches(context) for c in self.conditions)

    def describe(self) -> str:
        return "(" + " or ".join(c.describe() for c in self.conditions) + ")"


@dataclass(frozen=True, slots=True)
class Not(Condition):
    """Negation, kept separate so `NOT_IN` does not need its own operator."""

    condition: Condition

    def matches(self, context: EvaluationContext) -> bool:
        return not self.condition.matches(context)

    def describe(self) -> str:
        return f"not {self.condition.describe()}"


# Percentage rollout — consistent hashing
# -----------------------------------------------------------------------------

BUCKET_SPACE = 100_000  # hundredths of a percent, so a 0.01% canary is expressible


def bucket_of(flag_key: str, salt: str, bucket_value: str) -> int:
    """Map (flag, salt, subject) onto [0, BUCKET_SPACE) deterministically.

    Three properties matter and all three come from hashing rather than from a counter.
    Stickiness: the same subject always lands in the same bucket, so a user does not flip on
    every page load. Independence: the flag key is in the hash, so a user unlucky in one
    experiment is not systematically unlucky in the next. Monotonicity: because the variation is
    chosen by cumulative weight ranges, growing the first variation from 10% to 20% only ever adds
    users to it — nobody is taken back out mid-ramp.
    """
    digest = hashlib.sha1(f"{flag_key}.{salt}.{bucket_value}".encode()).hexdigest()[:15]
    return int(digest, 16) * BUCKET_SPACE // (1 << 60)


@dataclass(frozen=True, slots=True)
class Rollout:
    """Weighted split over variation indices, bucketed on one attribute."""

    weights: tuple[int, ...]  # parallel to the flag's variations, summing to BUCKET_SPACE
    bucket_by: str = "key"

    def __post_init__(self) -> None:
        if sum(self.weights) != BUCKET_SPACE:
            raise InvalidFlagError(f"rollout weights must sum to {BUCKET_SPACE}, got {sum(self.weights)}")
        if any(w < 0 for w in self.weights):
            raise InvalidFlagError("rollout weights must not be negative")

    def variation_for(self, flag_key: str, salt: str, context: EvaluationContext) -> int:
        subject = context.attribute(self.bucket_by)
        if subject is None:
            return 0  # cannot bucket without the attribute: fall to the first variation
        bucket = bucket_of(flag_key, salt, str(subject))
        running = 0
        for index, weight in enumerate(self.weights):
            running += weight
            if bucket < running:
                return index
        return len(self.weights) - 1


# Flags
# -----------------------------------------------------------------------------


class FlagKind(Enum):
    BOOLEAN = "boolean"
    MULTIVARIATE = "multivariate"


@dataclass(frozen=True, slots=True)
class TargetingRule:
    """Conditions are a conjunction. A rule serves a fixed variation or its own rollout."""

    id: str
    conditions: tuple[Condition, ...]
    variation: int | None = None
    rollout: Rollout | None = None

    def __post_init__(self) -> None:
        if (self.variation is None) == (self.rollout is None):
            raise InvalidFlagError(f"rule {self.id}: set exactly one of variation or rollout")

    def matches(self, context: EvaluationContext) -> bool:
        return all(c.matches(context) for c in self.conditions)

    def describe(self) -> str:
        return " and ".join(c.describe() for c in self.conditions) or "always"


@dataclass(frozen=True, slots=True)
class Prerequisite:
    """This flag only serves its targeted value if `flag_key` evaluates to `variation`."""

    flag_key: str
    variation: int


@dataclass(frozen=True, slots=True)
class Flag:
    """An immutable flag definition. Updates replace the object; nothing mutates in place.

    The evaluation order is fixed and is the whole semantics of the system:
    off switch -> prerequisites -> individual targets -> rules -> fallthrough.
    """

    key: str
    variations: tuple[Any, ...]
    enabled: bool = True
    off_variation: int = 0
    fallthrough_variation: int | None = None
    fallthrough_rollout: Rollout | None = None
    rules: tuple[TargetingRule, ...] = ()
    targets: Mapping[int, frozenset[str]] = field(default_factory=dict)
    prerequisites: tuple[Prerequisite, ...] = ()
    salt: str = "default"
    version: int = 1

    def __post_init__(self) -> None:
        if len(self.variations) < 2:
            raise InvalidFlagError(f"{self.key}: a flag needs at least two variations")
        if (self.fallthrough_variation is None) == (self.fallthrough_rollout is None):
            raise InvalidFlagError(f"{self.key}: set exactly one fallthrough variation or rollout")
        indices = {self.off_variation, *(r.variation for r in self.rules if r.variation is not None)}
        if self.fallthrough_variation is not None:
            indices.add(self.fallthrough_variation)
        indices.update(self.targets)
        for index in indices:
            self._check_index(index)
        for rollout in (self.fallthrough_rollout, *(r.rollout for r in self.rules)):
            if rollout is not None and len(rollout.weights) != len(self.variations):
                raise InvalidFlagError(f"{self.key}: rollout must weight every variation")

    def _check_index(self, index: int) -> None:
        if not 0 <= index < len(self.variations):
            raise InvalidFlagError(f"{self.key}: variation index {index} out of range")

    @property
    def kind(self) -> FlagKind:
        boolean = set(self.variations) <= {True, False} and len(self.variations) == 2
        return FlagKind.BOOLEAN if boolean else FlagKind.MULTIVARIATE

    def value_of(self, index: int) -> Any:
        self._check_index(index)
        return self.variations[index]

    @staticmethod
    def boolean(key: str, **kwargs: Any) -> Flag:
        """The common case, spelled once: variation 0 is off, variation 1 is on."""
        kwargs.setdefault("fallthrough_variation", 1)
        return Flag(key=key, variations=(False, True), **kwargs)


# Evaluation results
# -----------------------------------------------------------------------------


class Reason(Enum):
    """Why the value is what it is. Returned to the caller, logged, and shown in the UI."""

    FLAG_OFF = "flag_off"
    PREREQUISITE_FAILED = "prerequisite_failed"
    TARGET_MATCH = "target_match"
    RULE_MATCH = "rule_match"
    FALLTHROUGH = "fallthrough"
    FLAG_NOT_FOUND = "flag_not_found"


@dataclass(frozen=True, slots=True)
class Evaluation:
    """The verdict. `value` is what the caller branches on; the rest is why."""

    flag_key: str
    value: Any
    variation: int | None
    reason: Reason
    flag_version: int
    detail: str = ""
    cached: bool = False

    def __str__(self) -> str:
        suffix = f" ({self.detail})" if self.detail else ""
        return f"{self.flag_key}={self.value!r} [{self.reason.value}{suffix}] v{self.flag_version}"


# The evaluator — a pure function of a snapshot
# -----------------------------------------------------------------------------


class Evaluator:
    """Evaluates one flag against one context, resolving prerequisites within a snapshot.

    Stateless and lock-free by construction: it is handed an immutable mapping of flags and never
    touches the store. That is what lets the client evaluate without holding any lock.
    """

    MAX_DEPTH = 10

    def evaluate(
        self,
        flag_key: str,
        flags: Mapping[str, Flag],
        context: EvaluationContext,
        default: Any = None,
        _depth: int = 0,
    ) -> Evaluation:
        flag = flags.get(flag_key)
        if flag is None:
            return Evaluation(flag_key, default, None, Reason.FLAG_NOT_FOUND, 0, "unknown flag")
        if _depth > self.MAX_DEPTH:
            raise PrerequisiteCycleError(f"prerequisite depth exceeded at {flag_key!r}")

        # 1. the kill switch, which is the only thing an on-call engineer should have to reach for
        if not flag.enabled:
            return self._served(flag, flag.off_variation, Reason.FLAG_OFF, "flag disabled")

        # 2. prerequisites: a dependent flag cannot be on while its dependency is not
        for prerequisite in flag.prerequisites:
            upstream = self.evaluate(prerequisite.flag_key, flags, context, _depth=_depth + 1)
            if upstream.variation != prerequisite.variation:
                return self._served(
                    flag, flag.off_variation, Reason.PREREQUISITE_FAILED,
                    f"{prerequisite.flag_key} served {upstream.value!r}",
                )

        # 3. individual targets: the escape hatch for a named user, ahead of every rule
        for variation, keys in flag.targets.items():
            if context.key in keys:
                return self._served(flag, variation, Reason.TARGET_MATCH, f"{context.key} targeted")

        # 4. rules, in definition order — first match wins, so order is meaningful config
        for rule in flag.rules:
            if rule.matches(context):
                variation = (
                    rule.variation
                    if rule.variation is not None
                    else rule.rollout.variation_for(flag.key, flag.salt, context)  # type: ignore[union-attr]
                )
                return self._served(flag, variation, Reason.RULE_MATCH, f"{rule.id}: {rule.describe()}")

        # 5. fallthrough: everyone else, usually the percentage ramp
        if flag.fallthrough_variation is not None:
            return self._served(flag, flag.fallthrough_variation, Reason.FALLTHROUGH, "default rule")
        variation = flag.fallthrough_rollout.variation_for(flag.key, flag.salt, context)  # type: ignore[union-attr]
        bucket = bucket_of(flag.key, flag.salt, str(context.attribute(flag.fallthrough_rollout.bucket_by)))  # type: ignore[union-attr]
        return self._served(flag, variation, Reason.FALLTHROUGH, f"rollout bucket {bucket}")

    @staticmethod
    def _served(flag: Flag, variation: int, reason: Reason, detail: str) -> Evaluation:
        return Evaluation(flag.key, flag.value_of(variation), variation, reason, flag.version, detail)


# The store and the update stream
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FlagUpdate:
    """One change on the stream. `flag is None` means the flag was deleted."""

    key: str
    flag: Flag | None
    version: int


Listener = Callable[[FlagUpdate], None]


class FlagStore:
    """Source of truth. Holds an immutable snapshot and fans changes out to listeners.

    Writes are rare and reads are not; both go through one lock, but readers only hold it long
    enough to copy a reference to the current snapshot dict, which is never mutated in place.
    """

    def __init__(self) -> None:
        self._flags: dict[str, Flag] = {}
        self._listeners: list[Listener] = []
        self._lock = threading.RLock()
        self._version = 0

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def snapshot(self) -> Mapping[str, Flag]:
        with self._lock:
            return dict(self._flags)

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def upsert(self, flag: Flag) -> Flag:
        """Write a flag, stamping it with the next version, and publish the change.

        Cycles are rejected here rather than at evaluation: a bad write should fail for the person
        who made it, not for every request afterwards.
        """
        with self._lock:
            candidate = {**self._flags, flag.key: flag}
            self._assert_acyclic(candidate, flag.key)
            self._version += 1
            stored = replace(flag, version=self._version)
            self._flags[flag.key] = stored
            self._publish(FlagUpdate(stored.key, stored, self._version))
            return stored

    def delete(self, key: str) -> None:
        with self._lock:
            if self._flags.pop(key, None) is None:
                raise UnknownFlagError(key)
            self._version += 1
            self._publish(FlagUpdate(key, None, self._version))

    def _publish(self, update: FlagUpdate) -> None:
        # Listeners are called under the lock so subscribers cannot observe updates out of order.
        # The contract is therefore that a listener must be fast and must not call back into the
        # store; a slow subscriber blocks writers, which is the trade named in the README.
        for listener in list(self._listeners):
            listener(update)

    @staticmethod
    def _assert_acyclic(flags: Mapping[str, Flag], start: str) -> None:
        seen: set[str] = set()

        def walk(key: str, path: tuple[str, ...]) -> None:
            if key in path:
                raise PrerequisiteCycleError(" -> ".join((*path, key)))
            if key in seen:
                return
            seen.add(key)
            flag = flags.get(key)
            for prerequisite in flag.prerequisites if flag else ():
                walk(prerequisite.flag_key, (*path, key))

        walk(start, ())


class FlagSource(ABC):
    """How a client learns about changes. The seam between push and pull delivery."""

    @abstractmethod
    def start(self, on_update: Listener) -> Mapping[str, Flag]:
        """Return the initial snapshot and begin delivering updates."""

    @abstractmethod
    def stop(self) -> None: ...


class StreamingSource(FlagSource):
    """Push delivery: the store calls the client synchronously on every write.

    In production this is a server-sent-events connection; in process it is a direct callback,
    which keeps the demo deterministic and models the same ordering guarantee.
    """

    def __init__(self, store: FlagStore) -> None:
        self._store = store
        self._unsubscribe: Callable[[], None] | None = None

    def start(self, on_update: Listener) -> Mapping[str, Flag]:
        self._unsubscribe = self._store.subscribe(on_update)
        return self._store.snapshot()

    def stop(self) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None


class PollingSource(FlagSource):
    """Pull delivery: nothing arrives until `poll` runs, which is the staleness window.

    Driven explicitly here rather than by a background timer, so the demo can show a client
    serving a stale value and then catching up, with no sleeping and no flakiness.
    """

    def __init__(self, store: FlagStore) -> None:
        self._store = store
        self._on_update: Listener | None = None
        self._seen = 0

    def start(self, on_update: Listener) -> Mapping[str, Flag]:
        self._on_update = on_update
        self._seen = self._store.version
        return self._store.snapshot()

    def poll(self) -> int:
        """Emit one update per changed flag. Returns how many were delivered."""
        if self._on_update is None:
            return 0
        current = self._store.version
        if current == self._seen:
            return 0
        snapshot = self._store.snapshot()
        delivered = [f for f in snapshot.values() if f.version > self._seen]
        for flag in sorted(delivered, key=lambda f: f.version):
            self._on_update(FlagUpdate(flag.key, flag, flag.version))
        self._seen = current
        return len(delivered)

    def stop(self) -> None:
        self._on_update = None


# The client — local snapshot plus a memoising evaluation cache
# -----------------------------------------------------------------------------


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    invalidations: int = 0
    evictions: int = 0


class FeatureFlagClient:
    """What application code holds. Evaluates locally; never blocks on the network.

    Two layers of state. The flag snapshot is swapped wholesale on every update, so a reader
    either sees the old definition or the new one and never a half-applied edit. On top of it sits
    a bounded memo cache of `Evaluation` objects keyed by (flag, context fingerprint), because the
    same flag is evaluated for the same user many times in one request. The cache is invalidated
    for the changed flag *and everything that depends on it through prerequisites* — the
    invalidation nobody remembers until a dependent flag serves a stale value.
    """

    def __init__(self, source: FlagSource, max_cache_entries: int = 10_000) -> None:
        self._source = source
        self._evaluator = Evaluator()
        self._max_entries = max_cache_entries
        self._lock = threading.RLock()
        self._cache: OrderedDict[tuple[str, str], Evaluation] = OrderedDict()
        self.stats = CacheStats()
        self._flags: Mapping[str, Flag] = {}
        self._dependents: dict[str, frozenset[str]] = {}
        self._install(source.start(self._on_update))

    # --- snapshot maintenance ---------------------------------------------
    def _install(self, flags: Mapping[str, Flag]) -> None:
        with self._lock:
            self._flags = flags
            self._dependents = self._reverse_dependencies(flags)

    @staticmethod
    def _reverse_dependencies(flags: Mapping[str, Flag]) -> dict[str, frozenset[str]]:
        direct: dict[str, set[str]] = {key: set() for key in flags}
        for flag in flags.values():
            for prerequisite in flag.prerequisites:
                direct.setdefault(prerequisite.flag_key, set()).add(flag.key)
        closure: dict[str, frozenset[str]] = {}
        for key in direct:
            seen: set[str] = set()
            stack = list(direct[key])
            while stack:
                current = stack.pop()
                if current in seen:
                    continue
                seen.add(current)
                stack.extend(direct.get(current, ()))
            closure[key] = frozenset(seen)
        return closure

    def _on_update(self, update: FlagUpdate) -> None:
        """Swap the snapshot and invalidate, atomically from a reader's point of view."""
        with self._lock:
            flags = dict(self._flags)
            if update.flag is None:
                flags.pop(update.key, None)
            else:
                flags[update.key] = update.flag
            stale = {update.key, *self._dependents.get(update.key, frozenset())}
            self._flags = flags
            self._dependents = self._reverse_dependencies(flags)
            dropped = [k for k in self._cache if k[0] in stale]
            for key in dropped:
                del self._cache[key]
            self.stats.invalidations += len(dropped)

    # --- evaluation --------------------------------------------------------
    def evaluate(self, flag_key: str, context: EvaluationContext, default: Any = None) -> Evaluation:
        cache_key = (flag_key, context.fingerprint)
        with self._lock:
            hit = self._cache.get(cache_key)
            flags = self._flags
        if hit is not None:
            self.stats.hits += 1
            return replace(hit, cached=True)
        self.stats.misses += 1
        # Evaluated outside the lock: `flags` is an immutable snapshot, so a concurrent update
        # cannot change the answer half way through.
        result = self._evaluator.evaluate(flag_key, flags, context, default)
        if result.reason is not Reason.FLAG_NOT_FOUND:
            self._remember(cache_key, result)
        return result

    def _remember(self, cache_key: tuple[str, str], result: Evaluation) -> None:
        with self._lock:
            self._cache[cache_key] = result
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self._max_entries:
                self._cache.popitem(last=False)  # LRU: the cache is a cache, not a leak
                self.stats.evictions += 1

    def variation(self, flag_key: str, context: EvaluationContext, default: Any = None) -> Any:
        """The one-liner application code actually calls."""
        return self.evaluate(flag_key, context, default).value

    def is_enabled(self, flag_key: str, context: EvaluationContext) -> bool:
        return bool(self.variation(flag_key, context, default=False))

    def all_evaluations(self, context: EvaluationContext) -> dict[str, Evaluation]:
        """Bootstrap payload for a browser or mobile client: every flag, evaluated once."""
        with self._lock:
            keys = list(self._flags)
        return {key: self.evaluate(key, context) for key in keys}

    @property
    def cached_entries(self) -> int:
        with self._lock:
            return len(self._cache)

    def close(self) -> None:
        self._source.stop()


# Demo
# -----------------------------------------------------------------------------


def _users(count: int, prefix: str = "user") -> list[EvaluationContext]:
    return [EvaluationContext(f"{prefix}-{i}") for i in range(count)]


def demo() -> None:
    store = FlagStore()
    # A deliberately small cache, so the demo can show the LRU bound doing its job.
    client = FeatureFlagClient(StreamingSource(store), max_cache_entries=512)
    anna = EvaluationContext("anna", {"country": "DE", "plan": "enterprise", "email": "a@corp.de"})
    bob = EvaluationContext("bob", {"country": "US", "plan": "free", "email": "bob@gmail.com"})

    # --- 1. a boolean flag, off ------------------------------------------------
    store.upsert(Flag.boolean("dark-mode", enabled=False))
    off = client.evaluate("dark-mode", anna)
    assert off.value is False and off.reason is Reason.FLAG_OFF
    print(f"kill switch: {off}")

    # --- 2. turn it on: everyone falls through --------------------------------
    store.upsert(Flag.boolean("dark-mode", enabled=True))
    on = client.evaluate("dark-mode", anna)
    assert on.value is True and on.reason is Reason.FALLTHROUGH
    print(f"enabled:     {on}")

    # --- 3. targeting rules over attributes -----------------------------------
    store.upsert(Flag.boolean(
        "eu-pricing",
        fallthrough_variation=0,
        rules=(
            TargetingRule(
                "eu-enterprise",
                conditions=(
                    AttributeCondition("country", Operator.IN, (("DE", "FR", "NL"),)),
                    AttributeCondition("plan", Operator.EQUALS, ("enterprise",)),
                ),
                variation=1,
            ),
        ),
    ))
    assert client.is_enabled("eu-pricing", anna) and not client.is_enabled("eu-pricing", bob)
    print(f"targeting:   anna {client.evaluate('eu-pricing', anna)}")
    print(f"             bob  {client.evaluate('eu-pricing', bob)}")

    # --- 4. individual targets outrank every rule ------------------------------
    store.upsert(Flag.boolean(
        "eu-pricing", fallthrough_variation=0,
        targets={1: frozenset({"bob"})},
        rules=(TargetingRule("nobody", (AttributeCondition("plan", Operator.EQUALS, ("none",)),), variation=1),),
    ))
    targeted = client.evaluate("eu-pricing", bob)
    assert targeted.value is True and targeted.reason is Reason.TARGET_MATCH
    print(f"individual:  {targeted}")

    # --- 5. a multivariate flag on a percentage rollout ------------------------
    store.upsert(Flag(
        key="checkout-layout",
        variations=("control", "compact", "wizard"),
        fallthrough_rollout=Rollout(weights=(50_000, 30_000, 20_000)),
        salt="exp-2026-03",
    ))
    population = _users(10_000)
    counts: Counter[str] = Counter(
        client.variation("checkout-layout", user) for user in population
    )
    share = {k: round(100 * v / len(population), 1) for k, v in sorted(counts.items())}
    assert abs(share["control"] - 50) < 2 and abs(share["wizard"] - 20) < 2, share
    print(f"rollout:     50/30/20 requested, {share} observed over {len(population)} users")

    # --- 6. stickiness: the same user, evaluated again, never flips ------------
    sample = population[7]
    first = client.variation("checkout-layout", sample)
    assert all(client.variation("checkout-layout", sample) == first for _ in range(50))
    print(f"sticky:      {sample.key} served {first!r} on 50 consecutive evaluations")

    # --- 7. ramping the rollout only ever adds users --------------------------
    canary = Flag(key="new-search", variations=(False, True),
                  fallthrough_rollout=Rollout(weights=(90_000, 10_000)), salt="s1")
    store.upsert(canary)
    at_ten = {u.key for u in population if client.variation("new-search", u)}
    store.upsert(replace(canary, fallthrough_rollout=Rollout(weights=(80_000, 20_000))))
    at_twenty = {u.key for u in population if client.variation("new-search", u)}
    assert at_ten < at_twenty, "a ramp must never evict a user it already let in"
    print(f"ramp 10->20%: {len(at_ten)} users in, then {len(at_twenty)}; "
          f"{len(at_ten - at_twenty)} evicted")

    # --- 8. prerequisites ------------------------------------------------------
    store.upsert(Flag.boolean("payments-v2", enabled=True))
    store.upsert(Flag.boolean("instant-refunds", prerequisites=(Prerequisite("payments-v2", 1),)))
    assert client.is_enabled("instant-refunds", anna)
    store.upsert(Flag.boolean("payments-v2", enabled=False))
    blocked = client.evaluate("instant-refunds", anna)
    assert blocked.value is False and blocked.reason is Reason.PREREQUISITE_FAILED
    print(f"prereq:      {blocked}")

    # --- 9. invalidation reaches dependents, not just the changed flag --------
    before = client.stats.invalidations
    store.upsert(Flag.boolean("payments-v2", enabled=True))
    assert client.is_enabled("instant-refunds", anna), "dependent must not serve a stale value"
    print(f"invalidated: {client.stats.invalidations - before} cached entries when the "
          f"prerequisite flipped")

    # --- 10. cycles are rejected at write time --------------------------------
    try:
        store.upsert(Flag.boolean("payments-v2", prerequisites=(Prerequisite("instant-refunds", 1),)))
        raise AssertionError("a prerequisite cycle should have been refused")
    except PrerequisiteCycleError as exc:
        print(f"cycle:       refused {exc}")

    # --- 11. the cache: same answer, no re-evaluation -------------------------
    hits_before = client.stats.hits
    repeat = [client.evaluate("checkout-layout", anna) for _ in range(3)]
    assert repeat[1].cached and repeat[2].cached and not repeat[0].cached
    assert client.stats.hits - hits_before == 2
    print(f"cache:       {client.cached_entries}/512 entries, {client.stats.hits} hits, "
          f"{client.stats.misses} misses, {client.stats.evictions} evictions — the 10k-user "
          f"sweep above thrashes a small cache, which is what a bound is for")

    # --- 12. unknown flags fall back to the caller's default ------------------
    missing = client.evaluate("not-a-flag", anna, default="safe")
    assert missing.value == "safe" and missing.reason is Reason.FLAG_NOT_FOUND
    print(f"unknown:     {missing}")

    # --- 13. polling lags; streaming does not ---------------------------------
    poller = PollingSource(store)
    lagging = FeatureFlagClient(poller)
    store.upsert(Flag.boolean("dark-mode", enabled=False))
    assert lagging.is_enabled("dark-mode", anna), "the polling client has not caught up yet"
    assert not client.is_enabled("dark-mode", anna), "the streaming client saw it immediately"
    delivered = poller.poll()
    assert not lagging.is_enabled("dark-mode", anna) and delivered >= 1
    print(f"delivery:    streaming client updated instantly; polling client served a stale "
          f"value until poll() delivered {delivered} change(s)")

    # --- 14. evaluating while the flag is being rewritten ---------------------
    # No other writer touches the store here, so version V0+n carries variation n % 2 by
    # construction. Any (version, value) pair that violates that is a torn read.
    banner = Flag(key="banner", variations=("blue", "green"), fallthrough_variation=0)
    base_version = store.upsert(banner).version
    observed: list[tuple[int, Any]] = []
    collect = threading.Lock()

    rewriting = threading.Event()

    def read_repeatedly(worker: int) -> None:
        seen: list[tuple[int, Any]] = []
        index = 0
        while not rewriting.is_set() or index < 50:
            evaluation = client.evaluate("banner", EvaluationContext(f"reader-{worker}-{index}"))
            seen.append((evaluation.flag_version, evaluation.value))
            index += 1
        with collect:
            observed.extend(seen)

    def flip_repeatedly() -> None:
        for i in range(1, 21):
            store.upsert(replace(banner, fallthrough_variation=i % 2))
            time.sleep(0.002)  # 40ms in total, purely so the reads span several versions
        rewriting.set()

    readers = [threading.Thread(target=read_repeatedly, args=(w,)) for w in range(6)]
    writer = threading.Thread(target=flip_repeatedly)
    for thread in (*readers, writer):
        thread.start()
    for thread in (*readers, writer):
        thread.join()
    pairs = set(observed)
    assert all(value == banner.variations[(v - base_version) % 2] for v, value in pairs), pairs
    print(f"concurrency: {len(observed)} reads spanning {len({v for v, _ in pairs})} live "
          f"rewrites, every (version, value) pair self-consistent")

    client.close()
    lagging.close()
    print("all feature flag invariants hold")


if __name__ == "__main__":
    demo()
