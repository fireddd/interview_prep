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

-----------------------------------------------------------------------------
6. CONNECTIONS vs CHANNELS  (a channel is NOT a TCP connection)
-----------------------------------------------------------------------------
A CONNECTION is one TCP connection (socket, auth handshake, optional TLS)
between a client and the broker. A CHANNEL is a lightweight LOGICAL connection
MULTIPLEXED over a single TCP connection — many channels share one socket,
each with its own AMQP method stream. A channel is NOT itself a TCP
connection.

    TCP connection ----+---- channel 1 (publisher A)
                        +---- channel 2 (consumer B)
                        +---- channel 3 (publisher C)
                        (one socket, many logical streams)

Opening a fresh TCP connection per operation is the anti-pattern — connection
setup is comparatively expensive and each connection costs the broker an
Erlang process. Opening a CHANNEL is cheap — that's the intended "get a handle
to talk to the broker" unit per logical task. The hard rule: channels are NOT
THREAD-SAFE; don't share one channel across threads.

-----------------------------------------------------------------------------
7. EXCHANGES HOLD NOTHING  (routing is stateless; durability lives in the queue)
-----------------------------------------------------------------------------
An EXCHANGE is a stateless ROUTING FUNCTION: routing key + type + bindings in,
a set of destination queues out. It has no storage and no persistence — it
never remembers anything it has routed. A message published to an exchange
that matches NO binding is SILENTLY DROPPED by default; the exchange has
nowhere to put it, so it simply doesn't.

Two ways to avoid losing an unroutable message silently:
  - the `mandatory` flag on publish: an unroutable message is returned to the
    publisher (`basic.return`) instead of vanishing.
  - an ALTERNATE EXCHANGE configured on the primary exchange: an unroutable
    message is republished there instead of discarded.

DURABILITY LIVES IN THE QUEUE, not the exchange: a `durable` queue survives a
broker restart, `delivery_mode=2` marks a message persistent (written to disk),
and PUBLISHER CONFIRMS (next section) tell the publisher a message actually
reached a queue. The exchange has none of these knobs — there's nothing there
to persist.

demo_unroutable_message_dropped() below asserts an unbound message vanishes
with no trace, and that mandatory=True surfaces the same drop as an
observable event instead.

-----------------------------------------------------------------------------
8. PUBLISHER CONFIRMS  (the only way to know a publish actually landed)
-----------------------------------------------------------------------------
Plain `basic.publish` is FIRE-AND-FORGET: the broker can drop the message (no
matching queue, a crash before persistence, a connection reset) and the
publisher never finds out. PUBLISHER CONFIRMS add an asynchronous broker-side
ACK per published message, returned only once the message is safely
persisted — and for quorum queues, replicated to a MAJORITY of the queue's
members, not just written to one node.

Waiting for each confirm synchronously (publish, block, publish, block, ...)
costs throughput. The standard pattern BATCHES confirms: publish N messages,
then wait for the confirm covering the Nth (confirms cover everything up to a
delivery tag), instead of round-tripping per message.

-----------------------------------------------------------------------------
9. CONSUMER ACKS  (ack / nack / reject, and requeue vs dead-letter)
-----------------------------------------------------------------------------
  - basic.ack: "done" — the broker drops the message for good.
  - basic.nack / basic.reject: "failed." reject handles exactly ONE message per
    call; nack can handle MANY at once via multiple=true. nack is a strict
    superset of reject — prefer it.
  - Both take requeue:
      requeue=true  -> back on the queue for redelivery. Risk: a POISON
        message that always fails creates a hot redelivery loop that never
        drains.
      requeue=false -> routed to the queue's DEAD-LETTER EXCHANGE (if
        configured) instead of coming back — the escape hatch for poison
        messages.

-----------------------------------------------------------------------------
10. PREFETCH (basic.qos)  (the single most impactful consumer knob)
-----------------------------------------------------------------------------
Prefetch caps how many UNACKED messages the broker will push to one consumer
before waiting for acks.
  - prefetch=1: strict fair dispatch — a slow consumer never hoards work while
    others sit idle. Lowest throughput per consumer, best fairness.
  - high prefetch: higher per-consumer throughput (fewer round-trips), at the
    cost of HEAD-OF-LINE BLOCKING (one stuck message blocks everything queued
    behind it in that consumer's window) and unfair distribution (one
    consumer can hoard a batch while others starve).

-----------------------------------------------------------------------------
11. DEAD LETTER QUEUES  (when a message actually gets dead-lettered)
-----------------------------------------------------------------------------
Configure `x-dead-letter-exchange` (and optionally `x-dead-letter-routing-key`)
on the MAIN queue. A message is dead-lettered in exactly three cases:
  1. it's rejected/nacked with requeue=false,
  2. its TTL (per-message or per-queue) expires,
  3. the queue overflows its max-length (or max-length-bytes).
Use the DLX as a sideline for poison/expired/overflow messages you still want
to inspect, alert on, or retry — instead of dropping them outright or letting
a poison message hot-loop on requeue=true forever.

