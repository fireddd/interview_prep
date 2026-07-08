"""
=============================================================================
Day 16 — Microservice Authorization & Zero-Trust
=============================================================================

Probed at: Amazon, Google (BeyondCorp/zero-trust), Uber, Stripe, Cloudflare,
Netflix, and any systems-design loop that asks "where does authorization happen
in a microservice architecture?"

In a monolith, authN and authZ are one in-process check. Split into services and
a new question appears: WHO authenticates, WHO authorizes, and how does the
end-user's identity travel from the edge to a service five hops deep? This file
teaches the standard answer — the EDGE authenticates, each SERVICE authorizes —
and simulates a request flowing gateway -> serviceA -> serviceB with identity
propagation and a per-service authZ check. The JWT signing/verification runs for
real on the stdlib (HS256); the cross-machine hops are an in-process simulation.

-----------------------------------------------------------------------------
WHERE AUTH HAPPENS (the division of labor)
-----------------------------------------------------------------------------
    Internet                Edge                 Internal mesh
    ────────         ┌──────────────┐      ┌──────────┐   ┌──────────┐
    client  ───────> │  API GATEWAY │ ───> │ serviceA │─> │ serviceB │
    Bearer <opaque>  │              │      │          │   │          │
                     │ AUTHENTICATE │      │AUTHORIZE │   │AUTHORIZE │
                     │ (once, at    │      │(its own  │   │(its own  │
                     │  the edge)   │      │ resource)│   │ resource)│
                     └──────────────┘      └──────────┘   └──────────┘
        the gateway mints a signed         each service RE-CHECKS authZ
        internal identity token            for the action IT performs

  Principle: AUTHENTICATE ONCE at the edge, AUTHORIZE EVERYWHERE. The gateway
  turns an external credential (opaque session/OAuth token) into a short-lived,
  SIGNED internal identity token the mesh can verify cheaply. Every downstream
  service still makes its OWN authorization decision for the resource it owns —
  it does NOT trust that "the gateway let them in" means "they may do this."

-----------------------------------------------------------------------------
LOCAL JWT VALIDATION  vs  TOKEN INTROSPECTION (the core trade-off)
-----------------------------------------------------------------------------
  LOCAL JWT VALIDATION (stateless)
    Service verifies the token's signature with a shared/public key. No network
    hop. FAST and scalable.
      + microseconds, no dependency on an auth server per request
      - can't revoke instantly: a stolen token is valid until it EXPIRES.
        Mitigation: short TTLs + refresh; a revocation/deny list for emergencies.

  TOKEN INTROSPECTION (stateful, RFC 7662)
    Service calls the auth server: "is this token still active?" Central truth.
      + INSTANT revocation, central policy, opaque tokens leak nothing
      - a network hop on (potentially) every request -> latency + a dependency
        Mitigation: short-lived cache of introspection results.

    Rule of thumb: local JWT for hot paths with short TTLs; introspection (or a
    hybrid: JWT + a cached revocation check) when instant revocation matters
    (logout, compromised token, high-value actions).

-----------------------------------------------------------------------------
PROPAGATING END-USER IDENTITY BETWEEN SERVICES
-----------------------------------------------------------------------------
  serviceA calls serviceB "on behalf of" the end user. Two honest options:

  1. FORWARD A SIGNED TOKEN — pass the user's signed identity token along. B
     verifies the SAME signature. Simple; B sees exactly who the user is.
  2. ON-BEHALF-OF (token exchange) — A swaps the user token for a new token
     scoped to "A acting for user U calling B," so B knows BOTH the user and the
     calling service, and the token can't be replayed to service C.

  ANTI-PATTERN (do NOT do this): A sends B a header `X-User-Id: alice` with no
  signature. Any service that can reach B can now IMPERSONATE any user. Identity
  in the mesh must be SIGNED and VERIFIED at each hop — never a bare header.

-----------------------------------------------------------------------------
SERVICE-TO-SERVICE AUTH — mTLS (who is the CALLER?)
-----------------------------------------------------------------------------
  The identity token says who the USER is. mTLS says who the SERVICE is: both
  ends present certificates, so serviceB cryptographically knows the caller is
  serviceA (not an attacker who landed inside the network). A service mesh
  (Istio/Linkerd) issues per-service certs and rotates them automatically.

  Real mTLS needs RSA/ECDSA certs — NOT doable on the pure stdlib. Below we
  SIMULATE the guarantee: each service has an identity and the "channel" carries
  a verified caller identity, so authZ can gate on "who called me."

-----------------------------------------------------------------------------
ZERO-TRUST (the mindset tying it together)
-----------------------------------------------------------------------------
  "Never trust, always verify." There is NO trusted internal network. Being
  inside the perimeter grants NOTHING. Every hop verifies:
    - the USER's identity (signed token, verified each hop)
    - the SERVICE's identity (mTLS)
    - the AUTHORIZATION for THIS action on THIS resource (per service)
  and applies LEAST PRIVILEGE (each service token can do only what it needs).
  Contrast: the old "castle-and-moat" model authenticated at the edge and then
  trusted everything inside — one breached host owned the whole mesh.

-----------------------------------------------------------------------------
SECURE DEFAULT (the rule this file teaches)
-----------------------------------------------------------------------------
NO IMPLICIT NETWORK TRUST. Every service INDEPENDENTLY verifies the signed
user identity and makes its OWN deny-by-default authZ decision. A bare,
unsigned identity header is rejected.

  Attack prevented: LATERAL MOVEMENT / IDENTITY SPOOFING. An attacker who
  compromises one internal host cannot call downstream services as an arbitrary
  user, because every hop re-verifies a signed identity and re-authorizes.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Where does authorization happen in a microservice architecture?"
A: Authenticate ONCE at the edge (gateway turns the external token into a signed
   internal identity token); AUTHORIZE in EACH service for the resource it owns.
   Services never trust "the gateway let them in."

Q: "Local JWT validation vs token introspection?"
A: Local JWT = verify signature in-process: fast, stateless, but can't revoke
   before expiry (use short TTLs). Introspection = ask the auth server if the
   token is active: instant revocation and central policy, but a network hop.
   Hybrid: JWT + a cached revocation/deny list.

Q: "How do you propagate the end-user identity between services?"
A: Forward the SIGNED token and re-verify it each hop, or do an on-behalf-of
   token exchange so the callee sees both user and calling service. NEVER a bare
   X-User-Id header — that's spoofable.

Q: "What is zero-trust?"
A: No implicit trust from network location. Verify every hop (user via signed
   token, service via mTLS), authorize per service, least privilege. One breached
   host does not get to move laterally as anyone it likes.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple


# ============================================================================
# Real HS256 identity token (the gateway mints these; services verify them)
# ============================================================================

def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def mint_identity_token(payload: Dict[str, object], secret: str) -> str:
    """Sign a compact JWS (HS256) — the gateway's signed internal identity token.

    Real crypto: HMAC-SHA256 over base64url(header).base64url(payload). Any
    downstream service with the shared secret can verify it in-process (local
    JWT validation) — no call back to the gateway.
    """
    header = {"alg": "HS256", "typ": "JWT"}
    signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(payload).encode())}"
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


def verify_identity_token(token: str, secret: str, now: int) -> Dict[str, object]:
    """Verify signature + expiry and return the claims. RAISES on any failure.

    - Rejects alg=none (never trust an unsigned token).
    - Constant-time signature compare (hmac.compare_digest) — no timing leak.
    - Enforces exp so a forwarded token can't live forever.
    """
    try:
        h_b64, p_b64, sig_b64 = token.split(".")
    except ValueError as exc:
        raise ValueError("malformed token") from exc
    header = json.loads(_b64url_decode(h_b64))
    if header.get("alg") != "HS256":
        raise ValueError(f"unexpected alg {header.get('alg')!r} (alg=none/confusion rejected)")
    signing_input = f"{h_b64}.{p_b64}"
    expected = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
        raise ValueError("bad signature — token tampered or wrong key")
    claims = json.loads(_b64url_decode(p_b64))
    if "exp" in claims and now >= int(claims["exp"]):
        raise ValueError("token expired")
    return claims


# ============================================================================
# Central token registry — enables INTROSPECTION (instant revocation)
# ============================================================================

class AuthServer:
    """Issues tokens and answers introspection ('is this token still active?').

    Local JWT validation cannot revoke before expiry; introspection can, because
    this central authority is the source of truth. `introspect` is the RFC 7662
    'active' bit. `revoke` flips it — instantly killing a token everywhere that
    introspects, without waiting for exp.
    """

    def __init__(self, secret: str) -> None:
        self._secret = secret
        self._revoked: Set[str] = set()

    def issue(self, payload: Dict[str, object]) -> str:
        return mint_identity_token(payload, self._secret)

    def revoke(self, token: str) -> None:
        self._revoked.add(token)

    def introspect(self, token: str, now: int) -> bool:
        """Return True iff the token is well-signed, unexpired, AND not revoked."""
        if token in self._revoked:
            return False
        try:
            verify_identity_token(token, self._secret, now)
            return True
        except ValueError:
            return False


# ============================================================================
# The mesh: a verified service-to-service channel (mTLS, simulated)
# ============================================================================

@dataclass(frozen=True)
class Channel:
    """A simulated mTLS channel. `caller_service` is the CRYPTOGRAPHICALLY
    verified identity of the calling service (what real mTLS gives you). A
    service authorizes on this — not on a spoofable header.
    """
    caller_service: str


class Service:
    """A microservice that INDEPENDENTLY verifies user identity and authorizes.

    Zero-trust: it does not trust that an upstream service already checked. It
    re-verifies the signed user token every call and makes its own deny-by-
    default decision using its OWN resource policy. It also gates which peer
    services may call it (mTLS caller identity).
    """

    def __init__(self, name: str, secret: str,
                 allowed_callers: Set[str],
                 role_grants: Dict[str, Set[Tuple[str, str]]]) -> None:
        self.name = name
        self._secret = secret
        self._allowed_callers = allowed_callers
        # role -> set of (action, resource) this service permits.
        self._grants = role_grants

    def handle(self, channel: Channel, user_token: str, action: str,
               resource: str, now: int) -> Dict[str, object]:
        """Process a request. Verifies caller (mTLS), user (JWT), then authZ.

        Returns a decision dict. Every failure is a DENY — fail closed. Raises
        PermissionError so a caller can't mistake a deny for a success value.
        """
        # 1. mTLS: is this peer even allowed to call me?
        if channel.caller_service not in self._allowed_callers:
            raise PermissionError(
                f"{self.name}: caller {channel.caller_service!r} not an allowed peer")
        # 2. Re-verify the end-user's SIGNED identity (never trust a bare header).
        claims = verify_identity_token(user_token, self._secret, now)  # raises on bad/expired
        roles = set(claims.get("roles", []))
        # 3. authZ: deny by default; allow only on an explicit role grant.
        for role in roles:
            if (action, resource) in self._grants.get(role, set()):
                return {"service": self.name, "user": claims.get("sub"),
                        "action": action, "resource": resource, "allowed": True}
        raise PermissionError(
            f"{self.name}: user {claims.get('sub')!r} not authorized for {action} {resource}")


class ApiGateway:
    """The edge: AUTHENTICATES the external credential ONCE and mints a signed
    internal identity token. It does NOT make the services' authorization
    decisions — it establishes identity; services authorize.
    """

    def __init__(self, auth_server: AuthServer) -> None:
        self._auth = auth_server

    def authenticate(self, external_credential: Dict[str, object],
                     now: int, ttl: int = 300) -> str:
        """Validate the external credential and issue a short-lived id token.

        Short TTL is the mitigation for local-JWT's 'can't revoke instantly':
        even without introspection, a leaked token dies quickly.
        """
        # (In reality: validate an opaque session / OAuth token here.)
        payload = {
            "sub": external_credential["user_id"],
            "roles": list(external_credential.get("roles", [])),
            "iss": "api-gateway",
            "exp": now + ttl,
        }
        return self._auth.issue(payload)


# ============================================================================
# DEMOS
# ============================================================================

def demo_edge_authn_services_authz() -> None:
    """A request flows gateway -> serviceA -> serviceB; each service authorizes.

    Identity is propagated as the SIGNED token (re-verified each hop). serviceA
    and serviceB each enforce their OWN deny-by-default policy for the resource
    they own — the essence of 'authenticate once, authorize everywhere'.
    """
    SECRET = "mesh-shared-secret"
    now = 1_000_000
    auth = AuthServer(SECRET)
    gateway = ApiGateway(auth)

    # serviceA (orders) may be called by the gateway; serviceB (payments) only by A.
    order_svc = Service(
        "orders", SECRET, allowed_callers={"api-gateway"},
        role_grants={"customer": {("create", "order")}},
    )
    payment_svc = Service(
        "payments", SECRET, allowed_callers={"orders"},
        role_grants={"customer": {("charge", "payment")}},
    )

    # 1. Edge authenticates the user ONCE, mints a signed identity token.
    token = gateway.authenticate({"user_id": "alice", "roles": ["customer"]}, now=now)

    # 2. Gateway -> serviceA. A verifies the token and authorizes 'create order'.
    a_result = order_svc.handle(Channel("api-gateway"), token, "create", "order", now)
    assert a_result["allowed"] is True and a_result["user"] == "alice"

    # 3. serviceA -> serviceB, PROPAGATING the same signed identity. B re-verifies
    #    and makes its OWN authZ decision for 'charge payment'.
    b_result = payment_svc.handle(Channel("orders"), token, "charge", "payment", now)
    assert b_result["allowed"] is True and b_result["user"] == "alice"
    print("[ok] edge authenticates once; orders & payments each authorize")


def demo_no_implicit_network_trust() -> None:
    """Zero-trust: a compromised host cannot spoof identity or skip a hop's authZ."""
    SECRET = "mesh-shared-secret"
    now = 1_000_000
    auth = AuthServer(SECRET)
    gateway = ApiGateway(auth)
    payment_svc = Service(
        "payments", SECRET, allowed_callers={"orders"},
        role_grants={"customer": {("charge", "payment")}},
    )

    good_token = gateway.authenticate({"user_id": "alice", "roles": ["customer"]}, now=now)

    # (a) Wrong caller: an unknown service can't reach payments even with a valid
    #     user token -> mTLS caller check fails (no implicit network trust).
    try:
        payment_svc.handle(Channel("random-internal-host"), good_token, "charge", "payment", now)
        assert False, "should have rejected an unauthorized caller service"
    except PermissionError:
        pass

    # (b) Forged/tampered user token (attacker who lacks the secret) -> rejected.
    forged = mint_identity_token(
        {"sub": "alice", "roles": ["admin"], "exp": now + 300}, secret="attacker-guess")
    try:
        payment_svc.handle(Channel("orders"), forged, "charge", "payment", now)
        assert False, "should reject a token signed with the wrong key"
    except ValueError:
        pass

    # (c) A valid user but WITHOUT the required role -> per-service authZ denies.
    weak_token = gateway.authenticate({"user_id": "bob", "roles": ["guest"]}, now=now)
    try:
        payment_svc.handle(Channel("orders"), weak_token, "charge", "payment", now)
        assert False, "guest should not be able to charge a payment"
    except PermissionError:
        pass
    print("[ok] zero-trust: bad caller, forged token, and missing role all denied")


