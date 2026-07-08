"""
=============================================================================
Day 15 — Authorization Models: RBAC vs ABAC vs ReBAC (+ ACLs, scopes)  ⭐
=============================================================================

Probed at: Google (Zanzibar/"design our permission system"), Okta, Auth0,
Amazon (IAM policies), Stripe, Airbnb, and any backend loop that asks "how would
you model permissions?"

This is THE headline authorization file. authN (Day 1-14) proved WHO you are.
Authorization decides WHAT you may do — and there are several models for
expressing that policy. An interviewer is testing whether you can pick the right
one and reason about its trade-offs. Everything here runs for real on the
stdlib: RBAC, ABAC, and a Zanzibar-style ReBAC checker are small, testable
policy evaluators — no external policy engine required.

-----------------------------------------------------------------------------
THE FOUR MODELS AT A GLANCE (know when to reach for each)
-----------------------------------------------------------------------------
  ACL   — per-object list of (subject -> permissions). "This file: alice=rw,
          bob=r". Simple, but doesn't scale: N objects x M users of entries,
          and "what can alice see?" means scanning every object.
  RBAC  — users get ROLES, roles carry PERMISSIONS. "editors may write posts."
          Scales by collapsing users into a handful of roles. The 90% default.
          Weakness: "role explosion" when policy needs context (region, time,
          ownership) — you end up with editor_us_daytime_owner roles.
  ABAC  — decisions are a POLICY over ATTRIBUTES of (subject, resource, action,
          environment). "allow if user.dept == resource.dept AND 9<=hour<18."
          Expressive and contextual; harder to answer "who can access X?" and
          to audit, because the answer is computed, not stored.
  ReBAC — permission derived from RELATIONSHIPS in a graph (Google Zanzibar).
          "you may view a doc if you are its owner, an editor, OR a member of a
          group that is an editor." Tuples: object#relation@subject. Scales to
          Google Docs / GitHub sharing; supports groups and nested/computed
          relations. This is what powers modern fine-grained sharing.

    Rule of thumb:
      few roles, coarse perms .................. RBAC
      need context (time, dept, risk, IP) ...... ABAC (often RBAC + ABAC)
      social sharing / nested groups / "owner
        of parent implies access to child" ..... ReBAC (Zanzibar)

-----------------------------------------------------------------------------
RBAC — roles -> permissions (the workhorse)
-----------------------------------------------------------------------------
    user ── has ──> role ── grants ──> permission (action on a resource type)

    alice ─> "editor" ─> {read:post, write:post}
    bob   ─> "viewer" ─> {read:post}

  A role is an indirection: assign the role once, change what the role can do in
  one place. rbac_can(user, action, resource) is True iff SOME role the user
  holds grants (action, resource_type). Deny by default.

-----------------------------------------------------------------------------
ABAC — policy over attributes (contextual)
-----------------------------------------------------------------------------
    Decision(subject, action, resource, environment) -> allow / deny

    Example rule (real, evaluated below):
      allow "read" on a "record" IF
        subject.department == resource.department      (same dept)
        AND 9 <= environment.hour < 18                 (business hours)
        AND resource.classification != "top_secret"    (or subject.clearance ok)

  ABAC shines when access depends on data the RBAC role can't capture. The cost:
  you can't enumerate "who can read record 42?" without evaluating the policy
  against every possible subject — auditing is harder.

-----------------------------------------------------------------------------
ReBAC — relationships as tuples (Google Zanzibar)
-----------------------------------------------------------------------------
  Zanzibar stores RELATION TUPLES:   object # relation @ subject
    doc:readme # owner   @ user:alice        (alice owns doc:readme)
    doc:readme # editor  @ group:eng#member  (the eng group are editors)
    group:eng  # member  @ user:bob          (bob is in eng)

  A "userset rewrite" defines COMPUTED relations, e.g. "a viewer is anyone with
  the viewer relation OR anyone who is an editor OR owner":
      viewer = viewer + editor + owner
      editor = editor + owner

  check(subject, relation, object) walks these tuples, expanding group
  membership (the @group:eng#member indirection) and computed relations, until
  it finds a path from the object to the subject — or exhausts the graph.

    check(user:bob, viewer, doc:readme)?
      viewer <- editor <- (doc:readme#editor@group:eng#member)
                          -> expand group:eng#member -> user:bob  ✔ ALLOW

-----------------------------------------------------------------------------
SCOPES vs PERMISSIONS (a very common mix-up)
-----------------------------------------------------------------------------
  PERMISSION = what the USER is allowed to do (RBAC/ABAC/ReBAC decide this).
  SCOPE      = what the USER DELEGATED to a third-party APP (OAuth). A scope is a
               CEILING on a token, not a grant of new power. "read:email" on a
               token means the app may exercise AT MOST the user's read:email
               permission — never MORE than the user already has.

    effective access = user's permissions  ∩  token's scopes

  Gotcha: a token with scope "admin" does NOT make a non-admin user an admin.
  Scope narrows; the underlying authorization still gates. Checking scope alone
  (and skipping the user's permission) is a real-world privilege-escalation bug.

-----------------------------------------------------------------------------
SECURE DEFAULT (the rule this file teaches)
-----------------------------------------------------------------------------
DENY BY DEFAULT in every evaluator: no matching role / no satisfied policy / no
relationship path => deny. And for delegated access, gate on BOTH the token
scope AND the user's own permission (intersection), never scope alone.

  Attack prevented: PRIVILEGE ESCALATION. Fail-closed evaluators stop a caller
  from gaining access via a forgotten grant, an over-broad scope, or a missing
  relationship check.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "RBAC vs ABAC vs ReBAC — when do you use each?"
A: RBAC when a handful of roles capture policy (fast, auditable, the default).
   ABAC when access depends on CONTEXT/attributes (dept, time, risk, IP) that
   would cause role explosion. ReBAC (Zanzibar) when permission flows through
   RELATIONSHIPS and groups — social sharing, nested folders, "editor of the
   parent implies access to the child." Real systems combine them (RBAC + ABAC).

Q: "Why did Google build Zanzibar instead of using RBAC?"
A: Google Docs sharing is relationship- and group-shaped: billions of objects,
   arbitrary user/group graphs, "anyone in this group who is an editor," nested
   folders. RBAC's flat roles can't express that without exploding; Zanzibar
   models it as a tuple graph with computed relations and consistent, low-latency
   checks at scale.

Q: "Difference between a scope and a permission?"
A: A permission is what the USER can do; a scope is the SUBSET a user DELEGATED
   to an app on an OAuth token — a ceiling, not a grant. Effective access is the
   INTERSECTION. A broad scope never exceeds the user's own permissions.

Q: "How do you prevent role explosion?"
A: Add attributes (ABAC) or relationships (ReBAC) instead of minting a new role
   per context. Keep roles coarse; push contextual conditions into policy.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Set, Tuple


# ============================================================================
# MODEL 1 — RBAC: roles -> permissions
# ============================================================================

@dataclass(frozen=True)
class Permission:
    """An (action, resource_type) a role may exercise, e.g. ('read', 'post')."""
    action: str
    resource_type: str


class RbacPolicy:
    """Users hold roles; roles hold permissions. Deny by default.

    Two maps: user -> roles, role -> permissions. rbac_can() is True iff any
    role the user holds carries the requested (action, resource_type). Roles can
    optionally INHERIT other roles (a common RBAC feature: admin inherits editor).
    """

    def __init__(self) -> None:
        self._user_roles: Dict[str, Set[str]] = {}
        self._role_perms: Dict[str, Set[Permission]] = {}
        self._role_parents: Dict[str, Set[str]] = {}

    def add_role(self, role: str, inherits: Set[str] = frozenset()) -> None:
        self._role_perms.setdefault(role, set())
        self._role_parents[role] = set(inherits)

    def grant(self, role: str, action: str, resource_type: str) -> None:
        self._role_perms.setdefault(role, set()).add(Permission(action, resource_type))

    def assign(self, user: str, role: str) -> None:
        self._user_roles.setdefault(user, set()).add(role)

    def _effective_roles(self, user: str) -> Set[str]:
        """Expand role inheritance (admin -> editor -> viewer) transitively."""
        seen: Set[str] = set()
        stack: List[str] = list(self._user_roles.get(user, set()))
        while stack:
            role = stack.pop()
            if role in seen:
                continue
            seen.add(role)
            stack.extend(self._role_parents.get(role, set()))
        return seen

    def permissions_of(self, user: str) -> Set[Permission]:
        perms: Set[Permission] = set()
        for role in self._effective_roles(user):
            perms |= self._role_perms.get(role, set())
        return perms


def rbac_can(user: str, action: str, resource_type: str, policy: RbacPolicy) -> bool:
    """Return True iff `user` may perform `action` on `resource_type`.

    DENY BY DEFAULT: only an explicit role grant (possibly via inheritance)
    allows the action. Pure function of (user, action, resource_type, policy) so
    it is trivially unit-testable.
    """
    return Permission(action, resource_type) in policy.permissions_of(user)


# ============================================================================
# MODEL 2 — ABAC: a policy engine over attributes
# ============================================================================

@dataclass(frozen=True)
class AbacRequest:
    """Everything a policy rule may read: the four ABAC attribute buckets."""
    subject: Dict[str, object]      # who: dept, clearance, id
    action: str                     # what: read / write / delete
    resource: Dict[str, object]     # on what: dept, owner, classification
    environment: Dict[str, object]  # context: hour, ip_trusted


# A rule is (name, predicate). Predicate returns True if the rule PERMITS.
AbacRule = Tuple[str, Callable[[AbacRequest], bool]]


class AbacPolicy:
    """Deny-by-default policy engine: allow iff SOME rule's predicate is True.

    Rules are pure predicates over the request's attributes. This mirrors how a
    real ABAC/OPA/Cedar engine evaluates — the difference is we hand-write the
    predicates in Python instead of a policy DSL. Deny overrides nothing here
    because there are no explicit-deny rules; add them as their own pass if you
    need "deny wins" semantics.
    """

    def __init__(self) -> None:
        self._rules: List[AbacRule] = []

    def add_rule(self, name: str, predicate: Callable[[AbacRequest], bool]) -> None:
        self._rules.append((name, predicate))

    def evaluate(self, req: AbacRequest) -> Tuple[bool, str]:
        """Return (allowed, reason). Reason names the matching rule or 'deny'."""
        for name, predicate in self._rules:
            if predicate(req):
                return True, name
        return False, "no rule matched (deny by default)"


def abac_can(req: AbacRequest, policy: AbacPolicy) -> bool:
    """Convenience boolean over AbacPolicy.evaluate for tests/imports."""
    allowed, _ = policy.evaluate(req)
    return allowed


# ============================================================================
# MODEL 3 — ReBAC: a Zanzibar-style relationship checker
# ============================================================================

@dataclass(frozen=True)
class Tuple3:
    """A Zanzibar relation tuple:  object # relation @ subject.

    subject is either a concrete 'user:alice' or a USERSET like
    'group:eng#member' (everyone with the member relation on group:eng).
    """
    object: str
    relation: str
    subject: str


class ZanzibarChecker:
    """A minimal Google-Zanzibar-style ReBAC evaluator.

    Stores relation tuples and a "userset rewrite" per relation that defines
    COMPUTED relations (e.g. viewer includes editor includes owner). check()
    does a graph walk from the object, expanding:
      - computed relations  (viewer -> editor -> owner)
      - group indirection   (@group:eng#member -> members of group:eng)
    until it reaches the subject, or the graph is exhausted (deny by default).
    """

    def __init__(self) -> None:
        self._tuples: Set[Tuple3] = set()
        # relation -> set of relations it EXPANDS TO (itself implied).
        self._rewrite: Dict[str, Set[str]] = {}

    def write(self, object: str, relation: str, subject: str) -> None:
        self._tuples.add(Tuple3(object, relation, subject))

    def define(self, relation: str, includes: Set[str]) -> None:
        """Computed relation: `relation` is satisfied by any of `includes` too."""
        self._rewrite[relation] = set(includes) | {relation}

    def _expanded_relations(self, relation: str) -> Set[str]:
        """Transitively expand a relation via the rewrite rules (viewer<-editor<-owner)."""
        seen: Set[str] = set()
        stack = [relation]
        while stack:
            r = stack.pop()
            if r in seen:
                continue
            seen.add(r)
            stack.extend(self._rewrite.get(r, {r}) - seen)
        return seen

    def check(self, subject: str, relation: str, object: str) -> bool:
        """Return True iff `subject` has `relation` on `object`.

        Walks the tuple graph with a visited-set so cycles (a group that
        contains itself, etc.) terminate. Expands computed relations and group
        usersets. DENY BY DEFAULT: no path => False.
        """
        target_relations = self._expanded_relations(relation)
        visited: Set[Tuple[str, str]] = set()
        # Frontier of (object, relation) pairs we still must satisfy.
        stack: List[Tuple[str, str]] = [(object, relation)]
        while stack:
            obj, rel = stack.pop()
            if (obj, rel) in visited:
                continue
            visited.add((obj, rel))
            for rel_variant in self._expanded_relations(rel):
                for t in self._tuples:
                    if t.object != obj or t.relation != rel_variant:
                        continue
                    if t.subject == subject:
                        return True  # direct grant
                    if "#" in t.subject:
                        # Userset like 'group:eng#member': recurse into the group.
                        g_obj, g_rel = t.subject.split("#", 1)
                        stack.append((g_obj, g_rel))
        # target_relations kept for clarity of intent; unused beyond expansion.
        del target_relations
        return False


# ============================================================================
# MODEL 4 — ACL (for contrast) and SCOPES vs PERMISSIONS
# ============================================================================

class Acl:
    """Per-object access-control list: object -> {subject: {permissions}}.

    Included to CONTRAST with the models above. Simple to reason about per
    object, but "what can alice access?" requires scanning every object's list,
    and there is no notion of groups or inheritance — which is exactly why RBAC
    and ReBAC exist.
    """

    def __init__(self) -> None:
        self._entries: Dict[str, Dict[str, Set[str]]] = {}

    def allow(self, object: str, subject: str, permission: str) -> None:
        self._entries.setdefault(object, {}).setdefault(subject, set()).add(permission)

    def can(self, subject: str, permission: str, object: str) -> bool:
        return permission in self._entries.get(object, {}).get(subject, set())


def effective_access(user_permissions: Set[str], token_scopes: Set[str]) -> Set[str]:
    """Delegated access is the INTERSECTION of the user's perms and the scopes.

    A scope is a CEILING on a token, never a grant. So an app acting on the
    user's behalf may do AT MOST (user can do) AND (scope allows). Checking the
    scope ALONE — ignoring what the user is actually permitted — is a real
    privilege-escalation bug this function refuses to make.
    """
    return user_permissions & token_scopes


# ============================================================================
# DEMOS
# ============================================================================

def demo_rbac() -> None:
    """RBAC: roles carry permissions; inheritance widens without duplication."""
    p = RbacPolicy()
    p.add_role("viewer")
    p.add_role("editor", inherits={"viewer"})   # editor can do everything viewer can
    p.add_role("admin", inherits={"editor"})
    p.grant("viewer", "read", "post")
    p.grant("editor", "write", "post")
    p.grant("admin", "delete", "post")
    p.assign("bob", "viewer")
    p.assign("alice", "editor")
    p.assign("root", "admin")

    assert rbac_can("bob", "read", "post", p) is True
    assert rbac_can("bob", "write", "post", p) is False       # viewer can't write
    assert rbac_can("alice", "read", "post", p) is True       # inherited from viewer
    assert rbac_can("alice", "write", "post", p) is True
    assert rbac_can("alice", "delete", "post", p) is False    # only admin deletes
    assert rbac_can("root", "delete", "post", p) is True
    assert rbac_can("root", "read", "post", p) is True        # inherited two levels
    # Deny by default: an action nobody granted fails closed.
    assert rbac_can("root", "publish", "post", p) is False
    print("[ok] RBAC: role grants + inheritance, deny by default")


def demo_abac() -> None:
    """ABAC: contextual policy over attributes stops what RBAC roles can't see."""
    policy = AbacPolicy()

    # Rule: read a record if same department AND business hours (9-18).
    def same_dept_business_hours(r: AbacRequest) -> bool:
        return (
            r.action == "read"
            and r.resource.get("type") == "record"
            and r.subject.get("dept") == r.resource.get("dept")
            and 9 <= int(r.environment.get("hour", -1)) < 18
        )

    # Rule: a sufficiently-cleared subject may read even top_secret records.
    def clearance_override(r: AbacRequest) -> bool:
        return (
            r.action == "read"
            and r.resource.get("type") == "record"
            and int(r.subject.get("clearance", 0)) >= int(r.resource.get("min_clearance", 0))
        )

    policy.add_rule("same_dept_business_hours", same_dept_business_hours)
    policy.add_rule("clearance_override", clearance_override)

    finance_rec = {"type": "record", "dept": "finance", "min_clearance": 5}
    alice = {"dept": "finance", "clearance": 2}
    intruder = {"dept": "sales", "clearance": 2}

    # Same dept, 10am -> allowed by rule 1.
    assert abac_can(AbacRequest(alice, "read", finance_rec, {"hour": 10}), policy) is True
    # Same dept but 2am -> rule 1 fails; clearance too low for rule 2 -> DENY.
    assert abac_can(AbacRequest(alice, "read", finance_rec, {"hour": 2}), policy) is False
    # Wrong dept at 10am -> rule 1 fails (dept mismatch), clearance low -> DENY.
    assert abac_can(AbacRequest(intruder, "read", finance_rec, {"hour": 10}), policy) is False
    # High clearance reads regardless of dept/time via rule 2.
    officer = {"dept": "sales", "clearance": 9}
    assert abac_can(AbacRequest(officer, "read", finance_rec, {"hour": 2}), policy) is True
    print("[ok] ABAC: dept+time policy, clearance override, deny by default")


def demo_rebac_zanzibar() -> None:
    """ReBAC: permission flows through relationships and GROUP membership."""
    z = ZanzibarChecker()
    # Computed relations: a viewer is anyone who is viewer/editor/owner; an
    # editor is anyone who is editor/owner.
    z.define("owner", set())
    z.define("editor", {"owner"})
    z.define("viewer", {"editor", "owner"})

    # alice OWNS the doc.
    z.write("doc:readme", "owner", "user:alice")
    # The engineering GROUP are editors of the doc (userset indirection).
    z.write("doc:readme", "editor", "group:eng#member")
    # bob is a member of the eng group; carol is not.
    z.write("group:eng", "member", "user:bob")

    # Direct owner -> is also viewer/editor via computed relations.
    assert z.check("user:alice", "owner", "doc:readme") is True
    assert z.check("user:alice", "viewer", "doc:readme") is True   # owner implies viewer
    # bob is an editor THROUGH the group, hence also a viewer.
    assert z.check("user:bob", "editor", "doc:readme") is True     # via group:eng#member
    assert z.check("user:bob", "viewer", "doc:readme") is True
    assert z.check("user:bob", "owner", "doc:readme") is False     # editor is not owner
    # carol has no relationship path -> deny by default.
    assert z.check("user:carol", "viewer", "doc:readme") is False
    print("[ok] ReBAC: Zanzibar tuples, group expansion, computed relations")


def demo_acl_and_scopes() -> None:
    """ACL contrast + the scope-vs-permission intersection rule."""
    acl = Acl()
    acl.allow("file:1", "user:alice", "read")
    acl.allow("file:1", "user:alice", "write")
    acl.allow("file:1", "user:bob", "read")
    assert acl.can("user:alice", "write", "file:1") is True
    assert acl.can("user:bob", "write", "file:1") is False        # bob only has read
    assert acl.can("user:carol", "read", "file:1") is False       # no entry -> deny

    # Scopes vs permissions: a broad scope NEVER exceeds the user's own perms.
    user_perms = {"read:email", "read:profile"}          # what the user can do
    app_token_scopes = {"read:email", "admin", "delete"}  # what the app asked for
    granted = effective_access(user_perms, app_token_scopes)
    assert granted == {"read:email"}                      # intersection only
    assert "admin" not in granted                         # scope != escalation
    print("[ok] ACL per-object entries; scope∩permission blocks escalation")


def main() -> None:
    demo_rbac()
    demo_abac()
    demo_rebac_zanzibar()
    demo_acl_and_scopes()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - RBAC (users->roles->permissions) is the 90% default: fast, auditable, one
#   place to change what a role can do. Its failure mode is ROLE EXPLOSION when
#   policy needs context (region/time/ownership).
# - ABAC evaluates a POLICY over attributes of (subject, action, resource,
#   environment). Reach for it when access is contextual; the cost is you can't
#   cheaply enumerate "who can access X?" — the answer is computed, not stored.
# - ReBAC / Google Zanzibar models permission as a RELATIONSHIP GRAPH of tuples
#   (object#relation@subject) with computed relations and group usersets. It's
#   what powers Google Docs / GitHub-style sharing and nested-group access.
# - ACLs are per-object subject->permission lists: simple, but no groups/roles
#   and O(objects) to answer "what can this user see?" — the reason RBAC/ReBAC
#   exist.
# - SCOPE != PERMISSION. A permission is what the USER can do; a scope is the
#   subset a user DELEGATED to an app. Effective access is the INTERSECTION;
#   never authorize on scope alone (that's a privilege-escalation bug).
# - Every evaluator here is DENY BY DEFAULT: no role / no satisfied rule / no
#   relationship path => deny. Fail-closed is the single choice that stops
#   privilege escalation via a forgotten grant.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - "Zanzibar: Google's Consistent, Global Authorization System" (USENIX ATC
#   '19) — the ReBAC paper: relation tuples, userset rewrites, and consistency
#   at scale (Model 3) — https://research.google/pubs/pub48190/
# - Sandhu et al., "Role-Based Access Control Models" (IEEE Computer, 1996) —
#   the foundational RBAC paper: roles, role hierarchies, constraints (Model 1)
#   — https://csrc.nist.gov/csrc/media/projects/role-based-access-control/documents/sandhu96.pdf
# - OWASP Authorization Cheat Sheet — deny-by-default, least privilege, and the
#   scope-vs-permission pitfalls this file teaches —
#   https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
# =============================================================================
