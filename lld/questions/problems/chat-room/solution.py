"""Chat Room — a Mediator that owns rooms, routing, delivery receipts and paginated history.

Central abstraction: participants never hold references to each other. They call
`ChatServer.send_to_room` / `send_direct`, and the server decides who receives what, records a
per-recipient receipt, and queues for anyone offline. Rooms own their own history and sequence
numbers, so pagination is a cursor into an append-only list rather than an offset into a query.

Patterns: Mediator (ChatServer between Participants), Observer (fan-out to member inboxes),
Chain of Responsibility (MessageInterceptor pipeline), Strategy for interceptors, injected clock.
"""

from __future__ import annotations

import bisect
import itertools
import re
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ChatError(Exception):
    """Base class for every failure this module raises."""


class UnknownUserError(ChatError):
    """Raised when a user id has never been registered with the server."""


class UnknownRoomError(ChatError):
    """Raised when a room id does not exist."""


class DuplicateRoomError(ChatError):
    """Raised when creating a room whose id is already taken."""


class NotAMemberError(ChatError):
    """Raised when a non-member tries to post to or read a room."""

    def __init__(self, user_id: str, room_id: str) -> None:
        super().__init__(f"{user_id!r} is not a member of {room_id!r}")
        self.user_id = user_id
        self.room_id = room_id


