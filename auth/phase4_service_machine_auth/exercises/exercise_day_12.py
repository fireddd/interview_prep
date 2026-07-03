"""
Exercise — Day 12: API Keys & HMAC Request Signing

Read content/day_12_api_keys_and_request_signing.py first. Everything here is
REAL crypto on the stdlib (hmac, hashlib, secrets).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. How should an API key be stored at rest, and why is plain sha256 acceptable
    for an API key but NOT for a human password?
Q2. What do the prefix (sk_live_) and the stored last4 each buy you?
Q3. ATTACK: a raw API key sent as a bearer token over TLS is captured from a
    logging proxy. How does HMAC REQUEST SIGNING make that capture far less
    useful — name the two request properties the signature binds.
Q4. Why does the signature include a TIMESTAMP, and what does the server check
    about it? Which attack does that stop?
Q5. Why must you compare the signature with hmac.compare_digest instead of ==,
    and why HMAC(secret, msg) instead of sha256(secret + msg)?

--- ANSWERS ---
A1. Store the HASH, never the plaintext (so a DB/log leak can't be replayed as
    keys — the Password Storage lesson applied to machine creds). Plain sha256
    is fine because an API key is already 256 bits of CSPRNG randomness, so
    brute force is infeasible; the slow PBKDF2/bcrypt stretching that protects
    LOW-entropy human passwords buys nothing here and just adds per-request
    latency. Stretch low-entropy human secrets; fast-hash high-entropy ones.
A2. Prefix makes keys self-describing and lets secret-scanners (GitHub/Stripe)
    detect a leaked key by shape and auto-revoke; it is NOT the secret. Last4
    lets a human recognize "which key" in a dashboard without the server ever
    storing the plaintext.
A3. Signing keeps the secret OFF the wire entirely (only a derived signature is
    sent) and binds each request to (a) its content — method/path/query/headers
    and a sha256 of the BODY — and (b) a TIMESTAMP. A captured signature is
    valid only for that exact request within a short time window, not a reusable
    bearer credential.
A4. The timestamp is part of the signed material, so it can't be altered without
    breaking the signature; the server rejects requests whose timestamp is
    outside a small window (e.g. +/-5 min) of now. That stops REPLAY of an old
    captured request. (Add a nonce cache for exactly-once.)
A5. compare_digest is constant-time, so a wrong signature can't be distinguished
    byte-by-byte via response TIMING (a timing oracle). HMAC is the purpose-built
    keyed MAC; the naive sha256(secret + msg) is vulnerable to LENGTH-EXTENSION
    (an attacker can append data and fix up the digest without the secret).

=============================================================================
TASK
=============================================================================
Implement `sign_request` and `verify_request` for a SigV4-style scheme:

  canonical(req) = "\n".join([
      METHOD, PATH, sorted "k=v&k=v" query,
      "name:value" of sorted SIGNED headers, hex(sha256(body)) ])

  sign_request:   set req.headers["x-timestamp"], compute
                  HMAC-SHA256(secret, canonical(req)) as hex, store it in
                  req.headers["x-signature"] and set req.headers["x-keyid"].
  verify_request: recompute; return False unless the timestamp is within
                  window_seconds of now AND the signature matches
                  (compare_digest).

Fill the stubs, then run this file: tests() must pass and the file must exit 0.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field


SIGNED_HEADERS = ("host", "x-timestamp")


@dataclass
class Request:
    method: str
    path: str
    query: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    body: bytes = b""


def canonical(req: Request) -> str:
    # TODO(you): build the canonical string described above.
    raise NotImplementedError


def sign_request(req: Request, secret: str, key_id: str,
                 timestamp: int) -> Request:
    # TODO(you): set x-timestamp, sign canonical(req) with HMAC-SHA256,
    #            set x-keyid and x-signature, return req.
    raise NotImplementedError


def verify_request(req: Request, secret: str, now: int,
                   window_seconds: int = 300) -> bool:
    # TODO(you): reject if missing sig/ts, if |now-ts|>window, or if the
    #            recomputed HMAC != presented (use compare_digest).
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_canonical(req: Request) -> str:
    method = req.method.upper()
    q = "&".join(f"{k}={req.query[k]}" for k in sorted(req.query))
    hl = {k.lower(): str(v) for k, v in req.headers.items()}
    signed = "\n".join(f"{n}:{hl.get(n, '')}" for n in sorted(SIGNED_HEADERS))
    body_hash = hashlib.sha256(req.body).hexdigest()
    return "\n".join([method, req.path, q, signed, body_hash])


def _ref_sign(req: Request, secret: str, key_id: str,
              timestamp: int) -> Request:
    req.headers["x-timestamp"] = str(timestamp)
    msg = _ref_canonical(req).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    req.headers["x-keyid"] = key_id
    req.headers["x-signature"] = sig
    return req


def _ref_verify(req: Request, secret: str, now: int,
                window_seconds: int = 300) -> bool:
    presented = req.headers.get("x-signature")
    ts_raw = req.headers.get("x-timestamp")
    if not presented or ts_raw is None:
        return False
    try:
        ts = int(ts_raw)
    except (TypeError, ValueError):
        return False
    if abs(now - ts) > window_seconds:
        return False
    msg = _ref_canonical(req).encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, presented)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    secret = "shhh-32-byte-shared-signing-secret"

    # Happy path within the window.
    r = Request("POST", "/v1/charges", query={"expand": "customer"},
                headers={"host": "api.example.com"},
                body=b'{"amount":1000}')
    _ref_sign(r, secret, "cust_42", timestamp=1_000_000)
    assert _ref_verify(r, secret, now=1_000_030) is True

    # TAMPER: flip the body -> body hash changes -> signature mismatch.
    r.body = b'{"amount":9999}'
    assert _ref_verify(r, secret, now=1_000_010) is False

    # REPLAY: same signed request outside the window is rejected.
    r2 = Request("GET", "/v1/account", headers={"host": "api.example.com"})
    _ref_sign(r2, secret, "cust_42", timestamp=1_000_000)
    assert _ref_verify(r2, secret, now=1_000_000, window_seconds=300) is True
    assert _ref_verify(r2, secret, now=1_000_600, window_seconds=300) is False

    # WRONG SECRET forges nothing.
    assert _ref_verify(r2, "other-secret", now=1_000_000) is False

    # Query-order independence: canonical sorts params.
    a = Request("GET", "/x", query={"b": "2", "a": "1"},
                headers={"host": "h"})
    b = Request("GET", "/x", query={"a": "1", "b": "2"},
                headers={"host": "h"})
    assert _ref_canonical(a) == _ref_canonical(b)

    # If the learner filled the stubs, their impl must match the reference.
    try:
        rr = Request("PUT", "/v1/thing", headers={"host": "api.example.com"},
                     body=b"payload")
        sign_request(rr, secret, "cust_9", timestamp=2_000_000)
        assert verify_request(rr, secret, now=2_000_005) is True
        rr.body = b"tampered"
        assert verify_request(rr, secret, now=2_000_005) is False
    except NotImplementedError:
        pass  # stubs not filled yet — reference tests above already passed


if __name__ == "__main__":
    tests()
    print("All tests passed.")
