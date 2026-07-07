# Recall — Phase 1: Messaging & Streaming

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track infra/phase1_messaging_streaming`.

## Day 01 — Apache Kafka: the partitioned log
- Q: Why does Kafka only guarantee ordering within a partition, and what's the
     cost of forcing total order?
  A: A topic is split into P independent append-only logs; records get a
     per-partition offset, and there is no cross-partition sequencer. Producing
     with a KEY sends related records (hash(key)%P) to one partition so they
     stay ordered. Total order needs a single partition — which caps parallelism
     to one consumer, killing throughput.
- Q: Delivery semantics are a "commit-timing choice" — explain both directions
     and which failure each produces.
  A: Commit the offset AFTER processing => at-least-once: a crash before commit
     re-delivers already-processed records (so downstream must be idempotent).
     Commit BEFORE processing => at-most-once: a crash loses in-flight records.
     The offset is just a bookmark; when you save it decides the guarantee.
- Q: Is Kafka's exactly-once real, and where does it stop?
  A: Real for Kafka->Kafka only: idempotent producer (PID + per-partition
     sequence dedups retried batches) + transactions (atomic multi-partition
     write + offset commit) + consumer read_committed. An EXTERNAL side effect
     (charging a card) still needs its own idempotency key — EOS doesn't cover it.
- Q: Consumer lag is the headline metric — define it and say why you alert on
     its growth, not an absolute value.
  A: lag = log_end_offset(partition) - committed_offset(group): how many records
     the group hasn't consumed. A big-but-stable lag can be fine; sustained
     GROWTH means consumers can't keep up (slow downstream, stuck partition,
     rebalance storm) and data freshness is slipping — that's the real signal.
- Q: What does log compaction change about a topic, and what does it enable?
  A: cleanup.policy=compact keeps only the LATEST record per key forever instead
     of expiring by time/size. The log becomes a materializable changelog/table
     — exactly what Kafka Streams state stores and Connect rely on to rebuild
     state from the topic.

## Day 02 — Apache Pulsar: broker/storage separation
- Q: What is Pulsar's headline architectural difference from Kafka, and what
     three things does it buy?
  A: It SEPARATES serving (stateless brokers) from storage (Apache BookKeeper),
     vs Kafka's broker-owns-its-disks. Buys: fast broker failover with no data
     copy (another broker just points at the same store), independent scaling of
     serving vs storage, and topics bigger than one node's disk.
- Q: Why can a Pulsar topic outgrow a single node when a Kafka partition can't?
  A: Segment-centric storage: a topic's log is a chain of LEDGERS striped across
     ALL bookies, not pinned to one broker's disk. Adding a bookie shares new
     writes immediately, so a single topic isn't capped by one node's capacity.
- Q: Walk the four subscription modes and the guarantee each gives.
  A: Exclusive = one consumer, strict order. Failover = many attach but only the
     active one gets messages; ordered hot standbys take over on death (ordered
     + HA). Shared = round-robin fan-out, no order (work queue). Key_Shared =
     shared but same key -> same consumer: per-key order AND horizontal scale.
- Q: Which mode has no direct native Kafka equivalent, and what problem does it
     solve?
  A: Key_Shared — a work queue that still preserves per-key ordering while
     scaling across consumers. In Kafka you'd emulate it with partitions-by-key.
- Q: Where does Pulsar store consumption position, and what does that let it do
     that a Kafka offset can't?
  A: Server-side, as a managed CURSOR per subscription in BookKeeper, tracking
     INDIVIDUAL acks. So it can ack out of order and redeliver only the gaps,
     unlike Kafka's single high-water-mark offset per partition.

## Day 03 — RabbitMQ: the AMQP broker
- Q: In AMQP, why do publishers never publish to a queue directly, and what
     decides where a message lands?
  A: Publishers publish to an EXCHANGE with a routing key; the exchange's TYPE +
     BINDINGS decide which queues get a copy. A message can fan out to many
     queues or match none (dropped). This indirection is what gives per-message
     routing a partitioned log can't express.
- Q: Contrast the four exchange types.
  A: DIRECT = deliver where binding key == routing key exactly. TOPIC = wildcard
     patterns on dot-separated words (* = exactly one word, # = zero or more
     words). FANOUT = ignore the key, broadcast to every bound queue. HEADERS =
     match on header attributes instead of the routing key.
- Q: How does RabbitMQ handle a poison message so it's neither lost nor
     infinitely redelivered?
  A: The consumer nacks/rejects with requeue=false (or the message hits a TTL /
     max-length). If the queue names a DEAD-LETTER EXCHANGE, it's republished to
     a parking-lot queue for inspection/retry. A delayed retry = a TTL queue
     whose DLX routes back to the main exchange after the delay.
- Q: Why must RabbitMQ handlers be idempotent, and why does it degrade on deep
     queues (vs Kafka)?
  A: Delivery is at-least-once: an unacked message (consumer died mid-process)
     is redelivered. And it tracks per-message state + pushes to consumers, so
     very deep queues cause memory/paging pressure — a log is built for deep
     backlogs, a broker is built to keep queues short and delete on ack.
- Q: A team says "producers suddenly can't publish." What's the likely
     RabbitMQ-specific cause?
  A: A memory or disk high-watermark alarm: RabbitMQ BLOCKS publishers to
     protect the node. Check queue depth, node memory/disk free, and the
     connection blocked/blocking state.

## Day 04 — Cloud queues: Kinesis vs SQS vs SNS
- Q: Give the one-line identity of Kinesis, SQS, and SNS and how their storage
     model differs.
  A: Kinesis = managed sharded LOG (ordered per shard, replayable within
     retention). SQS = managed QUEUE (pull, delete-on-ack, no replay). SNS =
     pub/sub fan-out (push, stores nothing). Log vs queue vs push topic.
- Q: Explain SQS visibility timeout and how it produces at-least-once.
  A: On ReceiveMessage the message goes INVISIBLE for T seconds instead of being
     deleted. DeleteMessage after processing removes it; if you crash or don't
     delete before T, it becomes visible again and is redelivered => at-least-
     once. Set T > your p99 processing time or you get spurious redeliveries.
- Q: Standard vs FIFO SQS — the trade?
  A: Standard = near-unlimited throughput, best-effort ordering, at-least-once
     with occasional duplicates. FIFO = strict order + exactly-once processing
     within a message group + a dedup window, but throughput-capped (~300 msg/s,
     3000 with batching). You trade throughput for ordering + dedupe.
- Q: How do you fan one event out to several services DURABLY, and why isn't SNS
     alone enough?
  A: SNS -> SQS: publish once to the topic, subscribe one SQS queue per service,
     so each gets its own durable, independently-drained copy with its own DLQ.
     SNS alone is push-and-forget (with retries) and stores nothing; the SQS
     buffer adds durability and lets each consumer pace itself.
- Q: How does Kinesis scale, and what's its lag metric vs SQS's health signal?
  A: Throughput is per-shard (1MB/s or 1000 rec/s write); you scale by
     RESHARDING (split/merge). Its lag metric is
     GetRecords.IteratorAgeMilliseconds. SQS's key "falling behind" signal is
     ApproximateAgeOfOldestMessage (age of the oldest un-deleted message).
