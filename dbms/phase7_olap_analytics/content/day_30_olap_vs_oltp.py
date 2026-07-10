"""
=============================================================================
Day 30 — OLAP vs OLTP: The Analytics Landscape and "Why Not Just Postgres?"
=============================================================================

Probed at: Uber, DE Shaw, Databricks, Snowflake, Meta, Amazon — every data-
platform / analytics-adjacent loop. The question behind the question: "you have
a Postgres that serves the app fine; the analysts want to run `GROUP BY` over a
billion rows and it's melting the primary. What do you reach for, and WHY is a
different class of system the right answer?"

This is a CONCEPTUAL day, so the depth contract is ADAPTED honestly: section 3 is
"when a row store beats a column store and vice versa" (there is no single system
to say "don't use"), and section 4 is "what to monitor in a transactional vs an
analytical system". The one thing a candidate who has actually run both says that
a reader hasn't: the divergence is not "OLAP is bigger" — it is a PHYSICAL LAYOUT
decision (row-major vs column-major) that follows directly from the access
pattern, and the classic incident is pointing an analytical scan at the OLTP
primary and watching p99 collapse (section 1e).

This file MIXES real and modeled work on purpose:
  1. REAL SQL via `sqlite3` — we build a tiny STAR SCHEMA and run the two query
     SHAPES (an OLTP point-lookup vs an OLAP wide aggregation) so the difference
     is concrete, not hand-wavy.
  2. CLEARLY-LABELED IN-PROCESS MODELS — a decision tree `recommend_engine`, a
     cell-counting row-vs-column model, a zone-map pruning model, and a buffer-
     pool eviction model. No real Trino/Snowflake/ClickHouse; Python can't run
     them. The DECISIONS and the MECHANISMS are the transferable skill.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
The one table to memorize:

  Dimension       | OLTP (app database)     | OLAP (warehouse/lake)
  ----------------+-------------------------+------------------------
  Workload        | many tiny txns/sec      | few huge scans/queries
  Query shape     | point read/write by key | scan + GROUP BY on cols
  Storage layout  | ROW-oriented            | COLUMN-oriented
  Latency target  | single-digit ms, online | seconds..minutes, batch
  Data touched    | 1..hundreds of rows     | millions..billions rows
  Example systems | Postgres, MySQL,        | Snowflake, BigQuery,
                  | DynamoDB                | Trino, ClickHouse

  The single sentence: OLTP answers "what is the state of ORDER #123 right now";
  OLAP answers "what was revenue by region by day for the last 2 years".

a) THE PHYSICAL REASON THEY DIVERGE. It all follows from the access pattern.
   OLTP touches FEW ROWS and ALL of their columns: "give me order #123, all
   fields". The right physical layout is ROW-MAJOR — each row's columns stored
   contiguously — reached by a POINT LOOKUP through a B+ TREE index, inside a
   SHORT TRANSACTION, under HIGH CONCURRENCY (thousands of writers), with
   per-row locking. OLAP touches FEW COLUMNS across BILLIONS OF ROWS: "average
   amount over two years". The right layout is COLUMN-MAJOR — each column stored
   contiguously — read by a SEQUENTIAL SCAN with VECTORIZED (batch/SIMD)
   execution over compressed data, and NO per-row locking (the data is largely
   immutable).

b) THE ARITHMETIC. Take `SELECT avg(amount)` over 1,000,000,000 rows of a
   200-column table. A ROW store must read every row off disk to reach the one
   `amount` field in each — it drags all 200 columns along, ~200x the bytes it
   needs. A COLUMN store reads ONLY the `amount` column (~1/200 of the bytes),
   already contiguous and compressed, and often reads only the ROW GROUPS whose
   min/max ZONE MAP says they could match the predicate — skipping the rest
   without reading them at all. That ratio — not clever code — is the headline.
   (Day 31 makes the byte math and zone-map pruning concrete.)

c) THE WRITE-PATH DIVERGENCE. OLTP updates IN PLACE: find the row's page, mutate
   it, log it. OLAP is APPEND / IMMUTABLE-FILE oriented: data lands as new
   columnar files (Parquet/ORC) that are never edited. That is exactly why an
   UPDATE or DELETE in a warehouse is a FILE REWRITE (read the file, apply the
   change, write a new file), and why the lakehouse table formats — Delta,
   Iceberg, Hudi — exist to give you ACID UPDATE/DELETE/MERGE over immutable
   files via copy-on-write or merge-on-read (Days 36 and 40).

d) HTAP — WHAT IT ACTUALLY MEANS AND WHY IT'S HARD. Hybrid transactional/
   analytical processing is ONE system holding TWO layouts: a row-oriented store
   for fresh writes plus a columnar base for scans, with a small DELTA STORE of
   recent rows that a query merges on top of the columnar base at read time
   (SingleStore, TiDB, etc.). It's hard because of that merge and the freshness/
   latency trade: keep the delta small and merge often (fresh, but merge cost) or
   let it grow (cheaper writes, staler and slower scans). (Day 35.)

e) STAR vs SNOWFLAKE vs ONE-BIG-TABLE. Analytics data is modeled as a big
   central FACT table (one row per event/measurement — a sale, a click, a ride)
   surrounded by small DIMENSION tables that describe it (customer, product,
   date, region). You DENORMALIZE deliberately — the opposite of OLTP's 3NF —
   because the read pattern is "slice the facts by dimension attributes and
   aggregate a measure". A SNOWFLAKE schema normalizes the dimensions further
   (fewer bytes, more joins); a STAR keeps them flat (more bytes, fewer joins).
   Modern columnar engines compress repeated dimension values so cheaply that a
   ONE-BIG-TABLE (fully denormalized, no joins at all) is often the fastest of
   the three — the join you avoid is the cost you avoid.

f) ETL vs ELT. ETL: Extract, Transform in a separate engine, Load the clean
   result. ELT: Extract, Load raw into the warehouse, Transform IN the warehouse
   with SQL. The industry moved ETL -> ELT because cheap columnar compute made
   "load it all raw and transform with SQL" simpler than maintaining a separate
   transform tier.

g) THE NAMED PATHOLOGIES.
   ANALYTICAL SCAN ON THE OLTP PRIMARY. Run a `GROUP BY` over the whole table on
     your live Postgres and the sequential scan streams cold pages through the
     BUFFER POOL, EVICTING the hot pages your point lookups depend on. The moment
     the working set is gone, every point lookup misses cache and hits disk, and
     transactional p99 collapses — the analytics query took the OLTP path down
     with it. That is WHY you run analytics off a READ REPLICA, a CDC pipeline,
     or a separate warehouse, never against the primary.
   THE SMALL-FILES PROBLEM (the OLAP-side cousin). A columnar table accumulating
     millions of tiny files (a streaming writer committing every few seconds)
     destroys scan throughput: per-file footer reads and object-store round trips
     dominate, and the row groups are too small to prune or compress well.
     Compaction / OPTIMIZE exists precisely to coalesce them (Day 31/36).

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- OLTP (row store: Postgres/MySQL/DynamoDB): the application's live path — point
  reads and writes by key, short transactions, thousands of concurrent users,
  single-digit-ms latency, read-your-writes correctness (orders, accounts,
  sessions, inventory).
- OLAP (column store: Snowflake/BigQuery/ClickHouse/Trino): analytics over
  history — scans and GROUP BYs over millions-to-billions of rows, few
  concurrent big jobs, seconds-to-minutes latency, freshness that can lag
  (dashboards, reporting, ad-hoc exploration, ML feature builds).
- THE LANDSCAPE BY CATEGORY (know the category, not just the logo): cloud
  warehouse (Snowflake/BigQuery/Redshift — managed columnar MPP, the default,
  Day 34); federated query engine (Trino/Presto/Spark SQL — compute with no
  storage, queries data in place, Day 33); SQL-on-Hadoop + metastore (Hive, and
  the Hive metastore catalog everything reads, Day 32); real-time/HTAP
  (ClickHouse/Druid/Pinot/SingleStore — sub-second on fresh data, Day 35);
  lakehouse table formats (Iceberg/Delta/Hudi — ACID over object storage,
  Day 36).

-----------------------------------------------------------------------------
3. WHEN A ROW STORE BEATS A COLUMN STORE (AND VICE VERSA)
-----------------------------------------------------------------------------
- A ROW STORE WINS when you fetch WHOLE rows by key ("give me this order, all
  fields"), when you UPDATE/DELETE individual rows frequently (in-place vs a file
  rewrite), and when you need high write concurrency with per-row locking. Column
  stores are terrible at all three: reconstructing a full row means gathering
  from every column, and a single-row update is a file rewrite.
- A COLUMN STORE WINS when you scan MANY rows but FEW columns and aggregate — the
  fewer bytes read, the compression, the vectorization, and the zone-map pruning
  all compound (Day 31). It loses on point access and single-row mutation.
- DON'T PUT A WAREHOUSE IN A REQUEST PATH. A warehouse targets seconds, not
  milliseconds, and modest concurrency; a user-facing API needs the opposite.
  For sub-second user-facing analytics, reach for real-time OLAP (ClickHouse/
  Druid/Pinot), not a batch warehouse.
- DON'T RUN OLTP ON A COLUMN STORE. Point lookups and single-row updates on a
  columnar engine are pathologically slow; keep the transactional workload on a
  row store and feed the column store from it.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
On the OLTP side:
- BUFFER CACHE HIT RATIO — the leading indicator. A sudden drop is the tell that
  something (often a rogue analytical scan) evicted the working set; disk reads
  and latency follow.
- LOCK WAITS / blocked-query count — contention on hot rows.
- p99 POINT-LOOKUP LATENCY — the 3am page for the transactional path; when it
  collapses, correlate with the cache hit ratio above.

On the OLAP side:
- BYTES / PARTITIONS SCANNED PER QUERY — the cost signal (and the literal bill on
  BigQuery). A query scanning far more than it returns means pruning isn't
  working (unsorted data, or a non-partition predicate).
- SPILL-TO-DISK — a join/aggregation exceeding memory spills; the leading
  indicator of an under-provisioned or skewed query.
- QUEUE TIME vs EXECUTION TIME — high queue time means you're compute-starved
  (add a warehouse / concurrency), not that queries are slow.
- SMALL-FILE COUNTS per partition — the leading indicator of the small-files
  pathology; rising file counts predict collapsing scan throughput.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why is a column store faster for aggregates?" Four compounding reasons:
   it reads only the FEW COLUMNS referenced (not whole rows); each column is
   homogeneous so it COMPRESSES hard (fewer bytes again); execution is VECTORIZED
   over cache-resident column arrays (no per-row field extraction); and ZONE-MAP
   pruning skips row groups the predicate can't match without reading them. It is
   a STORAGE-LAYOUT win, not a "bigger box" win.

Q: "COMMON MISCONCEPTION — columnar is just faster, always." No. Columnar is
   faster for wide scans that touch few columns. For a point lookup of one whole
   row, or a single-row UPDATE, a column store is far SLOWER — it must gather the
   row from every column, and an update is a file rewrite. The layout matches the
   access pattern; neither layout is universally faster.

Q: "The analysts' report melted the app's Postgres. What happened and what do
   you do?" The analytical scan streamed cold pages through the buffer pool and
   EVICTED the hot working set, so point-lookup p99 collapsed. Move analytics off
   the primary: a read replica, a CDC pipeline into a warehouse, or a dedicated
   OLAP system. Never scan the OLTP primary for reporting.

Q: "Why is an UPDATE in a warehouse expensive?" Columnar files are immutable, so
   an update rewrites whole files rather than mutating a row in place. That's the
   motivation for Delta/Iceberg/Hudi's copy-on-write and merge-on-read (Day 36).

Q: "What is HTAP and why is it hard?" One system with two layouts (a row store
   for fresh writes, a columnar base for scans) plus a delta store merged at read
   time. The hard part is the merge and the freshness/latency trade: small,
   frequently-merged delta = fresh but costly; large delta = cheap writes but
   stale, slower scans.

Q: "When would you NOT reach for a warehouse?" When the query is in a user-facing
   request path needing millisecond latency and high concurrency (use real-time
   OLAP or serve from OLTP), or when the workload is transactional point access
   (stay on the row store).

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a REAL SQLite star schema running the two query shapes (point lookup vs
scan + GROUP BY); an in-process `recommend_engine` decision tree; and three small
MECHANISM models — a cell-counting comparison of bytes touched by a row vs column
scan, a zone-map row-group pruning model, and a fixed-capacity LRU buffer pool
that shows an analytical scan evicting the OLTP working set. SQLite is itself a
ROW store, so the SQL demos show the SHAPE of the two workloads, not the columnar
SPEED win — the added models make the physical cost explicit; Day 31 measures it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


# =============================================================================
# PART 1 — REAL SQL: a tiny star schema, and the two query SHAPES
# =============================================================================

def build_star_schema() -> sqlite3.Connection:
    """Build a minimal STAR SCHEMA in in-memory SQLite: a fact_sales table
    surrounded by dim_customer / dim_product / dim_date. Real SQL, no server.

    SQLite is a ROW store, so this does not show the columnar SPEED win — it
    shows the SHAPE of analytics data and the two query patterns. Day 31 models
    the row-vs-column I/O cost that a real column store exploits.
    """
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE dim_customer (
            customer_id INTEGER PRIMARY KEY,
            name TEXT, region TEXT )""")
    conn.execute("""
        CREATE TABLE dim_product (
            product_id INTEGER PRIMARY KEY,
            name TEXT, category TEXT )""")
    conn.execute("""
        CREATE TABLE dim_date (
            date_id INTEGER PRIMARY KEY,
            day TEXT, month TEXT )""")
    conn.execute("""
        CREATE TABLE fact_sales (
            sale_id     INTEGER PRIMARY KEY,
            customer_id INTEGER REFERENCES dim_customer(customer_id),
            product_id  INTEGER REFERENCES dim_product(product_id),
            date_id     INTEGER REFERENCES dim_date(date_id),
            quantity    INTEGER,
            amount      REAL )""")

    customers = [(1, "Ana", "US"), (2, "Bo", "EU"), (3, "Cy", "US"), (4, "Di", "EU")]
    products = [(10, "Widget", "hardware"), (20, "Gadget", "hardware"),
                (30, "License", "software")]
    dates = [(1000, "2026-01-01", "2026-01"), (1001, "2026-01-02", "2026-01"),
             (1002, "2026-02-01", "2026-02")]
    conn.executemany("INSERT INTO dim_customer VALUES (?,?,?)", customers)
    conn.executemany("INSERT INTO dim_product VALUES (?,?,?)", products)
    conn.executemany("INSERT INTO dim_date VALUES (?,?,?)", dates)

    # Deterministic fact rows: a spread of sales across the dimensions.
    facts = []
    sale_id = 1
    for cust in (1, 2, 3, 4):
        for prod in (10, 20, 30):
            for date in (1000, 1001, 1002):
                qty = (cust + prod + date) % 5 + 1
                amount = qty * (prod / 10.0)      # widget=1, gadget=2, license=3 each
                facts.append((sale_id, cust, prod, date, qty, amount))
                sale_id += 1
    conn.executemany("INSERT INTO fact_sales VALUES (?,?,?,?,?,?)", facts)
    conn.commit()
    return conn


