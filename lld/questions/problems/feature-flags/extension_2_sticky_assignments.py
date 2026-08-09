"""
Extension 2 — a sticky assignment ledger for percentage rollouts *(Senior)*.

What it adds
------------
`bucket_of` already makes a rollout sticky for a *fixed configuration*: the same subject hashes
into the same bucket every call, so nobody flips between variants on consecutive page loads, and
growing the first variation from 10% to 20% only ever adds users. That guarantee evaporates the
moment the configuration itself moves. Reorder the weights of a three-way split, or shrink a
variation because one arm is losing, and users who were already in an arm are silently dragged into
a different one — mid-experiment, after their exposure was logged, sometimes mid-checkout.

This extension adds `AssignmentLedger` plus `StickyRollout`, a `Rollout` subclass that records the
first variation a subject is assigned and honours that record for the life of the experiment
generation, independent of later weight edits.

Client-contract delta
---------------------
`Rollout.variation_for` stops being a pure function of `(flag_key, salt, subject, weights)` and
becomes a pure function of `(flag_key, salt, subject)` *plus recorded history*. Three consequences,
each stated rather than discovered:

1. **Evaluation now writes.** The first evaluation of a subject records an assignment. It is still
   idempotent and still lock-free from the client's point of view — the ledger carries its own lock
   because `FeatureFlagClient.evaluate` deliberately runs the evaluator outside its own.
2. **Weights become a *recruiting* policy, not a *membership* policy.** Weights decide where new
   subjects land. They no longer describe the current split of the already-assigned population, so
   an operator reading "20/30/50" off the config is reading the intake rate, not the audience.
3. **Rotating the salt is the reset button.** The ledger is keyed by `(flag_key, salt, subject)`,
   so changing a flag's salt starts a new generation and re-randomises everyone — which is exactly
   what "this is a new experiment" should mean, and the only supported way to undo stickiness.

Everything above the rollout is unchanged and still wins. The kill switch, a failed prerequisite
and an individual target all short-circuit before any rollout runs, so a recorded assignment can
never resurrect a killed flag or override an on-call engineer. That ordering is the invariant this
extension has to interact with without breaking, and it is asserted below.
"""

from __future__ import annotations

import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Callable

from solution import (
    AttributeCondition,
    EvaluationContext,
    FeatureFlagClient,
    Flag,
    FlagStore,
    Operator,
    Prerequisite,
    Reason,
    Rollout,
    StreamingSource,
    TargetingRule,
)

# The ledger
# -----------------------------------------------------------------------------

Generation = tuple[str, str]  # (flag_key, salt)


@dataclass
class LedgerStats:
    assignments: int = 0
    honoured: int = 0
    evictions: int = 0
    repaired: int = 0  # a recorded index that no longer exists on the flag


class AssignmentLedger:
    """Remembers the first variation each subject was given, per experiment generation.

    Bounded and LRU, for the same reason the client's memo cache is: a ledger that grows with every
    anonymous visitor is a memory leak wearing a correctness costume. Eviction is a real loss of
    stickiness and is counted, not hidden — an evicted subject is re-assigned by the hash on its
    next evaluation, which lands it back in its original arm unless the weights moved in between.
    """

    def __init__(self, max_entries: int = 100_000) -> None:
        self._max_entries = max_entries
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[Generation, str], int] = OrderedDict()
        self.stats = LedgerStats()

    def resolve(
        self,
        generation: Generation,
        subject: str,
        arity: int,
        compute: Callable[[], int],
    ) -> int:
        """Return the recorded variation for `subject`, recording `compute()` the first time."""
        key = (generation, subject)
        with self._lock:
            recorded = self._entries.get(key)
            if recorded is not None and recorded < arity:
                self._entries.move_to_end(key)
                self.stats.honoured += 1
                return recorded
            if recorded is not None:
                # The flag lost variations under us. A stored index that no longer exists would
                # make `Flag.value_of` raise, so the assignment is re-derived and re-recorded.
                self.stats.repaired += 1
            variation = compute()
            self._entries[key] = variation
            self._entries.move_to_end(key)
            self.stats.assignments += 1
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
                self.stats.evictions += 1
            return variation

    def assignment_of(self, generation: Generation, subject: str) -> int | None:
        with self._lock:
            return self._entries.get((generation, subject))

    def reset(self, generation: Generation) -> int:
        """Forget one generation. Prefer rotating the salt; this is for tests and for cleanup."""
        with self._lock:
            doomed = [k for k in self._entries if k[0] == generation]
            for key in doomed:
                del self._entries[key]
            return len(doomed)

    def population(self, generation: Generation) -> Counter[int]:
        with self._lock:
            return Counter(v for (gen, _), v in self._entries.items() if gen == generation)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


