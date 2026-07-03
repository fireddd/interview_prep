"""
Exercise — Day 5: Scale From Zero to Millions

Asked (in various forms) at: Uber, Amazon, Meta, Airbnb.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
The recurring move in the zero-to-millions story is making the APP TIER
STATELESS so you can clone it behind a load balancer. Build a tiny model that
proves it: a set of app boxes plus a SESSION LAYER. With per-box (local)
sessions, a request routed to a different box loses the login. With a SHARED
session store, ANY box can resolve ANY session — the app tier is stateless.

You implement two session layers behind one interface and a Router that
round-robins requests across app boxes. Show the local layer breaks and the
shared layer holds.

-----------------------------------------------------------------------------
TASK
-----------------------------------------------------------------------------
1. LocalSessions: sessions keyed per app-box name (a dict of dicts). login and
   whoami take the box name — a session created on box A is invisible to box B.
2. SharedSessions: one flat dict; login/whoami ignore the box name, so any box
   resolves any token.
3. Router.handle(token): round-robin the request to the next app box and return
   that box's view of `whoami(token)` through the injected session layer.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why can't you horizontally scale an app tier that stores sessions in local
    process memory?
Q2. Name two ways to make the app tier stateless (move sessions OUT).
Q3. What is a "sticky session" and what does it cost you?
Q4. In the ladder, why do read replicas come BEFORE sharding?
Q5. After you add read replicas, what new consistency hazard appears and how do
    you handle a read that must see a just-written value?

--- ANSWERS ---
A1. Any given request may be routed to a different box than the one that created
    the session; that box has no copy, so the user appears logged out. Local
    state ties a user to one box, defeating cloning/failover.
A2. (a) A shared session store (Redis/Memcached) all boxes read/write. (b) A
    self-contained signed token (JWT) the client presents, so no server-side
    session state is needed at all. (Also: sticky sessions, but that's a smell.)
A3. Pinning a client to one box (via cookie or client-IP hash) so its local
    session is always found. It costs even load balancing and easy failover —
    if that box dies, its pinned sessions die with it.
A4. Most systems are read-heavy, so replicas remove the dominant bottleneck
    (reads) cheaply and add HA, without the near-irreversible partition-key
    commitment and cross-shard query pain that sharding brings.
A5. Replication lag => a replica may not yet have your write (stale read /
    broken read-your-writes). Route reads that must be fresh to the primary, or
    carry a session-consistency token that pins you to a caught-up replica.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional


class SessionLayer(ABC):
    @abstractmethod
    def login(self, box: str, token: str, user: str) -> None: ...

    @abstractmethod
    def whoami(self, box: str, token: str) -> Optional[str]: ...


class LocalSessions(SessionLayer):
    def __init__(self) -> None:
        # TODO(you): per-box session maps: {box_name: {token: user}}
        raise NotImplementedError

    def login(self, box: str, token: str, user: str) -> None:
        # TODO(you): store the session ONLY under this box
        raise NotImplementedError

    def whoami(self, box: str, token: str) -> Optional[str]:
        # TODO(you): resolve only from THIS box's map
        raise NotImplementedError


class SharedSessions(SessionLayer):
    def __init__(self) -> None:
        # TODO(you): one flat {token: user} map shared by all boxes
        raise NotImplementedError

    def login(self, box: str, token: str, user: str) -> None:
        # TODO(you): store ignoring box
        raise NotImplementedError

    def whoami(self, box: str, token: str) -> Optional[str]:
        # TODO(you): resolve ignoring box
        raise NotImplementedError


class Router:
    def __init__(self, boxes: list[str], sessions: SessionLayer):
        # TODO(you): remember boxes, session layer, round-robin index
        raise NotImplementedError

    def login_on(self, box: str, token: str, user: str) -> None:
        # TODO(you): perform a login that lands on a specific box
        raise NotImplementedError

    def handle(self, token: str) -> Optional[str]:
        # TODO(you): round-robin to the next box; return its whoami(token)
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefLocal(SessionLayer):
    def __init__(self) -> None:
        self._by_box: dict[str, dict[str, str]] = {}

    def login(self, box: str, token: str, user: str) -> None:
        self._by_box.setdefault(box, {})[token] = user

    def whoami(self, box: str, token: str) -> Optional[str]:
        return self._by_box.get(box, {}).get(token)


class _RefShared(SessionLayer):
    def __init__(self) -> None:
        self._sessions: dict[str, str] = {}

    def login(self, box: str, token: str, user: str) -> None:
        self._sessions[token] = user

    def whoami(self, box: str, token: str) -> Optional[str]:
        return self._sessions.get(token)


class _RefRouter:
    def __init__(self, boxes: list[str], sessions: SessionLayer):
        self._boxes = list(boxes)
        self._sessions = sessions
        self._i = 0

    def login_on(self, box: str, token: str, user: str) -> None:
        self._sessions.login(box, token, user)

    def handle(self, token: str) -> Optional[str]:
        box = self._boxes[self._i % len(self._boxes)]
        self._i += 1
        return self._sessions.whoami(box, token)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    boxes = ["app1", "app2", "app3"]

    # LOCAL sessions: login lands on app1; requests round-robin and MISS on the
    # boxes that never saw the login => the sticky-session bug.
    local = _RefRouter(boxes, _RefLocal())
    local.login_on("app1", "tok", "alice")
    results = [local.handle("tok") for _ in range(3)]     # app1, app2, app3
    assert results[0] == "alice"          # the box that has it
    assert results[1] is None             # app2 never saw the login
    assert results[2] is None             # app3 never saw the login
    assert any(r is None for r in results)  # proven broken

    # SHARED sessions: every box resolves the session => stateless app tier.
    shared = _RefRouter(boxes, _RefShared())
    shared.login_on("app1", "tok", "alice")
    results = [shared.handle("tok") for _ in range(6)]
    assert all(r == "alice" for r in results)   # every box, every time

    # A token nobody logged in resolves to None on both layers.
    assert shared.handle("ghost") is None


if __name__ == "__main__":
    tests()
    print("All tests passed.")
