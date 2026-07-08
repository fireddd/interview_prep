"""
=============================================================================
Day 21 — Design a Chat System (WhatsApp / Messenger / Slack)
=============================================================================

Probed at: Meta, Slack, Discord-style teams, Amazon, Uber.

A real-time messaging question. The 7-step frame is table stakes; the hard part
the interviewer is probing is the MESSAGING SEMANTICS: reliable delivery,
per-conversation ORDERING, read receipts / ack states (sent -> delivered ->
read), presence, and GROUP fan-out.

We walk the frame, then build an in-process MESSAGE ROUTER that models: a
connection registry (who's online, which server), per-conversation monotonic
sequencing (total order within a chat), delivery/ack state machine, offline
queueing, and group fan-out. Everything is deterministic (no real sockets/time).

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - send(sender, conversation, text) -> a message with a per-conversation seq.
   - Deliver to all recipients who are online; QUEUE for those offline; flush on
     reconnect.
   - Ack states: SENT (server got it) -> DELIVERED (device got it) -> READ.
   - Presence: online/offline; last-seen.
   - 1:1 and GROUP conversations (fan-out to all members).

2) NON-FUNCTIONAL REQUIREMENTS
   - Low latency (< ~100 ms) delivery for online users.
   - RELIABLE: no message lost; at-least-once delivery + client dedup by id.
   - ORDERED within a conversation (messages appear in a stable, agreed order).
   - Scales to billions of connections => persistent connections (WebSocket) on
     stateful gateway servers + a routing layer.

3) CAPACITY ESTIMATION
   - 1B users, ~50M concurrent connections. Each gateway holds ~100k-1M sockets
     => ~50-500 gateways. Connection state (which user on which gateway) lives in
     a shared registry (e.g. Redis) so senders can route to recipients.
   - 100B messages/day => ~1.15M msgs/sec avg, ~5x peak. Messages are small
     (~100 B). Store: a per-conversation append-only log (Cassandra/HBase),
     partitioned by conversation_id, clustered by seq.
   - Group fan-out: a 1000-member group message = up to 1000 deliveries.

4) API (over a persistent connection)
   - send(conversation_id, text, client_msg_id) -> {msg_id, seq, ts}
   - recv push: {msg_id, seq, sender, text}
   - ack(msg_id, state)          # DELIVERED / READ from the recipient device
   - presence(user) -> online|offline, last_seen

5) DATA MODEL
   messages:  conv_id (PK) | seq (clustering) | msg_id | sender | text | ts
   conversations: conv_id | members[]
   inbox(offline): user_id -> queue of undelivered msg_ids
   connections:  user_id -> gateway_id (routing registry)
   receipts:  msg_id | user_id | state (delivered/read) | ts

6) HIGH-LEVEL DESIGN
   [Sender device] ──WS──▶ [Gateway A] ──▶ [Chat/Router svc] ──▶ append to
                                                  │                conv log (seq)
                          look up recipients      │
                          in connection registry  ▼
     online recipient  ◀── [Gateway B] ◀── push          offline recipient
                                                   └──▶ enqueue in inbox; flush
                                                        on reconnect (pull)

7) DEEP DIVE & BOTTLENECKS — the HARD PART: delivery, ordering, receipts
   - ORDERING: assign a MONOTONIC per-conversation sequence number at the single
     writer for that conversation (the conv is the ordering unit). Clients render
     by seq, so all members agree on order even if network reordering occurs.
     Global ordering across conversations is NOT needed (and not affordable).
   - DELIVERY: at-least-once. The server persists then pushes; if the device is
     offline, it queues. The device ACKs delivery; unacked messages are re-pushed
     on reconnect. Clients DEDUP by msg_id (so re-push is safe).
   - RECEIPTS: a small state machine SENT -> DELIVERED -> READ, advanced by acks
     from the recipient device and propagated back to the sender.
   - PRESENCE: heartbeats update an online flag + last_seen; presence is best-
     effort (slightly stale is fine).
   - GROUP fan-out: one send => enqueue/deliver to every member; large groups
     are the write-amplification tail (like the feed celebrity problem).

Below: a runnable router proving per-conversation ordering, the ack state
machine, offline queue + flush, and group fan-out.
=============================================================================
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Deque, Dict, List, Optional, Set


class AckState(IntEnum):
    """Message lifecycle. IntEnum so state only moves FORWARD (monotonic)."""
    SENT = 1        # server persisted it
    DELIVERED = 2   # recipient device received it
    READ = 3        # recipient opened it


@dataclass
class Message:
    msg_id: int
    conv_id: str
    seq: int         # monotonic PER CONVERSATION -> the ordering key
    sender: str
    text: str
    # per-recipient ack state (group messages have one entry per member)
    acks: Dict[str, AckState] = field(default_factory=dict)


class InvalidAckTransition(RuntimeError):
    """Raised on an illegal receipt transition (e.g. READ -> DELIVERED)."""


class ChatRouter:
    """In-process model of the chat backend: conversation logs with per-conv
    sequencing, an online registry, offline inboxes, ack state machine, and
    group fan-out. No real sockets/time; delivery is a callback into a Device."""

    def __init__(self) -> None:
        self._members: Dict[str, Set[str]] = {}                 # conv -> members
        self._log: Dict[str, List[Message]] = defaultdict(list)  # conv -> messages
        self._seq: Dict[str, int] = defaultdict(int)            # conv -> next seq
        self._online: Dict[str, "Device"] = {}                  # user -> device
        self._inbox: Dict[str, Deque[Message]] = defaultdict(deque)  # offline queue
        self._next_msg_id = 0

    # -- membership / presence ----------------------------------------------

    def create_conversation(self, conv_id: str, members: Set[str]) -> None:
        self._members[conv_id] = set(members)

    def connect(self, device: "Device") -> None:
        """User comes online. Flush any queued (offline) messages in order."""
        self._online[device.user] = device
        queued = self._inbox.pop(device.user, deque())
        for msg in queued:                       # flush in enqueue (seq) order
            self._push(device, msg)

    def disconnect(self, user: str) -> None:
        self._online.pop(user, None)

    def is_online(self, user: str) -> bool:
        return user in self._online

    # -- send / deliver ------------------------------------------------------

    def send(self, sender: str, conv_id: str, text: str) -> Message:
        """Persist with a monotonic per-conversation seq, then fan out to members
        (deliver online, queue offline). Returns the stored Message (state SENT)."""
        if conv_id not in self._members:
            raise KeyError(f"unknown conversation {conv_id!r}")
        seq = self._seq[conv_id]                 # assign THEN increment: total
        self._seq[conv_id] = seq + 1             # order within the conversation
        msg = Message(self._next_msg_id, conv_id, seq, sender, text)
        self._next_msg_id += 1
        self._log[conv_id].append(msg)
        # fan out to every member except the sender
        for member in self._members[conv_id]:
            if member == sender:
                continue
            msg.acks[member] = AckState.SENT
            device = self._online.get(member)
            if device is not None:
                self._push(device, msg)
            else:
                self._inbox[member].append(msg)  # offline: queue for reconnect
        return msg

    def _push(self, device: "Device", msg: Message) -> None:
        device.receive(self, msg)

    # -- receipts (ack state machine) ---------------------------------------

    def ack(self, user: str, msg: Message, state: AckState) -> None:
        """Advance a recipient's receipt state. Monotonic: state can only move
        forward (SENT->DELIVERED->READ); a backward transition is rejected."""
        current = msg.acks.get(user, AckState.SENT)
        if state < current:
            raise InvalidAckTransition(
                f"{user}: {current.name} -> {state.name} not allowed")
        msg.acks[user] = state

    # -- inspection helpers --------------------------------------------------

    def conversation(self, conv_id: str) -> List[Message]:
        return self._log[conv_id]

    def pending_count(self, user: str) -> int:
        return len(self._inbox.get(user, ()))


class Device:
    """A client. Records received messages and DEDUPS by msg_id (at-least-once
    delivery means the same message may be pushed twice). Auto-acks DELIVERED."""

    def __init__(self, user: str):
        self.user = user
        self.received: List[Message] = []
        self._seen: Set[int] = set()

    def receive(self, router: ChatRouter, msg: Message) -> None:
        if msg.msg_id in self._seen:
            return                               # dedup: ignore re-delivery
        self._seen.add(msg.msg_id)
        self.received.append(msg)
        router.ack(self.user, msg, AckState.DELIVERED)  # device got it

    def render_order(self, conv_id: str) -> List[int]:
        """The seq order this device would display for a conversation."""
        seqs = [m.seq for m in self.received if m.conv_id == conv_id]
        return seqs


# --- Importable helper: legal ack transition check ---------------------------

def can_transition(current: AckState, nxt: AckState) -> bool:
    """Receipts are monotonic — READ never regresses to DELIVERED. Pure helper."""
    return nxt >= current


# --- Demos -------------------------------------------------------------------

def demo_per_conversation_ordering() -> None:
    r = ChatRouter()
    r.create_conversation("c1", {"alice", "bob"})
    bob = Device("bob")
    r.connect(bob)
    for i in range(10):
        r.send("alice", "c1", f"m{i}")
    # Seqs are 0..9 in order — a stable total order within the conversation.
    seqs = [m.seq for m in r.conversation("c1")]
    assert seqs == list(range(10))
    assert bob.render_order("c1") == list(range(10))
    print("[ok] per-conversation ordering: monotonic seq 0..9, agreed by device")


def demo_ack_state_machine() -> None:
    r = ChatRouter()
    r.create_conversation("c1", {"alice", "bob"})
    bob = Device("bob")
    r.connect(bob)
    msg = r.send("alice", "c1", "hi")
    # receive() auto-acked DELIVERED.
    assert msg.acks["bob"] == AckState.DELIVERED
    r.ack("bob", msg, AckState.READ)             # bob opens the chat
    assert msg.acks["bob"] == AckState.READ
    # Backward transition rejected (READ -> DELIVERED).
    try:
        r.ack("bob", msg, AckState.DELIVERED)
        assert False, "should have rejected backward transition"
    except InvalidAckTransition:
        pass
    print("[ok] ack state machine: SENT->DELIVERED->READ, no regression")


def demo_offline_queue_and_flush() -> None:
    r = ChatRouter()
    r.create_conversation("c1", {"alice", "bob"})
    # Bob is OFFLINE: messages queue.
    for i in range(5):
        msg = r.send("alice", "c1", f"m{i}")
        assert msg.acks["bob"] == AckState.SENT  # not delivered yet
    assert r.pending_count("bob") == 5
    # Bob reconnects: queue flushes in order, marking DELIVERED.
    bob = Device("bob")
    r.connect(bob)
    assert r.pending_count("bob") == 0
    assert bob.render_order("c1") == [0, 1, 2, 3, 4]
    assert all(m.acks["bob"] == AckState.DELIVERED for m in r.conversation("c1"))
    print("[ok] offline queue + flush: 5 queued, delivered in seq order on reconnect")


def demo_at_least_once_dedup() -> None:
    # Re-pushing the same message (at-least-once) must not duplicate it on device.
    r = ChatRouter()
    r.create_conversation("c1", {"alice", "bob"})
    bob = Device("bob")
    r.connect(bob)
    msg = r.send("alice", "c1", "only once")
    r._push(bob, msg)                            # simulate a redelivery
    r._push(bob, msg)
    assert len(bob.received) == 1               # deduped by msg_id
    print("[ok] at-least-once + client dedup: redelivery collapses to one")


def demo_group_fanout() -> None:
    r = ChatRouter()
    members = {f"u{i}" for i in range(50)} | {"alice"}
    r.create_conversation("g", members)
    devices = {}
    for u in members:
        if u == "alice":
            continue
        d = Device(u)
        r.connect(d)
        devices[u] = d
    msg = r.send("alice", "g", "hello group")
    # Every non-sender member received exactly one copy and acked DELIVERED.
    assert len(msg.acks) == 50
    assert all(state == AckState.DELIVERED for state in msg.acks.values())
    assert all(len(d.received) == 1 for d in devices.values())
    print(f"[ok] group fan-out: 1 send delivered to {len(msg.acks)} members")


def demo_can_transition_helper() -> None:
    assert can_transition(AckState.SENT, AckState.DELIVERED)
    assert can_transition(AckState.DELIVERED, AckState.READ)
    assert can_transition(AckState.READ, AckState.READ)
    assert not can_transition(AckState.READ, AckState.DELIVERED)
    print("[ok] can_transition helper enforces monotonic receipts")


def main() -> None:
    demo_per_conversation_ordering()
    demo_ack_state_machine()
    demo_offline_queue_and_flush()
    demo_at_least_once_dedup()
    demo_group_fanout()
    demo_can_transition_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The ordering unit is the CONVERSATION, not the whole system. Assign a
#   monotonic per-conversation seq at a single writer; clients render by seq so
#   all members agree on order. Global ordering is unnecessary and unaffordable.
# - Delivery is AT-LEAST-ONCE: persist, then push; queue for offline users and
#   re-push on reconnect. Clients DEDUP by msg_id so redelivery is harmless
#   (demo collapses a double-push to one).
# - Receipts are a monotonic state machine SENT -> DELIVERED -> READ, advanced by
#   device acks; a backward transition is a bug and is rejected.
# - Presence and offline handling need a shared CONNECTION REGISTRY (user ->
#   gateway) so senders can route to recipients across stateful WebSocket
#   gateways, plus a per-user inbox for offline queueing.
# - GROUP fan-out is the write-amplification tail (like the feed celebrity
#   problem): one send => N deliveries. Big groups need care (async fan-out).
# - Persistent connections make gateways STATEFUL; scale by adding gateways and
#   keeping the routing/registry + conversation log in shared, partitioned
#   stores (conv log partitioned by conv_id, clustered by seq).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Discord — "How Discord Stores Trillions of Messages": the message store
#   evolution (Cassandra -> ScyllaDB) and bucketed partitioning by channel —
#   https://discord.com/blog/how-discord-stores-trillions-of-messages
# - HighScalability — "How WhatsApp Grew to Nearly 500M Users, 11,000 Cores":
#   Erlang/BEAM lightweight processes holding millions of live connections —
#   https://highscalability.com/how-whatsapp-grew-to-nearly-500-million-users-11000-cores-an/
# - Slack Engineering — "Flannel: an Application-Level Edge Cache to Make Slack
#   Scale": edge-caching workspace state to survive reconnect (thundering-herd)
#   storms — https://slack.engineering/flannel-an-application-level-edge-cache-to-make-slack-scale/
# =============================================================================
