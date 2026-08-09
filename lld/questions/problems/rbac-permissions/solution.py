"""
RBAC Permission System — roles with inheritance, instance scoping, and deny/allow precedence.

Central abstraction: `Grant` = (effect, permission, scope, condition), collected from a user's
role closure and their direct grants, filtered against one `AccessRequest`, and resolved by a
`PrecedencePolicy`. Permissions are resource-action pairs with wildcards; scopes are hierarchical
resource paths; the condition slot is the seam where ABAC attributes enter an RBAC model.

Patterns: Strategy (PrecedencePolicy, Condition), Composite (role inheritance DAG), memoised
closure with explicit invalidation, and an injected clock so time-based conditions are testable.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

# Errors
# -----------------------------------------------------------------------------


class AccessControlError(Exception):
    """Base for every failure raised by this module."""


class UnknownRoleError(AccessControlError):
    """A role name that is not registered."""


class UnknownUserError(AccessControlError):
    """A user id that is not registered."""


class RoleCycleError(AccessControlError):
    """Role inheritance must be a DAG; this write would close a loop."""


class InvalidPermissionError(AccessControlError):
    """A malformed permission string or an empty resource or action."""


class AccessDeniedError(AccessControlError):
    """Raised by the enforcing entry point so callers can let it propagate."""

    def __init__(self, decision: Decision) -> None:
        super().__init__(str(decision))
        self.decision = decision


# Permissions — resource/action pairs with wildcards
# -----------------------------------------------------------------------------

WILDCARD = "*"


@dataclass(frozen=True, slots=True)
class Permission:
    """A resource-action pair: `document:read`, `invoice:approve`, `*:*` for a superuser.

    Two axes rather than a flat string because authorisation questions are always asked as "may
    this subject do this thing to that kind of object", and because it makes wildcards meaningful
    on each axis independently.
    """

    resource: str
    action: str

    def __post_init__(self) -> None:
        if not self.resource or not self.action:
            raise InvalidPermissionError("resource and action must both be non-empty")

    @staticmethod
    def parse(text: str) -> Permission:
        parts = text.split(":")
        if len(parts) != 2:
            raise InvalidPermissionError(f"{text!r} is not 'resource:action'")
        return Permission(parts[0], parts[1])

    def implies(self, requested: Permission) -> bool:
        """Does holding this permission answer that request? Wildcards widen, never narrow."""
        resource_ok = self.resource == WILDCARD or self.resource == requested.resource
        action_ok = self.action == WILDCARD or self.action == requested.action
        return resource_ok and action_ok

    @property
    def specificity(self) -> int:
        return (self.resource != WILDCARD) + (self.action != WILDCARD)

    def __str__(self) -> str:
        return f"{self.resource}:{self.action}"


# Scopes — permissions bound to a place in the resource tree
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ResourceScope:
    """A path in the resource hierarchy: org:acme / project:alpha / doc:7.

    Scoping is what separates a toy RBAC from a usable one. "Editor" is never true globally; it is
    true on a project. An empty path is the global scope and contains everything.
    """

    path: tuple[str, ...] = ()

    @staticmethod
    def parse(text: str) -> ResourceScope:
        return ResourceScope(tuple(part for part in text.split("/") if part))

    def child(self, segment: str) -> ResourceScope:
        return ResourceScope((*self.path, segment))

    def contains(self, other: ResourceScope) -> bool:
        """A grant at org level applies to every project inside it, but not the reverse."""
        return other.path[: len(self.path)] == self.path

    @property
    def depth(self) -> int:
        return len(self.path)

    def __str__(self) -> str:
        return "/".join(self.path) if self.path else "(global)"


GLOBAL_SCOPE = ResourceScope()


# The ABAC seam — conditions on a grant
# -----------------------------------------------------------------------------


class Condition(ABC):
    """An attribute predicate evaluated at check time. This is where ABAC enters an RBAC model.

    Roles answer "who are you"; conditions answer "and does this particular object, at this
    particular moment, still qualify". Keeping them as a slot on a grant means the role model
    stays small and enumerable while genuinely contextual rules remain expressible.
    """

    @abstractmethod
    def holds(self, request: AccessRequest) -> bool: ...

    @abstractmethod
    def describe(self) -> str: ...


@dataclass(frozen=True, slots=True)
class Always(Condition):
    """The default. A plain RBAC grant is a conditional grant whose condition is trivially true."""

    def holds(self, request: AccessRequest) -> bool:
        return True

    def describe(self) -> str:
        return "always"


ALWAYS = Always()


@dataclass(frozen=True, slots=True)
class ResourceOwner(Condition):
    """Only the owner of the object. The canonical rule RBAC alone cannot express."""

    owner_attribute: str = "owner_id"

    def holds(self, request: AccessRequest) -> bool:
        return request.resource.get(self.owner_attribute) == request.user.id

    def describe(self) -> str:
        return f"resource.{self.owner_attribute} == user.id"


@dataclass(frozen=True, slots=True)
class AttributeEquals(Condition):
    """A user attribute must match: clearance level, department, employment status."""

    attribute: str
    value: Any

    def holds(self, request: AccessRequest) -> bool:
        return request.user.attributes.get(self.attribute) == self.value

    def describe(self) -> str:
        return f"user.{self.attribute} == {self.value!r}"


@dataclass(frozen=True, slots=True)
class BusinessHours(Condition):
    """Time-boxed access, evaluated against the request's stamped time, never `time.time()`."""

    start_hour: int = 9
    end_hour: int = 18

    def holds(self, request: AccessRequest) -> bool:
        hour = datetime.fromtimestamp(request.at, tz=timezone.utc).hour
        return self.start_hour <= hour < self.end_hour

    def describe(self) -> str:
        return f"{self.start_hour:02d}:00 <= utc hour < {self.end_hour:02d}:00"