# The rollout
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StickyRollout(Rollout):
    """A `Rollout` whose first answer for a subject is durable.

    Subclassing rather than wrapping is what keeps this a zero-core-change extension: `Flag`
    validates `len(rollout.weights)` and `Evaluator` calls `rollout.variation_for(...)`, and both
    are satisfied by anything that is a `Rollout`. The same class therefore works for a
    fallthrough rollout and for a rule's rollout, with no branch anywhere.
    """

    ledger: AssignmentLedger = field(kw_only=True)

    def variation_for(self, flag_key: str, salt: str, context: EvaluationContext) -> int:
        subject = context.attribute(self.bucket_by)
        if subject is None:
            # No bucketing attribute means no identity to be sticky about. Fall back to the base
            # behaviour and record nothing, rather than pinning every anonymous caller to one row.
            return Rollout.variation_for(self, flag_key, salt, context)
        return self.ledger.resolve(
            (flag_key, salt),
            str(subject),
            len(self.weights),
            lambda: Rollout.variation_for(self, flag_key, salt, context),
        )


# Demo
# -----------------------------------------------------------------------------


def _population(count: int) -> list[EvaluationContext]:
    return [EvaluationContext(f"u-{i}", {"plan": "pro" if i % 3 == 0 else "free"}) for i in range(count)]


