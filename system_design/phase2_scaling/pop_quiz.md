# Pop Quiz — System Design, Phase 2 (Scaling)

> **The mastery gate, not a sampler.** Cover the answers, go top to bottom per
> technology, say each answer OUT LOUD, then reveal. **If you can answer every
> item in a technology's section, you own it — skip the lesson.** Any miss is the
> exact thing to re-read (the day file is in the heading). It is exhaustive by
> design — every point the lesson teaches, plus the numbers, edge cases, and
> gotcha follow-ups an interviewer pushes on.
>
> Drive it interactively (drill + per-technology pass/fail):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --track system_design/phase2_scaling --tech caching`
>
> Grade yourself: ✅ nailed it · 🟡 vague/incomplete · ❌ missed. Re-read only ❌/🟡.

<!-- FORMAT: `## Tech — file` = one technology (a quiz unit). `### x` = a subgroup.
     `- Q:` … `  A:` = one item (answer lines indented; blank line ends it). -->

## The Scaling Ladder (Zero to Millions) — `day_05_scale_zero_to_millions.py`
_One box holding app+DB grows to millions of users by removing one
bottleneck at a time and pushing state off the app tier into shared stores._

### The stateless-tier principle
- Q: What is the single load-bearing idea that lets an architecture scale
  horizontally, and why?
  A: "Make the app tier STATELESS." You can clone stateless boxes for
  free behind a load balancer; every piece of durable/session state is a
  coordination problem. State is the thing that resists scaling.

- Q: Why is "state" the thing that resists horizontal scaling?
  A: Cloning a stateless box just adds capacity, but any state on that box
  (sessions, DB) must be kept consistent across clones — a coordination
  problem. So you push state into shared stores and keep the clones dumb.

- Q: What discipline is the interviewer actually testing with "walk me
  through how you'd scale it"?
  A: Identify the CURRENT bottleneck, apply the SMALLEST change that removes
  it, and NAME the new state/consistency problem it introduces. Each rung
  removes ONE limit and adds ONE new problem. It's a sequence of trades,
  not a pile of buzzwords (not "microservices + Kafka" up front).

- Q: What is the recurring pattern at every rung of the ladder?
  A: A bottleneck triggers the move → the change fixes it → a new
  state/consistency problem appears. You must name both the fix and the
  new problem (sticky sessions, replication lag, cache invalidation,
  cross-shard queries).

### Stage 0 — Single box
- Q: Stage 0: what's the shape, where does state live, and rough capacity?
  A: App + DB on ONE machine. State: app process memory holds sessions,
  local disk holds the DB. ~100 RPS. App tier is NOT stateless.

- Q: What are the failure/scaling limits of the single box?
  A: One machine — its failure loses EVERYTHING (sessions and data). Scales
  only VERTICALLY (bigger box). No independent scaling of app vs DB.

### Splitting the DB tier (Stage 1)
- Q: Stage 1: what triggers splitting app and DB onto separate machines,
  and what does it fix?
  A: App and DB fighting for the same CPU/RAM/disk on one box. Splitting
  lets you scale the two tiers INDEPENDENTLY. ~500 RPS.

- Q: After splitting tiers (Stage 1), where does state live and what new
  problem appears?
  A: DB lives on its own box; sessions STILL in app memory. New problem: a
  network hop appears between app and DB, and it's still a single app +
  single DB (both single points of failure).

### Load balancer + app servers (Stage 2)
- Q: Stage 2: what change removes the single-app-box CPU bottleneck?
  A: Put a load balancer in front and CLONE the app tier (multiple app
  servers). ~2,000 RPS.

- Q: Stage 2 is a TRAP. What breaks the moment you clone the app tier?
  A: Sessions still live in per-app memory. User logs in on app#1, next
  request round-robins to app#2, which never saw the login → user is
  "logged out." This is the sticky-session bug.

- Q: In the code, how is the Stage-2 trap demonstrated concretely?
  A: `_InMemoryApp` keeps sessions in local `dict`. app1.login stores
  tok-123; app1.whoami("tok-123")=="alice" but app2.whoami("tok-123") is
  None — the second box never saw the login.

### Where session state lives
- Q: What are the three ways to handle session state behind a load
  balancer?
  A: (1) Sticky sessions (LB pins a user to one box — the anti-pattern /
  affinity), (2) Shared session store like Redis (all boxes read/write it),
  (3) Stateless signed tokens like JWT (state carried in the token itself).

- Q: Why are sticky sessions a poor answer even though they "fix" the trap?
  A: Session affinity ties a user to one box, so that box is a mini-SPOF and
  load can't rebalance freely; if it dies the user's session is lost. The
  clean fix is to externalize state so the app tier clones freely.

- Q: Stage 3: what is the fix, and what property does the app tier gain?
  A: Move session state OUT of the app into a shared store (Redis) OR a
  signed JWT; the DB stays the source of truth. The app tier becomes truly
  STATELESS and can be cloned freely. ~5,000 RPS.

- Q: Redis session store vs JWT — what's the trade-off?
  A: Shared store (Redis): server holds state, easy to revoke, extra
  network hop. JWT: stateless/no lookup, but revocation is hard (valid
  until expiry) and the signed claims travel with each request.

- Q: In the code, how is the Stage-3 fix shown?
  A: `_SharedSessionStore` (models Redis): one store all boxes hit.
  store.login writes tok-123 once; both "app1" and "app2" reads resolve
  whoami("tok-123")=="alice" from the SAME store.

- Q: At which stage does `app_tier_stateless` flip to True, and what does
  the test assert about it?
  A: It flips at stage 3 (`flipped_at == 3`) and STAYS True for every rung
  ≥ 3. That monotonic flip is the whole story the invariants assert.

### Read replicas (Stage 4)
- Q: Once the app tier is stateless (Stage 3), what becomes the next
  bottleneck?
  A: Reads now hammer the single DB primary. Reads dominate most systems,
  so the DB read load tips over first.

- Q: Stage 4: what's the fix and how does traffic split?
  A: Add READ REPLICAS. Writes go to the PRIMARY (source of truth); reads
  fan out across replicas (eventually-consistent copies). ~20,000 RPS.

