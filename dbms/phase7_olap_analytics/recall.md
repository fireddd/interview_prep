# Recall — Phase 7: OLAP & Analytics

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase7_olap_analytics`.

## Day 30 — OLAP vs OLTP
- Q: Contrast the OLTP and OLAP query SHAPES and why they need different engines.
  A: OLTP = many tiny point read/writes by key, touching 1..hundreds of rows and
     whole rows, single-digit ms, online (row store: Postgres). OLAP = few huge
     scan+GROUP BY queries over millions..billions of rows but only 3-5 of 200
     columns, seconds..minutes, offline (column store: warehouse). It's a
     STORAGE-LAYOUT difference, so it needs a different CLASS of engine — not a
     bigger OLTP box.
- Q: Why is a row store the wrong shape for a `SUM(amount)` over a billion rows?
  A: A row store keeps each row's columns physically together, so scanning
     `amount` drags along the other 195 columns you didn't ask for. A column store
     reads ONLY `amount`: far less I/O, and homogeneous column values compress
     (dictionary/RLE) and vectorize (SIMD over a run of ints).
- Q: What is a star schema and why does analytics deliberately denormalize?
  A: A big central FACT table (one row per event/measure: a sale, a click)
     surrounded by small flat DIMENSION tables (customer, product, date) you slice
     by. You denormalize on purpose — the opposite of OLTP's 3NF — because the read
     pattern is "slice the facts by dimension attributes and aggregate a measure,"
     so flat dimensions mean fewer joins.
- Q: Answer "why not just Postgres?" by naming the deciding attribute for each
     engine class.
  A: Point access + live writes -> stay OLTP; big batch scans -> cloud warehouse;
     federate across existing stores without copying -> query engine (Trino); sub-
     second on fresh user-facing data -> real-time OLAP. Say the reason, not the
     logo. (ELT — load raw, transform in-warehouse — largely replaced ETL because
     cheap columnar compute made a separate transform tier unnecessary.)

- Q: Why does a big analytical scan on the OLTP primary hurt the POINT lookups,
     not just run slowly itself?
  A: The scan sweeps millions of pages through the shared BUFFER POOL, evicting the
     hot pages the point lookups depend on — so index lookups start missing cache
     and hit disk and OLTP p99 spikes; it also contends for I/O, locks, and
     connection slots. It degrades the live traffic sharing the box, which is why
     analytics moves to a read replica or a columnar OLAP engine.
- Q: "Columnar is always faster" — when is that wrong?
  A: For point access on live data with heavy writes. Columnar wins on scans of
     many rows / few columns; a single-row fetch/update makes a column store stitch
     the row back from N separate column files, and its batched-insert/weak-update
     model is wrong for many tiny writes. Small results, high write rates, and
     single-row lookups favor a ROW store — columnar is faster for SCANS, not all.

## Day 31 — Columnar Storage & File Formats
- Q: What is a column store's headline win, and roughly how big is it?
  A: I/O from PROJECTION: a scan reads only the referenced columns. For a
     200-column table and a 3-column query that's ~3/200 of the bytes — a storage-
     layout win, not a code win.
- Q: Why does a column compress when a row doesn't, and name the encodings.
  A: A row mixes types (int, string, float) — heterogeneous, hard to compress. A
     column is one type with repetition/low cardinality: DICTIONARY (few distinct
     values -> codes), RLE (sorted/streaky runs), DELTA/frame-of-reference (near-
     sorted ids/timestamps). Commonly 3-10x smaller -> proportionally less I/O
     again.
- Q: What is a zone map / data skipping, and what makes it effective?
  A: Parquet/ORC store row groups (horizontal slices) whose footer holds per-
     column min/max/count stats. A reader uses those min/max ZONE MAPS to SKIP a
     whole row group a WHERE predicate can't match (predicate pushdown). Sorting/
     clustering on the filter column is what keeps ranges tight — unsorted data
     gives overlapping [min,max] and little skipping.
- Q: How do the columnar wins compound?
  A: Projection × compression × data-skipping stack: read only the needed columns,
     each compressed, and only in the row groups that survive pruning — compounding
     into the order-of-magnitude speedup a warehouse shows over a row store.
     Vectorized execution adds SIMD batch kernels over the contiguous column array.

- Q: Parquet anatomy below the column chunk, and how big should a row group be?
  A: A column chunk splits into PAGES (~1MB, the decompression unit, each with its
     own stats). Row groups are ~128MB/~1M rows so each is a big sequential read
     that amortizes seek cost and holds enough rows for min/max to be selective.
     Tiny row groups (the small-files trap) mean more time opening files/reading
     footers than scanning, and ranges too coarse to prune.
- Q: Projection pushdown vs predicate pushdown — two distinct wins?
  A: PROJECTION = read only the column chunks you reference (skip other columns'
     bytes). PREDICATE = use footer min/max to skip whole row groups a WHERE can't
     match. Orthogonal — one cuts bytes by column count, the other by row-group
     selectivity — and they multiply.
- Q: Why is "Parquet is fast because it's compressed" wrong, and why is a Parquet
     UPDATE a whole-file rewrite?
  A: The real win is the columnar LAYOUT (projection + min/max skipping +
     vectorization); compression is a secondary multiplier that buys nothing if you
     still read every column of every row. And files are immutable and encoded, so
     editing one value means re-encoding the affected chunks/pages — engines rewrite
     the whole file (copy-on-write) or write a delta (merge-on-read).

## Day 32 — Hive & the Metastore
- Q: Hive is legacy for execution — what is its lasting contribution and why?
  A: The HIVE METASTORE: a relational catalog (usually MySQL/Postgres) of table
     schema, storage location, file format, and PARTITIONS. It DECOUPLES the
     catalog from the engine, so Trino, Spark, Presto, and Hive can all point at
     the same metastore and see the same tables — "what tables exist and where"
     became a shared service.
- Q: What is partition pruning and how does over-partitioning backfire?
  A: Partitioning lays data out in key=value directories by a low-cardinality
     column (date, region); a query filtering that column PRUNES to only the
     matching dirs — the biggest lever in a lake query. Over-partitioning on a
     high-cardinality column (user_id) creates millions of tiny dirs and cripples
     the metastore.
- Q: Contrast schema-on-read vs schema-on-write and the consequence.
  A: An RDBMS is schema-on-WRITE: data must match the schema to be inserted. Hive/
     lake is schema-on-READ: files are just bytes and the metastore schema is
     applied at read time — cheap to ingest anything, but a schema/data mismatch
     surfaces at SELECT, not as a write-time rejection.
- Q: What's the difference between a MANAGED and an EXTERNAL table on DROP?
  A: Dropping a MANAGED table deletes the data files too; dropping an EXTERNAL
     table removes only the catalog metadata (files survive). Shared lakes default
     to EXTERNAL so one team's DROP can't nuke another team's data.

- Q: The metastore decouples FOUR choices — name them — and what is the
     partition-listing pathology?
  A: Storage / file format / catalog / engine (swap any independently; many engines
     share one catalog over one file set — the metastore is a CATALOG, not a data
     store). Pathology: at millions of partitions, planning must enumerate
     partitions and LIST directories, so planning time dominates the scan; `MSCK
     REPAIR TABLE` re-scans the whole tree (an O(objects) LIST storm) and can take
     hours — effectively an outage.
- Q: How does Hive's lack of atomicity justify Iceberg/Delta's existence?
  A: "The table" is whatever files are in the directory now, so a reader mid-write
     sees a half-written partition (torn read) and a failed job leaves torn state —
     no atomic commit, no isolation. Table formats replace directories with a
     metadata snapshot that atomically NAMES the file set, fixing exactly that
     (plus slow listing and unsafe schema changes).

## Day 33 — Trino / Presto
- Q: What is Trino and what does it NOT have?
  A: A distributed SQL QUERY ENGINE with NO storage of its own — pure compute
     pointed at data living elsewhere (S3/HDFS via the Hive metastore, Postgres,
     Cassandra, Kafka, Elasticsearch) through a CONNECTOR per source. You bring the
     data; Trino brings the SQL and the parallelism.
- Q: Describe how a GROUP BY runs across the architecture (coordinator, workers,
     exchange).
  A: The COORDINATOR plans SQL into STAGES and schedules TASKS over SPLITS onto
     WORKERS. Workers PARTIAL-aggregate their splits independently; an EXCHANGE
     repartitions by the group key; a FINAL stage MERGES the partials. Same partial/
     final pattern as a MapReduce combiner, but streamed.
- Q: Why is Trino interactive where Hive is batch, and what's the price?
  A: Trino's execution is PIPELINED and IN-MEMORY — stages stream data to the next
     as produced, nothing hits disk between stages (unlike Hive writing
     intermediate results to disk). The price: a query exceeding cluster memory
     FAILS fast ("exceeded per-node memory limit") unless spill-to-disk is enabled.
- Q: What is pushdown and why does it decide whether a federated query is fast?
  A: Trino asks a connector to apply filters/projections (sometimes aggregates) AT
     THE SOURCE so fewer rows/columns cross the wire (push `WHERE region='US'` into
     Postgres -> it returns 1% of rows). Pushdown support VARIES by connector — that
     variance is often the difference between a 2s and a 2min federated query.

- Q: Broadcast vs partitioned join in Trino, and why does the CBO misfire on lake
     data?
  A: Broadcast ships the small side to every worker (big side never shuffled);
     partitioned/hash repartitions BOTH sides by key over the network. Broadcast
     wins when one side is small. On raw lake files there are often no/stale stats,
     so the CBO can't size inputs and picks wrong — broadcasting something huge, or
     hash-partitioning when broadcast was free.
- Q: A Trino query dies at 90% with EXCEEDED_LOCAL_MEMORY_LIMIT — why isn't "more
     memory" the fix, and what is?
  A: It pipelines in memory, so hash tables/buffers exceed the per-node pool, often
     late (the join/aggregate is largest). More memory only defers it and wastes
     RAM; fix with STATS + a PARTITIONED join (no node holds the whole build side),
     earlier filtering/aggregation, or spill — shrink the working set.
- Q: Why can one skewed key be the whole runtime, and what does Trino's lack of
     task-level retry mean?
  A: Hash partitioning sends a hot key to one task; the stage waits on its slowest
     task, so that straggler IS the runtime. Classic Trino has no task-level retry
     — a dying/OOMing worker fails the WHOLE query (fail-fast), so long federated
     queries are fragile; fault-tolerant batch is Spark's lane.

## Day 34 — Cloud Warehouses
- Q: What is the one idea behind the cloud-warehouse revolution, and what falls
     out of it?
  A: SEPARATE storage from compute: data sits in cheap object storage; compute is a
     stateless elastic tier that resizes and auto-suspends in seconds. Both scale
     and BILL independently — and it gives CONCURRENCY ISOLATION: the ETL job, BI
     dashboard, and data scientist each get their own compute cluster over the
     SAME data with no contention.
- Q: Give the one-liner + pricing model for Snowflake vs BigQuery vs Redshift.
  A: SNOWFLAKE = storage + independent VIRTUAL WAREHOUSES, priced by CREDITS
     (size × time). BIGQUERY = SERVERLESS (no clusters to size), priced by BYTES
     SCANNED (or reserved slots). REDSHIFT = AWS MPP; RA3 adds separation, Spectrum
     federates to S3.
- Q: How does the pricing model change your optimization instinct?
  A: On Snowflake you pay for the box being ON, so right-size the warehouse and let
     it AUTO-SUSPEND (idle time is the leak). On BigQuery you pay per byte read, so
     PROJECT only needed columns and PARTITION/CLUSTER to prune — `SELECT *` is
     money on fire and a WHERE on a partition column can cut the bill 100x.
- Q: What is micro-partition pruning and how does it differ from Day 31's zone
     maps?
  A: Same zone-map idea — each micro-partition carries min/max on a clustering
     column, and a range predicate skips the ones that can't overlap. The
     difference: the warehouse maintains the min/max AUTOMATICALLY (no manual
     index); clustering/sorting on the filter column keeps pruning effective.

- Q: The runaway-bill pathology — three causes and fixes, and why "pricing IS
     architecture"?
  A: (1) No auto-suspend → the warehouse bills 24/7 idle → enable auto-suspend /
     right-size. (2) An unpartitioned table full-scanned → partition/cluster on the
     filter column. (3) A dashboard auto-refreshing every few seconds re-runs a huge
     scan → cache/materialize or slow the refresh. On bytes-scanned every `SELECT *`
     is a line item; on credits every idle minute is — pricing dictates how you
     optimize.
- Q: Why are zero-copy clone and time travel cheap, and what does "separation ≠
     free" mean?
  A: Data files are immutable, so a clone/time-travel version is just new METADATA
     pointers to the same files — no data copied, instant. Separation means storage
     and compute bill INDEPENDENTLY, not that compute is free: you still pay per
     second/byte, idle warehouses bleed, and resume has cold-start latency + a cold
     cache.

## Day 34b — HyperLogLog (approximate distinct count)
- Q: What does `APPROX_COUNT_DISTINCT` / Redis `PFCOUNT` actually do, and why is it
     cheaper than `COUNT(DISTINCT)`?
  A: It's HyperLogLog. `COUNT(DISTINCT)` must REMEMBER every value to dedup — O(n)
     memory (a hash set) and, distributed, a full shuffle of the keys. HLL hashes
     each value into one of m = 2^p fixed registers, keeps the max leading-zero
     rank per register, and estimates from those m small numbers — CONSTANT memory
     (~12 KB at p=14), one pass, no shuffle — for a ~1% error.
- Q: Why do leading zeros count anything, and why keep m of them?
  A: A uniform hash starts with k zeros with probability 2^-k, so among N distinct
     hashes you first see a k-zero prefix around every 2^k values; the max leading-
     zero run ~ log2(N). One counter is wildly noisy, so HLL buckets by the first p
     bits into m registers and takes the HARMONIC MEAN of their 2^rank estimates
     (E = alpha_m * m^2 / sum 2^-register), cutting variance to ~1.04/sqrt(m).
- Q: What is the accuracy knob, and the small-range correction?
  A: Standard error ~= 1.04/sqrt(m): p=12 -> 1.6%, p=14 -> 0.81% (Redis default,
     12 KB), p=16 -> 0.4%; memory grows linearly in m, error only as sqrt(m). When
     the raw estimate is small and some registers are still empty (V > 0), switch to
     LINEAR COUNTING m*ln(m/V) — the raw formula is biased when mostly empty.
- Q: Why is MERGE free, and what can HLL NOT do?
  A: Merge = elementwise MAX of registers = the UNION sketch exactly, so per-shard/
     per-day sketches combine with no re-scan and no key shuffle (`HLL_COUNT.MERGE`
     / `PFMERGE`) — the warehouse pre-aggregation trick. HLL stores NO elements, so
     no membership ("is X in the set?" -> Bloom filter) and no exact recovery; and
     UNION is exact-mergeable but INTERSECTION is not. Use it only where ~1-2% error
     is fine — never for billing/audit or small cardinalities (a set is exact +
     smaller).

## Day 34c — Count-Min Sketch (approximate frequencies)
- Q: What does a Count-Min Sketch estimate, and how does that differ from HLL?
  A: The FREQUENCY (count) of each key, in fixed memory. HLL counts DISTINCT items
     (cardinality); CMS counts how OFTEN each item appears. Both are fixed-memory
     and mergeable; they answer different streaming questions.
- Q: How does it work — add and estimate?
  A: A d×w counter grid + d hashes. add(key): bump one counter per row at
     h_i(key)%w. estimate(key): take the MIN across rows — the least
     collision-polluted counter, since other keys' counts collide onto yours.
- Q: Which direction is the error, and what bounds it?
  A: ONE-SIDED — CMS NEVER under-counts, only over-counts (collisions only ADD).
     Overshoot <= epsilon*N with prob >= 1-delta; width w=ceil(e/epsilon) sets
     error size, depth d=ceil(ln(1/delta)) sets confidence. (Misconception: it is
     NOT two-sided.)
- Q: Why can't a CMS tell you WHICH keys are hot?
  A: It stores no keys, only counters — you can query a key you supply but can't
     enumerate. Pair it with a small heap / space-saving structure to track
     candidate keys for heavy-hitter / top-K reporting.
- Q: When NOT to use it?
  A: Exact counts (billing), precise counts of RARE keys (hot-key collisions
     dominate a cold key's tiny estimate — worst relative error), or when you need
     the keys themselves. Merge = elementwise SUM (mergeable across shards).

## Day 35 — Real-Time OLAP & HTAP
- Q: How is real-time OLAP a different job from a cloud warehouse?
  A: A warehouse answers the ANALYST'S query in seconds-to-minutes on data
     minutes-to-hours old (throughput on big batch). Real-time OLAP answers a
     USER-FACING query in MILLISECONDS on data SECONDS old — 10,000 dashboard
     queries/sec at p99 < 100ms (Uber/LinkedIn use Pinot for exactly this).
- Q: How does ClickHouse's MergeTree make range scans on fresh data fast?
  A: Data is stored SORTED by a sorting key with a SPARSE primary index — one mark
     per ~8192-row GRANULE, not one entry per row. A range query binary-searches
     the marks and reads only the tiny band of granules that can overlap, then
     vectorizes hard. Inserts should be batched; updates are weak.
- Q: What does pre-aggregation / rollup at ingest trade?
  A: Aggregate events AT INGEST into per-bucket/per-dimension summed rows, so a
     dashboard query is a tiny lookup instead of scanning millions of raw events
     (Druid/Pinot). You trade flexibility for latency: you can only answer questions
     the rollup anticipated, lose raw-event drill-down, and must pick granularity
     up front.
- Q: What is HTAP (SingleStore) and its honest catch?
  A: One system with an in-memory ROWSTORE (fast point ops/OLTP) AND a disk
     COLUMNSTORE (fast scans/OLAP) under one SQL surface — serve transactions AND
     analytics on fresh data with no ETL lag or second copy. The catch: one system
     tuned for two opposite workloads rarely beats a specialized OLTP or warehouse
     at that workload's extreme.

- Q: Why do too many small parts/segments collapse p99, and what is ClickHouse's
     "Too many parts"?
  A: These engines write immutable parts merged in the background; many tiny inserts
     create thousands of parts the broker must open/scan, so p99 collapses at a
     FIXED row count (segment count, not row count, drives latency). ClickHouse's
     `Too many parts` is a HARD write rejection (~3000 active parts,
     parts_to_throw_insert) forcing you to BATCH inserts so merges keep up.
- Q: Why can a ClickHouse query still see duplicates, and what is FINAL?
  A: ReplacingMergeTree/AggregatingMergeTree dedup/rollup only as a SIDE EFFECT of
     an async background merge, so right after insert both versions are visible.
     `FINAL` forces the merge logic AT QUERY TIME for a deterministic reconciled
     result — correct but expensive, so avoid it on the hot path (or re-aggregate
     with GROUP BY).
- Q: What is Pinot's star-tree, and what two constraints do upserts impose?
  A: A star-tree is a pre-aggregation TREE inside a segment, ALONGSIDE the raw rows:
     filtered dimensions walk real children, unfiltered ones walk a STAR child
     (aggregated across that dimension), landing on one node with the exact answer
     — no scan, trading storage. Upserts keep an in-memory PK→docId map, so the
     table MUST be Kafka-partitioned by primary key (all versions on one server) and
     the map is a MEMORY bound (unbounded keys OOM the server).
- Q: What is the hybrid-table time boundary, and what bug does it prevent?
  A: A hybrid Pinot table has an offline (batch) and realtime (streaming) table that
     overlap near the ingest frontier. The broker computes a TIME BOUNDARY = the
     offline table's max covered time, reads offline up to it and realtime strictly
     after it, then merges — so an overlapping row is counted exactly ONCE (prevents
     double-counting during the handoff).

## Day 36 — Lakehouse & Table Formats
- Q: What does a lakehouse add to a data lake, and via what mechanism?
  A: Warehouse guarantees (ACID, snapshot isolation, time travel, safe schema
     evolution) on top of cheap object storage, via a METADATA LAYER over the
     Parquet files. The table = a LOG OF SNAPSHOTS, each explicitly listing its
     data files (+ stats); a commit creates new files then ATOMICALLY swaps a
     metadata pointer to a new snapshot.
- Q: How do atomicity, isolation, and time travel all fall out of one design?
  A: Because a commit is a single atomic pointer swap to an immutable snapshot: a
     failed write leaves the OLD snapshot intact (atomicity), readers pinned to the
     old snapshot never see in-flight files (isolation), and you can point at any
     past snapshot (time travel / rollback). Data files are never mutated.
- Q: How do you get ACID with no locks on object storage?
  A: OPTIMISTIC CONCURRENCY: a writer commits against the base snapshot it read;
     if a concurrent writer committed first, the base moved and the commit is
     REJECTED — the loser re-reads and retries. The atomic pointer swap + retry
     gives serializable commits without any lock on S3.
- Q: Why is schema evolution by column ID, and contrast copy-on-write vs
     merge-on-read.
  A: Old data files reference stable COLUMN IDs, not names, so rename/drop/reorder
     can't silently mismatch data (the Hive name-based failure mode). COPY-ON-WRITE
     rewrites the affected file on update (read-fast, write-heavy); MERGE-ON-READ
     writes a small delta and merges base+deltas at read (write-fast, reads pay a
     merge until compaction). Iceberg=Netflix/engine-agnostic, Delta=Databricks,
     Hudi=Uber/upserts.
- Q: With no atomic rename on S3, how is the commit made atomic?
  A: Iceberg CAS's the CATALOG pointer (Hive/REST/Glue) from metadata vN→vN+1;
     Delta does an atomic put-if-absent create of `N+1.json`. S3 lacked atomic
     rename / conditional writes, so Delta-on-S3 needed a DynamoDB lock table /
     commit coordinator until S3 conditional writes shipped (2024); ADLS/GCS had the
     primitive natively.
- Q: Contrast the three formats' metadata SHAPES.
  A: Delta = a flat ORDERED LOG of JSON actions + Parquet checkpoints (replay-to-
     fold, tight Spark fit); Iceberg = a metadata TREE (metadata→snapshot→manifest-
     list→manifests→files, stats-rich, hidden partitioning + partition evolution);
     Hudi = a TIMELINE of instants + RECORD-LEVEL indexes (upsert/CDC-first). Log vs
     tree vs timeline+index reflects each's original goal.
- Q: Why does VACUUM with a short retention break time travel, and is time travel
     free?
  A: VACUUM/expire-snapshots deletes files no CURRENT version references; with
     retention shorter than your time-travel window it deletes files older snapshots
     point to (time travel errors — files missing) AND files a long-running reader
     pinned to an old snapshot is still reading (that reader fails). Time travel
     isn't free — every retained snapshot keeps its files alive (storage + slower
     planning); VACUUM reclaims it, which is exactly the tradeoff against how far
     back you can travel.
