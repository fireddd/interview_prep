# Interview Questions — week8_distributed

_Concurrency curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

- "What are CRDTs? When would you use eventual consistency?" — Citadel (Day 66)
- "Build a distributed lock using sockets." — Citadel (Day 68)
- "Implement leader election between processes." — DRW (Day 69)
- "What is the Saga pattern? How do you handle partial failures in distributed transactions?" — Two Sigma (Day 70)
- "Design a distributed task queue with at-least-once delivery and idempotency." — Citadel (Day 71)
- "Design an event-driven system with pub/sub and partitioned consumption." — Two Sigma (Day 72)
- "Design an order matching engine. How do you shard across symbols while maintaining price-time priority?" — Jump Trading (Day 73)
- "Explain the CAP theorem. Your trading system requires strong consistency for order state but eventual consistency for analytics. How do you architect this?" — Two Sigma (Day 65-66)
- "Implement vector clocks for tracking causality between three processes. How do you detect concurrent events?" — Jane Street (Day 66)
- "Design a TCP-based RPC framework that handles connection drops, reconnection, and request deduplication. What concurrency model do you use for the server?" — DRW (Day 67)
- "Compare Redlock vs a single-node Redis lock vs a ZooKeeper lock. What are the failure modes of each?" — Citadel (Day 68)
- "Implement a bully algorithm for leader election. What happens during a network partition? How do you prevent split-brain?" — HRT (Day 69)
- "You're designing a distributed order management system. An order must be placed, risk-checked, and confirmed atomically across three services. Implement this using the saga pattern with compensating transactions." — Two Sigma (Day 70)
- "Design a distributed task queue where workers can steal tasks from each other's queues. How does work-stealing improve throughput over a central queue?" — Jump Trading (Day 71)
- "What are dead letter queues? Design a system where failed messages are retried with exponential backoff and eventually moved to a DLQ after N failures." — DRW (Day 72)
- "Design a market data fan-out system that receives 5 million updates/second and distributes them to 20 downstream consumers with different filtering criteria. How do you partition?" — Virtu (Day 72-73)
- "Your order matching engine must support deterministic replay for regulatory audits. How do you make a concurrent system produce deterministic output?" — Optiver/IMC (Day 73)
- "Your order matching engine processes 1 million orders/second. How do you shard the order book across threads while maintaining FIFO ordering within each price level?" — Graviton (Day 73)
- "Design a distributed task queue where tasks can be cancelled mid-execution. How do you handle the race between cancellation and task completion?" — Alphagrep (Day 71)
- "Design a distributed concurrent hash map sharded across machines. How do you handle rebalancing when a node joins or leaves without blocking readers?" — Quadeye (Day 65-68)
- "Implement a low-latency IPC protocol using Unix domain sockets with zero-copy message passing. How does this compare to shared memory for messages under 4KB?" — NK Securities (Day 67)
- "Design a distributed rate limiter that enforces a global rate limit of 10,000 requests/second across 50 service instances. How do you handle network partitions between instances?" — WorldQuant (Day 65-66)
- "Implement an event-driven architecture where events from multiple sources must be processed in causal order across distributed consumers. How do you handle out-of-order delivery?" — WorldQuant (Day 72)
- "Implement a distributed locking service for coordinating backup jobs across a cluster. Compare a Raft-based lock vs a lease-based lock with heartbeats. What happens during a network partition?" — Rubrik (Day 68-69)
- "Compare Raft and Paxos for distributed consensus. Under what network conditions does Raft's leader-based approach outperform multi-Paxos, and when does it become a bottleneck?" — DE Shaw (Day 69)
- "Design a distributed data pipeline with exactly-once processing semantics. How do you handle duplicate detection across pipeline restarts and worker failures?" — Point72 (Day 66, 71)
- "A distributed system has N nodes. Prove that any consensus protocol requires at least N/2 + 1 nodes to agree for safety. What happens if you relax this to N/3 + 1?" — Five Rings Capital (Day 65-66)
- "Explain the CAP theorem with a concrete example. You're designing a distributed cache for a trading system — walk through the trade-offs of choosing CP vs AP." — SIG (Day 65-66)
- "Design a distributed task scheduling system that assigns tasks to workers based on data locality, resource availability, and task priority. How do you handle worker failures and task reassignment?" — Squarepoint Capital (Day 71)
- "Implement a distributed data pipeline with exactly-once processing semantics using idempotency keys and checkpointing. How do you handle pipeline restarts without reprocessing completed work?" — Squarepoint Capital (Day 66, 71)
- "Design an event-driven infrastructure automation system where configuration changes trigger concurrent deployment tasks across multiple clusters. How do you ensure consistency across clusters?" — Squarepoint Capital (Day 72)
- "Design an order matching engine optimized for single-symbol throughput. How do you achieve deterministic replay while maintaining sub-microsecond matching latency?" — Headlands Technologies (Day 73)
- "Design a low-latency market data distribution system using shared memory and lock-free sequences. How do you handle consumers on remote NUMA nodes?" — Headlands Technologies (Day 65, 73)
- "Design a distributed order routing system that sends orders to multiple venues concurrently and handles partial fills, rejections, and timeouts. How do you maintain a consistent view of order state?" — Flow Traders (Day 70-71)
- "Implement a distributed market data fan-out system that receives consolidated data and distributes filtered subsets to regional trading engines. How do you handle network partitions between regions?" — Flow Traders (Day 72)
- "Design a concurrent multi-symbol order matching engine where each symbol is sharded to a dedicated thread. How do you handle cross-symbol orders (e.g., pairs trading) that require atomic execution across shards?" — Flow Traders (Day 73)
- "Design a distributed MapReduce pipeline for computing cross-sectional factor returns across 10,000 stocks. How do you partition the computation and handle stragglers?" — AQR Capital Management (Day 71)
- "Implement a distributed data processing system where research jobs run on a cluster with shared access to a 10TB dataset. How do you coordinate concurrent reads and occasional writes to the shared data?" — AQR Capital Management (Day 65-66, 68)
- "Design a distributed event-driven system where market events from multiple exchanges are processed in causal order despite varying network latencies. How do you implement consistent global event ordering?" — QRT (Day 66, 72)
- "Implement a distributed lock-free consensus mechanism for coordinating trading decisions across multiple processes. How do you handle network partitions without blocking the critical trading path?" — QRT (Day 68-69)
- "Design an order matching engine that supports deterministic replay for regulatory compliance. How do you make a lock-free concurrent system produce identical output when replayed?" — QRT (Day 73)

