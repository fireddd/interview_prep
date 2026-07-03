"""Pytest harness for the Infrastructure & Data-Platform module.

The runnable simulations are deterministic, but the specific helper names vary by
technology, so the primary check here is a parametrized smoke test that runs
every content/exercise file as a subprocess and asserts it exits 0 — the "every
file runs clean" bar. A couple of targeted tests import stable helpers if present
and skip otherwise, so the harness is green before and after each phase lands.

Run:  cd infra/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import importlib.util
import subprocess

import pytest

INFRA_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, INFRA_ROOT)


def _maybe_import(relpath, attr):
    path = os.path.join(INFRA_ROOT, relpath)
    if not os.path.exists(path):
        pytest.skip(f"{relpath} not built yet")
    spec = importlib.util.spec_from_file_location("_infra_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, attr):
        pytest.skip(f"{relpath} has no {attr}")
    return getattr(mod, attr)


# =========================================================================
# Smoke test — every content/exercise file runs and exits 0
# =========================================================================
def _all_runnable_files():
    patterns = [
        os.path.join(INFRA_ROOT, "phase*", "content", "day_*.py"),
        os.path.join(INFRA_ROOT, "phase*", "exercises", "exercise_*.py"),
        os.path.join(INFRA_ROOT, "phase*", "capstone", "*.py"),
    ]
    files = []
    for p in patterns:
        files.extend(sorted(glob.glob(p)))
    return files


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, INFRA_ROOT))
def test_file_runs_clean(path):
    result = subprocess.run(
        [sys.executable, path],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, (
        f"{path} exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
