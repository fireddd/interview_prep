"""
Exercise — Day 15: Authorization Models (RBAC / ABAC / ReBAC)

Probed at: Google (Zanzibar), Okta, Auth0, Amazon, Stripe, Airbnb.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two hands-on tasks, one per model:
  1. RBAC: implement `rbac_can(user, action, resource_type, policy)` — True iff
     some role the user holds (including INHERITED roles) grants the permission.
     Deny by default.
  2. ReBAC (Zanzibar): implement `check(subject, relation, object)` over relation
     tuples with COMPUTED relations (viewer<-editor<-owner) and GROUP expansion
     (a tuple whose subject is 'group:eng#member' means every member of eng).

Both must be DENY BY DEFAULT: no grant / no relationship path => False.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. RBAC vs ABAC vs ReBAC — give the one-line "reach for this when..." for each.
Q2. What is "role explosion" and which two models fix it (and how)?
Q3. In Zanzibar, what does the tuple `doc:readme#editor@group:eng#member` mean,
    and what must `check` do when it encounters that subject?
Q4. Difference between a SCOPE and a PERMISSION? What is the effective access of
    a token whose scope is broader than the user's own permissions?
Q5. (Attack) Why is authorizing purely on an OAuth token's scope — without also
    checking the user's underlying permission — a privilege-escalation bug?

--- ANSWERS ---
A1. RBAC when a few roles capture policy (fast, auditable, the default). ABAC
    when access depends on CONTEXT/attributes (dept, time, risk, IP). ReBAC when
    permission flows through RELATIONSHIPS and groups (social sharing, nested
    folders, "editor of the parent implies access to the child").
A2. Role explosion is minting a new role for every context combination
    (editor_us_daytime_owner...), which becomes unmanageable. ABAC fixes it by
    pushing context into attribute POLICY; ReBAC fixes it by modeling access as
    RELATIONSHIPS/groups instead of flat roles.
A3. It means "the editors of doc:readme are exactly the members of group:eng"
    (a userset). `check` must, on seeing a subject containing '#', RECURSE into
    that group's relation (group:eng#member) to see if the target subject is a
    member — i.e. expand the group indirection.
A4. A permission is what the USER can do; a scope is the subset the user
    DELEGATED to an app on a token — a ceiling, not a grant. Effective access is
    the INTERSECTION, so a scope broader than the user's permissions grants only
    what the user already had.
A5. Because a scope only NARROWS a token; it never grants power the user lacks.
    If you allow an action just because the token says scope="admin", a
    non-admin user (or a malicious app) escalates to admin. You must gate on the
    user's permission AND the scope (their intersection).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from typing import Dict, List, Set, Tuple


# --- Task 1: RBAC with role inheritance ------------------------------------

class RbacPolicy:
    def __init__(self) -> None:
        self._user_roles: Dict[str, Set[str]] = {}
        self._role_perms: Dict[str, Set[Tuple[str, str]]] = {}   # role -> {(action, resource_type)}
        self._role_parents: Dict[str, Set[str]] = {}             # role -> inherited roles

    def add_role(self, role: str, inherits: Set[str] = frozenset()) -> None:
        self._role_perms.setdefault(role, set())
        self._role_parents[role] = set(inherits)

    def grant(self, role: str, action: str, resource_type: str) -> None:
        self._role_perms.setdefault(role, set()).add((action, resource_type))

    def assign(self, user: str, role: str) -> None:
        self._user_roles.setdefault(user, set()).add(role)

    # Exposed for the solver's use.
    def user_roles(self, user: str) -> Set[str]:
        return set(self._user_roles.get(user, set()))

    def parents(self, role: str) -> Set[str]:
        return set(self._role_parents.get(role, set()))

    def perms(self, role: str) -> Set[Tuple[str, str]]:
        return set(self._role_perms.get(role, set()))


def rbac_can(user: str, action: str, resource_type: str, policy: RbacPolicy) -> bool:
    """True iff some role of `user` (incl. inherited) grants (action, resource_type).

    TODO(you): expand the user's roles transitively via policy.parents(), union
    their permissions, and check for (action, resource_type). Deny by default.
    """
    raise NotImplementedError


# --- Task 2: Zanzibar-style ReBAC check ------------------------------------

class ZanzibarChecker:
    def __init__(self) -> None:
        self._tuples: Set[Tuple[str, str, str]] = set()   # (object, relation, subject)
        self._rewrite: Dict[str, Set[str]] = {}           # relation -> relations it includes

    def write(self, object: str, relation: str, subject: str) -> None:
        self._tuples.add((object, relation, subject))

    def define(self, relation: str, includes: Set[str]) -> None:
        self._rewrite[relation] = set(includes) | {relation}

    def expanded(self, relation: str) -> Set[str]:
        seen: Set[str] = set()
        stack = [relation]
        while stack:
            r = stack.pop()
            if r in seen:
                continue
            seen.add(r)
            stack.extend(self._rewrite.get(r, {r}) - seen)
        return seen

    def tuples(self) -> Set[Tuple[str, str, str]]:
        return set(self._tuples)

    def check(self, subject: str, relation: str, object: str) -> bool:
        """True iff `subject` has `relation` on `object`.

        TODO(you): walk the tuple graph from (object, relation). For each tuple
        matching the object and an EXPANDED variant of the relation:
          - if its subject == `subject`, return True;
          - if its subject contains '#', it's a group userset 'g_obj#g_rel' —
            recurse into (g_obj, g_rel).
        Use a visited set so cycles terminate. Deny by default (return False).
        """
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_rbac_can(user: str, action: str, resource_type: str, policy: RbacPolicy) -> bool:
    # Expand roles transitively.
    seen: Set[str] = set()
    stack: List[str] = list(policy.user_roles(user))
    while stack:
        role = stack.pop()
        if role in seen:
            continue
        seen.add(role)
        stack.extend(policy.parents(role))
    # Union permissions and test.
    for role in seen:
        if (action, resource_type) in policy.perms(role):
            return True
    return False


def _ref_check(z: ZanzibarChecker, subject: str, relation: str, object: str) -> bool:
    visited: Set[Tuple[str, str]] = set()
    stack: List[Tuple[str, str]] = [(object, relation)]
    while stack:
        obj, rel = stack.pop()
        if (obj, rel) in visited:
            continue
        visited.add((obj, rel))
        for variant in z.expanded(rel):
            for (t_obj, t_rel, t_sub) in z.tuples():
                if t_obj != obj or t_rel != variant:
                    continue
                if t_sub == subject:
                    return True
                if "#" in t_sub:
                    g_obj, g_rel = t_sub.split("#", 1)
                    stack.append((g_obj, g_rel))
    return False


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # ---- RBAC ----
    p = RbacPolicy()
    p.add_role("viewer")
    p.add_role("editor", inherits={"viewer"})
    p.add_role("admin", inherits={"editor"})
    p.grant("viewer", "read", "post")
    p.grant("editor", "write", "post")
    p.grant("admin", "delete", "post")
    p.assign("bob", "viewer")
    p.assign("alice", "editor")
    p.assign("root", "admin")

    fn = rbac_can
    try:
        fn("bob", "read", "post", p)
    except NotImplementedError:
        fn = _ref_rbac_can  # fall back so the harness still verifies the reference

    assert fn("bob", "read", "post", p) is True
    assert fn("bob", "write", "post", p) is False
    assert fn("alice", "read", "post", p) is True     # inherited
    assert fn("alice", "write", "post", p) is True
    assert fn("root", "read", "post", p) is True       # inherited 2 levels
    assert fn("root", "delete", "post", p) is True
    assert fn("root", "publish", "post", p) is False   # deny by default

    # Verify the reference independently.
    assert _ref_rbac_can("alice", "delete", "post", p) is False

    # ---- ReBAC (Zanzibar) ----
    z = ZanzibarChecker()
    z.define("owner", set())
    z.define("editor", {"owner"})
    z.define("viewer", {"editor", "owner"})
    z.write("doc:readme", "owner", "user:alice")
    z.write("doc:readme", "editor", "group:eng#member")
    z.write("group:eng", "member", "user:bob")

    def run_check(sub, rel, obj):
        try:
            return z.check(sub, rel, obj)
        except NotImplementedError:
            return _ref_check(z, sub, rel, obj)

    assert run_check("user:alice", "owner", "doc:readme") is True
    assert run_check("user:alice", "viewer", "doc:readme") is True   # owner=>viewer
    assert run_check("user:bob", "editor", "doc:readme") is True     # via group
    assert run_check("user:bob", "viewer", "doc:readme") is True
    assert run_check("user:bob", "owner", "doc:readme") is False
    assert run_check("user:carol", "viewer", "doc:readme") is False  # deny by default

    # Verify the reference independently too.
    assert _ref_check(z, "user:bob", "viewer", "doc:readme") is True
    assert _ref_check(z, "user:carol", "editor", "doc:readme") is False


if __name__ == "__main__":
    tests()
    print("All tests passed.")
