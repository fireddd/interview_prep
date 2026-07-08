"""
=============================================================================
Day 35 — Real-Time OLAP & HTAP: ClickHouse, Druid/Pinot, SingleStore
=============================================================================

Probed at: Uber (Pinot powers user-facing analytics like restaurant-manager
dashboards), Cloudflare/observability shops (ClickHouse), Meta/LinkedIn (Pinot),
and any "how do you serve analytics to USERS, not analysts" loop. The distinction
this day teaches: a cloud warehouse (Day 34) answers the ANALYST'S query in
seconds-to-minutes on data that's minutes-to-hours old; REAL-TIME OLAP answers a
USER-FACING query in MILLISECONDS on data that's SECONDS old.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No ClickHouse/Druid/SingleStore.
We model the three tricks that make sub-second-on-fresh-data possible:
  1. SORTED STORAGE + SPARSE INDEX (ClickHouse MergeTree): granule skipping.
  2. PRE-AGGREGATION / ROLLUP AT INGEST (Druid/Pinot): the answer is precomputed.
  3. HTAP DUAL STORE (SingleStore): a ROWstore for point ops + a COLUMNstore for
     scans, in ONE system — route each query to the right one.

-----------------------------------------------------------------------------
WHY A WAREHOUSE ISN'T ENOUGH
-----------------------------------------------------------------------------
Snowflake/BigQuery are built for THROUGHPUT on big batch queries with lag. They
are NOT built to answer 10,000 dashboard queries/sec at p99 < 100ms on data that
arrived 3 seconds ago. That's a different job: user-facing analytics. If Uber
shows a driver their earnings-by-hour live, or a merchant their orders-right-now,
a batch warehouse can't hit the latency or the freshness. Real-time OLAP can.

-----------------------------------------------------------------------------
THE PLAYERS (one-liners)
-----------------------------------------------------------------------------
  CLICKHOUSE:  a column store built for SPEED. The MergeTree engine keeps data
      SORTED by a sorting key with a SPARSE primary index (one entry per ~8192-row
      GRANULE), merges parts in the background (LSM-ish), and vectorizes hard.
      Great for logs/events/observability. Inserts are batched; updates are weak.
  DRUID / PINOT:  segment-based real-time OLAP. Ingest from Kafka, optionally
      ROLL UP (pre-aggregate) at ingest, build inverted/bitmap indexes, and serve
      thousands of concurrent low-latency queries. Real-time nodes hold fresh
      data, historical nodes hold sealed segments. Uber/LinkedIn use Pinot for
      user-facing metrics.
  SINGLESTORE (ex-MemSQL):  distributed HTAP. One system with an in-memory
      ROWSTORE (fast point reads/writes/OLTP) AND a disk COLUMNSTORE (fast scans/
      OLAP). Serve transactions and analytics without ETL to a separate warehouse.

-----------------------------------------------------------------------------
HTAP — one system for OLTP + OLAP
-----------------------------------------------------------------------------
Hybrid Transactional/Analytical Processing: instead of an OLTP database + a
nightly ETL + a separate OLAP warehouse, run BOTH workloads on one system on
FRESH data. SingleStore does it with two storage formats under one SQL surface;
you point queries at a rowstore table (point ops) or a columnstore table (scans),
or it routes automatically. The win: no ETL lag, one copy of the data. The catch:
tuning one system for two opposite workloads is genuinely hard, and it rarely
beats a specialized OLTP or a specialized warehouse at that workload's extreme.

-----------------------------------------------------------------------------
PRE-AGGREGATION / ROLLUP — trade flexibility for latency
-----------------------------------------------------------------------------
If every dashboard asks "count/sum per minute per dimension", don't scan raw
events each time — AGGREGATE AT INGEST into per-minute buckets. Queries then read
tiny pre-summed rows (sub-ms) instead of scanning millions. You lose the ability
to ask questions the rollup didn't anticipate (and raw-event drill-down), and you
must pick the rollup granularity up front. Classic Druid pattern.
=============================================================================
"""

