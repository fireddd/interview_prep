# Pop Quiz — Infrastructure, Phase 1: Messaging & Streaming

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech kafka`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Kafka — `day_01_kafka.py`
1. At the storage level, what exactly IS a Kafka topic, and what does a consumer track to read it?
2. How does a producer choose a partition, and what does providing a KEY buy you?
3. What is a consumer group, how does it scale out reads, and what caps that parallelism?
4. Explain Kafka's durability contract: `acks=all`, `min.insync.replicas`, and the ISR — and what happens when the leader dies?
5. Delivery semantics are a commit-timing choice — contrast at-least-once and at-most-once, and where does Kafka's exactly-once STOP?
6. What is consumer lag, and why do you alert on its GROWTH rather than an absolute value?
7. When should you NOT reach for Kafka, and what do you use instead?
8. What is a rebalance, and why is a "rebalance storm" a classic outage?
9. Name the THREE offsets in play for a partition-consumer pair, plus the high watermark — which one does a consumer resume from after a crash, and which bounds what it can even read?
10. Auto-commit sounds like the broker advancing your offset as it delivers. Why is that wrong, and what actually moves a group's committed offset?
11. Who drives a partition's and a replica's state transitions, and why does that matter? Give one illegal transition each.
12. Distinguish the group COORDINATOR from the group LEADER, and say where the partition-assignment logic actually runs. Walk the join/sync handshake.
13. Explain `linger.ms`, `batch.size`, `buffer.memory`, and `max.in.flight.requests.per.connection` — which one can REORDER records on a retry, and how do you keep order? Then: retriable vs non-retriable errors, one example each.
14. With `acks=all`, `replication.factor=N`, `min.insync.replicas=M`, how many broker failures can you tolerate and stay WRITABLE vs READABLE? And why does raising partition count carry a real per-broker cost (think disk)?

## Pulsar — `day_02_pulsar.py`
1. What is Pulsar's headline architectural difference from Kafka, and what three things does it buy?
2. What is BookKeeper's role, and why can a Pulsar topic exceed one node's disk when a Kafka partition can't?
3. Walk the four subscription modes and the guarantee each gives.
4. Which subscription mode has no native Kafka equivalent, and what problem does it solve?
5. Where is consumption position stored, and what can Pulsar do that a single Kafka offset can't?
6. When should you NOT pick Pulsar over Kafka?
7. How does Pulsar address a topic, and why is multi-tenancy first-class?

## RabbitMQ — `day_03_rabbitmq.py`
1. In AMQP, why don't publishers publish to a queue directly, and what decides where a message lands?
2. Contrast the four exchange types, and explain the two topic wildcards.
3. How does the ack model work, and why must handlers be idempotent?
4. What is a dead-letter exchange, and name the three things that dead-letter a message.
5. How do you build a "delayed retry" out of TTL + a DLX?
6. What does prefetch (QoS) control, and why does it matter?
7. When should you NOT use RabbitMQ, and what do you reach for instead?
8. "Producers suddenly can't publish." What's the classic RabbitMQ-specific cause?
9. Is a channel a TCP connection? Explain the relationship, and why you open a channel per task but not a connection per operation. What's the one hard rule about channels and threads?
10. What does an exchange actually store, and what happens to a message that matches no binding? Give the two ways to stop losing it silently.
11. Plain `basic.publish` is fire-and-forget — what can silently swallow a message, and what mechanism tells the publisher it actually landed? For a quorum queue, when is the confirm sent?
12. Contrast `basic.ack`, `basic.nack`, and `basic.reject`, and what each `requeue` value does. Why prefer nack over reject?
13. Walk RabbitMQ's three-level internal flow control. When a publisher is throttled, what physically stops it — withheld application ACKs, or something else? How is a resource alarm different?
14. Why can one high-volume publisher stall an unrelated CONSUMER, and what's the structural fix? Separately: a single queue's throughput is capped — why, and how do you get past it?

## Cloud Queues — `day_04_cloud_queues.py`
1. Give the one-line identity of Kinesis, SQS, and SNS, and how each one's storage model differs.
2. Explain SQS's visibility timeout and how it produces at-least-once. What breaks if the timeout is shorter than processing?
3. Standard vs FIFO SQS — what's the trade-off?
4. How do you fan one event out to many services DURABLY, and why isn't SNS alone enough?
5. How does Kinesis scale, and how do its ordering and replay compare to SQS?
6. Which of the three do you pick for which job?
7. When should you NOT use these managed primitives, and what do you use instead?
8. What health signal tells you Kinesis is falling behind, versus SQS?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Kafka
1. A topic is split into P PARTITIONS, each an ordered, immutable, append-only
   LOG of records addressed by a monotonically increasing OFFSET. It is not a
   queue — nothing is deleted on read. A consumer tracks its own OFFSET (the
   index of the next record to read) per partition and advances it at its own
   pace; data is retained by time/size regardless of who has consumed it.
2. With no key, records go round-robin/sticky across partitions for throughput.
   With a KEY, partition = `hash(key) % P`, so every record for the same key
   (e.g. one `user_id`) lands on the SAME partition and stays ordered relative to
   the others. Ordering is guaranteed WITHIN a partition, never across them.
3. A consumer group is consumers sharing a `group.id`; each partition is assigned
   to exactly ONE consumer in the group, so reads scale out while per-partition
   order is preserved. Partition count is the unit of parallelism — more
   consumers than partitions leaves the extras idle.
4. Each partition has a LEADER and N-1 FOLLOWERS; the ISR (in-sync replicas) is
   the leader plus followers caught up within `replica.lag.time.max.ms`.
   `acks=all` + `min.insync.replicas=2` means a write is ACKed only once it's on
   the leader AND enough ISR followers. On leader death the controller elects a
   new leader FROM THE ISR — an out-of-sync replica isn't eligible unless
   `unclean.leader.election=true` (which trades durability for availability).
5. Commit the offset AFTER processing => at-least-once (a crash before commit
   re-delivers already-processed records, so downstream must be idempotent).
   Commit BEFORE processing => at-most-once (a crash loses in-flight records).
   Exactly-once (idempotent producer + transactions + `read_committed`) holds
   only for Kafka->Kafka; an EXTERNAL side effect (charging a card) still needs
   its own idempotency key.
6. lag = `log_end_offset(partition) - committed_offset(group)`: how many records
   the group hasn't consumed. A big-but-stable lag can be fine; sustained GROWTH
   means consumers can't keep up (slow downstream, a stuck partition, a rebalance
   storm) and data freshness is slipping — that's the real signal, not the number.
7. When you need per-message ROUTING by pattern, priorities, selective
   ack/requeue, or a work queue that deletes on ack — use RabbitMQ (Day 03). For
   a simple managed queue or fan-out on AWS, use SQS/SNS (Day 04). For
   request/response or ultra-low latency, use gRPC/HTTP. Kafka is overkill at
   small scale.
8. A rebalance is Kafka reassigning partitions across a consumer group when
   membership changes (a consumer joins/leaves/times out). During it, processing
   pauses. A "rebalance storm" is repeated rebalances — from crashes, long GC
   pauses, or too-short session timeouts — that stall the group in a loop so it
   never makes progress. Cooperative/incremental rebalancing narrows the stall.
9. (a) LOG-END OFFSET (LEO) = the next offset to be WRITTEN, owned by the leader,
   nothing to do with consumers. (b) CURRENT POSITION = where the consumer reads
   next, in-memory, advances on every `poll()`. (c) COMMITTED OFFSET = the last
   offset durably saved for the GROUP in `__consumer_offsets`. A crash/rebalance
   resumes from COMMITTED (never from the in-memory position) — the gap
   `position - committed` is the reprocessing window. The HIGH WATERMARK is the
   highest offset replicated to all ISR members; a consumer can only read up to
   the HW, so the LEO on the leader can run ahead of what any consumer can see.
10. Delivery and commit are completely separate actions — the BROKER never
    advances a group's offset just because it handed you records. Auto-commit is
    a CLIENT-side periodic commit that runs INSIDE `poll()`: on each poll the
    client checks whether `auto.commit.interval.ms` has elapsed and, if so,
    commits the last-returned position. The offset only moves when something
    (auto-commit or your own `commit()`) explicitly writes to `__consumer_offsets`
    — a batch already handed to your app can sit uncommitted forever if you never
    poll again.
11. The CONTROLLER (a broker, elected via KRaft or historically ZooKeeper) drives
    every transition — brokers don't change their own partition/replica state
    unilaterally. Partition: `NonExistent -> New -> Online <-> Offline`; an
    illegal jump like `NonExistent -> Online` (skipping New) is rejected. Replica:
    `New -> Online -> Offline -> NonExistent`; `New -> NonExistent` is illegal —
    a NewReplica can only become a follower (Online) first. It matters because
    the controller owns leader election from the ISR when a partition goes Offline.
12. The COORDINATOR is a BROKER (chosen by hashing `group.id` to a
    `__consumer_offsets` partition); it tracks membership, heartbeats, stores
    committed offsets, and TRIGGERS rebalances. The LEADER is a CONSUMER — the
    FIRST to JoinGroup — and it runs the partition-assignment strategy CLIENT-side.
    Handshake: `FindCoordinator -> JoinGroup` (coordinator names the first joiner
    leader and hands IT the member list) `-> SyncGroup` (leader computes the
    assignment and uploads it; the coordinator fans each member its slice)
    `-> Heartbeat`. Because assignment runs on the client, you can ship a custom
    assignor with no broker change.
13. `linger.ms` = how long to wait to batch before sending (latency vs
    throughput); `batch.size` = per-PARTITION batch cap; `buffer.memory` = total
    producer RAM for un-acked batches — when full, `send()` blocks up to
    `max.block.ms` then throws (the classic backpressure stall).
    `max.in.flight.requests.per.connection > 1` can REORDER records on a retry;
    set `enable.idempotence=true` (caps in-flight at 5 and uses PID+sequence to
    preserve order even with retries). RETRIABLE errors are retried internally
    until `delivery.timeout.ms` (e.g. `NotEnoughReplicas`, `NotLeaderForPartition`,
    `RequestTimedOut`); NON-RETRIABLE fail fast (e.g. `RecordTooLarge`,
    `AuthorizationException`, `SerializationException`) — retrying can't help.
14. You tolerate `N-M` failures and stay WRITABLE (the ISR must be >= M or the
    leader rejects writes with `NotEnoughReplicas` — a deliberate CP choice), and
    `N-1` failures and stay READABLE (any surviving replica can serve once elected).
    Canonical: N=3, M=2, acks=all. Partition cost: each partition is a directory
    of segment files, and every broker holds OPEN FILE HANDLES for the `.log`,
    `.index`, and `.timeindex` of every segment of every partition it hosts — so
    total open files scale with partitions x segments, driving the `ulimit -n` you
    must provision (plus longer leader elections and more replication fetches).

## Pulsar
1. It SEPARATES serving from storage: stateless BROKERS handle client traffic
   while a separate cluster (Apache BookKeeper) durably stores the log — versus
   Kafka's broker-owns-its-disks model. It buys fast broker failover with NO data
   copy (another broker just points at the same store), INDEPENDENT scaling of
   serving vs storage, and topics BIGGER than one node's disk.
2. BookKeeper is the storage layer (the "bookies"); a topic's log is a chain of
   LEDGERS striped and replicated across ALL bookies. Because storage is
   segment-centric and not pinned to one broker's disk, a single topic/partition
   can exceed one node's capacity and adding a bookie instantly shares new writes
   — no partition-by-partition data rebalance the way Kafka needs.
3. EXCLUSIVE: only one consumer may attach (strict single reader, strict order).
   FAILOVER: many attach but only the ACTIVE one gets messages; the rest are hot
   standbys that take over in order (ordered + HA). SHARED: round-robin fan-out
   across all consumers for throughput, NO ordering (a work queue). KEY_SHARED:
   like shared but same KEY always goes to the same consumer — per-key ordering
   AND horizontal scale.
4. KEY_SHARED — a work queue that still preserves per-key ordering while scaling
   across many consumers. Kafka has no native equivalent; you'd emulate it by
   partitioning by key, which couples parallelism to partition count.
5. Server-side, as a managed CURSOR per SUBSCRIPTION in BookKeeper, tracking
   INDIVIDUAL acks. So Pulsar can ack out of order and redeliver only the GAPS,
   unlike Kafka's single high-water-mark offset per partition (which can only
   move forward as a whole).
6. When your org already runs Kafka and the ECOSYSTEM matters (Connect, Streams,
   ksqlDB, Debezium, hiring pool), or you want the SIMPLEST ops footprint —
   Pulsar is two systems (brokers + BookKeeper, plus metadata store), more moving
   parts. At small scale a RabbitMQ/SQS is enough; for a broad managed market
   Kafka's (MSK, Confluent Cloud) is bigger.
7. As `tenant/namespace/topic`. Quotas, auth, retention, and geo-replication are
   set per tenant/namespace — Pulsar was built to be ONE shared cluster for many
   teams with isolation, not a cluster per team, and it handles millions of
   lightweight topics better than Kafka.

## RabbitMQ
1. Publishers publish to an EXCHANGE with a routing key; the exchange's TYPE +
   BINDINGS decide which QUEUES get a copy. A message can fan out to many queues
   or match none (dropped/returned). This indirection is what gives per-message
   routing that a partitioned log can't express.
2. DIRECT: deliver to queues whose binding key == routing key exactly. TOPIC:
   dot-separated routing key with wildcard bindings — `*` matches exactly ONE
   word, `#` matches ZERO OR MORE words (`order.*.eu` matches `order.created.eu`
   but not `order.created.us`). FANOUT: ignore the key, broadcast to every bound
   queue. HEADERS: match on header attributes instead of the routing key (rare).
