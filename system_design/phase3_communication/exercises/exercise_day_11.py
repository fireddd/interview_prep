"""
Exercise — Day 11: Message Queues & Streaming (partitioned log, at-least-once)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Simulate a Kafka-style partitioned, retained log IN ONE PROCESS (no real Kafka).

  Part A — a PartitionedLog: append(value, key) routes by a STABLE hash of the
  key to one of N partitions (same key => same partition => order preserved) and
  returns (partition, offset). read_from(partition, offset, max) range-reads.

  Part B — a ConsumerGroup with a committed offset PER partition and AT-LEAST-
  ONCE semantics: process a batch, THEN commit. Model a crash before commit
  (records get REDELIVERED) and prove that an idempotent sink applies each record
  once despite duplicate delivery.

Constraints: Python 3 stdlib only, deterministic (stable hash, no salted hash()),
no input(), no real sleep.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is the difference between a QUEUE and a LOG, and why does a log let many
    independent consumers read the same stream?
Q2. Kafka guarantees ordering at what granularity — and how do you make sure a
    set of related events stays ordered?
Q3. Within one consumer group, what caps your consumer parallelism?
Q4. Contrast at-most-once vs at-least-once in terms of WHEN you commit the offset
    relative to processing, and what each risks.
Q5. "Exactly-once" — what does it actually require, and what's the practical
    recipe most systems use instead of true wire-level exactly-once?

--- ANSWERS ---
A1. A queue DELETES a message once consumed (point-to-point, per-message state);
    a log is an append-only RETAINED sequence where each consumer tracks its own
    OFFSET. Because nothing is deleted on read, many consumers (and reprocessing)
    can read the same records at their own pace within the retention window.
A2. Ordering is guaranteed only WITHIN a partition, not across partitions. Give
    related events the same PARTITION KEY so they hash to the same partition and
    stay ordered relative to each other.
A3. The number of PARTITIONS. Kafka assigns each partition to at most one
    consumer in a group, so a group can't parallelize beyond the partition count.
A4. At-most-once commits the offset BEFORE processing -> a crash loses the
    message (no dup, possible loss). At-least-once processes THEN commits -> a
    crash before commit redelivers (no loss, possible duplicates).
A5. True exactly-once needs transactions binding the write and the offset commit
    (Kafka's transactional/idempotent producer). The practical recipe is
    at-least-once DELIVERY + an IDEMPOTENT/deduped sink => exactly-once EFFECT.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass
class Record:
    offset: int
    key: Optional[str]
    value: Any


def partition_for(key: Optional[str], num_partitions: int) -> int:
    """Stable key -> partition. Same key must always map to the same partition.
    Do NOT use Python's built-in hash() (salted per process)."""
    # TODO(you): keyless -> 0; else a stable hash (e.g. FNV-1a) % num_partitions.
    raise NotImplementedError


class PartitionedLog:
    def __init__(self, num_partitions: int = 3):
        # TODO(you): a list of N empty partition lists.
        raise NotImplementedError

    def append(self, value: Any, key: Optional[str] = None) -> tuple[int, int]:
        # TODO(you): route by partition_for; offset = current length; append;
        # return (partition, offset).
        raise NotImplementedError

    def read_from(self, partition: int, offset: int, max_records: int) -> list[Record]:
        # TODO(you): slice [offset:offset+max_records].
        raise NotImplementedError

    def log_end_offset(self, partition: int) -> int:
        raise NotImplementedError


class ConsumerGroup:
    def __init__(self, name: str, log: PartitionedLog):
        # TODO(you): committed offset per partition, all starting at 0.
        raise NotImplementedError

    def poll_and_process(self, partition: int, handler: Callable[[Record], None],
                         max_records: int = 10, *, commit: bool = True) -> int:
        # TODO(you): read from committed offset; process each (handler); if commit
        # advance the offset by the number processed; return count. commit=False
        # models a crash before commit (records redelivered next poll).
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_partition_for(key: Optional[str], num_partitions: int) -> int:
    if key is None:
        return 0
    h = 2166136261
    for b in key.encode("utf-8"):
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h % num_partitions


class _RefLog:
    def __init__(self, num_partitions: int = 3):
        self.num_partitions = num_partitions
        self._p: list[list[Record]] = [[] for _ in range(num_partitions)]

    def append(self, value, key=None):
        p = _ref_partition_for(key, self.num_partitions)
        offset = len(self._p[p])
        self._p[p].append(Record(offset, key, value))
        return (p, offset)

    def read_from(self, partition, offset, max_records):
        return self._p[partition][offset:offset + max_records]

    def log_end_offset(self, partition):
        return len(self._p[partition])


class _RefGroup:
    def __init__(self, name, log):
        self.name = name
        self._log = log
        self.committed = {p: 0 for p in range(log.num_partitions)}

    def poll_and_process(self, partition, handler, max_records=10, *, commit=True):
        start = self.committed[partition]
        batch = self._log.read_from(partition, start, max_records)
        n = 0
        for rec in batch:
            handler(rec)
            n += 1
        if commit:
            self.committed[partition] = start + n
        return n


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Part A: same key -> same partition, order preserved.
    log = _RefLog(num_partitions=3)
    for i in range(5):
        log.append({"seq": i}, key="user:42")
    p = _ref_partition_for("user:42", 3)
    recs = log.read_from(p, 0, 100)
    assert [r.value["seq"] for r in recs] == [0, 1, 2, 3, 4]
    # different keys can land on different partitions; but a fixed key is stable.
    assert _ref_partition_for("user:42", 3) == p

    # Two groups each get the full stream (pub/sub across groups).
    log2 = _RefLog(num_partitions=1)
    for i in range(4):
        log2.append(f"e{i}", key="k")
    ga, gb = _RefGroup("a", log2), _RefGroup("b", log2)
    seen_a, seen_b = [], []
    ga.poll_and_process(0, lambda r: seen_a.append(r.value))
    gb.poll_and_process(0, lambda r: seen_b.append(r.value))
    assert seen_a == seen_b == ["e0", "e1", "e2", "e3"]

    # Part B: at-least-once redelivery on crash-before-commit.
    log3 = _RefLog(num_partitions=1)
    for i in range(3):
        log3.append(f"m{i}", key="k")
    g = _RefGroup("w", log3)
    delivered: list[str] = []
    g.poll_and_process(0, lambda r: delivered.append(r.value), commit=False)
    assert g.committed[0] == 0                     # not advanced
    g.poll_and_process(0, lambda r: delivered.append(r.value), commit=True)
    assert delivered == ["m0", "m1", "m2", "m0", "m1", "m2"]  # dupes
    assert g.committed[0] == 3

    # Idempotent sink -> exactly-once EFFECT despite duplicate delivery.
    log4 = _RefLog(num_partitions=1)
    for i in range(3):
        log4.append(f"m{i}", key="k")
    g2 = _RefGroup("w2", log4)
    applied: dict[str, int] = {}
    handler = lambda r: applied.__setitem__(r.value, 1)  # idempotent set
    g2.poll_and_process(0, handler, commit=False)
    g2.poll_and_process(0, handler, commit=True)
    assert applied == {"m0": 1, "m1": 1, "m2": 1}


if __name__ == "__main__":
    tests()
    print("All tests passed.")
