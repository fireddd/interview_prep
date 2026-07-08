r"""
=============================================================================
Day 06 — JWT (JSON Web Tokens)  ⭐ THE HEADLINE
=============================================================================

Probed at: Okta/Auth0-style, Google, Amazon, Stripe, Uber, Cloudflare, DE Shaw.

A JWT is a SELF-CONTAINED, signed claim about a subject that a server can
verify WITHOUT a database lookup. That statelessness is its whole appeal — and
the source of every classic JWT vulnerability. This file builds real HS256
encode/decode on the stdlib, then walks the validation pitfalls interviewers
love: alg=none, RS256/HS256 key confusion, unchecked exp, missing aud.

-----------------------------------------------------------------------------
STRUCTURE — three base64url parts joined by dots
-----------------------------------------------------------------------------

    base64url(header) . base64url(payload) . base64url(signature)
    \_______________/   \________________/   \___________________/
      {"alg":"HS256",     {"sub":"u1",          HMAC-SHA256(
       "typ":"JWT"}        "exp":..., ...}         key,
                                                   header_b64 + "." + payload_b64)

  The signature is computed over the SIGNING INPUT = "<header_b64>.<payload_b64>".
  header and payload are base64url of JSON — READABLE by anyone. A JWT is
  signed, NOT encrypted. Never put secrets in the payload.

  base64url uses '-' '_' instead of '+' '/' and STRIPS '=' padding.

-----------------------------------------------------------------------------
FLOW — issue once, verify everywhere (no store lookup)
-----------------------------------------------------------------------------

  Auth server                    Client                  Resource server(s)
      |  login ok                  |                            |
      |  token = encode(claims,    |                            |
      |          secret)           |                            |
      |--------------------------->|                            |
      |                            |  GET /api  Bearer <token>  |
      |                            |--------------------------->| verify sig
      |                            |                            | check exp/aud
      |                            |    200 (no DB hit)         | trust claims
      |                            |<---------------------------|

-----------------------------------------------------------------------------
HS256 (symmetric) vs RS256 (asymmetric)
-----------------------------------------------------------------------------
  HS256   one shared SECRET signs AND verifies. Fine when the same party does
          both. If many services must verify, they ALL need the secret — and any
          one of them could then MINT tokens. Real here (hmac + hashlib).
  RS256   PRIVATE key signs, PUBLIC key verifies. The auth server holds the
          private key; every resource server verifies with the public key and
          CANNOT mint tokens. This is what you want at scale / across trust
          boundaries. Real RSA needs a crypto lib, so we SIMULATE the verify
          step (a labeled stub) and explain the mechanism — no stdlib RSA.

-----------------------------------------------------------------------------
STANDARD CLAIMS (RFC 7519)
-----------------------------------------------------------------------------
  iss  issuer          who minted it        aud  audience   who it's FOR
  sub  subject         the principal (user) exp  expiry     reject after (unix)
  iat  issued-at       when minted          nbf  not-before valid from
  jti  JWT id          unique id -> lets you denylist ONE token (Day 7)

-----------------------------------------------------------------------------
VALIDATION PITFALLS — the reason this is a headline question
-----------------------------------------------------------------------------
  alg=none          Spec allows an "unsecured" JWT with alg="none" and an EMPTY
                    signature. A naive verifier that trusts the header's alg will
                    accept a FORGED, unsigned token. FIX: pin the expected alg;
                    reject "none" outright.            [stops alg=none forgery]

  RS256/HS256       Server expects RS256 and verifies with the RSA PUBLIC key.
  KEY CONFUSION     Attacker crafts an HS256 token and uses the PUBLIC key
                    (which is, well, public) as the HMAC secret. If the verifier
                    picks the algorithm from the TOKEN header, it HMACs with the
                    public key and accepts the forgery. FIX: the verifier, not
                    the token, decides the algorithm; never let header.alg pick
                    the verification path.             [stops key confusion]

  no exp check      A token with no expiry, or a verifier that never compares
                    exp, is valid forever — a leaked token never dies. FIX:
                    require exp and reject expired.     [stops replay of old tokens]

  no aud check      A token minted for service A is replayed against service B.
                    FIX: each service checks aud is itself. [stops cross-service replay]

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What are the three parts of a JWT and what is signed?"
   -> header.payload.signature; the signature covers header_b64.payload_b64.
      header+payload are base64url JSON — readable, not encrypted.
Q: "HS256 vs RS256 — when RS256?"
   -> RS256 when verifiers must NOT be able to mint (many services / crossing a
      trust boundary): private signs, public verifies.
Q: "Name three ways a JWT verifier gets broken."
   -> alg=none accepted; RS256/HS256 key confusion (header picks alg); exp not
      checked; (bonus) aud not checked.
Q: "How do you revoke a stateless JWT?"
   -> You mostly can't before exp — that's the tradeoff. Keep exp short and
      denylist by jti for the exceptions (Day 7).
Q: "Where do you put the secret / who can verify?"
   -> HS256 secret can mint tokens, so guard it like a signing key and don't
      hand it to every verifier — that's the case for RS256.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any


# --- base64url (no padding), per the JWT spec -------------------------------

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


# --- Errors -----------------------------------------------------------------

class JWTError(Exception):
    """Any JWT validation failure (bad signature, tamper, alg=none, expired)."""


# --- HS256 signing input & signature ----------------------------------------

def _signing_input(header_b64: str, payload_b64: str) -> bytes:
    return f"{header_b64}.{payload_b64}".encode("ascii")


def _hs256_signature(signing_input: bytes, secret: str) -> str:
    mac = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return _b64url_encode(mac)


# --- REQUIRED HELPERS (imported by the test harness) ------------------------

def jwt_encode(payload: dict, secret: str) -> str:
    """Encode a payload as a REAL HS256 JWT: header.payload.signature.

    base64url with no padding, signature = HMAC-SHA256 over
    "<header_b64>.<payload_b64>". Deterministic given (payload, secret).
    """
    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":"),
                                           sort_keys=True).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"),
                                            sort_keys=True).encode("utf-8"))
    sig = _hs256_signature(_signing_input(header_b64, payload_b64), secret)
    return f"{header_b64}.{payload_b64}.{sig}"


def jwt_decode(token: str, secret: str, *,
               audience: str | None = None,
               require_exp: bool = False,
               now: float | None = None) -> dict:
    """Verify an HS256 JWT and return its claims, or raise JWTError.

    Secure by default — RAISES on:
      * malformed token / bad base64            (structural)
      * alg != "HS256" (incl. alg="none")       [stops alg=none forgery / confusion]
      * signature mismatch or ANY tamper        [stops forgery] (constant-time)
      * expired (exp present and in the past)   [stops replay of stale tokens]
      * audience mismatch, when `audience` given [stops cross-service replay]

    The VERIFIER pins alg=HS256; it does NOT let the token's header choose the
    verification path — that is the key-confusion defense.

    exp is ENFORCED whenever present. Pass require_exp=True to additionally
    REJECT a token that omits exp — the production-safe posture (an expiry-less
    token never dies). It defaults False only so a minimal {"sub": ...} token
    still decodes in tutorials/tests.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise JWTError("malformed token: expected 3 dot-separated parts")
    header_b64, payload_b64, sig_b64 = parts

    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, json.JSONDecodeError) as exc:
        raise JWTError("malformed token: bad base64/JSON") from exc

    # 1) Algorithm is decided by the VERIFIER, not the token. Reject anything
    #    that isn't the HS256 we expect — this kills alg=none AND key confusion.
    alg = header.get("alg")
    if alg != "HS256":
        raise JWTError(f"unexpected alg {alg!r}: only HS256 accepted "
                       f"(alg=none and RS256/HS256 confusion refused)")

    # 2) Recompute the signature over the signing input and compare in
    #    constant time. Any tamper to header/payload changes the input.
    expected = _hs256_signature(_signing_input(header_b64, payload_b64), secret)
    if not hmac.compare_digest(sig_b64, expected):
        raise JWTError("signature verification failed (tampered or wrong key)")

    # 3) Temporal claims. Enforce exp when present; optionally require it.
    current = time.time() if now is None else now
    if "exp" not in payload:
        if require_exp:
            raise JWTError("missing required 'exp' claim")
    elif current >= float(payload["exp"]):
        raise JWTError("token expired")
    if "nbf" in payload and current < float(payload["nbf"]):
        raise JWTError("token not yet valid (nbf)")

    # 4) Audience: if the caller says who they are, the token must be for them.
    if audience is not None:
        aud = payload.get("aud")
        aud_set = set(aud) if isinstance(aud, list) else {aud}
        if audience not in aud_set:
            raise JWTError(f"audience mismatch: token aud={aud!r}")

    return payload


