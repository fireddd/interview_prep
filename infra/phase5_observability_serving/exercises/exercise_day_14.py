"""
Exercise — Day 14: Prometheus (metrics, PromQL, RED/USE)

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Prometheus is PULL-based. What's the operational advantage over push, and
    what does it need to work (hint: what pages you when it stops)?
Q2. Counter vs gauge — which can decrease, and how do you query a counter to get
    a per-second rate?
Q3. Why must you compute rate() BEFORE histogram_quantile() (and never average
    pre-computed percentiles across instances)?
Q4. WHEN NOT to use Prometheus: name a workload it's the wrong tool for and what
    you'd use instead.
Q5. WHAT TO MONITOR with the RED method for a request-serving service?

--- ANSWERS ---
A1. Pull: the monitoring system controls scrape cadence, discovers targets via
    service discovery, and a target being DOWN is itself a signal (up == 0). It
    needs network reachability to /metrics and a target list. Alert on `up == 0`.
A2. A counter only goes up (monotonic) and resets to 0 on process restart; a gauge
    goes up and down. Rate of a counter: rate(http_requests_total[5m]).
A3. rate() must run on the raw counter to handle resets and give per-second values
    per series; quantiles are non-linear so averaging percentiles is meaningless —
    aggregate the histogram BUCKETS, then take the quantile.
A4. High-cardinality event data (per-user/per-request ids), request-level logging,
    or long-term/high-resolution storage. Use logs/traces (Loki/OTel) for events
    and Thanos/Cortex/VictoriaMetrics/Mimir for long-term metric storage.
A5. Rate (req/s), Errors (error ratio / 5xx rate), Duration (p50/p99 latency).

=============================================================================
TASK: implement `rate_per_sec` (counter with reset handling) and `p_quantile`
(from histogram buckets). Fill the stubs, then run — tests() must pass.
=============================================================================
"""
from __future__ import annotations


def rate_per_sec(samples: list[tuple[float, float]]) -> float:
    """Per-second rate of a monotonic counter over [(t, value), ...].

    Handle a RESET: if value drops (process restart), treat the drop as the
    counter continuing from 0 (add the post-reset value as the increment).
    Return total_increase / time_span (0.0 if <2 samples or zero span).
    """
    # TODO(you): implement, summing increments and dividing by elapsed time.
    raise NotImplementedError


def p_quantile(q: float, buckets: list[tuple[float, float]]) -> float:
    """Estimate the q-quantile from cumulative histogram buckets.

    buckets: [(le, cumulative_count), ...] sorted by le (upper bound). Return the
    smallest `le` whose cumulative count >= q * total_count.
    """
    # TODO(you): implement the standard histogram_quantile bucket walk.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================
def _rate_per_sec(samples):
    if len(samples) < 2:
        return 0.0
    total = 0.0
    for (t0, v0), (t1, v1) in zip(samples, samples[1:]):
        total += (v1 - v0) if v1 >= v0 else v1   # reset -> count from 0
    span = samples[-1][0] - samples[0][0]
    return total / span if span > 0 else 0.0


def _p_quantile(q, buckets):
    if not buckets:
        return 0.0
    total = buckets[-1][1]
    if total <= 0:
        return 0.0
    threshold = q * total
    for le, count in buckets:
        if count >= threshold:
            return le
    return buckets[-1][0]


# =============================================================================
# TESTS — validate the reference; the harness runs this to exit 0. Swap in your
# own rate_per_sec/p_quantile above to check your work against these asserts.
# =============================================================================
def tests() -> None:
    # 0->100 over 10s = 10/s
    assert _rate_per_sec([(0.0, 0.0), (10.0, 100.0)]) == 10.0
    # reset: 0->80 (t=0..4), restart 0->20 (t=4..10): 80+20=100 over 10s = 10/s
    assert abs(_rate_per_sec([(0.0, 0.0), (4.0, 80.0), (10.0, 20.0)]) - 10.0) < 1e-9
    assert _rate_per_sec([(1.0, 5.0)]) == 0.0

    buckets = [(0.1, 0), (0.5, 50), (1.0, 90), (2.0, 100)]
    assert _p_quantile(0.5, buckets) == 0.5    # median falls in the 0.5 bucket
    assert _p_quantile(0.95, buckets) == 2.0   # p95 in the top bucket
    assert _p_quantile(0.5, []) == 0.0

    # If you implemented the stubs, check them against the reference too.
    for fn_user, fn_ref, arg in [
        (rate_per_sec, _rate_per_sec, ([(0.0, 0.0), (10.0, 100.0)],)),
    ]:
        try:
            assert fn_user(*arg) == fn_ref(*arg)
        except NotImplementedError:
            pass  # stub not filled in yet — that's fine


if __name__ == "__main__":
    tests()
    print("All tests passed.")