-----------------------------------------------------------------------------
12. FLOW CONTROL AT THREE LEVELS  (queue, channel, connection — and why)
-----------------------------------------------------------------------------
RabbitMQ's internal flow control is CREDIT-BASED: each Erlang process in the
pipeline — connection reader -> channel -> queue — grants its UPSTREAM
neighbor a number of CREDITS. Publishing consumes credit; the downstream
process grants more back as it drains. When a queue process can't keep up, it
stops granting credit to its channel; the channel, out of credit, stops
granting to the connection's reader; the reader, out of credit, stops reading
the socket. Back-pressure propagates OUTWARD, one hop at a time, to the
publisher.

RESOURCE ALARMS are a cruder, separate mechanism: when memory crosses
vm_memory_high_watermark (default 0.4 of installed RAM) or free disk drops
below disk_free_limit, the broker BLOCKS every publishing connection outright
(a `connection.blocked` notification) until it recovers. Credit flow control
is a gradual throttle reacting to one slow queue; a resource alarm is a hard
stop reacting to the whole node being in danger.

TCP BACK-PRESSURE is the last link: because the connection's reader process
stops reading the socket, the OS receive buffer fills, the TCP receive WINDOW
closes, and the publisher's send() eventually blocks at the socket level.
(This corrects the common claim that RabbitMQ "stops sending acks for
segments" to throttle a publisher — TCP, not withheld application acks, is
what closes the tap.)

THE INCIDENT: once a connection is blocked (by an alarm, or by credit
exhaustion propagating all the way back), every publisher THREAD sharing that
connection blocks on its next send. Blocked threads pile up in the
application's thread pool, the pool saturates, and unrelated queues whose
publishers happen to share that connection stall too.

-----------------------------------------------------------------------------
13. CONNECTION ISOLATION  (don't let one publisher take down a consumer)
-----------------------------------------------------------------------------
If producers and consumers for DIFFERENT queues share one TCP connection, a
single high-volume publisher tripping connection-level flow control blocks
that whole connection — which also stalls the CONSUMERS multiplexed on it. The
queue those consumers were draining can no longer drain, backlog grows,
pressure rises, and the blockage deepens: a feedback loop triggered by one
unrelated queue.

The fix is structural: give high-traffic queues their OWN connections, and
never share a connection between publishers and consumers.
demo_connection_isolation() below models exactly this — a shared connection
blocks both a publisher and a consumer when flow control trips; separate
connections don't.

-----------------------------------------------------------------------------
14. QUEUE SHARDING  (a queue is one Erlang process on one core)
-----------------------------------------------------------------------------
A single RabbitMQ queue is one Erlang process, pinned to a single core on a
single node — a hard ceiling on that queue's throughput no matter how much
hardware the cluster has. When a queue's own ceiling IS the bottleneck (a
latent downstream consumer, a queue that keeps growing despite having
consumers), SHARD it: bind N queues to the same exchange (consistent-hash
routing, or the sharding plugin) so publishes spread across N independent
queue processes, potentially on N different nodes. This raises aggregate
capacity and defers flow control / resource alarms. Use it when a downstream
consumer is latent and the queue is growing.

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
        # Messages returned to the publisher via `mandatory=True` when
        # unroutable (basic.return). See "EXCHANGES HOLD NOTHING".
        self.returned: list[Message] = []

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

    def publish(self, exchange: str, msg: Message, mandatory: bool = False) -> list[str]:
        """Route + enqueue a copy on each matching queue. Returns the queues it
        landed on (empty => unroutable).

        The EXCHANGE itself stores nothing: an unroutable message is normally
        just dropped, silently, with no trace. mandatory=True surfaces that
        drop instead of hiding it (modeling AMQP's basic.return): the message
        is recorded on `self.returned` rather than vanishing unobserved."""
        targets = self.route(exchange, msg)
        if not targets and mandatory:
            self.returned.append(msg)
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


# --- Credit-based flow control (queue -> channel -> connection reader) ------

class CreditFlowController:
    """A minimal model of RabbitMQ's CREDIT-BASED internal flow control (see
    "FLOW CONTROL AT THREE LEVELS"). Publishing consumes credit; the
    downstream process granting credit back (as it drains) is what lets the
    publisher keep going. Hitting zero credit blocks the publisher — this is
    how back-pressure propagates outward, one hop at a time."""

    def __init__(self, initial_credit: int) -> None:
        self.credit = initial_credit
        self.blocked = False

    def publish(self) -> bool:
        """Returns True if the publish proceeds; False if blocked (no credit
        left downstream) — the publisher must wait."""
        if self.credit <= 0:
            self.blocked = True
            return False
        self.credit -= 1
        return True

    def drain(self, n: int = 1) -> None:
        """Downstream consumes n messages -> grants n credits back upstream."""
        self.credit += n
        if self.credit > 0:
            self.blocked = False


# --- Connections vs channels, and connection-level blocking -----------------

