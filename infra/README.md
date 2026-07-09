# Infrastructure & Data-Platform Technologies

A hands-on tour of the **infrastructure technologies** senior SWE and
data-intensive interviews expect you to know by name and by tradeoff — message
brokers (Kafka, Pulsar, RabbitMQ), stream/batch processors (Flink, Spark),
coordination services (ZooKeeper, etcd, Consul), workflow orchestrators
(Temporal, Airflow), and the observability/serving layer (Prometheus, Grafana,
OpenTelemetry, Envoy, Kubernetes).

Where `system_design/` teaches how to *design* a system and `dbms/` teaches the
data layer, this track teaches the **off-the-shelf building blocks** you reach
for — and, just as importantly, when NOT to and what breaks in production.

## Every lesson answers the five questions an interviewer actually asks

For each technology, the content file is structured around exactly what a strong
candidate can speak to:

1. **How it works** — the core architecture and mechanism (not marketing).
2. **When to use it** — the workloads it's the right tool for.
3. **When NOT to use it** — the anti-patterns and what to use instead.
4. **What to monitor** — the health signals, SLIs, and the metric that pages you
   at 3am (consumer lag, ISR shrink, checkpoint duration, GC pauses, …).
5. **Interview framing** — the questions asked and the crisp answers.

Plus a small **runnable in-process simulation** of the core mechanism (a
partitioned log with consumer-group rebalancing, a Raft-ish leader election, a
watermark-driven windowed aggregation, a durable-workflow replay) — clearly
labeled as a simulation, following the repo's `lld/` convention. Python can't run
Kafka or Flink, but it can run the *idea* so it sticks.

## Layout

Each phase folder has `content/`, `exercises/`, `capstone/`,
`interview_questions.md`, `pop_quiz.md`, and `recall.md`:

```
infra/
  phase1_messaging_streaming/   # Days 1-4  — Kafka, Pulsar, RabbitMQ, cloud queues (Kinesis/SQS/SNS)
  phase2_stream_processing/     # Days 5-7  — Flink, Spark, Kafka Streams / ksqlDB
  phase3_coordination/          # Days 8-10 — ZooKeeper, etcd, Consul
  phase4_orchestration/         # Days 11-13 — Temporal, Airflow, orchestration patterns
  phase5_observability_serving/ # Days 14-18 — Prometheus, Grafana, OpenTelemetry, Envoy/mesh, Kubernetes
  tests/                        # pytest harness (unit tests on the sims + "every file runs" smoke test)
  SCHEDULE.md  PROGRESS.md
```

## How to use it

```
Per lesson:
  1. Read content/day_NN_*.py, then RUN it and watch the mechanism work.
  2. Do exercises/exercise_day_NN.py — answer the "when would you (not) use this"
     and the "what would you monitor" prompts before revealing the reference.
  3. At the end of a phase, answer interview_questions.md from cold memory.
  4. Run capstone/capstone_*.py — the phase's ideas working together, end to end.
  5. Drill pop_quiz.md and recall.md out loud (see cross_curriculum/verbal_rehearsal/).
```

## Why this matters for the loop

"You used Kafka — walk me through what happens when a consumer falls behind, and
what you'd alert on" is a real question. So is "Temporal vs Airflow vs a cron +
queue — when would you pick each?" These are **operational maturity** signals:
they separate someone who *ran* systems from someone who only read about them.
This track is built to make you fluent in exactly those conversations.

See [`SCHEDULE.md`](SCHEDULE.md) and [`PROGRESS.md`](PROGRESS.md).
