"""
=============================================================================
Capstone — Pick The Engine: Designing an Analytics Stack Workload by Workload
=============================================================================

Probed at: Uber, DE Shaw, Databricks, Netflix, Snowflake — the "design the
analytics / data platform for X" round. The senior signal is NOT "I'd put it all
in Snowflake" — it is "I'd route each ANALYTICAL workload to the engine whose
storage layout and execution model fit, and justify every choice AND its cost."

This is a CLEARLY-LABELED IN-PROCESS SIMULATION that stitches the phase's mini-
engines (Days 30-36) into one coherent design. It REUSES the exact simulations
the lessons built (imported by path, no copy-paste), stays stdlib-only, and
asserts that each workload lands on the right engine and behaves as designed.

-----------------------------------------------------------------------------
THE PRODUCT: "RideCo" — a ride-hailing platform's analytics stack
-----------------------------------------------------------------------------
Data flows in as ride/payment EVENTS. Different consumers want different things:

  WORKLOAD                              ENGINE CLASS         WHY (the one-liner)
  ------------------------------------  -------------------  ----------------------------
  App: fetch one ride by id             OLTP (Postgres)      point access on live data
  Nightly finance report (2B rows)      Cloud warehouse      big batch scan; freshness lags
  Ad-hoc: join lake events + a          Query engine         federate in place, no copy
    Postgres users table, no ETL        (Trino/Presto)
  Driver app: earnings-by-hour LIVE     Real-time OLAP       user-facing, sub-second, fresh
    (Druid/Pinot)
  The lake's tables need ACID +         Lakehouse format     atomic commits + time travel on
    time travel                         (Iceberg)            object storage

Underneath all of it: raw events land as COLUMNAR files (Day 31) cataloged in a
METASTORE (Day 32); the warehouse SEPARATES storage from compute (Day 34).

Golden rule: there is no single "analytics database." You compose a STACK, and
the interview is whether you can name the engine per workload and defend the cost.
=============================================================================
"""

from __future__ import annotations

import importlib.util
import os
import sys


# --- Import the phase's mini-engines from ../content ------------------------
# Reuse the SAME simulations the lessons built, by path, stdlib-only.

_CONTENT = os.path.join(os.path.dirname(__file__), "..", "content")


def _load(module_name: str, filename: str):
    path = os.path.abspath(os.path.join(_CONTENT, filename))
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = mod        # register so dataclass type-resolution works
    spec.loader.exec_module(mod)          # importing runs no demos (guarded main)
    return mod


d30 = _load("d30", "day_30_olap_vs_oltp.py")
d31 = _load("d31", "day_31_columnar_storage.py")
d32 = _load("d32", "day_32_hive_metastore.py")
d33 = _load("d33", "day_33_trino_presto.py")
d34 = _load("d34", "day_34_cloud_warehouses.py")
d35 = _load("d35", "day_35_realtime_olap_htap.py")
d36 = _load("d36", "day_36_lakehouse_table_formats.py")


# =============================================================================
# Step 1 — ROUTE each workload to an engine class (the design decision).
# =============================================================================

WORKLOADS = {
    "app_fetch_ride":     d30.Workload("point", 1, 8000, 10, "live", False),
    "nightly_finance":    d30.Workload("scan", 2_000_000_000, 0, 60_000, "batch", False),
    "adhoc_federated":    d30.Workload("scan", 10_000_000, 0, 30_000, "batch", True),
    "driver_live_dash":   d30.Workload("scan", 50_000_000, 200_000, 150, "live", False),
}

EXPECTED_CLASS = {
    "app_fetch_ride":   "OLTP",
    "nightly_finance":  "warehouse",
    "adhoc_federated":  "Query engine",
    "driver_live_dash": "Real-time",
}


def route_all() -> dict:
    """Map every workload to its engine class via the Day 30 decision model."""
    return {name: d30.recommend_engine(w) for name, w in WORKLOADS.items()}


# =============================================================================
# Step 2 — Prove each chosen engine actually does the job (reuse the sims).
# =============================================================================

def demo_routing() -> None:
    print("Step 1: route each analytical workload to an engine class")
    routes = route_all()
    for name, rec in routes.items():
        head = rec.split(":")[0] if ":" in rec else rec.split(" (")[0]
        print(f"    {name:20s} -> {head}")
    # Each routes where the design intends.
    for name, needle in EXPECTED_CLASS.items():
        assert needle.lower() in routes[name].lower(), (name, routes[name])
    print("  [ok] one defensible decision per workload — the shape of the answer")


def demo_lake_foundation() -> None:
    print("\nStep 2a: the foundation — columnar files (Day 31) + a metastore (Day 32)")
    # Raw events stored columnar: SUM over one column reads far less than rows.
    rows = d31.make_rows(100_000)
    row_b = d31.row_store_scan_bytes(rows)
    col_b = d31.column_store_scan_bytes(rows, projected=["amount"])
    assert col_b * 3 <= row_b
    print(f"    columnar scan of 1 col reads {row_b // col_b}x less than whole rows")
    # Cataloged + partitioned so a dated query prunes to one partition.
    store = d32.build_sales_store()
    plan = d32.plan_scan(store, "sales", {"dt": "2026-01-02", "region": "EU"})
    assert plan["partitions_read"] == 1 and plan["partitions_pruned"] == 5
    print(f"    metastore partition pruning: read {plan['partitions_read']} / "
          f"pruned {plan['partitions_pruned']} partitions")
    print("  [ok] cheap columnar storage + a shared catalog underpin every engine above")


