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
9. Redis is single-threaded — what exactly does that mean since 6.0, and what's the one outage it causes?
10. Why does Redis use listpack/quicklist/intset/skiplist encodings instead of B+ or LSM trees?
11. Why a skip list rather than a balanced BST for a sorted set?
12. How does Redis serve geo queries (GEOADD/GEOSEARCH) with no special index?
13. Why is Redis eviction "approximate," and how does LFU differ from LRU?

## Aerospike & Cassandra — `day_25_aerospike_cassandra.py`
1. How do both systems place a key, and what do the partition key vs clustering key decide?
2. What is tunable consistency via quorums, and what does `R + W > N` guarantee?
3. Give a concrete N=3 quorum example that's strong AND survives one node down.
4. LSM-tree vs B-tree write path — why do LSM stores "eat writes"?
5. Walk the LSM read path, and what does it cost you (and how is it mitigated)?
6. How are deletes handled in an LSM store, and why can delete-heavy workloads hurt?
7. What is Aerospike's hybrid memory model — the one sentence to say out loud?
8. How are write conflicts resolved, and what does read-repair do?
9. STCS vs LCS vs TWCS compaction — what is each for?
10. Why can't you query by a non-partition column, and what's the `ALLOW FILTERING` trap?
11. Name the three mechanisms that keep Cassandra replicas convergent.
12. Explain tombstone RESURRECTION — how does a deleted row come back?
13. Why is Cassandra bad as a queue?
14. "R + W > N gives me linearizability" — what's wrong with that?

## DynamoDB — `day_26_dynamodb.py`
1. What's the mental flip DynamoDB forces on you?
2. Partition key vs sort key — what does each decide, and what does the SK unlock?
3. What is an item collection, and what is single-table design?
4. Why is Query cheap and Scan the anti-pattern?
5. GSI vs LSI — the difference, and the "when in doubt" rule?
6. What is a sparse GSI, and why is it useful?
7. What causes a hot partition, and what's the fix (does adaptive capacity excuse it)?
8. Provisioned vs on-demand capacity, and eventual vs strong reads — the trades?
9. You're throttled but the table dashboard shows ~90% idle — what's going on, and what's the fix?
10. Can you do a strongly-consistent read on a GSI, and what else can a throttled GSI do?
11. Give the RCU/WCU arithmetic.

## MongoDB — `day_27_mongodb.py`
1. What's a document and a collection, and how does Mongo handle joins?
2. EMBED vs REFERENCE — the rule of thumb for choosing?
3. When do you EMBED, and what are its two costs?
4. When do you REFERENCE, and what does reading the whole thing then require?
5. What happens without an index, and what's the ESR rule for compound indexes?
6. Walk the aggregation pipeline stages and their SQL analogues.
7. How does sharding route a query WITH vs WITHOUT the shard key?
8. What makes a bad shard key, and what's the usual fix?
9. Precisely: can MongoDB lose an acknowledged write?
10. What is the oplog, why is it capped, and what's the 3am page?
11. Why is a monotonic shard key dangerous — what's a jumbo chunk?

## Graph Databases — `day_27b_graph_databases.py`
1. What is index-free adjacency, and why does one hop cost O(degree) instead of O(log N)?
2. Does "index-free adjacency" mean a graph DB has no indexes? What is the ANCHOR?
3. Why does a graph DB beat a relational multi-hop query as the data grows?
4. Describe the property-graph model, and contrast Cypher vs Gremlin.
5. When should you use a graph DB — and when should you NOT (name the alternative)?
6. Why are graph databases hard to shard? What is a supernode and why does it hurt?
7. Name three things you'd monitor / the 3am pages on a graph DB.

## Time-Series Databases — `day_28_timeseries.py`
1. What are the four parts of a time-series point?
2. Tags vs fields — which is indexed, and what's the golden rule for what goes where?
3. What is a series, what is cardinality, and why does it "make or break" the DB?
4. What is a cardinality bomb, and what's the #1 way people cause it?
5. Why does relational struggle with metrics — name the three properties TSDBs exploit.
6. What is a retention policy, and why is dropping old data cheap here vs in SQL?
7. What is downsampling / a rollup, and what problem does it solve?
8. Why is a time-range query fast in a TSDB?
9. How does a TSDB compress to ~1-2 bytes per point?
10. Why must retention and downsampling be designed UP FRONT?
11. What happens to out-of-order or too-old samples, and why does it matter?

## Elasticsearch — `day_29_elasticsearch.py`
1. What is an inverted index, and why does it make search fast?
2. What is an analyzer, and what's the #1 "why doesn't my search work" bug?
3. What are the two intuitions behind relevance (TF and IDF)?
4. What does BM25 add on top of raw TF-IDF — name its two knobs?
5. How is a document's total score for a multi-term query computed?
6. What are aggregations, and what do they power?
7. Why is Elasticsearch a search LAYER, not a source of truth?
8. When ES and your primary DB disagree, who wins and what do you do?
9. Why does a `term` query on a `text` field usually return nothing?
10. Query context vs filter context — what's the difference and why does it matter?
11. Do search and aggregations use the same structure — why aggregate a `keyword` but not a `text` field?
12. What is mapping / field explosion, and how does it destabilize a cluster?
13. What's the difference between a `text` and a `keyword` field, and why do fields want both?

