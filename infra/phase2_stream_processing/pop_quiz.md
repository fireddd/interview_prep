# Pop Quiz — Infrastructure, Phase 2: Stream Processing

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech flink`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Flink — `day_05_flink.py`
1. What is Flink's processing model, and what do `keyBy` and keyed state give you?
2. Event time vs processing time — why does the distinction matter for correctness?
3. What is a watermark, and what happens to data that arrives AFTER it?
4. Name the three window types and say when a window fires.
5. How does Flink achieve exactly-once, and what's the one caveat on the sink side?
6. Checkpoint vs savepoint — same mechanism, different purpose?
7. When should you NOT use Flink, and what do you reach for instead?
8. What's the first metric that pages you, and the headline "windows stopped firing" failure mode?
9. There's a THIRD time notion between event and processing time — name it, say when it's stamped, and why it's more stable than processing time but still not event-time-correct.
10. How does the watermark propagate through a PARALLEL source — from partition to subtask to downstream operator? Why is one FAST partition never allowed to set the pace?
11. A source subtask reads several partitions. Why track a watermark PER PARTITION and take the min, instead of one running max across all of them?
12. Your windows stopped firing but the job is healthy: lag ~0, no errors, no restarts. What is the idle-source problem, and why does ONE quiet partition freeze EVERY window in the job?
13. Name the three fixes for an idle/starved partition, and state the correctness cost of the `withIdleness()` one.

## Spark — `day_06_spark.py`
1. What is an RDD, and what is lazy evaluation — why does Spark defer execution?
2. How does lineage give fault tolerance WITHOUT replicating data?
3. Narrow vs wide dependency — and which one forces a shuffle?
4. Why is the shuffle the most expensive thing Spark does?
5. `reduceByKey` vs `groupByKey` — why prefer `reduceByKey`?
6. What is a STAGE, and how is the DAG cut into stages?
7. How does Structured Streaming relate to batch Spark, and how does that contrast with Flink?
8. When should you NOT use Spark, and what's the classic 3am performance bug?

## Kafka Streams & ksqlDB — `day_07_kafka_streams_ksqldb.py`
1. Kafka Streams is "a library, not a cluster" — what does that mean for scaling, and what does Kafka handle?
2. Explain the stream-table duality (KStream vs KTable).
3. How is state made fault-tolerant without a database?
4. KStream-KTable vs KStream-KStream join — and what does co-partitioning require?
5. What is ksqlDB, and how does it relate to the Kafka Streams engine?
6. When should you NOT use Kafka Streams, and where does Flink or Spark win?
7. Why are rebalances the top operational risk, and what do you monitor?
8. How does Kafka Streams get exactly-once, and where does that guarantee stop?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Flink
1. TRUE streaming — a dataflow graph of operators processing records one-at-a-time
   (not micro-batch). `keyBy(k)` partitions the stream by key so each key's state
   (a counter, a window buffer, a ValueState) lives on exactly ONE parallel
   subtask; state is LOCAL (RocksDB or heap) for speed. That local keyed state is
   what makes stateful, low-latency processing possible.
2. Processing time is wall-clock at the operator: simple but non-reproducible —
   results depend on arrival timing. Event time is WHEN the event actually
   happened, so windowed results are correct and deterministic even under
   out-of-order/late data. The price is you need watermarks to decide when a
   window is complete.
3. A watermark W(t) asserts "no more events with event_time <= t will arrive"
   (Flink emits `max_seen_ts - out_of_orderness`). A window fires once the
   watermark passes its end. Data arriving after the watermark is "late" — dropped
   by default, but `allowedLateness` keeps window state alive to re-fire, and a
   SIDE OUTPUT captures the too-late events so nothing is silently lost.
4. TUMBLING: fixed, non-overlapping buckets. SLIDING: fixed size with a step
   smaller than the size, so windows overlap. SESSION: dynamic, closed after a
   gap of inactivity. A window fires when `watermark >= window_end` (plus any
   allowed lateness).
5. Checkpoint BARRIERS flow through the dataflow; an operator snapshots its state
   only after receiving the barrier on ALL inputs (barrier ALIGNMENT) => a
   globally consistent cut. With a replayable source (Kafka offsets stored IN the
   checkpoint), restore-and-replay loses/dups nothing. Caveat: end-to-end
   exactly-once needs a TRANSACTIONAL sink (two-phase commit); otherwise the sink
   is only at-least-once.
6. Same snapshot mechanism, different purpose. CHECKPOINTS are automatic, owned by
   Flink, tuned for fast recovery, and garbage-collected. SAVEPOINTS are
   user-triggered, portable, and retained for planned upgrades, code changes, and
   rescaling.
7. For pure high-throughput BATCH over bounded data, reach for SPARK (its
   micro-batch/DAG model and SQL ecosystem win on throughput). For simple
   stateless per-record transforms on Kafka, a Kafka Streams app or plain consumer
   is far less overhead than a Flink cluster. For tiny/low-volume data a cron +
   DB query is enough — a Flink cluster (JobManager, TaskManagers, checkpoint
   storage, HA) is heavy. And OLTP/request-response is a database's job.
8. CHECKPOINT DURATION & FAILURES usually page first — rising duration or failing
   checkpoints means you can't recover cleanly and state is growing unbounded. The
   "results stopped" failure is a STALLED or LAGGING WATERMARK: windows never fire
   because one idle/stuck source partition holds the whole watermark back. Watch
   that alongside sustained BACKPRESSURE and source consumer lag.
9. INGESTION TIME. The timestamp is stamped ONCE, when the record enters the Flink
   source — not when it happened, not when each downstream operator processes it.
   That fixed-at-source stamp makes it more STABLE than processing time (a replay
   yields the same downstream windowed result). But it can't reorder an event that
   was already late arriving at the source: such an event gets stamped with its
   late arrival time, not its true event time, so ingestion time is NOT
   event-time-correct. Use it when you don't control the producer's clock and mild
   staleness is tolerable — a middle ground, not a substitute for event time.
10. As a MIN, at every level. Each Kafka PARTITION gets its own watermark
    (`max_ts_seen_in_partition - out_of_orderness`). A SUBTASK emits the MINIMUM of
    the watermarks of the partitions it owns. A downstream operator tracks a
    watermark PER input channel and emits the MINIMUM across channels. So the
    effective global watermark is a MIN-OF-MINS: the slowest partition, on the
    slowest subtask, on the slowest channel sets the pace. A fast partition is
    never allowed to lead because that would drag the watermark ahead and make
    still-arriving records on a slower partition look "too late."
11. Because one subtask commonly reads several partitions that progress at
    different rates. A single running max across all of them would let the FAST
    partition pull the max ahead, and Flink would then wrongly mark
    still-arriving records on a SLOWER partition of that same subtask as late.
    Tracking a watermark per partition and taking the MIN is what makes the
    subtask reflect its SLOWEST partition, not its fastest.
12. A partition with NO traffic contributes -infinity (or, once it has seen data,
    a FROZEN watermark) to the min-of-mins forever. The global minimum never
    advances, so NO window fires ANYWHERE in the job — not just for that
    partition's keys, for ALL of them. Consumer lag sits at ~0 because there's
    nothing to lag behind and throughput dashboards look fine, so results just
    silently stop with no error, restart, or obvious alert. The grep signature is
    `currentWatermark` stuck at `Long.MIN_VALUE` on one subtask while its Kafka
    lag is ~0.
13. (a) `withIdleness(Duration)` — after a quiet period mark the source/partition
    IDLE so it's EXCLUDED from the min. (b) Keep partitions non-idle by design —
    better key distribution so no partition starves, or producers emit periodic
    heartbeat/keep-alive records with advancing timestamps. (c) Match source
    parallelism to partition count so no subtask owns a partition nobody writes to.
    Correctness cost of `withIdleness()`: if the excluded partition later wakes up
    with buffered records carrying OLD timestamps, those records are now late
    against a watermark that has already advanced past them.

## Spark
1. An RDD (Resilient Distributed Dataset) is an immutable, partitioned collection.
   Lazy evaluation means transformations (`map`/`filter`/`reduceByKey`) only
   RECORD a lineage DAG — nothing runs until an ACTION (`collect`/`count`/`save`)
   forces it. Deferring lets the optimizer see the whole plan and fuse/reorder
   work (push down filters, pick join strategies) instead of materializing every
   intermediate.
2. Each RDD remembers HOW it was derived from its parents. A lost partition is
   RECOMPUTED from its lineage rather than restored from a replica — no need to
   replicate the data itself. Long lineages are truncated with `cache()` /
   `checkpoint()` to bound how much recomputation a failure can cost.
3. NARROW: each output partition depends on ONE input partition (`map`, `filter`,
   `flatMap`) — pipelined, no network. WIDE: an output partition depends on MANY
   input partitions (`reduceByKey`, `groupByKey`, `join`) — this requires a
   SHUFFLE. Wide dependencies are what force data across the network.
4. A wide dependency repartitions data BY KEY: every mapper writes per-reducer
   buckets to disk (shuffle write) and every reducer pulls its bucket from every
   mapper over the network (shuffle read), often with a sort. Disk + network +
   serialization make it the dominant cost, and it also cuts the DAG into a new
   stage.
5. Both shuffle, but `reduceByKey` does a MAP-SIDE COMBINE — it pre-aggregates
   each partition BEFORE the wire, so far less data crosses the network.
   `groupByKey` ships every value and can OOM on a hot key. Prefer
   `reduceByKey`/`aggregateByKey`.
6. A stage is a run of narrow transforms pipelined into ONE pass per partition.
   The DAG is cut into stages at each SHUFFLE boundary (each wide dependency
   starts a new stage); stages run in dependency order, and each stage runs one
   TASK per partition.
7. Structured Streaming runs the SAME DataFrame engine as a series of
   MICRO-BATCHES — each trigger reads a small increment and runs an incremental
   query. Latency is bounded by the micro-batch interval (~100ms-seconds), NOT
   per-record. Flink is true record-at-a-time streaming with lower tail latency
   and first-class event time; Spark wins on throughput and batch unification.
8. For LOW-LATENCY (sub-second) event-time streaming with large keyed state and
   strict per-event exactly-once, reach for FLINK. For small data that fits on one
   machine, pandas/DuckDB/plain SQL skips the JVM, cluster, and shuffle. For point
   lookups/OLTP use a database. The classic 3am bug is DATA SKEW: a few straggler
   tasks reading a hot key stall the whole stage — watch per-task shuffle-read
   size, task duration, and memory SPILL.

## Kafka Streams & ksqlDB
1. Your APP is the processor — there's no separate processing cluster. You scale
   by running more INSTANCES of your app in the same consumer group. Kafka does
   the hard parts: partitioning, ordering, offset tracking, and group membership.
   So "deploy more copies" is the scaling model.
2. A KStream is an unbounded log of independent EVENTS/facts (append). A KTable is
   a CHANGELOG read as the LATEST value per key (an upsert/materialized view;
   `None` = tombstone/delete). Duality: aggregate a stream keyed by k and you get
   a table; observe the sequence of updates to a table and you get a stream — two
   views of the same data.
3. Each stateful operator keeps a LOCAL key-value STATE STORE (RocksDB) for speed
   AND dual-writes every update to a compacted CHANGELOG TOPIC in Kafka for
   durability. On crash/rebalance, a new instance REPLAYS the changelog to rebuild
   the store, then resumes — so state follows the partition without a separate
   database.
4. KStream-KTable is a LOOKUP/enrichment: each event is enriched with the table's
   CURRENT value for its key, and only the stream side drives output.
   KStream-KStream is a WINDOWED join of two event streams (matches within a time
   window). Both require CO-PARTITIONING: both sides keyed the same way with the
   same partition count, so matching keys land on the same task.
5. ksqlDB is a SQL layer over Kafka Streams: `CREATE STREAM`/`CREATE TABLE` and
   streaming SQL (`SELECT ... EMIT CHANGES`) compile down to the SAME topology,
   state stores, and changelog topics. Same engine, SQL surface — good when the
   transform is naturally SQL and you want fast iteration without deploying a JVM
   app.
6. When your data ISN'T in Kafka or you have heavy multi-source pipelines, a
   general engine with many connectors — FLINK — fits better. For very large
   state, complex event-time windowing, or exactly-once across heterogeneous
   sinks, Flink's dedicated cluster and state backends are stronger (Kafka Streams
   state is bounded by app instances' local disks). Heavy BATCH/historical
   reprocessing is SPARK's job.
7. A rebalance reassigns partitions — and their tasks AND state — across
   instances; the new owner must RESTORE each store from its changelog before
   processing resumes. Frequent rebalances (crashes, long GC, session timeouts)
   cause "rebalance storms" that stall processing during restore. Monitor consumer
   lag (`records-lag-max`), rebalance rate/duration, and state-store restore time.
8. Via Kafka TRANSACTIONS in the read-process-write loop: offsets and state
   updates are committed atomically so a crash neither loses nor double-counts.
   The guarantee holds WITHIN Kafka (Kafka-to-Kafka); an external side effect
   still needs its own idempotency, and cross-cluster/cross-datacenter joins fall
   outside the co-partitioned single-cluster model.
