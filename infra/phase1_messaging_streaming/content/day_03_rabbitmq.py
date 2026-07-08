"""
=============================================================================
Day 03 — RabbitMQ: the AMQP broker (exchanges, bindings, ack/nack, DLX)
=============================================================================

Probed at: Stripe, DoorDash, Instacart, Reddit, CloudAMQP, and any team that
runs task queues / RPC / complex routing rather than a replayable log.

RabbitMQ is a smart BROKER, not a log. Producers publish to an EXCHANGE, which
ROUTES copies to zero or more QUEUES based on BINDINGS and a routing key.
Consumers pull from queues and ACK each message individually; an unacked message
is redelivered. This is the model to reach for when you need per-message routing,
selective ack/requeue, priorities, TTL, and dead-lettering — everything a
partitioned log deliberately doesn't do.

This file SIMULATES the AMQP routing + ack/DLX mechanism in one process. No
broker, no network. The point is to make exchange routing (direct/topic/fanout)
and the dead-letter path concrete and testable.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
The AMQP 0-9-1 model: publishers NEVER publish to a queue directly. They publish
to an EXCHANGE with a routing key; the exchange applies its TYPE + BINDINGS to
decide which queues get a copy.

    Publisher --(routing_key)--> [ EXCHANGE ] --binding--> [ QUEUE ] --> Consumer
                                       |------binding--> [ QUEUE ] --> Consumer
                                     (a message can fan out to many queues,
                                      or match none and be dropped/returned)

EXCHANGE TYPES:
  - DIRECT: deliver to queues whose binding key == routing key exactly.
  - TOPIC: routing key is dot-separated words; binding patterns use wildcards
        *  = exactly one word,   # = zero or more words.
        e.g. binding "order.*.eu" matches "order.created.eu" but not
             "order.created.us" nor "order.created.shipped.eu".
  - FANOUT: ignore the routing key; copy to EVERY bound queue (broadcast).
  - HEADERS: route on message header attributes instead of the routing key
        (match any/all of a set of key/value pairs). Rare; niche.

QUEUES hold messages FIFO until consumed. A message delivered to a consumer is
"unacknowledged" until the consumer ACKs it:
  - ack           -> broker drops the message (done).
  - nack/reject with requeue=true  -> back on the queue for redelivery.
  - nack/reject with requeue=false -> DEAD-LETTERED (if a DLX is configured)
        or discarded.
If a consumer dies WITHOUT acking, the broker redelivers to another consumer
(at-least-once). This is why handlers must be idempotent.

DEAD-LETTER EXCHANGE (DLX): a queue can name an exchange to which messages are
re-published when they are (a) rejected with requeue=false, (b) exceed a TTL, or
(c) exceed a max-length. This gives you a "poison message" / retry / parking-lot
pattern without losing data.

    main.queue --(reject requeue=false / TTL expiry)--> [ DLX ] --> dead.queue
                                                                    (inspect,
                                                                     alert, retry)

TTL: per-message or per-queue expiry. Expired messages are dropped or dead-
lettered. Combined with a DLX, a "delayed retry" is a queue with a TTL whose DLX
routes back to the main queue after the delay.

PREFETCH (QoS): limits how many unacked messages a consumer holds at once, so
one slow consumer doesn't hog the whole queue — the round-robin fairness knob.

-----------------------------------------------------------------------------
2. WHEN TO USE IT  (when a broker beats a log)
-----------------------------------------------------------------------------
- TASK/WORK QUEUES: distribute jobs to competing workers; a job disappears when
  acked. (Celery, Sidekiq-style backends.)
- COMPLEX ROUTING: fan a message to some subscribers by pattern (topic
  exchange), broadcast (fanout), or exact match (direct) — per-message routing
  a Kafka partition can't express.
- PER-MESSAGE lifecycle: selective ack/nack/requeue, priorities, per-message
  TTL, and dead-lettering of poison messages.
- RPC / request-reply (reply-to queue + correlation id).
- Lower-volume, latency-sensitive messaging where you want the broker to push to
  consumers and manage redelivery for you.
- You want the broker to hold state/ordering per queue and delete on ack, not
  retain history.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- High-throughput event STREAMING with REPLAY and many independent consumers of
  the same stream. A classic queue deletes on ack; you can't cheaply replay
  history or add a new consumer that reads from the beginning. USE INSTEAD:
  Kafka / Pulsar (Day 01/02). (RabbitMQ Streams narrows this gap but Kafka is
  still the default for log workloads.)
- Very high sustained throughput (millions/sec) with long retention: a broker
  that tracks per-message state and pushes to consumers costs more per message
  than an append-only log. USE INSTEAD: Kafka.
- Event sourcing / reprocessing history / stream processing sources. USE
  INSTEAD: Kafka + Flink (Day 05).
- Huge backlogs sitting in queues: RabbitMQ performance degrades when queues
  grow very deep (memory/paging pressure). Keep queues short; a log is built for
  deep backlogs.
- Strict global ordering across many consumers — competing consumers process a
  queue out of order. USE INSTEAD: a single consumer, or partition-by-key in
  Kafka.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- QUEUE DEPTH / ready-message count per queue: the primary backlog signal. A
  steadily growing queue = consumers can't keep up (or are down). Alert on
  sustained growth. (`rabbitmq_queue_messages_ready`)
- UNACKED message count: many unacked messages = consumers took work but aren't
  acking (stuck handlers, too-high prefetch, crashes). Redelivery storms follow.
- CONSUMER count per queue and consumer utilisation: did all consumers
  disappear? Is one queue starved?
- DEAD-LETTER QUEUE depth: a spike = poison messages / a downstream failure.
  This is often the "something is broken" pager.
- MESSAGE RATES: publish vs deliver/ack rate; a publish rate persistently above
  ack rate is a queue that will overflow.
- MEMORY & DISK ALARMS: RabbitMQ raises a memory/disk high-watermark alarm and
  BLOCKS publishers to protect itself — watch node memory, disk free, and the
  `blocked`/`blocking` connection state (this pages: producers stall).
- Connection/channel churn and unroutable (returned) message count.
- For clusters: partition (split-brain) events and mirror/quorum-queue sync.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "RabbitMQ vs Kafka — when do you pick the broker?"
A: Pick Rabbit when you need per-message routing, selective ack/nack/requeue,
   priorities, TTL, dead-lettering, or a work queue that deletes on ack. Pick
   Kafka when you need a high-throughput REPLAYABLE stream with many independent
   consumers and long retention. Log vs routed queue.

Q: "Walk me through exchange types."
A: Direct = exact routing-key match. Topic = wildcard patterns (* one word,
   # zero+ words). Fanout = broadcast to all bound queues. Headers = match on
   header attributes.

Q: "How does RabbitMQ handle a message a consumer can't process (poison msg)?"
A: The consumer nacks/rejects with requeue=false; if the queue has a DLX, the
   message is dead-lettered to a parking-lot queue for inspection/retry instead
   of being lost or infinitely redelivered.

Q: "Delivery guarantees?"
A: At-least-once by default: unacked messages are redelivered, so handlers must
   be idempotent. With publisher confirms + manual acks + durable/quorum queues
   you get durable at-least-once; exactly-once is not a native guarantee.

Q: "How do you build a delayed retry with a backoff?"
A: A retry queue with a per-message/queue TTL whose DLX routes back to the main
   exchange — the message 'waits' in the TTL queue, then re-enters. (Or the
   delayed-message plugin.)

Q: "Producers suddenly can't publish. Why?"
A: A memory or disk high-watermark alarm — RabbitMQ blocks publishers to protect
   the node. Check queue depth, node memory/disk, and connection blocked state.

=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real RabbitMQ)
# =============================================================================
# Exchanges route Messages to Queues via Bindings. Queues are FIFO deques.
# Consumers ack/nack; nack(requeue=False) dead-letters via a DLX. No network.


@dataclass
class Message:
    body: Any
    routing_key: str = ""
    headers: dict[str, Any] = field(default_factory=dict)
    # delivery bookkeeping used by the redelivery/DLX demos:
    redelivered: bool = False


class ExchangeType(Enum):
    DIRECT = "direct"
    TOPIC = "topic"
    FANOUT = "fanout"
    HEADERS = "headers"


def topic_matches(pattern: str, routing_key: str) -> bool:
    """AMQP topic matching: '*' = exactly one word, '#' = zero or more words.
    Words are dot-separated. Pure, deterministic -> the importable helper."""
    p = pattern.split(".") if pattern else []
    r = routing_key.split(".") if routing_key else []

    # Dynamic-programming match over words, since '#' can absorb many words.
    # dp[i][j] = pattern[i:] matches key[j:]
    memo: dict[tuple[int, int], bool] = {}

    def match(i: int, j: int) -> bool:
        if (i, j) in memo:
            return memo[(i, j)]
        if i == len(p):
            res = (j == len(r))
        elif p[i] == "#":
            # '#' absorbs 0..n words: try skipping '#' (0 words) or consuming one.
            res = match(i + 1, j) or (j < len(r) and match(i, j + 1))
        elif j < len(r) and (p[i] == "*" or p[i] == r[j]):
            res = match(i + 1, j + 1)
        else:
            res = False
        memo[(i, j)] = res
        return res

    return match(0, 0)


@dataclass
class Binding:
    queue_name: str
    binding_key: str = ""
    headers_match: dict[str, Any] = field(default_factory=dict)


class Queue:
    """FIFO queue. Holds messages until acked. Optionally names a DLX + routing
    key for dead-lettering, and an optional per-queue message TTL."""

    def __init__(self, name: str, dlx: Optional[str] = None,
                 dlx_routing_key: Optional[str] = None,
                 message_ttl: Optional[int] = None):
        self.name = name
        self._msgs: deque[Message] = deque()
        self.dlx = dlx
        self.dlx_routing_key = dlx_routing_key
        self.message_ttl = message_ttl

    def enqueue(self, msg: Message) -> None:
        self._msgs.append(msg)

    def get(self) -> Optional[Message]:
        return self._msgs.popleft() if self._msgs else None

    def requeue_front(self, msg: Message) -> None:
        msg.redelivered = True
        self._msgs.appendleft(msg)

    def depth(self) -> int:
        return len(self._msgs)


class Broker:
    """Holds exchanges (as type+bindings), queues, and does the routing."""

    def __init__(self) -> None:
        self.exchanges: dict[str, ExchangeType] = {}
        self.bindings: dict[str, list[Binding]] = {}  # exchange -> bindings
        self.queues: dict[str, Queue] = {}

    def declare_exchange(self, name: str, etype: ExchangeType) -> None:
        self.exchanges[name] = etype
        self.bindings.setdefault(name, [])

    def declare_queue(self, name: str, **kwargs: Any) -> Queue:
        q = Queue(name, **kwargs)
        self.queues[name] = q
        return q

    def bind(self, exchange: str, queue: str, binding_key: str = "",
             headers_match: Optional[dict[str, Any]] = None) -> None:
        self.bindings[exchange].append(
            Binding(queue, binding_key, headers_match or {}))

    def route(self, exchange: str, msg: Message) -> list[str]:
        """Apply the exchange TYPE + bindings; return the queue names that match.
        A message can match many queues (fan-out) or none (unroutable)."""
        etype = self.exchanges[exchange]
        matched: list[str] = []
        for b in self.bindings[exchange]:
            if etype == ExchangeType.FANOUT:
                ok = True
            elif etype == ExchangeType.DIRECT:
                ok = (b.binding_key == msg.routing_key)
            elif etype == ExchangeType.TOPIC:
                ok = topic_matches(b.binding_key, msg.routing_key)
            elif etype == ExchangeType.HEADERS:
                ok = all(msg.headers.get(k) == v
                         for k, v in b.headers_match.items())
            else:
                ok = False
            if ok and b.queue_name not in matched:
                matched.append(b.queue_name)
        return matched

    def publish(self, exchange: str, msg: Message) -> list[str]:
        """Route + enqueue a copy on each matching queue. Returns the queues it
        landed on (empty => unroutable, dropped in this model)."""
        targets = self.route(exchange, msg)
        for qname in targets:
            self.queues[qname].enqueue(msg)
        return targets

    # -- consume / ack / nack ------------------------------------------------

    def ack(self, queue: str) -> Optional[Message]:
        """Consume one message and ACK it (broker drops it)."""
        return self.queues[queue].get()

    def nack(self, queue: str, msg: Message, requeue: bool) -> str:
        """Reject a message.
          requeue=True  -> back on the queue's front for redelivery.
          requeue=False -> DEAD-LETTER via the queue's DLX (or discard).
        Returns a short outcome string for the demo."""
        q = self.queues[queue]
        if requeue:
            q.requeue_front(msg)
            return "requeued"
        return self._dead_letter(q, msg)

    def expire(self, queue: str, msg: Message) -> str:
        """Model a TTL expiry: an expired message is dead-lettered (or dropped)."""
        return self._dead_letter(self.queues[queue], msg)

    def _dead_letter(self, q: Queue, msg: Message) -> str:
        if q.dlx is None:
            return "discarded"
        # Re-publish to the DLX. The routing key becomes the configured
        # dlx_routing_key if set, else the original routing key.
        dl_msg = Message(
            body=msg.body,
            routing_key=q.dlx_routing_key or msg.routing_key,
            headers=dict(msg.headers),
            redelivered=True,
        )
        self.publish(q.dlx, dl_msg)
        return "dead-lettered"


# =============================================================================
# DEMOS
# =============================================================================

def demo_direct_and_fanout() -> None:
    b = Broker()
    b.declare_exchange("direct-ex", ExchangeType.DIRECT)
    b.declare_queue("errors")
    b.declare_queue("info")
    b.bind("direct-ex", "errors", binding_key="error")
    b.bind("direct-ex", "info", binding_key="info")

    b.publish("direct-ex", Message("disk full", routing_key="error"))
    b.publish("direct-ex", Message("started", routing_key="info"))
    b.publish("direct-ex", Message("nobody-bound", routing_key="debug"))  # unroutable
    assert b.queues["errors"].depth() == 1
    assert b.queues["info"].depth() == 1
    print("[ok] DIRECT: exact routing-key match; unroutable 'debug' dropped")

    b.declare_exchange("fan-ex", ExchangeType.FANOUT)
    for name in ("audit", "cache", "search"):
        b.declare_queue(name)
        b.bind("fan-ex", name)  # fanout ignores the key
    targets = b.publish("fan-ex", Message("user-signup", routing_key="ignored"))
    assert set(targets) == {"audit", "cache", "search"}, "fanout broadcasts to all"
    print(f"[ok] FANOUT: broadcast to all {len(targets)} bound queues")


def demo_topic_routing() -> None:
    b = Broker()
    b.declare_exchange("topic-ex", ExchangeType.TOPIC)
    b.declare_queue("eu-orders")
    b.declare_queue("all-created")
    b.declare_queue("everything")
    b.bind("topic-ex", "eu-orders", binding_key="order.*.eu")
    b.bind("topic-ex", "all-created", binding_key="order.created.#")
    b.bind("topic-ex", "everything", binding_key="#")

    b.publish("topic-ex", Message("o1", routing_key="order.created.eu"))
    b.publish("topic-ex", Message("o2", routing_key="order.created.us"))
    b.publish("topic-ex", Message("o3", routing_key="order.shipped.eu"))
    b.publish("topic-ex", Message("p1", routing_key="payment.settled"))

    # order.*.eu matches created.eu and shipped.eu (one middle word), not us.
    assert b.queues["eu-orders"].depth() == 2
    # order.created.# matches created.eu and created.us.
    assert b.queues["all-created"].depth() == 2
    # '#' matches everything.
    assert b.queues["everything"].depth() == 4
    print("[ok] TOPIC: '*'=one word, '#'=zero+ words routing verified")


def demo_ack_nack_requeue() -> None:
    b = Broker()
    b.declare_exchange("work", ExchangeType.DIRECT)
    b.declare_queue("jobs")
    b.bind("work", "jobs", binding_key="job")
    for i in range(3):
        b.publish("work", Message(f"job-{i}", routing_key="job"))

    # Consume + ack job-0 (gone).
    m0 = b.ack("jobs")
    assert m0.body == "job-0" and b.queues["jobs"].depth() == 2

    # Consume job-1, transient failure -> nack requeue=True -> it comes back.
    m1 = b.ack("jobs")
    outcome = b.nack("jobs", m1, requeue=True)
    assert outcome == "requeued"
    m1_again = b.ack("jobs")
    assert m1_again.body == "job-1" and m1_again.redelivered is True
    print("[ok] ack drops; nack(requeue=True) redelivers (redelivered flag set)")


def demo_dead_letter_exchange() -> None:
    b = Broker()
    # Main path: work-ex -> jobs (jobs dead-letters to dlx -> parking-lot).
    b.declare_exchange("work-ex", ExchangeType.DIRECT)
    b.declare_exchange("dlx", ExchangeType.FANOUT)
    b.declare_queue("parking-lot")
    b.bind("dlx", "parking-lot")
    b.declare_queue("jobs", dlx="dlx", dlx_routing_key="dead")
    b.bind("work-ex", "jobs", binding_key="job")

    b.publish("work-ex", Message("poison", routing_key="job"))
    msg = b.ack("jobs")
    # Handler can't process it -> reject without requeue -> DEAD-LETTERED.
    outcome = b.nack("jobs", msg, requeue=False)
    assert outcome == "dead-lettered"
    assert b.queues["jobs"].depth() == 0, "poison message left the main queue"
    assert b.queues["parking-lot"].depth() == 1, "poison message parked in DLX queue"
    parked = b.ack("parking-lot")
    assert parked.body == "poison" and parked.redelivered is True
    print("[ok] DLX: reject(requeue=False) dead-letters poison msg to parking-lot")

    # TTL expiry path also dead-letters.
    b.publish("work-ex", Message("stale", routing_key="job"))
    stale = b.ack("jobs")
    assert b.expire("jobs", stale) == "dead-lettered"
    assert b.queues["parking-lot"].depth() == 1, "TTL-expired msg also dead-lettered"
    print("[ok] DLX: TTL-expired message also routed to parking-lot")


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real RabbitMQ is a networked broker (AMQP 0-9-1 over TCP) with connections,
#   channels, publisher confirms, and consumer prefetch (QoS); we model none of
#   the protocol, flow control, or the async push to consumers.
# - Durability, mirrored/quorum queues, and clustering (with split-brain
#   handling) provide HA and persistence; our queues are in-memory deques.
# - TTL, max-length, and dead-lettering run inside the broker on timers/limits;
#   we trigger expire()/nack() explicitly instead of on a real clock.
# - Delivery is at-least-once with redelivery on channel loss / consumer death;
#   we only model the ack/nack outcomes, not connection failures.
# - Memory/disk high-watermark alarms that BLOCK publishers, and the management
#   plugin's metrics, are described in WHAT TO MONITOR but not simulated.


def main() -> None:
    print("=== Day 03: RabbitMQ — AMQP routing + ack/nack + DLX ===\n")
    demo_direct_and_fanout()
    demo_topic_routing()
    demo_ack_nack_requeue()
    demo_dead_letter_exchange()

    # Spot-check the importable topic matcher.
    assert topic_matches("order.*.eu", "order.created.eu")
    assert not topic_matches("order.*.eu", "order.created.us")
    assert not topic_matches("order.*.eu", "order.created.shipped.eu")
    assert topic_matches("order.created.#", "order.created")  # '#' = zero words
    assert topic_matches("#", "anything.at.all")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - RabbitMQ is a smart BROKER, not a log: publishers publish to an EXCHANGE,
#   which ROUTES copies to QUEUES via BINDINGS + a routing key. A message can
#   fan out to many queues or match none.
# - Exchange types: DIRECT (exact key), TOPIC (wildcards: * one word, # zero+
#   words), FANOUT (broadcast), HEADERS (match attributes).
# - Delivery is at-least-once: consumers ACK each message; unacked messages are
#   redelivered, so handlers must be idempotent. nack/reject with requeue=false
#   (or a TTL/length limit) DEAD-LETTERS to a DLX — the poison-message /
#   parking-lot / delayed-retry pattern.
# - Reach for RabbitMQ when you need per-message routing, selective
#   ack/nack/requeue, priorities, TTL, DLX, or a work queue that deletes on ack.
#   Reach for Kafka when you need a high-throughput REPLAYABLE stream with many
#   consumers and deep retention.
# - MONITOR queue depth (backlog), unacked count, DLQ depth, publish-vs-ack
#   rates, and the memory/disk high-watermark alarm that BLOCKS publishers.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - RabbitMQ, "AMQP 0-9-1 Model Explained" — exchanges, bindings, routing
#   keys, and the direct/topic/fanout/headers types RabbitMQ implements —
#   https://www.rabbitmq.com/tutorials/amqp-concepts
# - RabbitMQ docs, "Dead Letter Exchanges" — how reject/nack, TTL, and
#   max-length limits dead-letter poison messages to a parking lot —
#   https://www.rabbitmq.com/docs/dlx
# - RabbitMQ docs, "Quorum Queues" — the Raft-based replicated queue for
#   durable at-least-once delivery (the modern mirrored-queue replacement) —
#   https://www.rabbitmq.com/docs/quorum-queues
# - Kyle Kingsbury (Jepsen), "RabbitMQ" — a partition/failure analysis
#   showing message loss, and why it isn't a lossless distributed queue —
#   https://aphyr.com/posts/315-jepsen-rabbitmq
# =============================================================================