def oltp_point_lookup(conn: sqlite3.Connection, sale_id: int) -> tuple:
    """OLTP SHAPE: fetch ONE row by primary key. Touches 1 row, all its columns.
    Milliseconds, index seek. This is what the app database does all day."""
    cur = conn.execute(
        "SELECT sale_id, customer_id, product_id, quantity, amount "
        "FROM fact_sales WHERE sale_id = ?", (sale_id,))
    return cur.fetchone()


def olap_revenue_by_region_month(conn: sqlite3.Connection) -> list[tuple]:
    """OLAP SHAPE: scan the fact table, JOIN small dimensions, GROUP BY dimension
    attributes, aggregate a MEASURE. Touches every fact row but only a few
    columns. This is the query a warehouse/column store is built for."""
    cur = conn.execute("""
        SELECT c.region, d.month, SUM(f.amount) AS revenue, COUNT(*) AS n
        FROM fact_sales f
        JOIN dim_customer c ON c.customer_id = f.customer_id
        JOIN dim_date     d ON d.date_id     = f.date_id
        GROUP BY c.region, d.month
        ORDER BY c.region, d.month """)
    return cur.fetchall()


def olap_top_category(conn: sqlite3.Connection) -> list[tuple]:
    """Another OLAP slice: revenue by product category (the classic 'roll up a
    measure along a dimension' ask)."""
    cur = conn.execute("""
        SELECT p.category, SUM(f.amount) AS revenue
        FROM fact_sales f
        JOIN dim_product p ON p.product_id = f.product_id
        GROUP BY p.category
        ORDER BY revenue DESC """)
    return cur.fetchall()


