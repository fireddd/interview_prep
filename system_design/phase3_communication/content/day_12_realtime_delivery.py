"""
=============================================================================
Day 12 — Real-Time Delivery (polling, SSE, WebSocket, push/pull, fan-out)
=============================================================================

Probed at: Slack, WhatsApp/Meta, Uber, Discord, Google (Chat/Docs), Stripe.

"Design a chat / live feed / notifications system" turns on ONE question: how
does the server get a message to a client that isn't actively requesting it?
The interviewer wants you to compare the transport options, reason about push
vs pull, and preserve ORDERING while you FAN OUT to many subscribers. Below is
the theory plus an IN-PROCESS SIMULATION of a pub/sub hub that fans a topic out
to subscribers with a per-topic ordering guarantee and per-subscriber cursors.
No real sockets — plain objects model the delivery contract deterministically.

-----------------------------------------------------------------------------
THE TRANSPORT LADDER (client <-> server, real-time)
-----------------------------------------------------------------------------
SHORT POLL : client asks "anything new?" every N seconds. Simple, works
             everywhere, but high latency (up to N) and wasteful (mostly empty
             responses). Latency vs load is a direct tradeoff in N.

LONG POLL  : client sends a request; server HOLDS it open until data arrives (or
             a timeout), then responds; client immediately re-requests. Near-
             real-time over plain HTTP, but one in-flight request per client and
             a reconnect per message => connection churn at scale.

SSE (Server-Sent Events): one long-lived HTTP response the server STREAMS events
             down. Unidirectional (server->client only), text, auto-reconnect
             with Last-Event-ID (built-in resume). Great for feeds/notifications
             where the client mostly listens. Rides normal HTTP/proxies/CDNs.

WEBSOCKET  : a single TCP connection UPGRADED to full-duplex. Both sides push
             frames anytime, low overhead per message. Best for bidirectional,
             low-latency (chat, multiplayer, live trading UIs). Costs: stateful
             connections to manage/scale, not plain-HTTP-cacheable, needs its own
             load-balancing/sticky routing and heartbeat/ping to detect death.

    poll:      client --?--> server   (repeat; latency ~ interval)
    long poll: client --?...hold...--> server (respond on data; reconnect)
    SSE:       client <====stream===== server  (one-way, resumable)
    WebSocket: client <===========> server     (full-duplex frames)

-----------------------------------------------------------------------------
PUSH vs PULL
-----------------------------------------------------------------------------
PULL (fan-out-on-READ): store the message once; each reader materializes their
     view when they ask. Cheap writes, expensive reads. Good when readers are
     few or read rarely (e.g. a celebrity's followers timeline computed on read).
PUSH (fan-out-on-WRITE): on write, copy the message into every subscriber's
     inbox/feed. Expensive writes, cheap reads. Good for real-time delivery to
     online users. The "celebrity problem": a user with 100M followers makes one
     write a 100M-write storm => hybrid (push for most, pull for hot fan-outs).

-----------------------------------------------------------------------------
ORDERING, PRESENCE, FAN-OUT
-----------------------------------------------------------------------------
ORDERING: within a single channel/room, deliver in a total order. Enforce it
     with a monotonic per-topic SEQUENCE number the server stamps on publish;
     clients apply in seq order and can detect gaps (request a resend). Across
     topics there's no global order (same lesson as Kafka partitions).
PRESENCE: who's online. Typically a heartbeat + TTL: a client pings; if no ping
     within the TTL it's considered offline. Presence is soft state, best-effort.
FAN-OUT: delivering one published message to the N current subscribers of a
     topic. The hub keeps a subscriber registry per topic and each subscriber a
     CURSOR (last delivered seq) so a reconnecting client resumes from where it
     left off (SSE Last-Event-ID / WebSocket resume tokens are this idea).
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# =============================================================================
# PUB/SUB HUB with ordering + per-subscriber cursors — importable model
# =============================================================================

@dataclass
class Message:
    seq: int          # monotonic per-topic sequence => total order in a topic
    payload: Any


class Subscriber:
    """A connected client. Holds a delivery sink (its 'socket') and a cursor:
    the last seq it has acknowledged. Reconnect resumes from `cursor`."""

    def __init__(self, name: str):
        self.name = name
        self.inbox: list[Message] = []   # what actually got pushed to it
        self.cursor: int = -1            # last delivered seq (-1 = nothing yet)
        self.online: bool = True

    def deliver(self, msg: Message) -> None:
        # Ordering guard: never deliver out of order or a duplicate.
        assert msg.seq == self.cursor + 1, (
            f"{self.name}: out-of-order/gap: got seq {msg.seq}, cursor {self.cursor}")
        self.inbox.append(msg)
        self.cursor = msg.seq

    def seen(self) -> list[Any]:
        return [m.payload for m in self.inbox]


class PubSubHub:
    """A fan-out hub. Each topic is an ordered, retained log with a monotonic
    sequence; the hub tracks subscribers per topic. Delivery preserves per-topic
    order and each subscriber resumes from its own cursor (offline-safe)."""

    def __init__(self) -> None:
        self._log: dict[str, list[Message]] = {}
        self._subs: dict[str, list[Subscriber]] = {}

    def subscribe(self, topic: str, sub: Subscriber) -> None:
        self._log.setdefault(topic, [])
        self._subs.setdefault(topic, [])
        if sub not in self._subs[topic]:
            self._subs[topic].append(sub)

    def publish(self, topic: str, payload: Any) -> int:
        """Append with the next per-topic seq, then PUSH (fan-out-on-write) to
        every ONLINE subscriber. Offline subscribers catch up on reconnect.
        Returns the assigned seq."""
        log = self._log.setdefault(topic, [])
        seq = len(log)
        msg = Message(seq, payload)
        log.append(msg)
        for sub in self._subs.get(topic, []):
            if sub.online:
                self._push_pending(topic, sub)   # deliver from cursor forward
        return seq

    def _push_pending(self, topic: str, sub: Subscriber) -> None:
        """Deliver every message after the subscriber's cursor, in order."""
        for msg in self._log[topic][sub.cursor + 1:]:
            sub.deliver(msg)

    def reconnect(self, topic: str, sub: Subscriber) -> int:
        """Bring a subscriber back online and replay everything it missed from
        its cursor (the SSE Last-Event-ID / resume-token pattern). Returns the
        number of messages backfilled."""
        before = sub.cursor
        sub.online = True
        self._push_pending(topic, sub)
        return sub.cursor - before

    def fanout_size(self, topic: str) -> int:
        return len(self._subs.get(topic, []))


