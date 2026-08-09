"""Extension 3 (Staff) — One merged timeline across every thread.

The product ask is ordinary: a single scrolling feed of everything that happened to you — rooms,
DMs, system notices — the way a phone's notification list or Slack's unread view reads. The design
work is not the merge. It is admitting what the merge is allowed to promise.

**The tension.** `solution.py` is explicit that a total order exists *per thread* and nowhere else:
"seq is per thread ... any cross-thread ordering has to come from timestamps and be treated as
approximate", and cursor pagination is built on that per-thread counter precisely because
timestamps are not unique under concurrency. A merged timeline needs a cross-thread order, so it
has to key on `sent_at` — a field the contract stamps but never promises is comparable across
threads. Worse, `sent_at` order is not *arrival* order: fan-out is one thread of control per send,
a client's channel for one room can fall behind while another keeps up, and the offline flush
replays a week of messages with week-old timestamps. So the client is handed two requirements that
cannot both hold:

1. **Chronological** — the merged list is sorted by time.
2. **Append-only** — nothing is ever inserted above what the reader has already seen. A feed that
   splices a row in above the thumb is the bug users describe as "it jumped".

Sorting on every render satisfies (1) and breaks (2). Appending in arrival order satisfies (2) and
breaks (1). Waiting until every thread has been heard from satisfies both and never terminates: a
silent room emits nothing to wait for, so the feed would stall behind whichever channel is slowest.

**The resolution: bounded lateness, stated as a number.** The timeline carries a `grace` window and
a watermark. A message sits in staging until it is older than `grace`, then it is *sealed* into the
list in `(sent_at, thread_id, seq)` order and its index never changes again. `grace` seconds of
out-of-order arrival are therefore repaired silently — that is what the window buys. Anything that
arrives after its slot was sealed cannot be inserted, so it is appended at the tail and flagged
`late`, never silently misordered and never dropped. The approximation is observable rather than
hidden: `late_count`, a per-row flag, and `lag()` per message.

**What the reader loses, and what they get instead.** Holding every message for `grace` before
showing it would be a chat app that feels two seconds slow, so `rows()` also returns the unsealed
tail, marked `provisional`. Provisional rows may reorder between two renders; sealed rows may not.
Reordering is thereby confined to the last `grace` seconds of the feed, which a user reads as "the
message just landed" rather than as the feed moving under them. Note also that the merge delays
*rendering* only — `on_message` still forwards to the wrapped client immediately, so the delivery
receipt goes `DELIVERED` while the row is still provisional. Transport-level delivery and
render-level ordering are different clocks, and conflating them is how a message ends up acked and
invisible.

**The new guarantee, in full.** Per-thread order is exact and unconditional: within a thread, the
on-time rows ascend in `seq` and so do the late rows. Cross-thread order is exact for any pair whose
arrival lag is at most `grace`, and approximate beyond it, with every approximation flagged. Nothing
is dropped or duplicated. Sealed indices are stable.

**Where it stops working.** All of this rests on `sent_at` coming from one process's clock, so it is
a real total order that arrival merely scrambles. Shard the mediator by thread id (follow-up 1) and
two servers' clocks disagree by more than `grace` for reasons no window can fix; the honest answers
there are a hybrid logical clock stamped at `_publish`, or widening `grace` past the skew bound and
paying for it in latency. Either way the interface below does not change — which is the point of
putting the merge in a `Participant` rather than in `ChatServer`.

Client contract delta: none for `ChatServer`, which is untouched; `MergedTimeline` is a
`Participant` decorator wrapping another `Participant`. What is new is a promise the server never
made — a cross-thread order — offered with an explicit bound and an explicit error signal, rather
than by pretending `sent_at` is authoritative.

    python3 problems/chat-room/extension_3_merged_timeline.py
"""
from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Iterable

from solution import (
    ChatServer,
    DeliveryState,
    FakeClock,
    InMemoryClient,
    MentionAnnotator,
    Message,
    Participant,
    Presence,
    ProfanityMask,
    direct_thread_id,
)


def _order(message: Message) -> tuple[float, str, int]:
    """Total order for the merge. `thread_id` and `seq` are tie-breakers, so two messages with
    identical timestamps sort deterministically rather than by whichever arrived first."""
    return (message.sent_at, message.thread_id, message.seq)


@dataclass(frozen=True, slots=True)
class Row:
    """One rendered line. `late` and `provisional` are the honesty of the merge, made visible."""

    message: Message
    late: bool
    provisional: bool


