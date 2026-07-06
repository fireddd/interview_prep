"""Pytest harness for Phase 8 (Spark internals / query engine / Delta lakehouse).

Targeted unit tests over the phase's deterministic engines and the exercise
reference solutions. (The repo-wide smoke test in test_dbms.py already
executes every phase8 content/exercise/capstone file as a subprocess.)

Run:  cd dbms/tests && python3 -m pytest -q test_phase8_spark_lakehouse.py
"""
import os
import sys

import pytest

DBMS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, DBMS_ROOT)

from phase8_spark_lakehouse.content import day_37_spark_execution_model as d37
from phase8_spark_lakehouse.content import day_38_catalyst_optimizer_aqe as d38
from phase8_spark_lakehouse.content import day_39_vectorized_photon_execution as d39
from phase8_spark_lakehouse.content import day_40_delta_lake_internals as d40
from phase8_spark_lakehouse.content import day_41_lakehouse_architecture as d41
from phase8_spark_lakehouse.exercises import exercise_day_37 as ex37
from phase8_spark_lakehouse.exercises import exercise_day_38 as ex38
from phase8_spark_lakehouse.exercises import exercise_day_39 as ex39
from phase8_spark_lakehouse.exercises import exercise_day_40 as ex40
from phase8_spark_lakehouse.exercises import exercise_day_41 as ex41


# =========================================================================
# Day 37 — mini-Spark: stages, shuffle, lineage
# =========================================================================

def test_narrow_chain_is_one_stage_and_matches_eager():
    events = d37.make_events(400)
    sched = d37.DAGScheduler()
    rdd = d37.parallelize(events, 4).map(lambda kv: (kv[0], kv[1] * 2)) \
                                    .filter(lambda kv: kv[1] > 100)
    got = sorted(sched.collect(rdd))
    eager = sorted((u, a * 2) for u, a in events if a * 2 > 100)
    assert got == eager
    assert sched.metrics.stages_run == 1
    assert sched.metrics.shuffles == 0


def test_join_plan_is_three_stages_two_shuffles():
    sched = d37.DAGScheduler()
    left = d37.parallelize([("a", 1), ("b", 2)], 2)
    right = d37.parallelize([("a", "x"), ("c", "y")], 2)
    got = sched.collect(left.join(right, 2))
    assert got == [("a", (1, "x"))]
    assert sched.metrics.stages_run == 3
    assert sched.metrics.shuffles == 2


def test_shuffle_record_count_rewards_early_filter():
    events = d37.make_events(2_000)
    late = d37.DAGScheduler()
    late.collect(d37.parallelize(events, 4).group_by_key(4)
                 .map_values(lambda vs: len([v for v in vs if v > 90])))
    early = d37.DAGScheduler()
    early.collect(d37.parallelize(events, 4).filter(lambda kv: kv[1] > 90)
                  .group_by_key(4).map_values(len))
    assert early.metrics.shuffle_records < late.metrics.shuffle_records
    assert late.metrics.shuffle_records == 2_000


def test_lineage_recovery_cost_narrow_vs_wide_vs_checkpoint():
    events = d37.make_events(800)
    chain = d37.parallelize(events, 8).map(lambda kv: (kv[0], kv[1] + 1))
    full = d37.DAGScheduler().collect_partitions(chain)

    m = d37.Metrics()
    assert d37.recompute_partition(chain, 3, m) == full[3]
    assert m.source_partitions_read == 1          # narrow: one source chunk

    wide = chain.group_by_key(4)
    wide_full = d37.DAGScheduler().collect_partitions(wide)
    m = d37.Metrics()
    assert d37.recompute_partition(wide, 1, m) == wide_full[1]
    assert m.source_partitions_read == 8          # wide: the whole map stage

    d37.DAGScheduler().checkpoint(wide)
    m = d37.Metrics()
    assert d37.recompute_partition(wide, 1, m) == wide_full[1]
    assert m.source_partitions_read == 0          # lineage truncated


# =========================================================================
# Day 38 — Catalyst rewrites, join strategy, AQE
# =========================================================================

def test_optimizer_preserves_answer_and_cuts_shuffle():
    catalog, tables = d38.make_catalog_and_tables()
    naive = d38.the_query()
    opt = d38.optimize(d38.the_query(), catalog)
    ex_n, ex_o = d38.Executor(catalog, tables), d38.Executor(catalog, tables)
    assert dict(ex_n.run(naive)) == dict(ex_o.run(opt)) == d38.eager_answer(tables)
    assert ex_o.scheduler.metrics.shuffle_records \
        < ex_n.scheduler.metrics.shuffle_records / 4
    assert ex_o.scan_cells * 2 <= ex_n.scan_cells   # column pruning


