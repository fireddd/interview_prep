"""
=============================================================================
Day 11 — Message Queues & Streaming (Kafka-style logs, delivery semantics)
=============================================================================

Probed at: Confluent, Uber, Amazon, LinkedIn, Stripe, DoorDash.

Async messaging is the backbone of decoupled systems. The interviewer is
probing whether you know the difference between a QUEUE and a LOG, what
delivery guarantee you're actually promising, and how consumer groups,
partitions, offsets, and backpressure fit together. Below is the theory plus an
IN-PROCESS SIMULATION of a partitioned append-only log with consumer-group
offsets and AT-LEAST-ONCE redelivery. No real Kafka — plain Python objects
model the mechanics so every guarantee is executed, not asserted in prose.

-----------------------------------------------------------------------------
QUEUE vs LOG — THE DISTINCTION THEY WANT
-----------------------------------------------------------------------------
QUEUE (RabbitMQ, SQS): a message is DELIVERED then DELETED. One consumer gets
each message; the broker tracks per-message state (in-flight / acked). Great for
work distribution ("hand this task to one worker"). Once consumed, it's gone.

LOG (Kafka, Kinesis, Pulsar): an APPEND-ONLY, ordered, RETAINED sequence.
Messages are NOT deleted on read — they sit for a retention window. Each
consumer tracks its OWN read position (OFFSET), so many independent consumers
replay the same stream at their own pace, and you can rewind to reprocess.

    queue:  [m1][m2][m3]  -> worker pops m1, it's DELETED
    log:    [m0 m1 m2 m3 m4 ...]  <- offset A reads here, offset B reads there
                     ^A        ^B    (both keep their own cursor; nothing deleted)

+----------------+---------------------------+---------------------------+
| Aspect         | Queue (SQS/RabbitMQ)      | Log (Kafka/Kinesis)       |
+----------------+---------------------------+---------------------------+
| On read        | deleted after ack         | retained (window)         |
| Consumers      | one gets each message     | many, own offset each     |
| Ordering       | weak / not guaranteed     | total within partition    |
| Replay         | no (gone once acked)      | yes (rewind offset)       |
| Backpressure   | fills up / rejects (429)  | consumer lag grows        |
| Best for       | work distribution         | streaming, replay, fan-out|
+----------------+---------------------------+---------------------------+

-----------------------------------------------------------------------------
PARTITIONS & CONSUMER GROUPS (how a log scales + orders)
-----------------------------------------------------------------------------
A topic is split into PARTITIONS. Each partition is an independent ordered log.
- ORDER is guaranteed WITHIN a partition, NOT across partitions. Messages that
  must stay ordered share a PARTITION KEY (e.g. all events for user 42 hash to
  the same partition, so user 42's events stay in order).
- A CONSUMER GROUP is a set of consumers sharing a group offset. Kafka assigns
  each partition to AT MOST ONE consumer in the group => parallelism is capped
  at the partition count. Add a second group and it gets its OWN full copy of
  the stream (pub/sub across groups, queue within a group).

-----------------------------------------------------------------------------
PUB/SUB
-----------------------------------------------------------------------------
Publishers write to a topic; any number of subscriber groups read it
independently. Decouples producers from consumers in time and count — a producer
doesn't know or wait for who consumes. (Contrast a queue's point-to-point.)

-----------------------------------------------------------------------------
DELIVERY SEMANTICS — the trilemma
-----------------------------------------------------------------------------
AT-MOST-ONCE : ack/commit the offset BEFORE processing. If the consumer crashes
               mid-work, the message is lost. No duplicates, possible loss.
AT-LEAST-ONCE: process THEN commit. A crash after work, before commit, means
               redelivery on restart => DUPLICATES possible, no loss. This is
               the common default; make consumers IDEMPOTENT to survive dupes.
EXACTLY-ONCE : no loss AND no duplicates. Only achievable with transactions
               (Kafka's idempotent producer + transactional commit binding the
               write and the offset) or an idempotent sink + dedup. It's
               exactly-once PROCESSING/EFFECT, not magic on the wire.

+---------------+--------+-------+----------------------------------------+
| Semantic      | Dupes? | Loss? | Mechanism (offset commit vs process)   |
+---------------+--------+-------+----------------------------------------+
| At-most-once  | No     | YES   | commit/ack BEFORE work; crash loses it |
| At-least-once | YES    | No    | process THEN commit; redeliver on crash|
| Exactly-once  | No     | No    | txn: idempotent producer + txn commit  |
|  (effect)     |        |       | OR at-least-once + idempotent sink     |
+---------------+--------+-------+----------------------------------------+

+---------------+----------------------------------+---------------------+
| Semantic      | When to choose                   | Real example        |
+---------------+----------------------------------+---------------------+
| At-most-once  | metrics/telemetry; loss ok       | UDP metrics, logs   |
| At-least-once | default; sink is idempotent      | SQS, Kafka default  |
| Exactly-once  | money/billing; no dup effect     | Kafka txns, Flink   |
+---------------+----------------------------------+---------------------+

    Rule of thumb: you get exactly-once EFFECT by doing at-least-once DELIVERY
    plus idempotent/deduped processing. "Exactly once" on the network alone is
    a myth — the FLP/2-generals problem guarantees you can't have it for free.

-----------------------------------------------------------------------------
OFFSETS, BACKPRESSURE, DEAD-LETTER QUEUE
-----------------------------------------------------------------------------
OFFSET: the consumer's committed read position per partition. Commit AFTER
        processing => at-least-once; commit BEFORE => at-most-once.
BACKPRESSURE: when consumers can't keep up, LAG (log_end - committed_offset)
        grows. Because a log RETAINS, a slow consumer doesn't block producers or
        other consumers — it just falls behind and catches up (bounded by
        retention). A queue instead applies backpressure by filling up / 429ing.
DEAD-LETTER QUEUE (DLQ): a message that fails processing repeatedly (a "poison
        pill") is moved aside after N attempts so it doesn't block the partition
        forever. You alert on DLQ depth and inspect/replay them out of band.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# =============================================================================
# PARTITIONED APPEND-ONLY LOG (Kafka-style) — importable model
# =============================================================================

@dataclass
class Record:
    offset: int
    key: Optional[str]
    value: Any


def partition_for(key: Optional[str], num_partitions: int) -> int:
    """Deterministic key -> partition mapping. Same key => same partition, so
    records sharing a key preserve order. Uses a stable hash (not Python's
    salted hash()) so partition assignment is reproducible across runs."""
    if key is None:
        return 0  # keyless: pin to p0 in this model for determinism
    # FNV-1a-ish stable hash over the key's bytes.
    h = 2166136261
    for b in key.encode("utf-8"):
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h % num_partitions


class PartitionedLog:
    """A topic = N independent append-only partitions. Records are retained
    (never deleted on read). Order is guaranteed WITHIN a partition only."""

    def __init__(self, num_partitions: int = 3):
        if num_partitions <= 0:
            raise ValueError("num_partitions must be positive")
        self.num_partitions = num_partitions
        self._partitions: list[list[Record]] = [[] for _ in range(num_partitions)]

    def append(self, value: Any, key: Optional[str] = None) -> tuple[int, int]:
        """Append a record; returns (partition, offset). The offset is the
        record's position within its partition — monotonic per partition."""
        p = partition_for(key, self.num_partitions)
        offset = len(self._partitions[p])
        self._partitions[p].append(Record(offset, key, value))
        return (p, offset)

    def read_from(self, partition: int, offset: int, max_records: int) -> list[Record]:
        """Range-read up to max_records starting AT `offset` (a log seek)."""
        return self._partitions[partition][offset:offset + max_records]

    def log_end_offset(self, partition: int) -> int:
        return len(self._partitions[partition])


