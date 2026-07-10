"""
=============================================================================
Day 32 — Hive & the Metastore: the catalog, partition pruning, and why table
formats exist
=============================================================================

Probed at: Uber, Airbnb, Meta, Netflix, Cloudera/Hortonworks-lineage teams, and
any data-lake loop. Hive itself is legacy for QUERY EXECUTION — but the HIVE
METASTORE (HMS) became the shared table catalog that Trino, Spark, and Presto all
read, so it's the piece that still matters. The interview question is usually
"walk me through what the metastore stores and how partition pruning works," and
its follow-up, "so why did everyone move off Hive tables to Iceberg/Delta?"

The one thing someone who has operated a big Hive table says that a reader
doesn't: the metastore is a CATALOG, not a data store, and its failure mode is
METADATA, not bytes. A table with hundreds of thousands of partitions makes query
PLANNING slow — not query execution — because the engine must ask HMS for the
partition list and then LIST the matching directories on S3. `MSCK REPAIR TABLE`
on such a table is an outage. That single pain, plus the fact that a Hive table
is just "whatever files happen to be in the directory" (so it has no atomicity
and no snapshot isolation), is the whole reason Iceberg and Delta (Day 36/40)
exist: they keep the file list in a manifest inside the table, so planning is a
metadata read instead of a directory crawl.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is no HDFS, no Hadoop, no
Thrift, and no S3. We model the state that HMS holds and the planning behaviour
it drives — the catalog, partition pruning, the partition-listing bottleneck, and
the non-atomicity of directory-based tables — which is the part being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Hive originally was "SQL over files in HDFS." You write HiveQL; Hive COMPILES it
to a MapReduce (later Tez/Spark) job that scans files and produces results. It
made a Hadoop cluster queryable by analysts who knew SQL, not Java MapReduce. It
is BATCH: high latency (job startup, shuffle), high throughput. Nobody reaches
for Hive-the-engine for interactive queries today — Trino/Spark SQL took that
(Day 33). The lasting artifact is the catalog.

The four decoupled choices. The whole point of the lakehouse is that these are
FOUR INDEPENDENT decisions, and you can change any one without the others:
  - STORAGE:  where the bytes live — S3 / GCS / HDFS.
  - FORMAT:   how a file is laid out — Parquet / ORC / Avro / CSV.
  - CATALOG:  what tables exist and where their files are — the Hive Metastore.
  - ENGINE:   who runs the SQL — Hive / Spark / Trino / Presto.
Hive bundled all four; the metastore is the piece that survived because it let
every engine share one answer to "what tables exist and where are their files."

The metastore is a RELATIONAL DATABASE — usually a MySQL or Postgres instance —
that stores METADATA about tables whose DATA lives in files elsewhere:
  - database / table names
  - column SCHEMA (names + types)
  - STORAGE LOCATION (the base path, e.g. s3://lake/sales/)
  - FILE FORMAT + SerDe (Parquet/ORC/CSV; how to (de)serialize rows)
  - PARTITIONS: for a table partitioned by (dt, region), each partition is one
    row in the HMS `PARTITIONS` table pointing at a directory like
    .../sales/dt=2026-01-02/region=us/ registered with its key values.

The READ PATH (a SELECT), step by step:
  1. The engine asks HMS for the table: schema, location, format, partition keys.
  2. If the query has a predicate on a partition column, the engine asks HMS for
     only the matching partitions (partition pruning at the catalog). Without
     that predicate, it must enumerate ALL partitions.
  3. For each surviving partition directory, the engine issues an S3 `LIST` to
     discover the actual data files (listing is O(objects) and rate-limited).
  4. It opens each file and, using the format's footer statistics (Day 31),
     skips row-groups whose min/max cannot match — a second layer of pruning
     BELOW directory pruning.
  5. It reads and decodes rows using the schema (schema-on-read).
Steps 1-3 are PLANNING; only step 5 is execution. On a healthy table planning is
milliseconds. On a table with hundreds of thousands of partitions, steps 2-3
dominate and the query is slow before a single row is read.

The WRITE PATH is the source of the atomicity problem. A Hive table is "whatever
files are in the directory." An INSERT writes one or more files into the
partition directory; there is no commit record and no manifest. A reader that
lists the directory while the writer is mid-flight sees a PARTIAL set of files —
half-written data. There is no snapshot isolation, no atomic swap, no safe
concurrent write.

PARTITIONING vs BUCKETING. Partitioning splits a table into directories by a
low-cardinality column (date, region): the query planner reads a day instead of a
decade. Over-partitioning on a high-cardinality column (user_id) creates millions
of tiny directories and is exactly what triggers the metadata bottleneck below.
Bucketing hashes a column into a fixed number of files WITHIN a partition; it
helps joins/sampling by co-locating equal keys, but does not prune like
partitions.

SCHEMA-ON-READ. An RDBMS is schema-on-write: data must match the schema to be
inserted. A Hive/lake table is schema-on-read: the files are just bytes, and the
schema in the catalog is APPLIED WHEN YOU READ. Cheap to ingest anything, but a
schema/data mismatch is a READ-time surprise (nulls or an error), not a
write-time rejection. The catalog claims a schema the files may not honour.

    engine ---getTable---> [ HMS = MySQL/Postgres ] ---schema/location/format
       |
       +---getPartitionsByFilter(dt='2024-01-02')---> [rows in PARTITIONS table]
       |
       +---LIST s3://.../dt=2024-01-02/---> [file1.parquet, file2.parquet]
       |
       +---open + footer-skip + decode---> rows

THE NAMED PATHOLOGY — the partition-listing / metadata bottleneck. This is the
single biggest reason Iceberg/Delta exist. As a table grows to hundreds of
thousands of partitions, `SHOW PARTITIONS` and query planning slow to a crawl:
the engine queries HMS (which may itself scan a large `PARTITIONS` table) and then
issues an S3 `LIST` per directory. S3 listing is eventually consistent,
rate-limited, and O(objects). `MSCK REPAIR TABLE`, which reconciles the catalog
against the actual directory tree, walks the ENTIRE prefix and can take hours —
running it on a big table is a self-inflicted outage. Iceberg/Delta fix this by
keeping the file list in a manifest in the table itself, so planning is a single
metadata read, not a directory listing.

Second pathology — no atomicity. Because the table is "the files in the
directory," a reader can observe a half-written partition, and two concurrent
writers can corrupt each other. There is no snapshot isolation, no time travel,
and no safe concurrent write. Again: precisely why table formats (Day 36/40)
exist.

MANAGED vs EXTERNAL table. DROP a MANAGED table and Hive deletes the data files
too; DROP an EXTERNAL table and only the catalog entry is removed (files survive).
EXTERNAL is the norm on a shared lake so one team's DROP can't nuke another team's
data. The HMS is also a single point of failure and contention: every engine on
the lake calls it, so a slow HMS or an exhausted HMS connection pool stalls
everyone at once.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- As the SHARED CATALOG for a data lake many engines read: Trino, Spark, Presto,
  and Hive all point at one HMS (or AWS Glue, the managed HMS) and see the same
  tables. This is the metastore's enduring job.
- For partition-pruned analytical scans over columnar files (Parquet/ORC) where
  the partition layout matches the common filter (usually date).
- When your partition count per table stays modest — thousands, not hundreds of
  thousands — so planning stays a metadata read, not a directory crawl.
- Hive-the-engine for heavy, latency-tolerant BATCH ETL on an existing Hadoop
  cluster where you already run it and don't need interactivity.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As the COORDINATION LAYER for concurrent writers. A Hive table has no atomic
  commit, so two writers to the same partition race. Use a table format with
  optimistic concurrency — Iceberg or Delta (Day 36/40).
- When you need ACID, snapshot isolation, or TIME TRAVEL. Hive gives you none.
  Reach for Iceberg/Delta, whose manifests provide atomic snapshots.
- For tables that would need VERY HIGH partition counts (a high-cardinality
  partition key). You will hit the metadata bottleneck; either coarsen the
  partition key (day, not second) or move to a table format that tracks files in
  a manifest instead of directories.
- For interactive, low-latency SQL. That is Trino/Spark SQL (Day 33), not
  Hive-the-engine's MapReduce/Tez batch model.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- HMS QUERY LATENCY and CONNECTION COUNT — every engine calls HMS; a slow HMS or
  an exhausted connection pool stalls all of them. This is the 3am page ("the
  metastore is slow / out of connections" freezes the whole lake).
- PARTITION COUNT PER TABLE — the LEADING indicator. It climbs quietly for weeks
  before planning falls over; alert on it before users notice slow queries.
- QUERY PLANNING TIME vs EXECUTION TIME — planning dominating execution is the
  signature of the metadata problem. A query that reads little but plans for
  seconds is telling you the partition list, not the data, is the cost.
- S3 `LIST` REQUEST RATE and THROTTLING (503 SlowDown) — listing is O(objects)
  and rate-limited; throttled LISTs turn into retries and slow planning.
- Whether anyone is running `MSCK REPAIR TABLE` on a large table — treat it as a
  potential outage, not a routine command.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "What does the Hive Metastore actually store?"
A: Metadata, not data: database/table names, column schema, the storage location,
   the file format/SerDe, and one row per partition pointing at a directory. The
   bytes live in S3/HDFS; HMS is a MySQL/Postgres catalog that says where and how
   to read them.

Q: "MISCONCEPTION — 'Hive is a query engine.'"
A: Two different things share the name. The Hive METASTORE is a catalog and is
   very much alive (Trino/Spark/Glue all use it). Hive the EXECUTION ENGINE
   (HiveQL compiled to MapReduce/Tez) is largely superseded by Trino and Spark
   SQL for interactive work. When people say "we still use Hive," they almost
   always mean the metastore.

Q: "How does partition pruning work, and when does it NOT happen?"
A: A predicate on a partition column lets the engine ask HMS for only the matching
   partitions and LIST only those directories — reading a day instead of a decade.
   It does NOT happen if you filter on a non-partition column (full scan of every
   partition) or if the predicate can't be evaluated against the partition values
   (e.g. a function on the partition column that defeats pushdown).

Q: "Why did everyone move off Hive tables to Iceberg/Delta?"
A: Two reasons. First, the partition-listing bottleneck: at hundreds of thousands
   of partitions, planning is dominated by querying HMS and LISTing S3, and
   `MSCK REPAIR` is an outage. Iceberg/Delta keep the file list in a manifest, so
   planning is one metadata read. Second, atomicity: a Hive table is "the files
   in the directory," so there is no snapshot isolation, no safe concurrent write,
   and no time travel. Table formats add an atomic commit on top of the same
   files.

Q: "A query reads only a little data but is slow. What do you check?"
A: The ratio of planning time to execution time. If planning dominates, it's a
   metadata problem — too many partitions, HMS latency, or S3 LIST throttling —
   not a data-volume problem, and adding compute won't help.

Q: "When would you NOT reach for a Hive table?"
A: When you need concurrent writers, ACID/time-travel, or a very high partition
   count. All three point at Iceberg or Delta instead.

Q: "What's the operational risk of the metastore itself?"
A: It's a shared single point of contention. Every engine calls it; a slow HMS or
   an exhausted connection pool stalls the entire lake at once, which is why HMS
   latency and connection count are first-class metrics.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models the metastore as an in-memory catalog (table -> schema, location,
format, partitions), partition pruning from an equality predicate, schema-on-read
typing, and MANAGED vs EXTERNAL drop semantics. It then models the two pathologies
directly: a cost model that separates PLANNING cost (partition-metadata fetch +
directory LISTs, which grows with partition count) from EXECUTION cost (rows
scanned after pruning), and a directory-listing write that a reader can observe
mid-flight. It deliberately omits real Thrift/RPC, HDFS/S3, MapReduce/Tez
execution, footer-level predicate pushdown, bucketing, and statistics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product


# =============================================================================
# The metastore: tables, their schema/location, and registered partitions.
# =============================================================================

@dataclass
class TableMeta:
    name: str
    columns: dict            # column name -> type (the schema)
    partition_keys: list     # e.g. ["dt", "region"]
    location: str            # base path of the data files
    fmt: str = "parquet"
    managed: bool = True     # managed -> DROP deletes data; external -> keeps it
    # partition key-values -> "directory path" (simulated); also holds row files.
    partitions: dict = field(default_factory=dict)


class MetaStore:
    """A tiny Hive-metastore-like catalog. Maps table -> metadata + partitions.
    In reality this is a MySQL/Postgres serving Thrift; here it's a dict."""

    def __init__(self):
        self._tables: dict[str, TableMeta] = {}

    def create_table(self, name: str, columns: dict, partition_keys: list,
                     location: str, managed: bool = True) -> None:
        self._tables[name] = TableMeta(name, columns, partition_keys,
                                       location, managed=managed)

    def add_partition(self, table: str, values: dict, rows: list[dict]) -> str:
        """Register one partition (a set of partition-key values) and attach its
        data 'files'. Returns the directory PATH the values map to."""
        t = self._tables[table]
        assert set(values) == set(t.partition_keys), "must bind all partition keys"
        # Hive's directory convention: base/key1=val1/key2=val2/
        subdir = "/".join(f"{k}={values[k]}" for k in t.partition_keys)
        path = f"{t.location.rstrip('/')}/{subdir}"
        key = tuple(values[k] for k in t.partition_keys)
        t.partitions[key] = {"path": path, "rows": rows}
        return path

    def get_table(self, name: str) -> TableMeta:
        return self._tables[name]

    def drop_table(self, name: str) -> list[str]:
        """MANAGED drop deletes data dirs (returned as 'deleted paths'); EXTERNAL
        drop returns [] — only the catalog entry goes away, files survive."""
        t = self._tables.pop(name)
        if t.managed:
            return [p["path"] for p in t.partitions.values()]   # data removed too
        return []                                               # data preserved


