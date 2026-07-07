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
