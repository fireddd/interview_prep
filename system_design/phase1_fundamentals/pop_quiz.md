# Pop Quiz — System Design, Phase 1 (Fundamentals)

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech hld_framework`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## HLD Framework — `day_01_hld_framework.py`
1. Name the 7 steps of the HLD interview method, in order.
2. What's the single biggest failure mode a system-design round is testing you avoid?
3. Why do requirements come FIRST, and what's the one thing you must say out loud in step 1?
4. Why does estimation come BEFORE architecture?
5. Why do API + data model come BEFORE the diagram?
6. Why is the deep dive LAST and limited to 1–2 things, and what three things must you name for each?
7. What distinguishes non-functional requirements from functional ones — give the functional "verbs" vs the "-ilities".
8. What's the rough time budget for a 45-minute round across the steps?

## Back-of-Envelope Estimation — `day_02_estimation.py`
1. What's the "1 day" anchor number, and how do you get average QPS from a daily request count?
2. What's a peak factor, its typical range, and why do you apply it?
3. Give the powers-of-two ladder: 2^10, 2^20, 2^30, 2^40 in bytes.
4. What are the formulas for storage and bandwidth?
5. Recite the key latency numbers: RAM read, same-DC round trip, SSD read, disk seek, cross-region round trip.
6. What are the two latency facts that decide most designs?
7. How do you size a short-code / id scheme, and what does base62 length 6 give you?
8. What's the per-box sanity check (QPS, RAM, SSD) and how do you turn it into a server count?

## Building Blocks — `day_03_building_blocks.py`
1. Name the ~9 building blocks in the catalog.
2. For each block, what one thing must you be able to state besides "what it is"?
3. Cache: when do you reach for it, and its one tradeoff?
4. Message queue: when do you reach for it, and its one tradeoff?
5. SQL vs NoSQL — when each, and the tradeoff?
6. What is a CDN's one tradeoff, and what data is it poorly suited to?
7. What is a coordination service for, and what must you NEVER use it for?
8. Which blocks are "derived stores," and what obligation does that impose?
9. Map these symptoms to a block: read-heavy, bursty-writes, full-text-search, leader-election, large-media, cross-cutting-auth.
10. Why are the LB and API gateway dangerous, and what two rules do you follow?

## Availability, Latency & Throughput — `day_04_availability_latency_throughput.py`
1. Translate the nines to downtime/year: 99%, 99.9%, 99.99%, 99.999%.
2. How does availability compose for SERIAL dependencies, and what's 0.999^3?
3. How does availability compose for REDUNDANT/parallel paths, and what do two 99% replicas give you?
4. Define SLI, SLO, SLA and the rule relating them.
5. What is p99, and why optimize the tail instead of the average?
6. Under fan-out, why does a rare tail become the common case — give the 100-call number.
7. Distinguish throughput from latency.
8. State Little's Law and what it's used to size; work the 10K QPS × 100 ms example.
9. What's the inverse view of Little's Law (throughput ceiling from a pool)?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## HLD Framework
1. (1) Functional requirements — what it DOES; (2) Non-functional requirements — how well (the -ilities); (3) Capacity estimation — how big (QPS, storage, bandwidth); (4) API design — the contract; (5) Data model — entities + access patterns → storage; (6) High-level design — boxes and arrows; (7) Deep dive & bottlenecks — the 1–2 hardest parts.
2. Jumping straight to boxes and arrows ("I'll put a load balancer here…") before pinning down WHAT you're building. It tests whether you can drive an ambiguous problem to a defensible design under time pressure without flailing.
3. An unbounded problem is un-answerable, so you cut scope WITH the interviewer — collaboration they're grading. Say out loud what's OUT of scope (e.g. "in-scope: create + redirect; out-of-scope: analytics, custom domains").
4. Numbers pick the architecture — "100 QPS" and "1M QPS" are different systems. Without read:write ratio and data size you can't justify a cache, CDN, or sharding; you're just guessing.
5. The access patterns (read-heavy? point lookups? range scans?) decide the storage, and the storage shapes the boxes. Drawing first and back-filling storage paints you into a corner.
6. Breadth-first-then-focus is how senior engineers work; going deep on everything runs out the clock with nothing finished. For each deep dive name the bottleneck, the failure mode, AND the mitigation.
7. Functional = the verbs / features the system performs (e.g. "POST a URL, GET a redirect"). Non-functional = how well it must do it: scale, latency, availability, consistency, durability, cost — the "-ilities".
8. ~5 min requirements, ~5 min estimation, ~5 min API + data model, ~10 min high-level design (draw + talk the request path), ~15 min deep dive + bottlenecks, ~5 min wrap (recap tradeoffs).

## Back-of-Envelope Estimation
1. 1 day ≈ 86,400 s ≈ 10^5 s ("100k seconds a day"). Average QPS = daily requests / 86,400 (so daily / ~100,000).
2. Peak QPS = average × a peak factor; traffic is bursty and you size infrastructure for PEAK, not average. Typical 2–10x (a consumer service ~3x is a reasonable midpoint). State your factor out loud.
3. 2^10 = 1 KB (~1 thousand), 2^20 = 1 MB (~1 million), 2^30 = 1 GB (~1 billion), 2^40 = 1 TB (~1 trillion) — data sizes are binary (powers of two), not powers of ten.
4. Storage = rows × bytes/row × retention, then × replication (~3x) for physical disk. Bandwidth (egress) = QPS × bytes/response — that's what sizes your pipe / CDN.
5. RAM read ~100 ns (1 MB from RAM ~250 µs); same-DC round trip ~500 µs (0.5 ms); SSD read (1 MB) ~1 ms; disk seek ~10 ms; cross-region / intercontinental round trip ~150 ms.
6. (a) RAM is ~100–1000x faster than SSD, which is ~10–100x faster than a disk seek — this is WHY caches exist. (b) A cross-region round trip (~150 ms) dwarfs anything local — this is WHY you don't make a synchronous cross-region call on a hot path.
7. Id space = alphabet^length. base62 (a–zA–Z0–9), length 6 → 62^6 ≈ 5.6×10^10 ≈ 56 billion codes — ample for e.g. 6B rows over 5 years.
8. A single box does ~10K–100K simple QPS, holds ~100s of GB RAM, and ~TBs of SSD. Divide the requirement by the box capacity for a rough server count (e.g. peak QPS / 10K QPS-per-box).

## Building Blocks
1. Load balancer, cache, CDN, message queue, database, blob/object store, search index, coordination service, API gateway.
2. WHEN you reach for it (the trigger) AND the ONE tradeoff/cost it forces — naming the cost is what separates a senior answer.
3. When: read-heavy workloads with a skewed hot set (a few keys get most reads), or to shield an expensive query/computation. Tradeoff: a SECOND copy of the truth → staleness + invalidation; cold cache or a stampede can hammer the DB; bounded memory forces an eviction policy.
4. When: smooth out bursts (backpressure), decouple services, run slow work off the request path (email, thumbnails), or fan out events. Tradeoff: async complexity — ordering, at-least-once duplicates (need idempotent consumers), retries, DLQs, added end-to-end latency, and another stateful system to run.
5. SQL when you need strong consistency + rich queries/joins/transactions; NoSQL when you need massive scale + a known point-lookup pattern. SQL is harder to shard/scale writes; NoSQL gives horizontal scale + fast known queries but weaker consistency, no joins, and a schema frozen to one access pattern.
6. Tradeoff: invalidation is slow/costly and eventual (TTL or purge). Poorly suited to highly personalized or rapidly-changing data (it's for static/cacheable content near the user).
7. For a LITTLE critical coordination state at high consistency: distributed locks, leader election, cluster membership, config/service discovery (ZooKeeper/etcd/Consul). NEVER for bulk data, and never per-request locks — consensus is low-throughput and it becomes the bottleneck.
8. Cache, CDN, and search index are derived stores — NOT the source of truth. You must keep them in sync with the DB (dual-write or CDC pipeline), which means eventual consistency and a sync pipeline.
9. read-heavy → cache (+ CDN); bursty-writes → message queue; full-text-search → search index; leader-election → coordination service; large-media → blob store; cross-cutting-auth → API gateway.
10. They're choke points and single points of failure (one front door). Rules: make them HA (pair + health checks), and keep them THIN — an LB wants a stateless app tier (or you're forced into sticky sessions); a gateway that does too much becomes a distributed monolith.

## Availability, Latency & Throughput
1. 99% ≈ 3.65 days/yr (two nines); 99.9% ≈ 8.76 hours/yr (three); 99.99% ≈ 52.6 min/yr (four); 99.999% ≈ 5.26 min/yr (five). Each extra nine is ~10x less downtime (and much more cost).
2. Serial: a request needs ALL components, so availabilities MULTIPLY (go DOWN) — A = A1·A2·…·An. Three 99.9% services in series → 0.999^3 ≈ 99.7%. More hops = less uptime.
3. Redundant: any ONE survivor keeps you up, so UNavailabilities multiply (availability goes UP) — A = 1 − ∏(1−Ai). Two 99% replicas in parallel → 1 − 0.01^2 = 99.99% (four nines). Redundancy adds nines.
4. SLI = Indicator: the measured number (e.g. "99.95% of reads < 200 ms"). SLO = Objective: your internal target for the SLI. SLA = Agreement: the customer contract + penalty if the SLO is missed. Rule: SLA < SLO (promise less than you target, for headroom).
5. p99 = the value 99% of requests come in UNDER (1 in 100 is slower). The average hides the tail; users and downstream fan-out feel the tail, so you optimize p99/p99.9, not the mean.
6. If one page makes 100 backend calls each 99% likely to be fast, the chance the whole page dodges the tail is 0.99^100 ≈ 37% — so most page loads hit at least one slow call. Tail latency dominates at fan-out scale.
7. Throughput = requests completed per second (capacity); latency = time per request. Different axes — you can be high-throughput and high-latency at once.
8. Little's Law: L = λ·W — average concurrency (in-flight requests) = arrival rate (QPS) × avg time in system (latency). Used to size thread/connection pools. 10K QPS × 100 ms = 1,000 requests in flight; halving latency halves the concurrency needed.
9. λ = L / W: with a concurrency cap (pool size) and a per-request latency, that's your QPS ceiling. A 500-slot pool at 50 ms latency caps out at 500 / 0.050 = 10,000 QPS — cutting latency lifts the ceiling.
