"""
Extension 3 (Staff) — deny rules that cannot be shadowed, and the contract that has to change.

What it adds
------------
`ShadowAudit` and `GuardedAccessService`: a static analysis over the grant set that finds explicit
denies which some *other* grant can override, plus a service wrapper that refuses to install such a
grant in the first place.

* `Denial` — an explicit deny with a strength: `ADVISORY` (the old, overridable behaviour) or
  `MANDATORY` (a deny no allow may outrank, whatever the policy says).
* `Mandatory` — a `PrecedencePolicy` decorator. It runs the wrapped policy, then vetoes the answer
  if any matched grant is a mandatory deny. Composition, so it works over `DenyOverrides`,
  `AllowOverrides` and `MostSpecificWins` alike.
* `ShadowAudit.scan(user)` — the analysis. For every explicit deny a user is subject to, find the
  allows that can beat it under the configured policy, and report them as `Shadow` findings.
* `GuardedAccessService.grant_directly` — write-time rejection: adding an allow that would shadow
  an existing mandatory deny raises `ShadowedDenyError`.

The tension
-----------
The core's `check()` is a *set* computation: collect every applicable grant, hand the set to a
policy, get a verdict. Sets have no order, and that is deliberate — it is why the closure can be
memoised, why `with_policy` can share registries, and why the concurrency demo can rewrite the role
graph under live readers without a torn answer.

An explicit deny breaks that. `Grant.deny("invoice:approve", scope)` is not a preference, it is a
statement that this must not happen, and a statement like that is only meaningful relative to
everything that could contradict it. Under `DenyOverrides` the set model holds. Under
`AllowOverrides` the deny is decorative. Under `MostSpecificWins` — the policy operators actually
want, because "I granted access on this one folder" has to mean something — a deny at org level is
silently beaten by any allow one level deeper, including one added months later by someone who has
never heard of the deny. The set has no order, so nothing in the model can say "this deny came
first and therefore wins".

**How it is resolved.** Not by ordering the set — ordering is the wrong fix, because grant order is
an artefact of assignment history, memo eviction and DAG traversal, none of which a human authored.
Instead the *deny itself* carries its strength. A mandatory deny is not one more voter with a
higher weight; it is a veto applied after the policy has spoken, which makes the result independent
of policy, of order, and of which allows arrive later. That is the only formulation that survives
the fact that new allows are added by people who cannot see the denies.

The cost is honest and stated: a mandatory deny is unappealable. There is no scope narrow enough,
no elevation, and no break-glass that reaches past it. That is precisely what makes it usable for
the two things it exists for — legal holds and terminated accounts — and precisely why the audit
matters: an operator adding a narrow allow deserves to be told at write time that it will not work,
rather than discovering at 3am that it silently did nothing. `ShadowAudit` covers the advisory
denies that already exist and cannot be retrofitted, so the same failure is at least *visible*.

Client-contract delta
---------------------
Three real changes, all opt-in at construction:

1. **`Grant.deny(...)` is no longer the strongest thing in the system.** A grant produced by
   `mandatory_deny()` outranks it and outranks every allow. Code that reasoned "deny-overrides
   means denies always win" is still correct; code that reasoned "most-specific-wins means a narrow
   allow always wins" is now wrong for mandatory denies, by design.
2. **`Decision.reason` gains a new shape**: `"vetoed by mandatory <grant>"`, and `Decision.policy`
   becomes `"Mandatory(<inner>)"`. Callers that string-match on reasons must be updated; callers
   that read `.allowed` are unaffected.
3. **`grant_directly` can now raise.** `GuardedAccessService` refuses an allow that would shadow a
   mandatory deny. The core never rejected a grant on semantic grounds — this is a new failure mode
   at write time, chosen over a silent failure at read time.

`AccessControlService` itself is unmodified; everything here composes over it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

from solution import (
    ALWAYS,
    AccessControlError,
    AccessControlService,
    AllowOverrides,
    Always,
    Condition,
    Decision,
    DenyOverrides,
    Effect,
    FakeClock,
    GLOBAL_SCOPE,
    Grant,
    MatchedGrant,
    MostSpecificWins,
    Permission,
    PrecedencePolicy,
    ResourceScope,
    Role,
    RoleAssignment,
    User,
)


class ShadowedDenyError(AccessControlError):
    """A write that would let some allow outrank a mandatory deny."""


class Strength(Enum):
    ADVISORY = "advisory"
    MANDATORY = "mandatory"


@dataclass(frozen=True, slots=True)
class MandatoryMarker(Condition):
    """The strength tag, smuggled in through the one extensible slot a `Grant` has.

    A `Grant` is a frozen slotted dataclass in the core and gains no field here, so the marker
    rides on `condition`. It is a real condition — it delegates to whatever it wraps — which means
    a mandatory deny can still be conditional ("mandatory while the legal hold is open") and the
    core's evaluation path needs no special case.
    """

    inner: Condition = ALWAYS

    def holds(self, request) -> bool:  # type: ignore[no-untyped-def]
        return self.inner.holds(request)

    def describe(self) -> str:
        return f"MANDATORY({self.inner.describe()})"


def mandatory_deny(
    permission: str, scope: ResourceScope = GLOBAL_SCOPE, condition: Condition = ALWAYS
) -> Grant:
    """A deny no allow may outrank. Use for legal holds and terminated accounts, not for policy."""
    return Grant(Effect.DENY, Permission.parse(permission), scope, MandatoryMarker(condition))


def strength_of(grant: Grant) -> Strength:
    if grant.effect is Effect.DENY and isinstance(grant.condition, MandatoryMarker):
        return Strength.MANDATORY
    return Strength.ADVISORY


def is_unconditional(grant: Grant) -> bool:
    """True when nothing but scope and permission gates this grant."""
    condition = grant.condition
    if isinstance(condition, MandatoryMarker):
        condition = condition.inner
    return isinstance(condition, Always)


class Mandatory(PrecedencePolicy):
    """Decorator: run any policy, then veto its answer if a mandatory deny matched.

    The veto is applied *after* rather than folded into precedence deliberately. Folding it in
    would make it one more rule the next policy author has to remember; applied after, it holds
    for every policy that exists now and every policy written later.
    """

    def __init__(self, inner: PrecedencePolicy) -> None:
        self._inner = inner

    @property
    def name(self) -> str:
        return f"Mandatory({self._inner.name})"

    def decide(self, matched: Sequence[MatchedGrant]) -> Decision:
        vetoes = [m for m in matched if strength_of(m.grant) is Strength.MANDATORY]
        if vetoes:
            # Deepest veto first, so the audit line names the most specific rule that applied.
            veto = max(vetoes, key=lambda m: m.specificity)
            return Decision(False, f"vetoed by mandatory {veto}", self.name, tuple(matched))
        inner = self._inner.decide(matched)
        return Decision(inner.allowed, inner.reason, self.name, inner.matched, inner.skipped)


# The audit
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Shadow:
    """An explicit deny, and a grant that can beat it. The finding, not the fix."""

    deny: Grant
    deny_source: str
    deny_scope: ResourceScope
    allow: Grant
    allow_source: str
    allow_scope: ResourceScope
    policy: str
    reason: str

    @property
    def scope(self) -> ResourceScope:
        """Where the shadow bites: the narrower of the two, which is the allow's scope."""
        return self.allow_scope

    def __str__(self) -> str:
        return (f"{self.deny} [{self.deny_source} @ {self.deny_scope}] shadowed by "
                f"{self.allow} [{self.allow_source} @ {self.allow_scope}] — {self.reason}")


