"""Extension 2 (Senior) — Presence: remote carets and selections that survive concurrent edits.

Everyone wants the coloured carets. The trouble is that a caret is an *index into text somebody
else is rewriting*: the moment bob publishes "I am at offset 11", alice deletes five characters
in front of him and the number is wrong — but bob's caret has not moved, so alice must not draw it
where bob said, she must draw it where bob *would* be having seen her edit.

The rules that fall out, and that this extension exists to make concrete:

* A beacon is **not** an operation. It carries no intention, nothing is ever transformed *against*
  it, it is lossy, and last write wins. Give it a place in the OT stream and you have invented a
  fourth operation type and a fourth row in the transform matrix for something that is allowed to
  be wrong. `transform_position` exists precisely so positions can ride alongside the stream
  instead of inside it.
* A beacon is only meaningful **paired with the revision it was computed against**. The hub
  rebases it to the current server revision on arrival; each viewer then rebases it the rest of
  the way to its own revision, and finally past its own outstanding ops — the local edits the
  server has not acknowledged yet. Skip that last step and every remote caret jumps whenever your
  own keystrokes are acked.
* Beacons can arrive **out of order with the edits they describe**. A viewer lagging behind the
  beacon's revision cannot place it at all: it holds it rather than guessing, because guessing
  means drawing bob's caret past the end of a document that has not caught up.
* Presence is soft state and must **expire**, or a crashed tab leaves a ghost caret forever.

Contract delta: additive, and deliberately weaker than the document's. The document guarantee is
unchanged — convergence of text is untouched, and no new operation crosses the wire. What is added
is: *peer selections are **eventually exact*** — once a replica has drained the server and has
nothing outstanding, every peer caret it reports equals that peer's own caret — and *transiently
they are estimates that are always in `[0, len(text)]` and never `None` once placeable*. A peer
whose beacon is newer than the viewer's revision reports `None` (not yet renderable) rather than
a wrong number.

    python3 problems/collaborative-editor/extension_2_presence.py
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from solution import (
    Broadcast,
    OTServer,
    Operation,
    Replica,
    settle,
    transform_position,
)


class FakeClock:
    """Injected time. `solution.py` has no clock — presence is the first feature that needs one,
    and it needs a fake so that expiry is a test rather than a `time.sleep`."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


@dataclass(frozen=True, slots=True)
class Beacon:
    """A peer's selection, and the revision at which those offsets were true."""

    site: str
    anchor: int
    head: int
    revision: int
    seen_at: float

    @property
    def collapsed(self) -> bool:
        return self.anchor == self.head


class PresenceHub:
    """Server-side presence, next to the OT server but not inside it.

    It owns the one thing clients cannot do for themselves: rebasing a beacon through the parts of
    the total order the sender had not seen. It does *not* own how a viewer renders it, because the
    viewer has local edits the hub has never heard of.
    """

    def __init__(self, server: OTServer, clock: FakeClock, ttl: float = 30.0) -> None:
        self._server = server
        self._clock = clock
        self._ttl = ttl
        self._beacons: dict[str, Beacon] = {}

    def publish(self, site: str, anchor: int, head: int, revision: int) -> Beacon:
        """Accept a beacon stamped at `revision` and rebase it to the current server revision."""
        history = self._server.history
        anchor, head = self._forward(anchor, head, history[revision:])
        beacon = Beacon(site, anchor, head, len(history), self._clock.now())
        self._beacons[site] = beacon
        return beacon

    def at(self, site: str, revision: int) -> tuple[int, int] | None:
        """The peer's selection expressed against server revision `revision`.

        `None` means "not placeable yet": either the peer is unknown/expired, or the viewer is
        behind the revision the beacon was rebased to, in which case the beacon describes text the
        viewer has not received. Holding is the only honest answer — a caret drawn from a beacon
        the viewer cannot interpret is a caret drawn in the wrong place.
        """
        beacon = self._live(site)
        if beacon is None or revision < beacon.revision:
            return None
        return self._forward(beacon.anchor, beacon.head,
                             self._server.history[beacon.revision:revision])

    def peers(self, exclude: str | None = None) -> list[str]:
        return sorted(s for s in self._beacons if s != exclude and self._live(s) is not None)

    def touch(self, site: str) -> None:
        """Heartbeat: the caret has not moved, but the tab is still open."""
        beacon = self._beacons.get(site)
        if beacon is not None:
            self._beacons[site] = replace(beacon, seen_at=self._clock.now())

    def _live(self, site: str) -> Beacon | None:
        beacon = self._beacons.get(site)
        if beacon is None or self._clock.now() - beacon.seen_at > self._ttl:
            return None
        return beacon

    @staticmethod
    def _forward(anchor: int, head: int, ops: list[Operation]) -> tuple[int, int]:
        for op in ops:
            anchor = transform_position(anchor, op)
            head = transform_position(head, op)
        return anchor, head


