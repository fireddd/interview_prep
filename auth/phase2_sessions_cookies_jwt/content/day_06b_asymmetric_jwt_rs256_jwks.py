r"""
=============================================================================
Day 06b — Asymmetric JWT: RS256, JWKS & the RS256->HS256 key-confusion attack
=============================================================================

Probed at: Google, Uber, Okta/Auth0-style, Amazon, Stripe, Cloudflare, DE Shaw.

Day 06 built REAL HS256 (symmetric) and *described* RS256. This file makes
RS256 REAL on the stdlib: textbook RSA implemented from scratch (RSASSA-PKCS1-
v1_5 over SHA-256), a JWKS document served by an "IdP", verification by `kid`
with ONLY the public key, kid-based key rotation, and the RS256->HS256
key-confusion FORGERY demonstrated end to end (succeeds against a naive
verifier, fails against a hardened one).

Why an interviewer pushes here: HS256's shared secret does not scale across a
trust boundary. If ten resource servers must verify a token, all ten hold the
HMAC secret — and any one of them can then MINT tokens. Asymmetric signing
fixes this: the IdP holds the PRIVATE key and signs; every verifier holds only
the PUBLIC key and can verify but never forge. That is the whole reason real
OIDC/OAuth issuers sign id_tokens with RS256 and publish a JWKS.

-----------------------------------------------------------------------------
HS256 vs RS256 — the key model, precisely
-----------------------------------------------------------------------------
  HS256   sig = HMAC-SHA256(secret, signing_input). ONE secret signs AND
          verifies. Every verifier that can check a token can also mint one.
  RS256   sig = RSA-sign(private_key, SHA256(signing_input)).
          verify = RSA-verify(PUBLIC key, sig, SHA256(signing_input)).
          Private signs; public verifies. Verifiers CANNOT mint. The public
          key is meant to be handed out — that's what JWKS is for.

-----------------------------------------------------------------------------
RSASSA-PKCS1-v1_5 signature over SHA-256 (what RS256 actually is)
-----------------------------------------------------------------------------
  k = byte length of the modulus n.
  DigestInfo = SHA-256 OID prefix (19 bytes) || SHA-256(message) (32 bytes).
  EMSA-PKCS1-v1_5 pad to k bytes:
        EM = 0x00 || 0x01 || 0xFF * (k - len(DigestInfo) - 3) || 0x00 || DigestInfo
  Sign:   m = OS2IP(EM);  s = m^d mod n;  signature = I2OSP(s, k).
  Verify: m = s^e mod n;  EM' = I2OSP(m, k);  accept iff EM' == EM (the
          deterministic padding lets the verifier RECONSTRUCT EM and compare).

-----------------------------------------------------------------------------
JWKS (JSON Web Key Set) — how a verifier gets the public key
-----------------------------------------------------------------------------
  The IdP publishes GET /.well-known/jwks.json:
      {"keys": [{"kty":"RSA","use":"sig","alg":"RS256","kid":"...",
                 "n": base64url(n_bytes), "e": base64url(e_bytes)}, ...]}
  A token's header carries "kid". The verifier looks up the matching key in
  the JWKS and verifies the RSA signature — NO shared secret ever changes
  hands. Multiple keys coexist so signing keys can ROTATE: new tokens carry
  the new kid; tokens signed by the previous key still verify during overlap.

-----------------------------------------------------------------------------
THE RS256 -> HS256 KEY-CONFUSION ATTACK (demonstrated for real below)
-----------------------------------------------------------------------------
  Root cause: a verifier that lets the TOKEN'S `alg` header pick the
  verification path. The RSA public key is PUBLIC (it's in the JWKS). The
  attacker takes the public key's bytes and uses them as an HMAC SECRET to
  mint an HS256 token. A naive verifier sees alg=HS256, HMAC-verifies with
  the "RSA public key" it has on file -> the signature matches -> FORGERY.
  Fix: PIN/allowlist the expected algorithm per key (RS256 only). The
  verifier — not the token — decides the algorithm. alg mismatch is rejected
  before any signature math runs.

-----------------------------------------------------------------------------
HONEST STDLIB-BOUNDARY CAVEAT
-----------------------------------------------------------------------------
  The RSA here is TEXTBOOK and TOO SMALL FOR PRODUCTION: a ~512-bit modulus
  (fast + readable), no OAEP, no message blinding, not constant-time in the
  modular exponentiation, deterministic keypair hardcoded in the source.
  Real systems use >=2048-bit keys from a vetted library (OpenSSL/cryptography)
  with side-channel-hardened implementations. This file exists to make the
  MECHANISM and the ATTACK concrete, not to be used.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "HS256 vs RS256 — when do you insist on RS256?"
   -> When verifiers must NOT be able to mint: many services, or crossing a
      trust boundary. Private signs at the IdP; public verifies everywhere.
Q: "How does a resource server get the key to verify an RS256 token?"
   -> It fetches the IdP's JWKS (/.well-known/jwks.json), looks up the key by
      the token's `kid`, and verifies with that PUBLIC key. No shared secret.
Q: "How do you rotate signing keys without downtime?"
   -> Publish the new public key in JWKS alongside the old, start signing with
      the new kid; old tokens still verify against the old key until they
      expire, then retire it.
Q: "Explain the RS256->HS256 key-confusion attack and the one-line fix."
   -> Attacker HMACs a token using the public key as the secret; a verifier
      that trusts header.alg validates it. Fix: pin the expected alg per key;
      never let the token choose the algorithm.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any, Iterable


# =============================================================================
# HARDCODED, DETERMINISTIC RSA KEYPAIRS  (computed offline; see module docstring)
# ~512-bit modulus, e=65537, d = modinv(e, lcm(p-1, q-1)).
# TOO SMALL FOR PRODUCTION (use >=2048 + OpenSSL); sized for a fast, readable demo.
# =============================================================================

# --- Key 1 (kid="auth-key-2026") ---
N1 = 0x4ae5b3e5c3365aa7221e42deb2a78e3ef437d64c44014b13a4911962147160f3fe2dd441707f37aa3daa3d9ebeaea985799e741525f18b68c8fa93cd10b1d1b1
D1 = 0x21800bcec5d9ae839a39a1dc5d599fc0ddd889d45408a60d93aac9093b2e99581d293180c86dcc845c3122a0e7268a0b6a1132bbffde45f3222443dcd3997a17
P1 = 0x82226c6f9a9b7f46aaa8eab89aa01d37629e3850d2deb97caaf4d1388d2263af
Q1 = 0x93566e4ba7bac794351d64d1b2cad9e41823bd6c1afc9640f358273870ba989f

# --- Key 2 (kid="auth-key-2027") — the ROTATION target ---
N2 = 0x786f24904f2709149c435230b0d241c6dbd04e00917ea0bc7142724d3430d9ef090b49afc45975cf850a39df26b778fe94b80cf4e3306f69a687851c3cb3a43b
D2 = 0x20c9cd9016649fc5c33756e097bb5e9a17cd51f738a55b7882735f3022b5ec17144339889ed7d1b02c48d1ab63f6dffad445676c45fe3102019888dffb51f749
P2 = 0xde0c6442cfe70dec41f01e0177dad078adc169a87d2299039d8b06da1a4f3c43
Q2 = 0x8ad9477eab40ad0ef568b13575f47471e5d749050e3b5ce9c82f1ccede67f4a9

E = 65537  # public exponent, shared by both keys (universal in practice)


class RSAKey:
    """A textbook RSA keypair. `private` (n, e, d) signs; the public half
    (n, e) — safe to publish — verifies. `kid` names it in the JWKS."""

    def __init__(self, kid: str, n: int, e: int, d: int) -> None:
        self.kid = kid
        self.n = n
        self.e = e
        self.d = d
        self.k = (n.bit_length() + 7) // 8   # modulus byte length

    def public_dict(self) -> dict:
        """The public half — exactly what a JWKS entry carries."""
        return {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": self.kid,
                "n": _b64url_encode(_i2osp(self.n, self.k)),
                "e": _b64url_encode(_int_to_minimal_bytes(self.e))}


KEY_2026 = RSAKey("auth-key-2026", N1, E, D1)
KEY_2027 = RSAKey("auth-key-2027", N2, E, D2)


# =============================================================================
# base64url (no padding) and RSA integer<->bytes conversions (RFC 8017)
# =============================================================================

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


def _i2osp(x: int, length: int) -> bytes:
    """Integer-to-Octet-String: big-endian, fixed `length` bytes (RFC 8017)."""
    if x < 0 or x >= (1 << (8 * length)):
        raise ValueError("integer too large for I2OSP")
    return x.to_bytes(length, "big")


def _os2ip(octets: bytes) -> int:
    """Octet-String-to-Integer: big-endian bytes -> int (RFC 8017)."""
    return int.from_bytes(octets, "big")


def _int_to_minimal_bytes(x: int) -> bytes:
    """Minimal big-endian encoding (no leading zero byte) — how JWKS encodes e/n."""
    return x.to_bytes((x.bit_length() + 7) // 8 or 1, "big")


# =============================================================================
# RSASSA-PKCS1-v1_5 signature over SHA-256  (real RSA math, textbook)
# =============================================================================

# ASN.1 DigestInfo prefix for SHA-256 (RFC 8017 §9.2, notes). 19 bytes; the
# 32-byte SHA-256 digest is appended to form the full 51-byte DigestInfo.
_SHA256_DIGESTINFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class RSAError(Exception):
    """Any RSA signature / encoding failure."""


def _emsa_pkcs1_v15_encode(message: bytes, k: int) -> bytes:
    """EMSA-PKCS1-v1_5 encode `message` to a k-byte encoded message EM.

        EM = 0x00 || 0x01 || PS(0xFF...) || 0x00 || DigestInfo
    where DigestInfo = SHA-256 OID prefix || SHA-256(message), and PS is the
    0xFF padding that fills EM out to k bytes (>= 8 bytes, per the spec).
    """
    digest = hashlib.sha256(message).digest()
    digest_info = _SHA256_DIGESTINFO_PREFIX + digest
    ps_len = k - len(digest_info) - 3
    if ps_len < 8:
        raise RSAError("modulus too short for PKCS#1 v1.5 SHA-256 padding")
    return b"\x00\x01" + b"\xff" * ps_len + b"\x00" + digest_info


def rsa_sign(message: bytes, key: RSAKey) -> bytes:
    """RSASSA-PKCS1-v1_5 SIGN with the PRIVATE key. Returns a k-byte signature.

    EM = pad(message); s = EM^d mod n; signature = I2OSP(s, k).
    """
    em = _emsa_pkcs1_v15_encode(message, key.k)
    m = _os2ip(em)
    if m >= key.n:
        raise RSAError("encoded message not < modulus")
    s = pow(m, key.d, key.n)          # the private-key operation
    return _i2osp(s, key.k)


def rsa_verify(message: bytes, signature: bytes, n: int, e: int) -> bool:
    """RSASSA-PKCS1-v1_5 VERIFY with the PUBLIC key (n, e) only.

    m = OS2IP(signature)^e mod n; EM' = I2OSP(m, k); recompute the expected
    EM from `message` and compare in near-constant time. No private data used.
    """
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = _os2ip(signature)
    if s >= n:
        return False
    m = pow(s, e, n)                  # the public-key operation
    try:
        em_actual = _i2osp(m, k)
        em_expected = _emsa_pkcs1_v15_encode(message, k)
    except (ValueError, RSAError):
        return False
    # Deterministic padding => the verifier reconstructs EM and compares.
    return hmac.compare_digest(em_actual, em_expected)


# Self-test at import: sign/verify MUST round-trip for both hardcoded keys, and
# tampering MUST fail. If this raises, the pasted constants are wrong.
def _verify_hardcoded_keys() -> None:
    for key in (KEY_2026, KEY_2027):
        msg = b"rsa-self-test:" + key.kid.encode()
        sig = rsa_sign(msg, key)
        if not rsa_verify(msg, sig, key.n, key.e):
            raise RSAError(f"self-test: {key.kid} failed to round-trip")
        if rsa_verify(msg + b"!", sig, key.n, key.e):
            raise RSAError(f"self-test: {key.kid} verified a tampered message")


_verify_hardcoded_keys()


# =============================================================================
# JWS / JWT with RS256
# =============================================================================

def _json_b64(obj: dict) -> str:
    return _b64url_encode(json.dumps(obj, separators=(",", ":"),
                                     sort_keys=True).encode("utf-8"))


def jwt_encode_rs256(payload: dict, key: RSAKey) -> str:
    """Encode a REAL RS256 JWT: base64url(header).base64url(payload).base64url(sig).

    header = {"alg":"RS256","typ":"JWT","kid":<key.kid>}. The signature is a
    real RSASSA-PKCS1-v1_5 signature over "header_b64.payload_b64", made with
    the PRIVATE key. Deterministic given (payload, key).
    """
    header = {"alg": "RS256", "typ": "JWT", "kid": key.kid}
    header_b64 = _json_b64(header)
    payload_b64 = _json_b64(payload)
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = rsa_sign(signing_input, key)
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def _jwks_lookup(jwks: dict, kid: str) -> dict | None:
    for jwk in jwks.get("keys", []):
        if jwk.get("kid") == kid:
            return jwk
    return None


class JWTError(Exception):
    """Any JWT validation failure (bad signature, tamper, alg mismatch, unknown kid)."""


def jwt_verify_rs256(token: str, jwks: dict, *,
                     allowed_algs: Iterable[str] = ("RS256",)) -> dict:
    """Verify an RS256 JWT against a JWKS and return its claims, or raise JWTError.

    Secure by default. Steps:
      1) Parse header/payload/signature (structural).
      2) PIN THE ALGORITHM: header.alg must be in `allowed_algs` (default
         {"RS256"}). This is the ONE check that kills alg=none AND the
         RS256->HS256 key-confusion attack — the verifier, not the token,
         decides the algorithm.                    [stops alg=none / key confusion]
      3) Look up the signing key by `kid` in the JWKS (simulating a fetch of the
         IdP's /.well-known/jwks.json). Unknown kid -> reject.
      4) Verify the RSA signature with the PUBLIC key only.  [stops forgery/tamper]

    Note the asymmetry vs HS256: there is NO shared secret here. The verifier
    holds only public material; it can check the token but can never mint one.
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

    # 2) Algorithm is decided by the VERIFIER. Reject alg=none, HS256, anything
    #    not explicitly allowed — before any key lookup or signature math.
    alg = header.get("alg")
    allowed = set(allowed_algs)
    if alg not in allowed:
        raise JWTError(f"unexpected alg {alg!r}: only {sorted(allowed)} accepted "
                       f"(alg=none and RS256->HS256 confusion refused)")
    if alg != "RS256":
        # This verifier only knows how to check RS256. (Belt-and-suspenders:
        # `allowed` should never contain a non-RS256 value here.)
        raise JWTError(f"this verifier only supports RS256, got {alg!r}")

    # 3) Fetch the key by kid from the JWKS.
    kid = header.get("kid")
    jwk = _jwks_lookup(jwks, kid)
    if jwk is None:
        raise JWTError(f"unknown kid {kid!r}: no matching key in JWKS")
    if jwk.get("kty") != "RSA":
        raise JWTError(f"kid {kid!r} is not an RSA key")
    # A well-run JWKS also tags each key's alg; enforce it matches.
    if jwk.get("alg") not in (None, "RS256"):
        raise JWTError(f"kid {kid!r} is not an RS256 key")

    n = _os2ip(_b64url_decode(jwk["n"]))
    e = _os2ip(_b64url_decode(jwk["e"]))

    # 4) Verify the real RSA signature with the PUBLIC key.
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = _b64url_decode(sig_b64)
    if not rsa_verify(signing_input, signature, n, e):
        raise JWTError("RSA signature verification failed (tampered or wrong key)")

    return payload


