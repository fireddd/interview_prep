"""
Machine Coding Exercise — Day 69: Message Queue / Kafka-Lite
Time limit: 90 minutes

Asked (in various forms) at: LinkedIn, Confluent, Databricks.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Simulate a partitioned commit-log broker IN ONE PROCESS (no real network, no
external libs). A Topic has a fixed number of PARTITIONS. A Producer sends
(key, value); the partition is chosen by hashing the key so the SAME KEY always
lands in the SAME PARTITION (per-key order). Each partition is an append-only
log with monotonic OFFSETS. Consumers belong to GROUPS; each partition is owned
by exactly one consumer in the group. Consumers poll and commit offsets;
delivery is AT-LEAST-ONCE. Different groups consume the same topic independently.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Broker.create_topic(name, num_partitions); partitions are append-only logs.
2. Producer.send(topic, key, value): partition = hash(key) % P (STABLE hashlib
   hash). Null key round-robins. Same key -> same partition, in order.
3. Partition assigns monotonic offsets 0,1,2,... on append.
4. ConsumerGroup: each partition assigned to exactly one member; balanced
   round-robin. More consumers than partitions => extra consumers idle.
5. Consumer.poll(max): next batch from assigned partitions, starting at the
   group's committed offset. commit() advances it. Re-poll before commit
   replays the same records (at-least-once).
6. Independent groups: offsets are keyed by (group, topic, partition).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
In-memory simulation only, Python 3 stdlib only (hashlib), deterministic (stable
hash), no input(), no wall-clock sleep.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add REBALANCE on consumer join/leave: subscribe/unsubscribe recomputes the
partition assignment. Committed offsets (keyed by group, not consumer) must
survive the reassignment. The log and producer must NOT change.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (Partition / Topic / Broker / Producer /
ConsumerGroup / Consumer) | extensibility & OCP (swap Partitioner, add rebalance
with zero log edits) | correctness & edge cases (per-key order, monotonic
offsets, at-least-once, independent groups, idle extra consumer, rebalance keeps
offsets) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Is message ordering global across a topic, or per-partition? Why does that
    make key-based partitioning necessary for ordering?
Q2. Why must the partitioner hash come from hashlib rather than built-in hash()?
Q3. Why is the committed-offset table keyed by (group, topic, partition) instead
    of by (consumer, topic, partition)?
Q4. How does "poll doesn't advance, commit does" produce at-least-once delivery?
Q5. When a consumer joins a group and triggers a rebalance, why don't in-flight
    committed offsets get lost or reset?

--- ANSWERS ---
A1. Ordering is PER-PARTITION only; there is no total order across partitions.
    So to keep all records for one entity in order, they must go to the same
    partition — which is exactly what hashing the key achieves (same key ->
    same partition -> single ordered log).
A2. Built-in hash() of a str is salted per process (PYTHONHASHSEED), so the same
    key could map to different partitions on different runs, breaking per-key
    ordering and reproducibility. hashlib.sha1 is stable across runs/processes.
A3. Groups must consume independently, and within a group a partition can be
    reassigned between consumers on rebalance. Keying by group ties the offset
    to the partition regardless of which consumer currently owns it, so groups
    don't interfere and reassignment resumes at the right position.
A4. poll() returns records from the committed offset but does NOT advance it;
    only commit() does. If a consumer crashes (or just re-polls) before
    committing, it re-reads the same records — at least once, never lost. (It
    could be seen more than once, hence "at least once", not "exactly once".)
A5. Because committed offsets live in the broker keyed by (group, topic,
    partition) — not by consumer. Rebalance only rewrites the in-memory
    assignment map (who owns which partition); the stored offsets are untouched,
    so the new owner resumes exactly where the old one committed.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class Record:
    key: Optional[str]
    value: Any
    offset: int


class Partition:
    def __init__(self, index: int):
        # TODO(you): index + append-only log
        raise NotImplementedError

    def append(self, key: Optional[str], value: Any) -> int:
        # TODO(you): append, return assigned offset
        raise NotImplementedError

    def read_from(self, offset: int, max_records: int) -> list[Record]:
        raise NotImplementedError


class Partitioner(ABC):
    @abstractmethod
    def partition(self, key: Optional[str], num_partitions: int) -> int: ...


class DefaultPartitioner(Partitioner):
    def partition(self, key: Optional[str], num_partitions: int) -> int:
        # TODO(you): hashlib hash % P; round-robin for null key
        raise NotImplementedError


class Broker:
    def __init__(self):
        # TODO(you): topics map + (group, topic, part)->offset table
        raise NotImplementedError

    def create_topic(self, name: str, num_partitions: int):
        raise NotImplementedError

    def committed_offset(self, group_id: str, topic: str, part: int) -> int:
        raise NotImplementedError

    def commit_offset(self, group_id: str, topic: str, part: int, offset: int) -> None:
        raise NotImplementedError


class Producer:
    def __init__(self, broker: Broker, partitioner: Optional[Partitioner] = None):
        raise NotImplementedError

    def send(self, topic: str, key: Optional[str], value: Any) -> tuple[int, int]:
        raise NotImplementedError


class ConsumerGroup:
    def __init__(self, broker: Broker, group_id: str):
        raise NotImplementedError

    def subscribe(self, consumer, topic: str) -> None:
        # TODO(you): add member, rebalance
        raise NotImplementedError

    def assigned_partitions(self, consumer_id: str) -> list[int]:
        raise NotImplementedError


class Consumer:
    def __init__(self, broker: Broker, group: ConsumerGroup, consumer_id: str):
        raise NotImplementedError

    def poll(self, max_records: int = 10) -> list[Record]:
        raise NotImplementedError

    def commit(self) -> None:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefPartition:
    def __init__(self, index: int):
        self.index = index
        self._log: list[Record] = []

    def append(self, key, value) -> int:
        off = len(self._log)
        self._log.append(Record(key, value, off))
        return off

    def read_from(self, offset, max_records) -> list[Record]:
        return self._log[offset:offset + max_records]

    def __len__(self) -> int:
        return len(self._log)


class _RefTopic:
    def __init__(self, name: str, num_partitions: int):
        if num_partitions <= 0:
            raise ValueError("num_partitions must be positive")
        self.name = name
        self.partitions = [_RefPartition(i) for i in range(num_partitions)]

    @property
    def num_partitions(self) -> int:
        return len(self.partitions)


class _RefDefaultPartitioner(Partitioner):
    def __init__(self):
        self._rr = 0

    def partition(self, key, num_partitions) -> int:
        if key is None:
            idx = self._rr % num_partitions
            self._rr += 1
            return idx
        d = hashlib.sha1(key.encode("utf-8")).digest()
        return int.from_bytes(d[:8], "big") % num_partitions


class _RefBroker:
    def __init__(self):
        self._topics: dict[str, _RefTopic] = {}
        self._committed: dict[tuple[str, str, int], int] = {}

    def create_topic(self, name, num_partitions) -> _RefTopic:
        if name in self._topics:
            raise ValueError("exists")
        t = _RefTopic(name, num_partitions)
        self._topics[name] = t
        return t

    def topic(self, name) -> _RefTopic:
        return self._topics[name]

    def committed_offset(self, group_id, topic, part) -> int:
        return self._committed.get((group_id, topic, part), 0)

    def commit_offset(self, group_id, topic, part, offset) -> None:
        k = (group_id, topic, part)
        self._committed[k] = max(self._committed.get(k, 0), offset)


class _RefProducer:
    def __init__(self, broker, partitioner=None):
        self._broker = broker
        self._partitioner = partitioner or _RefDefaultPartitioner()

    def send(self, topic_name, key, value) -> tuple[int, int]:
        t = self._broker.topic(topic_name)
        idx = self._partitioner.partition(key, t.num_partitions)
        off = t.partitions[idx].append(key, value)
        return idx, off


class _RefGroup:
    def __init__(self, broker, group_id):
        self._broker = broker
        self.group_id = group_id
        self._topic: Optional[str] = None
        self._members: list[_RefConsumer] = []
        self._assignment: dict[str, list[int]] = {}

    def subscribe(self, consumer, topic) -> None:
        if self._topic is None:
            self._topic = topic
        elif self._topic != topic:
            raise ValueError("single topic per group in scope")
        self._members.append(consumer)
        self._rebalance()

    def unsubscribe(self, consumer) -> None:
        self._members = [m for m in self._members
                         if m.consumer_id != consumer.consumer_id]
        self._rebalance()

    def _rebalance(self) -> None:
        self._assignment = {m.consumer_id: [] for m in self._members}
        if not self._members or self._topic is None:
            return
        p_count = self._broker.topic(self._topic).num_partitions
        for p in range(p_count):
            m = self._members[p % len(self._members)]
            self._assignment[m.consumer_id].append(p)

    def assigned_partitions(self, consumer_id) -> list[int]:
        return list(self._assignment.get(consumer_id, []))

    @property
    def topic(self) -> str:
        assert self._topic is not None
        return self._topic


class _RefConsumer:
    def __init__(self, broker, group, consumer_id):
        self._broker = broker
        self._group = group
        self.consumer_id = consumer_id
        self._pending: dict[int, int] = {}

    def poll(self, max_records=10) -> list[Record]:
        topic_name = self._group.topic
        topic = self._broker.topic(topic_name)
        out: list[Record] = []
        self._pending = {}
        for p in self._group.assigned_partitions(self.consumer_id):
            start = self._broker.committed_offset(self.group_id, topic_name, p)
            batch = topic.partitions[p].read_from(start, max_records)
            if batch:
                out.extend(batch)
                self._pending[p] = batch[-1].offset + 1
        return out

    def commit(self) -> None:
        topic_name = self._group.topic
        for p, nxt in self._pending.items():
            self._broker.commit_offset(self.group_id, topic_name, p, nxt)
        self._pending = {}

    @property
    def group_id(self) -> str:
        return self._group.group_id


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    broker = _RefBroker()
    broker.create_topic("orders", 3)
    producer = _RefProducer(broker)

    # per-key ordering: same key -> same partition
    sends = [("A", "add"), ("B", "add"), ("A", "checkout"),
             ("A", "pay"), ("B", "remove")]
    placement = {}
    for k, v in sends:
        part, _ = producer.send("orders", k, v)
        placement.setdefault(k, part)
        assert part == placement[k]
    a_part = broker.topic("orders").partitions[placement["A"]]
    a_vals = [r.value for r in a_part.read_from(0, 100) if r.key == "A"]
    assert a_vals == ["add", "checkout", "pay"]

    # monotonic dense offsets
    for part in broker.topic("orders").partitions:
        offs = [r.offset for r in part.read_from(0, 100)]
        assert offs == list(range(len(offs)))

    # single consumer group reads everything
    g1 = _RefGroup(broker, "billing")
    c1 = _RefConsumer(broker, g1, "c1")
    g1.subscribe(c1, "orders")
    assert sorted(g1.assigned_partitions("c1")) == [0, 1, 2]
    assert len(c1.poll(100)) == len(sends)

    # at-least-once: re-poll before commit replays
    assert len(c1.poll(100)) == len(sends)
    c1.commit()
    assert c1.poll(100) == []

    # commit advances position
    producer.send("orders", "A", "refund")
    b3 = c1.poll(100)
    assert [r.value for r in b3] == ["refund"]
    c1.commit()

    # independent groups
    g2 = _RefGroup(broker, "analytics")
    c2 = _RefConsumer(broker, g2, "c2")
    g2.subscribe(c2, "orders")
    total = sum(len(p) for p in broker.topic("orders").partitions)
    assert len(c2.poll(100)) == total

    # extra consumers idle
    g3 = _RefGroup(broker, "audit")
    cs = [_RefConsumer(broker, g3, f"a{i}") for i in range(4)]
    for c in cs:
        g3.subscribe(c, "orders")
    owners = [g3.assigned_partitions(c.consumer_id) for c in cs]
    assert sorted(sum(owners, [])) == [0, 1, 2]
    assert [] in owners

    # EXTENSION: rebalance on join preserves offsets
    g4 = _RefGroup(broker, "shipping")
    s1 = _RefConsumer(broker, g4, "s1")
    g4.subscribe(s1, "orders")
    assert len(s1.poll(100)) == total
    s1.commit()
    s2 = _RefConsumer(broker, g4, "s2")
    g4.subscribe(s2, "orders")
    p1 = set(g4.assigned_partitions("s1"))
    p2 = set(g4.assigned_partitions("s2"))
    assert p1 and p2 and not (p1 & p2) and p1 | p2 == {0, 1, 2}
    assert s1.poll(100) == [] and s2.poll(100) == []  # offsets survived
    producer.send("orders", "A", "ship")
    got = s1.poll(100) + s2.poll(100)
    assert [r.value for r in got] == ["ship"]


if __name__ == "__main__":
    tests()
    print("All tests passed.")
