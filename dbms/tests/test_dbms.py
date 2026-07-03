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
