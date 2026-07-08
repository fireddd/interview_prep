"""Pytest harness for the DBMS / SQL module.

Two kinds of checks:

1. Targeted unit tests over deterministic query/DDL helpers imported from
   `content/` files. Every content file guards its demo behind
   ``if __name__ == "__main__"`` and uses an in-memory database, so importing a
   module is side-effect free and touches no disk.
2. A parametrized smoke test that executes every content/exercise file as a
   subprocess and asserts it exits 0 — the "every file runs clean" bar. Because
   the whole track uses `sqlite3` (stdlib), these run real SQL end to end.

Run:  cd dbms/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import subprocess

import pytest

DBMS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, DBMS_ROOT)


# =========================================================================
# Targeted unit tests — Phase 1, Day 1 (relational model & keys)
# =========================================================================
from phase1_relational_foundations.content.day_01_relational_model_and_keys import (
    build_library_db,
    books_by_author,
)


def test_foreign_key_join_returns_expected_titles():
    conn = build_library_db()
    titles = books_by_author(conn, "Ursula K. Le Guin")
    assert "The Dispossessed" in titles
    assert "A Wizard of Earthsea" in titles
    conn.close()


def test_primary_key_rejects_duplicate():
    conn = build_library_db()
    with pytest.raises(Exception):
        # authors.id is the PRIMARY KEY — inserting a dup id must fail.
        conn.execute("INSERT INTO authors (id, name) VALUES (1, 'Impostor')")
        conn.commit()
    conn.close()


def test_foreign_key_constraint_is_enforced():
    conn = build_library_db()
    with pytest.raises(Exception):
        # author_id 999 does not exist — FK enforcement must reject it.
        conn.execute(
            "INSERT INTO books (id, title, author_id) VALUES (99, 'Orphan', 999)"
        )
        conn.commit()
    conn.close()


# =========================================================================
# Targeted unit tests — Phase 1, Day 4 (SQL DDL & DML)
# =========================================================================
from phase1_relational_foundations.content.day_04_sql_ddl_dml import (
    build_inventory_db,
    stock_after_upsert,
)


def test_upsert_increments_existing_row():
    conn = build_inventory_db()
    # Two upserts of the same SKU accumulate quantity instead of erroring.
    qty = stock_after_upsert(conn, sku="A1", add=3, then_add=4)
    assert qty == 7
    conn.close()


# =========================================================================
# Targeted unit tests — Phase 3, Day 12b (physical join algorithms)
# =========================================================================
from phase3_indexing.content.day_12b_join_algorithms import (
    hash_join,
    sort_merge_join,
    index_nested_loop_join,
    reference_join,
    join_costs,
    cheapest,
    _canonical,
)


def test_join_operators_all_equal_reference():
    # Duplicate keys on BOTH sides is the case that breaks naive merge joins.
    left = [{"k": 1, "l": "a"}, {"k": 2, "l": "b"}, {"k": 2, "l": "c"}]
    right = [{"k": 2, "r": "x"}, {"k": 2, "r": "y"}, {"k": 5, "r": "z"}]
    ref = reference_join(left, right, "k")
    assert len(ref) == 4  # key=2: 2 lefts x 2 rights = 4 rows; nothing else matches
    for fn in (hash_join, index_nested_loop_join, sort_merge_join):
        assert _canonical(fn(left, right, "k")) == _canonical(ref), fn.__name__


def test_hash_join_builds_on_smaller_side_same_result():
    # Result must be identical regardless of argument order (build-side choice).
    big = [{"k": i % 4, "b": i} for i in range(40)]
    small = [{"k": 1, "s": "one"}, {"k": 3, "s": "three"}]
    assert _canonical(hash_join(big, small, "k")) == \
        _canonical(hash_join(small, big, "k"))


def test_cost_model_picks_expected_winner():
    # Both inputs already sorted -> sort-merge (no sort cost, no hash table).
    assert cheapest(join_costs(100_000, 100_000,
                               left_sorted=True, right_sorted=True)) == "sort_merge"
    # Tiny outer + indexed inner -> index nested-loop.
    assert cheapest(join_costs(5, 100_000, inner_indexed=True)) == "index_nlj"
    # Big x small dimension, unsorted, unindexed -> hash.
    assert cheapest(join_costs(50_000, 200)) == "hash"


# =========================================================================
# Targeted unit tests — Phase 3, Day 12c (cost-based optimizer)
# =========================================================================
from phase3_indexing.content.day_12c_cost_based_optimizer import (
    estimate_join_cardinality,
    predicate_selectivity,
    best_join_order,
    brute_force_best,
    cost_of_order,
)


def test_join_cardinality_estimator_known_value():
    # 100k orders each match exactly one of 1000 customers (PK) -> ~100k rows.
    assert estimate_join_cardinality(100_000, 1_000, 1_000, 1_000) == 100_000
    # Equality on a 4-distinct-value column keeps a quarter of the rows.
    assert abs(predicate_selectivity(4) - 0.25) < 1e-9


def test_optimizer_dp_matches_brute_force_and_filters_first():
    stats = {
        "fact":      {"rows": 100_000, "ndv": {"cust_id": 1000, "prod_id": 500}},
        "customers": {"rows": 1_000,   "ndv": {"id": 1000}},
        "products":  {"rows": 5,       "ndv": {"id": 5}, "filtered": True},
    }
    edges = [
        ("fact", "cust_id", "customers", "id"),
        ("fact", "prod_id", "products", "id"),
    ]
    plan = best_join_order(stats, edges)
    bf_cost, _ = brute_force_best(stats, edges)
    assert abs(plan["cost"] - bf_cost) < 1e-6      # DP == brute-force optimum
    assert plan["order"][0] == "products"          # tiny filtered dim goes first
    # A deliberately bad order must cost far more for the identical query.
    bad_cost, _, _ = cost_of_order(["customers", "fact", "products"], stats, edges)
    assert bad_cost > plan["cost"] * 10


# =========================================================================
# Targeted unit tests — Phase 4, Day 16b (optimistic vs pessimistic)
# =========================================================================
from phase4_transactions.content.day_16b_optimistic_vs_pessimistic import (
    build_accounts_db,
    read_account,
    optimistic_write,
    optimistic_deposit_with_retry,
    RowLockManager,
    pessimistic_transfer,
)


def test_optimistic_cas_detects_conflict_and_retries():
    conn = build_accounts_db()

    def interfere():
        b, v = read_account(conn, 1)
        optimistic_write(conn, 1, b + 50, v)     # a concurrent committer wins first

    retries = optimistic_deposit_with_retry(conn, 1, 50, other_writer=interfere)
    balance, version = read_account(conn, 1)
    assert balance == 200 and retries == 1 and version == 2   # no lost update
    conn.close()


def test_optimistic_write_rejects_stale_version():
    conn = build_accounts_db()
    # First CAS at version 0 succeeds; a second CAS at the now-stale version 0 fails.
    assert optimistic_write(conn, 1, 150, expected_version=0) is True
    assert optimistic_write(conn, 1, 999, expected_version=0) is False
    assert read_account(conn, 1)[0] == 150       # unchanged by the failed CAS
    conn.close()


def test_pessimistic_lock_serializes_and_blocks():
    conn = build_accounts_db()
    lm = RowLockManager()
    pessimistic_transfer(conn, 1, [50, 50], lm)  # serialized -> 100->150->200
    assert read_account(conn, 1)[0] == 200
    # While one txn holds the row lock, another cannot acquire it (would block).
    assert lm.acquire(("accounts", 1), "T1") is True
    assert lm.acquire(("accounts", 1), "T2") is False
    lm.release(("accounts", 1), "T1")
    assert lm.acquire(("accounts", 1), "T2") is True
    conn.close()


# =========================================================================
# Targeted unit tests — Phase 5, Day 22b (Postgres single -> cluster)
# =========================================================================
from phase5_scaling.content.day_22b_postgres_single_to_cluster import (
    Primary,
    Standby,
    quorum_commit_ok,
    DCS,
    failover,
    RangePartitioned,
    citus_shard_for,
)


def test_replication_slot_pins_wal_for_a_down_standby():
    p = Primary()
    live, down = Standby("live"), Standby("down")
    p.add_standby(live, slot=True)
    p.add_standby(down, slot=True)
    for i in range(5):
        p.write(f"r{i}", i)
    p.stream()
    assert p.recycle_wal() == 0            # both slots consumed everything
    # The down standby's slot must pin the WAL the primary keeps writing.
    down.connected = False
    for i in range(5, 9):
        p.write(f"r{i}", i)
    p.stream()
    assert live.applied_lsn == 9 and down.applied_lsn == 5
    assert p.recycle_wal() == 4            # LSNs 6..9 cannot be recycled


def test_quorum_commit_any_k():
    applied = [100, 100, 42]
    assert quorum_commit_ok(applied, 100, k=1) is True      # ANY 1 tolerates the laggard
    assert quorum_commit_ok(applied, 100, k=2) is True
    assert quorum_commit_ok(applied, 100, k=3) is False     # ANY 3 blocks on it


def test_failover_fences_old_primary_and_reports_rpo():
    dcs = DCS()
    assert dcs.acquire("A")
    standby = Standby("B", applied_lsn=8)
    res = failover(dcs, old_primary_lsn=10, candidate=standby,
                   old_leader_name="A", timeline=1)
    assert res.promoted == "B" and res.new_timeline == 2
    assert res.lost_writes == 2            # async: 2 un-shipped writes lost (RPO>0)
    assert dcs.acquire("A") is False       # old primary cannot reclaim the lease
    assert dcs.leader == "B"


def test_partition_routing_and_citus_fanout():
    parts = RangePartitioned(bounds=[2023, 2024, 2025],
                             names=["p2022", "p2023", "p2024", "p2025plus"])
    assert parts.partition_for(2022) == "p2022"
    assert parts.partition_for(2024) == "p2024"
    assert parts.partition_for(2030) == "p2025plus"     # above the last bound
    # Distribution keys fan out across every shard, and hashing is deterministic.
    shards = {citus_shard_for(f"tenant:{t}", 4) for t in range(100)}
    assert shards == {0, 1, 2, 3}
    assert citus_shard_for("tenant:7", 4) == citus_shard_for("tenant:7", 4)


# =========================================================================
# Targeted unit tests — Phase 5, Day 22c (MariaDB / Galera cluster)
# =========================================================================
from phase5_scaling.content.day_22c_mariadb_galera_cluster import (
    GaleraCluster,
    WriteSet,
    has_quorum,
    FlowControl,
)


def test_galera_certification_aborts_the_concurrent_conflict():
    cluster = GaleraCluster(["A", "B", "C"])
    # Both start from snapshot 0 and touch the same key: first wins, second aborts.
    a = WriteSet("A", frozenset({"acct:1"}), snapshot_seqno=0)
    b = WriteSet("B", frozenset({"acct:1"}), snapshot_seqno=0)
    assert cluster.submit(a) is True
    assert cluster.submit(b) is False
    # A transaction that reads the current snapshot does not falsely conflict.
    fresh = WriteSet("C", frozenset({"acct:1"}), snapshot_seqno=cluster.seqno)
    assert cluster.submit(fresh) is True


def test_galera_unrelated_writes_all_commit():
    cluster = GaleraCluster(["A", "B", "C"])
    oks = [cluster.submit(WriteSet(["A", "B", "C"][i % 3],
                                   frozenset({f"acct:{i}"}), 0)) for i in range(6)]
    assert all(oks)                        # disjoint keys never conflict


def test_quorum_requires_strict_majority():
    assert has_quorum(2, 3) is True and has_quorum(1, 3) is False
    assert has_quorum(1, 2) is False       # 2-node 1|1 split: no majority anywhere


def test_flow_control_pauses_on_slowest_node():
    fc = FlowControl(limit=100)
    fc.enqueue("A", 10); fc.enqueue("B", 10)
    assert fc.paused() is False
    fc.enqueue("C", 250)                    # one backed-up node throttles the cluster
    assert fc.paused() is True


# =========================================================================
# Targeted unit tests — Phase 7, Day 30 (OLAP vs OLTP)
# =========================================================================
from phase7_olap_analytics.content.day_30_olap_vs_oltp import (
    build_star_schema,
    olap_revenue_by_region_month,
    recommend_engine,
    Workload,
)


def test_star_schema_rollup_is_real_sql():
    conn = build_star_schema()
    rollup = olap_revenue_by_region_month(conn)
    # Every (region, month) group has positive revenue; both regions present.
    assert {r[0] for r in rollup} == {"US", "EU"}
    assert all(revenue > 0 for _, _, revenue, _ in rollup)
    conn.close()


def test_engine_recommendation_decision_tree():
    # Point access on live data stays OLTP; a federated need routes to a query engine.
    assert recommend_engine(
        Workload("point", 1, 5000, 10, "live", False)).startswith("OLTP")
    assert "Query engine" in recommend_engine(
        Workload("scan", 10_000_000, 0, 30_000, "batch", True))
    assert "warehouse" in recommend_engine(
        Workload("scan", 2_000_000_000, 0, 60_000, "batch", False)).lower()
    assert "Real-time" in recommend_engine(
        Workload("scan", 50_000_000, 200_000, 150, "live", False))


# =========================================================================
# Targeted unit tests — Phase 7, Day 31 (columnar storage)
# =========================================================================
from phase7_olap_analytics.content.day_31_columnar_storage import (
    make_rows,
    row_store_scan_bytes,
    column_store_scan_bytes,
    dictionary_encode,
    build_row_groups,
    scan_with_pushdown,
)


def test_column_store_reads_less_and_zone_maps_prune():
    rows = make_rows(10_000)
    # Projecting one column reads strictly less than dragging whole rows.
    assert column_store_scan_bytes(rows, ["amount"]) < row_store_scan_bytes(rows)
    # Dictionary encoding collapses a low-cardinality column to few distinct values.
    dictionary, codes = dictionary_encode([r["region"] for r in rows])
    assert len(dictionary) == 4 and len(codes) == 10_000
    # A monotonic-id predicate prunes to one row group via min/max zone maps.
    groups = build_row_groups(rows, group_size=1000)
    read, skipped, hits = scan_with_pushdown(groups, "id", 2500, 2600)
    assert read == 1 and skipped == 9 and len(hits) == 101


# =========================================================================
# Targeted unit tests — Phase 7, Day 32 (Hive metastore & pruning)
# =========================================================================
from phase7_olap_analytics.content.day_32_hive_metastore import (
    build_sales_store,
    plan_scan,
)


def test_partition_pruning_reads_only_matching_dirs():
    store = build_sales_store()
    both = plan_scan(store, "sales", {"dt": "2026-01-02", "region": "EU"})
    assert both["partitions_read"] == 1 and both["partitions_pruned"] == 5
    # A non-partition predicate cannot prune -> full scan of all partitions.
    full = plan_scan(store, "sales", {"amount": 10})
    assert full["partitions_read"] == 6 and full["rows_scanned"] == 600


# =========================================================================
# Targeted unit tests — Phase 7, Day 33 (Trino MPP + federation)
# =========================================================================
from phase7_olap_analytics.content.day_33_trino_presto import (
    run_mpp_group_by,
    federated_join,
    Connector,
    make_events,
    make_users,
)


def test_mpp_result_independent_of_worker_count():
    rows = make_events(6000)
    r2, splits2 = run_mpp_group_by(rows, "region", "amount", n_workers=2)
    r8, splits8 = run_mpp_group_by(rows, "region", "amount", n_workers=8)
    assert r2 == r8 and splits8 > splits2   # same answer, more parallel splits


def test_federation_joins_two_connectors_with_pushdown():
    hive = Connector("hive", make_events(300))
    pg = Connector("postgresql", make_users())
    joined = federated_join(hive, pg, join_key="user_id")
    assert joined and all("tier" in r and "amount" in r for r in joined)
    # Pushdown makes a connector emit fewer rows than an unfiltered scan.
    push = Connector("hive", make_events(300))
    push.scan(pushdown={"region": "US"})
    assert push.rows_emitted == 100


# =========================================================================
# Targeted unit tests — Phase 7, Day 34 (cloud warehouse pricing)
# =========================================================================
from phase7_olap_analytics.content.day_34_cloud_warehouses import (
    build_storage,
    pruned_partitions,
    snowflake_cost,
    bigquery_cost,
    VirtualWarehouse,
)


def test_pricing_models_reward_different_behavior():
    # Snowflake: an idle big warehouse costs far more than a small short job.
    small = VirtualWarehouse("S", size=2); small.resume()
    snowflake_cost(small, 600)
    idle = VirtualWarehouse("XL", size=8); idle.resume()
    snowflake_cost(idle, 3600)
    assert idle.credits_used > small.credits_used * 10
    # BigQuery: pruning + projection cut the bytes-scanned bill.
    storage = build_storage(n_partitions=10, rows_per=1000)
    mps, read, skipped = pruned_partitions(storage, "day", 30, 39)
    assert read == 1 and skipped == 9
    pruned_bytes = sum(len(m["rows"]) for m in mps) * 8
    assert bigquery_cost(pruned_bytes, 5.0) < bigquery_cost(storage.total_bytes(), 5.0)


# =========================================================================
# Targeted unit tests — Phase 7, Day 35 (real-time OLAP & HTAP)
# =========================================================================
from phase7_olap_analytics.content.day_35_realtime_olap_htap import (
    RollupIngest,
    MergeTreePart,
    HTAPTable,
)


def test_rollup_collapses_events_and_mergetree_skips_granules():
    roll = RollupIngest(bucket_seconds=60, dims=["region"])
    for i in range(10_000):
        roll.ingest({"ts": i % 300, "region": ["US", "EU"][i % 2], "amount": float(i % 10)})
    assert roll.raw_count == 10_000 and roll.rows_stored() <= 10  # 5 buckets x 2 regions
    # MergeTree sparse index reads a tiny band of granules for a small range.
    rows = [{"ts": i, "v": float(i)} for i in range(80)]
    part = MergeTreePart(rows, sort_key="ts", granule=8)
    hits, read, total = part.scan_range(20, 27)
    assert total == 10 and read <= 2 and len(hits) == 8


def test_htap_routes_point_to_rowstore_scan_to_columnstore():
    assert HTAPTable.route("point") == "rowstore"
    assert HTAPTable.route("scan") == "columnstore"
    t = HTAPTable()
    for i in range(1000):
        t.insert({"id": i, "amount": float(i % 20)})
    assert t.point_lookup(42)["id"] == 42            # O(1) rowstore
    t.scan_sum("amount")
    assert t.columnstore_cells == 1000               # read only one column's cells


# =========================================================================
# Targeted unit tests — Phase 7, Day 36 (lakehouse table formats)
# =========================================================================
from phase7_olap_analytics.content.day_36_lakehouse_table_formats import (
    TableFormat,
    ConflictError,
)


def test_optimistic_commit_isolation_and_time_travel():
    t = TableFormat()
    v1 = t.commit_append(0, {"f1.parquet"})
    pinned = t.current_snapshot().snapshot_id
    t.commit_append(v1, {"f2.parquet"})
    # Snapshot isolation: the pinned reader never sees the later file.
    assert t.files_at(pinned) == frozenset({"f1.parquet"})
    # A stale-base commit conflicts (optimistic concurrency).
    with pytest.raises(ConflictError):
        t.commit_append(v1, {"bad.parquet"})
    # Rollback restores the earlier snapshot's file set.
    t.rollback_to(v1)
    assert t.current_snapshot().data_files == frozenset({"f1.parquet"})


# =========================================================================
# Smoke test — every content/exercise file runs and exits 0
# =========================================================================
def _all_runnable_files():
    patterns = [
        os.path.join(DBMS_ROOT, "phase*", "content", "day_*.py"),
        os.path.join(DBMS_ROOT, "phase*", "exercises", "exercise_*.py"),
        os.path.join(DBMS_ROOT, "phase*", "capstone", "*.py"),
    ]
    files = []
    for p in patterns:
        files.extend(sorted(glob.glob(p)))
    return files


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, DBMS_ROOT))
def test_file_runs_clean(path):
    result = subprocess.run(
        [sys.executable, path],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, (
        f"{path} exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
