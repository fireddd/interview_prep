"""
=============================================================================
CAPSTONE — Secure Login Service (register + login, end to end)
=============================================================================

Probed at: Okta, Auth0, Google, Amazon, Stripe, Uber, Cloudflare, GitHub.

This capstone welds Phase 1 (Foundations & Passwords) into ONE service you
could defend in an interview: a `SecureLoginService` that registers users,
logs them in, throttles brute force, and resets forgotten passwords — with
every credential handled the way the days taught.

What is REAL vs SIMULATED:
  - REAL crypto throughout: `hashlib.pbkdf2_hmac` (the KDF), `secrets` for salts
    and reset tokens, `hmac.compare_digest` for every secret comparison.
  - The clock is INJECTED (a FakeClock) so lockout backoff and reset-token
    expiry are deterministic — no wall clock, no sleeps.
  - There is no network and no database; the "store" is an in-process dict.
    Only the transport is simulated; the security logic is production-shaped.

Days it draws from:
  - Day 01 (authN vs authZ, threat model): this is pure authN — proving WHO
    you are; every method fails CLOSED.
  - Day 02 (password storage & hashing): PBKDF2 with a random per-user salt, a
    self-describing `algo$iters$salt$dk` record, constant-time verify.
  - Day 03 (reset & credential attacks): single-use expiring hashed reset
    tokens, exponential-backoff lockout, and enumeration-resistant responses.

-----------------------------------------------------------------------------
THE FIVE PROPERTIES THIS SERVICE PROVES
-----------------------------------------------------------------------------
  1. Salted hashing      same password -> different stored hashes (random salt),
                         yet both verify. Kills rainbow tables / bulk cracking.
  2. Wrong pw rejected   constant-time verify; a wrong password never logs in.
  3. Lockout             N consecutive failures -> temporary, self-healing,
                         exponential-backoff lock (not a permanent DoS lever).
  4. Reset tokens        high-entropy, stored HASHED, single-use, expiring —
                         a leaked link is useless once used or once expired.
  5. No enumeration      login AND reset return the SAME response for unknown
                         vs known accounts, and do the SAME work (dummy-hash
                         path) so timing doesn't leak which accounts exist.

-----------------------------------------------------------------------------
STORED CREDENTIAL FORMAT (self-describing, upgradable)
-----------------------------------------------------------------------------
    pbkdf2_sha256 $ 210000 $ <b64 salt> $ <b64 derived-key>
    [ algo+hash ]  [iters]   [  salt  ]    [   hash output  ]

Encoding algo + iterations means the work factor can be raised later and old
hashes still verify (transparent re-hash on next login). The plaintext is
never stored, logged, or returned — the whole point.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Dict, Optional


# --- Injectable clock (deterministic lockout / expiry; no wall clock) --------

class FakeClock:
    """Test clock: time advances only when you call advance()."""

    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- Password hashing (Day 02): PBKDF2 + random salt + constant-time verify --

_ALGO = "pbkdf2_sha256"
_HASH_NAME = "sha256"
_DEFAULT_ITERATIONS = 210_000        # OWASP-range work factor; raise over time
_SALT_BYTES = 16                     # 128-bit random salt from `secrets`
_DK_LEN = 32                         # 256-bit derived key


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str, iterations: int = _DEFAULT_ITERATIONS) -> str:
    """Hash a password for storage with a FRESH random salt (secure default).

    Two hashes of the same password differ (defeats rainbow tables); the slow
    PBKDF2 KDF makes offline brute force expensive. Returns a self-describing
    'algo$iters$salt$dk' string — never the plaintext.
    """
    salt = secrets.token_bytes(_SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(_HASH_NAME, password.encode("utf-8"), salt,
                             iterations, dklen=_DK_LEN)
    return f"{_ALGO}${iterations}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    """Verify a password against a stored record in CONSTANT TIME.

    Re-derives the key with the salt+iterations parsed from `stored` and
    compares with hmac.compare_digest (never `==`) so timing can't read the
    hash byte-by-byte. Returns False (never raises) on a malformed record.
    """
    try:
        algo, iters_s, salt_b64, dk_b64 = stored.split("$")
        if algo != _ALGO:
            return False
        iterations = int(iters_s)
        salt = _unb64(salt_b64)
        expected = _unb64(dk_b64)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac(_HASH_NAME, password.encode("utf-8"), salt,
                                    iterations, dklen=len(expected))
    return hmac.compare_digest(candidate, expected)


# A fixed dummy record verified against when a user is UNKNOWN, so the unknown
# path does the SAME PBKDF2 work as the real path (uniform timing, no
# fast "user not found" short-circuit). Anti-enumeration (Day 03).
_DUMMY_RECORD = hash_password("dummy-password-never-matches")


# --- Reset tokens (Day 03): high-entropy, hashed, single-use, expiring -------

def _hash_token(token: str) -> bytes:
    """Store the HASH of a reset token so a DB leak yields no working links."""
    return hashlib.sha256(token.encode("utf-8")).digest()


@dataclass
class _ResetRecord:
    user_id: str
    token_hash: bytes
    expires_at: float
    used: bool = False


# --- Login throttle (Day 03): exponential-backoff, self-healing lockout ------

@dataclass
class _Throttle:
    failures: int = 0
    locked_until: float = 0.0


# --- The service ------------------------------------------------------------

UNIFORM_LOGIN_FAILURE = "invalid email or password"
UNIFORM_RESET_RESPONSE = "if that account exists, we sent a reset link"


@dataclass
class _User:
    user_id: str
    password_record: str


class SecureLoginService:
    """Register + login + throttle + reset, all fail-closed and enumeration-safe.

    Identity and credentials live server-side; the service returns booleans and
    uniform strings, never leaking whether an account exists.
    """

    def __init__(self, clock: FakeClock, *, lock_threshold: int = 3,
                 lock_base: float = 1.0, lock_max: float = 300.0,
                 reset_ttl: float = 900.0) -> None:
        self._clock = clock
        self._users: Dict[str, _User] = {}
        self._throttles: Dict[str, _Throttle] = {}
        self._resets: Dict[str, _ResetRecord] = {}       # keyed by hex(token hash)
        self._lock_threshold = lock_threshold
        self._lock_base = lock_base
        self._lock_max = lock_max
        self._reset_ttl = reset_ttl

    # -- registration --------------------------------------------------------

    def register(self, user_id: str, password: str) -> None:
        """Create a user, storing only a salted PBKDF2 hash of the password."""
        if user_id in self._users:
            raise ValueError("user already exists")
        self._users[user_id] = _User(user_id, hash_password(password))

    def stored_record(self, user_id: str) -> Optional[str]:
        """Test helper: the stored credential record (never the plaintext)."""
        u = self._users.get(user_id)
        return u.password_record if u else None

    # -- lockout -------------------------------------------------------------

    def is_locked(self, user_id: str) -> bool:
        t = self._throttles.get(user_id)
        return t is not None and self._clock.now() < t.locked_until

    def _record_failure(self, user_id: str) -> None:
        t = self._throttles.setdefault(user_id, _Throttle())
        t.failures += 1
        if t.failures >= self._lock_threshold:
            span = min(self._lock_base * (2 ** (t.failures - self._lock_threshold)),
                       self._lock_max)
            t.locked_until = self._clock.now() + span

    def _record_success(self, user_id: str) -> None:
        self._throttles.pop(user_id, None)

    # -- login ---------------------------------------------------------------

    def login(self, user_id: str, password: str) -> bool:
        """Return True only for a real, correct credential on an unlocked account.

        Enumeration-resistant: an unknown user still runs a PBKDF2 verify against
        a dummy record (uniform timing), and every failure surfaces the SAME
        UNIFORM_LOGIN_FAILURE message. Locked accounts fail closed.
        """
        if self.is_locked(user_id):
            return False
        user = self._users.get(user_id)
        if user is None:
            verify_password(password, _DUMMY_RECORD)     # uniform work, no leak
            return False
        if verify_password(password, user.password_record):
            self._record_success(user_id)
            return True
        self._record_failure(user_id)
        return False

    # -- password reset ------------------------------------------------------

    def request_reset(self, user_id: str) -> Optional[str]:
        """Issue a reset token for a KNOWN user; return it once (to email).

        Public callers get the SAME UNIFORM_RESET_RESPONSE regardless (see
        request_reset_response). This raw-token method returns None for unknown
        users so the caller cannot branch on it either.
        """
        if user_id not in self._users:
            return None
        token = secrets.token_urlsafe(32)                # 256 bits, unguessable
        th = _hash_token(token)
        self._resets[th.hex()] = _ResetRecord(
            user_id=user_id, token_hash=th,
            expires_at=self._clock.now() + self._reset_ttl,
        )
        return token

    def request_reset_response(self, user_id: str) -> str:
        """The user-facing reset entrypoint: always the SAME response string.

        Whether or not the account exists, the caller sees UNIFORM_RESET_RESPONSE
        — no account enumeration via the reset flow.
        """
        self.request_reset(user_id)                      # side effect only if real
        return UNIFORM_RESET_RESPONSE

    def consume_reset(self, token: str, new_password: str) -> bool:
        """Spend a reset token and set a new password. Fails closed.

        Rejects unknown / expired / already-used tokens (single-use). The token
        lookup is constant-time so validity doesn't leak via timing.
        """
        candidate = _hash_token(token)
        match: Optional[_ResetRecord] = None
        for rec in self._resets.values():                # constant-time scan
            if hmac.compare_digest(candidate, rec.token_hash):
                match = rec
        if match is None or match.used:
            return False
        if self._clock.now() >= match.expires_at:
            return False
        match.used = True                                # SINGLE USE: burn it
        self._users[match.user_id].password_record = hash_password(new_password)
        self._record_success(match.user_id)              # a reset clears any lock
        return True


# --- Demos ------------------------------------------------------------------

def demo_salt_makes_hashes_differ() -> None:
    print("Demo 1: same password -> different stored hashes (random salt)")
    clock = FakeClock(0.0)
    svc = SecureLoginService(clock)
    svc.register("alice", "correct horse battery staple")
    svc.register("alice2", "correct horse battery staple")   # same password
    rec_a = svc.stored_record("alice")
    rec_b = svc.stored_record("alice2")
    assert rec_a != rec_b, "identical passwords produced identical records -> salt broken"
    assert rec_a.split("$")[2] != rec_b.split("$")[2], "salts must differ"
    # ...yet both verify their (identical) password.
    assert svc.login("alice", "correct horse battery staple") is True
    assert svc.login("alice2", "correct horse battery staple") is True
    print("  two users, same password, different salted hashes, both log in")


def demo_wrong_password_rejected() -> None:
    print("Demo 2: wrong password is rejected (constant-time verify)")
    clock = FakeClock(0.0)
    svc = SecureLoginService(clock)
    svc.register("bob", "s3cret-pw")
    assert svc.login("bob", "s3cret-pw") is True
    assert svc.login("bob", "S3cret-pw") is False        # one char off
    assert svc.login("bob", "") is False
    print("  correct password True; wrong/empty password False")


def demo_lockout_after_failures() -> None:
    print("Demo 3: lockout after N failures, self-healing backoff (injected clock)")
    clock = FakeClock(0.0)
    svc = SecureLoginService(clock, lock_threshold=3, lock_base=1.0, lock_max=300.0)
    svc.register("carol", "hunter2")
    assert svc.is_locked("carol") is False
    for _ in range(3):                                   # threshold consecutive fails
        assert svc.login("carol", "wrong") is False
    assert svc.is_locked("carol") is True
    # Even the CORRECT password is refused while locked (fail closed).
    assert svc.login("carol", "hunter2") is False
    clock.advance(1.1)                                   # base * 2^0 = 1s lock elapses
    assert svc.is_locked("carol") is False
    assert svc.login("carol", "hunter2") is True         # unlocked + correct -> in
    print("  3 fails -> locked; correct pw refused while locked; lock self-heals")


def demo_reset_token_single_use_and_expiry() -> None:
    print("Demo 4: single-use, expiring, hashed reset token (injected clock)")
    clock = FakeClock(1000.0)
    svc = SecureLoginService(clock, reset_ttl=900.0)
    svc.register("dave", "old-password")

    token = svc.request_reset("dave")
    assert token is not None
    # The raw token is never stored; only its hash is (DB-leak safe).
    assert token not in repr(svc._resets)
    assert _hash_token(token).hex() in svc._resets

    # Consume once -> password changes; old password no longer works.
    assert svc.consume_reset(token, "new-password") is True
    assert svc.login("dave", "old-password") is False
    assert svc.login("dave", "new-password") is True

    # SINGLE USE: the same token cannot be replayed.
    assert svc.consume_reset(token, "attacker-password") is False

    # A fresh token that EXPIRES is rejected (window shut).
    token2 = svc.request_reset("dave")
    clock.advance(901)
    assert svc.consume_reset(token2, "too-late") is False
    assert svc.login("dave", "new-password") is True     # unchanged
    print("  reset works once within its window; reused/expired tokens rejected")


def demo_no_account_enumeration() -> None:
    print("Demo 5: unknown vs known accounts are indistinguishable")
    clock = FakeClock(0.0)
    svc = SecureLoginService(clock)
    svc.register("erin", "realpw")

    # LOGIN path: wrong password for a real user and an unknown user both fail
    # with the SAME boolean and the SAME uniform message.
    assert svc.login("erin", "wrong") is False
    assert svc.login("ghost", "whatever") is False
    assert UNIFORM_LOGIN_FAILURE == "invalid email or password"

    # RESET path: known and unknown users get the identical response string.
    known = svc.request_reset_response("erin")
    unknown = svc.request_reset_response("does-not-exist")
    assert known == unknown == UNIFORM_RESET_RESPONSE
    # ...but a token was only actually minted for the real user.
    assert len(svc._resets) == 1
    print("  login + reset give identical responses for unknown vs known accounts")


def main() -> None:
    demo_salt_makes_hashes_differ()
    print()
    demo_wrong_password_rejected()
    print()
    demo_lockout_after_failures()
    print()
    demo_reset_token_single_use_and_expiry()
    print()
    demo_no_account_enumeration()
    print("\nCapstone passed: salted PBKDF2, constant-time verify, backoff "
          "lockout, single-use expiring reset tokens, and no account enumeration.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Never store passwords; hash with a slow, SALTED, purpose-built KDF (PBKDF2
#   here, Argon2/scrypt/bcrypt in prod) and verify with hmac.compare_digest. Two
#   hashes of the same password MUST differ (random per-user salt).
# - Lockout must be TEMPORARY with exponential backoff and reset-on-success, so
#   it slows brute force / stuffing / spraying without becoming a permanent DoS
#   lever against the real user. Even a correct password is refused while locked.
# - Reset tokens are a second auth channel: high-entropy from `secrets`, stored
#   HASHED, SHORT-lived, and SINGLE-USE, compared in constant time. A leaked link
#   dies on first use or at expiry.
# - Account enumeration leaks through DIFFERENT responses or DIFFERENT timing.
#   Return one uniform message for login and one for reset, and do the SAME work
#   either way (verify unknown users against a dummy PBKDF2 record).
# - The store-format 'algo$iters$salt$hash' is self-describing, so the work
#   factor can be raised later and old hashes re-hashed transparently on login.
# - Every method fails CLOSED: unknown user, wrong password, locked account,
#   expired/used token -> denied, never an exception the caller can misread.
# =============================================================================
