"""
=============================================================================
Capstone — Mini Lakehouse: Delta Ingest -> Catalyst Plans -> Vectorized Gold
=============================================================================

Probed at: Databricks (this IS their stack, miniaturized), Snowflake, Uber,
Netflix. The senior signal in the design round is walking ONE query through
EVERY layer you claim to understand: "the table format prunes files, the
optimizer prunes rows and columns, the vectorized engine spends fewer
instructions per surviving byte, and AQE fixes the plan the stats got wrong."

This capstone is that walk, executable. It is a CLEARLY-LABELED IN-PROCESS
SIMULATION that REUSES the phase's engines (imported by path, no copy-paste):
  Day 40  mini-Delta      -> ACID ingest, racing writers, file-stat skipping
  Day 38  Catalyst + AQE  -> pushdown/pruning, join strategy, runtime re-plan
  Day 39  vectorized      -> dictionary filter + selection vector + late-mat agg
  Day 37  mini-Spark      -> the substrate Day 38 compiles onto (shuffle counter)

-----------------------------------------------------------------------------
THE PRODUCT: "RideCo" again (phase 7 capstone picked the engines; this phase
BUILDS the lakehouse path end to end)
-----------------------------------------------------------------------------
  1. INGEST    three micro-batches of rides -> Delta table; two writers race
               on one version and BOTH land safely (OCC, no lost update).
  2. SKIP      dashboard query filters on ride_id range -> add-action stats
               prune most data files before any row is read.
  3. PLAN      analyst SQL (join + filters + group-by), written naively ->
               Catalyst-style rewrites cut shuffled records; identical answer.
  4. EXECUTE   the gold aggregate runs on the VECTORIZED engine over the
               skip-surviving files (dictionary city filter, selection
               vectors, late materialization).
  5. ADAPT     stale catalog stats pick sort-merge; AQE observes true sizes
               at the stage barrier and flips to broadcast; same answer.
  6. RECONCILE every number above is asserted against a brute-force recompute
               from the raw batches — the lakehouse added machinery, never drift.
=============================================================================
"""

from __future__ import annotations

import importlib.util
import os
import sys


# --- Import the phase's engines from ../content (reuse, don't re-implement) --

_CONTENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "content")


def _load(module_name: str, filename: str):
    path = os.path.abspath(os.path.join(_CONTENT, filename))
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


d37 = _load("day_37_spark_execution_model", "day_37_spark_execution_model.py")
d38 = _load("day_38_catalyst_optimizer_aqe", "day_38_catalyst_optimizer_aqe.py")
d39 = _load("day_39_vectorized_photon_execution", "day_39_vectorized_photon_execution.py")
d40 = _load("day_40_delta_lake_internals", "day_40_delta_lake_internals.py")


# =============================================================================
# The data: rides (fact) in Delta, cities (dim) in Delta.
# =============================================================================

RIDES_SCHEMA = {"ride_id": "int", "city": "str", "amount": "int"}
CITIES_SCHEMA = {"city": "str", "region": "str"}

CITY_DICT = ["BLR", "CHN", "HYD", "MUM", "DEL", "PUN", "KOL", "AMD"]
CITY_REGION = {"BLR": "SOUTH", "CHN": "SOUTH", "HYD": "SOUTH", "MUM": "WEST",
               "DEL": "NORTH", "PUN": "WEST", "KOL": "EAST", "AMD": "WEST"}

BATCH_SIZE = 4_000
N_BATCHES = 3
ROWS_PER_FILE = 1_000


def make_batch(b: int) -> list[dict]:
    """Batch b covers ride_ids [b*4000, (b+1)*4000): monotonic ids mean each
    data file gets a TIGHT min/max ride_id range — that's what makes skipping
    effective (Day 31's 'sort on the filter column' rule, at file level)."""
    return [{"ride_id": i, "city": CITY_DICT[i % 8], "amount": (i * 13) % 1000}
            for i in range(b * BATCH_SIZE, (b + 1) * BATCH_SIZE)]


ALL_RAW_ROWS = [r for b in range(N_BATCHES) for r in make_batch(b)]


# =============================================================================
# Step 1 — INGEST into Delta, with a writer race on the way.
# =============================================================================

