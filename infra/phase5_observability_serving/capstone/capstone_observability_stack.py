"""
=============================================================================
CAPSTONE — Observability Stack (one incident, from alert to rollback)
=============================================================================

Probed at: Google/SRE, Datadog, Uber, Stripe, DoorDash, Grafana Labs, Netflix.

Phase 5 taught five layers — Prometheus (day 14), Grafana + SLO burn-rate
alerting (day 15), OpenTelemetry tracing (day 16), Envoy/service mesh (day 17),
and Kubernetes (day 18). Separately they are five tools; together they are ONE
feedback loop that detects, localizes, contains, and recovers from an incident.
This capstone runs that loop end to end on a single story: a bad deploy makes
the `payment` dependency fail, and we watch the SLO burn-rate alert fire, a
trace name the culprit span, an Envoy circuit breaker open, and a Kubernetes
control loop roll the deploy back until the error budget stops burning.

IMPORTANT — this is an IN-PROCESS SIMULATION of the MECHANISMS, not the real
systems. There is no Prometheus TSDB, no Grafana, no OTel Collector, no Envoy,
no kubelet, no network, no wall clock. Every clock is INJECTED and every claim
is backed by an assert against a hand-computed value. A real deployment adds:
pull-based HTTP scraping + a real TSDB with WAL; Alertmanager dedup/routing;
OTLP wire propagation across processes and a tail-sampling Collector; xDS config
push to sidecars and mTLS; and etcd-backed controllers reconciling real Pods.
We model just enough of each to make the loop deterministic and testable.

-----------------------------------------------------------------------------
THE LOOP (what ties the five days together)
-----------------------------------------------------------------------------
  metrics (14) ──► burn-rate alert fires (15) ──► trace names slow span (16)
        ▲                                                    │
        │                                                    ▼
  budget stops   ◄── control loop rolls back (18) ◄── breaker opens (17)
   burning (15)

Detect with metrics, page on SYMPTOMS (budget burn), localize with a trace's
CRITICAL PATH, contain at the mesh (fail fast so retries don't amplify), and
recover with reconciliation (roll the bad ReplicaSet back). Then the SLI
recovers and the budget stops burning — the loop closes.
=============================================================================
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field


# --- Injected clock ---------------------------------------------------------

class FakeClock:
    """No wall clock anywhere in this file — time is data we control, so every
    assertion is deterministic."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


# --- Layer 1 — Prometheus: registry, rate(), histogram_quantile() (day 14) ---

class Counter:
    """Monotonically increasing. You never read it raw; you rate() it."""

    def __init__(self) -> None:
        self.value = 0.0

    def inc(self, amount: float = 1.0) -> None:
        self.value += amount


class Histogram:
    """Cumulative-bucket histogram. Each bucket counts observations <= its le;
    quantiles are computed SERVER-side by histogram_quantile, never stored."""

    def __init__(self, bounds: list[float]) -> None:
        self.bounds = sorted(bounds) + [math.inf]
        self.counts = [0] * len(self.bounds)

    def observe(self, value: float) -> None:
        idx = bisect.bisect_left(self.bounds, value)
        for i in range(idx, len(self.bounds)):
            self.counts[i] += 1

    def cumulative(self) -> list[tuple[float, float]]:
        """Return [(le, cumulative_count), ...] — the exposition of a histogram."""
        return list(zip(self.bounds, (float(c) for c in self.counts)))


def rate(series: list[tuple[float, float]]) -> float:
    """Per-second average increase of a counter over its samples, exactly like
    rate(counter[window]): (increase) / (t_last - t_first). Handles COUNTER
    RESETS — a drop means the process restarted, so the post-reset value is
    added as new increase and the rate never goes negative."""
    if len(series) < 2:
        return 0.0
    total, prev = 0.0, series[0][1]
    for _, v in series[1:]:
        total += v if v < prev else v - prev
        prev = v
    elapsed = series[-1][0] - series[0][0]
    return total / elapsed if elapsed > 0 else 0.0