# =============================================================================
# The planner: PARTITION PRUNING from a predicate on the partition keys.
# =============================================================================

def prune_partitions(t: TableMeta, filters: dict) -> list[tuple]:
    """Return the partition KEYS whose values satisfy the (equality) filters on
    partition columns. Non-partition filters are ignored here (they'd be applied
    while scanning the surviving files). This is the metastore's superpower:
    turn a WHERE into a small set of directories to read."""
    part_filters = {k: v for k, v in filters.items() if k in t.partition_keys}
    survivors = []
    for key in t.partitions:
        kv = dict(zip(t.partition_keys, key))
        if all(kv[k] == v for k, v in part_filters.items()):
            survivors.append(key)
    return survivors


def plan_scan(store: MetaStore, table: str, filters: dict) -> dict:
    """Produce a scan plan: which partition directories are read vs pruned, and
    how many data rows that implies touching."""
    t = store.get_table(table)
    survivors = prune_partitions(t, filters)
    read_paths = [t.partitions[k]["path"] for k in survivors]
    rows_scanned = sum(len(t.partitions[k]["rows"]) for k in survivors)
    total_parts = len(t.partitions)
    return {
        "partitions_read": len(survivors),
        "partitions_pruned": total_parts - len(survivors),
        "read_paths": read_paths,
        "rows_scanned": rows_scanned,
    }


