"""
=============================================================================
Day 14 — Prometheus: Pull-Based Metrics, TSDB, PromQL, RED & USE
=============================================================================

Probed at: Google/SRE, Datadog, Uber, SoundCloud (its birthplace), Stripe,
DoorDash, Grafana Labs.

Prometheus is the de-facto open-source metrics system: a time-series database
(TSDB) plus a scraper plus a query language (PromQL) plus an alerting pipeline.
This file is an IN-PROCESS SIMULATION — real Prometheus is a Go server that
scrapes HTTP `/metrics` endpoints and stores samples on local disk. Python
cannot run that engine; we model the registry, a scrape, the sample store, and
the two computations interviewers always ask about: rate() and
histogram_quantile().

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
Prometheus PULLS. Every scrape_interval (say 15s) the server GETs an HTTP
`/metrics` endpoint on each target, parses the plain-text exposition format, and
appends the samples to its TSDB. Targets are found by SERVICE DISCOVERY
(Kubernetes, Consul, EC2, static file) — not configured by hand.

    +-------------+   scrape /metrics    +--------------------+
    | app + client|  <-----------------  |  Prometheus server |
    |  library    |   (pull, every 15s)  |  - service disc.   |
    | exposes     |  -----------------→   |  - scraper         |
    | counters etc|      text samples     |  - TSDB (local)    |
    +-------------+                        |  - rule engine     |
                                           |  - PromQL / HTTP   |
                                           +---------+----------+
                                                     | fires alerts
                                                     v
                                          +----------------------+
                                          |     Alertmanager     |
                                          | dedup / group /       |
                                          | route / silence →     |
                                          | PagerDuty, Slack ...   |
                                          +----------------------+

DATA MODEL. A time series is uniquely identified by a metric NAME plus a set of
key=value LABELS. Every distinct label combination is a SEPARATE series:

    http_requests_total{method="GET",  handler="/api", status="200"}
    http_requests_total{method="POST", handler="/api", status="500"}
      ^ metric name       ^------------- labels --------------^

A sample is (series, value: float64, timestamp: ms). The TSDB stores samples in
2-hour "blocks" with a WAL for crash recovery; old blocks are compacted.

THE FOUR METRIC TYPES (client-side conventions, all stored as float series):
  - COUNTER   — monotonically increasing; only goes up (or resets to 0 on
                restart). Ex: requests_total, errors_total. You NEVER graph a
                counter raw — you rate() it.
  - GAUGE     — a value that goes up and down. Ex: queue_depth, memory_bytes,
                temperature. Graph it directly; use max_over_time / avg.
  - HISTOGRAM — samples observations into cumulative BUCKETS (le="0.1",
                le="0.5", ...+Inf) plus _sum and _count. Buckets are chosen at
                instrumentation time. quantiles are computed SERVER-side via
                histogram_quantile() and are AGGREGATABLE across instances.
  - SUMMARY   — computes quantiles CLIENT-side (φ-quantiles, streaming). Cheap
                to query but NOT aggregatable across instances and quantiles
                can't be re-chosen after the fact. Prefer histograms.

PROMQL. The two you must be able to write on a whiteboard:
  - rate(http_requests_total[5m])
      per-second average increase of a counter over a 5-minute window; handles
      counter RESETS (a drop is treated as a reset, not a negative rate).
  - histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket[5m]))
                              by (le))
      the p99 latency: rate the buckets, sum by le across instances, then
      interpolate the 0.99 quantile from the cumulative bucket counts.

RECORDING RULES precompute expensive expressions on a schedule into new series
(cheap dashboards). ALERTING RULES evaluate a PromQL expr; if it's true for
`for: 10m` the alert becomes FIRING and is pushed to Alertmanager, which
DEDUPLICATES (multiple Prometheis), GROUPS (one page per incident, not per
pod), ROUTES (by label to the right team), SILENCES, and throttles.

RED (for request-driven services — what your users feel):
  Rate  — requests/sec        Errors — failed requests/sec
  Duration — latency distribution (p50/p90/p99 via histogram).
USE (for resources — where the bottleneck is):
  Utilization — % busy        Saturation — queued/backlog work
  Errors — error count.
Use RED to detect user pain, USE to localize the cause.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- Operational monitoring of dynamic, cloud-native systems: numeric time series
  (request rate, latency, CPU, queue depth) at 10s–1m resolution.
- Alerting on symptoms (RED) and saturation (USE) with rich label dimensions.
- Kubernetes: it's the standard; kube-state-metrics, node_exporter, cAdvisor,
  and the K8s service-discovery integration make it the default choice.
- White-box instrumentation via client libraries; black-box via exporters
  (node_exporter, blackbox_exporter, mysqld_exporter, JMX exporter).

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- HIGH-CARDINALITY labels. NEVER put user_id, email, request_id, full URL, or a
  raw timestamp in a label — each distinct value is a whole new time series and
  Prometheus keeps every active series in memory. This is THE way to OOM a
  Prometheus. Cardinality is a product of label value counts. Use logs/traces
  for per-request data, not metrics.  → Use ELK/Loki (logs) or Tempo/Jaeger
  (traces) for high-cardinality, per-event lookups.
- EVENT LOGGING / individual events. Prometheus samples state at intervals; it
  is not a log store and will miss events between scrapes.  → Loki, ELK.
- LONG-TERM STORAGE / global view. A single Prometheus is a single node with
  local disk and no clustering — retention is bounded (weeks).  → Thanos,
  Cortex, Mimir, or VictoriaMetrics for durable, HA, multi-year, global-query
  metrics (they add object storage + a query fan-out layer).
- BILLING / exact counts. Scrape-based sampling and rate() are approximate; a
  missed scrape loses resolution. For money-exact aggregation use an event
  pipeline (Kafka + a warehouse), not metrics.
- Very short-lived / batch jobs that die before a scrape.  → push to the
  Pushgateway (and only for that — Pushgateway is an anti-pattern otherwise).

-----------------------------------------------------------------------------
WHAT TO MONITOR (about your services, and about Prometheus itself)
-----------------------------------------------------------------------------
On your SERVICES (the dashboard you build):
  - Request RATE:      rate(http_requests_total[5m]) by (handler).
  - ERROR ratio:       rate(...{status=~"5.."}[5m]) / rate(...[5m]) — alert when
                       it breaches your SLO (this is the classic 3am page).
  - Latency p99:       histogram_quantile(0.99, ...bucket...) — tail, not mean.
  - Saturation (USE):  queue depth, thread-pool utilization, connection-pool
                       saturation, GC pause, disk/CPU.
On PROMETHEUS ITSELF (the meta-monitoring that saves you):
  - `up` — 1 if the last scrape of a target succeeded, 0 if it failed. alert on
    up == 0; this is how you learn a target vanished.
  - prometheus_tsdb_head_series — active series count. THE cardinality alarm;
    a sudden climb means someone shipped a high-cardinality label and you're
    about to OOM. This is the 3am page unique to Prometheus.
  - scrape_duration_seconds and scrape_samples_scraped — a target getting slow
    or huge.
  - prometheus_rule_evaluation_failures_total — your alerts silently stopped
    evaluating (an alert that never fires is worse than no alert).
  - prometheus_notifications_dropped_total / Alertmanager reachability — alerts
    that fired but never paged anyone.
  - rate(prometheus_tsdb_wal_corruptions_total[...]) and disk headroom —
    local-disk TSDB fills up.
Golden rule: alert on SYMPTOMS (users hurting) with a few high-signal rules,
not on every cause. Every alert must be actionable and link to a runbook.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Pull vs push — why does Prometheus pull, and when is that a problem?"
   Pull gives the server control of the schedule, a natural `up` liveness
   signal, easy target discovery, and no client-side backpressure. It struggles
   with short-lived jobs (→ Pushgateway) and targets it can't reach through a
   NAT/firewall (→ push-based systems or a proxy).
Q: "What's the difference between a histogram and a summary?"
   Histogram = server-side quantiles from cumulative buckets, AGGREGATABLE
   across instances, buckets fixed at instrumentation. Summary = client-side
   φ-quantiles, cheaper query, NOT aggregatable, can't re-pick quantiles later.
   Default to histograms unless you can't afford server-side computation.
Q: "You need p99 latency across 50 pods. Can you average each pod's p99?"
   No — you cannot average quantiles. Sum the per-bucket rates across pods by
   `le`, THEN histogram_quantile. That's why you need histograms, not summaries.
Q: "Your Prometheus OOM'd. First hypothesis?"
   Cardinality explosion — a new label with unbounded values (user_id, path
   with IDs). Check prometheus_tsdb_head_series and topk by __name__.
Q: "How do you avoid alert fatigue?"
   Alert on symptoms not causes; use `for:` to require sustained breach; group
   in Alertmanager so one incident is one page; make every alert actionable
   with a runbook; move slow-burn conditions to burn-rate alerts (Day 15).
Q: "RED vs USE?"
   RED = the request view (Rate/Errors/Duration) for user-facing symptoms.
   USE = the resource view (Utilization/Saturation/Errors) to localize cause.

=============================================================================
IN-PROCESS SIMULATION (a model, NOT real Prometheus)
=============================================================================
We build: a metric registry with Counter/Gauge/Histogram, a scrape that emits
the exposition text, a sample store keyed by (name, labels), rate() over a
counter's samples, and histogram_quantile() over bucket samples. Deterministic:
time is an injected list of scrape timestamps; no wall clock, no network.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Optional


# --- Label helpers ----------------------------------------------------------

def series_key(name: str, labels: dict[str, str]) -> str:
    """A stable, unique identifier for a time series: name + sorted labels.

    This mirrors how a real TSDB indexes series. Every distinct label set is a
    distinct series — the reason high-cardinality labels are dangerous.
    """
    if not labels:
        return name
    inner = ",".join(f'{k}="{labels[k]}"' for k in sorted(labels))
    return f"{name}{{{inner}}}"


# --- Metric types -----------------------------------------------------------

class Counter:
    """Monotonically increasing metric. You never read it raw; you rate() it."""

    def __init__(self, name: str):
        self.name = name
        self._values: dict[str, float] = {}  # series_key -> current value

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        if amount < 0:
            raise ValueError("counters cannot decrease")
        key = series_key(self.name, labels)
        self._values[key] = self._values.get(key, 0.0) + amount

    def collect(self) -> dict[str, float]:
        return dict(self._values)


class Gauge:
    """A value that can go up and down (queue depth, memory, temperature)."""

    def __init__(self, name: str):
        self.name = name
        self._values: dict[str, float] = {}

    def set(self, value: float, **labels: str) -> None:
        self._values[series_key(self.name, labels)] = value

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        key = series_key(self.name, labels)
        self._values[key] = self._values.get(key, 0.0) + amount

    def dec(self, amount: float = 1.0, **labels: str) -> None:
        self.inc(-amount, **labels)

    def collect(self) -> dict[str, float]:
        return dict(self._values)


class Histogram:
    """Cumulative-bucket histogram. Buckets are fixed at instrumentation time.

    Exposes, per label set: one series per bucket (`_bucket{le="..."}`,
    CUMULATIVE — each bucket counts all observations <= its le), plus `_sum`
    and `_count`. Quantiles are computed later, server-side, by
    histogram_quantile — the histogram itself stores no quantiles.
    """

    def __init__(self, name: str, buckets: list[float]):
        # +Inf is always the last bucket (catches everything).
        self.name = name
        self.buckets = sorted(buckets) + [float("inf")]
        # series_key(base labels) -> {"counts":[...per bucket...], sum, count}
        self._data: dict[str, dict] = {}

    def observe(self, value: float, **labels: str) -> None:
        key = series_key(self.name, labels)
        rec = self._data.get(key)
        if rec is None:
            rec = {"labels": dict(labels),
                   "counts": [0] * len(self.buckets),
                   "sum": 0.0, "count": 0}
            self._data[key] = rec
        # Cumulative: increment every bucket whose le >= value.
        idx = bisect.bisect_left(self.buckets, value)
        for i in range(idx, len(self.buckets)):
            rec["counts"][i] += 1
        rec["sum"] += value
        rec["count"] += 1

    def collect(self) -> dict[str, float]:
        """Flatten to per-series float samples, exactly what a scrape sees."""
        out: dict[str, float] = {}
        for rec in self._data.values():
            base = rec["labels"]
            for le, cnt in zip(self.buckets, rec["counts"]):
                le_str = "+Inf" if le == float("inf") else _fmt(le)
                out[series_key(f"{self.name}_bucket", {**base, "le": le_str})] = float(cnt)
            out[series_key(f"{self.name}_sum", base)] = rec["sum"]
            out[series_key(f"{self.name}_count", base)] = float(rec["count"])
        return out


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else str(x)


# --- Registry (the app's exposed /metrics) ----------------------------------

class Registry:
    """Holds the process's metrics and renders the scrape exposition text."""

    def __init__(self):
        self._metrics: list = []

    def register(self, metric) -> None:
        self._metrics.append(metric)

    def counter(self, name: str) -> Counter:
        m = Counter(name); self.register(m); return m

    def gauge(self, name: str) -> Gauge:
        m = Gauge(name); self.register(m); return m

    def histogram(self, name: str, buckets: list[float]) -> Histogram:
        m = Histogram(name, buckets); self.register(m); return m

    def snapshot(self) -> dict[str, float]:
        """All current samples (series_key -> value) — one scrape's worth."""
        out: dict[str, float] = {}
        for m in self._metrics:
            out.update(m.collect())
        return out

    def expose(self) -> str:
        """The plaintext exposition format a real target would serve."""
        lines = [f"{k} {_fmt(v)}" for k, v in sorted(self.snapshot().items())]
        return "\n".join(lines)


