"""
Exercise — Day 1: Authentication vs Authorization & Threat Model

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement a DENY-BY-DEFAULT authorization check for an already-authenticated
principal. You are given an AuthContext (the output of authN) and a set of
role-based grants. Decide whether a principal may perform an action on a
resource, honoring an OWNERSHIP rule so a user can only act on their own objects.

This is authZ, not authN: identity is already established; you check permissions.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. In one sentence each, what do authentication and authorization decide, and
    which runs first?
Q2. WHAT ATTACK does "deny by default" prevent, and how does it prevent it?
Q3. A login endpoint returns 401 for a resource the user IS logged in for but
    may not access. Why is that the wrong status code, and what should it be?
Q4. A user changes the `account_id` in a request URL to another user's id and
    reads their data. Name this vulnerability class and the check that stops it.
Q5. Is "password + security question" multi-factor authentication? Why or why
    not?

--- ANSWERS ---
A1. Authentication decides WHO you are (proves identity); authorization decides
    WHAT you may do (checks permissions). Authentication runs first — you cannot
    check the permissions of an unknown principal.
A2. PRIVILEGE ESCALATION via a forgotten/added check. If the default is DENY,
    any action or resource with no explicit grant fails closed, so shipping a
    new endpoint without wiring a grant blocks access rather than exposing it.
A3. 401 means UNAUTHENTICATED ("present valid credentials"); the user already
    did. Authenticated-but-not-permitted is 403 Forbidden (or 404 to hide the
    resource's existence). Returning 401 wrongly tells them to re-authenticate.
A4. IDOR / Broken Access Control (horizontal privilege escalation). The fix is
    an OWNERSHIP check: the resource's owner must equal the caller's identity
    for self-scoped grants — never trust a client-supplied id alone.
A5. No. Both are "something you know" — one factor. MFA needs two DIFFERENT
    categories (know / have / are), e.g. password + a device TOTP code.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement authorize(ctx, action, resource, grants):
  - Return False if ctx is not authenticated.
  - Return True if some role in ctx.roles has a grant (role, action, res_type).
  - Support a self-scoped grant (role, "self:<action>", res_type): allowed only
    when resource["owner"] == ctx.user_id.
  - Otherwise return False (deny by default).
`grants` is a set of (role, action, resource_type) tuples.
`resource` is a dict with keys "type" and (optionally) "owner".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Set, Tuple


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    roles: frozenset = field(default_factory=frozenset)
    authenticated: bool = True


def authorize(ctx: AuthContext, action: str, resource: Dict[str, str],
              grants: Set[Tuple[str, str, str]]) -> bool:
    # TODO(you): deny by default; check role grants; honor 'self:<action>'
    # ownership. Remove the line below and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_authorize(ctx: AuthContext, action: str, resource: Dict[str, str],
                   grants: Set[Tuple[str, str, str]]) -> bool:
    if not ctx.authenticated:
        return False
    res_type = resource.get("type", "")
    owner = resource.get("owner")
    for role in ctx.roles:
        if (role, action, res_type) in grants:
            return True
        if (role, f"self:{action}", res_type) in grants:
            if owner is not None and owner == ctx.user_id:
                return True
    return False


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    grants: Set[Tuple[str, str, str]] = {
        ("admin", "delete", "account"),
        ("admin", "read", "account"),
        ("user", "self:read", "account"),
        ("user", "self:update", "account"),
    }

    admin = AuthContext("root", frozenset({"admin"}))
    u1 = AuthContext("u1", frozenset({"user"}))
    anon = AuthContext("?", frozenset(), authenticated=False)

    own = {"type": "account", "owner": "u1"}
    other = {"type": "account", "owner": "u2"}

    # unauthenticated always denied
    assert _ref_authorize(anon, "read", own, grants) is False
    # deny by default: user has no 'delete' grant
    assert _ref_authorize(u1, "delete", own, grants) is False
    # brand-new action fails closed
    assert _ref_authorize(u1, "wire_transfer", own, grants) is False
    # ownership: own account yes, other's no (IDOR blocked)
    assert _ref_authorize(u1, "read", own, grants) is True
    assert _ref_authorize(u1, "read", other, grants) is False
    assert _ref_authorize(u1, "update", other, grants) is False
    # admin role grant is not self-scoped: may delete any account
    assert _ref_authorize(admin, "delete", other, grants) is True
    # but admin was never granted wire_transfer
    assert _ref_authorize(admin, "wire_transfer", other, grants) is False


if __name__ == "__main__":
    tests()
    print("All tests passed.")