class MessageRejectedError(ChatError):
    """Raised when an interceptor refuses to let a message through."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# Closed sets and value objects
# ---------------------------------------------------------------------------


class Presence(Enum):
    ONLINE = "online"
    AWAY = "away"
    OFFLINE = "offline"


class MessageKind(Enum):
    ROOM = "room"
    DIRECT = "direct"
    SYSTEM = "system"


class DeliveryState(Enum):
    """The three states behind the one, two and blue ticks."""

    SENT = "sent"  # accepted by the server
    DELIVERED = "delivered"  # handed to the recipient's client
    READ = "read"  # the recipient's client says a human saw it


_MENTION = re.compile(r"@(\w+)")


@dataclass(frozen=True, slots=True)
class Message:
    """Immutable once accepted. `seq` is per-thread and is the pagination cursor.

    Messages are immutable because a receipt refers to one by id and history is append-only; an
    edit is a new message that supersedes an old one, which keeps the cursor arithmetic honest.
    """

    id: str
    seq: int
    kind: MessageKind
    thread_id: str
    sender_id: str
    text: str
    sent_at: float
    mentions: tuple[str, ...] = ()

    def with_text(self, text: str) -> Message:
        return Message(self.id, self.seq, self.kind, self.thread_id, self.sender_id, text,
                       self.sent_at, self.mentions)

    def with_mentions(self, mentions: Iterable[str]) -> Message:
        return Message(self.id, self.seq, self.kind, self.thread_id, self.sender_id, self.text,
                       self.sent_at, tuple(mentions))


@dataclass(slots=True)
class Receipt:
    """One row per (message, recipient). Mutable, because its whole job is to advance."""

    message_id: str
    recipient_id: str
    state: DeliveryState = DeliveryState.SENT
    delivered_at: float | None = None
    read_at: float | None = None

    def advance(self, state: DeliveryState, now: float) -> bool:
        """Monotonic: a late DELIVERED must never undo an early READ. Returns True if it moved."""
        order = {DeliveryState.SENT: 0, DeliveryState.DELIVERED: 1, DeliveryState.READ: 2}
        if order[state] <= order[self.state]:
            return False
        if state is DeliveryState.DELIVERED:
            self.delivered_at = now
        else:
            self.read_at = now
            self.delivered_at = self.delivered_at or now
        self.state = state
        return True


@dataclass(frozen=True, slots=True)
class Page:
    """One slice of history plus the cursor to ask for the slice before it."""

    messages: tuple[Message, ...]
    next_cursor: int | None
    has_more: bool


# ---------------------------------------------------------------------------
# Participants — the Mediator's colleagues
# ---------------------------------------------------------------------------


class Participant(ABC):
    """A connected client. Knows the server and its own id, and nothing about other users.

    That ignorance is the point of the Mediator: N participants would otherwise need N-1
    references each, and every membership change would touch every one of them.
    """

    def __init__(self, user_id: str, display_name: str | None = None) -> None:
        self.user_id = user_id
        self.display_name = display_name or user_id
        self.presence = Presence.OFFLINE
        self.server: ChatServer | None = None

    @abstractmethod
    def on_message(self, message: Message) -> None:
        """Called by the server on the delivering thread. Must not block."""

    def attach(self, server: ChatServer) -> None:
        self.server = server


class InMemoryClient(Participant):
    """A test/CLI client: keeps everything it received and auto-acks delivery on arrival."""

    def __init__(self, user_id: str, display_name: str | None = None) -> None:
        super().__init__(user_id, display_name)
        self.inbox: list[Message] = []
        self._lock = threading.Lock()

    def on_message(self, message: Message) -> None:
        with self._lock:
            self.inbox.append(message)
        if self.server is not None:
            self.server.mark_delivered(self.user_id, message.id)

    def texts(self, thread_id: str | None = None) -> list[str]:
        with self._lock:
            return [m.text for m in self.inbox if thread_id is None or m.thread_id == thread_id]


class EchoBot(Participant):
    """A second Participant implementation, to prove the seam is real.

    A bot is just a colleague that talks back. It replies to mentions through the same mediator
    the humans use, which is why the server needs no notion of "bot" at all.
    """

    def __init__(self, user_id: str = "bot", trigger: str = "bot") -> None:
        super().__init__(user_id, "EchoBot")
        self.trigger = trigger
        self.replies = 0

    def on_message(self, message: Message) -> None:
        if message.sender_id == self.user_id or self.server is None:
            return
        if self.trigger in message.mentions:
            self.replies += 1
            self.server.send_to_room(self.user_id, message.thread_id,
                                     f"you said: {message.text}", intercept=False)


# ---------------------------------------------------------------------------
# Interceptors — the moderation seam
# ---------------------------------------------------------------------------


class MessageInterceptor(ABC):
    """Runs before a message is accepted. Return a (possibly rewritten) message, or None to drop.

    A chain rather than a flag, because moderation grows: masking, length caps, mention parsing,
    link scanning, blocklists. Each one is a class, and ordering is explicit at wiring time.
    """

    @abstractmethod
    def process(self, message: Message) -> Message | None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class MentionAnnotator(MessageInterceptor):
    """Extracts `@name` tokens so the server can drive notifications and bots off structure
    rather than off a substring search at delivery time."""

    def process(self, message: Message) -> Message | None:
        return message.with_mentions(_MENTION.findall(message.text))


class ProfanityMask(MessageInterceptor):
    """Rewrites rather than rejects: the message still lands, which is usually the product call."""

    def __init__(self, words: Iterable[str]) -> None:
        self._pattern = re.compile("|".join(re.escape(w) for w in words), re.IGNORECASE)

    def process(self, message: Message) -> Message | None:
        masked = self._pattern.sub(lambda m: "*" * len(m.group(0)), message.text)
        return message if masked == message.text else message.with_text(masked)


class MaxLengthPolicy(MessageInterceptor):
    """Rejects outright. Some limits are contracts, and silently truncating a contract is worse."""

    def __init__(self, limit: int) -> None:
        self._limit = limit

    def process(self, message: Message) -> Message | None:
        if len(message.text) > self._limit:
            raise MessageRejectedError(f"message of {len(message.text)} exceeds {self._limit} chars")
        return message


class BlockList(MessageInterceptor):
    """Drops silently — the sender sees success, the room sees nothing. Shadow-banning is the
    one case where returning None rather than raising is the correct behaviour."""

    def __init__(self, blocked: Iterable[str]) -> None:
        self._blocked = set(blocked)

    def process(self, message: Message) -> Message | None:
        return None if message.sender_id in self._blocked else message


# ---------------------------------------------------------------------------
# Threads: rooms and direct conversations share one history implementation
# ---------------------------------------------------------------------------


class Thread:
    """Append-only history with monotonic per-thread sequence numbers and cursor pagination.

    Sequence numbers are per thread, not global, so pagination never has to filter, and the cursor
    stays valid as other rooms grow. Its own lock: appends and page reads on one room must not
    serialise against another room.
    """

    def __init__(self, thread_id: str, kind: MessageKind) -> None:
        self.id = thread_id
        self.kind = kind
        self.members: set[str] = set()
        self._history: list[Message] = []
        self._seqs: list[int] = []  # parallel key list so bisect can find a cursor in O(log n)
        self._seq = itertools.count(1)
        self._lock = threading.RLock()

    def next_seq(self) -> int:
        with self._lock:
            return next(self._seq)

    def append(self, message: Message) -> None:
        with self._lock:
            self._history.append(message)
            self._seqs.append(message.seq)

    def page(self, limit: int, before: int | None = None) -> Page:
        """Newest-first, `limit` at a time, walking backwards from `before` exclusive.

        Cursor pagination rather than offset: a new message arriving between two page requests
        shifts every offset by one and makes the reader see a duplicate, which is the bug every
        infinite scroll ships at least once.
        """
        if limit <= 0:
            raise ChatError("limit must be positive")
        with self._lock:
            end = len(self._history) if before is None else bisect.bisect_left(self._seqs, before)
            start = max(0, end - limit)
            window = tuple(reversed(self._history[start:end]))
            has_more = start > 0
            cursor = window[-1].seq if window and has_more else None
            return Page(window, cursor, has_more)

    def since(self, seq: int) -> list[Message]:
        with self._lock:
            index = bisect.bisect_right(self._seqs, seq)
            return list(self._history[index:])

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._history)


# ---------------------------------------------------------------------------
# The mediator
# ---------------------------------------------------------------------------


def direct_thread_id(a: str, b: str) -> str:
    """Canonical id for a pair, so (ada, bob) and (bob, ada) are the same conversation."""
    first, second = sorted((a, b))
    return f"dm:{first}|{second}"


class ChatServer:
    """The Mediator. Owns users, threads, receipts and the offline queue.

    Locking is two-tier. `_lock` guards the registries (users, threads, receipts, offline queues)
    and is held only for dictionary work. Each `Thread` has its own lock for its history, so two
    busy rooms never block each other. Callbacks into participants happen outside `_lock`, because
    a client that calls back into the server (an `EchoBot` replying, `mark_delivered` from
    `InMemoryClient`) would otherwise deadlock instantly.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 interceptors: Sequence[MessageInterceptor] | None = None) -> None:
        self._clock = clock
        self._interceptors = list(interceptors or [MentionAnnotator()])
        self._users: dict[str, Participant] = {}
        self._threads: dict[str, Thread] = {}
        self._receipts: dict[str, dict[str, Receipt]] = defaultdict(dict)
        self._offline: dict[str, deque[Message]] = defaultdict(deque)
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    # -- users --------------------------------------------------------------

    def register(self, participant: Participant) -> Participant:
        with self._lock:
            self._users[participant.user_id] = participant
        participant.attach(self)
        return participant

    def set_presence(self, user_id: str, presence: Presence) -> int:
        """Coming back online flushes the offline queue. Returns how many messages were flushed."""
        participant = self._require_user(user_id)
        previous, participant.presence = participant.presence, presence
        if presence is Presence.OFFLINE or previous is not Presence.OFFLINE:
            return 0
        with self._lock:
            backlog = list(self._offline.pop(user_id, ()))
        for message in backlog:  # outside the lock: on_message re-enters via mark_delivered
            participant.on_message(message)
        return len(backlog)

    def _require_user(self, user_id: str) -> Participant:
        with self._lock:
            try:
                return self._users[user_id]
            except KeyError:
                raise UnknownUserError(f"no participant {user_id!r}") from None

    # -- rooms --------------------------------------------------------------

    def create_room(self, room_id: str) -> Thread:
        with self._lock:
            if room_id in self._threads:
                raise DuplicateRoomError(room_id)
            room = self._threads[room_id] = Thread(room_id, MessageKind.ROOM)
            return room

    def _require_thread(self, thread_id: str) -> Thread:
        with self._lock:
            try:
                return self._threads[thread_id]
            except KeyError:
                raise UnknownRoomError(f"no room {thread_id!r}") from None

    def join(self, user_id: str, room_id: str) -> None:
        self._require_user(user_id)
        room = self._require_thread(room_id)
        with self._lock:
            if user_id in room.members:
                return
            room.members.add(user_id)
        self._system(room, f"{user_id} joined")

    def leave(self, user_id: str, room_id: str) -> None:
        room = self._require_thread(room_id)
        with self._lock:
            if user_id not in room.members:
                raise NotAMemberError(user_id, room_id)
            room.members.discard(user_id)
        self._system(room, f"{user_id} left")

    def members(self, room_id: str) -> set[str]:
        room = self._require_thread(room_id)
        with self._lock:
            return set(room.members)

    # -- sending ------------------------------------------------------------

    def send_to_room(self, sender_id: str, room_id: str, text: str,
                     *, intercept: bool = True) -> Message | None:
        """Broadcast to every member except the sender. Returns None if an interceptor dropped it."""
        room = self._require_thread(room_id)
        with self._lock:
            if sender_id not in room.members:
                raise NotAMemberError(sender_id, room_id)
            recipients = room.members - {sender_id}
        return self._publish(room, sender_id, text, recipients, MessageKind.ROOM, intercept)

    def send_direct(self, sender_id: str, recipient_id: str, text: str) -> Message | None:
        """A DM is a two-member thread created on first use — same history, same receipts."""
        self._require_user(sender_id)
        self._require_user(recipient_id)
        thread_id = direct_thread_id(sender_id, recipient_id)
        with self._lock:
            thread = self._threads.get(thread_id)
            if thread is None:
                thread = self._threads[thread_id] = Thread(thread_id, MessageKind.DIRECT)
                thread.members = {sender_id, recipient_id}
        return self._publish(thread, sender_id, text, {recipient_id}, MessageKind.DIRECT, True)

    def _publish(self, thread: Thread, sender_id: str, text: str, recipients: set[str],
                 kind: MessageKind, intercept: bool) -> Message | None:
        now = self._clock()
        with self._lock:
            message_id = f"m{next(self._ids)}"
        message = Message(message_id, thread.next_seq(), kind, thread.id, sender_id, text, now)
        if intercept:
            for interceptor in self._interceptors:
                result = interceptor.process(message)
                if result is None:
                    return None  # dropped; the sequence number is burned, which is fine
                message = result
        thread.append(message)
        self._fan_out(message, recipients)
        return message

    def _system(self, thread: Thread, text: str) -> None:
        with self._lock:
            recipients = set(thread.members)
            message_id = f"m{next(self._ids)}"
        message = Message(message_id, thread.next_seq(), MessageKind.SYSTEM, thread.id,
                          "system", text, self._clock())
        thread.append(message)
        self._fan_out(message, recipients)

    def _fan_out(self, message: Message, recipients: set[str]) -> None:
        """Online participants get a callback; offline ones get a queue entry.

        The receipt is created for every recipient *before* delivery, so an offline user's
        message is `SENT` rather than missing, and the sender's UI has something to show.
        """
        with self._lock:
            targets: list[tuple[Participant, bool]] = []
            for user_id in sorted(recipients):
                participant = self._users.get(user_id)
                if participant is None:
                    continue
                self._receipts[message.id][user_id] = Receipt(message.id, user_id)
                online = participant.presence is not Presence.OFFLINE
                if not online:
                    self._offline[user_id].append(message)
                targets.append((participant, online))
        for participant, online in targets:  # deliberately outside the lock
            if online:
                participant.on_message(message)

    # -- receipts -----------------------------------------------------------

    def mark_delivered(self, user_id: str, message_id: str) -> bool:
        return self._advance(user_id, message_id, DeliveryState.DELIVERED)

    def mark_read(self, user_id: str, message_id: str) -> bool:
        return self._advance(user_id, message_id, DeliveryState.READ)

    def _advance(self, user_id: str, message_id: str, state: DeliveryState) -> bool:
        with self._lock:
            receipt = self._receipts.get(message_id, {}).get(user_id)
            if receipt is None:
                return False
            return receipt.advance(state, self._clock())

    def receipts(self, message_id: str) -> dict[str, DeliveryState]:
        with self._lock:
            return {u: r.state for u, r in self._receipts.get(message_id, {}).items()}

    def receipt_summary(self, message_id: str) -> str:
        states = self.receipts(message_id)
        counts = {s: sum(1 for v in states.values() if v is s) for s in DeliveryState}
        return " ".join(f"{s.value}={counts[s]}" for s in DeliveryState if counts[s])

    # -- reading ------------------------------------------------------------

    def history(self, user_id: str, thread_id: str, limit: int = 20,
                before: int | None = None) -> Page:
        thread = self._require_thread(thread_id)
        with self._lock:
            if user_id not in thread.members:
                raise NotAMemberError(user_id, thread_id)
        return thread.page(limit, before)

    def unread(self, user_id: str) -> int:
        with self._lock:
            return sum(
                1 for per_message in self._receipts.values()
                for uid, receipt in per_message.items()
                if uid == user_id and receipt.state is not DeliveryState.READ
            )

    def pending_offline(self, user_id: str) -> int:
        with self._lock:
            return len(self._offline.get(user_id, ()))


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        self.now += 0.001  # every message gets a distinct, monotonic timestamp
        return self.now