# =============================================================================
# The metadata bottleneck: PLANNING cost (metadata) vs EXECUTION cost (rows).
# =============================================================================

def plan_cost(store: MetaStore, table: str, filters: dict) -> dict:
    """Split a scan's cost into PLANNING (metadata) and EXECUTION (data).

    Planning models what the engine does before reading a byte: it fetches the
    candidate partition rows from HMS, then issues an S3 LIST per surviving
    directory to discover files. We charge one 'op' per candidate partition
    fetched from HMS plus one LIST per surviving directory.

    Crucially, when the predicate does NOT prune (no partition-key filter, or a
    filter on a non-partition column), HMS must return EVERY partition, so
    planning cost is O(total partitions) — the metadata bottleneck. When the
    predicate prunes to one partition, EXECUTION (rows scanned) is tiny and
    constant no matter how big the table's partition list is.
    """
    t = store.get_table(table)
    survivors = prune_partitions(t, filters)
    prunes = any(k in t.partition_keys for k in filters)
    # HMS partition fetch: pruned filter -> only survivors; otherwise all of them.
    hms_partition_fetches = len(survivors) if prunes else len(t.partitions)
    s3_list_calls = len(survivors)           # one LIST per surviving directory
    planning_ops = hms_partition_fetches + s3_list_calls
    execution_rows = sum(len(t.partitions[k]["rows"]) for k in survivors)
    return {
        "planning_ops": planning_ops,
        "hms_partition_fetches": hms_partition_fetches,
        "s3_list_calls": s3_list_calls,
        "execution_rows": execution_rows,
        "prunes": prunes,
    }