# =============================================================================
# PRESENCE via heartbeat + TTL (injected clock, no wall-clock)
# =============================================================================

class PresenceTracker:
    """Soft-state online tracking. A client heartbeats at time T; it is 'online'
    only if its last heartbeat is within `ttl` of `now`. Time is INJECTED so
    tests are deterministic (no real sleep)."""

    def __init__(self, ttl: float = 30.0):
        self.ttl = ttl
        self._last_seen: dict[str, float] = {}

    def heartbeat(self, user: str, now: float) -> None:
        self._last_seen[user] = now

    def is_online(self, user: str, now: float) -> bool:
        last = self._last_seen.get(user)
        return last is not None and (now - last) <= self.ttl

    def online_users(self, now: float) -> set[str]:
        return {u for u in self._last_seen if self.is_online(u, now)}


# =============================================================================
# TRANSPORT-CHOICE HELPER (importable) — the recommendation table
# =============================================================================

def recommend_transport(*, bidirectional: bool, low_latency: bool,
                        plain_http_only: bool) -> str:
    """Tiny decision helper mirroring the transport ladder above."""
    if bidirectional and low_latency and not plain_http_only:
        return "websocket"
    if low_latency and plain_http_only:
        return "long_poll"      # near-real-time but stuck on vanilla HTTP
    if not bidirectional and low_latency:
        return "sse"            # server->client streaming, resumable
    return "short_poll"


# =============================================================================
# DEMOS
# =============================================================================

def demo_ordered_fanout() -> None:
    print("== fan-out preserves per-topic order to all subscribers ==")
    hub = PubSubHub()
    alice, bob = Subscriber("alice"), Subscriber("bob")
    hub.subscribe("room:1", alice)
    hub.subscribe("room:1", bob)
    for text in ["hello", "how are you", "bye"]:
        hub.publish("room:1", text)
    assert alice.seen() == ["hello", "how are you", "bye"]
    assert bob.seen() == alice.seen()            # same order to everyone
    assert hub.fanout_size("room:1") == 2
    print(f"[ok] both subscribers saw {alice.seen()} in order")


def demo_offline_resume() -> None:
    print("== offline subscriber resumes from its cursor on reconnect ==")
    hub = PubSubHub()
    carol = Subscriber("carol")
    hub.subscribe("feed", carol)
    hub.publish("feed", "m0")                     # delivered live
    assert carol.seen() == ["m0"]
    carol.online = False                          # carol drops off
    hub.publish("feed", "m1")                     # missed while offline
    hub.publish("feed", "m2")                     # missed while offline
    assert carol.seen() == ["m0"]                 # nothing pushed while offline
    backfilled = hub.reconnect("feed", carol)     # resume from cursor
    assert backfilled == 2
    assert carol.seen() == ["m0", "m1", "m2"]     # caught up, still in order
    print(f"[ok] backfilled {backfilled} missed msgs, order intact")


