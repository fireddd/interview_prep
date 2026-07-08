"""
=============================================================================
Day 3 — Password Reset & Credential Attacks
=============================================================================

Probed at: Okta, Auth0, Google, Amazon, Stripe, Uber, Cloudflare, GitHub.

Storing passwords well (Day 2) is only half the job. The reset flow, the login
throttle, and the "does this account exist?" leak are where real breaches
happen. This file runs REAL crypto — reset tokens come from `secrets`, token
lookup and any secret comparison use `hmac.compare_digest`, and the clock is
injected so lockout/expiry are deterministic (no wall-clock sleep).

-----------------------------------------------------------------------------
SINGLE-USE, EXPIRING RESET TOKENS (the flow)
-----------------------------------------------------------------------------
A password reset is a SECOND authentication channel (usually email). It must be
as hard to abuse as the password itself.

    User               Server                         Email
     | "reset me"        |                              |
     | ----------------> | token = secrets.token_urlsafe(32)   (high entropy)
     |                   | store HASH(token), user, expiry, used=False
     |                   | ------ email link ?t=<token> ------> |
     |                   |                              | user clicks
     | ?t=<token> + newpw|                              |
     | ----------------> | look up by HASH(token):              |
     |                   |   * exists?  * not expired? * not used?
     |                   |   -> set new password, mark used=True (SINGLE USE)
     |                   | (all failures: identical generic response)

Rules that matter:
- HIGH ENTROPY: secrets.token_urlsafe(32) = 256 bits. Unguessable — no brute
  force. NEVER `random` (predictable) and never a sequential id.
- SHORT EXPIRY: 15-60 min. Shrinks the window a leaked link is useful (REPLAY).
- SINGLE USE: consuming the token invalidates it, so a leaked-then-used link
  (browser history, email forward, proxy logs) can't be REPLAYED.
- STORE A HASH of the token, not the token itself: then a DB leak doesn't hand
  the attacker working reset links (same logic as password hashing).
- CONSTANT-TIME lookup/compare on the token so you don't leak validity by timing.

-----------------------------------------------------------------------------
CREDENTIAL STUFFING vs PASSWORD SPRAYING (know the difference)
-----------------------------------------------------------------------------
- CREDENTIAL STUFFING: replay username+password pairs LEAKED from other breaches
  ("users reuse passwords"). Many accounts, one guess each, using real leaked
  combos. Per-account lockout barely helps (one try per account); you need
  breach checks + MFA + anomaly detection.
- PASSWORD SPRAYING: try a FEW common passwords ('Winter2024!') across MANY
  accounts, staying under any per-account lockout. Defeats naive per-account
  counters; you also need per-IP / global throttling and detection.

    stuffing:  (u1,p1),(u2,p2),(u3,p3)...   distinct leaked pairs
    spraying:  (u1,P),(u2,P),(u3,P)...      one common P across everyone

-----------------------------------------------------------------------------
RATE LIMITING / LOCKOUT WITH BACKOFF
-----------------------------------------------------------------------------
Slow the attacker without locking out real users:
- Count consecutive FAILURES per account (and per IP for spraying).
- After a threshold, apply EXPONENTIAL BACKOFF: the account is temporarily
  locked for base * 2^(failures - threshold), capped at a max. A correct login
  resets the counter.
- Prefer a temporary timed lock (self-heals) over a permanent lock (which
  becomes a DENIAL-OF-SERVICE lever: an attacker locks out a victim on purpose).
This raises the cost of BRUTE FORCE / STUFFING / SPRAYING to impractical.

-----------------------------------------------------------------------------
BREACH CHECK VIA k-ANONYMITY (the range-query trick)
-----------------------------------------------------------------------------
You want to block passwords known to be in breach corpora WITHOUT sending the
password (or its full hash) anywhere. The k-anonymity model (Have I Been Pwned's
"range" API):
    1. Client computes SHA1(password), takes the first 5 hex chars = PREFIX.
    2. Client sends ONLY the 5-char prefix to the service.
    3. Service returns ALL suffixes it has under that prefix (hundreds of them).
    4. Client checks LOCALLY whether its suffix is in that list.
The service never learns the full hash — the password is hidden in a crowd of
'k' candidates sharing the prefix. Below we simulate this range query fully in
process (no network) to show the mechanism. Use it at REGISTRATION and PASSWORD
CHANGE to reject already-breached passwords.

-----------------------------------------------------------------------------
USER-ENUMERATION AVOIDANCE (uniform responses & timing)
-----------------------------------------------------------------------------
If "wrong password" and "no such user" look different — different message,
different status, or different RESPONSE TIME — an attacker learns which accounts
exist (USER ENUMERATION), then targets those with stuffing/spraying/phishing.
Defenses:
- UNIFORM MESSAGE: login always says "invalid email or password", never "no such
  user" vs "wrong password". Reset always says "if that account exists, we sent
  a link" whether or not it existed.
- UNIFORM TIMING: do the SAME work either way. If the user is unknown, verify
  the password against a DUMMY hash anyway so both paths take the same time (no
  fast "user not found" short-circuit).

-----------------------------------------------------------------------------
SECURE DEFAULT (what this file enforces)
-----------------------------------------------------------------------------
Reset tokens: high-entropy (`secrets`), stored HASHED, single-use, expiring,
constant-time compared. Logins: failure counting with exponential backoff and a
DUMMY-hash path so unknown users cost the same time. Prevents REPLAY, BRUTE
FORCE / STUFFING / SPRAYING, and USER ENUMERATION.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Design a secure password-reset flow."
A: High-entropy token from `secrets`, emailed as a link; store only its HASH;
   short expiry; SINGLE USE (mark consumed); constant-time lookup; uniform "if
   the account exists..." response. That covers guessing, replay, DB leak, and
   enumeration.

Q: "Credential stuffing vs password spraying?"
A: Stuffing replays leaked user+password PAIRS (many accounts, one try each);
   spraying tries a few common passwords across many accounts under the lockout
   threshold. Per-account lockout alone stops neither — add per-IP/global
   throttling, breach checks, and MFA.

Q: "How do you check a password against breaches without leaking it?"
A: k-anonymity range query: send only the first 5 chars of its SHA1, receive all
   matching suffixes, compare locally. The service never sees the full hash.

Q: "Why can lockout be dangerous, and how do you avoid enumeration?"
A: A permanent lock is a DoS lever (attacker locks victims out) — use temporary
   timed backoff that self-heals. Avoid enumeration with uniform messages AND
   uniform timing (verify against a dummy hash for unknown users).
=============================================================================
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Set


# --- Injectable clock (deterministic expiry / lockout, no real sleep) -------

class FakeClock:
    """Test clock: time only moves when you advance() it."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- Single-use, expiring password-reset tokens -----------------------------

