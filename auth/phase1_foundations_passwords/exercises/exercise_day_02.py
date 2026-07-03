"""
Exercise — Day 2: Password Storage & Hashing

Python 3 stdlib only. Uses REAL crypto (hashlib/hmac/secrets/base64).
Deterministic asserts. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement secure password storage: hash_password() and verify_password() built
on PBKDF2-HMAC-SHA256 with a random per-call salt, a self-describing stored
format, and constant-time verification. Then prove the security properties with
tests (right/wrong password, two hashes of the same password differ).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. WHY IS sha256(password) INSECURE for password storage, even though sha256
    is a perfectly good hash function elsewhere? Name the two attacks it enables.
Q2. What does the salt accomplish, and does it need to be kept secret?
Q3. Why must the salt come from `secrets`/`os.urandom` and never from `random`?
Q4. Why verify with hmac.compare_digest instead of `==`? What attack does this
    defend against?
Q5. Why store the algorithm and iteration count inside the hash string?

--- ANSWERS ---
A1. sha256 is FAST by design, so an attacker with the stolen hash can try
    billions of guesses/second offline (OFFLINE BRUTE FORCE / DICTIONARY). And
    unsalted, identical passwords produce identical hashes, so precomputed
    RAINBOW TABLES crack them instantly. Passwords need a slow, salted KDF.
A2. The salt makes each hash unique, so identical passwords hash differently —
    rainbow tables and bulk cracking fail and each hash must be attacked alone.
    It does NOT need to be secret; it must be random and per-password. (A secret
    PEPPER, kept outside the DB, adds defense in depth on top.)
A3. `random` is a predictable PRNG (seedable, not cryptographic); an attacker
    could reproduce salts. `secrets`/os.urandom are cryptographically secure.
A4. `==` short-circuits at the first differing byte, so the comparison time
    leaks how many leading bytes matched — a TIMING ATTACK can recover the
    secret byte by byte. compare_digest runs in constant time.
A5. So you can raise the work factor or switch algorithms later and still verify
    old hashes, transparently re-hashing on the next successful login. The hash
    string is self-describing.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement hash_password() and verify_password() to the format:
    pbkdf2_sha256$<iterations>$<b64url salt>$<b64url derived-key>
Requirements:
  - random 16-byte salt per call (secrets.token_bytes)
  - PBKDF2-HMAC-SHA256, dklen 32, iterations as given
  - verify re-derives with the parsed salt+iters and uses hmac.compare_digest
  - verify returns False (never raises) on a malformed stored string
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

ITERATIONS = 210_000


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    # TODO(you): random salt -> pbkdf2_hmac -> 'algo$iters$salt$dk' (b64url).
    raise NotImplementedError


def verify_password(password: str, stored: str) -> bool:
    # TODO(you): parse stored, re-derive, hmac.compare_digest. False if malformed.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _ref_hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                             iterations, dklen=32)
    return f"pbkdf2_sha256${iterations}${_b64(salt)}${_b64(dk)}"


def _ref_verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_b64, dk_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iters_s)
        salt = _unb64(salt_b64)
        expected = _unb64(dk_b64)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                                    iterations, dklen=len(expected))
    return hmac.compare_digest(candidate, expected)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Use a low iteration count in tests only for speed; production uses ITERATIONS.
    h = _ref_hash_password("correct horse battery staple", iterations=1000)

    # right password verifies, wrong password does not
    assert _ref_verify_password("correct horse battery staple", h) is True
    assert _ref_verify_password("wrong", h) is False
    assert _ref_verify_password("", h) is False

    # two hashes of the SAME password DIFFER (random salt)
    a = _ref_hash_password("hunter2", iterations=1000)
    b = _ref_hash_password("hunter2", iterations=1000)
    assert a != b
    assert a.split("$")[2] != b.split("$")[2]     # different salts
    assert _ref_verify_password("hunter2", a) is True
    assert _ref_verify_password("hunter2", b) is True

    # malformed stored strings never raise, just return False
    assert _ref_verify_password("x", "not-a-valid-hash") is False
    assert _ref_verify_password("x", "") is False
    assert _ref_verify_password("x", "bcrypt$1$aa$bb") is False   # wrong algo

    # INSECURE contrast: plain sha256 collides for equal passwords (rainbow bait)
    insecure = lambda pw: hashlib.sha256(pw.encode()).hexdigest()
    assert insecure("hunter2") == insecure("hunter2")            # DO NOT SHIP
    # ...whereas the salted KDF does not.
    assert a != b


if __name__ == "__main__":
    tests()
    print("All tests passed.")
