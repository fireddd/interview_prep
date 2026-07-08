"""
=============================================================================
Day 1 — Authentication vs Authorization & the Threat Model
=============================================================================

Probed at: Okta, Auth0, Google, Amazon, Stripe, Cloudflare, and every backend
SWE loop that touches user accounts.

This is the vocabulary lesson the rest of the track stands on. Get the two words
straight, learn WHERE auth sits in a request, and name the actors and attacks
you are defending against. Everything here runs for real on the stdlib — the
`authorize()` helper is a tiny, testable policy engine.

-----------------------------------------------------------------------------
THE TWO WORDS PEOPLE CONFLATE
-----------------------------------------------------------------------------
- AUTHENTICATION (authN) = "who ARE you?" — proving IDENTITY. You present
  credentials (a password, a token, a client cert) and the system decides
  whether to believe the claimed identity. Output: an authenticated principal.
- AUTHORIZATION (authZ) = "what are you ALLOWED to do?" — checking PERMISSIONS
  of an already-identified principal against an action on a resource. Output:
  allow / deny.

    authN establishes  ->  WHO you are          (identity)
    authZ decides       ->  WHAT you may do      (permissions)

Mnemonic: authN comes first (you cannot check permissions of an unknown user);
authZ comes second, on EVERY request, for EVERY resource. A system can get authN
perfect and still be wide open if authZ is missing (this is "Broken Access
Control", OWASP #1).

-----------------------------------------------------------------------------
CREDENTIALS & FACTORS — what you present to authenticate
-----------------------------------------------------------------------------
A "factor" is a category of evidence. Multi-Factor Auth (MFA) requires >= 2
DIFFERENT categories, so stealing one (a phished password) is not enough.
- SOMETHING YOU KNOW    — password, PIN, security answer.
- SOMETHING YOU HAVE    — phone (TOTP/push), hardware key (FIDO2), client cert.
- SOMETHING YOU ARE     — fingerprint, face (biometric).
Two passwords are NOT two factors (same category). Password + TOTP code IS.

-----------------------------------------------------------------------------
WHERE AUTH SITS IN A REQUEST (the flow)
-----------------------------------------------------------------------------
    Client                      Server (request pipeline)
      |   POST /transfer  +--------------------------------------------+
      |   Authorization:  |  1. Terminate TLS (confidentiality)        |
      |   Bearer <token>  |  2. AUTHENTICATE: validate token ->        |
      | ----------------> |     principal = {user_id, roles}           |
      |                   |  3. AUTHORIZE: may this principal do        |
      |                   |     action=transfer on resource=acct:42?    |
      |                   |  4. If allowed -> business logic            |
      |                   |  5. Audit-log the decision (who/what/when)  |
      |   200 / 403       +--------------------------------------------+
      | <---------------- |
      |                   |  403 = authenticated but NOT authorized
      |                   |  401 = not authenticated (who are you?)

401 vs 403 is a classic gotcha: 401 Unauthorized actually means UNAUTHENTICATED
("re-present credentials"); 403 Forbidden means authenticated but NOT permitted.

-----------------------------------------------------------------------------
THE ACTORS & THREAT MODEL (name your adversary)
-----------------------------------------------------------------------------
Actors: the USER, the SERVER, and the ATTACKER (on the network, at the client,
or with a stolen credential). Threats this track defends against:
- PHISHING            — trick the user into handing over a credential. Defense:
                        MFA, phishing-resistant factors (FIDO2/WebAuthn).
- CREDENTIAL THEFT /
  DB BREACH           — steal the password store. Defense: slow salted password
                        hashing (Day 2) so stolen hashes don't crack.
- REPLAY              — capture a valid message/token and resend it. Defense:
                        nonces, short-lived tokens, TLS, single-use tokens.
- PRIVILEGE
  ESCALATION          — a low-priv user performs a high-priv action. Defense:
                        authZ checks on EVERY request; deny by default.
- USER ENUMERATION    — probe which accounts exist (Day 3). Defense: uniform
                        responses and timing.

-----------------------------------------------------------------------------
SECURE DEFAULT (the rule this file teaches)
-----------------------------------------------------------------------------
DENY BY DEFAULT. authorize() returns False unless an explicit grant matches.
Adding a new action or resource must FAIL CLOSED (no permission => no access),
never fall through to "allow". This is the single design choice that prevents
PRIVILEGE ESCALATION via forgotten checks.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Difference between authentication and authorization?"
A: authN proves identity (who you are); authZ checks permissions (what you may
   do). authN first and once; authZ on every request against action+resource.

Q: "What's the difference between 401 and 403?"
A: 401 = not authenticated (present valid credentials). 403 = authenticated but
   not permitted. Returning 401 for an authZ failure leaks that the resource
   exists to an unauthenticated caller — sometimes 404 is used to hide it.

Q: "Is requiring a password and a security question MFA?"
A: No — both are 'something you know' (one factor). MFA needs two DIFFERENT
   categories, e.g. password + a device-generated TOTP code.

Q: "How do you prevent privilege escalation?"
A: Deny by default, authorize every request against (principal, action,
   resource), keep policy centralized, and audit-log every decision.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Set, Tuple


# --- The authenticated principal (output of authN) --------------------------

@dataclass(frozen=True)
class AuthContext:
    """A principal the system has ALREADY authenticated (authN done).

    Immutable on purpose: nothing downstream should be able to add a role to an
    in-flight request and escalate its own privileges. `user_id` is the proven
    identity; `roles` are the labels authZ decisions are made against.
    `authenticated=False` models an anonymous caller (pre-login).
    """

    user_id: str
    roles: frozenset = field(default_factory=frozenset)
    authenticated: bool = True


# --- The policy: (role, action, resource_type) grants -----------------------

class Policy:
    """A tiny deny-by-default authorization policy (RBAC-style).

    A grant is a (role, action, resource_type) triple. authorize() allows an
    action only if SOME role the principal holds has an explicit matching grant.
    No grant => deny. This is the fail-closed property that stops privilege
    escalation via forgotten checks.
    """

    def __init__(self) -> None:
        self._grants: Set[Tuple[str, str, str]] = set()

    def grant(self, role: str, action: str, resource_type: str) -> None:
        self._grants.add((role, action, resource_type))

    def is_granted(self, role: str, action: str, resource_type: str) -> bool:
        return (role, action, resource_type) in self._grants


def authorize(ctx: AuthContext, action: str, resource: Dict[str, str],
              policy: Policy) -> bool:
    """Return True iff `ctx` may perform `action` on `resource`.

    DENY BY DEFAULT. Requires: (1) the caller is authenticated at all, and
    (2) some role the caller holds is explicitly granted (action, resource
    type). Ownership rule: 'self'-scoped grants additionally require the
    resource's owner to be the caller, so user A cannot act on user B's object.

    This is authZ; it assumes authN already produced `ctx`. Keeping it a pure
    function of (ctx, action, resource, policy) makes it trivially testable.
    """
    if not ctx.authenticated:
        return False  # can't authorize an unknown principal (would be a 401)
    resource_type = resource.get("type", "")
    owner = resource.get("owner")
    for role in ctx.roles:
        if policy.is_granted(role, action, resource_type):
            return True
        # A 'self:<action>' grant lets a user act only on resources they OWN.
        if policy.is_granted(role, f"self:{action}", resource_type):
            if owner is not None and owner == ctx.user_id:
                return True
    return False


# --- Demos ------------------------------------------------------------------

def _build_policy() -> Policy:
    p = Policy()
    # An admin may delete any account; a user may only read/update THEIR OWN.
    p.grant("admin", "delete", "account")
    p.grant("admin", "read", "account")
    p.grant("user", "self:read", "account")
    p.grant("user", "self:update", "account")
    return p


def demo_authn_precedes_authz() -> None:
    """authZ is meaningless without authN: an anonymous caller is always denied."""
    policy = _build_policy()
    anon = AuthContext(user_id="?", roles=frozenset(), authenticated=False)
    resource = {"type": "account", "owner": "u1"}
    assert authorize(anon, "read", resource, policy) is False
    print("[ok] unauthenticated caller denied (401 territory, not 403)")


def demo_deny_by_default() -> None:
    """No grant means no access — the fail-closed default."""
    policy = _build_policy()
    user = AuthContext(user_id="u1", roles=frozenset({"user"}))
    # 'user' has no grant for 'delete' at all -> denied.
    assert authorize(user, "delete", {"type": "account", "owner": "u1"},
                     policy) is False
    # A brand-new action nobody was granted also fails closed.
    assert authorize(user, "wire_transfer", {"type": "account", "owner": "u1"},
                     policy) is False
    print("[ok] deny-by-default: ungranted actions fail closed")


def demo_ownership_stops_escalation() -> None:
    """A user may act on their OWN account but not someone else's.

    Attack prevented: PRIVILEGE ESCALATION / IDOR (Insecure Direct Object
    Reference) — user u1 tampering the id to touch u2's account is denied.
    """
    policy = _build_policy()
    u1 = AuthContext(user_id="u1", roles=frozenset({"user"}))
    own = {"type": "account", "owner": "u1"}
    other = {"type": "account", "owner": "u2"}
    assert authorize(u1, "read", own, policy) is True       # own account: ok
    assert authorize(u1, "read", other, policy) is False    # u2's account: no
    assert authorize(u1, "update", other, policy) is False  # no cross-user write
    print("[ok] ownership check blocks IDOR / horizontal privilege escalation")


def demo_role_grants() -> None:
    """An admin's role carries broader grants than a plain user's."""
    policy = _build_policy()
    admin = AuthContext(user_id="root", roles=frozenset({"admin"}))
    victim = {"type": "account", "owner": "u2"}
    # Admin may delete any account (explicit role grant, not self-scoped).
    assert authorize(admin, "delete", victim, policy) is True
    # But the same admin was never granted 'wire_transfer' -> still denied.
    assert authorize(admin, "wire_transfer", victim, policy) is False
    print("[ok] role grants widen access without opening everything")


def main() -> None:
    demo_authn_precedes_authz()
    demo_deny_by_default()
    demo_ownership_stops_escalation()
    demo_role_grants()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - authN answers "who are you?" (identity, once, up front); authZ answers "what
#   may you do?" (permissions, on EVERY request against action + resource). You
#   can nail authN and still be breached if authZ is missing (Broken Access
#   Control, OWASP #1).
# - MFA means >= 2 DIFFERENT factor categories (know / have / are). Two passwords
#   are one factor; password + TOTP is two. That's what defeats phishing a
#   single credential.
# - 401 = unauthenticated (present credentials); 403 = authenticated but not
#   permitted. Mixing them up leaks resource existence.
# - Threat model first: name the actors (user, server, attacker) and the attacks
#   (phishing, credential theft/breach, replay, privilege escalation, user
#   enumeration) so each later defense maps to a named threat.
# - DENY BY DEFAULT is the load-bearing choice: authorize() grants only on an
#   explicit match and fails closed on anything new — that is what stops
#   privilege escalation and IDOR via a forgotten check.
# - Keep authZ a pure function of (principal, action, resource, policy): central,
#   testable, and auditable — every allow/deny is one code path you can log.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP Authorization Cheat Sheet — deny-by-default, enforce authZ on
#   every request, and the RBAC/ABAC patterns behind this policy engine —
#   https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
# - OWASP Top 10 A01:2021 Broken Access Control — the #1 web risk that
#   missing or forgotten authZ checks cause —
#   https://owasp.org/Top10/A01_2021-Broken_Access_Control/
# - OWASP Threat Modeling Cheat Sheet — how to name actors/adversaries
#   and map each defense to a threat, exactly as this lesson does —
#   https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html
# =============================================================================