def test_constant_folding_and_column_pruning_shapes():
    catalog, _ = d38.make_catalog_and_tables()
    opt = d38.optimize(d38.the_query(), catalog)
    txt = d38.format_plan(opt)
    assert "900.0" in txt and "0.9" not in txt      # 0.9 * 1000 folded
    assert d38._scan_cols(opt, "sales") == ("user_id", "amount", "category")
    assert d38._scan_cols(opt, "users") == ("user_id", "region")


def test_join_strategy_thresholds():
    assert d38.choose_join_strategy(1_000_000, 5_000) == "broadcast_hash"
    assert d38.choose_join_strategy(480_000, 480_000) == "shuffle_hash"
    assert d38.choose_join_strategy(10**8, 10**8) == "sort_merge"


def test_aqe_flips_stale_sort_merge_to_broadcast():
    catalog, tables = d38.make_catalog_and_tables()
    catalog["users"]["rows"] = 2_000_000            # stale stats
    catalog["sales"]["rows"] = 5_000_000
    plan = d38.optimize(d38.the_query(), catalog)
    static = d38.Executor(catalog, tables).static_strategy(d38._find_join(plan))
    result, info = d38.run_with_aqe(plan, catalog, tables)
    assert static == "sort_merge"
    assert info["adaptive"] == "broadcast_hash"
    assert dict(result) == d38.eager_answer(tables)


def test_skew_split_keeps_join_result_and_shrinks_max_task():
    left = [("hot", i) if i % 10 < 7 else (f"k{i % 40}", i) for i in range(2_000)]
    right = [("hot", "vip")] + [(f"k{i}", f"t{i % 3}") for i in range(40)]
    split_out, info = d38.skew_split_join(left, right, num_partitions=8)
    plain_out, _ = d38.skew_split_join(left, right, num_partitions=8,
                                       skew_factor=float("inf"))
    assert split_out == plain_out
    assert info["max_task_input"] < info["unsplit_max"]


# =========================================================================
# Day 39 — Volcano vs vectorized (correctness + invocation counts)
# =========================================================================

def test_both_engines_agree_with_eager_reference():
    cols = d39.make_columns(20_000)
    volcano, _ = d39.run_volcano(cols)
    vec, _ = d39.run_vectorized(cols)
    assert volcano == vec == d39.eager_answer(cols)