def build_jwks(*keys: RSAKey) -> dict:
    """Build a JWKS document (the JSON an IdP serves at /.well-known/jwks.json).
    Only PUBLIC parameters (n, e) appear — never d/p/q."""
    return {"keys": [k.public_dict() for k in keys]}


# =============================================================================
# The naive (VULNERABLE) verifier — trusts the token's `alg` header.
# Present ONLY to demonstrate the key-confusion forgery. Never ship this.
# =============================================================================

def jwt_verify_naive_INSECURE(token: str, jwks: dict) -> dict:
    """A deliberately BROKEN verifier: it lets header.alg pick the algorithm.

    For alg=RS256 it verifies with the JWKS public key (fine). For alg=HS256 it
    HMAC-verifies using the JWKS public key's bytes as the secret — the classic
    mistake that opens the RS256->HS256 confusion hole. DO NOT USE.
    """
    header_b64, payload_b64, sig_b64 = token.split(".")
    header = json.loads(_b64url_decode(header_b64))
    payload = json.loads(_b64url_decode(payload_b64))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    alg = header.get("alg")
    jwk = _jwks_lookup(jwks, header.get("kid"))
    if jwk is None:
        raise JWTError("unknown kid")

    if alg == "RS256":
        n = _os2ip(_b64url_decode(jwk["n"]))
        e = _os2ip(_b64url_decode(jwk["e"]))
        if not rsa_verify(signing_input, _b64url_decode(sig_b64), n, e):
            raise JWTError("bad RSA signature")
        return payload
    if alg == "HS256":
        # THE BUG: treat the RSA PUBLIC key material as an HMAC secret.
        public_key_bytes = public_key_secret_material(jwk)
        expected = hmac.new(public_key_bytes, signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_decode(sig_b64), expected):
            raise JWTError("bad HMAC signature")
        return payload
    raise JWTError(f"unsupported alg {alg!r}")