def msck_repair_cost(store: MetaStore, table: str) -> int:
    """Model MSCK REPAIR TABLE: it walks the ENTIRE prefix to reconcile the
    catalog against the directory tree, so its cost is O(total partitions) — one
    directory LIST per partition, regardless of any query predicate. On a table
    with hundreds of thousands of partitions this is the 'MSCK is an outage'
    story: a single command that touches every directory."""
    return len(store.get_table(table).partitions)


def build_partitioned_store(name: str, n_days: int,
                            rows_per_partition: int = 100) -> MetaStore:
    """Build an EXTERNAL table partitioned by a single 'dt' key with n_days
    partitions. Used to show planning cost growing with partition count while a
    day-pruned query's execution cost stays flat."""
    store = MetaStore()
    store.create_table(
        name,
        columns={"id": "int", "amount": "float"},
        partition_keys=["dt"],
        location=f"s3://lake/{name}",
        managed=False,
    )
    for day in range(n_days):
        rows = [{"id": i, "amount": float(i % 20)}
                for i in range(rows_per_partition)]
        store.add_partition(name, {"dt": f"day-{day:05d}"}, rows)
    return store


# =============================================================================
# Schema-on-read: apply the metastore schema to raw file "rows".
# =============================================================================

def apply_schema_on_read(t: TableMeta, raw_row: list) -> dict:
    """The files are positional bytes; the metastore schema names+types the
    columns AT READ TIME. A mismatch is discovered HERE, not at write time."""
    names = list(t.columns)
    if len(raw_row) != len(names):
        raise ValueError(f"schema-on-read mismatch: {len(raw_row)} values "
                         f"vs {len(names)} columns — a READ-time surprise")
    typed = {}
    for name, val in zip(names, raw_row):
        typ = t.columns[name]
        typed[name] = {"int": int, "float": float, "str": str}[typ](val)
    return typed


