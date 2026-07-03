"""
Exercise — Day 09: OAuth 2.0 Grant Types & PKCE (the headline)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the two pieces of PKCE that matter, using REAL crypto:
  1. `code_challenge_from_verifier` — derive the S256 challenge the client sends
     up front: BASE64URL( SHA256( ASCII(verifier) ) ), '=' stripped.
  2. `verify_pkce` — the authorization server's exchange-time check: recompute
     the challenge from the presented verifier and compare in CONSTANT TIME.

Then wire the AS check so a code redeemed with the wrong verifier is rejected.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What are `code_verifier` and `code_challenge`, and what is the relationship
    between them for method S256?
Q2. WHY DOES PKCE EXIST — which specific attack does it defeat, and how? (This is
    the "why is X secure" question.)
Q3. What is the `state` parameter for, and how is it different from PKCE?
Q4. Why is method "plain" weaker than "S256"?
Q5. Which grant type would you use for (a) a mobile app login, (b) a nightly
    backend-to-backend batch job, (c) a smart TV — and why NOT the implicit or
    password grants for (a)?

--- ANSWERS ---
A1. The verifier is a high-entropy random secret the client keeps. The challenge
    is BASE64URL(SHA256(verifier)) (for S256). The client sends the challenge on
    /authorize and reveals the verifier only at /token; the AS ties the code to
    the challenge and recomputes it from the verifier at exchange.
A2. PKCE defeats AUTHORIZATION CODE INTERCEPTION. On mobile a malicious app can
    register the same redirect URI and grab the code from the redirect. Without
    PKCE it could redeem the code. With PKCE, redemption also requires the
    verifier — which never left the legitimate client — so the stolen code is
    useless. It binds the code to the client that started the flow.
A3. `state` is a CSRF nonce for the redirect: the client generates it, the AS
    echoes it, and the client verifies the callback returns the same value —
    proving the callback answers a request the client started. PKCE protects the
    CODE EXCHANGE; state protects the CALLBACK. Different attacks, both needed.
A4. With "plain" the challenge equals the verifier, so anyone who sees the
    challenge (it travels in the authorize URL) learns the verifier and can
    redeem an intercepted code. S256 sends only the SHA-256 hash; the verifier
    pre-image stays secret.
A5. (a) Authorization Code + PKCE — public client, keeps the token out of the
    URL and binds the code. NOT implicit (token leaks in the URL fragment) and
    NOT password (the app would handle the user's real password, defeating
    OAuth). (b) Client Credentials — no user/browser, service authenticates as
    itself. (c) Device Authorization grant — show a code, approve on a phone,
    poll for the token.

=============================================================================
YOUR TASK — implement the two stubs
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


def code_challenge_from_verifier(verifier: str) -> str:
    """Return the S256 code_challenge: base64url(sha256(verifier)) with '=' stripped.

    Use hashlib.sha256 over the ASCII-encoded verifier, then
    base64.urlsafe_b64encode, then strip trailing '='.
    """
    # TODO(you): implement the S256 derivation.
    raise NotImplementedError


def verify_pkce(verifier: str, challenge: str) -> bool:
    """AS-side S256 check: recompute the challenge from `verifier` and compare
    to `challenge` in CONSTANT TIME (hmac.compare_digest). Return bool.
    """
    # TODO(you): implement using code_challenge_from_verifier + compare_digest.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _ref_verify(verifier: str, challenge: str) -> bool:
    return hmac.compare_digest(_ref_challenge(verifier), challenge)


def _make_verifier() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # RFC 7636 Appendix B test vector: this pins the real SHA-256 derivation.
    rfc_verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    rfc_challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert _ref_challenge(rfc_verifier) == rfc_challenge

    # Correct verifier verifies; a different one does not (interception defense).
    v = _make_verifier()
    c = _ref_challenge(v)
    assert _ref_verify(v, c) is True
    assert _ref_verify(_make_verifier(), c) is False

    # Simulated exchange: a code redeemed with the wrong verifier is rejected.
    def redeem(presented_verifier: str, bound_challenge: str) -> str:
        if not _ref_verify(presented_verifier, bound_challenge):
            raise PermissionError("PKCE failed")
        return "access-token"

    bound = _ref_challenge(v)
    assert redeem(v, bound) == "access-token"
    stolen_code_wrong_verifier = False
    try:
        redeem(_make_verifier(), bound)
    except PermissionError:
        stolen_code_wrong_verifier = True
    assert stolen_code_wrong_verifier

    # If the learner filled the stubs, they must match the reference behavior.
    try:
        assert code_challenge_from_verifier(rfc_verifier) == rfc_challenge
        assert verify_pkce(v, c) is True
        assert verify_pkce(_make_verifier(), c) is False
        print("[ok] your PKCE implementation matches the reference & RFC vector")
    except NotImplementedError:
        print("[skip] PKCE stubs not implemented yet")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
