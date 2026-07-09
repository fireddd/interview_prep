"""
=============================================================================
CAPSTONE — Event Backbone (pick the broker, then prove it behaves)
=============================================================================

Probed at: Confluent, Uber, Stripe, DoorDash, Amazon, Datadog.

This capstone ties together Phase 1's four brokers — Kafka (day 01), Pulsar
(day 02), RabbitMQ (day 03), and the AWS cloud trio Kinesis/SQS/SNS (day 04) —
into ONE messaging design exercise: given a set of requirements, choose the
right primitive, then demonstrate the mechanic that makes that choice correct.

IMPORTANT — this is an IN-PROCESS SIMULATION. There is no broker, no disk, no
network, no other process. A "partition" is a Python list; an "offset" is an
index; a "visibility timeout" is arithmetic on an INJECTED clock (no wall
clock, no sleeps). A real deployment adds what we deliberately omit:
replication + ISR, leader election, fsync-to-disk durability, network
partitions, backpressure, and consumer-group rebalancing across machines. We
model the MECHANISM so the behavior is deterministic and testable — never
claim this *is* Kafka/RabbitMQ/SQS.

-----------------------------------------------------------------------------
WHAT EACH BROKER MODEL PROVES
-----------------------------------------------------------------------------
  Kafka log     : ordering holds WITHIN a partition (per key), never across.
                  A restarted consumer resumes from its committed offset; the
                  redelivery is at-least-once, so a duplicate appears — an
                  idempotent consumer (dedup by message id) kills it.
  RabbitMQ      : a topic exchange fans one publish out to many queues by
                  routing key (selective routing a log cannot do), and a
                  message nacked N times dead-letters to a DLQ.
  SQS queue     : receiving a message makes it INVISIBLE for a visibility
                  timeout; if not deleted before it expires, it REAPPEARS.

-----------------------------------------------------------------------------
THE DECISION
-----------------------------------------------------------------------------
recommend_broker(requirements) routes on the traits that actually decide it:
replay/many-independent-readers -> log (Kafka/Kinesis); per-message routing or
priorities -> RabbitMQ; managed pull work queue -> SQS; push fan-out -> SNS.
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum


# --- Injected clock ---------------------------------------------------------

class FakeClock:
    """A manually advanced clock. All time-dependent logic reads this, never
    the wall clock, so visibility-timeout behavior is deterministic."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


# --- Kafka-style partitioned log (day 01) -----------------------------------

@dataclass
class Record:
    key: str | None
    value: str
    msg_id: str  # producer-supplied idempotency key


def partition_for_key(key: str | None, num_partitions: int, seq: int) -> int:
    """Same key -> same partition (hash), so per-key order is preserved. No
    key -> round-robin by sequence. Deterministic hash (not Python's salted
    hash()) so the mapping is stable across runs."""
    if key is None:
        return seq % num_partitions
    digest = hashlib.sha256(key.encode()).digest()
    return int.from_bytes(digest[:4], "big") % num_partitions


class PartitionedLog:
    """An append-only log split into P partitions with per-group committed
    offsets. Models Kafka's core: ordered-within-partition, consumer groups
    reading at their own pace, at-least-once redelivery on restart."""

    def __init__(self, num_partitions: int) -> None:
        self.partitions: list[list[Record]] = [[] for _ in range(num_partitions)]
        self._seq = 0
        # committed[group][partition] = next offset to read
        self._committed: dict[str, list[int]] = {}

    def produce(self, key: str | None, value: str, msg_id: str) -> int:
        p = partition_for_key(key, len(self.partitions), self._seq)
        self._seq += 1
        self.partitions[p].append(Record(key, value, msg_id))
        return p

    def _offsets(self, group: str) -> list[int]:
        return self._committed.setdefault(group, [0] * len(self.partitions))

    def poll(self, group: str, partition: int) -> Record | None:
        """Return the next uncommitted record WITHOUT advancing the committed
        offset. The consumer commits only after processing — so a crash before
        commit re-delivers the same record (at-least-once)."""
        off = self._offsets(group)[partition]
        if off < len(self.partitions[partition]):
            return self.partitions[partition][off]
        return None

    def commit(self, group: str, partition: int) -> None:
        self._offsets(group)[partition] += 1

    def committed_offset(self, group: str, partition: int) -> int:
        return self._offsets(group)[partition]


