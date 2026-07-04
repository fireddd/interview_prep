"""
Exercise — Day 35: Real-Time OLAP — rollup ingest + MergeTree granule skipping

Asked (in various forms) at: Uber (Pinot), ClickHouse/observability shops, LinkedIn.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two real-time-OLAP mechanisms:
  1. rollup_ingest(events, bucket, dims) -> {(bucket, *dim_values): {sum,count}}
     (Druid/Pinot pre-aggregation at ingest).
  2. sparse_marks(sorted_vals, granule) + granules_to_read(marks, granule, lo, hi)
     (ClickHouse MergeTree sparse index -> how many granules a range scan reads).
Deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. How does real-time OLAP differ from a batch warehouse (latency + freshness)?
Q2. What is a MergeTree sparse index and why "sparse"?
Q3. What does rollup-at-ingest buy, and what do you give up?
Q4. What is HTAP and what problem does SingleStore's dual store solve?
Q5. When would you pick HTAP over a specialized OLTP or warehouse?

--- ANSWERS ---
A1. Real-time OLAP: user-facing queries in milliseconds on seconds-old data. Batch
    warehouse: analyst queries in seconds-to-minutes on hours-old data.
A2. One index mark per GRANULE (~8192 rows), not per row; a range scan binary-
    searches the marks and reads only the overlapping granules — tiny index, tiny
    scan.
A3. Precomputed per-bucket/per-dimension answers -> sub-ms lookups. You give up
    ad-hoc questions the rollup didn't anticipate and raw-event drill-down.
A4. Hybrid Transactional/Analytical Processing: one system serves OLTP + OLAP.
    SingleStore uses an in-memory ROWSTORE (point ops) + a COLUMNSTORE (scans) so
    both run on fresh data with no ETL to a separate warehouse.
A5. When you need both point ops and analytics on FRESH data without ETL lag;
    specialized systems still win at each workload's extreme.

=============================================================================
YOUR TASK
=============================================================================
1. rollup_ingest(events, bucket, dims): key = (floor(ts/bucket)*bucket, *[e[d] for
   d in dims]); accumulate {"sum": amount, "count": 1}.
2. sparse_marks(sorted_vals, granule): the value at the start of each granule.
3. granules_to_read(marks, granule, lo, hi): number of granules whose slice can
   contain a value in [lo, hi]. (A granule g covers marks[g] .. marks[g+1]-1;
   read g if it can overlap [lo,hi].)
"""

from __future__ import annotations

import bisect
from collections import defaultdict


def rollup_ingest(events: list[dict], bucket: int, dims: list[str]) -> dict:
    # TODO(you)
    raise NotImplementedError


def sparse_marks(sorted_vals: list, granule: int) -> list:
    # TODO(you)
    raise NotImplementedError


def granules_to_read(marks: list, granule: int, lo, hi) -> int:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_rollup_ingest(events, bucket, dims):
    agg: dict = defaultdict(lambda: {"sum": 0.0, "count": 0})
    for e in events:
        b = (e["ts"] // bucket) * bucket
        key = (b,) + tuple(e[d] for d in dims)
        agg[key]["sum"] += e["amount"]
        agg[key]["count"] += 1
    return {k: dict(v) for k, v in agg.items()}


def _ref_sparse_marks(sorted_vals, granule):
    return [sorted_vals[i] for i in range(0, len(sorted_vals), granule)]


def _ref_granules_to_read(marks, granule, lo, hi):
    total = len(marks)
    first = max(0, bisect.bisect_right(marks, lo) - 1)
    last = bisect.bisect_right(marks, hi)          # exclusive granule bound
    return max(0, min(last, total) - first)


# =============================================================================
# TESTS
# =============================================================================

def _run(roll_fn, marks_fn, gran_fn) -> None:
    events = [{"ts": t, "region": ["US", "EU"][t % 2], "amount": float(t)}
              for t in range(120)]
    agg = roll_fn(events, bucket=60, dims=["region"])
    # 2 minute-buckets (0,60) x 2 regions = 4 cells.
    assert len(agg) == 4
    cell = agg[(0, "US")]
    # ts 0,2,4,...,58 in bucket 0, region US -> 30 events.
    assert cell["count"] == 30

    vals = list(range(80))                          # 80 sorted values
    marks = marks_fn(vals, granule=8)               # 10 marks: 0,8,16,...,72
    assert marks == [0, 8, 16, 24, 32, 40, 48, 56, 64, 72]
    # WHERE v BETWEEN 20 AND 27 -> touches ~1-2 granules, not 10.
    assert gran_fn(marks, 8, 20, 27) <= 2
    assert gran_fn(marks, 8, 0, 79) == 10           # full range -> all granules
    assert gran_fn(marks, 8, -50, -10) == 0         # below all data -> no granules


def tests() -> None:
    _run(_ref_rollup_ingest, _ref_sparse_marks, _ref_granules_to_read)
    try:
        _run(rollup_ingest, sparse_marks, granules_to_read)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