@dataclass(frozen=True, slots=True)
class AllOf(Condition):
    """Composite, so a grant can carry more than one attribute rule without a list field."""

    conditions: tuple[Condition, ...]

    def holds(self, request: AccessRequest) -> bool:
        return all(c.holds(request) for c in self.conditions)

    def describe(self) -> str:
        return " and ".join(c.describe() for c in self.conditions)


# Grants, roles and users
# -----------------------------------------------------------------------------


class Effect(Enum):
    ALLOW = "allow"
    DENY = "deny"


@dataclass(frozen=True, slots=True)
class Grant:
    """One statement: this effect, on this permission, within this scope, if this holds."""

    effect: Effect
    permission: Permission
    scope: ResourceScope = GLOBAL_SCOPE
    condition: Condition = ALWAYS

    @staticmethod
    def allow(permission: str, scope: ResourceScope = GLOBAL_SCOPE,
              condition: Condition = ALWAYS) -> Grant:
        return Grant(Effect.ALLOW, Permission.parse(permission), scope, condition)

    @staticmethod
    def deny(permission: str, scope: ResourceScope = GLOBAL_SCOPE,
             condition: Condition = ALWAYS) -> Grant:
        return Grant(Effect.DENY, Permission.parse(permission), scope, condition)

    def __str__(self) -> str:
        where = "" if self.scope is GLOBAL_SCOPE or not self.scope.path else f" on {self.scope}"
        suffix = "" if isinstance(self.condition, Always) else " if condition"
        return f"{self.effect.value} {self.permission}{where}{suffix}"


@dataclass(frozen=True, slots=True)
class Role:
    """A named bundle of grants plus the roles it inherits from.

    Inheritance is a DAG, not a tree: `support-lead` can inherit both `support` and `reporting`.
    The registry owns cycle checking, because a role cannot see the graph it lives in.
    """

    name: str
    grants: tuple[Grant, ...] = ()
    parents: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RoleAssignment:
    """A role held *somewhere*: editor on project alpha, not editor everywhere."""

    role: str
    scope: ResourceScope = GLOBAL_SCOPE