- Q: Stage 4: where does state live and what new problem appears?
  A: Primary = source of truth; replicas = eventually-consistent copies.
  New problem: replication lag → read-your-writes can go STALE (you write,
  then read a replica that hasn't caught up).

- Q: Show the arithmetic in the code that motivates replicas.
  A: 20,000 reads : 1,000 writes (20:1). With 4 replicas each sees
  20000/4 = 5,000 reads; the primary carries only the 1,000 writes (plus
  replication fan-out), not the read flood.

- Q: Why do read replicas come BEFORE sharding on the ladder?
  A: Because READS dominate most systems — replicas buy read throughput
  cheaply. Sharding is harder (irreversible partition key) so it's saved
  for last, once the WRITE ceiling is the actual limit.

### Cache & CDN (Stage 5, and CDN at Stage 6)
- Q: Stage 5: what triggers adding a cache, and what does it hold?
  A: Even replicas cost, and hot keys get read repeatedly. Add a CACHE
  (Redis/Memcached) in front of the DB for hot data. The cache holds a
  fast, possibly-STALE copy; the DB stays the source of truth. ~80,000 RPS.

- Q: Stage 5: what two new problems does caching introduce?
  A: Cache INVALIDATION (keeping the copy fresh vs the DB truth) and
  cache STAMPEDE on expiry (many requests miss at once and all hit the DB
  for the same key).

- Q: What is a CDN's job and what state does it hold?
  A: A CDN caches static assets (bytes) at edge locations near users,
  offloading static egress from your origin. State: the edge caches bytes.
  Introduced at Stage 6.

- Q: Cache vs CDN — what's the difference in what they cache and where?
  A: Cache (Redis/Memcached) sits in your data center in front of the DB and
  caches HOT DATA/query results; CDN sits at the network edge near users and
  caches STATIC ASSET bytes.

### Sharding & multi-region (Stage 6)
- Q: Stage 6: what bottleneck forces sharding?
  A: One DB (single primary) can't hold the WRITE volume or the total data
  size. Sharding makes writes scale HORIZONTALLY. ~500,000 RPS.

- Q: Stage 6: what is sharding and where does state live?
  A: Partition the data across shards by a PARTITION KEY (e.g. shard0 |
  shard1 | ...). State is partitioned across shards; writes scale out. The
  CDN edge caches static bytes.

- Q: Stage 6: what new problem does sharding introduce, and why is it
  called "forever"?
  A: Cross-shard queries (a query spanning partitions is expensive/hard)
  and the partition-KEY choice — it's nearly irreversible, so a bad key
  haunts you forever. Deferred to Day 9.

- Q: How does read-replica scaling differ from sharding in what they scale?
  A: Replicas scale READS (copies of the full dataset, eventually
  consistent). Sharding scales WRITES and data SIZE (disjoint partitions of
  the data). Reads first (replicas), writes last (shards).

### The order & why
- Q: Recite the full ladder in order.
  A: 0 single box → 1 split app/DB tiers → 2 LB + cloned app tier →
  3 externalize session state (stateless app) → 4 read replicas →
  5 cache layer → 6 shard the DB + push assets to a CDN.

- Q: What invariants does `demo_ladder_invariants` assert, and what do they
  represent?
  A: (1) Capacity STRICTLY increases at every rung (each change removes a
  real bottleneck) — caps == sorted(caps), all distinct. (2) App tier is
  stateful until stage 3, then stateless for all rungs ≥ 3.

- Q: List the rough capacity numbers for each stage.
  A: Stage 0 ≈ 100, 1 ≈ 500, 2 ≈ 2,000, 3 ≈ 5,000, 4 ≈ 20,000,
  5 ≈ 80,000, 6 ≈ 500,000 RPS. (Deliberately rough/illustrative.)

- Q: Vertical vs horizontal scaling — when to use each?
  A: Vertical (bigger box) is the quick FIRST lever but caps out and is a
  single point of failure. Horizontal (more boxes) is the ENDGAME but is
  only cheap for STATELESS tiers — which is why externalizing state matters.

- Q: What's the wrong instinct candidates show, versus the signal the
  interviewer wants?
  A: Wrong: jump straight to "microservices and Kafka." Wanted: discipline
  — find the current bottleneck, smallest fix, name the new problem. Scaling
  is a sequence of trades.

- Q: Name the specific NEW problem introduced at each rung.
  A: S1 network hop + still single app/DB; S2 sticky-session logout; S3
  reads hammer the single primary; S4 replication lag / stale
  read-your-writes; S5 cache invalidation + stampede; S6 cross-shard
  queries + irreversible partition-key choice.

- Q: Which later-day topics do caching and sharding forward-reference?
  A: Caching (invalidation + stampede) → Day 7. Sharding (cross-partition
  queries, partition-key choice) → Day 9.

## Load Balancing — `day_06_load_balancing.py`
_A load balancer spreads incoming requests across a pool of backend servers
so no box is overwhelmed and a dead box is bypassed._

### L4 vs L7
- Q: What are the two axes an interview probes on load balancers?
  A: (1) WHICH LAYER it operates at (L4 vs L7), and (2) WHICH ALGORITHM
  it uses to pick a server — and the tradeoffs of each.

- Q: What does an L4 (transport) load balancer route by, and what can't
  it do?
  A: Routes by IP:port; forwards TCP/UDP without looking inside the
  payload. It's fast, cheap, and protocol-agnostic (a packet switch), but
  CANNOT route by URL/cookie/header. Examples: AWS NLB, LVS, IPVS.

- Q: What can an L7 (application) load balancer do that L4 cannot, and
  what does it cost?
  A: It terminates the connection and parses HTTP, so it can route by
  path, host, header, or cookie (`/api/*` -> service A). It enables TLS
  termination, cookie stickiness, request rewriting, and smarter health.
  Cost: CPU — it's a full proxy. Examples: AWS ALB, Nginx, Envoy, HAProxy.

- Q: When should you specifically choose L7 over L4?
  A: When you need content-based routing (by path/host/header/cookie),
  TLS termination, or cookie-based sticky sessions.

- Q: Does an L4 LB establish/terminate the TCP connection to the client?
  A: No — it forwards packets (IP:port), staying payload-blind. L7
  terminates the client connection and opens its own to the backend
  (it's a full proxy), which is what lets it read HTTP.

### Algorithms
- Q: How does ROUND ROBIN work and what is its blind spot?
  A: Hands out servers in rotation. Simple and even under uniform request
  cost, but ignores that server load and request cost vary.

- Q: What problem does WEIGHTED ROUND ROBIN solve, and how?
  A: A heterogeneous fleet (unequal box sizes). Bigger boxes get more
  slots (higher weight), so they receive proportionally more traffic.

- Q: How is weighted round robin implemented in the lesson?
  A: Each server is expanded into `weight` virtual slots, then the LB
  rotates through the slot list. The slot list is rebuilt on every pick
  so health changes take effect immediately.

- Q: How does LEAST CONNECTIONS pick a server, and when is it the
  workhorse?
  A: Sends to the healthy server with the fewest in-flight requests. It
  adapts to uneven request DURATIONS — a slow request "sticks" load to a
  box and least-conn routes around it. It's the workhorse for
  variable-cost traffic.

- Q: How does the lesson break ties in least-connections?
  A: By server name, for determinism: `min(pool, key=lambda s:
  (s.inflight, s.name))`.

- Q: What does IP HASH / CONSISTENT HASH give you, and how?
  A: Cheap session affinity: hash a key (client IP, user id) to a server
  so the same client always lands on the same server — no shared session
  store needed.

- Q: How does the lesson's IPHash map a key to a server, and what does it
  require?
  A: `sha1(key)`, take the first 8 bytes as a big-endian int, then modulo
  the healthy pool size. It requires a routing key (raises if key is
  None) and raises if the pool is empty.

- Q: What is the modulo pitfall of plain IP hashing, and the fix?
  A: When the pool size changes, `h % N` remaps ALMOST EVERY key. Fix:
  consistent hashing (Day 8) — a ring that keeps most mappings stable and
  bounds the churn to ~1/N of keys.

- Q: What is least-response-time / latency-aware (EWMA) balancing?
  A: Route by an exponentially-weighted moving average of each backend's
  response latency, not just connection count — favoring the fastest-
  responding servers. A refinement of least-connections for variable cost.

- Q: What is power-of-two-choices and why does it beat pure random /
  round-robin?
  A: Sample two servers at random and send to the lighter of the two.
  Cheap (no global state) yet exponentially reduces max load / imbalance
  vs random or plain round-robin (Mitzenmacher, 2001).

- Q: Round robin over 3 equal servers and 3000 requests — how even is the
  distribution?
  A: Even to within 1 request (max count minus min count <= 1).

- Q: Weighted RR with big:small weights 2:1 over 3000 reqs — what ratio?
  A: big gets ~2x small's share (ratio ~1.9–2.1), i.e. proportional to
  weight.

### Health & failure
- Q: What is a health check and how does an LB use it?
  A: The LB probes each backend (TCP connect, or an L7 `GET /health`),
  removes failing ones from rotation, and re-adds them when they recover.

- Q: How exactly does an LB "deliver availability"?
  A: Via health checks — a dead box gets ZERO traffic. Probe, pull failing
  backends from rotation, re-add on recovery.

- Q: Active vs passive health checks?
  A: Active = the LB proactively probes (TCP connect / GET /health).
  Passive = the LB notices real requests failing (errors/timeouts) and
  ejects the node. Passive complements active.

- Q: In the demo, s2 is marked down over 300 round-robin requests — what
  happens?
  A: s2 receives 0 traffic; all requests go to {s1, s3}. It re-enters
  rotation on `mark_up`.

- Q: What happens if all servers are unhealthy when a request arrives?
  A: The pool is empty, so `pick` raises `RuntimeError("no healthy
  servers")` — there's nowhere to route.

### Sticky sessions
- Q: What are sticky sessions (session affinity) and how are they
  implemented?
  A: Pin a client to one server — usually via a cookie (L7) or client-IP
  hash (L4) — so its requests keep hitting the same backend.

- Q: When are sticky sessions actually needed?
  A: Only if the app keeps LOCAL session state on the server — which Day 5
  says to avoid.

- Q: Why do sticky sessions hurt scaling and failover?
  A: They break even load distribution and complicate failover: when a
  server dies, all its pinned sessions are dropped. They also reduce the
  LB's freedom to route to the best backend.

- Q: What is the "real fix" that sticky sessions avoid?
  A: A stateless app tier plus a shared session store (Day 5) — then any
  server can serve any request.

- Q: Why is "sticky sessions" often called a smell in interviews?
  A: It trades away even load and easy failover just to avoid the real
  fix (externalizing session state).

### HA & the SPOF
- Q: What's the core risk of putting an LB in front of your fleet?
  A: The LB itself becomes a single point of failure (SPOF) — if it dies,
  the whole fleet is unreachable regardless of backend health.

- Q: How do you make the LB itself highly available?
  A: Run it redundantly: active-passive with a floating VIP, or
  active-active behind anycast/DNS.

- Q: How does active-passive VIP failover work?
  A: Two LBs share a virtual IP (VIP); the passive one monitors the active
  (e.g. VRRP/keepalived heartbeat) and takes over the VIP if the active
  fails, so clients keep using the same address.

- Q: How does active-active LB redundancy work?
  A: Multiple LBs serve traffic simultaneously — clients are spread across
  them via DNS (multiple A records) or anycast (same IP announced from
  many locations, routed to the nearest/healthy one).

### Global vs local
- Q: What's the difference between global (GSLB) and local load
  balancing?
  A: Global/GSLB distributes across regions/data centers — typically via
  DNS or anycast, BEFORE a connection is even made. Local LB distributes
  across servers within one data center/pool.

- Q: How does DNS-based / anycast balancing act before the connection
  starts?
  A: DNS hands back an IP for a nearby/healthy site (GeoDNS, weighted
  records); anycast announces one IP from many sites and BGP routes the
  client to the closest. The routing decision happens at name-resolution
  or network layer, before TCP.

### TLS & connections
- Q: What is TLS termination and which layer does it?
  A: The L7 LB decrypts TLS at the edge, then talks (often) plaintext or
  re-encrypted HTTP to the backends — centralizing certs and offloading
  crypto from app servers.

- Q: What is connection draining (graceful shutdown)?
  A: When a backend is being removed/deployed, the LB stops sending it NEW
  connections but lets EXISTING in-flight requests finish (up to a
  timeout) before fully pulling it — avoiding dropped requests.

### Gotchas
- Q: What is "the gotcha they're testing" with round robin?
  A: Round robin LOOKS fair but assumes uniform request cost. Under a mix
  of cheap and expensive requests it imbalances badly; least-connections
  (or latency-aware/EWMA) balances far better.

- Q: In the slow-request demo, why does round robin do worse than
  least-connections?
  A: RR keeps piling onto a box even while its slow requests stay
  in-flight; least-conn sees the growing in-flight count and routes around
  the busy box, keeping the two servers' in-flight load closer together.

- Q: Why is plain IP-hash affinity fragile compared to a shared session
  store?
  A: A pool-size change (scaling or a failed node) remaps most keys under
  modulo hashing, so affinity — and any state riding on it — breaks. A
  shared store makes the app tier stateless and immune to remapping.

- Q: Does the LB doing a health check guarantee correctness of responses?
  A: No — a TCP-connect or GET /health probe only tests reachability/
  liveness, not that the app returns correct data. A box can pass health
  checks while serving errors; passive checks (watching real failures)
  help catch that.

## Caching — `day_07_caching.py`
_A fast, small store of a possibly-stale copy in front of a slow authoritative source._

### Core idea & when to use
- Q: What is a cache in one sentence, and what does it trade?
  A: A fast, small store of a possibly-STALE COPY in front of a slow
     authoritative source; it trades CONSISTENCY for LATENCY + LOAD relief.
- Q: What single number decides if a cache is worth it, and what's the formula?
  A: The HIT RATIO. Effective latency ≈ hit% × cache_latency + miss% ×
     (cache_latency + source_latency). A low hit ratio just adds a hop.
- Q: What access pattern makes a cache pay off, and what kills it?
  A: Pays off under SKEW/hot keys (a small key set gets most traffic — Zipf).
     Killed by a uniform/scan workload where the working set ≈ the whole dataset
     (no locality → misses dominate).
- Q: Name three situations where you should NOT add a cache.
  A: (1) Write-heavy with low reuse; (2) strict read-after-write needed and not
     engineerable; (3) source already fast / working set ≈ full dataset. A cache
     then just adds a hop, staleness, and an invalidation problem.
- Q: Where can caching live in a request path? Name the layers.
  A: Client/browser → CDN/edge → load-balancer/reverse-proxy → application
     in-process (local) → distributed cache (Redis/Memcached) → DB buffer pool.
     More layers = more places for stale data.
- Q: Local (in-process) vs distributed cache — the tradeoff?
  A: Local = fastest (no network), but per-node and inconsistent across the
     fleet (and cold on deploy). Distributed = shared, consistent view, survives
     restarts, but adds a network hop and is a separate thing to scale/operate.

### Read/write patterns (all four + when)
- Q: Cache-aside (lazy loading) — how it works and why it's the default?
  A: App checks cache; on MISS reads DB and populates; writes go to DB and
     INVALIDATE/replace the entry. Default: caches only what's requested, and a
     cache outage just means more DB reads (resilient).
- Q: Read-through vs cache-aside?
  A: Same effect, but the CACHE LIBRARY loads from the DB on a miss — app only
     talks to the cache. Encapsulated cache-aside.
- Q: Write-through — behavior and tradeoff?
  A: Write cache AND DB SYNCHRONOUSLY. Always-fresh cache (good read-after-write)
     at the cost of slower writes.
- Q: Write-back (write-behind) — behavior, upside, danger?
  A: Write cache, flush to DB ASYNC/batched. Fast, high write throughput — but a
     CRASH BEFORE FLUSH loses data. Only where loss is tolerable or the log is durable.
- Q: Which pattern guarantees a read right after a write sees the new value?
  A: Write-through (or cache-aside that UPDATES on write). Cache-aside that only
     INVALIDATES then lazily reloads is the common, safe default but has a tiny
     window.
- Q: A write invalidates the cache, then a concurrent read repopulates it with
     the OLD DB value before the write commits. What is this and one fix?
  A: A stale-repopulation race. Fixes: delete-after-commit ordering, versioned
     writes / CAS, or Facebook-style "leases" (a token that lets only the
     lease-holder set the key).

### Eviction & TTL
- Q: Why must a cache evict, and what does LRU evict vs LFU?
  A: It's BOUNDED. LRU drops the coldest-by-recency (temporal locality). LFU
     drops the least-popular (protects a stable hot set from a burst of one-offs).
- Q: When does LFU beat LRU (concrete example)?
  A: A one-off SCAN of many cold keys would flush the hot set under LRU; LFU
     keeps the popular keys. (Downside: LFU can be slow to adapt when popularity shifts.)
- Q: What is TTL for vs explicit invalidation, and do you use both?
  A: TTL = self-healing SAFETY NET (stale data expires even if you forget to
     invalidate). Explicit invalidation on write = PRECISION tool. Use BOTH.
- Q: Why is "cache invalidation" called one of the two hard problems?
  A: Keeping every copy across every layer correct after a write is a
     distributed-consistency problem; the failure mode (serving stale data) is silent.

### The thundering herd / cache stampede (nail every mitigation + the numbers)
- Q: Describe exactly what happens the microsecond a very hot key expires.
  A: Thousands of concurrent requests all MISS at once and stampede the DB to
     recompute the SAME value — a self-inflicted DDoS that can topple the DB at
     peak traffic.
- Q: Mitigation 1 — single-flight / request coalescing?
  A: A per-key lock: only the FIRST miss recomputes; the rest WAIT and share the
     result. Collapses N simultaneous misses to ONE DB load.
- Q: Mitigation 2 — early / probabilistic recompute?
  A: Refresh a hot key SLIGHTLY BEFORE it expires (one request volunteers, e.g.
     XFetch draws a random early-refresh time) so it never goes cold.
- Q: Mitigation 3 — stale-while-revalidate?
  A: Serve the STALE value while ONE background refresh runs — no request ever
     blocks on the DB.
- Q: Mitigation 4 — TTL jitter?
  A: Randomize TTLs so many keys don't expire in the SAME second (avoids
     synchronized mass misses / a periodic stampede).
- Q: The lesson's numbers — naive cache-aside vs coalescing for 1000 simultaneous misses?
  A: Naive = 1000 DB loads (one per miss); single-flight = 1.
- Q: What is a "cache penetration" (vs stampede) and how do you stop it?
  A: Requests for keys that DON'T exist (or malicious random keys) always miss
     and hit the DB. Fix: cache the negative result (short TTL) or a Bloom filter
     to reject known-absent keys before the DB.

### CDN (edge caching)
- Q: What is a CDN and what two things does it buy you?
  A: A geographically distributed cache of static (and cacheable dynamic) content
     AT THE EDGE, near users. Cuts LATENCY (fewer/shorter hops) and OFFLOADS
     origin bandwidth.
- Q: How is CDN freshness and invalidation controlled?
  A: Cache-Control / ETag headers + TTLs govern freshness; PURGE or
     VERSIONED URLs (content hashes) handle invalidation.
- Q: Push vs pull CDN?
  A: Pull = CDN lazily fetches from origin on first miss (simple, good for lots
     of content). Push = you upload/prime content to the CDN (control over what's
     cached, good for large/predictable assets).

### The one-liner they're testing
- Q: If asked "what happens when a hot key expires?" and you answer only "it
     reloads from the DB," what did you miss?
  A: The STAMPEDE — you must name coalescing/single-flight, early recompute, or
     stale-while-revalidate, and flag cache invalidation as the correctness risk.

## Consistent Hashing — `day_08_consistent_hashing.py`
_Distributes keys across N nodes so that adding/removing a node moves only
~1/N of keys, instead of nearly all of them under `hash(key) % N`._

### The problem with modulo-N
- Q: What is the naive scheme for spreading keys across N servers, and
  why is it appealing at first?
  A: `server = hash(key) % N`. It's dead simple and perfectly balanced —
  keys spread evenly across the N buckets. The catch is only exposed when
  N changes.

- Q: Why is modulo-N a trap when N changes?
  A: Changing N changes the modulus, which is a completely different
  arithmetic. For random hashes almost every key's `hash(k) % N` result
  changes, so nearly ALL keys remap to a different server on a single
  add/remove.

- Q: What fraction of keys move under modulo-N when growing to newN nodes?
  A: Roughly `1 - 1/newN`. Only the ~1/newN of keys that happen to land
  on the same bucket stay put; the rest move.

- Q: Concrete number — 4 nodes to 5 nodes under modulo-N: what fraction
  moves?
  A: ~1 - 1/5 = ~80%. The demo `demo_modulo_is_catastrophic` measures
  this over 20,000 keys and asserts frac > 0.70.

- Q: Concrete number — 10 nodes to 11 nodes under modulo-N?
  A: ~1 - 1/11 = ~91% of keys move. This is the flagship "gotcha" number.

- Q: Why is mass remapping catastrophic specifically for a cache vs a
  data store?
  A: Cache: a near-total miss storm — almost every lookup misses and
  hammers the backing store simultaneously. Data store: nearly the entire
  dataset has to be physically migrated between nodes.

### The ring
- Q: What is the core construction of consistent hashing?
  A: Map BOTH keys and nodes onto the same circular hash space [0, 2^b).
  A key is owned by the first node found walking clockwise from the key's
  position, wrapping past the top of the ring.

- Q: How does a key find its owner on the ring, precisely?
  A: Hash the key to a position, then walk clockwise to the first node
  token at position >= the key's hash; if you run off the top, wrap
  around to the first token (smallest position).

- Q: When you add a node, which keys does it take over?
  A: Only the arc between the new node's position and the previous node
  counter-clockwise. It steals those keys from the node that used to own
  that arc; every other key keeps its owner.

- Q: When you remove a node, where do its keys go?
  A: Its arc is handed to the next node clockwise. Only the departed
  node's keys move; all other keys are untouched.

- Q: In the code, how is the clockwise walk / wrap implemented?
  A: `idx = bisect.bisect_left(self._tokens, _hash(key))` on the sorted
  token list; if `idx == len(tokens)` it wraps to `idx = 0`. Then
  `self._ring[self._tokens[idx]]` gives the owning node name.

### Rebalancing math
- Q: What fraction of keys move when adding/removing one node on the ring?
  A: ~1/N — only the keys in the affected arc(s). Bounded churn, not a
  full reshuffle.

- Q: Adding the 5th node to a 4-node ring — target fraction moved?
  A: ~1/5 = 20%. `demo_ring_moves_one_over_n` (vnodes=200) asserts the
  measured value lands in 0.12 < frac < 0.28.

- Q: 10 to 11 nodes on the ring — fraction moved, vs modulo?
  A: Ring: ~1/11 (~9%); asserted < 0.15. Modulo: ~91%; asserted > 0.80.
  The demo also asserts ring < modulo/4 — dramatically better.

- Q: Why is the "~1/N moved" property the whole point?
  A: It bounds DATA MOVEMENT / cache churn on resize. Adding the Nth node
  migrates about 1/N of the keyspace to it (from its new neighbors), not
  the whole dataset — which is what makes ONLINE resizing affordable.

- Q: Removing 1 of 4 nodes — how many keys move and which ones?
  A: ~1/4 (~25%; demo asserts 0.15 < frac < 0.35), and ONLY keys that
  were owned by the removed node. `demo_removal_reassigns_to_survivors`
  asserts every moved key had owner "C" before and no key maps to C
  after.

### Virtual nodes
- Q: What is a virtual node (vnode / token)?
  A: A physical node is placed on the ring at MANY positions instead of
  one. Each physical node owns `vnodes` tokens scattered around the ring.
  In code, token = `_hash(f"{name}#{i}")` for i in range(vnodes).

- Q: What goes wrong with only ONE point per physical node?
  A: Two problems. (1) Arcs are uneven by luck of the hash, so load is
  lumpy — some nodes get far more keys (hot spots). (2) Removing a node
  dumps its entire arc onto ONE neighbor, overloading it.

- Q: How do virtual nodes fix load distribution?
  A: With many tokens per node, arc lengths average out, so each physical
  node's total share converges to fair. More vnodes => tighter balance.

- Q: How do virtual nodes fix the removal hot-spot?
  A: A departed node's many small arcs are handed to MANY different
  clockwise successors, so its keys split across many survivors instead
  of piling onto one.

- Q: What is the cost of more virtual nodes?
  A: A bigger ring to search (more tokens => larger sorted list, more
  memory, slightly slower lookups) and more bookkeeping. Tradeoff:
  balance/low-variance vs ring size.

- Q: How does the file quantify that vnodes smooth load?
  A: `demo_vnodes_smooth_load` computes imbalance =
  (max share - min share) / ideal share across 3 nodes, and asserts
  imbalance at vnodes=300 < imbalance at vnodes=1 (fewer vnodes = lumpier).

- Q: What is the default vnode count in the HashRing constructor?
  A: 100 (`def __init__(self, vnodes: int = 100)`). Constructor rejects
  vnodes <= 0. Demos use 200–300 for tighter bands.

- Q: Besides even load, what other real-world need do vnodes serve?
  A: Heterogeneous node sizes — give a bigger machine more tokens so it
  owns proportionally more of the ring, weighting capacity.

### Uses & alternatives
- Q: Where is consistent hashing used in production systems?
  A: Dynamo/Cassandra partitioning, Memcached/Redis client-side sharding,
  CDN / request routing, and load balancers with session affinity.
  Probed at Amazon (DynamoDB), Uber, Discord, Databricks, Meta.

- Q: What is bounded-load consistent hashing and why does it exist?
  A: An extension that caps how many keys any single node can own (a load
  bound). Even with vnodes, popular keys or skew can overload a node;
  bounded-load spills overflow to the next node so no node exceeds its
  cap — trading a little locality for a hard load ceiling.

- Q: What is rendezvous (HRW) hashing, the alternative primitive?
  A: Highest Random Weight: for a key, compute `hash(key, node)` for
  EVERY node and pick the node with the highest score. No ring — the key
  independently ranks all nodes and takes the winner.

- Q: What's the tradeoff of rendezvous hashing vs a ring?
  A: HRW needs no ring/token structure and gives naturally even load plus
  a clean ranked fallback list, but lookup is O(N) per key (score every
  node) vs the ring's O(log N) bisect. HRW is great for small/moderate N
  or when you want ordered replica preference; the ring scales better to
  many nodes.

### Gotchas
- Q: The canonical interview question and its two answers?
  A: "10-node cache, add an 11th — how many keys move?" Modulo-N: ~91%
  (disaster). Consistent hashing: ~1/11 (~9%). You must be able to
  explain WHY the ring bounds movement and WHY vnodes are needed for even
  load.

- Q: Why must you use a STABLE hash, not Python's built-in `hash()`?
  A: Python's built-in `hash()` for strings is salted per process
  (PYTHONHASHSEED), so ring layout would change every run and ownership
  becomes non-reproducible. The file uses `hashlib.sha1(...)` truncated
  to 64 bits (`_hash`) for a deterministic hash.

- Q: How does `_hash` produce its value?
  A: `int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big")` —
  first 8 bytes of the SHA-1 digest as a big-endian 64-bit int.

- Q: How does the ring handle two tokens hashing to the same position?
  A: `self._ring.setdefault(tok, name)` ignores astronomically-rare token
  clashes (first writer wins). Rare enough to be safely ignored at 64-bit
  space.

- Q: Does more vnodes reduce the fraction of keys that MOVE on a resize?
  A: No — the fraction moved is still ~1/N regardless of vnodes. What
  more vnodes reduce is the VARIANCE around that 1/N and the load
  imbalance; they make the distribution and the reshuffle tighter, not
  smaller on average.

- Q: If a key's hash exceeds every token position, who owns it?
  A: The node at the smallest token position — you wrap around the top of
  the ring (idx reset to 0). The ring is circular, so there's always an
  owner as long as the ring is non-empty.

- Q: What happens if you call owner() on an empty ring?
  A: It raises RuntimeError("empty ring") — there are no tokens to walk
  to.

- Q: Is consistent hashing perfectly balanced like modulo-N?
  A: No. Modulo-N is perfectly balanced but brittle; consistent hashing
  trades a little balance (needing vnodes to approach even load) for
  stability under membership changes. That stability is the whole reason
  it's used.

- Q: What determines rebalancing cost when scaling a cluster up?
  A: It's proportional to ~1/N of the keyspace per node added, not the
  whole dataset — the property that makes online resizing/elastic scaling
  practical.

## Database Scaling — `day_09_database_scaling.py`
_You scale a DB past one box by replicating (reads + HA), then sharding
(writes + data), plus federation and denormalization — in that order._

### Vertical vs horizontal
- Q: What is vertical scaling (scale up) and what's its ceiling?
  A: Buy a bigger box — more CPU/RAM/faster disk on the single primary.
  Simplest, no app changes, keeps one consistent DB. Ceiling: hardware
  has a max, cost grows super-linearly, and it's still one machine =
  one failure point and one write bottleneck.

- Q: What is horizontal scaling (scale out) and what does it cost you?
  A: Add more machines: replicas (copies) or shards (disjoint slices).
  Scales past any single box, adds redundancy. Cost: distributed-system
  complexity — replication lag, cross-shard queries, no easy joins/
  transactions, resharding pain.

- Q: Which levers scale READS vs WRITES vs STORAGE?
  A: Replication scales READS (and gives HA), not writes or storage —
  every replica holds the whole dataset and applies every write.
  Sharding scales WRITES and STORAGE (each shard holds a disjoint
  subset). Caching/indexing scale reads without new DBs.

### The order you apply levers
- Q: In what order should you reach for DB scaling tools, and why?
  A: (1) Indexing + caching (cheapest, no topology change). (2) Read
  replicas / read-write splitting (scale reads + HA). (3) Functional
  partitioning / federation (low-risk, split by feature). (4) Sharding
  (only when writes/data outgrow one primary — highest complexity).
  Do the cheap, reversible things first; sharding is nearly irreversible.

- Q: Why are indexing and caching the FIRST levers, before sharding?
  A: They often remove the bottleneck entirely with no topology change,
  no shard-key decision, and no loss of joins/transactions. An index
  turns a table scan into a seek; a cache absorbs hot reads. Only shard
  when a single primary genuinely can't hold the write/data volume.

### Replication & read scaling
- Q: What is leader-follower (primary-replica) replication?
  A: The default topology. Primary takes all writes; replicas take
  reads. Reads scale with the number of replicas. The primary is the
  write bottleneck and a failover point; replicas provide HA.

- Q: How does read/write splitting work in the app?
  A: Route writes (and reads that must be fresh) to the primary; route
  the bulk of reads to replicas. A proxy or the driver picks the
  endpoint. This offloads the primary but exposes replication lag.

- Q: What does replication NOT give you?
  A: It does NOT increase total storage capacity or single-key write
  throughput — every replica is a full copy and must apply every write.
  For those you need sharding.

- Q: What is multi-leader / leaderless replication and its trade-off?
  A: Multiple write points (geo-distributed, or Dynamo-style quorum).
  Scales/avails writes, but introduces WRITE CONFLICTS you must resolve:
  last-write-wins, vector clocks, or CRDTs. More power, more pain.

### Replication modes
- Q: Synchronous vs asynchronous vs semi-synchronous replication?
  A: Sync: primary waits for replica(s) to ack before committing — zero
  data loss on failover, but higher write latency and stalls if a
  replica is slow. Async: commit immediately, ship to replicas after —
  fast, but a failover can lose the un-shipped tail. Semi-sync: wait for
  at least ONE replica to ack (durability floor) but not all — a middle
  ground.

- Q: With async replication, what do you lose if the primary dies?
  A: Any writes committed on the primary but not yet shipped to a
  replica — the acknowledged-but-unreplicated tail. That window is the
  durability cost of async.

### Replication lag
- Q: What is replication lag and what consistency does it force?
  A: The delay before a write on the primary appears on a replica.
  It makes replicas EVENTUALLY consistent — a read hitting a lagging
  replica can return stale data.

- Q: What is the read-your-writes problem?
  A: A user writes to the primary, then immediately reads from a
  lagging replica and doesn't see their own write — looks like the
  write was lost. Classic symptom of replica reads under lag.

- Q: How do you fix read-your-writes under replication lag? (3 ways)
  A: (1) Route reads that follow a write to the PRIMARY for a short
  window. (2) Sticky/session routing: pin that session's reads to a
  replica known to have the write. (3) Wait-for-LSN: record the write's
  log position (LSN) and only read from a replica that has replayed up
  to that LSN (a session-consistency token).

- Q: What is the monotonic-reads problem?
  A: Successive reads bounce between replicas at different lag, so a
  user sees data move BACKWARD in time (value appears, then vanishes).
  Fix: pin a session to one replica, or route by a consistency token.

- Q: What does a session-consistency token carry and enable?
  A: It carries the write's log position (e.g. LSN). Reads present it so
  the system only serves from a replica caught up to that point —
  giving read-your-writes without forcing everything to the primary.

### Sharding / partitioning basics
- Q: What is sharding (horizontal partitioning)?
  A: Split the ROWS of one logical table across many DBs (shards), each
  holding a DISJOINT subset. Writes AND storage now scale horizontally —
  each shard is an independent primary for its slice.

- Q: Sharding vs replication — one-line difference?
  A: Replication = full COPIES of all data (scales reads, HA). Sharding
  = disjoint SLICES of the data (scales writes, storage). Real systems
  do both: shard, then replicate each shard.

- Q: What is the partition key (shard key), and why is it "the whole game"?
  A: The column you route rows by: shard = f(partition_key). It decides
  which queries are cheap (filter on the key → one shard) vs expensive
  (any other filter → scatter-gather across all). Choosing the key =
  choosing which queries are cheap.

- Q: Range vs hash vs directory/lookup partitioning?
  A: Range: contiguous key ranges per shard — great for range scans, but
  prone to hotspots (all new/sequential keys land on one shard).
  Hash: shard = hash(key) % N — spreads evenly, kills range scans, and
  % N makes resharding move almost everything. Directory/lookup: a
  lookup table maps key → shard — flexible rebalancing, but the
  directory is an extra hop and a single point of failure.

- Q: How should you choose the partition key?
  A: High cardinality (many distinct values), evenly distributed, and
  ALIGNED to your dominant access pattern so the hottest queries filter
  on it and hit one shard.

### Single-shard vs scatter-gather
- Q: What's the cost difference between a partition-key query and a
  non-key query?
  A: A query filtering on the partition key hits exactly ONE shard
  (cheap — you know the route). A query on any other column implies no
  shard, so it must SCATTER-GATHER (fan out to ALL shards and merge) —
  expensive, and it caps your fan-out as N grows.

- Q: In the demo (4 shards, 6000 rows), how many shards does a query by
  user_id touch vs a query by country?
  A: By user_id (the partition key): 1 shard. By country (non-key):
  all 4 shards (scatter-gather). The country="US" query returns 4000
  rows (2/3 of 6000).

- Q: Why does scatter-gather get worse as you add shards?
  A: Every non-key query touches ALL N shards, so its cost grows with N
  and it's bounded by the slowest shard (tail latency) plus a merge
  step. Adding shards helps single-key queries but makes fan-out queries
  relatively worse.

### Hot shards & resharding
- Q: What is a hot shard and what causes it?
  A: One shard that gets a disproportionate share of data or traffic.
  Causes: LOW-cardinality key (e.g. country when 90% of users are in one
  country) or a MONOTONICALLY increasing key (auto-increment id / recent
  timestamp) so all new writes hit the last shard.

- Q: In the bad-key demo (partition_key=country, 4 shards), what happens?
  A: Only 2 distinct country values, so at most 2 of 4 shards hold data;
  the rest are dead/empty and one shard holds >= half the data — a hot
  shard plus wasted capacity.

- Q: What does the good-key demo assert about load spread?
  A: Sharding by user_id (high-cardinality, hashed) spreads rows
  near-evenly: max-min spread is within 10% of the ideal per-shard
  count. Even distribution is the goal.

- Q: Why is the partition key nearly irreversible?
  A: Changing it re-computes f() for every row and RESHUFFLES the entire
  dataset across shards — a massive, risky data migration. So you
  commit to it up front; getting it wrong is very costly.

- Q: How does consistent hashing (Day 8) help with resharding?
  A: With plain hash % N, adding a shard changes N and remaps almost
  every key. Consistent hashing places shards on a ring so adding/
  removing a shard moves only ~1/N of the keys — resharding disturbs a
  small fraction of the data.

### Cross-shard queries, joins, transactions
- Q: What does sharding kill, and why?
  A: Cross-shard JOINs and cross-shard TRANSACTIONS. Rows for a join may
  live on different machines, and a single transaction can't atomically
  span independent shards without a distributed protocol.

- Q: How do you handle a query that must join across shards?
  A: Options: join in the APPLICATION layer (fetch from each, merge),
  denormalize so the needed data is co-located on one shard, or run a
  scatter-gather and combine. All trade simplicity/consistency for the
  distribution.

- Q: Why avoid two-phase commit (2PC) for multi-shard writes?
  A: 2PC is a blocking, synchronous protocol: it holds locks across all
  participants and stalls (or deadlocks) if the coordinator or any node
  fails — it's slow and hurts availability at scale. Prefer SAGAS
  (Phase 4): a sequence of local transactions with compensating actions,
  trading atomicity for availability.

### Federation / functional partitioning
- Q: What is federation (functional partitioning)?
  A: Split by TABLE/domain rather than by row: users DB, orders DB,
  inventory DB on separate machines. Simple, aligns with service
  boundaries, relieves a shared DB. Often the FIRST DB scaling move
  because it's low-risk.

- Q: What's the downside of federation?
  A: A query that JOINS across two functions now crosses a network
  boundary — you join in the app or denormalize. It also doesn't help
  when a SINGLE table outgrows one box (that needs sharding).

- Q: Federation vs sharding — one-line distinction?
  A: Federation splits DIFFERENT tables onto different machines (by
  feature). Sharding splits the SAME table's rows across machines (by
  partition key).

