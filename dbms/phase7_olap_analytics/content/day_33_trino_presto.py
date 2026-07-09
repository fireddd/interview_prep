"""
=============================================================================
Day 33 — Trino / Presto: MPP with no storage, join strategy, and why queries
get killed ⭐
=============================================================================

Probed at: Uber (one of the largest Presto/Trino deployments on earth), Meta
(Presto's birthplace), Netflix, Amazon (Athena IS managed Presto), Databricks-
adjacent loops. This is the highest-yield engine in the phase for your targets.
The question: "you have data in HDFS/S3 AND in a Postgres AND in Kafka. How do
you run one SQL query across all of it without copying everything into one place?"

The one thing someone who has run Trino at scale says that a reader doesn't:
Trino keeps everything IN MEMORY and streams it between stages — there is no
intermediate materialization to disk by default — which is exactly why it is fast
AND why it dies on a query that doesn't fit. The 3am pages are not "it's slow to
plan"; they are "the query was KILLED at 90% with EXCEEDED_LOCAL_MEMORY_LIMIT"
(usually a broadcast join of a table that wasn't actually small, or a huge
high-cardinality GROUP BY) and "one worker is doing all the work" (data skew). A
candidate who has only read about Trino talks about federation; one who has
operated it talks about join strategy, memory pools, and skew.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is no cluster and no
network. We model the state machine being examined: MPP partial/final
aggregation, federation across connectors, pushdown, the two join strategies and
their cost, dynamic filtering, skew, and the in-memory failure mode.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Trino (formerly PrestoSQL; Presto was born at Meta) is a distributed MPP SQL
QUERY ENGINE with NO storage of its own. It is pure COMPUTE pointed at data
living elsewhere — S3/HDFS files (via the Hive metastore, Day 32), Postgres,
MySQL, Cassandra, Kafka, Mongo, Elasticsearch — through a CONNECTOR per source.
You bring the data; Trino brings the SQL and the parallelism. Because connectors
expose external systems as tables, a single query can JOIN across them
(federation) without any ETL.

The vocabulary, top to bottom:
  COORDINATOR: parses SQL, builds a logical plan, then a DISTRIBUTED plan, and
    schedules work. One per cluster (the brain).
  WORKERS: execute in parallel.
  STAGE: a slice of the distributed plan, cut at EXCHANGE (shuffle) boundaries.
  TASK: a stage's work on ONE worker.
  SPLIT: a unit of input — one file, one Parquet row-group, one partition.
  EXCHANGE: how data moves between stages (e.g. repartition by the GROUP BY key).

Query lifecycle: SQL -> logical plan -> distributed plan split into STAGES at
exchange boundaries -> TASKS per worker -> SPLITS as the unit of input. Execution
is PIPELINED: a stage starts producing rows before its input stage has finished,
and rows stream from stage to stage IN MEMORY. Nothing hits disk between stages
by default. That is the whole reason Trino is interactive (seconds) where Day 32's
Hive — which compiles to MapReduce and writes intermediate results to disk — is
batch (minutes).

A GROUP BY runs as the partial/final pattern: each worker computes a PARTIAL
aggregate over its splits, an exchange repartitions by the group key so each
worker owns some keys, and a FINAL stage merges the partials. Same idea as a
MapReduce combiner, but streamed in memory.

JOIN strategy is where cost is won or lost. Trino has two shapes:
  - BROADCAST join: the (supposedly small) build side is replicated to EVERY
    worker, which each build a local hash table; the large probe side is read
    where it lies and never shuffled. Cheap network IF the build side is truly
    small, because you move it once per worker instead of shuffling the big side.
  - PARTITIONED (hash / repartition) join: BOTH sides are shuffled across the
    network by the join key so matching keys land on the same worker. Necessary
    when both sides are large; the price is a full shuffle of both.
The COST-BASED OPTIMIZER picks between them using table statistics. Without stats
it guesses — and a bad guess (broadcasting a table that isn't small) is a leading
cause of the memory failure below. Trino also does JOIN REORDERING and DYNAMIC
FILTERING: the build side's key range is pushed to the probe scan at RUNTIME so
splits that cannot contain a matching key are never read — a large real-world win
on star-schema joins.

PUSHDOWN — do less work at the source. Trino asks a connector to apply
filters/projections (and sometimes aggregates) AT THE SOURCE so fewer rows/columns
cross the wire. Pushing `WHERE region='US'` into the Postgres connector means
Postgres returns 1% of the rows instead of Trino scanning all of them. Pushdown
capability VARIES by connector — a big reason one federated query is fast and
another slow.

THE NAMED PATHOLOGY — memory exhaustion / query killed. Trino holds hash tables
and aggregation state IN MEMORY, bounded by `query.max-memory-per-node` (and the
cluster-wide `query.max-memory`). A broadcast join of a table that turns out NOT
to be small, or a GROUP BY on a high-cardinality key, blows the per-node limit and
the query is KILLED with EXCEEDED_LOCAL_MEMORY_LIMIT — often at 90%, after minutes
of work. Spill-to-disk exists but is off or limited by default and slow. The fix
is not more memory: it is accurate statistics (so the optimizer picks a
partitioned join), forcing a partitioned join, or reducing cardinality — not
throwing RAM at a guess.

Second pathology — skew. If one join/group key value dominates the data, the
worker that owns that key does almost all the work while the others idle, and the
query's wall-clock time is that one straggler task's time. More workers do not
help; the hot key is the bottleneck.

Contrast with Spark, explicitly. Trino is for INTERACTIVE, in-memory, seconds-
scale SQL. Spark is for LONG, fault-tolerant, spill-to-disk BATCH. Crucially,
classic Trino has NO task-level retry by default: a lost worker KILLS the whole
query, because there are no materialized intermediate results to restart from.
(Fault-tolerant execution mode adds a spooling exchange and retries, trading
latency for resilience — it makes Trino more Spark-like for big ETL.)

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- INTERACTIVE analytics / ad-hoc SQL over a data lake, where seconds-scale
  latency matters and the working set fits in cluster memory.
- FEDERATION: one query joining a lake table, a Postgres table, and a Kafka topic
  without building pipelines to copy them into one store.
- A SHARED query layer many teams hit — the reason Uber and Netflix run it.
- Dashboards and exploration where the query is bounded and re-runnable, so
  fail-fast (rather than fault-tolerant retry) is an acceptable trade.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- ETL that MUST survive a worker dying mid-query. Classic Trino fails the whole
  query on a lost worker; use SPARK (spill + stage retry) for long fault-tolerant
  batch, or enable fault-tolerant execution and accept the latency hit.
- Very long-running jobs whose working set exceeds cluster memory — again Spark,
  which spills to disk by design.
- As a system of record or a STORAGE/serving layer — it stores nothing.
- Workloads needing sub-100ms latency or high-QPS point lookups — use a serving
  store (Pinot/ClickHouse, Day 35) or an OLTP database, not an MPP scan engine.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- QUEUED vs RUNNING queries and QUEUE TIME — the cluster's saturation signal;
  rising queue time means you are out of concurrency (resource groups full).
- PEAK MEMORY PER QUERY vs `query.max-memory-per-node` — the leading indicator
  for the kill below.
- FAILED QUERIES BY REASON — EXCEEDED_LOCAL_MEMORY_LIMIT is the tell for the
  memory pathology; this is the 3am page ("why did my query get killed at 90%?").
- WORKER CPU and GC pause time — long GC on one worker drags every stage that
  exchanges through it.
- SPLITS SCHEDULED vs COMPLETED, and BYTES SCANNED per query — how much input the
  query really touched (did pruning/pushdown work?).
- SKEW: MAX vs MEDIAN task time within a stage. A large gap is the "why is this
  query slow?" page — one straggler task IS the runtime.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Run one SQL query across S3, Postgres, and Kafka without copying data."
A: Trino, with a CONNECTOR per source. The coordinator plans a federated query;
   each connector lists splits and reads its source in place; Trino joins in its
   own memory. Push predicates/projections into each connector so only the needed
   rows/columns cross the wire.

Q: "MISCONCEPTION — 'Trino is a database.'"
A: It has NO storage. It is pure compute pointed at data that lives elsewhere.
   There is nothing to back up, no durability, no system of record — kill the
   cluster and you lose only in-flight queries. That is also why a lost worker can
   kill a query: there are no materialized intermediates to restart from.

Q: "Broadcast vs partitioned join — when each?"
A: Broadcast when one side is genuinely small: replicate it to every worker and
   leave the big side where it lies (one copy per worker, no shuffle of the big
   side). Partitioned when both sides are large: shuffle both by the join key so
   matches co-locate. The optimizer picks with statistics; broadcasting a table
   that isn't actually small is the classic way to blow up memory.

Q: "Why did my query get KILLED at 90%?"
A: Almost always memory: a broadcast join of a not-small table or a
   high-cardinality GROUP BY exceeded `query.max-memory-per-node`
   (EXCEEDED_LOCAL_MEMORY_LIMIT). The fix is stats / a partitioned join / less
   cardinality — or enabling spill — not adding RAM to cover a bad plan.

Q: "One query is far slower than a similar one. What do you check first?"
A: Skew — max vs median task time in the heavy stage. If one task's time equals
   the query's time, a single hot key is the bottleneck and more workers won't
   help; you salt the key or restructure the join.

Q: "Trino vs Spark — when NOT to pick Trino?"
A: Long, fault-tolerant batch that must survive a worker dying, or a working set
   bigger than cluster memory. Classic Trino fails fast on a lost worker and
   prefers memory to disk; Spark spills and retries stages. Use Spark there (or
   Trino's fault-tolerant execution, accepting the latency hit).

Q: "What is dynamic filtering and why does it matter?"
A: At runtime the build side's key range is pushed down to the probe-side scan, so
   splits that cannot contain a matching key are never read. On a star-schema join
   (a filtered small dimension against a huge fact table) it can prune most of the
   fact scan — a big real win that static planning can't get.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models MPP partial/final aggregation in one process, federation across
in-memory connectors, predicate pushdown, the network cost of broadcast vs
partitioned joins, dynamic filtering as split pruning, skew as per-worker row
counts, and the memory kill as "build side larger than a per-node limit." It
deliberately omits real network shuffles, the pipelined operator runtime, the
memory-pool subsystem (reserved vs general, spill), the cost-based optimizer, and
fault-tolerant execution.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass


# =============================================================================
# 1. MPP: split a scan across workers, partial-aggregate, then merge.
# =============================================================================

@dataclass
class Split:
    """A unit of work handed to a worker — a chunk of a table's rows."""
    source: str
    rows: list[dict]


