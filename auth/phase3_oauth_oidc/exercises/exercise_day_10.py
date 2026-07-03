"""
Exercise — Day 10: OpenID Connect (validate an id_token)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement `validate_id_token`: the relying-party check that turns a raw OIDC
id_token (a real HS256 JWT) into a trusted identity. This is the exact gate that
makes "Log in with Google" safe. Verify signature AND every semantic claim; RAISE
on any failure. A helper `jwt_decode` (real HS256 verification) is provided.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does OIDC add on top of OAuth 2.0, in one sentence?
Q2. id_token vs access_token: which is for the client, which for the API, and
    what must the client do with each?
Q3. WHY IS IT INSECURE to log a user in using a raw OAuth ACCESS TOKEN (skipping
    OIDC/id_token)? Name the failure class.
Q4. The five checks on an id_token — list them and the attack each prevents.
Q5. What is `nonce` for and how does it differ from `state`?

--- ANSWERS ---
A1. OIDC adds AUTHENTICATION: a signed id_token (JWT) with standard identity
    claims (sub/iss/aud/exp/nonce) so the app learns WHO logged in — OAuth alone
    only delegates API access.
A2. The id_token is FOR THE CLIENT: validate its signature + claims locally to
    establish identity. The access_token is FOR THE RESOURCE SERVER/API: treat it
    as opaque and just forward it. Don't send the id_token to an API, or use the
    access token as proof of login.
A3. It's a CONFUSED-DEPUTY / token-substitution failure: an access token is a
    bearer credential for an API, not an identity assertion to your app; it may
    have been minted for a DIFFERENT client and carries no verifiable "who
    authenticated" claim. Anyone with any valid access token could impersonate.
A4. signature (forgery / alg=none), iss == expected issuer (rogue IdP / mix-up),
    aud == your client_id (token substitution / minted for another app), exp not
    past (replay of expired), nonce == the one you sent (id_token replay).
A5. `nonce` binds the ISSUED id_token to THIS login request (the IdP echoes it in
    the token; the client checks it) — replay defense. `state` is CSRF protection
    for the redirect itself. Different parameters, different attacks.

=============================================================================
YOUR TASK — implement `validate_id_token` (fill in the stub)
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json


class IdTokenError(Exception):
    """Raised when an id_token fails validation."""


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def jwt_encode(payload: dict, secret: str) -> str:
    """Real HS256 JWT encoder (provided, for building test tokens)."""
    header = {"alg": "HS256", "typ": "JWT"}
    h = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode())
    p = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()
    return f"{h}.{p}.{_b64url_encode(sig)}"


def jwt_decode(token: str, secret: str) -> dict:
    """Real HS256 verify (provided). RAISES ValueError on bad sig / alg=none."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("malformed JWT")
    h_b64, p_b64, sig_b64 = parts
    header = json.loads(_b64url_decode(h_b64))
    if header.get("alg") != "HS256":
        raise ValueError(f"unexpected alg: {header.get('alg')!r}")
    expected = hmac.new(secret.encode(), f"{h_b64}.{p_b64}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
        raise ValueError("bad signature")
    return json.loads(_b64url_decode(p_b64))


def validate_id_token(token: str, *, secret: str, expected_iss: str,
                      expected_aud: str, expected_nonce: str, now: int) -> dict:
    """Validate an OIDC id_token; RAISE IdTokenError on ANY failure, else return
    the claims dict.

    Checks (in order):
      1. signature/format — via jwt_decode (wrap its ValueError in IdTokenError),
      2. iss == expected_iss,
      3. aud == expected_aud (aud may be a str OR a list containing it),
      4. exp present AND now < exp,
      5. nonce == expected_nonce.
    """
    # TODO(you): implement the five checks, raising IdTokenError with a message.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_validate(token, *, secret, expected_iss, expected_aud, expected_nonce, now):
    try:
        claims = jwt_decode(token, secret)
    except ValueError as exc:
        raise IdTokenError(f"signature/format: {exc}") from exc
    if claims.get("iss") != expected_iss:
        raise IdTokenError("iss mismatch")
    aud = claims.get("aud")
    if not (aud == expected_aud or (isinstance(aud, list) and expected_aud in aud)):
        raise IdTokenError("aud mismatch")
    if "exp" not in claims or now >= claims["exp"]:
        raise IdTokenError("expired")
    if claims.get("nonce") != expected_nonce:
        raise IdTokenError("nonce mismatch")
    return claims


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    SECRET = "idp-secret"
    ISS = "https://idp.example"
    AUD = "my-app"
    NONCE = "nonce-xyz"
    NOW = 1_000_000

    def make(**overrides):
        claims = {"iss": ISS, "sub": "u1", "aud": AUD, "exp": NOW + 100,
                  "nonce": NONCE, "email": "u@example.com"}
        claims.update(overrides)
        return jwt_encode(claims, SECRET)

    good = make()
    assert _ref_validate(good, secret=SECRET, expected_iss=ISS, expected_aud=AUD,
                         expected_nonce=NONCE, now=NOW)["sub"] == "u1"

    def rejects(token, **kw):
        base = dict(secret=SECRET, expected_iss=ISS, expected_aud=AUD,
                    expected_nonce=NONCE, now=NOW)
        base.update(kw)
        try:
            _ref_validate(token, **base)
            return False
        except IdTokenError:
            return True

    assert rejects(good, secret="wrong-secret")            # bad signature
    assert rejects(make(iss="https://evil.example"))       # rogue issuer
    assert rejects(make(aud="other-app"))                  # token substitution
    assert rejects(good, now=NOW + 101)                    # expired
    assert rejects(make(nonce="stale"))                    # id_token replay
    # aud as a list containing our client_id is accepted.
    assert _ref_validate(make(aud=[AUD, "x"]), secret=SECRET, expected_iss=ISS,
                         expected_aud=AUD, expected_nonce=NONCE, now=NOW)

    # If the learner filled the stub, it must match the reference.
    try:
        assert validate_id_token(good, secret=SECRET, expected_iss=ISS,
                                 expected_aud=AUD, expected_nonce=NONCE,
                                 now=NOW)["sub"] == "u1"
        threw = False
        try:
            validate_id_token(make(aud="other"), secret=SECRET, expected_iss=ISS,
                              expected_aud=AUD, expected_nonce=NONCE, now=NOW)
        except IdTokenError:
            threw = True
        assert threw
        print("[ok] your validate_id_token matches the reference")
    except NotImplementedError:
        print("[skip] validate_id_token stub not implemented yet")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