### Denormalization
- Q: What is denormalization and what problem does it solve?
  A: Duplicate/embed data so a read hits ONE place, avoiding an
  expensive cross-partition join. In the demo, embedding user_name on
  the order row collapses 2 lookups (order then user) into 1 read.

- Q: What does denormalization cost you?
  A: Writes must update EVERY embedded copy (write fan-out), and you own
  the consistency of the duplicates. Cost moves from reads to writes and
  from the DB to your application logic. E.g. renaming a user must
  rewrite the name on every order that embedded it.

- Q: How does denormalization relate to NoSQL data modeling?
  A: NoSQL models "the query first" — you store data shaped like the
  read you'll serve (embedded/duplicated), because it lacks cheap joins.
  Denormalization is the norm there, not the exception.

### SQL vs NoSQL fit
- Q: When do you reach for SQL vs NoSQL?
  A: SQL: strong consistency, ACID transactions, ad-hoc joins/queries,
  relational integrity, moderate scale. NoSQL: massive
  write/data scale, known access patterns, flexible schema, horizontal
  partitioning + eventual consistency baked in. Choose by access pattern
  and consistency needs, not hype.

- Q: What does NoSQL typically trade away to get horizontal scale?
  A: Multi-row/multi-partition transactions and rich joins, and often
  strong consistency (offering eventual/tunable consistency). You model
  around single-partition access and denormalize instead of joining.

