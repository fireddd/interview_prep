# Recall — Phase 5: System Design Case Studies

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track system_design/phase5_case_studies`.

## Day 18 — Design a URL Shortener (TinyURL / bit.ly)
- Q: The whole question hinges on one hard part — what is it, and what's your primary answer?
  A: UNIQUE short-key generation at scale. Primary answer: a global monotonic
     counter encoded to base62 — unique BY CONSTRUCTION, so no collision check
     and no read on the hot write path.
- Q: Why is hash+collision-check the weaker generator, and what does it cost you?
  A: Two different URLs can hash to the same key, so every write must read the
     store to check, then re-salt and retry on collision — an extra read plus a
     race, worsening as the table fills (birthday bound).
- Q: The counter is shared state — how do you keep it from becoming a per-write bottleneck?
  A: Lease ID RANGES (blocks, e.g. 1000 ids) to each app server. Disjoint ranges
     mean disjoint keys, so servers mint locally with near-zero coordination and
     the counter is hit once per block, not per write.
- Q: Reads outnumber writes ~100:1 — what property of keys makes the read path cheap, and how?
  A: Keys are immutable, so cache-aside gives a ~99%+ hit rate; the KV store only
     sees cold/evicted keys and is shielded from the redirect flood.

## Day 19 — Design a Distributed Rate Limiter
- Q: What makes this "distributed" and why can't each server keep its own counter?
  A: A key's requests hit any of N servers, so per-key state must live in ONE
     shared, sharded store (Redis) that all servers read; local counters silently
     allow N× the limit.
- Q: What is the classic race bug, and the mechanism that prevents it?
  A: Two servers both read "99" and both admit, exceeding the limit.
     Check-and-increment must be ONE atomic step (INCR / a Lua script).
- Q: Fixed window is cheapest — what does it get wrong, and what's the production sweet spot?
  A: Fixed window allows a 2× boundary burst (100 at 0:59 + 100 at 1:00).
     Sliding-window COUNTER fixes it: estimate = curr + prev·(1−elapsed), O(1)
     memory, bounds the burst to a small error and recovers smoothly.
- Q: If the limiter store goes down, what's the decision and the usual default?
  A: Fail-OPEN (admit) vs fail-CLOSED (reject). User-facing APIs usually fail-open
     so a limiter outage doesn't become a full outage; fail-closed where
     over-admission is dangerous (costly downstream).

## Day 20 — Design a News Feed / Timeline (Twitter / Facebook / Instagram)
- Q: State the fan-out tradeoff and which side you default to for a feed.
  A: Push (fan-out on write) = cheap reads, expensive writes; pull (fan-out on
     read) = cheap writes, expensive reads. Feeds are ~100:1 read-heavy, so
     default to PUSH.
- Q: What breaks pure push, and what is the senior fix?
  A: The CELEBRITY: one post = O(#followers) writes (a 100M-write storm). Fix is
     HYBRID — push for the 99.9% normal authors, PULL for the handful of celebs,
     and merge at read time.
- Q: Why does hybrid keep read cost small despite pulling celeb posts live?
  A: A user follows only a few celebrities, so read cost is O(k + #celebs_you_
     follow) — the precomputed list merged with a tiny live pull.
- Q: Push and pull differ in cost but not correctness — why does proving that matter in the interview?
  A: They produce identical feeds; showing that (the demo asserts it) lets the
     interviewer trust your cost argument for choosing push/hybrid.

## Day 21 — Design a Chat System (WhatsApp / Messenger / Slack)
- Q: What is the ordering unit, and how do all members agree on message order?
  A: The CONVERSATION, not the whole system. A single writer assigns a monotonic
     per-conversation seq; clients render by seq. Global ordering is unnecessary
     and unaffordable.
- Q: What delivery guarantee do you use, and what makes redelivery safe?
  A: At-least-once: persist then push, queue for offline users, re-push on
     reconnect. Clients DEDUP by msg_id so a double-push collapses to one.
- Q: How are read receipts modeled, and what transition is illegal?
  A: A monotonic state machine SENT → DELIVERED → READ, advanced by device acks.
     A backward transition (READ → DELIVERED) is a bug and is rejected.
- Q: Persistent connections make gateways stateful — what shared state lets a sender reach a recipient?
  A: A connection REGISTRY (user → gateway_id) so senders route across WebSocket
     gateways, plus a per-user offline inbox and the conv log partitioned by
     conv_id, clustered by seq.

## Day 22 — Design a Ride-Hailing Service (Uber / Lyft / Ola)
- Q: What is the core hard problem, and why does a SQL radius filter fail?
  A: Geospatial "nearest available drivers" search. `WHERE dist < r` over millions
     of moving drivers is a full scan per query — dead at ~750k location
     writes/sec.
- Q: How does a geohash make nearby search cheap, and what's the border gotcha?
  A: Interleave lat/lng bits, base-32 encode → shared PREFIX means proximity;
     bucket drivers by cell and scan a 3×3 block (tens, not millions). Gotcha: a
     driver just over a cell edge is close but in a different cell, so you MUST
     search the 8 neighbor cells too.
- Q: What is the no-double-booking invariant and how is it enforced?
  A: A driver is matched to at most one rider. Two riders can see one driver;
     the first to atomically CLAIM (check-and-flip to on_trip) wins, the loser
     re-queries. In production it's a conditional write / lock on the driver row.
- Q: Why is the location index in-memory rather than SQL rows, and how is it sharded?
  A: Drivers ping every few seconds (writes dominate), so updates must be O(1)
     bucket moves in memory (Redis GEO / geohash map). Geo-shard by city so no
     query ever crosses regions.

## Day 23 — Design a Notification System (push / email / SMS)
- Q: Where is the real design value here, and what does per-channel isolation buy you?
  A: The CONTROL PLANE around delivery, not the send. One queue/worker pool per
     channel ISOLATES failures — a down SMS provider must not stall push/email.
- Q: How do you make at-least-once queues effectively-once?
  A: A caller-supplied idempotency key (e.g. "order_shipped:{id}"): atomically
     check-and-set before sending; a repeat request is a no-op.
- Q: Which failures do you retry and how, and which must you NOT retry?
  A: Retry only TRANSIENT failures (429/5xx/timeout) with exponential backoff +
     jitter, capped attempts, then dead-letter. Never retry PERMANENT failures
     (bad address) — classify the error first.
- Q: Beyond delivery, what two gates run before dispatch, and why?
  A: Per-user PREFERENCES/opt-outs (drop disabled channels) and RATE LIMITS
     (per-user anti-spam + per-provider quota). Everything is audited for
     debugging and compliance.

## Day 24 — Design Typeahead / Search Autocomplete
- Q: What is the core trick that makes a suggest O(prefix length + k) instead of a scan?
  A: A TRIE where each node caches the top-k completions of its subtree. A suggest
     walks to the prefix node and returns its cached list — it never enumerates
     or sorts all matching terms at query time.
- Q: Why is the naive "find all matches, sort by frequency" hopeless here?
  A: It's O(#matches log #matches) per keystroke, and at ~900k suggest calls/sec
     that's impossible. Caching top-k moves that cost OFFLINE to build time.
- Q: What is the key freshness-vs-cost lever?
  A: Don't rebuild the top-k caches per query. Aggregate popularity OFFLINE
     (hourly/daily) and merge — new/trending terms appear with bounded staleness
     for a large compute saving.
- Q: How is the trie sharded so a query touches one place, and what handles hot prefixes?
  A: PREFIX SHARDING by leading characters (a query routes to exactly one shard,
     no cross-shard scatter); hot prefixes ("a", "the") get extra replicas.

## Day 25 — Design a Distributed Job Scheduler / Web Crawler
- Q: What shared core do a scheduler and a crawler have?
  A: Hand out work units with AT-LEAST-ONCE semantics, DEDUP so repeats are
     idempotent, and BACKPRESSURE so the system paces itself. The scheduler just
     swaps link-BFS discovery for time/priority triggers.
- Q: How does the visibility-timeout lease give at-least-once without losing work?
  A: lease() hands out a unit and hides it for a timeout; ack() deletes it. If the
     worker crashes (no ack), the lease expires and the unit reappears for another
     worker — never lost, possibly retried.
- Q: What makes a cyclic web crawl terminate and fetch each page once?
  A: DEDUP: a URL is enqueued only if not in the `seen` set (a Bloom filter
     fronting a KV store at scale). Rediscovery and retries become idempotent, so
     cycles resolve without duplicate fetches.
- Q: What are politeness and backpressure, and what do they protect?
  A: Politeness = a per-domain rate limit (crawl-delay/robots.txt) so you don't
     hammer one site. Backpressure = a bounded frontier + capped in-flight
     concurrency so a link explosion rejects/queues rather than blowing up memory.

## Day 25b — Design a Multi-Tenant B2B SaaS Platform
- Q: What is the headline design axis of this round, and the cardinal sin?
  A: ISOLATION between customer orgs — data, performance, and security. The
     cardinal sin is a CROSS-TENANT DATA LEAK: a security incident and trust
     failure, not a bug.
- Q: Where must tenant scoping be enforced, and why not in app code?
  A: At the DATA LAYER (row-level security / a query wrapper injecting tenant_id),
     so a missing WHERE clause in app code can't leak. Never trust the ORM/app to
     remember the tenant filter.
- Q: Name the three isolation models and the senior recommendation.
  A: SILO (per-tenant DB — strongest isolation, priciest), POOL (shared + tenant_id
     — cheapest, scales, isolation = query discipline), BRIDGE (hybrid). Senior
     answer: BRIDGE — pool the long tail, silo whales/regulated tenants.
- Q: What are the "noisy neighbor" and "whale" problems, and their fixes?
  A: Noisy neighbor: one tenant's burst degrades others → per-tenant quotas /
     token buckets (bulkheads). Whale: a tenant too big for a shared shard →
     detect and migrate to a dedicated silo; the pool→silo migration is the crux.