from __future__ import annotations

import bisect
from collections import defaultdict


# =============================================================================
# 1. ClickHouse MergeTree: sorted data + SPARSE primary index -> granule skipping
# =============================================================================

class MergeTreePart:
    """Data sorted by a key, with a SPARSE index: one mark per GRANULE of N rows.
    A range query binary-searches the marks to read only overlapping granules —
    NOT one index entry per row (that's the 'sparse' part)."""

    def __init__(self, rows: list[dict], sort_key: str, granule: int = 8):
        self.rows = sorted(rows, key=lambda r: r[sort_key])
        self.sort_key = sort_key
        self.granule = granule
        # Sparse mark = the sort-key value at the START of each granule.
        self.marks = [self.rows[i][sort_key]
                      for i in range(0, len(self.rows), granule)]

    def scan_range(self, lo, hi) -> tuple[list[dict], int, int]:
        """Read rows with lo <= sort_key <= hi, touching only granules whose
        range can overlap [lo,hi]. Returns (hits, granules_read, granules_total)."""
        total = len(self.marks)
        # First granule whose START could still be <= hi, and last whose data
        # could be >= lo. Using the marks, we read a contiguous band of granules.
        first = max(0, bisect.bisect_right(self.marks, lo) - 1)
        last = bisect.bisect_right(self.marks, hi)     # exclusive granule bound
        read = 0
        hits = []
        for g in range(first, last):
            read += 1
            start = g * self.granule
            for r in self.rows[start:start + self.granule]:
                if lo <= r[self.sort_key] <= hi:
                    hits.append(r)
        return hits, read, total


# =============================================================================
# 2. Druid/Pinot-style ROLLUP at ingest: precompute the dashboard's answer.
# =============================================================================

