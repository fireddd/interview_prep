"""
Exercise — Day 12: Real-Time Delivery (ordered fan-out + resumable cursors)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a pub/sub hub IN PROCESS (no real sockets) that fans a topic out to
subscribers with a per-topic ordering guarantee and offline-safe resume.

  Part A — Subscriber with a cursor (last delivered seq) and an ordering guard:
  deliver(msg) must reject a gap or duplicate (seq must equal cursor + 1).

  Part B — PubSubHub: publish(topic, payload) stamps a monotonic per-topic seq,
  appends to a retained log, and PUSHES to every ONLINE subscriber from its
  cursor forward. reconnect(topic, sub) brings a subscriber back and backfills
  everything it missed (the SSE Last-Event-ID / resume-token pattern).

Constraints: Python 3 stdlib only, deterministic, no input(), no real sleep.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Order the four transports (short poll, long poll, SSE, WebSocket) from
    simplest to most capable, and name the single distinguishing property of SSE
    vs WebSocket.
Q2. What is the "celebrity problem" in fan-out, and which strategy (push/pull)
    does it stress?
Q3. How do you guarantee ordering within a channel, and why is there no global
    order across channels?
Q4. How does a per-subscriber CURSOR make delivery offline-safe on reconnect?
Q5. Why is presence usually modeled as heartbeat + TTL rather than an explicit
    "logout" event?

--- ANSWERS ---
A1. short poll (simplest, laggy) < long poll (near-real-time over HTTP, churny)
    < SSE (one-way server->client stream, auto-resume) < WebSocket (full-duplex,
    stateful). SSE is UNIDIRECTIONAL (server->client) over plain HTTP; WebSocket
    is BIDIRECTIONAL full-duplex after an upgrade.
A2. A user with millions of followers turns one write into millions of writes
    under fan-out-on-WRITE (push). It stresses push; the fix is a hybrid — push
    for normal fan-outs, pull (compute on read) for hot/celebrity fan-outs.
A3. Stamp a monotonic per-channel SEQUENCE on publish and deliver/apply in seq
    order; clients detect gaps and request a resend. Each channel has its own
    independent sequence, so there is no single global order across channels
    (same lesson as Kafka partitions).
A4. The cursor records the last seq the subscriber acknowledged. While offline
    nothing is pushed; on reconnect the hub replays every message after the
    cursor, in order, so the client resumes exactly where it left off — no loss,
    no dup.
A5. Clients disappear ungracefully (crash, network drop) and never send a clean
    "logout". A heartbeat + TTL treats "online" as soft state: alive only if it
    pinged within the TTL, so a dead client ages out automatically.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class Message:
    seq: int
    payload: Any


class Subscriber:
    def __init__(self, name: str):
        # TODO(you): name, inbox list, cursor = -1, online = True.
        raise NotImplementedError

    def deliver(self, msg: Message) -> None:
        # TODO(you): assert msg.seq == cursor + 1 (reject gap/dup); append to
        # inbox; advance cursor.
        raise NotImplementedError

    def seen(self) -> list:
        raise NotImplementedError


class PubSubHub:
    def __init__(self) -> None:
        # TODO(you): per-topic log and per-topic subscriber list.
        raise NotImplementedError

    def subscribe(self, topic: str, sub: Subscriber) -> None:
        raise NotImplementedError

    def publish(self, topic: str, payload: Any) -> int:
        # TODO(you): seq = len(log); append Message; push to every ONLINE sub
        # from its cursor forward; return seq.
        raise NotImplementedError

    def reconnect(self, topic: str, sub: Subscriber) -> int:
        # TODO(you): set online; deliver everything after cursor; return the
        # count of backfilled messages.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefSub:
    def __init__(self, name):
        self.name = name
        self.inbox: list[Message] = []
        self.cursor = -1
        self.online = True

    def deliver(self, msg):
        assert msg.seq == self.cursor + 1, f"gap/dup: {msg.seq} vs {self.cursor}"
        self.inbox.append(msg)
        self.cursor = msg.seq

    def seen(self):
        return [m.payload for m in self.inbox]


class _RefHub:
    def __init__(self):
        self._log: dict[str, list[Message]] = {}
        self._subs: dict[str, list] = {}

    def subscribe(self, topic, sub):
        self._log.setdefault(topic, [])
        self._subs.setdefault(topic, [])
        if sub not in self._subs[topic]:
            self._subs[topic].append(sub)

    def _push_pending(self, topic, sub):
        for msg in self._log[topic][sub.cursor + 1:]:
            sub.deliver(msg)

    def publish(self, topic, payload):
        log = self._log.setdefault(topic, [])
        seq = len(log)
        log.append(Message(seq, payload))
        for sub in self._subs.get(topic, []):
            if sub.online:
                self._push_pending(topic, sub)
        return seq

    def reconnect(self, topic, sub):
        before = sub.cursor
        sub.online = True
        self._push_pending(topic, sub)
        return sub.cursor - before


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Part A: ordering guard rejects a gap.
    s = _RefSub("x")
    s.deliver(Message(0, "a"))
    try:
        s.deliver(Message(2, "c"))
        assert False
    except AssertionError as e:
        assert "gap" in str(e)

    # Part B: ordered fan-out to all subscribers.
    hub = _RefHub()
    a, b = _RefSub("a"), _RefSub("b")
    hub.subscribe("room", a)
    hub.subscribe("room", b)
    for t in ["hi", "there", "bye"]:
        hub.publish("room", t)
    assert a.seen() == ["hi", "there", "bye"]
    assert a.seen() == b.seen()

    # Offline subscriber resumes from cursor on reconnect.
    c = _RefSub("c")
    hub.subscribe("feed", c)
    hub.publish("feed", "m0")
    assert c.seen() == ["m0"]
    c.online = False
    hub.publish("feed", "m1")
    hub.publish("feed", "m2")
    assert c.seen() == ["m0"]                       # nothing while offline
    n = hub.reconnect("feed", c)
    assert n == 2
    assert c.seen() == ["m0", "m1", "m2"]

    # Late joiner replays retained history.
    hub.publish("news", "x")
    hub.publish("news", "y")
    d = _RefSub("d")
    hub.subscribe("news", d)
    hub.reconnect("news", d)
    assert d.seen() == ["x", "y"]


if __name__ == "__main__":
    tests()
    print("All tests passed.")
