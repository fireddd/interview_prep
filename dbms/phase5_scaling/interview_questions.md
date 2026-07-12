# Interview Questions — phase5_scaling

_DBMS curriculum, Phase 5 (Scaling & Operations). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that gets you ready for each._

- "Walk me through leader-follower replication. What's the difference between synchronous, asynchronous, and semi-synchronous, and when would you accept the data-loss risk of async?" — Amazon (Day 19)
- "A user updates their profile and immediately sees the old value on reload. What broke, and how do you fix read-your-writes consistency?" — Uber (Day 19)
- "How do you measure replication lag, and what do you do when a read replica falls minutes behind under load?" — Stripe (Day 19)
- "You promote a follower after the leader crashes. What data can you lose, and how does semi-sync replication bound it?" — Databricks (Day 19)
- "Compare range, hash, and directory sharding. Give a workload where each is the right call." — Google (Day 20)
- "Your orders table is sharded by an auto-incrementing id and one shard is on fire while the others idle. Diagnose it and fix it." — DoorDash (Day 20)
- "A single celebrity user's key is melting one shard even though your hash is uniform. Why, and what are your options?" — Meta (Day 20)
- "You need to add a shard to a cluster using `hash(key) % N`. What happens to your data, and how would you have designed it to avoid that?" — Amazon (Day 20)
- "How do you pick a partition key? What makes one good versus one that gives you hot spots?" — Airbnb (Day 20)
- "Design the data model for multi-tenant payroll: SQL/Postgres for ledger consistency vs NoSQL for analytics. Do you shard by tenant, and how do you handle a 'whale' tenant?" — Rippling (Day 20)
- "Your writes need time ordering, but a timestamp shard key creates a write hot shard. Design a key that spreads writes yet keeps a per-user time-range scan on one shard." — Uber (Day 20)
- "A single product is a write hot spot. Walk me through salting its shard key — what exactly does salting trade, and why not salt every key?" — DE Shaw (Day 20)
- "`user_id` is too coarse for the shard count you want. When do you go to a composite key, and what does it cost the read path?" — PlanetScale (Day 20)
- "State the CAP theorem precisely. During a network partition between two replicas, what specifically does a CP system do versus an AP system?" — Google (Day 21)
- "CAP is often misquoted as 'pick two of three, always.' What's wrong with that framing?" — DE Shaw (Day 21)
- "Rank these consistency models and give an app for each: linearizable, causal, read-your-writes, eventual." — Databricks (Day 21)
- "Design the data layer for a shopping cart, a fraud-detection graph, and a time-series ingestion pipeline. Which store for each and why?" — Amazon (Day 21)
- "When would you reach for a document store over a relational database, and what do you give up?" — MongoDB (Day 21)
- "You denormalized author names into every post for read speed. The author renames themselves. What's your update story, and what's the risk?" — Meta (Day 21)
- "Your service opens a new database connection per request and Postgres is out of connections. Explain what a connection pool fixes and how you'd size it." — Uber (Day 22)
- "Your ORM endpoint fires 200 queries to render one page. Name the anti-pattern and show the two-query fix." — Stripe (Day 22)
- "Walk through cache-aside. What's the classic bug, and where exactly does staleness creep in?" — Airbnb (Day 22)
- "You must update a row AND publish an event to Kafka. A crash between them loses the event. Design a reliable solution." — Uber (Day 22)
- "Your event consumer sometimes processes the same message twice. How do you make it idempotent, and what role does an idempotency key play?" — Stripe (Day 22)
- "How do you guarantee no-double-pay (idempotency) in a payroll run that may be retried after a partial failure?" — Rippling (Day 22)
- "Explain transaction-ID wraparound in Postgres. What pins the freeze horizon, and how do you keep it from taking down a primary at 3am?" — DE Shaw (Day 22b)
- "A healthy Postgres primary with no traffic spike just filled its disk. What are the two usual causes and their fixes?" — Databricks (Day 22b)
- "Sync replication is on — is a read on the standby guaranteed to see my just-committed write? Walk the synchronous_commit levels." — Google (Day 22b)
- "Postgres has no clustered index. What does a secondary index point at, and why does that make some UPDATEs expensive?" — Stripe (Day 22b)
- "How is Galera certification fundamentally different from two-phase commit?" — Google (Day 22c)
- "Galera is multi-primary, so why do most shops run it single-writer behind a VIP?" — PlanetScale (Day 22c)
- "You have a 500M-row ALTER TABLE to run on a live Galera cluster. TOI or RSU, and what's the catch with the one you pick?" — Stripe (Day 22c)
- "Your database failed over in 5 seconds but the service was down for 4 minutes. Explain the gap, and name the one pool knob you'd add first." — Uber (Day 22d)
- "Design a resilient DB client for a service behind an HA cluster. Which pool settings bound a failover's blast radius, and why not just validate every connection on borrow?" — Stripe (Day 22d)
- "Server-side VIP failover (keepalived/VRRP) vs client-side service discovery (Sentinel) — which do you pick, and what does each cost you?" — PlanetScale (Day 22d)
- "Two concurrent checkouts both decrement stock from 1 and you oversell. Reproduce the anomaly and give me two different fixes." — Amazon (Capstone)
- "Design an e-commerce schema for orders and products. How do you model the many-to-many, and where do you store the price a customer actually paid?" — Airbnb (Capstone)
- "Write a query for revenue per day with a running cumulative total. Which SQL feature, and does SQLite support it?" — Databricks (Capstone)
- "You added an index but the query is still slow. How do you confirm the planner is actually using it?" — Google (Capstone)
- "Compare pessimistic locking, an atomic `UPDATE ... WHERE stock > 0`, and optimistic concurrency for inventory decrements. When would you choose each?" — DE Shaw (Capstone)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point. `↳ Src:` links the Medium article each item traces to._