# =============================================================================
# PART 2 — DECISION MODEL: map a workload to the right class of engine
# =============================================================================

@dataclass(frozen=True)
class Workload:
    """The knobs an interviewer varies when asking 'what would you use?'."""
    pattern: str          # "point" (by key) or "scan" (aggregate over many rows)
    rows_scanned: int     # rows a typical query touches
    writes_per_sec: int   # ingest / mutation rate
    latency_ms: int       # required p99 for a query
    freshness: str        # "live" (must be current) or "batch" (minutes ok)
    federated: bool       # must query data across multiple existing sources?


def recommend_engine(w: Workload) -> str:
    """Encode the decision tree an interviewer wants to hear. Returns a category
    label (not a specific product) plus the one-line reason. Pure + importable.

    The ORDER of these checks matters — it is the reasoning, not a lookup table.
    """
    # 1. Point access on live data with heavy writes -> that's OLTP, stay there.
    if w.pattern == "point" and w.latency_ms <= 50 and w.freshness == "live":
        return "OLTP (Postgres/MySQL/DynamoDB): point access on live data — an OLAP engine buys nothing"
    # 2. Must join across several EXISTING stores without moving data -> federated.
    if w.federated:
        return "Query engine (Trino/Presto): federate across sources, no ETL/copy"
    # 3. User-facing sub-second analytics on fresh data -> real-time OLAP/HTAP.
    if w.pattern == "scan" and w.latency_ms <= 200 and w.freshness == "live":
        return "Real-time OLAP (ClickHouse/Druid/Pinot): sub-second on fresh data"
    # 4. Big batch aggregations, freshness can lag -> the cloud warehouse default.
    if w.pattern == "scan" and w.rows_scanned >= 1_000_000:
        return "Cloud warehouse (Snowflake/BigQuery/Redshift): big batch scans"
    # 5. Small analytical queries with no scale pressure -> just use the OLTP DB.
    return "OLTP is fine: analytical load is small; a read replica handles it"


