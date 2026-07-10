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

-----------------------------------------------------------------------------
7. THE THREE OFFSETS  (LEO, position, committed — and the high watermark)
-----------------------------------------------------------------------------
Every partition-consumer pair has THREE distinct numbers, routinely conflated:
  - LOG-END OFFSET (LEO): the offset of the next record to be WRITTEN to the
    partition. Owned by the leader broker; has nothing to do with consumers.
  - CURRENT POSITION: where a consumer will read NEXT. Lives in the consumer's
    memory; advances on every poll() before any offset is committed.
  - COMMITTED OFFSET: the last offset durably recorded for this CONSUMER GROUP
    in the internal __consumer_offsets topic.

    write path:      ... -> [LEO]                      (leader, on every append)
    read path:  [committed] .. [position] .. [LEO]      (position >= committed)
                     ^ durable,            ^ in-memory,
                       per GROUP             per consumer, lost on crash

On rebalance or restart, a consumer resumes from the COMMITTED offset, never
from its in-memory position. The gap (position - committed) at the moment of
a crash is exactly the REPROCESSING WINDOW under at-least-once (records polled
but not yet committed get redelivered) or the LOSS WINDOW under at-most-once
(if you commit before processing).

HIGH WATERMARK (HW): the highest offset that has been replicated to every ISR
member. Consumers can only read up to the HW — an un-replicated record sitting
past the HW on the leader is invisible to consumers until the ISR catches up.
So LEO on the leader can run ahead of the HW; what a consumer perceives as
"the end of the log" is the HW, not the LEO.

demo_offset_triad() below asserts that a restart without a commit rewinds
POSITION back to COMMITTED (not to LEO) and reprocesses the gap.

-----------------------------------------------------------------------------
8. PARTITION AND REPLICA STATE MACHINES  (what the controller actually drives)
-----------------------------------------------------------------------------
The CONTROLLER (a broker elected via KRaft, or historically via ZooKeeper) owns
every state transition below — brokers don't decide their own partition/replica
state unilaterally.

PARTITION state machine:
    NonExistentPartition -> NewPartition -> OnlinePartition <-> OfflinePartition
      (no partition)       (replicas        (leader elected)   (leader's broker
                             assigned,                           is down)
                             no leader yet)
  - NewPartition: replicas assigned (e.g. on topic creation), no leader yet.
  - OnlinePartition: a leader has been elected; reads/writes flow.
  - OfflinePartition: the broker hosting the leader died; no leader currently.
    A successful leader election (from the ISR, unless unclean election is
    enabled) takes it back to OnlinePartition.

REPLICA state machine:
    NewReplica -> OnlineReplica -> OfflineReplica -> NonExistentReplica
                      ^                 |
                      +-----------------+   (broker recovers -> Online again)
  - NewReplica: created on topic creation or partition reassignment; in this
    state it can ONLY take a "become follower" transition (it's not eligible to
    lead yet).
  - OnlineReplica: started and in the assigned replica set; can become leader
    OR follower from here.
  - OfflineReplica: its broker died.
  - NonExistentReplica: deleted (topic deletion / reassignment removes it).

demo_partition_state_machine() below encodes the legal edges explicitly and
asserts an illegal jump (e.g. straight to Online, or New straight to deleted)
raises — mirroring how the controller rejects transitions that skip a step.

-----------------------------------------------------------------------------
9. GROUP COORDINATOR vs GROUP LEADER  (a broker role vs a client role)
-----------------------------------------------------------------------------
These two are routinely conflated, and interviewers know it:
  - GROUP COORDINATOR: a BROKER. Chosen by hashing group.id to a partition of
    the internal __consumer_offsets topic; the broker that leads THAT partition
    is the coordinator for the group. It tracks membership, receives heartbeats,
    stores committed offsets, and TRIGGERS rebalances (new member, dead member,
    metadata change).
  - GROUP LEADER: a CONSUMER — specifically the FIRST one to JoinGroup. The
    coordinator hands the leader the full member list; the LEADER runs the
    partition-assignment strategy (client-side code!) and ships the resulting
    assignment back to the coordinator, which fans it out to every member.