def histogram_quantile(q: float, buckets: list[tuple[float, float]]) -> float:
    """Interpolate the q-quantile from cumulative (le, count) buckets. You
    CANNOT average quantiles — to get p99 across N pods you sum the per-bucket
    counts by le first, THEN call this."""
    buckets = sorted(buckets, key=lambda b: b[0])
    total = buckets[-1][1]
    if total == 0:
        return math.nan
    rank = q * total
    lower_le, lower_count = 0.0, 0.0
    for le, cum in buckets:
        if cum >= rank:
            if le == math.inf:
                return lower_le
            width = cum - lower_count
            frac = 0.0 if width == 0 else (rank - lower_count) / width
            return lower_le + (le - lower_le) * frac
        lower_le, lower_count = le, cum
    return buckets[-1][0]


# --- Layer 2 — Grafana: SLO, error budget, multi-window burn-rate (day 15) ---

@dataclass
class Bucket:
    """One minute of traffic, timestamped at the END of the minute (t seconds)."""
    t: float
    total: int
    errors: int


def window_error_ratio(buckets: list[Bucket], now: float, window: float) -> float:
    """Error ratio over the (now-window, now] window — the SLI over that span."""
    lo = now - window
    tot = err = 0
    for b in buckets:
        if lo < b.t <= now:
            tot += b.total
            err += b.errors
    return 0.0 if tot == 0 else err / tot


class MultiWindowBurnAlert:
    """The Google SRE workbook fast-burn page: fire ONLY when burn_rate >= 14.4
    over BOTH a long (significance) window AND a short (reset) window. The long
    window kills false positives from one bad scrape; the short window makes the
    page clear fast once you fix it. burn_rate = observed_error_ratio / budget."""

    def __init__(self, slo: float, threshold: float = 14.4,
                 long_window: float = 3600, short_window: float = 300) -> None:
        self.budget = 1.0 - slo          # 99.9% -> 0.001
        self.threshold = threshold
        self.long_window = long_window
        self.short_window = short_window

    def burn(self, buckets: list[Bucket], now: float, window: float) -> float:
        return window_error_ratio(buckets, now, window) / self.budget

    def fires(self, buckets: list[Bucket], now: float) -> bool:
        long_hot = self.burn(buckets, now, self.long_window) >= self.threshold
        short_hot = self.burn(buckets, now, self.short_window) >= self.threshold
        return long_hot and short_hot   # the AND is the whole trick


# --- Layer 3 — OpenTelemetry: spans, W3C traceparent, critical path (day 16) --

@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start

    def traceparent(self, sampled: bool = True) -> str:
        """W3C: 00-<32hex trace_id>-<16hex span_id>-<2hex flags>. The low flag
        bit is SAMPLED, so every downstream service agrees to record."""
        flags = "01" if sampled else "00"
        return f"00-{self.trace_id}-{self.span_id}-{flags}"


def child_from_traceparent(header: str, span_id: str, name: str,
                           start: float, end: float) -> Span:
    """Extract a parent context from a traceparent header and make a child span —
    this is what turns per-process spans into ONE distributed trace."""
    version, trace_id, parent_span_id, flags = header.split("-")
    return Span(trace_id, span_id, parent_span_id, name, start, end)


def critical_path(spans: list[Span]) -> list[Span]:
    """The chain of spans that actually GATED the request's completion: from the
    root, follow the child that finishes LAST at each level. Two children in
    parallel cost only the longer one, so only this chain limits latency."""
    children: dict[str, list[Span]] = {}
    root = None
    for s in spans:
        if s.parent_span_id is None:
            root = s
        else:
            children.setdefault(s.parent_span_id, []).append(s)
    path, node = [], root
    while node is not None:
        path.append(node)
        kids = children.get(node.span_id, [])
        node = max(kids, key=lambda c: c.end) if kids else None
    return path


def exclusive_time(span: Span, path: list[Span]) -> float:
    """A span's own time on the critical path (its duration minus the critical
    child it waited on). The culprit is the path span with the most of it —
    optimizing anything else does nothing for user latency."""
    on_path = {id(s) for s in path}
    child = next((s for s in path if s.parent_span_id == span.span_id
                  and id(s) in on_path), None)
    return span.duration - (child.duration if child else 0.0)