def demo_late_subscriber_gets_full_history() -> None:
    print("== a subscriber that joins late replays from seq 0 ==")
    hub = PubSubHub()
    hub.publish("news", "a")                      # published before anyone joins
    hub.publish("news", "b")
    dave = Subscriber("dave")
    hub.subscribe("news", dave)                   # joins after the fact
    # No new publish yet, so push happens on reconnect-style backfill:
    hub.reconnect("news", dave)
    assert dave.seen() == ["a", "b"]              # got the retained history
    print(f"[ok] late joiner replayed {dave.seen()} from the log")


def demo_presence_ttl() -> None:
    print("== presence via heartbeat + TTL (injected clock) ==")
    presence = PresenceTracker(ttl=30.0)
    presence.heartbeat("erin", now=100.0)
    assert presence.is_online("erin", now=120.0)  # 20s < 30s ttl
    assert not presence.is_online("erin", now=131.0)  # 31s > ttl => offline
    presence.heartbeat("erin", now=131.0)         # fresh ping
    assert presence.is_online("erin", now=140.0)
    assert presence.online_users(now=140.0) == {"erin"}
    print("[ok] online within TTL, offline past it, re-heartbeat revives")


def demo_transport_recommendation() -> None:
    print("== transport decision helper ==")
    assert recommend_transport(bidirectional=True, low_latency=True,
                               plain_http_only=False) == "websocket"
    assert recommend_transport(bidirectional=False, low_latency=True,
                               plain_http_only=False) == "sse"
    assert recommend_transport(bidirectional=False, low_latency=True,
                               plain_http_only=True) == "long_poll"
    assert recommend_transport(bidirectional=False, low_latency=False,
                               plain_http_only=True) == "short_poll"
    print("[ok] websocket / sse / long_poll / short_poll chosen correctly")


def demo_ordering_gap_detected() -> None:
    print("== out-of-order delivery is caught by the seq guard ==")
    sub = Subscriber("frank")
    sub.deliver(Message(0, "a"))                  # ok: seq == cursor+1
    try:
        sub.deliver(Message(2, "c"))              # gap: skipped seq 1
        assert False, "should have raised"
    except AssertionError as e:
        assert "out-of-order" in str(e)
    print("[ok] gap (seq 2 after 0) rejected -> client would request resend")


def main() -> None:
    demo_ordered_fanout()
    demo_offline_resume()
    demo_late_subscriber_gets_full_history()
    demo_presence_ttl()
    demo_transport_recommendation()
    demo_ordering_gap_detected()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The transport ladder trades latency for complexity: short poll (simple,
#   laggy) -> long poll (near-real-time over HTTP, churny) -> SSE (one-way
#   resumable stream) -> WebSocket (full-duplex, stateful, needs its own LB).
# - Push (fan-out-on-write) = cheap reads/expensive writes, best for real-time to
#   online users; pull (fan-out-on-read) = cheap writes/expensive reads. The
#   celebrity problem forces a HYBRID for huge fan-outs.
# - Ordering is per-topic via a monotonic server-stamped SEQUENCE; clients apply
#   in seq order and detect gaps. No global order across topics (same as Kafka
#   partitions). The demo's deliver() guard proves the invariant.
# - Per-subscriber CURSORS make delivery offline-safe: a reconnecting client
#   resumes from its last seq (SSE Last-Event-ID / WebSocket resume token). A
#   late joiner replays retained history from seq 0.
# - Presence is soft state: heartbeat + TTL. "Online" = pinged within the TTL;
#   inject the clock so it's testable without sleeping.
# - Fan-out delivery = a per-topic subscriber registry + each subscriber's
#   cursor; that single structure gives ordering, resume, and history replay.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RFC 6455 — The WebSocket Protocol: the HTTP Upgrade handshake and the
#   full-duplex framing that backs bidirectional transport —
#   https://www.rfc-editor.org/rfc/rfc6455
# - WHATWG HTML — Server-Sent Events / EventSource: the streaming format,
#   auto-reconnect, and Last-Event-ID resume that Day 12's cursor mirrors —
#   https://html.spec.whatwg.org/multipage/server-sent-events.html
# - Slack Engineering — "Real-time Messaging": persistent WebSockets,
#   channel/gateway servers, and consistent-hash fan-out at scale —
#   https://slack.engineering/real-time-messaging/
# =============================================================================