# --- TSDB (the scrape store) ------------------------------------------------

@dataclass
class TSDB:
    """A minimal time-series store: series_key -> list of (ts, value) samples.

    A real TSDB adds WAL, 2h blocks, compaction, and an inverted label index;
    the query semantics we model (range windows, rate) are the same.
    """
    samples: dict[str, list[tuple[float, float]]] = field(default_factory=dict)

    def scrape(self, registry: Registry, ts: float) -> None:
        """Pull the target's current samples and append them at timestamp ts."""
        for key, value in registry.snapshot().items():
            self.samples.setdefault(key, []).append((ts, value))

    def range(self, key: str, start: float, end: float) -> list[tuple[float, float]]:
        return [(t, v) for (t, v) in self.samples.get(key, []) if start <= t <= end]


# --- PromQL-style computations ----------------------------------------------

def rate(series: list[tuple[float, float]]) -> float:
    """Per-second average increase of a counter over the given samples.

    Models rate(counter[window]): (last - first) / (t_last - t_first), and
    handles COUNTER RESETS — if the value ever drops (process restart), the
    drop is treated as a reset and the pre-reset delta is added back, so the
    rate never goes negative. This is the single most misunderstood PromQL fn.
    """
    if len(series) < 2:
        return 0.0
    total_increase = 0.0
    prev = series[0][1]
    for _, v in series[1:]:
        if v < prev:            # counter reset detected
            total_increase += v  # everything after the reset is new increase
        else:
            total_increase += v - prev
        prev = v
    elapsed = series[-1][0] - series[0][0]
    if elapsed <= 0:
        return 0.0
    return total_increase / elapsed


