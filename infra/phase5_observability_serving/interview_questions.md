# Interview Questions — phase5_observability_serving

_Infrastructure curriculum. Firm-attributed questions are **representative of the
firm's STYLE, not verbatim**; day numbers point to the content/exercise file that
prepares you for each question._

## Prometheus & metrics (Day 14)

- "Prometheus is pull-based — why is that an advantage, and how does it find its targets?" — Google/SRE (Day 14)
- "Counter vs gauge vs histogram vs summary — when do you use each?" — Datadog (Day 14)
- "How do you compute a p99 latency in Prometheus, and why can't you just average per-instance p99s?" — Stripe (Day 14)
- "What is the RED method? The USE method? When do you apply each?" — Uber (Day 14)
- "A dashboard shows request rate — write the PromQL. Now error ratio." — Amazon (Day 14)
- "When is Prometheus the WRONG tool, and what do you reach for instead?" — DoorDash (Day 14)
- "How do you handle high-cardinality labels blowing up your TSDB?" — Netflix (Day 14)
- "How would you store metrics for a year at high resolution?" — Databricks (Day 14)

## Grafana, SLOs & alerting (Day 15)

- "Define an SLO, an SLI, and an error budget for a checkout service." — Google/SRE (Day 15)
- "Explain burn-rate alerting. Why is it better than a static error-rate threshold?" — Stripe (Day 15)
- "Why use multi-window (fast + slow) burn-rate alerts?" — Uber (Day 15)
- "Your on-call is drowning in pages — how do you cut alert fatigue?" — Amazon (Day 15)
- "What makes a good page vs something that should be a ticket?" — DoorDash (Day 15)
- "How do you set an SLO target, and what do you do when you're out of budget?" — Netflix (Day 15)
- "Walk the alert lifecycle: rule → pending → firing. What does `for:` buy you, and what is an alert's identity?" — Google/SRE (Day 15)
- "Explain inhibition: how does one ClusterDown alert stop 200 InstanceDown pages — and what's a dead man's switch for?" — Stripe (Day 15)

## OpenTelemetry & tracing (Day 16)

- "Walk me through how a distributed trace is stitched together across services." — Uber (Day 16)
- "What's in a W3C traceparent header, and why must the sampled flag propagate?" — Google (Day 16)
- "Head vs tail sampling — which keeps the slow/errored traces, and what's the cost?" — Datadog (Day 16)
- "Metrics, logs, and traces — how do you correlate them to debug a p99 spike?" — Stripe (Day 16)
- "What is the critical path of a trace and why does it matter for optimization?" — Meta (Day 16)
- "When would tracing NOT be the right tool?" — DoorDash (Day 16)
- "What is the OTel Collector for, and why can't you round-robin spans across collectors if you want tail sampling?" — Datadog (Day 16)
- "A trace ends at the first hop across a Kafka queue — what broke, and why is the async consumer a span LINK, not a child?" — Uber (Day 16)

## Envoy & service mesh (Day 17)

- "Data plane vs control plane in a service mesh — which carries traffic?" — Lyft (Day 17)
- "Circuit breaking vs outlier detection — what does each protect against?" — Uber (Day 17)
- "API gateway vs service mesh — when do you want each, or both?" — Stripe (Day 17)
- "Why a sidecar proxy instead of a resilience library in each app?" — Google (Day 17)
- "When would you NOT deploy a service mesh?" — Airbnb (Day 17)
- "How does mTLS work in the mesh, and what silently breaks if a cert expires?" — Databricks (Day 17)
- "Name Envoy's objects (listener/filter chain/route/cluster/endpoint) and what xDS does. Then do the math: 3 hops × 3 retries — what load does the sick service see?" — Lyft (Day 17)
- "You push a bad xDS config — what does the mesh do, and why is 'keep the last good config' both a feature and a silent trap?" — Google (Day 17)

## Kubernetes (Day 18)

- "How does Kubernetes keep 5 replicas of my service running?" — Google (Day 18)
- "Liveness vs readiness probe — what does each failure do to my Pod?" — Uber (Day 18)
- "My Pod got OOMKilled — what happened, and what's the difference between a request and a limit?" — Amazon (Day 18)
- "How does the Horizontal Pod Autoscaler decide how many replicas to run?" — Netflix (Day 18)
- "A rollout is stuck — how do you debug it? What are you watching?" — Stripe (Day 18)
- "When is Kubernetes overkill, and what would you use instead?" — DoorDash (Day 18)
- "What do you monitor to know the cluster and your deploys are healthy?" — Databricks (Day 18)
- "Average CPU is 30% but p99 is awful and the Pod isn't restarting — what's throttling it, and what metric proves it?" — Google (Day 18)
- "Walk the `kubectl apply` path end to end, and tell me why memory is OOMKilled (exit 137) while CPU is only throttled." — Amazon (Day 18)
- "A rollout went green and then everything started 500ing — how did a 'successful' deploy cause an outage?" — Stripe (Day 18)
- "Design a logging / monitoring system with high availability and time-series storage." — Rubrik (Day 15)