def public_key_secret_material(jwk: dict) -> bytes:
    """The exact public-key bytes an attacker would use as the HMAC secret.

    Real-world attacks use the PEM/SPKI encoding of the public key; here we use
    the JWKS `n` bytes, which is what a naive verifier built from this JWKS
    would key its HMAC on. The point is that this material is PUBLIC.
    """
    return _b64url_decode(jwk["n"])


def forge_hs256_with_public_key(payload: dict, jwk: dict) -> str:
    """Attacker's forgery: mint an HS256 token whose 'secret' is the PUBLIC key.

    No private key needed — only the public JWKS entry, which anyone can fetch.
    """
    header = {"alg": "HS256", "typ": "JWT", "kid": jwk["kid"]}
    header_b64 = _json_b64(header)
    payload_b64 = _json_b64(payload)
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    secret = public_key_secret_material(jwk)
    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


# =============================================================================
# Demos — each shows the attack succeeding against naive code AND the defense.
# =============================================================================

def demo_rsa_sign_verify_roundtrip() -> None:
    """Real RSA: private signs, public verifies; tamper is caught."""
    msg = b"hello asymmetric world"
    sig = rsa_sign(msg, KEY_2026)
    assert len(sig) == KEY_2026.k                       # k-byte signature
    assert rsa_verify(msg, sig, KEY_2026.n, KEY_2026.e)  # public verify OK
    # Flip one bit of the message -> verify fails.
    assert not rsa_verify(msg + b".", sig, KEY_2026.n, KEY_2026.e)
    # A signature from KEY_2026 does NOT verify under KEY_2027's public key.
    assert not rsa_verify(msg, sig, KEY_2027.n, KEY_2027.e)
    print("[ok] textbook RSA sign/verify round-trips; tamper & wrong-key rejected")