def histogram_quantile(q: float, buckets: list[tuple[float, float]]) -> float:
    """Interpolate the q-quantile from cumulative (le, count) bucket pairs.

    `buckets` is [(le, cumulative_count), ...] sorted by le, last le = +Inf.
    This is exactly what histogram_quantile does: find the bucket where the
    target rank falls, then LINEARLY INTERPOLATE within [le_lower, le_upper].
    You cannot average quantiles — you must aggregate the BUCKETS first (sum
    the per-instance bucket counts by le) and only then call this.
    """
    if not buckets:
        return float("nan")
    buckets = sorted(buckets, key=lambda b: b[0])
    total = buckets[-1][1]  # +Inf bucket holds the grand total
    if total == 0:
        return float("nan")
    rank = q * total
    lower_le, lower_count = 0.0, 0.0
    for le, cum in buckets:
        if cum >= rank:
            if le == float("inf"):
                # Everything is in the last finite bucket's upper bound; clamp.
                return lower_le
            span = le - lower_le
            need = rank - lower_count
            width = cum - lower_count
            frac = 0.0 if width == 0 else need / width
            return lower_le + span * frac
        lower_le, lower_count = le, cum
    return buckets[-1][0]


def error_ratio(total: float, errors: float) -> float:
    """RED 'Errors' as a ratio — the classic SLO/alert expression."""
    return 0.0 if total == 0 else errors / total