### The interview gotcha
- Q: What single question are interviewers really testing on sharding?
  A: "What's your shard key, and which queries does it make cheap vs a
  scatter-gather?" Pick a key mismatched to the dominant query and every
  important read becomes a fan-out; pick a low-cardinality/monotonic one
  and you get a hot shard.

- Q: What must you VOLUNTEER when you propose sharding?
  A: That sharding kills cross-shard JOINs and transactions — which is
  exactly what pushes you toward denormalization and sagas/2PC for
  multi-shard writes. State the shard key AND these consequences before
  you're asked.

## Multi-Region & Cell-Based Architecture — `day_09b_multi_region_and_cell_architecture.py`
_Multi-region buys you low latency to distant users, DR, and data residency; cells shrink a failure's blast radius from "all users" to 1/N (shuffle sharding pushes it lower still)._

### Why multi-region
- Q: What are the three reasons to go multi-region?
  A: (1) Latency — serve users near them instead of eating cross-region
  RTT on every request; (2) disaster recovery / availability — survive a
  full regional outage instead of a total outage; (3) data residency —
  laws (e.g. GDPR) that require certain data to physically stay in-region.

- Q: What is a "region" and why are cross-region round-trips slow?
  A: A region is a geographic cluster of datacenters (us-east, eu-west,
  ...). Cross-region RTT is bounded by the speed of light in fiber
  (~200,000 km/s, non-straight path), so it's a physics floor you can't
  engineer away.

