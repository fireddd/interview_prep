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

-----------------------------------------------------------------------------
1. WAREHOUSE vs DATA LAKE vs LAKEHOUSE (the one-paragraph history)
-----------------------------------------------------------------------------
WAREHOUSE (Day 34): closed columnar storage + coupled engine. ACID, fast BI,
    great governance — but proprietary format, expensive, and bad at
    unstructured data / ML (your training job can't mmap Snowflake).
DATA LAKE (Day 32): open files (Parquet) on cheap object storage; any engine
    can read them. Cheap, ML-friendly — but no ACID, no isolation, torn
    writes, schema drift: the "data swamp." Classic consequence: a two-tier
    architecture (lake for ML + warehouse for BI) with a fragile ETL bridge,
    two copies of the truth, and a reconciliation on-call rotation.
LAKEHOUSE: keep the open files and cheap storage; add a TRANSACTIONAL METADATA
    LAYER (Delta/Iceberg/Hudi, Days 36+40) so the lake itself gives ACID,
    time travel, schema enforcement — then point warehouse-grade engines
    (Photon, Trino, ...) at it. One copy, open format, both workloads.
    The catch to volunteer: object-store latency, eventual small-files pain
    (OPTIMIZE, Day 40), and metadata scale become YOUR problems.

-----------------------------------------------------------------------------
2. PARQUET RECAP IN LAKEHOUSE TERMS (ties Day 31 -> Day 40)
-----------------------------------------------------------------------------
Row groups + column chunks + footer min/max stats (Day 31) are the FILE-level
skipping unit; the table format's add-action stats (Day 40) are the FILE-SET
level unit. Two-level pruning: the log prunes FILES, the footer prunes ROW
GROUPS inside survivors. And because object stores charge per request and
LIST is slow (Day 36's Hive listing problem), the log also replaces directory
listing: a snapshot NAMES its files — no LIST on the read path at all.

-----------------------------------------------------------------------------
3. TABLE-FORMAT LANDSCAPE — commit protocols compared (Day 36 built these)
-----------------------------------------------------------------------------
All three = "snapshot log + optimistic commit," differing in WHERE the atomic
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

-----------------------------------------------------------------------------
4. MEDALLION ARCHITECTURE (bronze / silver / gold)
-----------------------------------------------------------------------------
A CONVENTION for staging quality, not a technology:
  BRONZE: raw ingested facts, append-only, schema-on-read-ish, KEEP EVERYTHING
          (reprocessing insurance; "replay from bronze" saves incidents).
  SILVER: validated, deduplicated, conformed entities; enforced schema;
          bad records QUARANTINED (not dropped — you'll be asked where they go).
  GOLD:   business aggregates/serving marts, often per team, BI-facing.
Each hop is idempotent + incremental (Day 40's change feed) so a crashed job
re-runs safely. The demo below runs the whole thing on mini-Delta and PROVES
conservation: bronze rows == silver + quarantine (nothing silently dropped).

-----------------------------------------------------------------------------
5. GOVERNANCE / CATALOG (Unity-style, prose level)
-----------------------------------------------------------------------------
Once the lake is transactional, the remaining chaos is ORGANIZATIONAL: who may
read which table/column, where did this number come from? A lakehouse catalog
(Unity Catalog, Polaris/Glue for Iceberg) adds: a 3-level namespace
(catalog.schema.table), centralized ACLs enforced by every engine (not per-
engine grants), column/row-level security + masking, LINEAGE capture, and
credential vending (engines get short-lived tokens to exactly the files
backing a table — nobody holds bucket-wide keys). Interview sound bite: "the
table format gives one source of truth for DATA; the catalog gives one source
of truth for ACCESS."

-----------------------------------------------------------------------------
6. THE DATABRICKS DESIGN QUESTION, WALKED (assemble Days 37-40)
-----------------------------------------------------------------------------
"Design ingestion + analytics for ride-hailing events (1M events/min): raw
events to BI dashboards, with late/bad data handled."  A senior answer, in
this phase's vocabulary:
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
            VACUUM old versions; catalog ACLs per layer (analysts: gold only).
Every noun above is a thing you BUILT this phase — say it that way.
=============================================================================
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


def main() -> None:
    demo_medallion_pipeline()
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
