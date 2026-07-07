# Recall — Phase 2: Scaling

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track system_design/phase2_scaling`.

## Day 05 — Scaling From Zero to Millions of Users
- Q: What is the single load-bearing move that lets you clone the app tier, and the bug if you skip it?
  A: Make the app tier STATELESS — move sessions to a shared store (Redis) or a
     signed token. Skip it and local session memory causes the sticky-session
     bug: a user bounced to app#2 behind the LB is "logged out".
- Q: Why do read replicas come BEFORE sharding on the ladder?
  A: Reads dominate most systems, so replicas remove the read bottleneck first
     and are low-risk. Sharding is last because the partition-key choice is
     nearly irreversible and reintroduces cross-partition queries.
- Q: For each rung you add, what two things must you name?
  A: The ONE bottleneck it removes AND the ONE new problem it introduces (sticky
     sessions, replication lag, cache invalidation/stampede, cross-shard queries).
     Scaling is a sequence of trades, not a pile of buzzwords.
- Q: When is vertical scaling the right first lever, and why isn't it the endgame?
  A: Bigger box is the quick first move, but it caps out and is a single point of
     failure. Horizontal scaling (more boxes) is the endgame — and it's only
     cheap for STATELESS tiers.

## Day 06 — Load Balancing
- Q: L4 vs L7 — what can each route by, and when do you need L7?
  A: L4 routes by IP:port (fast, payload-blind); L7 terminates HTTP and routes by
     path/host/header/cookie. Choose L7 for content-based routing, TLS
     termination, or cookie stickiness — it costs CPU (a full proxy).
- Q: When does round robin fail, and what beats it?
  A: Round robin is even ONLY under uniform request cost. With variable request
     durations it piles onto a busy box; least-connections (or latency-aware EWMA)
     routes around it — the workhorse for variable-cost traffic.
- Q: Why are sticky sessions usually a smell?
  A: They trade even load and easy failover (a dying box drops its pinned
     sessions) just to avoid the real fix — a stateless app tier + shared session
     store. Prefer that.
- Q: How does an LB deliver availability, and how must the LB itself avoid being a SPOF?
  A: Health checks: probe each backend, pull failing ones from rotation, re-add on
     recovery — a dead box gets zero traffic. The LB runs redundantly
     (active-passive + floating VIP, or active-active behind anycast/DNS).

## Day 07 — Caching (and the Thundering Herd)
- Q: What exactly happens the microsecond a hot key expires, and how do you fix it?
  A: The stampede/thundering herd — thousands of concurrent requests miss and ALL
     flood the DB at once (self-inflicted DDoS). Fix: single-flight/coalescing
     (one recompute), early/probabilistic recompute, or stale-while-revalidate;
     jitter TTLs so keys don't expire in lockstep.
- Q: How do the write patterns differ on read-after-write freshness?
  A: Write-through keeps the cache correct for read-after-write (slower writes);
     write-back is fastest but can LOSE data on crash; cache-aside +
     invalidate-on-write is the common middle (next read reloads).
- Q: LRU vs LFU — when does each win?
  A: LRU evicts coldest-by-recency — good for temporal locality. LFU evicts
     least-popular — better when a stable hot set must survive a one-off scan
     burst. TTL is the self-healing safety net; invalidation is the precision tool.
- Q: In the demo, 1000 simultaneous misses cause how many DB loads naively vs with the fix?
  A: Naive cache-aside → 1000 DB loads (one per miss). Single-flight coalescing →
     exactly 1 (the leader recomputes; 999 followers read the populated entry).

## Day 08 — Consistent Hashing
- Q: Growing a 10-node cache to 11: how many keys move under modulo-N vs the ring?
  A: Modulo-N: ~91% remap (≈ 1 − 1/newN) — a cache miss-storm / data-migration
     disaster. Consistent-hashing ring: only ~1/11 (~9%). That's the whole point.
- Q: Why does the ring bound movement to ~1/N when a node is added or removed?
  A: Keys and nodes sit on one circular hash space; a key is owned by the first
     node clockwise. Adding a node only steals its adjacent arc; removing hands
     its single arc to the next node clockwise. Everything else keeps its owner.
- Q: What problem do virtual nodes solve, and what's the cost of more of them?
  A: With one token per node, arcs are uneven (hot spots) and a removed node
     dumps its whole arc on ONE neighbor. Many tokens per node smooth the load and
     split a departure across many survivors — cost is a bigger ring to search.
- Q: Why must you use a stable hash (hashlib), never Python's built-in hash()?
  A: Python's hash() is salted per process, so the ring layout would change every
     run and ownership becomes non-reproducible. CDC/Dynamo/Cassandra all need a
     stable hash for deterministic placement.

## Day 09 — Database Scaling
- Q: What order do you reach for DB scaling tools, and which scales reads vs writes?
  A: Functional partitioning (split by feature, low risk) and read REPLICAS first
     (scale reads + HA), then SHARDING when writes/data outgrow one primary.
     Replication scales reads; sharding scales writes + storage.
- Q: The partition key is "the whole game" — why?
  A: A query filtering on it hits ONE shard (cheap); any other query must
     scatter-gather across ALL shards (expensive, caps fan-out). Choosing the key
     = choosing which queries are cheap. And it's nearly irreversible.
- Q: What makes a shard key BAD, with the two classic failure modes?
  A: Low cardinality (e.g. country when 90% are in one) or monotonic id (all new
     writes hit the last shard) → HOT SHARD + dead shards. Pick high-cardinality,
     evenly-distributed, aligned to the dominant access pattern.
- Q: What does sharding kill, and what does that push you toward?
  A: Cross-shard JOINs and transactions. That pushes you to DENORMALIZATION
     (embed data so a read hits one place; writes now fan out to every copy) and
     to sagas/2PC for multi-shard writes.

## Day 09b — Multi-Region, Active-Active & Cell-Based Architecture
- Q: In active-passive DR, define RTO and RPO — and how do you drive RPO to zero?
  A: RTO = time to fail over (minutes to ~1hr). RPO = data you may lose = write
     rate × async replication lag. Synchronous replication makes RPO=0 but pays
     the cross-region RTT on every write.
- Q: Active-active must resolve concurrent writes — name the three strategies and their catch.
  A: Single-writer-per-key/home-region (no conflicts, one hop for foreign writes —
     Uber pins trips); LWW (simple but silently DROPS the loser = data loss);
     CRDTs (merge with no loss, more design work). GDPR can FORCE home-region.
- Q: What does a cell contain, and what is the blast radius of a cell failure?
  A: A cell is a full independent stack (LB → service → DB shard) behind a tiny
     shared router. A bad deploy/poison request is contained to 1/N of users —
     N=10 cells → at most 10% affected. Also gives cell-by-cell canary deploys.
- Q: Shuffle sharding: how does it shrink blast radius vs simple sharding for M=8, k=2?
  A: Simple sharding: a noisy tenant sinks its whole fixed shard = 1/(M/k) = 1/4 =
     25%. Shuffle sharding gives each tenant a random k-subset; a victim is fully
     down only if it drew the SAME subset = 1/C(8,2) = 1/28 ≈ 3.6%.