# --- Demos ------------------------------------------------------------------

def demo_data_model() -> None:
    """Each distinct label set is a distinct series — the cardinality lesson."""
    reg = Registry()
    reqs = reg.counter("http_requests_total")
    reqs.inc(method="GET", status="200")
    reqs.inc(method="GET", status="200")
    reqs.inc(method="POST", status="500")
    snap = reg.snapshot()
    # Two label sets -> two independent series.
    assert snap['http_requests_total{method="GET",status="200"}'] == 2
    assert snap['http_requests_total{method="POST",status="500"}'] == 1
    assert len(snap) == 2
    print("[ok] data model: name + labels => 2 distinct series")


def demo_scrape_and_rate() -> None:
    """PULL model + rate(): scrape a counter over time, compute req/sec."""
    reg = Registry()
    reqs = reg.counter("http_requests_total")
    tsdb = TSDB()
    # 5 scrapes 15s apart; +30 requests each interval => 2 req/s.
    for i in range(5):
        tsdb.scrape(reg, ts=i * 15.0)   # scrape BEFORE incrementing this window
        reqs.inc(30, handler="/api")
    tsdb.scrape(reg, ts=5 * 15.0)
    key = 'http_requests_total{handler="/api"}'
    window = tsdb.range(key, 0, 75)
    r = rate(window)
    assert abs(r - 2.0) < 1e-9, r    # 150 increase over 75s = 2.0/s
    print(f"[ok] pull scrape + rate() = {r:.2f} req/s")


