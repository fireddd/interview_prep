"""
=============================================================================
Day 07 — Token Lifecycle: Access vs Refresh, Rotation & Revocation
=============================================================================

Probed at: Okta/Auth0-style, Amazon, Stripe, Uber, Google, Cloudflare.

Day 6 gave us a stateless token that's hard to revoke. This file is the answer
to "so how do you actually run tokens in production?": a SHORT-LIVED access
token you send on every request, plus a LONG-LIVED refresh token you exchange
for new access tokens. Then the two hard parts interviewers push on: ROTATING
refresh tokens with REUSE DETECTION, and REVOCATION (a stateful denylist) — the
place the stateless dream meets reality.

-----------------------------------------------------------------------------
WHY TWO TOKENS
-----------------------------------------------------------------------------
  Access token   short TTL (e.g. 5-15 min). Sent on EVERY API call. Stateless
                 (a JWT), verified with no DB hit. If stolen, it dies fast.
  Refresh token  long TTL (days/weeks). Sent ONLY to the auth server's /refresh
                 endpoint to mint a new access token. Rarely transmitted =>
                 smaller exposure. Stored server-side so it CAN be revoked.

  The split buys you: cheap stateless verification on the hot path (access) AND
  revocability + long sessions on the cold path (refresh). Best of both.

-----------------------------------------------------------------------------
FLOW — refresh with ROTATION
-----------------------------------------------------------------------------

  Client                                  Auth server (refresh store)
    |  login ok                             |
    |  access(5m) + refresh R1              |  store: family F {R1 active}
    |<--------------------------------------|
    |   ... 5 min later, access expired ... |
    |  POST /refresh   R1                    |
    |-------------------------------------->|  R1 valid -> ROTATE:
    |                                        |  retire R1, issue R2
    |  access(5m) + refresh R2               |  family F {R1 used, R2 active}
    |<--------------------------------------|
    |  POST /refresh   R2                    |  ... normal rotation continues ...

-----------------------------------------------------------------------------
REUSE DETECTION — the point of rotation
-----------------------------------------------------------------------------
Each refresh token is SINGLE-USE. Presenting a refresh token that was ALREADY
rotated away means one of two things: a race, or a THEFT (attacker replayed a
token you also still hold). You cannot tell which, so you assume the worst and
REVOKE THE ENTIRE TOKEN FAMILY — every descendant refresh token — forcing a
fresh login. The legitimate user and the thief are both logged out; only the
user can re-authenticate.                              [stops refresh-token replay]

  attacker steals R1, uses it -> gets R2  (family now {R1 used, R2 active})
  later the REAL user tries R1 (still on their device)
        -> server sees a USED token replayed
        -> REVOKE family F: R2 dead too. Thief's R2 is now worthless.

-----------------------------------------------------------------------------
REVOCATION: stateful denylist vs stateless-can't-revoke
-----------------------------------------------------------------------------
  Stateless JWT (access)  Cannot be revoked before exp without adding state.
                          Mitigation: keep the TTL SHORT so the window is small.
  Denylist (by jti)       To revoke a specific still-valid token, store its jti
                          in a denylist the verifier checks. This reintroduces a
                          lookup — you've traded away pure statelessness for
                          revocability. Keep it small by only listing tokens
                          revoked BEFORE their natural exp; entries expire with
                          the token.

  The tradeoff IS the interview answer: short access TTL + revocable refresh is
  how you get "instant-ish logout" without a store lookup on every API call.

-----------------------------------------------------------------------------
WHERE TO STORE TOKENS ON THE CLIENT
-----------------------------------------------------------------------------
  HttpOnly Secure cookie   JS cannot read it -> XSS can't exfiltrate it. But
                           the browser auto-sends it -> exposed to CSRF, so you
                           still need SameSite + a CSRF token (Day 5).
  localStorage             Readable by JS -> ANY XSS steals the token. Not
                           CSRF-exposed (not auto-sent), but XSS is the bigger
                           risk. Generally the WORSE choice for auth tokens.

  Rule of thumb: prefer HttpOnly cookies (XSS is the deadlier, more common bug)
  and defend CSRF separately. "Cookie => fight CSRF; localStorage => fight XSS."

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why two tokens instead of one?"
   -> Short access = cheap stateless verification + small theft window; long
      refresh (server-side) = long sessions + revocability. Split the concerns.
Q: "How does refresh rotation detect theft?"
   -> Refresh tokens are single-use; replay of an already-rotated token signals
      theft, so you revoke the whole family and force re-login.
Q: "Can you revoke a JWT?"
   -> Not a pure stateless one before exp. Keep access TTL short and/or maintain
      a jti denylist — which trades statelessness for revocability.
Q: "Cookie vs localStorage for tokens?"
   -> HttpOnly cookie beats localStorage: XSS can't read it. Cost is CSRF, which
      you handle with SameSite + tokens. localStorage is one XSS from total loss.
Q: "What stops a stolen refresh token from living forever?"
   -> Rotation + reuse detection kills the family on replay; absolute expiry
      caps the family's lifetime regardless.
=============================================================================
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Optional


class FakeClock:
    """Deterministic clock — time moves only on advance()."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class TokenReuseError(Exception):
    """Raised when a rotated-away refresh token is replayed (theft signal)."""


