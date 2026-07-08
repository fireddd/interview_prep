# Pop Quiz — System Design, Phase 5 (Case Studies)

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> design decisions an interviewer actually probes (requirements + scale, the
> core data model, the signature technique, the main bottleneck, the key
> tradeoff) — not every edge case. If you can answer all of a case study's
> questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech url_shortener`

<!-- FORMAT: `## Case study — file` then numbered questions. All answers live under
     the `# ANSWERS` banner at the bottom, same `## Case study` + number. -->

## URL Shortener — `day_18_url_shortener.py`
1. What are the functional + non-functional requirements, and what's the read:write ratio that shapes the design?
2. Do the capacity math: at 100M new URLs/day, what's the write rate, and how big must the key space be (base62, how many chars)?
3. What's the data model, and why is it a perfect fit for a KV store?
4. Name the three key-generation strategies and the one-line tradeoff of each.
5. Why does counter + base62 beat hash + collision-check for a greenfield shortener?
6. The global counter looks like a bottleneck — how do you keep it off the hot write path?
7. What's the Snowflake ID layout, and when would you reach for it over a counter?
8. Reads are ~100x writes — how do you serve the redirect flood, and what hit rate do you get?

## Distributed Rate Limiter — `day_19_distributed_rate_limiter.py`
1. What's the functional requirement and the ONE thing that makes it "distributed" (vs a 15-minute single-box problem)?
2. Where must the per-key state live, and what's the classic race bug if check-and-increment isn't atomic?
3. What's the fixed-window algorithm, and what's its signature flaw (with the number)?
4. Sliding-window LOG vs sliding-window COUNTER — accuracy vs cost?
5. State the sliding-window-counter estimate formula and why it's the production sweet spot.
6. How does a token bucket differ, and what does it store per key?
7. If the limiter's shared store is down, what's the decision, and which way do most user-facing APIs go?
8. Do the capacity math: 1M keys × 10 req/s — how many checks/sec and how much memory for counters?

## News Feed / Timeline — `day_20_news_feed_timeline.py`
1. What are the requirements, and what read:write ratio + workload skew drive the whole design?
2. Fan-out on write (push) vs fan-out on read (pull) — the read/write cost of each?
3. What's the celebrity problem, and which pure strategy does it break?
4. Describe the HYBRID answer and its read/write cost.
5. Do the capacity math: 300M DAU, what's the feed-read rate, and what does a 100M-follower celebrity post cost under pure push?
6. Both strategies must produce the same feed — why does proving that matter in the interview?
7. What's the data model for the push path, and roughly how big is the feed cache?
8. Name two tail/edge cases the hybrid still has to reconcile.

## Chat System — `day_21_chat_system.py`
1. What are the functional requirements, and what are the non-functional guarantees (delivery, ordering, scale)?
2. What's the ordering unit, how is order assigned, and why isn't global ordering needed?
3. What delivery guarantee do you use, how do you handle offline users, and how is redelivery made safe?
4. Describe the receipt state machine and its invariant.
5. Why are the gateways stateful, and what shared structure lets a sender route to a recipient?
6. Do the capacity math: 1B users / 50M concurrent connections — how many gateways, and where does message state live?
7. How is presence handled, and what consistency does it need?
8. What's the write-amplification tail in this system, and what does it resemble?

## Ride Hailing — `day_22_ride_hailing.py`
1. What are the requirements, and what's the correctness invariant a matching system must never violate?
2. Do the capacity math: 3M drivers pinging every 4s — what's the write rate, and what does it rule out?
3. Why is `SELECT ... WHERE dist < r` dead on arrival, and what's the geospatial fix?
4. How does a geohash give you spatial locality, and what sets the cell size?
5. What's the border/edge-case gotcha, and how do you handle it (with the number of cells searched)?
6. How does matching stay atomic so a driver isn't double-booked?
7. How do you shard the location index, and why does that bound query work?
8. How is surge computed?
9. Name two alternatives to geohash for the spatial index.