def main() -> None:
    ledger = AssignmentLedger(max_entries=100_000)
    store = FlagStore()
    client = FeatureFlagClient(StreamingSource(store))
    users = _population(2_000)

    plain = Rollout(weights=(50_000, 30_000, 20_000))
    sticky = StickyRollout(weights=(50_000, 30_000, 20_000), ledger=ledger)

    # --- 1. the ledger is a record, not a different algorithm ------------------
    # On first contact a sticky rollout must agree with the plain one exactly, or the extension has
    # silently changed the split it was only supposed to remember.
    for user in users:
        assert sticky.variation_for("checkout", "exp-1", user) == plain.variation_for("checkout", "exp-1", user)
    assert len(ledger) == len(users)
    assert ledger.stats.assignments == len(users) and ledger.stats.honoured == 0, ledger.stats
    # A second sweep writes nothing and reads everything.
    for user in users:
        sticky.variation_for("checkout", "exp-1", user)
    assert ledger.stats.assignments == len(users) and ledger.stats.honoured == len(users), ledger.stats

    first_pass = ledger.population(("checkout", "exp-1"))
    share = {i: round(100 * first_pass[i] / len(users), 1) for i in sorted(first_pass)}
    assert abs(share[0] - 50) < 4 and abs(share[1] - 30) < 4 and abs(share[2] - 20) < 4, share

    # --- 2. the failure it exists to prevent ----------------------------------
    # Reorder the weights and the plain rollout drags users across arms. Count the casualties, so
    # the sticky assertion below is measuring something real.
    reordered = Rollout(weights=(20_000, 30_000, 50_000))
    moved = [u for u in users
             if reordered.variation_for("checkout", "exp-1", u) != plain.variation_for("checkout", "exp-1", u)]
    assert len(moved) > 500, f"expected a mass reshuffle from a weight swap, got {len(moved)}"

    sticky_reordered = StickyRollout(weights=(20_000, 30_000, 50_000), ledger=ledger)
    for user in moved:
        before = ledger.assignment_of(("checkout", "exp-1"), user.key)
        assert before is not None
        assert sticky_reordered.variation_for("checkout", "exp-1", user) == before
    assert ledger.stats.assignments == len(users), "honouring a record must not write a new one"

    # --- 3. new subjects still follow the new weights --------------------------
    newcomers = [EvaluationContext(f"late-{i}") for i in range(600)]
    intake = Counter(sticky_reordered.variation_for("checkout", "exp-1", u) for u in newcomers)
    assert abs(100 * intake[2] / len(newcomers) - 50) < 6, intake
    assert abs(100 * intake[0] / len(newcomers) - 20) < 6, intake

    # --- 4. rotating the salt is the reset ------------------------------------
    veteran = users[11]
    old = ledger.assignment_of(("checkout", "exp-1"), veteran.key)
    fresh = sticky.variation_for("checkout", "exp-2", veteran)
    assert ledger.assignment_of(("checkout", "exp-2"), veteran.key) == fresh
    assert ledger.assignment_of(("checkout", "exp-1"), veteran.key) == old, "generations are independent"
    assert ledger.reset(("checkout", "exp-2")) == 1

    # --- 5. wired into a live flag, through the fallthrough --------------------
    store.upsert(Flag(
        key="checkout",
        variations=("control", "compact", "wizard"),
        fallthrough_rollout=StickyRollout(weights=(50_000, 30_000, 20_000), ledger=ledger),
        salt="exp-1",
        prerequisites=(),
    ))
    anna = users[7]
    served = client.variation("checkout", anna)
    assert served in ("control", "compact", "wizard")
    assert served == ("control", "compact", "wizard")[ledger.assignment_of(("checkout", "exp-1"), anna.key)]

    # Shrink the winning arm to nothing. The memo cache is invalidated by the write, so the next
    # call is a genuine re-evaluation — and it still lands on the recorded arm.
    store.upsert(Flag(
        key="checkout",
        variations=("control", "compact", "wizard"),
        fallthrough_rollout=StickyRollout(weights=(0, 0, 100_000), ledger=ledger),
        salt="exp-1",
    ))
    after = client.evaluate("checkout", anna)
    assert after.cached is False, "the write must have invalidated the memo"
    assert after.value == served, f"a 0%-weighted arm must still serve its existing members: {after}"
    assert after.reason is Reason.FALLTHROUGH

    # --- 6. the kill switch still outranks the ledger --------------------------
    honoured_before = ledger.stats.honoured
    store.upsert(Flag(
        key="checkout", variations=("control", "compact", "wizard"), enabled=False, off_variation=0,
        fallthrough_rollout=StickyRollout(weights=(0, 0, 100_000), ledger=ledger), salt="exp-1",
    ))
    killed = client.evaluate("checkout", anna)
    assert killed.value == "control" and killed.reason is Reason.FLAG_OFF, killed
    assert ledger.stats.honoured == honoured_before, "a disabled flag must not even reach the rollout"

    # --- 7. so does a failed prerequisite, and an individual target ------------
    store.upsert(Flag.boolean("payments-v2", enabled=True))
    store.upsert(Flag(
        key="checkout", variations=("control", "compact", "wizard"),
        fallthrough_rollout=StickyRollout(weights=(50_000, 30_000, 20_000), ledger=ledger),
        salt="exp-1", prerequisites=(Prerequisite("payments-v2", 1),),
        targets={1: frozenset({"vip"})},
    ))
    assert client.variation("checkout", anna) == served, "back on, still in the recorded arm"

    vip = EvaluationContext("vip")
    targeted = client.evaluate("checkout", vip)
    assert targeted.value == "compact" and targeted.reason is Reason.TARGET_MATCH, targeted
    assert ledger.assignment_of(("checkout", "exp-1"), "vip") is None, \
        "an individual target must not write an assignment it would then be stuck with"

    store.upsert(Flag.boolean("payments-v2", enabled=False))
    blocked = client.evaluate("checkout", anna)
    assert blocked.value == "control" and blocked.reason is Reason.PREREQUISITE_FAILED, blocked
    store.upsert(Flag.boolean("payments-v2", enabled=True))
    assert client.variation("checkout", anna) == served, "the arm survives the prerequisite flapping"

    # Now drop the target: the ex-VIP falls into the rollout and gets a fresh assignment, proving
    # the target really was a bypass and not a recorded decision.
    store.upsert(Flag(
        key="checkout", variations=("control", "compact", "wizard"),
        fallthrough_rollout=StickyRollout(weights=(50_000, 30_000, 20_000), ledger=ledger),
        salt="exp-1", prerequisites=(Prerequisite("payments-v2", 1),),
    ))
    untargeted = client.evaluate("checkout", vip)
    assert untargeted.reason is Reason.FALLTHROUGH
    assert ledger.assignment_of(("checkout", "exp-1"), "vip") is not None

    # --- 8. a shrinking flag cannot poison an old index -----------------------
    # A three-way ledger entry pointing at index 2 would make `value_of` raise on a two-variation
    # flag. The ledger repairs the entry instead of exploding.
    two_way = StickyRollout(weights=(50_000, 50_000), ledger=ledger)
    wizards = [u for u in users if ledger.assignment_of(("checkout", "exp-1"), u.key) == 2]
    assert wizards, "expected somebody in the third arm"
    repaired_before = ledger.stats.repaired
    for user in wizards[:20]:
        assert two_way.variation_for("checkout", "exp-1", user) in (0, 1)
    assert ledger.stats.repaired == repaired_before + 20

    # --- 9. no bucketing attribute means no record ----------------------------
    by_account = StickyRollout(weights=(50_000, 50_000), bucket_by="account", ledger=ledger)
    anonymous = EvaluationContext("ghost")
    size_before = len(ledger)
    assert by_account.variation_for("checkout", "exp-1", anonymous) == 0
    assert len(ledger) == size_before, "an unbucketable subject must not occupy a ledger slot"

    # --- 10. the bound, and the honest cost of eviction -----------------------
    tiny = AssignmentLedger(max_entries=100)
    tiny_rollout = StickyRollout(weights=(50_000, 50_000), ledger=tiny)
    crowd = [EvaluationContext(f"c-{i}") for i in range(400)]
    original = {u.key: tiny_rollout.variation_for("ab", "s", u) for u in crowd}
    assert len(tiny) == 100 and tiny.stats.evictions == 300
    evicted = crowd[0]
    assert tiny.assignment_of(("ab", "s"), evicted.key) is None
    assert tiny_rollout.variation_for("ab", "s", evicted) == original[evicted.key], \
        "eviction costs durability, not correctness: the hash still gives the same arm at these weights"
    reweighted = StickyRollout(weights=(90_000, 10_000), ledger=tiny)
    resident = crowd[-1]
    assert tiny.assignment_of(("ab", "s"), resident.key) is not None
    assert reweighted.variation_for("ab", "s", resident) == original[resident.key], \
        "a resident entry survives a reweight; an evicted one would not"

    # --- 11. concurrent first contact assigns exactly once --------------------
    contested = AssignmentLedger()
    racy = StickyRollout(weights=(50_000, 50_000), ledger=contested)
    subject = EvaluationContext("hot-user")
    results: list[int] = []
    guard = threading.Lock()

    def hammer() -> None:
        local = [racy.variation_for("race", "s", subject) for _ in range(200)]
        with guard:
            results.extend(local)

    threads = [threading.Thread(target=hammer) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 1_600 and len(set(results)) == 1, set(results)
    assert contested.stats.assignments == 1, contested.stats
    assert contested.stats.honoured == 1_599

    # --- 12. sticky under a rule's rollout, not just the fallthrough ----------
    store.upsert(Flag(
        key="pro-nav", variations=("old", "new"),
        fallthrough_variation=0,
        rules=(TargetingRule(
            "pro-only",
            conditions=(AttributeCondition("plan", Operator.EQUALS, ("pro",)),),
            rollout=StickyRollout(weights=(50_000, 50_000), ledger=ledger),
        ),),
        salt="nav-1",
    ))
    pro = next(u for u in users if u.attributes["plan"] == "pro")
    rule_hit = client.evaluate("pro-nav", pro)
    assert rule_hit.reason is Reason.RULE_MATCH
    assert ledger.assignment_of(("pro-nav", "nav-1"), pro.key) is not None
    store.upsert(Flag(
        key="pro-nav", variations=("old", "new"), fallthrough_variation=0,
        rules=(TargetingRule(
            "pro-only",
            conditions=(AttributeCondition("plan", Operator.EQUALS, ("pro",)),),
            rollout=StickyRollout(weights=(100_000, 0), ledger=ledger),
        ),),
        salt="nav-1",
    ))
    assert client.variation("pro-nav", pro) == rule_hit.value, "rule rollouts are sticky too"
    free = next(u for u in users if u.attributes["plan"] == "free")
    assert client.evaluate("pro-nav", free).reason is Reason.FALLTHROUGH
    assert ledger.assignment_of(("pro-nav", "nav-1"), free.key) is None

    client.close()
    print("extension 2 ok")


if __name__ == "__main__":
    main()