# --- helpers to build a populated store for the demos -----------------------

def build_sales_store() -> MetaStore:
    store = MetaStore()
    store.create_table(
        "sales",
        columns={"sale_id": "int", "amount": "float"},
        partition_keys=["dt", "region"],
        location="s3://lake/sales",
        managed=False,                       # EXTERNAL: shared-lake norm
    )
    dts = ["2026-01-01", "2026-01-02", "2026-01-03"]
    regions = ["US", "EU"]
    sid = 0
    for dt, region in product(dts, regions):
        rows = []
        for _ in range(100):                 # 100 rows per partition
            rows.append({"sale_id": sid, "amount": float(sid % 50)})
            sid += 1
        store.add_partition("sales", {"dt": dt, "region": region}, rows)
    return store


# --- Demos ------------------------------------------------------------------

def demo_metastore_catalog() -> None:
    print("Demo 1: the metastore is a catalog — schema + location + partitions")
    store = build_sales_store()
    t = store.get_table("sales")
    print(f"  table 'sales' schema={t.columns}")
    print(f"  partition keys={t.partition_keys}  base location={t.location}")
    print(f"  registered partitions: {len(t.partitions)} (3 dates x 2 regions)")
    # A sample partition path follows Hive's key=value directory convention.
    sample = t.partitions[("2026-01-01", "US")]["path"]
    assert sample == "s3://lake/sales/dt=2026-01-01/region=US"
    print(f"  e.g. {sample}")
    assert len(t.partitions) == 6
    print("  [ok] metadata (not data) lives in the metastore; engines share it")


