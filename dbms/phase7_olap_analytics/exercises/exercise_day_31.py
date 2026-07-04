"""
Exercise — Day 31: Columnar Storage — I/O, dictionary encoding, zone-map pruning

Asked (in various forms) at: Snowflake, Databricks, Uber, ClickHouse-adjacent.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model the three column-store wins as pure functions:
  1. scan_bytes(n_rows, projected, widths) — bytes a column store reads.
  2. dict_encoded_bytes(values, code_bytes, val_bytes) — size after dictionary
     encoding (distinct values stored once + one code per row).
  3. prune(groups, lo, hi) — given per-row-group (min,max), return
     (read, skipped) using zone-map skipping.
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does a column store read less for `SUM(amount)` on a 200-col table?
Q2. When does dictionary encoding win big? When does RLE win?
Q3. What lives in a Parquet FOOTER and what is it used for?
Q4. Why must you SORT/cluster on the filter column for pruning to help?
Q5. What is vectorized execution, in one sentence?

--- ANSWERS ---
A1. It reads only the projected columns (amount), not whole rows — ~ (cols
    used / total cols) of the bytes.
A2. Dictionary: low cardinality (few distinct values in many rows). RLE: sorted
    or streaky data with long runs of the same value.
A3. Per-row-group, per-column stats (min/max/count/nulls) — the ZONE MAP a reader
    uses to skip row groups that can't match a predicate (+ bloom/dict filters).
A4. Unsorted data gives overlapping [min,max] ranges across row groups, so few
    groups can be excluded; sorting makes ranges disjoint so pruning is effective.
A5. Processing a column in batches through SIMD kernels with no per-row field
    extraction or virtual calls.

=============================================================================
YOUR TASK
=============================================================================
1. scan_bytes(n_rows, projected, widths): sum of widths[c] for c in projected,
   times n_rows.
2. dict_encoded_bytes(values, code_bytes, val_bytes): distinct*val_bytes +
   len(values)*code_bytes.
3. prune(groups, lo, hi): groups is a list of (min, max); a group is SKIPPED iff
   max < lo or min > hi. Return (read_count, skipped_count).
"""

from __future__ import annotations


def scan_bytes(n_rows: int, projected: list[str], widths: dict) -> int:
    # TODO(you)
    raise NotImplementedError


def dict_encoded_bytes(values: list, code_bytes: int, val_bytes: int) -> int:
    # TODO(you)
    raise NotImplementedError


def prune(groups: list[tuple], lo: float, hi: float) -> tuple[int, int]:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_scan_bytes(n_rows, projected, widths):
    return sum(widths[c] for c in projected) * n_rows


def _ref_dict_encoded_bytes(values, code_bytes, val_bytes):
    distinct = len(set(values))
    return distinct * val_bytes + len(values) * code_bytes


def _ref_prune(groups, lo, hi):
    read = skipped = 0
    for gmin, gmax in groups:
        if gmax < lo or gmin > hi:
            skipped += 1
        else:
            read += 1
    return read, skipped


# =============================================================================
# TESTS
# =============================================================================

def _run(scan_fn, dict_fn, prune_fn) -> None:
    widths = {"id": 8, "region": 6, "amount": 8}
    # Column store reading 1 col vs all 3.
    assert scan_fn(1000, ["amount"], widths) == 8000
    assert scan_fn(1000, ["id", "region", "amount"], widths) == 22000

    # 100 rows, 4 distinct values, 1-byte codes, 6-byte values.
    vals = [["US", "EU", "APAC", "LATAM"][i % 4] for i in range(100)]
    assert dict_fn(vals, code_bytes=1, val_bytes=6) == 4 * 6 + 100 * 1

    # Row groups by min/max on a monotonic column; filter picks the middle one.
    groups = [(0, 9), (10, 19), (20, 29), (30, 39)]
    assert prune_fn(groups, 22, 27) == (1, 3)          # only (20,29) overlaps
    assert prune_fn(groups, 5, 35) == (4, 0)           # spans everything
    assert prune_fn(groups, 100, 200) == (0, 4)        # nothing overlaps


def tests() -> None:
    _run(_ref_scan_bytes, _ref_dict_encoded_bytes, _ref_prune)
    try:
        _run(scan_bytes, dict_encoded_bytes, prune)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