class PresenceReplica(Replica):
    """A replica with a selection, not just a caret, and a view of everyone else's."""

    def __init__(self, site: str, server: OTServer, hub: PresenceHub) -> None:
        super().__init__(site, server)
        self.hub = hub
        self.anchor = 0

    # -- local selection ----------------------------------------------------

    def select(self, anchor: int, head: int) -> None:
        self.anchor, self.cursor = anchor, head
        self.publish()

    def publish(self) -> Beacon:
        return self.hub.publish(self.site, self.anchor, self.cursor, self.revision)

    @property
    def selection(self) -> tuple[int, int]:
        return (self.anchor, self.cursor)

    # The base class already drags `cursor` across every op it applies; the anchor is the new
    # state this extension adds, so it has to be dragged in the same two places.
    def _apply_local(self, op: Operation) -> None:
        super()._apply_local(op)
        self.anchor = transform_position(self.anchor, op)

    def _receive(self, message: Broadcast) -> None:
        before = len(self.document.applied)
        super()._receive(message)
        for op in self.document.applied[before:]:
            self.anchor = transform_position(self.anchor, op)

    # -- remote selections --------------------------------------------------

    def peer_selection(self, site: str) -> tuple[int, int] | None:
        """Where to draw `site`'s selection *in this replica's document, right now*.

        Two rebases: the hub takes the beacon up to this replica's revision, then the outstanding
        ops — applied locally, not yet acknowledged — take it the rest of the way. Without the
        second one the caret is correct only for a replica that never types.
        """
        placed = self.hub.at(site, self.revision)
        if placed is None:
            return None
        anchor, head = placed
        for op in self.outstanding:
            anchor = transform_position(anchor, op)
            head = transform_position(head, op)
        limit = len(self.document)
        return (min(max(anchor, 0), limit), min(max(head, 0), limit))


def main() -> None:
    clock = FakeClock()
    server = OTServer("hello world")
    hub = PresenceHub(server, clock, ttl=30.0)
    alice = PresenceReplica("alice", server, hub)
    bob = PresenceReplica("bob", server, hub)

    # -- 1. a caret is an index into text somebody else is editing ----------
    bob.select(11, 11)                       # end of "hello world"
    assert bob.selection == (11, 11)
    alice.delete(0, 5)                       # rip out "hello" in front of him
    settle(alice, bob)
    assert bob.text == " world", bob.text
    assert bob.selection == (6, 6), bob.selection          # bob's own caret moved itself
    assert alice.peer_selection("bob") == (6, 6), alice.peer_selection("bob")
    print(f"after alice deletes 'hello': bob caret {bob.cursor}, alice draws it at "
          f"{alice.peer_selection('bob')[0]}")

    # -- 2. the beacon is stale but the drawing is not ----------------------
    # Bob has not published since; his beacon still says 11-at-revision-0. Alice's own edits keep
    # rebasing it, including edits the server has not acknowledged yet.
    alice.go_offline()
    alice.insert(0, ">>>")
    assert alice.text == ">>> world", alice.text
    assert alice.outstanding, "the point of this step is having unacked local ops"
    assert alice.peer_selection("bob") == (9, 9), alice.peer_selection("bob")
    print(f"alice types 3 chars offline: she draws bob at {alice.peer_selection('bob')[0]} "
          f"(unacked local ops counted)")
    alice.go_online()
    settle(alice, bob)
    assert bob.selection == (9, 9), bob.selection          # and that estimate was exact
    assert alice.peer_selection("bob") == (9, 9)
    assert alice.text == bob.text == ">>> world"

    # -- 3. a beacon can arrive before the edits it describes ---------------
    bob.insert(9, "!!")                      # bob types at his caret
    bob.publish()                            # beacon rebased to the newest server revision
    assert bob.selection == (11, 11), bob.selection
    assert alice.revision < server.revision, (alice.revision, server.revision)
    assert alice.peer_selection("bob") is None, "a beacon from the future must be held, not guessed"
    print("beacon ahead of alice's revision -> held (None), not guessed")
    settle(alice, bob)
    assert alice.peer_selection("bob") == (11, 11), alice.peer_selection("bob")
    print(f"after alice catches up      -> {alice.peer_selection('bob')}")

    # -- 4. a selection whose text is deleted collapses to a caret ----------
    bob.select(4, 9)                         # ">>> [worl]d!!" -> the word bob has selected
    assert bob.text[4:9] == "world", bob.text[4:9]
    assert alice.peer_selection("bob") == (4, 9), alice.peer_selection("bob")
    alice.delete(4, 5)                       # alice deletes exactly that run
    settle(alice, bob)
    assert alice.text == bob.text == ">>> !!", alice.text
    assert bob.selection == (4, 4), bob.selection
    assert alice.peer_selection("bob") == (4, 4), alice.peer_selection("bob")
    print(f"alice deletes bob's selection: it collapses to a caret at {bob.cursor}")

    # -- 5. eventual exactness, stated as an invariant ----------------------
    # A real client republishes whenever its selection changes; alice has only been typing, so
    # this is her first beacon. Until it exists she is simply an invisible peer, which is the
    # correct failure mode for soft state.
    assert bob.peer_selection("alice") is None
    alice.publish()
    for viewer in (alice, bob):
        assert viewer.settled() and not viewer.outstanding
    assert alice.peer_selection("bob") == bob.selection
    # Alice's caret sat at 3 (just after the ">>>" she typed) and her own deletion at offset 4
    # was to its right, so it never moved.
    assert bob.peer_selection("alice") == alice.selection == (3, 3), alice.selection

    # -- 6. presence is soft state and expires ------------------------------
    assert hub.peers(exclude="alice") == ["bob"]
    clock.advance(31.0)
    assert hub.peers(exclude="alice") == [], hub.peers(exclude="alice")
    assert alice.peer_selection("bob") is None
    print("ttl 30s, clock +31s      -> bob's ghost caret disappears")
    hub.touch("bob")                         # the tab was alive after all
    assert hub.peers(exclude="alice") == ["bob"]
    assert alice.peer_selection("bob") == (4, 4)
    print("heartbeat                -> bob is back at (4, 4)")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
