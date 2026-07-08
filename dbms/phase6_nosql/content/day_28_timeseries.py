"""
=============================================================================
Day 28 — Time-Series Databases: Tags vs Fields, Retention, Downsampling
=============================================================================

Probed at: Datadog, Netflix, Uber, Meta (observability/infra teams), and any
SRE-adjacent loop. The question behind the question: "you have millions of
metrics points per second — why not just a Postgres table with a timestamp
column, and what does a time-series DB do that relational can't?"

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO InfluxDB / Prometheus
/ TimescaleDB, NO network. We build a tiny time-series store — `TSDB` — that
models the ingest path, the tags-vs-fields data model, a downsampling ROLLUP, and
retention EVICTION against an injected clock.

-----------------------------------------------------------------------------
THE DATA MODEL (InfluxDB vocabulary; Prometheus is analogous)
-----------------------------------------------------------------------------
A POINT is:   measurement , tag-set , field-set , timestamp
  MEASUREMENT: the metric name, e.g. "cpu".
  TAGS:  INDEXED key=value metadata that identify a SERIES: host=web1, region=us.
         Tags are strings; you filter and GROUP BY them.
  FIELDS: the actual VALUES: usage=0.83, temp=61.2. Fields are NOT indexed; you
         aggregate them (mean/max/sum).
  TIMESTAMP: when it happened.

  A SERIES = one unique (measurement + full tag-set) combination. cpu{host=web1}
  and cpu{host=web2} are two series. The set of all series is the CARDINALITY.

  Golden rule an interviewer probes: put IDENTIFYING, LOW-cardinality data in TAGS
  (host, region, status) and MEASURED values in FIELDS. Never put something
  unbounded (a request id, a user id, a raw latency value) in a TAG — that is the
  #1 way to blow up cardinality and kill the database (the "cardinality bomb").

-----------------------------------------------------------------------------
WHY RELATIONAL STRUGGLES
-----------------------------------------------------------------------------
- HIGH CARDINALITY + HIGH INGEST: millions of series * points/sec. A B-tree index
  on (metric, tags, ts) suffers massive write amplification and index bloat;
  vacuum/compaction can't keep up.
- TIME-ORDERED, APPEND-ONLY, RARELY UPDATED: TSDBs exploit this — columnar,
  timestamp-partitioned, heavily compressed (delta-of-delta on timestamps,
  XOR/Gorilla on floats -> ~1-2 bytes/point vs dozens in a row store).
- LIFECYCLE: metrics are hot for hours, useless-at-full-resolution after weeks.
  TSDBs make RETENTION and DOWNSAMPLING first-class; in SQL you hand-roll cron
  jobs and partition drops.

-----------------------------------------------------------------------------
RETENTION POLICIES
-----------------------------------------------------------------------------
Raw data is kept for a RETENTION PERIOD, then dropped. Dropping a whole time
PARTITION is O(1) (unlink a chunk) versus a relational DELETE ... WHERE ts < X
that scans and bloats. Typical: keep raw 7d, keep 1-min rollups 30d, keep 1-hour
rollups 2y.

-----------------------------------------------------------------------------
DOWNSAMPLING / ROLLUPS
-----------------------------------------------------------------------------
Continuously aggregate raw points into coarser buckets (e.g. 1-second raw -> per-
minute mean/max/min/count). You keep cheap, low-resolution history for
dashboards and drop the expensive raw points early. This is what lets you show
"CPU over the last year" without storing a year of per-second points.
=============================================================================
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Optional


class FakeClock:
    """Injected clock so retention is deterministic (no wall-clock sleeps)."""
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass(frozen=True)
class Point:
    measurement: str
    tags: tuple[tuple[str, str], ...]   # sorted (k,v) pairs -> hashable series id
    value: float
    ts: float


def series_id(measurement: str, tags: dict[str, str]) -> tuple:
    """Canonical, hashable identity for a SERIES = measurement + sorted tag-set.

    Importable + pure. Two points with the same measurement and tags belong to
    the same series; changing ANY tag value creates a NEW series (cardinality)."""
    return (measurement, tuple(sorted(tags.items())))


# --- The time-series store --------------------------------------------------

class TSDB:
    """A tiny time-series store: points grouped into series, kept sorted by ts.

    Storage: series_id -> list of (ts, value) sorted by ts (append-mostly).
    Models ingest, tag-filtered range queries, downsample rollups, and retention.
    """

    def __init__(self, clock: Optional[FakeClock] = None):
        self._clock = clock or FakeClock()
        self._series: dict[tuple, list[tuple[float, float]]] = defaultdict(list)
        self._meta: dict[tuple, tuple[str, dict[str, str]]] = {}

    # -- ingest --------------------------------------------------------------

    def write(self, measurement: str, tags: dict[str, str], value: float,
              ts: Optional[float] = None) -> None:
        """Ingest one point. Appends to the series, keeping ts order."""
        ts = self._clock.now() if ts is None else ts
        sid = series_id(measurement, tags)
        self._meta[sid] = (measurement, dict(tags))
        pts = self._series[sid]
        if pts and ts >= pts[-1][0]:
            pts.append((ts, value))          # common case: in-order append
        else:
            bisect.insort(pts, (ts, value))  # out-of-order arrival
        # (a real TSDB compresses here; we keep raw tuples)

    def cardinality(self) -> int:
        """Number of distinct SERIES — the metric that decides if you live or die."""
        return len(self._series)

    # -- query ---------------------------------------------------------------

    def query_range(self, measurement: str, tags: dict[str, str],
                    start: float, end: float) -> list[tuple[float, float]]:
        """Raw points for one series within [start, end)."""
        sid = series_id(measurement, tags)
        pts = self._series.get(sid, [])
        lo = bisect.bisect_left(pts, (start, float("-inf")))
        hi = bisect.bisect_left(pts, (end, float("-inf")))
        return pts[lo:hi]

    def series_matching(self, measurement: str,
                        tag_filter: dict[str, str]) -> list[tuple]:
        """All series ids for a measurement whose tags include tag_filter.

        This is a tag lookup — the reason tags are indexed and fields are not."""
        out = []
        for sid, (m, tags) in self._meta.items():
            if m != measurement:
                continue
            if all(tags.get(k) == v for k, v in tag_filter.items()):
                out.append(sid)
        return out

    # -- downsampling / rollup ----------------------------------------------

    def downsample(self, measurement: str, tags: dict[str, str],
                   bucket: float, agg: str = "mean") -> list[tuple[float, float]]:
        """Roll raw points up into fixed-width time buckets and aggregate.

        Returns (bucket_start, aggregated_value). This is what turns per-second
        raw data into per-minute history you can keep cheaply. Pure + testable.
        """
        sid = series_id(measurement, tags)
        buckets: dict[float, list[float]] = defaultdict(list)
        for ts, val in self._series.get(sid, []):
            b = (ts // bucket) * bucket          # floor to the bucket boundary
            buckets[b].append(val)
        out = []
        for b in sorted(buckets):
            out.append((b, _aggregate(buckets[b], agg)))
        return out

    def rollup_into(self, dest: "TSDB", measurement: str, tags: dict[str, str],
                    bucket: float, agg: str = "mean") -> int:
        """Write downsampled points into another (coarser-retention) TSDB — the
        continuous-query pattern that feeds long-term rollup tables."""
        rolled = self.downsample(measurement, tags, bucket, agg)
        for b, v in rolled:
            dest.write(measurement, {**tags, "_agg": agg}, v, ts=b)
        return len(rolled)

    # -- retention -----------------------------------------------------------

    def enforce_retention(self, retention_seconds: float) -> int:
        """Drop points older than the retention window (relative to now).

        Returns how many points were evicted. In a real TSDB this is dropping a
        whole time PARTITION (O(1) unlink), not per-row deletes; we trim the
        sorted list to model the same lifecycle outcome.
        """
        cutoff = self._clock.now() - retention_seconds
        dropped = 0
        for sid, pts in list(self._series.items()):
            keep_from = bisect.bisect_left(pts, (cutoff, float("-inf")))
            dropped += keep_from
            self._series[sid] = pts[keep_from:]
            if not self._series[sid]:            # empty series is expunged
                del self._series[sid]
                self._meta.pop(sid, None)
        return dropped


def _aggregate(values: list[float], agg: str) -> float:
    if agg == "mean":
        return sum(values) / len(values)
    if agg == "max":
        return max(values)
    if agg == "min":
        return min(values)
    if agg == "sum":
        return sum(values)
    if agg == "count":
        return float(len(values))
    raise ValueError(f"unsupported aggregation {agg}")


# --- Demos ------------------------------------------------------------------

def demo_tags_vs_fields_and_cardinality() -> None:
    print("Demo 1: tags identify SERIES; the tag-set drives cardinality")
    db = TSDB()
    # cpu measured on 3 hosts in 2 regions -> series = distinct tag combos.
    for host, region in [("web1", "us"), ("web2", "us"), ("db1", "eu")]:
        db.write("cpu", {"host": host, "region": region}, 0.5)
    assert db.cardinality() == 3                 # 3 distinct (host,region) series
    # Same tags again = SAME series (no cardinality growth), just more points.
    db.write("cpu", {"host": "web1", "region": "us"}, 0.6)
    assert db.cardinality() == 3
    # Filter by a low-cardinality tag (region) — this is the indexed path.
    us_series = db.series_matching("cpu", {"region": "us"})
    assert len(us_series) == 2
    print(f"  3 hosts -> cardinality 3; region=us matches {len(us_series)} series")
    print("  [ok] tags are the indexed identity; repeated tag-sets don't grow cardinality")


def demo_cardinality_bomb() -> None:
    print("\nDemo 2: putting an UNBOUNDED value in a tag is a cardinality bomb")
    good = TSDB()
    bad = TSDB()
    # GOOD: request_id as a FIELD-like value we don't tag on -> 1 series.
    for i in range(1000):
        good.write("latency", {"endpoint": "/checkout"}, float(i))
    # BAD: request_id as a TAG -> a brand-new series per request -> 1000 series.
    for i in range(1000):
        bad.write("latency", {"endpoint": "/checkout", "request_id": str(i)}, float(i))
    assert good.cardinality() == 1
    assert bad.cardinality() == 1000
    print(f"  request_id as field -> cardinality {good.cardinality()}; as TAG -> {bad.cardinality()}")
    print("  [ok] high-cardinality data belongs in FIELDS, never in TAGS")


def demo_downsample_rollup() -> None:
    print("\nDemo 3: downsample raw points into coarser buckets (rollup)")
    db = TSDB()
    tags = {"host": "web1"}
    # 6 raw points at t=0..5 with values 10,20,30,40,50,60; bucket = 3 seconds.
    for t, v in enumerate([10, 20, 30, 40, 50, 60]):
        db.write("cpu", tags, float(v), ts=float(t))
    per3_mean = db.downsample("cpu", tags, bucket=3.0, agg="mean")
    per3_max = db.downsample("cpu", tags, bucket=3.0, agg="max")
    # Bucket [0,3): 10,20,30 -> mean 20, max 30. Bucket [3,6): 40,50,60 -> 50/60.
    assert per3_mean == [(0.0, 20.0), (3.0, 50.0)]
    assert per3_max == [(0.0, 30.0), (3.0, 60.0)]
    print(f"  6 raw points -> 2 buckets; mean={per3_mean}, max={per3_max}")

    # Roll up into a coarse-retention DB (the continuous-query pattern).
    coarse = TSDB()
    n = db.rollup_into(coarse, "cpu", tags, bucket=3.0, agg="mean")
    assert n == 2 and coarse.cardinality() == 1
    print(f"  rolled {n} downsampled points into a coarse store for long-term history")
    print("  [ok] rollups keep cheap history and let you drop raw points early")


def demo_retention_eviction() -> None:
    print("\nDemo 4: retention drops old points against an injected clock")
    clock = FakeClock(0.0)
    db = TSDB(clock=clock)
    tags = {"host": "web1"}
    for t in range(10):                          # points at t=0..9
        db.write("cpu", tags, float(t), ts=float(t))
    clock.advance(9)                             # now = 9
    # Keep only the last 5 seconds -> cutoff = 9-5 = 4; points with ts < 4 drop.
    dropped = db.enforce_retention(retention_seconds=5.0)
    remaining = db.query_range("cpu", tags, start=0, end=100)
    assert dropped == 4                          # ts 0,1,2,3 evicted
    assert [ts for ts, _ in remaining] == [4, 5, 6, 7, 8, 9]
    print(f"  now=9, retention=5s -> evicted {dropped} old points; kept ts>=4")
    print("  [ok] lifecycle is first-class: old data ages out automatically")


def demo_range_query() -> None:
    print("\nDemo 5: time-range query over one series")
    db = TSDB()
    tags = {"host": "web1"}
    for t in range(100):
        db.write("cpu", tags, float(t), ts=float(t))
    window = db.query_range("cpu", tags, start=10.0, end=15.0)
    assert [ts for ts, _ in window] == [10, 11, 12, 13, 14]   # [start, end)
    print(f"  points in [10,15) -> {[int(ts) for ts, _ in window]}")
    print("  [ok] sorted-by-time storage makes range scans a contiguous slice")


def main() -> None:
    demo_tags_vs_fields_and_cardinality()
    demo_cardinality_bomb()
    demo_downsample_rollup()
    demo_retention_eviction()
    demo_range_query()
    print("\nAll demos passed (in-process TSDB — not a real InfluxDB/Prometheus).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - Real TSDBs store points COLUMNAR and heavily COMPRESSED: delta-of-delta on
#   timestamps and Gorilla/XOR on float values give ~1-2 bytes/point; we keep raw
#   Python tuples (dozens of bytes). That compression is a big part of the win.
# - Ingest goes through a WAL + in-memory head block, then flushes to immutable,
#   time-partitioned, compressed chunks (TSM files in Influx, blocks in Prometheus).
#   Retention drops whole chunks in O(1); we trim a sorted list to model the same
#   outcome. Downsampling is a CONTINUOUS QUERY / recording rule running in the
#   background; we call it explicitly.
# - Tags are indexed via an inverted index (series -> postings); high cardinality
#   bloats THAT index and its RAM footprint — the real failure mode we only
#   approximate by counting series. Prometheus pulls/scrapes and uses a slightly
#   different label model, but tags-vs-fields / cardinality discipline is identical.
# - Clustering, high-availability, out-of-order limits, and query languages (Flux,
#   PromQL, SQL) are out of scope. The DATA MODEL and LIFECYCLE are what transfer.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A point is measurement + tags + fields + timestamp. TAGS are indexed,
#   low-cardinality IDENTITY (host, region); FIELDS are the measured values you
#   aggregate. A SERIES = measurement + full tag-set; the count of series is your
#   CARDINALITY, the number that makes or breaks the database.
# - The #1 mistake is putting unbounded data (request id, user id, raw latency) in
#   a TAG — a cardinality bomb that explodes the index. High-cardinality data goes
#   in FIELDS.
# - Relational struggles because metrics are high-ingest, high-cardinality,
#   append-only, and time-ordered; TSDBs exploit that with columnar compression,
#   time-partitioned chunks, and first-class retention + downsampling.
# - RETENTION ages raw data out (drop a whole time partition in O(1), not a
#   scanning DELETE). DOWNSAMPLING/ROLLUPS pre-aggregate raw points into coarse
#   buckets so you keep cheap long-term history and drop expensive raw data early.
# - Storage is sorted by time, so a range query is a contiguous slice — the same
#   locality trick that makes append + time-scan the fast path.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Prometheus docs — Data model — metric name + label-set identifies a
#   series, and every sample is a (timestamp, float64) pair —
#   https://prometheus.io/docs/concepts/data_model/
# - InfluxDB docs — Data elements — measurement, tag set (indexed) vs
#   field set (not indexed), and how they form a series —
#   https://docs.influxdata.com/influxdb/v2/reference/key-concepts/data-elements/
# - TimescaleDB docs — Continuous aggregates — incrementally refreshed
#   materialized views, the mechanism behind downsampling/retention —
#   https://www.tigerdata.com/docs/use-timescale/latest/continuous-aggregates/about-continuous-aggregates
# =============================================================================