@dataclass
class _ResetRecord:
    user_id: str
    token_hash: bytes      # we store the HASH, never the raw token
    expires_at: float
    used: bool = False


def _hash_token(token: str) -> bytes:
    """Hash a reset token for storage. A DB leak then yields no working links."""
    return hashlib.sha256(token.encode("utf-8")).digest()


class PasswordResetService:
    """Issue and consume single-use, expiring, hashed reset tokens.

    issue() returns the RAW token exactly once (to email to the user); the store
    keeps only its hash. consume() enforces exists + not-expired + not-used and
    is CONSTANT-TIME in its token comparison. All of this defends REPLAY (short
    expiry + single use), guessing (256-bit entropy), and DB-leak reuse (hashed
    at rest).
    """

    def __init__(self, clock: FakeClock, ttl_seconds: float = 900.0):
        self._clock = clock
        self._ttl = ttl_seconds
        self._records: Dict[str, _ResetRecord] = {}   # keyed by hex(token_hash)

    def issue(self, user_id: str) -> str:
        """Create a token for `user_id`; return the RAW token (email this once)."""
        token = secrets.token_urlsafe(32)             # 256 bits, unguessable
        th = _hash_token(token)
        self._records[th.hex()] = _ResetRecord(
            user_id=user_id,
            token_hash=th,
            expires_at=self._clock.now() + self._ttl,
        )
        return token

    def consume(self, token: str) -> Optional[str]:
        """Validate & spend a token. Return the user_id on success, else None.

        Fails closed (None) if unknown, expired, or already used. The lookup and
        comparison are constant-time so token validity doesn't leak via timing.
        """
        candidate = _hash_token(token)
        # Constant-time scan: compare against every stored hash, don't early-out.
        match: Optional[_ResetRecord] = None
        for rec in self._records.values():
            if hmac.compare_digest(candidate, rec.token_hash):
                match = rec
        if match is None:
            return None
        if match.used:
            return None                               # SINGLE USE enforced
        if self._clock.now() >= match.expires_at:
            return None                               # expired -> replay window shut
        match.used = True                             # spend it: no reuse/replay
        return match.user_id