def demo_local_jwt_vs_introspection() -> None:
    """Local JWT can't revoke before exp; introspection revokes INSTANTLY."""
    SECRET = "mesh-shared-secret"
    now = 1_000_000
    auth = AuthServer(SECRET)
    token = auth.issue({"sub": "alice", "roles": ["customer"], "exp": now + 300})

    # Local validation: signature + exp only. Still valid right after issue.
    claims = verify_identity_token(token, SECRET, now)
    assert claims["sub"] == "alice"

    # The user logs out -> the auth server REVOKES the token.
    auth.revoke(token)

    # Local JWT validation STILL passes — it can't see the revocation (the
    # documented weakness: can't revoke before expiry).
    assert verify_identity_token(token, SECRET, now)["sub"] == "alice"
    # Introspection sees the truth and denies instantly.
    assert auth.introspect(token, now) is False
    print("[ok] local JWT stays valid post-revoke; introspection denies at once")


def demo_expiry_bounds_stolen_token() -> None:
    """Short TTL is the mitigation for local-JWT's revocation gap."""
    SECRET = "mesh-shared-secret"
    now = 1_000_000
    auth = AuthServer(SECRET)
    token = auth.issue({"sub": "alice", "roles": ["customer"], "exp": now + 300})
    assert verify_identity_token(token, SECRET, now)["sub"] == "alice"  # fresh: ok
    # Five minutes later the token is dead even without introspection.
    try:
        verify_identity_token(token, SECRET, now + 301)
        assert False, "expired token must be rejected"
    except ValueError:
        pass
    print("[ok] expiry bounds a stolen/forwarded token's lifetime")


