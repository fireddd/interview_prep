"""
=============================================================================
Day 69 — Message Queue / Kafka-Lite (Machine Coding Round)
=============================================================================

Asked (in various forms) at: LinkedIn, Confluent, Databricks.

This is a 90-minute "machine coding" round. We simulate a partitioned,
consumer-group message broker (a Kafka-without-the-network) IN ONE PROCESS:
topics, partitions, producers, and consumer groups are all plain objects. There
is NO real networking and NO external library — the "distributed" behavior
(partitioning by key, per-partition ordering, consumer-group partition
assignment, independent group offsets, at-least-once redelivery, rebalance) is
modeled with objects so the design is deterministic and instant to test.

Marks are for a running demo, clean SRP-respecting classes, and being able to
bolt on the mid-round "live extension" (rebalance on join/leave) without
rewriting the log.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the core of a partitioned commit-log broker. A Topic has a fixed number of
PARTITIONS. A Producer publishes (key, value) records; the partition is chosen
by hashing the key so the SAME KEY always lands in the SAME PARTITION (per-key
ordering). Each partition is an append-only log with monotonically increasing
OFFSETS. Consumers belong to CONSUMER GROUPS; within a group each partition is
owned by exactly one consumer (partitions balanced across members). Consumers
poll records from their assigned partitions and COMMIT offsets; delivery is
AT-LEAST-ONCE (a consumer that hasn't committed re-reads from its last commit).
Different groups consume the same topic INDEPENDENTLY, each with its own offsets.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. create Topic(name, num_partitions); partitions are append-only logs.
2. Producer.send(topic, key, value): partition = partitioner(key) % P. Same key
   -> same partition, preserving per-key order. A null key round-robins.
3. Each partition assigns monotonic offsets 0,1,2,... to appended records.
4. Consumer GROUPS: each partition of a subscribed topic is assigned to exactly
   ONE consumer in the group; partitions are balanced across group members.
5. Consumer.poll(max): returns the next batch from that consumer's assigned
   partitions starting at each partition's last COMMITTED offset (per group).
6. Consumer.commit(): advances the group's committed offset for the polled
   partitions. Uncommitted polls are redelivered (at-least-once): re-poll starts
   again from the last committed offset.
7. A different group consuming the same topic has INDEPENDENT offsets — one
   group committing does not affect another.
8. The partitioner is a Strategy so key->partition mapping can be swapped.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory SIMULATION only. Python 3, standard library only. No real sockets,
  no external services — the broker, producers, and consumers are objects.
- Deterministic and unattended: no input(), no real sleep, no wall-clock reads.
  The partition hash is stable (hashlib) so key placement is reproducible.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Is ordering global or per-partition? (Per-partition only — that's why key
  routing matters; a global order across partitions is not offered by Kafka.)
- What partition does a null-key record go to? (Round-robin across partitions.)
- Is delivery at-least-once or exactly-once? (At-least-once: redelivery on an
  uncommitted poll; exactly-once/transactions are out of scope.)
- When a consumer joins or leaves a group, what happens to assignments?
  (Rebalance: partitions are re-divided across the new membership; committed
  offsets are per-partition-per-group so they survive the reassignment.)
- Can two consumers in the SAME group read the same partition? (No — at most one
  consumer per partition per group; extra consumers beyond P sit idle.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Real networking, RPC, wire protocol, broker replication/ISR, leader election.
- Persistence, log segments, retention/compaction, exactly-once transactions.
- Backpressure, consumer heartbeats/timeouts, sticky-assignor optimality.
- Thread-safety (single-threaded model; a lock is a noted extension).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Rebalance when a consumer joins or leaves the group." Enabled by the group
  owning the assignment map: subscribe/unsubscribe recomputes a round-robin
  partition split across current members. Because committed offsets are keyed by
  (group, topic, partition) — NOT by consumer — reassigned partitions resume at
  exactly the right offset. The log and producer do not change.
- (Others they might throw:) a custom partitioner Strategy; consumer lag metric
  (log end offset minus committed offset); seek(partition, offset).

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Partition (log), Topic, Partitioner, Broker, Producer,
  ConsumerGroup, Consumer each own one concern.
- Extensibility & OCP: a new Partitioner or a rebalance needs zero log edits.
- Correctness & edge cases: per-key ordering within a partition, monotonic
  offsets, independent group offsets, at-least-once redelivery, commit advances,
  rebalance preserves offsets, more consumers than partitions => idle consumer.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Record                     — (key, value, offset) once appended.
  Partition                  — append-only list; hands out monotonic offsets.
  Topic                      — fixed list of Partitions.
  Partitioner (Strategy)     — key -> partition index; hashlib default + RR.
  Broker                     — owns topics + the offset table; the facade.
  Producer                   — send(topic, key, value) via the partitioner.
  ConsumerGroup              — membership + partition assignment + offsets view.
  Consumer                   — poll()/commit() against its assigned partitions.

Offset table key: (group_id, topic, partition) -> next offset to read. Keyed by
GROUP, not consumer, so groups are independent and rebalances preserve position.

Patterns & why:
  Strategy            — partitioner swapped without touching producer/log (OCP).
  Facade              — Broker is the single surface over topics + offsets.
  Append-only log     — offsets are just list indices; ordering is intrinsic.
  Consumer group      — assignment map decouples "who reads" from "what's stored"
                        so join/leave rebalances without moving data.

TIME BUDGET (90 min):
  10 read/clarify + sketch log/offset model
  15 Record + Partition (append, monotonic offsets) + Topic
  15 Partitioner Strategy (hash + round-robin) + Producer.send
  25 Broker offset table + ConsumerGroup assignment + Consumer poll/commit
  10 at-least-once redelivery + independent-group offsets
  15 main() demo + asserts + rebalance live extension
=============================================================================
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional


# --- Record + Partition (append-only log) -----------------------------------

@dataclass(frozen=True)
class Record:
    key: Optional[str]
    value: Any
    offset: int  # position in its partition; assigned on append


class Partition:
    """An append-only log. Offsets are list indices, so they are monotonic and
    dense by construction. SRP: pure storage + offset assignment.
    """

    def __init__(self, index: int):
        self.index = index
        self._log: list[Record] = []

    def append(self, key: Optional[str], value: Any) -> int:
        offset = len(self._log)
        self._log.append(Record(key, value, offset))
        return offset

    def read_from(self, offset: int, max_records: int) -> list[Record]:
        """Records at [offset, offset+max) that currently exist."""
        return self._log[offset:offset + max_records]

    def end_offset(self) -> int:
        """Offset the next appended record will get (== current length)."""
        return len(self._log)

    def __len__(self) -> int:
        return len(self._log)


# --- Topic ------------------------------------------------------------------

class Topic:
    def __init__(self, name: str, num_partitions: int):
        if num_partitions <= 0:
            raise ValueError("num_partitions must be positive")
        self.name = name
        self.partitions = [Partition(i) for i in range(num_partitions)]

    @property
    def num_partitions(self) -> int:
        return len(self.partitions)


# --- Partitioner (Strategy) -------------------------------------------------

class Partitioner(ABC):
    """Maps a record key to a partition index. Swapping this changes placement
    without touching the producer or the log (OCP).
    """

    @abstractmethod
    def partition(self, key: Optional[str], num_partitions: int) -> int: ...


class DefaultPartitioner(Partitioner):
    """Stable hash of the key modulo P; round-robin for null keys.

    Uses hashlib so the SAME KEY always maps to the SAME PARTITION across runs
    (per-key ordering) rather than the salted built-in hash().
    """

    def __init__(self):
        self._rr = 0  # round-robin cursor for null-key records

    def partition(self, key: Optional[str], num_partitions: int) -> int:
        if key is None:
            idx = self._rr % num_partitions
            self._rr += 1
            return idx
        digest = hashlib.sha1(key.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big") % num_partitions


# --- Broker (facade over topics + the offset table) -------------------------

class Broker:
    """Owns topics and the committed-offset table.

    Offset table is keyed by (group_id, topic, partition) -> next offset to
    read. Keying by GROUP (not consumer) makes groups independent and lets a
    rebalance reassign a partition without losing its position.
    """

    def __init__(self):
        self._topics: dict[str, Topic] = {}
        # (group_id, topic, partition_index) -> next offset to consume
        self._committed: dict[tuple[str, str, int], int] = {}

    # -- topic management ----------------------------------------------------

    def create_topic(self, name: str, num_partitions: int) -> Topic:
        if name in self._topics:
            raise ValueError(f"topic {name} exists")
        topic = Topic(name, num_partitions)
        self._topics[name] = topic
        return topic

    def topic(self, name: str) -> Topic:
        return self._topics[name]

    # -- offset table --------------------------------------------------------

    def committed_offset(self, group_id: str, topic: str, part: int) -> int:
        return self._committed.get((group_id, topic, part), 0)

    def commit_offset(self, group_id: str, topic: str, part: int,
                      offset: int) -> None:
        key = (group_id, topic, part)
        # Never move a committed offset backwards.
        self._committed[key] = max(self._committed.get(key, 0), offset)


# --- Producer ---------------------------------------------------------------

class Producer:
    """Publishes (key, value) records, choosing the partition via the Strategy."""

    def __init__(self, broker: Broker, partitioner: Optional[Partitioner] = None):
        self._broker = broker
        self._partitioner = partitioner or DefaultPartitioner()

    def send(self, topic_name: str, key: Optional[str], value: Any) -> tuple[int, int]:
        """Append to the key's partition. Returns (partition_index, offset)."""
        topic = self._broker.topic(topic_name)
        idx = self._partitioner.partition(key, topic.num_partitions)
        offset = topic.partitions[idx].append(key, value)
        return idx, offset