# --- Login throttle: failure counting with exponential backoff --------------

class LoginThrottle:
    """Per-account failure counter with exponential backoff lockout.

    After `threshold` consecutive failures the account is locked for
    base * 2^(failures - threshold) seconds, capped at `max_lock`. A success
    resets the counter. The lock is TEMPORARY (self-heals) so it can't be abused
    as a permanent denial-of-service against a victim. Raises the cost of BRUTE
    FORCE / CREDENTIAL STUFFING / SPRAYING.
    """

    def __init__(self, clock: FakeClock, threshold: int = 3,
                 base: float = 1.0, max_lock: float = 300.0):
        self._clock = clock
        self._threshold = threshold
        self._base = base
        self._max_lock = max_lock
        self._failures: Dict[str, int] = {}
        self._locked_until: Dict[str, float] = {}

    def is_locked(self, user_id: str) -> bool:
        until = self._locked_until.get(user_id)
        return until is not None and self._clock.now() < until

    def record_failure(self, user_id: str) -> None:
        n = self._failures.get(user_id, 0) + 1
        self._failures[user_id] = n
        if n >= self._threshold:
            lock = min(self._base * (2 ** (n - self._threshold)), self._max_lock)
            self._locked_until[user_id] = self._clock.now() + lock

    def record_success(self, user_id: str) -> None:
        self._failures.pop(user_id, None)
        self._locked_until.pop(user_id, None)


# --- Breach check via k-anonymity range query (in-process simulation) -------
# NOTE: real deployments call an EXTERNAL range API (e.g. HIBP) over the network.
# We SIMULATE that service in-process so the mechanism runs deterministically
# with no network. The privacy property is identical: only a 5-char SHA1 prefix
# ever leaves the client; the service returns all suffixes under that prefix.

class _BreachRangeService:
    """Simulated breach corpus exposing a k-anonymity RANGE query.

    Stores SHA1 hashes of known-breached passwords. query_range(prefix) returns
    all suffixes sharing that 5-hex-char prefix — never the full hash, never the
    password. The client compares locally.
    """

    def __init__(self, breached_passwords: List[str]):
        self._suffixes_by_prefix: Dict[str, Set[str]] = {}
        for pw in breached_passwords:
            digest = hashlib.sha1(pw.encode("utf-8")).hexdigest().upper()
            prefix, suffix = digest[:5], digest[5:]
            self._suffixes_by_prefix.setdefault(prefix, set()).add(suffix)

    def query_range(self, prefix: str) -> Set[str]:
        """Return every stored suffix under `prefix` (the 'k' anonymity crowd)."""
        return set(self._suffixes_by_prefix.get(prefix.upper(), set()))


def is_password_breached(password: str, service: _BreachRangeService) -> bool:
    """Client side of k-anonymity: send only a 5-char prefix, compare locally.

    The full password and full hash NEVER leave this function. We hash locally,
    send the 5-char prefix, and check whether our suffix is in the returned set.
    """
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    return suffix in service.query_range(prefix)      # only the prefix was sent