# =============================================================================
# CONSUMER GROUP with committed offsets + at-least-once redelivery
# =============================================================================

class DeadLetterQueue:
    def __init__(self) -> None:
        self.records: list[Record] = []

    def add(self, record: Record) -> None:
        self.records.append(record)

    def depth(self) -> int:
        return len(self.records)


class ConsumerGroup:
    """A group with a committed offset PER partition. Two groups on the same log
    each get the full stream (pub/sub); within a group each partition is owned
    once (queue-like parallelism)."""

    def __init__(self, name: str, log: PartitionedLog):
        self.name = name
        self._log = log
        # committed[p] = next offset to read (everything below is acked).
        self.committed: dict[int, int] = {p: 0 for p in range(log.num_partitions)}

    def lag(self, partition: int) -> int:
        """Backpressure signal: how far behind this group is on a partition."""
        return self._log.log_end_offset(partition) - self.committed[partition]

    def poll_and_process(self, partition: int, handler: Callable[[Record], None],
                         max_records: int = 10, *, commit: bool = True) -> int:
        """AT-LEAST-ONCE: process FIRST, then commit the offset. Returns the
        number of records successfully processed. If `commit` is False we model
        a crash BEFORE commit — the same records will be redelivered next poll.
        A handler that raises leaves the offset uncommitted (redelivery)."""
        start = self.committed[partition]
        batch = self._log.read_from(partition, start, max_records)
        processed = 0
        for rec in batch:
            handler(rec)          # do the work (may raise -> no commit)
            processed += 1
        if commit:
            self.committed[partition] = start + processed  # commit AFTER work
        return processed