def demo_rs256_jwt_and_jwks() -> None:
    """Issue an RS256 JWT; a resource server verifies it using ONLY the JWKS."""
    token = jwt_encode_rs256({"sub": "u1", "iss": "https://auth.example",
                              "aud": "billing-api"}, KEY_2026)
    assert token.count(".") == 2
    # The resource server holds NO secret — just the IdP's published JWKS.
    jwks = build_jwks(KEY_2026, KEY_2027)
    claims = jwt_verify_rs256(token, jwks)
    assert claims["sub"] == "u1"
    # JWKS carries ONLY public params — no private exponent leaks.
    entry = _jwks_lookup(jwks, "auth-key-2026")
    assert set(entry) >= {"kty", "kid", "n", "e"} and "d" not in entry
    print("[ok] RS256 JWT verified from JWKS public key — no shared secret")


def demo_kid_key_rotation() -> None:
    """Two keys in the JWKS; old tokens keep verifying during the overlap."""
    jwks = build_jwks(KEY_2026, KEY_2027)          # both public keys published
    old_token = jwt_encode_rs256({"sub": "u1"}, KEY_2026)   # signed by old key
    new_token = jwt_encode_rs256({"sub": "u1"}, KEY_2027)   # signed by new key
    # Both verify — the verifier routes by the token's kid to the right key.
    assert jwt_verify_rs256(old_token, jwks)["sub"] == "u1"
    assert jwt_verify_rs256(new_token, jwks)["sub"] == "u1"
    # After fully retiring the old key, only new-kid tokens verify.
    jwks_rotated = build_jwks(KEY_2027)
    try:
        jwt_verify_rs256(old_token, jwks_rotated)
        raise AssertionError("retired-kid token must fail once its key is gone")
    except JWTError:
        pass
    print("[ok] kid-based rotation: old+new verify during overlap; retired kid dies")