def test_vectorized_amortizes_operator_invocations():
    cols = d39.make_columns(20_000)
    _, row_calls = d39.run_volcano(cols)
    _, vec_calls = d39.run_vectorized(cols)
    assert row_calls["scan_next"] == 20_000 + 1
    n_batches = -(-20_000 // d39.BATCH_SIZE)
    assert vec_calls["scan_next"] == n_batches + 1


def test_late_materialization_touches_only_survivor_cells():
    cols = d39.make_columns(20_000)
    _, vec_calls = d39.run_vectorized(cols)
    survivors = sum(1 for r, a in zip(cols["region"], cols["amount"])
                    if r == "US" and a < 500)
    assert vec_calls["cells_touched"] == 2 * survivors


# =========================================================================
# Day 40 — mini-Delta: OCC, time travel, OPTIMIZE, Z-order, schema
# =========================================================================

def _fresh_table():
    store = d40.ObjectStore()
    return store, d40.DeltaTable.create(store, "t", d40.SCHEMA)


def test_append_race_both_land_delete_vs_optimize_aborts():
    store, t = _fresh_table()
    t.append(d40.make_rows(4))
    rv = t.latest_version()
    a = [t._write_data_file(d40.make_rows(2, start=100), 90, 0, True)]
    b = [t._write_data_file(d40.make_rows(2, start=200), 91, 0, True)]
    assert t._commit("append", a, rv) == 2
    assert t._commit("append", b, rv) == 3          # loser retried safely
    assert {100, 101, 200, 201} <= {r["id"] for r in t.read()}

    rv = t.latest_version()
    snap = t.snapshot(rv)
    t.optimize()                                    # winner rewrites all files
    with pytest.raises(d40.ConcurrentDeleteError):
        t._check_conflict("delete", frozenset(snap.files),
                          t._decode(store.get(t._log_path(rv + 1))))


def test_time_travel_and_checkpoint_bound_log_replay():
    _, t = _fresh_table()
    for b in range(12):
        t.append(d40.make_rows(5, start=b * 5))
    t.delete_where("id", 0, 9)
    assert len(t.read()) == 50
    assert len(t.read(version=12)) == 60
    assert len(t.read(version=2)) == 10
    cold = t.snapshot().log_files_read
    t.checkpoint()
    t.append(d40.make_rows(5, start=900))
    assert t.snapshot().log_files_read < cold
    assert len(t.read()) == 55


def test_optimize_compacts_without_feeding_the_change_feed():
    _, t = _fresh_table()
    for b in range(10):
        t.append(d40.make_rows(3, start=b * 3))
    before = sorted(t.read(), key=lambda r: r["id"])
    t.optimize()
    assert len(t.snapshot().files) == 1
    assert sorted(t.read(), key=lambda r: r["id"]) == before
    feed = t.changes(0)
    assert [rows for _, op, rows in feed if op == "optimize"] == [[]]


def test_zorder_prunes_on_both_columns_linear_does_not():
    grid = [{"x": i % 16, "y": i // 16} for i in range(256)]
    schema = {"x": "int", "y": "int"}

    def build(key):
        store = d40.ObjectStore()
        t = d40.DeltaTable.create(store, "pts", schema)
        t.append(sorted(grid, key=key), rows_per_file=64)      # 4 files
        return t

    linear = build(lambda r: (r["x"], r["y"]))
    zorder = build(lambda r: d40.interleave_bits(r["x"], r["y"]))
    assert d40.files_read_for_range(linear.snapshot(), "y", 0, 3) == (4, 0)
    zy = d40.files_read_for_range(zorder.snapshot(), "y", 0, 3)
    zx = d40.files_read_for_range(zorder.snapshot(), "x", 0, 3)
    assert zy[1] >= 2 and zx[1] >= 2                # prunes both dimensions


def test_schema_enforcement_then_evolution():
    _, t = _fresh_table()
    t.append(d40.make_rows(2))
    with pytest.raises(d40.SchemaEnforcementError):
        t.append([{"id": 9, "region": "EU", "amount": 1, "extra": "no"}])
    with pytest.raises(d40.SchemaEnforcementError):
        t.append([{"id": "nope", "region": "EU", "amount": 1}])
    t.evolve_schema("coupon", "str")
    t.append([{"id": 9, "region": "EU", "amount": 1, "coupon": "C"}])
    rows = {r["id"]: r for r in t.read()}
    assert rows[9]["coupon"] == "C" and rows[0]["coupon"] is None


# =========================================================================
# Day 41 — medallion pipeline conservation
# =========================================================================

def test_medallion_conservation_and_dedup():
    store = d41.d40.ObjectStore()
    bronze = d41.d40.DeltaTable.create(store, "b", d41.BRONZE_SCHEMA)
    silver = d41.d40.DeltaTable.create(store, "s", d41.SILVER_SCHEMA)
    quarantine = d41.d40.DeltaTable.create(store, "q", d41.QUARANTINE_SCHEMA)
    bronze.append(d41.make_raw_events(70))
    seen: set = set()
    d41.bronze_to_silver(bronze, silver, quarantine, 0, seen)
    n_s, n_q = len(silver.read()), len(quarantine.read())
    assert n_s + n_q == 70                          # nothing silently dropped
    assert all(d41.validate(r) is None for r in silver.read())
    assert len({r["event_id"] for r in silver.read()}) == n_s


# =========================================================================
# Exercise reference solutions — run each battery against the _ref_ impls
# =========================================================================

def test_exercise_37_reference_solutions():
    ex37._run(ex37._ref_count_stages_and_shuffles, ex37._ref_hash_partition,
              ex37._ref_recovery_cost)


def test_exercise_38_reference_solutions():
    ex38._run(ex38._ref_push_side, ex38._ref_fold, ex38._ref_choose_join_strategy)


def test_exercise_39_reference_solutions():
    ex39._run(ex39._ref_refine_selection, ex39._ref_dict_filter, ex39._ref_late_sum)


def test_exercise_40_reference_solutions():
    ex40._run(ex40._ref_fold_log, ex40._ref_conflict, ex40._ref_interleave_bits,
              ex40._ref_prune_files)


def test_exercise_41_reference_solutions():
    ex41._run(ex41._ref_route_event, ex41._ref_pick_platform)