# =============================================================================
# PART 3 — MECHANISM MODELS: the physical cost behind the two shapes
# =============================================================================

def row_scan_cells(n_rows: int, n_cols: int) -> int:
    """A row store reads WHOLE rows: to reach one column it drags all n_cols
    along. Bytes are proportional to rows * columns touched = n_rows * n_cols."""
    return n_rows * n_cols


def column_scan_cells(n_rows: int, projected_cols: int) -> int:
    """A column store reads ONLY the projected columns: rows * projected_cols.
    For a 200-column table and a 1-column aggregate that is ~1/200 the cells."""
    return n_rows * projected_cols


@dataclass
class ZoneGroup:
    """A row group with a per-column [min, max] — the zone map a scan consults
    BEFORE reading the group, exactly like a Parquet footer (Day 31)."""
    rows: list[int]
    lo: int
    hi: int


def build_zone_groups(values: list[int], group_size: int) -> list[ZoneGroup]:
    """Chop a column into row groups, recording each group's min/max."""
    groups = []
    for start in range(0, len(values), group_size):
        chunk = values[start:start + group_size]
        groups.append(ZoneGroup(chunk, min(chunk), max(chunk)))
    return groups


def scan_pruned(groups: list[ZoneGroup], lo: int, hi: int) -> tuple[int, int]:
    """Return (groups_read, groups_skipped) for predicate lo <= v <= hi. A group
    is SKIPPED when its [min,max] cannot overlap [lo,hi] — pruned without a read.
    Pruning only works when the data is SORTED on the predicate column; on
    unsorted data every group's range spans everything and nothing prunes."""
    read = skipped = 0
    for g in groups:
        if g.hi < lo or g.lo > hi:
            skipped += 1
        else:
            read += 1
    return read, skipped