@dataclass(frozen=True, slots=True)
class User:
    """A subject. Attributes exist for conditions; direct grants exist for the exceptions."""

    id: str
    assignments: tuple[RoleAssignment, ...] = ()
    direct_grants: tuple[Grant, ...] = ()
    attributes: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AccessRequest:
    """The complete question. Everything a condition may read is on it."""

    user: User
    permission: Permission
    scope: ResourceScope = GLOBAL_SCOPE
    resource: Mapping[str, Any] = field(default_factory=dict)
    at: float = 0.0


# Decisions and precedence
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MatchedGrant:
    """A grant that applied, where it came from, and the scope it applied at.

    `effective_scope` is the narrower of the assignment scope and the grant's own scope, which is
    what "most specific wins" sorts on and what an audit log has to show.
    """

    grant: Grant
    source: str
    effective_scope: ResourceScope

    @property
    def specificity(self) -> tuple[int, int]:
        return self.effective_scope.depth, self.grant.permission.specificity

    def __str__(self) -> str:
        return f"{self.grant} [{self.source} @ {self.effective_scope}]"


@dataclass(frozen=True, slots=True)
class Decision:
    """Allowed or not, why, and the full trail — the answer to "why can't I delete this"."""

    allowed: bool
    reason: str
    policy: str
    matched: tuple[MatchedGrant, ...] = ()
    skipped: tuple[str, ...] = ()

    def __str__(self) -> str:
        verdict = "ALLOW" if self.allowed else "DENY"
        return f"{verdict} ({self.reason})"


class PrecedencePolicy(ABC):
    """How conflicting grants are resolved. Every real system has to pick one and say so."""

    @abstractmethod
    def decide(self, matched: Sequence[MatchedGrant]) -> Decision: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class DenyOverrides(PrecedencePolicy):
    """The safe default: an explicit deny anywhere beats every allow, and silence is denial."""

    def decide(self, matched: Sequence[MatchedGrant]) -> Decision:
        denials = [m for m in matched if m.grant.effect is Effect.DENY]
        if denials:
            return Decision(False, f"denied by {denials[0]}", self.name, tuple(matched))
        allows = [m for m in matched if m.grant.effect is Effect.ALLOW]
        if allows:
            return Decision(True, f"allowed by {allows[0]}", self.name, tuple(matched))
        return Decision(False, "no matching grant (default deny)", self.name, tuple(matched))


class AllowOverrides(PrecedencePolicy):
    """Any allow wins. Right for collaboration tools where a deny is a hint, not a boundary."""

    def decide(self, matched: Sequence[MatchedGrant]) -> Decision:
        allows = [m for m in matched if m.grant.effect is Effect.ALLOW]
        if allows:
            return Decision(True, f"allowed by {allows[0]}", self.name, tuple(matched))
        denials = [m for m in matched if m.grant.effect is Effect.DENY]
        if denials:
            return Decision(False, f"denied by {denials[0]}", self.name, tuple(matched))
        return Decision(False, "no matching grant (default deny)", self.name, tuple(matched))


class MostSpecificWins(PrecedencePolicy):
    """The deepest scope decides; ties within a depth fall back to deny-overrides.

    This is what people usually mean by "I granted access on this one folder" — a narrow allow
    should beat a broad deny. It is also the policy that produces the most support tickets,
    because specificity is not obvious to the person clicking the checkbox.
    """

    def decide(self, matched: Sequence[MatchedGrant]) -> Decision:
        if not matched:
            return Decision(False, "no matching grant (default deny)", self.name)
        best = max(m.specificity for m in matched)
        finalists = [m for m in matched if m.specificity == best]
        winner = next((m for m in finalists if m.grant.effect is Effect.DENY), finalists[0])
        allowed = winner.grant.effect is Effect.ALLOW
        verb = "allowed" if allowed else "denied"
        return Decision(allowed, f"{verb} by most specific {winner}", self.name, tuple(matched))


