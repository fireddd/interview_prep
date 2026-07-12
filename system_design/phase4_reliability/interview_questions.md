# Interview Questions — phase4_reliability

_High-Level System Design curriculum. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file._

- "State the CAP theorem precisely. Why is 'pick two of three' wrong?" — Amazon (Day 14)
- "During a network partition, what exactly are you choosing between, and give a real product where you'd pick availability over consistency." — Uber (Day 14)
- "Explain PACELC. Classify DynamoDB and Spanner, and say what each pays for its choice." — Amazon (Day 14)
- "Order these consistency models strongest to weakest and define each: linearizable, causal, read-your-writes, monotonic reads, eventual." — Google (Day 14)
- "A user posts a comment and must always see it, but the global comment count can lag. Which consistency guarantees does that require, and why is that a good tradeoff?" — Meta (Day 14)
- "Derive the quorum inequality R + W > N and prove why it prevents stale reads." — DE Shaw (Day 15)
- "With N=5 replicas, pick R and W for fastest reads, fastest writes, and a balanced default. What does each cost?" — Databricks (Day 15)
- "Does R + W > N give you linearizability? If not, what does it still fail to handle?" — Google (Day 15)
- "Sketch Raft at design altitude: terms, leader election, log replication, and how many nodes must ack a commit. Why is split-brain impossible?" — Rubrik (Day 15)
- "How does partition handling differ between a consensus-based store (Raft/Paxos) and an eventual-consistency store? Design the detection and recovery path." — Rubrik (Day 15)
- "Why do 'majorities always overlap', and how is that the same idea behind leaderless quorum reads and Raft leader election?" — Amazon (Day 15)
- "A downstream service gets slow and your service falls over. Walk me through every mechanism you'd add to stop the cascade." — Amazon (Day 16)
- "Design a circuit breaker. Name the three states and every transition, and when it calls the dependency vs fails fast." — Stripe (Day 16)
- "Why is exponential backoff without jitter dangerous? What does full jitter compute and what does it prevent?" — Uber (Day 16)
- "Which failures are safe to retry and which are not? How do retries interact with idempotency?" — Stripe (Day 16)
- "What is bulkhead isolation and what specific failure does it contain? Contrast it with a circuit breaker." — Netflix (Day 16)
- "A dependency is down. Design graceful degradation for a home-page render instead of returning a 500." — Airbnb (Day 16)
- "An order spans inventory, payment, and shipping — three services, three databases. How do you keep them consistent without a distributed transaction?" — Uber (Day 17)
- "Why is two-phase commit avoided across microservices? What exactly does it block on?" — Amazon (Day 17)
- "Design a saga for checkout. Show the compensating transactions and the order they run in when the third step fails." — DoorDash (Day 17)
- "Choreography vs orchestration for a saga — give a concrete tradeoff and say which you'd pick for a 6-step flow." — Uber (Day 17)
- "You must update your database and publish an event atomically, but there's no transaction across DB and broker. Solve it." — Stripe (Day 17)
- "A customer says 'we need exactly-once payment processing.' What do you actually build, and why is exactly-once delivery a myth?" — Stripe (Day 17)
- "Design idempotency keys for a payments API so clients can safely retry a charge. What do you store and for how long?" — Stripe (Day 17)
- "Design the reliability story for a ride-request flow end to end: which parts are CP, which are AP, where do you put retries, breakers, sagas, and idempotency?" — DE Shaw (Day 14-17)
- "You write to the database and then publish to Kafka. Walk me through exactly how these two stores diverge, and two ways to fix it." — Uber (Day 17, 17b)
  - _There's no transaction spanning the DB and the broker, so a crash between the two writes diverges them permanently: crash after the DB write but before publish → the DB changed and nobody was told; publish first then the DB write fails → a phantom event for a change that never committed. Retries can't help because the process can die at the worst moment every time. Fix 1 — outbox: write the business row and an outbox row in one local transaction, a relay ships the outbox at-least-once. Fix 2 — log-based CDC: tail the DB's own commit log so the capture IS the committed change, no second write to diverge._