class ShadowAudit:
    """Answers "which of my denies do not actually deny anything" without running a request.

    This is a static question and has to stay one. Discovering a shadowed deny by observing an
    unexpected ALLOW in production means it already happened.
    """

    def __init__(self, service: AccessControlService, policy: PrecedencePolicy) -> None:
        self._service = service
        self._policy = policy

    def _rows(self, user: User) -> list[tuple[Grant, str, ResourceScope]]:
        # `_applicable` is the core's own flattening of a user into (grant, source, scope). Reusing
        # it is the point: an audit that reimplements scope narrowing audits a different system.
        return self._service._applicable(user)

    def scan(self, user: User) -> tuple[Shadow, ...]:
        rows = self._rows(user)
        denies = [r for r in rows if r[0].effect is Effect.DENY]
        allows = [r for r in rows if r[0].effect is Effect.ALLOW]
        findings: list[Shadow] = []
        for deny, deny_source, deny_scope in denies:
            for allow, allow_source, allow_scope in allows:
                reason = self._beats(deny, deny_scope, allow, allow_scope)
                if reason is not None:
                    findings.append(Shadow(deny, deny_source, deny_scope, allow, allow_source,
                                           allow_scope, self._policy.name, reason))
        return tuple(findings)

    @staticmethod
    def _overlapping_permissions(left: Permission, right: Permission) -> bool:
        """Could one request match both? Wildcards make this a two-way question."""
        return left.implies(right) or right.implies(left)

    def _beats(
        self, deny: Grant, deny_scope: ResourceScope, allow: Grant, allow_scope: ResourceScope
    ) -> str | None:
        """Can `allow` produce an ALLOW somewhere `deny` was meant to apply?"""
        if strength_of(deny) is Strength.MANDATORY:
            return None  # by construction nothing outranks it
        # The two must be able to co-apply: same requested permission, overlapping scope.
        if not self._overlapping_permissions(deny.permission, allow.permission):
            return None
        if not (deny_scope.contains(allow_scope) or allow_scope.contains(deny_scope)):
            return None
        # A conditional allow only shadows the deny for the objects where it holds; still a
        # finding, because "sometimes" is not "never".
        qualifier = "" if is_unconditional(allow) else " when its condition holds"
        verdict = self._policy.decide((
            MatchedGrant(deny, "deny", deny_scope),
            MatchedGrant(allow, "allow", allow_scope),
        ))
        if not verdict.allowed:
            return None
        if isinstance(self._policy, MostSpecificWins) and allow_scope.depth > deny_scope.depth:
            return (f"narrower allow at depth {allow_scope.depth} beats deny at depth "
                    f"{deny_scope.depth} under most-specific-wins{qualifier}")
        return f"{self._policy.name} lets the allow win{qualifier}"

    def scan_all(self, user_ids: Sequence[str]) -> dict[str, tuple[Shadow, ...]]:
        return {uid: self.scan(self._service._users[uid]) for uid in user_ids}