class BufferPool:
    """A fixed-capacity LRU page cache — the OLTP buffer pool in miniature.

    Point lookups keep a small HOT set resident. A big analytical scan streams
    many COLD pages through the same cache, evicting the hot set, so the next
    point lookup MISSES and hits disk. This is the buffer-pool eviction pathology
    from section 1g, made observable via hit/miss counters.
    """

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self._pages: list[int] = []      # most-recently-used at the end
        self.hits = 0
        self.misses = 0

    def access(self, page_id: int) -> bool:
        """Touch a page. Returns True on a cache HIT, False on a MISS (disk)."""
        if page_id in self._pages:
            self._pages.remove(page_id)
            self._pages.append(page_id)
            self.hits += 1
            return True
        self.misses += 1
        self._pages.append(page_id)
        if len(self._pages) > self.capacity:
            self._pages.pop(0)           # evict least-recently-used
        return False

    def resident(self) -> set[int]:
        return set(self._pages)


# --- Demos ------------------------------------------------------------------

def demo_two_query_shapes() -> None:
    print("Demo 1: the SAME data, two query SHAPES (real SQL on a star schema)")
    conn = build_star_schema()
    n = conn.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
    print(f"  star schema built: {n} fact rows, 3 dimensions")

    row = oltp_point_lookup(conn, sale_id=1)
    assert row is not None and row[0] == 1
    print(f"  OLTP point-lookup sale_id=1 -> {row}  (1 row, index seek)")

    rollup = olap_revenue_by_region_month(conn)
    # Every (region, month) combo present; revenue is a positive float.
    assert all(r[2] > 0 for r in rollup)
    assert {r[0] for r in rollup} == {"US", "EU"}
    print("  OLAP revenue by (region, month) -> scans all facts, groups:")
    for region, month, revenue, cnt in rollup:
        print(f"    {region} {month}: revenue={revenue:6.1f}  ({cnt} rows)")
    conn.close()
    print("  [ok] point-lookup vs scan+GROUP BY are different SHAPES -> different engines")


