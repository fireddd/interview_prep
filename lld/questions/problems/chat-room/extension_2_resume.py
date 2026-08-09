"""Extension 2 (Senior) — Bounded backlog and resume-from-sequence.

The README names the offline queue as the design's one unbounded structure: a user away for a week
accumulates every message addressed to them, in server memory, and the stated fix is "a cap plus a
'load from history since seq' path on reconnect, which `Thread.since` already supports". This is
that fix, built where it actually belongs.

**Where the bound goes, and why not in the server.** A dropped TCP connection is not a presence
change. The server keeps calling `on_message` because as far as it knows the participant is
`ONLINE` — presence lags reality by however long it takes a heartbeat to fail, and every message
sent in that window is handed to a socket nobody is reading. So the memory to bound is the
*client's* inbound buffer, not `ChatServer._offline`, and `Participant` is exactly the seam for it:
`ResumableClient` is a participant with a fixed-size buffer and three link states. The server is
untouched, and `pending_offline("dana")` stays at 0 throughout the demo — the server never learns
there was an outage.

**Two recovery paths, chosen by whether anything was actually lost.** A short blip fits in the
buffer and is flushed from it: no I/O, no history read. A long one overflows, and the overflow is
recorded *per thread* (the evicted message's `thread_id`), so only the threads that actually lost
something pay for a replay. Replay walks `history()` backwards with the cursor until it reaches the
sequence the client had before the link dropped — which is the one thing pagination was designed
for, used for its real purpose rather than for scrollback.

**The hard part is the race, and it is not the buffer.** Between "the link is back" and "the replay
has finished" the server is delivering live messages again. Apply them as they arrive and they land
*before* older replayed messages, so a thread renders out of order; discard them and they are lost,
because the pages being fetched were snapshotted before they existed; accept both and the client
shows a message twice. `ResumableClient` therefore has a third state, `RESUMING`, in which live
callbacks are staged rather than applied, and the merge is: recovered messages first, staged ones
after, everything through one de-duplicating `_ingest` keyed on `Message.id`. De-duplication is by
id and not by sequence on purpose — sequence is monotonic in a thread's *history*, but two
concurrent senders can fan out in the opposite order to the one they were numbered in, so a
"seq <= high water" filter would silently eat a real message. The id is the idempotency key, which
is the same answer as for any at-least-once queue.

Client contract delta: none for the server, one new obligation for the client. Redelivery is now
possible — resume is at-least-once — so a participant must be idempotent in `on_message`, and it
must own a per-thread high-water mark. In exchange, `on_message` may now be dropped on the floor
under memory pressure rather than being buffered forever. Two things the server contract already
says survive intact and are asserted below: membership is enforced on reads, so a room left during
an outage forfeits its backlog; and receipts are per (message, recipient), so everything the client
missed reads `SENT` for the whole outage and advances to `DELIVERED` on resume, with no ack lost.

Cross-thread ordering of the recovered batch is by `sent_at`, which is a single server's clock and
therefore only approximately meaningful. Extension 3 is about what that approximation costs.

    python3 problems/chat-room/extension_2_resume.py
"""
from __future__ import annotations

import threading
from collections import deque
from enum import Enum
from typing import Callable

from solution import (
    ChatError,
    ChatServer,
    DeliveryState,
    FakeClock,
    InMemoryClient,
    MaxLengthPolicy,
    MentionAnnotator,
    Message,
    NotAMemberError,
    Participant,
    Presence,
)


class LinkState(Enum):
    UP = "up"
    DOWN = "down"
    RESUMING = "resuming"  # link restored, replay in flight, live traffic staged