# --- Layer 4 — Envoy: retry budget + circuit breaker (day 17) -----------------

class FailingDependency:
    """A downstream that is currently down (the bad deploy). It counts every
    attempt that actually reaches it — that count is our 'load' meter."""

    def __init__(self, up: bool = False) -> None:
        self.up = up
        self.calls = 0

    def call(self) -> bool:
        self.calls += 1
        if not self.up:
            raise RuntimeError("dependency down")
        return True


def naive_retry_load(dep: FailingDependency, requests: int, max_retries: int) -> int:
    """No budget: every request retries max_retries times, so N requests become
    N*(1+max_retries) attempts against an already-sick upstream — amplification."""
    for _ in range(requests):
        for _attempt in range(1 + max_retries):
            try:
                dep.call()
                break
            except RuntimeError:
                continue
    return dep.calls


def budgeted_retry_load(dep: FailingDependency, requests: int,
                        max_retries: int, budget_ratio: float) -> int:
    """A retry BUDGET caps total retries at budget_ratio * requests, so retrying
    can't multiply load without bound — the fix for the amplification above."""
    budget = int(requests * budget_ratio)
    used = 0
    for _ in range(requests):
        ok = _try(dep)
        retries = 0
        while not ok and retries < max_retries and used < budget:
            used += 1
            retries += 1
            ok = _try(dep)
    return dep.calls


def _try(dep: FailingDependency) -> bool:
    try:
        return dep.call()
    except RuntimeError:
        return False


class CircuitBreaker:
    """CLOSED -> OPEN after N consecutive failures (fail fast, shed load); after
    a cooldown -> HALF_OPEN (allow one probe); probe succeeds -> CLOSED, probe
    fails -> OPEN again. Injected clock, so transitions are deterministic."""

    def __init__(self, clock: FakeClock, threshold: int = 5,
                 cooldown: float = 30.0) -> None:
        self.clock = clock
        self.threshold = threshold
        self.cooldown = cooldown
        self.state = "CLOSED"
        self.consecutive = 0
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.state == "OPEN":
            if self.clock.now() - (self.opened_at or 0) >= self.cooldown:
                self.state = "HALF_OPEN"   # let one probe through
                return True
            return False                   # fail fast: no call to the dependency
        return True                        # CLOSED or HALF_OPEN

    def record(self, ok: bool) -> None:
        if ok:
            self.state = "CLOSED"
            self.consecutive = 0
            self.opened_at = None
        else:
            self.consecutive += 1
            if self.state == "HALF_OPEN" or self.consecutive >= self.threshold:
                self.state = "OPEN"
                self.opened_at = self.clock.now()


def breaker_shed_load(dep: FailingDependency, breaker: CircuitBreaker,
                      requests: int) -> int:
    """Route requests through the breaker. Once it opens, requests fail fast and
    never touch the dependency — load is shed instead of amplified."""
    for _ in range(requests):
        if not breaker.allow():
            continue                       # shed: no dependency call
        breaker.record(_try(dep))
    return dep.calls


# --- Layer 5 — Kubernetes: reconciliation + readiness-gated rollout (day 18) --

class ReplicaSet:
    """A ReplicaSet whose pods become ready only if it is HEALTHY. The bad
    deploy's pods never pass their readiness probe (healthy=False)."""

    def __init__(self, name: str, healthy: bool) -> None:
        self.name = name
        self.healthy = healthy
        self.replicas = 0
        self.ready = 0

    def scale(self, n: int) -> None:
        self.replicas = n
        self._reconcile()

    def _reconcile(self) -> None:
        # kubelet readiness probes: only a healthy RS's pods report ready.
        self.ready = self.replicas if self.healthy else 0


def rolling_update(old: ReplicaSet, new: ReplicaSet, desired: int,
                   clock: FakeClock, progress_deadline: float) -> str:
    """Reconcile toward desired, gating on readiness: scale the new RS up and
    only cut over when its pods pass readiness. If the new pods never become
    ready before progress_deadline, ROLL BACK to the old RS (scale new to 0)."""
    old.scale(desired)                     # stable baseline, healthy -> ready
    start = clock.now()
    while True:
        new.scale(desired)                 # try to bring the new version up
        if new.ready == desired:
            old.scale(0)                   # success: shift all traffic to new
            return "rolled_out"
        if clock.now() - start >= progress_deadline:
            new.scale(0)                   # rollback: kill the bad ReplicaSet
            old.scale(desired)             # keep the last-known-good serving
            return "rolled_back"
        clock.advance(10)                  # next reconcile tick


