# Recall — Phase 2: Stream Processing

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track infra/phase2_stream_processing`.

## Day 05 — Apache Flink: stateful streaming, event time, exactly-once
- Q: Event time vs processing time — why does the distinction matter for
     correctness?
  A: Processing time is wall-clock at the operator: simple but non-reproducible,
     results depend on arrival timing. Event time is WHEN the event happened, so
     windowed results are correct and deterministic even under out-of-order/late
     data — at the cost of needing watermarks to decide when a window is complete.
- Q: What is a watermark, and what happens to data that arrives after it?
  A: A watermark W(t) asserts "no more events with event_time <= t will arrive"
     (Flink emits max_seen_ts - out_of_orderness). A window fires when the
     watermark passes its end. Later ("late") data is dropped by default, but
     allowedLateness keeps window state alive to re-fire, and a side output
     captures the too-late ones so nothing is silently lost.
- Q: How does Flink achieve exactly-once, and what's the one caveat on the sink
     side?
  A: Checkpoint BARRIERS flow through the dataflow; an operator snapshots its
     state only after receiving the barrier on ALL inputs (barrier ALIGNMENT) =>
     a globally consistent cut. Combined with a replayable source (Kafka offsets
     stored IN the checkpoint), restore-and-replay loses/dups nothing. Caveat:
     end-to-end exactly-once needs a TRANSACTIONAL sink (2-phase commit);
     otherwise the sink is only at-least-once.
- Q: Checkpoint vs savepoint — same mechanism, different purpose?
  A: Yes, same snapshot mechanism. Checkpoints are automatic, owned by Flink,
     tuned for fast recovery, and garbage-collected. Savepoints are user-
     triggered, portable, and kept for planned upgrades, code changes, and
     rescaling.
- Q: Is backpressure good or bad, and how does it propagate?
  A: It's credit-based flow control, so brief backpressure is normal: a slow
     sink fills its bounded input buffers, stops granting credits, the upstream
     operator blocks, and the pressure propagates back to the source, which
     slows. SUSTAINED backpressure means a bottleneck operator, and it drags
     watermark lag and consumer lag up with it.

## Day 06 — Apache Spark: lineage, lazy evaluation, the shuffle
- Q: What is lazy evaluation in Spark and why does the engine do it?
  A: Transformations (map/filter/reduceByKey) only RECORD a lineage DAG; nothing
     runs until an ACTION (collect/count/save). Laziness lets Spark see the whole
     plan and optimize it — fuse narrow ops, push down filters/projections, pick
     join strategies — instead of materializing every intermediate.
- Q: How does lineage give fault tolerance without replicating data?
  A: Each RDD remembers how it was derived from its parents. A lost partition is
     RECOMPUTED from its lineage rather than restored from a replica.
     cache()/checkpoint() truncate long lineages to bound recomputation cost.
- Q: Why is the shuffle the most expensive thing Spark does?
  A: A wide dependency (reduceByKey/groupByKey/join) repartitions data by key:
     every mapper writes per-reducer buckets to disk (shuffle write), every
     reducer pulls its bucket from every mapper over the network (shuffle read),
     often with a sort. Disk + network + serialization make it costly, and it
     cuts the DAG into a new stage.
- Q: reduceByKey vs groupByKey — why prefer reduceByKey?
  A: Both shuffle, but reduceByKey does MAP-SIDE COMBINE (pre-aggregates each
     partition before the wire), so far less data crosses the network.
     groupByKey ships every value and can OOM on a hot key. Prefer
     reduceByKey/aggregateByKey.
- Q: How does Structured Streaming relate to batch Spark, and how does that
     contrast with Flink?
  A: It runs the SAME DataFrame engine as a series of MICRO-BATCHES — each
     trigger reads a small increment and runs an incremental query. Latency is
     bounded by the micro-batch interval (~100ms-seconds), not per-record. Flink
     is true record-at-a-time streaming with lower tail latency and first-class
     event time; Spark wins on throughput and batch unification.

## Day 07 — Kafka Streams & ksqlDB: stream-table duality, changelog state
- Q: Kafka Streams is "a library, not a cluster" — what does that mean for how
     you scale and what Kafka handles?
  A: Your app IS the processor; you scale by running more instances of your app
     in the same consumer group. Kafka does the hard parts — partitioning,
     ordering, offset tracking, and group membership — so there's no separate
     processing cluster to operate.
- Q: Explain stream-table duality (KStream vs KTable).
  A: A KStream is an unbounded log of independent events (facts); a KTable is a
     changelog read as the LATEST value per key (an upsert view; None =
     tombstone/delete). Aggregate a stream keyed by k and you get a table;
     observe the sequence of updates to a table and you get a stream. Two views
     of the same data.
- Q: How is state made fault-tolerant without a database?
  A: Each stateful operator keeps a local KV STATE STORE (RocksDB) for speed, and
     dual-writes every update to a compacted CHANGELOG TOPIC in Kafka for
     durability. On crash/rebalance, a new instance REPLAYS the changelog to
     rebuild the store, then resumes — state follows the partition.
- Q: KStream-KTable join vs KStream-KStream join?
  A: KStream-KTable is a LOOKUP/enrichment: each event is enriched with the
     table's current value for its key, and only the stream side drives output.
     KStream-KStream is a WINDOWED join of two event streams (matches within a
     time window). Both require co-partitioning (same key, same partition count).
- Q: Why are rebalances a top operational risk in Kafka Streams?
  A: A rebalance reassigns partitions (and their tasks + state) across instances;
     the new owner must RESTORE each store from its changelog before processing.
     Frequent rebalances (crashes, long GC, session timeouts) cause "rebalance
     storms" that stall processing during restore. Watch consumer lag, rebalance
     rate/duration, and restore time.
