"""
=============================================================================
Day 04 — Cookies & Server-Side Sessions
=============================================================================

Probed at: Uber, Amazon, Stripe, Okta/Auth0-style, Google.

The oldest and still-most-common way to keep a user "logged in": the server
mints a random SESSION ID, stores the real identity SERVER-SIDE keyed by that
id, and hands the client only the opaque id inside a cookie. Every later
request auto-sends the cookie, the server looks the id up, and knows who you
are. The cookie holds NO identity of its own — steal the store's row and you
have nothing without the id; steal the id and you are that user until it
expires or is revoked. That asymmetry is the entire security model.

-----------------------------------------------------------------------------
FLOW — who sends what to whom
-----------------------------------------------------------------------------

  Browser                                   Server (+ session store)
    |                                             |
    |  POST /login  user=alice pass=...           |
    |-------------------------------------------->|  verify password (Day 2)
    |                                             |  sid = secrets.token_urlsafe
    |                                             |  store[sid] = {user: alice}
    |  200  Set-Cookie: sid=<opaque>;             |
    |       HttpOnly; Secure; SameSite=Lax        |
    |<--------------------------------------------|
    |                                             |
    |  GET /account   Cookie: sid=<opaque>        |  (browser auto-attaches)
    |-------------------------------------------->|  user = store[sid]  -> alice
    |  200  <your account>                        |
    |<--------------------------------------------|
    |                                             |
    |  POST /logout   Cookie: sid=<opaque>        |
    |-------------------------------------------->|  del store[sid]  (invalidate)
    |  200  Set-Cookie: sid=; Max-Age=0           |
    |<--------------------------------------------|

The session id is a BEARER token: whoever holds it is trusted. Everything
below is about not leaking it and limiting the blast radius if it leaks.

-----------------------------------------------------------------------------
COOKIE ATTRIBUTES — the secure default, and the attack each one stops
-----------------------------------------------------------------------------
  HttpOnly          JS cannot read document.cookie -> an XSS payload cannot
                    exfiltrate the session id.            [stops XSS token theft]
  Secure            cookie only sent over HTTPS -> not leaked on a plaintext
                    hop.                                  [stops network sniffing]
  SameSite=Lax/Strict  cookie not sent on cross-site POSTs (Lax) or any
                    cross-site request (Strict).          [stops CSRF (Day 5)]
  Domain / Path     scope the cookie to exactly the host+path that needs it;
                    do NOT widen to a parent domain you don't control.
                                                          [limits blast radius]
  Max-Age / Expires bound the lifetime so a stolen id dies.  [limits token life]
  __Host- prefix    browser enforces Secure + Path=/ + no Domain -> the cookie
                    cannot be overwritten by a subdomain. [stops cookie fixation/
                                                           subdomain injection]

Secure default for a session cookie:
    Set-Cookie: __Host-sid=<opaque>; Secure; HttpOnly; SameSite=Lax; Path=/

-----------------------------------------------------------------------------
SESSION FIXATION — why you ROTATE the id on login
-----------------------------------------------------------------------------
Attack: attacker obtains a valid PRE-login session id (e.g. the app hands one
to anonymous visitors, or the attacker plants one via a crafted link), tricks
the victim into logging in WHILE carrying that id. If the server keeps the same
id after authentication, the attacker — who already knows the id — is now
logged in AS the victim.

Fix (secure default): on EVERY privilege change (login, and again on step-up /
role change), THROW AWAY the pre-auth id and issue a brand-new random id. The
id the attacker planted now points at nothing.        [stops session fixation]

-----------------------------------------------------------------------------
IDLE vs ABSOLUTE TIMEOUT
-----------------------------------------------------------------------------
  Idle timeout      expire N minutes after the LAST request (sliding). Kills
                    abandoned sessions on shared machines.
  Absolute timeout  expire M hours after LOGIN regardless of activity. Caps how
                    long a stolen-but-active id stays useful.
Use BOTH: a session dies at min(last_seen + idle, created + absolute).

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Where does the user's identity actually live in a session scheme?"
   -> Server-side in the session store; the cookie carries only an opaque
      random id. That's what makes server-side sessions trivially REVOCABLE.
Q: "You set a session cookie. Which attributes and why?"
   -> HttpOnly (XSS can't read it), Secure (HTTPS-only), SameSite=Lax (CSRF),
      scoped Path/Domain, Max-Age, and the __Host- prefix for fixation safety.
Q: "What is session fixation and how do you prevent it?"
   -> Attacker fixes a known id before login; you rotate (regenerate) the id on
      login so the pre-auth id is worthless.
Q: "Idle vs absolute timeout?"
   -> Sliding-inactivity vs hard-cap-from-login; ship both.
Q: "Session vs stateless JWT — the tradeoff?"
   -> Sessions are revocable but need a store lookup / shared store across
      instances; JWTs (Day 6) are stateless but hard to revoke. Sessions win
      when instant logout / revocation matters.
=============================================================================
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Optional


# --- Injectable clock so timeout demos are deterministic (no real sleep) -----

class FakeClock:
    """Time only moves when advance() is called."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass
