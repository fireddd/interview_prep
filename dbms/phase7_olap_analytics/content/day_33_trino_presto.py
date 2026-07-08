"""
=============================================================================
Day 33 — Trino / Presto: The Distributed Query Engine With No Storage ⭐
=============================================================================

Probed at: Uber (one of the largest Presto/Trino deployments on earth), Meta
(Presto's birthplace), Netflix, Amazon (Athena IS managed Presto), Databricks-
adjacent loops. This is the highest-yield engine in the phase for your targets.
The question: "you have data in HDFS/S3 AND in a Postgres AND in Kafka. How do
you run one SQL query across all of it without copying everything into one place?"

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No cluster, no network. We model
the two ideas that make Trino what it is:
  1. MPP EXECUTION: a coordinator SPLITS a scan across WORKERS; each worker
     aggregates its shard (a PARTIAL aggregate); the coordinator MERGES partials.
  2. FEDERATION: pluggable CONNECTORS let one query JOIN a "hive" table with a
     "postgres" table — querying data IN PLACE, no ETL/copy.
Plus PREDICATE/AGGREGATION PUSHDOWN into a connector.

-----------------------------------------------------------------------------
WHAT TRINO IS (and what it is NOT)
-----------------------------------------------------------------------------
Trino (formerly PrestoSQL; Presto was born at Meta) is a distributed SQL QUERY
ENGINE with NO storage of its own. It is pure COMPUTE that points at data living
elsewhere — S3/HDFS files (via the Hive metastore, Day 32), Postgres, MySQL,
Cassandra, Kafka, Elasticsearch — through a CONNECTOR per source. You bring the
data; Trino brings the SQL and the parallelism.

Contrast with Day 32's Hive: Hive compiles to MapReduce and writes intermediate
results to DISK between stages (batch, minutes). Trino runs a PIPELINED, IN-
MEMORY, streaming execution model — stages pass data to the next stage as it's
produced, nothing hits disk. That is why Trino is INTERACTIVE (seconds) where
Hive is batch. The cost: a query that exceeds cluster memory FAILS (classic
Presto "Query exceeded per-node memory limit") unless spill-to-disk is enabled.

-----------------------------------------------------------------------------
THE ARCHITECTURE (know these words)
-----------------------------------------------------------------------------
  COORDINATOR: parses SQL, plans it, breaks it into STAGES, schedules TASKS onto
    workers, and returns results. One per cluster (the brain).
  WORKERS: execute tasks in parallel. Each task processes SPLITS (a split = a
    chunk of a source, e.g. one file / one row group / one partition).
  EXCHANGE: how data moves between stages (e.g. repartition by GROUP BY key so
    each worker owns some keys for the final aggregate).
  CONNECTOR: the plugin that lists splits and reads rows from a specific source,
    and can accept PUSHED-DOWN predicates/projections/aggregates.

A GROUP BY runs as: workers do a PARTIAL aggregate on their splits -> exchange by
group key -> a FINAL aggregate merges partials. Same partial/final pattern as a
MapReduce combiner, but streamed in memory.

-----------------------------------------------------------------------------
PUSHDOWN — do less work at the source
-----------------------------------------------------------------------------
Trino asks a connector to apply filters/projections (and sometimes aggregates) AT
THE SOURCE so fewer rows/columns cross the wire. Pushing `WHERE region='US'` into
the Postgres connector means Postgres returns 1% of the rows instead of Trino
scanning all of them. Pushdown capability VARIES by connector — a big reason one
federated query can be fast and another slow.

-----------------------------------------------------------------------------
WHEN TO USE / WHEN NOT
-----------------------------------------------------------------------------
USE: interactive analytics/ad-hoc SQL over a data lake; FEDERATING across
  multiple stores without building pipelines; a shared query layer many teams hit.
NOT: as a system of record (it stores nothing); for high-QPS point lookups (use
  OLTP); for huge batch ETL that must be fault-tolerant mid-query (Spark spills
  and retries stages; classic Trino prefers to fail fast — though fault-tolerant
  execution now exists). It is a QUERY engine, not a database.
=============================================================================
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


def main() -> None:
    demo_mpp_scales_with_workers()
    demo_federation()
    demo_pushdown()
    demo_memory_limit()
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
# =============================================================================