def consume_at_least_once_with_dlq(
        group: ConsumerGroup, partition: int,
        handler: Callable[[Record], Any],
        dlq: DeadLetterQueue, max_attempts: int = 3,
        max_records: int = 100) -> list[Any]:
    """Drive a partition to completion with at-least-once semantics and a DLQ.

    Each record is retried up to `max_attempts`. A persistently failing record
    (poison pill) is routed to the DLQ so it doesn't block the partition, then
    the offset advances past it. Returns the list of successful results.
    Deterministic: no sleeps, retries are immediate."""
    results: list[Any] = []
    while group.committed[partition] < group._log.log_end_offset(partition):
        offset = group.committed[partition]
        batch = group._log.read_from(partition, offset, max_records)
        for rec in batch:
            ok = False
            for _ in range(max_attempts):
                try:
                    results.append(handler(rec))
                    ok = True
                    break
                except Exception:
                    continue  # transient failure -> retry (redelivery)
            if not ok:
                dlq.add(rec)   # poison pill -> DLQ, don't block the log
            group.committed[partition] = rec.offset + 1  # advance past it
    return results


# =============================================================================
# DEMOS
# =============================================================================

def demo_partition_order() -> None:
    print("== order guaranteed within a partition (via key) ==")
    log = PartitionedLog(num_partitions=3)
    # All events for user:42 share a key -> same partition -> ordered.
    for i in range(5):
        log.append({"user": "42", "seq": i}, key="user:42")
    p = partition_for("user:42", 3)
    recs = log.read_from(p, 0, 100)
    seqs = [r.value["seq"] for r in recs]
    assert seqs == [0, 1, 2, 3, 4], seqs        # strict order preserved
    print(f"[ok] user:42 -> partition {p}, seqs in order {seqs}")


def demo_pubsub_two_groups() -> None:
    print("== two consumer groups each get the FULL stream (pub/sub) ==")
    log = PartitionedLog(num_partitions=1)
    for i in range(4):
        log.append(f"event-{i}", key="k")       # all to p0
    g_analytics = ConsumerGroup("analytics", log)
    g_billing = ConsumerGroup("billing", log)
    seen_a: list[str] = []
    seen_b: list[str] = []
    g_analytics.poll_and_process(0, lambda r: seen_a.append(r.value))
    g_billing.poll_and_process(0, lambda r: seen_b.append(r.value))
    assert seen_a == seen_b == ["event-0", "event-1", "event-2", "event-3"]
    print(f"[ok] both groups read all 4 independently; offsets don't interfere")


def demo_at_least_once_redelivery() -> None:
    print("== at-least-once: crash before commit => redelivery (dupes) ==")
    log = PartitionedLog(num_partitions=1)
    for i in range(3):
        log.append(f"m{i}", key="k")
    group = ConsumerGroup("workers", log)
    delivered: list[str] = []
    # First poll processes the batch but CRASHES before committing the offset.
    group.poll_and_process(0, lambda r: delivered.append(r.value), commit=False)
    assert delivered == ["m0", "m1", "m2"]
    assert group.committed[0] == 0               # offset NOT advanced
    # Restart: same records are redelivered -> duplicates in `delivered`.
    group.poll_and_process(0, lambda r: delivered.append(r.value), commit=True)
    assert delivered == ["m0", "m1", "m2", "m0", "m1", "m2"]   # DUPES
    assert group.committed[0] == 3               # now committed
    print(f"[ok] no loss, but m0..m2 delivered twice -> consumers must dedup")