class IdempotentConsumer:
    """Processes records at-least-once but records each msg_id in a seen-set,
    so a redelivered duplicate is a no-op. This is how you make at-least-once
    delivery behave effectively-once at the application layer."""

    def __init__(self) -> None:
        self.applied: list[str] = []
        self._seen: set[str] = set()

    def process(self, rec: Record) -> bool:
        if rec.msg_id in self._seen:
            return False  # duplicate suppressed
        self._seen.add(rec.msg_id)
        self.applied.append(rec.value)
        return True


# --- RabbitMQ-style topic exchange + DLQ (day 03) ---------------------------

def topic_matches(binding: str, routing_key: str) -> bool:
    """AMQP topic match: '*' matches exactly one dot-delimited word, '#'
    matches zero or more words."""
    b, r = binding.split("."), routing_key.split(".")
    # simple recursive matcher for * and #
    def match(bi: int, ri: int) -> bool:
        if bi == len(b):
            return ri == len(r)
        if b[bi] == "#":
            # '#' consumes any number of words (including zero)
            return any(match(bi + 1, ri + k) for k in range(len(r) - ri + 1))
        if ri == len(r):
            return False
        if b[bi] in ("*", r[ri]):
            return match(bi + 1, ri + 1)
        return False
    return match(0, 0)


@dataclass
class TopicExchange:
    """Routes each publish to EVERY queue whose binding matches the routing
    key — selective fan-out a partitioned log cannot express. Tracks per-queue
    nack counts and dead-letters a message after max_nacks."""

    max_nacks: int = 2
    bindings: dict[str, str] = field(default_factory=dict)  # queue -> binding
    queues: dict[str, list[str]] = field(default_factory=dict)
    dlq: list[str] = field(default_factory=list)
    _nacks: dict[str, int] = field(default_factory=dict)

    def bind(self, queue: str, binding: str) -> None:
        self.bindings[queue] = binding
        self.queues.setdefault(queue, [])

    def publish(self, routing_key: str, body: str) -> list[str]:
        hit = [q for q, b in self.bindings.items() if topic_matches(b, routing_key)]
        for q in hit:
            self.queues[q].append(body)
        return hit

    def nack(self, queue: str, body: str) -> str:
        """Reject a message. After max_nacks it is dead-lettered instead of
        requeued — a poison message can't block the queue forever."""
        n = self._nacks.get(body, 0) + 1
        self._nacks[body] = n
        if n >= self.max_nacks:
            self.dlq.append(body)
            return "dead-lettered"
        self.queues[queue].append(body)  # requeue for another attempt
        return "requeued"


# --- SQS-style visibility-timeout queue (day 04) ----------------------------

@dataclass
class SqsMessage:
    body: str
    receipt: int
    visible_at: float = 0.0  # time before which it is invisible


class VisibilityQueue:
    """A pull queue with delete-on-ack. receive() hides a message for
    visibility_timeout seconds; if delete() isn't called before it expires,
    the message becomes visible again and is redelivered."""

    def __init__(self, clock: FakeClock, visibility_timeout: float = 30.0) -> None:
        self.clock = clock
        self.timeout = visibility_timeout
        self._msgs: list[SqsMessage] = []
        self._receipt_seq = 0

    def send(self, body: str) -> None:
        self._msgs.append(SqsMessage(body, receipt=-1, visible_at=0.0))

    def receive(self) -> SqsMessage | None:
        now = self.clock.now()
        for m in self._msgs:
            if m.visible_at <= now:
                self._receipt_seq += 1
                m.receipt = self._receipt_seq
                m.visible_at = now + self.timeout  # hide it
                return m
        return None

    def delete(self, receipt: int) -> bool:
        for i, m in enumerate(self._msgs):
            if m.receipt == receipt:
                del self._msgs[i]
                return True
        return False

    def visible_count(self) -> int:
        now = self.clock.now()
        return sum(1 for m in self._msgs if m.visible_at <= now)


