"""
Exercise — Day 21: Chat System (delivery, ordering, receipts)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: a message router that assigns a MONOTONIC per-
conversation sequence number, tracks a receipt state machine (SENT -> DELIVERED
-> READ), queues messages for offline recipients and flushes them in order on
reconnect, and dedups at-least-once redeliveries by msg_id.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is the ORDERING unit in a chat system, and why not global ordering?
Q2. Delivery is at-least-once. How do clients avoid showing duplicates?
Q3. Describe the receipt state machine and the one illegal transition.
Q4. A recipient is offline when a message is sent. Walk the lifecycle to delivery.
Q5. Why are chat GATEWAYS stateful, and what shared structure lets a sender reach
    a recipient connected to a different gateway?

--- ANSWERS ---
A1. The CONVERSATION. Each conversation has a single writer assigning a monotonic
    seq; clients render by seq so members agree on order. Global ordering across
    all conversations is unnecessary and prohibitively expensive to coordinate.
A2. Clients DEDUP by msg_id: they track seen ids and ignore any redelivery of an
    id they've already applied, so at-least-once delivery is effectively-once.
A3. SENT (server persisted) -> DELIVERED (recipient device got it) -> READ
    (recipient opened it). It is monotonic; a backward transition (e.g. READ ->
    DELIVERED) is illegal and must be rejected.
A4. Server assigns seq + persists (SENT). Recipient is offline, so the message is
    enqueued in that user's inbox. On reconnect, the inbox flushes in seq order;
    each delivered message advances to DELIVERED (and READ when opened).
A5. Persistent WebSocket connections pin a user to one gateway, so gateways hold
    per-connection state. A shared CONNECTION REGISTRY (user -> gateway) lets a
    sender's gateway route a message to the recipient's gateway.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Deque, Dict, List, Set


class AckState(IntEnum):
    SENT = 1
    DELIVERED = 2
    READ = 3


def can_transition(current: "AckState", nxt: "AckState") -> bool:
    """Receipts are monotonic: nxt must be >= current."""
    # TODO(you)
    raise NotImplementedError


@dataclass
class Message:
    msg_id: int
    conv_id: str
    seq: int
    sender: str
    text: str
    acks: Dict[str, AckState] = field(default_factory=dict)


class ChatRouter:
    def __init__(self) -> None:
        # TODO(you): members, per-conv log, per-conv next seq, online, inbox.
        raise NotImplementedError

    def create_conversation(self, conv_id: str, members: Set[str]) -> None:
        raise NotImplementedError

    def send(self, sender: str, conv_id: str, text: str) -> "Message":
        # TODO(you): assign monotonic seq; deliver online, queue offline.
        raise NotImplementedError

    def connect(self, user: str) -> List["Message"]:
        # TODO(you): mark online; flush queued messages in order; return them.
        raise NotImplementedError

    def ack(self, user: str, msg: "Message", state: "AckState") -> None:
        # TODO(you): reject backward transitions; else advance.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefRouter:
    def __init__(self) -> None:
        self._members: Dict[str, Set[str]] = {}
        self._log: Dict[str, List[Message]] = defaultdict(list)
        self._seq: Dict[str, int] = defaultdict(int)
        self._online: Set[str] = set()
        self._inbox: Dict[str, Deque[Message]] = defaultdict(deque)
        self._next_id = 0

    def create_conversation(self, conv_id: str, members: Set[str]) -> None:
        self._members[conv_id] = set(members)

    def send(self, sender: str, conv_id: str, text: str) -> Message:
        seq = self._seq[conv_id]
        self._seq[conv_id] = seq + 1
        msg = Message(self._next_id, conv_id, seq, sender, text)
        self._next_id += 1
        self._log[conv_id].append(msg)
        for m in self._members[conv_id]:
            if m == sender:
                continue
            msg.acks[m] = AckState.SENT
            if m in self._online:
                msg.acks[m] = AckState.DELIVERED
            else:
                self._inbox[m].append(msg)
        return msg

    def connect(self, user: str) -> List[Message]:
        self._online.add(user)
        queued = list(self._inbox.pop(user, deque()))
        for msg in queued:
            msg.acks[user] = AckState.DELIVERED
        return queued

    def ack(self, user: str, msg: Message, state: AckState) -> None:
        current = msg.acks.get(user, AckState.SENT)
        if state < current:
            raise ValueError("backward receipt transition")
        msg.acks[user] = state


def _ref_can(current: AckState, nxt: AckState) -> bool:
    return nxt >= current


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    assert _ref_can(AckState.SENT, AckState.DELIVERED)
    assert not _ref_can(AckState.READ, AckState.DELIVERED)

    r = _RefRouter()
    r.create_conversation("c", {"alice", "bob"})
    r.connect("bob")
    for i in range(5):
        r.send("alice", "c", f"m{i}")
    # per-conversation monotonic seq
    assert [m.seq for m in r._log["c"]] == [0, 1, 2, 3, 4]
    # online recipient => DELIVERED
    assert all(m.acks["bob"] == AckState.DELIVERED for m in r._log["c"])

    # receipt state machine
    msg = r._log["c"][0]
    r.ack("bob", msg, AckState.READ)
    assert msg.acks["bob"] == AckState.READ
    try:
        r.ack("bob", msg, AckState.DELIVERED)
        assert False
    except ValueError:
        pass

    # offline queue + ordered flush
    r2 = _RefRouter()
    r2.create_conversation("c", {"alice", "bob"})
    for i in range(3):
        m = r2.send("alice", "c", f"q{i}")
        assert m.acks["bob"] == AckState.SENT       # offline: not delivered
    flushed = r2.connect("bob")
    assert [m.seq for m in flushed] == [0, 1, 2]    # in order
    assert all(m.acks["bob"] == AckState.DELIVERED for m in flushed)

    # group fan-out: one send hits every non-sender member
    r3 = _RefRouter()
    members = {f"u{i}" for i in range(10)} | {"alice"}
    r3.create_conversation("g", members)
    for u in members - {"alice"}:
        r3.connect(u)
    m = r3.send("alice", "g", "hi group")
    assert len(m.acks) == 10
    assert all(s == AckState.DELIVERED for s in m.acks.values())


if __name__ == "__main__":
    tests()
    print("All tests passed.")