# --- RS256 (asymmetric): SIMULATED verify — no stdlib RSA -------------------

def rs256_verify_simulated(token: str, verify_ok: bool) -> dict:
    """Illustrate the RS256 VERIFY step (private signs, public verifies).

    Real RSA is not in the stdlib, so `verify_ok` STANDS IN for
    "RSA_public_key.verify(signature, signing_input)". The teaching point is
    structural: the resource server holds ONLY the public key and therefore
    CANNOT mint tokens — and it still refuses alg it didn't expect. Clearly a
    simulation of the signature check, not real RSA.
    """
    header_b64, payload_b64, _sig = token.split(".")
    header = json.loads(_b64url_decode(header_b64))
    if header.get("alg") != "RS256":
        raise JWTError("verifier expected RS256")  # don't let header pick alg
    if not verify_ok:
        raise JWTError("RSA signature verification failed (simulated)")
    return json.loads(_b64url_decode(payload_b64))


# --- Demos ------------------------------------------------------------------

def demo_encode_decode_roundtrip() -> None:
    secret = "super-secret-signing-key"
    token = jwt_encode({"sub": "u1", "iss": "auth.example",
                        "exp": time.time() + 300}, secret)
    assert token.count(".") == 2                 # three parts
    claims = jwt_decode(token, secret)
    assert claims["sub"] == "u1"
    # header + payload are READABLE (signed, not encrypted).
    header = json.loads(_b64url_decode(token.split(".")[0]))
    assert header["alg"] == "HS256"
    print("[ok] HS256 encode -> decode round-trip; payload is readable")


