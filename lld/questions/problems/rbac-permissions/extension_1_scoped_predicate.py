"""
Extension 1 (SDE-1) — new conditions and a delegation predicate, dropped into the ABAC seam.

What it adds
------------
Four `Condition` implementations that plug into the slot `Grant` already has, plus one helper
that composes them:

* `AnyOf`      — the missing sibling of the core's `AllOf`; a disjunction of predicates.
* `Not`        — negation, so an existing predicate can be reused instead of mirrored.
* `ScopeUnder` — the grant only fires when the *requested* scope sits under a fixed subtree.
                 This is the one that reaches for `AccessRequest.scope`, a field the shipped
                 conditions never read: every core condition looks at the user or the resource,
                 none of them look at *where* the question was asked.
* `DelegatedBy` — the resource carries `delegated_to`, a set/sequence of user ids, and the grant
                 fires only for a user named in it. The "cover for me while I'm on leave" rule,
                 expressed without inventing a role per absence.

Client-contract delta
---------------------
None. Every class here implements the existing `Condition` ABC (`holds` + `describe`), so they
are legal in the `condition=` slot of any `Grant` and require no change to
`AccessControlService`, `PrecedencePolicy`, `Decision`, or any core dataclass. Two shipped
behaviours are inherited for free and asserted below: a conditional grant that fails is reported
in `Decision.skipped` rather than silently dropped, and `permissions_of` refuses to advertise any
grant whose condition is not `Always` — including all four of these.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Sequence

from solution import (
    ALWAYS,
    AccessControlService,
    AccessRequest,
    AttributeEquals,
    Condition,
    DenyOverrides,
    FakeClock,
    Grant,
    ResourceScope,
    Role,
    RoleAssignment,
    User,
)


# New predicates, all behind the existing seam
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AnyOf(Condition):
    """Disjunction. The core ships `AllOf` and stops; a grant that should fire for either of two
    populations otherwise needs two grants, and two grants are two things to revoke."""

    conditions: tuple[Condition, ...]

    def holds(self, request: AccessRequest) -> bool:
        return any(c.holds(request) for c in self.conditions)

    def describe(self) -> str:
        return "(" + " or ".join(c.describe() for c in self.conditions) + ")"


@dataclass(frozen=True, slots=True)
class Not(Condition):
    """Negation, so `AttributeEquals("status", "suspended")` can be reused as its own inverse
    instead of growing an `AttributeNotEquals` twin."""

    condition: Condition

    def holds(self, request: AccessRequest) -> bool:
        return not self.condition.holds(request)

    def describe(self) -> str:
        return f"not {self.condition.describe()}"


@dataclass(frozen=True, slots=True)
class ScopeUnder(Condition):
    """Only when the requested scope is inside `subtree`.

    Not the same thing as `Grant.scope`. The grant's own scope is intersected with the assignment
    scope by the service and decides *whether the grant reaches the request at all*; this predicate
    is evaluated afterwards and can therefore be composed with the others — "in the eu subtree AND
    the user is cleared" is one grant, not a scope trick.
    """

    subtree: ResourceScope

    def holds(self, request: AccessRequest) -> bool:
        return self.subtree.contains(request.scope)

    def describe(self) -> str:
        return f"scope under {self.subtree}"


@dataclass(frozen=True, slots=True)
class DelegatedBy(Condition):
    """The resource names its stand-ins: `{"delegated_to": ("bob",)}`.

    Delegation belongs on the object, not on the role graph. Encoding "bob covers alice's
    approvals" as a role means someone has to remember to delete the role when alice returns.
    """

    attribute: str = "delegated_to"

    def holds(self, request: AccessRequest) -> bool:
        delegates = request.resource.get(self.attribute)
        if delegates is None:
            return False
        if isinstance(delegates, str):
            return delegates == request.user.id
        if isinstance(delegates, Sequence) or isinstance(delegates, (set, frozenset)):
            return request.user.id in delegates
        return False

    def describe(self) -> str:
        return f"user.id in resource.{self.attribute}"


def all_of(*conditions: Condition) -> Condition:
    """Flatten a conjunction, dropping `ALWAYS` and collapsing the single case.

    `AllOf((c,))` and `c` decide identically, but only the second one reads well in an audit line,
    and the seam is the right place to keep that tidy.
    """
    from solution import AllOf, Always

    flat: list[Condition] = []
    for condition in conditions:
        if isinstance(condition, Always):
            continue
        if isinstance(condition, AllOf):
            flat.extend(condition.conditions)
        else:
            flat.append(condition)
    if not flat:
        return ALWAYS
    if len(flat) == 1:
        return flat[0]
    return AllOf(tuple(flat))


def main() -> None:
    clock = FakeClock(0.0)
    clock.now = datetime(2026, 3, 2, 11, 0, tzinfo=timezone.utc).timestamp()
    service = AccessControlService(DenyOverrides(), clock)

    acme = ResourceScope.parse("acme")
    eu = acme.child("eu")
    us = acme.child("us")
    eu_invoice = eu.child("invoice-9")
    us_invoice = us.child("invoice-4")

    # --- ScopeUnder: one role, region-locked by predicate rather than by assignment -----
    # A data-residency rule that must hold no matter where the role happens to be assigned.
    service.add_role(Role("eu-auditor", (
        Grant.allow("invoice:read", condition=ScopeUnder(eu)),
    )))
    service.add_user(User("ilse", (RoleAssignment("eu-auditor", acme),)))

    inside = service.check("ilse", "invoice:read", eu_invoice)
    outside = service.check("ilse", "invoice:read", us_invoice)
    assert inside.allowed is True
    assert outside.allowed is False
    assert outside.reason == "no matching grant (default deny)"
    # The shipped skipped-trail explains *why*, without the extension arranging it.
    assert len(outside.skipped) == 1
    assert outside.skipped[0] == "allow invoice:read if condition [role eu-auditor]: condition not met"

    # --- AnyOf / Not: staff or a named delegate, and never while suspended --------------
    approver = all_of(
        AnyOf((AttributeEquals("grade", "manager"), DelegatedBy())),
        Not(AttributeEquals("status", "suspended")),
    )
    service.add_role(Role("approver", (Grant.allow("invoice:approve", condition=approver),)))
    service.add_user(User("mira", (RoleAssignment("approver", acme),),
                          attributes={"grade": "manager", "status": "active"}))
    service.add_user(User("noel", (RoleAssignment("approver", acme),),
                          attributes={"grade": "clerk", "status": "active"}))
    service.add_user(User("otto", (RoleAssignment("approver", acme),),
                          attributes={"grade": "manager", "status": "suspended"}))

    unattended = {"owner_id": "mira"}
    covered = {"owner_id": "mira", "delegated_to": ("noel",)}

    assert service.check("mira", "invoice:approve", eu_invoice, unattended).allowed is True
    # noel is a clerk: only the delegation limb of the disjunction can carry him.
    assert service.check("noel", "invoice:approve", eu_invoice, unattended).allowed is False
    assert service.check("noel", "invoice:approve", eu_invoice, covered).allowed is True
    # otto is a manager and would pass the disjunction; the negation is what stops him.
    assert service.check("otto", "invoice:approve", eu_invoice, unattended).allowed is False

    # A single delegate given as a bare string, not a sequence.
    assert service.check("noel", "invoice:approve", eu_invoice,
                         {"delegated_to": "noel"}).allowed is True
    assert service.check("noel", "invoice:approve", eu_invoice,
                         {"delegated_to": "pete"}).allowed is False

    # --- all_of() collapses instead of nesting -----------------------------------------
    only = all_of(ALWAYS, AttributeEquals("grade", "manager"), ALWAYS)
    assert only == AttributeEquals("grade", "manager")
    assert all_of() is ALWAYS
    nested = all_of(all_of(Not(AttributeEquals("status", "suspended")), ScopeUnder(eu)),
                    AttributeEquals("grade", "manager"))
    assert nested.describe() == (
        "not user.status == 'suspended' and scope under acme/eu and user.grade == 'manager'"
    )

    # --- the shipped invariant: conditional grants are never advertised ----------------
    # `permissions_of` only lists unconditional allows, so none of these four appear.
    assert service.permissions_of("mira", eu_invoice) == set()
    assert service.permissions_of("ilse", eu_invoice) == set()

    # An unconditional grant on the same user does show up, proving the filter is the
    # condition and not the scope.
    service.grant_directly("mira", Grant.allow("invoice:list", acme))
    assert service.permissions_of("mira", eu_invoice) == {"invoice:list"}

    print(f"ilse reads {eu_invoice}: {inside}")
    print(f"ilse reads {us_invoice}: {outside}")
    print(f"  skipped: {outside.skipped[0]}")
    print(f"approver predicate: {approver.describe()}")
    print(f"  mira (manager):            {service.check('mira', 'invoice:approve', eu_invoice, unattended)}")
    print(f"  noel (clerk, undelegated): {service.check('noel', 'invoice:approve', eu_invoice, unattended)}")
    print(f"  noel (clerk, delegated):   {service.check('noel', 'invoice:approve', eu_invoice, covered)}")
    print(f"  otto (manager, suspended): {service.check('otto', 'invoice:approve', eu_invoice, unattended)}")
    print(f"mira's advertised permissions @ {eu_invoice}: {sorted(service.permissions_of('mira', eu_invoice))}")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
