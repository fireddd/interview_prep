"""
=============================================================================
Day 13 — Service Accounts, mTLS & Workload Identity
=============================================================================

Probed at: Google, Amazon/AWS, HashiCorp-style, Cloudflare, Uber.

How do NON-HUMAN identities (a service, a pod, a Lambda) authenticate to other
services? Three layers, moving from "a secret you hold" to "an identity the
platform vouches for":

    API key / static secret   →   mTLS certificate   →   workload identity
    (you store a secret)          (you hold a signed      (platform mints a
                                   cert + private key)      short-lived token,
                                                            you store NOTHING)

IMPORTANT — SIMULATION NOTICE: real mTLS and SPIFFE certs use RSA/ECDSA
asymmetric signatures, which the Python stdlib cannot do. So the certificate
signing/verification below is SIMULATED with HMAC standing in for "the CA's
signature" — clearly labeled. The PROTOCOL STEPS (who signs what, who verifies
what, what identity is extracted) are faithful; only the signature primitive is
swapped. Everything about the *flow* transfers; do not ship this HMAC-as-CA.

-----------------------------------------------------------------------------
PART 1 — SERVICE ACCOUNTS (non-human identity)
-----------------------------------------------------------------------------
A service account is an identity for CODE, not a person. Properties:
  - No password / no MFA / no interactive login — it authenticates with a key.
  - SCOPED to least privilege (this job may read bucket X, nothing else).
  - Owned/auditable — every action is attributable to the account.

THE DANGER interviewers love: LONG-LIVED JSON KEY FILES.
  A downloaded service-account key (a private key in a JSON file) is a bearer
  secret that often NEVER EXPIRES and gets copied into env vars, CI, laptops,
  and — infamously — committed to git. One leak = durable, silent access.
  ATTACK PREVENTED by avoiding them: credential theft / long-lived compromise.
  SECURE DEFAULT: prefer workload identity (Part 3) so there is no stored key;
  if you must use a key, scope it, rotate it, and never let it be long-lived.

-----------------------------------------------------------------------------
PART 2 — mUTUAL TLS (mTLS)
-----------------------------------------------------------------------------
Normal TLS: only the SERVER proves who it is (its cert). mTLS: the CLIENT ALSO
presents a cert, so BOTH sides authenticate. Identity comes FROM THE CERT — no
passwords or tokens on the wire.

FLOW (both sides hold a cert signed by a trusted CA):

    client                                            server
      |  ClientHello                                    |
      |<─ ServerHello + SERVER CERT ────────────────────|
      |  verify server cert against CA  ✓               |
      |─ CLIENT CERT ──────────────────────────────────>|
      |                                    verify client cert against CA ✓
      |                                    identity := client cert's subject
      |<────────── encrypted app data ─────────────────>|

    Identity = the SUBJECT (e.g. CN "svc://payments") in the client cert, which
    only the CA could have signed. No shared secret is transmitted.
    ATTACK PREVENTED: impersonation & unauthenticated clients — you cannot talk
    to the service without a cert the CA signed; a stolen bearer token alone is
    useless. Mutual auth also blocks a rogue server (client verifies too).

-----------------------------------------------------------------------------
PART 3 — SPIFFE / SVID & CLOUD WORKLOAD IDENTITY
-----------------------------------------------------------------------------
SPIFFE gives every workload a URI identity: `spiffe://trust-domain/ns/payments`.
An SVID is the short-lived cert (or JWT) carrying that ID, auto-rotated by the
platform (SPIRE / a service mesh). The workload never handles a long-lived key.

CLOUD WORKLOAD IDENTITY (GCP Workload Identity, AWS IAM Roles for pods/EC2):
the platform ATTESTS the workload (it knows this pod is running as service
account S / this EC2 has role R) and hands it a SHORT-LIVED token on demand.

FLOW:

    workload ──"who am I?"──> platform metadata/identity endpoint
             <── short-lived token (mints fresh, expires in minutes) ──
    workload ── token ──> target service ── validates token ──> allow

    SECURE DEFAULT: NO stored secret anywhere. The credential lives for minutes
    and is bound to the attested workload. A leaked token expires almost
    immediately and can't be exfiltrated to a laptop for later use.
    ATTACK PREVENTED: long-lived key theft (there is no key), and blast radius
    of any leak is bounded to the token's short TTL.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How do two microservices authenticate to each other?"
   → mTLS (identity from the client cert, usually via a service mesh) or short-
     lived signed tokens. Avoid shared static secrets between services.
Q: "What's wrong with a downloaded service-account JSON key?"
   → It's a long-lived bearer secret with no expiry; it leaks into git/CI/env
     and grants durable access. Prefer workload identity; if unavoidable, scope
     + rotate + short TTL.
Q: "What does mTLS give you that a bearer token doesn't?"
   → Both parties authenticate; identity is cryptographically bound to a CA-
     signed cert, not a copyable string. A stolen token alone won't get you in.
Q: "What is SPIFFE/SVID?"
   → A standard workload identity (spiffe:// URI) delivered as a short-lived,
     auto-rotated cert/JWT (the SVID) — machine identity without static keys.
Q: "Why short-lived credentials?"
   → They shrink the blast radius: a leaked token is worthless in minutes, and
     there is no durable key to steal.
=============================================================================
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Optional


# =========================================================================
# PART 1 — SERVICE ACCOUNTS
# =========================================================================

@dataclass
class ServiceAccount:
    """A non-human identity: a name, its scopes, and no interactive login."""
    name: str                     # e.g. "svc://payments"
    scopes: tuple                 # least-privilege permissions
    # A long-lived key is DANGEROUS; we model whether one exists so we can warn.
    has_long_lived_key: bool = False

    def can(self, scope: str) -> bool:
        return scope in self.scopes


def audit_service_account(sa: ServiceAccount) -> list[str]:
    """Return security findings for a service account (a mini-linter).

    Names the risks interviewers expect you to catch.
    """
    findings = []
    if sa.has_long_lived_key:
        findings.append("LONG_LIVED_KEY: prefer workload identity / short-lived "
                        "tokens; a static key file leaks and never expires")
    if "*" in sa.scopes or "admin" in sa.scopes:
        findings.append("OVERBROAD_SCOPE: violates least privilege")
    return findings


# =========================================================================
# PART 2 — mTLS  (SIMULATED — HMAC stands in for the CA's RSA signature)
# =========================================================================
# A real CA signs certs with RSA/ECDSA. The stdlib can't do RSA, so here the CA
# "signs" a cert body with HMAC over a CA secret. The VERIFY step and the
# identity extraction mirror real mTLS; only the signature primitive differs.

@dataclass
class Certificate:
    """A toy X.509-ish cert: a subject (the identity) + the CA's signature."""
    subject: str                  # the identity, e.g. "svc://payments"
    signature: str                # SIMULATED CA signature over the subject


