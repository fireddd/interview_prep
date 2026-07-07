# Recall — Phase 5: Observability & Serving

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track infra/phase5_observability_serving`.

## Day 14 — Prometheus: pull-based metrics, TSDB, PromQL, RED & USE
- Q: Why does Prometheus PULL, and when is pull a problem?
  A: Pull gives the server control of the schedule, a natural `up` liveness
     signal for free, easy target discovery (K8s/Consul/EC2), and no client-side
     backpressure. It struggles with short-lived batch jobs that die before a
     scrape (→ Pushgateway) and targets behind a NAT/firewall it can't reach.
- Q: Histogram vs summary — what's the key difference and which do you default to?
  A: Histogram = cumulative buckets; quantiles computed SERVER-side via
     histogram_quantile and AGGREGATABLE across instances, but buckets are fixed
     at instrumentation time. Summary = φ-quantiles computed CLIENT-side, cheaper
     to query but NOT aggregatable and you can't re-pick quantiles later. Default
     to histograms.
- Q: You need p99 latency across 50 pods — can you average each pod's p99? What
     do you do instead?
  A: No — you cannot average quantiles. Sum the per-bucket RATES across pods by
     `le`, THEN call histogram_quantile on the merged buckets. That requirement
     is exactly why you need histograms (aggregatable), not summaries.
- Q: What must rate() handle that a naive delta wouldn't, and why?
  A: COUNTER RESETS. A counter resets to 0 on process restart, so a raw
     (last - first) would go negative. rate() treats any drop as a reset and adds
     the pre-reset increase back, so the rate is never negative — the single most
     misunderstood PromQL function.
- Q: What's the #1 way to OOM a Prometheus, and how do you catch it early?
  A: HIGH-CARDINALITY labels — putting user_id, request_id, email, or a raw
     path/timestamp in a label. Each distinct value is a whole new time series,
     and Prometheus keeps every active series in memory. Watch
     prometheus_tsdb_head_series; per-request data belongs in logs/traces, not
     metrics.
- Q: RED vs USE — what does each tell you and when do you use them together?
  A: RED (Rate / Errors / Duration) is the REQUEST view — user-facing symptoms.
     USE (Utilization / Saturation / Errors) is the RESOURCE view. Use RED to
     detect user pain, then USE to localize the cause (which resource is the
     bottleneck).

## Day 15 — Grafana, SLOs & error budgets, multi-window burn-rate alerting
- Q: What is an error budget and how does it change how you operate?
  A: Budget = 1 - SLO: the allowed unreliability over a window (99.9%/30d ≈ 43
     min). It's a budget you SPEND — ship fast while it remains, freeze risky
     changes when it's exhausted. It turns "how reliable?" from an argument into
     a number product and SRE both agreed on.
- Q: Define burn rate and interpret 1x vs 14.4x.
  A: burn_rate = observed_error_ratio / error_budget — a multiplier for how fast
     you're consuming the budget. 1 = you'll exactly exhaust the budget at the
     window's end. 14.4 over 1h = you'd burn 2% of a 30-day budget in a single
     hour (e.g. 1.4% errors against a 0.1% budget).
- Q: Why multi-window multi-burn-rate instead of a single threshold?
  A: A single threshold is either too noisy (fast reset but false pages) or too
     slow (significant but misses fast outages). You AND a LONG window (statistical
     significance → few false positives) with a SHORT window (fast RESET once
     fixed). Different burn rates map to page (14.4/1h) vs ticket (3/6h).
- Q: The alert fired at burn 14.4 over 1h, but the short 5m window is already back
     to normal — do you page?
  A: No. The rule requires BOTH the long AND short window over threshold. The
     short window clearing means the incident is over; that's the whole point of
     the short reset window — it prevents a lingering 3am page after recovery.
- Q: Your on-call is drowning in pages — how do you fix it, and what do you page
     on instead?
  A: Audit for non-actionable and CAUSE-based alerts (e.g. "CPU > 80%") and
     convert them to dashboards or tickets. Page on SYMPTOMS / SLO burn-rate. Add
     `for:` to require sustained breach, group by incident (one page per outage),
     and measure page volume + actionable-ratio every rotation.

## Day 16 — OpenTelemetry & distributed tracing: spans, propagation, sampling
- Q: What makes a trace "distributed" — how does it stay connected across
     services?
  A: Context PROPAGATION. Each service injects the current trace_id + span_id +
     sampled flag into outbound headers (the W3C `traceparent`); the callee
     extracts them and parents its span. All spans share the trace_id, forming a
     tree. Forget to forward the header and the trace SPLITS — partial traces are
     a real bug.
- Q: Head vs tail sampling — the trade-off and when each?
  A: HEAD: decide at the root before the trace runs (cheap, uniform) — but you
     can't preferentially keep errors/slow traces since the outcome is unknown.
     TAIL: buffer ALL spans of a trace in the Collector and decide after it
     finishes — keep all errors/slow, sample the rest. Costs memory and needs a
     Collector grouping spans by trace_id.
- Q: You optimized the DB span but latency didn't improve — why?
  A: The DB span wasn't on the CRITICAL PATH: it ran in parallel with a longer
     sibling. Only shortening the critical path (the timing-limiting chain of
     spans) reduces user-visible latency; optimizing a parallel span that
     finishes earlier does nothing.
- Q: Metrics said p99 doubled — how do the three pillars correlate to find why?
  A: A metric EXEMPLAR carries a trace_id attached to the histogram bucket on the
     spike → jump to that representative slow trace → find the span on the
     critical path that grew → open that span's LOGS (they share trace_id +
     span_id). One id ties metrics, traces, and logs together — that linkage is
     the payoff.
- Q: What is baggage and its risk?
  A: App-level key/values propagated across the whole trace (e.g. tenant_id) via
     a separate `baggage` header. Risk: it rides EVERY hop and header, so large or
     sensitive baggage costs bandwidth and can leak — keep it tiny.

## Day 17 — Envoy & the service mesh: sidecars, resilience, mTLS
- Q: Data plane vs control plane in a service mesh?
  A: The DATA PLANE is the fleet of Envoy SIDECARS that actually carry request
     traffic. The CONTROL PLANE (e.g. Istiod) configures them via xDS APIs —
     routes, LB policy, retries, certs — and touches NO request bytes. Separating
     the two is the core mesh idea.
- Q: Circuit breaking vs outlier detection — what's the difference?
  A: Circuit breaking caps in-flight load to a whole cluster (concurrent
     connections/requests/pending) and fails fast instead of queueing to death.
     Outlier detection ejects a SPECIFIC bad host from the load-balancing pool
     after N consecutive 5xx/timeouts for a cooldown — a passive health check on
     one host.
- Q: Why put resilience in a sidecar instead of a library, and what's the cost?
  A: Language-agnostic: retries/timeouts/mTLS/telemetry live in the mesh, so you
     don't re-implement them in every language and service, and you can upgrade
     policy independently of the app. Cost: extra proxy hops add latency and CPU,
     plus the mesh is another distributed system to operate — not worth it for a
     handful of services or a low-latency path.
- Q: API gateway vs service mesh — where does each sit?
  A: Gateway = NORTH-SOUTH, the edge/ingress (client ↔ system). Mesh = EAST-WEST,
     internal service-to-service traffic. Many shops run both; start with a
     gateway before adding a mesh.
- Q: Why is an expired mTLS cert a classic 3am page?
  A: In a mesh, identity (not network location) is the trust unit, and sidecars
     mutually authenticate every hop. An expired cert silently BLACKHOLES traffic
     — calls just fail with no obvious cause. Monitor cert issuance/expiry and
     xDS config push staleness.

## Day 18 — Kubernetes essentials: reconciliation, probes, autoscaling
- Q: What single idea explains most of Kubernetes, and how does it self-heal?
  A: RECONCILIATION: controllers run continuous control loops driving ACTUAL
     state toward DECLARED desired state. You don't imperatively "start 2
     servers" — you declare 5 replicas; a Pod dies, actual drops to 4, and the
     loop creates a replacement. Declarative, not imperative.
- Q: Liveness vs readiness probe — what does failing each one do?
  A: Liveness failure = the container is wedged → RESTART it. Readiness failure =
     it can't serve yet → remove it from the Service endpoints (no restart), and
     a rolling update only advances as new Pods pass readiness. Mixing them up
     (e.g. a liveness probe that restarts a slow-but-healthy app) causes outages.
- Q: request vs limit — and why was my Pod OOMKilled?
  A: request = the guaranteed reservation the scheduler uses to PLACE the Pod.
     limit = the hard cap. Exceeding the CPU limit → throttled; exceeding the
     MEMORY limit → OOMKilled. So an OOMKill means the Pod exceeded its memory
     limit; the request is just the scheduling reservation.
- Q: How does the HPA decide how many replicas to run?
  A: desired = ceil(current_replicas × current_metric / target_metric), clamped
     to [min, max], with stabilization to avoid flapping. E.g. 4 replicas at 90%
     CPU with a 50% target → ceil(4 × 90/50) = 8.
- Q: How does a rolling update achieve zero-downtime and easy rollback?
  A: A new ReplicaSet scales up while the old scales down, bounded by
     maxSurge/maxUnavailable and GATED on readiness — only ready new Pods take
     traffic and only then does the rollout advance. Rollback is just scaling the
     old ReplicaSet back up.