THE HANDSHAKE:
    FindCoordinator -> JoinGroup -> SyncGroup -> Heartbeat (repeats)
  1. FindCoordinator: consumer asks any broker "who coordinates group X?"
  2. JoinGroup: every member joins; the coordinator designates the FIRST
     joiner as the leader and returns the member list to it (only to it).
  3. SyncGroup: the leader computes assignments and uploads them; the
     coordinator fans each member its slice; everyone downloads its own.
  4. Heartbeat: ongoing liveness; a missed heartbeat past session.timeout.ms
     makes the coordinator kick the member out and trigger a rebalance.

WHY IT MATTERS: assignment logic runs on the CLIENT (the leader), not the
broker. That's why you can ship a custom PartitionAssignor (e.g. rack-aware,
sticky, custom business logic) as a client-side dependency without touching
the broker at all — the broker never inspects or validates the assignment
math, it only stores and fans out whatever the leader computed.

demo_join_sync_group_handshake() below models both roles and asserts the
leader (not the coordinator) computes the assignment.

-----------------------------------------------------------------------------
10. PRODUCER CONFIGS THAT MATTER  (and the failure each one prevents/causes)
-----------------------------------------------------------------------------
  - linger.ms: how long to wait to accumulate a bigger batch before sending.
    Trades latency for throughput; 0 = send ASAP, higher = fewer, bigger
    requests.
  - batch.size: the per-PARTITION batch size cap (batching happens per
    partition, not per topic — a topic with many partitions needs proportionally
    more buffer.memory to batch well on all of them).
  - buffer.memory: total producer-side RAM for batches awaiting an ack. When
    full, send() BLOCKS for up to max.block.ms, then throws — a classic
    "producer stalls/throws under backpressure" symptom.
  - compression.type (none/gzip/snappy/lz4/zstd): compresses the whole BATCH,
    not each message individually — bigger batches (higher linger.ms/batch.size)
    compress better, which is why compression and batching configs interact.
  - max.request.size: hard cap on one produce request (and therefore one
    record); exceeding it throws RecordTooLargeException at the client.
  - max.in.flight.requests.per.connection: >1 lets requests queue up for
    throughput, but combined with retries it can REORDER records on a retry
    unless enable.idempotence=true, which caps it at 5 and preserves order via
    sequence numbers even with retries.
  - retries + retry.backoff.ms + delivery.timeout.ms: retries aren't unbounded —
    delivery.timeout.ms is the REAL deadline; once it elapses the producer gives
    up and fails the send, regardless of how many retries are left.

-----------------------------------------------------------------------------
11. CONSUMER CONFIGS THAT MATTER
-----------------------------------------------------------------------------
  - fetch.min.bytes + fetch.max.wait.ms: the broker WAITS until it has at least
    fetch.min.bytes to return (or fetch.max.wait.ms elapses, whichever first) —
    the classic throughput-vs-latency knob on the fetch side.
  - fetch.max.bytes (whole fetch request) vs max.partition.fetch.bytes (cap per
    partition within that request) — the request-level vs partition-level
    ceiling.
  - max.poll.records (how many records one poll() returns) and
    max.poll.interval.ms (the max time allowed BETWEEN polls). Exceed the
    interval — e.g. a slow per-record handler — and the coordinator declares the
    consumer dead and rebalances, even though the process is alive and heartbeat
    threads are fine. This is the classic "slow consumer causes endless
    rebalance" incident: the rebalance itself pauses everyone, lag spikes, the
    next poll is slower still, and it repeats.
  - session.timeout.ms vs heartbeat.interval.ms: heartbeats run on a BACKGROUND
    thread, independent of poll(). Rule of thumb: heartbeat.interval.ms <=
    session.timeout.ms / 3, so a couple of missed heartbeats don't false-trigger
    eviction.
  - enable.auto.commit + auto.commit.interval.ms: see the correctness point
    below.

IMPORTANT CORRECTNESS POINT: auto-commit is a CLIENT-SIDE periodic commit that
runs INSIDE poll() (the client checks "has auto.commit.interval.ms elapsed?" on
each poll call and commits the last-returned position if so). The BROKER NEVER
auto-advances a group's offset just because it delivered records — delivery and
commit are completely separate actions, and the offset only moves when
something (auto-commit or your own commit() call) explicitly writes to
__consumer_offsets. If you never poll again (or the process dies), a
records-batch already handed to your app can sit uncommitted forever, exactly
like the manual-commit case.