# The service
# -----------------------------------------------------------------------------


class AccessControlService:
    """Owns roles and users, resolves the role closure, and answers access questions.

    The role closure — every grant a role provides, including its ancestors' — is memoised,
    because it is pure with respect to the role graph and is recomputed on every check otherwise.
    Any write to the graph clears the memo under the same lock that guards the registries.
    """

    def __init__(
        self,
        policy: PrecedencePolicy | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._policy = policy or DenyOverrides()
        self._clock = clock
        self._roles: dict[str, Role] = {}
        self._users: dict[str, User] = {}
        self._closure: dict[str, tuple[Grant, ...]] = {}
        # Admin threads add roles and reassign users while request threads check access. One
        # RLock covers both registries and the memo, because a role write must invalidate the
        # memo atomically or a check can read a closure that no longer matches the graph.
        self._lock = threading.RLock()

    # --- administration ----------------------------------------------------
    def add_role(self, role: Role) -> Role:
        with self._lock:
            candidate = {**self._roles, role.name: role}
            self._assert_acyclic(candidate, role.name)
            for parent in role.parents:
                if parent not in candidate:
                    raise UnknownRoleError(f"{role.name} inherits unknown role {parent!r}")
            self._roles[role.name] = role
            self._closure.clear()  # cheap and obviously correct; see the README for the trade
            return role

    def add_user(self, user: User) -> User:
        with self._lock:
            for assignment in user.assignments:
                if assignment.role not in self._roles:
                    raise UnknownRoleError(assignment.role)
            self._users[user.id] = user
            return user

    def assign(self, user_id: str, role: str, scope: ResourceScope = GLOBAL_SCOPE) -> User:
        with self._lock:
            user = self._user(user_id)
            if role not in self._roles:
                raise UnknownRoleError(role)
            updated = User(
                user.id,
                (*user.assignments, RoleAssignment(role, scope)),
                user.direct_grants,
                user.attributes,
            )
            self._users[user_id] = updated
            return updated

    def grant_directly(self, user_id: str, grant: Grant) -> User:
        """The exception path: one grant for one user, bypassing the role model.

        Every RBAC system grows this. Keeping it explicit and auditable is better than watching
        people create a single-member role called `alice-can-delete-invoice-7`.
        """
        with self._lock:
            user = self._user(user_id)
            updated = User(
                user.id, user.assignments, (*user.direct_grants, grant), user.attributes
            )
            self._users[user_id] = updated
            return updated

    def _user(self, user_id: str) -> User:
        user = self._users.get(user_id)
        if user is None:
            raise UnknownUserError(user_id)
        return user

    @staticmethod
    def _assert_acyclic(roles: Mapping[str, Role], start: str) -> None:
        def walk(name: str, path: tuple[str, ...]) -> None:
            if name in path:
                raise RoleCycleError(" -> ".join((*path, name)))
            role = roles.get(name)
            for parent in role.parents if role else ():
                walk(parent, (*path, name))

        walk(start, ())

    # --- closure -----------------------------------------------------------
    def _role_closure(self, name: str) -> tuple[Grant, ...]:
        """Every grant this role confers, its own first, then its ancestors' in DAG order."""
        with self._lock:
            cached = self._closure.get(name)
            if cached is not None:
                return cached
            role = self._roles.get(name)
            if role is None:
                raise UnknownRoleError(name)
            grants: list[Grant] = list(role.grants)
            for parent in role.parents:
                grants.extend(g for g in self._role_closure(parent) if g not in grants)
            resolved = tuple(grants)
            self._closure[name] = resolved
            return resolved

    def _applicable(self, user: User) -> list[tuple[Grant, str, ResourceScope]]:
        """Flatten a user into (grant, source, effective scope) triples."""
        rows: list[tuple[Grant, str, ResourceScope]] = []
        for grant in user.direct_grants:
            rows.append((grant, "direct grant", grant.scope))
        for assignment in user.assignments:
            for grant in self._role_closure(assignment.role):
                effective = self._narrow(assignment.scope, grant.scope)
                if effective is not None:
                    rows.append((grant, f"role {assignment.role}", effective))
        return rows

    @staticmethod
    def _narrow(assignment: ResourceScope, grant: ResourceScope) -> ResourceScope | None:
        """The narrower of the two, or None when they are disjoint.

        A role's grants are usually written at global scope, meaning "wherever this role is held",
        so the assignment scope decides. A grant with its own scope narrows further, and a grant
        scoped outside the assignment simply does not apply.
        """
        if assignment.contains(grant):
            return grant
        if grant.contains(assignment):
            return assignment
        return None

    # --- checking ----------------------------------------------------------
    def check(
        self,
        user_id: str,
        permission: str | Permission,
        scope: ResourceScope = GLOBAL_SCOPE,
        resource: Mapping[str, Any] | None = None,
    ) -> Decision:
        wanted = Permission.parse(permission) if isinstance(permission, str) else permission
        with self._lock:
            user = self._user(user_id)
            rows = self._applicable(user)
        request = AccessRequest(user, wanted, scope, resource or {}, self._clock())

        matched: list[MatchedGrant] = []
        skipped: list[str] = []
        for grant, source, effective in rows:
            if not grant.permission.implies(wanted):
                continue
            if not effective.contains(scope):
                skipped.append(f"{grant} [{source}]: scope {effective} does not cover {scope}")
                continue
            if not grant.condition.holds(request):
                skipped.append(f"{grant} [{source}]: condition not met")
                continue
            matched.append(MatchedGrant(grant, source, effective))

        decision = self._policy.decide(matched)
        return Decision(
            decision.allowed, decision.reason, decision.policy, decision.matched, tuple(skipped)
        )

    def enforce(
        self,
        user_id: str,
        permission: str | Permission,
        scope: ResourceScope = GLOBAL_SCOPE,
        resource: Mapping[str, Any] | None = None,
    ) -> Decision:
        decision = self.check(user_id, permission, scope, resource)
        if not decision.allowed:
            raise AccessDeniedError(decision)
        return decision

    def permissions_of(self, user_id: str, scope: ResourceScope = GLOBAL_SCOPE) -> set[str]:
        """Every unconditional allow that applies at `scope`. What a UI greys buttons out with.

        Conditional grants are deliberately excluded: whether they hold depends on the specific
        object, so listing them here would promise access the check would refuse.
        """
        with self._lock:
            rows = self._applicable(self._user(user_id))
        return {
            str(grant.permission)
            for grant, _source, effective in rows
            if grant.effect is Effect.ALLOW
            and effective.contains(scope)
            and isinstance(grant.condition, Always)
        }

    def with_policy(self, policy: PrecedencePolicy) -> AccessControlService:
        """A view of the same registries under a different precedence rule, for comparison."""
        clone = AccessControlService(policy, self._clock)
        with self._lock:
            clone._roles = self._roles
            clone._users = self._users
            clone._closure = self._closure
            clone._lock = self._lock
        return clone

    @property
    def roles(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._roles))