def main() -> None:
    demo_edge_authn_services_authz()
    demo_no_implicit_network_trust()
    demo_local_jwt_vs_introspection()
    demo_expiry_bounds_stolen_token()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - AUTHENTICATE ONCE at the edge, AUTHORIZE EVERYWHERE: the API gateway turns an
#   external credential into a short-lived SIGNED internal identity token; every
#   service still makes its OWN deny-by-default authZ decision for its resource.
# - LOCAL JWT validation is fast and stateless but can't revoke before expiry
#   (mitigate with short TTLs); TOKEN INTROSPECTION asks a central authority and
#   revokes instantly at the cost of a network hop. Hybrids cache introspection.
# - Propagate end-user identity as a SIGNED token re-verified each hop, or via an
#   on-behalf-of token exchange. A bare `X-User-Id` header is spoofable — anyone
#   inside the network could impersonate any user.
# - mTLS answers "which SERVICE is calling me?" (real mTLS needs RSA certs, out
#   of stdlib reach — simulated here as a verified caller identity on the channel).
# - ZERO-TRUST: no implicit network trust. Verify the user (signed token) AND the
#   service (mTLS) AND the authorization at EVERY hop, with least privilege — so a
#   single breached host can't move laterally as an arbitrary user.
# - The secure default is fail-closed: unknown caller, forged/expired token, or
#   missing role all DENY. That is what stops lateral movement and impersonation.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ward & Beyer, "BeyondCorp: A New Approach to Enterprise Security" (;login:,
#   2014) — Google's zero-trust paper: no trusted internal network, verify every
#   request — https://research.google/pubs/pub43231/
# - RFC 7662 — OAuth 2.0 Token Introspection: the "is this token still active?"
#   endpoint behind instant revocation vs local JWT validation —
#   https://www.rfc-editor.org/rfc/rfc7662
# - NIST SP 800-207 — Zero Trust Architecture: the definitive tenets (per-request
#   authZ, least privilege, no implicit trust) — https://csrc.nist.gov/pubs/sp/800/207/final
# - RFC 8693 — OAuth 2.0 Token Exchange: the on-behalf-of flow for propagating a
#   user's identity across service hops — https://www.rfc-editor.org/rfc/rfc8693
# =============================================================================
