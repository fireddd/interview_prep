"""
Exercise — Day 30: OLAP vs OLTP — the rollup and the engine choice

Asked (in various forms) at: Uber, DE Shaw, Databricks, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two pieces of the "why not just Postgres" answer:
  1. rollup(rows, group_col, measure) -> {group: summed measure}  (the OLAP shape)
  2. pick_engine(...) -> the CLASS of engine for a workload (the decision).
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. One sentence each: what question does OLTP answer vs OLAP?
Q2. Why does a ROW store waste I/O on an analytical aggregate?
Q3. What is a star schema, and why do you DENORMALIZE for analytics?
Q4. Name the engine class for: (a) point lookup on live data, (b) join across two
    existing stores with no copy, (c) sub-second user-facing dashboard.
Q5. ETL vs ELT — what changed and why?

--- ANSWERS ---
A1. OLTP: "what is the state of order #123 right now" (point read/write on live
    data). OLAP: "what was revenue by region by day for 2 years" (scan+GROUP BY).
A2. It stores whole rows together, so summing one column drags every other column
    off disk; a column store reads only the referenced column.
A3. A big central FACT table (events/measures) + small flat DIMENSION tables you
    slice by. You denormalize because the read pattern is slice-and-aggregate, so
    fewer joins beats 3NF's write-time tidiness.
A4. (a) OLTP (Postgres/DynamoDB), (b) query engine (Trino/Presto), (c) real-time
    OLAP (ClickHouse/Druid/Pinot).
A5. ELT (load raw, transform in-warehouse with SQL) replaced ETL because cheap
    columnar compute made a separate transform tier unnecessary.

=============================================================================
YOUR TASK
=============================================================================
1. rollup(rows, group_col, measure): sum `measure` grouped by `group_col`.
2. pick_engine(pattern, latency_ms, freshness, federated, rows_scanned):
   return one of "oltp" / "query_engine" / "realtime_olap" / "warehouse"
   following the decision order in the content file.
"""

from __future__ import annotations

from collections import defaultdict


def rollup(rows: list[dict], group_col: str, measure: str) -> dict:
    # TODO(you)
    raise NotImplementedError


def pick_engine(pattern: str, latency_ms: int, freshness: str,
                federated: bool, rows_scanned: int) -> str:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_rollup(rows, group_col, measure):
    out: dict = defaultdict(float)
    for r in rows:
        out[r[group_col]] += r[measure]
    return dict(out)


def _ref_pick_engine(pattern, latency_ms, freshness, federated, rows_scanned):
    if pattern == "point" and latency_ms <= 50 and freshness == "live":
        return "oltp"
    if federated:
        return "query_engine"
    if pattern == "scan" and latency_ms <= 200 and freshness == "live":
        return "realtime_olap"
    if pattern == "scan" and rows_scanned >= 1_000_000:
        return "warehouse"
    return "oltp"


# =============================================================================
# TESTS
# =============================================================================

def _run(rollup_fn, pick_fn) -> None:
    rows = [
        {"region": "US", "amount": 10.0},
        {"region": "EU", "amount": 20.0},
        {"region": "US", "amount": 5.0},
    ]
    assert rollup_fn(rows, "region", "amount") == {"US": 15.0, "EU": 20.0}
    assert rollup_fn([], "region", "amount") == {}

    assert pick_fn("point", 10, "live", False, 1) == "oltp"
    assert pick_fn("scan", 30_000, "batch", True, 10_000_000) == "query_engine"
    assert pick_fn("scan", 150, "live", False, 50_000_000) == "realtime_olap"
    assert pick_fn("scan", 60_000, "batch", False, 2_000_000_000) == "warehouse"
    assert pick_fn("scan", 60_000, "batch", False, 100) == "oltp"  # small load


def tests() -> None:
    _run(_ref_rollup, _ref_pick_engine)
    try:
        _run(rollup, pick_engine)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
