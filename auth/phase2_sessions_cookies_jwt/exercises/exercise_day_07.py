"""
Exercise — Day 07: Token Lifecycle (Access/Refresh, Rotation, Reuse Detection)

Implement refresh-token ROTATION with REUSE DETECTION: each refresh token is
single-use, and replaying an already-rotated token revokes the entire family.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why split auth into a short-lived access token and a long-lived refresh
    token instead of one long-lived token?
Q2. What does "rotation" mean for refresh tokens, and why single-use?
Q3. When a refresh token that was already rotated away is presented again, what
    do you do, and why the whole family rather than just that token?
Q4. Can you revoke a pure stateless JWT before it expires? What are the two
    levers you actually have?
Q5. (Attack/insecurity) A frontend stores the refresh token in localStorage.
    What attack becomes catastrophic, and what storage is safer?

--- ANSWERS ---
A1. Short access = cheap stateless verification on every request and a small
    theft window; long refresh (kept server-side, sent only to /refresh) = long
    sessions AND revocability. The split gives you both.
A2. Each /refresh exchange retires the presented refresh token and issues a new
    one; the old one is single-use. This makes a stolen-then-replayed token
    detectable.
A3. Treat it as theft: you can't tell the legit holder from the thief, so revoke
    the ENTIRE token family (all descendants), forcing a fresh login. Revoking
    only the one token would leave the thief's newer token alive.
A4. Not a pure stateless one — that's the tradeoff. Levers: keep the access TTL
    SHORT (small window), and/or maintain a jti DENYLIST the verifier checks
    (reintroduces state in exchange for revocability).
A5. XSS becomes catastrophic: any injected script reads localStorage and steals
    the long-lived refresh token. An HttpOnly Secure cookie is safer (JS can't
    read it); you then defend CSRF with SameSite + tokens.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field


class TokenReuseError(Exception):
    pass


class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass
class Family:
    user: str
    active: str
    used: set = field(default_factory=set)
    revoked: bool = False


class TokenService:
    def __init__(self, clock: FakeClock, refresh_ttl: float = 1_209_600.0):
        self._clock = clock
        self._refresh_ttl = refresh_ttl
        self._families: dict[str, Family] = {}
        self._expiry: dict[str, float] = {}
        self._index: dict[str, str] = {}       # refresh token -> family id

    def login(self, user: str) -> str:
        # TODO(you): create a family, return the first refresh token.
        raise NotImplementedError

    def refresh(self, refresh_token: str) -> str:
        # TODO(you): validate; if the token is already 'used' (or not active),
        # REVOKE the whole family and raise TokenReuseError; else rotate and
        # return a new refresh token. Also enforce the absolute cap.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefService:
    def __init__(self, clock: FakeClock, refresh_ttl: float = 1_209_600.0):
        self._clock = clock
        self._refresh_ttl = refresh_ttl
        self._families: dict[str, Family] = {}
        self._expiry: dict[str, float] = {}
        self._index: dict[str, str] = {}

    def login(self, user: str) -> str:
        fid = secrets.token_urlsafe(16)
        r = secrets.token_urlsafe(32)
        self._families[fid] = Family(user=user, active=r)
        self._expiry[fid] = self._clock.now() + self._refresh_ttl
        self._index[r] = fid
        return r

    def _revoke(self, fid: str) -> None:
        self._families[fid].revoked = True

    def refresh(self, refresh_token: str) -> str:
        fid = self._index.get(refresh_token)
        if fid is None:
            raise TokenReuseError("unknown refresh token")
        fam = self._families[fid]
        if fam.revoked:
            raise TokenReuseError("family revoked")
        if self._clock.now() >= self._expiry[fid]:
            self._revoke(fid)
            raise TokenReuseError("family expired")
        if refresh_token in fam.used or refresh_token != fam.active:
            self._revoke(fid)                          # theft response
            raise TokenReuseError("reuse detected -> family revoked")
        fam.used.add(refresh_token)
        new_r = secrets.token_urlsafe(32)
        fam.active = new_r
        self._index[new_r] = fid
        return new_r


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = FakeClock(0.0)
    svc = _RefService(clock)

    # normal rotation chain
    r1 = svc.login("alice")
    r2 = svc.refresh(r1)
    assert r2 != r1
    r3 = svc.refresh(r2)
    assert r3 != r2

    # REUSE DETECTION: replay a rotated-away token -> family revoked
    clock2 = FakeClock(0.0)
    svc2 = _RefService(clock2)
    a1 = svc2.login("bob")
    a2 = svc2.refresh(a1)          # a1 now used
    try:
        svc2.refresh(a1)          # replay old token
        raise AssertionError("reuse must raise")
    except TokenReuseError:
        pass
    # the whole family is dead: even the thief's a2 is worthless now
    try:
        svc2.refresh(a2)
        raise AssertionError("family revocation must kill descendants")
    except TokenReuseError:
        pass

    # absolute cap
    clock3 = FakeClock(0.0)
    svc3 = _RefService(clock3, refresh_ttl=1000)
    r = svc3.login("carol")
    clock3.advance(1001)
    try:
        svc3.refresh(r)
        raise AssertionError("past absolute cap must fail")
    except TokenReuseError:
        pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")
