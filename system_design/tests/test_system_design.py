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
    spec = importlib.util.spec_from_file_location("_sd_mod", path)
    mod = importlib.util.module_from_spec(spec)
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