def demo_key_confusion_attack_and_fix() -> None:
    """THE headline: RS256->HS256 key confusion, forged for real, then blocked.

    Attacker has ONLY the public JWKS. They mint an HS256 token whose HMAC
    secret is the RSA public key. A naive verifier (trusts header.alg) accepts
    it. The hardened verifier pins alg=RS256 and rejects it before any math.
    """
    jwks = build_jwks(KEY_2026)
    public_jwk = _jwks_lookup(jwks, "auth-key-2026")

    # ---- ATTACK: forge an admin token using the PUBLIC key as HMAC secret ----
    forged = forge_hs256_with_public_key(
        {"sub": "attacker", "role": "admin"}, public_jwk)

    # Against the NAIVE verifier the forgery SUCCEEDS (this is the vuln).
    stolen = jwt_verify_naive_INSECURE(forged, jwks)
    assert stolen == {"sub": "attacker", "role": "admin"}, "forgery should pass naive verifier"
    print("[!!] naive verifier ACCEPTED a forged HS256 token (key confusion) — FORGERY")

    # ---- FIX: the hardened verifier pins RS256 and refuses alg=HS256 ----
    try:
        jwt_verify_rs256(forged, jwks)   # allowed_algs defaults to ("RS256",)
        raise AssertionError("hardened verifier must reject the HS256 forgery")
    except JWTError as exc:
        assert "alg" in str(exc)
    print("[ok] hardened verifier REJECTED the same token (alg pinned to RS256)")


