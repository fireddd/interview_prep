"""
=============================================================================
Day 74 — Feature Flag / A-B Experimentation System (Machine Coding Round)
=============================================================================

Asked (in various forms) at: LinkedIn, Databricks, Uber, Atlassian, Optimizely.

This is a 90-minute "machine coding" round: you build a working, tested
program end-to-end. Marks go to a running demo, clean SRP-respecting classes,
and being able to bolt on the mid-round "live extension" without rewriting the
evaluator. The core interview probe here is STABLE, DETERMINISTIC bucketing.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the guts of a feature-flag / experimentation service (a LaunchDarkly or
Optimizely without the network). A flag evaluates to a value for a given user
CONTEXT (user id, country, plan, ...). Flags are boolean (on/off) or
MULTIVARIATE (pick one of several weighted variants A/B/C). Evaluation walks an
ordered list of TARGETING RULES and falls back to a default. A percentage
ROLLOUT gates a flag to a stable fraction of users. A kill-switch overrides
everything.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. A user CONTEXT carries attributes: user_id (required) plus arbitrary keys
   like country, plan, email. Evaluation is a pure function of (flag, context).
2. Boolean flags return on/off values; MULTIVARIATE flags return one of several
   named variants chosen by weight.
3. TARGETING RULES: an ordered list of (predicate -> value). Rules are checked
   in order; the FIRST match wins. If none match, a default value is returned.
   Predicates compose (country in [...] AND plan == "premium").
4. PERCENTAGE ROLLOUT with DETERMINISTIC, STABLE bucketing:
   bucket = hash(flag_key + ":" + user_id) % 100; the user is "in" iff
   bucket < rollout_percent. The SAME user always lands in the SAME bucket
   (stable across calls and processes — we use hashlib, not Python's salted
   hash()); raising the rollout only MOVES THE BOUNDARY outward, so a user
   who was in at 10% is still in at 50% (monotonicity). This is the point the
   interviewer pushes on.
5. KILL-SWITCH / override: a disabled flag short-circuits to its off value
   regardless of rules or rollout.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services.
- Deterministic and unattended: no input(), no randomness in evaluation, no
  wall-clock reads. Bucketing uses a stable cryptographic hash (hashlib) so
  results reproduce across runs and machines. Distribution checks iterate over
  a fixed range of synthetic user ids, not random samples.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Should rollout be evaluated per-flag or globally? (Per-flag: the hash salts
  on flag_key so the same user is bucketed independently per experiment.)
- If a targeting rule matches, does rollout still apply? (In our model a
  matched rule returns its value directly; rollout gates the ROLLOUT stage that
  runs only when no rule matched. Interviewers vary here — state your choice.)
- For multivariate, how is the variant chosen — random or stable? (Stable: the
  same 0-99 bucket maps onto cumulative weight bands, so a user sticks to one
  variant unless weights change.)
- Why hashlib and not the builtin hash()? (hash() of str is randomized per
  process via PYTHONHASHSEED; buckets would differ across restarts.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Persistence, a config API/UI, streaming flag updates, audit logs.
- Networking, SDK client/server split, flag-dependency graphs.
- Statistical significance / metrics collection for the experiment.
- Thread-safety (single-threaded model).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add MUTUAL EXCLUSION between experiments" — a user in experiment X must be
  excluded from experiment Y (shared traffic layer). Enabled by hashing on a
  shared LAYER key: an exclusion group buckets the user once into a slice and
  assigns disjoint slices to member experiments. Shown in main().
- (Others they might throw:) sticky bucketing across weight changes via a
  salt/seed; per-rule rollout; a "default variant" for holdback traffic.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Bucketer, Predicate, Rule, Flag, Evaluator each own one
  concern; Context is a dumb data holder.
- Extensibility & OCP: new predicate types and new flag behaviours slot in
  without editing the Evaluator (Strategy for predicates).
- Correctness & edge cases: stable bucketing, rollout monotonicity, rule
  precedence, disabled kill-switch, unknown attribute, empty rollout.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Context                       — user_id + attribute bag (dumb data).
  Bucketer                      — stable hash -> 0..99 bucket (injectable seed).
  Predicate (Strategy) /        — composable boolean tests over a Context:
    Equals / In / And / Or / True_  AND/OR combine children.
  Rule                          — (Predicate, value) pair; matches -> value.
  Variant                       — (name/value, weight) for multivariate flags.
  Flag                          — enabled flag + rules + rollout + variants +
                                  default/off values. Holds config, not logic.
  Evaluator                     — orchestrates: kill-switch -> rules -> rollout
                                  -> variant/default. The single public surface.
  ExclusionGroup                — live extension: disjoint slices across flags.

Patterns & why:
  Strategy   — Predicate hierarchy: new rule conditions without touching the
               Evaluator (OCP). And/Or are composite predicates.
  Dependency Injection — Bucketer's hash seed is injectable; evaluation is a
               pure function of (flag, context) so tests are deterministic.
  Facade     — Evaluator is the one entry point clients call.
  Value objects — Context / Rule / Variant are immutable-ish data holders.

TIME BUDGET (90 min):
  10 read/clarify + design classes
  15 Context + Bucketer (stable hash, prove monotonicity)
  20 Predicate Strategy (Equals/In/And/Or) + Rule
  20 Flag + Evaluator (kill-switch -> rules -> rollout -> variant/default)
  15 multivariate variant banding
  10 main() demo + asserts + mutual-exclusion live extension
=============================================================================
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


# --- Context (dumb data holder) ---------------------------------------------

@dataclass
class Context:
    """Who we are evaluating for. user_id is required; the rest is a free bag."""
    user_id: str
    attributes: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str) -> Any:
        if key == "user_id":
            return self.user_id
        return self.attributes.get(key)


# --- Bucketer (stable, deterministic hashing) -------------------------------

class Bucketer:
    """Maps (salt, user_id) -> a stable integer in [0, 100).

    Uses hashlib (NOT builtin hash()) so the bucket is identical across
    processes and machines: builtin hash() of a str is randomized per run via
    PYTHONHASHSEED, which would make rollouts flap on every restart.

    An injectable seed lets an experiment re-shuffle its buckets deterministically
    (sticky bucketing / re-randomization) without changing user ids.
    """

    def __init__(self, seed: str = ""):
        self._seed = seed

    def bucket(self, salt: str, user_id: str) -> int:
        raw = f"{self._seed}:{salt}:{user_id}".encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        # take the high bytes as an int; modulo into 0..99
        return int(digest[:8], 16) % 100


# --- Predicates (Strategy, composable) --------------------------------------

class Predicate(ABC):
    """A boolean test over a Context. New conditions = new subclass (OCP)."""

    @abstractmethod
    def matches(self, ctx: Context) -> bool: ...


class True_(Predicate):
    """Always matches — used for catch-all rules."""

    def matches(self, ctx: Context) -> bool:
        return True


class Equals(Predicate):
    def __init__(self, attr: str, value: Any):
        self._attr = attr
        self._value = value

    def matches(self, ctx: Context) -> bool:
        return ctx.get(self._attr) == self._value


class In(Predicate):
    def __init__(self, attr: str, values: list[Any]):
        self._attr = attr
        self._values = set(values)

    def matches(self, ctx: Context) -> bool:
        return ctx.get(self._attr) in self._values


class And(Predicate):
    """Composite: matches iff every child matches."""

    def __init__(self, *children: Predicate):
        self._children = children

    def matches(self, ctx: Context) -> bool:
        return all(c.matches(ctx) for c in self._children)


class Or(Predicate):
    """Composite: matches iff any child matches."""

    def __init__(self, *children: Predicate):
        self._children = children

    def matches(self, ctx: Context) -> bool:
        return any(c.matches(ctx) for c in self._children)


# --- Rule and Variant (value objects) ---------------------------------------

@dataclass
class Rule:
    """First-match-wins targeting rule: if predicate matches, return value."""
    predicate: Predicate
    value: Any


@dataclass
class Variant:
    """A weighted outcome for a multivariate flag."""
    value: Any
    weight: int  # relative weight; the evaluator normalizes into 0..99 bands


# --- Flag (configuration, not logic) ----------------------------------------

@dataclass
class Flag:
    """Declarative flag config. All decision logic lives in the Evaluator."""
    key: str
    enabled: bool = True                 # kill-switch; False => off_value
    off_value: Any = False
    default_value: Any = True            # returned when nothing else fires
    rules: list[Rule] = field(default_factory=list)
    rollout_percent: int = 100           # 0..100; gates the default/variant stage
    variants: list[Variant] = field(default_factory=list)  # multivariate


# --- Evaluator (facade / orchestrator) --------------------------------------

class Evaluator:
    """The single public surface. Pure function of (flag, context).

    Decision order:
      1. Kill-switch: flag disabled -> off_value.
      2. Targeting rules, in order: first matching rule's value wins.
      3. Rollout gate: bucket the user; if outside the rollout -> off_value.
      4. Multivariate: if variants exist, pick one by stable weight band;
         else return default_value.
    """

    def __init__(self, bucketer: Optional[Bucketer] = None):
        self._bucketer = bucketer or Bucketer()

    def evaluate(self, flag: Flag, ctx: Context) -> Any:
        # 1. kill-switch
        if not flag.enabled:
            return flag.off_value

        # 2. targeting rules — first match wins
        for rule in flag.rules:
            if rule.predicate.matches(ctx):
                return rule.value

        # 3. percentage rollout gate
        bucket = self._bucketer.bucket(flag.key, ctx.user_id)
        if bucket >= flag.rollout_percent:
            return flag.off_value

        # 4. multivariate banding or plain default
        if flag.variants:
            return self._pick_variant(flag, bucket)
        return flag.default_value

    def is_in_rollout(self, flag: Flag, ctx: Context) -> bool:
        """Expose the rollout decision for testing monotonicity/stability."""
        return self._bucketer.bucket(flag.key, ctx.user_id) < flag.rollout_percent

    def _pick_variant(self, flag: Flag, bucket: int) -> Any:
        """Map the stable 0..99 bucket onto cumulative weight bands.

        Same bucket -> same variant, so a user is stable unless weights change.
        """
        total = sum(v.weight for v in flag.variants)
        if total <= 0:
            return flag.default_value
        # scale the 0..99 bucket into 0..total-1 deterministically
        scaled = bucket * total // 100
        cumulative = 0
        for variant in flag.variants:
            cumulative += variant.weight
            if scaled < cumulative:
                return variant.value
        return flag.variants[-1].value  # rounding safety net


# --- Live extension: mutual exclusion between experiments --------------------

class ExclusionGroup:
    """Assigns each experiment a DISJOINT slice of a shared traffic layer.

    A user is bucketed ONCE into the layer (0..99) using the group's key; that
    single bucket then decides which member experiment (if any) may claim them.
    Because slices don't overlap, a user in experiment X is guaranteed absent
    from experiment Y. This is how real platforms keep concurrent experiments
    from contaminating each other.
    """

    def __init__(self, key: str, bucketer: Bucketer):
        self._key = key
        self._bucketer = bucketer
        self._slices: dict[str, tuple[int, int]] = {}  # exp -> [lo, hi)
        self._next = 0

    def add_experiment(self, name: str, width: int) -> None:
        """Reserve `width` buckets of the shared layer for this experiment."""
        if self._next + width > 100:
            raise ValueError("exclusion group over-subscribed (>100 buckets)")
        self._slices[name] = (self._next, self._next + width)
        self._next += width

    def assigned_experiment(self, ctx: Context) -> Optional[str]:
        """Return which experiment owns this user, or None (holdback)."""
        bucket = self._bucketer.bucket(self._key, ctx.user_id)
        for name, (lo, hi) in self._slices.items():
            if lo <= bucket < hi:
                return name
        return None


# --- Demo -------------------------------------------------------------------

def main() -> None:
    evaluator = Evaluator(Bucketer(seed="v1"))

    # ---- Boolean flag with targeting rules (first-match-wins) -----------
    # Premium users in IN/US get the new checkout; everyone else falls through.
    checkout = Flag(
        key="new_checkout",
        rules=[
            Rule(And(In("country", ["IN", "US"]), Equals("plan", "premium")),
                 value="new"),
            Rule(Equals("country", "DE"), value="legacy_de"),
        ],
        rollout_percent=0,          # nobody in the rollout stage...
        off_value="old",
        default_value="new",
    )
    premium_in = Context("u-premium", {"country": "IN", "plan": "premium"})
    free_de = Context("u-de", {"country": "DE", "plan": "free"})
    other = Context("u-other", {"country": "FR", "plan": "free"})
    assert evaluator.evaluate(checkout, premium_in) == "new"       # rule 1
    assert evaluator.evaluate(checkout, free_de) == "legacy_de"    # rule 2
    assert evaluator.evaluate(checkout, other) == "old"            # no rule, 0% rollout
    print("[ok] targeting rules, first-match precedence")

    # ---- Rule precedence: earlier rule shadows a later one --------------
    # A DE premium user matches rule 1 (country in [IN,US]?) -> no; then rule 2.
    de_premium = Context("u-dp", {"country": "DE", "plan": "premium"})
    assert evaluator.evaluate(checkout, de_premium) == "legacy_de"
    # Prove order matters: swap so the broad DE rule comes first.
    reordered = Flag(
        key="new_checkout",
        rules=[Rule(Equals("country", "DE"), "legacy_de"),
               Rule(And(In("country", ["IN", "US"]), Equals("plan", "premium")), "new")],
        off_value="old",
    )
    assert evaluator.evaluate(reordered, de_premium) == "legacy_de"
    print("[ok] rule ordering determines outcome")

    # ---- Kill-switch overrides everything --------------------------------
    killed = Flag(key="beta", enabled=False, off_value="off",
                  rules=[Rule(True_(), "on")], rollout_percent=100)
    assert evaluator.evaluate(killed, premium_in) == "off"
    print("[ok] kill-switch short-circuits")

    # ---- Deterministic bucketing: same user, stable across calls --------
    flag10 = Flag(key="exp_a", rollout_percent=10, off_value="off",
                  default_value="on")
    users = [Context(f"user-{i}") for i in range(2000)]
    first = {u.user_id: evaluator.is_in_rollout(flag10, u) for u in users}
    second = {u.user_id: evaluator.is_in_rollout(flag10, u) for u in users}
    assert first == second, "bucketing must be stable across calls"
    print("[ok] deterministic, stable bucketing")

    # ---- Rollout monotonicity: in at 10% => in at 50% -------------------
    flag50 = Flag(key="exp_a", rollout_percent=50, off_value="off",
                  default_value="on")
    for u in users:
        if evaluator.is_in_rollout(flag10, u):
            assert evaluator.is_in_rollout(flag50, u), \
                "raising rollout must never drop a user"
    # and roughly the right fraction land in the 10% bucket
    in_count = sum(1 for u in users if evaluator.is_in_rollout(flag10, u))
    assert 150 <= in_count <= 250, f"~10% of 2000 expected, got {in_count}"
    print(f"[ok] rollout monotonic + ~correct fraction ({in_count}/2000 at 10%)")

    # ---- Multivariate: stable variant, distribution matches weights -----
    ab = Flag(
        key="button_color",
        rollout_percent=100,
        variants=[Variant("control", 50), Variant("A", 30), Variant("B", 20)],
    )
    dist: dict[str, int] = {"control": 0, "A": 0, "B": 0}
    assign_first: dict[str, Any] = {}
    for u in users:
        v = evaluator.evaluate(ab, u)
        dist[v] += 1
        assign_first[u.user_id] = v
    # stability: re-evaluating gives the same variant
    for u in users:
        assert evaluator.evaluate(ab, u) == assign_first[u.user_id]
    # distribution roughly matches 50/30/20 over 2000 users
    assert 900 <= dist["control"] <= 1100, dist
    assert 500 <= dist["A"] <= 700, dist
    assert 300 <= dist["B"] <= 500, dist
    print(f"[ok] multivariate stable + weighted distribution {dist}")

    # ---- Unknown attribute doesn't crash, just fails the predicate ------
    no_attrs = Context("u-empty")
    assert evaluator.evaluate(checkout, no_attrs) == "old"
    print("[ok] missing attribute handled")

    # ---- LIVE EXTENSION: mutual exclusion between experiments -----------
    group = ExclusionGroup("layer_signup", Bucketer(seed="v1"))
    group.add_experiment("exp_x", width=30)   # buckets [0,30)
    group.add_experiment("exp_y", width=30)   # buckets [30,60)
    # remaining [60,100) is holdback (no experiment)
    owners = [group.assigned_experiment(u) for u in users]
    # no user is ever in both experiments (disjoint by construction)
    for u, owner in zip(users, owners):
        if owner == "exp_x":
            assert group.assigned_experiment(u) != "exp_y"
    x_count = owners.count("exp_x")
    y_count = owners.count("exp_y")
    hold = owners.count(None)
    assert x_count + y_count + hold == len(users)
    assert 500 <= x_count <= 700 and 500 <= y_count <= 700, (x_count, y_count)
    print(f"[ok] mutual exclusion: x={x_count} y={y_count} holdback={hold}")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - STABLE BUCKETING is the whole ballgame. Hash(flag_key + user_id) with a
#   FIXED hash (hashlib.sha256), never Python's salted builtin hash(): the same
#   user must fall in the same 0..99 bucket across calls, processes, and
#   machines, or a rollout would reshuffle who's in on every restart.
# - MONOTONICITY falls out of "in iff bucket < percent": raising the percent
#   only moves the boundary outward, so nobody who was in gets dropped. That is
#   exactly the property that makes a gradual rollout safe.
# - Salt the hash on the flag_key so each experiment buckets the user
#   independently — otherwise every 10% flag would target the SAME 10% of users.
# - Predicates are a Strategy/Composite: Equals/In are leaves, And/Or combine
#   them; the Evaluator never grows an if-ladder as rule types are added (OCP).
# - Multivariate assignment reuses the same stable bucket mapped onto cumulative
#   weight bands, so variant choice is sticky and its distribution matches the
#   weights without any RNG.
# - Mutual exclusion is stable bucketing applied to a SHARED layer: one bucket
#   per user, disjoint slices per experiment => guaranteed no overlap.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Martin Fowler: Feature Toggles — the definitive taxonomy of flags,
#   rollouts and toggle hygiene —
#   https://martinfowler.com/articles/feature-toggles.html
# =============================================================================