# =============================================================================
# Demos — every printed claim is backed by an assert
# =============================================================================

def demo_metrics() -> None:
    print("Demo 1: rate() over a scrape series and p99 via histogram_quantile()")
    # A counter scraped every 15s. increase = 1600-1000 = 600 over 60s -> 10/s.
    series = [(0, 1000.0), (15, 1150.0), (30, 1300.0), (45, 1450.0), (60, 1600.0)]
    assert rate(series) == 10.0, rate(series)

    # p99 from cumulative buckets. total=1000, rank=0.99*1000=990. 990 falls in
    # bucket le=1.0 (cum 1000); lower le=0.5 (cum 980). Interpolate:
    #   0.5 + (1.0-0.5) * (990-980)/(1000-980) = 0.5 + 0.5*0.5 = 0.75s.
    h = Histogram([0.1, 0.5, 1.0])
    for value, n in [(0.05, 600), (0.4, 380), (0.9, 20)]:
        for _ in range(n):
            h.observe(value)
    p99 = histogram_quantile(0.99, h.cumulative())
    assert abs(p99 - 0.75) < 1e-9, p99
    print(f"  rate={rate(series)} req/s (hand-computed 10.0); "
          f"p99={p99}s (hand-computed 0.75)")


def demo_burn_rate_alert() -> None:
    print("Demo 2: multi-window burn-rate FIRES on a real burn, SILENT on a blip")
    alert = MultiWindowBurnAlert(slo=0.999)     # budget = 0.001

    # FAST BURN: every minute of the last hour errors at 2%. burn = 0.02/0.001
    # = 20 over BOTH the 1h and 5m windows -> fires.
    fast = [Bucket(t=(i + 1) * 60, total=1000, errors=20) for i in range(60)]
    assert abs(alert.burn(fast, 3600, 3600) - 20.0) < 1e-9
    assert abs(alert.burn(fast, 3600, 300) - 20.0) < 1e-9
    assert alert.fires(fast, now=3600) is True

    # BRIEF BLIP: clean for 55 min, then 3% errors for 5 min. Short window is hot
    # (burn 30) but the long window is diluted (150/60000 = 0.25% -> burn 2.5),
    # so the AND fails -> NO page (the short-only spike self-heals).
    blip = [Bucket(t=(i + 1) * 60, total=1000, errors=(30 if i >= 55 else 0))
            for i in range(60)]
    assert abs(alert.burn(blip, 3600, 300) - 30.0) < 1e-9    # short window hot
    assert abs(alert.burn(blip, 3600, 3600) - 2.5) < 1e-9    # long window cold
    assert alert.fires(blip, now=3600) is False
    print("  fast burn (2% for 1h): fires=True; brief 5m blip: fires=False")


def demo_trace_critical_path() -> None:
    print("Demo 3: rebuild a distributed trace and find the critical-path culprit")
    tid = "4bf92f3577b34da6a3ce929d0e0e4736"
    # gateway (root) -> checkout -> {inventory (fast), payment (SLOW)}.
    gateway = Span(tid, "00f067aa0ba902b7", None, "gateway", 0, 300)
    # payment is a CHILD assembled by extracting the parent's traceparent header,
    # proving cross-service context propagation stitched the trace together.
    checkout = child_from_traceparent(gateway.traceparent(), "a1a1a1a1a1a1a1a1",
                                      "checkout", 40, 295)
    inventory = child_from_traceparent(checkout.traceparent(), "b2b2b2b2b2b2b2b2",
                                       "inventory", 45, 80)
    payment = child_from_traceparent(checkout.traceparent(), "c3c3c3c3c3c3c3c3",
                                     "payment", 80, 290)
    spans = [payment, inventory, gateway, checkout]     # arrive out of order

    assert checkout.trace_id == gateway.trace_id, "propagation kept one trace_id"
    assert payment.parent_span_id == checkout.span_id, "payment parented correctly"

    path = critical_path(spans)
    assert [s.name for s in path] == ["gateway", "checkout", "payment"], \
        [s.name for s in path]
    # Exclusive time: gateway 300-255=45, checkout 255-210=45, payment 210 (leaf).
    culprit = max(path, key=lambda s: exclusive_time(s, path))
    assert culprit.name == "payment", culprit.name
    assert exclusive_time(payment, path) == 210.0
    print("  critical path gateway->checkout->payment; culprit=payment (210ms)")