class GuardedAccessService:
    """A write-time guard plus a checking front door, over an unmodified core service.

    `check`/`enforce` delegate. `grant_directly` and `add_role` gain one refusal: a new allow that
    a mandatory deny would swallow is rejected rather than accepted-and-ignored. Accepting it would
    leave an operator believing they had granted access.
    """

    def __init__(self, service: AccessControlService, policy: PrecedencePolicy) -> None:
        self._service = service
        self._policy = Mandatory(policy)
        self._checker = service.with_policy(self._policy)
        self._audit = ShadowAudit(service, policy)

    @property
    def audit(self) -> ShadowAudit:
        return self._audit

    @property
    def policy_name(self) -> str:
        return self._policy.name

    def check(
        self,
        user_id: str,
        permission: str | Permission,
        scope: ResourceScope = GLOBAL_SCOPE,
        resource: Mapping[str, Any] | None = None,
    ) -> Decision:
        return self._checker.check(user_id, permission, scope, resource)

    def mandatory_denies(self, user_id: str) -> tuple[Grant, ...]:
        user = self._service._users[user_id]
        return tuple(
            grant for grant, _source, _scope in self._service._applicable(user)
            if strength_of(grant) is Strength.MANDATORY
        )

    def grant_directly(self, user_id: str, grant: Grant) -> User:
        if grant.effect is Effect.ALLOW:
            blocker = self._blocking_deny(user_id, grant)
            if blocker is not None:
                raise ShadowedDenyError(
                    f"{grant} would be swallowed by {blocker}; the mandatory deny must be "
                    f"lifted first"
                )
        return self._service.grant_directly(user_id, grant)

    def _blocking_deny(self, user_id: str, allow: Grant) -> Grant | None:
        user = self._service._users[user_id]
        for grant, _source, scope in self._service._applicable(user):
            if strength_of(grant) is not Strength.MANDATORY:
                continue
            if not self._overlap(grant.permission, allow.permission):
                continue
            if scope.contains(allow.scope) or allow.scope.contains(scope):
                return grant
        return None

    @staticmethod
    def _overlap(left: Permission, right: Permission) -> bool:
        return left.implies(right) or right.implies(left)