- Q: Give the rule-of-thumb RTT numbers for US-West, EU-West, AP-SE from
  US-East, and the per-km rule.
  A: US-East<->US-West ~60-70 ms; US-East<->EU-West ~80-90 ms;
  US-East<->AP-Southeast ~200-250 ms. Rule of thumb: ~1 ms RTT per 100 km
  of fiber.

- Q: What is the key consequence of the speed-of-light floor for design?
  A: You CANNOT make a synchronous cross-region write feel local. So the
  topology you pick is really a latency/consistency/cost bet, not a free
  choice.

- Q: What does data residency / GDPR force, regardless of latency?
  A: A home-region model: you route by the user's LEGAL region (where the
  data must live), not the nearest region.

### Active-passive vs active-active
- Q: What are the three multi-region topologies (A/B/C)?
  A: A — single region; B — active-passive (DR / warm standby);
  C — active-active. They trade off along latency, consistency, and cost.

- Q: Describe single-region: pros and cons.
  A: One region serves everyone. Pros: simple, strongly consistent, cheap.
  Cons: far users eat cross-region RTT every request, and a regional
  outage = total outage — no DR story.

- Q: Describe active-passive (warm standby).
  A: A primary region serves ALL traffic; a secondary region async-
  replicates the data and sits idle until failover. Simplest correct DR
  posture; keeps writes single-writer (no conflicts). Cost: a whole
  region's capacity idle for the rare failover.

