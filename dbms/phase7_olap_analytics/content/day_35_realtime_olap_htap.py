"""
=============================================================================
Day 35 — Real-Time OLAP & HTAP: ClickHouse, Druid/Pinot, SingleStore
=============================================================================

Probed at: Uber (Pinot powers user-facing analytics like restaurant-manager
dashboards), Cloudflare/observability shops (ClickHouse), Meta/LinkedIn (Pinot),
Confluent/Imply (Druid), and any "how do you serve analytics to USERS, not
analysts" loop. The distinction this day teaches: a cloud warehouse (Day 34)
answers the ANALYST'S query in seconds-to-minutes on data that's minutes-to-hours
old; REAL-TIME OLAP answers a USER-FACING query in MILLISECONDS on data that's
SECONDS old.

What separates Pinot/Druid/ClickHouse from Snowflake/Trino is one COMBINATION,
not any single feature: sub-second p99 on a filter-plus-aggregate over
FRESHLY-INGESTED data, sustained at HIGH QPS (thousands of concurrent queries).
A warehouse can hit any one of those in isolation; it cannot hit all three at
once, because its design assumes a handful of large analyst queries over data
that arrived hours ago. The engineer who has actually run one of these says the
quiet part out loud: the hard operational problem is not the query engine, it is
keeping the SEGMENT/PART COUNT under control while ingesting from a stream —
because the moment you turn on streaming ingestion, small files multiply and p99
falls off a cliff. Everything else is tuning.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No ClickHouse/Druid/SingleStore,
no Kafka, no network, no disk. We model the state machines and access patterns
being examined: sparse-index granule skipping, pre-aggregation at ingest, the
HTAP dual store, the star-tree, upserts, the too-many-segments pathology, and the
hybrid-table time boundary. We deliberately omit vectorized execution, real
columnar encodings, and the network scatter-gather.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
WHAT "REAL-TIME OLAP" ACTUALLY MEANS. The mechanism that delivers the
combination above has four moving parts:
  - COLUMNAR SEGMENTS: data is stored column-by-column in immutable, self-
    contained segments (Pinot/Druid) or parts (ClickHouse), so a query reads only
    the columns it touches and can be vectorized.
  - RICH PER-SEGMENT INDEXES: each segment carries its own indexes (inverted,
    range, bloom, star-tree) and min/max stats, so a selective filter jumps
    straight to matching rows instead of scanning the segment.
  - A BROKER THAT PRUNES BY METADATA: the query entry point looks at per-segment
    min/max and partition metadata and only routes the query to segments that can
    possibly match — the fewer segments touched, the lower the latency.
  - STREAMING INGESTION THAT MAKES A ROW QUERYABLE ON ARRIVAL: rows land in an
    in-memory consuming segment and are visible to queries BEFORE the segment is
    sealed to disk, which is what "data that's seconds old" buys you.

WRITE PATH (streaming): a row arrives from Kafka into the in-memory consuming
segment on the server; it is queryable immediately. When the consuming segment
hits a threshold (rows/time/size) it is SEALED into the columnar+indexed on-disk
format and a fresh consuming segment starts. READ PATH: the broker prunes
segments by metadata, scatters the filter+aggregate to the servers holding the
surviving segments, each server answers from its indexes, and the broker merges
the partials. Latency is dominated by HOW MANY SEGMENTS the broker could not
prune away.

-----------------------------------------------------------------------------
1a. THE THREE ENGINES, COMPARED ON THE AXES THAT MATTER
-----------------------------------------------------------------------------
  PINOT: best QPS/latency for PRE-MODELLED queries. Star-tree PRE-AGGREGATION
      makes a filter+aggregate near-O(1); realtime UPSERTS are first-class. The
      cost is heavy up-front config — you must declare the query shape (which
      dimensions, which metrics) to get the indexes and star-tree right.
  DRUID: architecturally similar to Pinot (segment-based, Kafka ingest, real-time
      + historical nodes), but TIME-PARTITIONED to its core and with ROLL-UP on
      ingest as the default idiom. Strong time-series bias: it assumes almost
      every query has a time filter, which is exactly the event/metrics workload
      it was built for.
  CLICKHOUSE: best RAW SCAN SPEED and the richest SQL. The MergeTree engine and
      aggressive vectorization make it the fastest at "scan a lot, aggregate a
      lot" and it expresses joins/window functions a scatter-gather engine can't.
      It is HISTORICALLY WEAKER at very-high-QPS point-ish serving and at upserts
      (those improved with projections and ReplacingMergeTree, but it is not a
      point-serving system the way Pinot's upsert tables are).

Rule of thumb: pre-modelled user-facing dashboards at high QPS -> Pinot; time-
series/metrics with roll-up -> Druid; ad-hoc-ish SQL and raw scan speed over huge
event tables -> ClickHouse.

-----------------------------------------------------------------------------
1b. CLICKHOUSE MergeTree — the odd one out, in detail
-----------------------------------------------------------------------------
ClickHouse is not segment-based like Pinot/Druid, so it deserves its own dive:
  - SPARSE PRIMARY INDEX. Unlike a B-tree (one entry per row), MergeTree stores
    ONE index entry per `index_granularity` rows (default 8192). That entry marks
    the START of a GRANULE. A lookup binary-searches the sparse marks to find the
    granule(s) that could contain the key, then SCANS those granules. The index
    locates a granule of ~8192 rows, NOT a row — this is the single most-
    misunderstood thing about ClickHouse (see INTERVIEW FRAMING).
  - PARTS AND BACKGROUND MERGES. Each INSERT creates a new immutable PART (a
    directory of column files). A background process MERGES small parts into
    larger ones, LSM-style. This is why single-row inserts are pathological and
    inserts must be BATCHED.
  - ReplacingMergeTree / AggregatingMergeTree. These engines give EVENTUAL dedup
    (keep the latest row per sorting key) or eventual rollup (pre-aggregate rows
    with the same key) — but only AS A SIDE EFFECT OF A MERGE, which is ASYNC. So
    right after inserting a duplicate, a plain SELECT still sees BOTH rows. To see
    deduplicated/rolled-up results deterministically you must add `FINAL` (forces
    the merge logic at query time, expensive) or a `GROUP BY` that re-aggregates.

-----------------------------------------------------------------------------
1c. HYBRID PINOT TABLES — the time boundary that prevents double-counting
-----------------------------------------------------------------------------
(Kept from the deep dive below and stated as a mechanism.) A hybrid table has an
OFFLINE table (batch-loaded, up to some max covered time T) and a REALTIME table
(streaming, covering roughly T-onwards but with overlap). If the broker queried
both blindly it would DOUBLE-COUNT the overlap. Instead it computes a TIME
BOUNDARY (the offline table's max covered time) and queries the offline table for
everything up to the boundary and the realtime table ONLY for time strictly after
it, then merges — so every row is counted exactly once. See
demo_hybrid_table_time_boundary_prevents_double_counting below.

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

-----------------------------------------------------------------------------
APACHE PINOT ARCHITECTURE — the deep dive (Uber/LinkedIn's real-time OLAP)
-----------------------------------------------------------------------------
"THE PLAYERS" above name-drops Pinot. This is the deep dive: how it's actually
built, because it's the one this repo expects you to know cold.

1. TABLE TYPES.
   - OFFLINE: batch-loaded segments (e.g. from a Spark job), immutable once
     built.
   - REALTIME: consumes directly from Kafka — Pinot itself IS the Kafka
     consumer, no separate streaming job feeds it.
   - HYBRID: an offline table and a realtime table sharing one logical
     schema/name. The broker splits each query at a TIME BOUNDARY: it asks
     the offline table for everything up to the boundary and the realtime
     table only for the range the offline table hasn't covered YET, then
     merges the two — so you never double-count the overlap.

2. COMPONENTS.
   - SERVER: hosts segments and does most query processing (per-segment
     filtering/aggregation). Usually split into separate OFFLINE servers and
     REALTIME servers, because the workloads differ (realtime servers also
     ingest; offline servers only serve).
   - BROKER: the query entry point. Knows the segment -> server routing
     table, scatters the query to the right servers, gathers and merges the
     partial results.
   - CONTROLLER: cluster management — segment assignment, table config,
     leader-elected (one controller leads at a time; the rest stand by).
   - MINION: offloads heavy PERIODIC background work — segment build,
     compaction, purge — off the servers that are busy serving queries.
   - DEEP STORE (S3/HDFS/GCS): durable, compressed segment storage; NOT
     queryable directly — the source of truth servers rebuild from, not
     something a query ever touches.
   - ZOOKEEPER (via Helix): holds cluster metadata — which segments exist,
     which server hosts which segment (the segment assignment map), and
     cluster/table state.

3. REALTIME INGESTION. A realtime server consumes Kafka directly into a
   CONSUMING segment held in server memory; rows are QUERYABLE IMMEDIATELY,
   before the segment is finalized. Once the segment hits a configured
   threshold (row count, time, or size) it's SEALED: converted to the
   columnar, indexed, on-disk segment format, uploaded to deep store, and a
   fresh consuming segment starts. Minions are not involved in this path —
   sealing happens on the realtime server itself, in the ingestion hot path.

4. INDEX TYPES — each accelerates a different query shape:
   - FORWARD index: docId -> value, DICTIONARY-ENCODED (store a small integer
     id per row, not the raw value) — the default access path for a column.
   - INVERTED index: value -> list of docIds — for a SELECTIVE WHERE on a
     dimension (jump straight to matching rows instead of scanning).
   - RANGE index: for numeric/time RANGE predicates (WHERE ts BETWEEN ...),
     where an inverted index per exact value would be too fragmented to help.
   - BLOOM FILTER: proves a value is DEFINITELY ABSENT from a segment, so the
     whole segment can be pruned without opening it.
   - TEXT index: Lucene-backed full-text search over a column.
   - TIMESTAMP index: pre-bucketed time granularities (day/hour/minute) so a
     time-range predicate becomes a cheap RANGE-index lookup on the bucket
     column instead of a raw timestamp range scan.
   - GEOSPATIAL index: H3 hexagonal cells, for "near this point" queries.
   - STAR-TREE index: see point 5 below — the distinctive one.

5. STAR-TREE INDEX. A configurable PRE-AGGREGATION TREE built inside a
   segment, on top of (not instead of) the raw rows. You choose the
   DIMENSION SPLIT ORDER and the METRIC AGGREGATIONS up front. Structurally:
     - each level of the tree splits on one dimension;
     - every node stores the pre-aggregated metric(s) for its ENTIRE subtree;
     - every node ALSO has a special STAR child that aggregates ACROSS all
       values of that dimension — the dimension is "starred out" (dropped)
       for that branch.
   A query that filters on some dimensions and aggregates a metric walks the
   tree: follow the REAL child for each dimension it filters on, follow the
   STAR child for each dimension it does NOT filter on, and lands on a single
   node holding the exact pre-aggregated answer — no document scan at all.
   maxLeafRecords caps how deep nodes are fully materialized; below that many
   records, the tree falls back to a plain scan of the remaining raw rows
   instead of paying for a barely-used branch. Contrast with a plain rollup
   (the PRE-AGGREGATION / ROLLUP section earlier in this list): a rollup REPLACES
   the raw rows and loses granularity;
   a star-tree is an INDEX that sits ALONGSIDE the raw rows, so you keep both
   drill-down AND near-O(1) pre-aggregated answers — at the cost of the extra
   storage the tree itself takes. See StarTreeIndex /
   demo_star_tree_prunes_the_scan below.

6. UPSERTS (realtime tables only). The server keeps an in-memory PRIMARY KEY
   -> (segment, docId) map pointing at each key's latest row. An UPDATE does
   NOT rewrite anything: it appends a new row to the consuming segment and
   REPOINTS the map at the new docId. The old row is still physically present
   — segments stay immutable — but the query layer, consulting the PK map,
   only ever surfaces the newest docId for that key. A DELETE appends a row
   flagged as a TOMBSTONE; the query layer filters out any key whose current
   row is a tombstone. Partial upserts merge column-by-column instead of
   replacing the whole row. The cost: the PK map is memory-resident (scales
   with distinct key count, not row count), and an upsert-enabled table MUST
   be partitioned by primary key in Kafka — every version of a key has to
   land on the same server, or the PK map would need cross-server
   coordination. See UpsertRealtimeTable /
   demo_upsert_keeps_segments_immutable below.

7. SINGLE-STAGE vs MULTI-STAGE QUERY ENGINE.
   - SINGLE-STAGE (v1, default): classic scatter-gather. Servers each compute
     a partial aggregate over their segments; the broker merges the partial
     results. Great for filter+aggregate on ONE table — cheap, low-latency.
   - MULTI-STAGE (v2): adds an intermediate EXCHANGE stage between servers, so
     the engine can shuffle data to do distributed JOINs and WINDOW FUNCTIONS
     across tables/servers — capabilities plain scatter-gather can't express
     — at the cost of a network shuffle single-stage never pays.

-----------------------------------------------------------------------------
1d. THE NAMED PATHOLOGY — too many small segments/parts
-----------------------------------------------------------------------------
This is the tell of someone who has run one of these in production. Streaming
ingestion FLUSHES a segment/part on every threshold hit; a high-throughput stream
with a low flush threshold therefore creates THOUSANDS of tiny segments. Query
latency is dominated by the number of segments the broker must fan out to, so
without compaction/merges to consolidate them, p99 collapses even though the total
row count is unchanged. The cure is background compaction (Pinot minions merge
sealed segments; ClickHouse merges parts) plus a sane flush threshold so segments
are born large.
  - In CLICKHOUSE this surfaces as the infamous `Too many parts` error — a HARD
    WRITE REJECTION (`parts_to_throw_insert`, default 3000 active parts per
    partition). The engine refuses new inserts to protect itself from an
    unbounded part count that merges can't keep up with. The fix is bigger batch
    inserts and fewer partitions, never "retry harder".
  - SECOND PATHOLOGY (Pinot upserts): the primary-key -> docId map is
    MEMORY-RESIDENT. It scales with the number of DISTINCT KEYS, not row count,
    so an unbounded key space (e.g. keying on a raw event id) grows the map until
    the server OOMs. Two consequences fall out: bound the key space, and the
    upsert table MUST be Kafka-partitioned BY PRIMARY KEY so every version of a
    key lands on the same server (otherwise the map would need cross-server
    coordination it does not have). See demo_too_many_small_segments_hurts_p99.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
  - USER-FACING analytics: dashboards, "your stats", leaderboards, in-product
    metrics served to end users at high QPS with sub-second p99 on fresh data
    (Uber restaurant-manager, LinkedIn "who viewed your profile").
  - Real-time observability / event analytics over huge append-mostly event
    streams (ClickHouse for logs/traces/metrics).
  - Time-series metrics with roll-up where almost every query filters on time
    (Druid).
  - Any place a pre-modelled filter+aggregate must return in milliseconds and the
    data is arriving continuously from Kafka.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
  - AD-HOC JOINS across several large tables: reach for Trino/Presto (Day 33) or
    Spark — a scatter-gather OLAP engine is not built for arbitrary large joins.
  - AS A SYSTEM OF RECORD / OLTP: these are append-optimized analytical stores
    with weak/eventual update semantics; use Postgres/DynamoDB for the source of
    truth and stream a copy in.
  - When the QUERIES ARE UNKNOWN IN ADVANCE: star-tree and index config need the
    query shape up front; an exploratory workload wants a warehouse (Day 34) or
    Trino.
  - LOW-QPS BATCH ANALYTICS: if you run a few big reports a day and don't need
    freshness, a warehouse is cheaper and simpler — don't pay for real-time OLAP
    you won't use.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
  - p99 QUERY LATENCY and SEGMENTS/PARTS SCANNED PER QUERY (Pinot
    `numSegmentsProcessed`, ClickHouse `read_rows`/parts in `system.query_log`).
    Latency is the SLA; segments-scanned is the diagnostic that explains it.
  - INGESTION LAG = consumer lag on the source Kafka topic (Pinot
    `llc.consumptionRate`/consumer offset lag). This is THE 3AM PAGE — if
    ingestion falls behind, "real-time" quietly becomes "stale".
  - NUMBER OF SEGMENTS/PARTS PER TABLE — the LEADING INDICATOR. It creeps up
    before latency degrades, so it warns you before the p99 SLA breaks. ClickHouse
    active parts per partition vs `parts_to_throw_insert`.
  - FAILED/QUEUED MERGES or compaction backlog (ClickHouse `system.merges`, Pinot
    minion task backlog): a stalled merger is what turns "many small segments"
    from a blip into an outage.
  - UPSERT MAP MEMORY (Pinot): heap held by the PK->docId map; a leading indicator
    of the OOM pathology.
  - BROKER FAN-OUT: how many servers/segments each query touches after pruning; a
    rising fan-out means pruning is losing effectiveness.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: Why can't I just use Snowflake/BigQuery for a user-facing dashboard?
A: A warehouse is built for throughput on a few big queries over stale-ish data,
   not thousands of concurrent queries/sec at sub-second p99 on data that arrived
   seconds ago. Real-time OLAP is that specific combination.

Q: (MISCONCEPTION) "ClickHouse's primary index is like a B-tree, so a point
   lookup is O(log n) to the row."
A: No. MergeTree's primary index is SPARSE: one mark per `index_granularity`
   (8192) rows. It locates a GRANULE of ~8192 rows, then SCANS that granule. It's
   a coarse skip index, not a per-row pointer — which is why ClickHouse is great
   at range scans and poor at high-QPS single-row point lookups.

Q: "Why is my Pinot query slow after I switched to streaming ingestion?"
A: Almost always SEGMENT COUNT. Streaming flushes a segment per threshold hit;
   without compaction the broker fans out to thousands of tiny segments and p99
   collapses even at the same row count. Check numSegmentsProcessed, then fix the
   flush threshold and enable minion compaction.

Q: What breaks when you turn on Pinot upserts on a high-cardinality key?
A: The PK->docId map is memory-resident and grows with distinct keys, so an
   unbounded key space OOMs the server. And the table must be Kafka-partitioned by
   primary key so all versions of a key land on one server.

Q: How does a hybrid Pinot table avoid double-counting the overlap between its
   offline and realtime tables?
A: The broker computes a TIME BOUNDARY (the offline table's max covered time),
   reads offline up to the boundary and realtime strictly after it, then merges —
   each row counted once.

Q: ClickHouse ReplacingMergeTree should dedup my rows — why do I still see
   duplicates right after insert?
A: Dedup happens as a SIDE EFFECT OF A BACKGROUND MERGE, which is async. Until the
   merge runs you see both versions. Use `FINAL` or a `GROUP BY` to get
   deterministic deduplicated results.

Q: (WHEN NOT TO PICK THIS) When would you NOT reach for real-time OLAP?
A: Ad-hoc joins across large tables (Trino/Spark), a system of record (OLTP),
   exploratory queries whose shape isn't known in advance (warehouse/Trino), and
   low-QPS batch reporting (a warehouse is cheaper).

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code below models: sparse-index granule skipping (MergeTreePart), roll-up at
ingest (RollupIngest), the HTAP dual store (HTAPTable), the star-tree
(StarTreeIndex), realtime upserts (UpsertRealtimeTable), the too-many-segments
latency pathology, and the hybrid-table time boundary. It deliberately omits real
columnar encodings, vectorized execution, the network scatter-gather, real Kafka/
ZooKeeper/Helix, Lucene/H3 indexes, and maxLeafRecords fallback in the star-tree.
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


# =============================================================================
# 4. Pinot STAR-TREE index: a pre-aggregation TREE inside a segment.
# =============================================================================

class StarTreeNode:
    """One node of a star-tree: a pre-aggregated metric for its subtree, plus
    either real children (one per distinct dimension value) or a STAR child
    (the dimension aggregated across ALL its values, i.e. dropped)."""

    def __init__(self):
        self.children: dict = {}                 # dimension value -> StarTreeNode
        self.star: "StarTreeNode | None" = None   # dimension "starred out"
        self.metric_sum: float = 0.0
        self.record_count: int = 0


class StarTreeIndex:
    """A configurable pre-aggregation TREE built inside a segment (Pinot).

    You pick the dimension SPLIT ORDER and the metric aggregation (SUM here).
    Each level splits on one dimension; each node stores the pre-aggregated
    metric for its whole subtree; each node ALSO has a STAR child that
    aggregates across every value of that dimension. A query follows a real
    child for each dimension it filters on and the STAR child for each
    dimension it doesn't, landing on ONE node holding the exact answer —
    no document scan. Trades storage (one node per dimension-value
    combination materialized) for a bounded, scan-free worst-case latency."""

    def __init__(self, dims: list[str], records: list[dict], metric: str):
        self.dims = dims
        self.metric = metric
        self.root = self._build(records, level=0)

    def _build(self, records: list[dict], level: int) -> StarTreeNode:
        node = StarTreeNode()
        node.metric_sum = sum(r[self.metric] for r in records)
        node.record_count = len(records)
        if level == len(self.dims):
            return node                            # leaf: fully starred out
        dim = self.dims[level]
        groups: dict = defaultdict(list)
        for r in records:
            groups[r[dim]].append(r)
        for value, group in groups.items():
            node.children[value] = self._build(group, level + 1)
        node.star = self._build(records, level + 1)   # star: this dim dropped
        return node

    def query(self, filters: dict) -> tuple[float, int]:
        """filters: dim -> value for dims filtered on; omitted dims walk the
        STAR child. Returns (pre-aggregated sum, index nodes touched)."""
        node = self.root
        for dim in self.dims:
            if dim in filters:
                node = node.children.get(filters[dim])
            else:
                node = node.star
            if node is None:
                return 0.0, 1
        return node.metric_sum, 1                  # ONE pre-aggregated read


def brute_force_scan(records: list[dict], filters: dict, metric: str) -> tuple[float, int]:
    """No index: touch EVERY raw record to apply the filter and sum the metric."""
    total = 0.0
    for r in records:
        if all(r[d] == v for d, v in filters.items()):
            total += r[metric]
    return total, len(records)


# =============================================================================
# 5. Pinot realtime UPSERT: PK map repoints at the newest docId; segments stay
#    immutable (the old row is still physically there, just not surfaced).
# =============================================================================

class UpsertRealtimeTable:
    """Models a Pinot realtime UPSERT table. An in-memory PRIMARY KEY ->
    latest docId map sits beside an append-only, physically immutable segment.
    UPDATE appends a new row and repoints the map — it never rewrites the old
    row in place. DELETE appends a tombstone; the query layer hides any key
    whose current row is a tombstone. Cost: the PK map is memory-resident,
    and Kafka must be partitioned by primary key so every version of a key
    lands on this same server."""

    def __init__(self):
        self.segment: list[dict] = []              # append-only, immutable rows
        self.pk_to_doc_id: dict = {}                # primary key -> latest docId

    def upsert(self, key, row: dict) -> None:
        doc_id = len(self.segment)
        self.segment.append({**row, "_key": key, "_deleted": False})
        self.pk_to_doc_id[key] = doc_id             # repoint; old row stays put

    def delete(self, key) -> None:
        doc_id = len(self.segment)
        self.segment.append({"_key": key, "_deleted": True})   # tombstone
        self.pk_to_doc_id[key] = doc_id

    def get(self, key):
        """Query layer: only the row the PK map currently points at is visible."""
        doc_id = self.pk_to_doc_id.get(key)
        if doc_id is None:
            return None
        row = self.segment[doc_id]
        return None if row["_deleted"] else row

    def physical_row_count_for(self, key) -> int:
        """How many physical rows for this key still exist in the segment —
        immutable segments never remove a version, they only get repointed past."""
        return sum(1 for r in self.segment if r["_key"] == key)


# =============================================================================
# 6. SEGMENT/PART count vs query cost: the too-many-small-segments pathology.
#    Query cost is dominated by a fixed PER-SEGMENT overhead the broker pays for
#    every segment it must open — so for a FIXED row count, more (smaller)
#    segments means a higher cost. Compaction/merging reduces the segment count
#    and restores latency. (ClickHouse throws "Too many parts" to hard-stop this.)
# =============================================================================

class SegmentedTable:
    """A table of `total_rows` split across `num_segments` immutable segments.
    A scan pays PER_SEGMENT_OVERHEAD once per segment PLUS one unit per row, so
    the segment count — not the row count — is what moves p99 under streaming."""

    PER_SEGMENT_OVERHEAD = 500          # units the broker pays to open/plan a segment
    THROW_INSERT_AT = 3000              # ClickHouse parts_to_throw_insert analogue

    def __init__(self, total_rows: int, num_segments: int):
        self.total_rows = total_rows
        self.num_segments = num_segments

    def scan_cost(self) -> int:
        """Fixed row work + per-segment overhead. Same rows, more segments -> more."""
        return self.total_rows + self.num_segments * self.PER_SEGMENT_OVERHEAD

    def flush_stream(self, rows_per_flush: int) -> None:
        """Streaming ingestion: one segment per flush -> many tiny segments."""
        self.num_segments = max(1, self.total_rows // rows_per_flush)

    def compact(self, into_segments: int) -> None:
        """Background merge/compaction folds small segments into a few big ones."""
        self.num_segments = into_segments

    def insert_would_be_rejected(self) -> bool:
        """ClickHouse refuses inserts once active parts exceed the threshold."""
        return self.num_segments > self.THROW_INSERT_AT


class HybridPinotTable:
    """A Pinot HYBRID table: an OFFLINE table covering time up to a boundary and a
    REALTIME table that OVERLAPS the boundary. The broker splits each query at the
    boundary so a row in the overlap is counted exactly once."""

    def __init__(self, offline_rows: list[dict], realtime_rows: list[dict],
                 time_boundary: int):
        self.offline_rows = offline_rows        # ts <= time_boundary (max covered)
        self.realtime_rows = realtime_rows      # streaming; overlaps the boundary
        self.time_boundary = time_boundary

    def count_naive_double_count(self) -> int:
        """WRONG: query both tables fully -> rows in the overlap counted twice."""
        return len(self.offline_rows) + len(self.realtime_rows)

    def count_with_time_boundary(self) -> int:
        """CORRECT: offline up to the boundary, realtime strictly after it."""
        offline = sum(1 for r in self.offline_rows if r["ts"] <= self.time_boundary)
        realtime = sum(1 for r in self.realtime_rows if r["ts"] > self.time_boundary)
        return offline + realtime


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


def demo_star_tree_prunes_the_scan() -> None:
    print("\nDemo 5: Pinot star-tree — pre-aggregation prunes the scan")
    records = []
    i = 0
    for region in ["US", "EU", "IN"]:
        for device in ["ios", "android"]:
            for _ in range(50):                    # 300 raw rows total
                records.append({"region": region, "device": device,
                                 "amount": float(i % 10)})
                i += 1

    tree = StarTreeIndex(dims=["region", "device"], records=records, metric="amount")

    # SUM(amount) WHERE region='US' — device is NOT filtered, so the query
    # follows region='US' then the STAR child for device (aggregated across
    # ios AND android for US) instead of enumerating device values.
    star_sum, star_reads = tree.query({"region": "US"})
    scan_sum, scan_reads = brute_force_scan(records, {"region": "US"}, "amount")

    assert star_sum == scan_sum                    # same answer as a full scan
    assert star_reads < scan_reads                  # 1 pre-agg node vs 300 raw rows
    print(f"  SUM(amount) WHERE region=US: star-tree touched {star_reads} "
          f"pre-agg node vs brute-force scanning {scan_reads} raw rows "
          f"(same sum={star_sum})")
    print("  [ok] filtered dims walk real children, unfiltered dims walk the "
          "STAR child -> one pre-aggregated read instead of a scan")


def demo_upsert_keeps_segments_immutable() -> None:
    print("\nDemo 6: Pinot realtime UPSERT — segments stay immutable, PK map repoints")
    t = UpsertRealtimeTable()
    t.upsert("order-1", {"status": "placed"})
    t.upsert("order-1", {"status": "shipped"})      # update -> new row, not in-place
    assert t.physical_row_count_for("order-1") == 2  # old row still physically there
    assert t.get("order-1")["status"] == "shipped"   # query sees only the newest
    print("  order-1: 2 physical rows on disk, query returns latest -> status=shipped")

    t.delete("order-1")
    assert t.physical_row_count_for("order-1") == 3  # tombstone appended, nothing removed
    assert t.get("order-1") is None                  # tombstone hides it at query time
    print("  [ok] delete appends a tombstone; segments remain immutable, query hides it")


def demo_too_many_small_segments_hurts_p99() -> None:
    print("\nDemo 7: the named pathology — too many small segments/parts crush p99")
    total_rows = 1_000_000
    # One big batch-loaded segment: cheap per-segment overhead.
    batch = SegmentedTable(total_rows, num_segments=1)
    baseline = batch.scan_cost()
    # Same rows, now streamed with a tiny flush threshold -> thousands of segments.
    stream = SegmentedTable(total_rows, num_segments=1)
    stream.flush_stream(rows_per_flush=200)          # 5,000 tiny segments
    slow = stream.scan_cost()
    assert stream.num_segments > batch.num_segments
    assert slow > baseline                            # SAME rows, higher cost
    print(f"  {total_rows:,} rows in {batch.num_segments} segment -> cost {baseline:,}")
    print(f"  same {total_rows:,} rows in {stream.num_segments:,} tiny segments "
          f"-> cost {slow:,} ({slow / baseline:.0f}x)")
    # ClickHouse would hard-reject inserts here ("Too many parts").
    assert stream.insert_would_be_rejected()
    print("  ClickHouse analogue: active parts > parts_to_throw_insert -> "
          "INSERT rejected ('Too many parts')")
    # Compaction folds them back into a few big segments -> latency restored.
    stream.compact(into_segments=1)
    assert stream.scan_cost() == baseline
    assert not stream.insert_would_be_rejected()
    print("  [ok] segment count (not row count) drives p99; compaction restores it")


def demo_sparse_primary_index_locates_a_granule_not_a_row() -> None:
    print("\nDemo 8: ClickHouse sparse index locates a GRANULE, not a row")
    rows = [{"ts": i, "v": float(i)} for i in range(80)]
    part = MergeTreePart(rows, sort_key="ts", granule=8)     # 8192 in real CH
    # A single-value "point" lookup on ts=20.
    hits, granules_read, _ = part.scan_range(20, 20)
    rows_physically_scanned = granules_read * part.granule
    assert [h["ts"] for h in hits] == [20]                   # one row matches
    # But the index only narrowed us to a GRANULE; we scanned the whole granule.
    assert rows_physically_scanned > len(hits)
    print(f"  point lookup ts=20 -> {len(hits)} row returned, but scanned "
          f"{rows_physically_scanned} rows ({granules_read} granule of "
          f"{part.granule}) to find it")
    print("  [ok] sparse index != B-tree: it finds a granule of N rows, then scans")


def demo_hybrid_table_time_boundary_prevents_double_counting() -> None:
    print("\nDemo 9: hybrid Pinot table — the time boundary prevents double-counting")
    # Offline table covers ts 0..100 (max covered time = boundary 100).
    offline = [{"ts": t} for t in range(0, 101)]             # 101 rows
    # Realtime table overlaps: it also has 90..100, plus fresh 101..110.
    realtime = [{"ts": t} for t in range(90, 111)]           # 21 rows
    tbl = HybridPinotTable(offline, realtime, time_boundary=100)
    # Truth: distinct timestamps 0..110 = 111 rows.
    truth = 111
    naive = tbl.count_naive_double_count()
    correct = tbl.count_with_time_boundary()
    assert naive > truth                                     # overlap 90..100 counted twice
    assert correct == truth
    print(f"  naive (query both fully) = {naive} (double-counts the 90..100 overlap)")
    print(f"  time-boundary split      = {correct} (offline<=100, realtime>100) == truth {truth}")
    print("  [ok] broker splits at the offline max-covered time -> each row counted once")


def demo_how_real_realtime_olap_differs() -> None:
    print("\nDemo 10: how the real engines differ (one honest note)")
    print("  [note] How the real system differs: these models count segments and "
          "rows as integers, but a real engine's p99 is set by columnar decode, "
          "vectorized SIMD execution, disk/page-cache behaviour, and a NETWORK "
          "scatter-gather across servers — none of which is here. ClickHouse's "
          "sparse index granule is 8192 rows (not 8), merges run on real threads, "
          "and 'Too many parts' is a live safety valve; Pinot's upsert PK map is "
          "real heap that OOMs a JVM, and the hybrid time boundary is computed "
          "from segment metadata in ZooKeeper. We model the DECISIONS, not the "
          "machinery.")


def main() -> None:
    demo_mergetree_granule_skip()
    demo_rollup_ingest()
    demo_htap_routing()
    demo_when_htap_vs_specialized()
    demo_star_tree_prunes_the_scan()
    demo_upsert_keeps_segments_immutable()
    demo_too_many_small_segments_hurts_p99()
    demo_sparse_primary_index_locates_a_granule_not_a_row()
    demo_hybrid_table_time_boundary_prevents_double_counting()
    demo_how_real_realtime_olap_differs()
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
# - Pinot specifics this file simplifies: no real Kafka/ZooKeeper/Helix, no actual
#   Lucene text index or H3 geospatial index, and StarTreeIndex here always
#   materializes every node (real Pinot's maxLeafRecords caps that and falls back
#   to a scan below the threshold). The single-stage vs multi-stage query engine
#   split, and the broker's time-boundary merge for HYBRID tables, are described
#   but not modeled in code.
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
# - Pinot HYBRID tables split each query at a TIME BOUNDARY between the offline
#   and realtime table so the two never double-count the overlapping range; a
#   REALTIME table's rows land in an in-memory CONSUMING segment and are
#   queryable immediately, before the segment is sealed to deep store.
# - STAR-TREE index: a pre-aggregation TREE that sits ALONGSIDE the raw rows
#   (unlike a rollup, which replaces them) — filtered dimensions walk real
#   children, unfiltered ones walk the STAR child, and a query lands on one
#   pre-aggregated node instead of scanning. UPSERTS keep segments immutable:
#   an update appends a new row and repoints an in-memory PK->docId map at it;
#   a delete appends a tombstone the query layer filters out.
# - THE NAMED PATHOLOGY: too many small segments/parts. Streaming ingestion
#   flushes a segment per threshold hit, so p99 collapses with segment count even
#   at a fixed row count; the cure is compaction/merges and a sane flush size.
#   ClickHouse hard-rejects with "Too many parts" (parts_to_throw_insert); Pinot's
#   upsert PK->docId map is memory-resident and OOMs on an unbounded key space, so
#   the table must be Kafka-partitioned by primary key.
# - MISCONCEPTION to correct: ClickHouse's primary index is NOT a B-tree. It is
#   SPARSE (one mark per 8192-row granule) — it locates a granule and scans it,
#   which is why it is great at range scans and poor at high-QPS point lookups.
#   Likewise ReplacingMergeTree dedups only as a side effect of an async merge, so
#   you need FINAL or GROUP BY to see deduplicated results deterministically.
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
# - Apache Pinot docs — "Star-Tree Index" — dimension split order, metric
#   aggregations, the STAR child, and maxLeafRecords —
#   https://docs.pinot.apache.org/basics/indexing/star-tree-index
# - Apache Pinot docs — "Upsert" — the primary-key -> docId map, tombstones,
#   and the Kafka-partition-by-primary-key requirement —
#   https://docs.pinot.apache.org/basics/data-import/upsert
# - ClickHouse docs — "ReplacingMergeTree" — why dedup is a side effect of an
#   async merge and when you need FINAL — the source of the duplicate-rows
#   surprise — https://clickhouse.com/docs/engines/table-engines/mergetree-family/replacingmergetree
# - Apache Druid docs — "Design" — segments, real-time vs historical processes,
#   time-partitioning, and roll-up on ingest — the time-series-first contrast to
#   Pinot — https://druid.apache.org/docs/latest/design/architecture
# =============================================================================