class MergedTimeline(Participant):
    """Decorator over a Participant that maintains one cross-thread feed with bounded lateness."""

    def __init__(self, inner: Participant, clock: Callable[[], float], *, grace: float) -> None:
        super().__init__(inner.user_id, inner.display_name)
        self._inner = inner
        self._clock = clock
        self._grace = grace
        self._sealed: list[Row] = []
        self._staging: list[Message] = []
        self._watermark = float("-inf")  # every message older than this has a frozen slot
        self._lag: dict[str, float] = {}
        self.late_count = 0
        self._lock = threading.RLock()

    def attach(self, server: ChatServer) -> None:
        super().attach(server)
        self._inner.attach(server)  # the wrapped client still acks for itself

    def on_message(self, message: Message) -> None:
        with self._lock:
            self._lag[message.id] = self._clock() - message.sent_at
            self._staging.append(message)
        self._inner.on_message(message)  # delivery is not delayed by the merge, only rendering

    # -- rendering -----------------------------------------------------------

    def rows(self) -> tuple[Row, ...]:
        """The feed as a UI would draw it: sealed prefix plus a provisional tail."""
        with self._lock:
            self._seal(self._clock())
            tail = tuple(Row(m, m.sent_at < self._watermark, True)
                         for m in sorted(self._staging, key=_order))
            return tuple(self._sealed) + tail

    def stable_rows(self) -> tuple[Row, ...]:
        """Only the part that can never move again."""
        with self._lock:
            self._seal(self._clock())
            return tuple(self._sealed)

    def lag(self, message_id: str) -> float:
        """How long after it was sent this message reached us. The thing `grace` is budgeted for."""
        with self._lock:
            return self._lag[message_id]

    def _seal(self, now: float) -> None:
        cutoff = now - self._grace
        ready = [m for m in self._staging if m.sent_at <= cutoff]
        if not ready:
            return
        self._staging = [m for m in self._staging if m.sent_at > cutoff]
        on_time = sorted((m for m in ready if m.sent_at >= self._watermark), key=_order)
        late = sorted((m for m in ready if m.sent_at < self._watermark), key=_order)
        # on-time messages all post-date the sealed prefix, so appending them in order keeps the
        # whole prefix chronological. Late ones cannot: their slot is gone. They go to the tail,
        # sorted among themselves so per-thread order survives inside the late batch.
        self._sealed.extend(Row(m, False, False) for m in on_time)
        self._sealed.extend(Row(m, True, False) for m in late)
        self.late_count += len(late)
        self._watermark = max(self._watermark, cutoff)


class SlowLink(Participant):
    """A Participant decorator that can stall one thread's deliveries — the slow member.

    Deliberately per-thread rather than per-client: a client that is slow for *everything* just
    arrives late uniformly and needs no merge. The interesting case, and the one that breaks
    chronological rendering, is one channel falling behind while its neighbours keep up.
    """

    def __init__(self, inner: Participant) -> None:
        super().__init__(inner.user_id, inner.display_name)
        self._inner = inner
        self._held: dict[str, list[Message]] = defaultdict(list)
        self._holding: set[str] = set()
        self._lock = threading.RLock()

    def attach(self, server: ChatServer) -> None:
        super().attach(server)
        self._inner.attach(server)

    def hold(self, thread_id: str) -> None:
        with self._lock:
            self._holding.add(thread_id)

    def release(self, thread_id: str) -> int:
        with self._lock:
            self._holding.discard(thread_id)
            backlog = self._held.pop(thread_id, [])
        for message in backlog:
            self._inner.on_message(message)
        return len(backlog)

    def on_message(self, message: Message) -> None:
        with self._lock:
            if message.thread_id in self._holding:
                self._held[message.thread_id].append(message)
                return
        self._inner.on_message(message)


def _ids(rows: Iterable[Row]) -> list[str]:
    return [row.message.id for row in rows]


