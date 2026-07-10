r"""
=============================================================================
Day 37 — Spark's Execution Model: Lineage, Stages, and Why the Shuffle Is King
=============================================================================

Probed at: Databricks (every loop), Uber, Netflix, Amazon EMR, Meta — "walk me
through what happens when you call .collect() on a DataFrame", "what's a stage
vs a task", "why is my job slow at stage 4 of 5". If you're interviewing at
Databricks this is the single most-probed systems topic: they built Spark, and
they expect you to know it below the API.

Spark is a distributed batch engine whose entire design falls out of one
decision: describe the computation as a LAZY GRAPH of transformations, and let
a scheduler compile that graph into a physical plan of stages and tasks that run
in parallel across a cluster. Because the graph is a recipe rather than data,
Spark recovers from a dead machine by RECOMPUTING the lost pieces from lineage
instead of replicating them ahead of time.

The one thing an operator says that a reader doesn't: "Spark is not fast because
it is in-memory — it spills to disk and its shuffle hits local disk and the
network. It is fast because it plans lazily, runs partitions in parallel, avoids
recomputation via caching, and it is SLOW exactly at the shuffle." Nearly every
production Spark problem is a shuffle problem, and the most common one has a
name: DATA SKEW.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION: a mini-Spark. There is no JVM,
no cluster, no network, no disk. We model the state machine that is actually
examined — the lazy lineage graph, the DAG scheduler cutting stages at shuffle
boundaries, the hash-partitioned exchange with counted records, and
lineage-based recovery.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
THE HIERARCHY, PRECISELY. Nothing runs while you chain transformations; the
call that forces execution is an ACTION (collect, count, save, foreach). An
action submits a JOB. The DAG scheduler cuts that job into STAGES at every
SHUFFLE boundary. Each stage is a set of TASKS, one task per PARTITION of that
stage's data. Tasks are handed to EXECUTOR slots and run one-per-core: an
executor with 4 cores runs 4 tasks at once. So:

    ACTION  ->  JOB  ->  STAGES (cut at shuffles)  ->  TASKS (one per partition)
                                                       run in executor slots
                                                       (one task per core)

    rdd = sc.parallelize(events, 4)        # 4 partitions
             .map(parse)                   # NARROW  — partition -> partition
             .filter(is_valid)             # NARROW  — no data movement
             .group_by_key(3)              # WIDE    — every input partition
             .map_values(sum)              #           feeds every output one

    NARROW dependency: each output partition depends on ONE parent partition.
        map/filter/mapValues chain FUSES into a single pass ("pipelining") and
        stays INSIDE one stage — no data crosses machines.
    WIDE dependency: each output partition depends on ALL parent partitions
        (groupByKey, join, repartition, distinct...). Requires a SHUFFLE and
        therefore forces a STAGE BOUNDARY.

    The DAG scheduler CUTS A STAGE at every wide dependency:

        [parallelize -> map -> filter]  --shuffle-->  [group_by_key -> map_values]
        \__________ STAGE 1 __________/               \_________ STAGE 2 ________/

    Stage = maximal run of narrow deps, executed as one pipelined pass.
    Task  = one stage on one partition. #tasks = #partitions, per stage.

THE SHUFFLE, IN DETAIL — because it is where all the pain is. Inside a stage,
data streams through fused functions in memory with no serialization, no
network, and no disk. A shuffle breaks that. On the MAP side, each task writes
its output partitioned by key hash and sorted into shuffle files on LOCAL DISK
(not memory — local disk). On the REDUCE side, each reduce task FETCHES its one
partition from EVERY map task's output: an all-to-all fetch of M map tasks x R
reduce tasks = M x R connections. The shuffle is the ONLY place Spark
materializes intermediate data to disk, and that is precisely what lets it
survive an executor failure: the lineage plus the surviving shuffle files let
it recompute only the lost partitions instead of the whole job. A shuffle is
also a FULL BARRIER — the next stage cannot start until every map task in the
current stage has finished, so one straggler task stalls everything downstream.
The two levers that dominate Spark tuning are therefore (a) shuffle LESS data
(filter/project/pre-aggregate early — Day 38 does this automatically) and
(b) shuffle EVENLY (skew, below).

TWO APIs OVER THE SAME ENGINE: RDD vs DataFrame/Dataset. This file simulates the
RDD layer (the primitive). In real code you almost always use the
DataFrame/Dataset API on top of it — same stages-and-shuffle engine below, but
with a query optimizer that rewrites your plan first:

  Aspect        | RDD                  | DataFrame / Dataset
  --------------+----------------------+--------------------
  Abstraction   | low-level: objects + | high-level: named
  level         | user functions       | columns / schema
  Optimizer     | none (you hand-tune) | Catalyst plans &
                |                      | rewrites for you
  Serialization | Java/Kryo, opaque    | Tungsten binary,
                | to the engine        | off-heap, columnar
  When to use   | unstructured data,   | structured data,
                | custom low-level     | SQL/relational ops
                | control              | (the default)

Because Catalyst can SEE a DataFrame's columns and predicates, it prunes and
pushes them down (Day 38); it cannot see inside an RDD's opaque closures, so
an RDD is a black box it must run as written. Prefer DataFrames unless you
truly need per-record control.

THE MEMORY MODEL. An executor's JVM heap is split by a UNIFIED memory manager
into two cooperating regions inside `spark.memory.fraction` (default 0.6 of the
heap after a reserved sliver): EXECUTION memory (shuffle buffers, join hash
tables, sort buffers, aggregation maps) and STORAGE memory (cached RDDs and
DataFrames). The two share one pool and the boundary floats: EXECUTION can EVICT
cached (storage) blocks when it needs room, because a dropped cache can just be
recomputed, whereas a stalled shuffle cannot. Separately from the heap there is
OFF-HEAP memory (Tungsten binary buffers, `spark.memory.offHeap.*`) and — the
one that actually gets you killed — the OVERHEAD region
(`spark.executor.memoryOverhead`, default ~10% of executor memory) that covers
JVM internals, Netty shuffle buffers, and Python worker processes. When the
container's total RSS exceeds `executor memory + overhead`, YARN or Kubernetes
OOM-kills the whole executor. "Container killed by YARN for exceeding memory
limits" is an overhead problem, not a heap problem, and no amount of
`spark.executor.memory` fixes it — you raise `memoryOverhead`.

CACHING / PERSISTENCE. `cache()` / `persist()` pins a DataFrame in storage
memory so a SECOND action over it skips recomputing the lineage. It pays when
you genuinely reuse a dataset across multiple actions (an interactive session,
an iterative ML loop, a branch that is read twice). It is a FOOTGUN when you
cache something read once — you've bought nothing and, worse, the cached blocks
occupy storage memory that execution then has to evict anyway, so you can turn a
healthy job into one that spills. Cache deliberately, and unpersist when done.

THE PRODUCTION PATHOLOGIES (each is a whole interview answer):

  (1) SHUFFLE / DATA SKEW — the named pathology. Hash partitioning sends each
      KEY to exactly one reduce task. When one key holds a disproportionate
      share of the rows (null ids, a default sentinel, a mega-customer), that
      one reduce task receives that whole partition. The stage's wall-clock is
      then that ONE task's runtime — the other 199 finished long ago — and that
      task may OOM or spill catastrophically. Spark UI symptoms: for the stage,
      max task duration >> median task duration, and one task shows a huge
      "shuffle read" relative to its peers. The fixes, in order of preference:
        a. BROADCAST the small side of a join so there is no shuffle at all.
        b. SALT the hot key (`key -> (key, rand % N)`) and do a TWO-PHASE
           aggregation: aggregate per salt, then combine the N partials.
        c. Enable AQE SKEW JOIN (Day 38), which splits the hot partition at
           runtime.
        d. `repartition` on a better-distributed key.

  (2) TOO MANY / TOO FEW PARTITIONS. Too many tiny tasks and per-task
      scheduling and shuffle-fetch overhead dominates the actual work (thousands
      of sub-second tasks). Its twin, too FEW partitions, gives you no
      parallelism and giant partitions that spill. The knob is
      `spark.sql.shuffle.partitions`, whose default of 200 is almost never right
      — too many for a 5 MB result, far too few for a multi-TB one. AQE's
      partition coalescing (Day 38) exists to auto-fix the "200 partitions for
      5 MB" case.

  (3) SPILL TO DISK. When a task's execution memory is exhausted (a big
      aggregation, a sort, a join build side), Spark writes sorted runs to disk
      and merges them later. The job still succeeds but quietly does multiples
      of the I/O. Heavy spill is the single biggest cause of a slow job after
      skew — and skew CAUSES spill on the one hot task, which is why a straggler
      shows both "max task duration" and "spill (disk)" blown up together.

FAULT TOLERANCE: LINEAGE vs CHECKPOINTING. An RDD is not data — it is a RECIPE
(source + the chain of transformations). Lose a partition to a dead executor and
Spark recomputes JUST that partition by replaying the recipe — for a narrow
chain that touches exactly one source partition. Elegant and free... until a
WIDE dep: the lost partition depended on ALL parent partitions, so you'd replay
the whole previous stage (Spark mitigates by keeping shuffle files, but lose
those too and it cascades). CHECKPOINTING materializes an RDD to reliable
storage and TRUNCATES lineage: recovery is a re-read, no recompute. You pay
eager I/O to cap recovery cost — essential for iterative jobs (ML, graph) whose
lineage otherwise grows forever.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
Spark is the right tool for LARGE-SCALE BATCH and ETL over data that does not
fit on one machine: joins and aggregations across hundreds of GB to PB, reading
from and writing to object storage (S3/GCS/ADLS) and lakehouse tables (Day 40).
It shines when the work is embarrassingly partition-parallel and the latency
budget is minutes-to-hours, not milliseconds: nightly pipelines, backfills,
feature engineering for ML, large joins, sessionization. It is also a solid
interactive analytics engine over big data via Spark SQL when queries take
seconds-to-minutes and you value one engine for both batch and ad-hoc. Micro-
batch streaming (Structured Streaming) is a reasonable fit when end-to-end
latency of a few seconds is acceptable.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- INTERACTIVE, SUB-SECOND SQL over a warehouse: the JVM and scheduler overhead
  alone costs hundreds of ms. Reach for a dedicated MPP query engine (Trino,
  Day 33) or a serving store (Day 35), not Spark.
- TINY DATA (a few GB or less): JVM startup, cluster acquisition, and shuffle
  machinery dwarf the actual work. A single-node tool — DuckDB or pandas/Polars
  — finishes before Spark has scheduled its first stage.
- TRUE STREAMING with per-record latency and rigorous event-time / out-of-order
  correctness: use a real streaming engine (Flink — cross-ref infra Day 05).
  Spark's micro-batch model is throughput-oriented, not per-event.
- AS A SERVING LAYER for low-latency point lookups: Spark has no indexes for
  single-row reads; put the results in a KV store or OLAP serving DB (Day 35).

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
Read these off the Spark UI (Stages tab) and the event logs:
- MAX vs MEDIAN task duration per stage. This is THE skew signal and THE 3am
  page for "why is this job slow / stuck at 199/200 tasks": if max is many times
  the median, one partition is the whole stage. Leading indicator of skew.
- SHUFFLE READ / SHUFFLE WRITE bytes per stage, and SPILL (memory) and SPILL
  (disk). Rising spill is the lagging confirmation that a task outgrew execution
  memory.
- GC TIME as a fraction of task time. Above ~10-15% means memory pressure —
  too-large partitions, or storage evicting execution.
- FAILED / RETRIED tasks and EXECUTOR LOST events (OOM kills, preemption). A
  climbing retry count precedes a failed job.
- NUMBER OF TASKS per stage vs total cores. Thousands of sub-second tasks means
  over-partitioning; a handful of multi-minute tasks means under-partitioning.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Spark is fast because it's in-memory, right?" (COMMON MISCONCEPTION)
   No. Spark spills to disk under memory pressure and its shuffle always writes
   to local disk and reads over the network. The real wins are LAZY PLANNING
   (it can fuse and reorder before running), PARTITION PARALLELISM, and avoiding
   RECOMPUTATION via caching/lineage. "In-memory" is a caching feature, not the
   reason it beats MapReduce.

Q: "What exactly happens when I call .collect() on a DataFrame?"
   The action submits a job; the DAG scheduler cuts it into stages at shuffle
   boundaries; each stage becomes one task per partition; tasks run in executor
   slots one-per-core; results of the final stage are pulled back to the driver
   (which is why collect() on a large result OOMs the driver — use write/take).

Q: "Why did my job get SLOWER when I added executors?"
   Almost always skew. If one partition holds most of the data, the stage's
   runtime is that ONE task — adding executors leaves it idle while everyone
   else waits. You fix the data distribution (broadcast, salt, AQE skew join),
   not the cluster size.

Q: "How does Spark recover from a lost executor mid-job?"
   Lineage plus surviving shuffle files. It recomputes only the lost partitions
   by replaying the recipe; for a narrow chain that is one source partition, for
   a wide dep it re-reads the retained shuffle files. Only if those files were
   on the dead executor too does it re-run the parent stage.

Q: "My job dies with 'Container killed by YARN for exceeding memory limits' —
   what do you change?"
   That's the OVERHEAD region, not the heap. Raise
   `spark.executor.memoryOverhead` (Python workers and Netty shuffle buffers
   live there); bumping `spark.executor.memory` alone won't help.

Q: "When would you NOT reach for Spark?"
   Sub-second interactive SQL (use Trino), a few GB of data (use DuckDB/pandas),
   true per-event streaming (use Flink), or low-latency point lookups (use a KV
   store). Spark is a big-batch, partition-parallel engine.

Q: "groupByKey vs reduceByKey?"
   reduceByKey pre-aggregates map-side (a combiner) so far fewer records cross
   the shuffle; groupByKey ships every record. Prefer reduceByKey/
   aggregateByKey. (groupByKey is the teaching op used in this file.)

War story shape you can reuse: "5-stage job, stage 4 ran 40 minutes with 199
tasks done in 2 — one hot key owned 60% of the shuffle. Salted the key
(key -> (key, i % 16)), aggregated twice; stage went to 3 minutes." That story
IS this file.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
We build the REAL skeleton, small:
  1. RDDs as a LAZY LINEAGE GRAPH — transformations build a plan, run nothing.
  2. A DAG SCHEDULER that cuts the graph into STAGES at shuffle boundaries and
     executes stage-by-stage, task-per-partition.
  3. A SIMULATED SHUFFLE — a hash-partitioned exchange with counted records, so
     "the shuffle is the expensive thing" is a NUMBER, not a slogan.
  4. FAULT TOLERANCE VIA LINEAGE — recompute exactly the lost partition — and
     where that story breaks (wide deps), which is what CHECKPOINTING is for.
We deliberately OMIT the real machinery whose behaviour we only describe above:
sorted/indexed shuffle files, byte-range fetch, the unified/off-heap memory
manager, map-side combiners, and concurrent multi-task executors. The record
counts and partition sizes are exact; wall-clock time is modelled as "the max
task, not the mean" in the skew demos rather than actually measured.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field


# =============================================================================
# Deterministic hashing — Python's str hash is salted per process, so a real
# shuffle simulation needs a STABLE hash (Spark uses Murmur3; we use crc32).
# =============================================================================

def stable_hash(key) -> int:
    return zlib.crc32(repr(key).encode())


def bucket_of(key, num_buckets: int) -> int:
    """Which reducer gets this key — the heart of a hash-partitioned exchange."""
    return stable_hash(key) % num_buckets


# =============================================================================
# 1. RDDs: a lazy lineage graph. Transformations build nodes; nothing runs.
# =============================================================================

NARROW = {"map", "filter", "map_values", "flat_map"}
WIDE = {"group_by_key", "join"}


class RDD:
    """A node in the lineage graph: parents + how to derive me from them.
    Building one NEVER computes data (lazy) — only DAGScheduler.collect does."""

    def __init__(self, kind: str, parents: list["RDD"], fn=None,
                 data=None, num_partitions: int | None = None):
        self.kind = kind
        self.parents = parents
        self.fn = fn
        self.data = data                     # only for kind == "parallelize"
        self.num_partitions = num_partitions  # output partition count
        self.checkpointed: list[list] | None = None  # set by checkpoint()

    # -- transformations: each RETURNS A NEW NODE, computes nothing ----------
    def map(self, fn) -> "RDD":
        return RDD("map", [self], fn=fn, num_partitions=self.num_partitions)

    def filter(self, fn) -> "RDD":
        return RDD("filter", [self], fn=fn, num_partitions=self.num_partitions)

    def flat_map(self, fn) -> "RDD":
        """x -> [y, ...]; still narrow (a partition maps to one partition)."""
        return RDD("flat_map", [self], fn=fn, num_partitions=self.num_partitions)

    def map_values(self, fn) -> "RDD":
        """(k, v) -> (k, fn(v)); narrow because keys (hence partitions) unchanged."""
        return RDD("map_values", [self], fn=fn, num_partitions=self.num_partitions)

    def group_by_key(self, num_partitions: int) -> "RDD":
        """(k, v) pairs -> (k, [v, ...]). WIDE: needs a shuffle."""
        return RDD("group_by_key", [self], num_partitions=num_partitions)

    def join(self, other: "RDD", num_partitions: int) -> "RDD":
        """Inner join on key: (k, a) x (k, b) -> (k, (a, b)). WIDE on BOTH parents."""
        return RDD("join", [self, other], num_partitions=num_partitions)

    @property
    def is_wide(self) -> bool:
        return self.kind in WIDE


def parallelize(data: list, num_partitions: int) -> RDD:
    return RDD("parallelize", [], data=list(data), num_partitions=num_partitions)


# =============================================================================
# 2. The DAG scheduler: cut stages at wide deps, run stage-by-stage.
# =============================================================================

@dataclass
class Stage:
    """A maximal narrow-dep pipeline. `root` is what STARTS it (a source or a
    wide RDD that reads a shuffle); `pipeline` is the fused narrow chain after."""
    stage_id: int
    root: RDD
    pipeline: list[RDD] = field(default_factory=list)
    parent_stages: list["Stage"] = field(default_factory=list)


@dataclass
class Metrics:
    stages_run: int = 0
    shuffles: int = 0                 # one per wide DEPENDENCY (join has two)
    shuffle_records: int = 0          # records that crossed an exchange
    source_partitions_read: int = 0   # for the lineage-recovery demo
    last_shuffle_partition_sizes: list[int] = field(default_factory=list)


class DAGScheduler:
    """Executes an RDD graph the way Spark's DAGScheduler does: build stages by
    cutting at shuffle boundaries, topo-run them, task = (stage, partition)."""

    def __init__(self) -> None:
        self.metrics = Metrics()

    # -- stage construction ---------------------------------------------------
    def build_stages(self, rdd: RDD) -> list[Stage]:
        memo: dict[int, Stage] = {}
        order: list[Stage] = []

        def stage_for(node: RDD) -> Stage:
            if id(node) in memo:
                return memo[id(node)]
            if node.kind == "parallelize" or node.is_wide or node.checkpointed:
                # a source, a shuffle reader, or a truncated (checkpointed)
                # lineage each START a new stage
                parents = [] if node.checkpointed or node.kind == "parallelize" \
                    else [stage_for(p) for p in node.parents]
                st = Stage(stage_id=len(order), root=node, parent_stages=parents)
                order.append(st)
            else:                                  # narrow: FUSE into parent stage
                st = stage_for(node.parents[0])
                st.pipeline.append(node)
            memo[id(node)] = st
            return st

        stage_for(rdd)
        return order                                # already topological

    # -- the shuffle: hash-partitioned exchange (the expensive thing) --------
    def _exchange(self, parts: list[list], n_out: int) -> list[list[list]]:
        """Map side of a shuffle: every task splits its output into n_out
        buckets by key hash. Returns blocks[map_task][reducer] and counts
        every record moved — this count is what you pay for."""
        self.metrics.shuffles += 1
        blocks = []
        for part in parts:
            buckets: list[list] = [[] for _ in range(n_out)]
            for kv in part:
                self.metrics.shuffle_records += 1
                buckets[bucket_of(kv[0], n_out)].append(kv)
            blocks.append(buckets)
        return blocks

    @staticmethod
    def _fetch(blocks: list[list[list]], reducer: int) -> list:
        """Reduce side: reducer i pulls bucket i FROM EVERY map task."""
        out = []
        for map_task in blocks:
            out.extend(map_task[reducer])
        return out

    # -- narrow ops fuse into one pass over a partition -----------------------
    @staticmethod
    def _apply_narrow(node: RDD, part: list) -> list:
        if node.kind == "map":
            return [node.fn(x) for x in part]
        if node.kind == "filter":
            return [x for x in part if node.fn(x)]
        if node.kind == "flat_map":
            return [y for x in part for y in node.fn(x)]
        if node.kind == "map_values":
            return [(k, node.fn(v)) for k, v in part]
        raise AssertionError(f"not a narrow op: {node.kind}")

    @staticmethod
    def _chunk(data: list, n: int) -> list[list]:
        size = (len(data) + n - 1) // n
        return [data[i * size:(i + 1) * size] for i in range(n)]

    # -- execute one stage across all its partitions (tasks) -----------------
    def _run_stage(self, stage: Stage, done: dict[int, list[list]]) -> list[list]:
        root = stage.root
        if root.checkpointed is not None:            # lineage was truncated
            parts = [list(p) for p in root.checkpointed]
        elif root.kind == "parallelize":
            parts = self._chunk(root.data, root.num_partitions)
            self.metrics.source_partitions_read += len(parts)
        elif root.kind == "group_by_key":
            parent_parts = done[stage.parent_stages[0].stage_id]
            blocks = self._exchange(parent_parts, root.num_partitions)
            parts = []
            for r in range(root.num_partitions):
                grouped: dict = {}
                for k, v in self._fetch(blocks, r):
                    grouped.setdefault(k, []).append(v)
                # sort for a deterministic partition order (values may be any type)
                parts.append(sorted(grouped.items(), key=lambda kv: repr(kv[0])))
        elif root.kind == "join":
            l_parts = done[stage.parent_stages[0].stage_id]
            r_parts = done[stage.parent_stages[1].stage_id]
            l_blocks = self._exchange(l_parts, root.num_partitions)   # shuffle #1
            r_blocks = self._exchange(r_parts, root.num_partitions)   # shuffle #2
            parts = []
            for r in range(root.num_partitions):
                build: dict = {}
                for k, v in self._fetch(l_blocks, r):
                    build.setdefault(k, []).append(v)
                out = [(k, (lv, rv))                       # hash join per partition
                       for k, rv in self._fetch(r_blocks, r)
                       for lv in build.get(k, [])]
                parts.append(sorted(out, key=repr))
        else:
            raise AssertionError(f"unexpected stage root: {root.kind}")

        self.metrics.last_shuffle_partition_sizes = [len(p) for p in parts] \
            if root.is_wide else self.metrics.last_shuffle_partition_sizes
        for node in stage.pipeline:                   # fused narrow pass
            parts = [self._apply_narrow(node, p) for p in parts]
        self.metrics.stages_run += 1
        return parts

    # -- actions --------------------------------------------------------------
    def collect_partitions(self, rdd: RDD) -> list[list]:
        stages = self.build_stages(rdd)
        done: dict[int, list[list]] = {}
        for st in stages:                             # topological order
            done[st.stage_id] = self._run_stage(st, done)
        return done[stages[-1].stage_id]

    def collect(self, rdd: RDD) -> list:
        return [x for part in self.collect_partitions(rdd) for x in part]

    def checkpoint(self, rdd: RDD) -> None:
        """Materialize `rdd` to 'reliable storage' and TRUNCATE its lineage —
        recovery now re-reads instead of recomputing ancestors."""
        rdd.checkpointed = self.collect_partitions(rdd)


# =============================================================================
# 3. Lineage-based recovery: recompute exactly the lost partition.
# =============================================================================

def recompute_partition(rdd: RDD, pid: int, metrics: Metrics) -> list:
    """Replay the RECIPE for one partition. For a narrow chain this touches
    exactly ONE source partition; a wide dep would need every parent partition
    (that's the whole recovery argument for retained shuffle files/checkpoints)."""
    if rdd.checkpointed is not None:
        return list(rdd.checkpointed[pid])            # truncated: just re-read
    if rdd.kind == "parallelize":
        metrics.source_partitions_read += 1
        return DAGScheduler._chunk(rdd.data, rdd.num_partitions)[pid]
    if rdd.kind in NARROW:
        return DAGScheduler._apply_narrow(rdd, recompute_partition(rdd.parents[0], pid, metrics))
    # wide: pulling ONE output partition still requires ALL parent partitions
    sched = DAGScheduler()
    sched.metrics = metrics
    return sched.collect_partitions(rdd)[pid]


# =============================================================================
# 4. Spilling: what happens when a reduce bucket outgrows execution memory.
# =============================================================================

def spill_count(partition_sizes: list[int], memory_budget: int) -> list[int]:
    """Per reduce task: how many sorted runs get spilled to disk. A task whose
    bucket fits in memory spills 0; each additional budget-worth spills a run."""
    return [max(0, -(-size // memory_budget) - 1) for size in partition_sizes]


# --- Demos -------------------------------------------------------------------

def make_events(n: int) -> list[tuple[str, int]]:
    """Deterministic (user, amount) pairs, 8 users, mixed amounts."""
    users = [f"user{i}" for i in range(8)]
    return [(users[i % 8], (i * 7) % 100) for i in range(n)]


def demo_lazy_evaluation() -> None:
    print("Demo 1: transformations are LAZY — the graph runs only on an action")
    calls = {"n": 0}

    def spy(x):
        calls["n"] += 1
        return (x[0], x[1] * 2)

    rdd = parallelize(make_events(1000), 4).map(spy).filter(lambda kv: kv[1] > 50)
    assert calls["n"] == 0, "building the plan must execute NOTHING"
    print(f"  built map->filter over 1000 records; user fn called {calls['n']} times")
    result = DAGScheduler().collect(rdd)
    assert calls["n"] == 1000 and len(result) > 0
    print(f"  after .collect(): fn called {calls['n']} times, {len(result)} rows out")
    print("  [ok] an RDD is a recipe; actions cook it")


def demo_stage_cutting() -> None:
    print("\nDemo 2: the DAG scheduler cuts stages at WIDE deps (and only there)")
    events = make_events(1000)

    # (a) pure narrow chain -> ONE stage, ZERO shuffles.
    sched = DAGScheduler()
    narrow = parallelize(events, 4).map(lambda kv: (kv[0], kv[1] + 1)) \
                                   .filter(lambda kv: kv[1] % 2 == 0)
    got = sorted(sched.collect(narrow))
    eager = sorted((u, a + 1) for u, a in events if (a + 1) % 2 == 0)
    assert got == eager
    assert sched.metrics.stages_run == 1 and sched.metrics.shuffles == 0
    print(f"  map->filter:            {sched.metrics.stages_run} stage, "
          f"{sched.metrics.shuffles} shuffles (narrow ops FUSE)")

    # (b) groupByKey -> TWO stages, ONE shuffle.
    sched = DAGScheduler()
    grouped = parallelize(events, 4).group_by_key(3).map_values(sum)
    got = dict(sched.collect(grouped))
    eager_sum: dict = {}
    for u, a in events:
        eager_sum[u] = eager_sum.get(u, 0) + a
    assert got == eager_sum
    assert sched.metrics.stages_run == 2 and sched.metrics.shuffles == 1
    print(f"  groupByKey->mapValues:  {sched.metrics.stages_run} stages, "
          f"{sched.metrics.shuffles} shuffle")

    # (c) join -> THREE stages (two map-side, one reduce-side), TWO shuffles.
    sched = DAGScheduler()
    left = parallelize(events[:500], 4).map(lambda kv: (kv[0], kv[1]))
    right = parallelize([("user0", "gold"), ("user1", "silver")], 2)
    joined = left.join(right, 3)
    got = sorted(sched.collect(joined))
    eager_join = sorted((u, (a, t)) for u, a in events[:500]
                        for u2, t in [("user0", "gold"), ("user1", "silver")] if u == u2)
    assert got == eager_join
    assert sched.metrics.stages_run == 3 and sched.metrics.shuffles == 2
    print(f"  map + join:             {sched.metrics.stages_run} stages, "
          f"{sched.metrics.shuffles} shuffles (each join input is exchanged)")
    print("  [ok] stage boundaries == shuffle boundaries, nothing else")


def demo_shuffle_is_the_cost() -> None:
    print("\nDemo 3: the shuffle moves every surviving record — so shrink it EARLY")
    events = make_events(10_000)

    # filter AFTER the shuffle: all 10k records cross the exchange...
    late = parallelize(events, 4).group_by_key(4) \
        .map_values(lambda vs: [v for v in vs if v > 90]).map_values(len)
    s_late = DAGScheduler()
    late_result = dict(s_late.collect(late))

    # ...filter BEFORE the shuffle: only the survivors cross.
    early = parallelize(events, 4).filter(lambda kv: kv[1] > 90) \
        .group_by_key(4).map_values(len)
    s_early = DAGScheduler()
    early_result = dict(s_early.collect(early))

    assert late_result == early_result, "same answer either way"
    print(f"  filter after shuffle:  {s_late.metrics.shuffle_records:>6,} records exchanged")
    print(f"  filter before shuffle: {s_early.metrics.shuffle_records:>6,} records exchanged")
    assert s_early.metrics.shuffle_records < s_late.metrics.shuffle_records / 5
    print("  [ok] identical result, ~10x less shuffle — Day 38's optimizer does this move for you")


def demo_skew_and_spill() -> None:
    print("\nDemo 4: one hot key -> one straggler task (skew), which then SPILLS")
    # 82% of records share one key; the rest spread over 60 keys.
    records = [("hot", i) if i % 100 < 82 else (f"k{i % 60}", i)
               for i in range(10_000)]
    sched = DAGScheduler()
    sched.collect(parallelize(records, 4).group_by_key(8).map_values(len))
    sizes = sched.metrics.last_shuffle_partition_sizes
    # group_by_key emits one (key, values) pair per key; measure the raw bucket
    # skew where it hurts — records per reducer at the exchange:
    buckets = [0] * 8
    for k, _ in records:
        buckets[bucket_of(k, 8)] += 1
    avg = sum(buckets) / len(buckets)
    print(f"  records per reduce task: {buckets}")
    print(f"  max/avg = {max(buckets) / avg:.1f}x — the max task IS the stage's runtime")
    assert max(buckets) > 5 * avg
    assert sum(buckets) == len(records)
    # spilling: give each task memory for 2_000 records
    spills = spill_count(buckets, memory_budget=2_000)
    print(f"  spilled runs per task (budget=2000): {spills}")
    assert max(spills) >= 3 and spills.count(0) >= 6
    print("  [ok] fixes: salt the hot key, broadcast-join instead, or AQE skew-split (Day 38)")
    del sizes


def demo_lineage_vs_checkpoint() -> None:
    print("\nDemo 5: recover a lost partition — lineage replay vs checkpoint")
    events = make_events(1_600)
    chain = parallelize(events, 8).map(lambda kv: (kv[0], kv[1] * 2)) \
                                  .filter(lambda kv: kv[1] % 3 == 0)
    full = DAGScheduler().collect_partitions(chain)

    # (a) narrow chain: replaying partition 5 reads exactly ONE source chunk.
    m = Metrics()
    replayed = recompute_partition(chain, 5, m)
    assert replayed == full[5]
    assert m.source_partitions_read == 1
    print(f"  narrow chain, lost partition 5: replay read {m.source_partitions_read}/8 source partitions")

    # (b) wide child: one lost output partition needs ALL source partitions.
    wide = chain.group_by_key(4).map_values(sum)
    wide_full = DAGScheduler().collect_partitions(wide)
    m = Metrics()
    replayed = recompute_partition(wide, 2, m)
    assert replayed == wide_full[2]
    assert m.source_partitions_read == 8
    print(f"  wide child, lost partition 2:  replay read {m.source_partitions_read}/8 source partitions"
          " (whole map stage!)")

    # (c) checkpoint the wide RDD: lineage truncated, recovery reads 0 sources.
    sched = DAGScheduler()
    sched.checkpoint(wide)
    m = Metrics()
    replayed = recompute_partition(wide, 2, m)
    assert replayed == wide_full[2]
    assert m.source_partitions_read == 0
    print(f"  after checkpoint:              replay read {m.source_partitions_read}/8 source partitions")
    # and the scheduler now plans a single stage on top of the checkpoint:
    sched2 = DAGScheduler()
    sched2.collect(wide.map_values(lambda v: v))
    assert sched2.metrics.stages_run == 1 and sched2.metrics.shuffles == 0
    print("  downstream plan on the checkpoint: 1 stage, 0 shuffles (lineage cut)")
    print("  [ok] lineage = free recovery for narrow chains; checkpoint caps the wide-dep blast radius")


def demo_skew_makes_one_task_the_stage_runtime() -> None:
    print("\nDemo 6: the stage's wall-clock is the MAX task, not the mean — salting fixes it")
    n_out = 8
    # 80% of rows share one hot key; the rest spread over 50 cold keys.
    records = [("hot", i) if i % 10 < 8 else (f"k{i % 50}", i) for i in range(10_000)]

    def bucket_sizes(recs: list, parts: int) -> list[int]:
        buckets = [0] * parts
        for k, _ in recs:
            buckets[bucket_of(k, parts)] += 1
        return buckets

    # A reduce task's runtime is ~proportional to the records it processes, so
    # the stage's wall-clock is the SLOWEST task — the barrier waits for it.
    skewed = bucket_sizes(records, n_out)
    stage_wall = max(skewed)
    mean_task = sum(skewed) / len(skewed)
    assert stage_wall == max(skewed), "the stage waits on the max task, not the mean"
    assert stage_wall > 3 * mean_task, "one hot task dominates the whole stage"
    print(f"  skewed buckets:  {skewed}")
    print(f"  stage wall-clock = max task = {stage_wall}, mean task = {mean_task:.0f}")

    # SALT the hot key across N salts (key -> (key, salt)); a two-phase
    # aggregation would then combine the N partials. Salting spreads the hot
    # key's rows across many reduce tasks, so no single task owns the stage.
    n_salt = 16
    salted = [(((k, v % n_salt) if k == "hot" else (k, 0)), v) for k, v in records]
    salted_sizes = bucket_sizes(salted, n_out)
    salted_wall = max(salted_sizes)
    assert salted_wall < stage_wall / 2, "salting spreads the hot key across tasks"
    print(f"  salted buckets:  {salted_sizes}")
    print(f"  salted stage wall-clock = {salted_wall} (down from {stage_wall})")
    print("  [ok] the straggler task IS the stage runtime; salting is the manual skew fix")


def demo_broadcast_join_avoids_the_shuffle() -> None:
    print("\nDemo 7: broadcasting the small side turns a 2-shuffle join into 0 shuffles")
    big = parallelize(make_events(4_000), 4)                     # (user, amount)
    small = [("user0", "gold"), ("user1", "silver"), ("user2", "bronze")]

    # (a) shuffle join: exchange BOTH sides -> two shuffles, every row moved.
    s_join = DAGScheduler()
    shuffled = s_join.collect(big.join(parallelize(small, 2), 4))
    assert s_join.metrics.shuffles == 2

    # (b) broadcast join: collect the tiny side to the driver and ship it into a
    # map-side flat_map (a NARROW op). The big side is never shuffled, so there
    # is no exchange, no barrier, and no possible skew on the join.
    s_bcast = DAGScheduler()
    by_key: dict = {}
    for k, tier in small:
        by_key.setdefault(k, []).append(tier)
    broadcast = big.flat_map(
        lambda kv: [(kv[0], (kv[1], t)) for t in by_key.get(kv[0], [])])
    got = s_bcast.collect(broadcast)
    assert s_bcast.metrics.shuffles == 0
    assert sorted(got) == sorted(shuffled), "broadcast join must give the same rows"
    print(f"  shuffle join:   {s_join.metrics.shuffles} shuffles, "
          f"{s_join.metrics.shuffle_records:,} records exchanged")
    print(f"  broadcast join: {s_bcast.metrics.shuffles} shuffles, 0 records exchanged")
    print("  [ok] no shuffle means no skew and no barrier — the first-choice skew fix")


def demo_shuffle_partitions_too_few_and_too_many() -> None:
    print("\nDemo 8: spark.sql.shuffle.partitions — the default 200 is almost never right")
    records = make_events(20_000)                # 8 keys, roughly uniform
    mem_budget, task_overhead, spill_penalty = 3_000, 50, 3_000

    def cost(n_out: int) -> dict:
        buckets = [0] * n_out
        for k, _ in records:
            buckets[bucket_of(k, n_out)] += 1
        # Spark launches ONE task per partition, even the empty ones — that is
        # the whole cost of over-partitioning.
        spills = sum(spill_count(buckets, mem_budget))
        return {
            "n_out": n_out,
            "max_task": max(buckets),
            "spill_runs": spills,
            # crude wall-clock: per-task scheduling overhead + the slowest task
            # + the extra I/O of every spilled run.
            "est": n_out * task_overhead + max(buckets) + spills * spill_penalty,
        }

    too_few, balanced, too_many = cost(2), cost(8), cost(2_000)
    for label, c in [("too few (2)", too_few), ("balanced (8)", balanced),
                     ("too many (2000)", too_many)]:
        print(f"  {label:<16} tasks={c['n_out']:<5} max_task={c['max_task']:<6} "
              f"spill_runs={c['spill_runs']:<3} est_cost={c['est']:,}")
    assert too_few["max_task"] >= balanced["max_task"], "fewer partitions -> giant tasks"
    assert too_few["spill_runs"] > balanced["spill_runs"], "giant tasks spill"
    assert too_many["n_out"] > 50 * balanced["n_out"], "over-partitioning = many empty tasks"
    assert balanced["est"] < too_few["est"] and balanced["est"] < too_many["est"]
    print("  [ok] too few spills on giant partitions; too many drowns in scheduling overhead")


def demo_how_real_spark_differs() -> None:
    print("\nDemo 9: how the real engine differs from this model")
    # Sanity anchor: our exchange counts every surviving record, which is why
    # the record count is a faithful proxy for shuffle cost even though we omit
    # sorted shuffle files, byte-range fetch, and map-side combiners.
    sched = DAGScheduler()
    sched.collect(parallelize(make_events(1_000), 4).group_by_key(4).map_values(sum))
    assert sched.metrics.shuffle_records == 1_000
    print("  [note] How the real system differs: a real map task writes ONE sorted, "
          "indexed shuffle file (not R little buckets) and reducers fetch byte ranges; "
          "reduceByKey/aggregateByKey pre-aggregate map-side so far fewer records cross "
          "the wire than our groupByKey; executors run many tasks concurrently under a "
          "unified on-/off-heap memory manager that spills per operator; and the shuffle "
          "cost is disk + network + (de)serialization + GC, not the pure record count we "
          "measure here. Our numbers are exact for records moved and partition sizes; the "
          "wall-clock story ('the max task, not the mean') is modelled, not timed.")


def main() -> None:
    demo_lazy_evaluation()
    demo_stage_cutting()
    demo_shuffle_is_the_cost()
    demo_skew_and_spill()
    demo_lineage_vs_checkpoint()
    demo_skew_makes_one_task_the_stage_runtime()
    demo_broadcast_join_avoids_the_shuffle()
    demo_shuffle_partitions_too_few_and_too_many()
    demo_how_real_spark_differs()
    print("\nAll demos passed (in-process mini-Spark — lineage, stages, shuffle, recovery).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW REAL SPARK DIFFERS (say these to sound like you've operated it)
# =============================================================================
# - Real Spark tracks PARTITIONERS: if an RDD is already hash-partitioned the
#   way a downstream op needs, the shuffle is SKIPPED (co-partitioned joins).
#   Our model always exchanges at wide deps.
# - The DataFrame/Dataset API adds an optimizer (Catalyst, Day 38) ABOVE this
#   layer; what we built here is the physical substrate it compiles into.
# - Map tasks write ONE sorted, indexed shuffle file (not n_out little ones);
#   reducers fetch byte ranges. Shuffle files persist so a reduce-task retry
#   doesn't rerun the map stage — our "wide recovery reads everything" is the
#   worst case (executor loss takes its shuffle files with it).
# - groupByKey is the teaching op; production code uses reduceByKey/aggregateByKey,
#   which pre-aggregate map-side ("combiner") so FAR fewer records cross the wire.
# - Executors run many tasks concurrently with an off-heap/unified memory
#   manager; spills happen per-operator (sort, aggregation, join build side).
# - Barrier note: AQE (Day 38) exploits the stage barrier — since everything
#   waits there anyway, that's a free point to re-plan with true statistics.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An RDD/DataFrame is a LAZY LINEAGE GRAPH — a recipe. Transformations build
#   nodes; only an action (collect/count/write) makes the scheduler run it.
# - NARROW dep: output partition <- one parent partition (map/filter); these
#   FUSE into one pipelined pass. WIDE dep: output partition <- ALL parent
#   partitions (groupBy/join/repartition); requires a hash-partitioned SHUFFLE.
# - The DAG scheduler cuts STAGES exactly at wide deps. Task = stage x partition.
#   A stage is also a BARRIER: nothing downstream starts until it finishes.
# - The shuffle is THE cost: every surviving record is serialized, written,
#   fetched over the network, deserialized. Optimize by shuffling less (filter/
#   project/pre-aggregate early) and evenly (skew).
# - SKEW: hash partitioning maps a hot key to one task; that straggler defines
#   stage runtime and SPILLS to disk when its bucket outgrows memory. Fixes:
#   salting, broadcast joins, AQE skew-split.
# - Fault tolerance: lineage replays exactly the lost partition (cheap for
#   narrow chains); wide deps need the whole parent stage unless shuffle files
#   survive — CHECKPOINTING truncates lineage to cap recovery cost.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Zaharia et al., "Resilient Distributed Datasets" (2012, NSDI) — the RDD
#   paper: lineage as fault tolerance, narrow vs wide deps, stages, why
#   recompute-the-partition beats replication —
#   https://www.usenix.org/system/files/conference/nsdi12/nsdi12-final138.pdf
# - Spark RDD Programming Guide — "Shuffle operations" — the exact section on
#   what a shuffle does, its disk/network/serialization cost and spilling —
#   https://spark.apache.org/docs/latest/rdd-programming-guide.html#shuffle-operations
# =============================================================================
