"""
Exercise — Day 3: Password Reset & Credential Attacks

Python 3 stdlib only. Uses REAL crypto (secrets/hashlib/hmac). Deterministic
(injected clock — no real sleep). Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a single-use, expiring, HASHED-at-rest password-reset token service.
issue(user_id) returns a raw high-entropy token (to email once) and stores only
its hash with an expiry; consume(token) returns the user_id exactly once, within
the window, else None. Then reason about credential attacks in the quiz.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. WHAT ATTACK does making a reset token SINGLE-USE and SHORT-LIVED prevent,
    and how?
Q2. Why store the HASH of the reset token instead of the token itself?
Q3. Credential stuffing vs password spraying — what's the difference, and why
    does per-account lockout alone stop neither?
Q4. In a breach-check via k-anonymity, what exactly does the client send to the
    breach service, and why does that preserve privacy?
Q5. Two ways a login endpoint can leak WHETHER an account exists (user
    enumeration), and the defense for each.

--- ANSWERS ---
A1. REPLAY of a leaked link. A short expiry shrinks the window a captured link
    (browser history, forwarded email, proxy logs) is valid; single-use means
    that once it's consumed it can never be used again, so a replayed link fails.
A2. So a database leak yields NO working reset links — the attacker gets only
    hashes and can't reverse them to tokens (same reasoning as password hashing).
A3. Stuffing replays leaked username+password PAIRS (many accounts, one guess
    each); spraying tries a few common passwords across MANY accounts, staying
    under the lockout threshold. Per-account lockout barely bites stuffing (one
    try per account) and spraying deliberately stays below it — you need per-IP/
    global throttling, breach checks, and MFA.
A4. Only the first 5 hex chars of SHA1(password) — a prefix. The service returns
    all suffixes under that prefix; the client compares locally. The full hash/
    password never leaves the client, hiding it among 'k' candidates.
A5. (1) Different MESSAGES ("no such user" vs "wrong password") — fix with one
    uniform message. (2) Different TIMING (fast "user not found" vs slow hash
    verify) — fix by verifying unknown users against a DUMMY hash so both paths
    cost the same.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement PasswordResetService:
  - issue(user_id) -> raw token from secrets.token_urlsafe(32); store its
    sha256 hash, the user_id, and now()+ttl; return the raw token.
  - consume(token) -> hash it, find the record by CONSTANT-TIME compare; return
    the user_id only if it exists, is not used, and is not expired; mark it used.
    Otherwise None.
Time comes from the injected clock (clock.now()); no real sleep.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Dict, Optional


class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class PasswordResetService:
    def __init__(self, clock: FakeClock, ttl_seconds: float = 900.0):
        # TODO(you): store clock, ttl, and a dict of records.
        raise NotImplementedError

    def issue(self, user_id: str) -> str:
        # TODO(you): secrets token; store its hash + expiry; return raw token.
        raise NotImplementedError

    def consume(self, token: str) -> Optional[str]:
        # TODO(you): constant-time lookup; enforce not-used and not-expired;
        # mark used; return user_id or None.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


@dataclass
class _Record:
    user_id: str
    token_hash: bytes
    expires_at: float
    used: bool = False


class _RefResetService:
    def __init__(self, clock: FakeClock, ttl_seconds: float = 900.0):
        self._clock = clock
        self._ttl = ttl_seconds
        self._records: Dict[str, _Record] = {}

    def issue(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        th = _hash_token(token)
        self._records[th.hex()] = _Record(
            user_id=user_id, token_hash=th,
            expires_at=self._clock.now() + self._ttl,
        )
        return token

    def consume(self, token: str) -> Optional[str]:
        candidate = _hash_token(token)
        match: Optional[_Record] = None
        for rec in self._records.values():
            if hmac.compare_digest(candidate, rec.token_hash):
                match = rec
        if match is None or match.used:
            return None
        if self._clock.now() >= match.expires_at:
            return None
        match.used = True
        return match.user_id


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = FakeClock(1000.0)
    svc = _RefResetService(clock, ttl_seconds=900)

    # valid once
    token = svc.issue("u1")
    assert svc.consume(token) == "u1"
    # single-use: cannot replay
    assert svc.consume(token) is None

    # expiry closes the window
    t2 = svc.issue("u2")
    clock.advance(901)
    assert svc.consume(t2) is None

    # unknown/garbage token fails closed
    assert svc.consume("not-a-token") is None

    # stored HASHED: the raw token is nowhere in the store
    t3 = svc.issue("u3")
    assert t3 not in repr(svc._records)
    assert _hash_token(t3).hex() in svc._records

    # tokens are high-entropy and unique
    a, b = svc.issue("x"), svc.issue("x")
    assert a != b and len(a) >= 32


if __name__ == "__main__":
    tests()
    print("All tests passed.")
