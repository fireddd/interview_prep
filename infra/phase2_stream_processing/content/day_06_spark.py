"""
=============================================================================
Day 06 — Apache Spark: Lineage, Lazy Evaluation & the Shuffle
=============================================================================

Probed at: Databricks, Netflix, Uber, LinkedIn, Amazon, Stripe.

Spark is the reference answer for "distributed BATCH (and micro-batch) data
processing at high throughput." This file SIMULATES its core mechanisms IN ONE
PROCESS — there is no real cluster, no Tungsten, no network. A tiny lazy RDD
engine models LINEAGE (the DAG), LAZY EVALUATION (nothing runs until an action),
the SHUFFLE (wide dependency that repartitions by key across the network), and
STAGES (split at shuffle boundaries). The classic map -> shuffle -> reduce word
count is run end to end with the shuffle cost made visible. Python cannot run
the real engine; it runs the *mechanism*.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Spark's core abstraction is the RDD (Resilient Distributed Dataset): an
immutable, partitioned collection. You build a LINEAGE of transformations; the
driver turns it into a DAG and only executes on an ACTION.

  a) LAZY EVALUATION. Transformations (map, filter, flatMap, reduceByKey) are
     RECORDED, not run. Nothing computes until an ACTION (collect, count, save)
     forces it. This lets the optimizer fuse and reorder work.

        rdd.flatMap(split).map(->(w,1)).reduceByKey(add)   # builds a DAG
        rdd....collect()                                    # NOW it runs

  b) LINEAGE = FAULT TOLERANCE. Each RDD remembers how it was derived from its
     parents. Lose a partition? Recompute it from lineage instead of replicating
     data. (Long lineages are truncated with checkpoint()/cache().)

  c) NARROW vs WIDE DEPENDENCIES.
        NARROW: each output partition depends on ONE input partition
                (map, filter, flatMap) -> pipelined, no network.
        WIDE  : an output partition depends on MANY input partitions
                (reduceByKey, groupByKey, join) -> requires a SHUFFLE.

  d) THE SHUFFLE. A wide dependency repartitions data by key: every mapper
     writes its records into per-reducer buckets (shuffle write to disk), and
     every reducer pulls its bucket from every mapper across the network
     (shuffle read). It is the most expensive thing Spark does — disk + network
     + serialization + sort. MAP-SIDE COMBINE (reduceByKey pre-aggregates per
     partition before the shuffle) shrinks what crosses the wire; groupByKey
     does NOT and ships everything -> prefer reduceByKey.

        map stage                 shuffle                reduce stage
        [p0] (the,1)(cat,1) --+       +--> [r0] the:2
        [p1] (the,1)(dog,1) --+-> hash(key)%R -+--> [r1] cat:1 dog:1
              map-side combine     network

  e) STAGES. The DAG is cut into STAGES at each shuffle boundary. Within a
     stage, narrow transforms are pipelined into one pass per partition; stages
     run in dependency order. Each stage runs one TASK per partition.

  f) BATCH vs STRUCTURED STREAMING. Structured Streaming runs the SAME DataFrame
     engine as a series of MICRO-BATCHES: each trigger reads a small increment of
     input and runs an incremental query. Latency is bounded by the micro-batch
     interval (~100ms–seconds), NOT per-record — this is the key contrast with
     Flink's true record-at-a-time streaming.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Large-scale BATCH ETL and analytics: TB–PB joins, aggregations, sessionization
  over historical data; nightly/hourly pipelines.
- Throughput-oriented workloads where seconds-to-minutes latency is fine.
- SQL-heavy analytics (Spark SQL / DataFrames) with the Catalyst optimizer, and
  a rich ecosystem: Delta Lake, MLlib, Parquet, notebooks.
- Micro-batch streaming (Structured Streaming) when second-level latency and the
  same batch code path are acceptable and desirable.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- LOW-LATENCY (sub-second) event-time streaming with large keyed state and
  strict exactly-once per event. Reach for FLINK (day_05) — true streaming beats
  micro-batch on tail latency and event-time windowing.
- Small data that fits on one machine. A single-node pandas / DuckDB / plain SQL
  job avoids the JVM, the cluster, and the shuffle entirely and is often faster.
- Point lookups / OLTP / low-latency serving — that's a database or KV store,
  not Spark.
- Iterative tiny jobs with heavy per-job startup — the scheduling and JVM warm-up
  overhead dominates.
- When your bottleneck is a giant SKEWED shuffle you can't fix — sometimes a
  different data model (pre-aggregation, bucketing) or engine is the real answer.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- SHUFFLE READ/WRITE BYTES & SPILL (memory spill to disk). The dominant cost;
  large spill means under-provisioned memory or a too-big shuffle. This is the
  usual "why is my job slow at 3am."
- DATA SKEW: per-task shuffle-read size and task duration. A few straggler tasks
  reading a hot key stall the whole stage (the classic Spark performance bug).
- STAGE / TASK FAILURES & RETRIES; executor OOM kills. Repeated retries or lost
  executors point at memory pressure or a bad node.
- GC TIME per executor and shuffle fetch failures.
- INPUT vs OUTPUT rows and stage duration on the Spark UI DAG — where time and
  data volume actually go.
- For Structured Streaming: BATCH DURATION vs TRIGGER INTERVAL (if batches take
  longer than the interval you fall behind), INPUT ROWS/SEC, and state store size
  for stateful ops.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What is lazy evaluation and why does Spark do it?"
   Transformations only build a lineage DAG; work runs on an action. Laziness
   lets Spark see the whole plan and optimize it (fuse narrow ops, push down
   filters/projections, pick join strategies) instead of materializing every
   intermediate.

Q: "Explain the shuffle and why it's expensive."
   A wide dependency (reduceByKey/groupByKey/join) repartitions data by key:
   mappers write per-reducer buckets to disk, reducers fetch their bucket from
   every mapper over the network, often with a sort. Disk + network +
   serialization make it the costliest operation; minimize it and reduce what
   crosses the wire with map-side combine.

Q: "reduceByKey vs groupByKey?"
   Both shuffle, but reduceByKey does MAP-SIDE COMBINE (pre-aggregates each
   partition) so far less data crosses the network; groupByKey ships every value
   and can OOM on a hot key. Prefer reduceByKey / aggregateByKey.

Q: "How does Spark recover a lost partition?"
   From LINEAGE: it recomputes that partition from its parents rather than
   replicating data. cache()/checkpoint() bound recomputation cost.

Q: "Spark Structured Streaming vs Flink — when each?"
   Spark = micro-batch: same code as batch, great throughput, second-level
   latency. Flink = true per-record streaming: lower tail latency, first-class
   event time/watermarks, large keyed state. Choose Spark for throughput/batch
   unification, Flink for low-latency stateful streaming.

Q: "When would you NOT use Spark?"  (the anti-pattern probe)
   Sub-second streaming (Flink), single-machine data (pandas/DuckDB), OLTP/point
   lookups (a database). Spark's cluster + shuffle overhead is dead weight there.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
A tiny lazy RDD engine: transformations record lineage and run NOTHING until an
action; reduceByKey introduces a SHUFFLE that we instrument (records/bytes across
the wire, stage count) with map-side combine. We run the canonical word count and
show the DAG + shuffle cost, plus a micro-batch streaming word count.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# -----------------------------------------------------------------------------
# Importable helper: a pure, deterministic word count over lines.
# -----------------------------------------------------------------------------
def word_count(lines: list[str]) -> dict[str, int]:
    """Reference word count (what the RDD pipeline must reproduce). Pure."""
    counts: dict[str, int] = {}
    for line in lines:
        for w in line.split():
            counts[w] = counts.get(w, 0) + 1
    return counts


def _partition_of(key: str, num_partitions: int) -> int:
    """Stable hash partitioner: which reducer partition owns this key."""
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % num_partitions


@dataclass
class ShuffleMetrics:
    """Instrumentation to make the shuffle's cost visible."""
    shuffles: int = 0
    records_shuffled: int = 0     # records crossing the network AFTER combine
    bytes_shuffled: int = 0       # approx serialized size
    records_pre_combine: int = 0  # what groupByKey WOULD have shipped