## Notification System — `day_23_notification_system.py`
1. What's the real value of this system (it's not "send an email") and the core requirements?
2. How do you make at-least-once delivery EFFECTIVELY-once?
3. What's the retry policy — what do you retry, how, and what do you NOT retry?
4. How are per-channel failures isolated so a down SMS provider doesn't stall push/email?
5. Where do preferences and rate limits fit in the dispatch pipeline?
6. Why must backoff include jitter in production?
7. Do the capacity math: 100M users × ~10 notifications/day across up to 3 channels — what are the rates?
8. Why is auditing every attempt part of the design, not an afterthought?

## Typeahead / Autocomplete — `day_24_typeahead_autocomplete.py`
1. What's the functional requirement, and what latency/read-heaviness does it demand?
2. Why is the naive "find all matches, sort by frequency" hopeless — and at what call rate?
3. What's the core data structure and the trick that makes a lookup O(prefix length + k)?
4. How is the trie sharded, and what does that guarantee about a query's fan-out?
5. What's the freshness-vs-cost tradeoff, and how do you resolve it?
6. Do the capacity math: 5B searches/day — why multiply by ~15, and what's the resulting call rate?
7. When a term surges in popularity, how does the cached top-k stay correct?
8. Name two extensions an interviewer might push on.

## Job Scheduler & Crawler — `day_25_job_scheduler_crawler.py`
1. What's the shared hard core of a scheduler and a crawler, and what three guarantees must it give?
2. How do you get at-least-once execution that survives a worker crash?
3. What's the dedup mechanism, and what data structure serves it at scale (with the sizing)?
4. What is politeness, and how is it enforced?
5. What's backpressure here, and why bound the frontier?
6. How does the crawler handle cycles without re-fetching pages?
7. Do the capacity math: 10B pages/month over ~1000 workers — what's the per-worker rate?
8. How does the scheduler variant differ from the crawler, and what stays the same?

