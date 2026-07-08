"""
=============================================================================
Day 01 — Apache Kafka: the partitioned log everyone asks about
=============================================================================

Probed at: Confluent, Uber, LinkedIn (its birthplace), Netflix, Stripe,
DoorDash, Amazon (MSK), Datadog.

Kafka is THE headline distributed-systems technology in backend/data interviews.
It is not a queue — it is a REPLICATED, PARTITIONED, APPEND-ONLY LOG that
consumers read at their own pace by tracking a numeric OFFSET. Get the log model
right and every other question (ordering, delivery semantics, lag, rebalancing)
falls out of it.

This file SIMULATES the core mechanism in one Python process. There is no real
broker, no disk, no network. A "partition" is a Python list; an "offset" is an
index into it. The point is to make the log model, consumer-group offset
tracking, at-least-once redelivery on crash, and CONSUMER LAG concrete and
testable — not to run real Kafka.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
A TOPIC is split into P PARTITIONS. Each partition is an ordered, immutable,
append-only log of records addressed by a monotonically increasing OFFSET.
Ordering is guaranteed WITHIN a partition, never across partitions.

    Topic "orders", 3 partitions:

      P0:  [ o0 ][ o1 ][ o2 ][ o3 ]                 <- next offset = 4
             ^0    ^1    ^2    ^3
      P1:  [ o0 ][ o1 ]
      P2:  [ o0 ][ o1 ][ o2 ]

PRODUCERS choose a partition. With a key, partition = hash(key) % P, so all
records for the same key (e.g. one user_id) land on the SAME partition and stay
ordered relative to each other. No key => round-robin/sticky for throughput.

REPLICATION: each partition has one LEADER and N-1 FOLLOWERS on other brokers.
Producers and consumers only talk to the leader. Followers pull from the leader.
The ISR (In-Sync Replica set) is the leaders + followers that are caught up
within replica.lag.time.max.ms.

    acks=all + min.insync.replicas=2  =>  a write is only ACKed once it is on
    the leader AND enough ISR followers. That is the durability contract.

    Leader (P0) ---- replicates ---> Follower B (in ISR)
       |                             Follower C (in ISR)
       | if leader dies, controller elects a new leader FROM THE ISR
       v                             (an out-of-sync replica is NOT eligible
    ack to producer                   unless unclean.leader.election=true)

CONSUMER GROUPS: consumers with the same group.id share the partitions of a
topic — each partition is assigned to exactly ONE consumer in the group. That is
how Kafka scales out reads while preserving per-partition order.

    group "billing" with 2 consumers, topic with 3 partitions:
        C1 <- P0, P2      C2 <- P1
    Add a 3rd consumer -> REBALANCE -> C1<-P0, C2<-P1, C3<-P2.
    More consumers than partitions => the extras sit idle. Partition count is
    the unit of consumer parallelism.

OFFSETS & COMMIT: each group stores, per partition, the offset of the next
record to read. It is committed back to Kafka (the internal __consumer_offsets
topic). On restart/rebalance the consumer resumes from the committed offset.
  - Commit AFTER processing  => at-least-once (a crash before commit re-delivers
    already-processed records — you must be idempotent downstream).
  - Commit BEFORE processing => at-most-once (a crash loses in-flight records).

RETENTION & COMPACTION: Kafka keeps data by TIME (retention.ms) or SIZE
(retention.bytes), independent of whether anyone consumed it — that is why many
groups can replay the same log. LOG COMPACTION (cleanup.policy=compact) instead
keeps the LATEST record per key forever, turning the log into a changelog /
materializable table (this is what Kafka Streams state and Connect use).

IDEMPOTENT & EXACTLY-ONCE PRODUCER:
  - enable.idempotence=true gives each producer a PID + per-partition sequence
    number, so a retried batch is de-duplicated by the broker => no
    duplicates from producer retries (exactly-once *into* one partition).
  - TRANSACTIONS (transactional.id) let a producer write to multiple partitions
    AND commit consumer offsets atomically. Combined with
    isolation.level=read_committed on the consumer, this is Kafka's
    exactly-once-semantics (EOS) for the read-process-write loop inside Kafka.
    Note: EOS holds for Kafka->Kafka; an external side effect (charge a card)
    still needs its own idempotency key.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- High-throughput event streaming / a durable event backbone: clickstreams,
  metrics, CDC, logs, IoT — millions of events/sec, sequential I/O.
- Multiple independent consumers of the SAME stream (fan-out by replay): a
  fraud service, a warehouse loader, and a search indexer all read "orders".
- Event sourcing / a replayable source of truth: retention lets you reprocess
  history by resetting a group's offset.
- Stream processing sources/sinks (Flink, Spark, Kafka Streams, ksqlDB).
- Decoupling services with buffering that absorbs bursts and slow consumers.
- Ordering per key at scale (partition by user_id / account_id).

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (heavily tested — be honest)
-----------------------------------------------------------------------------
- You need per-MESSAGE routing, priorities, TTL, or selective ack/requeue of a
  single bad message. Kafka has none of that — a consumer can't "nack and skip"
  one record without moving its offset. USE INSTEAD: RabbitMQ / a real broker
  (AMQP) — see Day 03.
- Low-volume task/RPC-style work queues with competing consumers where you want
  a job to disappear when done. USE INSTEAD: SQS, RabbitMQ, Redis lists,
  Celery — see Day 03/04.
- Strict TOTAL ordering across all events. Kafka only orders within a partition;
  total order forces a single partition = no parallelism. USE INSTEAD: rethink
  the key, or a single-writer design.
- Request/response or very low tail-latency point-to-point messaging. Kafka
  batches for throughput; use gRPC/HTTP for RPC.
- Tiny scale where a broker is operational overkill. USE INSTEAD: a managed
  queue (SQS) or a database table as a queue.
- Very large payloads (video blobs). Put the blob in object storage (S3) and
  send the POINTER through Kafka.
- As your primary transactional database. It's a log, not a queryable store with
  secondary indexes and point lookups.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR  (the on-call dashboard — this is the "what do you alert on")
-----------------------------------------------------------------------------
- CONSUMER LAG (the 3am pager): per group+partition,
  lag = log_end_offset(partition) - committed_offset(group). Rising lag means
  consumers can't keep up (or are stuck/crash-looping) — data freshness is
  slipping. Alert on sustained lag growth, not an absolute number. Burrow /
  `kafka-consumer-groups --describe` / JMX `records-lag-max` expose it.
- UNDER-REPLICATED PARTITIONS (`UnderReplicatedPartitions`, should be 0): a
  partition whose ISR < replication factor. Sustained > 0 => a broker/replica is
  behind or down and you are one failure away from data loss.
- OFFLINE PARTITIONS (`OfflinePartitionsCount`, MUST be 0): a partition with no
  leader — producers/consumers for it are hard-down. This pages immediately.
- ISR SHRINK/EXPAND rate (`IsrShrinksPerSec`): frequent shrink/expand means
  flapping replicas (slow disk, GC pauses, network) — the warning before URP.
- REQUEST LATENCY: broker produce/fetch p99 (`RequestQueueTimeMs`,
  `LocalTimeMs`, `TotalTimeMs`). Rising latency precedes lag.
- ACTIVE CONTROLLER COUNT: must be exactly 1 across the cluster. 0 or >1 => a
  controller/metadata problem; no leader elections happen.
- BROKER DISK usage & log-flush latency: Kafka is sequential-I/O bound; a full
  or slow disk stalls the whole broker. Watch free space vs retention and
  `LogFlushRateAndTimeMs`.
- Failed produce/consume rate, and rebalance frequency (constant rebalances =
  "stop-the-world" pauses that spike lag).

-----------------------------------------------------------------------------
5. BROKER COMPARISON MATRIX  (Kafka vs Pulsar vs RabbitMQ vs SQS vs Kinesis)
-----------------------------------------------------------------------------
The "which broker?" grid. Legend: rpl = replayable; a-l = at-least-once;
eff-1 = effectively-once; FIFO-1 = exactly-once within a FIFO/dedup group.

  AXIS        KAFKA        PULSAR       RABBITMQ     SQS          KINESIS
  ----------  -----------  -----------  -----------  -----------  ----------
  MODEL       part. log    log+queue    queue/AMQP   queue(pull)  shard log
  ORDERING    per-part.    part or key  per-queue    none|FIFO    per-shard
  RETAIN/RPL  TTL, rpl     tiered, rpl  ack=gone     <=14d, no    1-365d,rpl
  THROUGHPUT  very high    very high    moderate     elastic      high
  DELIVERY    a-l (EOS*)   a-l/eff-1    a-l+confirm  a-l|FIFO-1   a-l
  BEST-FIT    event bus    multitenant  routed jobs  AWS queue    AWS stream

  * EOS = exactly-once for Kafka->Kafka read-process-write only; an external
    side effect (charge a card) still needs its own idempotency key.
Read it as: pick a LOG (Kafka/Pulsar/Kinesis) when you need replay + many
independent consumers + order-per-key at high throughput; pick a QUEUE
(RabbitMQ/SQS) when you need per-message routing/ack/priority and work
disappears once done. Pulsar blends both (queue + streaming, multi-tenant,
tiered storage); SQS/Kinesis are the managed AWS answers (see Day 04).

-----------------------------------------------------------------------------
6. INTERVIEW FRAMING  (the exact questions + crisp answers)
-----------------------------------------------------------------------------
Q: "How does Kafka guarantee ordering?"
A: Only WITHIN a partition. Produce with a key so related records share a
   partition; there is no cross-partition order. Total order needs one partition.

Q: "Exactly-once — real or marketing?"
A: Real for Kafka->Kafka via idempotent producer (PID+sequence dedup) +
   transactions + read_committed. External side effects still need their own
   idempotency key; EOS doesn't magically make a card charge exactly-once.

Q: "At-least-once vs at-most-once — where's the knob?"
A: WHEN you commit the offset. Commit after processing => at-least-once (dedupe
   downstream). Commit before => at-most-once (can drop). Auto-commit is
   at-least-once-ish and can silently reprocess or skip; prefer manual commit.

Q: "A consumer group is falling behind. Debug it."
A: Check consumer lag per partition to find hot/stuck partitions; check for
   constant rebalances; is one partition skewed by a hot key? Scale consumers up
   to (but not beyond) partition count; if you need more parallelism, add
   partitions. Check downstream (the DB the consumer writes to) — lag is usually
   a slow consumer, not a slow broker.

Q: "acks=all vs acks=1?"
A: acks=1 = leader-only ack; a leader crash before replication loses the write.
   acks=all + min.insync.replicas>=2 = ack only after the ISR has it — durable,
   at the cost of latency. It's the classic latency-vs-durability trade.

Q: "Why is my throughput bad with 50 partitions and 100 consumers?"
A: 50 consumers do work; 50 sit idle. Partitions cap consumer parallelism.

Q: "Kafka vs RabbitMQ?"
A: Log vs broker. Kafka = replayable, multi-consumer, high-throughput streaming,
   order-per-partition. Rabbit = per-message routing/ack/priority/TTL, work
   queues, complex topologies. Pick by whether you need a REPLAYABLE STREAM or a
   ROUTED QUEUE.

=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Kafka)
# =============================================================================
# A partition is a Python list of Records. An offset is an index into that list.
# A consumer group is a dict of committed offsets per partition. No broker, no
# disk, no network — just enough to make the log model behave correctly.


@dataclass
class Record:
    """One log record. `key` decides the partition; `offset` is set on append."""
    value: Any
    key: Optional[str] = None
    offset: int = -1  # assigned when appended to a partition


def partition_for_key(key: Optional[str], num_partitions: int, counter: int) -> int:
    """Kafka's partitioner, modeled.

    With a key: partition = murmur-ish(hash) % P  -> same key, same partition,
    so per-key ordering holds. We use a STABLE hashlib digest (not Python's
    salted hash()) so the mapping is reproducible across runs.

    Without a key: round-robin by a monotonic counter (real Kafka uses a
    "sticky" batcher for throughput; round-robin is a faithful-enough model).
    """
    if key is None:
        return counter % num_partitions
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % num_partitions


class Partition:
    """An append-only log. Offsets are indices; appends never overwrite."""

    def __init__(self, index: int):
        self.index = index
        self._log: list[Record] = []

    def append(self, rec: Record) -> int:
        rec.offset = len(self._log)
        self._log.append(rec)
        return rec.offset

    def read(self, offset: int) -> Optional[Record]:
        if 0 <= offset < len(self._log):
            return self._log[offset]
        return None

    def log_end_offset(self) -> int:
        """The offset that will be assigned to the NEXT append (== high water)."""
        return len(self._log)

    def __len__(self) -> int:
        return len(self._log)


class Topic:
    """A named set of partitions with a producer-side partitioner."""

    def __init__(self, name: str, num_partitions: int):
        if num_partitions <= 0:
            raise ValueError("num_partitions must be positive")
        self.name = name
        self.partitions = [Partition(i) for i in range(num_partitions)]
        self._rr_counter = 0  # for keyless round-robin

    @property
    def num_partitions(self) -> int:
        return len(self.partitions)

    def produce(self, value: Any, key: Optional[str] = None) -> tuple[int, int]:
        """Append a record; return (partition_index, offset). Models the broker
        LEADER accepting a write. Replication is modeled separately below."""
        p = partition_for_key(key, self.num_partitions, self._rr_counter)
        if key is None:
            self._rr_counter += 1
        offset = self.partitions[p].append(Record(value=value, key=key))
        return p, offset

    def log_end_offset(self, partition: int) -> int:
        return self.partitions[partition].log_end_offset()


class ConsumerGroup:
    """Tracks committed offsets per partition for one group.id.

    committed[p] = offset of the NEXT record this group should read on p.
    Two failure modes are exposed via WHEN you commit:
      poll() then commit()            -> at-least-once (crash re-delivers)
    Redelivery on crash is demonstrated by NOT committing before a simulated
    crash and re-polling from the last committed offset.
    """

    def __init__(self, group_id: str, topic: Topic):
        self.group_id = group_id
        self.topic = topic
        # Start at 0 = "earliest". Real Kafka's auto.offset.reset picks
        # earliest/latest when there is no committed offset.
        self.committed: dict[int, int] = {p: 0 for p in range(topic.num_partitions)}
        # Uncommitted read position, per partition (advances on poll).
        self._position: dict[int, int] = dict(self.committed)

    def poll(self, partition: int, max_records: int = 10) -> list[Record]:
        """Read up to max_records from the current (uncommitted) position.
        Advances the in-memory position but does NOT commit."""
        out: list[Record] = []
        pos = self._position[partition]
        for _ in range(max_records):
            rec = self.topic.partitions[partition].read(pos)
            if rec is None:
                break
            out.append(rec)
            pos += 1
        self._position[partition] = pos
        return out

    def commit(self, partition: int) -> None:
        """Commit the current position => at-least-once when called AFTER
        processing the polled records."""
        self.committed[partition] = self._position[partition]

    def simulate_crash(self) -> None:
        """A crash loses in-memory position; on restart we resume from the last
        COMMITTED offset. Records polled-but-not-committed get re-delivered."""
        self._position = dict(self.committed)

    def lag(self, partition: int) -> int:
        """CONSUMER LAG = log_end_offset - committed_offset. The single most
        important Kafka health metric."""
        return self.topic.log_end_offset(partition) - self.committed[partition]

    def total_lag(self) -> int:
        return sum(self.lag(p) for p in range(self.topic.num_partitions))


# --- Consumer-group partition assignment (rebalancing) ----------------------

def assign_partitions(num_partitions: int, consumers: list[str]) -> dict[str, list[int]]:
    """Range-ish assignment: each partition to exactly ONE consumer; extra
    consumers beyond partition count get nothing. This is the model of a
    consumer-group REBALANCE.

    Returns {consumer_id: [partition, ...]}.
    """
    assignment: dict[str, list[int]] = {c: [] for c in consumers}
    if not consumers:
        return assignment
    for p in range(num_partitions):
        owner = consumers[p % len(consumers)]
        assignment[owner].append(p)
    return assignment


# --- Idempotent producer (dedup by producer-id + sequence) ------------------

class IdempotentProducer:
    """Models enable.idempotence=true: a (producer_id, partition) sequence lets
    the broker DROP a duplicate caused by a produce retry. Same seq twice =>
    stored once."""

    def __init__(self, producer_id: str, topic: Topic):
        self.producer_id = producer_id
        self.topic = topic
        self._next_seq: dict[int, int] = {}   # partition -> next expected seq
        self._seen: dict[tuple[int, int], int] = {}  # (partition,seq) -> offset

    def send(self, value: Any, key: Optional[str], partition: int, seq: int) -> int:
        """Send with an explicit sequence number. A retry re-sends the SAME seq
        and is de-duplicated (returns the original offset, no second append)."""
        dedup_key = (partition, seq)
        if dedup_key in self._seen:
            return self._seen[dedup_key]  # duplicate retry -> broker drops it
        offset = self.topic.partitions[partition].append(Record(value, key))
        self._seen[dedup_key] = offset
        self._next_seq[partition] = seq + 1
        return offset


# =============================================================================
# DEMOS
# =============================================================================

def demo_partitioned_log_and_ordering() -> None:
    topic = Topic("orders", num_partitions=3)
    # Same key -> same partition -> ordered relative to each other.
    p_a1, _ = topic.produce("A-created", key="acct-A")
    p_a2, _ = topic.produce("A-shipped", key="acct-A")
    p_a3, _ = topic.produce("A-closed", key="acct-A")
    assert p_a1 == p_a2 == p_a3, "same key must land on one partition"

    part = topic.partitions[p_a1]
    values = [part.read(o).value for o in range(len(part))]
    assert values == ["A-created", "A-shipped", "A-closed"], "per-key order held"
    print(f"[ok] per-key ordering: acct-A -> partition {p_a1}, order preserved")

    # Different keys spread across partitions (parallelism).
    used = set()
    for k in ("u1", "u2", "u3", "u4", "u5", "u6"):
        p, _ = topic.produce(f"{k}-evt", key=k)
        used.add(p)
    assert len(used) > 1, "keys should spread across partitions"
    print(f"[ok] keys spread across {len(used)} partitions for parallelism")


def demo_consumer_group_and_lag() -> None:
    topic = Topic("clicks", num_partitions=2)
    for i in range(10):
        topic.produce(f"click-{i}", key=f"user-{i}")

    group = ConsumerGroup("analytics", topic)
    # Before consuming, lag == everything produced.
    assert group.total_lag() == 10, "lag before consuming == total records"
    print(f"[ok] initial consumer lag = {group.total_lag()} (nothing consumed)")

    # Consume + commit both partitions -> lag drains to 0.
    for p in range(topic.num_partitions):
        recs = group.poll(p, max_records=100)
        # ... process recs here ...
        group.commit(p)
    assert group.total_lag() == 0, "lag drains to 0 after commit"
    print(f"[ok] consumer lag drained to {group.total_lag()} after commit")

    # New records arrive; lag reappears until we consume again.
    topic.produce("click-late", key="user-x")
    assert group.total_lag() == 1, "new record => lag reappears"
    print(f"[ok] new produce => lag = {group.total_lag()} (freshness slipping)")


def demo_at_least_once_redelivery_on_crash() -> None:
    """The classic: process-then-crash-before-commit => the record is
    RE-DELIVERED. This is why at-least-once consumers must be idempotent."""
    topic = Topic("payments", num_partitions=1)
    for i in range(3):
        topic.produce(f"charge-{i}", key="acct-Z")

    group = ConsumerGroup("ledger", topic)
    processed: list[str] = []

    # Poll a batch, "process" it, but CRASH before committing.
    batch = group.poll(0, max_records=3)
    for rec in batch:
        processed.append(rec.value)  # side effect happened...
    group.simulate_crash()           # ...but we never committed.

    # On restart we resume from the last committed offset (0) => re-deliver.
    batch2 = group.poll(0, max_records=3)
    for rec in batch2:
        processed.append(rec.value)
    group.commit(0)

    assert processed == ["charge-0", "charge-1", "charge-2",
                         "charge-0", "charge-1", "charge-2"], processed
    # charge-0 was processed TWICE -> at-least-once, not exactly-once.
    assert processed.count("charge-0") == 2
    assert group.total_lag() == 0, "after final commit, fully caught up"
    print("[ok] crash-before-commit RE-DELIVERED records (at-least-once)")
    print("     -> downstream MUST be idempotent (dedupe by an idempotency key)")


def demo_rebalance() -> None:
    # 3 partitions, 2 consumers: one owns 2, the other owns 1.
    a = assign_partitions(3, ["c1", "c2"])
    assert sorted(sum(a.values(), [])) == [0, 1, 2], "every partition assigned once"
    assert all(len(v) >= 1 for v in a.values()), "no consumer starved (P>=C)"
    print(f"[ok] assignment (2 consumers, 3 partitions): {a}")

    # Add a 3rd consumer -> rebalance -> one partition each.
    b = assign_partitions(3, ["c1", "c2", "c3"])
    assert all(len(v) == 1 for v in b.values()), "balanced 1:1 after rebalance"
    print(f"[ok] after adding c3 (rebalance): {b}")

    # More consumers than partitions -> extras idle.
    c = assign_partitions(2, ["c1", "c2", "c3", "c4"])
    idle = [cid for cid, parts in c.items() if not parts]
    assert idle == ["c3", "c4"], "consumers beyond partition count sit idle"
    print(f"[ok] 4 consumers / 2 partitions => idle: {idle} (partitions cap parallelism)")


def demo_idempotent_producer() -> None:
    topic = Topic("txns", num_partitions=1)
    prod = IdempotentProducer("producer-1", topic)

    off1 = prod.send("debit-100", key="acct-Q", partition=0, seq=0)
    # A network hiccup makes the producer RETRY the same batch (same seq):
    off1_retry = prod.send("debit-100", key="acct-Q", partition=0, seq=0)
    off2 = prod.send("debit-200", key="acct-Q", partition=0, seq=1)

    assert off1 == off1_retry, "retry with same seq => same offset (deduped)"
    assert len(topic.partitions[0]) == 2, "duplicate retry NOT appended twice"
    assert off2 == 1
    print("[ok] idempotent producer deduped a retried batch (PID+seq) — 2 records, not 3")


def demo_log_compaction() -> None:
    """cleanup.policy=compact keeps only the LATEST value per key -> the log
    becomes a materializable changelog/table."""
    topic = Topic("account-balances", num_partitions=1)
    topic.produce("100", key="acct-A")
    topic.produce("50", key="acct-B")
    topic.produce("120", key="acct-A")   # A updated
    topic.produce("0", key="acct-A")     # A updated again

    compacted = compact_partition(topic.partitions[0])
    # Only the latest per key survives compaction.
    assert compacted == {"acct-A": "0", "acct-B": "50"}, compacted
    print(f"[ok] compaction -> latest-per-key changelog: {compacted}")


# --- Importable, deterministic helper (unit-testable) -----------------------

def compact_partition(partition: Partition) -> dict[str, Any]:
    """Materialize a compacted view: latest value per key, in log order.

    This is exactly what a Kafka Streams KTable / a compacted topic gives you.
    Pure function of the partition contents -> easy to unit test.
    """
    table: dict[str, Any] = {}
    for offset in range(len(partition)):
        rec = partition.read(offset)
        if rec is None or rec.key is None:
            continue
        table[rec.key] = rec.value  # later offset wins
    return table


def compute_lag(log_end_offset: int, committed_offset: int) -> int:
    """CONSUMER LAG helper, isolated for testing: how far behind a group is.
    lag = log_end_offset - committed_offset (never negative in a healthy group).
    """
    return max(0, log_end_offset - committed_offset)


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real partitions are segmented files on disk with an index, page-cache reads,
#   and zero-copy sendfile to the network — not a Python list. Offsets are 64-bit
#   and persist across restarts in __consumer_offsets.
# - Replication is over the network to other BROKERS; the ISR, leader election,
#   and min.insync.replicas are enforced by the controller (KRaft, or ZooKeeper
#   pre-2.8). Here replication/ISR is described, not physically modeled.
# - Rebalancing is a real protocol (eager or cooperative-sticky) with a group
#   coordinator, heartbeats, and session timeouts; our assign_partitions() is a
#   pure function that models only the resulting assignment.
# - Exactly-once uses producer transactions + read_committed across brokers; our
#   IdempotentProducer models only the PID+sequence dedup for a single partition.
# - Retention/compaction run as background threads over log segments; we compact
#   on demand. Timing, throughput, and back-pressure are all absent by design.


def main() -> None:
    print("=== Day 01: Kafka — partitioned log simulation ===\n")
    demo_partitioned_log_and_ordering()
    demo_consumer_group_and_lag()
    demo_at_least_once_redelivery_on_crash()
    demo_rebalance()
    demo_idempotent_producer()
    demo_log_compaction()

    # Spot-check the importable helpers.
    assert compute_lag(100, 40) == 60
    assert compute_lag(40, 100) == 0  # clamp: healthy groups never go negative
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Kafka is a REPLICATED PARTITIONED LOG, not a queue. Ordering is per-partition
#   only; produce with a KEY so related records share a partition and stay
#   ordered. Total order = one partition = no parallelism.
# - Consumers track an OFFSET; a CONSUMER GROUP splits partitions one-per-consumer
#   and rebalances when membership changes. Partition count caps consumer
#   parallelism — extra consumers sit idle.
# - Delivery semantics are a COMMIT-TIMING choice: commit after processing =
#   at-least-once (dedupe downstream, as the crash demo shows); commit before =
#   at-most-once. Idempotent producer + transactions + read_committed = EOS for
#   Kafka->Kafka only.
# - CONSUMER LAG (log_end_offset - committed_offset) is the headline health
#   signal; under-replicated / offline partitions, ISR shrink, request latency,
#   and broker disk are the rest of the on-call dashboard.
# - Retention keeps data by time/size regardless of consumption (that is what
#   enables replay and multi-consumer fan-out); COMPACTION keeps latest-per-key
#   and turns the log into a materializable table.
# - Reach for Kafka for high-throughput replayable streams with many consumers;
#   reach for RabbitMQ/SQS when you need per-message routing, ack/requeue,
#   priorities, or TTL.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kreps, Narkhede, Rao, "Kafka: a Distributed Messaging System for Log
#   Processing" (2011) — the original design: the partitioned log, pull
#   consumers, and offset tracking —
#   https://notes.stephenholiday.com/Kafka.pdf
# - Kafka docs, "Message Delivery Semantics" — at-least/at-most/exactly-once
#   and where the commit-timing knob actually lives —
#   https://kafka.apache.org/documentation/#semantics
# - Kafka docs, "Replication" — leaders, followers, the ISR, and how
#   acks + min.insync.replicas define the durability contract —
#   https://kafka.apache.org/documentation/#replication
# - Confluent, "Exactly-Once Semantics Are Possible: Here's How Kafka Does
#   It" — idempotent producer (PID+sequence) + transactions + read_committed —
#   https://www.confluent.io/blog/exactly-once-semantics-are-possible-heres-how-apache-kafka-does-it/
# =============================================================================
