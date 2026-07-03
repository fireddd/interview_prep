# Infrastructure & Data-Platform Technologies — Study Schedule

**Target loops**: senior SWE, backend, and data/platform-engineering rounds
(Uber, DE Shaw, Amazon, Google, Stripe, Databricks, Confluent, Netflix, …).

**Format**: 18 technology days across 5 phases. Each is a runnable in-process
simulation of the tech's core mechanism + the five-question structure (how it
works / when to use / when NOT / what to monitor / interview framing).

**Language**: Python 3 standard library only. The real engines can't run under
stdlib, so their mechanisms are simulated and clearly labeled.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Session 1 → read content/day_NN_*.py, RUN it, watch the mechanism.
  Session 2 → do the exercise; rehearse the when/when-not/what-to-monitor answers
              out loud — that is the actual interview.
  Phase end → answer interview_questions.md from cold memory.
```

Each content file is structured as: **How it works → When to use → When NOT to
use → What to monitor → Interview framing → runnable simulation → KEY TAKEAWAYS.**

---

## Fast-Track Order (highest interview-yield first)

1. **Day 1 Kafka** and **Day 5 Flink** — the two most-asked-about by far.
2. **Day 11 Temporal** and **Day 12 Airflow** — orchestration comes up constantly.
3. **Day 8 ZooKeeper / Day 9 etcd** — coordination & consensus in practice.
4. **Day 14 Prometheus / Day 16 OpenTelemetry** — the "what would you monitor" round.
5. Everything else for breadth.

---

## Phase 1 — Messaging & Event Streaming (Days 1–4)

| Day | Technology | Core mechanism the sim shows |
|----|-----------|------------------------------|
| 1 | **Apache Kafka** ⭐ | Partitioned append-only log, ISR replication, consumer groups & rebalancing, offsets, retention, idempotent/exactly-once producer, **consumer lag** |
| 2 | Apache Pulsar | Broker/BookKeeper separation, segment storage, subscriptions (exclusive/shared/failover/key_shared), tiered storage, multi-tenancy |
| 3 | RabbitMQ | AMQP exchanges/queues/bindings, routing (direct/topic/fanout), ack/nack/requeue, dead-letter exchange, when a broker beats a log |
| 4 | Cloud queues: Kinesis / SQS / SNS | Shards & ordering, visibility timeout, standard vs FIFO, fan-out (SNS→SQS), managed tradeoffs |

## Phase 2 — Stream & Batch Processing (Days 5–7)

| Day | Technology | Core mechanism the sim shows |
|----|-----------|------------------------------|
| 5 | **Apache Flink** ⭐ | Stateful stream processing, **event time & watermarks**, windowing, checkpoints/savepoints & exactly-once, backpressure |
| 6 | Apache Spark | RDD/DataFrame lineage, batch vs Structured Streaming (micro-batch), the shuffle, when Spark ≠ Flink |
| 7 | Kafka Streams & ksqlDB | Library (no cluster) model, state stores, stream-table duality, KTable joins, rebalancing |

## Phase 3 — Coordination & Consensus (Days 8–10)

| Day | Technology | Core mechanism the sim shows |
|----|-----------|------------------------------|
| 8 | **ZooKeeper** | Znodes (ephemeral/sequential), watches, ZAB, **leader election** & locks, why Kafka/HBase used it |
| 9 | etcd | Raft, KV with revisions, leases & TTL, watches; why Kubernetes stores state here |
| 10 | Consul | Service discovery, health checks, KV, Serf/gossip, service mesh; discovery vs coordination |

## Phase 4 — Workflow Orchestration (Days 11–13)

| Day | Technology | Core mechanism the sim shows |
|----|-----------|------------------------------|
| 11 | **Temporal** ⭐ | Durable execution, workflows vs activities, **event-history replay & determinism**, timers, signals, retries |
| 12 | Apache Airflow | DAGs, scheduler/executor, operators, backfills, idempotency, data-pipeline scheduling |
| 13 | Orchestration patterns | Temporal vs Airflow vs Step Functions vs cron+queue; long-running workflows vs batch DAGs; saga revisited |

## Phase 5 — Observability & Serving Infrastructure (Days 14–18)

| Day | Technology | Core mechanism the sim shows |
|----|-----------|------------------------------|
| 14 | **Prometheus** ⭐ | Pull model, TSDB, metric types, PromQL, exporters, recording/alerting rules, the RED & USE methods |
| 15 | Grafana & alerting | Dashboards, SLOs & error budgets, **burn-rate alerting**, on-call signal vs noise |
| 16 | OpenTelemetry & tracing | Traces/spans, context propagation, sampling, the three pillars (metrics/logs/traces) |
| 17 | Envoy / service mesh | L7 proxy, sidecar pattern, retries/circuit-breaking/mTLS, API gateway vs mesh |
| 18 | Kubernetes essentials | Pods/Deployments/Services, scheduler, HPA autoscaling, health probes, what to monitor |

---

## What this track leaves external

- **Hands-on operation** — actually running a Kafka/Flink/K8s cluster. The sims
  build the mental model; run the real thing to make it muscle memory.
- **Vendor-managed variants** (MSK, Confluent Cloud, GKE) — the concepts transfer;
  learn the console of whichever your target firm uses.