## Multi-Tenant SaaS — `day_25b_multi_tenant_saas.py`
1. What design axis does this test that generic "design Twitter" prep misses, and what's the cardinal sin?
2. Name the three isolation models and the one-line tradeoff of each.
3. Which model is the senior answer, and why?
4. Where must tenant scoping be enforced, and where must `tenant_id` come from?
5. What's the noisy-neighbor problem, and what's the mechanism that contains it?
6. What's "the whale," what does it map to in other case studies, and what do you do about it?
7. What compliance concerns close out this round?
8. How does shuffle sharding relate, and what does it buy you?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## URL Shortener
1. Functional: `shorten(long_url) -> short key`, `GET /{key} -> 301/302 redirect`, optional custom alias / expiry / click analytics. Non-functional: READ-HEAVY (redirects vastly outnumber creates, ~100:1 to 1000:1), low redirect latency (<~10 ms p99, it's in the click path), high read availability, keys effectively permanent (never reuse a live key), short tweetable keys. The read:write skew is the design driver.
2. 100M/day ÷ 86400 ≈ **1160 writes/sec** avg; reads at 100:1 ≈ 116k/s avg, ~580k/s peak. Key space: base62^7 = 62^7 ≈ **3.5e12** keys ≈ 96 years at 100M/day, so **7 chars** is plenty (many start at 6 = 5.7e10 ≈ 570 days, then grow).
3. A single `urls` table keyed by `key` (PK): `key | long_url | created_at | expires`. Point lookups by key ONLY — no scans, no joins — so it's a perfect KV-store fit (DynamoDB/Cassandra or a hash-sharded SQL table), trivially shardable by key. Analytics go to a separate append-only stream so the redirect stays one fast read.
4. (a) **Hash + collision check**: `base62(md5(url))[:7]` — idempotent (same url→same key) but non-unique, so you MUST read-then-retry on collision (extra read + race per write, worsens as the table fills / birthday bound). (b) **Counter + base62**: a global monotonic int base62-encoded — unique BY CONSTRUCTION, no check; keys are sequential/guessable. (c) **Snowflake ID**: `timestamp|machine|sequence`, generated locally with no coordination, time-sortable, slightly longer keys.
5. Counter + base62 is unique by construction — **zero collision checks, zero reads on the write path**. Hash+check pays an extra store read AND a race on every write, and the collision probability rises as the table fills. So for greenfield, counter wins the hot path.
6. Don't hit the shared counter per write — **lease ID RANGES (blocks, e.g. 1000 ids)** to each app server. Each server mints keys locally from its block until it drains, then leases another. Disjoint ranges ⇒ disjoint keys with near-zero coordination.
7. 64-bit ID = **timestamp(41b) | machine_id(10b) | sequence(12b)**. Uniqueness comes from machine_id separating nodes and sequence separating same-ms ids on one node — no central counter. Reach for it when you can't run a global counter (fully coordination-free) and want time-sortable ids; cost is slightly longer keys.
8. Keys are immutable, so **cache-aside** (Redis) gives a redirect a cache hit ~always; the KV store only sees cold/evicted keys. The demo does 100,000 redirects over 1000 hot keys with only 1000 DB reads — a **>98% (≈99%+) hit rate**, shielding the DB from the flood.

## Distributed Rate Limiter
1. Functional: `allow(key) -> bool` admitting/rejecting per user/IP/API-token, configurable limit+window, Retry-After / X-RateLimit-Remaining signals. The DISTRIBUTED part is the point: a key's requests land on ANY of N app servers, so all N must agree on "has this key exceeded the limit?" — local per-server counters silently allow N× the limit.
2. Per-key state must live in ONE shared, sharded store (Redis) as the single source of truth. The classic bug: if check-then-increment isn't ONE atomic step (Lua script / INCR), two servers both read "99" and both admit → over the limit. Atomicity is mandatory.
3. **Fixed window**: one counter per (key, floor(now/window)), TTL=window. Cheap (1 INCR) but allows a **2× boundary burst** — 100 reqs at 0:59 + 100 at 1:00 = 200 in ~1s while never exceeding the per-minute counter.
4. Sliding-window **LOG** keeps a timestamp per request and counts those within the last window — EXACT, no boundary burst, but O(requests) memory/CPU per key. Sliding-window **COUNTER** keeps just the current + previous fixed-window counts — O(1) memory, small bounded error, no 2× burst.
5. `estimate = curr + prev × (1 − elapsed_fraction)` where elapsed_fraction is how far into the current window you are. One extra counter, O(1) memory, bounds the burst to a small error and recovers smoothly — what Cloudflare/Kong-style limiters ship.
6. **Token bucket**: tokens refill at a steady `rate`/sec up to `capacity`; each request spends one. Allows a controlled burst up to bucket size, then steady rate. Stores only `{tokens, last_refill_ts}` per key, refilled lazily on read.
7. Decide **FAIL-OPEN** (admit on store outage) vs **FAIL-CLOSED** (reject). Most user-facing APIs fail-open so a limiter outage doesn't become a full outage; fail-closed where over-admission is dangerous (costly downstream).
8. 1M keys × ~10 req/s ≈ **10M limiter checks/sec** globally ⇒ shard by key across a Redis cluster. Counters win at scale: 1M keys × ~16 B ≈ **16 MB** (a window log would be KBs/key).

## News Feed / Timeline
1. Functional: `post`, `follow/unfollow`, `get_feed(user, k)` = k newest posts from followees. Non-functional: **READ-HEAVY** (feed reads dominate posts ~100:1), fast feed load (<~200 ms), eventual consistency OK, must survive **power-law follower skew** (celebrities). Read-heaviness ⇒ precompute; skew ⇒ can't pure-push.
2. **Push (fan-out on write)**: on post, copy the post id into every follower's precomputed feed — read O(k) (slice your list), write O(#followers). **Pull (fan-out on read)**: store once, gather+merge followees' posts at read — write O(1), read O(#followees) paid on every load.
3. The **celebrity problem**: a user with 100M followers posts once ⇒ 100M feed writes (a write storm). It breaks **pure PUSH** — that fan-out tail is unaffordable.
4. **HYBRID**: push for the 99.9% of normal authors (cheap reads for followers), skip fan-out for celebrities and PULL their posts at read time, then MERGE by time. Read cost = O(k + #celebs you follow) — small; write cost avoids the storm (demo: celebrity post = 0 fan-out writes vs 500).
5. 300M DAU × ~10 opens/day = 3B feed reads/day ≈ **35k rps avg, ~175k peak** ⇒ reads must be cheap (precompute). A celebrity with 100M followers = ONE post = **100M feed writes** under pure push — the tail that forces the hybrid.
6. Push and pull differ ONLY in cost, not correctness — they must yield the SAME feed contents. Proving that (the demo asserts identical feeds) is what makes the interviewer trust your cost/tradeoff argument rather than suspecting the optimization changes behavior.
7. `posts: post_id | author_id | content | created_at`; `follows: follower_id | followee_id` (adjacency); push feed: `user_id -> [post_id, ...]` precomputed list in Redis. Cache: ~800 post-ids/user × 300M users × 8 B ≈ **1.9 TB**, shardable by user id.
8. (a) unfollow/delete must reconcile precomputed lists (clean them or filter at read); (b) don't fan out to inactive users — lazy backfill on login. (Also: feeds are eventually consistent, so a few seconds of lag is fine.)

## Chat System
1. Functional: `send(sender, conv, text)` with a per-conversation seq, deliver to online recipients + queue for offline (flush on reconnect), ack states SENT→DELIVERED→READ, presence (online/last-seen), 1:1 and GROUP. Non-functional: low latency (<~100 ms), reliable (no loss, at-least-once + client dedup), ordered within a conversation, billions of connections via persistent WebSocket gateways.
2. The ordering unit is the **CONVERSATION**, not the whole system. A single writer for the conversation assigns a **monotonic per-conversation seq**; clients render by seq so all members agree on order despite network reordering. Global cross-conversation ordering is unnecessary and unaffordable.
3. **At-least-once**: server persists then pushes; offline recipients get the message queued in a per-user inbox and flushed in order on reconnect; unacked messages are re-pushed. Redelivery is safe because clients **DEDUP by msg_id** (demo: a double-push collapses to one).
4. `SENT (server persisted) → DELIVERED (device received) → READ (recipient opened)`, advanced by device acks and propagated back to the sender. Invariant: **monotonic — it only moves forward**; a backward transition (READ→DELIVERED) is a bug and is rejected.
5. Persistent WebSocket connections mean each gateway holds live sockets, so gateways are **stateful**. A shared **connection registry** (`user_id -> gateway_id`, e.g. in Redis) lets a sender look up which gateway holds a recipient and route the push there.
6. 1B users, ~50M concurrent; each gateway holds ~100k–1M sockets ⇒ **~50–500 gateways**. 100B msgs/day ≈ 1.15M/s avg (~5× peak). Messages live in a per-conversation append-only log (Cassandra/HBase) **partitioned by conv_id, clustered by seq**; connection routing + offline inboxes in shared stores.
7. **Heartbeats** update an online flag + last_seen. Presence is **best-effort / eventually consistent** — slightly stale is fine (no strong guarantee needed).
8. **Group fan-out**: one send ⇒ up to N deliveries (a 1000-member group = 1000 deliveries). It's the write-amplification tail — the same shape as the news-feed **celebrity problem**; large groups need async fan-out.

## Ride Hailing
1. Functional: drivers publish location every few seconds, riders request a ride at a pickup, system finds nearby AVAILABLE drivers and matches nearest/best-ETA, tracks trip + fare (with surge). Invariant that must never break: a driver is matched to **AT MOST ONE rider** (no double-booking).
2. 3M drivers × 1 ping / 4s ≈ **750k location writes/sec**. That rules out a SQL row update per ping — the location index must be a fast **in-memory** structure (Redis GEO / sharded geohash map).
3. A radius filter over millions of moving rows is a **full scan per query** — dead at 750k writes/s. Fix: a **geospatial index** (geohash) that buckets drivers by cell so a nearby query scans only a small block of cells (tens of drivers, not millions).
4. **Geohash** interleaves the bits of (lng, lat) and base-32 encodes them, so a shared **PREFIX means spatial proximity** ("dr5ru"/"dr5rv" are neighbors). The **prefix length (precision)** sets cell size — precision 6 ≈ 1.2 km cells.
5. A driver just across a **cell border** is physically close but has a different geohash. So you must search the rider's cell **+ its 8 neighbors** — a **3×3 block (9 cells)** — not just the rider's own cell (demo proves the neighbor driver is found).
6. Matching walks candidates nearest-first and does an **atomic CLAIM** (check-and-flip available→on_trip); the first to claim wins, a concurrent match sees the driver gone and re-queries. In production that's a conditional write / lock on the driver row.
7. **Geo-shard by city/region** — a rider only matches drivers in their area, so no query ever crosses regions. Combined with the 3×3 geohash block, each match query scans only O(tens of drivers), bounded work regardless of global fleet size.
8. `surge = f(open_requests / available_drivers)` in a cell: **1.0 when supply ≥ demand**, rises as demand outstrips supply, capped (e.g. 3.0); no drivers ⇒ max surge.
9. **Quadtrees** (adaptive cell size — subdivide dense areas) and **Google S2 cells** (Hilbert space-filling-curve hierarchy); Uber's **H3** hexagonal hierarchical index is the production example.

## Notification System
1. The value is the **CONTROL PLANE around delivery**, not the send itself: multi-channel dispatch (push/email/SMS/in-app), dedup (never send twice), retries with backoff on transient failures, per-user preferences/opt-outs, and rate limits (anti-spam + provider quota). Reliable at-least-once + dedup ⇒ effectively-once, async, with failure isolation and auditability.
2. Callers pass an **idempotency key** (e.g. `order_shipped:{order_id}`); before sending you atomically **check-and-set** the key — if present, skip. That makes retried/duplicate requests effectively-once despite at-least-once queues (same idea as a payment idempotency key).
3. Retry only **TRANSIENT** failures (429 / 5xx / timeout) with **exponential backoff + jitter**, capped attempts, then **dead-letter**. Do NOT retry PERMANENT failures (invalid address) — classify the error first (demo: permanent = 1 attempt, no wasteful retries).
4. One **queue + worker pool PER channel** — a down SMS provider drains/stalls only the SMS pool, while push and email keep flowing. Failure isolation via per-channel bulkheads.
5. Both go BEFORE dispatch: **preferences filter** channels by the user's opt-in map (a disabled channel is silently dropped + audited); a **per-user rate limit** (anti-spam) and **per-provider rate limit** (quota) throttle sends — reusing the Day 19 limiter.
6. Without jitter, many notifications that fail at the same instant retry at the same instant, creating **synchronized retry storms** (thundering herd) that re-overload the recovering provider. Randomizing the delay spreads retries out.
7. 100M users × ~10 notifications/day = **1B/day ≈ 11.5k/sec avg, ~5× peak**. Fan-out to up to 3 channels ⇒ up to **~35k provider calls/sec**; dedup store ~1B keys/day with a TTL.
8. Every attempt is logged (sent / deduped / rate_limited / dead_letter) for **compliance and debugging** — you must be able to answer "did the user get it, and if not, why not?" (SOC2/GDPR, support). It's a first-class requirement, not an add-on.

## Typeahead / Autocomplete
1. `suggest(prefix, k) -> the k most popular completions`, ranked by frequency, plus a query stream to update popularity. Demands **VERY low latency (<~10 ms, ideally <5)** since it fires on every keystroke, and it's extremely **READ-HEAVY** (~thousands of reads per update).
2. On each keystroke you'd find all terms matching the prefix and sort by frequency — **O(#matches log #matches) per call**. At ~**900k suggest calls/sec** that's hopeless; it also can't be a DB `LIKE 'pre%'` scan.
3. A **TRIE where each node caches the top-k completions of its subtree** by frequency. A suggest walks to the prefix node (O(prefix length)) and returns its cached list — **O(prefix length + k)**, independent of how many terms match. Caching top-k moves the sort cost to offline build time.
4. **Prefix sharding**: partition the trie by leading characters (a–f on shard 1, g–m on shard 2, …) and route a query by its prefix, so a query hits **exactly ONE shard — no cross-shard scatter**. Hot prefixes ("a", "the") get extra replicas.
5. Rebuilding the top-k caches on every query is prohibitively expensive. Resolve it by aggregating popularity **OFFLINE (hourly/daily) and rebuilding/merging** the trie — new/trending terms appear with **bounded staleness** for a large compute saving (the `merge_top_k` primitive). Minutes/hours of staleness is acceptable.
6. 5B searches/day ≈ 58k/s, but each query is typed one keystroke at a time and every keystroke fires a suggest — multiply by ~**15 keystrokes/query** ⇒ ~**900k suggest calls/sec**. That's why the read path must be an in-memory precomputed-top-k structure.
7. On insert (the offline build/merge), you refresh each prefix node's cached top-k along the term's path — remove any stale entry for the term, re-offer with the new score, re-sort best-first, and truncate to k. So a surging term climbs the cache (demo: "card" jumps to the top of "car").
8. Any two of: **typo tolerance** (edit-distance / fuzzy trie), **personalized / recency-weighted ranking**, and **sampling the write stream** to cut update cost.

## Job Scheduler & Crawler
1. Both hand out **units of work** to a worker pool and must guarantee: (1) every unit runs (**AT-LEAST-ONCE**), (2) no unit is done twice needlessly (**DEDUP** / idempotent processing ⇒ effectively-once), (3) the system paces itself (**politeness / backpressure**). Learn the core once; the crawler frontier is the concrete model.
2. **Visibility-timeout lease (SQS-style)**: `lease()` hands a unit to a worker and hides it for a timeout; `ack()` deletes it on success. If the worker crashes (no ack), the lease **expires and the unit becomes visible again** for another worker — never lost, possibly retried (demo: crashed lease re-delivered after timeout).
3. A URL/unit is enqueued only if not in the **`seen` set**, making rediscovery and at-least-once retries idempotent. At scale that's a **Bloom filter fronting a KV store** — e.g. 10B URLs × ~10 bits ≈ **12 GB** for the Bloom filter (tunable false-positive rate), backed by the KV store for certainty.
4. **Politeness** = a per-domain rate limit (respect robots.txt crawl-delay): at most one request per domain per `min_interval`, so you don't hammer one site while other domains keep flowing. A not-ready domain's URL is deferred/re-enqueued.
5. **Backpressure** = bounding the frontier (`max_frontier`) and lease concurrency so a link explosion (or job burst) **rejects/queues new work rather than blowing up memory** — the system paces itself instead of running away.
6. Via **dedup, not the fetch**: a rediscovered URL is already in `seen`, so it's rejected on enqueue. The demo crawls a cyclic graph to completion visiting each page exactly once. The same idea stops a job DAG re-running completed nodes.
7. 10B pages/month ≈ **3900 pages/sec**; over ~1000 workers that's ~**4 pages/sec/worker**. The frontier holds billions of URLs (partitioned queue) + the big dedup set.
8. The scheduler swaps BFS link-discovery for **time/priority triggers** (run job on a schedule/priority). The **lease + dedup + backpressure core is identical** — that's why they're one lesson.

## Multi-Tenant SaaS
1. **Multi-tenancy / isolation** — many customer orgs share one system, and the whole round is data + performance + security separation between tenants. The cardinal sin is a **CROSS-TENANT DATA LEAK**: a security incident and a company-ending trust failure, not a mere bug.
2. **SILO** (per-tenant DB/schema): strongest isolation, most expensive/ops-heavy, hard at 10k tenants. **POOL** (shared tables + `tenant_id` column, queries filter): cheapest and most scalable, but isolation is only as good as your query discipline (one missing WHERE = a leak). **BRIDGE** (hybrid): silo the whales/regulated tenants, pool the long tail.
3. **BRIDGE** — pool the long tail for cost/scale, silo the whales and compliance-bound tenants for isolation + noisy-neighbor containment. It's the best of both, which is why it's the near-universal senior answer.
4. Enforce tenant scoping at the **DATA LAYER** (row-level security / a query wrapper that injects `tenant_id`), NEVER trusting app code to remember the WHERE clause — the demo makes cross-tenant reads structurally impossible. `tenant_id` must come from the **authenticated token**, injected server-side, never from a user-supplied field a caller could forge.
5. **Noisy neighbor**: one tenant's burst degrades everyone. Contain it with **per-tenant quotas / rate limits + bulkheads** — each tenant gets its own token bucket, so a loud tenant throttles ONLY itself (demo: "loud" throttled after 3, "quiet" still served).
6. **The whale** = a tenant too big for a shared shard (a 200k-employee enterprise) — the **hot-partition / celebrity analog**. Detect oversized tenants and **migrate them to dedicated (silo) placement**; the pool↔silo migration is the operational crux (the bridge model in action).
7. **Data residency**, per-tenant **encryption keys**, and **audit logs** — SOC2 / GDPR / HIPAA. Table stakes for payroll/HR/enterprise tenants.
8. **Shuffle sharding** (from Day 9b cells) assigns each tenant a random subset of cells/capacity, so one abusive/failing tenant overlaps only a few others — it **bounds blast radius** so one tenant's problem can't take down the whole platform.
