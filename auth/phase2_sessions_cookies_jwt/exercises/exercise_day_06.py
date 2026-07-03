"""
Exercise — Day 06: JWT (JSON Web Tokens)

Implement REAL HS256 encode/verify on the stdlib. The whole grade is in the
VERIFY function: it must reject a tampered token, an alg=none forgery, and an
expired token — while accepting a genuine one.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What exactly does the HS256 signature cover — the payload, or something
    else? Is the payload encrypted?
Q2. Why is RS256 preferable to HS256 when many independent services must verify
    the same tokens?
Q3. What is the alg=none attack, and what single verifier rule stops it?
Q4. Describe RS256/HS256 KEY CONFUSION. What is the root mistake in the verifier
    that enables it?
Q5. (Attack/insecurity) A verifier checks the signature but never looks at exp.
    What attack does that enable, and what's the fix?

--- ANSWERS ---
A1. It covers the SIGNING INPUT = "<base64url(header)>.<base64url(payload)>",
    i.e. header+payload together. The payload is base64url JSON — READABLE, not
    encrypted. A JWT is signed, not encrypted; never put secrets in it.
A2. With HS256 every verifier needs the shared secret, and anyone holding it can
    also MINT tokens. RS256 splits keys: the auth server signs with the private
    key, services verify with the public key and cannot forge — safe across a
    trust boundary.
A3. An attacker sets header alg="none" with an empty signature; a verifier that
    trusts the header's alg accepts the unsigned, forged token. Fix: the verifier
    PINS the expected algorithm and rejects anything else (including "none").
A4. The server expects RS256 and verifies with the RSA PUBLIC key. The attacker
    submits an HS256 token, HMAC-signed using that public key as the secret. A
    verifier that reads the algorithm FROM THE TOKEN then HMAC-verifies with the
    public value and accepts the forgery. Root mistake: letting header.alg pick
    the verification path instead of pinning it server-side.
A5. A leaked/old token is valid forever and can be replayed indefinitely. Fix:
    require an exp claim and reject tokens whose exp is in the past.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time


class JWTError(Exception):
    pass


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


def jwt_encode(payload: dict, secret: str) -> str:
    # TODO(you): build {"alg":"HS256","typ":"JWT"}, base64url header+payload,
    # sign HMAC-SHA256 over "<header_b64>.<payload_b64>", return the 3-part token.
    raise NotImplementedError


def jwt_decode(token: str, secret: str, now: float | None = None) -> dict:
    # TODO(you): split into 3 parts; PIN alg=HS256 (reject none/others);
    # recompute + constant-time compare the signature; require exp and reject if
    # expired. Raise JWTError on any failure; return the claims on success.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_encode(payload: dict, secret: str) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    h = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode())
    p = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()
    return f"{h}.{p}.{_b64url_encode(sig)}"


def _ref_decode(token: str, secret: str, now: float | None = None) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise JWTError("malformed")
    h, p, s = parts
    try:
        header = json.loads(_b64url_decode(h))
        payload = json.loads(_b64url_decode(p))
    except (ValueError, json.JSONDecodeError) as exc:
        raise JWTError("bad base64/json") from exc
    if header.get("alg") != "HS256":                    # kills none + confusion
        raise JWTError("unexpected alg")
    expected = _b64url_encode(
        hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(s, expected):            # constant-time
        raise JWTError("bad signature")
    current = time.time() if now is None else now
    if "exp" not in payload:
        raise JWTError("missing exp")
    if current >= float(payload["exp"]):
        raise JWTError("expired")
    return payload


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    secret = "s3cr3t"

    # round-trip
    tok = _ref_encode({"sub": "u1", "exp": 2_000_000}, secret)
    assert tok.count(".") == 2
    assert _ref_decode(tok, secret, now=1_000)["sub"] == "u1"

    # TAMPER: rewrite payload, keep signature -> rejected
    h, p, s = tok.split(".")
    forged_p = _b64url_encode(json.dumps({"sub": "admin", "exp": 2_000_000}).encode())
    try:
        _ref_decode(f"{h}.{forged_p}.{s}", secret, now=1_000)
        raise AssertionError("tamper must be rejected")
    except JWTError:
        pass

    # wrong key rejected
    try:
        _ref_decode(tok, "wrong", now=1_000)
        raise AssertionError("wrong key must be rejected")
    except JWTError:
        pass

    # alg=none forgery rejected
    nh = _b64url_encode(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    np = _b64url_encode(json.dumps({"sub": "admin", "exp": 2_000_000}).encode())
    try:
        _ref_decode(f"{nh}.{np}.", secret, now=1_000)
        raise AssertionError("alg=none must be rejected")
    except JWTError:
        pass

    # expired rejected; valid window accepted
    try:
        _ref_decode(tok, secret, now=3_000_000)
        raise AssertionError("expired must be rejected")
    except JWTError:
        pass
    assert _ref_decode(tok, secret, now=1_999_999)["sub"] == "u1"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