# --- Enumeration-resistant login --------------------------------------------

# A fixed dummy hash to verify against when the user is UNKNOWN, so the unknown-
# user path does the same expensive work as the known-user path (uniform timing).
_DUMMY_HASH = hashlib.pbkdf2_hmac(
    "sha256", b"dummy-password", b"dummy-salt-1234567", 210_000, dklen=32
)

UNIFORM_LOGIN_FAILURE = "invalid email or password"


def login(user_id: str, password: str, users: Dict[str, bytes],
          verify: Callable[[str, bytes], bool]) -> bool:
    """Enumeration-resistant credential check.

    `users` maps user_id -> a stored hash. If the user is UNKNOWN we still run a
    verify against a dummy hash so timing is uniform (no fast 'user not found'
    short-circuit) and callers should return the SAME generic message either way.
    Returns True only on a real, correct credential. Prevents USER ENUMERATION.
    """
    stored = users.get(user_id)
    if stored is None:
        verify("", _DUMMY_HASH)        # same work as the real path (uniform timing)
        return False
    return verify(password, stored)


# --- Demos ------------------------------------------------------------------

def demo_reset_token_single_use_and_expiry() -> None:
    """A reset token works once, within its window, and never again.

    Attack prevented: REPLAY. A leaked link (browser history, forwarded email)
    is useless after it's used once or after it expires.
    """
    clock = FakeClock(1000.0)
    svc = PasswordResetService(clock, ttl_seconds=900)
    token = svc.issue("u1")
    # Valid within the window -> returns the user id.
    assert svc.consume(token) == "u1"
    # SINGLE USE: the same token cannot be replayed.
    assert svc.consume(token) is None
    # A fresh token that EXPIRES is rejected (window shut).
    token2 = svc.issue("u1")
    clock.advance(901)
    assert svc.consume(token2) is None
    # An unknown/garbage token is rejected (fails closed).
    assert svc.consume("not-a-real-token") is None
    print("[ok] reset token: single-use, expiring, unguessable")


def demo_reset_token_stored_hashed() -> None:
    """The raw token is never stored; only its hash is. DB leak yields no links."""
    clock = FakeClock(0.0)
    svc = PasswordResetService(clock)
    token = svc.issue("u7")
    # The stored records are keyed by the token HASH, and the raw token is
    # nowhere in them.
    stored_blob = repr(svc._records)  # noqa: SLF001 (test introspection)
    assert token not in stored_blob
    assert _hash_token(token).hex() in svc._records
    print("[ok] reset token stored HASHED, not in plaintext")


def demo_lockout_backoff() -> None:
    """Repeated failures lock the account temporarily; success clears it.

    Attack prevented: BRUTE FORCE / CREDENTIAL STUFFING / SPRAYING — each guess
    gets more expensive, and the lock self-heals so it isn't a DoS on the victim.
    """
    clock = FakeClock(0.0)
    throttle = LoginThrottle(clock, threshold=3, base=1.0, max_lock=300)
    assert throttle.is_locked("u1") is False
    for _ in range(3):
        throttle.record_failure("u1")
    assert throttle.is_locked("u1") is True           # locked after threshold
    clock.advance(0.5)
    assert throttle.is_locked("u1") is True            # still within backoff
    clock.advance(1.0)
    assert throttle.is_locked("u1") is False           # lock self-healed
    # More failures => longer lock (exponential backoff).
    for _ in range(2):
        throttle.record_failure("u1")                  # now 5 failures
    assert throttle.is_locked("u1") is True
    # A correct login clears everything.
    throttle.record_success("u1")
    assert throttle.is_locked("u1") is False
    print("[ok] exponential-backoff lockout, self-healing, reset on success")