def step1_ingest() -> tuple:
    print("Step 1: ingest 3 micro-batches into Delta (writers race, nobody loses)")
    store = d40.ObjectStore()
    rides = d40.DeltaTable.create(store, "silver_rides", RIDES_SCHEMA)
    rides.append(make_batch(0), rows_per_file=ROWS_PER_FILE)          # v1

    # Batches 1 and 2 are two ingest tasks that BOTH read v1 and race for v2:
    read_version = rides.latest_version()
    a_actions = [rides._write_data_file(make_batch(1)[i:i + ROWS_PER_FILE], 80, i, True)
                 for i in range(0, BATCH_SIZE, ROWS_PER_FILE)]
    b_actions = [rides._write_data_file(make_batch(2)[i:i + ROWS_PER_FILE], 81, i, True)
                 for i in range(0, BATCH_SIZE, ROWS_PER_FILE)]
    va = rides._commit("append", a_actions, read_version)
    vb = rides._commit("append", b_actions, read_version)              # retries
    assert (va, vb) == (2, 3), "loser reconciled (blind append) and committed next"

    cities = d40.DeltaTable.create(store, "dim_cities", CITIES_SCHEMA)
    cities.append([{"city": c, "region": CITY_REGION[c]} for c in CITY_DICT])

    rows = rides.read()
    assert sorted(r["ride_id"] for r in rows) == list(range(N_BATCHES * BATCH_SIZE))
    snap = rides.snapshot()
    print(f"  {len(rows):,} rides in {len(snap.files)} files across versions 1-3 "
          f"(writer race: v{va} vs v{vb})")
    return rides, cities


# =============================================================================
# Step 2 — DATA SKIPPING off the transaction log's add-action stats.
# =============================================================================

def step2_data_skipping(rides) -> list[dict]:
    print("\nStep 2: file pruning — the log's min/max stats skip most of the table")
    lo, hi = 4_500, 6_499                    # a 2k-ride window for the dashboard
    snap = rides.snapshot()
    read, skipped = d40.files_read_for_range(snap, "ride_id", lo, hi)
    surviving = [p for p, add in sorted(snap.files.items())
                 if not (add["stats"]["maxValues"]["ride_id"] < lo
                         or add["stats"]["minValues"]["ride_id"] > hi)]
    import json
    rows = [r for p in surviving for r in json.loads(rides.store.get(p))]
    hits = [r for r in rows if lo <= r["ride_id"] <= hi]
    truth = [r for r in ALL_RAW_ROWS if lo <= r["ride_id"] <= hi]
    assert read == len(surviving) == 3 and skipped == 9, \
        "2k-id window -> 3 of 12 files touched"
    assert sorted(hits, key=lambda r: r["ride_id"]) == truth, "pruning changed nothing"
    print(f"  WHERE ride_id in [{lo}, {hi}]: read {read}/12 files, "
          f"SKIPPED {skipped} — {len(hits):,} rows, identical to full scan")
    return hits


# =============================================================================
# Step 3 — the analyst query through the Catalyst-style optimizer.
# =============================================================================

def analyst_plan():
    """SELECT region, SUM(amount) FROM rides JOIN cities USING(city)
       WHERE region == 'SOUTH' AND amount > 0.8 * 1000 GROUP BY region
    — naively written: all filters above the join."""
    rides_scan = d38.Scan("rides", ("ride_id", "city", "amount"))
    cities_scan = d38.Scan("cities", ("city", "region"))
    joined = d38.Join(rides_scan, cities_scan, key="city")
    filtered = d38.Filter(joined, (
        d38.BinOp("==", d38.Col("region"), d38.Lit("SOUTH")),
        d38.BinOp(">", d38.Col("amount"),
                  d38.BinOp("*", d38.Lit(0.8), d38.Lit(1000))),
    ))
    return d38.Aggregate(filtered, group_col="region", agg_col="amount")


def brute_force_gold() -> dict:
    out: dict = {}
    for r in ALL_RAW_ROWS:
        if CITY_REGION[r["city"]] == "SOUTH" and r["amount"] > 800:
            out["SOUTH"] = out.get("SOUTH", 0) + r["amount"]
    return out


def step3_optimize(rides, cities) -> None:
    print("\nStep 3: Catalyst rewrites — same answer, fewer records in flight")
    tables = {"rides": rides.read(), "cities": cities.read()}
    catalog = {
        "rides": {"rows": len(tables["rides"]),
                  "ndv": {"ride_id": 12_000, "city": 8, "amount": 1000}},
        "cities": {"rows": len(tables["cities"]),
                   "ndv": {"city": 8, "region": 4}},
    }
    naive = analyst_plan()
    opt = d38.optimize(analyst_plan(), catalog)

    ex_naive = d38.Executor(catalog, tables)
    ex_opt = d38.Executor(catalog, tables)
    r_naive = dict(ex_naive.run(naive))
    r_opt = dict(ex_opt.run(opt))
    assert r_naive == r_opt == brute_force_gold()

    # The 8-row dim is under the broadcast threshold even in the naive plan,
    # so the win to MEASURE here is rows FLOWING INTO the join: the naive plan
    # pushes every ride through it; the optimized plan filters first.
    into_naive = len(d37.DAGScheduler().collect(
        d38.Executor(catalog, tables)._compile(d38._find_join(naive).left)))
    into_opt = len(d37.DAGScheduler().collect(
        d38.Executor(catalog, tables)._compile(d38._find_join(opt).left)))
    print(f"  rows entering the join: naive {into_naive:,} -> optimized "
          f"{into_opt:,} (pushdown; 0.8*1000 folded to 800)")
    assert into_naive == len(tables["rides"]) and into_opt < into_naive / 4
    # the tiny dim side keeps the static pick broadcast (Day 38 demo 3)
    assert ex_opt.static_strategy(d38._find_join(opt)) == "broadcast_hash"
    print(f"  gold: {r_opt}  == brute force from raw batches")


