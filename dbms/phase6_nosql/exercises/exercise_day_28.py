"""
Exercise — Day 28: Time-Series — Downsampling & Retention

Asked (in various forms) at: Datadog, Netflix, Uber, Meta (infra).

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement a downsample (rollup) that buckets raw (ts, value) points into fixed
windows with an aggregate, and a retention trim that drops points older than a
cutoff. Also compute series cardinality from a tag-set. Deterministic, stdlib.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Tags vs fields — which is indexed, which is aggregated, and why it matters.
Q2. What is a "series" and what is "cardinality"?
Q3. Name the classic "cardinality bomb" and how to avoid it.
Q4. Why is dropping old data cheaper in a TSDB than a relational DELETE?
Q5. What does downsampling buy you?

--- ANSWERS ---
A1. Tags are indexed, low-cardinality identity (host, region) you filter/group by;
    fields are the measured values (usage, latency) you aggregate. Putting
    unbounded data in a tag explodes the index.
A2. A series is a unique measurement + full tag-set (cpu{host=web1}). Cardinality
    is the number of distinct series — the metric that decides scalability.
A3. Putting an unbounded value (request id, user id, raw latency) in a TAG, which
    creates a new series per value. Keep such data in FIELDS instead.
A4. TSDBs store time-partitioned chunks; retention drops a whole chunk in O(1)
    (unlink), versus a relational DELETE ... WHERE ts < X that scans rows and
    bloats the table/indexes until vacuum.
A5. Cheap low-resolution history: pre-aggregate raw points into coarse buckets so
    you can show long time ranges without storing (or scanning) all raw points,
    and drop the expensive raw data early.

=============================================================================
YOUR TASK
=============================================================================
1. downsample(points, bucket, agg) -> list[(bucket_start, value)] sorted by time.
   agg in {"mean","max","min","sum","count"}. bucket_start = floor(ts/bucket)*bucket.
2. retain(points, now, window) -> points with ts >= now-window (sorted input).
3. cardinality(tagsets) -> number of DISTINCT (measurement, sorted-tags) series.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def downsample(points: list[tuple[float, float]], bucket: float,
               agg: str) -> list[tuple[float, float]]:
    # TODO(you)
    raise NotImplementedError


def retain(points: list[tuple[float, float]], now: float,
           window: float) -> list[tuple[float, float]]:
    # TODO(you)
    raise NotImplementedError


def cardinality(tagsets: list[tuple[str, dict]]) -> int:
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _agg(vals: list[float], agg: str) -> float:
    if agg == "mean":
        return sum(vals) / len(vals)
    if agg == "max":
        return max(vals)
    if agg == "min":
        return min(vals)
    if agg == "sum":
        return sum(vals)
    if agg == "count":
        return float(len(vals))
    raise ValueError(agg)


def _ref_downsample(points, bucket, agg):
    buckets: dict[float, list[float]] = defaultdict(list)
    for ts, val in points:
        buckets[(ts // bucket) * bucket].append(val)
    return [(b, _agg(buckets[b], agg)) for b in sorted(buckets)]


def _ref_retain(points, now, window):
    cutoff = now - window
    return [(ts, v) for ts, v in points if ts >= cutoff]


def _ref_cardinality(tagsets):
    return len({(m, tuple(sorted(tags.items()))) for m, tags in tagsets})


# =============================================================================
# TESTS
# =============================================================================

def _run(down_fn, retain_fn, card_fn) -> None:
    pts = [(float(t), float(v)) for t, v in enumerate([10, 20, 30, 40, 50, 60])]
    assert down_fn(pts, 3.0, "mean") == [(0.0, 20.0), (3.0, 50.0)]
    assert down_fn(pts, 3.0, "max") == [(0.0, 30.0), (3.0, 60.0)]
    assert down_fn(pts, 3.0, "count") == [(0.0, 3.0), (3.0, 3.0)]

    ten = [(float(t), float(t)) for t in range(10)]
    kept = retain_fn(ten, now=9.0, window=5.0)      # cutoff 4 -> keep ts>=4
    assert [ts for ts, _ in kept] == [4, 5, 6, 7, 8, 9]

    # cardinality: distinct measurement+tagset
    sets = [
        ("cpu", {"host": "a"}),
        ("cpu", {"host": "a"}),          # duplicate series
        ("cpu", {"host": "b"}),
        ("cpu", {"host": "a", "region": "us"}),   # different tagset -> new series
    ]
    assert card_fn(sets) == 3

    # cardinality bomb: request_id tag -> a series per request
    bomb = [("lat", {"rid": str(i)}) for i in range(100)]
    assert card_fn(bomb) == 100


def tests() -> None:
    _run(_ref_downsample, _ref_retain, _ref_cardinality)
    try:
        _run(downsample, retain, cardinality)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
