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

## Day 01 — Apache Kafka: the partitioned log (deepened)
- Q: Name the three offsets for a partition-consumer pair and the high watermark;
     which does a consumer resume from, and which bounds what it can read?
  A: LOG-END OFFSET (LEO) = next offset to be written (leader-owned). CURRENT
     POSITION = next offset to read, in-memory, advances on poll(). COMMITTED
     OFFSET = last offset durably saved for the GROUP in __consumer_offsets. A
     crash resumes from COMMITTED (not the in-memory position); the gap is the
     reprocessing window. The HIGH WATERMARK = highest offset replicated to all
     ISR members, and a consumer can only read up to it — so LEO can run ahead
     of what any consumer can see.
- Q: Does the broker advance a consumer group's offset when it delivers records?
  A: No. Delivery and commit are separate. Auto-commit is a CLIENT-side periodic
     commit that runs INSIDE poll() — the client checks whether
     auto.commit.interval.ms elapsed and commits the last-returned position. The
     offset moves only when something (auto-commit or your commit()) writes to
     __consumer_offsets; a delivered-but-uncommitted batch can sit forever.
- Q: Who drives partition/replica state transitions, and give one illegal move
     each?
  A: The CONTROLLER (a broker, KRaft or ex-ZooKeeper) drives them all — brokers
     don't change their own state. Partition: NonExistent -> New -> Online <->
     Offline; NonExistent -> Online (skipping New) is illegal. Replica: New ->
     Online -> Offline -> NonExistent; New -> NonExistent is illegal — a
     NewReplica can only become a follower first.
- Q: Coordinator vs leader — which is a broker, which is a consumer, and where
     does assignment run?
  A: The COORDINATOR is a BROKER (group.id hashed to a __consumer_offsets
     partition): tracks membership/heartbeats/offsets and triggers rebalances.
     The LEADER is the FIRST CONSUMER to JoinGroup and runs the assignment
     strategy CLIENT-side. Handshake: FindCoordinator -> JoinGroup (first joiner
     named leader, gets the member list) -> SyncGroup (leader computes + uploads,
     coordinator fans out) -> Heartbeat. Client-side assignment = custom assignor
     with no broker change.
- Q: max.in.flight > 1 with retries — what breaks, and how do you keep order?
     Then contrast retriable vs non-retriable errors.
  A: In-flight > 1 can REORDER records on a retry; set enable.idempotence=true
     (caps in-flight at 5, uses PID+sequence to preserve order despite retries).
     RETRIABLE errors are retried internally until delivery.timeout.ms
     (NotEnoughReplicas, NotLeaderForPartition, RequestTimedOut); NON-RETRIABLE
     fail fast (RecordTooLarge, Authorization, Serialization) — retrying won't help.
- Q: With acks=all, RF=N, min.insync.replicas=M: failure tolerance, and why is
     adding partitions not free?
  A: Tolerate N-M failures and stay WRITABLE (ISR < M => leader rejects writes
     with NotEnoughReplicas, a CP choice), N-1 and stay READABLE. Canonical
     N=3, M=2. Each partition is a directory of segments; every broker holds OPEN
     FILE HANDLES for the .log/.index/.timeindex of every segment of every
     partition it hosts, so open files scale with partitions x segments — that
     drives your ulimit -n (plus slower leader elections, more replication fetches).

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

## Day 03 — RabbitMQ: the AMQP broker (deepened)
- Q: Is a channel a TCP connection? Explain the relationship and the one hard
     rule about channels and threads.
  A: No. A CONNECTION is one TCP socket; a CHANNEL is a lightweight LOGICAL
     connection multiplexed over it — many channels share one socket, each with
     its own AMQP method stream. Open a channel per task (cheap); don't open a
     TCP connection per operation (expensive, one Erlang process each). Hard rule:
     a channel is NOT thread-safe — never share one across threads.
- Q: What does an exchange store, and what happens to an unroutable message?
  A: Nothing — an exchange is a stateless routing function (key + type + bindings
     in, queues out). A message matching no binding is SILENTLY DROPPED by
     default. Surface/avoid that with mandatory=true (returned via basic.return)
     or an ALTERNATE EXCHANGE (republished there). Durability lives in the QUEUE,
     never the exchange.
- Q: How do you know a publish actually landed, and when does a quorum queue send
     the confirm?
  A: Plain basic.publish is fire-and-forget (a missing queue, a crash before
     persist, or a reset can drop it silently). PUBLISHER CONFIRMS are an async
     per-message broker ack, sent only once the message is persisted — and for a
     QUORUM queue, only after replication to a MAJORITY of members. Batch confirms
     (wait for the Nth) for throughput.
- Q: How does RabbitMQ throttle a fast publisher — by withholding TCP ACKs?
  A: No. Flow control is CREDIT-BASED across queue -> channel -> connection
     reader: a slow queue stops granting credit up the chain until the connection
     reader STOPS READING THE SOCKET. Then TCP does the throttling — the receive
     buffer fills, the receive WINDOW closes, and the publisher's send() blocks.
     A RESOURCE ALARM (memory/disk high-watermark) is separate: a hard stop that
     blocks every publishing connection outright.
- Q: Why can one noisy publisher stall an unrelated consumer, and how do you get
     past a single queue's throughput ceiling?
  A: If a publisher and consumer share one TCP connection, blocking it stalls the
     consumer too — its queue stops draining, a feedback loop. Fix: dedicate
     connections to high-traffic queues and never share a connection between
     publishers and consumers. A single queue is ONE Erlang process on one core
     (a hard ceiling); SHARD it — bind N queues to the exchange (consistent-hash /
     sharding plugin) to spread across N queue processes on N nodes.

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