class Session:
    user: str
    created_at: float
    last_seen: float
    # Extra data the app wants to stash server-side (never sent to the client).
    data: dict = field(default_factory=dict)


class SessionStore:
    """Server-side session store: maps opaque session id -> Session.

    The client only ever holds the id (a bearer token). Identity and any
    sensitive session state live HERE, which is what makes sessions revocable:
    delete the row and the id is instantly dead.
    """

    def __init__(self, clock: FakeClock,
                 idle_timeout: float = 900.0,       # 15 min inactivity
                 absolute_timeout: float = 43200.0):  # 12 h from login
        self._clock = clock
        self._idle = idle_timeout
        self._absolute = absolute_timeout
        self._store: dict[str, Session] = {}

    # -- id minting ----------------------------------------------------------

    @staticmethod
    def new_session_id() -> str:
        """Cryptographically-random, unguessable id from `secrets`.

        NEVER use random/uuid1/sequential ids: a predictable id is a guessable
        bearer token.                                   [stops id prediction]
        """
        return secrets.token_urlsafe(32)  # 256 bits of entropy

    # -- lifecycle -----------------------------------------------------------

    def create(self, user: str) -> str:
        now = self._clock.now()
        sid = self.new_session_id()
        self._store[sid] = Session(user=user, created_at=now, last_seen=now)
        return sid

    def login(self, existing_sid: Optional[str], user: str) -> str:
        """Authenticate: ROTATE the session id (session-fixation defense).

        Any pre-auth id the client was carrying is destroyed and a fresh random
        id is issued. An attacker who planted a known id gains nothing.
                                                        [stops session fixation]
        """
        if existing_sid is not None:
            self._store.pop(existing_sid, None)  # invalidate the old id
        return self.create(user)

    def _expired(self, s: Session, now: float) -> bool:
        return now >= s.last_seen + self._idle or now >= s.created_at + self._absolute

    def get_user(self, sid: Optional[str]) -> Optional[str]:
        """Resolve a session id to a user, honoring idle+absolute timeouts.

        Sliding refresh: a valid access updates last_seen. Expired sessions are
        dropped lazily on access.
        """
        if sid is None:
            return None
        s = self._store.get(sid)
        if s is None:
            return None
        now = self._clock.now()
        if self._expired(s, now):
            del self._store[sid]          # lazy eviction
            return None
        s.last_seen = now                 # idle timeout slides forward
        return s.user

    def logout(self, sid: Optional[str]) -> None:
        """Invalidate a session server-side. The id is now dead everywhere."""
        if sid is not None:
            self._store.pop(sid, None)

    def active_ids(self) -> set[str]:
        return set(self._store)


# --- Importable helper: build the secure Set-Cookie header for a session id --

def build_session_cookie(sid: str, name: str = "__Host-sid") -> str:
    """Return a hardened Set-Cookie header value for a session id.

    Secure default: HttpOnly (XSS can't read it), Secure (HTTPS only),
    SameSite=Lax (CSRF), Path=/ and the __Host- prefix (fixation/subdomain
    injection). Deterministic — safe to unit test.
    """
    return f"{name}={sid}; Secure; HttpOnly; SameSite=Lax; Path=/"


# --- Demos ------------------------------------------------------------------

