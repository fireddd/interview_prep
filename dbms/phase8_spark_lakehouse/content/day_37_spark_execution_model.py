r"""
=============================================================================
Day 37 — Spark's Execution Model: Lineage, Stages, and Why the Shuffle Is King
=============================================================================

Probed at: Databricks (every loop), Uber, Netflix, Amazon EMR, Meta — "walk me
through what happens when you call .collect() on a DataFrame", "what's a stage
vs a task", "why is my job slow at stage 4 of 5". If you're interviewing at
Databricks this is the single most-probed systems topic: they built Spark, and
they expect you to know it below the API.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION: a mini-Spark. No JVM, no
cluster. We build the REAL skeleton, small:
  1. RDDs as a LAZY LINEAGE GRAPH — transformations build a plan, run nothing.
  2. A DAG SCHEDULER that cuts the graph into STAGES at shuffle boundaries and
     executes stage-by-stage, task-per-partition.
  3. A SIMULATED SHUFFLE — a hash-partitioned exchange with counted records, so
     "the shuffle is the expensive thing" is a NUMBER, not a slogan.
  4. FAULT TOLERANCE VIA LINEAGE — recompute exactly the lost partition — and
     where that story breaks (wide deps), which is what CHECKPOINTING is for.

-----------------------------------------------------------------------------
THE MENTAL MODEL (this exact picture wins the interview)
-----------------------------------------------------------------------------
    rdd = sc.parallelize(events, 4)        # 4 partitions
             .map(parse)                   # NARROW  — partition -> partition
             .filter(is_valid)             # NARROW  — no data movement
             .group_by_key(3)              # WIDE    — every input partition
             .map_values(sum)              #           feeds every output one

    NARROW dependency: each output partition depends on ONE parent partition.
        map/filter/mapValues chain FUSES into a single pass ("pipelining").
    WIDE dependency: each output partition depends on ALL parent partitions
        (groupByKey, join, repartition, distinct...). Requires a SHUFFLE:
        every task hash-partitions its output by key, writes it out, and the
        next stage's tasks each fetch their bucket from EVERY map task.

    The DAG scheduler CUTS A STAGE at every wide dependency:

        [parallelize -> map -> filter]  --shuffle-->  [group_by_key -> map_values]
        \__________ STAGE 1 __________/               \_________ STAGE 2 ________/

    Stage = maximal run of narrow deps, executed as one pipelined pass.
    Task  = one stage on one partition. #tasks = #partitions, per stage.

-----------------------------------------------------------------------------
TWO APIs OVER THE SAME ENGINE: RDD vs DataFrame/Dataset
-----------------------------------------------------------------------------
This file simulates the RDD layer (the primitive). In real code you almost
always use the DataFrame/Dataset API on top of it — same stages-and-shuffle
engine below, but with a query optimizer that rewrites your plan first:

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

-----------------------------------------------------------------------------
WHY THE SHUFFLE IS THE EXPENSIVE THING
-----------------------------------------------------------------------------
Inside a stage, data streams through fused functions in memory — no
serialization, no network, no disk. At a shuffle boundary EVERY record that
survives to that point is: serialized, written to local shuffle files (map
side), pulled across the network by every reducer that needs it, deserialized,
and often sorted or hashed again (reduce side). It is also a FULL BARRIER: the
next stage cannot start until every map task finishes. So the two levers that
dominate Spark tuning are (a) shuffle LESS data (filter/project early — Day 38
does this automatically) and (b) shuffle EVENLY (skew, below).

-----------------------------------------------------------------------------
SKEW and SPILLING (the two production killers)
-----------------------------------------------------------------------------
SKEW: hash partitioning sends each KEY to exactly one reducer. One hot key
(null ids, a mega-customer, a default value) -> one task gets most of the data
-> the whole stage waits on that straggler. Fixes: salt the hot key, broadcast
the small side of a join instead of shuffling, or let AQE split the skewed
partition at runtime (Day 38).
SPILLING: a reduce task that can't fit its bucket in execution memory spills
sorted runs to disk and merges them later — the job "works" but quietly does
multiples of the I/O. Skew causes spilling on ONE task, which is why one
straggler also shows huge "spill (disk)" in the Spark UI.

-----------------------------------------------------------------------------
FAULT TOLERANCE: LINEAGE vs CHECKPOINTING
-----------------------------------------------------------------------------
An RDD is not data — it is a RECIPE (source + the chain of transformations).
Lose a partition to a dead executor and Spark recomputes JUST that partition
by replaying the recipe — for a narrow chain that touches exactly one source
partition. Elegant and free... until a WIDE dep: the lost partition depended
on ALL parent partitions, so you'd replay the whole previous stage (Spark
mitigates by keeping shuffle files, but lose those too and it cascades).
CHECKPOINTING materializes an RDD to reliable storage and TRUNCATES lineage:
recovery = re-read, no recompute. You pay eager I/O to cap recovery cost —
essential for iterative jobs (ML, graph) whose lineage otherwise grows forever.

War story shape you can reuse: "5-stage job, stage 4 ran 40 minutes with 199
tasks done in 2 — one hot key owned 60% of the shuffle. Salted the key
(key -> (key, i % 16)), aggregated twice; stage went to 3 minutes." That story
IS this file.
=============================================================================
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


def main() -> None:
    demo_lazy_evaluation()
    demo_stage_cutting()
    demo_shuffle_is_the_cost()
    demo_skew_and_spill()
    demo_lineage_vs_checkpoint()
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
