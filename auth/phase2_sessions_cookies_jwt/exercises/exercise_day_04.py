"""
Exercise — Day 04: Cookies & Server-Side Sessions

Implement the security-critical parts of a server-side session store: minting
unguessable ids, ROTATING the id on login (session-fixation defense), and
enforcing idle + absolute timeouts.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. The session cookie carries only an opaque id. Where does the user's actual
    identity live, and why does that make sessions easy to revoke?
Q2. Name the cookie attribute that stops each attack: (a) an XSS script reading
    the session id, (b) the id leaking over a plaintext hop, (c) a cross-site
    POST riding the session.
Q3. What is session fixation, and what single action on login prevents it?
Q4. Idle timeout vs absolute timeout — what does each bound, and why ship both?
Q5. (Attack/insecurity) Your colleague mints session ids with
    `str(uuid.uuid1())` or an incrementing integer. What is the vulnerability,
    and what should they use instead?

--- ANSWERS ---
A1. Identity lives SERVER-SIDE in the session store, keyed by the id. The client
    holds no identity — only the bearer id — so deleting the store row instantly
    and completely revokes the session (no waiting for a token to expire).
A2. (a) HttpOnly — JS can't read document.cookie. (b) Secure — cookie sent only
    over HTTPS. (c) SameSite=Lax/Strict — cookie withheld on cross-site POSTs.
A3. An attacker fixes/plants a session id the victim then authenticates with; if
    the server keeps that id post-login, the attacker (who knows it) is logged
    in as the victim. Fix: ROTATE (regenerate) the id on login so the planted id
    is worthless.
A4. Idle = expire after N minutes of INACTIVITY (sliding), killing abandoned
    sessions. Absolute = expire M hours after LOGIN regardless of activity,
    capping a stolen-but-active id. Ship both; die at the earlier of the two.
A5. uuid1 is time+MAC based (predictable/leaky) and sequential ints are trivially
    guessable — a guessable bearer token lets an attacker ride other users'
    sessions. Use a CSPRNG: secrets.token_urlsafe(32) (256 bits).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Optional


class FakeClock:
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
    data: dict = field(default_factory=dict)


class SessionStore:
    def __init__(self, clock: FakeClock,
                 idle_timeout: float = 900.0,
                 absolute_timeout: float = 43200.0):
        self._clock = clock
        self._idle = idle_timeout
        self._absolute = absolute_timeout
        self._store: dict[str, Session] = {}

    @staticmethod
    def new_session_id() -> str:
        # TODO(you): return a CSPRNG id with >= 256 bits of entropy.
        raise NotImplementedError

    def create(self, user: str) -> str:
        # TODO(you): mint an id, store a Session with created_at/last_seen=now.
        raise NotImplementedError

    def login(self, existing_sid: Optional[str], user: str) -> str:
        # TODO(you): session-fixation defense — invalidate any existing id and
        # issue a brand-new one for the authenticated user.
        raise NotImplementedError

    def get_user(self, sid: Optional[str]) -> Optional[str]:
        # TODO(you): return the user if the session exists and has not hit the
        # idle OR absolute timeout; slide last_seen forward on a valid access;
        # drop expired sessions lazily.
        raise NotImplementedError

    def logout(self, sid: Optional[str]) -> None:
        # TODO(you): invalidate the session server-side.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefStore:
    def __init__(self, clock: FakeClock, idle=900.0, absolute=43200.0):
        self._clock = clock
        self._idle = idle
        self._absolute = absolute
        self._store: dict[str, Session] = {}

    @staticmethod
    def new_session_id() -> str:
        return secrets.token_urlsafe(32)

    def create(self, user: str) -> str:
        now = self._clock.now()
        sid = self.new_session_id()
        self._store[sid] = Session(user, created_at=now, last_seen=now)
        return sid

    def login(self, existing_sid: Optional[str], user: str) -> str:
        if existing_sid is not None:
            self._store.pop(existing_sid, None)
        return self.create(user)

    def _expired(self, s: Session, now: float) -> bool:
        return now >= s.last_seen + self._idle or now >= s.created_at + self._absolute

    def get_user(self, sid: Optional[str]) -> Optional[str]:
        if sid is None:
            return None
        s = self._store.get(sid)
        if s is None:
            return None
        now = self._clock.now()
        if self._expired(s, now):
            del self._store[sid]
            return None
        s.last_seen = now
        return s.user

    def logout(self, sid: Optional[str]) -> None:
        if sid is not None:
            self._store.pop(sid, None)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = FakeClock(1000.0)
    store = _RefStore(clock)

    # id is unguessable and long
    sid = store.create("alice")
    assert len(sid) >= 40 and store.new_session_id() != store.new_session_id()

    # lookup + revoke
    assert store.get_user(sid) == "alice"
    assert store.get_user("nope") is None
    store.logout(sid)
    assert store.get_user(sid) is None

    # SESSION FIXATION: id rotates on login; the old id is dead
    fixated = store.create("anonymous")
    new_sid = store.login(fixated, "victim")
    assert new_sid != fixated
    assert store.get_user(fixated) is None
    assert store.get_user(new_sid) == "victim"

    # IDLE timeout (sliding)
    c2 = FakeClock(0.0)
    s2 = _RefStore(c2, idle=900, absolute=43200)
    a = s2.create("bob")
    c2.advance(600); assert s2.get_user(a) == "bob"    # refreshes last_seen
    c2.advance(600); assert s2.get_user(a) == "bob"    # slid forward
    c2.advance(901); assert s2.get_user(a) is None      # idled out

    # ABSOLUTE timeout beats constant activity
    c3 = FakeClock(0.0)
    s3 = _RefStore(c3, idle=900, absolute=1800)
    b = s3.create("carol")
    for _ in range(5):
        c3.advance(300); assert s3.get_user(b) == "carol"
    c3.advance(300); assert s3.get_user(b) is None       # hard cap hit


if __name__ == "__main__":
    tests()
    print("All tests passed.")