def main() -> None:
    clock = FakeClock()
    grace = 2.0
    server = ChatServer(clock, interceptors=[ProfanityMask({"heck"}), MentionAnnotator()])

    inner = InMemoryClient("dana")
    timeline = MergedTimeline(inner, clock, grace=grace)
    link = SlowLink(timeline)
    server.register(link)
    server.register(InMemoryClient("ada"))
    server.register(InMemoryClient("bob"))
    for user_id in ("dana", "ada", "bob"):
        server.set_presence(user_id, Presence.ONLINE)

    server.create_room("eng")
    server.create_room("random")
    for room in ("eng", "random"):
        for user_id in ("dana", "ada", "bob"):
            server.join(user_id, room)

    clock.now += 10.0
    baseline = timeline.stable_rows()  # the join notices, sealed and out of the way
    assert len(baseline) == 6, len(baseline)

    # --- 1. three threads, one chronological feed ---------------------------
    clock.now += 1.0
    m1 = server.send_to_room("ada", "eng", "deploy started")
    clock.now += 1.0
    m2 = server.send_to_room("bob", "random", "lunch?")
    clock.now += 1.0
    m3 = server.send_direct("ada", "dana", "got a minute?")
    assert m1 and m2 and m3
    clock.now += 5.0

    rows = timeline.stable_rows()
    fresh = rows[len(baseline):]
    assert _ids(fresh) == [m1.id, m2.id, m3.id]
    assert not any(row.late for row in fresh)
    assert {row.message.thread_id for row in fresh} == {
        "eng", "random", direct_thread_id("ada", "dana")}
    print(f"3 threads merged into 1 feed: {' | '.join(r.message.text for r in fresh)}")

    # --- 2. lateness inside the window is repaired silently -----------------
    snapshot = timeline.stable_rows()
    link.hold("eng")                      # dana's 'eng' channel stalls
    clock.now += 1.0
    m4 = server.send_to_room("ada", "eng", "canary at 5%")
    clock.now += 0.2
    m5 = server.send_to_room("bob", "random", "back at my desk")
    assert m4 and m5
    assert _ids(timeline.rows())[-1] == m5.id, "m5 arrived first, so it is the tail for now"
    assert link.release("eng") == 1        # m4 finally lands, 0.2s after it was sent
    clock.now += 5.0

    fresh = timeline.stable_rows()[len(snapshot):]
    assert _ids(fresh) == [m4.id, m5.id], "the window put the earlier message back in front"
    assert not any(row.late for row in fresh)
    assert timeline.lag(m4.id) <= grace, timeline.lag(m4.id)
    print(f"m5 arrived before m4 but was sent after it; lag {timeline.lag(m4.id):.1f}s < grace "
          f"{grace}s, so the merge reordered them before either was sealed")

    # --- 3. lateness beyond the window is flagged, never spliced in ---------
    snapshot = timeline.stable_rows()
    link.hold("eng")
    clock.now += 1.0
    m6 = server.send_to_room("ada", "eng", "rolling back")
    clock.now += 0.5
    m7 = server.send_to_room("bob", "random", "who is on call?")
    assert m6 and m7
    clock.now += 3.0
    _ = timeline.rows()                   # the UI draws a frame: m7 seals, the watermark passes m6
    assert link.release("eng") == 1       # m6 arrives 3.5s after it was sent
    clock.now += 3.0

    rows = timeline.stable_rows()
    assert rows[:len(snapshot)] == snapshot, "a sealed row must never move"
    fresh = rows[len(snapshot):]
    assert _ids(fresh) == [m7.id, m6.id], "out of time order, because m6's slot was already gone"
    assert [row.late for row in fresh] == [False, True]
    assert timeline.late_count == 1
    assert timeline.lag(m6.id) > grace, timeline.lag(m6.id)
    print(f"m6 arrived {timeline.lag(m6.id):.1f}s late, past the {grace}s window: appended at the "
          f"tail flagged late rather than inserted above m7 — {len(snapshot)} sealed rows unmoved")

    # --- 4. the tail the reader is allowed to see move ----------------------
    clock.now += 1.0
    m8 = server.send_to_room("ada", "eng", "still here")
    assert m8 is not None
    live = timeline.rows()
    assert live[-1].message.id == m8.id and live[-1].provisional
    assert m8.id not in set(_ids(timeline.stable_rows())), "not sealed until it is grace-old"
    assert server.receipts(m8.id)["dana"] is DeliveryState.DELIVERED, (
        "delivery is not gated on rendering: the ack already went out")
    clock.now += 3.0
    sealed_tail = timeline.stable_rows()[-1]
    assert sealed_tail.message.id == m8.id
    assert not sealed_tail.provisional and not sealed_tail.late
    print(f"{m8.id} was provisional and already DELIVERED, then sealed {grace}s later — "
          f"reordering is confined to the last {grace}s of the feed")

    # --- 5. the invariants the new guarantee actually promises --------------
    rows = timeline.rows()
    ids = _ids(rows)
    assert len(ids) == len(set(ids)), "no duplicates"
    assert set(ids) == {m.id for m in inner.inbox}, "nothing dropped, nothing invented"
    for thread_id in {row.message.thread_id for row in rows}:
        in_thread = [row for row in rows if row.message.thread_id == thread_id]
        on_time = [row.message.seq for row in in_thread if not row.late]
        late = [row.message.seq for row in in_thread if row.late]
        assert on_time == sorted(on_time), (thread_id, on_time)
        assert late == sorted(late), (thread_id, late)
    assert all(timeline.lag(row.message.id) > grace for row in rows if row.late), (
        "a row may only be flagged late if it really did arrive outside the window")
    chronological = [row.message.sent_at for row in timeline.stable_rows() if not row.late]
    assert chronological == sorted(chronological)
    print(f"{len(rows)} rows across {len({r.message.thread_id for r in rows})} threads: per-thread "
          f"order exact, cross-thread chronological except {timeline.late_count} flagged row, "
          f"sealed prefix append-only")

    for row in rows[-4:]:
        mark = " (late)" if row.late else (" (provisional)" if row.provisional else "")
        print(f"  {row.message.sent_at:7.3f}  {row.message.thread_id:<16} "
              f"{row.message.text}{mark}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
