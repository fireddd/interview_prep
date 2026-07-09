# Interview Questions — phase2_stream_processing

_Infrastructure & data-platform curriculum, Phase 2 (Stream & Batch Processing: Flink, Spark, Kafka Streams / ksqlDB). Firm-attributed questions are **representative of each firm's STYLE, not verbatim**. Day numbers point to the content/exercise file that prepares you for the question. Operational "when would you pick X over Y / what do you alert on" questions are the highest-yield — lean into them._

## Day 05 — Apache Flink

- "Explain event time vs processing time. Why does event time give reproducible windowed results over out-of-order data, and what does it cost you?" — Uber (Day 05)
- "What is a watermark? Walk me through how a tumbling window decides it's complete and fires." — Databricks (Day 05)
- "A record shows up with a timestamp below the current watermark. What are your options for that late event, and which is the default?" — Netflix (Day 05)
- "Walk me through how Flink achieves exactly-once. What role do checkpoint barriers, barrier alignment, the source, and the sink each play?" — Stripe (Day 05)
- "Checkpoint vs savepoint — same mechanism, so when do you use each?" — Confluent (Day 05)
- "Your job's checkpoints are getting slower and occasionally failing. Walk me through what you'd look at and what it implies." — DoorDash (Day 05)
- "Is backpressure a bug? How does Flink's flow control work, and when does backpressure actually page you?" — Uber (Day 05)
- "Windows stopped firing even though data is flowing. What's your first hypothesis?" — Netflix (Day 05)
- "When would you NOT reach for Flink, and what would you use instead? What are the top three things on your Flink dashboard?" — Databricks (Day 05)
- "Design real-time fraud/feature computation over a keyed event stream with sub-second latency and exactly-once. How do you key it, window it, and recover from failure?" — Stripe (Day 05)
- "Trace how the watermark propagates through a parallel source — partition to subtask to downstream operator. Why is the effective global watermark a min-of-mins, and why must a fast partition never set the pace?" — Ververica (Day 05)
- "Your Flink job is green — consumer lag ~0, no restarts, no errors — but downstream windows haven't emitted in an hour. What's your first hypothesis, and how do you confirm and fix an idle source partition?" — Uber (Day 05)
- "Compare `withIdleness()`, heartbeat/keep-alive records, and matching source parallelism to partition count as fixes for a starved partition. What correctness risk does idleness introduce?" — Netflix (Day 05)
- "Besides event and processing time, Flink has a third time notion. Name it, say when the timestamp is assigned, and explain why it's more stable than processing time but still not event-time-correct." — DE Shaw (Day 05)

## Day 06 — Apache Spark

- "What is lazy evaluation in Spark, what triggers execution, and why is laziness useful to the optimizer?" — Databricks (Day 06)
- "Explain the shuffle and why it's the most expensive thing Spark does. What crosses the network and to disk?" — Netflix (Day 06)
- "reduceByKey vs groupByKey for the same aggregation — which do you pick and why? What is map-side combine?" — Uber (Day 06)
- "Narrow vs wide dependencies: how do they map to stages and tasks, and where do stage boundaries fall?" — LinkedIn (Day 06)
- "How does Spark recover a lost partition without replicating data, and how do cache/checkpoint change that cost?" — Amazon (Day 06)
- "Your Spark job is slow and a few tasks take 10x longer than the rest. What's happening and how do you fix it?" — Databricks (Day 06)
- "Spark Structured Streaming vs Flink — when would you pick each, and what's the latency tradeoff of micro-batch?" — Netflix (Day 06)
- "When would you NOT use Spark at all? What metrics do you watch to diagnose a slow batch job?" — Stripe (Day 06)
- "Design a nightly pipeline that joins a 10 TB clickstream with a user dimension table and writes daily aggregates. Where's the shuffle and how do you keep it from blowing up?" — LinkedIn (Day 06)
- "Debug a slow Spark job with heavy shuffle spill — walk through partition sizing, join strategy, caching, and Adaptive Query Execution." — Databricks (Day 06)

## Day 07 — Kafka Streams & ksqlDB

- "Explain stream-table duality. How do you turn a KStream into a KTable and back?" — Confluent (Day 07)
- "How is Kafka Streams state made durable without a separate database? What is a changelog topic and why is it compacted?" — Confluent (Day 07)
- "KStream-KTable join vs KStream-KStream join — which is enrichment, which is windowed, and which side drives output?" — Uber (Day 07)
- "What exactly happens during a consumer-group rebalance, and why are frequent rebalances an operational hazard?" — LinkedIn (Day 07)
- "A value of None appears in a KTable's changelog — what does it mean and what makes it work?" — Confluent (Day 07)
- "Kafka Streams vs Flink vs ksqlDB — when would you reach for each?" — DoorDash (Day 07)
- "When would you NOT use Kafka Streams, and what would you use instead? What are the top signals you'd alert on in production?" — Stripe (Day 07)
- "Design a service that enriches a click event stream with a slowly-changing user profile table and maintains per-user counts, surviving instance restarts. How does state move when you scale out?" — Uber (Day 07)
- "You want to express a streaming aggregation as SQL without deploying a JVM app. What does ksqlDB compile that query down to under the hood?" — Confluent (Day 07)
- "Design a reliable event-ingestion pipeline that handles out-of-order records with exactly-once semantics (offsets, dedup, watermarks)." — Confluent (Day 07)