3. A delivered message is "unacknowledged" until the consumer ACKs it: ack =>
   broker drops it; nack/reject with `requeue=true` => back on the queue;
   `requeue=false` => dead-lettered or discarded. A consumer that dies WITHOUT
   acking triggers redelivery to another consumer — so it's at-least-once and
   handlers must be idempotent.
4. A DLX is an exchange a queue names for messages that are (a) rejected with
   `requeue=false`, (b) exceed a TTL, or (c) exceed a max-length. Those three
   triggers republish the message to a parking-lot queue for inspection/retry
   instead of losing it — the poison-message pattern.
5. A "delayed retry" is a queue with a per-message/per-queue TTL whose DLX routes
   expired messages BACK to the main exchange. The message sits in the TTL queue
   for the delay, expires, and is dead-lettered back for reprocessing — a delay
   timer built from TTL + DLX.
6. Prefetch (QoS) limits how many UNACKED messages a single consumer holds at
   once, so one slow consumer can't hog a batch of the queue while others sit
   idle — it's the round-robin fairness knob for competing workers.
7. For high-throughput event STREAMING with REPLAY and many independent consumers
   of the same stream, or event sourcing / reprocessing history — a classic queue
   deletes on ack and can't cheaply replay. Use Kafka/Pulsar (Day 01/02). A
   broker that tracks per-message state also costs more per message at
   millions/sec than an append-only log.
