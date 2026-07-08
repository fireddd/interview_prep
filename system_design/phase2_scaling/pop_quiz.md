# Pop Quiz — System Design, Phase 2 (Scaling)

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech caching`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## The Scaling Ladder (Zero to Millions) — `day_05_scale_zero_to_millions.py`
1. What single principle lets an architecture scale horizontally, and why is "state" the thing that resists it?
2. Walk the ladder: single box → what's the sequence of moves to millions of users?
3. You put the app tier behind a load balancer and clone it. What breaks, and what are the three fixes?
4. Redis shared session store vs JWT — the trade-off?
5. Once the app tier is stateless, what's the next bottleneck and its fix?
6. Why do read replicas come BEFORE sharding on the ladder?
7. For each rung, what two things must you name?
8. What's the junior instinct the interviewer is watching you avoid?

## Load Balancing — `day_06_load_balancing.py`
1. L4 vs L7 load balancing — the difference and when you'd use each?
2. Name the main algorithms and when each fits (round-robin, weighted, least-connections, least-response-time, hash/consistent-hash, power-of-two-choices).
3. Active vs passive health checks — how does a bad node get taken out?
4. What are sticky sessions / session affinity, and why are they a smell?
5. The LB is itself a single point of failure. How do you make it HA?
6. Global vs local load balancing (GSLB/DNS/anycast) — what's each for?
7. What is TLS termination at the LB, and connection draining?
8. Why is plain round-robin sometimes a bad choice?

## Caching — `day_07_caching.py`
1. What is a cache in one sentence, and what does it trade?
2. What decides whether a cache is worth it, and what access pattern makes it pay off?
3. Name the four read/write patterns and the one-line difference of each.
4. Which pattern guarantees a read right after a write sees the new value?
5. LRU vs LFU eviction — when does each win?
6. TTL vs explicit invalidation — what's each for, and do you use both?
7. The thundering herd / cache stampede: what is it, and the four mitigations?
8. Naive cache-aside vs single-flight for 1000 simultaneous misses — the numbers?
9. What is cache penetration (vs stampede) and how do you stop it?
10. What does a CDN buy you, and how is its freshness/invalidation controlled?
11. If asked "what happens when a hot key expires?", what must your answer include?

## Consistent Hashing — `day_08_consistent_hashing.py`
1. What's wrong with modulo-N hashing when N changes? Give the fraction of keys that move (e.g. 10→11 nodes).
2. How does the hash ring map a key to a node, and how many keys move when a node is added/removed?
3. What are virtual nodes (replicas) and what three problems do they solve?
4. Without virtual nodes, what goes wrong?
5. Where is consistent hashing actually used?
6. What is rendezvous (HRW) hashing and its trade-off vs the ring?
7. What is bounded-load consistent hashing for?

## Database Scaling — `day_09_database_scaling.py`
1. Vertical vs horizontal scaling, and the order you apply levers before sharding?
2. Read replicas — how do reads/writes split, and what's the danger?
3. Replication lag breaks read-your-writes. Name the three fixes.
4. Sync vs async vs semi-sync replication — the trade-off?
5. Sharding: range vs hash vs directory partitioning, and how do you pick the partition key?
6. What is a hot shard, and why is resharding painful (and how does consistent hashing help)?
7. Single-shard vs scatter-gather query — what changes?
8. Why avoid cross-shard joins / distributed transactions, and what do you do instead?
9. When is denormalization the right call, and its cost?
10. The interview gotcha: what's the first question to answer before you shard?

## Multi-Region & Cell-Based Architecture — `day_09b_multi_region_and_cell_architecture.py`
1. Why go multi-region — name the three drivers?
2. Active-passive vs active-active — the trade-off?
3. Define RTO and RPO. What sets RPO in an async-replication setup?
4. What's the read-local/write-global pattern, and the conflict-resolution options?
5. How does request routing to the right region work (Geo-DNS / anycast)?
6. What is a cell-based architecture and what does it buy you (blast radius)?
7. What is shuffle sharding, and why does it shrink blast radius so dramatically? Give the intuition/number.
8. What are the main trade-offs / costs of going multi-region + cells?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The Scaling Ladder (Zero to Millions)
1. "Make the app tier STATELESS." Stateless boxes clone for free behind a LB; any state on a box (sessions, data) is a coordination problem across clones — so push state into shared stores and keep clones dumb.
2. Single box (app+DB) → split DB onto its own box (scale tiers independently) → LB + cloned app servers → externalize session state (stateless app tier) → read replicas → cache → CDN → shard the DB → multi-region. Each rung removes one bottleneck.
3. Sessions live in per-app memory, so a user who logs in on app#1 is "logged out" when the next request hits app#2. Fixes: sticky sessions (affinity — the anti-pattern), a shared session store (Redis), or stateless signed tokens (JWT).
4. Redis store: server holds state, easy to revoke, but an extra network hop. JWT: stateless/no lookup, but revocation is hard (valid until expiry) and claims travel with every request.
5. Reads hammer the single primary (reads dominate). Fix: add read replicas — writes to the primary, reads fan out across eventually-consistent replicas.
6. Reads dominate most systems, so replicas buy throughput cheaply; sharding is harder (irreversible partition-key choice, cross-shard queries) so you save it until the WRITE ceiling is the real limit.
7. The bottleneck that triggered the move, AND the new state/consistency problem it introduces (sticky sessions, replication lag, cache invalidation, cross-shard queries).
8. Jumping straight to "microservices + Kafka + sharding." The signal is: identify the current bottleneck, apply the smallest change that removes it, name the new problem — a sequence of trades, not buzzwords.

## Load Balancing
1. L4 balances on transport info (IP/port) — fast, connection-level, protocol-agnostic. L7 reads the request (HTTP path/headers/cookies) — enables content/path routing, TLS termination, sticky cookies, at higher cost. Use L4 for raw throughput/non-HTTP; L7 when you need to route on request content.
2. Round-robin (uniform backends), weighted RR (heterogeneous capacity), least-connections (long-lived/uneven requests), least-response-time (latency-aware), IP/consistent hash (session affinity / cache locality), power-of-two-choices (pick 2 at random, send to the less loaded — near-optimal with little coordination).
3. Active = the LB probes a health endpoint on a schedule; passive = it watches real traffic for errors/timeouts. A node failing checks is ejected from the pool (and re-added after it passes again).
4. The LB pins a given user to one backend (via cookie or IP hash) so in-memory session state works. It's a smell because it makes that box a mini-SPOF, prevents free rebalancing, and loses the session if the box dies — externalize state instead.
5. Don't run one LB. Active-passive with a floating VIP (keepalived) and failover, or active-active behind anycast/DNS across multiple LB nodes; health-check and fail over the LB itself.
6. Global (GSLB, usually DNS/anycast) routes users to the nearest/healthy REGION; local LB spreads traffic across servers WITHIN a region. Two tiers.
7. TLS termination: the LB decrypts HTTPS so backends serve plaintext (offloads crypto, centralizes certs). Connection draining: on removing/deploying a node, stop new connections but let in-flight requests finish before killing it.
8. Round-robin assumes uniform request cost and backend capacity; with long-lived or uneven requests (or heterogeneous nodes) it overloads some backends — least-connections / least-response-time / weighted are better.

## Caching
1. A fast, small store of a possibly-STALE COPY in front of a slow authoritative source; it trades consistency for latency + load relief.
2. The HIT RATIO (effective latency ≈ hit%·cache + miss%·(cache+source)). It pays off under skewed/hot access (a small key set gets most traffic); a uniform/scan workload with no locality kills it.
3. Cache-aside (app loads DB on miss, populates — default), read-through (the cache library loads on miss), write-through (write cache+DB synchronously — fresh, slower writes), write-back (write cache, flush async — fast but loses data on crash).
4. Write-through (or cache-aside that UPDATES on write). Cache-aside that only invalidates-then-lazily-reloads is the common default but has a small stale window.
5. LRU evicts the coldest-by-recency (good for temporal locality); LFU evicts the least-popular (protects a stable hot set from a burst of one-off scans).
6. TTL is the self-healing safety net (stale data expires even if you forget to invalidate); explicit invalidation on write is the precision tool. Use both.
7. When one very hot key expires, thousands of concurrent requests miss at once and all stampede the DB for the same value. Mitigations: single-flight/request coalescing (only the first miss recomputes, others wait), early/probabilistic recompute (refresh just before expiry), stale-while-revalidate (serve stale while one background refresh runs), and TTL jitter (avoid synchronized expiry).
8. Naive = 1000 DB loads (one per miss); single-flight coalescing = 1.
9. Cache penetration = requests for keys that don't exist always miss and hit the DB (often malicious random keys). Fix: cache the negative result (short TTL) or a Bloom filter to reject known-absent keys.
10. A CDN caches static/cacheable content at the edge near users — cuts latency and offloads origin bandwidth. Freshness via Cache-Control/ETag + TTLs; invalidation via purge or versioned URLs.
11. The STAMPEDE — you must name coalescing/single-flight, early recompute, or stale-while-revalidate, and flag cache invalidation as the read-after-write correctness risk.

## Consistent Hashing
1. With `hash(key) % N`, changing N remaps ~(1 − 1/N) of ALL keys — e.g. 10→11 nodes moves ~91% — causing a cache-miss storm / mass data migration.
2. Hash both keys and nodes onto a ring; a key is owned by the next node clockwise. Adding/removing a node moves only ~1/N of keys (just the ones between it and its neighbor), not everything.
3. Virtual nodes = each physical node placed at many points on the ring. They (a) smooth load distribution (fewer hot spots from uneven arcs), (b) let a leaving node's keys spread across many nodes instead of one, and (c) support heterogeneous capacity (bigger nodes get more vnodes).
4. Load skew: with few nodes the ring arcs are uneven, so one node can own a disproportionate share of the keyspace (a hot node).
5. Distributed caches (Memcached client sharding), Dynamo/Cassandra partitioning, shard/router key placement, and load balancers with session affinity.
6. Rendezvous (highest-random-weight) hashing: for a key, compute hash(key, node) for every node and pick the max. Simpler, no ring/vnodes, also ~1/N movement — but it's O(N) per lookup vs the ring's O(log N).
7. Bounding how much load any one node can take: if a node is "full," the key overflows to the next node on the ring — caps hot-node load at the cost of some locality.

## Database Scaling
1. Vertical = bigger box (simple, has a ceiling); horizontal = more boxes (scales further, adds complexity). Order: tune queries/indexes → cache → read replicas → THEN shard (sharding last — it's the hardest and hardest to undo).
2. Writes go to the primary (source of truth); reads fan out across replicas. Danger: replicas lag, so a read right after a write can be STALE (read-your-writes / monotonic-reads violations).
3. (a) Route reads to the primary for a short window after a write; (b) sticky-route a user to one replica (monotonic reads); (c) track the write's log position (LSN) and only read a replica that's caught up (or wait/fall back to primary).
4. Async = fast, commit doesn't wait, but data loss window on failover. Sync = replica acks before commit (no loss) but slow and availability-coupled. Semi-sync = wait for one replica ack — bounds loss without the full sync tax.
5. Range (ordered by key — good for range scans, prone to hot ranges), hash (even spread, no range scans), directory/lookup (a map from key→shard, flexible but the map is a dependency). Pick a partition key with high cardinality and even access that matches your dominant query — and that you won't need to change.
6. A hot shard = one shard gets disproportionate traffic (bad partition key / skewed access). Resharding is painful because moving data + remapping keys under `hash % N` moves almost everything; consistent hashing limits movement to ~1/N.
7. Single-shard (query includes the partition key) hits one shard — fast. Scatter-gather (no partition key) fans out to ALL shards and merges — slow, tail-latency-bound, scales poorly.
8. Cross-shard joins/2PC are slow and fragile (coordination, locking, partial-failure). Instead: denormalize so the data you need is co-located, or use a saga / async choreography, or duplicate reference data.
9. When reads dominate and a join is expensive/repeated: precompute/duplicate the data so a read is one lookup. Cost: write fan-out (every source update must update all copies) and consistency risk.
10. "What's your partition/shard key?" — the whole design (hot shards, cross-shard queries, resharding pain) follows from that choice.

## Multi-Region & Cell-Based Architecture
1. Latency (serve users from a nearby region — physics: ~1ms per 100km), disaster recovery / availability (survive a region outage), and data residency (GDPR-style "keep EU data in the EU").
2. Active-passive: one region serves, another is a warm standby (simpler, wasted capacity, failover has RTO/RPO). Active-active: all regions serve (full utilization, low latency) but you must handle cross-region writes/conflicts.
3. RTO = how long to recover after an outage (downtime target); RPO = how much data you can afford to lose (data-loss target). With async replication, RPO ≈ the replication lag at the moment of failure (e.g. 2000 writes/s × 5s lag ≈ 10k writes lost).
4. Reads served from the local region; writes routed to a global primary/home region and replicated out. Conflict resolution when multiple regions write: single-writer per key (e.g. home region), last-write-wins (simple, loses data), or CRDTs (merge without loss for suitable types).
5. Geo-DNS resolves a user to the nearest region's endpoint; anycast advertises the same IP from many locations and the network routes to the closest. Both get the user to a near region; health-aware routing fails over on outage.
6. Cells = independent, self-contained stacks each serving a partition of users (bulkheads). A bad deploy/tenant/outage is contained to one cell, so it affects only ~1/N of users instead of everyone — shrinking blast radius. A thin router maps a user to their cell.
7. Shuffle sharding assigns each tenant a RANDOM SUBSET of cells (say k of M) instead of one. Two tenants rarely share the exact same subset, so one abusive/failing tenant degrades only the few tenants who overlap its subset. Intuition: with M=8, k=2 there are C(8,2)=28 possible subsets, so a bad tenant fully overlaps only ~1/28 ≈ 3.6% of others (vs ~1/4 = 25% with a single-cell assignment) — and clients retry across their subset to route around the bad cell.
8. Cost (running N regions/cells), complexity (routing, deploys, data replication, testing failover), and consistency (cross-region lag/conflicts). You also need discipline about shared global dependencies, which can re-couple the cells.