## Redis Replication, Sentinel & Cluster — `day_24b_redis_replication_sentinel_cluster.py`
1. What is an RDB snapshot, and why can it spike memory to ~2x on a write-heavy box?
2. What are the AOF fsync policies, and what does AOF rewrite do?
3. Can Redis lose an acknowledged write? Why, and what bounds (but doesn't close) the window?
4. What is the replication backlog, and what's the difference between a partial and a full resync (PSYNC)?
5. Walk the Sentinel failover sequence, and why run at least 3 (odd) Sentinels?
6. How is Sentinel's client discovery different from the LVS/VIP approach?
7. How does Redis Cluster route a key, and what are hash tags / CROSSSLOT?
8. MOVED vs ASK — what's the difference, and how does the client react to each?
9. Compare pipelining, MULTI/EXEC, WATCH, and Lua for atomicity.

## Aerospike Internals — `day_25b_aerospike_internals.py`
1. Walk how a key gets to a partition — and what's the order people garble?
2. Is the primary index a B-tree? What are sprigs, and what do they buy?
3. Does Aerospike use an R-tree for geospatial queries?
4. A node dies — who becomes master for its partitions, and is there an election?
5. What is the succession list, and what does Paxos actually settle?
6. How does an SC namespace stay consistent under a split — roster and regime?
7. I deleted a record but it came back after a restart — why, and what's the fix?
8. What are the heartbeat and fabric channels, and why keep them separate?

## Elasticsearch Distributed — `day_29b_elasticsearch_distributed.py`
1. What is a shard, and why can't you change the primary shard count of a live index?
2. Why is Elasticsearch "near-real-time" and not real-time?
3. What does the translog do, and how does a GET differ from a SEARCH before a refresh?
4. Walk the three indexing stages — what happens if a replica fails mid-write vs the primary?
5. What is query-then-fetch, and why is deep from/size pagination expensive?
6. Define green/yellow/red cluster health.
7. Does adding a node to a healthy cluster turn it yellow?
8. Name the node roles and what each does.
9. How do you size shards, and how do you scale write throughput vs read availability?

## Skip List — `day_24c_skip_list.py`
1. What does a skip list add on top of an ordered linked list, and what does it buy?
2. How does search work, and what makes it ~O(log n) instead of O(n)?
3. What decides a node's height, and why is there no rebalancing step?
4. Is the O(log n) bound worst-case or expected — and name a structure with the other guarantee.
5. What can a skip list do that a hash table can't, and why does a Redis ZSET keep both?
6. When would you NOT use a skip list?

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
9. Since 6.0 there are I/O threads (socket read/write) and background threads (RDB fork, AOF fsync, lazy free), but there is still exactly ONE command loop that runs each command to completion serially. So one slow command (`KEYS *`, a big `ZUNIONSTORE`, an unbounded `SMEMBERS`, a long Lua, a synchronous `DEL` of a huge key) freezes the server and spikes p99 for EVERY client. Fixes: `SCAN` (a cursor that yields between chunks), `UNLINK` (frees on a background thread), short Lua; find the culprit in the SLOWLOG.
10. Those tree structures exist to minimize DISK I/O (pack keys per page, turn random writes sequential); Redis never touches disk on the data path, so it optimizes RAM density and CPU cache-line locality instead. Small collections are a LISTPACK (flat contiguous bytes, O(N) scan but cache-resident); lists are a QUICKLIST (linked list of listpacks); all-integer sets an INTSET (sorted array, binary-searched); large sorted sets a SKIP LIST + hashtable. Each upgrades from the compact encoding past a threshold (~128 entries / 64-byte values).
11. Three reasons: (1) no rotations — insert/delete just relink a few pointers, no rebalancing storm; (2) levels are probabilistic, not maintained invariants, so no bookkeeping; (3) a range query finds the start node once then walks bottom-level forward pointers — sequential and cache-friendly — whereas a BST range scan is a scattered in-order traversal. The paired hashtable is what makes ZSCORE O(1).
12. GEOADD stores each member in a ZSET whose SCORE is a 52-bit geohash (2D lat/long interleaved into one integer so nearby points have nearby scores). GEOSEARCH computes the geohash ranges that COVER the query area, runs a ZRANGEBYSCORE on each, then post-filters candidates by exact haversine distance to drop over-covered corners. No special index — it's the ZSET machinery with a clever score.
13. A true LRU needs a doubly-linked list threaded through every key (a pointer pair per key = too much RAM), so Redis instead samples `maxmemory-samples` keys (default 5) and evicts the oldest-accessed of that sample — a bigger sample gets closer to true LRU at more CPU. LFU is similar but each key carries an 8-bit LOGARITHMIC counter that increments probabilistically (saturates slowly) and DECAYS over time, so a key hot last week but cold today loses its protection. Expiry is lazy-on-access PLUS an active cycle sampling 20 TTL'd keys.

## Aerospike & Cassandra
1. `hash(partition_key)` → a token → an owning node (consistent hashing); rows sharing a partition key are co-located and stored SORTED by the clustering key. The partition key decides WHERE the row lives; the clustering key decides ORDER within the partition (enabling sequential range scans).
2. Replication factor N is copies per key; each read/write specifies how many replicas must ack (ONE, QUORUM = floor(N/2)+1, ALL). If `R + W > N`, the read set and write set OVERLAP by at least one replica, so a quorum read is guaranteed to see the latest quorum write — strong consistency while still tolerating some failures.
3. N=3, W=QUORUM(2), R=QUORUM(2): 2 + 2 = 4 > 3 → strong, and it survives 1 node down (you can still reach 2 replicas). Contrast: W=ONE + R=ONE = 2, not > 3 → fast but eventually consistent (may read stale).
4. B-TREE updates a page IN PLACE → random disk I/O, read-modify-write (great for reads, caps write throughput). LSM appends the write to a commit log + an in-memory sorted MEMTABLE — O(1)-ish, sequential, no seek; a full memtable is FLUSHED to an immutable sorted SSTable (sequential write). Cheap sequential writes = huge write throughput.
5. A read checks the memtable, then SSTables newest→oldest, returning the first hit (a Bloom filter skips SSTables that can't hold the key). Cost: READ AMPLIFICATION — a read may touch several SSTables. Mitigated by COMPACTION, which merges SSTables (keeping the newest cell per key) and drops tombstones, cutting read amplification.
6. A delete is a WRITE of a TOMBSTONE (a marker), not an in-place removal; the old value is hidden until compaction reclaims it. Delete-heavy workloads pile up tombstones that reads must scan past and compaction must process — extra read and write amplification.
7. Aerospike keeps the PRIMARY INDEX (key → record location) entirely IN RAM (~64 bytes/record) while the DATA lives on SSD/NVMe. Result: exactly ONE SSD read per get → single-digit-millisecond, predictable latency at massive scale, without holding all data in RAM. The line: "index in RAM, data on flash, one hop to the record."
8. Conflicts resolve LAST-WRITE-WINS by timestamp. Read-repair is a quorum read that also backfills any stale/behind replicas with the newest cell, keeping the replicas convergent after the fact.
9. STCS (SizeTiered) merges SSTables of similar size — write-friendly (low write amp) but high SPACE amp and bad for scattered wide rows; the default for write-heavy whole-partition reads. LCS (Leveled) keeps non-overlapping levels so a read touches few SSTables — read-friendly, low space amp, HIGH write amp (data rewritten as it moves down levels); for read/update-heavy tables. TWCS (TimeWindow) compacts only within a time window so an entire window's SSTables age out and DROP whole with no per-row tombstone churn — the right answer for time-series / TTL data.
10. Placement is by `hash(partition_key)`; without the partition key the coordinator would have to scan every node, so a query MUST supply it. If you need another access path, make another table (one denormalized table per query). `ALLOW FILTERING` lets you filter on a non-indexed column by scanning — it turns a query into a cluster-wide scan and is an anti-pattern / design-review red flag.
11. HINTED HANDOFF (a coordinator stores writes for a briefly-down replica and replays them when it returns), READ REPAIR (a read that sees divergent replicas pushes the newest cell back to the stale ones), and ANTI-ENTROPY REPAIR (`nodetool repair`, a scheduled Merkle-tree comparison). The last is NOT optional — skip it and you get resurrected data.
12. A delete writes a TOMBSTONE kept for `gc_grace_seconds` (default 10 days). If a replica is DOWN longer than gc_grace and you never ran repair, the live replicas purge the tombstone by compaction (its job is done, they think). When the down node rejoins it STILL HOLDS the old value with no tombstone anywhere to shadow it, so the deleted row is resurrected — and read repair happily propagates it back. The rule: run `nodetool repair` on every table WITHIN gc_grace_seconds.
13. A delete is a WRITE of a tombstone, not a removal, so a queue pattern (write rows, delete them, repeat) fills the partition with delete markers. Reads must scan live cells AND the tombstones shadowing them, so a tombstone-heavy read blows `tombstone_failure_threshold` (default 100000) and simply FAILS (warns at 1000 first). "Do not use Cassandra as a queue."
14. It gives STRONG consistency for a SINGLE key under non-concurrent writes (the quorum read overlaps the last quorum write), NOT linearizability and NO transaction isolation. Concurrent writes resolve LAST-WRITE-WINS by timestamp — one silently overwrites the other, and clock skew between coordinators can make an older write win and lose data. The escape hatch is a LIGHTWEIGHT TRANSACTION (Paxos compare-and-set), correct but several times slower.

## DynamoDB
1. Design the DATA MODEL AROUND THE ACCESS PATTERNS — write down your queries first, then choose keys/GSIs so each pattern is a single-partition Query. (The opposite of the relational "model the entities, join at read time" instinct.)
2. PARTITION KEY: `hash(PK)` picks the physical partition — determines WHERE the item lives and how load spreads; get by PK is O(1). SORT KEY: within a partition items are stored SORTED by SK, which unlocks RANGE QUERIES ("SK between A and B," "begins_with ORDER#", "latest N") — a Query that hits ONE partition over a contiguous SK range.
3. An item collection = all items sharing the same partition key (different SKs). Single-table design puts MANY entity types in ONE table with generic key names (PK, SK), pre-joined into the same item collection so ONE Query returns everything a screen needs (e.g. a user's profile AND all their orders).
4. Query hits ONE partition and scans a contiguous SK range — cheap and fast. Scan reads the WHOLE table across every partition — O(table) — so it's the fallback of last resort; you design keys so you never need it in prod.
5. LSI = SAME partition key, DIFFERENT sort key (local re-sort within a partition; strong reads possible; must be created at table-creation). GSI = a brand-new PK + SK over the same items (a reshaped copy for a completely different access pattern; its OWN capacity; eventually consistent; add anytime). When in doubt, it's a GSI.
6. A sparse GSI only indexes items that HAVE the GSI's key attribute — items missing it are simply absent from the index. Useful as a cheap filtered view (e.g. index only "flagged/urgent" rows so a query over them is tiny).
7. A hot partition comes from a low-cardinality or monotonic partition key (a celebrity user, a date key) taking a disproportionate share of traffic — it gets throttled while others idle. Fix: a high-cardinality PK, or a WRITE-SHARDING suffix (`PK = "DATE#...#" + shard`) with reads fanning out across shards. Adaptive capacity smooths/isolates a hot key but does NOT excuse a bad key.
8. PROVISIONED = you set RCU/WCU (cheaper at steady/predictable load; can autoscale but throttles on spikes). ON-DEMAND = pay per request, instant scale for spiky/unknown load, pricier per unit. READS: eventual (default, half-cost, may miss a very recent write) vs strong (reads the leader replica, sees latest, 2x cost, not available on GSIs).
9. Per-partition throughput is capped (~3000 RCU / ~1000 WCU) REGARDLESS of the table dial, so a skewed key (a celebrity user, a monotonic date key, a low-cardinality PK) throttles at its partition's cap while the rest of the table sits idle — the dashboard looks under-utilised and requests still fail. "Provision more" only raises a ceiling you aren't hitting. The fix is the KEY: a high-cardinality or WRITE-SHARDED partition key (reads fan in and merge); adaptive capacity isolates a hot partition but is not instant and doesn't excuse a bad key.
10. Never — a GSI is maintained ASYNCHRONOUSLY and is ALWAYS eventually consistent; there is no strong-read option (query the base table if you need read-your-writes on that path). And the sharp edge: if a GSI is under-provisioned and throttles, the WRITE to the BASE TABLE is eventually throttled too, because Dynamo won't let the base run arbitrarily far ahead of an index it can't update.
11. 1 WCU = one 1KB write/sec (a 3.5KB write costs 4 WCU — rounded up per KB). 1 RCU = one 4KB STRONGLY-consistent read/sec, OR two 4KB EVENTUALLY-consistent reads (eventual is half price). Transactions double both.

## MongoDB
1. A document is a JSON/BSON object (nested fields, arrays, no fixed schema); a collection is a bag of documents (a schemaless "table"). There are no relational joins by design — there IS `$lookup`, but it's the slow escape hatch, not the design goal, so you shape documents to match your reads.
2. EMBED what you READ TOGETHER and that is BOUNDED; REFERENCE what is SHARED, UNBOUNDED, or independently mutated. Model for the query, not for normal-form purity.
3. Embed (nest related data inside the parent) when the child is owned by the parent, read together, bounded in size, and doesn't change independently ("contains" / one-to-few). Costs: it DUPLICATES data, and a document has a 16MB cap — updating embedded copies is work (write amplification).
4. Reference (store an ID pointing to another collection) when the relationship is many-to-many, high-cardinality (one-to-millions), or the child is a first-class entity edited on its own. Reading the whole thing then requires a SECOND query / `$lookup` (an application join).
5. Without an index a query is a COLLECTION SCAN (read every doc); a B-tree index turns it into a lookup. Compound indexes follow ESR — Equality fields, then Sort fields, then Range fields — and are prefix-usable (an index on {a,b} also serves queries on {a}). Same trade as SQL: faster reads, slower writes, more space.
6. `$match` → filter (WHERE), put it FIRST to shrink the stream; `$group` → group by a key + accumulate $sum/$avg/$max (GROUP BY); `$sort` → order (ORDER BY); `$project` → reshape/select fields (SELECT); plus `$limit`/`$skip`, `$lookup` (join), `$unwind` (explode arrays).
7. A query that INCLUDES the shard key is TARGETED to one shard (fast). A query WITHOUT it is a SCATTER-GATHER across all shards (slow) — so include the shard key or pay for the broadcast.
8. A low-cardinality or monotonic key (a timestamp/ObjectId) creates a hot shard — all recent writes concentrate on one shard. The fix is a high-cardinality, evenly-accessed key, often via HASHED sharding — the same partition-key discipline as DynamoDB.
9. It's a knob, not a verdict. With `w:1` (acked once the PRIMARY has it) a failover CAN roll your write back: a new primary elected from the majority never saw it, and the old primary discards the diverged writes on rejoin. With `w:majority` (acked once a majority holds it) + `readConcern:majority` the write survives failover and you never read a write that will later roll back; `j:true` adds on-disk journal durability. WiredTiger's journal fsyncs ~every 100ms.
10. The oplog is a CAPPED collection (fixed-size ring) of IDEMPOTENT operations the primary records and secondaries tail and replay in order — idempotent so replay is safe (an `$inc` is rewritten as an absolute `$set`). Capped so it can't grow unbounded; the trade is a bounded WINDOW. The 3am page is replication lag approaching the oplog window — a secondary offline longer than the window falls off and needs a full initial resync.
11. RANGED sharding on a MONOTONIC key (a timestamp, an ObjectId whose high bits are time) sends every new insert to the TOP chunk — a write hotspot on one shard (the same skew as DynamoDB). Worse, if a single shard-key value has more data than the chunk size it becomes a JUMBO CHUNK the balancer CANNOT split or move, permanently pinning load. Prefer a high-cardinality / hashed key.

## Graph Databases
1. Each node stores DIRECT POINTERS to its edges, so going to a neighbor is following a reference — O(degree of that node) — with no index lookup and no dependence on the total node count |V|. A relational hop is a B-tree index lookup on the `edge(src,dst)` table, O(log N), and that per-hop cost rises as the table grows.
2. No. You still index PROPERTIES to FIND the start node(s) — that lookup is the ANCHOR. Index-free adjacency applies only to the HOPS between already-located nodes; no usable anchor index means a full node scan (the graph equivalent of a missing index).
3. A graph hop is O(degree) regardless of total size; a relational hop is O(log N) and grows with the edge table, and k hops compound it. So the graph's cost tracks the data you actually touch while the relational cost tracks the whole table — the two curves diverge as N grows. That's why deep/variable-depth traversals (friend-of-friend, fraud rings) belong in a graph DB.
4. Property graph = nodes (a LABEL + properties) and directed, TYPED edges (also carrying properties): Neo4j / Neptune / JanusGraph. (RDF triple stores queried with SPARQL are the knowledge-graph cousin.) Cypher is DECLARATIVE ASCII-art pattern matching — `MATCH (a)-[:FRIEND]->(b)-[:FRIEND]->(c)`; Gremlin is IMPERATIVE traversal steps — `g.V().out('FRIEND').out('FRIEND')`.
5. USE it for relationship-first, VARIABLE/DEEP (3+ hop) traversals: social graphs (mutual friends, friend-of-friend), recommendations (2-hop co-purchase), fraud (rings/cycles, shared device/card/address), knowledge graphs, permission/reachability. DON'T use it for shallow FIXED joins — a relational DB with a foreign key is simpler and scales better; for high-write / massive horizontal scale — a wide-column/KV store (Cassandra/DynamoDB), since graphs shard badly; for analytics/aggregations — a columnar/OLAP warehouse. Relationships alone are a foreign key, not a reason to adopt a graph DB.
6. A good partition is MIN-CUT (NP-hard); every partition cuts edges, and a cut edge turns an in-memory pointer hop into a NETWORK round-trip in the middle of a traversal. A SUPERNODE is a node with enormous degree (a celebrity, a shared 'USD' node); any traversal touching it fans out over all its edges (latency spike) and it pins load to one partition. Dense connectivity — the very thing that makes traversal cheap — is what makes clean sharding impossible, so many graph DBs scale UP + read replicas rather than sharding writes.
7. Supernode degree (a hot node stalls every query that touches it); page-cache hit ratio (if the graph spills out of cache, hops become disk seeks and deep traversals fall off a cliff); unbounded/deep traversal blow-ups (a variable-length pattern with no depth cap fans out exponentially); whether the planner ANCHORED on an index or fell back to a full node scan; and, on distributed engines, the cross-partition traversal ratio.

## Time-Series Databases
1. A point is: measurement (the metric name, e.g. "cpu"), tag-set (indexed key=value identity), field-set (the measured values), and a timestamp.
2. TAGS are indexed (you filter and GROUP BY them); FIELDS are not indexed (you aggregate them — mean/max/sum). Golden rule: put IDENTIFYING, LOW-cardinality data in TAGS (host, region, status) and MEASURED values in FIELDS; never put something unbounded in a tag.
3. A SERIES = one unique (measurement + full tag-set) combination — `cpu{host=web1}` and `cpu{host=web2}` are two series. CARDINALITY is the count of distinct series. It makes or breaks the DB because the tag inverted index and its RAM footprint grow with cardinality.
4. A cardinality bomb is putting UNBOUNDED data (a request id, user id, raw latency value) in a TAG — every distinct value spawns a brand-new series, exploding the index and killing the DB. The #1 cause is tagging on a high-cardinality identifier like request_id instead of keeping it as a field.
5. Metrics are HIGH-INGEST + HIGH-CARDINALITY (a B-tree index on (metric, tags, ts) suffers massive write amplification/bloat), TIME-ORDERED / APPEND-ONLY / rarely updated (TSDBs exploit this with columnar, timestamp-partitioned, heavily-compressed storage — delta-of-delta timestamps, XOR/Gorilla floats, ~1–2 bytes/point), and have a LIFECYCLE (hot for hours, useless at full resolution after weeks) — so retention and downsampling are first-class instead of hand-rolled cron.
6. A retention policy keeps raw data for a period then drops it. It's cheap here because dropping a whole time PARTITION is O(1) (unlink a chunk), versus a relational `DELETE ... WHERE ts < X` that scans and bloats. Typical: raw 7d, 1-min rollups 30d, 1-hour rollups 2y.
7. Downsampling continuously aggregates raw points into coarser buckets (1-second raw → per-minute mean/max/min/count). It lets you keep cheap, low-resolution long-term history (show "CPU over the last year") while dropping the expensive raw points early.
8. Storage is sorted by time (and time-partitioned into chunks), so a range query is a contiguous slice — the same locality trick that makes append + time-scan the fast path, no scattered index lookups.
9. Columnar, per-column compression that exploits the shape: TIMESTAMPS are near-monotonic with a near-constant interval, so DELTA-OF-DELTA (double-delta) encoding stores mostly zeros (a 15s scrape ≈ one bit per point); FLOAT VALUES change slowly, so XOR/GORILLA encoding stores only the differing bits between consecutive values; TAG values repeat, so run-length/dictionary encoding collapses them. Irregular timestamps or noisy values (jitter) defeat it and degrade the ratio.
10. DOWNSAMPLING/ROLLUPS aggregate as data ARRIVES (continuous aggregates / recording rules), so BACKFILLING them over historical raw data later is an expensive reprocessing job — you cannot cheaply reconstruct a year of per-minute rollups you forgot to configure. You design the tiers up front (e.g. raw 7d, 1-min 30d, 1-hour 2y) and drop expensive raw points early.
11. Points are assumed to arrive roughly in time order; many TSDBs historically REFUSE samples older than the current head block (Prometheus did until out-of-order support was added; others accept within a bounded lateness window). So a batch import of old data or a lagging agent can SILENTLY DROP samples the DB rejects as too old — watch rejected/dropped-sample counts.

## Elasticsearch
1. An inverted index maps term → a POSTINGS list (the docs containing it, plus term frequency), flipping the forward doc→terms index. Search is fast because a query LOOKS UP terms and scores the candidate postings instead of scanning every document.
2. An analyzer normalizes text before indexing AND before querying — lowercase, tokenize on non-letters, drop stop words, optionally stem ("foxes" → "fox"). The #1 bug is using a DIFFERENT (or mismatched) analyzer at index time vs query time, so the terms don't line up and the query silently fails to match.
3. TF (term frequency): a doc mentioning "fox" 5 times is more about foxes than one mentioning it once — but with DIMINISHING returns. IDF (inverse document frequency): a term in FEW docs ("aardvark") is more discriminating than a common one ("data"), so rare terms score higher.
4. BM25 adds TF SATURATION via k1 (~1.2) — extra repetitions give diminishing returns rather than scaling linearly — and LENGTH NORMALIZATION via b (~0.75) so long documents don't win just by being long. Those two knobs are k1 and b.
5. A document's score for a query is the SUM of the BM25 term scores over the query terms it actually matches (non-matching terms contribute nothing).
6. Aggregations compute over the MATCHING set beyond ranking: term buckets ("how many results per category"), metrics (avg price), date histograms. They power facets and analytics dashboards on top of ranked search.
7. It's near-real-time (a ~1s refresh before a write is searchable), eventually consistent, and NOT transactional — a derived, rebuildable read model. So you keep authoritative data in Postgres/Dynamo and INDEX INTO ES (via CDC / a pipeline).
8. The primary DB WINS — you reindex ES from it. Never treat ES as the source of truth for money or accounts; it's a derived search layer you can rebuild.
9. A `text` field is ANALYZED at index time (lowercased/stemmed), so it stored the analyzed term ("fox"); a `term` query does NOT analyze its input, so it looks up the raw surface form ("Foxes") and finds nothing — silently. Use `match` (which analyzes the same way the field was) on a `text` field, and reserve `term` for `keyword`/numeric/date fields.
10. QUERY context asks "how WELL does this match?" and computes a BM25 score — use it for the relevance part (the `match`). FILTER context asks "does this match, yes/no?" with no score, so the result depends only on (field, value) and is CACHEABLE in the node query cache and reused across requests. Putting a date range, status flag, or tenant id in a `filter` skips scoring AND gets cached — a big, commonly-missed performance win.
11. No. SEARCH reads the INVERTED index (term → docs). AGGREGATIONS and SORTS read DOC_VALUES: a columnar, on-disk, per-field doc → value store built at index time — exactly the layout an agg/sort needs. A `keyword` field has doc_values so it aggregates cheaply; a `text` field doesn't, so aggregating it forces FIELDDATA (un-inverting the field into heap at query time), which OOMs the node — modern ES trips a circuit breaker instead. Fix: aggregate the `keyword` multi-field.
12. DYNAMIC MAPPING auto-creates a field the first time it sees a new JSON key; point that at user-supplied or high-cardinality keys (arbitrary log attributes, `metrics.<uuid>`) and you create thousands of fields. Every field lives in the CLUSTER STATE, which is replicated to every node and rebuilt by the master on changes — so a huge mapping bloats the cluster state and makes the master slow to the point of instability. Cap with `index.mapping.total_fields.limit` (default 1000); use a strict mapping or the `flattened` type for open-ended keys.
13. A `text` field is ANALYZED (tokenized/stemmed/lowercased) and full-text searchable but NOT aggregatable/sortable by default; a `keyword` field is NOT analyzed — the whole string is one exact term, good for exact-match filters, sorting, and aggregations but useless for finding a word inside a sentence. Almost every field therefore wants BOTH via a MULTI-FIELD mapping (`title` text for relevance + `title.keyword` keyword for group-by/sort).

## Redis Replication, Sentinel & Cluster
1. RDB is a point-in-time snapshot: on a trigger Redis calls `fork()`, and parent/child share memory pages COPY-ON-WRITE while the child walks the dataset and writes a compact binary file. The overhead is proportional to the WRITE RATE DURING THE DUMP, not the dataset size — an idle box has near-zero overhead, but on a write-heavy box the parent keeps dirtying pages the kernel must copy, pushing RSS toward ~2x (how people OOM Redis). You lose everything since the last snapshot (minutes).
2. `appendfsync always` = fsync per command, lose ≤1 command, slow. `appendfsync everysec` = fsync once/sec on a background thread, lose ≤1s — the recommended setting. `appendfsync no` = the OS decides (~30s), fast and dangerous. The AOF grows without bound (a counter INCR'd a million times is a million commands), so AOF REWRITE forks a child that reads the CURRENT dataset and writes the minimal command sequence to rebuild it (one SET, not 1M INCRs) while the parent buffers new commands to append.
3. Yes. Replication is ASYNCHRONOUS: the master applies the write and replies `+OK` BEFORE streaming it to replicas. If it dies with unreplicated writes and Sentinel promotes a replica, those acked writes are GONE. `min-replicas-to-write`/`min-replicas-max-lag` (refuse writes when no replica has acked recently) and `WAIT numreplicas timeout` (block until N replicas ack) BOUND the loss window but never make replication synchronous — a deliberate latency trade, which is why Redis isn't your ledger.
4. The replication backlog is an in-memory RING BUFFER (default 1MB) of recent commands plus a global replication offset. On reconnect, if the replica's offset is still in the backlog, PSYNC does a PARTIAL sync — stream just the missing bytes (fast). If the offset has fallen out of the ring (a long disconnect), it forces a FULL sync — the master forks an RDB, ships the whole dataset, then resumes streaming (slow, expensive). Size the backlog as `write_throughput × tolerable_disconnect`.
5. `t=0` master dies; each Sentinel misses PINGs past `down-after-milliseconds` and marks it SDOWN (subjectively down); once a QUORUM of Sentinels agree it becomes ODOWN (objectively down); the Sentinels run a Raft-like election so exactly one leader runs the failover; the leader picks the best replica (drop unreachable, then by replica-priority, then LARGEST replication offset = least data loss, then smallest runid), sends `REPLICAOF NO ONE`, repoints the others, and publishes `+switch-master` so Sentinel-aware clients reconnect. Run ≥3 odd because a MAJORITY of all Sentinels must authorize the failover — with 2, losing one leaves the survivor unable to reach a majority, so failover never fires. (The ODOWN `quorum` and the failover majority are two different thresholds.)
6. There is NO VIP. LVS floats a virtual IP via VRRP — server-side routing, so the client keeps talking to one stable address and never learns a failover happened (any driver works). Sentinel is CLIENT-SIDE discovery: the master's address CHANGES and the client must ask Sentinel and reconnect, so it needs a Sentinel-aware library. LVS is simpler for the app; Sentinel gives the client topology knowledge (it can also discover replicas for read scaling).
7. The keyspace is 16384 HASH SLOTS: `slot = CRC16(key) % 16384`, each master owns a slot range, and there is NO proxy — the smart client caches the slot→node map, computes the slot locally, and connects directly to the owner. Multi-key commands only work when all keys map to the SAME slot, else a CROSSSLOT error. HASH TAGS force co-location: only the substring inside the first `{...}` is hashed, so `{user:42}:profile` and `{user:42}:sessions` land on one node — but over-tagging recreates a hot shard.
8. MOVED is PERMANENT: the slot has been reassigned; update (re-fetch) your cached slot map and retry against the new owner. ASK is TRANSIENT: the slot is MID-MIGRATION and THIS key has already moved; send `ASKING` + the command to the target for this one request and do NOT update the cache, because the next key in that slot may still live on the source.
9. PIPELINING = N commands in 1 round trip, NOT atomic (other clients interleave) — purely a latency optimization. MULTI/EXEC = commands queued then run back-to-back with no interleaving: ISOLATION but NOT atomicity — there is NO ROLLBACK, a command that errors doesn't undo its siblings. WATCH+MULTI = optimistic locking / CAS: if a watched key changed, EXEC returns nil and nothing ran, so you retry the whole thing. LUA/FUNCTION = the whole script is one indivisible unit (read, branch, write inside it) — true check-then-act atomicity, but it blocks the single command loop, so keep it short.

## Aerospike Internals
1. Hash the full (namespace, set, key) tuple into a 20-byte DIGEST first (real Aerospike: RIPEMD-160), THEN take 12 bits of that digest to select one of exactly 4096 fixed partitions. Say it HASH-FIRST-then-slice: slicing the raw key before hashing (the common garble) would throw away the uniform distribution the hash exists for and make placement depend on the raw key's own bits.
2. No. It's a hash from digest → one of 4096 partitions, and WITHIN a partition a red-black tree called a SPRIG (`partition-tree-sprigs` controls how many per partition). Sprigs buy three things: (a) shallower trees → fewer comparisons per lookup, (b) one lock per sprig → finer-grained locking under concurrency, (c) independent, parallelizable traversal for scans. Each index entry is ~64 bytes (metadata + a device pointer) — no bin data in the index. Aerospike's SECONDARY indexes ARE B-trees (a different structure for query-by-value); don't conflate them. Tradeoff: more sprigs = shallower + more concurrent but more per-partition RAM overhead.
3. No — that's the misconception to correct. Geospatial queries use a GEOHASH/CELL decomposition layered on the SECONDARY index: cover the query region with cells, then range-query those cell values. No R-tree in the picture.
4. Nobody is elected. The succession list for every partition is already computed DETERMINISTICALLY (hash(partition_id, node_id), sorted) by every node and every client from the current cluster membership, so the next node already at position 2 in everyone's already-known list simply becomes master — mechanical, not a vote. No consensus round per partition.
5. For each of the 4096 partitions, the SUCCESSION LIST orders every node: position 0 = master, the next (replication_factor − 1) = replicas, the rest = a succession tail (next-in-line on further failure). Paxos runs exactly ONCE per membership change and only to agree on CLUSTER MEMBERSHIP — which nodes are in the cluster now — producing a new cluster key that every node plugs into the SAME deterministic succession formula. "A node runs Paxos to elect a partition leader" conflates membership consensus with partition mastership, which needs no consensus.
6. AP keeps every sub-cluster writable and reconciles last-write-wins by LUT/generation on heal (dropping the losing side's concurrent write) — fine for caches, not money. SC pins intended membership with a ROSTER and tracks ownership changes with REGIME numbers: only the sub-cluster that actually holds master+replicas per the roster may serve a partition; everyone else returns "partition unavailable" instead of diverging. SC writes replicate synchronously before ack; reads default to session consistency, linearizable at extra cost.
7. That was a NON-DURABLE delete: it only removed the in-RAM index entry, but the old bytes were still on disk in an unreclaimed block, so a COLD START that rebuilds the index from disk resurrected it (a "zombie record"). A DURABLE delete writes a TOMBSTONE (digest + LUT + generation, no bins) that wins conflict resolution and reloads correctly on cold start — SC namespaces require durable deletes for exactly this reason. (The background "tomb raider" eventually reclaims tombstones.)
8. HEARTBEAT carries pure liveness pings between nodes; repeated misses evict a node and trigger reclustering (a new membership round + partition map). FABRIC is the data-plane channel carrying replication writes, migration/rebalancing traffic, and proxied requests. Keeping them separate means a burst of migration traffic can't starve heartbeats into FALSE node evictions.

## Elasticsearch Distributed
1. An index is split into N PRIMARY SHARDS (fixed at creation), and each shard is literally one Lucene index (its own segments, its own translog); a REPLICA is a full copy of a primary for HA and read scaling. You CAN add replicas live but CANNOT change the primary shard count in place, because routing is `hash(routing) % num_primary_shards` — change N and (almost) every document's hash points at a different shard. Resizing needs `_split`/`_shrink`/reindex, which rebuild the mapping.
2. A write is durable in the TRANSLOG immediately but only SEARCHABLE after the next REFRESH (default `refresh_interval=1s`) turns the in-memory buffer into a new IMMUTABLE Lucene SEGMENT — only refreshed segments are searchable. That buffer→segment lag is the "near." A GET by `_id` can read the buffer/translog directly and see the write instantly; a SEARCH cannot.
3. The translog is a write-ahead log: every op is appended as it happens, so an un-refreshed write still survives a crash. A FLUSH fsyncs the Lucene commit point to disk and TRUNCATES the translog (the durable segments no longer need it replayed). A GET by `_id` can be served straight from the buffer/translog before a refresh (always the latest write); a SEARCH only sees refreshed segments.
4. COORDINATING (hash the routing value with murmur3 mod num_primary_shards → forward to that shard's primary) → PRIMARY (validate, apply locally, forward to every in-sync replica) → REPLICA (apply, ack). The client is acked only after every remaining in-sync replica acks. If a REPLICA fails, the primary has the master drop it from the in-sync set and STILL ACKS off the rest — nothing lost. If the PRIMARY fails, the write is NOT acked; the master promotes an in-sync replica and the client RETRIES. "The client gets acked either way" is wrong.
5. QUERY phase: the coordinator broadcasts to one copy of every shard; each scores its docs with LOCAL term stats and returns only (doc_id, score) for its top (from+size) hits — no bodies. FETCH phase: the coordinator globally merges/sorts, keeps the [from : from+size] window, and multi-gets just those top-K docs. Deep pagination (a large `from`) is expensive because EVERY shard must compute and return `from+size` hits even though only `size` are used — cost grows with `from`, not `size` (page 1000 × size 10 = 10,010 hits per shard). Use `search_after` or a Point-In-Time instead.
6. Defined purely by SHARD ASSIGNMENT: GREEN = every primary AND every replica is assigned somewhere; YELLOW = every primary assigned but ≥1 replica unassigned; RED = ≥1 PRIMARY unassigned, so that shard's data is unqueryable.
7. No — a common misconception. Health is a function of assignment, not node count or activity. Adding a node may trigger a RELOCATION, but during a relocation the source copy keeps serving until the target is fully initialized, so the cluster stays GREEN. Yellow specifically means an unassigned REPLICA — e.g. a single-node cluster with `number_of_replicas ≥ 1` (nowhere to put the replica), or a node holding replicas dying. (If a node holding PRIMARIES dies, a replica is promoted with no data loss, but that new primary has no replica yet → yellow until rebuilt.)
8. MASTER-ELIGIBLE nodes hold cluster state/index metadata and run shard allocation + leader election among themselves (use a dedicated, ODD number to avoid split-brain). DATA nodes hold shards. INGEST nodes run transform pipelines before indexing. COORDINATING-ONLY nodes hold no data/master role and just absorb the query-then-fetch fan-out/merge cost. Every node can coordinate by default; dedicating a role is an operational choice.
9. Aim for roughly 10-50 GB per shard (up to ~200M docs) and keep shards-per-node proportional to heap (rule of thumb ≤20 shards per GB of heap); over-sharding wastes cluster-state and adds per-query overhead, under-sharding caps per-shard write throughput and slows rebalancing. Write throughput scales with more PRIMARY shards (parallelism, fixed at creation); read availability/HA scales with more REPLICAS (add live) — but more replicas cost write latency because the primary waits on more in-sync acks.

## Skip List
1. Geometric EXPRESS LANES on top of a sorted linked list (higher levels link ~every 2nd, 4th, ... node). They let search skip large spans — turning O(n) list search into ~O(log n) — while the bottom lane stays a sorted list so in-order RANGE scans stay cheap.
2. Start at the head at the highest level; move right while the next node's key is still < the target; when it would overshoot, drop down a level and repeat, ending at level 0. Each lane roughly halves the remaining span, so the target is reached in ~log n hops.
3. A COIN FLIP at insert time (keep flipping heads, keep adding a level, p=0.5). Because heights are random, the level distribution is geometric ON AVERAGE and inserts are purely local pointer-splices — no global rebalance ever runs (unlike red-black/AVL rotations).
4. EXPECTED, not worst-case: the bound relies on random heights, so there are exponentially unlikely bad cases. A balanced BST (red-black / AVL) or a B-tree gives worst-case O(log n) — the right pick when you need hard guarantees or adversarial-input safety.
5. ORDERED access — rank, min/max, next-key, and cheap in-order RANGE scans (ZRANGEBYSCORE), none of which a hash table can do. A Redis ZSET keeps BOTH: a hash (member → score, O(1) score lookup) AND the skip list (ordered by (score, member), for rank/range).
6. When you only do exact point lookups (a hash table is O(1) and smaller), when you need worst-case guarantees (balanced tree), or when the data is on disk (a B+ tree matches a page and minimizes seeks — a skip list is a RAM, pointer-chasing structure).
