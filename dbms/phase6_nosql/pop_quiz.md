# Pop Quiz — Databases, Phase 6: NoSQL

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech redis`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## NoSQL Taxonomy & BASE vs ACID — `day_23_nosql_taxonomy.py`
1. What does "NoSQL" actually mean, and what is it (not) one of?
2. Name the seven NoSQL families and each one's killer use-case.
3. Compare key-value, document, wide-column, and graph on data model + primary access.
4. ACID vs BASE — spell out both acronyms and the trade.
5. When does NoSQL BEAT relational — and when should you NOT reach for it?
6. Why is "we might scale someday" not a reason to pick NoSQL?
7. What is polyglot persistence, and why is it usually the honest senior answer?
8. In the decision tree, what OUTRANKS a tempting access pattern, and why?

## Redis — `day_24_redis.py`
1. What is Redis, in one sentence, and why is it "not just a cache"?
2. Match each structure to its killer use-case: STRING, HASH, LIST, SET, ZSET, STREAM.
3. Which structure is THE leaderboard, and why?
4. How does Redis expire keys, and what happens when memory is full?
5. Name the main eviction policies.
6. Describe cache-aside and the three gotchas an interviewer probes.
7. What is pub/sub's delivery guarantee, and when do you use a STREAM instead?
8. RDB vs AOF persistence — the trade, and what do you run in production?

## Aerospike & Cassandra — `day_25_aerospike_cassandra.py`
1. How do both systems place a key, and what do the partition key vs clustering key decide?
2. What is tunable consistency via quorums, and what does `R + W > N` guarantee?
3. Give a concrete N=3 quorum example that's strong AND survives one node down.
4. LSM-tree vs B-tree write path — why do LSM stores "eat writes"?
5. Walk the LSM read path, and what does it cost you (and how is it mitigated)?
6. How are deletes handled in an LSM store, and why can delete-heavy workloads hurt?
7. What is Aerospike's hybrid memory model — the one sentence to say out loud?
8. How are write conflicts resolved, and what does read-repair do?

## DynamoDB — `day_26_dynamodb.py`
1. What's the mental flip DynamoDB forces on you?
2. Partition key vs sort key — what does each decide, and what does the SK unlock?
3. What is an item collection, and what is single-table design?
4. Why is Query cheap and Scan the anti-pattern?
5. GSI vs LSI — the difference, and the "when in doubt" rule?
6. What is a sparse GSI, and why is it useful?
7. What causes a hot partition, and what's the fix (does adaptive capacity excuse it)?
8. Provisioned vs on-demand capacity, and eventual vs strong reads — the trades?

## MongoDB — `day_27_mongodb.py`
1. What's a document and a collection, and how does Mongo handle joins?
2. EMBED vs REFERENCE — the rule of thumb for choosing?
3. When do you EMBED, and what are its two costs?
4. When do you REFERENCE, and what does reading the whole thing then require?
5. What happens without an index, and what's the ESR rule for compound indexes?
6. Walk the aggregation pipeline stages and their SQL analogues.
7. How does sharding route a query WITH vs WITHOUT the shard key?
8. What makes a bad shard key, and what's the usual fix?

## Time-Series Databases — `day_28_timeseries.py`
1. What are the four parts of a time-series point?
2. Tags vs fields — which is indexed, and what's the golden rule for what goes where?
3. What is a series, what is cardinality, and why does it "make or break" the DB?
4. What is a cardinality bomb, and what's the #1 way people cause it?
5. Why does relational struggle with metrics — name the three properties TSDBs exploit.
6. What is a retention policy, and why is dropping old data cheap here vs in SQL?
7. What is downsampling / a rollup, and what problem does it solve?
8. Why is a time-range query fast in a TSDB?

## Elasticsearch — `day_29_elasticsearch.py`
1. What is an inverted index, and why does it make search fast?
2. What is an analyzer, and what's the #1 "why doesn't my search work" bug?
3. What are the two intuitions behind relevance (TF and IDF)?
4. What does BM25 add on top of raw TF-IDF — name its two knobs?
5. How is a document's total score for a multi-term query computed?
6. What are aggregations, and what do they power?
7. Why is Elasticsearch a search LAYER, not a source of truth?
8. When ES and your primary DB disagree, who wins and what do you do?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## NoSQL Taxonomy & BASE vs ACID
1. "NoSQL" means "Not Only SQL," not "no SQL." It is NOT one thing — it's a half-dozen storage FAMILIES that each drop some relational guarantee to buy scale, latency, or a better fit for a specific access pattern.
2. KEY-VALUE (sessions, carts, cache), DOCUMENT (profiles, catalogs, CMS), WIDE-COLUMN (event logs, IoT, messaging — huge write volume), TIME-SERIES (metrics, sensors, observability), SEARCH (full-text, log analytics — as a layer), IN-MEMORY (caches, rate limiters, leaderboards), GRAPH (social graphs, fraud rings, recommendations).
3. KEY-VALUE: opaque value by key, O(1) get/put, no query over the value. DOCUMENT: JSON docs in collections, query WITHIN one doc, no cross-doc joins. WIDE-COLUMN: partition-keyed rows of sparse wide columns, query baked INTO the table (partition-key access + range scan within a partition). GRAPH: nodes + edges with index-free adjacency, multi-hop traversal in O(edges) instead of recursive joins.
4. ACID = Atomicity, Consistency, Isolation, Durability — every reader sees a single correct up-to-date truth, paid for with coordination that caps write throughput and hurts across a WAN. BASE = Basically Available, Soft state, Eventually consistent — stays up and fast under partition/scale; replicas may briefly disagree and converge later. You trade "always correct now" for "always available, correct soon."
5. NoSQL wins when the access pattern is known/narrow (get-by-key, append, one query shape) and must scale horizontally to huge volume / very low latency, OR data is naturally hierarchical/graph, OR you need microsecond reads / millions of writes/sec. Do NOT reach for it when you need ad-hoc queries and JOINs, multi-row/multi-table transactions with strong invariants (money), or your data is modest — a single Postgres box gives you ACID, SQL, and joins for free.
6. Because a single Postgres box handles a LOT and gives you ACID/joins/ad-hoc SQL today; giving those up for a scale you don't yet have is paying a real cost now for a hypothetical benefit later. Reach for NoSQL when a SPECIFIC need forces it.
7. Polyglot persistence = use different stores for different workloads: Postgres for the system of record, Redis for the cache, Elasticsearch for search, a time-series DB for metrics. It's the honest senior answer because no single store is best at everything — you match each workload to the engine built for it.
8. Hard invariants (multi-row transactions) and ad-hoc joins OUTRANK the access pattern — you never trade correctness for scale unless the domain allows it. A write-heavy huge-scale bank ledger LOOKS like wide-column, but the transactional invariant forces relational (or NewSQL).

## Redis
1. Redis is a data-structure server that lives in RAM. It's not just a cache because it exposes strings, hashes, lists, sets, sorted sets, and streams as first-class server-side types with O(1)/O(log n) ops, plus TTLs, eviction, pub/sub, and persistence.
2. STRING/counter → cache values, counters, rate limits, flags. HASH → an object's fields. LIST → queues, recent-activity. SET → unique membership, tags, dedup, intersections. ZSET → leaderboards, priority queues, rate windows. STREAM → append-only event log with consumer groups.
3. ZSET (sorted set): members are kept ordered by score with O(log n) score updates, so `ZREVRANGE` gives you a live top-N ranking directly.
4. Per-key TTL, expired LAZILY on access (plus a background sampler). When memory is full an EVICTION POLICY decides what to drop.
5. noeviction (reject writes / fail closed), allkeys-lru (evict least-recently-used), allkeys-lfu (evict least-frequently-used), volatile-ttl / volatile-lru (only among keys that have a TTL).
6. Cache-aside: on read, check cache; on MISS load from the source of truth and populate (with a TTL); return. The three gotchas: STALENESS (fix with TTL / write-through / invalidation), the THUNDERING HERD on a hot miss (fix with a single-flight lock), and cache PENETRATION on keys that don't exist (cache the negative result).
7. Pub/sub is FIRE-AND-FORGET, at-most-once: PUBLISH fans out only to CURRENT subscribers with no persistence, so an offline subscriber misses the message. When you need durability or replay, use a STREAM (XADD + consumer groups).
8. RDB = periodic snapshot (fork + dump the whole dataset): compact and fast restart, but you LOSE everything since the last snapshot on a crash. AOF = append-only log of every write command, replayed on restart: far more durable (fsync every second or every write) but a bigger file and slower restart. In production you run BOTH — AOF for durability, RDB for fast restarts/backups.

## Aerospike & Cassandra
1. `hash(partition_key)` → a token → an owning node (consistent hashing); rows sharing a partition key are co-located and stored SORTED by the clustering key. The partition key decides WHERE the row lives; the clustering key decides ORDER within the partition (enabling sequential range scans).
2. Replication factor N is copies per key; each read/write specifies how many replicas must ack (ONE, QUORUM = floor(N/2)+1, ALL). If `R + W > N`, the read set and write set OVERLAP by at least one replica, so a quorum read is guaranteed to see the latest quorum write — strong consistency while still tolerating some failures.
3. N=3, W=QUORUM(2), R=QUORUM(2): 2 + 2 = 4 > 3 → strong, and it survives 1 node down (you can still reach 2 replicas). Contrast: W=ONE + R=ONE = 2, not > 3 → fast but eventually consistent (may read stale).
4. B-TREE updates a page IN PLACE → random disk I/O, read-modify-write (great for reads, caps write throughput). LSM appends the write to a commit log + an in-memory sorted MEMTABLE — O(1)-ish, sequential, no seek; a full memtable is FLUSHED to an immutable sorted SSTable (sequential write). Cheap sequential writes = huge write throughput.
5. A read checks the memtable, then SSTables newest→oldest, returning the first hit (a Bloom filter skips SSTables that can't hold the key). Cost: READ AMPLIFICATION — a read may touch several SSTables. Mitigated by COMPACTION, which merges SSTables (keeping the newest cell per key) and drops tombstones, cutting read amplification.
6. A delete is a WRITE of a TOMBSTONE (a marker), not an in-place removal; the old value is hidden until compaction reclaims it. Delete-heavy workloads pile up tombstones that reads must scan past and compaction must process — extra read and write amplification.
7. Aerospike keeps the PRIMARY INDEX (key → record location) entirely IN RAM (~64 bytes/record) while the DATA lives on SSD/NVMe. Result: exactly ONE SSD read per get → single-digit-millisecond, predictable latency at massive scale, without holding all data in RAM. The line: "index in RAM, data on flash, one hop to the record."
8. Conflicts resolve LAST-WRITE-WINS by timestamp. Read-repair is a quorum read that also backfills any stale/behind replicas with the newest cell, keeping the replicas convergent after the fact.

## DynamoDB
1. Design the DATA MODEL AROUND THE ACCESS PATTERNS — write down your queries first, then choose keys/GSIs so each pattern is a single-partition Query. (The opposite of the relational "model the entities, join at read time" instinct.)
2. PARTITION KEY: `hash(PK)` picks the physical partition — determines WHERE the item lives and how load spreads; get by PK is O(1). SORT KEY: within a partition items are stored SORTED by SK, which unlocks RANGE QUERIES ("SK between A and B," "begins_with ORDER#", "latest N") — a Query that hits ONE partition over a contiguous SK range.
3. An item collection = all items sharing the same partition key (different SKs). Single-table design puts MANY entity types in ONE table with generic key names (PK, SK), pre-joined into the same item collection so ONE Query returns everything a screen needs (e.g. a user's profile AND all their orders).
4. Query hits ONE partition and scans a contiguous SK range — cheap and fast. Scan reads the WHOLE table across every partition — O(table) — so it's the fallback of last resort; you design keys so you never need it in prod.
5. LSI = SAME partition key, DIFFERENT sort key (local re-sort within a partition; strong reads possible; must be created at table-creation). GSI = a brand-new PK + SK over the same items (a reshaped copy for a completely different access pattern; its OWN capacity; eventually consistent; add anytime). When in doubt, it's a GSI.
6. A sparse GSI only indexes items that HAVE the GSI's key attribute — items missing it are simply absent from the index. Useful as a cheap filtered view (e.g. index only "flagged/urgent" rows so a query over them is tiny).
7. A hot partition comes from a low-cardinality or monotonic partition key (a celebrity user, a date key) taking a disproportionate share of traffic — it gets throttled while others idle. Fix: a high-cardinality PK, or a WRITE-SHARDING suffix (`PK = "DATE#...#" + shard`) with reads fanning out across shards. Adaptive capacity smooths/isolates a hot key but does NOT excuse a bad key.
8. PROVISIONED = you set RCU/WCU (cheaper at steady/predictable load; can autoscale but throttles on spikes). ON-DEMAND = pay per request, instant scale for spiky/unknown load, pricier per unit. READS: eventual (default, half-cost, may miss a very recent write) vs strong (reads the leader replica, sees latest, 2x cost, not available on GSIs).

## MongoDB
1. A document is a JSON/BSON object (nested fields, arrays, no fixed schema); a collection is a bag of documents (a schemaless "table"). There are no relational joins by design — there IS `$lookup`, but it's the slow escape hatch, not the design goal, so you shape documents to match your reads.
2. EMBED what you READ TOGETHER and that is BOUNDED; REFERENCE what is SHARED, UNBOUNDED, or independently mutated. Model for the query, not for normal-form purity.
3. Embed (nest related data inside the parent) when the child is owned by the parent, read together, bounded in size, and doesn't change independently ("contains" / one-to-few). Costs: it DUPLICATES data, and a document has a 16MB cap — updating embedded copies is work (write amplification).
4. Reference (store an ID pointing to another collection) when the relationship is many-to-many, high-cardinality (one-to-millions), or the child is a first-class entity edited on its own. Reading the whole thing then requires a SECOND query / `$lookup` (an application join).
5. Without an index a query is a COLLECTION SCAN (read every doc); a B-tree index turns it into a lookup. Compound indexes follow ESR — Equality fields, then Sort fields, then Range fields — and are prefix-usable (an index on {a,b} also serves queries on {a}). Same trade as SQL: faster reads, slower writes, more space.
6. `$match` → filter (WHERE), put it FIRST to shrink the stream; `$group` → group by a key + accumulate $sum/$avg/$max (GROUP BY); `$sort` → order (ORDER BY); `$project` → reshape/select fields (SELECT); plus `$limit`/`$skip`, `$lookup` (join), `$unwind` (explode arrays).
7. A query that INCLUDES the shard key is TARGETED to one shard (fast). A query WITHOUT it is a SCATTER-GATHER across all shards (slow) — so include the shard key or pay for the broadcast.
8. A low-cardinality or monotonic key (a timestamp/ObjectId) creates a hot shard — all recent writes concentrate on one shard. The fix is a high-cardinality, evenly-accessed key, often via HASHED sharding — the same partition-key discipline as DynamoDB.

## Time-Series Databases
1. A point is: measurement (the metric name, e.g. "cpu"), tag-set (indexed key=value identity), field-set (the measured values), and a timestamp.
2. TAGS are indexed (you filter and GROUP BY them); FIELDS are not indexed (you aggregate them — mean/max/sum). Golden rule: put IDENTIFYING, LOW-cardinality data in TAGS (host, region, status) and MEASURED values in FIELDS; never put something unbounded in a tag.
3. A SERIES = one unique (measurement + full tag-set) combination — `cpu{host=web1}` and `cpu{host=web2}` are two series. CARDINALITY is the count of distinct series. It makes or breaks the DB because the tag inverted index and its RAM footprint grow with cardinality.
4. A cardinality bomb is putting UNBOUNDED data (a request id, user id, raw latency value) in a TAG — every distinct value spawns a brand-new series, exploding the index and killing the DB. The #1 cause is tagging on a high-cardinality identifier like request_id instead of keeping it as a field.
5. Metrics are HIGH-INGEST + HIGH-CARDINALITY (a B-tree index on (metric, tags, ts) suffers massive write amplification/bloat), TIME-ORDERED / APPEND-ONLY / rarely updated (TSDBs exploit this with columnar, timestamp-partitioned, heavily-compressed storage — delta-of-delta timestamps, XOR/Gorilla floats, ~1–2 bytes/point), and have a LIFECYCLE (hot for hours, useless at full resolution after weeks) — so retention and downsampling are first-class instead of hand-rolled cron.
6. A retention policy keeps raw data for a period then drops it. It's cheap here because dropping a whole time PARTITION is O(1) (unlink a chunk), versus a relational `DELETE ... WHERE ts < X` that scans and bloats. Typical: raw 7d, 1-min rollups 30d, 1-hour rollups 2y.
7. Downsampling continuously aggregates raw points into coarser buckets (1-second raw → per-minute mean/max/min/count). It lets you keep cheap, low-resolution long-term history (show "CPU over the last year") while dropping the expensive raw points early.
8. Storage is sorted by time (and time-partitioned into chunks), so a range query is a contiguous slice — the same locality trick that makes append + time-scan the fast path, no scattered index lookups.

## Elasticsearch
1. An inverted index maps term → a POSTINGS list (the docs containing it, plus term frequency), flipping the forward doc→terms index. Search is fast because a query LOOKS UP terms and scores the candidate postings instead of scanning every document.
2. An analyzer normalizes text before indexing AND before querying — lowercase, tokenize on non-letters, drop stop words, optionally stem ("foxes" → "fox"). The #1 bug is using a DIFFERENT (or mismatched) analyzer at index time vs query time, so the terms don't line up and the query silently fails to match.
3. TF (term frequency): a doc mentioning "fox" 5 times is more about foxes than one mentioning it once — but with DIMINISHING returns. IDF (inverse document frequency): a term in FEW docs ("aardvark") is more discriminating than a common one ("data"), so rare terms score higher.
4. BM25 adds TF SATURATION via k1 (~1.2) — extra repetitions give diminishing returns rather than scaling linearly — and LENGTH NORMALIZATION via b (~0.75) so long documents don't win just by being long. Those two knobs are k1 and b.
5. A document's score for a query is the SUM of the BM25 term scores over the query terms it actually matches (non-matching terms contribute nothing).
6. Aggregations compute over the MATCHING set beyond ranking: term buckets ("how many results per category"), metrics (avg price), date histograms. They power facets and analytics dashboards on top of ranked search.
7. It's near-real-time (a ~1s refresh before a write is searchable), eventually consistent, and NOT transactional — a derived, rebuildable read model. So you keep authoritative data in Postgres/Dynamo and INDEX INTO ES (via CDC / a pipeline).
8. The primary DB WINS — you reindex ES from it. Never treat ES as the source of truth for money or accounts; it's a derived search layer you can rebuild.