class ResumableClient(Participant):
    """A participant whose transport can drop, with a fixed-size buffer and a replay on recovery.

    Invariant it maintains against the server's history: every message delivered to this user while
    it was a member appears in `inbox` exactly once, and within a thread in ascending `seq` order,
    regardless of where the link failed.
    """

    def __init__(self, user_id: str, *, buffer_limit: int = 8, page_size: int = 5,
                 display_name: str | None = None) -> None:
        super().__init__(user_id, display_name)
        self.inbox: list[Message] = []
        self.dropped = 0                  # messages evicted from the buffer during an outage
        self.replayed = 0                 # messages recovered from history
        self.duplicates_suppressed = 0    # replay/live overlap that would have double-rendered
        self.pages_fetched = 0
        self.on_resume_start: Callable[[], None] | None = None  # test seam; see main()
        self._page_size = page_size
        self._buffer: deque[Message] = deque(maxlen=buffer_limit)
        self._staging: list[Message] = []
        self._gapped: set[str] = set()    # threads that lost a message to buffer eviction
        self._threads: set[str] = set()
        self._high: dict[str, int] = {}   # thread -> highest seq applied while healthy
        self._seen: set[str] = set()
        self._state = LinkState.UP
        self._lock = threading.RLock()

    # -- the Participant side ------------------------------------------------

    def on_message(self, message: Message) -> None:
        with self._lock:
            self._threads.add(message.thread_id)
            if self._state is LinkState.UP:
                acks = self._ingest([message])
            elif self._state is LinkState.RESUMING:
                self._staging.append(message)  # staged, not applied: the replay is older
                acks = []
            else:
                if len(self._buffer) == self._buffer.maxlen:
                    self._gapped.add(self._buffer[0].thread_id)  # about to be evicted
                    self.dropped += 1
                self._buffer.append(message)
                acks = []
        self._flush_acks(acks)

    def texts(self, thread_id: str | None = None) -> list[str]:
        with self._lock:
            return [m.text for m in self.inbox if thread_id is None or m.thread_id == thread_id]

    # -- link lifecycle ------------------------------------------------------

    def link_down(self) -> None:
        with self._lock:
            if self._state is not LinkState.UP:
                raise ChatError(f"cannot drop a link that is {self._state.value}")
            self._state = LinkState.DOWN

    def resume(self) -> int:
        """Recover, then reopen to live traffic. Returns how many messages were applied."""
        with self._lock:
            if self._state is not LinkState.DOWN:
                raise ChatError(f"cannot resume a link that is {self._state.value}")
            self._state = LinkState.RESUMING
            buffered = list(self._buffer)
            self._buffer.clear()
            gapped, self._gapped = set(self._gapped), set()
            threads = sorted(self._threads)
            floors = dict(self._high)

        if self.on_resume_start is not None:
            self.on_resume_start()  # a live message lands mid-resume, deterministically

        recovered: list[Message] = []
        for thread_id in threads:
            if thread_id in gapped:  # only threads that actually lost something pay for a replay
                recovered.extend(self._replay(thread_id, floors.get(thread_id, 0)))
        self.replayed += len(recovered)

        merged = [m for m in buffered if m.thread_id not in gapped] + recovered
        merged.sort(key=lambda m: (m.sent_at, m.thread_id, m.seq))
        with self._lock:
            acks = self._ingest(merged)          # older
            acks += self._ingest(self._staging)  # then whatever arrived during the replay
            self._staging = []
            self._state = LinkState.UP
        self._flush_acks(acks)
        return len(acks)

    # -- internals -----------------------------------------------------------

    def _replay(self, thread_id: str, floor: int) -> list[Message]:
        """Walk history backwards with the cursor until it reaches `floor`. Oldest-first out."""
        assert self.server is not None
        collected: list[Message] = []
        cursor: int | None = None
        while True:
            try:
                page = self.server.history(self.user_id, thread_id, limit=self._page_size,
                                           before=cursor)
            except NotAMemberError:
                with self._lock:  # left the room mid-outage: its backlog is not ours any more
                    self._threads.discard(thread_id)
                return []
            self.pages_fetched += 1
            for message in page.messages:  # newest-first
                if message.seq <= floor:
                    return list(reversed(collected))
                collected.append(message)
            if not page.has_more or page.next_cursor is None:
                return list(reversed(collected))
            cursor = page.next_cursor

    def _ingest(self, messages: list[Message]) -> list[str]:
        """Apply, de-duplicating by message id. Caller holds the lock. Returns ids to ack."""
        acks: list[str] = []
        for message in messages:
            self._threads.add(message.thread_id)
            self._high[message.thread_id] = max(self._high.get(message.thread_id, 0), message.seq)
            if message.sender_id == self.user_id:
                continue  # the server never delivers your own message; history hands it back
            if message.id in self._seen:
                self.duplicates_suppressed += 1
                continue
            self._seen.add(message.id)
            self.inbox.append(message)
            acks.append(message.id)
        return acks

    def _flush_acks(self, acks: list[str]) -> None:
        if self.server is None:
            return
        for message_id in acks:  # outside our lock: mark_delivered takes the server's
            self.server.mark_delivered(self.user_id, message_id)


