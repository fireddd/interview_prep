# Interview Questions — phase9_distributed_lld

_Systems-flavored LLD round prompts (60-90 min live builds) weighted to infra and platform firms. Each is phrased as a real design-then-extend task: build the core object model, then the interviewer adds a distributed-systems twist. Day numbers point to the content/exercise (D68-D75) that prepares you._

- "Design an in-memory distributed cache with get/set and per-key TTL. Then the interviewer asks you to shard it with consistent hashing so adding a node remaps only ~1/N of keys." — Databricks (Day 68)
- "Design a distributed cache with consistent hashing and virtual nodes. Then add one synchronous replica per key and decide read/write behavior when the primary is down." — Uber (Day 68)
- "Design a read-through cache in front of a slow store with TTL expiry. Then the interviewer asks you to add an LRU size cap and prevent a cache stampede on a hot expired key." — Snowflake (Day 68)
- "Design a distributed cache keyed by user id. Then add rack-aware placement so the primary and replica for a key never sit on the same node." — Cloudflare (Day 68)
- "Design a Kafka-lite message queue with topics and partitions that guarantees per-key ordering. Then the interviewer asks you to add consumer groups with independent committed offsets." — LinkedIn (Day 69)
- "Design an in-process message broker with produce/poll and at-least-once delivery. Then add offset commit + replay so a crashed consumer resumes without losing or double-counting records." — Confluent (Day 69)
- "Design a durable log-structured topic with partitions. Then the interviewer asks you to add a rebalance that reassigns partitions when a consumer joins or leaves the group." — Confluent (Day 69)
- "Design a pub/sub queue for a chat backend fan-out. Then add a dead-letter queue and bounded retries for messages a consumer keeps failing to process." — Discord (Day 69)
- "Design an event bus with topics and partitioned ordering. Then the interviewer asks you to add backpressure so a slow consumer can't force unbounded memory growth in a partition." — Netflix (Day 69)
- "Design a Stripe-style payment API where charge requests carry an idempotency key so a retried request never double-charges. Then the interviewer asks you to make the stored idempotent response survive a mid-request crash." — Stripe (Day 70)
  - ↳ Src: [The Stripe SD question that separates Senior from Staff (T3CH)](https://medium.com/h7w/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-ecb9a98af1fd) — verbatim: "Design the core of our payments API. A merchant wants to charge a card. Walk me through it." → "How do you guarantee this payment executes exactly once? Not at-least-once. Not at-most-once. Exactly once."
  - ↳ Staff-level answer: a `PaymentIntent` state machine — a transactional upsert that *claims* the idempotency key first, the external card-network call only after claiming, a double-entry ledger write in the same transaction, Pending→Processing→Authorized→Captured status, an outbox pattern for webhooks, the DB (not Redis) as source of truth, and a timeout window to reap zombie "Processing" rows.
- "Design the webhook delivery system for payment events with signed payloads. Then add retry-with-exponential-backoff and at-least-once delivery, and make the receiver de-duplicate replays." — Stripe (Day 70)
  - ↳ Src: [Every question in Stripe's System Design interview (Emily)](https://medium.com/@emilyhustlenyc/every-question-i-was-asked-in-stripes-system-design-interview-f6f19c2e62d6) — verbatim: "Stripe needs to notify our merchants when an event happens... Design a system that receives an internal event, finds the merchant's configured webhook URLs, and delivers the HTTP POST request to their servers" (10,000 events/sec).
  - ↳ Follow-up chain (the real test — 40 minutes of adversarial pressure): (1) merchant returns 500s → exponential backoff + re-queue at the tail; (2) noisy-neighbor head-of-line blocking (a merchant hangs 30s per request, starving healthy merchants) → circuit breaker per merchant + tenant isolation + dedicated slow queue; (3) SSRF — "stop a merchant scanning our internal network" → block private/reserved IP ranges, then DNS-rebinding: resolve once at validation time, force the client to connect to the validated IP, pass the domain only in the `Host` header; (4) exactly-once — "record $200 for one $100 charge twice" → impossible over a network, push idempotency to the receiver via a unique event ID.
  - ↳ Lesson (verbatim): "A senior system-design interview is not really about the boxes and arrows you draw in the first 10 minutes. It is entirely about the 40 minutes that follow."
- "Design a payments API with idempotency keys, then the interviewer asks you to add a circuit breaker around a flaky bank connector so failures fail fast instead of piling up." — Stripe (Day 70, capstone)
- "Design an order/payment service that must be exactly-once from the client's view. Then add an idempotency layer plus a reconciliation job that detects and repairs stuck charges." — Amazon (Day 70)
- "Design a URL shortener that maps short codes to long URLs with collision-free code generation. Then the interviewer asks you to add custom aliases and per-link click analytics." — Google (Day 71)
- "Design a URL shortener with a base62 key generator. Then add link expiry with TTL and a rate limiter on the create endpoint to stop abuse." — Bitly (Day 71)
- "Design a URL shortener, then add a read-heavy caching layer for hot links and discuss cache invalidation when a link is deleted or its target changes." — Microsoft (Day 71)
- "Design an in-memory file system supporting mkdir, addFile, ls, and path resolution. Then the interviewer asks you to add symbolic links and correct behavior for cyclic links." — Google (Day 72)
- "Design an in-memory file system with a tree of directories and files. Then add copy-on-write snapshots so you can fork the tree cheaply and diff two versions." — Dropbox (Day 72)
- "Design a virtual file system with a POSIX-like path API. Then the interviewer asks you to add file-size quotas per directory subtree and enforce them on write." — Dropbox (Day 72)
- "Design an in-memory FS, then add a permissions/ACL layer and resolve effective permissions down a nested path." — Microsoft (Day 72)
- "Design an autocomplete/typeahead service backed by a trie returning the top-k completions for a prefix. Then the interviewer asks you to rank suggestions by frequency and keep top-k updated as new queries stream in." — LinkedIn (Day 73)
- "Design typeahead search for a social graph. Then add per-user personalization so a prefix ranks connections and followed entities higher." — Meta (Day 73)
- "Design an autocomplete service. Then the interviewer asks you to make it fuzzy so a one-character typo still returns the intended suggestions (edit-distance tolerance)." — Google (Day 73)
- "Design a feature-flag service with boolean flags and a deterministic percentage rollout that buckets users consistently. Then the interviewer asks you to add per-attribute targeting rules (country, plan tier)." — LinkedIn (Day 74)
- "Design an A/B experiment platform that assigns users to variants with sticky, deterministic bucketing. Then add mutually-exclusive experiments that share a bucketing space without overlap." — Databricks (Day 74)
- "Design a feature-flag system for staged rollouts, then the interviewer asks you to add a kill switch that instantly disables a flag globally and a fallback default when config fetch fails." — Uber (Day 74)
- "Design an experiment-assignment service with deterministic hashing. Then add gradual ramp (1% -> 5% -> 50%) where already-bucketed users never flip variants as the percentage grows." — Airbnb (Day 74)
- "Design a feature-flag evaluation engine, then add real-time metrics on flag exposures so you can alert when a rollout spikes error rates." — Datadog (Day 74)
- "Design a calendar/meeting scheduler that stores events and detects conflicts for a user. Then the interviewer asks you to add find-a-free-slot across N attendees' calendars." — Google (Day 75)
- "Design a meeting scheduler with recurring events (RRULE-style). Then add time-zone-correct expansion and conflict detection across zones." — Microsoft (Day 75)
- "Design a resource/room booking calendar. Then the interviewer asks you to prevent double-booking under concurrent requests and add a hold-then-confirm reservation flow." — Atlassian (Day 75)
- "The systems-LLD capstone: build a real-time analytics pipeline composing a partitioned message queue, a consistent-hashing TTL cache, a circuit breaker around a flaky warehouse sink, and a deterministic feature-flag rollout. Then the interviewer adds a second cache replica and a new consumer group live." — Databricks (Day 68, 69, 74, capstone)

## More from Uber, Uber Freight, Databricks, Airbnb & Confluent

_A deeper set for these five firms, cross-referencing the ride-hailing (D63), job scheduler (D66), order matching (D67), rate limiter (D40), and notification (D65) problems as well as the D68-D75 core._

**Uber**
- "Design the dispatch service that matches a rider to the nearest available driver. Then the interviewer asks you to rank by ETA instead of raw distance and add surge pricing when supply is tight." — Uber (Day 63)
- "Design an in-memory geo-index (grid buckets / quadtree) for 'find drivers within R km of a point'. Then support moving drivers whose location updates every few seconds without rebuilding the index." — Uber (Day 63)
- "Design a per-rider rate limiter for the booking API. Then make it distributed across N gateway nodes that share one token budget via a consistent-hashing cache." — Uber (Day 40, 68)
- "Design delayed-job execution ('charge the rider 5 minutes after the trip ends'). Then guarantee exactly-once execution when the scheduler retries after a crash." — Uber (Day 66, 70)
- "Design trip-status notifications across push/SMS/email with per-user preferences. Then add a do-not-disturb window and bounded retries per channel." — Uber (Day 65)

**Uber Freight**
- "Design a load board that matches shipments to carriers by lane, equipment type, and availability window. Then make the ranking pluggable (price vs. on-time score) and fall back to broker-assisted matching when no carrier fits." — Uber Freight (Day 63, 67)
- "Design the carrier ↔ load matching engine, then the interviewer asks you to support multi-stop routes and re-match automatically when an assigned carrier cancels." — Uber Freight (Day 63)
- "Design dynamic freight pricing (base + lane + fuel surcharge + demand). Then make each component a pluggable strategy and add surge for capacity-constrained lanes." — Uber Freight (Day 62, 63)
- "Design a marketplace where carriers bid on posted loads. Then add price-time-priority matching with partial-capacity fills and a bid-expiry sweep." — Uber Freight (Day 67, 66)
- "Design shipment tracking that ingests GPS position pings through a partitioned queue (ordered per shipment) and caches the latest ETA per shipment with TTL." — Uber Freight (Day 69, 68)
- "Design a warehouse dock-appointment scheduler: book pickup/delivery windows, detect dock conflicts, and find the earliest free slot for a carrier." — Uber Freight (Day 75)

**Databricks**
- "Design a job orchestrator that runs a DAG of tasks (a notebook/ETL workflow), rejects cycles at submit time, and runs independent branches concurrently. Then add per-task retries and a cluster-wide max-concurrency cap." — Databricks (Day 66)
- "Design a table-metadata/schema cache with TTL and invalidation on DDL. Then shard it with consistent hashing and make it read-through to the catalog on a miss." — Databricks (Day 68)
- "Design an ingestion pipeline that partitions events by table id for ordered writes. Then add consumer groups so writers scale out, one per partition." — Databricks (Day 69)
- "Design a workspace config / feature-flag service that targets by workspace, cloud, and tier. Then add gradual rollout with sticky bucketing so a workspace never flip-flops." — Databricks (Day 74)
- "Design an in-memory view of a `catalog.schema.table` namespace with ls/find. Then resolve effective access permissions down the hierarchy (Unity-Catalog style)." — Databricks (Day 72)
- "Design a windowed streaming aggregation state store with TTL eviction. Then make it recoverable by replaying a changelog after a worker restart." — Databricks (Day 68, 69)

**Airbnb**
- "Design a listing-availability calendar: block dates, reject double-booking, and find open ranges of ≥ N nights. Then add minimum-stay and allowed check-in-day rules." — Airbnb (Day 75)
- "Design the reservation flow with hold-then-confirm so two guests can't book the same dates. Then add an expiring hold and overbooking protection under concurrent requests." — Airbnb (Day 75)
- "Design dynamic nightly pricing (base + seasonality + demand + length-of-stay discount) as composable pluggable strategies. Then add a nightly-price cap and a weekend premium." — Airbnb (Day 62)
- "Design location autocomplete for the search box. Then rank by popularity and personalize to the user's recent searches and saved listings." — Airbnb (Day 73)
- "Design experiment assignment for search ranking with sticky, deterministic bucketing. Then add mutually-exclusive experiments sharing one bucket space and a gradual 1%→50% ramp that never re-buckets a user." — Airbnb (Day 74)

**Confluent**
- "Design the consumer-group coordinator: assign partitions to group members, rebalance on join/leave, and preserve committed offsets across the rebalance." — Confluent (Day 69)
- "Design producer idempotency + transactional writes so a retried produce never duplicates a record in the log. Then add read-committed semantics on the consumer." — Confluent (Day 69, 70)
- "Design a log-compacted topic that keeps only the latest value per key. Then add a background compaction pass and tombstone deletes for removed keys." — Confluent (Day 69)
- "Design a schema registry with versioned subjects and compatibility checks. Then reject an incompatible schema on register and support backward/forward modes." — Confluent (Day 69)
- "Design a sink-connector framework that batches records and commits offsets only after a successful downstream flush (at-least-once), with a dead-letter for poison records." — Confluent (Day 69)
- "Implement an in-memory file system supporting file copy, move, and management operations." — Rubrik (Day 72)

## Firm × Problem coverage matrix

_Compiled from commonly reported systems-flavored LLD rounds at each firm. "Most-asked problems" are the recurring themes; day refs point to the file (D68-D75) that prepares you._

| Firm | Most-asked problems | Day refs |
| --- | --- | --- |
| Databricks | Distributed cache, feature flags / A-B experiments, message queue, DAG job orchestrator, catalog namespace | D68, D74, D69, D66, D72 |
| LinkedIn | Kafka/message queue, autocomplete/typeahead, feature flags | D69, D73, D74 |
| Uber | Dispatch/driver matching, feature flags / rollouts, distributed cache, delayed-job scheduler, message queue, notifications | D63, D74, D68, D66, D69, D65 |
| Uber Freight | Carrier↔load matching, freight pricing, load-bid marketplace, shipment tracking, dock-appointment scheduling | D63, D62, D67, D69, D75 |
| Stripe | Idempotency, webhooks, circuit breaker around connectors | D70 |
| Confluent | Message queue, consumer groups & offsets, partition rebalance, exactly-once/txns, log compaction, schema registry | D69, D70 |
| Google | URL shortener, in-memory file system, calendar/scheduler, typeahead | D71, D72, D75, D73 |
| Dropbox | In-memory file system, snapshots, subtree quotas | D72 |
| Amazon | Distributed cache, idempotency/reconciliation, message queue | D68, D70, D69 |
| Meta | Personalized typeahead, feature flags, message queue | D73, D74, D69 |
| Microsoft | File system ACLs, URL shortener caching, calendar recurrence | D72, D71, D75 |
| Netflix | Circuit-breaker resilience, message queue backpressure, distributed cache | D69, D68, capstone |
| Airbnb | Availability calendar & hold-then-confirm booking, dynamic pricing, A-B experiments / gradual ramp, location typeahead | D75, D62, D74, D73 |
| Atlassian | Calendar/room booking, concurrency & double-booking | D75 |
| Discord | Message queue fan-out, dead-letter queues | D69 |
| Cloudflare | Distributed cache placement/replication, rate limiting | D68 |
| Datadog | Feature-flag exposure metrics, message queue, alerting | D74, D69 |
| Snowflake | Distributed cache, message queue, in-memory file system | D68, D69, D72 |
| Bitly | URL shortener, base62 key generation, link TTL & rate limiting | D71 |

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. The follow-up "twist" — usually 'now make it run / thread-safe / handle this edge case' — is what's actually graded. Items carrying a `↳ Src:` link trace to a first-person Medium interview write-up (2024–2026)._

- "Design a chat application (LLD) — expect at least 5 follow-ups on the message model and delivery." — DE Shaw
  - ↳ Src: "Design the codepair chat window; describe interfaces and connections between components" — split into Frontend/UI, Backend (request/response, sockets for real-time), business logic — [DE Shaw intern 2020 (Kushal)](https://kushrike.medium.com/de-shaw-intern-interview-experience-2020-9303d8187410).
- "Design a data structure for handling trade information: message handling, replay, and different message-delivery guarantees (at-least-once / exactly-once)." — DE Shaw (Day 69)
  - ↳ Twist: the delivery semantics ARE the question — where dedup lives for exactly-once, and how replay resumes without double-counting.
- "What if the network is jittery? What if the user clicks the refund button multiple times?" — Stripe (Day 70)
  - ↳ Src: Payment Refund Service starting from a simple API + DB, then the jitter/double-click follow-up — [Stripe VO (ProgramHelp)](https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb).
  - ↳ Twist: message queue + retry + idempotency keys + a dead-letter queue for failures ("a good catch," per the interviewer).
- "Build a request rate-limiting system over a 300-second window: maintain a deque recording requests per recent second and compute the average access rate. Then make it memory-efficient for sparse traffic; then make it work across distributed machines." — Databricks (Day 68)
  - ↳ Src: [Databricks VO (oa_vo)](https://medium.com/@caoxinyi945/just-finished-the-interview-for-databricks-share-the-interview-questions-2593ee2b863b) — the classic Databricks "build a component, then make it memory-efficient / now distribute it" progression (global frequency tracking across a fleet, not one process).
- "Let's say we need to process terabytes of data every 10 minutes. You're using Databricks. How would you design that?" — Databricks (Day 68, capstone)
  - ↳ Src: [Design a Spark job that processes TB every 10 min (Nnaemezue)](https://afroinfotech.medium.com/how-i-answered-design-a-spark-job-that-processes-terabytes-of-data-every-10-minutes-on-d4e25e89f6b2) (verbatim).
  - ↳ Lesson: the opening move that earns points is requirements-gathering (source: Kafka / Event Hubs / cloud storage? format: JSON / Parquet / CSV?), not jumping to `spark.read`.