def demo_retry_amplification() -> None:
    print("Demo 4a: naive retries AMPLIFY load; a retry budget caps it")
    # 100 requests, 2 retries each, dependency down -> 100*(1+2) = 300 attempts.
    naive = naive_retry_load(FailingDependency(), requests=100, max_retries=2)
    assert naive == 300, naive
    assert naive / 100 == 3.0, "3x amplification against a failing dependency"

    # Same load with a 10% retry budget: 100 initial + min(retries, 10) = 110.
    budgeted = budgeted_retry_load(FailingDependency(), requests=100,
                                   max_retries=2, budget_ratio=0.10)
    assert budgeted == 110, budgeted
    assert budgeted / 100 == 1.1, "budget caps amplification at 1.1x"
    print(f"  naive={naive} attempts (3.0x); budgeted={budgeted} attempts (1.1x)")


def demo_circuit_breaker() -> None:
    print("Demo 4b: circuit breaker sheds load and cycles CLOSED->OPEN->HALF->CLOSED")
    clock = FakeClock()
    dep = FailingDependency()
    breaker = CircuitBreaker(clock, threshold=5, cooldown=30)
    # 100 requests: the first 5 fail and open the breaker; the other 95 fail fast
    # and never reach the dependency -> only 5 attempts land instead of 100.
    landed = breaker_shed_load(dep, breaker, requests=100)
    assert landed == 5, landed
    assert breaker.state == "OPEN"
    print(f"  100 requests -> only {landed} reached the dependency; breaker OPEN")

    # Full state cycle on an injected clock.
    clock2 = FakeClock()
    br = CircuitBreaker(clock2, threshold=3, cooldown=30)
    assert br.state == "CLOSED"
    for _ in range(3):
        assert br.allow() is True
        br.record(False)
    assert br.state == "OPEN"
    assert br.allow() is False, "within cooldown -> stays OPEN, fails fast"
    clock2.advance(30)
    assert br.allow() is True and br.state == "HALF_OPEN", "cooldown -> HALF_OPEN"
    br.record(True)                                     # probe succeeds
    assert br.state == "CLOSED", "recovered -> CLOSED"
    print("  transitions CLOSED->OPEN->HALF_OPEN->CLOSED all asserted")


def demo_reconcile_rollback() -> None:
    print("Demo 5: reconcile self-heals, and a bad rollout is rolled back")
    # Self-heal: a healthy RS drives actual toward desired every reconcile.
    stable = ReplicaSet("stable-v1", healthy=True)
    stable.scale(3)
    assert stable.ready == 3
    stable.replicas = 2                                 # a pod dies
    stable.scale(3)                                     # next reconcile pass
    assert stable.replicas == 3 and stable.ready == 3, "recreated the dead pod"

    # Bad rollout: new pods never pass readiness -> deadline exceeded -> rollback.
    clock = FakeClock()
    old = ReplicaSet("payment-v1", healthy=True)
    new = ReplicaSet("payment-v2", healthy=False)       # the bad deploy
    result = rolling_update(old, new, desired=3, clock=clock, progress_deadline=30)
    assert result == "rolled_back", result
    assert new.replicas == 0, "bad ReplicaSet scaled to zero"
    assert old.replicas == 3 and old.ready == 3, "last-known-good kept serving"
    print("  new pods never ready -> rolled back; payment-v1 keeps 3/3 serving")