def demo_login_lookup_logout() -> None:
    clock = FakeClock(1000.0)
    store = SessionStore(clock)

    sid = store.create("alice")
    assert store.get_user(sid) == "alice"          # cookie id resolves to user
    assert store.get_user("bogus-id") is None       # unknown id -> anonymous

    store.logout(sid)
    assert store.get_user(sid) is None              # revoked instantly
    print("[ok] create -> lookup -> logout invalidates the session")


def demo_session_fixation_rotation() -> None:
    """Assert the pre-auth (fixated) id is REPLACED on login."""
    clock = FakeClock(1000.0)
    store = SessionStore(clock)

    # Attacker knows/plants a pre-login (anonymous) session id.
    fixated = store.create("anonymous")
    assert store.get_user(fixated) == "anonymous"

    # Victim logs in while carrying the fixated id -> server ROTATES it.
    new_sid = store.login(existing_sid=fixated, user="victim")

    assert new_sid != fixated                        # id was rotated
    assert store.get_user(fixated) is None           # old id points at nothing
    assert store.get_user(new_sid) == "victim"       # only the new id works
    print("[ok] session fixation: pre-auth id replaced on login")


def demo_cookie_attributes() -> None:
    sid = SessionStore.new_session_id()
    header = build_session_cookie(sid)
    for required in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/", "__Host-"):
        assert required in header, f"missing hardening: {required}"
    # 256-bit urlsafe id is long and unguessable.
    assert len(sid) >= 40
    print(f"[ok] hardened cookie header: {header}")


def demo_idle_and_absolute_timeout() -> None:
    clock = FakeClock(0.0)
    store = SessionStore(clock, idle_timeout=900.0, absolute_timeout=43200.0)

    # --- idle timeout: sliding window resets on each access ---
    sid = store.create("bob")
    clock.advance(600)                     # 10 min < 15 min idle
    assert store.get_user(sid) == "bob"    # still valid, last_seen refreshed
    clock.advance(600)                     # another 10 min since last access
    assert store.get_user(sid) == "bob"    # slid forward -> still valid
    clock.advance(901)                     # > idle since last access
    assert store.get_user(sid) is None     # idled out
    print("[ok] idle timeout expires an inactive session (sliding)")

    # --- absolute timeout: hard cap from login, activity does NOT save you ---
    clock2 = FakeClock(0.0)
    store2 = SessionStore(clock2, idle_timeout=900.0, absolute_timeout=1800.0)
    sid2 = store2.create("carol")
    for _ in range(5):                     # stay active every 5 min...
        clock2.advance(300)
        assert store2.get_user(sid2) == "carol"
    clock2.advance(300)                    # crosses the 1800s absolute cap
    assert store2.get_user(sid2) is None   # killed despite constant activity
    print("[ok] absolute timeout caps lifetime even for an active session")


def main() -> None:
    demo_login_lookup_logout()
    demo_session_fixation_rotation()
    demo_cookie_attributes()
    demo_idle_and_absolute_timeout()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Server-side session = opaque random id in a cookie + a store mapping
#   sid -> identity. The cookie carries NO identity, so the scheme is trivially
#   revocable: delete the store row and the id is dead everywhere.
# - Mint session ids with `secrets` (>=256 bits), never random/uuid1/sequential;
#   a guessable bearer token is game over.
# - Cookie hardening, each attribute pinned to an attack: HttpOnly (XSS theft),
#   Secure (sniffing), SameSite (CSRF), scoped Path/Domain + __Host- (fixation/
#   subdomain injection), Max-Age (bounds a stolen id's life).
# - Session fixation: ROTATE (regenerate) the id on login and every privilege
#   change so any pre-auth id an attacker planted becomes worthless.
# - Use BOTH timeouts: idle (sliding inactivity) kills abandoned sessions;
#   absolute (hard cap from login) bounds a stolen-but-active id.
# - Sessions vs JWT: sessions are revocable but need a shared store lookup per
#   request; stateless JWTs (Day 6) scale reads but are hard to revoke.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - OWASP Session Management Cheat Sheet — id generation, rotation on
#   login, idle vs absolute timeout, and cookie-attribute defaults —
#   https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
# - MDN — Set-Cookie — HttpOnly / Secure / SameSite / Domain / Path and
#   the __Host- prefix semantics this lesson's secure default uses —
#   https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie
# =============================================================================