@dataclass
class RefreshFamily:
    """A chain of refresh tokens descended from one login.

    active   the single currently-valid refresh token.
    used     tokens already rotated away (single-use). Replaying one => theft.
    revoked  the whole family is dead (reuse detected or explicit logout).
    """
    user: str
    active: str
    used: set[str] = field(default_factory=set)
    revoked: bool = False


@dataclass
class AccessToken:
    """A short-lived, stateless-style access token with a jti and expiry."""
    jti: str
    user: str
    family_id: str
    expires_at: float


class TokenService:
    """Issues access+refresh tokens, rotates refresh with reuse detection,
    and supports revocation via a jti denylist.

    Refresh tokens are stored server-side (stateful) so they are revocable.
    Access tokens are validated by expiry + a small denylist, modeling the
    "short TTL + optional denylist" production pattern.
    """

    def __init__(self, clock: FakeClock,
                 access_ttl: float = 300.0,        # 5 min
                 refresh_ttl: float = 1_209_600.0):  # 14 days absolute cap
        self._clock = clock
        self._access_ttl = access_ttl
        self._refresh_ttl = refresh_ttl
        self._families: dict[str, RefreshFamily] = {}   # family_id -> family
        self._family_expiry: dict[str, float] = {}      # absolute cap per family
        self._refresh_index: dict[str, str] = {}        # refresh token -> family_id
        self._access_denylist: set[str] = set()         # revoked access jtis

    # -- login: mint the first access + refresh pair -------------------------

    def login(self, user: str) -> tuple[AccessToken, str]:
        family_id = secrets.token_urlsafe(16)
        refresh = secrets.token_urlsafe(32)
        self._families[family_id] = RefreshFamily(user=user, active=refresh)
        self._family_expiry[family_id] = self._clock.now() + self._refresh_ttl
        self._refresh_index[refresh] = family_id
        access = self._mint_access(user, family_id)
        return access, refresh

    def _mint_access(self, user: str, family_id: str) -> AccessToken:
        return AccessToken(
            jti=secrets.token_urlsafe(12),
            user=user,
            family_id=family_id,
            expires_at=self._clock.now() + self._access_ttl,
        )

    # -- refresh: rotate, with reuse detection -------------------------------

    def refresh(self, refresh_token: str) -> tuple[AccessToken, str]:
        family_id = self._refresh_index.get(refresh_token)
        if family_id is None:
            raise TokenReuseError("unknown refresh token")
        family = self._families[family_id]

        if family.revoked:
            raise TokenReuseError("refresh family revoked; re-login required")

        # Absolute cap: even a valid chain dies eventually.
        if self._clock.now() >= self._family_expiry[family_id]:
            self._revoke_family(family_id)
            raise TokenReuseError("refresh family expired; re-login required")

        # REUSE DETECTION: a token that was already rotated away is being
        # replayed -> assume theft, nuke the whole family.
        if refresh_token in family.used:
            self._revoke_family(family_id)
            raise TokenReuseError(
                "refresh token reuse detected -> family revoked (theft response)")

        if refresh_token != family.active:
            self._revoke_family(family_id)
            raise TokenReuseError("stale refresh token -> family revoked")

        # Normal rotation: retire the presented token, issue a fresh one.
        family.used.add(refresh_token)
        new_refresh = secrets.token_urlsafe(32)
        family.active = new_refresh
        self._refresh_index[new_refresh] = family_id
        access = self._mint_access(family.user, family_id)
        return access, new_refresh

    def _revoke_family(self, family_id: str) -> None:
        self._families[family_id].revoked = True

    # -- access-token validation + denylist revocation -----------------------

    def validate_access(self, token: AccessToken) -> str:
        """Return the user if the access token is live, else raise.

        Checks expiry (short TTL) AND the jti denylist (explicit revocation).
        """
        if self._clock.now() >= token.expires_at:
            raise TokenReuseError("access token expired")
        if token.jti in self._access_denylist:
            raise TokenReuseError("access token revoked (denylisted)")
        if self._families.get(token.family_id, RefreshFamily("", "")).revoked:
            raise TokenReuseError("access token's family revoked")
        return token.user

    def revoke_access(self, token: AccessToken) -> None:
        """Add a still-valid access token's jti to the denylist (logout-now)."""
        self._access_denylist.add(token.jti)

    def logout(self, refresh_token: str) -> None:
        """Revoke the whole family behind a refresh token (full logout)."""
        family_id = self._refresh_index.get(refresh_token)
        if family_id is not None:
            self._revoke_family(family_id)


# --- Importable helper ------------------------------------------------------

def is_family_compromised(service: TokenService, refresh_token: str) -> bool:
    """True if presenting `refresh_token` now would be treated as reuse/theft.

    Pure query over the service state — handy for tests and reasoning.
    """
    fam_id = service._refresh_index.get(refresh_token)
    if fam_id is None:
        return True
    fam = service._families[fam_id]
    return fam.revoked or refresh_token in fam.used