def demo_partition_pruning() -> None:
    print("\nDemo 2: partition pruning — read only the directories you need")
    store = build_sales_store()
    # Filter on both partition keys -> exactly one partition.
    plan1 = plan_scan(store, "sales", {"dt": "2026-01-02", "region": "EU"})
    print(f"  WHERE dt='2026-01-02' AND region='EU': "
          f"read {plan1['partitions_read']} / pruned {plan1['partitions_pruned']}, "
          f"rows scanned={plan1['rows_scanned']}")
    assert plan1["partitions_read"] == 1 and plan1["rows_scanned"] == 100

    # Filter on one partition key -> all regions for that date.
    plan2 = plan_scan(store, "sales", {"dt": "2026-01-02"})
    print(f"  WHERE dt='2026-01-02': read {plan2['partitions_read']}, "
          f"rows scanned={plan2['rows_scanned']}")
    assert plan2["partitions_read"] == 2 and plan2["rows_scanned"] == 200

    # No partition filter -> FULL SCAN (the anti-pattern you get paged for).
    plan3 = plan_scan(store, "sales", {"amount": 10})   # non-partition filter
    print(f"  WHERE amount=10 (non-partition col): read ALL "
          f"{plan3['partitions_read']} partitions, rows scanned={plan3['rows_scanned']}")
    assert plan3["partitions_read"] == 6 and plan3["rows_scanned"] == 600
    print("  [ok] filter the PARTITION column to prune; filtering other cols scans all")


def demo_schema_on_read() -> None:
    print("\nDemo 3: schema-on-read — schema applied at read, mismatch found late")
    store = build_sales_store()
    t = store.get_table("sales")
    good = apply_schema_on_read(t, ["42", "19.5"])       # strings from a file
    assert good == {"sale_id": 42, "amount": 19.5}
    print(f"  raw ['42','19.5'] + schema -> typed {good}")
    try:
        apply_schema_on_read(t, ["42"])                  # wrong arity
        raise AssertionError("should have raised")
    except ValueError as e:
        print(f"  raw ['42'] (wrong shape) -> {e}")
    print("  [ok] schema-on-write rejects at INSERT; schema-on-read surprises at SELECT")


def demo_managed_vs_external() -> None:
    print("\nDemo 4: DROP — managed deletes data, external keeps it")
    store = build_sales_store()                          # 'sales' is EXTERNAL
    deleted = store.drop_table("sales")
    assert deleted == []                                 # files survive
    print(f"  DROP external 'sales' -> deleted data paths: {deleted} (files preserved)")

    store2 = MetaStore()
    store2.create_table("tmp", {"x": "int"}, ["dt"], "s3://lake/tmp", managed=True)
    store2.add_partition("tmp", {"dt": "2026-01-01"}, [{"x": 1}])
    deleted2 = store2.drop_table("tmp")
    assert deleted2 == ["s3://lake/tmp/dt=2026-01-01"]   # data removed too
    print(f"  DROP managed 'tmp' -> deleted data paths: {deleted2}")
    print("  [ok] shared lakes use EXTERNAL so a DROP can't nuke another team's data")


def demo_partition_pruning_skips_directories() -> None:
    print("\nDemo 5: pruning skips whole DIRECTORIES — fewer S3 LISTs, not just rows")
    store = build_sales_store()                          # 6 partitions
    # A predicate on a partition key lists ONLY the surviving directories.
    pruned = plan_cost(store, "sales", {"dt": "2026-01-02", "region": "US"})
    # A predicate on a NON-partition column cannot prune -> LIST every directory.
    full = plan_cost(store, "sales", {"amount": 10})
    print(f"  WHERE dt=.. AND region=..: {pruned['s3_list_calls']} S3 LIST(s), "
          f"{pruned['execution_rows']} rows")
    print(f"  WHERE amount=10 (non-partition): {full['s3_list_calls']} S3 LIST(s), "
          f"{full['execution_rows']} rows")
    assert pruned["s3_list_calls"] == 1 and full["s3_list_calls"] == 6
    assert pruned["prunes"] and not full["prunes"]
    print("  [ok] pruning removes DIRECTORY LISTs, the O(objects) planning cost")