- Q: Describe active-active.
  A: Every region serves reads AND writes locally. Best latency, survives
  a full region loss with no failover. Price: two regions can accept
  CONFLICTING writes to the same key concurrently, so you must pick a
  conflict-resolution strategy.

- Q: Where does active-active sit on CAP under a cross-region partition?
  A: It's an AP system — you keep serving (availability) during the
  partition and reconcile conflicts afterward, giving up strong
  consistency.

### RTO/RPO & failover
- Q: Define RTO and RPO.
  A: RTO (Recovery Time Objective) = how long it takes to fail over
  (minutes to ~1 hr). RPO (Recovery Point Objective) = how much data you
  may lose = the replication lag at the moment of failure.

- Q: For active-passive, what determines RPO and how do you compute it?
  A: RPO = writes not yet replicated = write_rate * replication_lag
  (async). Async replication => RPO > 0 (e.g. a few seconds of writes).

- Q: Worked number: 2000 writes/s with 5 s async replication lag — what
  is the RPO?
  A: 2000 * 5 = 10,000 writes potentially lost on failover.

- Q: How do you drive RPO to 0, and what does it cost?
  A: Synchronous cross-region replication gives RPO=0, but then EVERY
  write pays the cross-region RTT.

### Global data & consistency
- Q: What is the read-local / write-global pattern?
  A: Each key/user is OWNED by one "home" region. Writes route to the home
  region (write-global — a foreign write pays one cross-region hop); reads
  are served locally (read-local). No conflicts by construction.