8. A MEMORY or DISK high-watermark alarm: RabbitMQ BLOCKS publishers to protect
   the node when it's low on RAM/disk. Check queue depth, node memory/disk free,
   and the connection blocked/blocking state — deep queues (a broker built to
   stay shallow and delete on ack) are the usual root cause.
9. No. A CONNECTION is one TCP socket (auth handshake, optional TLS). A CHANNEL
   is a lightweight LOGICAL connection MULTIPLEXED over that one socket — many
   channels share one TCP connection, each with its own AMQP method stream. You
   open a channel per logical task because it's cheap; opening a fresh TCP
   connection per operation is the anti-pattern (setup cost + an Erlang process
   per connection on the broker). The hard rule: a channel is NOT thread-safe —
   never share one channel across threads.
10. Nothing — an exchange is a stateless ROUTING FUNCTION (routing key + type +
    bindings in, destination queues out); it has no storage and remembers nothing.
    A message matching NO binding is SILENTLY DROPPED by default. Two ways to stop
    that: publish with `mandatory=true` (unroutable messages are returned via
    `basic.return`), or configure an ALTERNATE EXCHANGE (unroutable messages are
    republished there). Durability lives in the QUEUE (durable queue,
    `delivery_mode=2`, publisher confirms), never in the exchange.