# --- Consumer group + consumer ----------------------------------------------

class ConsumerGroup:
    """Membership + partition assignment for one topic subscription.

    Each partition of the subscribed topic is assigned to exactly one member;
    partitions are balanced round-robin across members. Rebalance on join/leave
    just recomputes this map — committed offsets live in the Broker, keyed by
    group, so they survive reassignment.
    """

    def __init__(self, broker: Broker, group_id: str):
        self._broker = broker
        self.group_id = group_id
        self._topic: Optional[str] = None
        self._members: list[Consumer] = []
        # consumer_id -> list of partition indices it owns
        self._assignment: dict[str, list[int]] = {}

    def subscribe(self, consumer: Consumer, topic: str) -> None:
        if self._topic is None:
            self._topic = topic
        elif self._topic != topic:
            raise ValueError("this group is bound to a single topic in scope")
        self._members.append(consumer)
        self._rebalance()

    def unsubscribe(self, consumer: Consumer) -> None:
        self._members = [m for m in self._members if m.consumer_id != consumer.consumer_id]
        self._rebalance()

    def _rebalance(self) -> None:
        """Round-robin partitions across current members. Extra members idle."""
        self._assignment = {m.consumer_id: [] for m in self._members}
        if not self._members or self._topic is None:
            return
        num_parts = self._broker.topic(self._topic).num_partitions
        for p in range(num_parts):
            member = self._members[p % len(self._members)]
            self._assignment[member.consumer_id].append(p)

    def assigned_partitions(self, consumer_id: str) -> list[int]:
        return list(self._assignment.get(consumer_id, []))

    @property
    def topic(self) -> str:
        assert self._topic is not None
        return self._topic