def main() -> None:
    clock = FakeClock()
    server = ChatServer(clock, interceptors=[MaxLengthPolicy(200), MentionAnnotator()])

    dana = ResumableClient("dana", buffer_limit=8, page_size=5)
    server.register(dana)
    ada = server.register(InMemoryClient("ada"))
    bob = server.register(InMemoryClient("bob"))
    for user_id in ("dana", "ada", "bob"):
        server.set_presence(user_id, Presence.ONLINE)

    server.create_room("eng")
    server.create_room("random")
    for room in ("eng", "random"):
        for user_id in ("dana", "ada", "bob"):
            server.join(user_id, room)

    # --- 1. healthy link ---------------------------------------------------
    hello = server.send_to_room("ada", "eng", "deploy starting")
    assert hello is not None
    assert dana.texts("eng")[-1] == "deploy starting"
    assert server.receipts(hello.id)["dana"] is DeliveryState.DELIVERED
    eng_first = next(m.seq for m in dana.inbox if m.thread_id == "eng")
    print(f"link up: {hello.id} delivered and acked, dana's eng high-water starts at {eng_first}")

    # --- 2. a blip that fits in the buffer: no replay at all ---------------
    dana.link_down()
    held = len(dana.inbox)
    blip = [server.send_to_room("ada", "eng", f"step {n}") for n in range(3)]
    assert all(m is not None for m in blip)
    assert server.pending_offline("dana") == 0, "presence never changed; the server queued nothing"
    assert len(dana.inbox) == held, "buffered, not applied"
    assert dana.texts("eng")[-1] == "deploy starting"
    assert server.receipts(blip[-1].id)["dana"] is DeliveryState.SENT
    applied = dana.resume()
    assert applied == 3 and dana.pages_fetched == 0, (applied, dana.pages_fetched)
    assert dana.texts("eng")[-3:] == ["step 0", "step 1", "step 2"]
    assert server.receipts(blip[-1].id)["dana"] is DeliveryState.DELIVERED
    print(f"3s outage inside an 8-message buffer: {applied} flushed, 0 history pages read, "
          f"receipts SENT -> DELIVERED")

    # dana speaks, so the replay below has to skip her own message coming back out of history.
    mine = server.send_to_room("dana", "eng", "on it")
    assert mine is not None

    # --- 3. an outage that overflows: replay only the thread that lost ------
    dana.link_down()
    for n in range(12):
        server.send_to_room("ada", "eng", f"eng-{n}")
    for n in range(8):
        server.send_to_room("bob", "random", f"random-{n}")
    assert dana.dropped == 12, dana.dropped
    assert server.pending_offline("dana") == 0
    applied = dana.resume()
    # eng was gapped, so eng was replayed: 12 from ada, plus dana's own "on it", which sits above
    # the high-water mark and comes back out of history like anything else.
    assert dana.replayed == 13, dana.replayed
    assert dana.pages_fetched >= 3, dana.pages_fetched  # 13 messages, 5 per page
    assert applied == 20, applied                       # 12 replayed + 8 from the buffer
    assert dana.texts("eng")[-12:] == [f"eng-{n}" for n in range(12)]
    assert dana.texts("random")[-8:] == [f"random-{n}" for n in range(8)]
    assert "on it" not in dana.texts("eng"), "history hands back your own message; never render it"
    print(f"20 messages lost to an 8-slot buffer: 'eng' replayed {dana.replayed} over "
          f"{dana.pages_fetched} cursor pages, 'random' flushed from the buffer — {applied} applied")

    # --- 4. the race: a live message lands while the replay is in flight ----
    dana.link_down()
    for n in range(10):
        server.send_to_room("ada", "eng", f"burst-{n}")

    racer: list[Message] = []

    def send_during_resume() -> None:
        """Fires after RESUMING is entered, before the first page is fetched.

        The message is therefore already in history when the replay reads it, *and* is delivered
        live to the staging area. Exactly the overlap that double-renders without an id check.
        """
        message = server.send_to_room("bob", "eng", "landed mid-resume")
        assert message is not None
        racer.append(message)

    dana.on_resume_start = send_during_resume
    before_dupes = dana.duplicates_suppressed
    applied = dana.resume()
    dana.on_resume_start = None

    assert len(racer) == 1
    assert dana.duplicates_suppressed == before_dupes + 1, dana.duplicates_suppressed
    assert [m.id for m in dana.inbox].count(racer[0].id) == 1, "exactly once, not twice"
    assert dana.texts("eng")[-1] == "landed mid-resume", "and last, not spliced in ahead of burst-9"
    assert applied == 11, applied
    print(f"mid-resume message {racer[0].id} arrived twice (replayed + live) and rendered once, "
          f"after burst-9 — de-duplicated by id, ordered by the staging step")

    # --- 5. leaving a room during an outage forfeits its backlog -----------
    dana.link_down()
    for n in range(10):
        server.send_to_room("bob", "random", f"orphan-{n}")
    server.leave("dana", "random")
    pages_before = dana.pages_fetched
    dana.resume()
    assert "orphan-0" not in dana.texts("random"), "membership is enforced on reads, so no replay"
    assert dana.texts("random")[-1] == "random-7"
    assert dana.pages_fetched == pages_before, "history() refused before a single page was read"
    print("dana left 'random' mid-outage: replay hit NotAMemberError and stopped — leaving a room "
          "ends access to its past, backlog included")

    # --- 6. the invariant, checked against the server's own history --------
    history = server.history("dana", "eng", limit=1000).messages
    expected = [m.id for m in reversed(history)
                if m.seq >= eng_first and m.sender_id != "dana"]
    got = [m.id for m in dana.inbox if m.thread_id == "eng"]
    assert got == expected, (len(got), len(expected))
    assert len(set(got)) == len(got)
    seqs = [m.seq for m in dana.inbox if m.thread_id == "eng"]
    assert seqs == sorted(seqs), "per-thread order survives every failure mode above"
    unacked = [m.id for m in dana.inbox
               if server.receipts(m.id).get("dana") is not DeliveryState.DELIVERED]
    assert unacked == [], unacked
    print(f"{len(got)} messages in 'eng' match the server's history exactly — no gap, no duplicate, "
          f"ascending seq, every one acked, after 4 outages and {dana.dropped} buffer evictions")

    assert len(ada.inbox) > 0 and len(bob.inbox) > 0  # the other clients were never involved
    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