# --- Demos ------------------------------------------------------------------

def demo_issue_and_use() -> None:
    clock = FakeClock(0.0)
    svc = TokenService(clock, access_ttl=300)
    access, refresh = svc.login("alice")
    assert svc.validate_access(access) == "alice"
    # Access token expires on its short TTL.
    clock.advance(301)
    try:
        svc.validate_access(access)
        raise AssertionError("expired access token must be rejected")
    except TokenReuseError:
        pass
    print("[ok] access issued, validated, then expires on short TTL")


def demo_refresh_rotation() -> None:
    clock = FakeClock(0.0)
    svc = TokenService(clock, access_ttl=300)
    _access, r1 = svc.login("bob")

    # Exchange r1 -> (new access, r2). r1 is now retired.
    access2, r2 = svc.refresh(r1)
    assert r2 != r1
    assert svc.validate_access(access2) == "bob"
    # Rotating again works with the NEW token.
    _access3, r3 = svc.refresh(r2)
    assert r3 != r2
    print("[ok] refresh rotates: r1 -> r2 -> r3, fresh access each time")


def demo_reuse_detection_revokes_family() -> None:
    clock = FakeClock(0.0)
    svc = TokenService(clock, access_ttl=300)
    access1, r1 = svc.login("carol")

    # Attacker steals r1 and uses it first -> gets r2.
    access2, r2 = svc.refresh(r1)
    assert is_family_compromised(svc, r1) is True    # r1 now 'used'

    # Legit user later replays r1 (still on their device) -> REUSE DETECTED.
    try:
        svc.refresh(r1)
        raise AssertionError("replayed used token must trigger reuse detection")
    except TokenReuseError:
        pass

    # Whole family is revoked: the thief's r2 is now worthless too.
    try:
        svc.refresh(r2)
        raise AssertionError("family revocation must kill the thief's token")
    except TokenReuseError:
        pass
    # And the access token minted in the family is dead as well.
    try:
        svc.validate_access(access2)
        raise AssertionError("family revocation must invalidate access tokens")
    except TokenReuseError:
        pass
    print("[ok] reuse detected -> ENTIRE family revoked (theft response)")


def demo_denylist_revocation() -> None:
    clock = FakeClock(0.0)
    svc = TokenService(clock, access_ttl=300)
    access, _refresh = svc.login("dave")
    assert svc.validate_access(access) == "dave"     # live
    # Explicit "log me out now" on a still-valid stateless-style access token.
    svc.revoke_access(access)
    try:
        svc.validate_access(access)
        raise AssertionError("denylisted access token must be rejected")
    except TokenReuseError:
        pass
    print("[ok] denylist revokes a still-valid access token (stateful cost)")


def demo_absolute_family_cap() -> None:
    clock = FakeClock(0.0)
    svc = TokenService(clock, access_ttl=300, refresh_ttl=1000)
    _access, r1 = svc.login("erin")
    clock.advance(1001)                              # past absolute cap
    try:
        svc.refresh(r1)
        raise AssertionError("refresh past absolute cap must fail")
    except TokenReuseError:
        pass
    print("[ok] absolute cap kills the family regardless of activity")


def main() -> None:
    demo_issue_and_use()
    demo_refresh_rotation()
    demo_reuse_detection_revokes_family()
    demo_denylist_revocation()
    demo_absolute_family_cap()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Two tokens by design: a SHORT-lived access token (stateless, sent on every
#   call, dies fast if stolen) and a LONG-lived refresh token (server-side,
#   sent only to /refresh, revocable). You get cheap verification AND long,
#   revocable sessions.
# - Refresh tokens are SINGLE-USE and ROTATE on each exchange. Replaying an
#   already-rotated token signals theft; the response is to revoke the ENTIRE
#   token family and force a fresh login.
# - Pure stateless JWTs can't be revoked before exp. Buy revocation with either
#   a short TTL (small window) or a jti denylist (a lookup — you trade away
#   statelessness). That tradeoff is the interview answer.
# - Absolute family expiry caps how long any refresh chain can live, independent
#   of rotation, so a slow-drip theft still ends.
# - Client storage: prefer HttpOnly Secure cookies (XSS can't read them) and
#   fight CSRF with SameSite + tokens; localStorage is one XSS away from full
#   token theft. "Cookie => fight CSRF; localStorage => fight XSS."
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Auth0 — Refresh Token Rotation — single-use refresh tokens, reuse
#   detection, and automatic family revocation on replay —
#   https://auth0.com/docs/secure/tokens/refresh-tokens/refresh-token-rotation
# - OAuth.net — Refresh Tokens — concise reference on refresh semantics
#   and rotation —
#   https://oauth.net/2/refresh-tokens/
# - RFC 9700 (Best Current Practice for OAuth 2.0 Security) — refresh
#   rotation / sender-constraining and token-storage guidance —
#   https://www.rfc-editor.org/rfc/rfc9700
# =============================================================================