11. Plain `basic.publish` is fire-and-forget — no matching queue, a crash before
    persistence, or a connection reset can drop the message and the publisher
    never finds out. PUBLISHER CONFIRMS add an async broker-side ack per message,
    returned only once it's safely persisted. For a QUORUM queue the confirm is
    sent only after the message is replicated to a MAJORITY of the queue's members,
    not just written to one node. Batch confirms (publish N, wait for the Nth) for
    throughput, since a confirm covers everything up to its delivery tag.
12. `basic.ack` = "done," broker drops it. `basic.reject` fails exactly ONE
    message; `basic.nack` can fail MANY at once via `multiple=true`, so nack is a
    strict superset of reject — prefer nack. `requeue=true` puts the message back
    on the queue for redelivery (risk: a poison message hot-loops forever);
    `requeue=false` routes it to the queue's DEAD-LETTER EXCHANGE if configured,
    else discards it.
13. Flow control is CREDIT-BASED across three Erlang processes: queue -> channel
    -> connection reader. When the queue can't keep up it stops granting credit to
    its channel; the channel, out of credit, stops granting to the connection
    reader; the reader, out of credit, STOPS READING THE SOCKET. So the physical
    throttle is TCP: the OS receive buffer fills, the TCP receive WINDOW closes,
    and the publisher's `send()` blocks at the socket level — NOT withheld
    application ACKs (a common myth). A RESOURCE ALARM is different: crossing
    `vm_memory_high_watermark` or `disk_free_limit` BLOCKS every publishing
    connection outright (`connection.blocked`) — a hard stop for the whole node,
    versus credit control's gradual per-queue throttle.