class SparkContext:
    """Minimal driver: creates source RDDs and holds shuffle metrics."""

    def __init__(self):
        self.metrics = ShuffleMetrics()

    def parallelize(self, data: list[Any], num_partitions: int) -> "RDD":
        # Round-robin data into partitions, like sc.parallelize.
        parts: list[list[Any]] = [[] for _ in range(num_partitions)]
        for i, item in enumerate(data):
            parts[i % num_partitions].append(item)
        return RDD(self, name="parallelize", parent=None,
                   partitions=parts, is_shuffle=False, op=None)


class RDD:
    """A lazy, partitioned dataset. Transformations RECORD lineage; only an
    action (collect/count) triggers execution stage by stage.
    """

    def __init__(self, ctx: SparkContext, name: str, parent: Optional["RDD"],
                 partitions: Optional[list[list[Any]]],
                 is_shuffle: bool, op: Optional[Callable]):
        self._ctx = ctx
        self._name = name
        self._parent = parent
        self._source_partitions = partitions   # only set for source RDDs
        self._is_shuffle = is_shuffle          # wide dependency boundary?
        self._op = op                          # per-partition function (narrow)

    # -- narrow transformations (lazy, no shuffle) ----------------------------
    def flat_map(self, fn: Callable[[Any], list[Any]]) -> "RDD":
        def op(partition: list[Any]) -> list[Any]:
            out = []
            for x in partition:
                out.extend(fn(x))
            return out
        return RDD(self._ctx, "flatMap", self, None, False, op)

    def map(self, fn: Callable[[Any], Any]) -> "RDD":
        return RDD(self._ctx, "map", self, None, False,
                   lambda part: [fn(x) for x in part])

    def filter(self, pred: Callable[[Any], bool]) -> "RDD":
        return RDD(self._ctx, "filter", self, None, False,
                   lambda part: [x for x in part if pred(x)])

    # -- wide transformation (lazy, marks a SHUFFLE boundary) -----------------
    def reduce_by_key(self, reduce_fn: Callable[[Any, Any], Any],
                      num_partitions: int) -> "RDD":
        rdd = RDD(self._ctx, "reduceByKey", self, None, True, None)
        rdd._reduce_fn = reduce_fn
        rdd._num_partitions = num_partitions
        return rdd

    # -- lineage (the DAG as text) -------------------------------------------
    def lineage(self) -> list[str]:
        chain = []
        node: Optional[RDD] = self
        while node is not None:
            tag = node._name + (" [SHUFFLE]" if node._is_shuffle else "")
            chain.append(tag)
            node = node._parent
        return list(reversed(chain))

    # -- actions (trigger execution) -----------------------------------------
    def collect(self) -> list[Any]:
        partitions = self._execute()
        out = []
        for p in partitions:
            out.extend(p)
        return out

    def count(self) -> int:
        return len(self.collect())

    def collect_as_dict(self) -> dict:
        return dict(self.collect())

    # -- execution engine: split at shuffle boundaries into stages ------------
    def _execute(self) -> list[list[Any]]:
        # Source RDD: just return its partitions.
        if self._parent is None:
            return [list(p) for p in self._source_partitions]

        # Compute parent's partitions first (recursion up the lineage).
        parent_parts = self._parent._execute()

        if not self._is_shuffle:
            # NARROW: apply the op independently per partition (pipelined).
            return [self._op(p) for p in parent_parts]

        # WIDE: a SHUFFLE. Map-side combine, then repartition by key hash.
        return self._shuffle(parent_parts)

    def _shuffle(self, parent_parts: list[list[Any]]) -> list[list[Any]]:
        n = self._num_partitions
        reduce_fn = self._reduce_fn
        metrics = self._ctx.metrics
        metrics.shuffles += 1

        # MAP SIDE: pre-combine each partition (this is why reduceByKey is cheap).
        buckets: list[dict[Any, Any]] = [dict() for _ in range(n)]
        for part in parent_parts:
            local: dict[Any, Any] = {}
            for (k, v) in part:
                metrics.records_pre_combine += 1     # groupByKey would ship this
                local[k] = v if k not in local else reduce_fn(local[k], v)
            # Write combined records into per-reducer buckets (shuffle write).
            for (k, v) in local.items():
                r = _partition_of(k, n)
                metrics.records_shuffled += 1        # crosses the wire (post-combine)
                metrics.bytes_shuffled += len(str(k)) + len(str(v))
                if k in buckets[r]:
                    buckets[r][k] = reduce_fn(buckets[r][k], v)
                else:
                    buckets[r][k] = v
        # REDUCE SIDE: each reducer already merged its bucket above.
        return [list(b.items()) for b in buckets]