def demo_category_rollup() -> None:
    print("\nDemo 2: roll a measure up a dimension (revenue by category)")
    conn = build_star_schema()
    by_cat = olap_top_category(conn)
    cats = [c for c, _ in by_cat]
    assert cats == sorted(cats, key=lambda c: -dict(by_cat)[c])   # sorted desc
    for cat, rev in by_cat:
        print(f"    {cat:10s} revenue={rev:6.1f}")
    conn.close()
    print("  [ok] 'slice facts by a dimension attribute, aggregate a measure' = OLAP")


def demo_engine_recommendation() -> None:
    print("\nDemo 3: map a workload to the right CLASS of engine")
    cases = [
        ("app: fetch order by id",
         Workload("point", rows_scanned=1, writes_per_sec=5000,
                  latency_ms=10, freshness="live", federated=False)),
        ("nightly revenue report over 2B rows",
         Workload("scan", rows_scanned=2_000_000_000, writes_per_sec=0,
                  latency_ms=60_000, freshness="batch", federated=False)),
        ("live dashboard: last-5-min click funnel",
         Workload("scan", rows_scanned=50_000_000, writes_per_sec=200_000,
                  latency_ms=150, freshness="live", federated=False)),
        ("join warehouse fact with a Postgres dim, no copy",
         Workload("scan", rows_scanned=10_000_000, writes_per_sec=0,
                  latency_ms=30_000, freshness="batch", federated=True)),
    ]
    for label, w in cases:
        rec = recommend_engine(w)
        print(f"    {label:42s} -> {rec.split(':')[0]}")
    # Spot-check the reasoning is stable.
    assert recommend_engine(cases[0][1]).startswith("OLTP")
    assert "warehouse" in recommend_engine(cases[1][1]).lower()
    assert "Real-time" in recommend_engine(cases[2][1])
    assert "Query engine" in recommend_engine(cases[3][1])
    print("  [ok] the decision is a short, defensible tree — not a pile of logos")


def demo_star_vs_norm() -> None:
    print("\nDemo 4: why analytics DENORMALIZES (star schema) — fewer joins to slice")
    conn = build_star_schema()
    # The rollup joins fact -> 2 small dims. In 3NF-OLTP you'd chase more tables;
    # the star keeps dimensions flat so a slice is fact + one dim per axis.
    plan = conn.execute(
        "EXPLAIN QUERY PLAN "
        "SELECT c.region, SUM(f.amount) FROM fact_sales f "
        "JOIN dim_customer c ON c.customer_id=f.customer_id GROUP BY c.region"
    ).fetchall()
    print("  query plan for a one-dimension slice:")
    for step in plan:
        print(f"    {step[-1]}")
    conn.close()
    print("  [ok] scan the fact, join a flat dimension, group — the star's read path")


