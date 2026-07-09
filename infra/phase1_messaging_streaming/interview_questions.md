# Interview Questions — phase1_messaging_streaming

_Infrastructure curriculum, Phase 1 (Messaging & Event Streaming). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each. Lean into the operational answers ("what do you alert on", "when would you pick X over Y") — that is what these rounds test._

## Kafka (Day 01)

- "Kafka guarantees ordering — at what granularity, and how do you keep two related events ordered at scale?" — Confluent (Day 01)
- "Explain consumer groups and rebalancing. If a topic has 12 partitions and I add a 20th consumer, what happens?" — LinkedIn (Day 01)
- "A consumer group's lag is climbing steadily. Walk me through how you'd diagnose and fix it." — Uber (Day 01)
- "Is Kafka exactly-once real or marketing? Explain the idempotent producer and transactions, and where EOS stops holding." — Confluent (Day 01)
- "acks=1 vs acks=all with min.insync.replicas=2 — what's the durability-vs-latency tradeoff, and what happens on a leader failure in each case?" — Stripe (Day 01)
- "What exactly is an under-replicated partition, and why do you page on it? What about offline partitions?" — Netflix (Day 01)
- "You're on call for a Kafka cluster. What are the five metrics on your dashboard and which one wakes you at 3am?" — DoorDash (Day 01)
- "Design an order-events pipeline where a fraud service, a warehouse loader, and a search indexer all consume the same stream independently. Why Kafka?" — Amazon (Day 01)
- "When would you NOT use Kafka? Give a concrete workload and name what you'd use instead." — Uber (Day 01)
- "Explain log compaction. When would you set cleanup.policy=compact instead of time retention?" — Confluent (Day 01)
- "Walk me through the three offsets for a consumer — log-end, position, committed — plus the high watermark. Which does a consumer resume from after a crash, and which caps what it can read?" — Confluent (Day 01)
- "A batch was delivered to my consumer but the offset never moved. My teammate says the broker auto-advances offsets on delivery — correct them, and tell me what actually commits." — Uber (Day 01)
- "Who owns partition and replica state transitions, and why can't a broker just promote itself to leader? Give me one transition the controller would reject." — DE Shaw (Day 01)
- "Differentiate the group coordinator from the group leader. Where does the partition-assignment algorithm actually execute, and why does that let me ship a custom assignor without touching the broker?" — LinkedIn (Day 01)
- "`max.in.flight.requests.per.connection > 1` plus retries — what can go wrong with ordering, and how do you keep records ordered while still batching?" — Stripe (Day 01)
- "With acks=all, RF=N, min.insync.replicas=M, how many broker failures keep me writable vs merely readable? And why isn't 'just add partitions' free — what runs out on the broker?" — DE Shaw (Day 01)

## Pulsar (Day 02)

- "Pulsar vs Kafka in one sentence — then tell me the operational cost of that difference." — StreamNative (Day 02)
- "Explain Pulsar's four subscription modes. Which one gives me a work queue AND per-key ordering?" — Splunk (Day 02)
- "Why can a Pulsar topic outgrow a single node when a Kafka partition can't?" — Yahoo (Day 02)
- "You need strict multi-tenancy: many teams, one cluster, isolated quotas and retention. Kafka or Pulsar, and why?" — Tencent (Day 02)
- "What's the Pulsar analogue of consumer lag, and what else is on your BookKeeper dashboard?" — StreamNative (Day 02)

## RabbitMQ (Day 03)

- "Walk me through the AMQP model — a message goes from publish to a consumer. Where does routing happen?" — Stripe (Day 03)
- "Compare direct, topic, and fanout exchanges with a concrete routing example each." — DoorDash (Day 03)
- "A message keeps failing and being redelivered forever. How do you stop the poison-message loop without losing the data?" — Instacart (Day 03)
- "Build a delayed-retry with backoff in RabbitMQ. What primitives do you use?" — Reddit (Day 03)
- "When does a broker beat a log? Give me two workloads where you'd choose RabbitMQ over Kafka." — Stripe (Day 03)
- "Producers suddenly can't publish and connections show 'blocked'. What happened and what do you check?" — DoorDash (Day 03)
- "Is a channel a TCP connection? Explain the relationship and give me the connection-per-operation and shared-channel-across-threads anti-patterns." — Stripe (Day 03)
- "I published a message and it vanished — no error, no queue got it. What does an exchange store, and what two mechanisms would have surfaced that drop?" — Datadog (Day 03)
- "How do you know a publish actually landed? Explain publisher confirms, and for a quorum queue tell me exactly when the confirm fires." — Stripe (Day 03)
- "My colleague says RabbitMQ throttles a fast publisher by withholding TCP ACKs. Correct them — walk the credit-based flow control across queue, channel, and connection, and say what physically blocks the publisher." — DE Shaw (Day 03)
- "One noisy publisher stalled consumers on a totally unrelated queue. How is that even possible, and what's the structural fix?" — Uber (Day 03)
- "A queue has consumers but keeps growing and one core is pegged. Why is a single queue throughput-capped, and how do you shard it?" — Datadog (Day 03)

## Cloud queues: Kinesis / SQS / SNS (Day 04)

- "Kinesis vs SQS vs SNS — when do you reach for each? Give a one-line rule." — Amazon (Day 04)
- "Explain SQS visibility timeout end to end. What delivery guarantee do you get, and how do you size the timeout?" — Amazon (Day 04)
- "Standard vs FIFO SQS — what do you give up for exactly-once-in-group ordering?" — Stripe (Day 04)
- "Design a durable fan-out: one 'order placed' event must reach billing, shipping, and analytics, each draining at its own pace with poison-message safety." — Netflix (Day 04)
- "How does Kinesis scale, and what metric tells you a consumer is falling behind?" — DoorDash (Day 04)
- "When would you NOT use SQS? Name the alternative for replay and for content-based routing." — Coinbase (Day 04)

## Cross-cutting (Days 01–04)

- "Kafka vs RabbitMQ vs SQS — give me the decision tree you'd draw on the whiteboard for choosing a messaging backbone." — Airbnb (Day 01, 03, 04)
- "Every one of these systems is at-least-once by default. What does that force you to build, and how do you make a downstream write idempotent?" — Stripe (Day 01, 03, 04)
- "For each system, name the single metric you'd alert on for 'consumers are falling behind' — Kafka, Pulsar, RabbitMQ, SQS, Kinesis." — Datadog (Day 01-04)
- "Design a message-queue system with pub/sub; compare your design to Kafka and RabbitMQ." — Rubrik (Day 01, 03)