14. Because if a publisher and consumer for different queues share one TCP
    connection, blocking that connection (an alarm, or credit exhaustion
    propagating outward) stalls the consumer too — the queue it was draining backs
    up, pressure rises, feedback loop. Structural fix: give high-traffic queues
    their OWN connections and never share a connection between publishers and
    consumers. Separately: a single queue is ONE Erlang process pinned to one core
    on one node — a hard throughput ceiling. SHARD it: bind N queues to the
    exchange (consistent-hash / sharding plugin) so publishes spread across N
    independent queue processes, potentially on N nodes.

## Cloud Queues
1. KINESIS = a managed sharded LOG (Kafka-shaped): ordered per shard, replayable
   within retention. SQS = a managed QUEUE: pull-based, delete-on-ack, no
   consumer-side replay. SNS = a managed pub/sub TOPIC: push-based fan-out that
   stores NOTHING. Log vs queue vs push topic — that's the whole decision.
2. On `ReceiveMessage` a message becomes INVISIBLE to others for
   `visibility_timeout` seconds instead of being deleted; `DeleteMessage` after
   processing removes it for good. If the consumer crashes or doesn't delete
   before the timeout, the message becomes VISIBLE again and is redelivered =>
   at-least-once. If the timeout is shorter than your processing time, a
   still-in-flight message is redelivered to a second worker — spurious duplicate
   work. Set it above your p99 processing time.
3. STANDARD: near-unlimited throughput, BEST-EFFORT ordering, at-least-once with
   occasional DUPLICATES (handlers must be idempotent). FIFO: strict ordering +
   exactly-once processing WITHIN a message group + a dedup window, but capped at
   ~300-3000 msg/s. You trade throughput for ordering + dedupe.
4. SNS -> SQS: publish once to the SNS topic and subscribe one SQS queue per
   service, so each consumer gets its OWN durable, independently-drainable copy
   with its own DLQ. SNS alone is push-and-forget (with retries) and stores
   nothing — the SQS buffer is what adds durability and lets each consumer pace
   itself.
5. Kinesis throughput is PER-SHARD (1MB/s or 1000 rec/s write, 2MB/s read); you
   scale by RESHARDING (split/merge). Order holds per shard (partition-key ->
   shard) and data is retained (24h default, up to 365 days) so MANY consumers
   can read independently and REPLAY. SQS deletes on ack, has no offset, and
   can't replay; Standard SQS is only best-effort ordered.
6. KINESIS: streaming ingest needing ordering-per-key AND replay / multiple
   consumers off one stream (a managed Kafka-like log). SQS: decouple and buffer
   work between services, a task queue with competing workers, absorb bursts —
   the default "just give me a durable queue." SNS: fan-out one event to many
   subscribers (SQS, Lambda, HTTP, email/SMS). SNS + SQS together is the standard
   durable event-fan-out backbone.
7. For per-message ROUTING/priorities/complex topologies use RabbitMQ (SQS has no
   priorities, SNS only fans out). For REPLAY you can't get from SQS (no offset),
   use Kinesis/Kafka. If you're multi-cloud/on-prem or need rich stream
   processing, Kafka/Pulsar (Kinesis is AWS-only and shard-capped). Payloads over
   256 KB go to S3 with a pointer. At-least-once still means you own idempotency.
8. Kinesis: `GetRecords.IteratorAgeMilliseconds` (how old the records being read
   are) — its consumer-lag equivalent. SQS: `ApproximateAgeOfOldestMessage` (the
   age of the oldest un-deleted message) plus `ApproximateNumberOfMessagesVisible`
   — a climbing oldest-message age means consumers can't keep up.