class CertificateAuthority:
    """A CA that issues and verifies certs. SIMULATED signing with HMAC."""

    def __init__(self, name: str = "internal-CA") -> None:
        self.name = name
        # The CA's private signing key. In real life this is an RSA private key.
        self._ca_secret = secrets.token_bytes(32)

    def _sign(self, subject: str) -> str:
        # SIMULATED: HMAC replaces the CA's asymmetric signature.
        return hmac.new(self._ca_secret, subject.encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def issue(self, subject: str) -> Certificate:
        """Issue a cert binding `subject` to a CA signature."""
        return Certificate(subject=subject, signature=self._sign(subject))

    def verify(self, cert: Certificate) -> bool:
        """Verify a cert was signed by THIS CA (constant-time)."""
        expected = self._sign(cert.subject)
        return hmac.compare_digest(expected, cert.signature)


class MutualTLSChannel:
    """SIMULATED mTLS handshake: BOTH peers present a CA-signed cert and each
    verifies the other's before any identity is trusted.
    """

    def __init__(self, ca: CertificateAuthority) -> None:
        self._ca = ca

    def handshake(self, client_cert: Certificate,
                  server_cert: Certificate) -> tuple[str, str]:
        """Both sides verify the peer cert against the CA. Returns the pair of
        authenticated identities (client_subject, server_subject).

        Raises PermissionError if either cert is not CA-signed — that is the
        whole point of MUTUAL auth: a peer without a valid cert is rejected.
        """
        # Client verifies the SERVER's cert (as in ordinary TLS).
        if not self._ca.verify(server_cert):
            raise PermissionError("server cert not signed by trusted CA")
        # Server verifies the CLIENT's cert (the "mutual" part).
        if not self._ca.verify(client_cert):
            raise PermissionError("client cert not signed by trusted CA")
        # Identity is taken FROM the verified certs, not from any token.
        return client_cert.subject, server_cert.subject


# =========================================================================
# PART 3 — WORKLOAD IDENTITY  (SIMULATED token issuance)
# =========================================================================
# The platform attests a workload and mints a SHORT-LIVED token. Token integrity
# is protected with real HMAC here; a real platform would use RS256/asymmetric.

class WorkloadIdentityProvider:
    """SIMULATED platform identity endpoint (à la GCP Workload Identity / IMDS).

    It knows which workloads are attested and issues short-lived tokens on
    demand. No secret is stored on the workload — it just asks and receives.
    """

    def __init__(self, trust_domain: str = "example.internal") -> None:
        self.trust_domain = trust_domain
        self._signing_key = secrets.token_bytes(32)   # platform's token key
        self._attested: dict[str, str] = {}            # workload_id -> spiffe id

    def attest(self, workload_id: str, service_account: str) -> str:
        """Register that `workload_id` runs as `service_account`. Returns its
        SPIFFE ID. In reality this attestation is the platform observing the pod.
        """
        spiffe_id = f"spiffe://{self.trust_domain}/sa/{service_account}"
        self._attested[workload_id] = spiffe_id
        return spiffe_id

    def issue_token(self, workload_id: str, now: int,
                    ttl_seconds: int = 300) -> str:
        """Mint a short-lived token for an attested workload. No stored secret
        on the caller's side — this is the key security win.
        """
        spiffe_id = self._attested.get(workload_id)
        if spiffe_id is None:
            raise PermissionError(f"workload {workload_id!r} is not attested")
        claims = {"sub": spiffe_id, "iat": now, "exp": now + ttl_seconds}
        payload = json.dumps(claims, sort_keys=True).encode("utf-8")
        sig = hmac.new(self._signing_key, payload, hashlib.sha256).hexdigest()
        # token = base64-ish "payload.signature" (kept simple: json.sig)
        return payload.decode("utf-8") + "." + sig

    def validate_token(self, token: str, now: int) -> Optional[str]:
        """Validate a token's signature AND expiry. Returns the SPIFFE identity
        or None. Short TTL means a leaked token is useless within minutes.
        """
        try:
            payload_str, sig = token.rsplit(".", 1)
        except ValueError:
            return None
        payload = payload_str.encode("utf-8")
        expected = hmac.new(self._signing_key, payload,
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, sig):
            return None                       # tampered / wrong issuer
        claims = json.loads(payload_str)
        if now >= claims["exp"]:
            return None                       # expired — short-lived by design
        return claims["sub"]


# =========================================================================
# DEMOS
# =========================================================================

def demo_service_account_least_privilege() -> None:
    sa = ServiceAccount(name="svc://reporting",
                        scopes=("bucket:read",),
                        has_long_lived_key=False)
    assert sa.can("bucket:read") and not sa.can("bucket:write")
    assert audit_service_account(sa) == []          # clean

    risky = ServiceAccount(name="svc://legacy",
                           scopes=("admin",),
                           has_long_lived_key=True)
    findings = audit_service_account(risky)
    assert any("LONG_LIVED_KEY" in f for f in findings)
    assert any("OVERBROAD_SCOPE" in f for f in findings)
    print("[ok] service account: least-privilege check flags long-lived key + "
          "overbroad scope")


def demo_mtls_mutual_verification() -> None:
    ca = CertificateAuthority()
    client_cert = ca.issue("svc://payments")
    server_cert = ca.issue("svc://ledger")
    channel = MutualTLSChannel(ca)

    # Happy path: both certs verify; identities come from the certs.
    client_id, server_id = channel.handshake(client_cert, server_cert)
    assert client_id == "svc://payments"
    assert server_id == "svc://ledger"
    print(f"[ok] mTLS: mutual verify, client={client_id} server={server_id}")


def demo_mtls_rejects_unsigned_client() -> None:
    ca = CertificateAuthority()
    rogue_ca = CertificateAuthority()               # a DIFFERENT, untrusted CA
    server_cert = ca.issue("svc://ledger")
    # Attacker forges a cert from a CA our server does NOT trust.
    forged_client = rogue_ca.issue("svc://payments")
    channel = MutualTLSChannel(ca)

    raised = False
    try:
        channel.handshake(forged_client, server_cert)
    except PermissionError:
        raised = True
    assert raised, "handshake must reject a client cert not signed by our CA"
    print("[ok] mTLS: client cert not signed by trusted CA is rejected "
          "(impersonation blocked)")


def demo_workload_identity_no_stored_secret() -> None:
    idp = WorkloadIdentityProvider(trust_domain="prod.internal")
    spiffe_id = idp.attest(workload_id="pod-abc123",
                           service_account="payments")
    assert spiffe_id == "spiffe://prod.internal/sa/payments"

    # Workload asks for a token at t=1000; it stores NOTHING long-lived.
    token = idp.issue_token("pod-abc123", now=1000, ttl_seconds=300)
    assert idp.validate_token(token, now=1000) == spiffe_id
    assert idp.validate_token(token, now=1200) == spiffe_id     # still valid
    print(f"[ok] workload identity: attested pod gets {spiffe_id} (no stored key)")


def demo_workload_token_expires() -> None:
    idp = WorkloadIdentityProvider()
    idp.attest("pod-xyz", "reporting")
    token = idp.issue_token("pod-xyz", now=1000, ttl_seconds=300)
    # A leaked token is worthless after its short TTL — blast radius bounded.
    assert idp.validate_token(token, now=1000) is not None
    assert idp.validate_token(token, now=1301) is None          # expired
    print("[ok] workload token expires after short TTL (leak blast radius bounded)")


def demo_unattested_workload_denied() -> None:
    idp = WorkloadIdentityProvider()
    raised = False
    try:
        idp.issue_token("pod-not-registered", now=1000)
    except PermissionError:
        raised = True
    assert raised
    print("[ok] unattested workload cannot obtain a token")


def main() -> None:
    demo_service_account_least_privilege()
    demo_mtls_mutual_verification()
    demo_mtls_rejects_unsigned_client()
    demo_workload_identity_no_stored_secret()
    demo_workload_token_expires()
    demo_unattested_workload_denied()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A service account is an identity for CODE: no login/MFA, authenticates with
#   a key or (better) a platform-issued token, scoped to least privilege.
# - LONG-LIVED JSON KEY FILES are the classic footgun: bearer secrets with no
#   expiry that leak into git/CI/env and grant durable access. Avoid them.
# - mTLS = BOTH sides present a CA-signed cert; identity is the client cert's
#   SUBJECT, cryptographically bound and not copyable like a bearer token.
#   Prevents impersonation and rogue servers. (Here the CA signature is
#   SIMULATED with HMAC — real mTLS needs RSA/ECDSA the stdlib can't do.)
# - SPIFFE gives each workload a spiffe:// URI; the SVID is its short-lived,
#   auto-rotated cert/JWT — machine identity without static keys.
# - CLOUD WORKLOAD IDENTITY: the platform attests the workload and mints a
#   SHORT-LIVED token on demand. No stored secret; a leaked token expires in
#   minutes — the blast radius is bounded by the TTL.
# - Trend across the file: move from "a secret you store" to "an identity the
#   platform vouches for and rotates for you." Short-lived + attested wins.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - SPIFFE docs: "SPIFFE Concepts" — how a SPIFFE ID (spiffe:// URI), the SVID
#   (the short-lived cert/JWT), and the trust domain fit together — Part 3 from
#   the source — https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/
# - Google "BeyondProd" whitepaper — Google's service-to-service model: mutual
#   TLS everywhere, per-workload identity, and no trusted internal network —
#   https://cloud.google.com/docs/security/beyondprod
# - RFC 8705 — OAuth 2.0 Mutual-TLS Client Authentication and Certificate-Bound
#   Access Tokens; binds a bearer token to the client cert so a stolen token is
#   useless without the key — https://www.rfc-editor.org/rfc/rfc8705
# =============================================================================
