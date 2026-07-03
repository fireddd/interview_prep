"""
Exercise — Day 06: Apache Spark (lineage, lazy evaluation, the shuffle)

Read content/day_06_spark.py first, then do this without peeking at the reference.

=============================================================================
QUIZ (answer out loud before coding)
=============================================================================
Q1. What is lazy evaluation in Spark and why does it exist? Name the boundary
    that finally triggers execution.
Q2. Narrow vs wide dependency: give two examples of each and say which forces a
    shuffle and a new stage.
Q3. Why is reduceByKey usually far cheaper than groupByKey for the same result?
    What is "map-side combine"?
Q4. How does Spark recover a lost partition without replicating data? What bounds
    the cost of that recovery?
Q5. (NOT / MONITOR) When would you NOT use Spark (name the alternative), and what
    are the top metrics you'd watch for a slow Spark job?

--- ANSWERS ---
A1. Transformations (map/filter/flatMap/reduceByKey) only RECORD a lineage DAG;
    nothing runs until an ACTION (collect/count/save/foreach). Laziness lets the
    optimizer see and rewrite the whole plan (fuse narrow ops, push down
    filters/projections, choose join strategy) instead of materializing every
    intermediate.
A2. NARROW (one input partition -> one output partition, pipelined, no network):
    map, filter, flatMap. WIDE (many input partitions -> one output partition):
    reduceByKey, groupByKey, join, distinct — these force a SHUFFLE and start a
    new STAGE.
A3. reduceByKey does MAP-SIDE COMBINE: it pre-aggregates each partition locally
    before the shuffle, so only one partial per (partition, key) crosses the
    network. groupByKey ships EVERY value and can OOM on a hot key. Same result,
    far less shuffle.
A4. From LINEAGE: Spark recomputes the lost partition from its parent RDDs rather
    than storing replicas. cache()/persist()/checkpoint() bound recomputation by
    materializing intermediates so long lineages aren't replayed from scratch.
A5. NOT Spark for: sub-second event-time streaming (use Flink), data that fits on
    one machine (pandas/DuckDB/plain SQL), or OLTP/point lookups (a database).
    Metrics: shuffle read/write bytes & spill, DATA SKEW (per-task shuffle size /
    straggler task duration), stage/task failures & executor OOM, GC time; for
    Structured Streaming, batch duration vs trigger interval.

=============================================================================
HANDS-ON TASK — extend the simulation
=============================================================================
Build a tiny lazy RDD engine that runs the map -> shuffle -> reduce word count
and INSTRUMENTS the shuffle so you can prove map-side combine helps.

Fill in the stubs marked TODO(you). Requirements:
  * MiniRDD holds partitions (list of lists) and a shared metrics object.
  * flat_map / map are LAZY narrow transforms (record a per-partition function,
    execute nothing yet).
  * reduce_by_key(fn, num_partitions) is a LAZY wide transform (shuffle boundary).
  * collect() executes the lineage: narrow ops per partition, then for the
    shuffle do MAP-SIDE COMBINE (pre-aggregate per partition), hash-partition by
    key, and merge — updating metrics.records_pre_combine (what groupByKey would
    ship) and metrics.records_shuffled (post-combine records that cross the wire).
  * Before any action, metrics.shuffles must be 0 (laziness).
Then run this file: tests() must pass and it must exit 0.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Callable, Optional


def word_count(lines: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for line in lines:
        for w in line.split():
            counts[w] = counts.get(w, 0) + 1
    return counts


@dataclass
class Metrics:
    shuffles: int = 0
    records_pre_combine: int = 0
    records_shuffled: int = 0


class MiniRDD:
    def __init__(self, metrics: Metrics, partitions=None, parent=None,
                 op=None, shuffle=False):
        # TODO(you): store metrics, source partitions, parent, per-partition op,
        #            shuffle flag (and reduce fn / num partitions when shuffle).
        raise NotImplementedError

    def flat_map(self, fn: Callable[[Any], list]) -> "MiniRDD":
        # TODO(you): return a lazy narrow MiniRDD (record the op, run nothing).
        raise NotImplementedError

    def map(self, fn: Callable[[Any], Any]) -> "MiniRDD":
        # TODO(you): lazy narrow transform.
        raise NotImplementedError

    def reduce_by_key(self, fn: Callable[[Any, Any], Any],
                      num_partitions: int) -> "MiniRDD":
        # TODO(you): lazy WIDE transform (marks a shuffle boundary).
        raise NotImplementedError

    def collect(self) -> list:
        # TODO(you): execute lineage; narrow ops per partition; shuffle with
        #            map-side combine + hash partitioning; update metrics.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _hash_part(key: str, n: int) -> int:
    return int.from_bytes(hashlib.sha1(str(key).encode()).digest()[:4], "big") % n


class _RefRDD:
    def __init__(self, metrics: Metrics, partitions=None, parent=None,
                 op=None, shuffle=False, reduce_fn=None, num_partitions=None):
        self.metrics = metrics
        self._partitions = partitions
        self._parent = parent
        self._op = op
        self._shuffle = shuffle
        self._reduce_fn = reduce_fn
        self._num_partitions = num_partitions

    def flat_map(self, fn):
        def op(part):
            out = []
            for x in part:
                out.extend(fn(x))
            return out
        return _RefRDD(self.metrics, parent=self, op=op)

    def map(self, fn):
        return _RefRDD(self.metrics, parent=self,
                       op=lambda part: [fn(x) for x in part])

    def reduce_by_key(self, fn, num_partitions):
        return _RefRDD(self.metrics, parent=self, shuffle=True,
                       reduce_fn=fn, num_partitions=num_partitions)

    def collect(self):
        parts = self._execute()
        out = []
        for p in parts:
            out.extend(p)
        return out

    def collect_as_dict(self):
        return dict(self.collect())

    def _execute(self):
        if self._parent is None:
            return [list(p) for p in self._partitions]
        parent_parts = self._parent._execute()
        if not self._shuffle:
            return [self._op(p) for p in parent_parts]
        # WIDE: map-side combine then hash-partition then merge.
        self.metrics.shuffles += 1
        n = self._num_partitions
        buckets = [dict() for _ in range(n)]
        for part in parent_parts:
            local = {}
            for (k, v) in part:
                self.metrics.records_pre_combine += 1
                local[k] = v if k not in local else self._reduce_fn(local[k], v)
            for (k, v) in local.items():
                r = _hash_part(k, n)
                self.metrics.records_shuffled += 1
                buckets[r][k] = v if k not in buckets[r] else self._reduce_fn(buckets[r][k], v)
        return [list(b.items()) for b in buckets]


def _parallelize(metrics: Metrics, data: list, num_partitions: int) -> _RefRDD:
    parts = [[] for _ in range(num_partitions)]
    for i, item in enumerate(data):
        parts[i % num_partitions].append(item)
    return _RefRDD(metrics, partitions=parts)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    metrics = Metrics()
    lines = ["the cat sat", "the dog sat", "the cat ran"]
    rdd = (_parallelize(metrics, lines, 3)
           .flat_map(lambda l: l.split())
           .map(lambda w: (w, 1))
           .reduce_by_key(lambda a, b: a + b, 2))
    # Laziness: nothing ran yet.
    assert metrics.shuffles == 0

    result = rdd.collect_as_dict()
    assert result == word_count(lines), result
    assert result["the"] == 3 and result["cat"] == 2 and result["sat"] == 2
    assert metrics.shuffles == 1                     # one wide dependency crossed

    # Map-side combine shrinks the wire on a repeat-heavy input.
    m2 = Metrics()
    rdd2 = (_parallelize(m2, ["the the the the", "the the the the"], 2)
            .flat_map(lambda l: l.split())
            .map(lambda w: (w, 1))
            .reduce_by_key(lambda a, b: a + b, 2))
    assert rdd2.collect_as_dict() == {"the": 8}
    assert m2.records_pre_combine == 8               # groupByKey would ship 8
    assert m2.records_shuffled == 2                  # combine -> 1 per partition
    assert m2.records_shuffled < m2.records_pre_combine

    # If the learner filled the public stubs, smoke-test them too.
    try:
        m3 = Metrics()
        src = MiniRDD(m3, partitions=[["a b"], ["b c"]])
        got = dict(src.flat_map(lambda l: l.split())
                      .map(lambda w: (w, 1))
                      .reduce_by_key(lambda a, b: a + b, 2)
                      .collect())
        assert got == {"a": 1, "b": 2, "c": 1}
    except NotImplementedError:
        pass                                         # stubs not filled — ok


if __name__ == "__main__":
    tests()
    print("All tests passed.")