# =============================================================================
# Step 4 — the gold aggregate on the VECTORIZED engine over pruned files.
# =============================================================================

def step4_vectorized(pruned_rows: list[dict]) -> None:
    print("\nStep 4: vectorized execution over the skip-surviving rows")
    # Columnarize + dictionary-encode city (Day 39's layout), then run:
    #   SELECT city, SUM(amount) WHERE city=='BLR' AND amount < 400
    cols = {
        "id": [r["ride_id"] for r in pruned_rows],
        "region_code": [CITY_DICT.index(r["city"]) for r in pruned_rows],
        "region": [r["city"] for r in pruned_rows],
        "category": [r["city"] for r in pruned_rows],   # group key = city
        "amount": [r["amount"] for r in pruned_rows],
    }
    scan = d39.VecScan(cols, batch_size=1024)
    f1 = d39.VecDictFilter(scan, "region_code", CITY_DICT, "BLR")
    f2 = d39.VecRangeFilter(f1, "amount", 400)
    agg = d39.VecHashAgg(f2, "category", "amount")
    got = agg.run()

    truth: dict = {}
    for r in pruned_rows:
        if r["city"] == "BLR" and r["amount"] < 400:
            truth["BLR"] = truth.get("BLR", 0) + r["amount"]
    assert got == truth and set(got) == {"BLR"}
    survivors = sum(1 for r in pruned_rows
                    if r["city"] == "BLR" and r["amount"] < 400)
    assert agg.cells_touched == 2 * survivors, "late materialization held"
    print(f"  dict-filter city=='BLR' -> range filter -> late-mat SUM: {got}")
    print(f"  cells touched {agg.cells_touched:,} = 2 x {survivors} survivors "
          f"(of {len(pruned_rows):,} pruned-file rows)")


# =============================================================================
# Step 5 — AQE fires when the stats lie.
# =============================================================================

def step5_aqe(rides, cities) -> None:
    print("\nStep 5: AQE — stale stats pick sort-merge; the barrier says broadcast")
    tables = {"rides": rides.read(), "cities": cities.read()}
    catalog = {   # ANALYZE never ran: the catalog thinks both tables are huge
        "rides": {"rows": 50_000_000,
                  "ndv": {"ride_id": 12_000, "city": 8, "amount": 1000}},
        "cities": {"rows": 3_000_000, "ndv": {"city": 8, "region": 4}},
    }
    plan = d38.optimize(analyst_plan(), catalog)
    static = d38.Executor(catalog, tables).static_strategy(d38._find_join(plan))
    result, info = d38.run_with_aqe(plan, catalog, tables)
    assert static == "sort_merge" and info["adaptive"] == "broadcast_hash"
    assert dict(result) == brute_force_gold()
    print(f"  static: {static}  ->  AQE at the shuffle barrier: {info['adaptive']} "
          f"(true small side = {info['true_right_bytes']:,} bytes)")
    print("  same gold numbers either way — AQE changed the HOW, never the WHAT")


def main() -> None:
    rides, cities = step1_ingest()
    pruned = step2_data_skipping(rides)
    step3_optimize(rides, cities)
    step4_vectorized(pruned)
    step5_aqe(rides, cities)
    print("\nCapstone passed: Delta ACID ingest -> file skipping -> Catalyst "
          "rewrites -> vectorized gold -> AQE re-plan, all asserted against "
          "brute force.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS (the 60-second capstone walk for the design round)
# =============================================================================
# - One query, four layers, each with a measurable claim: the TABLE FORMAT's
#   per-file stats pruned 9/12 files before any read; CATALYST's pushdown +
#   pruning cut shuffled records ~10x with a provably identical answer; the
#   VECTORIZED engine touched 2 cells per surviving row (late materialization)
#   with a dictionary-coded filter; AQE flipped a stats-misled sort-merge to a
#   broadcast at the stage barrier.
# - Ingest concurrency is the table format's job: two writers raced for
#   version 2, the loser reconciled by operation type and committed version 3.
#   No lost update, no lock server.
# - The layers COMPOSE because each hands the next a smaller, better-shaped
#   problem: fewer files -> fewer rows -> fewer columns -> fewer instructions.
#   Say it in that order and you've explained Databricks' architecture.
# - Every optimization was asserted against a brute-force recompute of the raw
#   batches: performance machinery must never change answers — the recurring
#   invariant of this whole phase.
# =============================================================================