-----------------------------------------------------------------------------
12. RETRIABLE vs NON-RETRIABLE ERRORS
-----------------------------------------------------------------------------
  - RETRIABLE (the producer/consumer client retries internally, transparently,
    until delivery.timeout.ms expires): NotEnoughReplicasException (ISR below
    min.insync.replicas), NotLeaderForPartition (stale metadata after an
    election), RequestTimedOut, and plain network blips.
  - NON-RETRIABLE (fails fast to the caller — retrying can't help):
    RecordTooLargeException, InvalidConfigException, AuthorizationException,
    SerializationException. These are caller/config bugs, not transient broker
    states, so surfacing them immediately is correct.

-----------------------------------------------------------------------------
13. DURABILITY MATH  (acks, replication.factor, min.insync.replicas)
-----------------------------------------------------------------------------
With acks=all, replication.factor=N, min.insync.replicas=M:
  - You tolerate N-M broker failures and remain WRITABLE.
  - You tolerate N-1 broker failures and remain READABLE (any single surviving
    replica can still serve reads once it's elected leader).
  - If the ISR shrinks below M, the leader REJECTS writes with
    NotEnoughReplicasException — available for reads, unavailable for writes.
    That's a deliberate CP (consistency over availability) choice, not a bug.

The canonical production config is N=3, M=2, acks=all: tolerate 1 broker down
and stay writable, tolerate 2 down and stay readable.
  - acks=0: fire-and-forget, no durability guarantee at all (fastest, riskiest).
  - acks=1: leader-only ack — a leader crash before followers replicate LOSES
    the write, even though the producer got an ack.

demo_durability_math() below asserts the N-M writable tolerance and that a
write is rejected once the ISR drops below min.insync.replicas.

-----------------------------------------------------------------------------
14. SEGMENTS ON DISK  (why partition count has a real operational cost)
-----------------------------------------------------------------------------
Each partition is a DIRECTORY on the broker's disk. The log isn't one giant
file — it's split into SEGMENTS, each comprising:
  - a `.log` file (the actual records),
  - a `.index` file (offset -> byte position, for fast seeks),
  - a `.timeindex` file (timestamp -> offset, for time-based lookups/seeks).

A new segment rolls over when segment.bytes (default 1 GB) or segment.ms
(default 7 days) is hit, whichever comes first. Exactly ONE segment per
partition is ACTIVE (currently being appended to); only CLOSED segments are
eligible for deletion or compaction — you can't delete or compact the tail
you're still writing.

RETENTION (retention.ms / retention.bytes) deletes whole CLOSED segments, never
individual records — that's why lowering retention doesn't reclaim space until
an entire segment ages out, and why a single very-old record can keep a whole
segment (and everything newer in it) alive.

CONSEQUENCE (the part interviewers probe): every broker holds OPEN FILE HANDLES
for the index + data files of every segment of every partition it hosts. Total
open files scale with (partitions x segments-per-partition), so partition
count directly drives the OS ulimit -n you need to provision. "Just add more
partitions for parallelism" is not free: it also means more file handles per
broker, longer leader-election time on a broker failure (the controller has
more partitions to reassign), and more end-to-end latency (more replication
fetch requests in flight). Partition count is a capacity decision, not just a
parallelism dial.

=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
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

    def position(self, partition: int) -> int:
        """The in-memory CURRENT POSITION (next offset to read) — distinct
        from the durable committed offset. See "THE THREE OFFSETS"."""
        return self._position[partition]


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


# --- Partition & replica state machines (controller-driven) -----------------

class PartitionState(Enum):
    NON_EXISTENT = "NonExistentPartition"
    NEW = "NewPartition"
    ONLINE = "OnlinePartition"
    OFFLINE = "OfflinePartition"


_PARTITION_TRANSITIONS: dict[PartitionState, set[PartitionState]] = {
    PartitionState.NON_EXISTENT: {PartitionState.NEW},
    PartitionState.NEW: {PartitionState.ONLINE},
    PartitionState.ONLINE: {PartitionState.OFFLINE},
    PartitionState.OFFLINE: {PartitionState.ONLINE},
}


class PartitionStateMachine:
    """Models the CONTROLLER's partition state machine. Every transition is
    driven externally (by the controller); an illegal jump raises."""

    def __init__(self) -> None:
        self.state = PartitionState.NON_EXISTENT

    def transition(self, to: PartitionState) -> None:
        allowed = _PARTITION_TRANSITIONS.get(self.state, set())
        if to not in allowed:
            raise ValueError(f"illegal transition {self.state.value} -> {to.value}")
        self.state = to


class ReplicaState(Enum):
    NEW = "NewReplica"
    ONLINE = "OnlineReplica"
    OFFLINE = "OfflineReplica"
    NON_EXISTENT = "NonExistentReplica"


_REPLICA_TRANSITIONS: dict[ReplicaState, set[ReplicaState]] = {
    ReplicaState.NEW: {ReplicaState.ONLINE},
    ReplicaState.ONLINE: {ReplicaState.OFFLINE, ReplicaState.NON_EXISTENT},
    ReplicaState.OFFLINE: {ReplicaState.ONLINE, ReplicaState.NON_EXISTENT},
    ReplicaState.NON_EXISTENT: set(),
}


class ReplicaStateMachine:
    """Models the CONTROLLER's replica state machine. NewReplica can only
    become a follower (OnlineReplica) — it cannot lead or vanish directly."""

    def __init__(self) -> None:
        self.state = ReplicaState.NEW

    def transition(self, to: ReplicaState) -> None:
        allowed = _REPLICA_TRANSITIONS.get(self.state, set())
        if to not in allowed:
            raise ValueError(f"illegal transition {self.state.value} -> {to.value}")
        self.state = to


# --- Group coordinator (broker) vs group leader (client) ---------------------

@dataclass
class GroupCoordinator:
    """A BROKER role: owns membership, heartbeats, committed offsets, and
    triggers rebalances for one consumer group. It never computes an
    assignment itself — see sync_group()."""
    group_id: str
    members: list[str] = field(default_factory=list)
    leader_id: Optional[str] = None

    def join_group(self, member_id: str) -> None:
        """FindCoordinator -> JoinGroup: the FIRST joiner becomes the leader."""
        if member_id not in self.members:
            self.members.append(member_id)
        if self.leader_id is None:
            self.leader_id = member_id

    def sync_group(self, assignment_from_leader: dict[str, list[int]]) -> dict[str, list[int]]:
        """SyncGroup: fan out exactly what the LEADER computed. The coordinator
        is a dumb relay for the assignment — the strategy is client-side."""
        return assignment_from_leader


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


def demo_offset_triad() -> None:
    """LEO (next write offset), in-memory POSITION (next read offset), and
    COMMITTED offset (durable, per consumer group) are three different
    numbers. A crash without a commit rewinds POSITION back to COMMITTED —
    not to LEO — and re-delivers the gap between them."""
    topic = Topic("audit", num_partitions=1)
    for i in range(5):
        topic.produce(f"e{i}")

    group = ConsumerGroup("g1", topic)
    leo = topic.log_end_offset(0)
    assert leo == 5, "LEO = offset of the next record to be WRITTEN"

    batch = group.poll(0, max_records=3)
    assert len(batch) == 3
    assert group.position(0) == 3, "position advances on poll() (in memory)"
    assert group.committed[0] == 0, "committed offset untouched until commit()"
    assert topic.log_end_offset(0) == leo, "consuming never moves the LEO"

    # Crash BEFORE committing: position rewinds to the last COMMITTED offset.
    group.simulate_crash()
    assert group.position(0) == 0, "resumes from committed, not from position=3"

    replay = group.poll(0, max_records=3)
    assert [r.value for r in replay] == ["e0", "e1", "e2"], "the gap is re-delivered"
    group.commit(0)
    assert group.total_lag() == leo - 3 == 2, "2 records (e3,e4) never polled yet"
    print(f"[ok] offset triad: LEO={leo}, pre-crash position=3, committed=0 "
          f"-> reprocessing window=3")


def demo_partition_state_machine() -> None:
    """The CONTROLLER drives every partition/replica transition; illegal
    jumps (skipping a step) are rejected, exactly like the real controller."""
    p = PartitionStateMachine()
    assert p.state == PartitionState.NON_EXISTENT
    p.transition(PartitionState.NEW)     # replicas assigned, no leader yet
    p.transition(PartitionState.ONLINE)  # leader elected
    p.transition(PartitionState.OFFLINE)  # leader's broker died
    p.transition(PartitionState.ONLINE)  # controller elected a new leader
    print(f"[ok] partition state machine: legal path ended at {p.state.value}")

    try:
        illegal = PartitionStateMachine()
        illegal.transition(PartitionState.ONLINE)  # skip NewPartition -> illegal
        assert False, "should have raised"
    except ValueError:
        print("[ok] illegal partition transition (NonExistent -> Online) rejected")

    r = ReplicaStateMachine()
    assert r.state == ReplicaState.NEW
    r.transition(ReplicaState.ONLINE)        # started, joined the replica set
    r.transition(ReplicaState.OFFLINE)       # its broker died
    r.transition(ReplicaState.ONLINE)        # broker recovered, caught back up
    r.transition(ReplicaState.NON_EXISTENT)  # reassignment/deletion removed it
    print(f"[ok] replica state machine: legal path ended at {r.state.value}")

    try:
        illegal_r = ReplicaStateMachine()
        illegal_r.transition(ReplicaState.NON_EXISTENT)  # New can only -> Online
        assert False, "should have raised"
    except ValueError:
        print("[ok] illegal replica transition (New -> NonExistent) rejected")


def demo_join_sync_group_handshake() -> None:
    """Coordinator = a BROKER (membership/heartbeats/offsets, triggers
    rebalances). Leader = the FIRST CONSUMER to join; it runs the (client-side)
    assignment strategy and hands it to the coordinator, which fans it out."""
    coordinator = GroupCoordinator(group_id="billing")
    for member in ("c1", "c2", "c3"):
        coordinator.join_group(member)  # FindCoordinator -> JoinGroup

    assert coordinator.leader_id == "c1", "first consumer to join becomes the leader"
    assert set(coordinator.members) == {"c1", "c2", "c3"}

    # The LEADER, not the coordinator/broker, computes the assignment.
    leader_assignment = assign_partitions(3, coordinator.members)
    assert all(len(v) == 1 for v in leader_assignment.values())

    # SyncGroup: leader uploads it; coordinator fans it out unchanged.
    fanned_out = coordinator.sync_group(leader_assignment)
    assert fanned_out == leader_assignment, "coordinator relays the leader's assignment"
    print(f"[ok] JoinGroup elected leader={coordinator.leader_id}; "
          f"SyncGroup fanned out client-computed assignment: {fanned_out}")
    print("     -> assignment is CLIENT-side: ship a custom assignor, no broker change")


def demo_durability_math() -> None:
    """acks=all, replication.factor=N, min.insync.replicas=M: tolerate N-M
    broker failures and stay WRITABLE; tolerate N-1 and stay READABLE. Below
    M in-sync replicas, the leader rejects writes (NotEnoughReplicas)."""
    N, M = 3, 2
    writable_tolerance = N - M
    readable_tolerance = N - 1
    assert writable_tolerance == 1 and readable_tolerance == 2

    def can_write(isr_size: int, min_insync: int) -> bool:
        return isr_size >= min_insync

    isr_size = N
    assert can_write(isr_size, M), "full ISR -> writable"
    isr_size -= 1  # one broker failure: within N-M tolerance
    assert can_write(isr_size, M), "still writable after N-M failures"
    isr_size -= 1  # a second failure: ISR now below min.insync.replicas
    assert not can_write(isr_size, M), "NotEnoughReplicas: writes rejected"
    print(f"[ok] durability math: N={N}, M={M} -> writable tolerance="
          f"{writable_tolerance}, readable tolerance={readable_tolerance}; "
          f"ISR<{M} rejects writes but remains readable")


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
    demo_offset_triad()
    demo_partition_state_machine()
    demo_join_sync_group_handshake()
    demo_durability_math()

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
# - THREE OFFSETS matter, not one: LEO (next write), in-memory POSITION (next
#   read), and durable COMMITTED offset. A crash rewinds to COMMITTED, never to
#   POSITION — that gap is the reprocessing/loss window.
# - GROUP COORDINATOR (a broker) != GROUP LEADER (the first consumer to join):
#   the coordinator tracks membership/offsets/rebalances; the LEADER computes
#   the partition assignment client-side, which is why custom assignors need
#   no broker change.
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
# - Apache Kafka wiki, "Kafka Controller Internals" — the partition and
#   replica state machines the controller drives —
#   https://cwiki.apache.org/confluence/display/KAFKA/Kafka+Controller+Internals
# - Kafka docs, "Producer Configs" / "Consumer Configs" — linger.ms,
#   buffer.memory, delivery.timeout.ms, max.poll.interval.ms, and the rest of
#   the knobs in sections 10-11 —
#   https://kafka.apache.org/documentation/#producerconfigs
#   https://kafka.apache.org/documentation/#consumerconfigs
# =============================================================================