- Q: Name the three conflict-resolution strategies for active-active.
  A: (1) single-writer-per-key / home-region; (2) last-write-wins (LWW);
  (3) CRDTs.

- Q: How does single-writer-per-key avoid conflicts, and who uses it?
  A: Each key is owned by exactly one region, so concurrent conflicting
  writes can't happen. Uber pins a trip to the rider's home region.

- Q: What is LWW and its fatal flaw?
  A: Last-write-wins keeps the write with the highest timestamp. Simple,
  but it SILENTLY DROPS the loser's update — data loss under concurrency.
  (Ties broken deterministically, e.g. by max value.)

- Q: What are CRDTs and their trade-off?
  A: Conflict-free replicated data types (counters, sets, ...) whose merge
  is commutative/associative/idempotent, so concurrent writes MERGE
  deterministically with no lost updates. Cost: more design work.

### Routing
- Q: How does Geo-DNS route users, and its weaknesses?
  A: DNS resolves the same hostname to different regional IPs by the
  resolver's location. Weaknesses: coarse, cached by TTL, slow to react
  to an outage.

- Q: How does anycast route users, and its key advantage?
  A: The SAME IP is announced from many regions; BGP routes each client to
  the nearest one. Advantage: reroutes automatically when a region
  withdraws its route — the backbone of modern global load balancing.

