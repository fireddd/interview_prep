# Interview Questions — phase2_scaling

_High-Level System Design curriculum, Phase 2 (Scaling). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file._

- "Walk me through scaling a web app from a single server to millions of users. Where does state live at each step?" — Amazon (Day 5)
- "Your app tier is behind a load balancer but users keep getting logged out. What's wrong and how do you fix it?" — Uber (Day 5)
- "When would you add read replicas versus sharding the database, and why in that order?" — DE Shaw (Day 5, 9)
- "What's the difference between vertical and horizontal scaling, and why is horizontal scaling only cheap for stateless tiers?" — Airbnb (Day 5)
- "Compare L4 and L7 load balancing. Which one can route by URL path or cookie, and what does that cost?" — Google (Day 6)
- "Round robin looks fair — when does it distribute traffic unevenly, and what algorithm fixes it?" — Amazon (Day 6)
- "Design load balancing for a fleet of heterogeneous servers where request costs vary widely. Which algorithm and why?" — Stripe (Day 6)
- "How does an L7 load balancer decide a backend is unhealthy, and what happens to its traffic?" — Meta (Day 6)
- "Are sticky sessions a good idea? What do they cost you, and what's the alternative?" — Uber (Day 5, 6)
- "Explain cache-aside vs read-through vs write-through vs write-back. When would you pick each?" — Amazon (Day 7)
- "A single hot key expires and your database falls over. What happened and how do you prevent it?" — Meta (Day 7)
- "Design the caching layer for a read-heavy product page. How do you handle invalidation on writes and a stampede on expiry?" — Airbnb (Day 7)
- "Compare LRU and LFU eviction. Give a workload where LFU clearly wins." — Databricks (Day 7)
- "What is a CDN, what does it cache, and how do you invalidate content on it?" — Stripe (Day 7)
- "You have a 10-node cache and add an 11th. How many keys move under `hash(key) % N` versus consistent hashing?" — Amazon (Day 8)
- "Explain consistent hashing and why virtual nodes are necessary. What breaks without them?" — Discord (Day 8)
- "Why can't you use Python's built-in `hash()` for a distributed hash ring?" — Databricks (Day 8)
- "When you remove a node from a consistent-hashing ring, where do its keys go and how much data moves?" — Uber (Day 8)
- "What's your shard key for a ride table, and which queries does it make cheap versus a scatter-gather?" — Uber (Day 9)
- "How do you avoid a hot shard? Give an example of a bad partition-key choice." — DE Shaw (Day 9)
- "Replication vs sharding: which scales reads, which scales writes, and why isn't replication enough on its own?" — Amazon (Day 9)
- "After you shard, cross-shard joins and transactions get expensive. How do you cope?" — Stripe (Day 9)
- "Why is the partition key considered nearly irreversible, and how does consistent hashing help when you must add shards?" — Meta (Day 8, 9)
- "You add read replicas and users complain they don't see their own writes. What's happening and how do you fix it?" — DE Shaw (Day 5, 9)
- "Design the read/write path for a product catalog serving 100k QPS with a 20:1 read:write ratio. Where do replicas, cache, and CDN each fit?" — Google (Day 5, 7, 9)
- "Compare active-passive and active-active multi-region. Define RTO and RPO, and say what async vs synchronous replication does to each." — Amazon (Day 9b)
  - _Active-passive: a primary serves all traffic, a warm standby replicates and takes over on failover. RTO = time to fail over (minutes); RPO = data lost = the replication lag at failure. Async replication => RPO > 0 (e.g. write_rate × lag seconds of writes) but writes stay fast; synchronous replication => RPO 0 but every write pays the cross-region RTT. Active-active serves reads+writes in every region (best latency, survives a region loss, no failover) but must resolve concurrent conflicting writes._
- "In an active-active setup two regions write the same key concurrently. What are your options and what does each cost?" — Uber (Day 9b)
  - _Single-writer-per-key / home-region: each key is owned by one region, writes route there (one cross-region hop for foreign writes), reads local — no conflicts by construction (Uber pins a trip to the rider's home region). Last-write-wins: keep the highest timestamp — simple but silently drops the loser's update (data loss). CRDTs: merge concurrent writes deterministically with no loss, at the cost of more design work. GDPR/data-residency can force the home-region model regardless of latency._
- "What is cell-based architecture and what's the blast radius of a bad deploy with N cells? How is the router kept from becoming the single point of failure?" — Slack (Day 9b)
  - _Partition the entire stack (LB → service → DB) into N independent cells; a thin router maps user_id → cell and cells never talk to each other. A bad deploy or poison request is contained to 1/N of users (N=10 → 10%); you also get cell-by-cell canary deploys and scale by adding fixed, tested cells. The router is the one shared component, so you keep it tiny, boring, and highly reliable (often just a mapping lookup) and deploy to it far less often than to cells._
- "Explain shuffle sharding. With 8 nodes and 2 per tenant, how much smaller is the blast radius of a noisy neighbor than fixed sharding?" — AWS (Day 9b)
  - _Fixed sharding groups the 8 nodes into 4 shards of 2; a tenant lives in one shard, so a noisy tenant sinks its whole shard = 1/4 = 25% of tenants. Shuffle sharding gives each tenant a random 2-subset — one of C(8,2)=28 combinations — so a victim is fully down only if it drew the exact same pair: ~1/28 ≈ 3.6%. Tenants sharing only one node keep a healthy one and survive (degraded), and retries against the survivor give near-total isolation — a ~7× smaller blast radius from the same 8 nodes._
- "Compare the tenant-isolation models (silo vs pool vs bridge) for a B2B SaaS. When do you dedicate infrastructure to a single tenant?" — Rippling (Day 9b)
- "Design a per-tenant rate limiter with per-customer quotas. How do you keep one tenant's burst from starving others?" — Databricks (Day 9b)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Closer to actually-reported prompts than the style-representative list above; the interviewer's follow-up ("the twist") is the valuable part._

- "There are millions of messages each with a messageId and text. Design a system that, given a word, returns all matching messageIds (inverted index), covering partitioning, replication, and scaling — in ~20 minutes." — Uber (Day 8, 9)
- "Design a merchandise-browsing backend: 50M items across 10K categories, popularity-based sorting via offline batch processing, p99 at 10K RPS." — Uber (Day 7, 9)
- "Allocate m servers to handle n tasks efficiently; extend a 2-server solution to n servers." — DE Shaw (Day 6)
  - ↳ Twist: candidate linked it to OS scheduling / round-robin — blends algorithms with systems.
- "Design a distributed rate limiter for the Stripe API." — Stripe (Day 9b)
  - ↳ Twist: token-bucket vs sliding-window and multi-region consistency of the counter.
- "We need to process terabytes of data every 10 minutes using Spark/Databricks — design it." — Databricks
  - ↳ Twist: clarify source (Kafka/cloud storage), structured vs semi-structured; then scale, cost-effectiveness, reliability tradeoffs.
