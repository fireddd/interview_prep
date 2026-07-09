"""
=============================================================================
Day 41 — The Lakehouse Architecture Round: Medallion, Formats, Governance
=============================================================================

Probed at: Databricks (the system-design round is nearly always "design an
ingestion/analytics platform on the lakehouse"), Snowflake, Uber, Netflix,
Amazon. Days 37-40 built the machinery (engine, optimizer, Photon-style
execution, Delta log); this day is the ARCHITECTURE VOCABULARY round — mostly
prose you should be able to whiteboard cold, plus one runnable medallion
pipeline over Day 40's mini-Delta.

The one thing someone who has actually run a lakehouse says that a reader
doesn't: OBJECT STORAGE IS NOT A FILESYSTEM. There is no atomic rename, LIST is
slow and rate-limited, and every request costs 10-100ms — so metadata-heavy
operations dominate and the small-files problem is fatal, not cosmetic. Every
clever thing in the stack (manifests, checkpoints, put-if-absent commits,
compaction) exists to work around that one fact. The second thing they say: the
FILE FORMAT is the easy part; GOVERNANCE and concurrent-writer coordination are
the hard parts.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION: the runnable part is a
medallion pipeline over Day 40's mini-Delta, plus small models of the
object-store commit race and small-file planning cost. The prose sections are
the architecture round itself — they carry most of the weight this day.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
THE FOUR DECOUPLED LAYERS. A lakehouse is not one product; it is four layers
that were fused in a warehouse and are now independently swappable:
  1. object STORAGE — S3 / ADLS / GCS: cheap, durable, infinitely scalable
     bytes, addressed by key. NOT a POSIX filesystem (see the pathology below).
  2. open FILE FORMAT — Parquet / ORC: columnar, compressed, self-describing
     files with footer min/max stats (Day 31).
  3. open TABLE FORMAT — Delta / Iceberg / Hudi: the ACID + METADATA layer that
     turns a directory of files into a transactional table (snapshots, commit
     log, per-file stats, schema). This is the layer that makes it a lakehouse.
  4. pluggable ENGINES — Spark, Trino, Flink, DuckDB — reading and writing that
     table format over ONE CATALOG (Hive Metastore / Glue / Unity / Polaris).

WHAT IT REPLACES. Compare the two things it fuses:
  DATA WAREHOUSE (Day 34): storage + compute + catalog FUSED, proprietary
     format. Great SQL, great governance, mature — but expensive and CLOSED
     (your ML training job can't mmap Snowflake; one vendor owns the bytes).
  DATA LAKE (Day 32): cheap OPEN storage, any engine can read — but NO ACID, NO
     schema enforcement, torn writes, schema drift: the "data swamp." Classic
     consequence: a two-tier architecture (lake for ML + warehouse for BI) with
     a fragile ETL bridge, two copies of the truth, and a reconciliation
     on-call rotation.
  LAKEHOUSE: keep the open files and cheap storage; add the transactional table
     format so the lake itself gives ACID, time travel, and schema enforcement;
     then point warehouse-grade engines at it. One copy, open format, both
     workloads. The catch to volunteer: object-store latency, small-files pain
     (OPTIMIZE, Day 40), metadata scale, and governance become YOUR problems.

PARQUET RECAP IN LAKEHOUSE TERMS (ties Day 31 -> Day 40). Row groups + column
chunks + footer min/max stats are the FILE-level skipping unit; the table
format's add-action stats are the FILE-SET level unit. Two-level pruning: the
log prunes FILES, the footer prunes ROW GROUPS inside survivors. And because
object stores charge per request and LIST is slow, the log also REPLACES
directory listing — a snapshot NAMES its files, so there is no LIST on the read
path at all.

TABLE-FORMAT LANDSCAPE — commit protocols compared (Day 36 built these). All
three are "snapshot log + optimistic commit," differing in WHERE the atomic
swap lives and what metadata shape feeds pruning:
  DELTA:   commit = atomically CREATE _delta_log/N+1.json (Day 40). Metadata =
           flat action log + Parquet checkpoints. Tightest Spark/Databricks fit.
  ICEBERG: commit = CAS the CATALOG's pointer from metadata-file vN to vN+1
           (the catalog — Hive/REST/Glue — is the arbiter, not file creation).
           Metadata = a TREE: snapshot -> manifest list -> manifests -> files;
           hidden partitioning + partition-spec EVOLUTION are the killer
           features. Most engine-neutral momentum.
  HUDI:    commit = timeline events (.commit/.deltacommit) on a TIMELINE, with
           table "types" primary: COPY-ON-WRITE vs MERGE-ON-READ, record-level
           keys + indexes for fast upserts/CDC (Day 36's demo).
Convergence note worth saying: Delta gained deletion vectors (merge-on-read),
Iceberg v3 grew them too, everyone speaks everyone's catalog — expect "which
format" to matter less than "which CATALOG/governance layer" going forward.

MEDALLION ARCHITECTURE (bronze / silver / gold) is a LAYERING CONVENTION for
staging quality, not a technology, and each layer GUARANTEES something
different:
  BRONZE: RAW ingested facts, APPEND-ONLY, schema-on-read-ish, KEEP EVERYTHING —
          the guarantee is REPLAYABILITY ("replay from bronze" saves incidents).
  SILVER: CLEANED, DEDUPED, CONFORMED entities with an enforced schema; bad
          records QUARANTINED, not dropped (you'll be asked where they go). The
          guarantee is that everything in silver is valid and unique.
  GOLD:   AGGREGATED, serving-shaped business marts, often per team, BI-facing.
          The guarantee is that it is derived and reproducible from silver.
Each hop is idempotent + incremental (Day 40's change feed) so a crashed job
re-runs safely. The demo below runs the whole thing on mini-Delta and PROVES
conservation: bronze rows == silver + quarantine (nothing silently dropped).

STREAMING + BATCH ON ONE TABLE (the "one copy of data" pitch). A streaming job
can append micro-batches to the same table a batch job reads and a BI dashboard
queries — no separate speed layer, no Lambda-architecture double-code. This
ONLY works because the table format gives ATOMIC COMMITS (a reader never sees a
half-written batch) and SNAPSHOT ISOLATION (a long query reads one consistent
version while writers append new ones). Without the table format it is a data
lake and this pitch is a lie.

GOVERNANCE / CATALOG (Unity-style). Once the lake is transactional, the
remaining chaos is ORGANIZATIONAL: who may read which table/column, where did
this number come from? A lakehouse catalog (Unity Catalog, Polaris/Glue for
Iceberg) adds a 3-level namespace (catalog.schema.table), centralized ACLs
enforced by EVERY engine (not per-engine grants), column/row-level security +
masking, LINEAGE capture, and credential vending (engines get short-lived
tokens to exactly the files backing a table — nobody holds bucket-wide keys).
Sound bite: "the table format is one source of truth for DATA; the catalog is
one source of truth for ACCESS."

THE NAMED PATHOLOGY — OBJECT STORAGE IS NOT A FILESYSTEM. S3/ADLS/GCS give you
durable bytes by key, but: there is NO ATOMIC RENAME (a rename is copy + delete
with last-write-wins, so a rename-based "commit" races and silently clobbers);
consistency was historically EVENTUAL (a just-written key might 404 for a
moment); LIST is O(number of objects) and RATE-LIMITED; and per-request latency
is 10-100ms. So metadata-heavy operations DOMINATE runtime and the small-files
problem is fatal: 100k tiny files means 100k latency-bound requests just to plan
a query. EVERY design choice in the lakehouse — Iceberg manifests, Delta
checkpoints, put-if-absent commits, OPTIMIZE compaction — exists to work around
this one fact. If you can only say one sophisticated thing in this round, say
this.

A SECOND PATHOLOGY — GOVERNANCE AND CONCURRENT-WRITER COORDINATION are the hard
parts, not the file format. Who is allowed to delete files? Who runs VACUUM,
and against what retention (Day 40's foot-gun)? And crucially: two engines
running DIFFERENT table-format versions (the `protocol` / reader-writer version)
can corrupt a table or refuse to read it — an old Spark writing a table a new
feature (deletion vectors, column mapping) has upgraded will either error out
or, worse, write in a way that violates the newer reader's assumptions. The
matrix of engine versions across a company is a real operational burden.

THE DATABRICKS DESIGN QUESTION, WALKED (assemble Days 37-40). "Design ingestion
+ analytics for ride-hailing events (1M events/min): raw events to BI
dashboards, with late/bad data handled." A senior answer in this phase's vocab:
  LANDING:  events -> object storage via streaming ingest in ~1-min micro-
            batches; each batch = an APPEND commit to bronze (Day 40 OCC —
            multiple ingest tasks race safely; blind appends never conflict).
  BRONZE->SILVER: incremental job tails bronze's CHANGE FEED (Day 40 demo 7),
            validates/dedupes, quarantines rejects (demo below), MERGEs into
            silver. Schema enforcement on silver stops drift.
  LAYOUT:   silver OPTIMIZE + Z-ORDER on (city, ts) so both dashboard filters
            prune files (Day 40 demo 5); compaction handles the small files
            the 1-min batches create.
  QUERY:    dashboards hit gold aggregates; ad-hoc SQL gets Catalyst plans
            (pushdown/pruning, Day 38) executed vectorized (Photon, Day 39);
            AQE covers the stats you don't have on fresh data.
  OPS:      time travel for incident forensics + reprocessing from bronze;
            VACUUM old versions (retention-aware); catalog ACLs per layer
            (analysts: gold only).
Every noun above is a thing you BUILT this phase — say it that way.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
Large-scale analytics where you want ONE open copy of data serving BOTH BI/SQL
AND ML/data-science, on cheap storage, with ACID and time travel: multi-team
data platforms, streaming + batch on one table, regulatory/GDPR delete
requirements, and any shop tired of maintaining a lake-plus-warehouse two-tier
architecture with two copies of the truth. If your data is big, your engines are
many, and you value open formats over vendor lock-in, this is the fit.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
This section earns its keep — be honest:
- SUB-SECOND SERVING (dashboards backing a live product, low-latency lookups):
  the log-fold + object-store latency floor is tens-to-hundreds of ms. Use
  Pinot / ClickHouse / Druid for real-time OLAP, or a KV store for lookups.
- HEAVY OLTP (many small transactional writes/updates): use Postgres/MySQL; the
  lakehouse's every-change-is-new-files model drowns in small files.
- SMALL DATA: if it fits comfortably on one box, a single Postgres or DuckDB
  beats an entire lakehouse and its operational surface, full stop.
- TEAMS WITHOUT THE PLATFORM ENGINEERING to run compaction, VACUUM, and catalog
  governance: a MANAGED WAREHOUSE (Snowflake/BigQuery) is genuinely cheaper in
  TOTAL cost of ownership than a half-operated lakehouse. Don't build a lakehouse
  to save money if you'll spend three engineers operating it.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- FILE COUNTS / SIZES PER PARTITION: the leading small-files indicator; target
  ~128MB-1GB files. Climbing file counts predict the planning-time blowup.
- COMPACTION and VACUUM job SUCCESS: if these fall behind, the small-files and
  storage-cost problems compound silently.
- COMMIT CONFLICT / RETRY RATE: rising retries mean a hot-table write storm.
- QUERY PLANNING TIME (vs execution): planning dominating is the 3am page — the
  metadata layer, not the data, is your bottleneck.
- STORAGE COST BY LAYER: bronze retention and un-VACUUMed history are the usual
  runaway line items.
- CATALOG LATENCY: the catalog is on the commit/plan path for Iceberg; a slow
  catalog slows everyone.
- TABLE-FORMAT PROTOCOL VERSIONS across engines: a version mismatch is a
  corruption/outage waiting to happen.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: Lakehouse vs warehouse — when would you STILL pick the warehouse?
   When you're a pure-BI shop with no ML, want sub-second high-concurrency SQL,
   have small-to-medium data, or lack the platform team to operate compaction /
   vacuum / catalog governance. A managed warehouse's total cost of ownership
   beats a half-operated lakehouse. One-sided "lakehouse always wins" answers
   read as junior.

Q: Isn't a lakehouse just Parquet files on S3? (COMMON MISCONCEPTION.) No —
   that's a DATA LAKE, and it's exactly the swamp the lakehouse fixes. The whole
   point is the TABLE FORMAT (Delta/Iceberg/Hudi): the transactional metadata
   layer that adds ACID, snapshot isolation, schema enforcement, and time
   travel on top of those Parquet files. Parquet-on-S3 without it has no ACID
   and no concurrency safety.

Q: Why can't two engines just write to the same directory?
   Because object storage has no atomic rename and no cross-engine lock; two
   naive writers clobber each other. Safe concurrent writes require the table
   format's commit protocol (put-if-absent on the next log/metadata file) AND a
   shared catalog as arbiter — AND both engines speaking a compatible protocol
   version. Mismatched writers corrupt the table.

Q: What actually makes it ACID on object storage?
   The table format's atomic commit primitive — put-if-absent on the next log
   file name (Delta) or a catalog pointer CAS (Iceberg) — plus snapshot
   isolation from immutable data files. No rename, no lock, no coordinator.

Q: Streaming and batch on one table — how, and what's the catch?
   Atomic commits + snapshot isolation let a streaming writer append while batch
   readers see consistent versions; no separate speed layer. The catch is the
   small files streaming creates — you must run OPTIMIZE/auto-compaction or
   planning degrades.

Q: Delta vs Iceberg vs Hudi — how do you choose?
   By ecosystem and workload, not features (they're converging). Delta for a
   Spark/Databricks-centric shop; Iceberg for engine-neutrality and heavy
   partition evolution; Hudi for record-level upsert/CDC-first pipelines.
   Increasingly the CATALOG/governance choice matters more than the format.

Q: Where do bad records go?
   To a QUARANTINE table at the silver hop — never silently dropped. Conservation
   (bronze == silver + quarantine) is provable and is a thing interviewers probe.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The runnable part models the ACCESS PATTERN under examination: a medallion
bronze -> silver (+quarantine) -> gold pipeline over Day 40's mini-Delta with a
quality gate and conservation asserts, plus (1) a model of the object-store
commit race showing why rename-based commits clobber and put-if-absent doesn't,
(2) a small-files planning-cost model, and (3) a check that each medallion layer
enforces a different guarantee. We deliberately omit real object storage,
network, catalogs, credential vending, multiple real engines, and Parquet — the
architecture VOCABULARY in the prose above is the actual deliverable of this day.
"""

