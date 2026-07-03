"""
Exercise — Day 05: Signed (Stateless) Cookies & CSRF

Implement a tamper-evident signed cookie with real HMAC, plus a CSRF token
check. The security-critical detail is the VERIFY step: constant-time
comparison, and rejecting any tamper.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. A signed cookie is `value|HMAC(secret, value)`. Is the value confidential?
    What property does the signature actually give you?
Q2. Why verify the mac with hmac.compare_digest instead of `==`?
Q3. In one sentence: why are cookie-based sessions uniquely exposed to CSRF?
Q4. Synchronizer-token vs double-submit-cookie: where does the trusted token
    live in each, and what shared assumption makes both work?
Q5. (Attack/insecurity) A dev "signs" cookies as `value + ":" + sha256(value)`
    (a plain hash, no key). Why is this forgeable, and what's the fix?

--- ANSWERS ---
A1. Not confidential — the value is readable (base64, not encrypted). The
    signature gives INTEGRITY/authenticity: the client can't alter the value
    without the server's secret key detecting it.
A2. `==` on strings short-circuits at the first differing byte; the tiny timing
    difference leaks how many leading bytes matched, letting an attacker recover
    a valid mac byte-by-byte. compare_digest runs in constant time.
A3. Browsers AUTO-SEND cookies on every request to a site, including requests
    forged by another origin, so a cross-site request rides the victim's session
    (ambient authority).
A4. Synchronizer: the token is stored SERVER-SIDE in the session (stateful).
    Double-submit: the token is a readable cookie the page copies into a header
    (stateless), and the server checks header == cookie. Both rely on the
    attacker's page being unable to READ your token to echo it back.
A5. A plain hash has no secret — the attacker recomputes sha256 over their forged
    value and produces a matching "signature". Use a KEYED mac: HMAC with a
    server secret, verified with hmac.compare_digest.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def sign_cookie(payload: str, secret: str) -> str:
    # TODO(you): return f"{base64url(payload)}.{hex HMAC-SHA256(secret, payload)}"
    raise NotImplementedError


def verify_cookie(cookie: str, secret: str) -> str:
    # TODO(you): split, recompute the mac, compare in CONSTANT TIME, return the
    # payload or raise ValueError on any tamper/malformed input.
    raise NotImplementedError


def validate_csrf(session_token: str, submitted_token: str) -> bool:
    # TODO(you): constant-time equality; empty/missing tokens are invalid.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_sign(payload: str, secret: str) -> str:
    mac = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{_b64url_encode(payload.encode())}.{mac}"


def _ref_verify(cookie: str, secret: str) -> str:
    try:
        payload_b64, mac = cookie.split(".", 1)
        payload = _b64url_decode(payload_b64).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("malformed signed cookie") from exc
    expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, expected):
        raise ValueError("bad cookie signature")
    return payload


def _ref_validate_csrf(session_token: str, submitted_token: str) -> bool:
    if not session_token or not submitted_token:
        return False
    return hmac.compare_digest(session_token, submitted_token)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    secret = "server-key"

    # round-trip
    cookie = _ref_sign("user=alice&role=user", secret)
    assert _ref_verify(cookie, secret) == "user=alice&role=user"

    # TAMPER: forged payload with the old mac is rejected
    _, mac = cookie.split(".", 1)
    forged = f"{_b64url_encode(b'user=alice&role=admin')}.{mac}"
    try:
        _ref_verify(forged, secret)
        raise AssertionError("tamper must be rejected")
    except ValueError:
        pass

    # wrong key rejected
    try:
        _ref_verify(cookie, "wrong-key")
        raise AssertionError("wrong key must be rejected")
    except ValueError:
        pass

    # malformed rejected
    try:
        _ref_verify("no-dot-here", secret)
        raise AssertionError("malformed must be rejected")
    except ValueError:
        pass

    # CSRF: matching token accepted; forged/empty rejected
    tok = secrets.token_urlsafe(32)
    assert _ref_validate_csrf(tok, tok) is True
    assert _ref_validate_csrf(tok, "") is False
    assert _ref_validate_csrf(tok, secrets.token_urlsafe(32)) is False


if __name__ == "__main__":
    tests()
    print("All tests passed.")
