"""
=============================================================================
Day 04 — Cloud queues: Kinesis vs SQS vs SNS (the managed messaging trio)
=============================================================================

Probed at: Amazon, Stripe, DoorDash, Netflix, Airbnb, Coinbase — any team on AWS
that has to pick the right managed primitive instead of running Kafka/RabbitMQ.

Three different tools people conflate:
  - KINESIS Data Streams = a managed partitioned LOG (Kafka-shaped): sharded,
    ordered per shard, replayable within retention.
  - SQS = a managed QUEUE: pull-based, delete-on-ack (visibility timeout), a
    work queue with no consumer-side replay.
  - SNS = a managed pub/sub TOPIC: push-based fan-out to many subscribers
    (including SQS queues, Lambda, HTTP, email).

The interview is "which one, and why" plus two mechanics that always come up:
SQS's VISIBILITY TIMEOUT (its redelivery model) and the SNS->SQS FAN-OUT pattern.

This file SIMULATES those mechanics in one process. No AWS, no network. The point
is to make visibility-timeout redelivery and SNS fan-out concrete and testable.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
KINESIS (a log): a stream is split into SHARDS. Records have a partition key ->
hash -> shard, so per-shard order holds (like a Kafka partition). Consumers read
with a SHARD ITERATOR (position: TRIM_HORIZON=oldest, LATEST=new, or
AT_SEQUENCE_NUMBER). Data is retained (24h default, up to 365 days) so MANY
consumers can read independently and REPLAY. Throughput is per-shard (1MB/s or
1000 rec/s write; 2MB/s read, shared) — you SCALE BY RESHARDING (split/merge).

    Stream "clicks":  Shard-0 [r0 r1 r2 ...]   <- ordered per shard
                      Shard-1 [r0 r1 ...]      consumers hold an iterator/checkpoint

SQS (a queue), the redelivery model = VISIBILITY TIMEOUT:
    1. Consumer ReceiveMessage -> the message becomes INVISIBLE to others for
       `visibility_timeout` seconds (it is NOT deleted).
    2. Consumer processes, then DeleteMessage -> gone for good.
    3. If the consumer crashes / doesn't delete before the timeout, the message
       becomes VISIBLE again and is redelivered -> AT-LEAST-ONCE.
  - STANDARD queues: nearly unlimited throughput, BEST-EFFORT ordering, and
    at-least-once (occasional DUPLICATES). Handlers must be idempotent.
  - FIFO queues: strict ordering + EXACTLY-ONCE processing WITHIN a message
    group (MessageGroupId), deduplication window, but ~300-3000 msg/s (capped).
  - A REDRIVE POLICY sends a message that exceeds maxReceiveCount to a
    DEAD-LETTER QUEUE (poison-message handling).

    [producer] -> (SQS queue) --Receive--> [worker]  (invisible for T sec)
                                   |  Delete -> removed
                                   |  no delete before T -> visible again (retry)

SNS (pub/sub fan-out): publishers send to a TOPIC; SNS PUSHES a copy to every
SUBSCRIPTION (SQS queue, Lambda, HTTP endpoint, email/SMS). It does NOT store
messages for replay — delivery is push-and-forget (with retries). The canonical
pattern is SNS -> multiple SQS queues so each downstream service gets its own
DURABLE, independently-drainable copy (fan-out + buffering).

    [publisher] -> (SNS topic) --push--> (SQS queue A) -> service A
                                 --push--> (SQS queue B) -> service B
                                 --push--> Lambda C

-----------------------------------------------------------------------------
2. WHEN TO USE IT  (which of the three)
-----------------------------------------------------------------------------
- KINESIS: streaming ingest with ordering-per-key AND replay / multiple
  consumers (analytics + real-time + archival off one stream); you want a
  Kafka-like log but managed and don't want to run Kafka.
- SQS: decoupling and buffering work between services; a task queue with
  competing workers; absorb bursts; the default "just give me a durable queue"
  on AWS. FIFO when you need ordering + dedupe (and can live with the rate cap).
- SNS: fan-out one event to many subscribers; push to Lambda/HTTP; SNS->SQS to
  give each consumer its own durable queue; mobile/email/SMS notifications.
- SNS + SQS TOGETHER: the standard event-fan-out backbone — publish once, each
  service drains its own queue at its own pace with DLQ safety.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest)
-----------------------------------------------------------------------------
- Need very HIGH-throughput streaming with rich ecosystem/stream processing and
  you're multi-cloud or on-prem: USE INSTEAD Kafka/Pulsar (Day 01/02). Kinesis
  is AWS-only, shard-throughput-capped, and resharding is clunkier than Kafka
  partitions.
- Need per-message ROUTING by pattern, priorities, or complex topologies: SQS/
  SNS don't route by content the way a broker does. USE INSTEAD RabbitMQ
  (Day 03) — SNS only fans out; SQS has no priorities.
- Need REPLAY from a SQS queue: you can't — SQS deletes on ack and has no
  consumer-side offset. USE INSTEAD Kinesis/Kafka for replayable logs.
- Strict global ordering at high throughput: SQS FIFO caps throughput; Standard
  is only best-effort ordered. USE INSTEAD Kinesis (order per shard) or Kafka.
- Large payloads: SQS max message is 256 KB (SNS similar). Put the blob in S3
  and send the pointer (or use the SQS Extended Client).
- Guaranteed-once delivery with side effects: at-least-once means duplicates;
  you still need idempotency keys. (SQS FIFO dedupe is within a window only.)

-----------------------------------------------------------------------------
4. WHAT TO MONITOR  (CloudWatch metrics)
-----------------------------------------------------------------------------
SQS:
- ApproximateAgeOfOldestMessage: the age of the oldest un-deleted message — the
  best "are we falling behind / stuck" signal. Rising age = backlog or a poison
  message stuck in a receive loop. This is the pager.
- ApproximateNumberOfMessagesVisible: queue depth (backlog).
- NumberOfMessagesReceived vs Deleted: a gap = messages received but not
  processed (redelivery/duplicates).
- Dead-letter queue depth (its own ApproximateNumberOfMessagesVisible): poison
  messages piling up = a downstream bug.
KINESIS:
- GetRecords.IteratorAgeMilliseconds: how far behind a consumer's iterator is —
  the Kinesis analogue of consumer lag. Rising = consumers can't keep up.
- ReadProvisionedThroughputExceeded / WriteProvisionedThroughputExceeded: you're
  hitting shard limits -> reshard (split shards) or you'll throttle.
- Per-shard IncomingBytes/Records vs the 1MB/s / 1000rec/s cap (hot-shard skew).
SNS:
- NumberOfNotificationsFailed / NumberOfNotificationsFilteredOut and delivery
  retries per subscription; a spike = a broken subscriber endpoint.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Kinesis vs SQS vs SNS — one line each."
A: Kinesis = managed sharded LOG (ordered per shard, replayable). SQS = managed
   QUEUE (pull, delete-on-ack, no replay). SNS = pub/sub fan-out (push, no store).

Q: "Explain SQS visibility timeout."
A: On receive, a message goes invisible for T seconds instead of being deleted.
   Delete it after processing to remove it; if you crash or don't delete before
   T, it becomes visible and is redelivered — at-least-once. Set T > your p99
   processing time or you'll get spurious redeliveries.

Q: "Standard vs FIFO SQS?"
A: Standard = high throughput, best-effort order, at-least-once (duplicates).
   FIFO = strict order + exactly-once within a message group + dedup window, but
   throughput-capped (~300 msg/s, 3000 with batching).

Q: "How do you fan one event out to several services durably?"
A: SNS -> SQS. Publish once to the SNS topic; subscribe one SQS queue per
   service so each gets its own durable, independently-drained copy with its own
   DLQ. (SNS alone is push-and-forget; the SQS buffer adds durability + pacing.)

Q: "How does Kinesis scale, and what's the lag metric?"
A: Throughput is per-shard; scale by resharding (split/merge). The lag metric is
   GetRecords.IteratorAgeMilliseconds.

Q: "When would you NOT use SQS?"
A: When you need replay (use Kinesis/Kafka), content-based routing/priorities
   (use RabbitMQ), or strict high-throughput ordering (FIFO is capped).

=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real AWS)
# =============================================================================
# An injectable clock drives SQS visibility-timeout redelivery deterministically
# (no real sleep). SNS fan-out pushes copies into subscribed SQS queues.


class FakeClock:
    """Deterministic clock. Time only moves when advance() is called."""

    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass
class SqsMessage:
    body: Any
    msg_id: int
    receive_count: int = 0
    invisible_until: float = 0.0   # visible when now >= invisible_until
    deleted: bool = False


class SqsQueue:
    """Models an SQS STANDARD queue with visibility-timeout redelivery and an
    optional DLQ via a redrive policy (maxReceiveCount)."""

    def __init__(self, name: str, clock: FakeClock,
                 visibility_timeout: float = 30.0,
                 dlq: Optional["SqsQueue"] = None,
                 max_receive_count: int = 5):
        self.name = name
        self._clock = clock
        self.visibility_timeout = visibility_timeout
        self.dlq = dlq
        self.max_receive_count = max_receive_count
        self._msgs: list[SqsMessage] = []
        self._next_id = 0

    def send(self, body: Any) -> int:
        msg = SqsMessage(body=body, msg_id=self._next_id)
        self._next_id += 1
        self._msgs.append(msg)
        return msg.msg_id

    def receive(self, max_messages: int = 1) -> list[SqsMessage]:
        """Return up to N VISIBLE messages, making each invisible for the
        visibility timeout and incrementing its receive count. A message whose
        receive count exceeds max_receive_count is redriven to the DLQ instead."""
        now = self._clock.now()
        out: list[SqsMessage] = []
        for msg in self._msgs:
            if msg.deleted or msg.invisible_until > now:
                continue  # deleted, or still invisible
            # Redrive poison messages to the DLQ before re-delivering.
            if self.dlq is not None and msg.receive_count >= self.max_receive_count:
                msg.deleted = True
                self.dlq.send(msg.body)
                continue
            msg.receive_count += 1
            msg.invisible_until = now + self.visibility_timeout
            out.append(msg)
            if len(out) >= max_messages:
                break
        return out

    def delete(self, msg: SqsMessage) -> None:
        """Ack: remove the message permanently."""
        msg.deleted = True

    def visible_count(self) -> int:
        now = self._clock.now()
        return sum(1 for m in self._msgs
                   if not m.deleted and m.invisible_until <= now)

    def in_flight_count(self) -> int:
        now = self._clock.now()
        return sum(1 for m in self._msgs
                   if not m.deleted and m.invisible_until > now)


class SnsTopic:
    """Models an SNS topic: publish pushes a copy to every subscribed SQS queue
    (fan-out). No storage/replay — push-and-forget into the durable SQS buffers.
    Supports simple message-attribute FILTER POLICIES like real SNS."""

    def __init__(self, name: str):
        self.name = name
        # (queue, filter_policy) — filter_policy is {attr: [allowed values]}.
        self._subs: list[tuple[SqsQueue, dict[str, list[Any]]]] = []

    def subscribe(self, queue: SqsQueue,
                  filter_policy: Optional[dict[str, list[Any]]] = None) -> None:
        self._subs.append((queue, filter_policy or {}))

    def publish(self, body: Any,
                attributes: Optional[dict[str, Any]] = None) -> list[str]:
        """Fan out to all subscribers whose filter policy matches. Returns the
        names of the queues that received a copy."""
        attributes = attributes or {}
        delivered: list[str] = []
        for queue, policy in self._subs:
            if _filter_matches(policy, attributes):
                queue.send(body)
                delivered.append(queue.name)
        return delivered


# --- Importable, deterministic helpers (unit-testable) ----------------------

def _filter_matches(policy: dict[str, list[Any]], attributes: dict[str, Any]) -> bool:
    """SNS filter policy: every attribute named in the policy must be present in
    the message and have a value in the policy's allowed list. Empty policy =
    match all. Pure function."""
    for attr, allowed in policy.items():
        if attributes.get(attr) not in allowed:
            return False
    return True


def kinesis_shard_for(partition_key: str, num_shards: int) -> int:
    """Kinesis shard placement: hash(partition_key) % shards, so the same key is
    ordered on one shard (like a Kafka partition). Stable hash -> reproducible."""
    h = int.from_bytes(hashlib.md5(partition_key.encode()).digest()[:8], "big")
    return h % num_shards


# =============================================================================
# DEMOS
# =============================================================================

def demo_sqs_visibility_timeout_redelivery() -> None:
    clock = FakeClock(start=1000.0)
    q = SqsQueue("orders", clock, visibility_timeout=30.0)
    q.send("order-1")

    # Receive -> message goes IN-FLIGHT (invisible), not deleted.
    got = q.receive()
    assert len(got) == 1 and got[0].body == "order-1"
    assert q.visible_count() == 0 and q.in_flight_count() == 1
    print("[ok] SQS receive -> message invisible (in-flight), not deleted")

    # A second worker polling NOW sees nothing (still within the timeout).
    assert q.receive() == [], "in-flight message hidden from other consumers"

    # Worker CRASHES (never deletes). Advance past the visibility timeout.
    clock.advance(31)
    assert q.visible_count() == 1, "timeout elapsed -> message visible again"
    redelivered = q.receive()
    assert redelivered[0].body == "order-1" and redelivered[0].receive_count == 2
    print("[ok] no delete before timeout -> REDELIVERED (at-least-once)")

    # This time the worker deletes it -> gone for good.
    q.delete(redelivered[0])
    clock.advance(31)
    assert q.receive() == [] and q.visible_count() == 0
    print("[ok] delete after processing -> message removed permanently")


def demo_sqs_dlq_redrive() -> None:
    clock = FakeClock(start=0.0)
    dlq = SqsQueue("orders-dlq", clock)
    q = SqsQueue("orders", clock, visibility_timeout=10.0,
                 dlq=dlq, max_receive_count=3)
    q.send("poison")

    # Receive-and-never-delete, letting the visibility timeout lapse each round.
    # After exceeding maxReceiveCount, the message is redriven to the DLQ.
    for _ in range(6):
        q.receive()          # poison keeps coming back...
        clock.advance(11)    # ...timeout lapses, it becomes visible again
    assert dlq.visible_count() == 1, "poison message redriven to DLQ"
    assert q.visible_count() == 0, "poison message left the main queue"
    print("[ok] SQS redrive: message exceeding maxReceiveCount moved to DLQ")


def demo_sns_fan_out() -> None:
    clock = FakeClock(start=0.0)
    topic = SnsTopic("order-events")
    audit_q = SqsQueue("audit", clock)
    ship_q = SqsQueue("shipping", clock)
    email_q = SqsQueue("email", clock)
    topic.subscribe(audit_q)                              # gets everything
    topic.subscribe(ship_q, filter_policy={"type": ["order.created"]})
    topic.subscribe(email_q, filter_policy={"type": ["order.created",
                                                      "order.cancelled"]})

    # Publish once -> fan out to matching queues, each its own durable copy.
    delivered = topic.publish("order-42",
                              attributes={"type": "order.created"})
    assert set(delivered) == {"audit", "shipping", "email"}
    assert audit_q.visible_count() == 1
    assert ship_q.visible_count() == 1
    assert email_q.visible_count() == 1
    print(f"[ok] SNS fan-out: one publish -> {len(delivered)} durable SQS queues")

    # A type only 'audit' (no filter) accepts; filtered subs skip it.
    delivered2 = topic.publish("order-42-updated",
                               attributes={"type": "order.updated"})
    assert delivered2 == ["audit"], "filter policies skipped shipping/email"
    print(f"[ok] SNS filter policy: 'order.updated' delivered only to {delivered2}")

    # Each queue drains INDEPENDENTLY at its own pace.
    m = audit_q.receive()
    audit_q.delete(m[0])
    assert audit_q.visible_count() == 1 and ship_q.visible_count() == 1
    print("[ok] each subscriber drains its own queue independently")


def demo_kinesis_shard_ordering() -> None:
    # Same partition key -> same shard -> ordered; different keys spread out.
    num_shards = 4
    s1 = kinesis_shard_for("user-777", num_shards)
    s2 = kinesis_shard_for("user-777", num_shards)
    assert s1 == s2, "same partition key must map to the same shard (order)"

    shards_used = {kinesis_shard_for(f"user-{i}", num_shards) for i in range(50)}
    assert len(shards_used) > 1, "distinct keys spread across shards for throughput"
    print(f"[ok] Kinesis: key->shard stable (order per shard); "
          f"50 keys spread over {len(shards_used)} shards")


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real SQS visibility timeout is enforced server-side with a receipt handle
#   per receive; delete uses that handle. There's long-polling, batching, and a
#   14-day max retention. We model visibility with an injected clock (no sleep).
# - Standard SQS is at-least-once with genuine (rare) duplicates and best-effort
#   ordering from a distributed backend; our queue is a single ordered list, so
#   duplicates only arise via the redelivery path we model.
# - Kinesis throughput limits, resharding, enhanced fan-out, and the KCL's
#   lease/checkpoint coordination are not modeled — only the key->shard mapping.
# - SNS delivers over the network with retries, delivery policies, DLQs on the
#   subscription, and message filtering on attributes; we model only fan-out +
#   a simple filter policy, synchronously.
# - FIFO queues (message groups, dedup window, exactly-once-in-group) are
#   described in the theory but not simulated here.


def main() -> None:
    print("=== Day 04: Cloud queues — Kinesis / SQS / SNS ===\n")
    demo_sqs_visibility_timeout_redelivery()
    demo_sqs_dlq_redrive()
    demo_sns_fan_out()
    demo_kinesis_shard_ordering()

    # Spot-check importable helpers.
    assert _filter_matches({}, {"type": "x"})  # empty policy matches all
    assert _filter_matches({"type": ["a", "b"]}, {"type": "b"})
    assert not _filter_matches({"type": ["a"]}, {"type": "z"})
    assert not _filter_matches({"type": ["a"]}, {})  # missing attr -> no match
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Three different tools: KINESIS = managed sharded LOG (ordered per shard,
#   replayable within retention); SQS = managed QUEUE (pull, delete-on-ack, no
#   replay); SNS = pub/sub fan-out (push, no store).
# - SQS delivery = VISIBILITY TIMEOUT: receive hides a message for T seconds
#   instead of deleting it; delete to remove; crash/no-delete before T =>
#   redelivery => at-least-once. Set T > p99 processing time. maxReceiveCount +
#   a redrive policy moves poison messages to a DLQ.
# - Standard SQS = high throughput, best-effort order, duplicates possible; FIFO
#   = strict order + exactly-once-in-group + dedupe window, throughput-capped.
# - SNS -> SQS is the durable fan-out backbone: publish once, each service gets
#   its own queue to drain at its own pace (with its own DLQ). SNS alone is
#   push-and-forget.
# - Kinesis scales per-shard (reshard to grow); its lag metric is
#   GetRecords.IteratorAgeMilliseconds. SQS's key health signal is
#   ApproximateAgeOfOldestMessage.
# - Pick Kinesis for replayable streams, SQS for work queues/buffering, SNS for
#   fan-out; drop to Kafka/Pulsar for ecosystem/multi-cloud and RabbitMQ for
#   content routing/priorities.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - AWS SQS docs, "Visibility Timeout" — how receive hides a message for T
#   seconds and redelivers on no-delete (the at-least-once model) —
#   https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html
# - AWS SQS docs, "FIFO Queues" — strict ordering, message groups, and the
#   dedup window (exactly-once-in-group) vs standard queues —
#   https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/FIFO-queues.html
# - AWS Kinesis docs, "Resharding a Stream" — splitting/merging shards to
#   scale a sharded log past the per-shard throughput cap —
#   https://docs.aws.amazon.com/streams/latest/dev/kinesis-using-sdk-java-resharding.html
# - AWS SNS docs, "Common Scenarios" — the SNS->SQS fan-out pattern giving
#   each service its own durable, independently-drained copy —
#   https://docs.aws.amazon.com/sns/latest/dg/sns-common-scenarios.html
# =============================================================================