from __future__ import annotations

import importlib.util
import os
import sys


def _load(module_name: str, filename: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


d40 = _load("day_40_delta_lake_internals", "day_40_delta_lake_internals.py")


# =============================================================================
# The runnable bit: a medallion pipeline over the Day 40 mini-Delta table,
# with a quality gate, a quarantine table, and conservation asserts.
# =============================================================================

BRONZE_SCHEMA = {"event_id": "int", "city": "str", "amount": "int", "raw_ok": "int"}
SILVER_SCHEMA = {"event_id": "int", "city": "str", "amount": "int"}
QUARANTINE_SCHEMA = {"event_id": "int", "city": "str", "amount": "int",
                     "reject_reason": "str"}
GOLD_SCHEMA = {"city": "str", "total_amount": "int", "rides": "int"}

KNOWN_CITIES = {"BLR", "SFO", "NYC", "LON"}


def make_raw_events(n: int, start: int = 0) -> list[dict]:
    """Deterministic raw feed with realistic dirt: ~1/7 events have a bogus
    city, ~1/11 a negative amount, and every 10th event is a DUPLICATE."""
    cities = ["BLR", "SFO", "NYC", "LON"]
    out = []
    for i in range(start, start + n):
        eid = i - (1 if i % 10 == 9 else 0)          # every 10th repeats prev id
        city = "???" if i % 7 == 3 else cities[i % 4]
        amount = -50 if i % 11 == 7 else (i * 13) % 500
        out.append({"event_id": eid, "city": city, "amount": amount, "raw_ok": 1})
    return out


def validate(event: dict) -> str | None:
    """The silver quality gate. Returns a reject reason or None if clean."""
    if event["city"] not in KNOWN_CITIES:
        return "unknown_city"
    if event["amount"] < 0:
        return "negative_amount"
    return None


def bronze_to_silver(bronze: "d40.DeltaTable", silver: "d40.DeltaTable",
                     quarantine: "d40.DeltaTable", last_version: int,
                     seen_ids: set) -> int:
    """One INCREMENTAL hop: consume bronze's change feed since last_version,
    validate + dedupe, route to silver or quarantine. Idempotent by version
    checkpoint — rerunning with the same last_version reproduces the output."""
    good: list[dict] = []
    bad: list[dict] = []
    for _version, _op, rows in bronze.changes(last_version):
        for e in rows:
            reason = validate(e)
            row = {"event_id": e["event_id"], "city": e["city"],
                   "amount": e["amount"]}
            if reason is not None:
                bad.append({**row, "reject_reason": reason})
            elif e["event_id"] in seen_ids:
                bad.append({**row, "reject_reason": "duplicate"})
            else:
                seen_ids.add(e["event_id"])
                good.append(row)
    if good:
        silver.append(good)
    if bad:
        quarantine.append(bad)
    return bronze.latest_version()


def silver_to_gold(silver: "d40.DeltaTable", gold: "d40.DeltaTable") -> None:
    """Gold = business aggregate (revenue + rides per city), rebuilt from
    silver. (Real pipelines often MERGE incrementally; rebuild keeps it obvious.)"""
    agg: dict[str, list[int]] = {}
    for r in silver.read():
        a = agg.setdefault(r["city"], [0, 0])
        a[0] += r["amount"]
        a[1] += 1
    rows = [{"city": c, "total_amount": t, "rides": n}
            for c, (t, n) in sorted(agg.items())]
    gold.append(rows)


def demo_medallion_pipeline() -> None:
    print("Demo: bronze -> silver (+quarantine) -> gold on the Day 40 mini-Delta")
    store = d40.ObjectStore()
    bronze = d40.DeltaTable.create(store, "bronze_events", BRONZE_SCHEMA)
    silver = d40.DeltaTable.create(store, "silver_rides", SILVER_SCHEMA)
    quarantine = d40.DeltaTable.create(store, "silver_quarantine", QUARANTINE_SCHEMA)
    gold = d40.DeltaTable.create(store, "gold_city_revenue", GOLD_SCHEMA)

    # --- ingest two micro-batches into BRONZE (append-only, keep everything)
    bronze.append(make_raw_events(70))
    bronze.append(make_raw_events(50, start=70))
    assert len(bronze.read()) == 120, "bronze keeps ALL raw events, dirt included"

    # --- incremental bronze -> silver with quality gate + quarantine
    seen: set = set()
    cursor = bronze_to_silver(bronze, silver, quarantine, last_version=0,
                              seen_ids=seen)
    n_silver, n_quarantine = len(silver.read()), len(quarantine.read())
    print(f"  bronze: 120 raw  ->  silver: {n_silver} clean  +  "
          f"quarantine: {n_quarantine} rejects")
    # CONSERVATION: the quality gate must never silently drop a record.
    assert n_silver + n_quarantine == 120
    reasons = sorted({r["reject_reason"] for r in quarantine.read()})
    assert reasons == ["duplicate", "negative_amount", "unknown_city"]
    assert all(validate(r) is None for r in silver.read()), "silver is clean"
    assert len({r["event_id"] for r in silver.read()}) == n_silver, "silver is deduped"
    print(f"  quarantine reasons: {reasons} (kept for triage, NOT dropped)")

    # --- late-arriving batch: the hop is incremental via the change feed
    v_before_late = silver.latest_version()
    bronze.append(make_raw_events(30, start=200))
    cursor = bronze_to_silver(bronze, silver, quarantine, last_version=cursor,
                              seen_ids=seen)
    assert len(silver.read()) + len(quarantine.read()) == 150
    print(f"  late batch of 30 consumed incrementally (bronze cursor at v{cursor})")

    # --- gold: the BI-facing aggregate, provably consistent with silver
    silver_to_gold(silver, gold)
    gold_rows = {r["city"]: r for r in gold.read()}
    check = {}
    for r in silver.read():
        check[r["city"]] = check.get(r["city"], 0) + r["amount"]
    assert {c: g["total_amount"] for c, g in gold_rows.items()} == check
    assert sum(g["rides"] for g in gold_rows.values()) == len(silver.read())
    print(f"  gold: {[(c, g['total_amount']) for c, g in sorted(gold_rows.items())]}")

    # --- and everything is still a Delta table: time travel the audit trail
    assert len(silver.read(version=v_before_late)) < len(silver.read())
    print("  time travel on silver shows the pre-late-batch state (audit for free)")
    print("  [ok] conservation, dedup, quarantine, incremental hops — all asserted")


def demo_object_store_has_no_atomic_rename() -> None:
    print("\nDemo 2: object storage has no atomic rename — why commits use put-if-absent")
    # A RENAME-BASED commit (what a filesystem-era engine assumes): write a temp
    # file, then rename it to the target commit name. On object storage a
    # "rename" is copy + put with LAST-WRITE-WINS, so two writers aiming at the
    # same commit name BOTH believe they succeeded and one silently clobbers.
    fake_fs: dict = {}

    def rename_commit(name: str, data: bytes) -> None:      # no atomicity
        fake_fs[name] = data                                # unconditional overwrite

    rename_commit("_log/1.json", b"writer-A")
    rename_commit("_log/1.json", b"writer-B")               # clobbers A, no error
    assert fake_fs["_log/1.json"] == b"writer-B", "writer A's commit was LOST"
    print("  rename-based commit: writer B silently clobbered A (lost update, no error)")

    # A PUT-IF-ABSENT commit (what Delta/Iceberg actually do): create-if-absent
    # on the next log name. Exactly one writer wins; the other is TOLD it lost.
    store = d40.ObjectStore()
    assert store.put_if_absent("_log/1.json", b"writer-A") is True
    assert store.put_if_absent("_log/1.json", b"writer-B") is False
    assert store.get("_log/1.json") == b"writer-A", "A won; B must retry at N+1"
    print("  put-if-absent commit: A wins, B is rejected and retries — no lost update")
    print("  [ok] the whole commit protocol exists because rename isn't atomic on S3")


def demo_small_files_dominate_planning_cost() -> None:
    print("\nDemo 3: small files make PLANNING (not scanning) dominate query cost")
    store = d40.ObjectStore()
    t = d40.DeltaTable.create(store, "events", {"id": "int", "v": "int"})
    for b in range(200):                          # chatty streaming: 1 file/commit
        t.append([{"id": b, "v": b * 7}])
    small_files = len(t.snapshot().files)
    per_object_ms = 15                            # object-store request latency (10-100ms)
    plan_small = small_files * per_object_ms      # planning is request-latency-bound

    rows_before = sorted(r["id"] for r in t.read())
    t.optimize()                                  # compaction -> few big files
    big_files = len(t.snapshot().files)
    plan_big = big_files * per_object_ms

    assert small_files == 200 and big_files == 1
    assert sorted(r["id"] for r in t.read()) == rows_before, "same data after compaction"
    print(f"  200 micro-batches -> {small_files} tiny files: ~{plan_small}ms just to "
          f"open/list before scanning a byte")
    print(f"  after OPTIMIZE -> {big_files} file: ~{plan_big}ms planning")
    assert plan_big < plan_small / 50
    print("  [ok] metadata/latency-bound planning is the small-files tax; compaction is the cure")


def demo_medallion_layers_have_different_guarantees() -> None:
    print("\nDemo 4: bronze / silver / gold each enforce a DIFFERENT guarantee")
    store = d40.ObjectStore()
    bronze = d40.DeltaTable.create(store, "b", BRONZE_SCHEMA)
    silver = d40.DeltaTable.create(store, "s", SILVER_SCHEMA)
    quarantine = d40.DeltaTable.create(store, "q", QUARANTINE_SCHEMA)
    gold = d40.DeltaTable.create(store, "g", GOLD_SCHEMA)

    bronze.append(make_raw_events(100))
    # BRONZE guarantee: raw + append-only + replayable — it KEEPS the dirt.
    assert len(bronze.read()) == 100
    assert any(validate(r) is not None for r in bronze.read()), \
        "bronze keeps invalid rows for replay; it does not clean"

    # SILVER guarantee: cleaned + deduped + conformed.
    seen: set = set()
    bronze_to_silver(bronze, silver, quarantine, 0, seen)
    assert all(validate(r) is None for r in silver.read()), "silver is all-valid"
    assert len({r["event_id"] for r in silver.read()}) == len(silver.read()), \
        "silver is deduped"
    assert len(silver.read()) + len(quarantine.read()) == 100, "nothing dropped"

    # GOLD guarantee: aggregated / serving-shaped, reproducible from silver.
    silver_to_gold(silver, gold)
    assert len(gold.read()) == len({r["city"] for r in silver.read()}), \
        "gold is one row per city (aggregated)"
    assert sum(g["rides"] for g in gold.read()) == len(silver.read()), \
        "gold totals reconcile with silver"
    print(f"  bronze {len(bronze.read())} raw (dirt kept) -> silver "
          f"{len(silver.read())} clean+deduped -> gold {len(gold.read())} city aggregates")
    print("  [ok] raw+replayable / valid+unique / aggregated+reproducible — three contracts")


def demo_how_real_lakehouses_differ() -> None:
    print("\nDemo 5: how real lakehouses differ from this model")
    print("  [note] How the real system differs: real storage is S3/ADLS/GCS with "
          "10-100ms per-request latency, rate-limited O(objects) LIST, and (until "
          "S3 conditional writes in late 2024) no put-if-absent — so Delta-on-S3 "
          "used a DynamoDB commit coordinator and Iceberg leans on a catalog "
          "(REST/Glue/Nessie) as the atomic arbiter. Data files are Parquet with "
          "footer stats; a real catalog (Unity/Polaris) adds engine-independent "
          "ACLs, lineage, and credential vending. Multiple real engines (Spark, "
          "Trino, Flink, DuckDB) read the same table only when their table-format "
          "PROTOCOL versions are compatible. Our medallion pipeline is single-"
          "process and synchronous; production hops are separate scheduled/"
          "streaming jobs with their own retries, backfills, and SLAs.")


def main() -> None:
    demo_medallion_pipeline()
    demo_object_store_has_no_atomic_rename()
    demo_small_files_dominate_planning_cost()
    demo_medallion_layers_have_different_guarantees()
    demo_how_real_lakehouses_differ()
    print("\nDemo passed (medallion over mini-Delta; the prose above is the round).")


if __name__ == "__main__":
    main()


# =============================================================================
# TRADE-OFF TABLE TO SAY OUT LOUD (warehouse vs lake vs lakehouse)
# =============================================================================
#   dimension        WAREHOUSE (D34)     DATA LAKE (D32)      LAKEHOUSE (D40)
#   storage format   closed/proprietary  open (Parquet)       open (Parquet+log)
#   ACID/isolation   yes                 no                   yes (OCC on log)
#   cost of storage  high                object-store cheap   object-store cheap
#   BI performance   excellent           poor (swamp risk)    near-warehouse
#                                                             (Photon/Z-order)
#   ML/unstructured  poor                excellent            excellent
#   governance       built-in            DIY                  catalog layer
#   ops burden       vendor's problem    yours                small-files, VACUUM,
#                                                             OPTIMIZE — yours
# When a warehouse still wins: pure-BI shop, no ML, sub-second concurrency at
# high user counts, no appetite for operating a lake. Say that too — one-sided
# answers read as junior.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Lakehouse = data lake (open files, cheap object storage) + transactional
#   metadata layer (Delta/Iceberg/Hudi) + warehouse-grade engines on top. It
#   exists to kill the two-tier lake+warehouse split and its two copies of truth.
# - Two-level data skipping: the table format's per-file stats prune FILES,
#   Parquet footers prune ROW GROUPS inside survivors; the log also replaces
#   slow object-store LISTing because a snapshot names its files.
# - Commit protocols: Delta = atomic CREATE of the next log file; Iceberg =
#   catalog pointer CAS over a metadata TREE (hidden partitioning, partition
#   evolution); Hudi = timeline + record-level index (upsert/CDC-first).
#   Formats are converging; the catalog/governance layer is the new moat.
# - Medallion: bronze = raw append-only replay insurance; silver = validated,
#   deduped, enforced, with QUARANTINE not silent drops; gold = business
#   aggregates. Hops are incremental (change feed) and idempotent.
# - Unity-style catalog: 3-level namespace, engine-independent ACLs, lineage,
#   credential vending — one source of truth for ACCESS, as the format is for
#   DATA.
# - For the design round: land append-only bronze (OCC makes concurrent
#   ingest safe), tail the change feed to silver, Z-order what the dashboard
#   filters, serve gold, keep time travel for forensics — and name the
#   warehouse's remaining advantages unprompted.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Armbrust, Ghodsi, Xin & Zaharia, "Lakehouse: A New Generation of Open
#   Platforms that Unify Data Warehousing and Advanced Analytics" (2021, CIDR)
#   — the manifesto: kill the two-tier lake+warehouse split, transactional
#   metadata over open files, engines on top —
#   https://www.cidrdb.org/cidr2021/papers/cidr2021_paper17.pdf
# - Databricks — "What is the medallion lakehouse architecture?" — bronze/
#   silver/gold layers, quarantine over silent drops, incremental hops —
#   https://www.databricks.com/blog/what-is-medallion-architecture
# =============================================================================