def demo_warehouse_finance() -> None:
    print("\nStep 2b: nightly finance report -> cloud warehouse (Day 34)")
    storage = d34.build_storage(n_partitions=10, rows_per=1000)
    # Micro-partition pruning + projection make the bytes-scanned bill small.
    mps, read, skipped = d34.pruned_partitions(storage, "day", 30, 39)
    assert read == 1 and skipped == 9
    full_cost = d34.bigquery_cost(storage.total_bytes(), 5.0)
    pruned_cost = d34.bigquery_cost(sum(len(m["rows"]) for m in mps) * 8, 5.0)
    assert pruned_cost < full_cost
    print(f"    pruned to {read}/10 micro-partitions; bytes-scanned bill "
          f"{full_cost/pruned_cost:.0f}x cheaper than SELECT *")
    print("  [ok] separation of storage/compute + pruning = the batch-report engine")


def demo_trino_federation() -> None:
    print("\nStep 2c: ad-hoc join across stores -> Trino/Presto (Day 33)")
    hive = d33.Connector("hive", d33.make_events(300))     # events in the lake
    pg = d33.Connector("postgresql", d33.make_users())     # users in Postgres
    joined = d33.federated_join(hive, pg, join_key="user_id")
    assert joined and all("tier" in r for r in joined)
    # And an MPP aggregate over the lake side scales with workers, same answer.
    r2, _ = d33.run_mpp_group_by(d33.make_events(6000), "region", "amount", 2)
    r8, _ = d33.run_mpp_group_by(d33.make_events(6000), "region", "amount", 8)
    assert r2 == r8
    print(f"    federated hive x postgres join -> {len(joined)} rows, no copy")
    print("    MPP GROUP BY result identical at 2 vs 8 workers")
    print("  [ok] query data in place; the shared interactive layer over the lake")


def demo_realtime_driver_dash() -> None:
    print("\nStep 2d: live driver earnings dashboard -> real-time OLAP (Day 35)")
    roll = d35.RollupIngest(bucket_seconds=60, dims=["region"])
    for i in range(10_000):
        roll.ingest({"ts": i % 300, "region": ["US", "EU"][i % 2], "amount": float(i % 10)})
    # A dashboard query is a precomputed lookup, not a scan of 10k raw events.
    cell = roll.query(bucket_start=60, dim_values=("US",))
    assert cell["count"] > 0 and roll.rows_stored() <= 10
    print(f"    pre-aggregated {roll.raw_count:,} events -> {roll.rows_stored()} "
          f"cells; dashboard query is one lookup")
    print("  [ok] sub-second on fresh data — a warehouse can't hit this latency")


def demo_lakehouse_acid() -> None:
    print("\nStep 2e: give the lake ACID + time travel -> Iceberg (Day 36)")
    t = d36.TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})
    pinned = t.current_snapshot().snapshot_id
    v2 = t.commit_append(v1, {"f2.parquet"})
    # Reader pinned to v1 never sees the in-flight f2 (snapshot isolation).
    assert t.files_at(pinned) == frozenset({"f1.parquet"})
    # A stale-base writer conflicts, then retries.
    try:
        t.commit_append(v1, {"bad.parquet"})
        raise AssertionError("should conflict")
    except d36.ConflictError:
        pass
    print(f"    atomic commits v1->v2; pinned reader isolated; stale writer retried")
    print("  [ok] warehouse guarantees on cheap object storage")


def demo_cost_awareness() -> None:
    print("\nStep 3: defend the COST (the senior signal)")
    # Snowflake bills size x time: a right-sized wh + auto-suspend beats a big idle one.
    small = d34.VirtualWarehouse("S", size=2); small.resume()
    d34.snowflake_cost(small, 600)
    idle = d34.VirtualWarehouse("XL", size=8); idle.resume()
    d34.snowflake_cost(idle, 3600)
    assert idle.credits_used > small.credits_used * 10
    print(f"    Snowflake: size-8 left idle 1h = {idle.credits_used:.1f} credits "
          f"vs size-2 10-min job = {small.credits_used:.2f}")
    print("  [ok] the design isn't done until you've priced it")


def main() -> None:
    demo_routing()
    demo_lake_foundation()
    demo_warehouse_finance()
    demo_trino_federation()
    demo_realtime_driver_dash()
    demo_lakehouse_acid()
    demo_cost_awareness()
    print("\nCapstone complete: one analytics STACK, an engine per workload, each "
          "justified and priced.")
    print("(In-process simulations of Days 30-36 — not real Trino/Snowflake/Iceberg.)")


if __name__ == "__main__":
    main()


# =============================================================================
# THE INTERVIEW ANSWER THIS CAPSTONE REHEARSES
# =============================================================================
# "Design RideCo's analytics platform."
#   1. Land raw events as COLUMNAR files (Parquet) in object storage, cataloged in
#      a metastore / Iceberg table (partitioned by date) — cheap, engine-agnostic.
#   2. OLTP stays in Postgres for live point access (fetch a ride) — not analytics.
#   3. A CLOUD WAREHOUSE (Snowflake/BigQuery) runs the heavy batch finance reports;
#      pruning + projection keep the bytes-scanned/credit bill down.
#   4. A QUERY ENGINE (Trino) gives analysts interactive, FEDERATED SQL over the
#      lake + Postgres with no ETL — the shared ad-hoc layer.
#   5. A REAL-TIME OLAP store (Druid/Pinot/ClickHouse) powers the user-facing
#      driver dashboard: pre-aggregated, sub-second, on seconds-old data.
#   6. ICEBERG/Delta gives the lake ACID commits, snapshot isolation, and time
#      travel so all engines see consistent, versioned tables.
#   ...and I can price every one of those choices. That last part is what separates
#   "named the logos" from "designed the platform."
# =============================================================================
