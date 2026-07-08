"""
=============================================================================
Day 14 — MFA, TOTP (RFC 6238) & WebAuthn / Passkeys
=============================================================================

Probed at: Okta/Auth0-style, Google, Amazon, Stripe, Cloudflare, Uber.

Multi-factor authentication (MFA) requires >= 2 of THREE independent factors so
that stealing one (a password) is not enough:

    KNOW   — something you know   : password, PIN
    HAVE   — something you have   : phone (TOTP app), a security key (WebAuthn)
    ARE    — something you are    : fingerprint, face

The point of MFA: a leaked/guessed password alone no longer grants access.
    ATTACK PREVENTED: credential stuffing & phishing of the password factor —
    the attacker also needs the second factor.

This file has REAL TOTP (RFC 6238, HMAC-SHA1, dynamic truncation — runs on the
stdlib and matches the official RFC test vectors) and a clearly-SIMULATED
WebAuthn challenge/response (real WebAuthn is asymmetric ECDSA the stdlib can't
do; the challenge-binding logic is faithful, the signature primitive is swapped).

-----------------------------------------------------------------------------
PART 1 — TOTP (Time-based One-Time Password, RFC 6238)  [REAL]
-----------------------------------------------------------------------------
Shared secret provisioned once (the QR code / otpauth:// URI you scan). Both the
app and the server derive the SAME 6-digit code from (secret, current time),
with no network round-trip. HOTP (RFC 4226) is the counter-based core; TOTP =
HOTP where the counter is floor(unix_time / 30).

FLOW (enrollment then login):

  enroll:  server ── base32 secret (QR) ──> authenticator app (stored on phone)
  login:   user reads 6-digit code from app  ─── code ───> server
           server computes HOTP(secret, floor(now/30)) and compares
           (constant-time), allowing +/-1 time-step for CLOCK DRIFT.

  How the 6 digits are produced (dynamic truncation, RFC 4226 §5.3):
     mac    = HMAC-SHA1(secret, counter_as_8_bytes)     # 20 bytes
     offset = mac[19] & 0x0F                             # low nibble picks a slot
     bin    = 31 bits starting at mac[offset]            # mask the sign bit
     code   = bin % 10^digits                            # e.g. % 10^6

  Why a WINDOW: the phone clock and server clock drift; accepting the previous
  and next 30s step (t-1, t, t+1) tolerates ~30s skew. Widen it and you weaken
  security (more valid codes at once) — a real tradeoff.

  SECURE DEFAULTS / attacks:
    - compare_digest, never ==                 → no TIMING oracle on the code.
    - single-use per step (cache used codes)   → stops the same code being
                                                 REPLAYED within its 30s window.
    - rate-limit attempts                      → a 6-digit code is only ~1e6
                                                 space; without a limit it is
                                                 brute-forceable. ATTACK: OTP
                                                 brute force.
    - TOTP is PHISHABLE: a real-time phishing proxy can relay the code. That's
      why high-assurance sites move to WebAuthn (Part 2).

-----------------------------------------------------------------------------
PART 2 — BACKUP / RECOVERY CODES
-----------------------------------------------------------------------------
One-time codes printed at enrollment for when the phone is lost. Treat them like
passwords: HIGH-ENTROPY (secrets), STORED HASHED, SINGLE-USE (consumed on use).
    ATTACK PREVENTED (by hashing + single-use): a DB leak of recovery codes
    can't be replayed, and a used code can't be reused.

-----------------------------------------------------------------------------
PART 3 — WebAuthn / PASSKEYS  [SIMULATED]
-----------------------------------------------------------------------------
Public-key authentication bound to the site's ORIGIN. The authenticator holds a
private key; the server holds only the PUBLIC key. Login is challenge-response:

  register: authenticator ── PUBLIC key + credential id ──> server (stores pubkey)
  login:    server ── random CHALLENGE ──> browser/authenticator
            authenticator signs (challenge + origin) with its PRIVATE key
            server verifies the signature with the stored PUBLIC key

  Why it is PHISHING-RESISTANT: the signature is bound to the real origin
  (rpId). A phishing site at evil.com can relay the challenge but the
  authenticator signs for evil.com, not the real bank — the signature won't
  verify at the bank. There is no shared code to relay.
    ATTACK PREVENTED: PHISHING and credential replay (nothing reusable is sent;
    a fresh random challenge each time defeats REPLAY).

  SIMULATION NOTICE: real WebAuthn uses ECDSA/EdDSA asymmetric keys. Below we
  SIMULATE the keypair with an HMAC secret used to "sign"; the CHALLENGE
  binding, per-origin scoping, and verify flow are faithful. Do not ship this.

-----------------------------------------------------------------------------
PART 4 — PUSH & MFA FATIGUE
-----------------------------------------------------------------------------
"Approve this login?" push prompts are convenient but enable MFA FATIGUE (a.k.a.
push bombing): the attacker, holding the password, spams prompts until a tired
user taps Approve. Defenses: NUMBER MATCHING (user types a number shown on the
login screen, so a blind tap fails), rate-limit prompts, and show context
(location/app). Phishing-resistant WebAuthn sidesteps it entirely.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What are the three factors and why 'multi'?"
   → know / have / are; independent so compromising one (a phished password)
     doesn't compromise the account.
Q: "How does TOTP work with no network call?"
   → Shared secret + synchronized clock: both sides compute HOTP over
     floor(time/30). A +/-1 step window tolerates drift.
Q: "Why is TOTP phishable but WebAuthn not?"
   → A TOTP code is a relayable string; a real-time proxy forwards it. WebAuthn
     signs the origin with a private key, so a signature for evil.com is useless
     at the bank — nothing reusable is transmitted.
Q: "How do you stop OTP brute force / replay?"
   → Rate-limit, lock out, and mark a code single-use within its step (nonce
     cache). Compare in constant time.
Q: "What is MFA fatigue and how do you defend?"
   → Push bombing a password-holding attacker into an approval; defend with
     number matching, rate limiting, and context — or move to passkeys.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Optional


# =========================================================================
# PART 1 — TOTP (RFC 6238)  [REAL crypto]
# =========================================================================

def generate_totp_secret(num_bytes: int = 20) -> str:
    """Provision a new TOTP shared secret as a base32 string (the QR/otpauth
    format). 20 bytes = 160 bits, the RFC-recommended SHA1 key size. CSPRNG.
    """
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode("ascii")


def _hotp(key: bytes, counter: int, digits: int = 6,
          algo=hashlib.sha1) -> str:
    """HOTP (RFC 4226) core: HMAC then DYNAMIC TRUNCATION to `digits` digits."""
    msg = counter.to_bytes(8, "big")               # counter as 8-byte big-endian
    mac = hmac.new(key, msg, algo).digest()        # 20 bytes for SHA1
    offset = mac[-1] & 0x0F                         # low nibble of last byte
    # 31-bit big-endian slice starting at offset (sign bit masked off).
    binary = ((mac[offset] & 0x7F) << 24
              | (mac[offset + 1] & 0xFF) << 16
              | (mac[offset + 2] & 0xFF) << 8
              | (mac[offset + 3] & 0xFF))
    return str(binary % (10 ** digits)).zfill(digits)


def totp(secret: str, timestamp: int, step: int = 30, digits: int = 6,
         algo=hashlib.sha1) -> str:
    """Compute the TOTP code for a base32 `secret` at a unix `timestamp`.

    REAL and RFC-6238-conformant: counter = floor(timestamp / step), then HOTP.
    Deterministic for a fixed timestamp — that's what the demos assert against
    the official RFC test vectors.
    """
    key = base64.b32decode(secret, casefold=True)
    counter = timestamp // step
    return _hotp(key, counter, digits=digits, algo=algo)


def verify_totp(secret: str, code: str, timestamp: int, step: int = 30,
                digits: int = 6, window: int = 1, algo=hashlib.sha1) -> bool:
    """Verify a submitted code, allowing +/- `window` time-steps for clock DRIFT.

    Constant-time compare against each candidate step (no early return that could
    leak which step matched via timing). Returns True if any step in the window
    matches.
    """
    key = base64.b32decode(secret, casefold=True)
    counter = timestamp // step
    matched = False
    for delta in range(-window, window + 1):
        candidate = _hotp(key, counter + delta, digits=digits, algo=algo)
        # Accumulate with |= so we always run the full loop (constant work).
        matched |= hmac.compare_digest(candidate, code)
    return matched


# =========================================================================
# PART 2 — BACKUP / RECOVERY CODES
# =========================================================================

def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class RecoveryCodes:
    """One-time recovery codes: high-entropy, stored HASHED, consumed on use."""

    def __init__(self) -> None:
        self._hashes: set[str] = set()

    def generate(self, count: int = 8) -> list[str]:
        """Return `count` fresh plaintext codes (shown to the user ONCE); store
        only their hashes.
        """
        codes = [secrets.token_hex(5) for _ in range(count)]   # 40-bit each
        self._hashes = {_hash_code(c) for c in codes}
        return codes

    def redeem(self, code: str) -> bool:
        """Consume a code: valid only once. Returns True if accepted."""
        h = _hash_code(code)
        # Constant-time membership check against stored hashes.
        hit = None
        for stored in self._hashes:
            if hmac.compare_digest(stored, h):
                hit = stored
        if hit is None:
            return False
        self._hashes.discard(hit)          # SINGLE-USE: burn it
        return True


# =========================================================================
# PART 3 — WebAuthn / PASSKEYS  [SIMULATED asymmetric signature]
# =========================================================================
# Real WebAuthn: the authenticator holds an ECDSA PRIVATE key; the server holds
# the PUBLIC key. We SIMULATE the keypair with a shared HMAC secret so the
# challenge-binding + per-origin logic runs on the stdlib. The FLOW is faithful.

@dataclass
class Authenticator:
    """A SIMULATED security key / passkey. Holds a per-credential secret and
    signs (challenge + origin). In reality this is an asymmetric private key.
    """
    credential_id: str
    _secret: bytes = field(default_factory=lambda: secrets.token_bytes(32))

    def public_key(self) -> bytes:
        """SIMULATED: return the material the server stores to verify. (Real
        WebAuthn returns an actual public key; here the server shares the secret
        because HMAC is symmetric — labeled simulation.)
        """
        return self._secret

    def sign(self, challenge: bytes, origin: str) -> str:
        """Sign the challenge BOUND TO THE ORIGIN. Signing origin is what makes
        WebAuthn phishing-resistant: a signature made for evil.com won't verify
        at the bank.
        """
        msg = origin.encode("utf-8") + b"|" + challenge
        return hmac.new(self._secret, msg, hashlib.sha256).hexdigest()


class WebAuthnServer:
    """SIMULATED relying party. Issues random challenges, stores public keys,
    verifies signatures bound to ITS OWN origin.
    """

    def __init__(self, origin: str) -> None:
        self.origin = origin
        self._pubkeys: dict[str, bytes] = {}    # credential_id -> public key

    def register(self, authenticator: Authenticator) -> None:
        self._pubkeys[authenticator.credential_id] = authenticator.public_key()

    def new_challenge(self) -> bytes:
        """A fresh random challenge each login — defeats REPLAY."""
        return secrets.token_bytes(32)

    def verify(self, credential_id: str, challenge: bytes,
               signature: str, claimed_origin: str) -> bool:
        """Verify the signature against the stored public key AND that it was
        signed for OUR origin. Constant-time.
        """
        pub = self._pubkeys.get(credential_id)
        if pub is None:
            return False
        # The server always binds to its OWN origin, so a signature produced for
        # a phishing origin cannot verify here.
        msg = self.origin.encode("utf-8") + b"|" + challenge
        expected = hmac.new(pub, msg, hashlib.sha256).hexdigest()
        # (claimed_origin is what the caller *says*; we ignore it and use ours —
        #  the whole point is the server pins its own origin.)
        return hmac.compare_digest(expected, signature)


# =========================================================================
# DEMOS
# =========================================================================

# Official RFC 6238 test vector: secret is the ASCII "12345678901234567890"
# (SHA1). We base32-encode it to feed our base32-taking totp().
_RFC_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")


def demo_totp_matches_rfc_vectors() -> None:
    # RFC 6238 Appendix B, SHA1, 8-digit codes at these unix times.
    vectors = {
        59: "94287082",
        1111111109: "07081804",
        1111111111: "14050471",
        1234567890: "89005924",
        2000000000: "69279037",
    }
    for ts, expected8 in vectors.items():
        got8 = totp(_RFC_SECRET, ts, digits=8)
        assert got8 == expected8, f"t={ts}: {got8} != {expected8}"
        # The 6-digit code is the last 6 of the 8-digit one.
        assert totp(_RFC_SECRET, ts, digits=6) == expected8[-6:]
    print("[ok] TOTP matches official RFC 6238 test vectors (real HMAC-SHA1)")


def demo_totp_verify_and_drift_window() -> None:
    secret = generate_totp_secret()
    t = 1_700_000_000
    code = totp(secret, t)
    # Correct code at the same step verifies.
    assert verify_totp(secret, code, t) is True
    # A code from the PREVIOUS step is still accepted within the +/-1 window
    # (phone clock ~30s behind the server).
    prev_code = totp(secret, t - 30)
    assert verify_totp(secret, prev_code, t, window=1) is True
    # But a code two steps stale is outside the window → rejected.
    old_code = totp(secret, t - 90)
    assert verify_totp(secret, old_code, t, window=1) is False
    # A wrong code is rejected.
    assert verify_totp(secret, "000000", t) is (totp(secret, t) == "000000")
    print("[ok] TOTP verify accepts +/-1 step (drift), rejects stale/wrong codes")


def demo_recovery_codes_single_use() -> None:
    rc = RecoveryCodes()
    codes = rc.generate(count=8)
    assert len(codes) == 8 and len(set(codes)) == 8
    one = codes[0]
    assert rc.redeem(one) is True        # works once
    assert rc.redeem(one) is False       # SINGLE-USE: cannot be reused
    assert rc.redeem("deadbeefff") is False   # unknown code rejected
    print("[ok] recovery codes: hashed at rest, single-use, unknown rejected")


def demo_webauthn_challenge_response() -> None:
    server = WebAuthnServer(origin="https://bank.example")
    key = Authenticator(credential_id="cred-1")
    server.register(key)

    challenge = server.new_challenge()
    sig = key.sign(challenge, origin="https://bank.example")
    assert server.verify("cred-1", challenge, sig,
                         claimed_origin="https://bank.example") is True
    print("[ok] WebAuthn (simulated): challenge-response verifies for the site")


def demo_webauthn_phishing_resistant() -> None:
    bank = WebAuthnServer(origin="https://bank.example")
    key = Authenticator(credential_id="cred-1")
    bank.register(key)

    # Phishing: user is tricked into signing at evil.com's origin. The
    # authenticator binds the signature to evil.com, so it does NOT verify at
    # the bank — even though the attacker relayed the challenge.
    challenge = bank.new_challenge()
    phished_sig = key.sign(challenge, origin="https://evil.example")
    assert bank.verify("cred-1", challenge, phished_sig,
                       claimed_origin="https://evil.example") is False
    print("[ok] WebAuthn: origin-bound signature defeats phishing relay")


def demo_webauthn_replay_defeated() -> None:
    server = WebAuthnServer(origin="https://bank.example")
    key = Authenticator(credential_id="cred-1")
    server.register(key)

    c1 = server.new_challenge()
    sig1 = key.sign(c1, origin="https://bank.example")
    assert server.verify("cred-1", c1, sig1, "https://bank.example") is True
    # Replaying sig1 against a FRESH challenge fails (challenge is random each
    # login), so a captured signature can't be reused.
    c2 = server.new_challenge()
    assert c2 != c1
    assert server.verify("cred-1", c2, sig1, "https://bank.example") is False
    print("[ok] WebAuthn: fresh random challenge defeats signature replay")


def main() -> None:
    demo_totp_matches_rfc_vectors()
    demo_totp_verify_and_drift_window()
    demo_recovery_codes_single_use()
    demo_webauthn_challenge_response()
    demo_webauthn_phishing_resistant()
    demo_webauthn_replay_defeated()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - MFA = >= 2 of KNOW / HAVE / ARE, independent, so a phished password alone
#   fails. It defeats credential stuffing on the password factor.
# - TOTP (RFC 6238) is REAL on the stdlib: HMAC-SHA1 over floor(time/30), then
#   dynamic truncation to 6 digits. No network call — both sides share a secret
#   and a clock. A +/-1 step window tolerates drift (wider = weaker).
# - Harden TOTP: compare_digest (no timing), single-use per step (no replay),
#   rate-limit (a 6-digit code is ~1e6 — brute-forceable without a limit).
# - TOTP is PHISHABLE (a real-time proxy relays the code). WebAuthn/passkeys are
#   PHISHING-RESISTANT: the authenticator signs the ORIGIN with a private key,
#   so a signature for evil.com is useless at the bank; nothing reusable is sent.
# - Recovery codes are passwords: high-entropy, hashed at rest, single-use.
# - Push MFA enables MFA FATIGUE (push bombing); defend with number matching,
#   rate limits, and context — or move to passkeys and remove the weak factor.
# - (WebAuthn signatures here are SIMULATED with HMAC; real WebAuthn is ECDSA the
#   stdlib can't do. TOTP is fully real and matches the RFC vectors.)
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 6238 — TOTP: Time-Based One-Time Password Algorithm; the spec (incl.
#   Appendix B test vectors this file asserts against) —
#   https://www.rfc-editor.org/rfc/rfc6238
# - RFC 4226 — HOTP: the HMAC counter core and the DYNAMIC TRUNCATION (§5.3)
#   that turns a 20-byte MAC into 6 digits —
#   https://www.rfc-editor.org/rfc/rfc4226
# - W3C WebAuthn Level 2 — the Web Authentication spec: origin/rpId binding and
#   challenge-response that make passkeys phishing-resistant (Part 3) —
#   https://www.w3.org/TR/webauthn-2/
# - OWASP Multifactor Authentication Cheat Sheet — factor choice, TOTP hardening
#   (rate-limit, single-use), and MFA-fatigue defenses —
#   https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html
# =============================================================================