# =============================================================================
# DEMOS
# =============================================================================

def demo_lazy_evaluation_builds_lineage() -> None:
    """Transformations build a DAG but run NOTHING until an action."""
    ctx = SparkContext()
    lines = ["the cat", "the dog"]
    rdd = (ctx.parallelize(lines, num_partitions=2)
           .flat_map(lambda line: line.split())
           .map(lambda w: (w, 1))
           .reduce_by_key(lambda a, b: a + b, num_partitions=2))
    # Nothing has executed yet: no shuffle happened despite the reduceByKey.
    assert ctx.metrics.shuffles == 0, "transformations must be lazy!"
    lineage = rdd.lineage()
    assert lineage == ["parallelize", "flatMap", "map", "reduceByKey [SHUFFLE]"]
    print(f"[ok] lazy: lineage built, 0 shuffles before an action -> {lineage}")


def demo_word_count_map_shuffle_reduce() -> None:
    """The canonical map -> shuffle -> reduce, verified against the reference."""
    ctx = SparkContext()
    lines = ["the cat sat", "the dog sat", "the cat ran"]
    rdd = (ctx.parallelize(lines, num_partitions=3)
           .flat_map(lambda line: line.split())
           .map(lambda w: (w, 1))
           .reduce_by_key(lambda a, b: a + b, num_partitions=2))
    result = rdd.collect_as_dict()
    assert result == word_count(lines), result       # correctness vs reference
    assert result["the"] == 3 and result["cat"] == 2 and result["sat"] == 2
    # Exactly one shuffle stage was crossed (one wide dependency).
    assert ctx.metrics.shuffles == 1
    print(f"[ok] word count via map->shuffle->reduce: {result}")