def demo_breach_check_k_anonymity() -> None:
    """Breached passwords are flagged; only a 5-char prefix ever 'leaves'.

    Attack prevented: reuse of already-CRACKED passwords, checked WITHOUT leaking
    the candidate password to the breach service (k-anonymity range query).
    """
    service = _BreachRangeService(["password", "123456", "Winter2024!"])
    assert is_password_breached("password", service) is True
    assert is_password_breached("Winter2024!", service) is True
    # A strong, unbreached password is not flagged.
    assert is_password_breached("f9!Kx2$mQ7vLp0Wr", service) is False
    # Demonstrate the privacy property: what the client sends is just a prefix.
    digest = hashlib.sha1("password".encode()).hexdigest().upper()
    sent_prefix = digest[:5]
    assert len(sent_prefix) == 5                       # only 5 hex chars sent
    print("[ok] k-anonymity breach check: only a 5-char prefix is sent")


def demo_enumeration_uniform_response() -> None:
    """Unknown user and wrong password both fail the SAME way.

    Attack prevented: USER ENUMERATION. The unknown-user path still runs a verify
    (uniform timing) and callers return one uniform message for both cases.
    """
    # A trivial verify: does the plaintext match the stored 'hash' (bytes)?
    def verify(pw: str, stored: bytes) -> bool:
        return hmac.compare_digest(pw.encode("utf-8"), stored)

    users = {"alice": b"realpw"}
    # Wrong password for a real user -> False.
    assert login("alice", "wrong", users, verify) is False
    # Unknown user -> also False, via the same dummy-verify path.
    assert login("ghost", "whatever", users, verify) is False
    # Correct credential -> True.
    assert login("alice", "realpw", users, verify) is True
    # Both failure cases surface the SAME generic message.
    assert UNIFORM_LOGIN_FAILURE == "invalid email or password"
    print("[ok] unknown-user and wrong-password fail identically (no enumeration)")


def main() -> None:
    demo_reset_token_single_use_and_expiry()
    demo_reset_token_stored_hashed()
    demo_lockout_backoff()
    demo_breach_check_k_anonymity()
    demo_enumeration_uniform_response()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A password reset is a second auth channel: use a HIGH-ENTROPY token from
#   `secrets` (never `random`/sequential), store only its HASH, keep it SHORT-
#   lived and SINGLE-USE, and compare constant-time. That covers guessing, DB
#   leak, and REPLAY of a leaked link.
# - Credential STUFFING replays leaked user+password pairs (many accounts, one
#   try each); password SPRAYING tries a few common passwords across many
#   accounts under the lockout line. Per-account lockout alone stops neither —
#   add per-IP/global throttling, breach checks, and MFA.
# - Lockout should be TEMPORARY with EXPONENTIAL BACKOFF and reset-on-success, so
#   it slows attackers without becoming a permanent DoS lever against victims.
# - Breach checks use k-ANONYMITY: send only the first 5 chars of the password's
#   SHA1, get back all matching suffixes, compare LOCALLY. The service never sees
#   the full hash or password. Run it at registration and password change.
# - USER ENUMERATION leaks through differing messages OR timing. Use one uniform
#   message ("invalid email or password" / "if the account exists...") and do the
#   SAME work either way — verify unknown users against a DUMMY hash.
# - Every defense here maps to a named attack: entropy+expiry+single-use ->
#   guessing/replay; hashed-at-rest -> DB leak; backoff -> brute force/stuffing/
#   spraying; k-anonymity -> reuse-without-leaking; uniform response -> enumeration.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP Forgot Password Cheat Sheet — secure reset design: high-
#   entropy single-use expiring tokens and uniform, non-enumerable replies —
#   https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html
# - OWASP Credential Stuffing Prevention Cheat Sheet — stuffing vs
#   spraying defenses: throttling, breach checks, MFA, fingerprinting —
#   https://cheatsheetseries.owasp.org/cheatsheets/Credential_Stuffing_Prevention_Cheat_Sheet.html
# - Cloudflare — Validating Leaked Passwords with k-Anonymity — the
#   exact HIBP range-query mechanism this file simulates —
#   https://blog.cloudflare.com/validating-leaked-passwords-with-k-anonymity/
# =============================================================================