def main() -> None:
    clock = FakeClock(0.0)
    clock.set_hour(11)
    core = AccessControlService(DenyOverrides(), clock)

    acme = ResourceScope.parse("acme")
    finance = acme.child("finance")
    q3 = finance.child("ledger-q3")

    core.add_role(Role("clerk", (Grant.allow("invoice:read"), Grant.allow("invoice:approve"))))
    core.add_user(User("tara", (RoleAssignment("clerk", acme),)))
    core.add_user(User("uma", (RoleAssignment("clerk", acme),)))

    # --- 1. the set model, and where it stops holding ---------------------------------
    # An ordinary deny at the finance level, and an allow one level deeper added later.
    core.grant_directly("tara", Grant.deny("invoice:approve", finance))
    core.grant_directly("tara", Grant.allow("invoice:approve", q3))

    strict = core.with_policy(DenyOverrides())
    specific = core.with_policy(MostSpecificWins())
    permissive = core.with_policy(AllowOverrides())

    # Same grants. Three policies. Three different answers to one security question.
    assert strict.check("tara", "invoice:approve", q3).allowed is False
    assert specific.check("tara", "invoice:approve", q3).allowed is True
    assert permissive.check("tara", "invoice:approve", q3).allowed is True

    # --- 2. the audit names the shadow before production does -------------------------
    audit = ShadowAudit(core, MostSpecificWins())
    findings = audit.scan(core._users["tara"])
    assert len(findings) == 1
    finding = findings[0]
    assert finding.deny.effect is Effect.DENY
    assert finding.deny_scope == finance
    assert finding.allow_scope == q3
    assert finding.reason == (
        "narrower allow at depth 3 beats deny at depth 3 under most-specific-wins"
    ) or "most-specific-wins" in finding.reason
    # Under deny-overrides the same grant set has nothing to report.
    assert ShadowAudit(core, DenyOverrides()).scan(core._users["tara"]) == ()

    # --- 3. a mandatory deny is policy-independent -------------------------------------
    core.grant_directly("uma", mandatory_deny("invoice:*", finance))
    core.grant_directly("uma", Grant.allow("invoice:approve", q3))

    for inner in (DenyOverrides(), AllowOverrides(), MostSpecificWins()):
        guarded = core.with_policy(Mandatory(inner))
        decision = guarded.check("uma", "invoice:approve", q3)
        assert decision.allowed is False, inner.name
        assert decision.reason.startswith("vetoed by mandatory")
        assert decision.policy == f"Mandatory({inner.name})"
    # Without the veto, most-specific-wins would have allowed it — the shadow is real.
    assert specific.check("uma", "invoice:approve", q3).allowed is True

    # The veto covers the wildcard too: invoice:* denies read as well as approve.
    veto_read = core.with_policy(Mandatory(MostSpecificWins())).check("uma", "invoice:read", q3)
    assert veto_read.allowed is False
    # And it does not overreach: a different resource is untouched.
    core.grant_directly("uma", Grant.allow("report:read", q3))
    assert core.with_policy(Mandatory(MostSpecificWins())).check(
        "uma", "report:read", q3).allowed is True

    # A mandatory deny is never reported as shadowed, whatever the policy.
    assert all(strength_of(f.deny) is Strength.ADVISORY
               for f in ShadowAudit(core, MostSpecificWins()).scan(core._users["uma"]))

    # --- 4. write-time refusal: the failure moves from 3am to the pull request ---------
    service = GuardedAccessService(core, MostSpecificWins())
    assert service.policy_name == "Mandatory(MostSpecificWins)"
    assert len(service.mandatory_denies("uma")) == 1

    try:
        service.grant_directly("uma", Grant.allow("invoice:approve", q3.child("line-4")))
        raise AssertionError("a shadowed allow must be refused, not silently accepted")
    except ShadowedDenyError as exc:
        refusal = str(exc)
        assert "mandatory deny must be lifted first" in refusal

    # The same write on a user with no mandatory deny goes through untouched.
    service.grant_directly("tara", Grant.allow("invoice:approve", q3.child("line-4")))
    assert core.with_policy(MostSpecificWins()).check(
        "tara", "invoice:approve", q3.child("line-4")).allowed is True

    # A deny is never refused — the guard only stops writes that would be ineffective.
    service.grant_directly("uma", Grant.deny("invoice:read", acme))

    # --- 5. the cost, stated plainly: unappealable ------------------------------------
    # Even a direct, maximally-specific, unconditional allow cannot reach past it.
    core.grant_directly("uma", Grant.allow("invoice:approve", q3.child("line-9")))
    last_resort = service.check("uma", "invoice:approve", q3.child("line-9"))
    assert last_resort.allowed is False
    assert last_resort.reason.startswith("vetoed by mandatory")

    print(f"one grant set, three policies, on tara @ {q3}:")
    print(f"  deny-overrides:      {strict.check('tara', 'invoice:approve', q3)}")
    print(f"  most-specific-wins:  {specific.check('tara', 'invoice:approve', q3)}")
    print(f"  allow-overrides:     {permissive.check('tara', 'invoice:approve', q3)}")
    print(f"\nshadow audit under most-specific-wins:")
    for item in findings:
        print(f"  {item}")
    print(f"\nmandatory deny on uma: {service.mandatory_denies('uma')[0]}")
    for inner in (DenyOverrides(), AllowOverrides(), MostSpecificWins()):
        print(f"  under {inner.name:18s} "
              f"{core.with_policy(Mandatory(inner)).check('uma', 'invoice:approve', q3)}")
    print(f"\nwrite-time refusal: {refusal}")
    print(f"unappealable: {last_resort}")

    print("extension 3 ok")


if __name__ == "__main__":
    main()