def demo_partition_explosion_slows_planning() -> None:
    print("\nDemo 6: partition explosion — PLANNING grows, EXECUTION stays flat")
    small = build_partitioned_store("small", n_days=10)      # 10 partitions
    huge = build_partitioned_store("huge", n_days=100_000)   # 100k partitions
    # Same shape of query on both: no partition predicate (a dashboard doing a
    # scan/aggregate), so HMS must return EVERY partition -> planning is O(parts).
    p_small = plan_cost(small, "small", {"amount": 10})
    p_huge = plan_cost(huge, "huge", {"amount": 10})
    print(f"  10 partitions:      planning_ops={p_small['planning_ops']:>7}, "
          f"execution_rows={p_small['execution_rows']}")
    print(f"  100,000 partitions: planning_ops={p_huge['planning_ops']:>7}, "
          f"execution_rows={p_huge['execution_rows']}")
    # Planning cost tracks partition count; per-partition execution does not.
    assert p_huge["planning_ops"] > p_small["planning_ops"] * 1000
    # Now a day-pruned query: EXECUTION is identical on both tables, but the huge
    # table's SHOW PARTITIONS / MSCK still walks all 100k directories.
    d_small = plan_cost(small, "small", {"dt": "day-00005"})
    d_huge = plan_cost(huge, "huge", {"dt": "day-00005"})
    assert d_small["execution_rows"] == d_huge["execution_rows"] == 100
    assert msck_repair_cost(huge, "huge") == 100_000
    print(f"  day-pruned query: execution_rows equal ({d_huge['execution_rows']}) "
          f"on both; MSCK REPAIR on huge = {msck_repair_cost(huge, 'huge'):,} LISTs")
    print("  [ok] the metadata bottleneck: planning is O(partitions); MSCK is an outage")


def demo_directory_listing_has_no_atomicity() -> None:
    print("\nDemo 7: no atomicity — a reader observes a half-written partition")
    # A Hive table is 'whatever files are in the directory'. Model a partition
    # directory as a list of files; a writer appends files one at a time, and a
    # reader that LISTs mid-write sees only the files written so far.
    directory: list[str] = []                            # the partition dir
    def writer_append(files: list[str]) -> None:
        directory.extend(files)                          # no atomic swap/commit
    def reader_list() -> list[str]:
        return list(directory)                           # sees current state

    writer_append(["part-000.parquet"])                  # first file lands
    reader_saw = reader_list()                            # reader LISTs NOW
    writer_append(["part-001.parquet", "part-002.parquet"])  # rest lands later
    final = reader_list()

    assert reader_saw == ["part-000.parquet"]             # partial read!
    assert len(reader_saw) < len(final)
    print(f"  reader mid-write saw {len(reader_saw)} file(s); final has {len(final)}")
    print("  [ok] directory-as-table => no snapshot isolation; the reason table")
    print("       formats (Iceberg/Delta, Day 36/40) add an atomic manifest commit")


def demo_how_real_hive_differs() -> None:
    """One honest print about the gap between this model and the real system."""
    print(
        "\n[note] How the real system differs: the real HMS is a MySQL/Postgres "
        "schema (TBLS, PARTITIONS, SDS, ...) served over a Thrift RPC that every "
        "engine on the lake calls, so its connection pool and query latency are a "
        "shared single point of contention. Partition pruning uses "
        "getPartitionsByFilter and, below the directory level, footer/row-group "
        "min-max skipping (Day 31). S3 LIST is eventually consistent and "
        "rate-limited (503 SlowDown), so real planning cost is worse than our flat "
        "op count. AWS Glue is the managed HMS. Iceberg/Delta/Hudi (Day 36/40) "
        "replace directory listing with a manifest in the table, turning planning "
        "into one metadata read and adding the atomic commit Hive tables lack."
    )


