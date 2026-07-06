"""
Exercise — Day 37: Spark Execution — stage cutting, hash exchange, lineage cost

Asked (in various forms) at: Databricks, Uber, Netflix, Amazon EMR.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the DAG scheduler's bookkeeping as pure functions:
  1. count_stages_and_shuffles(ops) — for a LINEAR plan, where the scheduler
     cuts stages.
  2. hash_partition(pairs, n) — the map side of a shuffle: route each (k, v)
     to a reducer bucket with a STABLE hash.
  3. recovery_cost(ops, num_partitions) — source partitions re-read to rebuild
     ONE lost output partition via lineage.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What exactly makes a dependency "wide", and why does it force a stage cut?
Q2. Why is the shuffle the expensive step — name the three costs a record pays.
Q3. One key owns 80% of the data. What happens to the stage, and give two fixes.
Q4. Lose one partition of a narrow chain vs after a groupByKey — recovery cost?
Q5. When is checkpointing worth paying for, given lineage is free?

--- ANSWERS ---
A1. An output partition needs data from ALL parent partitions (groupBy/join/
    repartition). Every parent task must finish and hash-route its output
    before any child task can start — a barrier, hence a new stage.
A2. Serialization + write to shuffle files, network fetch by every reducer,
    deserialization (plus sort/hash and possible disk spill on the reduce side).
A3. One reducer gets ~80% of records: a straggler task defines stage runtime
    and spills. Fixes: salt the hot key (two-phase agg), broadcast the small
    join side, or AQE skew-split (Day 38).
A4. Narrow: replay ONE source partition. After a wide dep: the lost partition
    depended on ALL parent partitions -> replay the whole map stage (unless
    shuffle files survive).
A5. Long/iterative lineage (ML loops), or expensive wide ancestors: pay eager
    I/O once to truncate lineage and cap worst-case recovery.

=============================================================================
YOUR TASK
=============================================================================
1. count_stages_and_shuffles(ops): `ops` is a linear pipeline, each op one of
   {"map", "filter", "map_values"} (narrow) or {"group_by_key", "repartition",
   "distinct"} (wide). Return (stages, shuffles): one stage per maximal narrow
   run -> stages = wide_count + 1, shuffles = wide_count.
2. hash_partition(pairs, n): return a list of n lists; (k, v) goes to bucket
   zlib.crc32(repr(k).encode()) % n, preserving input order within a bucket.
   (repr + crc32 because Python's str hash is salted per process.)
3. recovery_cost(ops, num_partitions): 1 if every op is narrow, else
   num_partitions (a wide dep anywhere means the whole source is replayed).
"""

from __future__ import annotations

import zlib

NARROW = {"map", "filter", "map_values"}
WIDE = {"group_by_key", "repartition", "distinct"}


def count_stages_and_shuffles(ops: list[str]) -> tuple[int, int]:
    # TODO(you)
    raise NotImplementedError


def hash_partition(pairs: list[tuple], n: int) -> list[list]:
    # TODO(you)
    raise NotImplementedError


def recovery_cost(ops: list[str], num_partitions: int) -> int:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_count_stages_and_shuffles(ops):
    wide = sum(1 for op in ops if op in WIDE)
    return wide + 1, wide


def _ref_hash_partition(pairs, n):
    buckets = [[] for _ in range(n)]
    for k, v in pairs:
        buckets[zlib.crc32(repr(k).encode()) % n].append((k, v))
    return buckets


def _ref_recovery_cost(ops, num_partitions):
    return num_partitions if any(op in WIDE for op in ops) else 1


# =============================================================================
# TESTS
# =============================================================================

def _run(stages_fn, part_fn, recover_fn) -> None:
    # narrow-only chain fuses into one stage
    assert stages_fn(["map", "filter", "map"]) == (1, 0)
    # the classic wordcount shape
    assert stages_fn(["map", "group_by_key", "map_values"]) == (2, 1)
    # two wide deps -> three stages
    assert stages_fn(["map", "group_by_key", "map_values", "repartition"]) == (3, 2)
    assert stages_fn([]) == (1, 0)

    pairs = [("a", 1), ("b", 2), ("a", 3), ("c", 4)]
    buckets = part_fn(pairs, 4)
    assert len(buckets) == 4
    assert sorted(kv for b in buckets for kv in b) == sorted(pairs), "nothing lost"
    # same key -> same bucket, order preserved within the bucket
    a_bucket = [b for b in buckets if ("a", 1) in b][0]
    assert [kv for kv in a_bucket if kv[0] == "a"] == [("a", 1), ("a", 3)]
    # stable across calls (process-independent hash)
    assert part_fn(pairs, 4) == buckets

    assert recover_fn(["map", "filter"], 8) == 1
    assert recover_fn(["map", "group_by_key", "map_values"], 8) == 8
    assert recover_fn([], 16) == 1


def tests() -> None:
    _run(_ref_count_stages_and_shuffles, _ref_hash_partition, _ref_recovery_cost)
    try:
        _run(count_stages_and_shuffles, hash_partition, recovery_cost)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
