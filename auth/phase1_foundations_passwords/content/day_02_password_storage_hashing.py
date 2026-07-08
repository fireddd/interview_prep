"""
=============================================================================
Day 2 — Password Storage & Hashing  (THE headline auth lesson)
=============================================================================

Probed at: Okta, Auth0, Google, Amazon, Stripe, Uber, Cloudflare, Dropbox.

If you learn one thing in this whole track, learn this: NEVER store passwords
recoverably, and NEVER hash them with a fast hash. This file runs REAL crypto
from the stdlib — `hashlib.pbkdf2_hmac` for the KDF, `secrets` for the salt,
`hmac.compare_digest` for constant-time verification. `hash_password()` and
`verify_password()` below are the production-shaped helpers the harness imports.

-----------------------------------------------------------------------------
HASHING vs ENCRYPTION (the first thing they check you know)
-----------------------------------------------------------------------------
- ENCRYPTION is REVERSIBLE: with the key you get the plaintext back. Wrong for
  passwords — if you can decrypt them, so can whoever steals the key.
- HASHING is ONE-WAY: given h = H(pw) you cannot recover pw. You store the hash;
  at login you hash the attempt and compare. The server never needs the
  plaintext after the moment of verification.

The goal on breach: an attacker who steals the ENTIRE password table still
cannot log in as anyone, and cannot feasibly recover the plaintexts.

-----------------------------------------------------------------------------
WHY A FAST HASH (md5 / sha256-plain) IS THE WRONG TOOL
-----------------------------------------------------------------------------
md5/sha1/sha256 are built to be FAST — billions of guesses/second on a GPU. For
passwords that speed is the ATTACKER's weapon:
- OFFLINE BRUTE FORCE / DICTIONARY: try every likely password against the stolen
  hash at GPU speed.
- RAINBOW TABLES: precomputed hash->password lookup tables crack unsalted hashes
  instantly.
So plain sha256(pw) is INSECURE for passwords even though sha256 is a fine hash
for other jobs. You want a hash that is DELIBERATELY SLOW and per-user unique.

-----------------------------------------------------------------------------
SALT & PEPPER (make each hash unique and precomputation useless)
-----------------------------------------------------------------------------
- SALT: a random, per-password value stored ALONGSIDE the hash. It makes two
  users with the same password get DIFFERENT hashes, so:
    * rainbow tables are useless (they'd need one table per salt), and
    * an attacker must crack each hash INDIVIDUALLY, not all at once.
  Salt is NOT secret; it just needs to be unique and random (use `secrets`).
- PEPPER: a secret value added to EVERY hash, kept OUTSIDE the database (in an
  HSM / app config / env). If only the DB leaks, the pepper (not in the DB) is
  still missing, so hashes can't be attacked. It is defense-in-depth, not a
  salt replacement.

-----------------------------------------------------------------------------
PASSWORD KDFs & WORK FACTORS (the slow, tunable hashes)
-----------------------------------------------------------------------------
Use a purpose-built password KDF with a tunable COST ("work factor"):
- PBKDF2  — HMAC repeated N times. Tune ITERATIONS. Stdlib-native
            (hashlib.pbkdf2_hmac). CPU-hard only (weakest vs GPUs/ASICs) but
            FIPS-approved and everywhere. We use it here (stdlib-only).
- bcrypt  — Blowfish-based, tune the 'cost' (log2 rounds). Battle-tested.
- scrypt  — MEMORY-hard: tune N (CPU/mem), r, p. Stdlib has hashlib.scrypt.
            Memory-hardness blunts GPU/ASIC cracking.
- Argon2  — modern winner (Password Hashing Competition). Memory- AND
            time-hard, tune memory/time/parallelism. Preferred today, but NOT
            in the Python stdlib (needs argon2-cffi), so this file uses PBKDF2.

Work factor = the tuning knob. Set it so a legitimate login costs ~50-250ms on
your hardware; that is negligible for one user but multiplies the attacker's
per-guess cost by the same factor. RAISE it over the years as hardware speeds up.

-----------------------------------------------------------------------------
THE STORAGE FORMAT (self-describing so you can upgrade later)
-----------------------------------------------------------------------------
We store a single string carrying everything needed to re-derive and verify —
but NEVER the password:

    pbkdf2_sha256 $ 210000 $ <base64 salt> $ <base64 derived-key>
    [ algo+hash ]  [iters]   [   salt   ]    [   hash output   ]

Encoding the algo and iteration count means you can bump the work factor or swap
algorithms later and still verify old hashes (and transparently re-hash on next
login). This is how real systems (Django's PBKDF2, passlib) do it.

-----------------------------------------------------------------------------
TIMING ATTACKS & CONSTANT-TIME COMPARE
-----------------------------------------------------------------------------
Comparing the stored hash to the computed one with `==` short-circuits on the
first differing byte, so the time taken LEAKS how many leading bytes matched. An
attacker can measure this to recover a secret byte-by-byte (a TIMING ATTACK).
Defense: `hmac.compare_digest`, which compares in CONSTANT TIME regardless of
where the first difference is. Rule: never use `==` on secrets/MACs/hashes.

    FLOW — register then login
    --------------------------
    register(pw):  salt = secrets.token_bytes(16)
                   dk   = PBKDF2(pw, salt, iters)
                   store  algo$iters$salt$dk         (no plaintext, ever)

    login(pw'):    parse stored -> algo, iters, salt, dk
                   dk' = PBKDF2(pw', salt, iters)
                   OK  = compare_digest(dk, dk')     (constant time)

-----------------------------------------------------------------------------
SECURE DEFAULT (what this file enforces)
-----------------------------------------------------------------------------
Random per-password salt from `secrets`, a slow PBKDF2 KDF with a high iteration
count, a self-describing stored format, and constant-time verification. Prevents
OFFLINE BRUTE FORCE, RAINBOW TABLES, and TIMING ATTACKS.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How do you store passwords?"
A: You don't store them. Hash with a slow, salted, purpose-built KDF (Argon2/
   scrypt/bcrypt/PBKDF2) with a tuned work factor; store algo+iters+salt+hash;
   verify in constant time. Never encryption, never a fast hash.

Q: "Why not sha256(password)?"
A: sha256 is fast by design, so it's cheap to brute-force offline, and unsalted
   it's rainbow-table-able. Passwords need a DELIBERATELY SLOW, SALTED hash.

Q: "What does the salt do, and does it need to be secret?"
A: It makes each hash unique so identical passwords differ and rainbow tables /
   bulk cracking fail; the attacker must crack each hash alone. It is NOT secret
   — just random and per-password. A separate SECRET pepper adds defense in depth.

Q: "Why compare_digest instead of ==?"
A: `==` short-circuits and leaks match length via timing (a timing attack).
   compare_digest is constant-time.

Q: "How do you migrate/upgrade hashes?"
A: Store the algo + work factor in the hash string. On successful login, if the
   parameters are below current policy, transparently re-hash the (now known)
   plaintext with the new params and overwrite. Old and new coexist.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

# --- Tunable parameters (the WORK FACTOR) -----------------------------------
# Iteration count is the knob: raise it as hardware gets faster. This value is
# in OWASP's recommended range for PBKDF2-HMAC-SHA256. Legit login pays it once
# (~tens of ms); an attacker pays it PER GUESS.
_ALGO = "pbkdf2_sha256"
_HASH_NAME = "sha256"
_DEFAULT_ITERATIONS = 210_000
_SALT_BYTES = 16          # 128-bit random salt from secrets (not `random`!)
_DK_LEN = 32              # 256-bit derived key


def _b64(raw: bytes) -> str:
    """URL-safe base64 without padding — compact and format-friendly."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    """Inverse of _b64, restoring the stripped '=' padding."""
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def hash_password(password: str, iterations: int = _DEFAULT_ITERATIONS) -> str:
    """Hash a password for storage. SECURE DEFAULT.

    - Fresh RANDOM salt per call from `secrets` (so two hashes of the same
      password DIFFER -> defeats rainbow tables and bulk cracking).
    - Slow PBKDF2-HMAC-SHA256 with a high, tunable iteration count (work factor)
      -> makes OFFLINE BRUTE FORCE expensive.
    - Returns a self-describing string 'algo$iters$salt$dk'; the plaintext is
      never stored or returned.
    """
    if not isinstance(password, str):
        raise TypeError("password must be a str")
    salt = secrets.token_bytes(_SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(_HASH_NAME, password.encode("utf-8"), salt,
                             iterations, dklen=_DK_LEN)
    return f"{_ALGO}${iterations}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    """Verify a password against a stored hash in CONSTANT TIME.

    Re-derives the key using the salt and iteration count parsed from `stored`,
    then compares with hmac.compare_digest (never `==`) so no TIMING ATTACK can
    read the hash out byte-by-byte. Returns False (never raises) on a malformed
    stored value, so a corrupt row can't crash the login path.
    """
    try:
        algo, iters_s, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    if algo != _ALGO:
        return False
    try:
        iterations = int(iters_s)
        salt = _unb64(salt_b64)
        expected = _unb64(dk_b64)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac(_HASH_NAME, password.encode("utf-8"), salt,
                                    iterations, dklen=len(expected))
    return hmac.compare_digest(candidate, expected)


def needs_rehash(stored: str, iterations: int = _DEFAULT_ITERATIONS) -> bool:
    """True if `stored` uses weaker params than current policy.

    Real systems call this on successful login and, if True, transparently
    re-hash the now-known plaintext with stronger params (upgrade-in-place).
    """
    try:
        algo, iters_s, _, _ = stored.split("$")
    except ValueError:
        return True
    return algo != _ALGO or int(iters_s) < iterations


# --- Demos ------------------------------------------------------------------

def demo_verify_roundtrip() -> None:
    """The correct password verifies; a wrong one does not."""
    stored = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", stored) is True
    assert verify_password("Tr0ub4dor&3", stored) is False
    assert verify_password("", stored) is False
    print("[ok] verify: right password True, wrong password False")


def demo_salt_makes_hashes_differ() -> None:
    """Two hashes of the SAME password differ -> random per-call salt works.

    Attack prevented: RAINBOW TABLES / bulk cracking. Identical passwords do NOT
    share a hash, so a precomputed table is useless and each hash must be
    attacked individually. Both still verify the same plaintext.
    """
    a = hash_password("hunter2")
    b = hash_password("hunter2")
    assert a != b, "same password produced identical hashes -> salt is broken!"
    # ...yet each verifies the original password.
    assert verify_password("hunter2", a) is True
    assert verify_password("hunter2", b) is True
    # And the salts really are different values inside the stored strings.
    assert a.split("$")[2] != b.split("$")[2]
    print("[ok] same password -> different salted hashes, both verify")


def demo_fast_unsalted_hash_is_insecure() -> None:
    """Show the WRONG way, then the fix.

    INSECURE (DO NOT DO THIS): sha256(password) with no salt. Two users with the
    same password collide to the SAME hash, so one rainbow table cracks both,
    and GPUs try billions/sec. Below we PROVE the collision, then contrast with
    the salted KDF that avoids it.
    """
    def insecure_hash(pw: str) -> str:                 # <-- DO NOT SHIP THIS
        return hashlib.sha256(pw.encode()).hexdigest()

    # INSECURE: identical passwords -> identical hashes (rainbow-table bait).
    assert insecure_hash("p@ssw0rd") == insecure_hash("p@ssw0rd")
    print("[insecure] plain sha256: identical passwords share a hash (crackable)")

    # FIX: the salted, slow KDF makes them differ and be expensive to crack.
    h1 = hash_password("p@ssw0rd")
    h2 = hash_password("p@ssw0rd")
    assert h1 != h2
    print("[fixed]    salted PBKDF2: identical passwords -> unique, slow hashes")


def demo_constant_time_compare() -> None:
    """Verification uses hmac.compare_digest, not ==.

    Attack prevented: TIMING ATTACK. `==` on bytes returns early at the first
    mismatching byte, leaking how much of the secret matched; compare_digest
    takes the same time regardless. We assert it behaves as a correct equality
    check (its security property — constant time — can't be asserted, but its
    USE here is the defense).
    """
    secret = hashlib.sha256(b"a").digest()
    same = hashlib.sha256(b"a").digest()
    other = hashlib.sha256(b"b").digest()
    assert hmac.compare_digest(secret, same) is True
    assert hmac.compare_digest(secret, other) is False
    print("[ok] constant-time compare_digest used for hash comparison")


def demo_work_factor_upgrade() -> None:
    """Old low-iteration hashes are detected for transparent upgrade."""
    weak = hash_password("s3cret", iterations=1_000)   # legacy, too fast
    strong = hash_password("s3cret")                   # current policy
    assert needs_rehash(weak) is True                  # flagged for re-hash
    assert needs_rehash(strong) is False
    # A weak hash STILL verifies (we can log the user in, then upgrade in place).
    assert verify_password("s3cret", weak) is True
    print("[ok] weak work factor detected -> upgrade-in-place on next login")


def main() -> None:
    demo_verify_roundtrip()
    demo_salt_makes_hashes_differ()
    demo_fast_unsalted_hash_is_insecure()
    demo_constant_time_compare()
    demo_work_factor_upgrade()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Passwords are HASHED (one-way), never ENCRYPTED (reversible). On breach the
#   attacker gets hashes, and the design goal is that those hashes are still
#   useless for logging in or recovering plaintext.
# - Fast hashes (md5/sha256-plain) are the WRONG tool: fast = cheap to brute
#   force, and unsalted = rainbow-table-able. Use a SLOW, purpose-built KDF
#   (Argon2 > scrypt > bcrypt > PBKDF2) with a tuned WORK FACTOR (~50-250ms/login).
# - SALT is random + per-password (from `secrets`, not `random`) and NOT secret;
#   it makes identical passwords hash differently, killing rainbow tables and
#   bulk cracking. PEPPER is a SECRET kept out of the DB for defense in depth.
# - Store a self-describing 'algo$iters$salt$hash' string so you can raise the
#   work factor or swap algorithms later and re-hash transparently on next login
#   (needs_rehash()). Argon2 isn't in the stdlib, so this file uses PBKDF2.
# - Verify with hmac.compare_digest, NEVER `==`: `==` short-circuits and leaks
#   match length, enabling a TIMING ATTACK. compare_digest is constant-time.
# - The two helpers to remember: hash_password() (random salt, slow KDF, encoded
#   output) and verify_password() (re-derive with stored salt+iters, compare in
#   constant time). Two hashes of the same password MUST differ.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP Password Storage Cheat Sheet — current Argon2/scrypt/bcrypt/
#   PBKDF2 parameters, salting, peppering, and work-factor upgrades —
#   https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
# - Argon2 spec paper — the Password Hashing Competition winner: the
#   memory-hard KDF design and why it beats PBKDF2 vs GPUs/ASICs —
#   https://www.password-hashing.net/argon2-specs.pdf
# - NIST SP 800-63B (Authentication & Lifecycle Management) — the
#   authoritative memorized-secret / verifier requirements —
#   https://pages.nist.gov/800-63-3/sp800-63b.html
# =============================================================================
