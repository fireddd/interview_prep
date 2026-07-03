"""
Exercise — Day 14: MFA, TOTP (RFC 6238) & WebAuthn

Read content/day_14_mfa_totp_webauthn.py first. TOTP here is REAL crypto and is
verified against the official RFC 6238 test vectors.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Name the three authentication factors and give an example of each. Why does
    combining two of them stop a leaked-password attack?
Q2. How does TOTP produce the same 6-digit code on the phone and the server with
    NO network call? What is the counter?
Q3. Why does verify_totp accept a +/-1 time-step window, and what's the tradeoff
    of widening it?
Q4. ATTACK / why-insecure: TOTP is "phishable" but WebAuthn is "phishing-
    resistant". Explain the difference in one or two sentences.
Q5. Besides phishing, name two ways a 6-digit TOTP can be attacked and the
    defense for each.

--- ANSWERS ---
A1. KNOW (password/PIN), HAVE (phone TOTP app / security key), ARE (fingerprint/
    face). They're independent, so stealing the password alone (phishing,
    credential stuffing) doesn't yield the second factor.
A2. Both sides share a secret provisioned at enrollment (the QR/otpauth secret)
    and a synchronized clock. Each computes HOTP(secret, counter) where
    counter = floor(unix_time / 30). Same secret + same 30s window => same code,
    no round-trip.
A3. Phone and server clocks drift; accepting the previous and next step (t-1, t,
    t+1) tolerates ~30s of skew so honest users aren't rejected. Widening the
    window makes MORE codes valid at once, enlarging the brute-force/replay
    surface — a security-vs-usability tradeoff.
A4. A TOTP code is a short reusable string: a real-time phishing proxy relays it
    to the real site within the 30s window. WebAuthn signs a fresh challenge
    BOUND TO THE ORIGIN with a private key, so a signature made for evil.com
    won't verify at the bank and nothing reusable is transmitted.
A5. (1) Brute force — a 6-digit code is only ~1e6; defend with rate limiting /
    lockout. (2) Replay within the 30s step — defend by marking a code single-
    use (nonce cache) once accepted. (Also: timing oracle — use compare_digest.)

=============================================================================
TASK
=============================================================================
Implement REAL TOTP (RFC 6238) and its verifier:

  hotp(key_bytes, counter, digits):
      mac = HMAC-SHA1(key, counter as 8-byte big-endian)
      offset = mac[-1] & 0x0F
      bin = 31-bit big-endian slice at mac[offset]   (mask sign bit of first byte)
      return str(bin % 10**digits).zfill(digits)

  totp(secret_b32, timestamp, step=30, digits=6):
      key = base32-decode(secret_b32); counter = timestamp // step; hotp(...)

  verify_totp(secret_b32, code, timestamp, window=1):
      True if code matches any step in [t-window, t+window]; use compare_digest.

Fill the stubs, then run this file: tests() must pass and exit 0.
"""

from __future__ import annotations

import base64
import hashlib
import hmac


def hotp(key: bytes, counter: int, digits: int = 6) -> str:
    # TODO(you): HMAC-SHA1 + dynamic truncation as described above.
    raise NotImplementedError


def totp(secret_b32: str, timestamp: int, step: int = 30,
         digits: int = 6) -> str:
    # TODO(you): base32-decode secret, counter = timestamp // step, hotp(...)
    raise NotImplementedError


def verify_totp(secret_b32: str, code: str, timestamp: int,
                step: int = 30, digits: int = 6, window: int = 1) -> bool:
    # TODO(you): compare (constant-time) against each step in the window.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_hotp(key: bytes, counter: int, digits: int = 6) -> str:
    mac = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    binary = ((mac[offset] & 0x7F) << 24
              | (mac[offset + 1] & 0xFF) << 16
              | (mac[offset + 2] & 0xFF) << 8
              | (mac[offset + 3] & 0xFF))
    return str(binary % (10 ** digits)).zfill(digits)


def _ref_totp(secret_b32: str, timestamp: int, step: int = 30,
              digits: int = 6) -> str:
    key = base64.b32decode(secret_b32, casefold=True)
    return _ref_hotp(key, timestamp // step, digits)


def _ref_verify(secret_b32: str, code: str, timestamp: int, step: int = 30,
                digits: int = 6, window: int = 1) -> bool:
    key = base64.b32decode(secret_b32, casefold=True)
    counter = timestamp // step
    matched = False
    for delta in range(-window, window + 1):
        cand = _ref_hotp(key, counter + delta, digits)
        matched |= hmac.compare_digest(cand, code)
    return matched


# =============================================================================
# TESTS
# =============================================================================

# Official RFC 6238 vector: ASCII secret "12345678901234567890", base32-encoded.
_RFC_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")


def tests() -> None:
    # Match the RFC 6238 Appendix B 8-digit vectors exactly.
    vectors = {59: "94287082", 1111111109: "07081804",
               1234567890: "89005924", 2000000000: "69279037"}
    for ts, want8 in vectors.items():
        assert _ref_totp(_RFC_SECRET, ts, digits=8) == want8
        assert _ref_totp(_RFC_SECRET, ts, digits=6) == want8[-6:]

    # Verify window: current and +/-1 step accepted, 2 steps stale rejected.
    t = 1_700_000_000
    assert _ref_verify(_RFC_SECRET, _ref_totp(_RFC_SECRET, t), t) is True
    assert _ref_verify(_RFC_SECRET, _ref_totp(_RFC_SECRET, t - 30), t) is True
    assert _ref_verify(_RFC_SECRET, _ref_totp(_RFC_SECRET, t - 90), t) is False

    # If the learner filled the stubs, their impl must match the RFC too.
    try:
        assert totp(_RFC_SECRET, 59, digits=8) == "94287082"
        assert verify_totp(_RFC_SECRET, totp(_RFC_SECRET, t), t) is True
        assert verify_totp(_RFC_SECRET, "000000", t) is (
            totp(_RFC_SECRET, t) == "000000")
    except NotImplementedError:
        pass  # stubs not filled yet


if __name__ == "__main__":
    tests()
    print("All tests passed.")