def demo_shuffle_cost_and_map_side_combine() -> None:
    """Show the shuffle's cost AND that map-side combine shrinks the wire."""
    ctx = SparkContext()
    # Many repeats of few distinct words -> map-side combine collapses them.
    lines = ["the the the the", "the the the the"]
    rdd = (ctx.parallelize(lines, num_partitions=2)
           .flat_map(lambda line: line.split())
           .map(lambda w: (w, 1))
           .reduce_by_key(lambda a, b: a + b, num_partitions=2))
    result = rdd.collect_as_dict()
    assert result == {"the": 8}
    m = ctx.metrics
    # groupByKey WOULD have shipped all 8 (word, 1) records across the network;
    # reduceByKey's map-side combine ships only 1 per (partition, key).
    assert m.records_pre_combine == 8
    assert m.records_shuffled < m.records_pre_combine   # combine paid off
    assert m.records_shuffled == 2                      # one per partition
    print(f"[ok] map-side combine: {m.records_pre_combine} pre-combine records "
          f"-> {m.records_shuffled} shuffled ({m.bytes_shuffled} bytes)")


def demo_narrow_ops_no_shuffle() -> None:
    """Narrow transforms (map/filter/flatMap) never trigger a shuffle."""
    ctx = SparkContext()
    rdd = (ctx.parallelize(list(range(10)), num_partitions=4)
           .map(lambda x: x * 2)
           .filter(lambda x: x % 4 == 0))
    out = sorted(rdd.collect())
    assert out == [0, 4, 8, 12, 16]
    assert ctx.metrics.shuffles == 0                    # pipelined, no network
    print(f"[ok] narrow map+filter pipelined with 0 shuffles -> {out}")