### Cell-based architecture
- Q: What problem does cell-based architecture solve WITHIN one region?
  A: A shared fleet's fatal property: a bad deploy, a poison-pill request,
  or a corrupted cache entry can take down EVERY user at once. Cells
  contain that failure.

- Q: What is a "cell"?
  A: A complete, independent copy of the stack — its own load balancer,
  service instances, and DB partition. A cell handles a request end-to-
  end; cells do NOT talk to each other.

- Q: How are users assigned to cells, and what is the one shared piece?
  A: Users are partitioned by hashing user_id -> cell (hash mod N). The
  cell ROUTER is the ONE shared, deliberately-tiny, super-reliable
  component (a thin mapping layer). Everything else is per-cell.

- Q: What is the blast radius of a single-cell failure, and why?
  A: 1/N of users, because there is NO cross-cell fallback — a user is
  served iff THEIR cell is healthy. N=10 -> at most 10% affected; the
  other 90% never notice.

- Q: Two operational bonuses cells give you beyond blast-radius?
  A: (1) Natural canary — deploy to one cell first, watch it, then roll
  the rest ("cell-by-cell" / wave deploys); (2) scaling by ADDING cells
  (fixed, tested units of capacity) instead of growing one blob until it
  tips over.

- Q: What is cell migration?
  A: Rebalancing or draining a bad cell by moving a user: update the
  router mapping and copy their data to the target cell. It's resharding,
  but the unit is a whole cell.

- Q: Who uses the cell pattern?
  A: AWS (internal "cellular" pattern), Uber, Slack, Roblox, Amazon.

### Shuffle sharding
- Q: What's the setup for shuffle sharding vs full cells?
  A: Instead of full cells, you have a POOL of M worker nodes and give
  each tenant a small subset of k of them (their "shard"). A noisy tenant
  or crash-inducing poison request takes down its k nodes.

- Q: Simple (fixed) sharding: what fraction of tenants does a noisy tenant
  fully sink, with the M=8, k=2 number?
  A: Nodes grouped into M/k fixed shards; a tenant lives in one shard. A
  noisy tenant kills its whole shard -> 1/(M/k) of tenants fully down.
  M=8, k=2 -> M/k=4 shards -> 1/4 = 25%.

- Q: Shuffle sharding: how is a shard chosen and what's P(fully down)?
  A: Each tenant gets a RANDOM k-subset of the M nodes — one of C(M,k)
  combinations. A victim is FULLY down only if it drew the SAME k-subset
  as the noisy tenant, so P(fully down) = 1 / C(M,k).

- Q: Worked number: M=8, k=2 shuffle sharding — the fraction?
  A: C(8,2) = 28, so ~1/28 ≈ 3.6% fully down (AWS's canonical example).
  Turns "25% share your fate" into "~4%" for the same 8 nodes.

- Q: What happens to victims that share SOME but not all of the noisy
  tenant's nodes?
  A: They keep at least one healthy node, so they survive DEGRADED. With
  retries against the surviving node you get near-total isolation.

- Q: Why C(M,k) instead of M/k — the combinatorial intuition?
  A: Fixed shards partition M into only M/k disjoint groups. Random
  k-subsets draw from the far larger C(M,k) overlapping combinations, so
  two tenants rarely share ALL k nodes — full overlap becomes rare
  instead of guaranteed-within-a-group.

### Tradeoffs & gotchas
- Q: What are the general costs of going multi-region / active-active?
  A: Cost (idle standby capacity or duplicated fleets), complexity
  (routing, replication, failover), and data-consistency risk (conflicts,
  replication lag).

- Q: What global dependencies do "independent" cells still share, and the
  discipline around them?
  A: The router, DNS, and sometimes a control plane. The discipline: keep
  that shared surface tiny and boring (super-reliable), since it's the one
  thing whose failure is still global.

- Q: What does the file's simulation deliberately simplify?
  A: Cross-region RTT, replication lag, DNS/BGP, and clocks are modeled as
  constants or ignored — it proves ROUTING and ISOLATION logic, not
  network physics. "Fully down vs degraded" is a clean all-nodes-down
  test; production adds partial-capacity and retry nuance.

- Q: Why does the code use md5-based `_stable_hash` instead of Python's
  built-in `hash()`?
  A: Python's built-in `hash()` is salted per process, so it wouldn't give
  the same user_id -> cell mapping across runs. `_stable_hash` (md5 ->
  int) is deterministic across processes/runs.