def main() -> None:
    demo_metastore_catalog()
    demo_partition_pruning()
    demo_schema_on_read()
    demo_managed_vs_external()
    demo_partition_pruning_skips_directories()
    demo_partition_explosion_slows_planning()
    demo_directory_listing_has_no_atomicity()
    demo_how_real_hive_differs()
    print("\nAll demos passed (in-process metastore — not a real Hive/HMS).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - The real HMS is a MySQL/Postgres schema (TBLS, PARTITIONS, SDS, ...) served
#   over a Thrift API; clients (Hive, Spark, Trino, Presto) call it to resolve
#   tables. Partition listing at scale (millions of partitions) is a real
#   bottleneck — the "metastore is slow" pain that pushed people to Iceberg (Day 36).
# - Hive execution compiles HiveQL to MapReduce/Tez/Spark DAGs; we don't execute
#   anything, we just plan the scan. Interactive querying moved to Trino/Spark SQL.
# - Partition pruning in a real engine also does PREDICATE pushdown into the file
#   footers (Day 31) AFTER pruning directories — two layers of skipping.
# - Bucketing, dynamic partition inserts, statistics (ANALYZE TABLE), and the
#   small-files problem are real operational concerns we only name.
# - Iceberg/Delta/Hudi (Day 36) replace directory-listing partitioning with
#   metadata files that track data files + stats + snapshots, fixing the
#   partition-explosion and atomicity gaps of the Hive-style layout.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Hive = SQL-on-Hadoop (HiveQL -> MapReduce/Tez). It's BATCH and legacy for
#   query execution; Trino/Spark SQL replaced it for interactive analytics.
# - The lasting piece is the HIVE METASTORE: a relational catalog of table schema,
#   storage location, file format, and PARTITIONS. It DECOUPLES the catalog from
#   the engine, so Trino/Spark/Presto all share one view of "what tables exist."
# - PARTITIONING by a low-cardinality column (date, region) lays data out in
#   key=value directories; a query filtering that column PRUNES to only the
#   matching dirs — the biggest lever in a lake query. Over-partitioning on a
#   high-cardinality column explodes the metastore.
# - SCHEMA-ON-READ: files are bytes, schema is applied at read time — cheap ingest,
#   but mismatches surface at SELECT, not INSERT (unlike RDBMS schema-on-write).
# - MANAGED vs EXTERNAL: dropping a managed table deletes the data files; dropping
#   an external table keeps them. Shared lakes default to EXTERNAL for safety.
# - Iceberg/Delta/Hudi are the metastore's successors (Day 36): table-level
#   metadata that fixes partition explosion, gives ACID snapshots, and drops the
#   fragile directory-listing model.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Thusoo et al. — "Hive: A Warehousing Solution Over a Map-Reduce
#   Framework" (VLDB 2009) — the original design: HiveQL compilation, the
#   metastore catalog, and directory-based partitioning —
#   https://www.vldb.org/pvldb/vol2/vldb09-938.pdf
# - Trino docs — "Hive connector" — how a modern engine reads the Hive
#   Metastore (HMS/Glue) and does partition pruning + dynamic filtering —
#   https://trino.io/docs/current/connector/hive.html
# - Apache Hive wiki — "AdminManual Metastore Administration" — the physical
#   MySQL/Postgres schema (TBLS, PARTITIONS, SDS) and the Thrift service that
#   is the shared point of contention —
#   https://cwiki.apache.org/confluence/display/Hive/AdminManual+Metastore+Administration
# - Ryan Blue (Netflix) — "Iceberg: a fast table format for S3" — the talk that
#   names the partition-listing bottleneck and non-atomicity as the reasons to
#   replace Hive tables with a manifest-based format —
#   https://www.youtube.com/watch?v=nWwQMlrjhy0
# =============================================================================