def demo_column_store_reads_fewer_cells() -> None:
    print("\nDemo 5: a column store reads FEWER CELLS for a wide-table aggregate")
    n_rows, n_cols = 1_000_000, 200
    row_cells = row_scan_cells(n_rows, n_cols)
    col_cells = column_scan_cells(n_rows, projected_cols=1)   # SELECT avg(amount)
    ratio = row_cells / col_cells
    # The row store touches every column of every row; the column store one.
    assert col_cells == n_rows
    assert row_cells == n_rows * n_cols
    assert ratio == n_cols                       # exactly 200x for a 1/200 query
    print(f"  SELECT avg(amount) over {n_rows:,} rows x {n_cols} cols:")
    print(f"    row store   reads {row_cells:>14,} cells (all columns)")
    print(f"    column store reads{col_cells:>14,} cells (amount only)")
    print(f"  -> column store touches {ratio:.0f}x fewer cells (the headline win)")
    print("  [ok] fewer bytes read is a storage-LAYOUT win, not a bigger box")


def demo_zone_map_pruning_skips_row_groups() -> None:
    print("\nDemo 6: zone-map pruning skips row groups a predicate can't match")
    # A SORTED (e.g. date-clustered) column: monotonic values, tight per-group
    # ranges, so a range predicate prunes almost everything.
    sorted_col = list(range(100_000))
    groups = build_zone_groups(sorted_col, group_size=10_000)   # 10 groups
    read, skipped = scan_pruned(groups, lo=25_000, hi=25_100)
    assert read == 1 and skipped == 9, (read, skipped)
    # An UNSORTED column: each group's [min,max] spans the whole domain, so the
    # same predicate prunes NOTHING — pruning needs the data sorted/clustered.
    unsorted_col = [(i * 37) % 100_000 for i in range(100_000)]
    ug = build_zone_groups(unsorted_col, group_size=10_000)
    uread, uskipped = scan_pruned(ug, lo=25_000, hi=25_100)
    assert uskipped == 0 and uread == 10, (uread, uskipped)
    print(f"  sorted column:   read {read}/{len(groups)} groups, skipped {skipped}")
    print(f"  unsorted column: read {uread}/{len(ug)} groups, skipped {uskipped}")
    print("  [ok] pruning works only when the data is sorted on the predicate col")


def demo_analytical_scan_evicts_the_oltp_cache() -> None:
    print("\nDemo 7: an analytical scan evicts the OLTP working set (the pathology)")
    pool = BufferPool(capacity=8)
    hot_pages = list(range(4))          # the app's hot working set
    # Warm the cache with the transactional working set.
    for p in hot_pages:
        pool.access(p)
    # Point lookups now HIT — the working set is resident.
    before = sum(1 for p in hot_pages if pool.access(p))
    assert before == 4                  # all 4 hot pages hit
    assert set(hot_pages) <= pool.resident()
    # Now a rogue analytical GROUP BY streams a long run of COLD pages.
    for cold in range(100, 200):
        pool.access(cold)
    # The hot set has been evicted; the same point lookups now MISS -> disk.
    assert not (set(hot_pages) & pool.resident())
    after = sum(1 for p in hot_pages if pool.access(p))
    assert after == 0, after            # every hot page evicted -> cache miss
    print(f"  hot-page hits before scan: {before}/4; after the scan: {after}/4")
    print("  -> point-lookup p99 collapses; run analytics off a replica/warehouse")
    print("  [ok] the scan took the OLTP path down by evicting its buffer pool")


def demo_how_real_engines_differ() -> None:
    """One honest print about the gap between these models and real engines."""
    print(
        "[note] How the real system differs: a real column store (Snowflake/"
        "ClickHouse/BigQuery) layers dictionary/RLE/delta encodings then a codec "
        "(Snappy/ZSTD) under the cell counting here, splits scans across many MPP "
        "workers, and vectorizes execution over ~1024-value batches through SIMD "
        "kernels. A real buffer pool (Postgres shared_buffers) uses clock-sweep, "
        "not strict LRU, and the OS page cache sits beneath it. Zone maps in "
        "Parquet also carry null counts and optional bloom filters. These models "
        "show the DIRECTION and the mechanism; Day 31 measures the byte math."
    )