def demo_lineage_recompute() -> None:
    """Re-running an action recomputes from lineage (deterministic result)."""
    ctx = SparkContext()
    rdd = (ctx.parallelize(["a b", "b c"], num_partitions=2)
           .flat_map(lambda l: l.split())
           .map(lambda w: (w, 1))
           .reduce_by_key(lambda a, b: a + b, num_partitions=2))
    first = rdd.collect_as_dict()
    second = rdd.collect_as_dict()      # recompute from lineage
    assert first == second == {"a": 1, "b": 2, "c": 1}
    print("[ok] lineage recompute is deterministic (fault-tolerance basis)")


def demo_structured_streaming_microbatch() -> None:
    """Structured Streaming = the SAME query over a sequence of micro-batches."""
    ctx = SparkContext()
    incoming_batches = [["the cat", "the dog"], ["the cat"], ["a dog"]]
    running: dict[str, int] = {}
    for batch in incoming_batches:
        rdd = (ctx.parallelize(batch, num_partitions=2)
               .flat_map(lambda l: l.split())
               .map(lambda w: (w, 1))
               .reduce_by_key(lambda a, b: a + b, num_partitions=2))
        for k, v in rdd.collect():
            running[k] = running.get(k, 0) + v       # stateful running aggregate
    # Same result as batching all input at once -> micro-batch equivalence.
    all_lines = [line for b in incoming_batches for line in b]
    assert running == word_count(all_lines), running
    assert running["the"] == 3 and running["cat"] == 2 and running["dog"] == 2
    print(f"[ok] micro-batch streaming word count (3 batches): {running}")


def demo_how_real_spark_differs() -> None:
    print(
        "[note] How the real system differs: real Spark runs a driver + many "
        "executors across a cluster; shuffle files are written to disk and "
        "fetched over the network with sort/spill; Catalyst+Tungsten optimize "
        "DataFrame plans (codegen, predicate pushdown, broadcast joins); lost "
        "partitions recompute from lineage across nodes. This file models the "
        "DAG, laziness, and shuffle cost — not the distributed runtime."
    )


def main() -> None:
    demo_lazy_evaluation_builds_lineage()
    demo_word_count_map_shuffle_reduce()
    demo_shuffle_cost_and_map_side_combine()
    demo_narrow_ops_no_shuffle()
    demo_lineage_recompute()
    demo_structured_streaming_microbatch()
    demo_how_real_spark_differs()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - LAZY EVALUATION: transformations only record a LINEAGE DAG; nothing runs
#   until an ACTION (collect/count/save). Laziness is what lets Spark optimize
#   the whole plan instead of materializing every intermediate.
# - LINEAGE is the fault-tolerance mechanism: a lost partition is RECOMPUTED from
#   its parents, not replicated. cache()/checkpoint() bound recomputation cost.
# - NARROW deps (map/filter/flatMap) pipeline with no network; WIDE deps
#   (reduceByKey/groupByKey/join) force a SHUFFLE and a new STAGE. The shuffle
#   (write to disk, fetch over network, sort) is the most expensive operation.
# - reduceByKey's MAP-SIDE COMBINE pre-aggregates each partition so far less data
#   crosses the wire than groupByKey, which ships every value and can OOM on a
#   hot key. The sim counts pre-combine vs shuffled records to prove it.
# - Structured Streaming is the SAME engine run as MICRO-BATCHES (second-level
#   latency). Pick Spark for throughput/batch; pick Flink (day_05) for
#   sub-second, event-time, large-keyed-state streaming. Watch shuffle bytes,
#   spill, and DATA SKEW (straggler tasks) — skew is the classic Spark bug.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Zaharia et al., "Resilient Distributed Datasets: A Fault-Tolerant
#   Abstraction for In-Memory Cluster Computing" (2012, NSDI) — the RDD
#   paper: lineage-based recovery and lazy evaluation —
#   https://www.usenix.org/system/files/conference/nsdi12/nsdi12-final138.pdf
# - Spark docs, "RDD Operations" — why transformations are lazy and only
#   run on an action, plus narrow vs wide dependencies —
#   https://spark.apache.org/docs/latest/rdd-programming-guide.html#rdd-operations
# - Spark docs, "Shuffle Operations" — what the shuffle costs (disk +
#   network + sort) and map-side combine (reduceByKey vs groupByKey) —
#   https://spark.apache.org/docs/latest/rdd-programming-guide.html#shuffle-operations
# =============================================================================