## From reported interview experiences (2024–2026)

_Sourced from Medium interview write-ups; each item carries an `↳ Src:` link. Stripe's payments loop is the richest public source on idempotency / exactly-once concurrency. (HRT/IMC distributed-concurrency depth is off-Medium and is left unlinked.)_

- "Stripe receives an internal event, finds the merchant's configured webhook URLs, and delivers the HTTP POST. Merchant D requires exactly-once delivery — if we send a $100-charge webhook twice they record $200. How do you guarantee we never deliver an event more than once?" — Stripe (Day 66, 71)
  - ↳ Src: [Every Question I was asked in Stripe's System Design Interview](https://medium.com/@emilyhustlenyc/every-question-i-was-asked-in-stripes-system-design-interview-f6f19c2e62d6)
  - ↳ Answer that passed: exactly-once is impossible over a network (a crash before the HTTP 200 forces a retry); only at-least-once is achievable. Push idempotency to the receiver — put a unique event ID in the payload; the merchant records it and ignores duplicates.
  - ↳ Twist (head-of-line blocking): a slow merchant whose endpoint hangs 30s per request saturates a fixed worker pool and starves a healthy merchant waiting on one webhook. Fix she missed: per-merchant circuit breakers, tenant isolation, dedicated slow/delayed queues (backpressure).
- "Design the core of the payments API — a merchant charges a card. The network flakes and they retry the exact same request. How do you guarantee the payment executes exactly once — not at-least-once, not at-most-once?" — Stripe (Day 71)
  - ↳ Src: [The Stripe SD Question That Separates Senior From Staff Engineers](https://medium.com/h7w/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-ecb9a98af1fd)
  - ↳ Twist (the idempotency race): naive "check idempotency key in Redis, return cached result" fails on concurrent retries — a second request hits a different instance before the first writes the record. Staff answer: a durable transactional upsert that *claims* the request first (DB as source of truth), the card-network call only after claiming, a PaymentIntent state machine (Pending→Processing→Authorized→Captured/Failed), an outbox for async webhooks, and a timeout to reap zombie "Processing" rows.
- "Simple refund API + DB. What if the network is jittery? What if the user clicks the refund button multiple times?" — Stripe (Day 71)
  - ↳ Src: [Stripe VO — Coding + System Design + Behavioral](https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb)
  - ↳ Answer ("a good catch"): a message queue + retry + idempotency keys + a dead-letter queue for failures.

- "Build a multithreaded message queue like Kafka: multiple publishers/subscribers on topics; one slow consumer must NOT block others; all subscribers make progress in parallel; per-subscriber offsets/acking." — Uber (Day 72)
  - ↳ Twist: pure concurrency correctness — non-blocking fan-out + thread-safe topic append.