def make_splits(rows: list[dict], n_splits: int) -> list[Split]:
    """Chop a table into N splits (like files/row-groups a connector lists)."""
    per = max(1, (len(rows) + n_splits - 1) // n_splits)
    return [Split("t", rows[i:i + per]) for i in range(0, len(rows), per)]


def worker_partial_aggregate(split: Split, group_col: str,
                             measure: str) -> dict:
    """A WORKER computes a PARTIAL SUM per group over its split only. Returns
    group -> partial sum. Runs independently on each worker, in parallel."""
    partial: dict = defaultdict(float)
    for r in split.rows:
        partial[r[group_col]] += r[measure]
    return dict(partial)


def coordinator_merge(partials: list[dict]) -> dict:
    """The COORDINATOR (final stage) MERGES per-worker partials into the answer.
    SUM is associative, so merging partial sums == summing all rows once."""
    final: dict = defaultdict(float)
    for p in partials:
        for group, val in p.items():
            final[group] += val
    return dict(final)


def run_mpp_group_by(rows: list[dict], group_col: str, measure: str,
                     n_workers: int) -> tuple[dict, int]:
    """Full MPP GROUP BY: split -> parallel partial aggregate -> merge. Returns
    (result, splits_processed). This is the shape of every Trino aggregation."""
    splits = make_splits(rows, n_workers)
    partials = [worker_partial_aggregate(s, group_col, measure) for s in splits]
    return coordinator_merge(partials), len(splits)


# =============================================================================
# 2. FEDERATION: connectors over different sources, joined in the engine.
# =============================================================================

class Connector:
    """A pluggable source. Lists splits and reads rows; can accept a pushed-down
    equality predicate so it returns FEWER rows. Real connectors: hive, postgresql,
    kafka, elasticsearch, ..."""

    def __init__(self, name: str, rows: list[dict]):
        self.name = name
        self._rows = rows
        self.rows_emitted = 0        # instrumentation: how many rows crossed out

    def scan(self, pushdown: dict | None = None) -> list[dict]:
        """Return rows, applying any pushed-down equality filter AT THE SOURCE."""
        out = []
        for r in self._rows:
            if pushdown and not all(r.get(k) == v for k, v in pushdown.items()):
                continue
            out.append(r)
        self.rows_emitted += len(out)
        return out


def federated_join(left: Connector, right: Connector, join_key: str,
                   left_pushdown: dict | None = None) -> list[dict]:
    """JOIN rows from two DIFFERENT connectors on join_key — the query neither
    source could answer alone, run without copying data into one store. Trino
    reads each source in place and joins in its own memory."""
    left_rows = left.scan(left_pushdown)
    right_rows = right.scan()
    index: dict = defaultdict(list)          # hash join: build on right
    for r in right_rows:
        index[r[join_key]].append(r)
    joined = []
    for l in left_rows:
        for r in index.get(l[join_key], []):
            joined.append({**r, **l})        # merge both sides' columns
    return joined


# =============================================================================
# 3. Join strategy: broadcast vs partitioned network cost, and dynamic filtering.
# =============================================================================

def broadcast_join_cost(build_rows: int, probe_rows: int, n_workers: int) -> int:
    """Network rows moved by a BROADCAST join: the build (small) side is
    replicated to EVERY worker; the probe (large) side is read in place and never
    shuffled. Cost = build_rows * n_workers. Cheap IFF the build side is small."""
    return build_rows * n_workers


def partitioned_join_cost(build_rows: int, probe_rows: int, n_workers: int) -> int:
    """Network rows moved by a PARTITIONED (hash) join: BOTH sides are shuffled
    across the network by the join key so matching keys co-locate. Cost =
    build_rows + probe_rows, independent of worker count."""
    return build_rows + probe_rows


def choose_join_strategy(build_rows: int, probe_rows: int, n_workers: int,
                         broadcast_row_limit: int) -> str:
    """A tiny cost-based choice: broadcast only when the build side is small
    enough that replicating it to every worker is cheaper than shuffling both
    sides. Real Trino uses table statistics; this is the same decision in one
    line. Returns 'broadcast' or 'partitioned'."""
    if build_rows <= broadcast_row_limit and \
            broadcast_join_cost(build_rows, probe_rows, n_workers) < \
            partitioned_join_cost(build_rows, probe_rows, n_workers):
        return "broadcast"
    return "partitioned"


def dynamic_filter_prune(build_rows: list[dict], probe_splits: list[Split],
                         join_key: str) -> tuple[list[Split], int]:
    """Dynamic filtering: at runtime the build side's set of join-key values is
    pushed to the probe scan, so a probe SPLIT with no matching key is skipped
    entirely. Returns (splits_actually_scanned, splits_skipped). This is why a
    filtered small dimension can prune most of a huge fact scan."""
    build_keys = {r[join_key] for r in build_rows}
    scanned, skipped = [], 0
    for split in probe_splits:
        if any(r.get(join_key) in build_keys for r in split.rows):
            scanned.append(split)
        else:
            skipped += 1
    return scanned, skipped


# =============================================================================
# 4. Skew: one hot key makes a single worker the whole query's runtime.
# =============================================================================

def assign_by_key(rows: list[dict], key_col: str, n_workers: int) -> list[int]:
    """Shuffle rows to workers by hashing the join/group key (a partitioned
    exchange). Returns each worker's row count. All rows with the same key land on
    the SAME worker — which is exactly why a hot key overloads one worker."""
    counts = [0] * n_workers
    for r in rows:
        counts[hash(r[key_col]) % n_workers] += 1
    return counts


def stage_runtime(worker_row_counts: list[int]) -> int:
    """A stage finishes when its SLOWEST task finishes. Model task time as its row
    count, so the stage's wall-clock time is the MAX across workers — the
    straggler, not the average."""
    return max(worker_row_counts)


# --- data builders ----------------------------------------------------------

def make_events(n: int) -> list[dict]:
    """Fact-ish rows living 'in the lake' (a hive connector)."""
    regions = ["US", "EU", "APAC"]
    return [{"user_id": i % 50, "region": regions[i % 3], "amount": float(i % 20)}
            for i in range(n)]


def make_users() -> list[dict]:
    """Dimension rows living 'in Postgres' (a postgresql connector)."""
    tiers = ["free", "pro", "enterprise"]
    return [{"user_id": i, "tier": tiers[i % 3]} for i in range(50)]


def make_skewed_events(n: int, hot_fraction: float = 0.9) -> list[dict]:
    """Events where one key value ('HOT') dominates: `hot_fraction` of rows share
    it, the rest spread over other keys. This is the shape that overloads one
    worker in a partitioned exchange."""
    hot = int(n * hot_fraction)
    rows = [{"key": "HOT", "amount": 1.0} for _ in range(hot)]
    rows += [{"key": f"k{i}", "amount": 1.0} for i in range(n - hot)]
    return rows


# --- Demos ------------------------------------------------------------------

def demo_mpp_scales_with_workers() -> None:
    print("Demo 1: MPP GROUP BY — partial aggregates on workers, merge on coordinator")
    rows = make_events(6000)
    # Same query, different worker counts -> SAME answer, more parallel splits.
    r2, splits2 = run_mpp_group_by(rows, "region", "amount", n_workers=2)
    r8, splits8 = run_mpp_group_by(rows, "region", "amount", n_workers=8)
    assert r2 == r8                          # result independent of parallelism
    # Cross-check against a single-node aggregate.
    single: dict = defaultdict(float)
    for row in rows:
        single[row["region"]] += row["amount"]
    assert r8 == dict(single)
    print(f"  revenue by region = "
          f"{ {k: round(v) for k, v in sorted(r8.items())} }")
    print(f"  2 workers -> {splits2} splits; 8 workers -> {splits8} splits; "
          f"same result")
    print("  [ok] partial-then-final aggregate: the core MPP pattern, streamed in memory")


def demo_federation() -> None:
    print("\nDemo 2: FEDERATION — join a lake table to a Postgres table, no copy")
    hive = Connector("hive", make_events(300))       # events in the lake
    pg = Connector("postgresql", make_users())       # users in Postgres
    # One SQL query across two sources: revenue rows enriched with user tier.
    joined = federated_join(hive, pg, join_key="user_id")
    assert joined and all("tier" in r and "amount" in r for r in joined)
    # Aggregate the federated result by the dimension that lived in Postgres.
    by_tier: dict = defaultdict(float)
    for r in joined:
        by_tier[r["tier"]] += r["amount"]
    print(f"  joined {len(joined)} rows across hive+postgresql connectors")
    print(f"  revenue by user TIER (a Postgres column) = "
          f"{ {k: round(v) for k, v in sorted(by_tier.items())} }")
    print("  [ok] one query spans two stores — the thing neither could answer alone")


def demo_pushdown() -> None:
    print("\nDemo 3: predicate PUSHDOWN — filter at the source, move fewer rows")
    events = make_events(300)
    # Without pushdown: connector emits ALL rows, engine filters later.
    no_push = Connector("hive", events)
    no_push.scan()                                   # engine would filter US after
    # With pushdown: connector applies region='US' and emits ~1/3 the rows.
    push = Connector("hive", events)
    push.scan(pushdown={"region": "US"})
    print(f"  no pushdown: connector emitted {no_push.rows_emitted} rows")
    print(f"  pushdown region='US': connector emitted {push.rows_emitted} rows")
    assert push.rows_emitted < no_push.rows_emitted
    print("  [ok] pushing WHERE into the connector cuts rows crossing the wire")


def demo_memory_limit() -> None:
    print("\nDemo 4: the failure mode — a query that exceeds memory FAILS fast")
    # Trino holds working state (hash tables, buffers) IN MEMORY. Simulate a
    # per-node limit and a build side too big to fit.
    per_node_limit = 1_000                            # 'rows' of working memory
    build_side = 5_000
    def plan_join(build_rows: int) -> str:
        if build_rows > per_node_limit:
            return "FAIL: Query exceeded per-node memory limit (enable spill or add nodes)"
        return "OK"
    assert plan_join(build_side).startswith("FAIL")
    assert plan_join(500) == "OK"
    print(f"  build side {build_side} rows > limit {per_node_limit} -> "
          f"{plan_join(build_side)}")
    print("  [ok] in-memory pipelining buys speed; the price is OOM without spill")


def demo_broadcast_vs_partitioned_join_cost() -> None:
    print("\nDemo 5: broadcast vs partitioned join — the network-cost trade")
    n_workers = 10
    # Small dimension joined to a huge fact: broadcast wins (replicate the small
    # side once per worker instead of shuffling the big side).
    small_build, big_probe = 100, 10_000_000
    b_cost = broadcast_join_cost(small_build, big_probe, n_workers)
    p_cost = partitioned_join_cost(small_build, big_probe, n_workers)
    print(f"  small build ({small_build}) x big probe ({big_probe:,}): "
          f"broadcast={b_cost:,} rows vs partitioned={p_cost:,} rows")
    assert choose_join_strategy(small_build, big_probe, n_workers,
                                broadcast_row_limit=1_000) == "broadcast"
    assert b_cost < p_cost
    # Two large sides: broadcast would replicate a big table 10x -> partitioned.
    big_build = 5_000_000
    assert choose_join_strategy(big_build, big_probe, n_workers,
                                broadcast_row_limit=1_000) == "partitioned"
    print(f"  large build ({big_build:,}): optimizer picks PARTITIONED (shuffle both)")
    print("  [ok] broadcast for a small side; partitioned when both sides are large")


def demo_dynamic_filtering_prunes_splits() -> None:
    print("\nDemo 6: dynamic filtering — build-side keys prune probe splits at runtime")
    # Filtered small dimension: only two user_ids survive the WHERE.
    dimension = [{"user_id": 7}, {"user_id": 42}]
    # Huge fact table split into row-groups; most splits hold neither key.
    fact = make_events(1000)                          # user_id in 0..49
    probe_splits = make_splits(fact, n_splits=50)
    scanned, skipped = dynamic_filter_prune(dimension, probe_splits, "user_id")
    print(f"  probe splits: {len(probe_splits)} total -> "
          f"{len(scanned)} scanned, {skipped} skipped by dynamic filter")
    assert skipped > 0 and len(scanned) < len(probe_splits)
    # Every scanned split really does contain a surviving key.
    keys = {7, 42}
    assert all(any(r["user_id"] in keys for r in s.rows) for s in scanned)
    print("  [ok] splits that can't match a build key are never read (star-schema win)")


def demo_skew_makes_one_task_the_runtime() -> None:
    print("\nDemo 7: skew — one hot key makes a single worker the whole runtime")
    n_workers = 8
    even = make_events(8000)                          # keys spread over user_id
    skewed = make_skewed_events(8000, hot_fraction=0.9)
    even_counts = assign_by_key(even, "user_id", n_workers)
    skew_counts = assign_by_key(skewed, "key", n_workers)
    print(f"  even data:   per-worker rows {even_counts}, "
          f"stage runtime = max = {stage_runtime(even_counts)}")
    print(f"  skewed data: per-worker rows {skew_counts}, "
          f"stage runtime = max = {stage_runtime(skew_counts)}")
    # Even data: the slowest worker is close to the average -> good parallelism.
    assert stage_runtime(even_counts) < len(even) // 2
    # Skewed data: one worker holds the hot key -> its task IS the runtime.
    assert stage_runtime(skew_counts) >= int(8000 * 0.9)
    print("  [ok] more workers don't help a hot key — the straggler task is the runtime")


def demo_broadcast_of_a_big_table_exceeds_memory() -> None:
    print("\nDemo 8: the kill — broadcasting a not-small table exceeds per-node memory")
    n_workers = 10
    per_node_limit = 1_000_000                        # rows of hash table per node
    # A broadcast join builds the ENTIRE build side in memory on EVERY worker.
    def build_side_memory(build_rows: int) -> int:
        return build_rows                             # one full copy per worker
    def run_broadcast(build_rows: int) -> str:
        if build_side_memory(build_rows) > per_node_limit:
            return "KILLED: EXCEEDED_LOCAL_MEMORY_LIMIT (build side too big to broadcast)"
        return "OK"
    # A table wrongly assumed 'small' (bad/missing stats) blows the per-node limit.
    assert run_broadcast(5_000_000).startswith("KILLED")
    # The fix is NOT more memory: a PARTITIONED join splits the build side across
    # workers, so each holds ~1/n_workers of it and fits.
    per_worker_after_partition = 5_000_000 // n_workers
    assert per_worker_after_partition <= per_node_limit
    assert run_broadcast(500_000) == "OK"
    print(f"  broadcast 5,000,000 rows -> {run_broadcast(5_000_000)}")
    print(f"  same join, PARTITIONED: ~{per_worker_after_partition:,} rows/worker -> fits")
    print("  [ok] the fix is stats/partitioned join/less cardinality, not more RAM")


def demo_how_real_trino_differs() -> None:
    """One honest print about the gap between this model and the real engine."""
    print(
        "\n[note] How the real system differs: a real coordinator builds a "
        "distributed plan of STAGES connected by EXCHANGES; workers run pipelined "
        "OPERATORS over SPLITS with real network shuffles, not a single process. "
        "Memory is a real subsystem (per-query and per-node pools, reserved vs "
        "general, and spill-to-disk that we model only as pass/fail). The "
        "cost-based optimizer uses table statistics to pick join order and "
        "broadcast-vs-partitioned; without stats it guesses, which is how the "
        "memory kill happens in practice. Skew is fought with skewed-join handling "
        "and salting. Classic Trino fails a query on a lost worker; fault-tolerant "
        "execution adds a spooling exchange and stage retries, trading latency for "
        "resilience. Presto (Meta/Linux Foundation) and Trino (the original team) "
        "share this execution model; AWS Athena is managed Presto/Trino."
    )


def main() -> None:
    demo_mpp_scales_with_workers()
    demo_federation()
    demo_pushdown()
    demo_memory_limit()
    demo_broadcast_vs_partitioned_join_cost()
    demo_dynamic_filtering_prunes_splits()
    demo_skew_makes_one_task_the_runtime()
    demo_broadcast_of_a_big_table_exceeds_memory()
    demo_how_real_trino_differs()
    print("\nAll demos passed (in-process MPP model — not a real Trino cluster).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - A real coordinator builds a distributed plan of STAGES connected by EXCHANGES;
#   workers run pipelined OPERATORS over SPLITS with real network shuffles. We run
#   the partial/final aggregate in one process to show the pattern, not the wire.
# - Connectors are rich: they expose split enumeration, statistics, and varying
#   PUSHDOWN (predicate/projection/aggregation/limit/join). Which pushdowns a
#   connector supports is often the difference between a 2s and a 2min query.
# - Memory management is a real subsystem (per-query, per-node pools, reserved vs
#   general, spill-to-disk, fault-tolerant execution with an exchange spooling
#   layer). We model only "too big -> fail fast."
# - Presto vs Trino: same lineage (Presto @ Meta), forked into PrestoDB (Meta/
#   Linux Foundation) and Trino (the original team). AWS Athena and Athena-like
#   services are managed Presto/Trino. The execution model in this file is common
#   to both.
# - Cost-based optimization, dynamic filtering (build-side values pushed to prune
#   the probe scan), and reservation-based scheduling are all real and out of scope.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Trino/Presto is a distributed SQL QUERY ENGINE with NO storage. It is pure
#   compute pointed at data living elsewhere via a CONNECTOR per source.
# - Architecture: a COORDINATOR plans SQL into STAGES and schedules TASKS over
#   SPLITS onto WORKERS; EXCHANGES move data between stages. A GROUP BY = workers
#   PARTIAL-aggregate their splits, then a FINAL stage MERGES the partials.
# - It is INTERACTIVE because execution is PIPELINED and IN-MEMORY (nothing hits
#   disk between stages) — the opposite of Hive's MapReduce-to-disk batch model.
#   The price: a query bigger than cluster memory FAILS fast unless spill is on.
# - FEDERATION is the headline: one SQL query can JOIN a lake table (hive
#   connector) with a Postgres table with a Kafka topic — querying data IN PLACE,
#   no ETL/copy. This is why Uber/Netflix run it as a shared query layer.
# - PUSHDOWN (predicate/projection/aggregation) makes a connector do work at the
#   source so fewer rows cross the wire; pushdown support varies by connector and
#   often decides whether a federated query is fast.
# - USE it for interactive/ad-hoc analytics and federation; do NOT use it as a
#   system of record, for high-QPS point lookups, or where a job must survive
#   mid-query failures the classic way (that's Spark's lane).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Sethi et al. — "Presto: SQL on Everything" (IEEE ICDE 2019) — the
#   architecture paper: coordinator/worker MPP, the Connector API, stages
#   and splits, in-place federation —
#   https://trino.io/Presto_SQL_on_Everything.pdf
# - Trino docs — "Pushdown" — predicate / projection / aggregation / limit
#   pushdown pushed INTO the connector to cut data movement —
#   https://trino.io/docs/current/optimizer/pushdown.html
# - Trino docs — "Trino concepts" — coordinator, workers, stages, tasks,
#   splits: the vocabulary of how one query fans out across the cluster —
#   https://trino.io/docs/current/overview/concepts.html
# - Trino docs — "Properties reference: Memory management" — query.max-memory
#   and query.max-memory-per-node, the limits behind EXCEEDED_LOCAL_MEMORY_LIMIT,
#   and the spill-to-disk knobs —
#   https://trino.io/docs/current/admin/properties-memory-management.html
# - Trino docs — "Fault-tolerant execution" — the spooling-exchange mode that
#   adds task retries so a lost worker doesn't kill the whole query —
#   https://trino.io/docs/current/admin/fault-tolerant-execution.html
# =============================================================================