def demo_counter_reset() -> None:
    """rate() must survive a process restart (counter resets to 0)."""
    # value climbs 0->100, process restarts (drops to 0), climbs 0->40.
    series = [(0.0, 0.0), (10.0, 100.0), (20.0, 0.0), (30.0, 40.0)]
    r = rate(series)
    # True increase = 100 (pre-reset) + 40 (post-reset) = 140 over 30s.
    assert abs(r - (140.0 / 30.0)) < 1e-9, r
    print(f"[ok] rate() handles counter reset = {r:.3f}/s (never negative)")


def demo_histogram_quantile() -> None:
    """Server-side p50/p99 from cumulative buckets, and why you can't avg them."""
    reg = Registry()
    h = reg.histogram("http_request_duration_seconds",
                      buckets=[0.1, 0.2, 0.5, 1.0])
    # 100 observations: mostly fast, a fat tail.
    for _ in range(50):
        h.observe(0.05)          # <=0.1
    for _ in range(30):
        h.observe(0.15)          # <=0.2
    for _ in range(15):
        h.observe(0.4)           # <=0.5
    for _ in range(5):
        h.observe(0.9)           # <=1.0  (the slow tail)
    snap = h.collect()
    base = 'http_request_duration_seconds_bucket'
    pairs = [
        (0.1, snap[f'{base}{{le="0.1"}}']),
        (0.2, snap[f'{base}{{le="0.2"}}']),
        (0.5, snap[f'{base}{{le="0.5"}}']),
        (1.0, snap[f'{base}{{le="1"}}']),
        (float("inf"), snap[f'{base}{{le="+Inf"}}']),
    ]
    p50 = histogram_quantile(0.50, pairs)
    p99 = histogram_quantile(0.99, pairs)
    # p50 falls in the 0.1..0.2 bucket; p99 in the 0.5..1.0 tail bucket.
    assert 0.1 <= p50 <= 0.2, p50
    assert 0.5 <= p99 <= 1.0, p99
    assert p99 > p50
    print(f"[ok] histogram_quantile: p50={p50:.3f}s p99={p99:.3f}s (tail > median)")


def demo_aggregate_before_quantile() -> None:
    """The 50-pods question: SUM buckets across instances, THEN quantile."""
    # Two instances, same buckets. You must add the bucket counts by le first.
    inst_a = [(0.1, 8), (0.2, 10), (0.5, 10), (1.0, 10), (float("inf"), 10)]
    inst_b = [(0.1, 0), (0.2, 2), (0.5, 6), (1.0, 20), (float("inf"), 20)]
    merged = [(le, a + b) for (le, a), (_, b) in zip(inst_a, inst_b)]
    p90_correct = histogram_quantile(0.90, merged)
    # Averaging each instance's p90 would be mathematically wrong; we just show
    # the aggregated quantile is well-defined and lands in the tail.
    assert p90_correct > 0.2, p90_correct
    print(f"[ok] aggregate buckets across instances first: p90={p90_correct:.3f}s")


