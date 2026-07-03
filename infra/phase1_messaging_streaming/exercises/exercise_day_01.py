"""
Exercise — Day 01: Apache Kafka (partitioned log, consumer groups, lag)

Probed at: Confluent, Uber, LinkedIn, Netflix, Stripe.

You will (a) answer a 5-question quiz that includes a "when would you NOT use
Kafka / what would you monitor" question, then (b) extend the in-process log
simulation with a real feature: computing per-partition CONSUMER LAG for a group
and detecting a STUCK partition.

Everything is an in-process MODEL — no real broker. Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Kafka guarantees ordering at what granularity, and how do you make two
    related records stay ordered?
Q2. Delivery semantics: which knob turns at-least-once into at-most-once, and
    what does at-least-once demand of your consumer?
Q3. You have a topic with 6 partitions and a consumer group with 10 consumers.
    How many consumers actively do work, and why?
Q4. Define CONSUMER LAG and give the formula. Why is *rising* lag the alert
    rather than an absolute threshold?
Q5. (WHEN-NOT / MONITOR) Name two workloads where you'd NOT choose Kafka and
    what you'd use instead — and name the three partition-health metrics you'd
    put on the on-call dashboard.

--- ANSWERS ---
A1. Ordering is guaranteed only WITHIN a partition. Produce related records with
    the same KEY (e.g. user_id) so hash(key) % P routes them to one partition;
    there is no cross-partition ordering. Total order needs a single partition
    (and thus no consumer parallelism).
A2. WHEN you commit the offset. Commit AFTER processing = at-least-once; commit
    BEFORE processing = at-most-once. At-least-once means a crash before commit
    re-delivers already-processed records, so the consumer/downstream MUST be
    idempotent (dedupe by an idempotency key).
A3. Six consumers do work (one per partition); the other four sit idle. A
    partition is owned by exactly one consumer in the group, so partition count
    is the ceiling on consumer parallelism. To go faster, add partitions.
A4. Consumer lag = log_end_offset(partition) - committed_offset(group,partition):
    how many records the group hasn't consumed yet. Rising lag is the alert
    because a healthy pipeline has bursty-but-bounded lag; a steady RISE means
    consumers can't keep up (or are stuck/crash-looping) and freshness is
    slipping — an absolute number is workload-specific and noisy.
A5. NOT-Kafka examples: (1) per-message routing/priorities/TTL/selective
    ack-requeue -> use RabbitMQ; (2) a simple low-volume task queue that deletes
    on ack / managed with no ops -> use SQS (or RabbitMQ); (also: strict TOTAL
    ordering, RPC/request-reply, tiny scale, huge blobs). Dashboard partition
    metrics: consumer lag, under-replicated partitions (should be 0), offline
    partitions (must be 0) — plus ISR shrink rate, request p99, broker disk.

=============================================================================
HANDS-ON TASK
=============================================================================
The reference simulation gives you a Topic (list-backed partitions) and a
ConsumerGroup that commits offsets. Implement:

  1. lag_report(topic, group) -> dict[int, int]
        Per-partition lag = log_end_offset - committed_offset for the group.

  2. stuck_partitions(prev_report, curr_report, min_growth) -> list[int]
        Given two lag snapshots (partition -> lag) taken some time apart, return
        the partitions whose lag GREW by at least `min_growth` — i.e. the group
        is falling behind on them (a stuck/slow/hot partition). Sorted ascending.

Fill in the stubs, then run this file: tests() must pass and it must exit 0.
"""

from __future__ import annotations

from typing import Any, Optional


# =============================================================================
# PROVIDED SIMULATION (a model, not real Kafka) — do not edit
# =============================================================================

class Partition:
    def __init__(self) -> None:
        self._log: list[Any] = []

    def append(self, value: Any) -> int:
        self._log.append(value)
        return len(self._log) - 1

    def log_end_offset(self) -> int:
        return len(self._log)