class Consumer:
    """Polls and commits against its group-assigned partitions."""

    def __init__(self, broker: Broker, group: ConsumerGroup, consumer_id: str):
        self._broker = broker
        self._group = group
        self.consumer_id = consumer_id
        # partition -> offset of the last uncommitted poll's end (for commit())
        self._pending: dict[int, int] = {}

    def poll(self, max_records: int = 10) -> list[Record]:
        """Read the next batch from each assigned partition, starting at the
        group's committed offset. Does NOT advance committed state — that needs
        commit(). Re-polling before commit yields the SAME records (at-least-once).
        """
        topic_name = self._group.topic
        topic = self._broker.topic(topic_name)
        out: list[Record] = []
        self._pending = {}
        for p in self._group.assigned_partitions(self.consumer_id):
            start = self._broker.committed_offset(self.group_id, topic_name, p)
            batch = topic.partitions[p].read_from(start, max_records)
            if batch:
                out.extend(batch)
                # remember the next offset to commit for this partition
                self._pending[p] = batch[-1].offset + 1
        return out

    def commit(self) -> None:
        """Advance the group's committed offset past the last polled batch."""
        topic_name = self._group.topic
        for p, next_off in self._pending.items():
            self._broker.commit_offset(self.group_id, topic_name, p, next_off)
        self._pending = {}

    @property
    def group_id(self) -> str:
        return self._group.group_id


# --- Demo -------------------------------------------------------------------

