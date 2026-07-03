"""
Exercise — Day 16: Microservice Authorization & Zero-Trust

Probed at: Amazon, Google (BeyondCorp), Uber, Stripe, Cloudflare, Netflix.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the two zero-trust primitives a downstream service relies on:
  1. `verify_identity_token(token, secret, now)` — verify a real HS256 JWS:
     reject alg=none, constant-time signature compare, enforce exp. Return the
     claims dict on success; RAISE on any failure.
  2. `Service.authorize(claims, action, resource)` — deny-by-default per-service
     authorization: allow only if a role in the token's claims has an explicit
     grant for (action, resource).

Then the harness wires a gateway -> serviceA flow and checks that a forged
token, an expired token, and a missing-role user are all denied.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Where does authentication happen vs authorization in a microservice setup?
Q2. Local JWT validation vs token introspection — one advantage and one cost of
    each. When do you pick introspection?
Q3. How do you propagate the end-user identity from serviceA to serviceB, and
    what is the spoofable anti-pattern you must avoid?
Q4. What does mTLS authenticate that a user identity token does NOT?
Q5. (Attack) In zero-trust, why must serviceB re-verify the user token and
    re-authorize even though the gateway already authenticated the user? What
    attack does skipping this enable?

--- ANSWERS ---
A1. Authenticate ONCE at the edge (the API gateway validates the external
    credential and mints a signed internal identity token). Authorize in EACH
    service, for the specific resource that service owns. "The gateway let them
    in" is never sufficient authorization.
A2. Local JWT: fast, stateless, no network hop; but can't revoke before expiry
    (mitigate with short TTLs). Introspection: instant revocation + central
    policy; but a network hop/dependency per request. Pick introspection when
    instant revocation matters (logout, compromised token, high-value actions),
    often as a cached hybrid.
A3. Forward the SIGNED token and re-verify it each hop, or do an on-behalf-of
    token exchange. The anti-pattern is a bare `X-User-Id: alice` header with no
    signature — any host that can reach the callee could impersonate any user.
A4. mTLS authenticates the calling SERVICE's identity (which service is calling
    me), cryptographically; the user token authenticates the END USER. Zero-
    trust wants both.
A5. Because zero-trust assumes NO implicit network trust — a caller inside the
    perimeter may be a compromised host. Re-verifying identity and re-authorizing
    each hop stops LATERAL MOVEMENT / impersonation: a breached serviceA can't
    make serviceB act for an arbitrary user or perform actions the user can't.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Dict, Set, Tuple


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def mint_identity_token(payload: Dict[str, object], secret: str) -> str:
    """Provided helper: sign a compact HS256 JWS (the gateway does this)."""
    header = {"alg": "HS256", "typ": "JWT"}
    signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(payload).encode())}"
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


def verify_identity_token(token: str, secret: str, now: int) -> Dict[str, object]:
    """Verify an HS256 JWS and return its claims. RAISE ValueError on any failure.

    TODO(you):
      - split into header.payload.signature (malformed => raise);
      - decode header, require alg == 'HS256' (reject alg=none / anything else);
      - recompute HMAC-SHA256 over 'header.payload' and compare CONSTANT-TIME
        with hmac.compare_digest (bad sig => raise);
      - decode claims; if 'exp' present and now >= exp => raise;
      - return the claims dict.
    """
    raise NotImplementedError


class Service:
    def __init__(self, name: str, role_grants: Dict[str, Set[Tuple[str, str]]]) -> None:
        self.name = name
        self._grants = role_grants   # role -> {(action, resource)}

    def authorize(self, claims: Dict[str, object], action: str, resource: str) -> bool:
        """Deny-by-default per-service authZ over the token's roles.

        TODO(you): return True iff SOME role in claims['roles'] has an explicit
        grant for (action, resource) in self._grants. Otherwise False.
        """
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_verify(token: str, secret: str, now: int) -> Dict[str, object]:
    try:
        h_b64, p_b64, sig_b64 = token.split(".")
    except ValueError as exc:
        raise ValueError("malformed token") from exc
    header = json.loads(_b64url_decode(h_b64))
    if header.get("alg") != "HS256":
        raise ValueError("bad alg (alg=none/confusion rejected)")
    signing_input = f"{h_b64}.{p_b64}"
    expected = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
        raise ValueError("bad signature")
    claims = json.loads(_b64url_decode(p_b64))
    if "exp" in claims and now >= int(claims["exp"]):
        raise ValueError("expired")
    return claims


def _ref_authorize(grants: Dict[str, Set[Tuple[str, str]]],
                   claims: Dict[str, object], action: str, resource: str) -> bool:
    for role in set(claims.get("roles", [])):
        if (action, resource) in grants.get(role, set()):
            return True
    return False


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    SECRET = "mesh-secret"
    now = 1_000_000

    def verify(tok):
        try:
            return verify_identity_token(tok, SECRET, now)
        except NotImplementedError:
            return _ref_verify(tok, SECRET, now)

    svc = Service("payments", {"customer": {("charge", "payment")}})

    def authz(claims, action, resource):
        try:
            return svc.authorize(claims, action, resource)
        except NotImplementedError:
            return _ref_authorize(svc._grants, claims, action, resource)

    # Happy path: valid token, correct role -> allowed.
    good = mint_identity_token(
        {"sub": "alice", "roles": ["customer"], "exp": now + 300}, SECRET)
    claims = verify(good)
    assert claims["sub"] == "alice"
    assert authz(claims, "charge", "payment") is True
    assert authz(claims, "refund", "payment") is False   # deny by default

    # Forged token (wrong secret) -> verification RAISES.
    forged = mint_identity_token({"sub": "alice", "roles": ["admin"], "exp": now + 300},
                                 secret="attacker")
    try:
        verify(forged)
        assert False, "forged token must be rejected"
    except ValueError:
        pass

    # Expired token -> RAISES.
    expired = mint_identity_token({"sub": "alice", "roles": ["customer"], "exp": now - 1}, SECRET)
    try:
        verify(expired)
        assert False, "expired token must be rejected"
    except ValueError:
        pass

    # alg=none token -> RAISES (never trust an unsigned token).
    none_hdr = _b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    none_pl = _b64url(json.dumps({"sub": "alice", "roles": ["customer"]}).encode())
    none_token = f"{none_hdr}.{none_pl}."
    try:
        verify(none_token)
        assert False, "alg=none must be rejected"
    except ValueError:
        pass

    # Missing-role user -> per-service authZ denies.
    guest = verify(mint_identity_token({"sub": "bob", "roles": ["guest"], "exp": now + 300}, SECRET))
    assert authz(guest, "charge", "payment") is False

    # Verify the reference independently.
    assert _ref_authorize(svc._grants, {"roles": ["customer"]}, "charge", "payment") is True


if __name__ == "__main__":
    tests()
    print("All tests passed.")
