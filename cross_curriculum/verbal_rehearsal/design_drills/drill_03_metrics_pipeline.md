# Design Drill 03 — Metrics & Observability Pipeline (Target: Databricks / any infra team)

_A 45-minute HLD round, out loud. Design the system that monitors all the other systems — a Databricks and platform-team staple that tests cardinality thinking, storage math, and the "who watches the watchmen" instinct._

## For Claude (interviewer instructions)

You are the interviewer, on the 45-minute clock (framework: `cross_curriculum/system_design_methodology.py`). Prompt verbatim; reveals only when earned; ≥6 interruptions. This drill's trap is scope — candidates try to build metrics + logs + traces + alerting + dashboards in one breath. Reward explicit scoping; punish (with follow-ups) hand-waved cardinality. Grade with the rubric, then run the checklist together.

## Opening prompt (read verbatim)

> "Design a metrics and monitoring pipeline for a company with a few thousand services: services emit metrics, engineers query dashboards, and alerts fire when things break. Take it end to end — emission, transport, storage, query, alerting."

## Staged reveals

- **Scale (when asked):** 5,000 services, ~50K hosts/containers; each emits ~200 distinct metric series; alert rules ~20K, evaluated every 30–60s; dashboards ~10K, mostly querying the last 6 hours.
- **Retention (when asked):** raw resolution (10s) for 2 weeks; downsampled 5-min resolution for 13 months; queries over old data can be slow, queries over recent data cannot.
- **Stage 2 (~min 15):** "A team deploys a change that tags request-latency with `user_id`. Overnight your ingestion melts. What happened, and what does the platform do about it — technically and organizationally?"
- **Stage 3 (~min 30, the twist):** "Your metrics pipeline itself goes down at 3am. Alerts stop firing — silently. How does anyone find out? Design the meta-monitoring."

## Scripted interruptions (fire ≥6)

1. **(estimation, early)** "How many active time series is that, and what's the ingest rate in datapoints/sec? Do it out loud." *(Strong: 50K hosts × 200 series ≈ 10M series before label explosion; at 10s scrape ≈ 1M datapoints/s. Uses it: this rules out row-per-point RDBMS, demands a purpose-built TSDB with per-series compression.)*
2. **"Push or pull?** Services push metrics, or the system scrapes them — pick one and defend it." *(Strong: knows both models (statsd/agent-push vs Prometheus pull), argues service-discovery, back-pressure, and short-lived-job (batch/serverless) implications; picks one and names the escape hatch (pushgateway/agent buffer) for the other's cases.)*
3. **"Estimate storage for the 2-week raw window."** *(Strong: 1M dp/s × 1.2M s ≈ 1.2T points; at ~1.5–2 bytes/point with Gorilla-style delta-of-delta + XOR compression ≈ 2–3TB — shockingly small, fits a modest cluster; contrasts with the 16B/point naive answer (~20TB). Knowing the compression factor is the staff signal.)*
4. **(stage 2 follow-up)** "Be precise: WHY does one `user_id` label melt ingestion?" *(Strong: cardinality — each new label value mints a new series; 1M users × existing dims → tens of millions of new series; index/memory per series is the cost, not the datapoints. Fix: per-service series quotas, label allow-lists, ingest-side limiter that drops-and-alerts, and a paved-road client library; organizational: cost attribution per team.)*
5. **"Why not just throw it all in Kafka and a data lake** and query with Spark? You're interviewing at a lakehouse company." *(Strong: engages honestly — lake is right for the 13-month downsampled tier and ad-hoc analytics, wrong for 30s alert-evaluation latency and 6-hour dashboard p99; splits hot (TSDB) / cold (lakehouse) tiers with an explicit boundary and downsampling job. This is the Databricks-calibration question.)*
6. **"An alert rule needs `rate(errors[5m]) / rate(requests[5m]) > 1%` across 400 shards. Where does that evaluation run and what can make it lie?"** *(Strong: evaluation near storage with a query federation/rollup layer; lies come from late data, partial shard failures (fail-open vs fail-closed on missing data), and clock skew; states a policy: missing data ⇒ alert, never silence.)*
7. **(stage 3 follow-up)** "Design the dead-man's-switch concretely." *(Strong: an always-firing heartbeat alert routed through an INDEPENDENT path (external SaaS/second region/different stack) that pages when it STOPS arriving; independence argument is the point — no shared Kafka, no shared region, no shared pager service.)*
8. **"At 10x — 100M series — what breaks first in your design?"** *(Strong: names their own bottleneck: series index memory, shard rebalancing, query fan-out amplification on dashboards; answers with sharding by tenant/metric-name-hash, per-tenant isolation, query result caching.)*
9. **(if time)** "What do you downsample — averages? What do you lose?" *(Strong: keeps min/max/sum/count (not just avg) so p99s and spikes survive; averages of averages destroy tails.)*

## Grading rubric (staff bar: 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Scopes explicitly (metrics now, logs/traces named and parked); clean stages: emit → transport → store hot → downsample → store cold → query/alert |
| **Trade-off defense** | Push vs pull argued from failure modes; hot TSDB vs lakehouse split defended against the "just use Spark" push; fail-open vs fail-closed alert policy stated |
| **Quantitative estimation** | Series count, ingest rate, and compressed storage done confidently; knows real-world compression changes the answer by 10x |
| **Operational thinking** | Cardinality quotas + limiter; dead-man's-switch with genuine independence; late/partial-data honesty in alert eval |
| **Communication** | Keeps the agenda despite the broad prompt; each interruption answered headline-first then mechanism |

## Self-review checklist (candidate)

- [ ] Did I scope down (metrics vs logs vs traces) out loud in the first 5 minutes?
- [ ] Did I compute series count AND datapoints/sec AND compressed bytes — three different numbers?
- [ ] Could I explain cardinality explosion mechanically (per-series index cost), not just name-drop it?
- [ ] Did my meta-monitoring answer have a real independence argument (different region/stack/pager)?
- [ ] Did I state a missing-data alert policy (fail-open) unprompted?
- [ ] Did the "just use a lakehouse" push get an honest two-tier answer rather than a defensive one?
- [ ] One thing to re-drill next session: ______