def demo() -> None:
    clock = FakeClock()
    server = ChatServer(clock, interceptors=[
        MaxLengthPolicy(120), BlockList({"spammer"}), ProfanityMask({"darn", "heck"}),
        MentionAnnotator(),
    ])

    ada = server.register(InMemoryClient("ada", "Ada"))
    bob = server.register(InMemoryClient("bob", "Bob"))
    cy = server.register(InMemoryClient("cy", "Cy"))
    bot = server.register(EchoBot(trigger="bot"))
    for user in (ada, bob, cy, bot):
        server.set_presence(user.user_id, Presence.ONLINE)

    # --- 1. rooms and broadcast through the mediator ----------------------
    server.create_room("eng")
    for user_id in ("ada", "bob", "cy", "bot"):
        server.join(user_id, "eng")
    assert server.members("eng") == {"ada", "bob", "cy", "bot"}
    first = server.send_to_room("ada", "eng", "standup in five")
    assert first is not None
    assert bob.texts("eng")[-1] == "standup in five"
    assert "standup in five" not in ada.texts("eng"), "the sender is not a recipient of their own"
    print(f"room 'eng' has {len(server.members('eng'))} members; one send reached "
          f"{len(server.receipts(first.id))} of them")

    # --- 2. delivery receipts advance, and never go backwards -------------
    assert server.receipts(first.id)["bob"] is DeliveryState.DELIVERED
    server.mark_read("bob", first.id)
    assert server.receipts(first.id)["bob"] is DeliveryState.READ
    assert server.mark_delivered("bob", first.id) is False, "DELIVERED must not undo READ"
    print(f"receipts for {first.id}: {server.receipt_summary(first.id)} "
          f"(bob read it; a late DELIVERED was ignored)")

    # --- 3. offline users queue, and drain on reconnect -------------------
    server.set_presence("cy", Presence.OFFLINE)
    while_away = server.send_to_room("bob", "eng", "deploy is green")
    assert while_away is not None
    assert server.pending_offline("cy") == 1
    assert server.receipts(while_away.id)["cy"] is DeliveryState.SENT
    assert server.receipts(while_away.id)["ada"] is DeliveryState.DELIVERED
    print(f"cy went offline: message {while_away.id} is 'sent' for cy, 'delivered' for ada")

    flushed = server.set_presence("cy", Presence.ONLINE)
    assert flushed == 1 and cy.texts("eng")[-1] == "deploy is green"
    assert server.receipts(while_away.id)["cy"] is DeliveryState.DELIVERED
    print(f"cy reconnected: {flushed} queued message replayed and acked, nothing lost")

    # --- 4. direct messages are a two-member thread -----------------------
    dm = server.send_direct("ada", "bob", "got a minute?")
    assert dm is not None and dm.kind is MessageKind.DIRECT
    assert dm.thread_id == direct_thread_id("bob", "ada"), "pair id must be order-independent"
    assert bob.texts(dm.thread_id) == ["got a minute?"]
    assert "got a minute?" not in cy.texts(), "a DM must not leak into the room"
    reply = server.send_direct("bob", "ada", "sure")
    assert reply is not None and reply.thread_id == dm.thread_id and reply.seq == dm.seq + 1
    print(f"direct thread {dm.thread_id}: 2 messages, seq {dm.seq} then {reply.seq}, "
          f"invisible to cy")

    # --- 5. a bot is just another colleague of the mediator ---------------
    mention = server.send_to_room("ada", "eng", "@bot how many deploys today?")
    assert mention is not None and mention.mentions == ("bot",)
    assert bot.replies == 1
    assert ada.texts("eng")[-1].startswith("you said:")
    print(f"EchoBot replied through the same mediator: {ada.texts('eng')[-1]!r}")

    # --- 6. the interceptor chain: mask, reject, shadow-drop --------------
    masked = server.send_to_room("bob", "eng", "what the heck happened")
    assert masked is not None and masked.text == "what the **** happened"
    print(f"ProfanityMask rewrote in place: {masked.text!r}")

    try:
        server.send_to_room("bob", "eng", "x" * 200)
        raise AssertionError("MaxLengthPolicy should have rejected")
    except MessageRejectedError as exc:
        print(f"MaxLengthPolicy rejected loudly: {exc}")

    server.register(InMemoryClient("spammer"))
    server.set_presence("spammer", Presence.ONLINE)
    server.join("spammer", "eng")
    before_count = len(cy.inbox)
    dropped = server.send_to_room("spammer", "eng", "buy my course")
    assert dropped is None and len(cy.inbox) == before_count
    print("BlockList shadow-dropped a message: the sender saw no error, the room saw nothing")

    # --- 7. membership is enforced on write and on read -------------------
    server.create_room("secret")
    server.join("ada", "secret")
    try:
        server.send_to_room("bob", "secret", "hello?")
        raise AssertionError("non-members must not post")
    except NotAMemberError as exc:
        print(f"membership enforced on send: {exc}")
    try:
        server.history("bob", "secret")
        raise AssertionError("non-members must not read history")
    except NotAMemberError:
        pass

    server.leave("cy", "eng")
    quiet = server.send_to_room("ada", "eng", "cy has left")
    assert quiet is not None and "cy" not in server.receipts(quiet.id)
    print("after leave(), cy is no longer a recipient and gets no receipt row")

    # --- 8. cursor pagination over a long history -------------------------
    server.create_room("firehose")
    server.join("ada", "firehose")
    server.join("bob", "firehose")
    for n in range(25):
        server.send_to_room("ada", "firehose", f"line {n}")
    page1 = server.history("bob", "firehose", limit=10)
    assert len(page1.messages) == 10 and page1.has_more
    assert page1.messages[0].text == "line 24", page1.messages[0].text
    page2 = server.history("bob", "firehose", limit=10, before=page1.next_cursor)
    page3 = server.history("bob", "firehose", limit=10, before=page2.next_cursor)
    seen = [m.text for p in (page1, page2, page3) for m in p.messages]
    assert len(seen) == len(set(seen)), "pages must not overlap"
    assert not page3.has_more and page3.next_cursor is None
    # 25 posts plus the two join system messages = 27 entries in the thread.
    assert len(seen) == 27, len(seen)
    print(f"pagination: 3 pages of {len(page1.messages)}/{len(page2.messages)}/"
          f"{len(page3.messages)} newest-first, no overlap, exhausted at page 3")

    # A message arriving mid-scroll must not shift the cursor's meaning.
    server.send_to_room("ada", "firehose", "line 25")
    repeat = server.history("bob", "firehose", limit=10, before=page1.next_cursor)
    assert [m.text for m in repeat.messages] == [m.text for m in page2.messages]
    print("a new message during scroll did not shift page 2 — cursors, not offsets")

    # --- 9. concurrent senders: history must be complete and totally ordered
    server.create_room("stress")
    for user_id in ("ada", "bob", "cy"):
        server.join(user_id, "stress")

    def spam(user_id: str) -> None:
        for n in range(100):
            server.send_to_room(user_id, "stress", f"{user_id}-{n}")

    threads = [threading.Thread(target=spam, args=(u,)) for u in ("ada", "bob", "cy")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    stress = server.history("ada", "stress", limit=1000)
    seqs = [m.seq for m in stress.messages]
    assert len(seqs) == 303, len(seqs)  # 300 posts + 3 join system messages
    assert len(set(seqs)) == len(seqs), "sequence numbers must be unique under contention"
    assert seqs == sorted(seqs, reverse=True), "history must stay ordered by seq"
    print(f"3 threads x 100 messages -> {len(seqs)} entries, unique and monotonically ordered")

    print(f"ada has {server.unread('ada')} unread receipts across all threads")
    print("all chat room invariants hold")


if __name__ == "__main__":
    demo()