class Topic:
    def __init__(self, name: str, num_partitions: int):
        self.name = name
        self.partitions = [Partition() for _ in range(num_partitions)]

    @property
    def num_partitions(self) -> int:
        return len(self.partitions)

    def produce(self, value: Any, partition: int) -> int:
        return self.partitions[partition].append(value)

    def log_end_offset(self, partition: int) -> int:
        return self.partitions[partition].log_end_offset()


class ConsumerGroup:
    def __init__(self, group_id: str, topic: Topic):
        self.group_id = group_id
        self.topic = topic
        self.committed: dict[int, int] = {p: 0 for p in range(topic.num_partitions)}

    def commit(self, partition: int, offset: int) -> None:
        self.committed[partition] = offset


# =============================================================================
# YOUR IMPLEMENTATION (fill in the stubs)
# =============================================================================

def lag_report(topic: Topic, group: ConsumerGroup) -> dict[int, int]:
    """Return {partition: lag} where lag = log_end_offset - committed_offset."""
    # TODO(you): compute per-partition lag for the group.
    raise NotImplementedError


def stuck_partitions(prev_report: dict[int, int],
                     curr_report: dict[int, int],
                     min_growth: int) -> list[int]:
    """Return partitions whose lag grew by >= min_growth between two snapshots,
    sorted ascending."""
    # TODO(you): compare the two lag snapshots.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_lag_report(topic: Topic, group: ConsumerGroup) -> dict[int, int]:
    return {
        p: topic.log_end_offset(p) - group.committed[p]
        for p in range(topic.num_partitions)
    }


def _ref_stuck_partitions(prev_report: dict[int, int],
                          curr_report: dict[int, int],
                          min_growth: int) -> list[int]:
    stuck = [
        p for p in curr_report
        if curr_report[p] - prev_report.get(p, 0) >= min_growth
    ]
    return sorted(stuck)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Prefer the learner's implementation, fall back to the reference so the file
    # always runs clean (the smoke test just needs exit 0).
    try:
        _lag = lag_report
        _stuck = stuck_partitions
        # Probe: if stubs still raise, use the reference.
        t0 = Topic("probe", 1)
        g0 = ConsumerGroup("g", t0)
        _lag(t0, g0)
        _stuck({0: 0}, {0: 0}, 1)
    except NotImplementedError:
        _lag = _ref_lag_report
        _stuck = _ref_stuck_partitions

    topic = Topic("orders", num_partitions=3)
    group = ConsumerGroup("billing", topic)

    # Produce: P0 gets 5, P1 gets 2, P2 gets 0.
    for _ in range(5):
        topic.produce("x", 0)
    for _ in range(2):
        topic.produce("y", 1)

    # Nothing committed yet -> lag == produced counts.
    rep0 = _lag(topic, group)
    assert rep0 == {0: 5, 1: 2, 2: 0}, rep0

    # Commit P0 fully and P1 halfway.
    group.commit(0, 5)
    group.commit(1, 1)
    rep1 = _lag(topic, group)
    assert rep1 == {0: 0, 1: 1, 2: 0}, rep1

    # Time passes, more records arrive on P1 and P2; P1 consumer is stuck.
    for _ in range(10):
        topic.produce("y", 1)  # P1 grows a lot
    topic.produce("z", 2)      # P2 grows a little
    rep2 = _lag(topic, group)
    assert rep2 == {0: 0, 1: 11, 2: 1}, rep2

    # Between rep1 and rep2: P1 lag grew 1->11 (=10), P2 grew 0->1 (=1), P0 flat.
    assert _stuck(rep1, rep2, min_growth=5) == [1]
    assert _stuck(rep1, rep2, min_growth=1) == [1, 2]
    assert _stuck(rep1, rep2, min_growth=100) == []

    # Reference sanity (independent of the learner's code path).
    assert _ref_lag_report(topic, group) == rep2
    assert _ref_stuck_partitions(rep1, rep2, 5) == [1]

    print("All tests passed.")


if __name__ == "__main__":
    tests()
