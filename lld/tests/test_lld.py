"""Pytest harness for the LLD / Python-fundamentals module.

Two kinds of checks:

1. Targeted unit tests over deterministic logic imported from `content/` files
   (all content files guard their demo behind ``if __name__ == "__main__"``,
   so importing them is side-effect free).
2. A parametrized smoke test that executes every lesson/exercise/capstone file
   as a subprocess and asserts it exits 0 — the "every file runs clean" bar.

Run:  cd lld/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import subprocess

import pytest

LLD_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, LLD_ROOT)


# =========================================================================
# Targeted unit tests — Rate Limiter (Day 40)
# =========================================================================
from phase5_real_world.content.day_40_rate_limiter import TokenBucket


def test_token_bucket_allows_up_to_capacity():
    # refill_rate=0 → no tokens added during the test, so behavior is
    # independent of wall-clock time: exactly `capacity` requests pass.
    tb = TokenBucket(capacity=3, refill_rate=0)
    assert [tb.is_allowed("k") for _ in range(5)] == [True, True, True, False, False]


def test_token_bucket_is_per_key():
    tb = TokenBucket(capacity=1, refill_rate=0)
    assert tb.is_allowed("a") is True
    assert tb.is_allowed("b") is True   # separate bucket
    assert tb.is_allowed("a") is False  # a's single token already spent


def test_token_bucket_remaining():
    tb = TokenBucket(capacity=2, refill_rate=0)
    tb.is_allowed("k")
    assert tb.get_remaining("k") == 1


# =========================================================================
# Targeted unit tests — Splitwise split strategies (Day 39)
# =========================================================================
from phase5_real_world.content.day_39_splitwise import (
    User, EqualSplit, ExactSplit, PercentSplit,
)


def _users(n):
    return [User(f"u{i}", f"User{i}") for i in range(n)]


def test_equal_split_sums_to_amount_with_remainder_fixed():
    shares = EqualSplit().calculate_shares(100.0, _users(3))
    assert round(sum(shares.values()), 2) == 100.0
    assert len(shares) == 3


def test_percent_split_rejects_non_100():
    with pytest.raises(ValueError):
        PercentSplit().calculate_shares(100.0, _users(2), {"u0": 60, "u1": 30})


def test_percent_split_ok():
    shares = PercentSplit().calculate_shares(100.0, _users(2), {"u0": 60, "u1": 40})
    assert shares == {"u0": 60.0, "u1": 40.0}


def test_exact_split_rejects_mismatch():
    with pytest.raises(ValueError):
        ExactSplit().calculate_shares(100.0, _users(2), {"u0": 50, "u1": 40})


# =========================================================================
# Smoke test — every lesson/exercise/capstone runs clean (exit 0)
# =========================================================================
def _all_runnable_files():
    pats = ["phase*/content/*.py", "phase*/exercises/*.py", "phase*/capstone/*.py"]
    files = []
    for p in pats:
        files.extend(glob.glob(os.path.join(LLD_ROOT, p)))
    return sorted(f for f in files if "__pycache__" not in f)


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, LLD_ROOT))
def test_file_runs_clean(path):
    proc = subprocess.run(
        [sys.executable, os.path.basename(path)],
        cwd=os.path.dirname(path),
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, (
        f"{os.path.relpath(path, LLD_ROOT)} exited {proc.returncode}\n"
        f"STDERR tail:\n{proc.stderr[-1500:]}"
    )