def demo_alg_none_rejected() -> None:
    """Belt-and-suspenders: an unsigned alg=none token is refused."""
    header_b64 = _json_b64({"alg": "none", "typ": "JWT", "kid": "auth-key-2026"})
    payload_b64 = _json_b64({"sub": "admin", "role": "admin"})
    forged = f"{header_b64}.{payload_b64}."      # empty signature
    jwks = build_jwks(KEY_2026)
    try:
        jwt_verify_rs256(forged, jwks)
        raise AssertionError("alg=none token must be rejected")
    except JWTError:
        pass
    print("[ok] alg=none forgery rejected (verifier pins RS256)")


def demo_tamper_rejected() -> None:
    """A tampered payload with the original signature must fail RSA verify."""
    token = jwt_encode_rs256({"sub": "user", "role": "user"}, KEY_2026)
    header_b64, payload_b64, sig_b64 = token.split(".")
    forged_payload = _json_b64({"sub": "user", "role": "admin"})
    forged = f"{header_b64}.{forged_payload}.{sig_b64}"
    jwks = build_jwks(KEY_2026)
    try:
        jwt_verify_rs256(forged, jwks)
        raise AssertionError("tampered payload must be rejected")
    except JWTError:
        pass
    print("[ok] tampered payload rejected (RSA signature no longer matches)")


def main() -> None:
    demo_rsa_sign_verify_roundtrip()
    demo_rs256_jwt_and_jwks()
    demo_kid_key_rotation()
    demo_key_confusion_attack_and_fix()
    demo_alg_none_rejected()
    demo_tamper_rejected()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - RS256 = RSASSA-PKCS1-v1_5 over SHA-256: PRIVATE key signs, PUBLIC key
#   verifies. Verifiers hold only public material, so they can check tokens but
#   never MINT them — unlike HS256, where the one shared secret both signs and
#   verifies (any verifier can forge).
# - This file implements that RSA for real on the stdlib: DigestInfo + EMSA-
#   PKCS1-v1_5 padding, sign = m^d mod n, verify = s^e mod n then reconstruct and
#   compare EM. It is TEXTBOOK and tiny — no OAEP/blinding, not constant-time,
#   ~512-bit key. Production uses >=2048-bit keys from a vetted library.
# - A JWKS (/.well-known/jwks.json) publishes the PUBLIC keys as {n, e} JWKs.
#   The verifier looks up the key by the token's `kid` and verifies — the reason
#   asymmetric signing scales across services and trust boundaries.
# - kid-based rotation: publish new+old public keys together; new tokens carry
#   the new kid, old tokens keep verifying until they expire, then retire the kid.
# - RS256->HS256 key confusion is a REAL forgery: HMAC a token using the public
#   key as the secret; a verifier that trusts header.alg accepts it. Fix: PIN the
#   algorithm per key (RS256 only). The verifier — not the token — chooses the
#   algorithm; that single check also kills alg=none.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 7517 (JSON Web Key) — the JWKS/JWK format a verifier fetches by
#   kid to obtain the RSA public key —
#   https://www.rfc-editor.org/rfc/rfc7517
# - RFC 7515 (JSON Web Signature) — the signing input, the alg header,
#   and the security considerations behind alg pinning —
#   https://www.rfc-editor.org/rfc/rfc7515
# - Auth0 — Critical vulnerabilities in JSON Web Token libraries — the
#   original RS256->HS256 key-confusion write-up —
#   https://auth0.com/blog/critical-vulnerabilities-in-json-web-token-libraries/
# =============================================================================