class RollupIngest:
    """Aggregate events AT INGEST into (bucket, dimension) -> summed measure.
    Dashboard queries then read tiny pre-summed rows instead of scanning raw."""

    def __init__(self, bucket_seconds: int, dims: list[str]):
        self.bucket = bucket_seconds
        self.dims = dims
        self.raw_count = 0
        self.agg: dict = defaultdict(lambda: {"sum": 0.0, "count": 0})

    def ingest(self, event: dict) -> None:
        self.raw_count += 1
        b = (event["ts"] // self.bucket) * self.bucket
        key = (b,) + tuple(event[d] for d in self.dims)
        cell = self.agg[key]
        cell["sum"] += event["amount"]
        cell["count"] += 1

    def query(self, bucket_start: int, dim_values: tuple) -> dict:
        """Sub-millisecond: one dict lookup, no scan of raw events."""
        return self.agg.get((bucket_start,) + dim_values, {"sum": 0.0, "count": 0})

    def rows_stored(self) -> int:
        return len(self.agg)     # pre-agg rows, usually << raw_count


# =============================================================================
# 3. SingleStore-style HTAP: rowstore (point) + columnstore (scan), one system.
# =============================================================================

class HTAPTable:
    """Two physical stores under one logical table. Point ops hit the in-memory
    ROWSTORE (dict by key, O(1)); analytical scans hit the COLUMNSTORE (columnar
    arrays, read only the needed column). A router picks the right one."""

    def __init__(self):
        self.rowstore: dict = {}                    # id -> row (point access)
        self.columnstore: dict = defaultdict(list)  # column -> array (scan)
        self.rowstore_reads = 0
        self.columnstore_cells = 0

    def insert(self, row: dict) -> None:
        self.rowstore[row["id"]] = row
        for col, val in row.items():
            self.columnstore[col].append(val)

    def point_lookup(self, id_: int) -> dict:
        """OLTP path: O(1) rowstore hit — no column scan."""
        self.rowstore_reads += 1
        return self.rowstore.get(id_)

    def scan_sum(self, measure: str) -> float:
        """OLAP path: read ONLY the measure column from the columnstore."""
        col = self.columnstore[measure]
        self.columnstore_cells += len(col)
        return sum(col)

    @staticmethod
    def route(query_kind: str) -> str:
        """The optimizer's routing decision, made explicit."""
        return "rowstore" if query_kind == "point" else "columnstore"


# --- Demos ------------------------------------------------------------------

def demo_mergetree_granule_skip() -> None:
    print("Demo 1: ClickHouse MergeTree — sparse index skips granules")
    rows = [{"ts": i, "v": float(i)} for i in range(80)]      # 80 rows
    part = MergeTreePart(rows, sort_key="ts", granule=8)      # 10 granules
    hits, read, total = part.scan_range(20, 27)              # one granule's worth
    vals = sorted(r["ts"] for r in hits)
    assert vals == list(range(20, 28))
    print(f"  80 rows in {total} granules of 8; WHERE ts IN [20,27] "
          f"read {read} granule(s)")
    assert read <= 2                                          # 1-2 granules, not 10
    print("  [ok] one SPARSE mark per granule -> range scans touch a tiny band")


def demo_rollup_ingest() -> None:
    print("\nDemo 2: Druid/Pinot rollup — pre-aggregate at ingest, query is a lookup")
    roll = RollupIngest(bucket_seconds=60, dims=["region"])
    # 10k raw events across 5 minutes x 2 regions.
    for i in range(10_000):
        roll.ingest({"ts": i % 300, "region": ["US", "EU"][i % 2],
                     "amount": float(i % 10)})
    print(f"  ingested {roll.raw_count:,} raw events -> stored {roll.rows_stored()} "
          f"pre-agg rows")
    assert roll.rows_stored() <= 5 * 2                        # 5 minute-buckets x 2 regions
    # A dashboard query is a single dict lookup — no scan.
    cell = roll.query(bucket_start=60, dim_values=("US",))
    assert cell["count"] > 0
    print(f"  dashboard query (minute=60, region=US) -> {cell} (one lookup, sub-ms)")
    print("  [ok] pre-aggregation trades flexibility for user-facing latency")


def demo_htap_routing() -> None:
    print("\nDemo 3: SingleStore HTAP — route point ops and scans to different stores")
    t = HTAPTable()
    for i in range(10_000):
        t.insert({"id": i, "region": ["US", "EU"][i % 2], "amount": float(i % 20)})

    assert HTAPTable.route("point") == "rowstore"
    assert HTAPTable.route("scan") == "columnstore"

    row = t.point_lookup(4242)                                # OLTP: O(1)
    assert row["id"] == 4242 and t.rowstore_reads == 1
    total = t.scan_sum("amount")                              # OLAP: one column
    print(f"  point_lookup(4242) -> rowstore hit, {t.rowstore_reads} row read")
    print(f"  scan_sum(amount) -> columnstore, read {t.columnstore_cells:,} cells "
          f"of ONE column (sum={total:,.0f})")
    # The scan touched only the amount column, not all 3 columns' worth of data.
    assert t.columnstore_cells == 10_000
    print("  [ok] one system, two stores: OLTP point ops AND OLAP scans on fresh data")


def demo_when_htap_vs_specialized() -> None:
    print("\nDemo 4: the honest tradeoff — HTAP convenience vs specialized extremes")
    recs = {
        ("point", "extreme_qps"): "specialized OLTP (Postgres/DynamoDB)",
        ("scan", "petabyte_batch"): "specialized warehouse (Snowflake/BigQuery)",
        ("mixed", "fresh_no_etl"): "HTAP (SingleStore) — one system, no ETL lag",
        ("scan", "user_facing_subsecond"): "real-time OLAP (Druid/Pinot/ClickHouse)",
    }
    for (kind, need), rec in recs.items():
        print(f"    {kind:6s}/{need:22s} -> {rec}")
    assert "HTAP" in recs[("mixed", "fresh_no_etl")]
    print("  [ok] HTAP wins on FRESH mixed workloads; specialized wins at each extreme")


def main() -> None:
    demo_mergetree_granule_skip()
    demo_rollup_ingest()
    demo_htap_routing()
    demo_when_htap_vs_specialized()
    print("\nAll demos passed (in-process real-time-OLAP model — not real ClickHouse/Druid/SingleStore).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINES DIFFER
# =============================================================================
# - ClickHouse MergeTree parts are immutable, sorted, and merged in the background
#   (LSM-like); the primary index is sparse (default 8192 rows/granule) and there
#   are extra skip indexes (min/max, set, bloom). Inserts should be BATCHED; single-
#   row inserts and UPDATE/DELETE (mutations) are expensive — the opposite of OLTP.
# - Druid/Pinot store immutable SEGMENTS, ingest from Kafka into real-time nodes,
#   hand sealed segments to historical nodes, and use bitmap/inverted indexes for
#   fast filtering + high concurrency. Rollup at ingest is optional but common.
# - SingleStore's rowstore is in-memory (skiplist) and its columnstore is disk-based
#   with segment min/max and hash indexes; a single query can even join across both.
#   Real HTAP also has to isolate the analytical scan from the transactional load so
#   one doesn't starve the other — a hard resource-governance problem.
# - Vectorized execution, late materialization, and code generation are the deep
#   speed tricks (esp. ClickHouse) we only gesture at.
# - Freshness/consistency: real-time OLAP typically gives eventual/near-real-time
#   visibility of just-ingested data, not the strict transactional guarantees of an
#   OLTP system.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Real-time OLAP answers USER-FACING queries in MILLISECONDS on data that's
#   SECONDS old — a different job from a batch warehouse (analyst queries, minutes,
#   data hours-old). Uber/LinkedIn use Pinot for exactly this.
# - ClickHouse (MergeTree): SORTED storage + a SPARSE primary index (one mark per
#   ~8192-row granule) -> range scans touch a tiny band of granules. Column store,
#   heavily vectorized, batch inserts, weak updates.
# - Druid/Pinot: segment-based, Kafka ingest, optional ROLLUP (pre-aggregate) at
#   ingest + bitmap indexes -> thousands of concurrent sub-second queries.
# - PRE-AGGREGATION trades flexibility for latency: precompute the dashboard's
#   per-bucket/per-dimension answer at ingest so queries are lookups, not scans —
#   at the cost of only answering questions the rollup anticipated.
# - SingleStore = HTAP: an in-memory ROWSTORE (point/OLTP) + a columnstore
#   (scan/OLAP) in ONE system, so you serve transactions AND analytics on fresh
#   data with no ETL. The catch: one system tuned for two opposite workloads
#   rarely beats a specialized OLTP or warehouse at that workload's extreme.
# - Decision: point at extreme QPS -> OLTP; petabyte batch -> warehouse; fresh
#   mixed load without ETL -> HTAP; user-facing sub-second analytics -> real-time OLAP.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - ClickHouse docs — "MergeTree" engine — sorted storage, granules, parts,
#   background merges, and skip indexes — the core real-time OLAP engine —
#   https://clickhouse.com/docs/engines/table-engines/mergetree-family/mergetree
# - ClickHouse docs — "A Practical Introduction to Sparse Primary Indexes" —
#   how the 8192-row granule index skips reads instead of pointing at rows —
#   https://clickhouse.com/docs/guides/best-practices/sparse-primary-indexes
# - Im et al. — "Pinot: Realtime OLAP for 530 Million Users" (SIGMOD 2018) —
#   segment storage, star-tree pre-aggregation, and lambda ingest for
#   user-facing sub-second analytics —
#   https://cwiki.apache.org/confluence/download/attachments/103092375/Pinot.pdf
# =============================================================================