# --- The decision: which broker? --------------------------------------------

@dataclass(frozen=True)
class Requirements:
    needs_replay: bool = False          # many independent readers / rewind
    per_message_routing: bool = False   # selective routing / priorities / TTL
    push_fanout: bool = False           # deliver to many heterogeneous subs
    managed_only: bool = True           # prefer a managed AWS primitive


def recommend_broker(req: Requirements) -> str:
    """Route requirements to the primitive whose model fits. Order matters:
    replay is the strongest signal for a log; routing for RabbitMQ; push
    fan-out for SNS; otherwise a plain managed work queue (SQS)."""
    if req.needs_replay:
        return "Kinesis" if req.managed_only else "Kafka"
    if req.per_message_routing:
        return "RabbitMQ"
    if req.push_fanout:
        return "SNS"
    return "SQS"


# --- Demos ------------------------------------------------------------------

def demo_partition_ordering() -> None:
    print("Demo 1: Kafka log — order holds per key/partition, not globally")
    log = PartitionedLog(num_partitions=3)
    # All events for user 'alice' share a key -> same partition -> ordered.
    for i in range(4):
        log.produce("alice", f"alice-ev{i}", f"a{i}")
    log.produce("bob", "bob-ev0", "b0")
    parts_of_alice = {partition_for_key("alice", 3, 0)}
    assert len(parts_of_alice) == 1
    p = partition_for_key("alice", 3, 0)
    vals = [r.value for r in log.partitions[p] if r.key == "alice"]
    assert vals == ["alice-ev0", "alice-ev1", "alice-ev2", "alice-ev3"], vals
    print(f"  alice's events stayed ordered on partition {p}: {vals}")

    # Cross-partition: two keys on different partitions have no global order.
    pa = partition_for_key("alice", 3, 0)
    pb = partition_for_key("bob", 3, 0)
    print(f"  alice->P{pa}, bob->P{pb}: no ordering guarantee across partitions")
    assert pa != pb, "expected these two keys to differ; ordering is per-partition"


def demo_offset_resume_and_idempotency() -> None:
    print("Demo 2: restart resumes from committed offset; dup killed by idempotency")
    log = PartitionedLog(num_partitions=1)
    for i in range(3):
        log.produce("k", f"v{i}", f"id{i}")
    consumer = IdempotentConsumer()

    # Process v0, commit. Process v1 but CRASH before commit.
    r0 = log.poll("g", 0); consumer.process(r0); log.commit("g", 0)
    r1 = log.poll("g", 0); consumer.process(r1)  # crash here: no commit!
    assert log.committed_offset("g", 0) == 1, "only v0 committed"

    # Restart: re-poll partition 0 -> gets v1 AGAIN (at-least-once redelivery).
    r1_again = log.poll("g", 0)
    assert r1_again.msg_id == "id1", "restart re-delivers the uncommitted record"
    applied_again = consumer.process(r1_again)  # duplicate!
    log.commit("g", 0)
    assert applied_again is False, "idempotent consumer suppressed the duplicate"

    r2 = log.poll("g", 0); consumer.process(r2); log.commit("g", 0)
    assert consumer.applied == ["v0", "v1", "v2"], consumer.applied
    print(f"  applied exactly once despite redelivery: {consumer.applied}")


