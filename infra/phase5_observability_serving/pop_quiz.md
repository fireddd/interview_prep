# Pop Quiz — Infrastructure, Phase 5: Observability & Serving

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech prometheus`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Prometheus — `day_14_prometheus.py`
1. Describe the pull loop: what does Prometheus scrape, how often, and how does it find its targets?
2. How is a single time series uniquely identified, and what is one sample?
3. Name the four metric types and say when you use each.
4. Histogram vs summary — what's the key difference, and which do you default to?
5. What does `rate()` compute, and what one thing must it handle that a naive `last - first` delta wouldn't?
6. You need p99 latency across 50 pods — can you average each pod's p99? What do you write instead?
7. Contrast RED and USE — what does each tell you and how do you use them together?
8. Why does Prometheus PULL rather than push, and when is pull a problem? What's the #1 way to OOM it?

## Grafana & Alerting — `day_15_grafana_alerting.py`
1. What does Grafana actually do, and — crucially — what does it STORE?
2. Define SLI, SLO, and error budget, and how does an error budget change how a team operates?
3. Define burn rate as a formula, and interpret a burn rate of 1 vs 14.4.
4. Why use a multi-window, multi-burn-rate alert instead of a single threshold?
5. The 1h window shows burn 14.4 but the 5m short window is already back to normal — do you page? Why?
6. When is Grafana the WRONG tool, and what should you NOT page on?
7. What should you page on instead, and what belongs on a dashboard or ticket rather than a page?

## OpenTelemetry — `day_16_opentelemetry_tracing.py`
1. What is a trace vs a span, and what fields does a span carry that let spans form a tree?
2. What makes a trace "distributed," and what does the W3C `traceparent` header carry?
3. Head sampling vs tail sampling — the trade-off, and when do you use each?
4. What is the CRITICAL PATH of a request, and why is it the whole point for latency work?
5. How do the three pillars (metrics, logs, traces) correlate to find WHY p99 doubled?
6. What is baggage, and what's its risk?
7. When should tracing NOT be your tool — and what's the headline failure mode that leaves you with a broken trace?

## Envoy & Service Mesh — `day_17_envoy_service_mesh.py`
1. What is a service mesh, and what is the difference between its data plane and control plane?
2. What resilience mechanisms does an Envoy sidecar apply per upstream cluster?
3. Circuit breaking vs outlier detection — what's the difference?
4. Why do retries need a BUDGET, and what goes wrong without one?
5. What does mTLS in a mesh give you, and what's the trust unit?
6. API gateway vs service mesh — where does each sit, and when should you NOT deploy a mesh?
7. What do you monitor on a mesh, and why is an expired mTLS cert a classic 3am page?

## Kubernetes — `day_18_kubernetes.py`
1. What single idea explains most of Kubernetes, and how does it make a service self-heal?
2. Liveness vs readiness vs startup probe — what does failing each one do?
3. request vs limit — and why exactly was my Pod OOMKilled?
4. How does the HPA decide how many replicas to run? Give the formula.
5. How does a rolling update achieve zero-downtime, and how do you roll back?
6. When should you NOT run Kubernetes, and what do you use instead?
7. What do you monitor, and what does a CrashLoopBackOff or a stuck rollout tell you?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Prometheus
1. Prometheus PULLS: every `scrape_interval` (say 15s) the server GETs an HTTP
   `/metrics` endpoint on each target, parses the plain-text exposition format,
   and appends the samples to its local TSDB (2-hour blocks + a WAL for crash
   recovery). It finds targets by SERVICE DISCOVERY — Kubernetes, Consul, EC2, a
   static file — not by hand-configuring each one.
2. A time series is uniquely identified by a metric NAME plus a set of key=value
   LABELS — every distinct label combination is a SEPARATE series (e.g.
   `http_requests_total{method="GET",status="200"}` vs `...status="500"}` are two
   series). One sample is a (series, float64 value, millisecond timestamp) tuple.
3. COUNTER — monotonically increasing, only goes up (resets to 0 on restart);
   e.g. `requests_total` — never graph it raw, you `rate()` it. GAUGE — goes up
   and down (queue depth, memory bytes); graph directly. HISTOGRAM — observations
   into cumulative BUCKETS (`le=...`) plus `_sum`/`_count`; quantiles computed
   server-side and aggregatable. SUMMARY — φ-quantiles computed client-side;
   cheap to query but not aggregatable.
4. Histogram = cumulative buckets, quantiles computed SERVER-side via
   `histogram_quantile()` and AGGREGATABLE across instances, but buckets are fixed
   at instrumentation time. Summary = φ-quantiles computed CLIENT-side, cheaper to
   query but NOT aggregatable across instances and you can't re-pick a quantile
   after the fact. Default to HISTOGRAMS.
5. `rate(counter[5m])` is the per-second average increase of a counter over the
   5-minute window. The thing it must handle is COUNTER RESETS: a counter drops to
   0 on process restart, so a naive `last - first` would go negative; `rate()`
   treats any drop as a reset and adds the pre-reset increase back, so the rate is
   never negative. It's the most misunderstood PromQL function.
6. No — you cannot average quantiles. You SUM the per-bucket rates across pods by
   `le`, THEN interpolate: `histogram_quantile(0.99, sum(rate(..._bucket[5m])) by
   (le))`. Rate the buckets, sum by `le` across instances, then compute the 0.99
   quantile from the merged cumulative counts. That requirement is exactly why you
   need histograms (aggregatable), not summaries.
7. RED (Rate / Errors / Duration) is the REQUEST view — user-facing symptoms of a
   request-driven service. USE (Utilization / Saturation / Errors) is the RESOURCE
   view — where the bottleneck is. Use RED to DETECT user pain, then USE to
   LOCALIZE the cause (which resource is saturated).
8. Pull gives the server control of the schedule, a free `up` liveness signal per
   target, easy discovery, and no client-side backpressure; it struggles with
   short-lived batch jobs that die before a scrape (→ Pushgateway) and targets
   behind a NAT/firewall it can't reach. The #1 way to OOM Prometheus is
   HIGH-CARDINALITY labels — putting `user_id`, `request_id`, email, or a raw
   path/timestamp in a label, since each distinct value is a whole new in-memory
   series. Watch `prometheus_tsdb_head_series`; per-request data belongs in
   logs/traces.

## Grafana & Alerting
1. Grafana is the VISUALIZATION + ALERTING layer on top of metric/log/trace
   stores: it connects to DATA SOURCES (Prometheus, Loki, Tempo, SQL), renders
   dashboards of panels each running a query, and (unified alerting) evaluates
   rules and routes firing alerts through contact points and notification
   policies. Crucially it STORES essentially nothing but its own config — the
   metrics/logs/traces and the alert state live in the data source (Prometheus/
   Mimir/Loki/Tempo), not in Grafana.
2. SLI = Service Level INDICATOR, a measured ratio (good/total requests, or
   fraction under a latency threshold). SLO = the TARGET for that SLI over a
   window (99.9% over 30 days). ERROR BUDGET = 1 − SLO, the allowed unreliability
   (0.1% over 30 days ≈ 43 min of downtime). It's a budget you get to SPEND: ship
   fast while budget remains, freeze risky changes when it's exhausted — turning
   "how reliable?" from an argument into a number product and SRE both agreed on.
3. `burn_rate = observed_error_ratio / error_budget` — a MULTIPLIER of the
   sustainable consumption rate. Burn rate 1 means you'll exactly exhaust the
   budget at the end of the window. Burn rate 14.4 over 1h means you'd burn ~2% of
   a 30-day budget in a SINGLE hour (e.g. erroring at 1.4% against a 0.1% budget).
4. A single threshold forces a bad trade-off: tight = noisy false pages, loose =
   you miss fast outages. Multi-window ANDs a LONG window (statistical
   significance → few false positives, not one bad scrape) with a SHORT window
   (fast RESET once you fix it → no lingering page). Different burn rates map to
   urgency: 14.4 over 1h+5m = a PAGE; 3 over 6h+30m = a TICKET for a slow leak
   that would still blow the monthly budget. You alert on budget BURN, not raw
   error rate, so the page correlates with user-visible SLO risk.
5. No, you don't page. The rule requires BOTH the long AND the short window over
   threshold; the short 5m window clearing means the incident is already over.
   That's the entire purpose of the short reset window — it prevents a lingering
   3am page after recovery.
6. Grafana is the wrong tool as your STORE — it's a query/visualization layer, not
   a metrics DB, log store, or alert-dedup backend (that's Prometheus/Mimir/Loki/
   Tempo). It's also not the place for stateful event correlation, anomaly
   detection, or on-call scheduling (use PagerDuty/Opsgenie). What you should NOT
   page on: RAW resource thresholds ("CPU > 80%") — cause-based and noisy — or a
   SINGLE short window ("errors > X for 1 minute"), which pages you for one bad
   scrape.
7. Page on SYMPTOMS — SLO error-budget BURN-RATE — using a multi-window rule (a
   long significance window AND a short reset window), so the page correlates with
   user-visible risk. Cause-based signals ("CPU > 80%," per-resource saturation)
   and slow leaks belong on DASHBOARDS or as lower-urgency TICKETS, not pages. The
   dashboard every service needs shows the SLI vs the SLO line plus remaining
   error budget and a burn-down chart.

## OpenTelemetry
1. A TRACE is one end-to-end request; a SPAN is a single timed operation within
   it. A span carries a `trace_id` (shared by every span in the trace), a unique
   `span_id`, a `parent_span_id` (who called me), a name, start/end timestamps,
   plus attributes and events. The `parent_span_id` links form a TREE whose root
   is the entry point.
2. Context PROPAGATION makes it distributed: when service A calls C, A INJECTS its
   current span context into headers and C EXTRACTS it and makes its span a child,
   so all spans share the `trace_id`. The W3C `traceparent` header is
   `00-<32 hex trace_id>-<16 hex span_id>-<2 hex flags>` — version, 128-bit trace
   id, the parent span id, and flags whose low bit is the SAMPLED flag (so the
   whole trace agrees on whether it's being recorded).
3. HEAD sampling decides at the ROOT before the trace runs (e.g. keep 1%) — cheap
   and uniform, and the sampled flag propagates so all services agree, but you
   CAN'T preferentially keep the slow/errored traces because you decided before
   knowing the outcome. TAIL sampling buffers ALL spans of a trace in the
   Collector and decides AFTER it finishes — keep all errors and slow traces,
   sample the rest — but it's expensive (must hold spans until completion) and
   needs a Collector that groups by `trace_id`.
4. The critical path is the chain of span timing that actually DETERMINED the
   request's latency. Children running in PARALLEL only cost you the longer one;
   children running SERIALLY cost you the sum. The interview point: optimizing a
   span that is NOT on the critical path (it finished inside a longer sibling)
   does nothing for user latency — only shortening the critical path helps.
5. A metric alert fires (p99 up) → you find an EXEMPLAR `trace_id` attached to the
   histogram bucket on that spike → open that representative trace → identify the
   span on the CRITICAL PATH that grew → jump to that span's LOGS, which share the
   same `trace_id` + `span_id`. One id ties metrics, traces, and logs together —
   that correlation is the payoff of the three pillars.
6. Baggage is app-level key/values (e.g. `tenant_id`) propagated across the WHOLE
   trace via a separate `baggage` header. Its risk: it rides EVERY hop and header,
   so large or sensitive baggage costs bandwidth and can leak — keep it tiny.
7. Not as your PRIMARY alerting/SLO signal — traces are sampled and per-request,
   so aggregate health belongs in metrics (Prometheus RED/USE); use traces to
   DRILL IN after a metric fires. Also not for storing 100% of traces at high
   volume (cost explodes — sample), not for exact audit/billing (sampling drops
   requests), and not for a single monolith with no network hops (a profiler is
   enough). The headline failure mode: forget to forward the `traceparent` header
   on one hop and the trace SPLITS into disconnected partial traces.

## Envoy & Service Mesh
1. A service mesh deploys an Envoy L7 proxy as a SIDECAR next to every service
   instance and routes all service-to-service traffic through those proxies, so
   retries, timeouts, circuit breaking, mTLS, and observability live in the mesh
   rather than in every app. The DATA PLANE is the fleet of Envoys that actually
   carry request bytes; the CONTROL PLANE (e.g. Istiod) configures them via the
   xDS APIs — routes, LB policy, retries, certs — and touches NO request traffic.
   Separating the two is the core mesh idea.
2. Per upstream cluster, Envoy applies: TIMEOUTS and RETRIES (with budgets);
   CIRCUIT BREAKING (cap concurrent connections/requests/pending and trip when
   exceeded — fail fast instead of queueing to death); OUTLIER DETECTION (eject an
   individual bad host from the LB pool after N consecutive 5xx/timeouts, for a
   cooldown — a passive health check); LOAD BALANCING across healthy hosts
   (round-robin, least-request, ring-hash); and mTLS (mutual auth + encryption on
   every hop while the app stays plaintext on localhost).
3. Circuit breaking caps in-flight load to a WHOLE cluster (concurrent
   connections/requests/pending) and fails fast so a slow dependency can't queue
   you to death. Outlier detection ejects a SPECIFIC bad HOST from the
   load-balancing pool after N consecutive 5xx/timeouts for a cooldown — a passive
   per-host health check. One protects against cluster overload; the other removes
   one sick instance.
4. Retries need a BUDGET because naive retries against a failing dependency
   AMPLIFY load — every request becomes 2–3, multiplying traffic to an already-sick
   upstream and turning a partial failure into a full retry storm / cascading
   outage. A retry budget caps retries as a fraction of live requests so retrying
   can't multiply the load, and pairs with a circuit breaker to shed load instead.
5. mTLS means the sidecars MUTUALLY authenticate and encrypt every hop, so the
   trust unit is service IDENTITY (a cert), not network location — the basis of
   zero-trust networking. The app itself stays plaintext on localhost; the mesh
   does the crypto transparently.
6. Gateway = NORTH-SOUTH, the edge/ingress between clients and the system; mesh =
   EAST-WEST, internal service-to-service traffic. Many shops run both, but start
   with a gateway at the edge before adding a mesh. Don't deploy a mesh for a
   handful of services (its operational complexity and per-hop sidecar
   latency/CPU outweigh the benefit — use a library or edge gateway), on
   ultra-low-latency paths (two extra proxy hops), or when the team can't operate
   it (a mesh is another distributed system, and misconfigured mTLS/routing causes
   outages).
7. Monitor per-route/-upstream RED (request rate, 5xx error rate, p50/p99),
   circuit-breaker trips and pending/overflow counts, outlier-detection ejections
   (a flapping host), retry rate and retry-budget exhaustion (retries hiding a
   sick upstream), sidecar overhead (added p99 and CPU/mem), and control-plane
   health (xDS push latency/staleness, cert issuance/expiry). An expired mTLS cert
   is a classic 3am page because identity is the trust unit — an expired cert
   silently BLACKHOLES traffic, so calls just fail with no obvious cause.

## Kubernetes
1. RECONCILIATION: Kubernetes is a set of control loops (controllers) that
   continuously drive ACTUAL state toward your DECLARED desired state. You never
   imperatively "start 2 servers" — you declare 5 replicas; if a Pod dies, actual
   drops to 4 and the ReplicaSet controller creates a replacement. Declarative,
   not imperative — that self-healing loop explains almost everything.
2. LIVENESS: is it wedged? Fail → RESTART the container. READINESS: can it serve
   traffic yet? Fail → remove the Pod from the Service ENDPOINTS (no restart), and
   a rolling update only advances as new Pods pass readiness. STARTUP: guards a
   slow-booting app so the liveness probe doesn't kill it before it's up. Mixing
   liveness and readiness (a liveness probe that restarts a slow-but-healthy app)
   causes outages.
3. request = the guaranteed RESERVATION the scheduler uses to PLACE the Pod on a
   node. limit = the hard CAP. Exceeding the CPU limit → the container is
   THROTTLED; exceeding the MEMORY limit → it's OOMKilled. So an OOMKill means the
   Pod exceeded its MEMORY limit; the request is only the scheduling reservation,
   not the ceiling.
4. HPA scales Pod COUNT on a metric: `desired = ceil(current_replicas ×
   current_metric / target_metric)`, clamped to `[min, max]`, with stabilization
   to avoid flapping. E.g. 4 replicas at 90% CPU with a 50% target → ceil(4 ×
   90/50) = 8 replicas.
5. A rolling update scales UP a new ReplicaSet while scaling DOWN the old one,
   bounded by `maxSurge`/`maxUnavailable` and GATED on readiness — only Pods that
   pass their readiness probe take traffic, and the rollout only advances as they
   do, so there's no downtime. Rollback is trivial: scale the OLD ReplicaSet back
   up (its definition is still there).
6. Not for a single app or a few services — managed PaaS/serverless (Cloud Run,
   ECS/Fargate, App Runner) gives you deploys + scaling without owning a cluster.
   Not for tiny teams — K8s is a distributed system you now also operate
   (upgrades, CNI, RBAC, etcd); the complexity tax is real. Not for
   ultra-low-latency / specialized hardware pinning where the scheduler and
   network overlay add jitter you can't afford.
7. Monitor Pod restarts / CrashLoopBackOff, Pending (unschedulable) Pods, OOMKilled
   count and CPU throttling, node conditions (Memory/Disk/PIDPressure, NotReady),
   deployment rollout status and readiness, HPA current-vs-desired replicas, and
   control-plane health (API-server latency, etcd fsync). A CrashLoopBackOff means
   a container keeps crashing (a failing liveness probe or a crashing app); a
   STUCK rollout means the new Pods never pass readiness, so the update can't
   advance — and readiness gating is what makes that safe (the old Pods keep
   serving until you roll back).
