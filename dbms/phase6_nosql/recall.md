# Recall — Phase 6: NoSQL

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase6_nosql`.

## Day 23 — NoSQL Taxonomy: Families, BASE vs ACID
- Q: What senior-level skill is "NoSQL" actually testing, and what does the name
     mean?
  A: "NoSQL" = "Not Only SQL" — it's a half-dozen storage FAMILIES that each drop
     a relational guarantee to buy scale/latency/fit. The skill probed is mapping
     a WORKLOAD to the family whose data model and access pattern fit, and saying
     out loud what you gave up — not naming Mongo.
- Q: Contrast ACID and BASE and tie it to CAP.
  A: ACID (classic RDBMS): every reader sees one correct up-to-date truth, paid
     for with coordination that caps write throughput and hurts across a WAN.
     BASE (many NoSQL): Basically Available, Soft state, Eventually consistent —
     replicas may briefly disagree and converge later. Under a partition CAP
     forces available-OR-consistent; "eventually consistent" is the CHOICE you
     make to stay available while distributed.
- Q: In what order should you route a workload to a family, and why order at all?
  A: Hard invariants first (multi-row txn -> relational), then ad-hoc joins ->
     relational, THEN let the access pattern pick (full_text->search, traversal->
     graph, append->time-series), then scale/latency modifiers pick KV vs
     in-memory vs wide-column. Order = priority: you never trade correctness for a
     tempting access pattern.
- Q: When does NoSQL NOT win, and what's the honest senior answer?
  A: A single Postgres box gives ACID, joins, and ad-hoc SQL for free and scales
     further than people think — "might scale someday" isn't a reason to give
     those up. The real answer is usually POLYGLOT PERSISTENCE: SQL system-of-
     record + Redis cache + Elasticsearch search + a time-series DB for metrics.

## Day 24 — Redis
- Q: Why is "pick the data structure" the tell of someone who's used Redis?
  A: Redis is a data-structure server in RAM: ZSET for leaderboards/priority,
     counter+TTL for rate limits, LIST/STREAM for queues, SET for membership/
     dedup, HASH for objects. Matching the structure to the problem shape (each an
     O(1)/O(log n) op) shows real usage, not just "it's a cache."
- Q: How does Redis expire keys, and what happens when memory fills?
  A: TTL is per-key, expired LAZILY on access (plus a background sampler). When
     memory is full an EVICTION POLICY drops keys — allkeys-lru is the default
     mental model (evict least-recently-used); noeviction fails writes instead;
     volatile-* variants only touch keys with a TTL.
- Q: In cache-aside, name the three gotchas interviewers probe and their fixes.
  A: STALENESS (fix with TTL or write-through/invalidation), THUNDERING HERD on a
     hot miss (fix with a single-flight lock), and cache PENETRATION on keys that
     don't exist (cache the negative result). The app owns the cache: miss ->
     load source -> populate with TTL.
- Q: Contrast pub/sub vs streams, and RDB vs AOF persistence.
  A: Pub/sub is fire-and-forget at-most-once — offline subscribers miss messages;
     use a STREAM (XADD + consumer groups) for durability/replay. RDB snapshots
     are compact and restart fast but lose everything since the last dump; AOF
     logs every write for durability at the cost of file size and slower restart.
     Production runs BOTH.
- Q: Redis is single-threaded — what does that mean since 6.0, and what outage
     does it cause? (deepened)
  A: There are I/O threads (sockets) and background threads (RDB fork, AOF fsync,
     lazy free) since 6.0, but still ONE command loop running each command to
     completion serially. One slow command (KEYS *, a big ZUNIONSTORE, an
     unbounded SMEMBERS, a long Lua, a synchronous DEL of a huge key) freezes the
     server and spikes p99 for every client. Use SCAN (a cursor that yields),
     UNLINK (background free), and short Lua; find it in the SLOWLOG.
- Q: Why a skip list + hashtable for a sorted set, and why no B+/LSM tree in
     Redis? (deepened)
  A: B+/LSM trees exist to minimize disk I/O; Redis never hits disk on the data
     path, so it optimizes RAM density + cache locality (listpack/quicklist/
     intset). A ZSET is a skip list (ordered ranges, no rotations, cache-friendly
     forward-pointer walk — chosen over a balanced BST) plus a hashtable for O(1)
     ZSCORE.
- Q: Why is Redis eviction "approximate," and what is the default policy?
     (deepened)
  A: A true LRU list costs a pointer pair per key (too much RAM), so Redis samples
     maxmemory-samples keys (default 5) and evicts the oldest of the sample; LFU
     adds an 8-bit logarithmic counter that saturates slowly and DECAYS. The
     DEFAULT policy is noeviction — a full instance FAILS writes rather than
     evicting, which surprises people.

## Day 24b — Redis Replication, Sentinel & Cluster
- Q: Can Redis lose an acknowledged write, and what bounds the window?
  A: Yes — replication is ASYNCHRONOUS: the master replies +OK before streaming to
     replicas, so if it dies with unreplicated writes and Sentinel promotes a
     replica, those acked writes are gone. min-replicas-to-write and WAIT bound the
     loss window but never make replication synchronous. Redis isn't your ledger.
- Q: Partial vs full resync — what decides which one a reconnecting replica gets?
  A: The replication backlog: an in-memory ring buffer (default 1MB) of recent
     commands + a global offset. If the replica's offset is still in the backlog,
     PSYNC streams just the missing bytes (partial); if it aged out, the master
     forks an RDB and ships the whole dataset (full). Size the backlog as
     write_throughput × tolerable_disconnect.
- Q: Walk the Sentinel failover and say why you run ≥3 odd Sentinels.
  A: Master dies → each Sentinel marks SDOWN past down-after-milliseconds → a
     QUORUM agreeing makes it ODOWN → Sentinels elect a leader (Raft-like) → the
     leader promotes the replica with the LARGEST offset (least loss) and publishes
     +switch-master for clients. A MAJORITY of all Sentinels must authorize the
     failover, so with 2 the survivor can never reach a majority — run ≥3 odd. The
     ODOWN quorum and the failover majority are different thresholds.
- Q: How does a key route in Redis Cluster, and MOVED vs ASK?
  A: slot = CRC16(key) % 16384; each master owns a slot range and the smart client
     caches the slot→node map and connects directly (no proxy). Multi-key commands
     need one slot (else CROSSSLOT); hash tags {user:42} co-locate keys. MOVED =
     permanent (refresh the cached map); ASK = transient mid-migration (send ASKING
     + command to the target for this one key, don't update the cache).
- Q: MULTI/EXEC vs WATCH vs Lua — which is truly atomic?
  A: MULTI/EXEC gives isolation but NOT rollback (a failing command doesn't undo
     its siblings). WATCH+MULTI is optimistic CAS (EXEC returns nil on a concurrent
     change; you retry). Lua/FUNCTION is the only true check-then-act atomicity —
     one indivisible unit — but it blocks the single command loop, so keep it short.

## Day 25 — Aerospike & Cassandra: Quorum, LSM
- Q: In Cassandra, what do the partition key and clustering key each decide, and
     what breaks if you choose the partition key wrong?
  A: hash(partition_key) decides WHERE a row lives (owning node); the clustering
     key decides ORDER within the partition (rows stored sorted, so a range scan
     is sequential). A bad partition key gives hot partitions or unbounded
     partition growth — that choice IS the data-modeling exercise.
- Q: State the quorum rule R + W > N and what it guarantees.
  A: With replication factor N, if the read set (R replicas) plus write set (W)
     exceeds N, they overlap by at least one replica — so a quorum read is
     guaranteed to see the latest quorum write = strong consistency, while
     tolerating some failures. E.g. N=3, W=2, R=2 (4>3) survives one node down;
     W=1,R=1 (2!>3) is fast but eventually consistent. Conflicts resolve
     last-write-wins by timestamp.
- Q: Why does the LSM write path eat writes, and what does it cost on reads?
  A: A write appends to a commit log + an in-memory sorted memtable (O(1)-ish,
     sequential, no seek); a full memtable flushes to an immutable sorted SSTable.
     Cheap sequential writes = huge throughput. Cost: READ amplification — a read
     merges memtable + SSTables newest-to-oldest (Bloom filters skip ones that
     can't hold the key), and background compaction merges them.
- Q: Why are deletes tombstones, and what is Aerospike's differentiating line?
  A: A delete is a WRITE of a tombstone marker (immutable SSTables can't be edited
     in place); compaction reclaims it later, so delete-heavy workloads hurt LSM
     stores. Aerospike: PRIMARY INDEX in RAM, DATA on SSD => exactly one device
     read per get, single-digit-ms predictable latency at scale — "index in RAM,
     data on flash, one hop."
- Q: STCS vs LCS vs TWCS — when do you pick each? (deepened)
  A: STCS (size-tiered): write-friendly, high space amp — the default for
     write-heavy whole-partition reads. LCS (leveled): non-overlapping levels so
     reads touch few SSTables — read-friendly, high write amp, for read/update-heavy
     tables. TWCS (time-window): compact only within a window so whole windows age
     out and DROP with no tombstone churn — for time-series / TTL data.
- Q: Explain tombstone resurrection and how to prevent it. (deepened)
  A: A delete writes a tombstone kept gc_grace_seconds (default 10 days). A replica
     down longer than gc_grace with no repair keeps the old value; meanwhile the
     live replicas purge the tombstone by compaction, so on rejoin the deleted row
     resurrects and read repair spreads it back. Prevent it by running nodetool
     repair on every table WITHIN gc_grace_seconds.
- Q: Why is "R + W > N gives linearizability" wrong? (deepened)
  A: It gives strong consistency for a SINGLE key under non-concurrent writes (the
     quorum read overlaps the last quorum write), not linearizability and no
     isolation. Concurrent writes resolve last-write-wins by (skewable) timestamp,
     so one silently overwrites the other; the escape hatch is an LWT (Paxos CAS),
     correct but several times slower. And never use Cassandra as a queue —
     tombstone-heavy reads blow the threshold and fail.

## Day 25b — Aerospike Internals
- Q: How does a key get to a partition, and what's the common garble?
  A: Hash the full (namespace, set, key) into a 20-byte digest FIRST (RIPEMD-160),
     THEN take 12 bits of the digest to pick one of 4096 partitions. Hash-then-slice,
     never slice-then-hash — slicing the raw key would throw away the uniform
     distribution the hash exists for.
- Q: Is the primary index a B-tree? What are sprigs?
  A: No — it's a hash (digest → one of 4096 partitions) then a red-black tree (a
     SPRIG) within the partition; several sprigs per partition give shallower trees,
     one lock per sprig (finer locking), and parallel scans. Secondary indexes ARE
     B-trees; geo uses geohash/cell decomposition, not an R-tree.
- Q: Who becomes master when a node dies, and what is Paxos for?
  A: Nobody is elected — the succession list is computed deterministically
     (hash(partition_id, node_id), sorted) by every node/client, so the next node
     in the already-known list is promoted mechanically. Paxos runs once per
     membership change, only to agree on CLUSTER MEMBERSHIP, never per partition.
- Q: Why did a deleted record come back after a restart, and how do you prevent it?
  A: A non-durable delete only cleared the in-RAM index; a cold start rebuilding the
     index from disk resurrected the "zombie record." A durable delete writes a
     tombstone (digest + LUT + generation, no bins) that wins conflict resolution
     and survives cold start — SC namespaces require durable deletes.
- Q: What separates AP from SC under a network split?
  A: AP keeps every sub-cluster writable and reconciles last-write-wins on heal
     (dropping the losing write). SC uses a ROSTER (intended membership) + REGIME
     numbers so only the sub-cluster holding master+replicas per the roster serves a
     partition; everyone else returns "partition unavailable" instead of diverging.

## Day 26 — DynamoDB
- Q: What mental flip does DynamoDB force, and what do PK and SK each unlock?
  A: Design the DATA MODEL around the ACCESS PATTERNS (write them down first).
     Partition key = WHERE (hash -> partition, O(1) get); sort key = ORDER within
     a partition, unlocking cheap begins_with / between / latest-N range Queries
     against one partition and a contiguous SK range. Never Scan (reads the whole
     table) in prod.
- Q: Explain single-table design and why it exists.
  A: DynamoDB has NO JOINS, so instead of one table per entity you co-locate many
     entity types in one item collection (same PK, different SKs) with generic key
     names — so ONE Query returns everything a screen needs (a user's profile AND
     all their orders in one request). You pre-join at write time.
- Q: Distinguish GSI vs LSI and when each applies.
  A: LSI = SAME partition key, DIFFERENT sort key (local re-sort, strong reads
     possible, create-time only). GSI = a brand-new PK/SK over the same items (new
     access pattern, its OWN capacity, eventually consistent, add anytime). When
     in doubt it's a GSI; a sparse GSI only indexes items that have the key
     attribute — a cheap filtered view.
- Q: What causes a hot partition, and how do you cure it (vs what only smooths it)?
  A: Low-cardinality or monotonic partition keys (a date, a celebrity) concentrate
     traffic on one partition that throttles while others idle. Adaptive capacity
     smooths but does NOT excuse a bad key; the cure is a high-cardinality or
     WRITE-SHARDED key (suffix a shard id) with reads fanning out across shards.
- Q: You're throttled but the table is 90% idle — why, and what's the fix?
     (deepened)
  A: Per-partition throughput is capped (~3000 RCU / ~1000 WCU) regardless of the
     table dial, so a skewed key throttles at its partition's cap while the table
     idles. "Provision more" raises a ceiling you aren't hitting. Fix the KEY:
     high-cardinality or write-sharded PK (reads fan in); adaptive capacity isolates
     a hot partition but isn't instant and doesn't excuse a bad key.
- Q: Can you strong-read a GSI, and what does a throttled GSI do? (deepened)
  A: Never — a GSI is maintained asynchronously and is always eventually consistent
     (query the base table for read-your-writes). A throttled/under-provisioned GSI
     backpressures the BASE-table writes, because Dynamo won't let the base run far
     ahead of an index it can't update.
- Q: Give the RCU/WCU arithmetic. (deepened)
  A: 1 WCU = one 1KB write/sec (round up per KB — a 3.5KB write = 4 WCU). 1 RCU =
     one 4KB strongly-consistent read/sec, OR two 4KB eventually-consistent reads
     (eventual is half price). Transactions double both.

## Day 27 — MongoDB
- Q: State the embed-vs-reference rule of thumb and what drives it.
  A: EMBED what is OWNED, BOUNDED, and read together (one fast read, atomic
     single-doc write); REFERENCE what is SHARED, UNBOUNDED, or independently
     mutated (a second query / $lookup). Model for the query, not for normal-form
     purity — the decision drives read latency, write amplification, and
     consistency.
- Q: What is the aggregation pipeline and how does it map to SQL?
  A: An ordered sequence of stages transforming the document stream: $match
     (WHERE, put first to shrink the stream), $group (+ $sum/$avg/$max, like GROUP
     BY), $sort (ORDER BY), $project (SELECT). It's Mongo's analytics workhorse,
     ~1:1 with SQL.
- Q: How does a query with vs without the shard key differ, and how do you pick a
     shard key?
  A: With the shard key -> targeted to one shard (fast); without it -> scatter-
     gather across all shards (slow). Pick a high-cardinality, evenly-accessed key
     (often HASHED) — low-cardinality or monotonic (timestamp/ObjectId) creates a
     hot shard, the same discipline as DynamoDB's partition key.
- Q: What role do $lookup and multi-doc transactions play in a good Mongo design?
  A: They're the escape hatch, not the design. If you find yourself joining
     constantly, your document model is fighting the database — reshape the
     documents to match your reads instead.
- Q: Can MongoDB lose an acknowledged write — precisely? (deepened)
  A: With w:1 (acked once the primary has it) a failover can roll it back — a
     majority-elected new primary never saw it and the old primary discards the
     diverged writes on rejoin. With w:majority + readConcern:majority the write
     survives and you never read a soon-to-be-rolled-back write; j:true adds on-disk
     journal durability (WiredTiger fsyncs ~every 100ms).
- Q: What is the oplog and its 3am page? (deepened)
  A: A capped (fixed-size ring) collection of IDEMPOTENT ops the primary records and
     secondaries tail and replay (an $inc rewritten as an absolute $set). Capped →
     a bounded window; the page is replication lag approaching the oplog window — a
     secondary offline longer than it falls off and needs a full initial resync.
- Q: Why is a monotonic shard key dangerous? (deepened)
  A: Ranged sharding on a timestamp/ObjectId sends every insert to the TOP chunk (a
     hot shard). If one shard-key value exceeds the chunk size it becomes a JUMBO
     CHUNK the balancer can't split or move, permanently pinning load. Prefer a
     high-cardinality / hashed key.

## Day 27b — Graph Databases
- Q: What is index-free adjacency, and why does it beat a relational multi-hop join?
  A: Each node stores DIRECT POINTERS to its edges, so one hop is an O(degree)
     pointer-chase — no index lookup, independent of the total graph size. A
     relational hop is a B-tree lookup on the edge table, O(log N), and that per-hop
     cost RISES as the table grows; k hops compound it. So the graph's cost tracks
     the data you touch, the relational cost tracks the whole table — they diverge
     as N grows. That's the structural win for deep/variable traversals.
- Q: Does "index-free adjacency" mean a graph DB has no indexes? What's the anchor?
  A: No. You still index PROPERTIES to FIND the start node(s) — that lookup is the
     ANCHOR. Index-free adjacency applies only to the HOPS between already-located
     nodes. No usable anchor index -> a full node scan (the graph's missing-index).
- Q: Property-graph model, and Cypher vs Gremlin?
  A: Nodes (a LABEL + properties) and directed, TYPED edges (also with properties):
     Neo4j/Neptune/JanusGraph. (RDF triple stores + SPARQL are the knowledge-graph
     cousin.) Cypher = declarative ASCII-art pattern matching
     `(a)-[:FRIEND]->(b)`; Gremlin = imperative traversal steps `g.V().out('FRIEND')`.
- Q: When use a graph DB, and when NOT (with the alternative)?
  A: USE for relationship-first, VARIABLE/DEEP traversals: social (friend-of-friend),
     recommendations (2-hop co-purchase), fraud (rings/cycles/shared attributes),
     knowledge graphs, permission/reachability. DON'T use for shallow fixed joins
     (Postgres + FK), high-write horizontal scale (Cassandra/DynamoDB — graphs shard
     badly), or analytics/aggregations (columnar/OLAP). Relationships alone are a
     foreign key, not a reason to adopt a graph DB.
- Q: Why are graph databases hard to shard, and what's a supernode?
  A: A good partition is MIN-CUT (NP-hard); every partition cuts edges, and a cut
     edge turns an in-memory pointer hop into a NETWORK round-trip mid-traversal.
     A SUPERNODE (a celebrity / a shared 'USD' node) has huge degree, so any
     traversal touching it fans out and it pins load to one partition. Dense
     connectivity — what makes traversal cheap — is what makes clean sharding
     impossible, so many graph DBs scale UP + read replicas instead.
- Q: What are the 3am pages / things to monitor on a graph DB?
  A: Supernode degree (a hot node stalls every query through it); the graph spilling
     out of the PAGE CACHE (hops become disk seeks); unbounded/deep traversals that
     fan out exponentially (cap the depth); a query that fell back to a full node
     scan (missing anchor index); and cross-partition traversal ratio on distributed
     engines.

## Day 28 — Time-Series Databases
- Q: What's the difference between a tag and a field, and what is a series?
  A: TAGS are indexed, low-cardinality IDENTITY metadata (host, region) you filter
     and GROUP BY; FIELDS are the measured values you aggregate (usage, temp), not
     indexed. A SERIES = measurement + full tag-set; the count of distinct series
     is your CARDINALITY, the number that makes or breaks the database.
- Q: What is the cardinality bomb and how do you avoid it?
  A: Putting unbounded data (a request id, user id, raw latency) in a TAG creates
     a brand-new series per value, exploding the inverted index and its RAM
     footprint (1000 requests -> 1000 series). High-cardinality data belongs in
     FIELDS, never tags.
- Q: Why does relational struggle with metrics, and what do TSDBs exploit instead?
  A: Metrics are high-ingest, high-cardinality, append-only, time-ordered, rarely
     updated — a B-tree index on (metric, tags, ts) suffers write amplification
     and bloat vacuum can't keep up with. TSDBs exploit the shape: columnar
     compression (delta-of-delta on ts, Gorilla/XOR on floats), time-partitioned
     chunks, and first-class retention + downsampling.
- Q: Contrast retention and downsampling and why each is O(1)-ish.
  A: RETENTION ages raw data out — drop a whole time PARTITION (unlink a chunk,
     O(1)) instead of a scanning DELETE that bloats. DOWNSAMPLING/ROLLUPS pre-
     aggregate raw points into coarse buckets (per-second -> per-minute mean/max)
     so you keep cheap long-term history and drop expensive raw data early.
- Q: How does a TSDB reach ~1-2 bytes per point? (deepened)
  A: Columnar per-column compression: delta-of-delta on near-constant-interval
     timestamps (mostly zeros, ~1 bit/point), XOR/Gorilla on slowly-changing floats
     (only the differing bits), run-length/dictionary on repeating tags. Jitter or
     noisy values degrade the ratio.
- Q: Why must retention and downsampling be designed up front? (deepened)
  A: Rollups aggregate as data arrives (continuous aggregates / recording rules), so
     backfilling them over historical raw data later is an expensive reprocessing
     job — you can't cheaply reconstruct a year of per-minute rollups you forgot to
     configure. Design the tiers (raw 7d, 1-min 30d, 1-hr 2y) up front.
- Q: What happens to out-of-order / too-old samples? (deepened)
  A: Many TSDBs historically REFUSE samples older than the head block (or accept
     only within a bounded lateness window), so a backfill or a lagging agent
     SILENTLY DROPS the rejected samples. Watch rejected/dropped-sample counts.

## Day 29 — Elasticsearch
- Q: What is an inverted index and why does it make search fast?
  A: A forward index maps doc -> terms; an INVERTED index flips it: term ->
     postings (the docs containing it + term frequency). A query looks up terms
     and intersects/scores their postings instead of scanning documents — that
     lookup-not-scan is why search is fast.
- Q: Why must the analyzer run identically at index and query time?
  A: Text is analyzed (lowercase, tokenize, drop stopwords, stem) before indexing
     AND before querying; if the two differ, terms don't line up and a query
     silently drops matches. It's the most common "why doesn't my search work"
     bug.
- Q: Explain the three intuitions BM25 encodes.
  A: IDF rewards RARE terms (a term in few docs is more discriminating than a
     common one). TF rewards repetition with DIMINISHING returns (k1 saturation).
     b length-normalizes so long docs don't win just by size. A doc's score = SUM
     of BM25 over the matched query terms.
- Q: Why is Elasticsearch a search LAYER, not a system of record?
  A: It's near-real-time (~1s refresh before a write is searchable), eventually
     consistent, and non-transactional. Keep authoritative data in Postgres/Dynamo
     and INDEX INTO ES via CDC/a pipeline; on disagreement the primary wins and
     you reindex — treat ES as a derived, rebuildable read model.
- Q: Why does a term query on a text field return nothing? (deepened)
  A: A text field is analyzed at index time (it stored "fox"); term does NOT analyze
     its input, so it looks up the raw "Foxes" and misses silently. Use match (which
     analyzes) on text; reserve term for keyword/numeric/date. Almost every field
     wants BOTH a text and a keyword via a multi-field.
- Q: Query context vs filter context — why does it matter? (deepened)
  A: Query context computes a BM25 score (the relevance match); filter context is a
     yes/no boolean with no score, so it's cacheable in the node query cache and
     reused. Put date ranges / status flags / tenant ids in a filter — it skips
     scoring AND gets cached.
- Q: Do search and aggregations use the same structure? (deepened)
  A: No. Search reads the INVERTED index (term → docs); aggregations and sorts read
     DOC_VALUES (columnar doc → value). A keyword has doc_values (aggregates
     cheaply); aggregating a text field forces FIELDDATA (un-invert into heap) — a
     heap bomb now caught by a circuit breaker.

## Day 29b — Elasticsearch: Shards, Segments & Cluster Health
- Q: What is a shard, and why can't you change the primary shard count of a live
     index?
  A: An index is N primary shards (fixed at creation), each literally one Lucene
     index (its own segments + translog); a replica is a full copy for HA/read
     scaling. Routing is hash(routing) % num_primary_shards, so changing N remaps
     almost every doc — you add replicas live but resize via _split/_shrink/reindex.
- Q: Why is ES "near-real-time," and how does a GET differ from a SEARCH before a
     refresh?
  A: A write is durable in the translog immediately but only SEARCHABLE after the
     next REFRESH (~1s) turns the buffer into an immutable segment. A GET by _id
     reads the buffer/translog and sees the write instantly; a SEARCH only sees
     refreshed segments. A FLUSH fsyncs the commit point and truncates the translog.
- Q: Index a document — what are the stages, and what if a replica vs the primary
     fails?
  A: Coordinating (hash routing % primaries → primary) → primary (apply, forward to
     in-sync replicas) → replica (apply, ack); the client is acked after all
     remaining in-sync replicas ack. A failed REPLICA is dropped from the in-sync
     set and the write STILL acks; a failed PRIMARY means the write is NOT acked —
     the master promotes a replica and the client retries.
- Q: Define cluster health and correct the "adding a node turns it yellow" myth.
  A: Green = all primaries AND replicas assigned; yellow = a replica unassigned;
     red = a primary unassigned (data unqueryable). Health depends on assignment,
     not node count — adding a node relocates shards but the source serves until the
     target initializes, so it stays green. Yellow = an unassigned replica (e.g. a
     single-node cluster with number_of_replicas ≥ 1).
- Q: Why is deep from/size pagination expensive, and what do you use instead?
  A: Query-then-fetch makes EVERY shard compute and return from+size hits so the
     coordinator can globally sort and slice — cost grows with `from`, not `size`
     (page 1000 × size 10 = 10,010 hits per shard). Use search_after or a
     Point-In-Time (PIT) instead.

## Day 24c — Skip List (the structure inside a Redis ZSET)
- Q: What is a skip list, in one line, and what does it buy over a linked list?
  A: An ordered linked list with geometric EXPRESS LANES on top: search sprints
     along a high sparse lane and drops a level when it would overshoot, reaching
     the target in ~O(log n) EXPECTED hops instead of O(n) — while the sorted
     bottom lane keeps RANGE scans cheap.
- Q: What sets a node's height, and why does that matter?
  A: A coin flip at insert (p=0.5, keep promoting on heads). Heights are random,
     so there's NO global rebalance — inserts are local pointer-splices, which is
     simpler to make concurrent/lock-friendly than tree rotations (why Redis and
     LSM memtables use it).
- Q: Worst-case or expected O(log n)? (the misconception)
  A: EXPECTED. The bound relies on random heights, with exponentially unlikely
     bad cases — unlike a balanced BST/B-tree's worst-case O(log n). Say
     "expected O(log n)."
- Q: What can it do that a hash table can't, and how does a ZSET use both?
  A: Ordered access — rank, min/max, next-key, and ZRANGEBYSCORE range scans. A
     Redis ZSET keeps a hash (member→score, O(1)) AND the skip list (ordered by
     (score, member) for rank/range) in sync.
- Q: When would you reach for something else?
  A: Point lookups only → hash table (O(1)); hard worst-case guarantees → balanced
     tree; on-disk data → B+ tree (matches a page). Skip lists are a RAM structure.