def demo_tamper_rejected() -> None:
    secret = "super-secret-signing-key"
    token = jwt_encode({"sub": "user", "role": "user",
                        "exp": time.time() + 300}, secret)
    header_b64, payload_b64, sig = token.split(".")

    # Attacker rewrites the payload to elevate role, keeps the old signature.
    forged_payload = _b64url_encode(
        json.dumps({"sub": "user", "role": "admin",
                    "exp": time.time() + 300}).encode())
    forged = f"{header_b64}.{forged_payload}.{sig}"
    try:
        jwt_decode(forged, secret)
        raise AssertionError("tampered token must be rejected")
    except JWTError:
        pass

    # Wrong secret also fails.
    try:
        jwt_decode(token, "attacker-key")
        raise AssertionError("wrong-key token must be rejected")
    except JWTError:
        pass
    print("[ok] tampered payload / wrong key rejected (constant-time compare)")


def demo_alg_none_rejected() -> None:
    """The classic: forge an unsigned alg=none token — must be refused."""
    header = _b64url_encode(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload = _b64url_encode(json.dumps({"sub": "admin",
                                         "exp": time.time() + 300}).encode())
    # alg=none tokens carry an EMPTY signature.
    forged = f"{header}.{payload}."
    try:
        jwt_decode(forged, "any-secret")
        raise AssertionError("alg=none token must be rejected")
    except JWTError:
        pass
    print("[ok] alg=none forgery rejected (verifier pins HS256)")


def demo_key_confusion_rejected() -> None:
    """RS256/HS256 confusion: attacker HMAC-signs with the 'public key'.

    A server that let the token's header pick the algorithm would HMAC-verify
    with the public value and accept it. Our verifier pins HS256 AND the real
    RS256 path is separate, so the confusion attack has no opening.
    """
    public_key_material = "-----BEGIN PUBLIC KEY-----abc123-----END-----"
    # Attacker mints an HS256 token using the public key as the HMAC secret.
    forged = jwt_encode({"sub": "attacker", "exp": time.time() + 300},
                        public_key_material)
    # An HS256 verifier keyed on the real secret rejects it (wrong key)...
    try:
        jwt_decode(forged, "real-hs256-secret")
        raise AssertionError("key-confusion token must be rejected")
    except JWTError:
        pass
    # ...and the RS256 verify path refuses an HS256 header outright.
    try:
        rs256_verify_simulated(forged, verify_ok=True)
        raise AssertionError("RS256 verifier must refuse an HS256 header")
    except JWTError:
        pass
    print("[ok] RS256/HS256 key confusion rejected (verifier chooses alg)")


def demo_expired_rejected() -> None:
    secret = "super-secret-signing-key"
    token = jwt_encode({"sub": "u1", "exp": 1_000_000}, secret)  # long past
    # Fixed `now` well after exp -> expired. Deterministic assert.
    try:
        jwt_decode(token, secret, now=2_000_000)
        raise AssertionError("expired token must be rejected")
    except JWTError:
        pass
    # Same token before exp verifies fine.
    assert jwt_decode(token, secret, now=999_999)["sub"] == "u1"

    # A token with NO exp is valid forever — require_exp=True refuses it.
    no_exp = jwt_encode({"sub": "u1"}, secret)
    assert jwt_decode(no_exp, secret)["sub"] == "u1"          # lenient default
    try:
        jwt_decode(no_exp, secret, require_exp=True)
        raise AssertionError("require_exp must reject a token with no exp")
    except JWTError:
        pass
    print("[ok] expired token rejected; require_exp refuses an exp-less token")


def demo_audience_check() -> None:
    secret = "super-secret-signing-key"
    token = jwt_encode({"sub": "u1", "aud": "service-A",
                        "exp": 2_000_000}, secret)
    assert jwt_decode(token, secret, audience="service-A", now=1_000)["sub"] == "u1"
    try:
        jwt_decode(token, secret, audience="service-B", now=1_000)
        raise AssertionError("aud mismatch must be rejected")
    except JWTError:
        pass
    print("[ok] audience enforced: token for service-A refused at service-B")


def demo_rs256_simulated() -> None:
    # Build a token that DECLARES RS256 (signature is a placeholder here).
    header_b64 = _b64url_encode(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    payload_b64 = _b64url_encode(json.dumps({"sub": "u1"}).encode())
    token = f"{header_b64}.{payload_b64}.<rsa-signature>"
    # verify_ok stands in for RSA public-key verification succeeding/failing.
    assert rs256_verify_simulated(token, verify_ok=True)["sub"] == "u1"
    try:
        rs256_verify_simulated(token, verify_ok=False)
        raise AssertionError("failed RSA verify must raise")
    except JWTError:
        pass
    print("[ok] RS256 verify simulated (public verifies, cannot mint)")


def main() -> None:
    demo_encode_decode_roundtrip()
    demo_tamper_rejected()
    demo_alg_none_rejected()
    demo_key_confusion_rejected()
    demo_expired_rejected()
    demo_audience_check()
    demo_rs256_simulated()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A JWT is header.payload.signature, each base64url (no padding). The
#   signature covers "<header_b64>.<payload_b64>". header+payload are readable
#   JSON — a JWT is SIGNED, not encrypted; never put secrets in the payload.
# - Its power is statelessness: verify the signature and claims with no DB hit.
#   That same statelessness is why revocation is hard (Day 7).
# - HS256: one shared secret signs AND verifies — anyone who can verify can
#   also mint. RS256: private signs, public verifies — use it across trust
#   boundaries so verifiers can't forge. (RS256 verify simulated; no stdlib RSA.)
# - The verifier — not the token — decides the algorithm. Pinning alg=HS256 and
#   rejecting anything else kills BOTH alg=none forgery AND RS256/HS256 key
#   confusion in one check.
# - Always require and check exp (stops replay of stale tokens) and check aud
#   (stops replay of a token meant for another service). Verify signatures with
#   hmac.compare_digest, never ==.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP JSON Web Token Cheat Sheet — validation rules: pin the alg,
#   reject none, check exp/aud — the pitfalls this file demonstrates —
#   https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_Cheat_Sheet.html
# - RFC 7519 (JSON Web Token) — the spec: structure and the registered
#   claims (iss/sub/aud/exp/nbf/iat/jti) this file validates —
#   https://www.rfc-editor.org/rfc/rfc7519
# - PortSwigger Web Security Academy — JWT attacks — alg=none, key
#   confusion, and weak-secret exploits with labs —
#   https://portswigger.net/web-security/jwt
# =============================================================================