def demo_exactly_once_via_idempotent_sink() -> None:
    print("== exactly-once EFFECT = at-least-once delivery + idempotent sink ==")
    log = PartitionedLog(num_partitions=1)
    for i in range(3):
        log.append(f"m{i}", key="k")
    group = ConsumerGroup("workers", log)
    applied: dict[str, int] = {}                 # idempotent sink keyed by value

    def idempotent_handler(rec: Record) -> None:
        applied[rec.value] = applied.get(rec.value, 0) + 0  # upsert, no double
        applied[rec.value] = 1                   # setting is idempotent

    group.poll_and_process(0, idempotent_handler, commit=False)  # "crash"
    group.poll_and_process(0, idempotent_handler, commit=True)   # redelivery
    # Despite duplicate DELIVERY, each key applied exactly once.
    assert applied == {"m0": 1, "m1": 1, "m2": 1}
    print(f"[ok] duplicates delivered but sink state applied once each")


def demo_backpressure_lag() -> None:
    print("== backpressure shows up as consumer LAG, not producer blocking ==")
    log = PartitionedLog(num_partitions=1)
    for i in range(100):
        log.append(i, key="k")                   # producer never blocks
    slow = ConsumerGroup("slow", log)
    slow.poll_and_process(0, lambda r: None, max_records=10)   # only 10/100
    assert slow.committed[0] == 10
    assert slow.lag(0) == 90                      # 90 records behind
    print(f"[ok] producer wrote 100, slow consumer lag = {slow.lag(0)}")


def demo_dead_letter_queue() -> None:
    print("== poison pill routed to DLQ, partition keeps flowing ==")
    log = PartitionedLog(num_partitions=1)
    for v in ["ok1", "POISON", "ok2"]:
        log.append(v, key="k")
    group = ConsumerGroup("workers", log)
    dlq = DeadLetterQueue()

    def handler(rec: Record) -> str:
        if rec.value == "POISON":
            raise ValueError("cannot process")   # always fails
        return rec.value.upper()

    results = consume_at_least_once_with_dlq(group, 0, handler, dlq, max_attempts=3)
    assert results == ["OK1", "OK2"]             # good records processed
    assert dlq.depth() == 1                       # poison pill isolated
    assert dlq.records[0].value == "POISON"
    assert group.committed[0] == 3                # partition fully drained
    print(f"[ok] processed {results}, DLQ depth {dlq.depth()}, partition drained")


def main() -> None:
    demo_partition_order()
    demo_pubsub_two_groups()
    demo_at_least_once_redelivery()
    demo_exactly_once_via_idempotent_sink()
    demo_backpressure_lag()
    demo_dead_letter_queue()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - QUEUE deletes on consume (work distribution, per-message state); LOG retains
#   an ordered sequence and each consumer tracks its own OFFSET (replay, many
#   independent readers). Kafka is a log; SQS/RabbitMQ are queues.
# - Order holds WITHIN a partition, never across. Co-locate things that must stay
#   ordered under one PARTITION KEY. Parallelism in a group is capped by the
#   partition count; a second group gets its own full copy (pub/sub).
# - Delivery is a trilemma: at-most-once (commit-then-process, can lose),
#   at-least-once (process-then-commit, can duplicate — the common default),
#   exactly-once (needs transactions). Make consumers IDEMPOTENT.
# - Exactly-once EFFECT = at-least-once DELIVERY + idempotent/deduped sink.
#   "Exactly once on the wire" is a myth (2-generals) — the demo proves the
#   pattern: replayed duplicates, state applied once.
# - Backpressure in a log manifests as consumer LAG (log_end - committed), which
#   never blocks producers or other consumers — it just catches up within the
#   retention window. Queues instead fill up / reject.
# - A DLQ isolates poison pills after N retries so one bad message can't block a
#   partition forever; you alert on DLQ depth and replay out of band.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kreps, Narkhede & Rao, "Kafka: a Distributed Messaging System for Log
#   Processing" (2011, NetDB) — the original partitioned-log design:
#   partitions, offsets, pull consumers —
#   https://notes.stephenholiday.com/Kafka.pdf
# - Apache Kafka docs — "Message Delivery Semantics": at-most-once,
#   at-least-once, exactly-once and where the offset commit sits —
#   https://kafka.apache.org/documentation/#semantics
# - Confluent — "Exactly-Once Semantics Are Possible: Here's How Kafka
#   Does It": idempotent producer + transactional commit binding write
#   and offset —
#   https://www.confluent.io/blog/exactly-once-semantics-are-possible-heres-how-apache-kafka-does-it/
# =============================================================================