- "What is log-based CDC and why is it better than polling the table with `updated_at > last_seen`?" — Stripe (Day 17b)
  - _CDC tails the database's own ordered commit log (Postgres WAL, MySQL binlog, Mongo oplog), typically via Debezium acting as a replication client, emitting one ordered event per row change into Kafka. Polling misses intermediate states (two updates between polls collapse to one), can't see deletes (the row is gone), and loads the primary with repeated scans. CDC captures every change, in commit order, including deletes, off the log the DB writes anyway — with no application change._
- "A CDC consumer keeping a search index in sync crashes mid-stream. How do you guarantee no change is lost and no change is double-applied?" — Airbnb (Day 17b)
  - _On restart the reader resumes from its last committed offset (LSN), so the last few events are redelivered — that's at-least-once delivery, which guarantees no loss. To avoid double-applying, the consumer applies idempotently: track the highest LSN applied per key (or use an upsert) and drop any event whose LSN ≤ the one already applied. at-least-once delivery + idempotent apply = effectively-once EFFECT. Exactly-once end-to-end is still a myth; don't promise it._
- "Name three systems you'd keep in sync via CDC instead of dual writes, and the guarantee each consumer must uphold." — Netflix (Day 17b)
  - _Cache invalidation, search-index sync (DB → Elasticsearch), warehouse/data-lake ingestion, cross-region replication, and event-driven microservices are the standard consumers. Each must apply events in commit order (per key/partition) and idempotently — tracking the last-applied LSN or using upserts — because CDC delivery is at-least-once and events may be redelivered after a crash. It's the generalization of the outbox pattern: same guarantee, zero application change._

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Closer to actually-reported prompts than the style-representative list above; the interviewer's follow-up ("the twist") is the valuable part. `↳ Src` links point to the source Medium interview write-ups._

- "Design the core of our payments API. A merchant wants to charge a card. Walk me through it." — Stripe (Day 17)
  - ↳ Src: [The Stripe SD Question That Separates Senior From Staff Engineers — T3CH](https://medium.com/h7w/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-ecb9a98af1fd)
  - ↳ Twist (verbatim): "Now the network flakes on the merchant's side and they retry the exact same request. What happens?" then "How do you guarantee this payment executes exactly once? Not at-least-once. Not at-most-once. Exactly once." The retry hits a DIFFERENT instance while the first is still processing and hasn't written its idempotency record yet.
  - ↳ Lesson: seniors optimize the happy path + scaling; staff obsess over financial invariants ("no double charges", "no lost money") *before* architecture — a `PaymentIntent` state machine, a transactional upsert that CLAIMS the idempotency record before any card-network call, double-entry ledger in the same transaction, an outbox for async webhooks, DB (not Redis) as source of truth, and timeout windows to reap zombie "Processing" requests.
- "Design a payment refund service supporting high concurrency, idempotency, and eventual consistency." — Stripe (Day 17)
  - ↳ Src: [Stripe VO — Coding + System Design + Behavioral (neat_lava_bear)](https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb)
  - ↳ Twist (verbatim): "What if the network is jittery? What if the user clicks the refund button multiple times?" — no duplicate refunds via message queue + retry + idempotency keys + dead-letter queue.
- "How would you handle a payment that times out?" — Stripe (Day 17)
  - ↳ Twist: distributed transactions, saga pattern, idempotency keys, reconciliation.
- "Machines A and B communicate with a server to perform tasks. If either fails, the other must take over from the failure point or restart from the beginning — design it." — DE Shaw
  - ↳ Twist: checkpoint/resume vs restart tradeoff (final-round design problem).
- "Design pre-trade risk checks that are fast, correct, and safe under partial failures." — HRT (Day 16)
  - ↳ Twist: safe failure modes / backpressure.
- "Design a market-data system that can recover from packet loss / sequence gaps." — HRT
  - ↳ Twist: gap detection + retransmission/recovery + operational visibility.
- "Design a system to route network packets between one hub and multiple node servers." — HRT