def main() -> None:
    demo_two_query_shapes()
    demo_category_rollup()
    demo_engine_recommendation()
    demo_star_vs_norm()
    demo_column_store_reads_fewer_cells()
    demo_zone_map_pruning_skips_row_groups()
    demo_analytical_scan_evicts_the_oltp_cache()
    demo_how_real_engines_differ()
    print("\nAll demos passed (real SQLite star schema + in-process decision model).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINES DIFFER
# =============================================================================
# - SQLite is a ROW store, so the OLAP query here reads whole rows — it shows the
#   SHAPE, not the speed. A real column store (Snowflake/ClickHouse/Redshift)
#   reads only the referenced columns, compresses each column, and vectorizes the
#   aggregate — often 10-100x less I/O for the same GROUP BY. Day 31 makes the
#   I/O math concrete.
# - Real warehouses are MPP: the scan is split across many worker nodes that each
#   aggregate a shard, then a final merge combines partials. We run single-node.
# - "Load into the warehouse" (ELT) vs "query it in place" (Trino/Presto) is a
#   real architectural fork (Days 33-34); here everything is one in-memory DB.
# - Freshness: a warehouse is typically minutes-to-hours behind via batch/ELT,
#   while real-time OLAP (Druid/ClickHouse) ingests continuously. The decision
#   model encodes that tradeoff but does not simulate the ingest lag.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - OLTP = many tiny point txns on live data (row store: Postgres). OLAP = few
#   huge scan+GROUP BY queries over history (column store: warehouse/lake). It is
#   a STORAGE-LAYOUT difference, so it needs a different CLASS of engine — not a
#   bigger OLTP box.
# - A row store drags every column off disk; a column store reads only the columns
#   you asked for, compresses them, and vectorizes — that is the entire reason
#   analytical engines exist (Day 31 proves the I/O math).
# - Analytics data is a STAR SCHEMA: a big central FACT table (events/measures)
#   plus small flat DIMENSION tables you slice by. You denormalize on purpose —
#   the opposite of OLTP's 3NF — because the read pattern is slice-and-aggregate.
# - The landscape by CATEGORY: cloud warehouse (Snowflake/BigQuery/Redshift, the
#   default), federated query engine (Trino/Presto, query data in place), SQL-on-
#   Hadoop + metastore (Hive), real-time/HTAP (ClickHouse/Druid/SingleStore), and
#   lakehouse table formats (Iceberg/Delta/Hudi).
# - "Why not just Postgres?" = point access & live writes -> stay OLTP; big batch
#   scans -> warehouse; federate across stores -> query engine; sub-second on
#   fresh data -> real-time OLAP. Say the reason, not just the product.
# - ELT (load raw, transform in-warehouse with SQL) has largely replaced ETL
#   because cheap columnar compute made a separate transform tier unnecessary.
# - WRITE PATH: OLTP mutates rows IN PLACE; OLAP appends IMMUTABLE columnar files,
#   so a warehouse UPDATE is a file rewrite — the reason Delta/Iceberg/Hudi exist.
# - PATHOLOGY: an analytical scan on the OLTP primary evicts the buffer pool the
#   point lookups depend on, and transactional p99 collapses — run analytics off
#   a replica/CDC/warehouse. On the OLAP side, the small-files problem is the
#   cousin: millions of tiny files destroy scan throughput (compaction/OPTIMIZE).
# - "Columnar = always faster" is FALSE: it wins on wide scans of few columns and
#   LOSES on point lookups and single-row updates. Layout matches access pattern.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kimball Group — "Star Schema OLAP Cube" — the canonical fact-vs-dimension
#   model and why you denormalize for analytics —
#   https://www.kimballgroup.com/data-warehouse-business-intelligence-resources/kimball-techniques/dimensional-modeling-techniques/star-schema-olap-cube/
# - Abadi, Boncz, Harizopoulos, Idreos & Madden — "The Design and
#   Implementation of Modern Column-Oriented Database Systems" — §1 lays out
#   exactly why the OLAP read pattern needs a different engine than OLTP —
#   http://www.cs.umd.edu/~abadi/papers/abadi-column-stores.pdf
# - CMU 15-721 Advanced Database Systems — "Storage Models & Data Layout"
#   lecture — row vs column layout (NSM vs DSM) from first principles —
#   https://15721.courses.cs.cmu.edu/spring2024/slides/02-data1.pdf
# =============================================================================
