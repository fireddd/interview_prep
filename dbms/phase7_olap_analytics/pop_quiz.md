# Pop Quiz — Databases, Phase 7: OLAP & Analytics

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech olap`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## OLTP vs OLAP — `day_30_olap_vs_oltp.py`
1. Give the one-sentence contrast between what OLTP answers and what OLAP answers.
2. Across workload, query shape, storage layout, latency, and rows touched — how do OLTP and OLAP differ?
3. Why is running a big `GROUP BY` on your Postgres primary the wrong move — what class of system do you reach for and WHY?
4. Why is a ROW store the wrong physical shape for an analytical scan?
5. What is a STAR SCHEMA, and why does analytics DENORMALIZE (the opposite of OLTP's 3NF)?
6. Name the modern OLAP landscape by CATEGORY (not just logos) — the five buckets.
7. ETL vs ELT — what's the difference and why did the industry move to ELT?
8. Walk the decision: given a workload, how do you pick between OLTP / cloud warehouse / federated query engine / real-time OLAP?
9. THE pathology: beyond being slow itself, why does a big analytical scan run on your OLTP primary hurt the POINT LOOKUPS that share the box?
10. The misconception "columnar is always faster" — when is a ROW store actually the right choice?

## Columnar Storage — `day_31_columnar_storage.py`
1. What is the headline win of a column store, and roughly what fraction of bytes does it read for a 3-column query on a 200-column table?
2. Why does a COLUMN compress well when a ROW doesn't — name the encodings and when each fits.
3. Sketch the Parquet/ORC on-disk anatomy: name row group, column chunk, and what the footer holds.
4. What is DATA SKIPPING / predicate pushdown via zone maps, and what makes it effective vs useless?
5. What is VECTORIZED execution and why does the columnar layout enable it?
6. The three wins STACK — name them and give the combined effect.
7. Why does sorting/clustering on the filter column matter so much for pruning?
8. A dictionary-encoded column: what exactly is stored, and when does RLE beat it?
9. Below the column chunk Parquet has one more unit, and there's a row-group SIZING rule — what's the PAGE, and why size row groups at ~128MB/~1M rows (what breaks when they're tiny)?
10. Distinguish PROJECTION pushdown from PREDICATE pushdown — they are two separate wins.
11. Misconception: "Parquet is fast because it's compressed." What's the real reason, and when does compression alone buy you nothing?
12. Why is updating a single row in a Parquet file a whole-file (or whole-row-group) rewrite?
13. How does Parquet keep a NESTED/repeated field columnar — what are repetition and definition levels for?

## Hive & the Metastore — `day_32_hive_metastore.py`
1. What was Hive originally, and what is its ONE lasting contribution today?
2. What does the Hive Metastore actually store, and why does decoupling it from the engine matter?
3. What is PARTITIONING, how does partition pruning work, and what's the over-partitioning failure mode?
4. Partitioning vs bucketing — what's each for?
5. Schema-on-read vs schema-on-write — what's the practical consequence of each?
6. MANAGED vs EXTERNAL tables — what happens on DROP, and which do shared lakes default to and why?
7. What replaced the Hive-metastore directory model, and which of its gaps did they fix?
8. The metastore decouples FOUR independent choices in the lake stack — name them.
9. THE pathology: on a table with millions of partitions, what dominates query time, and why is `MSCK REPAIR TABLE` on a huge table an outage?
10. Hive directories have NO atomicity — what can a reader see mid-write, and how is that the exact reason Iceberg/Delta exist?
11. Misconception: "Hive is a query engine." Correct it.

## Trino / Presto — `day_33_trino_presto.py`
1. What is Trino/Presto in one sentence, and what does it notably NOT have?
2. Name the four architecture words (coordinator, worker, exchange, connector) and what each does.
3. How does a `GROUP BY` execute across the cluster (the partial/final pattern)?
4. Why is Trino INTERACTIVE where Hive is batch — and what's the price of that design?
5. What is FEDERATION and why is it the headline feature? Who runs it at scale and why?
6. What is PUSHDOWN, and why does pushdown support "vary by connector" matter?
7. When should you use Trino, and when should you NOT?
8. Broadcast join vs partitioned (hash) join in Trino — the difference, and why does the cost-based optimizer often choose badly on lake tables?
9. What is DYNAMIC FILTERING and how does it speed up a join against a big fact table?
10. THE pathology: a query dies at 90% with `EXCEEDED_LOCAL_MEMORY_LIMIT`. Why is "add more memory" usually the wrong fix, and what actually fixes it?
11. Why can one skewed join key make a single task the whole query's runtime, and what does Trino's lack of task-level retry by default (vs Spark) mean?
12. Misconception: "Trino is a database." Correct it.

## Cloud Warehouses — `day_34_cloud_warehouses.py`
1. What is the ONE idea behind the cloud-warehouse revolution, and what falls out of it?
2. What did the old coupled-MPP world (early Redshift/Teradata) get wrong that separation fixes?
3. What is CONCURRENCY ISOLATION and how does storage/compute separation deliver it?
4. Snowflake vs BigQuery pricing models — name each and the optimization instinct each rewards.
5. Give the one-liner + pricing for Snowflake, BigQuery, and Redshift.
6. On a bytes-scanned bill, name two query habits that blow up the cost and two that cut it.
7. What is micro-partition pruning, and how does it relate to Day 31's zone maps?
8. THE pathology: a warehouse bill 10x's overnight. Name three classic causes and the fix for each.
9. Misconception: "storage/compute separation means compute is free or instant." What does it actually cost?
10. What are zero-copy CLONE and TIME TRAVEL, and why are they cheap — what do they actually copy?
11. Redshift exposes DISTKEY and SORTKEY as manual knobs — what does each do, and what do Snowflake/BigQuery automate?

## HyperLogLog — `day_34b_hyperloglog_approx_count_distinct.py`
1. What algorithm do `APPROX_COUNT_DISTINCT` (BigQuery/Redshift/Presto) and Redis `PFCOUNT` all run, and what ONE question does it answer?
2. Why is `COUNT(DISTINCT)` O(n) memory (and a shuffle when distributed) while HyperLogLog is constant memory in one pass?
3. Why do LEADING ZEROS of a hash estimate a distinct count, and why keep m = 2^p of these estimators instead of one?
4. Give the estimator formula and say why the HARMONIC MEAN (not a plain average) and why keep the MAX rank per register.
5. What is the standard error in terms of m, and what does p=14 give you (error AND bytes)?
6. What is the small-range correction, when does it kick in, and why is it needed?
7. Why does MERGE = elementwise MAX = union, and what warehouse/Redis pattern does that mergeability enable?
8. When should you NOT use HyperLogLog — name the cases and what you'd use instead.
9. Misconception: "HLL stores a sample of the elements, so I can test membership or intersect two sketches." Correct it.

## Count-Min Sketch — `day_34c_count_min_sketch.py`
1. What does a Count-Min Sketch estimate, and how is that different from a HyperLogLog?
2. Describe add and estimate — and why does estimate take the MIN across rows?
3. Is the error one-sided or two-sided, and in which direction? What bounds it?
4. What do the width w and depth d each control?
5. Why can't a CMS tell you WHICH keys are the heavy hitters by itself, and what do you pair it with?
6. When should you NOT use a CMS?

## Real-Time OLAP & HTAP — `day_35_realtime_olap_htap.py`
1. What job does real-time OLAP do that a cloud warehouse can't — contrast latency AND freshness.
2. ClickHouse MergeTree: what are the sorting key, the SPARSE primary index, and the granule, and how do they skip reads?
3. What is ROLLUP / pre-aggregation at ingest, and what do you trade for the latency win?
4. What is HTAP, how does SingleStore implement it, and what's the honest catch?
5. Give the one-liner for ClickHouse, Druid/Pinot, and SingleStore.
6. Why are ClickHouse inserts batched and its updates weak — what workload is that the opposite of?
7. The decision: point-at-extreme-QPS / petabyte-batch / fresh-mixed-no-ETL / user-facing-sub-second — which engine for each?
8. THE pathology: why do "too many small parts/segments" collapse a real-time OLAP engine's p99, and what is ClickHouse's `Too many parts` write rejection protecting?
9. ClickHouse merges parts ASYNCHRONOUSLY in the background — what does that mean for a query that needs the fully-merged (deduplicated/collapsed) result, and what is `FINAL`?
10. Pinot's STAR-TREE index — what does it precompute, and how do STAR children let one structure answer many group-by combinations?
11. Pinot UPSERTS keep an in-memory primary-key → docId map. What two constraints does that impose?
12. In a Druid/Pinot HYBRID table (real-time + historical segments), what is the TIME BOUNDARY and what double-counting bug does it prevent?

## Lakehouse & Table Formats — `day_36_lakehouse_table_formats.py`
1. What is a "lakehouse" in one sentence — what does it bolt onto what?
2. List the gaps in Hive-style directory-as-table partitioning that table formats fix.
3. What is the core mechanism all three formats share (the snapshot log), and how does a commit work?
4. How do you get ACID with NO locks on object storage?
5. How does snapshot isolation prevent a reader from seeing an in-flight writer?
6. Why is schema evolution done by COLUMN ID rather than name?
7. Name the three formats, who built each, and the angle each optimized for.
8. Copy-on-write vs merge-on-read — the update tradeoff and which table each fits.
9. On S3 there was historically no atomic rename — so how do Iceberg/Delta make the commit atomic (catalog CAS / lock table / put-if-absent)?
10. Compare the METADATA SHAPE of the three: Delta's `_delta_log`, Iceberg's metadata→manifest-list→manifests tree, Hudi's record-level indexes.
11. THE pathology: small files + metadata bloat. What are the two problems, and why does VACUUM/expire-snapshots with a SHORT retention BREAK time travel and endanger a long-running reader?
12. Misconception: "time travel is free." What does keeping every snapshot cost, and what reclaims it?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## OLTP vs OLAP
1. OLTP answers "what is the state of ORDER #123 right now" (a point read/write on live data); OLAP answers "what was revenue by region by day for the last 2 years" (a wide scan + aggregate over history).
2. OLTP = many tiny txns/sec, point read/write by key, ROW-oriented storage, single-digit-ms online latency, touches 1..hundreds of rows. OLAP = few huge scans, scan + `GROUP BY` on columns, COLUMN-oriented storage, seconds-to-minutes batch latency, touches millions..billions of rows (but only a few of ~200 columns).
3. A `GROUP BY` over a billion rows on a row store must read every row (all columns) and melts the primary that also serves live traffic. It's a STORAGE-LAYOUT problem, not a "bigger box" problem — reach for a columnar OLAP engine (warehouse/lake) that reads only the referenced columns, compresses them, and vectorizes.
4. A row store keeps each row's columns physically together, so `SUM(amount)` drags all 195 unwanted columns off disk. A column store reads only `amount` — less I/O — and the homogeneous values compress (dictionary/RLE) and vectorize (SIMD).
5. A big central FACT table (one row per event/measure) surrounded by small DIMENSION tables (customer, product, date, region). You denormalize deliberately because the read pattern is "slice the facts by dimension attributes and aggregate a measure" — a star keeps dimensions flat for fewer joins (a snowflake normalizes them further).
6. Cloud warehouse (Snowflake/BigQuery/Redshift — managed columnar MPP, the default); federated query engine (Trino/Presto — compute with no storage, query in place); SQL-on-Hadoop + metastore (Hive); real-time/HTAP (ClickHouse/Druid/Pinot/SingleStore — sub-second on fresh data); lakehouse table formats (Iceberg/Delta/Hudi — ACID over object storage).
7. ETL = Extract, Transform in a separate engine, Load the clean result. ELT = Extract, Load raw into the warehouse, Transform in-warehouse with SQL. Cheap columnar compute made "load it all raw, transform with SQL" simpler than maintaining a separate transform tier.
8. Point access on live data with heavy writes -> stay OLTP (an OLAP engine buys nothing). Must join across several EXISTING stores without moving data -> federated query engine (Trino). Sub-second on fresh data -> real-time OLAP. Big batch scans over millions of rows (freshness can lag) -> cloud warehouse. Small analytical load with no scale pressure -> a read replica on the OLTP DB is fine.
9. The scan sweeps millions of pages through the shared BUFFER POOL / page cache, EVICTING the hot pages the point lookups depend on — so even index-hitting lookups now miss cache and go to disk, and the OLTP p99 spikes. It also burns I/O bandwidth, locks/latches, and a connection slot. The scan isn't just slow itself; it degrades the live traffic sharing the box — which is exactly why you move analytics off the primary (read replica or a columnar OLAP engine).
10. When the workload is POINT access on live data with heavy writes. Columnar only wins when you scan many rows but few columns; to fetch/update ORDER #123 a column store must stitch the row back from N separate column files (N reads), and its batched-insert/weak-update model is the wrong shape for many tiny writes. Small result sets, high write rates, and single-row lookups all favor a ROW store — columnar is faster for SCANS, not for everything.

## Columnar Storage
1. I/O: a scan reads only the PROJECTED columns. For a 200-column table and a 3-column query that's ~3/200 of the bytes — a storage-layout win, not a code win.
2. A row mixes an int, a string, a float (heterogeneous, hard to compress); a column is one type with repetition and low cardinality. DICTIONARY (few distinct values -> store them once + a small code per row); RLE (sorted/streaky data -> (value, run_length) pairs); DELTA/frame-of-reference (near-sorted ints like timestamps/ids -> store small deltas). Commonly 3-10x smaller.
3. ROW GROUP / STRIPE = a horizontal slice of ~1M rows stored together. COLUMN CHUNK = one column's values within a row group, encoded+compressed. FOOTER/METADATA = per-row-group, per-column statistics (min, max, count, nulls) — the zone map a reader uses to skip row groups.
4. The reader consults each row group's min/max stats and SKIPS any whose [min,max] can't satisfy the WHERE predicate — pruning blocks before reading them. It's effective when the data is SORTED/clustered on the filter column (tight, non-overlapping ranges); on unsorted data the ranges overlap and little gets skipped.
5. The engine processes a column as a contiguous array of one type in batches (~1024 values) through SIMD kernels with no per-row field extraction or virtual calls. The columnar layout stores the data AS the array the aggregate wants, so there's no per-row unpack.
6. Projection (read only referenced columns) x compression (fewer bytes per column) x data-skipping (skip non-matching row groups). They compound into the order-of-magnitude speedup a warehouse shows over a row store for analytics.
7. Zone-map pruning depends on tight, non-overlapping per-block [min,max] ranges. Sorting/clustering on the predicate column produces that; unsorted data gives overlapping ranges so almost nothing can be skipped. That's why warehouses expose CLUSTER BY / sort keys.
8. Dictionary encoding stores the distinct values once (the small dictionary) plus one small integer code per row — great when cardinality << rows. RLE wins on SORTED/streaky columns (few long runs); on shuffled/interleaved data RLE produces many tiny runs and loses.
9. A column chunk is split into PAGES (~1MB) — the smallest unit a reader decompresses, each with its own encoding + stats. Row groups are sized ~128MB / ~1M rows so each is a big sequential read that amortizes open/seek cost and holds enough rows for min/max stats to be selective. Tiny row groups (the "small files" trap) make the reader spend more time opening files and reading footers than scanning data, and per-group ranges get too coarse to prune.
10. PROJECTION pushdown = read only the COLUMN CHUNKS the query references (skip the other ~197 columns' bytes entirely). PREDICATE pushdown = use footer min/max to SKIP whole row groups a WHERE clause can't match. Projection cuts bytes by column count; predicate cuts bytes by row-group selectivity. They're orthogonal and multiply.
11. The real reason is the COLUMNAR LAYOUT: projection (read only referenced columns), min/max data-skipping, and vectorized execution. Compression is a secondary multiplier on top. Compression alone buys nothing when the query still reads every column of every row (no projection, no pruning) — you just decompress everything; a compressed ROW format would still drag all columns off disk. Layout, not compression, is the headline.
12. Parquet files are IMMUTABLE and columnar — a row's fields are scattered across per-column chunks, values are dictionary/RLE/delta-encoded and bit-packed, and stats are precomputed. You can't edit one value in place without decoding and re-encoding the affected column chunks/pages, so engines rewrite the whole file (or row group). This is exactly why table formats use copy-on-write (rewrite the file) or merge-on-read (write a delta) instead of an in-place UPDATE.
13. Nested/repeated fields (arrays, structs) are flattened to leaf columns; each leaf value stores a REPETITION LEVEL (at what nesting depth a new repeated element started) and a DEFINITION LEVEL (how many optional/repeated ancestors are actually present, which also encodes nulls at each level). Together they let the reader RECONSTRUCT the nested structure from a flat column while keeping each leaf stored columnarly — the Dremel encoding.

## Hive & the Metastore
1. Hive = "SQL over files in HDFS" (HiveQL compiled to MapReduce/Tez) — batch and now legacy for query execution. The lasting piece is the HIVE METASTORE: the shared table catalog that Trino, Spark, and Presto all read.
2. A relational DB (MySQL/Postgres) of METADATA: database/table names, column schema, storage location, file format + SerDe, and PARTITIONS (each = key values mapping to a directory). Decoupling it means many engines point at the SAME metastore and see the SAME tables — "what tables exist and where are their files" becomes a shared service.
3. Partitioning splits a table into key=value directories by a low-cardinality column (date, region). A query filtering that column PRUNES to only the matching directories — reading a day instead of a decade, the biggest lever in a lake query. Over-partitioning on a high-cardinality column (user_id) creates millions of tiny dirs and cripples the metastore (small-files / too-many-partitions problem).
4. Partitioning lays data in directories by a low-cardinality column so filters PRUNE directories. Bucketing hashes a column into a fixed number of files WITHIN a partition to co-locate equal keys (helps joins/sampling) but doesn't prune.
5. Schema-on-write (RDBMS): data must match the schema to be inserted — mismatches rejected at INSERT. Schema-on-read (Hive/lake): files are just bytes and the schema is applied at READ — cheap to ingest anything, but a schema/data mismatch is a SELECT-time surprise, not a write-time rejection.
6. DROP a MANAGED table and Hive deletes the data files too; DROP an EXTERNAL table and only the metadata goes (files survive). Shared lakes default to EXTERNAL so one team's DROP can't nuke another team's data.
7. Iceberg/Delta/Hudi — table-level metadata that tracks data files + stats + snapshots instead of listing directories. They fix partition explosion (slow directory listing at scale), lack of atomicity/isolation (torn writes), and unsafe name-based schema changes, and add ACID snapshots/time travel.
8. STORAGE (S3/HDFS/GCS), FILE FORMAT (Parquet/ORC/Avro/CSV), CATALOG (the metastore mapping table -> schema/location/partitions), and ENGINE (Hive/Trino/Spark/Presto). Because they're decoupled you can swap any one without the others, and many engines share one metastore over one set of files. The metastore is a CATALOG, not a data store — it holds metadata; the files hold the data.
9. PARTITION LISTING / metadata resolution. Planning must enumerate the matching partitions from the metastore (a MySQL/Postgres) and LIST their directories on object storage; at millions of partitions this planning time dominates the actual scan. `MSCK REPAIR TABLE` re-scans the ENTIRE directory tree to re-register partitions — on a huge table it's an O(objects) storm of LIST calls that can take hours and hammer the metastore, effectively an outage.
10. A reader listing the directory MID-WRITE can see a half-written partition — files a failed or in-flight job left behind — because "the table" is just "whatever files are in the dir right now." There's no atomic commit and no isolation. That torn-read/torn-write problem (plus slow listing and unsafe schema changes) is exactly why Iceberg/Delta/Hudi replace directories with a metadata snapshot that atomically names the file set.
11. Hive is legacy for query EXECUTION (HiveQL -> MapReduce/Tez, batch); interactive execution moved to Trino/Spark SQL. Its lasting piece is the METASTORE — a shared table catalog. People say "Hive table" but mean "files + Hive metastore," queried by another engine.

## Trino / Presto
1. A distributed SQL QUERY ENGINE with NO storage of its own — pure compute pointed at data living elsewhere (S3/HDFS, Postgres, Kafka, ...) via a CONNECTOR per source.
2. COORDINATOR: parses/plans SQL, breaks it into STAGES, schedules TASKS onto workers (one per cluster, the brain). WORKERS: execute tasks in parallel over SPLITS (a chunk of a source). EXCHANGE: how data moves between stages (e.g. repartition by GROUP BY key). CONNECTOR: the plugin that lists splits, reads rows, and can accept pushed-down predicates/projections/aggregates.
3. Workers compute a PARTIAL aggregate on their splits -> exchange by group key -> a FINAL stage MERGES the partials into the answer. SUM is associative so merging partials equals summing all rows once — the same combiner pattern as MapReduce but streamed in memory.
4. Trino runs a PIPELINED, IN-MEMORY, streaming model — stages pass data to the next as produced, nothing hits disk (seconds). Hive compiles to MapReduce and writes intermediate results to disk between stages (batch, minutes). The price: a query that exceeds cluster memory FAILS fast ("Query exceeded per-node memory limit") unless spill-to-disk is enabled.
5. One SQL query can JOIN a lake table (hive connector) with a Postgres table with a Kafka topic — querying data IN PLACE, no ETL/copy. Uber and Netflix run it as a shared query layer because it answers the question no single source could answer alone without building pipelines.
6. Pushdown asks the connector to apply filters/projections (and sometimes aggregates) AT THE SOURCE so fewer rows/columns cross the wire (push `WHERE region='US'` into Postgres -> it returns 1% of rows). Pushdown capability varies by connector, which is often the difference between a 2-second and a 2-minute federated query.
7. USE for interactive/ad-hoc analytics over a data lake, federating across multiple stores, and as a shared query layer many teams hit. NOT as a system of record (it stores nothing), for high-QPS point lookups (use OLTP), or for huge batch ETL that must survive mid-query failures (that's Spark's lane, though fault-tolerant execution now exists).
8. BROADCAST join ships the small side to every worker so the big side is never shuffled; PARTITIONED (hash) join repartitions BOTH sides by the join key across the network. Broadcast wins when one side is small. Trino's CBO often chooses badly because lake tables frequently have NO or stale statistics (raw Hive files), so it can't estimate sizes — it may broadcast something huge or hash-partition when broadcast was free. You fix it by collecting stats or hinting the join.
9. Dynamic filtering runs the build (small/dimension) side FIRST, collects the actual join-key values (or their min/max), and pushes them as a RUNTIME predicate into the probe-side scan — so the big fact table's connector skips splits/row-groups that can't match instead of scanning it all and joining afterward. It turns a full fact scan into a pruned one.
10. Trino pipelines everything IN MEMORY, so hash tables/buffers can exceed the per-node pool and get killed with `EXCEEDED_LOCAL_MEMORY_LIMIT` — often late (90%) because that's when the aggregate/join is largest. "More memory" only defers it and wastes cluster RAM; the real fixes are giving it STATISTICS and a PARTITIONED join (so no single node holds the whole build side), filtering/aggregating earlier, or enabling spill — shrink the working set, don't grow the box.
11. Hash partitioning sends each join/group key to one task; a hot key puts most rows on one task, and since a stage can't finish until its slowest task does, that straggler IS the runtime. Classic Trino has NO task-level retry — a worker dying or OOMing fails the WHOLE query (fail-fast), so a long federated query is fragile; that's why big fault-tolerant batch is Spark's lane (Trino's fault-tolerant execution exists but isn't the default).
12. Trino is a distributed SQL QUERY ENGINE, not a database — it stores NO data of its own and has no tables/durability/transactions; it's pure compute that reads data in place via connectors. Calling it a database misses that it's a system of QUERY, not a system of RECORD.

## Cloud Warehouses
1. SEPARATE storage from compute. Data sits in cheap object storage; compute is a stateless, elastic tier that resizes and auto-suspends in seconds. Both scale — and bill — independently, and everything else (concurrency isolation, elastic pricing) falls out of it.
2. Storage and compute were COUPLED on the same nodes: to store more data you added nodes and paid for compute you didn't need; to run a big query you couldn't borrow compute without moving data; resizing meant redistributing data — slow and disruptive.
3. Many compute clusters read the SAME data at once with NO contention — the ETL job, the BI dashboard, and the data scientist each get their own cluster over one shared storage layer. Separation makes compute stateless, so you spin up independent clusters instead of queuing on one.
4. Snowflake bills CREDITS = warehouse size x time running -> instinct: right-size the warehouse and let it AUTO-SUSPEND (you pay for the box being on). BigQuery bills BYTES SCANNED -> instinct: SELECT only needed columns and PARTITION/CLUSTER to prune (never `SELECT *`; a partition WHERE can cut the bill 100x).
5. Snowflake = storage (S3/GCS/Azure) + independent VIRTUAL WAREHOUSES, priced by credits (size x seconds), auto-suspend, cloud-agnostic. BigQuery = fully SERVERLESS (no clusters), Dremel execution, priced by bytes scanned (or reserved slots). Redshift = AWS MPP; RA3 + managed storage add separation, Spectrum queries S3; priced by provisioned nodes (or serverless RPUs).
6. Blow it up: `SELECT *` (reads every column) and scanning without a partition/cluster filter (reads every byte). Cut it: PROJECT only the columns you need (columnar), and PARTITION/CLUSTER on the filter column so pruning reads fewer bytes.
7. Data is stored as micro-partitions each carrying min/max on a clustering column; a range query reads only partitions whose [min,max] overlaps — the same zone-map idea as Day 31, but the warehouse MAINTAINS the min/max automatically (no manual index). Clustering/sorting on the filter column keeps pruning effective.
8. (1) A warehouse left running with NO auto-suspend bills 24/7 for idle time -> enable auto-suspend / right-size. (2) An UNPARTITIONED/unclustered table that every query full-scans -> partition/cluster on the filter column so pruning reads fewer bytes. (3) A DASHBOARD auto-refreshing every few seconds re-runs an expensive scan forever -> cache/materialize results or lengthen the refresh. The pricing model IS the architecture: on bytes-scanned every `SELECT *` is a line item; on credits every idle minute is.
9. Separation means storage and compute scale and BILL independently — not that compute is free. You still pay per second (credits) or per byte scanned; a big warehouse idle still bleeds money; and spinning compute up isn't instant — there's cold-start/resume latency and the first queries may miss the local cache. "Elastic" is not "free" or "zero-latency."
10. ZERO-COPY CLONE makes a new table that shares the SAME immutable underlying files via metadata pointers — no data copied, so it's instant and cheap; later writes to either side create new files (copy-on-write). TIME TRAVEL is the same idea across versions: query AS OF an older snapshot by pointing at the file set that version named. Both are cheap because the data files are immutable and only METADATA (pointers) is created.
11. DISTKEY controls how rows are DISTRIBUTED across nodes (co-locate join keys so a join needs no redistribution); SORTKEY controls the on-disk SORT order within a node (so zone-map min/max pruning works — Day 31). They're manual knobs a wrong choice makes slow. Snowflake (automatic clustering over micro-partitions) and BigQuery (partition + cluster, serverless) largely AUTOMATE both.

## HyperLogLog
1. HyperLogLog. It answers exactly ONE question: approximately how many DISTINCT values (cardinality). `APPROX_COUNT_DISTINCT`, `HLL_COUNT.*`, and Redis `PFADD`/`PFCOUNT`/`PFMERGE` are all HLL.
2. `COUNT(DISTINCT)` must REMEMBER every value to know if the next is new — a hash set = O(n) memory, and distributed it forces a shuffle to collect all keys on one node to dedup. HLL never stores values: it hashes each into one of m fixed registers and estimates from those m small numbers — constant memory, one pass, no shuffle.
3. A uniform hash starts with k zeros with probability 2^-k, so among N distinct hashes you first see a k-zero prefix around every 2^k values; the longest leading-zero run ~ log2(N). One counter (Flajolet-Martin) is wildly noisy (a single lucky hash is 2x off), so HLL uses the first p bits to pick one of m = 2^p registers and averages m independent estimators to cut the variance.
4. E = alpha_m * m^2 / sum_j(2^-register[j]). The HARMONIC mean is used because a plain mean is dominated by large-register outliers; the harmonic mean tames them. Keep the MAX rank per register so re-adding the same item (same hash -> same bucket, same rank) changes nothing — idempotent, which is exactly why no set of elements is needed to dedup.
5. Standard error ~= 1.04 / sqrt(m), m = 2^p. p=14 -> m=16384 -> ~0.81% error, and since the max rank on a 64-bit hash fits in 6 bits, 16384*6/8 = 12 KB of state — counting up to billions. Memory grows linearly in m; error shrinks only as sqrt(m).
6. LINEAR COUNTING: when the raw estimate E <= 2.5*m and some registers are still empty (V > 0), return m*ln(m/V) instead. It kicks in at small cardinalities (few distinct items -> many empty registers), where the raw HLL formula is biased and reads high; counting by empty buckets is far more accurate there.
7. Two sketches over different streams combine by taking the elementwise MAX of their register arrays — that's exactly the sketch you'd have built feeding both streams into one, so it estimates the cardinality of the UNION. It enables per-shard / per-day pre-aggregation: store one sketch per day and `HLL_COUNT.MERGE` / `PFMERGE` an arbitrary range later with no raw re-scan and no key shuffle.
8. NOT when you need the EXACT count (billing/audit/exact threshold -> `COUNT(DISTINCT)`/a set); NOT for small cardinalities (a plain set is exact and smaller than 12 KB); NOT when you need the actual members or membership ("is X in the set?" -> a set, or a Bloom filter); NOT for INTERSECTIONS (HLL merges unions exactly, but inclusion-exclusion on two ~1% estimates blows up — use Theta/KMV sketches or exact methods).
9. Wrong: HLL stores NO elements — only m small max-rank counters — so it cannot test membership (that's a Bloom filter) and cannot recover any value. And UNION merges exactly (elementwise max) but INTERSECTION does not: |A ∩ B| via inclusion-exclusion subtracts two ~1%-error numbers and the relative error on the (often small) result explodes. HLL answers one question — approximately how many distinct — and unions of it.

## Count-Min Sketch
1. It estimates the FREQUENCY (count) of each key in fixed memory. HyperLogLog estimates the number of DISTINCT keys (cardinality) — a different question. Both use fixed memory independent of the number of distinct keys and both are mergeable.
2. add(key): for each of the d rows, bump the counter at `h_i(key) % w`. estimate(key): take the MIN over the d rows of that key's counters. Each row is a hash table where OTHER keys collide onto yours and only ADD, so every row over-counts; the MIN picks the least collision-polluted counter — the tightest safe estimate.
3. ONE-SIDED — CMS never under-counts, only over-counts (collisions can only add). So `estimate >= true` is a hard guarantee, and the overshoot is bounded by epsilon*N with probability >= 1 - delta (not unbounded, not two-sided).
4. Width w = ceil(e/epsilon) controls the SIZE of the error (overshoot <= epsilon*N); depth d = ceil(ln(1/delta)) controls the CONFIDENCE that the bound holds. More columns => tighter; more rows => more certain.
5. A CMS stores no keys, only counters — you can query a key you supply but can't enumerate keys. To find WHICH keys are hot, pair it with a small heap / space-saving structure tracking candidate keys, then query each candidate's estimate.
6. NOT for exact counts (billing), NOT for precise counts of RARE keys (hot-key collisions dominate a cold key's tiny estimate — worst relative error there), and NOT when you need the keys themselves. Merge = elementwise SUM, so per-shard sketches roll up.

## Real-Time OLAP & HTAP
1. Real-time OLAP answers a USER-FACING query in MILLISECONDS on data that's SECONDS old (10k dashboard queries/sec at p99 < 100ms). A cloud warehouse answers the ANALYST'S query in seconds-to-minutes on data that's minutes-to-hours old. Different job: user-facing analytics vs batch reporting.
2. Data is kept SORTED by a sorting key. The primary index is SPARSE — one mark per GRANULE (~8192 rows), storing the sort-key value at the granule's start, not one entry per row. A range query binary-searches the marks and reads only the tiny contiguous band of granules that overlap the range.
3. AGGREGATE events AT INGEST into per-bucket/per-dimension summed rows (e.g. count/sum per minute per region), so dashboard queries are a single lookup instead of scanning millions of raw events (sub-ms). You lose the ability to ask questions the rollup didn't anticipate and lose raw-event drill-down, and you must pick the granularity up front.
4. HTAP = Hybrid Transactional/Analytical Processing: run OLTP + OLAP on ONE system on fresh data instead of OLTP DB + nightly ETL + separate warehouse. SingleStore does it with an in-memory ROWSTORE (point ops) + a disk COLUMNSTORE (scans) under one SQL surface, routing each query. Win: no ETL lag, one copy. Catch: tuning one system for two opposite workloads is hard and rarely beats a specialized OLTP or warehouse at that workload's extreme.
5. ClickHouse = column store built for speed (MergeTree: sorted storage, sparse index, background merges, heavy vectorization; batch inserts, weak updates). Druid/Pinot = segment-based real-time OLAP (Kafka ingest, optional rollup, bitmap indexes, thousands of concurrent sub-second queries). SingleStore = distributed HTAP (in-memory rowstore + disk columnstore in one system).
6. MergeTree writes immutable sorted parts merged in the background (LSM-like), so a single-row insert or an UPDATE/DELETE (mutation) is expensive — inserts should be BATCHED. That's the exact opposite of an OLTP system, which is built for many tiny single-row writes/updates.
7. Point at extreme QPS -> specialized OLTP (Postgres/DynamoDB). Petabyte batch -> specialized warehouse (Snowflake/BigQuery). Fresh MIXED workload without ETL -> HTAP (SingleStore). User-facing sub-second analytics -> real-time OLAP (Druid/Pinot/ClickHouse).
8. These engines write immutable sorted PARTS/SEGMENTS merged in the BACKGROUND. Many tiny inserts create thousands of small parts; a query must open/plan/scan all of them, so p99 collapses (and merges fall behind, compounding it) even at a FIXED row count — segment count, not row count, drives latency. ClickHouse's `Too many parts` is a HARD WRITE REJECTION (`parts_to_throw_insert`, ~3000 active parts) that stops you creating parts faster than merges can fold them — forcing you to BATCH inserts (the opposite of OLTP's many tiny writes).
9. Merges happen eventually, so at query time you may still see un-merged rows — ReplacingMergeTree hasn't yet collapsed duplicate versions, AggregatingMergeTree hasn't combined rows. `FINAL` forces the merge logic AT QUERY TIME to return the fully-reconciled (deduplicated/aggregated) result — correct but expensive (it does the merge work per query), so you design to avoid needing it on the hot path (or re-aggregate with GROUP BY).
10. A star-tree PRE-AGGREGATES along dimensions inside a segment: each tree level splits on one dimension and every node stores the pre-aggregated metric for its subtree, plus a special STAR child that aggregates ACROSS (drops) that dimension's values. A query follows the real child for each dimension it filters on and the STAR child for each dimension it doesn't, landing on ONE node with the exact pre-aggregated answer — no row scan. It sits ALONGSIDE the raw rows (unlike a rollup that replaces them), trading storage for near-O(1) answers.
11. Pinot keeps an in-memory primary-key -> docId map pointing at each key's latest row. Constraints: (1) all records with the same PK must land in the same partition, so the table MUST be Kafka-partitioned BY the primary key (else the map needs cross-server coordination); and (2) the map lives in RAM and grows with the number of DISTINCT KEYS, so it's a MEMORY bound — an unbounded key space OOMs the server.
12. Real-time (fresh, streaming) segments and offline/historical (sealed, batch) segments overlap near the ingest frontier. The TIME BOUNDARY is the offline table's max covered timestamp: the broker reads offline segments up to the boundary and realtime segments strictly AFTER it, then merges — so a row present in both (during the handoff) is counted exactly ONCE. Without it you'd double-count the overlap.

## Lakehouse & Table Formats
1. It takes the cheap open object storage of a data LAKE and bolts on the guarantees of a data WAREHOUSE — ACID, snapshot isolation, time travel, safe schema evolution — via a METADATA LAYER over the Parquet files.
2. NO atomicity (a job that dies mid-write leaves a torn table), NO isolation (a reader listing the dir mid-write sees partial data), SLOW metadata (listing millions of partitions/files on S3), UNSAFE schema changes (name-based rename silently mismatches old files), and no time travel/rollback/reliable upserts.
3. The table = a LOG OF SNAPSHOTS; each snapshot explicitly names the set of data files (+ per-file stats) that ARE the table at that version. A COMMIT creates new data files, then ATOMICALLY swaps the metadata pointer to a new snapshot that includes them. Atomicity, isolation, time travel, and rollback all fall out of that one design.
4. OPTIMISTIC CONCURRENCY: a writer commits against the base snapshot it read; if someone else committed first the base has MOVED, so the commit is rejected and the writer re-reads and retries. The atomic pointer swap (CAS / atomic create/rename) is the only primitive needed — no locks on S3.
5. Readers pin a snapshot, which is immutable and lists a fixed file set. A concurrent writer's in-flight files aren't in that snapshot and only become visible after its commit swaps the pointer — so the pinned reader never sees a torn/partial write.
6. Old data files reference a stable COLUMN ID, not the name. Renaming/dropping/reordering by ID can't silently mismatch data in existing files — the Hive name-based failure mode where a rename makes old files silently misread.
7. ICEBERG (Netflix, now Apache): engine-agnostic, hidden partitioning (partition transforms in metadata, so partitioning can EVOLVE), manifest-tree metadata; the momentum leader. DELTA (Databricks, now Linux Foundation): `_delta_log` of JSON commit actions + Parquet checkpoints, tightest Spark integration, MERGE/time travel/OPTIMIZE-Z-ORDER. HUDI (Uber, Apache): built for UPSERTS and incremental/CDC pulls, record-level indexes.
8. COPY-ON-WRITE rewrites the affected data files on update -> reads are fast (no merge), writes expensive; good for read-heavy tables. MERGE-ON-READ writes a small delete/delta file and reads MERGE base + deltas on the fly (background compaction folds them in) -> writes cheap/low-latency, reads pay a merge cost; good for write/CDC-heavy tables.
9. The commit is a single ATOMIC operation. Iceberg does a compare-and-swap of the CATALOG pointer (Hive/REST/Glue/Nessie) from metadata vN to vN+1 — the catalog arbitrates; Delta does an atomic put-if-absent CREATE of `_delta_log/N+1.json`. Because S3 historically lacked atomic rename / conditional writes, Delta-on-S3 needed a DynamoDB lock table / commit coordinator until S3 conditional writes shipped (2024); ADLS/GCS had the primitive natively.
10. DELTA: a flat ORDERED LOG of JSON commit actions (add/remove/metaData) + periodic Parquet checkpoints — simple, replay-to-fold, tight Spark fit. ICEBERG: a metadata TREE — table metadata -> snapshot -> manifest LIST -> manifests -> data files, each with stats — scales pruning and enables hidden partitioning + partition evolution. HUDI: a TIMELINE of instants plus RECORD-LEVEL indexes (key -> file group) — optimized for fast UPSERTS/CDC. Log vs tree vs timeline+index reflects each's original goal.
11. Small files: thousands of tiny data files make reads spend more time LISTing/opening than scanning (OPTIMIZE/compaction fixes it). Metadata bloat: every commit/snapshot accumulates metadata + old data files, slowing planning and costing storage. VACUUM / expire-snapshots reclaims by DELETING files no live snapshot references — but with a retention shorter than your time-travel window it deletes files older snapshots still point to (breaking time travel) AND files a long-running reader pinned to an old snapshot is still reading (breaking that reader). Retention must exceed both.
12. Time travel isn't free: every retained snapshot keeps its data files alive, so storage grows with history and metadata planning slows. You reclaim it with VACUUM / expire-snapshots — which is precisely why it trades off against how far back you can travel. "Keep everything forever" is a real bill.