- "Design a system that calculates dynamic surge pricing for every hexagonal zone in a city in near real-time — millions of GPS pings/sec, a multiplier per zone every 30s. What's the shard key, and how does a dense city not melt one shard?" — Uber (Day 20)
  - ↳ Src: [I Failed Uber's System Design Interview — Every Question They Asked](https://medium.com/@emilyhustlenyc/i-failed-ubers-system-design-interview-last-month-here-s-every-question-they-asked-bdaf1bd6e64b)
  - ↳ Twist: snap each ping to an H3 hex CELL ID (the reported answer used H3 resolution 7) and shard by cell PREFIX; keep it adaptive — coarse for sparse regions, finer to split a dense city across nodes. Pipeline is pings → H3 mapper → supply/demand counters → surge calc (Flink) → Redis cache with a TTL, kept OUT of the OLTP system of record.
  - ↳ Lesson: the reported killer follow-up wasn't the happy path — it was "how do you handle surge across city boundaries where hex zones overlap different REGULATORY regions, when your Flink job is global?" Prepare failure-mode and cross-region edge cases, not just the first diagram.
- "Every row change must reach Kafka / the lakehouse exactly once. Outbox pattern vs log-based CDC — which, and why?" — Stripe (Day 22)
  - ↳ Src: [The Stripe SD Question That Separates Senior From Staff](https://medium.com/h7w/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-ecb9a98af1fd) (outbox decoupled from money movement)
  - ↳ Twist: the DUAL-WRITE problem is the enemy — the outbox writes the event to a table in the SAME transaction and a relay ships it (app-level, at-least-once + an idempotent consumer); CDC tails the WAL so there's no app change, but it couples you to DB internals and you must handle tombstones and schema changes.
- "Design an in-memory cache like Redis — key-value store, eviction (LRU/TTL), concurrency, read/write optimization." — Uber (Day 21)
  - ↳ Src: [My Uber SDE-2 Interview Experience (Not Selected)](https://medium.com/@surabhimanit16/my-uber-sde-2-interview-experience-not-selected-but-worth-sharing-3c938e0625cb)
  - ↳ Lesson: a reported REJECT cause was invoking the CAP theorem for a SINGLE-NODE cache — partition tolerance is meaningless without a partition. Scope the consistency model to the actual topology before reciting CAP.
