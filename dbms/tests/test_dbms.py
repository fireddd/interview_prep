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
