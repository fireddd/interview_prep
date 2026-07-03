"""Pytest harness for the High-Level System Design module.

Two kinds of checks:

1. Targeted unit tests over the deterministic runnable models imported from
   `content/` files (every content file guards its demo behind
   ``if __name__ == "__main__"``, so importing is side-effect free).
2. A parametrized smoke test that executes every content/exercise/capstone file
   as a subprocess and asserts it exits 0 — the "every file runs clean" bar.

Targeted tests are added as models land; the smoke test covers every file
automatically via glob, so new phases are exercised the moment they're written.

Run:  cd system_design/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import importlib.util
import subprocess

import pytest

SD_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, SD_ROOT)


def _maybe_import(relpath, attr):
    """Import `attr` from a content file if it exists yet; else skip the test.

    Lets the harness ship before every phase is built without red tests.
    """
    path = os.path.join(SD_ROOT, relpath)
    if not os.path.exists(path):
        pytest.skip(f"{relpath} not built yet")
    # Unique, sys.modules-registered name so dataclasses (which resolve field
    # types via sys.modules[cls.__module__] on 3.12+) import cleanly.
    modname = "_sd_" + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return getattr(mod, attr)


# =========================================================================
# Targeted unit test — Phase 1, Day 2 (estimation calculators)
# =========================================================================
def test_qps_from_daily_requests():
    daily_to_qps = _maybe_import(
        "phase1_fundamentals/content/day_02_estimation.py", "daily_to_qps"
    )
    # 86,400 requests/day is exactly 1 QPS average.
    assert abs(daily_to_qps(86_400) - 1.0) < 1e-9


# =========================================================================
# Targeted unit test — Phase 2, Day 9b (cell router + shuffle sharding)
# =========================================================================
def test_cell_router_isolates_failure_to_one_cell():
    """A failed cell must affect ONLY its users; everyone else stays healthy,
    and the blast radius is ~1/N."""
    CellRouter = _maybe_import(
        "phase2_scaling/content/day_09b_multi_region_and_cell_architecture.py",
        "CellRouter",
    )
    router = CellRouter(num_cells=8)
    users = [f"user-{i}" for i in range(4_000)]
    router.fail_cell(2)
    affected = [u for u in users if router.cell_for(u) == 2]
    # Users in cell 2 are down; all others are healthy (no cross-cell fallout).
    assert all(not router.is_user_healthy(u) for u in affected)
    assert all(router.is_user_healthy(u) for u in users if router.cell_for(u) != 2)
    # Blast radius ≈ 1/N = 1/8 = 12.5%.
    assert abs(len(affected) / len(users) - 1 / 8) < 0.03


def test_shuffle_sharding_beats_simple_sharding():
    """With 8 nodes and k=2, shuffle sharding's fully-down fraction (~1/28) is far
    below simple sharding's (~1/4)."""
    mod = "phase2_scaling/content/day_09b_multi_region_and_cell_architecture.py"
    fraction_fully_down = _maybe_import(mod, "fraction_fully_down")
    simple_shard = _maybe_import(mod, "simple_shard")
    shuffle_shard = _maybe_import(mod, "shuffle_shard")
    tenants = [f"tenant-{i}" for i in range(10_000)]
    simple = fraction_fully_down(simple_shard, tenants, 8, 2, tenants[0])
    shuffle = fraction_fully_down(shuffle_shard, tenants, 8, 2, tenants[0])
    assert abs(simple - 1 / 4) < 0.03
    assert abs(shuffle - 1 / 28) < 0.03
    assert shuffle < simple / 3


# =========================================================================
# Targeted unit test — Phase 4, Day 17b (CDC crash-resume, no loss)
# =========================================================================
def test_cdc_consumer_resumes_without_loss_or_duplication():
    """A CDC consumer that crashes before committing its offset re-reads on
    resume (at-least-once); idempotent apply drops the duplicates → no loss."""
    mod = "phase4_reliability/content/day_17b_change_data_capture.py"
    CommitLog = _maybe_import(mod, "CommitLog")
    IdempotentStore = _maybe_import(mod, "IdempotentStore")
    CDCReader = _maybe_import(mod, "CDCReader")

    log = CommitLog()
    store = IdempotentStore("search")
    reader = CDCReader(log, [store])

    log.commit("a", "upsert", "1")
    log.commit("b", "upsert", "2")
    reader.poll_once()                       # offset committed to 2
    log.commit("a", "upsert", "3")
    # Deliver but crash before committing the offset.
    reader.poll_once(crash_before_commit=True)
    assert reader.committed_offset == 2
    applied = store.applied_count

    # Resume: event 3 is redelivered but idempotently dropped (no double-apply).
    reader.poll_once()
    assert store.skipped_count >= 1
    assert store.applied_count == applied
    assert store.data == {"a": "3", "b": "2"}   # correct, nothing lost
    assert reader.committed_offset == 3


# =========================================================================
# Smoke test — every content/exercise/capstone file runs and exits 0
# =========================================================================
def _all_runnable_files():
    patterns = [
        os.path.join(SD_ROOT, "phase*", "content", "day_*.py"),
        os.path.join(SD_ROOT, "phase*", "exercises", "exercise_*.py"),
        os.path.join(SD_ROOT, "phase*", "capstone", "*.py"),
    ]
    files = []
    for p in patterns:
        files.extend(sorted(glob.glob(p)))
    return files


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, SD_ROOT))
def test_file_runs_clean(path):
    result = subprocess.run(
        [sys.executable, path],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, (
        f"{path} exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
