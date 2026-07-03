"""
Exercise — Day 13: Service Accounts, mTLS & Workload Identity

Read content/day_13_service_accounts_mtls_workload_identity.py first.

SIMULATION NOTICE: real mTLS/SPIFFE certs use RSA/ECDSA the stdlib can't do. The
CA "signature" here is SIMULATED with HMAC. The verify flow and identity
extraction are faithful; only the signature primitive is swapped.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is a service account and how does it differ from a user account?
Q2. ATTACK / why-insecure: what is the specific danger of a downloaded, long-
    lived service-account JSON key, and what should you use instead?
Q3. In mTLS, where does the server get the client's identity from, and what does
    "mutual" add over ordinary (server-only) TLS?
Q4. What is a SPIFFE ID / SVID, and why are short-lived workload tokens safer
    than a stored static key?
Q5. A workload token is leaked to an attacker's laptop. Why is the blast radius
    small compared to leaking a service-account JSON key?

--- ANSWERS ---
A1. A service account is an identity for CODE, not a person: no interactive
    login, no MFA, authenticates with a key or platform-issued token, and is
    scoped to least privilege and auditable. A user account is for a human.
A2. A downloaded JSON key is a long-lived BEARER private key that typically
    never expires. It leaks into git, CI, env vars, and laptops, granting
    durable, silent access; rotation is manual and often skipped. Prefer
    WORKLOAD IDENTITY (no stored key — the platform mints short-lived tokens);
    if a key is unavoidable, scope + rotate + keep TTL short.
A3. Identity is the SUBJECT of the CA-signed CLIENT certificate — cryptographic,
    not a copyable bearer string. "Mutual" means BOTH sides present and verify a
    cert, so the server authenticates the client (blocks unauthenticated/
    impersonating clients) AND the client authenticates the server (blocks a
    rogue server).
A4. A SPIFFE ID is a URI identity (spiffe://trust-domain/...) for a workload; an
    SVID is the short-lived, auto-rotated cert/JWT that carries it. Short-lived
    tokens mean there's no durable secret to steal and a leak expires in minutes.
A5. The token expires in minutes and is bound to the attested workload, so it's
    useless once exfiltrated; a JSON key is long-lived and reusable indefinitely
    from anywhere until someone notices and manually rotates it.

=============================================================================
TASK
=============================================================================
Implement a SIMULATED Certificate Authority and mutual-TLS verification:

  CA.issue(subject)  -> Certificate(subject, signature=HMAC(ca_secret, subject))
  CA.verify(cert)    -> compare_digest(HMAC(ca_secret, cert.subject), cert.sig)
  mutual_handshake(ca, client_cert, server_cert) -> (client_subject, server_subject)
        must RAISE PermissionError if EITHER cert isn't signed by `ca`.

Fill the stubs, then run this file: tests() must pass and exit 0.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass


@dataclass
class Certificate:
    subject: str
    signature: str


class CA:
    def __init__(self) -> None:
        self._secret = secrets.token_bytes(32)

    def issue(self, subject: str) -> Certificate:
        # TODO(you): return a Certificate whose signature is HMAC(secret, subject)
        raise NotImplementedError

    def verify(self, cert: Certificate) -> bool:
        # TODO(you): recompute the signature and compare_digest
        raise NotImplementedError


def mutual_handshake(ca: "CA", client_cert: Certificate,
                     server_cert: Certificate) -> tuple[str, str]:
    # TODO(you): verify BOTH certs against ca; raise PermissionError if either
    #            fails; else return (client_cert.subject, server_cert.subject)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefCA:
    def __init__(self) -> None:
        self._secret = secrets.token_bytes(32)

    def _sign(self, subject: str) -> str:
        return hmac.new(self._secret, subject.encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def issue(self, subject: str) -> Certificate:
        return Certificate(subject, self._sign(subject))

    def verify(self, cert: Certificate) -> bool:
        return hmac.compare_digest(self._sign(cert.subject), cert.signature)


def _ref_handshake(ca: "_RefCA", client_cert: Certificate,
                   server_cert: Certificate) -> tuple[str, str]:
    if not ca.verify(server_cert):
        raise PermissionError("server cert not signed by trusted CA")
    if not ca.verify(client_cert):
        raise PermissionError("client cert not signed by trusted CA")
    return client_cert.subject, server_cert.subject


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    ca = _RefCA()
    rogue = _RefCA()

    client = ca.issue("svc://payments")
    server = ca.issue("svc://ledger")

    # Happy path: identities come from the verified certs.
    cid, sid = _ref_handshake(ca, client, server)
    assert cid == "svc://payments" and sid == "svc://ledger"

    # A cert from an untrusted CA is rejected (impersonation blocked).
    forged = rogue.issue("svc://payments")
    for bad in ((forged, server), (client, rogue.issue("svc://ledger"))):
        raised = False
        try:
            _ref_handshake(ca, *bad)
        except PermissionError:
            raised = True
        assert raised, "handshake must reject certs not signed by our CA"

    # A tampered subject invalidates the signature.
    tampered = Certificate("svc://admin", client.signature)
    assert ca.verify(tampered) is False

    # If the learner filled the stubs, verify their CA/handshake behave.
    try:
        lca = CA()
        c = lca.issue("svc://a")
        s = lca.issue("svc://b")
        assert lca.verify(c) is True
        assert mutual_handshake(lca, c, s) == ("svc://a", "svc://b")
        raised = False
        try:
            mutual_handshake(lca, CA().issue("svc://a"), s)
        except PermissionError:
            raised = True
        assert raised
    except NotImplementedError:
        pass  # stubs not filled yet


if __name__ == "__main__":
    tests()
    print("All tests passed.")