def demo_incident_end_to_end() -> None:
    print("Demo 6: the full loop — alert -> trace -> breaker -> rollback -> recovery")
    clock = FakeClock()
    alert = MultiWindowBurnAlert(slo=0.999)

    # 1. The bad deploy erupts: 2% errors across the last hour -> the page fires.
    incident = [Bucket(t=(i + 1) * 60, total=1000, errors=20) for i in range(60)]
    assert alert.fires(incident, now=3600) is True, "burn-rate page fires"

    # 2. Grab an exemplar trace off the spike; the critical path names payment.
    tid = "4bf92f3577b34da6a3ce929d0e0e4736"
    gw = Span(tid, "00f067aa0ba902b7", None, "gateway", 0, 300)
    co = child_from_traceparent(gw.traceparent(), "a1a1a1a1a1a1a1a1", "checkout", 40, 295)
    pay = child_from_traceparent(co.traceparent(), "c3c3c3c3c3c3c3c3", "payment", 80, 290)
    path = critical_path([gw, co, pay])
    culprit = max(path, key=lambda s: exclusive_time(s, path)).name
    assert culprit == "payment", culprit

    # 3. The payment sidecar's breaker opens, shedding load off the sick upstream.
    dep = FailingDependency(up=False)
    breaker = CircuitBreaker(clock, threshold=5, cooldown=30)
    breaker_shed_load(dep, breaker, requests=100)
    assert breaker.state == "OPEN" and dep.calls == 5, "breaker contained the blast"

    # 4. The control loop rolls the bad ReplicaSet back to the last-known-good.
    old = ReplicaSet(f"{culprit}-v1", healthy=True)
    new = ReplicaSet(f"{culprit}-v2", healthy=False)
    assert rolling_update(old, new, 3, clock, 30) == "rolled_back"

    # 5. With v1 serving again, the new window is clean -> the budget stops burning.
    recovered = [Bucket(t=(i + 1) * 60, total=1000, errors=0) for i in range(60)]
    assert alert.fires(recovered, now=3600) is False, "budget stops burning"

    final = {
        "alert_fired": True,
        "culprit_span": culprit,
        "breaker_state": breaker.state,
        "rolled_back_to": old.name,
        "serving_ready": old.ready,
        "still_paging": alert.fires(recovered, now=3600),
    }
    assert final == {
        "alert_fired": True,
        "culprit_span": "payment",
        "breaker_state": "OPEN",
        "rolled_back_to": "payment-v1",
        "serving_ready": 3,
        "still_paging": False,
    }, final
    print(f"  {final}")


def main() -> None:
    demo_metrics()
    print()
    demo_burn_rate_alert()
    print()
    demo_trace_critical_path()
    print()
    demo_retry_amplification()
    print()
    demo_circuit_breaker()
    print()
    demo_reconcile_rollback()
    print()
    demo_incident_end_to_end()
    print("\nCapstone passed: metrics -> burn-rate page -> trace critical path -> "
          "breaker containment -> reconcile rollback -> budget recovery, all proven.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - rate() turns a raw counter into a per-second signal and handles resets;
#   p99 comes from histogram_quantile over cumulative buckets — you sum buckets
#   by le across instances, never average per-pod quantiles.
# - Page on SYMPTOMS: a multi-window burn-rate alert ANDs a long window (few
#   false positives) with a short window (fast reset), so a real burn fires and
#   a brief blip that only trips the short window stays silent.
# - A distributed trace is stitched by W3C traceparent propagation; the CRITICAL
#   PATH (the span chain that gates completion) names the culprit — optimizing an
#   off-path span does nothing for latency.
# - Naive retries AMPLIFY load against a failing dependency (3x here); a retry
#   budget caps it and an opening circuit breaker sheds load, cycling
#   CLOSED -> OPEN -> HALF_OPEN -> CLOSED as the dependency recovers.
# - Kubernetes is reconciliation: a readiness-GATED rollout that never sees ready
#   pods rolls back to the last-known-good instead of shipping a broken deploy.
# - The five layers are one feedback loop: detect (metrics) -> page (budget) ->
#   localize (trace) -> contain (mesh) -> recover (control loop) -> budget stops
#   burning. Owning the loop, not any one tool, is the senior answer.
# =============================================================================
