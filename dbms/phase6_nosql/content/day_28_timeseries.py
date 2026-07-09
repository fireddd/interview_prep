"""
=============================================================================
Day 28 — Time-Series Databases: Tags vs Fields, Retention, Downsampling
=============================================================================

Probed at: Datadog, Netflix, Uber, Meta (observability/infra teams), and any
SRE-adjacent loop. The question behind the question: "you have millions of
metrics points per second — why not just a Postgres table with a timestamp
column, and what does a time-series DB do that relational can't?"

The one thing a candidate who has actually run a TSDB says: the number that
decides whether the database lives or dies is ACTIVE SERIES COUNT, and it is the
PRODUCT of the distinct values of every label. Add one unbounded label — a user
id, a request id — and you multiply the series count until the in-memory head
block OOMs the process. Everyone knows "TSDBs are for metrics"; the person who
has been paged knows the failure mode is a cardinality explosion, and that you
never label with an id.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO InfluxDB / Prometheus
/ TimescaleDB, NO network. We build a tiny time-series store — `TSDB` — plus a
delta-of-delta timestamp encoder, and model the ingest path, the tags-vs-fields
data model, cardinality as a product, a downsampling ROLLUP, and retention
EVICTION against an injected clock — the parts being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE TIME-SERIES SHAPE

The workload is distinctive: high-cardinality, WRITE-MOSTLY, APPEND-ONLY (points
arrive roughly in timestamp order and are rarely updated); queries are RANGE-BY-
TIME plus GROUP-BY-TAG ("p99 latency per region over the last 6 hours"); and old
data is downsampled or dropped. A general B+ tree is a poor fit: indexing every
(metric, tags, timestamp) tuple causes massive write amplification and index bloat,
and a row store spends dozens of bytes per point on values that barely change.

What engines do instead:
  - TIME-PARTITIONED chunks/shards: data is split into immutable blocks by time
    window, so a range query touches a few contiguous blocks and retention is a
    whole-block unlink.
  - COLUMNAR, PER-COLUMN COMPRESSION that exploits the shape:
      * TIMESTAMPS are near-monotonic with a near-constant interval, so DELTA-OF-
        DELTA (double-delta) encoding stores mostly zeros — a 15s scrape interval
        compresses to about a bit per point.
      * FLOAT VALUES change slowly, so XOR/GORILLA encoding stores only the
        differing bits between consecutive values.
      * TAG values repeat, so run-length / dictionary encoding collapses them.
    Together these reach roughly 1-2 bytes per point versus dozens in a row store.

b) THE DATA MODEL (InfluxDB vocabulary; Prometheus is analogous)

A POINT is:   measurement , tag-set , field-set , timestamp
  MEASUREMENT: the metric name, e.g. "cpu".
  TAGS:  INDEXED key=value metadata that identify a SERIES: host=web1, region=us.
         Tags are strings; you filter and GROUP BY them.
  FIELDS: the actual VALUES: usage=0.83, temp=61.2. Fields are NOT indexed; you
         aggregate them (mean/max/sum).
  TIMESTAMP: when it happened.

  A SERIES = one unique (measurement + full tag-set) combination. cpu{host=web1}
  and cpu{host=web2} are two series. The set of all series is the CARDINALITY, and
  it is the PRODUCT of the distinct values of each tag: hosts x regions x statuses.

  Golden rule an interviewer probes: put IDENTIFYING, LOW-cardinality data in TAGS
  (host, region, status) and MEASURED values in FIELDS. Never put something
  unbounded (a request id, a user id, a raw latency value) in a TAG.

c) THE NAMED PATHOLOGY: CARDINALITY EXPLOSION

Because active series count is the PRODUCT of label-value counts, one unbounded
label is catastrophic. `http_requests{method, status}` might be 5 x 6 = 30 series;
add `user_id` with a million users and it becomes 30,000,000 series. Each active
series is tracked in the in-memory HEAD block, so the process RSS grows with
series count and eventually OOMs — the single defining failure of every time-
series database. The discipline: BOUND your label values, and NEVER label with an
id. If you need per-entity breakdown, that belongs in logs/traces or an OLAP store,
not in a metric label.

d) RETENTION AND DOWNSAMPLING — designed UP FRONT

Raw data is kept for a RETENTION PERIOD, then dropped. Dropping a whole time
PARTITION is O(1) (unlink a chunk) versus a relational DELETE ... WHERE ts < X that
scans and bloats. Typical: keep raw 7d, 1-min rollups 30d, 1-hour rollups 2y.

DOWNSAMPLING / ROLLUPS continuously aggregate raw points into coarser buckets
(1-second raw -> per-minute mean/max/min/count) via CONTINUOUS AGGREGATES /
RECORDING RULES that run in the background. You keep cheap low-resolution history
and drop the expensive raw points early. This MUST be designed up front: because
rollups aggregate as data arrives, BACKFILLING them over historical raw data later
is an expensive reprocessing job — you cannot cheaply reconstruct a year of
per-minute rollups you forgot to configure.

e) OUT-OF-ORDER AND LATE WRITES

Points are assumed to arrive roughly in time order. Many TSDBs historically
REFUSED samples older than the current head block (Prometheus did until out-of-
order support was added; others accept within a bounded lateness window). Know
your engine's behavior: a batch import of old data or a lagging agent can silently
drop samples the database rejects as too old.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Metrics and monitoring: infra/app telemetry, dashboards, alerting — bounded-
  cardinality series sampled at a regular interval.
- IoT / sensor / financial tick data: high-ingest, append-only, time-range reads.
- Any workload dominated by "aggregate this measure over a time window, grouped by
  a small set of dimensions" where you can afford to downsample old data.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As a general EVENT STORE or for HIGH-CARDINALITY per-entity records (per-user,
  per-request rows). Use a log store (Loki/Elasticsearch) or an OLAP columnar
  store instead — labeling a metric with an id is the cardinality bomb.
- For EXACT billing/audit data you cannot downsample or drop. A TSDB's whole model
  is lossy aggregation over time; use a durable transactional/warehouse store.
- When you need JOINS across dimensions or ad-hoc analytical queries — that is
  OLAP (Day 30/31), not a metrics database.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- ACTIVE SERIES COUNT and its GROWTH RATE — THE leading indicator and the 3am
  page. A step-change in series growth is a cardinality bomb someone just shipped.
- Ingestion rate (samples/sec) and rejected/dropped samples (out-of-order or too-
  old) — dropped samples mean silent data loss.
- HEAD BLOCK SIZE and process MEMORY — the resource the series count consumes;
  climbing head-block memory is the explosion in progress.
- WAL REPLAY TIME on restart (a big head block means slow recovery) and COMPACTION
  duration (blocks being merged into larger ones).
- QUERY DURATION and SAMPLES TOUCHED PER QUERY — a query scanning huge series sets
  is either a bad query or a symptom of high cardinality.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "I'll just add a user_id label so I can slice per user." (MISCONCEPTION)
   That is the cardinality explosion. Active series = the PRODUCT of label-value
   counts, so a million user ids multiplies your series into the tens of millions
   and OOMs the head block. Per-user breakdown belongs in logs/traces or an OLAP
   store, never in a metric label. Label only with bounded, low-cardinality values.

Q: "Why not just use Postgres with a timestamp column?" (MISCONCEPTION-adjacent)
   You can — via TimescaleDB, which turns Postgres into a TSDB with hypertables
   (automatic time-partitioned chunks) and continuous aggregates. Plain Postgres
   struggles at metric scale: a B-tree over (metric, tags, ts) has heavy write
   amplification and no columnar compression, so you pay dozens of bytes per point
   and vacuum can't keep up. Know the trade rather than reciting "relational bad."

Q: "Tags vs fields — what's the rule?"
   Tags are indexed, low-cardinality IDENTITY you filter and group by (host,
   region). Fields are the measured values you aggregate (usage, latency) and are
   not indexed. Putting a measured or unbounded value in a tag is the classic bug.

Q: "How do you keep a year of history cheaply?"
   Downsampling/rollups: continuously aggregate raw points into per-minute then
   per-hour buckets, keep raw only for days, and drop whole time partitions in
   O(1). Design the rollups UP FRONT — backfilling them later is an expensive
   reprocessing job.

Q: "How does the compression get to ~1 byte per point?"
   Delta-of-delta on the near-constant timestamp interval stores mostly zeros, and
   XOR/Gorilla on the slowly-changing float stores only the differing bits.
   Irregular timestamps or noisy values defeat it — jitter degrades the ratio.

Q: "When would you NOT reach for a TSDB?"
   Exact non-lossy data (billing/audit), high-cardinality per-entity records, or
   anything needing joins/ad-hoc analytics. Use a warehouse/OLAP or a log store.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models: the tags-vs-fields point model and series identity; CARDINALITY
as the product of label-value counts and how one unbounded label multiplies it; a
delta-of-delta timestamp encoder whose encoded size collapses for a regular
interval and degrades under jitter; downsampling rollups that preserve the shape
of the raw signal; and retention eviction against an injected clock. It omits the
real columnar storage, XOR float compression, the WAL + head-block + compaction
machinery, the inverted tag index, and the query language.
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


# --- Delta-of-delta timestamp compression -----------------------------------

# Real TSDBs (Gorilla/Prometheus) compress timestamps with DELTA-OF-DELTA
# encoding: store the first timestamp, then the first gap, then only how each gap
# CHANGES. For a regular scrape interval every change is zero, which costs a single
# control bit. Jitter makes the changes non-zero and the encoding pays for it.

def delta_of_delta_encode(timestamps: list[int]) -> list[int]:
    """Encode a timestamp series as [first_ts, first_delta, dod, dod, ...].

    A constant interval yields double-deltas of exactly 0. Pure + importable.
    """
    if not timestamps:
        return []
    out = [timestamps[0]]                        # first timestamp, stored raw
    if len(timestamps) == 1:
        return out
    prev_delta = timestamps[1] - timestamps[0]
    out.append(prev_delta)                       # the first gap
    for i in range(2, len(timestamps)):
        delta = timestamps[i] - timestamps[i - 1]
        out.append(delta - prev_delta)           # 0 when the interval is regular
        prev_delta = delta
    return out


def _zigzag(v: int) -> int:
    """Map a signed int to an unsigned one so small magnitudes stay small."""
    return (v << 1) if v >= 0 else ((-v) << 1) - 1


def _dod_bits(dod: int) -> int:
    """Gorilla-style bit cost of one double-delta: a single control bit when it is
    zero (the regular-interval common case), otherwise a control bit plus the
    value bits."""
    if dod == 0:
        return 1
    return 1 + 4 + _zigzag(dod).bit_length()     # control + tag + value bits


def compressed_bits(timestamps: list[int]) -> int:
    """Approximate encoded size in BITS: 64 for the first timestamp, 32 for the
    first gap, then the Gorilla bit cost of each double-delta."""
    enc = delta_of_delta_encode(timestamps)
    if not enc:
        return 0
    bits = 64                                    # first timestamp, full width
    if len(enc) >= 2:
        bits += 32                               # first delta
    for dod in enc[2:]:
        bits += _dod_bits(dod)
    return bits


def raw_bits(timestamps: list[int]) -> int:
    """A row store spends a full 64-bit timestamp per point."""
    return 64 * len(timestamps)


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


def demo_cardinality_explosion() -> None:
    print("\nDemo 6: active series count is the PRODUCT of label-value counts")
    methods = ["GET", "POST", "PUT", "DELETE", "PATCH"]        # 5
    statuses = ["200", "301", "404", "500", "503", "418"]      # 6
    base = TSDB()
    for m in methods:
        for s in statuses:
            base.write("http_requests", {"method": m, "status": s}, 1.0)
    # 5 methods x 6 statuses = 30 series, exactly the product.
    assert base.cardinality() == len(methods) * len(statuses) == 30

    # Add ONE unbounded label (user_id) -> multiply by the number of users.
    users = [f"u{i}" for i in range(50)]
    bomb = TSDB()
    for m in methods:
        for s in statuses:
            for u in users:
                bomb.write("http_requests",
                           {"method": m, "status": s, "user_id": u}, 1.0)
    assert bomb.cardinality() == len(methods) * len(statuses) * len(users) == 1500
    # The one label multiplied the series count by the user count.
    assert bomb.cardinality() == base.cardinality() * len(users)
    print(f"  {len(methods)}x{len(statuses)} = {base.cardinality()} series; "
          f"adding user_id (x{len(users)}) -> {bomb.cardinality()} series")
    print("  [ok] one unbounded label multiplies series until the head block OOMs "
          "— never label with an id")


def demo_delta_of_delta_compresses_regular_timestamps() -> None:
    print("\nDemo 7: delta-of-delta collapses a regular interval; jitter degrades it")
    # A regular 15s scrape interval for 500 points.
    regular = [i * 15 for i in range(500)]
    enc = delta_of_delta_encode(regular)
    # Every double-delta after the first gap is exactly zero.
    assert enc[0] == 0 and enc[1] == 15
    assert all(dod == 0 for dod in enc[2:])

    reg_bits = compressed_bits(regular)
    raw = raw_bits(regular)
    # The encoded series is dramatically smaller than raw 64-bit timestamps.
    assert reg_bits * 10 < raw, (reg_bits, raw)

    # Jitter (a deterministic wobble) makes the double-deltas non-zero, so the
    # encoded size grows — irregular timestamps defeat the compression.
    offsets = [0, 1, -1, 2, -2]
    jittered = [i * 15 + offsets[i % len(offsets)] for i in range(500)]
    jit_bits = compressed_bits(jittered)
    assert jit_bits > reg_bits
    print(f"  raw={raw}b, regular-15s={reg_bits}b (~{raw // reg_bits}x smaller), "
          f"jittered={jit_bits}b (degraded)")
    print("  [ok] delta-of-delta stores mostly zeros for a constant interval; "
          "jitter costs value bits per point")


def demo_downsampling_preserves_the_shape() -> None:
    print("\nDemo 8: downsampling keeps the shape of the raw signal")
    db = TSDB()
    tags = {"host": "web1"}
    # A rising ramp 0..59, one point per second.
    values = [float(v) for v in range(60)]
    for t, v in enumerate(values):
        db.write("cpu", tags, v, ts=float(t))

    per10_mean = db.downsample("cpu", tags, bucket=10.0, agg="mean")
    means = [v for _, v in per10_mean]
    assert len(means) == 6
    # The rising trend survives downsampling (each bucket mean > the previous).
    assert means == sorted(means) and len(set(means)) == 6
    # With equal-size buckets the mean-of-means equals the raw mean (no bias).
    assert abs(sum(means) / len(means) - sum(values) / len(values)) < 1e-9
    # A max rollup preserves each window's peak.
    per10_max = [v for _, v in db.downsample("cpu", tags, bucket=10.0, agg="max")]
    assert per10_max == [9.0, 19.0, 29.0, 39.0, 49.0, 59.0]
    print(f"  60 raw points -> 6 buckets; means rising {means}, "
          f"mean-of-means == raw mean")
    print("  [ok] rollups keep the trend and peaks while dropping raw resolution")


def demo_how_real_tsdb_differs() -> None:
    print(
        "\n[note] How the real system differs: real TSDBs store points COLUMNAR "
        "and compressed — delta-of-delta on timestamps (our bit model approximates "
        "it) and XOR/Gorilla on float values — reaching ~1-2 bytes/point; ingest "
        "flows through a WAL and an in-memory HEAD block that is periodically cut "
        "into immutable, time-partitioned blocks and then compacted, and the active "
        "series live in an inverted tag index whose RAM footprint is the real thing "
        "a cardinality bomb blows up (we only count series); downsampling runs as a "
        "background continuous aggregate / recording rule, not an explicit call. "
        "This file models the data model, cardinality-as-a-product, timestamp "
        "compression, and the retention/rollup lifecycle — the parts examined."
    )


def main() -> None:
    demo_tags_vs_fields_and_cardinality()
    demo_cardinality_bomb()
    demo_downsample_rollup()
    demo_retention_eviction()
    demo_range_query()
    demo_cardinality_explosion()
    demo_delta_of_delta_compresses_regular_timestamps()
    demo_downsampling_preserves_the_shape()
    demo_how_real_tsdb_differs()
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
# - THE NAMED PATHOLOGY IS CARDINALITY EXPLOSION. Active series count is the
#   PRODUCT of every label's distinct-value count, so one unbounded label (user id,
#   request id, raw latency) multiplies series into the millions and OOMs the
#   in-memory head block. Bound your label values; never label with an id. Active
#   series count + its growth rate is the leading indicator and the 3am page.
# - Relational struggles because metrics are high-ingest, high-cardinality,
#   append-only, and time-ordered; TSDBs exploit that with columnar compression —
#   DELTA-OF-DELTA on regular timestamps (~1 bit/point; jitter degrades it) and
#   XOR/Gorilla on slow floats — plus time-partitioned chunks. Postgres can do it
#   via TimescaleDB hypertables + continuous aggregates; know the trade.
# - RETENTION ages raw data out (drop a whole time partition in O(1), not a
#   scanning DELETE). DOWNSAMPLING/ROLLUPS pre-aggregate into coarse buckets, keep
#   the shape (trend + peaks), and MUST be designed up front — backfilling them
#   over historical raw data later is an expensive reprocessing job.
# - Storage is sorted by time, so a range query is a contiguous slice. Many TSDBs
#   historically REFUSE out-of-order/too-old samples (silent data loss on a lagging
#   agent or a backfill) — know your engine's lateness window.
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
# - Pelkonen et al., "Gorilla: A Fast, Scalable, In-Memory Time Series
#   Database" (VLDB 2015) — the delta-of-delta timestamp and XOR float
#   compression this day models —
#   https://www.vldb.org/pvldb/vol8/p1816-teller.pdf
# - Prometheus docs — Storage — the head block, WAL, 2h persisted blocks,
#   and compaction that a cardinality explosion blows up —
#   https://prometheus.io/docs/prometheus/latest/storage/
# =============================================================================