def main() -> None:
    broker = Broker()
    broker.create_topic("orders", num_partitions=3)
    producer = Producer(broker)

    # ---- Per-key ordering: same key -> same partition, in order ------------
    # Send several records for two keys interleaved.
    sends = [
        ("cart-A", "add"), ("cart-B", "add"),
        ("cart-A", "checkout"), ("cart-A", "pay"),
        ("cart-B", "remove"),
    ]
    placements = {}
    for key, val in sends:
        part, _off = producer.send("orders", key, val)
        placements.setdefault(key, part)
        # every record for a key must land in that key's one partition
        assert part == placements[key]
    # Within cart-A's partition, its records appear in send order.
    a_part = broker.topic("orders").partitions[placements["cart-A"]]
    a_vals = [r.value for r in a_part.read_from(0, 100) if r.key == "cart-A"]
    assert a_vals == ["add", "checkout", "pay"]
    print("[ok] per-key ordering within a partition")

    # ---- Monotonic offsets -------------------------------------------------
    for part in broker.topic("orders").partitions:
        offs = [r.offset for r in part.read_from(0, 100)]
        assert offs == list(range(len(offs)))  # dense 0..n-1, monotonic
    print("[ok] monotonic dense offsets")

    # ---- Consumer group: one consumer reads all partitions -----------------
    g1 = ConsumerGroup(broker, "billing")
    c1 = Consumer(broker, g1, "c1")
    g1.subscribe(c1, "orders")
    assert sorted(g1.assigned_partitions("c1")) == [0, 1, 2]  # owns all 3
    batch = c1.poll(max_records=100)
    assert len(batch) == len(sends)                            # sees every record
    print("[ok] single-consumer group reads all partitions")

    # ---- At-least-once: re-poll before commit yields SAME records ----------
    batch_again = c1.poll(max_records=100)
    assert len(batch_again) == len(sends)                      # redelivered
    c1.commit()                                                # now advance
    assert c1.poll(max_records=100) == []                      # caught up
    print("[ok] at-least-once redelivery until commit")

    # ---- Commit advances the position --------------------------------------
    producer.send("orders", "cart-A", "refund")               # new record
    batch3 = c1.poll(max_records=100)
    assert [r.value for r in batch3] == ["refund"]             # only the new one
    c1.commit()
    print("[ok] commit advances position")

    # ---- Independent groups: analytics has its own offsets -----------------
    g2 = ConsumerGroup(broker, "analytics")
    c2 = Consumer(broker, g2, "c2")
    g2.subscribe(c2, "orders")
    # analytics starts at 0 and sees the FULL history, unaffected by billing.
    all_records = c2.poll(max_records=100)
    total = sum(len(p) for p in broker.topic("orders").partitions)
    assert len(all_records) == total
    print("[ok] independent group offsets")

    # ---- More consumers than partitions => extra consumer idle -------------
    g3 = ConsumerGroup(broker, "audit")
    a1 = Consumer(broker, g3, "a1")
    a2 = Consumer(broker, g3, "a2")
    a3 = Consumer(broker, g3, "a3")
    a4 = Consumer(broker, g3, "a4")   # 4 consumers, 3 partitions
    for c in (a1, a2, a3, a4):
        g3.subscribe(c, "orders")
    owners = [g3.assigned_partitions(c.consumer_id) for c in (a1, a2, a3, a4)]
    assert sorted(sum(owners, [])) == [0, 1, 2]     # every partition owned once
    assert [] in owners                             # at least one idle consumer
    print("[ok] extra consumers sit idle (<=1 consumer per partition)")

    # ---- LIVE EXTENSION: rebalance on join preserves offsets ---------------
    g4 = ConsumerGroup(broker, "shipping")
    s1 = Consumer(broker, g4, "s1")
    g4.subscribe(s1, "orders")
    assert sorted(g4.assigned_partitions("s1")) == [0, 1, 2]
    first = s1.poll(max_records=100)
    assert len(first) == total
    s1.commit()                                     # s1 commits all partitions
    # A second consumer joins -> rebalance splits partitions across s1 and s2.
    s2 = Consumer(broker, g4, "s2")
    g4.subscribe(s2, "orders")
    p_s1 = set(g4.assigned_partitions("s1"))
    p_s2 = set(g4.assigned_partitions("s2"))
    assert p_s1 and p_s2 and not (p_s1 & p_s2)       # split, no overlap
    assert p_s1 | p_s2 == {0, 1, 2}                  # all partitions covered
    # Committed offsets survived the rebalance: both resume with nothing pending.
    assert s1.poll(max_records=100) == []
    assert s2.poll(max_records=100) == []
    # New records go only to whichever member now owns that partition.
    producer.send("orders", "cart-A", "ship")        # goes to cart-A's partition
    got = s1.poll(max_records=100) + s2.poll(max_records=100)
    assert [r.value for r in got] == ["ship"]
    print("[ok] rebalance on join preserves committed offsets")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Ordering is PER-PARTITION, not global. Routing a key to a fixed partition
#   (stable hashlib hash % P) is what preserves per-key order; that is the whole
#   reason partitioning-by-key exists. A null key round-robins for balance.
# - A partition is just an append-only list; offsets are indices, so they are
#   monotonic and dense for free. "Consuming" is reading from an offset — the
#   broker stores no per-consumer read state, only committed offsets.
# - The offset table is keyed by (GROUP, topic, partition), never by consumer.
#   That single decision buys independent group cursors AND rebalance-safety:
#   reassigning a partition to another consumer resumes at the right offset.
# - At-least-once falls out of "poll doesn't advance, commit does": re-polling
#   before commit replays the same records; exactly-once would need transactions
#   (out of scope). Commit only moves offsets forward (max), never backward.
# - Consumer-group assignment decouples "who reads" from "what's stored", so a
#   join/leave rebalance is a pure recompute of a map — the log and producer are
#   closed for modification. Partitioner is a Strategy for the same OCP reason.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kafka docs: Design — the partitioned commit-log design you're rebuilding
#   in-process —
#   https://kafka.apache.org/documentation/#design
# - Kafka docs: Consumers & consumer groups — offset tracking and group
#   rebalancing semantics —
#   https://kafka.apache.org/documentation/#intro_consumers
# =============================================================================