# Demo
# -----------------------------------------------------------------------------


class FakeClock:
    """Time-boxed grants are the reason `at` is stamped on the request rather than read inside."""

    def __init__(self, start: float) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def set_hour(self, hour: int) -> None:
        base = datetime(2026, 3, 2, hour, 0, tzinfo=timezone.utc)
        self.now = base.timestamp()


def demo() -> None:
    clock = FakeClock(0.0)
    clock.set_hour(10)
    service = AccessControlService(DenyOverrides(), clock)

    # Scope segments are opaque strings; a real system would use typed ids like "project:alpha".
    acme = ResourceScope.parse("acme")
    alpha = acme.child("alpha")
    beta = acme.child("beta")
    secret_doc = alpha.child("doc-7")

    # --- 1. a role hierarchy: editor is a viewer that can also write ------------
    service.add_role(Role("viewer", (Grant.allow("document:read"),)))
    service.add_role(Role("editor", (Grant.allow("document:write"),), parents=("viewer",)))
    service.add_role(Role("admin", (Grant.allow("*:*"),), parents=("editor",)))
    print(f"roles: {', '.join(service.roles)}")

    # --- 2. scoped assignment: viewer on alpha only ----------------------------
    service.add_user(User("alice", (RoleAssignment("viewer", alpha),)))
    assert service.check("alice", "document:read", secret_doc).allowed
    outside = service.check("alice", "document:read", beta)
    assert not outside.allowed
    print(f"alice is viewer @ {alpha}")
    print(f"  read {secret_doc}: {service.check('alice', 'document:read', secret_doc)}")
    print(f"  read on {beta}:  {outside}")
    print(f"    skipped: {outside.skipped[0]}")

    # --- 3. inheritance: bob gets read without anyone granting it --------------
    service.add_user(User("bob", (RoleAssignment("editor", alpha),)))
    inherited = service.check("bob", "document:read", secret_doc)
    assert inherited.allowed and "viewer" not in inherited.reason
    assert service.check("bob", "document:write", secret_doc).allowed
    assert not service.check("bob", "document:delete", secret_doc).allowed
    print(f"bob is editor @ {alpha}, and inherits viewer")
    print(f"  read {secret_doc}: {inherited}")
    print(f"  effective permissions: {sorted(service.permissions_of('bob', alpha))}")

    # --- 4. wildcards: an org-wide admin ---------------------------------------
    service.add_user(User("carol", (RoleAssignment("admin", acme),)))
    assert service.check("carol", "invoice:approve", beta).allowed
    print(f"carol is admin @ {acme}, with a *:* grant")
    print(f"  invoice:approve on {beta}: "
          f"{service.check('carol', 'invoice:approve', beta)}")

    # --- 5. an explicit deny beats an inherited allow --------------------------
    service.grant_directly("bob", Grant.deny("document:write", secret_doc))
    blocked = service.check("bob", "document:write", secret_doc)
    assert not blocked.allowed and "deny" in blocked.reason
    assert service.check("bob", "document:write", alpha.child("doc-8")).allowed
    sibling = service.check("bob", "document:write", alpha.child("doc-8"))
    print(f"\ndeny-overrides: one document denied to bob explicitly")
    print(f"  write {secret_doc}: {blocked}")
    print(f"  write doc-8 in the same project: {sibling}")

    # --- 6. the same request under a different precedence policy ---------------
    permissive = service.with_policy(AllowOverrides())
    flipped = permissive.check("bob", "document:write", secret_doc)
    assert flipped.allowed, "allow-overrides must reach the opposite verdict"
    print(f"allow-overrides, identical grants: {flipped}")

    specific = service.with_policy(MostSpecificWins())
    service.grant_directly("alice", Grant.deny("document:read", alpha))
    service.grant_directly("alice", Grant.allow("document:read", secret_doc))
    narrow = specific.check("alice", "document:read", secret_doc)
    broad = specific.check("alice", "document:read", alpha.child("doc-8"))
    assert narrow.allowed and not broad.allowed
    print("most-specific-wins: alice has a project-wide deny and a doc-level allow")
    print(f"  read {secret_doc}: {narrow}")
    print(f"  read doc-8: {broad}")

    # --- 7. the ABAC seam: ownership -------------------------------------------
    service.add_role(Role("author", (
        Grant.allow("document:delete", condition=ResourceOwner()),
    )))
    service.add_user(User("dave", (RoleAssignment("author", alpha),)))
    mine = service.check("dave", "document:delete", secret_doc, {"owner_id": "dave"})
    theirs = service.check("dave", "document:delete", secret_doc, {"owner_id": "erin"})
    assert mine.allowed and not theirs.allowed
    print("\nABAC seam: role 'author' allows delete only under a ResourceOwner condition")
    print(f"  dave deletes his own document:      {mine}")
    print(f"  dave deletes erin's document:       {theirs}")
    assert "document:delete" not in service.permissions_of("dave", alpha), \
        "a conditional grant must not be advertised as an unconditional permission"

    # --- 8. attribute and time conditions --------------------------------------
    service.add_role(Role("payroll", (
        Grant.allow("payslip:read", condition=AllOf((
            AttributeEquals("department", "hr"), BusinessHours(9, 18),
        ))),
    )))
    service.add_user(User("erin", (RoleAssignment("payroll", acme),), attributes={"department": "hr"}))
    service.add_user(User("frank", (RoleAssignment("payroll", acme),), attributes={"department": "eng"}))
    assert service.check("erin", "payslip:read", acme).allowed
    assert not service.check("frank", "payslip:read", acme).allowed
    print("payroll role: department == hr and 09:00 <= utc hour < 18:00")
    print(f"  erin (hr) at 10:00:  {service.check('erin', 'payslip:read', acme)}")
    print(f"  frank (eng) at 10:00: {service.check('frank', 'payslip:read', acme)}")
    clock.set_hour(3)
    night = service.check("erin", "payslip:read", acme)
    assert not night.allowed
    print(f"  erin (hr) at 03:00:  {night}")
    print(f"    skipped: {night.skipped[0]}")
    clock.set_hour(10)

    # --- 9. enforcement raises --------------------------------------------------
    try:
        service.enforce("alice", "document:write", alpha)
        raise AssertionError("alice cannot write")
    except AccessDeniedError as exc:
        print(f"\nenforce raised: {exc.decision}")

    # --- 10. a role cycle is refused at write time ------------------------------
    try:
        service.add_role(Role("viewer", parents=("admin",)))
        raise AssertionError("viewer -> admin -> editor -> viewer is a cycle")
    except RoleCycleError as exc:
        print(f"cycle refused: {exc}")

    # --- 11. unknown principals fail loudly, not silently -----------------------
    for bad, error in (("nobody", UnknownUserError), ("alice", UnknownRoleError)):
        try:
            service.check(bad, "document:read") if bad == "nobody" else service.assign(bad, "ghost")
            raise AssertionError("should have raised")
        except error as exc:
            print(f"rejected: {type(exc).__name__}({exc})")

    # --- 12. checking while an admin rewrites the role graph --------------------
    verdicts: list[bool] = []
    collect = threading.Lock()
    churning = threading.Event()

    def check_repeatedly() -> None:
        local: list[bool] = []
        index = 0
        while not churning.is_set() or index < 50:
            local.append(service.check("bob", "document:read", secret_doc).allowed)
            index += 1
        with collect:
            verdicts.extend(local)

    def rewrite_roles() -> None:
        for index in range(20):
            grants = (Grant.allow("document:read"),) if index % 2 else ()
            service.add_role(Role("viewer", grants))
            time.sleep(0.002)  # 40ms total, purely so the checks interleave with the writes
        service.add_role(Role("viewer", (Grant.allow("document:read"),)))
        churning.set()

    readers = [threading.Thread(target=check_repeatedly) for _ in range(6)]
    writer = threading.Thread(target=rewrite_roles)
    for thread in (*readers, writer):
        thread.start()
    for thread in (*readers, writer):
        thread.join()
    assert service.check("bob", "document:read", secret_doc).allowed, "final state grants read"
    print(f"\n{len(verdicts)} concurrent checks against 20 live role rewrites: "
          f"{sum(verdicts)} allowed, {len(verdicts) - sum(verdicts)} denied, no torn closure")

    print("all RBAC invariants hold")


if __name__ == "__main__":
    demo()