class Connection:
    """Models one TCP connection carrying multiple CHANNELS (see "CONNECTIONS
    vs CHANNELS"). A resource alarm or credit exhaustion blocks the whole
    CONNECTION, which stalls every channel multiplexed on it — regardless of
    that channel's own role or queue. See "CONNECTION ISOLATION"."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.channels: list[str] = []
        self.blocked = False

    def open_channel(self, role: str) -> str:
        channel_id = f"{self.name}:{role}:{len(self.channels)}"
        self.channels.append(channel_id)
        return channel_id

    def block(self) -> None:
        self.blocked = True

    def can_publish(self, channel_id: str) -> bool:
        return channel_id in self.channels and not self.blocked

    def can_consume(self, channel_id: str) -> bool:
        return channel_id in self.channels and not self.blocked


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


def demo_unroutable_message_dropped() -> None:
    """EXCHANGES HOLD NOTHING: an unroutable message is silently dropped by
    default, with no trace. mandatory=True surfaces the same drop as an
    observable event (basic.return) instead of hiding it."""
    b = Broker()
    b.declare_exchange("orphan-ex", ExchangeType.DIRECT)
    # No bindings at all -> nothing can ever match.

    targets = b.publish("orphan-ex", Message("lost", routing_key="nobody-home"))
    assert targets == [] and b.returned == [], "unroutable, no mandatory -> silent drop"
    print("[ok] EXCHANGES HOLD NOTHING: unroutable message dropped silently, no trace")

    targets2 = b.publish("orphan-ex", Message("lost2", routing_key="nobody-home"),
                          mandatory=True)
    assert targets2 == [] and len(b.returned) == 1 and b.returned[0].body == "lost2"
    print("[ok] mandatory=True surfaces the same drop instead of silence (basic.return)")


def demo_credit_flow_control() -> None:
    """CREDIT-BASED flow control: publishing decrements credit; a downstream
    drain grants credit back. Hitting zero blocks the publisher until credit
    is available again — the mechanism behind queue -> channel -> connection
    back-pressure."""
    flow = CreditFlowController(initial_credit=3)
    assert flow.publish() and flow.publish() and flow.publish()
    assert flow.credit == 0
    assert flow.publish() is False, "out of credit -> publish blocked"
    assert flow.blocked is True
    print("[ok] credit exhausted -> publish blocked (back-pressure engaged)")

    flow.drain(2)  # downstream queue process drains 2 messages, grants credit back
    assert flow.blocked is False and flow.credit == 2
    assert flow.publish() is True
    print("[ok] downstream drain grants credit back -> publisher unblocked")


def demo_connection_isolation() -> None:
    """A shared connection: blocking it (a resource alarm, or credit
    exhaustion propagating outward) stalls BOTH a publisher and a consumer
    multiplexed on it, even though only the publisher misbehaved. Separate
    connections isolate the blast radius."""
    shared = Connection("shared")
    pub_chan = shared.open_channel("publisher")
    con_chan = shared.open_channel("consumer")
    assert shared.can_publish(pub_chan) and shared.can_consume(con_chan)

    shared.block()  # e.g. a memory alarm tripped by the high-volume publisher
    assert not shared.can_publish(pub_chan), "publisher blocked"
    assert not shared.can_consume(con_chan), "consumer ALSO blocked -- same connection"
    print("[ok] shared connection: blocking stalls publisher AND consumer together")

    pub_conn = Connection("publisher-only")
    con_conn = Connection("consumer-only")
    p_chan = pub_conn.open_channel("publisher")
    c_chan = con_conn.open_channel("consumer")
    pub_conn.block()  # only the publisher's own connection is blocked
    assert not pub_conn.can_publish(p_chan)
    assert con_conn.can_consume(c_chan), "isolated connection unaffected"
    print("[ok] separate connections: publisher blockage does NOT stall the consumer")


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
    demo_unroutable_message_dropped()
    demo_credit_flow_control()
    demo_connection_isolation()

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
# - An EXCHANGE holds nothing — it's a stateless routing function; durability
#   lives in the QUEUE. A CHANNEL multiplexes over one TCP CONNECTION and is
#   cheap to open, but is not thread-safe and is not itself a connection.
# - FLOW CONTROL is credit-based internally (queue -> channel -> connection
#   reader), with resource alarms as a hard stop on top; a blocked connection
#   stalls every channel on it, including consumers — isolate high-traffic
#   queues onto their own connections.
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
# - RabbitMQ docs, "Publisher Confirms" — the async per-message broker ack
#   and why plain basic.publish is fire-and-forget —
#   https://www.rabbitmq.com/docs/confirms
# - RabbitMQ docs, "Flow Control" — the credit-based internal mechanism
#   (queue -> channel -> connection reader) behind sections 12-13 —
#   https://www.rabbitmq.com/docs/flow-control
# - RabbitMQ docs, "Consumer Prefetch" — basic.qos and the fairness vs
#   throughput tradeoff in section 10 —
#   https://www.rabbitmq.com/docs/consumer-prefetch
# =============================================================================