def demo_rabbitmq_routing_and_dlq() -> None:
    print("Demo 3: topic exchange selective fan-out + poison msg -> DLQ")
    ex = TopicExchange(max_nacks=2)
    ex.bind("audit", "order.#")        # all order events
    ex.bind("eu_ship", "order.eu.*")   # only EU orders
    ex.bind("payments", "payment.*")

    hit_eu = ex.publish("order.eu.created", "o1")
    assert set(hit_eu) == {"audit", "eu_ship"}, hit_eu
    hit_us = ex.publish("order.us.created", "o2")
    assert set(hit_us) == {"audit"}, hit_us  # eu_ship's binding did NOT match
    print(f"  order.eu.created -> {sorted(hit_eu)}; order.us.created -> {sorted(hit_us)}")

    # A poison message keeps failing; after max_nacks it dead-letters.
    ex.publish("payment.charge", "poison")
    first = ex.nack("payments", "poison")   # requeued (attempt 1)
    second = ex.nack("payments", "poison")  # dead-lettered (attempt 2)
    assert first == "requeued" and second == "dead-lettered", (first, second)
    assert ex.dlq == ["poison"], ex.dlq
    print(f"  poison message dead-lettered after 2 nacks: dlq={ex.dlq}")


def demo_sqs_visibility_timeout() -> None:
    print("Demo 4: SQS visibility timeout — undeleted message reappears")
    clock = FakeClock(now=100.0)
    q = VisibilityQueue(clock, visibility_timeout=30.0)
    q.send("task-1")

    m = q.receive()
    assert m is not None and m.body == "task-1"
    assert q.visible_count() == 0, "in-flight message is invisible to others"
    print("  received task-1; now invisible for 30s")

    # Consumer crashes without deleting. Before timeout: still invisible.
    clock.advance(29)
    assert q.receive() is None, "still within visibility window"

    # After the timeout: it reappears and is redelivered.
    clock.advance(2)  # t=131 > 130
    m2 = q.receive()
    assert m2 is not None and m2.body == "task-1", "message reappeared"
    print("  not deleted in time -> reappeared at t=131 and was redelivered")

    # This time we delete before expiry -> gone for good.
    ok = q.delete(m2.receipt)
    assert ok and q.visible_count() == 0
    clock.advance(60)
    assert q.receive() is None, "deleted message never comes back"
    print("  deleted before expiry -> gone for good")


def demo_recommend_broker() -> None:
    print("Demo 5: recommend_broker routes scenarios to the right primitive")
    cases = [
        (Requirements(needs_replay=True, managed_only=True), "Kinesis"),
        (Requirements(needs_replay=True, managed_only=False), "Kafka"),
        (Requirements(per_message_routing=True), "RabbitMQ"),
        (Requirements(push_fanout=True), "SNS"),
        (Requirements(), "SQS"),
    ]
    for req, expected in cases:
        got = recommend_broker(req)
        assert got == expected, f"{req} -> {got}, expected {expected}"
        print(f"  {expected:9s} <- {req}")


def main() -> None:
    demo_partition_ordering()
    print()
    demo_offset_resume_and_idempotency()
    print()
    demo_rabbitmq_routing_and_dlq()
    print()
    demo_sqs_visibility_timeout()
    print()
    demo_recommend_broker()
    print("\nCapstone passed: partition ordering, at-least-once + idempotent dedup, "
          "topic-routing + DLQ, visibility-timeout redelivery, and broker choice all proven.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Kafka orders records WITHIN a partition (per key), never across; choosing a
#   partition key IS choosing your ordering domain.
# - At-least-once is the default: a consumer that crashes before committing its
#   offset re-processes; make the consumer idempotent (dedup by message id) to
#   get effectively-once at the application layer.
# - A RabbitMQ topic exchange does selective per-message fan-out by routing key
#   — a partitioned log cannot; and a message nacked N times dead-letters so a
#   poison message never blocks the queue.
# - SQS receive() hides a message for the visibility timeout; delete before it
#   expires or the message reappears — the redelivery knob is time, not offset.
# - The choice is mechanical: replay/many-readers -> log; routing/priority ->
#   RabbitMQ; push fan-out -> SNS; plain managed work queue -> SQS.
# =============================================================================
