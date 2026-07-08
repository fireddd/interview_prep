"""
=============================================================================
Day 32 — Hive & the Metastore: SQL-on-Hadoop and the Catalog Everything Shares
=============================================================================

Probed at: Uber, Airbnb, Meta, Cloudera/Hortonworks-lineage teams, and any
data-lake loop. Hive itself is legacy for QUERY EXECUTION — but the HIVE
METASTORE became the shared table catalog that Trino, Spark, and Presto all read,
so it's the piece that still matters. The interview question is usually "walk me
through what the metastore stores and how partition pruning works."

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No HDFS, no Hadoop, no Thrift.
We model the two ideas that transfer:
  1. The METASTORE as a catalog: table name -> schema + storage location + format
     + PARTITIONS (each partition = a set of key values mapping to a directory).
  2. PARTITION PRUNING: a query with a partition-key predicate reads ONLY the
     matching partition directories — the biggest lever in a lake query.
Plus SCHEMA-ON-READ and MANAGED vs EXTERNAL table semantics.

-----------------------------------------------------------------------------
WHAT HIVE ORIGINALLY WAS
-----------------------------------------------------------------------------
Hive = "SQL over files in HDFS". You write HiveQL; Hive COMPILES it to a
MapReduce (later Tez/Spark) job that scans files and produces results. It made a
Hadoop cluster queryable by analysts who knew SQL, not Java MapReduce. It is
BATCH: high latency (job startup, shuffle), high throughput. Nobody reaches for
Hive for interactive queries today — Trino/Spark SQL took that (Day 33).

-----------------------------------------------------------------------------
THE HIVE METASTORE (HMS) — the lasting contribution
-----------------------------------------------------------------------------
The metastore is a RELATIONAL database (usually MySQL/Postgres!) that stores
METADATA about the tables whose DATA lives in files on HDFS/S3:
  - database / table names
  - column SCHEMA (names + types)
  - STORAGE LOCATION (the base path, e.g. s3://lake/sales/)
  - FILE FORMAT + SerDe (Parquet/ORC/CSV; how to (de)serialize rows)
  - PARTITIONS: for a table partitioned by (dt, region), each partition is a
    directory like .../sales/dt=2026-01-01/region=US/ registered with its key
    values so the planner can find it.

Why it matters: it DECOUPLES the catalog from the engine. Trino, Spark, Presto,
and Hive can all point at the SAME metastore and see the SAME tables. "What
tables exist and where are their files" became a shared service. (Iceberg/Delta,
Day 36, are the modern successors that fold this metadata into the table itself.)

-----------------------------------------------------------------------------
PARTITIONING (the #1 performance lever) vs BUCKETING
-----------------------------------------------------------------------------
PARTITIONING splits a table into directories by a low-cardinality column (date,
region). A query filtering on that column PRUNES to only the matching dirs —
reading a day instead of a decade. Over-partitioning (a high-cardinality column
like user_id) creates millions of tiny dirs and cripples the metastore ("small
files / too many partitions" problem).

BUCKETING hashes a column into a fixed number of files WITHIN a partition; it
helps joins/sampling by co-locating equal keys, but doesn't prune like partitions.

-----------------------------------------------------------------------------
SCHEMA-ON-READ vs SCHEMA-ON-WRITE
-----------------------------------------------------------------------------
An RDBMS is SCHEMA-ON-WRITE: data must match the schema to be inserted. Hive/lake
is SCHEMA-ON-READ: the files are just bytes; the schema in the metastore is
APPLIED WHEN YOU READ. Cheap to ingest anything, but a schema/data mismatch is a
READ-time surprise, not a write-time rejection.

MANAGED vs EXTERNAL table: DROP a MANAGED table and Hive deletes the data files
too; DROP an EXTERNAL table and only the metadata is removed (files survive).
EXTERNAL is the norm on a shared lake so one team's DROP can't nuke another's data.
=============================================================================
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


def main() -> None:
    demo_metastore_catalog()
    demo_partition_pruning()
    demo_schema_on_read()
    demo_managed_vs_external()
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
# =============================================================================