def demo_red_error_alert() -> None:
    """RED 'Errors' ratio crossing an SLO threshold — the classic alert."""
    reg = Registry()
    reqs = reg.counter("http_requests_total")
    for _ in range(995):
        reqs.inc(status="200")
    for _ in range(5):
        reqs.inc(status="500")
    snap = reg.snapshot()
    total = sum(v for k, v in snap.items() if k.startswith("http_requests_total"))
    errs = snap.get('http_requests_total{status="500"}', 0.0)
    ratio = error_ratio(total, errs)
    slo_budget = 0.01  # 99% success target
    firing = ratio > slo_budget
    assert abs(ratio - 0.005) < 1e-9, ratio
    assert not firing                    # 0.5% < 1% budget -> healthy
    print(f"[ok] RED error ratio = {ratio:.3%} (SLO budget {slo_budget:.0%}) firing={firing}")


def demo_exposition_format() -> None:
    """A scrape returns plaintext; the server parses it. Prove it renders."""
    reg = Registry()
    g = reg.gauge("queue_depth")
    g.set(7, queue="orders")
    text = reg.expose()
    assert 'queue_depth{queue="orders"} 7' in text
    print("[ok] exposition text:", text.replace("\n", " | "))


def main() -> None:
    demo_data_model()
    demo_scrape_and_rate()
    demo_counter_reset()
    demo_histogram_quantile()
    demo_aggregate_before_quantile()
    demo_red_error_alert()
    demo_exposition_format()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - Real Prometheus is a Go server that discovers targets (K8s/Consul/EC2/file),
#   scrapes their HTTP /metrics over the network on scrape_interval, and stores
#   samples in a real on-disk TSDB (WAL + 2h blocks + compaction + label index).
#   Here everything is one process and "scrape" is a method call.
# - rate() in real PromQL also EXTRAPOLATES to the window edges and needs >=2
#   samples in the window; our version is the exact-endpoints simplification but
#   keeps the crucial counter-reset handling.
# - histogram_quantile assumes linear distribution WITHIN a bucket (so accuracy
#   depends on bucket choice) — same assumption we model. Native histograms (new)
#   change this with exponential buckets.
# - HA/long-term storage is external: a single Prometheus is one node. Thanos/
#   Cortex/Mimir/VictoriaMetrics add object storage, dedup, and global query.

# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Prometheus PULLS: it scrapes HTTP /metrics on a schedule, which gives it the
#   `up` liveness signal and target discovery for free; short-lived jobs are the
#   exception (Pushgateway). A series = metric NAME + LABELS; every distinct
#   label set is its own series.
# - Four types: counter (rate it, never graph raw), gauge (graph directly),
#   histogram (server-side, AGGREGATABLE quantiles from cumulative buckets),
#   summary (client-side quantiles, NOT aggregatable). Default to histograms.
# - You cannot average quantiles: to get p99 across N instances, sum the bucket
#   rates by `le` and THEN histogram_quantile. rate() must handle counter resets.
# - The #1 anti-pattern is HIGH-CARDINALITY labels (user_id, request_id, raw
#   paths): each value is a new series and Prometheus keeps active series in
#   memory — the classic OOM. Watch prometheus_tsdb_head_series.
# - RED (Rate/Errors/Duration) finds user pain; USE (Utilization/Saturation/
#   Errors) localizes the cause. Alert on symptoms with `for:`; group in
#   Alertmanager; every alert links a runbook.
# - A single Prometheus has bounded local retention; global/HA/long-term needs
#   Thanos/Cortex/Mimir/VictoriaMetrics.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Prometheus docs, "Metric Types" — the exact semantics of counter,
#   gauge, histogram, and summary you instrument with —
#   https://prometheus.io/docs/concepts/metric_types/
# - Prometheus docs, "Histograms and summaries" — bucket choice and
#   how histogram_quantile() estimates p99 server-side —
#   https://prometheus.io/docs/practices/histograms/
# - Google SRE Book, "Monitoring Distributed Systems" — the four
#   golden signals that RED formalizes —
#   https://sre.google/sre-book/monitoring-distributed-systems/
# - Brendan Gregg, "The USE Method" — utilization/saturation/errors
#   per resource, the counterpart to RED —
#   https://www.brendangregg.com/usemethod.html
# =============================================================================
