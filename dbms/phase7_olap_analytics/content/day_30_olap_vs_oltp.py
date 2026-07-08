"""
=============================================================================
Day 30 — OLAP vs OLTP: The Analytics Landscape and "Why Not Just Postgres?"
=============================================================================

Probed at: Uber, DE Shaw, Databricks, Snowflake, Meta, Amazon — every data-
platform / analytics-adjacent loop. The question behind the question: "you have
a Postgres that serves the app fine; the analysts want to run `GROUP BY` over a
billion rows and it's melting the primary. What do you reach for, and WHY is a
different class of system the right answer?"

This file MIXES two things on purpose:
  1. REAL SQL via `sqlite3` — we build a tiny STAR SCHEMA and run the two query
     SHAPES (an OLTP point-lookup vs an OLAP wide aggregation) so the difference
     is concrete, not hand-wavy.
  2. A CLEARLY-LABELED IN-PROCESS DECISION MODEL — `recommend_engine(workload)`
     that encodes the tradeoffs an interviewer wants you to reason about. No real
     Trino/Snowflake/ClickHouse here; Python can't run them. The DECISION is the
     transferable skill.

-----------------------------------------------------------------------------
OLTP vs OLAP — the one table to memorize
-----------------------------------------------------------------------------
  Dimension       | OLTP (app database)     | OLAP (warehouse/lake)
  ----------------+-------------------------+------------------------
  Workload        | many tiny txns/sec      | few huge scans/queries
  Query shape     | point read/write by key | scan + GROUP BY on cols
  Storage layout  | ROW-oriented            | COLUMN-oriented
  Latency target  | single-digit ms, online | seconds..minutes, batch
  Data touched    | 1..hundreds of rows     | millions..billions rows
  Example systems | Postgres, MySQL,        | Snowflake, BigQuery,
                  | DynamoDB                | Trino, ClickHouse

  (Also: OLTP touches the WHOLE row for a few rows; OLAP touches 3-5 of 200
  columns for billions of rows. OLTP is live/authoritative; OLAP lags
  minutes-to-hours behind via ELT, and serves a few jobs, not thousands of
  concurrent writers.)

  The single sentence: OLTP answers "what is the state of ORDER #123 right now";
  OLAP answers "what was revenue by region by day for the last 2 years".

-----------------------------------------------------------------------------
WHY A ROW STORE IS THE WRONG SHAPE FOR ANALYTICS
-----------------------------------------------------------------------------
A row store keeps each row's columns physically together. To `SUM(amount)` over a
billion rows it must read every row off disk — dragging along the other 195
columns you did NOT ask for. A COLUMN store keeps each column together, so a
scan of `amount` reads ONLY `amount`: less I/O, and the values are homogeneous so
they COMPRESS hugely (dictionary/RLE) and VECTORIZE (SIMD over a run of ints).
That is the whole reason a separate class of engine exists — it is a STORAGE
LAYOUT decision, not a "bigger box" decision. (Day 31 makes the I/O math real.)

-----------------------------------------------------------------------------
THE STAR SCHEMA — the shape analytics data takes
-----------------------------------------------------------------------------
Analytics data is modeled as a big central FACT table (one row per event/
measurement: a sale, a click, a ride) surrounded by small DIMENSION tables that
describe it (customer, product, date, region). You DENORMALIZE deliberately —
the opposite of OLTP's 3NF — because the read pattern is "slice the facts by
dimension attributes and aggregate a measure". A SNOWFLAKE schema normalizes the
dimensions further; a star keeps them flat for fewer joins. (Day 34/36 revisit.)

-----------------------------------------------------------------------------
THE MODERN LANDSCAPE (know the categories, not just the logos)
-----------------------------------------------------------------------------
  CLOUD WAREHOUSE (Snowflake, BigQuery, Redshift)  [Day 34]
      Managed columnar MPP; storage & compute separated; you write SQL, they run
      it over your loaded/managed data. The default "just give me a warehouse".

  QUERY ENGINE / FEDERATED (Trino/Presto, Spark SQL)  [Day 33]
      Compute with NO storage of its own — points at data sitting in S3/HDFS/
      other DBs and queries it in place. Uber's model. Decouples query from store.

  SQL-ON-HADOOP + METASTORE (Hive)  [Day 32]
      The original "SQL over files in HDFS", and — more lastingly — the Hive
      METASTORE that became the shared table catalog everything else reads.

  REAL-TIME / HTAP (ClickHouse, Druid, Pinot, SingleStore)  [Day 35]
      Sub-second analytics on fresh data — powering user-facing dashboards, not
      just the analyst's morning query. HTAP tries to serve OLTP + OLAP at once.

  LAKEHOUSE TABLE FORMATS (Iceberg, Delta, Hudi)  [Day 36]
      ACID tables ON TOP of cheap object storage — the metastore's successor,
      giving warehouse guarantees over a data lake.

-----------------------------------------------------------------------------
ETL vs ELT (the pipeline word interviewers drop)
-----------------------------------------------------------------------------
  ETL: Extract -> Transform (in a separate engine) -> Load the clean result.
  ELT: Extract -> Load raw into the warehouse -> Transform IN the warehouse (SQL).
  The industry moved ETL -> ELT because cheap columnar compute made "load it all
  raw, transform with SQL" simpler than maintaining a separate transform tier.
=============================================================================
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


def main() -> None:
    demo_two_query_shapes()
    demo_category_rollup()
    demo_engine_recommendation()
    demo_star_vs_norm()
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
