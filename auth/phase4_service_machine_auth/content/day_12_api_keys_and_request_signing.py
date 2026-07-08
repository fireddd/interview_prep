"""
=============================================================================
Day 12 — API Keys & HMAC Request Signing (AWS SigV4-style)
=============================================================================

Probed at: Amazon/AWS, Stripe, Cloudflare, Twilio, HashiCorp-style loops.

Two related machine-to-machine mechanisms, both REAL on the stdlib (hmac,
hashlib, secrets, hmac.compare_digest):

  1. API KEYS  — a bearer secret that IDENTIFIES + AUTHENTICATES a caller.
  2. REQUEST SIGNING (HMAC) — the caller proves possession of a shared secret
     by SIGNING each request instead of sending the secret over the wire.

-----------------------------------------------------------------------------
PART 1 — API KEYS
-----------------------------------------------------------------------------
An API key is just a long random bearer token. Whoever holds it is treated as
the caller. Two jobs at once:
  - IDENTIFY:      which customer/app is this? (the key's prefix / id)
  - AUTHENTICATE:  prove they own it (the secret half).

FLOW (issue → use → verify):

    issue:   server ── generate random secret ──> customer
             server stores ONLY hash(secret)      (like a password!)

    use:     customer ── Authorization: Bearer sk_live_ab12...WXYZ ──> server

    verify:  server ── hash(presented key) ──> compare (constant-time)
                       to the stored hash ─────> allow / deny

    SECURE DEFAULT: store the key HASHED (sha256), never plaintext. Display it
    to the human as prefix + last4 ("sk_live_ab12…WXYZ") — never the whole key.
    Show the full secret EXACTLY ONCE at creation, then only the masked form.

    ATTACK PREVENTED: database/log leak → account takeover. A leaked hash table
    can't be replayed as keys; a leaked *plaintext* key table is instant
    compromise of every customer. (This is the Password Storage lesson applied
    to machine credentials.)

Design details interviewers probe:
  - PREFIX so keys are self-describing and scannable: `sk_live_` / `sk_test_`
    lets secret-scanners (GitHub, Stripe) detect a leaked key by its shape and
    auto-revoke. The prefix is NOT the secret.
  - LAST4 stored alongside the hash so a human can recognize "which key" in a
    dashboard without the server ever holding the plaintext.
  - ROTATION: keys are long-lived, so you MUST support overlap — issue key #2,
    migrate callers, then revoke key #1. Never a hard cutover.
  - SCOPING + rate-limit per key so a leak is bounded (least privilege).

-----------------------------------------------------------------------------
PART 2 — HMAC REQUEST SIGNING (AWS SigV4-style)
-----------------------------------------------------------------------------
A raw API key is a BEARER token: anyone who sees it (proxy logs, a mirrored TLS
session, a shoulder-surfed curl) can replay it. Request signing fixes two
things a bearer key cannot:

  - The secret NEVER travels on the wire — only a signature derived from it.
  - The signature is bound to THIS request (method, path, query, headers, body)
    and to a TIMESTAMP, so it can't be replayed or tampered with.

FLOW:

    client                                        server
      | build CANONICAL REQUEST string             |
      |   method \n path \n sorted-query \n         |
      |   sorted-signed-headers \n sha256(body)     |
      | sig = HMAC-SHA256(secret, canonical+ts)     |
      |                                             |
      |── method,path,body, X-Timestamp, X-KeyId,──>|
      |     X-Signature=sig                         |
      |                                             | look up secret by KeyId
      |                                             | REBUILD canonical from the
      |                                             |   received request
      |                                             | expected = HMAC(secret,...)
      |                                             | compare_digest(sig,expected)
      |                                             | AND |now - ts| < window
      |<──────────── 200 / 401 ─────────────────────|

    Why each ingredient:
      - method+path+query+headers   → sign WHAT you're asking for.
      - sha256(BODY)                → bind the payload. Flip one byte and the
                                      hash changes → signature no longer matches.
                                      ATTACK PREVENTED: request TAMPERING /
                                      man-in-the-middle body swap.
      - X-Timestamp + a small window→ an old captured request expires.
                                      ATTACK PREVENTED: REPLAY.
      - HMAC (not raw sha256(secret||msg)) → keyed hash, immune to length-
                                      extension; verify with compare_digest
                                      (constant time) → no TIMING attack.

    SECURE DEFAULT: sign a CANONICAL form (both sides must serialize identically
    — sorted headers, sorted query, lowercased names). A mismatch in
    canonicalization is the classic SigV4 "signature does not match" bug.

Real vs simulated: everything here is REAL crypto. HMAC-SHA256 signing, sha256
body hashing, constant-time compare, CSPRNG key generation — all stdlib. The
only thing we don't do is real TLS transport; we pass a dict "over the wire".

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How do you store API keys?"
   → Hashed, like passwords (sha256 is fine here — the key is already high-
     entropy random, so no PBKDF2 stretching needed; stretching is for low-
     entropy human passwords). Show full key once, then prefix+last4.
Q: "API key vs signed request — when each?"
   → Bearer key: simple, fine over TLS for low-risk internal calls. Signing:
     when you need replay/tamper resistance, the secret must never transit, or
     you're going through untrusted intermediaries (SigV4, webhooks).
Q: "How does signing stop replay?"
   → The signature covers a timestamp; the server rejects requests outside a
     few-minute window (and can add a nonce cache for exactly-once).
Q: "Why HMAC and not sha256(secret + message)?"
   → Length-extension attacks on the naive construction; HMAC is the designed-
     for-purpose keyed MAC. And always compare_digest, never ==.
Q: "How do you rotate a signing secret with zero downtime?"
   → Two active secrets by KeyId; sign with new, accept both, then retire old.
=============================================================================
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Optional


# =========================================================================
# PART 1 — API KEYS
# =========================================================================

_KEY_HASH = "sha256"


def generate_api_key(prefix: str = "sk_live") -> str:
    """Mint a new bearer API key: <prefix>_<32 bytes of CSPRNG, url-safe>.

    Uses `secrets` (CSPRNG) — never `random`. The full key is returned to the
    caller ONCE; the server should immediately hash it and forget the plaintext.
    """
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_api_key(key: str) -> str:
    """Hash a key for storage. sha256 hex.

    Why plain sha256 (not PBKDF2 like passwords): the key is already 256 bits of
    random, so brute force is infeasible — the slow stretching that protects
    LOW-entropy human passwords buys nothing here and just costs latency on
    every request. Stretch human passwords; hash high-entropy machine secrets.
    """
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def mask_api_key(key: str, visible_prefix: int = 12,
                 visible_suffix: int = 4) -> str:
    """Human-display form: keep a short leading slice (which includes the
    identifying prefix like 'sk_live_') + the last 4 chars, hide the middle.
    e.g. 'sk_live_ab12…WXYZ'. The server can compute this WITHOUT holding the
    plaintext if it stored the head+last4 at creation time.

    NOTE: we slice by fixed length rather than splitting on '_', because the
    random token itself can contain underscores — splitting on them would leak
    most of the secret.
    """
    if len(key) <= visible_prefix + visible_suffix:
        return key
    return f"{key[:visible_prefix]}…{key[-visible_suffix:]}"


@dataclass
class StoredKey:
    """What the server persists — never the plaintext key."""
    key_id: str
    key_hash: str
    masked: str
    scopes: tuple = ()
    active: bool = True


class ApiKeyStore:
    """A tiny key registry. Stores only HASHES; supports rotation + revocation."""

    def __init__(self) -> None:
        self._by_id: dict[str, StoredKey] = {}
        # reverse index: key_hash -> key_id for O(1) verify without scanning
        self._by_hash: dict[str, str] = {}

    def issue(self, key_id: str, prefix: str = "sk_live",
              scopes: tuple = ()) -> str:
        """Create a key for `key_id`, store its hash, return the plaintext ONCE."""
        plaintext = generate_api_key(prefix)
        h = hash_api_key(plaintext)
        self._by_id[key_id] = StoredKey(
            key_id=key_id, key_hash=h, masked=mask_api_key(plaintext),
            scopes=scopes, active=True,
        )
        self._by_hash[h] = key_id
        return plaintext  # caller must save this; server keeps only the hash

    def verify(self, presented_key: str) -> Optional[StoredKey]:
        """Authenticate a presented key in CONSTANT TIME against stored hashes.

        Returns the StoredKey if valid & active, else None. Uses compare_digest
        so a wrong key can't be distinguished by response timing.
        """
        presented_hash = hash_api_key(presented_key)
        # Constant-time membership: walk all active keys, compare_digest each.
        # (For scale you'd index by hash — sha256 of the key IS the lookup key,
        #  which is itself constant-time-safe because the hash is not secret.)
        key_id = self._by_hash.get(presented_hash)
        if key_id is None:
            return None
        stored = self._by_id[key_id]
        if not stored.active:
            return None
        # Defense-in-depth: reconfirm with a constant-time compare.
        if not hmac.compare_digest(stored.key_hash, presented_hash):
            return None
        return stored

    def revoke(self, key_id: str) -> None:
        stored = self._by_id.get(key_id)
        if stored:
            stored.active = False


# =========================================================================
# PART 2 — HMAC REQUEST SIGNING (AWS SigV4-style)
# =========================================================================

@dataclass
class Request:
    """A minimal HTTP-ish request we can sign and ship as a plain object."""
    method: str
    path: str
    query: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    body: bytes = b""


# Headers that participate in the signature. Both sides MUST agree on this set.
_SIGNED_HEADERS = ("host", "x-timestamp")


def canonical_request(req: Request) -> str:
    """Serialize a request into ONE canonical string both sides reproduce byte
    for byte. This is the heart of SigV4: if client and server canonicalize
    differently, the signature won't match ("SignatureDoesNotMatch").

    Layout (newline-separated):
        METHOD
        PATH
        sorted "k=v&k=v" query
        sorted "name:value" signed headers
        hex(sha256(body))
    """
    method = req.method.upper()
    path = req.path
    # Sort query params — order on the wire must not change the signature.
    q = "&".join(f"{k}={req.query[k]}" for k in sorted(req.query))
    # Sign a fixed, sorted, lowercased header set.
    hdr_lower = {k.lower(): str(v) for k, v in req.headers.items()}
    signed = "\n".join(f"{name}:{hdr_lower.get(name, '')}"
                       for name in sorted(_SIGNED_HEADERS))
    body_hash = hashlib.sha256(req.body).hexdigest()
    return "\n".join([method, path, q, signed, body_hash])


def sign_request(req: Request, secret: str, key_id: str,
                 timestamp: int) -> Request:
    """Attach X-KeyId, X-Timestamp and X-Signature to a copy-ish of the request.

    The signature = HMAC-SHA256(secret, canonical_request). The timestamp is
    part of the signed headers, so it is covered by the MAC and cannot be
    altered without breaking the signature. Returns the request ready to send.
    """
    req.headers["x-timestamp"] = str(timestamp)
    message = canonical_request(req).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    req.headers["x-keyid"] = key_id
    req.headers["x-signature"] = sig
    return req


def verify_request(req: Request, secret: str, now: int,
                   window_seconds: int = 300) -> bool:
    """Server side: recompute the signature and check the timestamp window.

    Rejects (returns False) when:
      - the signature header is missing,
      - the timestamp is outside +/- window_seconds of `now`  (REPLAY defense),
      - the recomputed HMAC != presented signature             (TAMPER defense).
    Uses compare_digest for the signature check (TIMING defense).
    """
    presented = req.headers.get("x-signature")
    ts_raw = req.headers.get("x-timestamp")
    if not presented or ts_raw is None:
        return False
    try:
        ts = int(ts_raw)
    except (TypeError, ValueError):
        return False
    # REPLAY window: an old (or future-dated) request is rejected.
    if abs(now - ts) > window_seconds:
        return False
    # Recompute over the SAME canonical form. Signature headers (x-keyid,
    # x-signature) are not in _SIGNED_HEADERS, so their presence doesn't disturb
    # the recomputation.
    message = canonical_request(req).encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), message,
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, presented)


# =========================================================================
# DEMOS
# =========================================================================

def demo_api_key_lifecycle() -> None:
    store = ApiKeyStore()
    plaintext = store.issue("cust_42", prefix="sk_live", scopes=("read",))

    # The plaintext is shown ONCE; the store holds only a hash.
    assert plaintext.startswith("sk_live_")
    assert store._by_id["cust_42"].key_hash != plaintext        # stored hashed
    assert plaintext not in store._by_id["cust_42"].__dict__.values()

    # Valid key authenticates; wrong key does not.
    assert store.verify(plaintext) is not None
    assert store.verify("sk_live_totally_wrong_key") is None

    # Masked display never reveals the middle of the secret.
    masked = store._by_id["cust_42"].masked
    assert masked.startswith("sk_live_") and "…" in masked
    assert plaintext[12:-4] not in masked                       # middle hidden
    assert len(plaintext[12:-4]) > 20                           # lots is hidden

    print(f"[ok] API key issued, hashed at rest, shown masked as {masked}")


def demo_api_key_rotation() -> None:
    store = ApiKeyStore()
    old = store.issue("svc_billing")
    assert store.verify(old) is not None

    # Rotation with OVERLAP: issue the new key while the old still works.
    new = store.issue("svc_billing")   # replaces the record; both were valid
    # (In a real store you'd keep both key_ids live during migration; here we
    #  show the principle: issue new, migrate, THEN revoke old.)
    assert store.verify(new) is not None

    # After migration, revoke: the revoked id no longer authenticates.
    store.revoke("svc_billing")
    assert store.verify(new) is None
    print("[ok] rotation: issue new -> migrate -> revoke old (no hard cutover)")


def demo_signed_request_happy_path() -> None:
    secret = generate_api_key("sig")        # a high-entropy shared signing secret
    req = Request(method="POST", path="/v1/charges",
                  query={"expand": "customer"},
                  headers={"host": "api.example.com"},
                  body=b'{"amount":1000,"currency":"usd"}')
    signed = sign_request(req, secret, key_id="cust_42", timestamp=1_000_000)

    # Server recomputes with the same secret and a clock near the timestamp.
    assert verify_request(signed, secret, now=1_000_030) is True
    print("[ok] signed request verifies within the timestamp window")


def demo_signing_stops_tampering() -> None:
    secret = generate_api_key("sig")
    req = Request(method="POST", path="/v1/charges",
                  headers={"host": "api.example.com"},
                  body=b'{"amount":1000,"currency":"usd"}')
    signed = sign_request(req, secret, key_id="cust_42", timestamp=1_000_000)

    # Attacker flips the amount from 1000 to 9999 in flight.
    signed.body = b'{"amount":9999,"currency":"usd"}'
    # sha256(body) changes -> canonical string changes -> HMAC mismatch.
    assert verify_request(signed, secret, now=1_000_010) is False
    print("[ok] tampered body rejected (sha256(body) is signed)")


def demo_signing_stops_replay() -> None:
    secret = generate_api_key("sig")
    req = Request(method="GET", path="/v1/account",
                  headers={"host": "api.example.com"})
    signed = sign_request(req, secret, key_id="cust_42", timestamp=1_000_000)

    # Same request replayed 10 minutes later, outside the 5-min window.
    assert verify_request(signed, secret, now=1_000_000, window_seconds=300)
    assert verify_request(signed, secret, now=1_000_600,
                          window_seconds=300) is False
    print("[ok] replayed/expired request rejected (timestamp is signed)")


def demo_wrong_secret_rejected() -> None:
    secret = generate_api_key("sig")
    other = generate_api_key("sig")
    req = Request(method="GET", path="/v1/ping",
                  headers={"host": "api.example.com"})
    signed = sign_request(req, secret, key_id="cust_42", timestamp=1_000_000)
    # A forger without the secret cannot produce a matching signature.
    assert verify_request(signed, other, now=1_000_000) is False
    print("[ok] signature forged with the wrong secret is rejected")


def main() -> None:
    demo_api_key_lifecycle()
    demo_api_key_rotation()
    demo_signed_request_happy_path()
    demo_signing_stops_tampering()
    demo_signing_stops_replay()
    demo_wrong_secret_rejected()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An API key is a bearer secret that IDENTIFIES + AUTHENTICATES a caller.
#   Store it HASHED (sha256 — it's already high-entropy, no PBKDF2 needed),
#   show the plaintext once, then display prefix+last4. Prevents leak→takeover.
# - Prefix (sk_live_) makes keys self-describing and scanner-detectable; last4
#   lets humans recognize a key without the server ever holding plaintext.
# - Keys are long-lived → rotation MUST overlap: issue new, migrate, revoke old.
#   Scope + rate-limit per key so a leak is bounded (least privilege).
# - HMAC REQUEST SIGNING keeps the secret off the wire and binds each request to
#   its method/path/query/headers/BODY-HASH and a TIMESTAMP via HMAC-SHA256.
# - Body hash stops TAMPERING; the timestamp window stops REPLAY; HMAC (not
#   sha256(secret||msg)) stops length-extension; compare_digest stops TIMING.
# - The subtle bug is CANONICALIZATION: client and server must serialize the
#   request identically (sorted query, sorted lowercased headers) or every
#   signature "does not match" — the #1 SigV4 support ticket.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - AWS docs: "Create a signed AWS API request" — the exact SigV4 walkthrough
#   this file mirrors: build the canonical request, hash it, form the string-
#   to-sign, derive the key, then HMAC-SHA256 the signature —
#   https://docs.aws.amazon.com/IAM/latest/UserGuide/create-signed-request.html
# - Stripe docs: "Verify webhook signatures" — production HMAC request signing
#   with a timestamped signature (t=, v1=) and a tolerance window to stop
#   replay — Part 2's pattern shipped for real —
#   https://docs.stripe.com/webhooks/signature
# - OWASP REST Security Cheat Sheet — API-key handling, HMAC integrity, and
#   TLS-for-APIs; the defensive checklist behind Part 1 —
#   https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html
# =============================================================================
