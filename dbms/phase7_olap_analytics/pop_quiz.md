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

## Columnar Storage — `day_31_columnar_storage.py`
1. What is the headline win of a column store, and roughly what fraction of bytes does it read for a 3-column query on a 200-column table?
2. Why does a COLUMN compress well when a ROW doesn't — name the encodings and when each fits.
3. Sketch the Parquet/ORC on-disk anatomy: name row group, column chunk, and what the footer holds.
4. What is DATA SKIPPING / predicate pushdown via zone maps, and what makes it effective vs useless?
5. What is VECTORIZED execution and why does the columnar layout enable it?
6. The three wins STACK — name them and give the combined effect.
7. Why does sorting/clustering on the filter column matter so much for pruning?
8. A dictionary-encoded column: what exactly is stored, and when does RLE beat it?

## Hive & the Metastore — `day_32_hive_metastore.py`
1. What was Hive originally, and what is its ONE lasting contribution today?
2. What does the Hive Metastore actually store, and why does decoupling it from the engine matter?
3. What is PARTITIONING, how does partition pruning work, and what's the over-partitioning failure mode?
4. Partitioning vs bucketing — what's each for?
5. Schema-on-read vs schema-on-write — what's the practical consequence of each?
6. MANAGED vs EXTERNAL tables — what happens on DROP, and which do shared lakes default to and why?
7. What replaced the Hive-metastore directory model, and which of its gaps did they fix?

## Trino / Presto — `day_33_trino_presto.py`
1. What is Trino/Presto in one sentence, and what does it notably NOT have?
2. Name the four architecture words (coordinator, worker, exchange, connector) and what each does.
3. How does a `GROUP BY` execute across the cluster (the partial/final pattern)?
4. Why is Trino INTERACTIVE where Hive is batch — and what's the price of that design?
5. What is FEDERATION and why is it the headline feature? Who runs it at scale and why?
6. What is PUSHDOWN, and why does pushdown support "vary by connector" matter?
7. When should you use Trino, and when should you NOT?

## Cloud Warehouses — `day_34_cloud_warehouses.py`
1. What is the ONE idea behind the cloud-warehouse revolution, and what falls out of it?
2. What did the old coupled-MPP world (early Redshift/Teradata) get wrong that separation fixes?
3. What is CONCURRENCY ISOLATION and how does storage/compute separation deliver it?
4. Snowflake vs BigQuery pricing models — name each and the optimization instinct each rewards.
5. Give the one-liner + pricing for Snowflake, BigQuery, and Redshift.
6. On a bytes-scanned bill, name two query habits that blow up the cost and two that cut it.
7. What is micro-partition pruning, and how does it relate to Day 31's zone maps?

## Real-Time OLAP & HTAP — `day_35_realtime_olap_htap.py`
1. What job does real-time OLAP do that a cloud warehouse can't — contrast latency AND freshness.
2. ClickHouse MergeTree: what are the sorting key, the SPARSE primary index, and the granule, and how do they skip reads?
3. What is ROLLUP / pre-aggregation at ingest, and what do you trade for the latency win?
4. What is HTAP, how does SingleStore implement it, and what's the honest catch?
5. Give the one-liner for ClickHouse, Druid/Pinot, and SingleStore.
6. Why are ClickHouse inserts batched and its updates weak — what workload is that the opposite of?
7. The decision: point-at-extreme-QPS / petabyte-batch / fresh-mixed-no-ETL / user-facing-sub-second — which engine for each?

## Lakehouse & Table Formats — `day_36_lakehouse_table_formats.py`
1. What is a "lakehouse" in one sentence — what does it bolt onto what?
2. List the gaps in Hive-style directory-as-table partitioning that table formats fix.
3. What is the core mechanism all three formats share (the snapshot log), and how does a commit work?
4. How do you get ACID with NO locks on object storage?
5. How does snapshot isolation prevent a reader from seeing an in-flight writer?
6. Why is schema evolution done by COLUMN ID rather than name?
7. Name the three formats, who built each, and the angle each optimized for.
8. Copy-on-write vs merge-on-read — the update tradeoff and which table each fits.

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

## Columnar Storage
1. I/O: a scan reads only the PROJECTED columns. For a 200-column table and a 3-column query that's ~3/200 of the bytes — a storage-layout win, not a code win.
2. A row mixes an int, a string, a float (heterogeneous, hard to compress); a column is one type with repetition and low cardinality. DICTIONARY (few distinct values -> store them once + a small code per row); RLE (sorted/streaky data -> (value, run_length) pairs); DELTA/frame-of-reference (near-sorted ints like timestamps/ids -> store small deltas). Commonly 3-10x smaller.
3. ROW GROUP / STRIPE = a horizontal slice of ~1M rows stored together. COLUMN CHUNK = one column's values within a row group, encoded+compressed. FOOTER/METADATA = per-row-group, per-column statistics (min, max, count, nulls) — the zone map a reader uses to skip row groups.
4. The reader consults each row group's min/max stats and SKIPS any whose [min,max] can't satisfy the WHERE predicate — pruning blocks before reading them. It's effective when the data is SORTED/clustered on the filter column (tight, non-overlapping ranges); on unsorted data the ranges overlap and little gets skipped.
5. The engine processes a column as a contiguous array of one type in batches (~1024 values) through SIMD kernels with no per-row field extraction or virtual calls. The columnar layout stores the data AS the array the aggregate wants, so there's no per-row unpack.
6. Projection (read only referenced columns) x compression (fewer bytes per column) x data-skipping (skip non-matching row groups). They compound into the order-of-magnitude speedup a warehouse shows over a row store for analytics.
7. Zone-map pruning depends on tight, non-overlapping per-block [min,max] ranges. Sorting/clustering on the predicate column produces that; unsorted data gives overlapping ranges so almost nothing can be skipped. That's why warehouses expose CLUSTER BY / sort keys.
8. Dictionary encoding stores the distinct values once (the small dictionary) plus one small integer code per row — great when cardinality << rows. RLE wins on SORTED/streaky columns (few long runs); on shuffled/interleaved data RLE produces many tiny runs and loses.

## Hive & the Metastore
1. Hive = "SQL over files in HDFS" (HiveQL compiled to MapReduce/Tez) — batch and now legacy for query execution. The lasting piece is the HIVE METASTORE: the shared table catalog that Trino, Spark, and Presto all read.
2. A relational DB (MySQL/Postgres) of METADATA: database/table names, column schema, storage location, file format + SerDe, and PARTITIONS (each = key values mapping to a directory). Decoupling it means many engines point at the SAME metastore and see the SAME tables — "what tables exist and where are their files" becomes a shared service.
3. Partitioning splits a table into key=value directories by a low-cardinality column (date, region). A query filtering that column PRUNES to only the matching directories — reading a day instead of a decade, the biggest lever in a lake query. Over-partitioning on a high-cardinality column (user_id) creates millions of tiny dirs and cripples the metastore (small-files / too-many-partitions problem).
4. Partitioning lays data in directories by a low-cardinality column so filters PRUNE directories. Bucketing hashes a column into a fixed number of files WITHIN a partition to co-locate equal keys (helps joins/sampling) but doesn't prune.
5. Schema-on-write (RDBMS): data must match the schema to be inserted — mismatches rejected at INSERT. Schema-on-read (Hive/lake): files are just bytes and the schema is applied at READ — cheap to ingest anything, but a schema/data mismatch is a SELECT-time surprise, not a write-time rejection.
6. DROP a MANAGED table and Hive deletes the data files too; DROP an EXTERNAL table and only the metadata goes (files survive). Shared lakes default to EXTERNAL so one team's DROP can't nuke another team's data.
7. Iceberg/Delta/Hudi — table-level metadata that tracks data files + stats + snapshots instead of listing directories. They fix partition explosion (slow directory listing at scale), lack of atomicity/isolation (torn writes), and unsafe name-based schema changes, and add ACID snapshots/time travel.

## Trino / Presto
1. A distributed SQL QUERY ENGINE with NO storage of its own — pure compute pointed at data living elsewhere (S3/HDFS, Postgres, Kafka, ...) via a CONNECTOR per source.
2. COORDINATOR: parses/plans SQL, breaks it into STAGES, schedules TASKS onto workers (one per cluster, the brain). WORKERS: execute tasks in parallel over SPLITS (a chunk of a source). EXCHANGE: how data moves between stages (e.g. repartition by GROUP BY key). CONNECTOR: the plugin that lists splits, reads rows, and can accept pushed-down predicates/projections/aggregates.
3. Workers compute a PARTIAL aggregate on their splits -> exchange by group key -> a FINAL stage MERGES the partials into the answer. SUM is associative so merging partials equals summing all rows once — the same combiner pattern as MapReduce but streamed in memory.
4. Trino runs a PIPELINED, IN-MEMORY, streaming model — stages pass data to the next as produced, nothing hits disk (seconds). Hive compiles to MapReduce and writes intermediate results to disk between stages (batch, minutes). The price: a query that exceeds cluster memory FAILS fast ("Query exceeded per-node memory limit") unless spill-to-disk is enabled.
5. One SQL query can JOIN a lake table (hive connector) with a Postgres table with a Kafka topic — querying data IN PLACE, no ETL/copy. Uber and Netflix run it as a shared query layer because it answers the question no single source could answer alone without building pipelines.
6. Pushdown asks the connector to apply filters/projections (and sometimes aggregates) AT THE SOURCE so fewer rows/columns cross the wire (push `WHERE region='US'` into Postgres -> it returns 1% of rows). Pushdown capability varies by connector, which is often the difference between a 2-second and a 2-minute federated query.
7. USE for interactive/ad-hoc analytics over a data lake, federating across multiple stores, and as a shared query layer many teams hit. NOT as a system of record (it stores nothing), for high-QPS point lookups (use OLTP), or for huge batch ETL that must survive mid-query failures (that's Spark's lane, though fault-tolerant execution now exists).

## Cloud Warehouses
1. SEPARATE storage from compute. Data sits in cheap object storage; compute is a stateless, elastic tier that resizes and auto-suspends in seconds. Both scale — and bill — independently, and everything else (concurrency isolation, elastic pricing) falls out of it.
2. Storage and compute were COUPLED on the same nodes: to store more data you added nodes and paid for compute you didn't need; to run a big query you couldn't borrow compute without moving data; resizing meant redistributing data — slow and disruptive.
3. Many compute clusters read the SAME data at once with NO contention — the ETL job, the BI dashboard, and the data scientist each get their own cluster over one shared storage layer. Separation makes compute stateless, so you spin up independent clusters instead of queuing on one.
4. Snowflake bills CREDITS = warehouse size x time running -> instinct: right-size the warehouse and let it AUTO-SUSPEND (you pay for the box being on). BigQuery bills BYTES SCANNED -> instinct: SELECT only needed columns and PARTITION/CLUSTER to prune (never `SELECT *`; a partition WHERE can cut the bill 100x).
5. Snowflake = storage (S3/GCS/Azure) + independent VIRTUAL WAREHOUSES, priced by credits (size x seconds), auto-suspend, cloud-agnostic. BigQuery = fully SERVERLESS (no clusters), Dremel execution, priced by bytes scanned (or reserved slots). Redshift = AWS MPP; RA3 + managed storage add separation, Spectrum queries S3; priced by provisioned nodes (or serverless RPUs).
6. Blow it up: `SELECT *` (reads every column) and scanning without a partition/cluster filter (reads every byte). Cut it: PROJECT only the columns you need (columnar), and PARTITION/CLUSTER on the filter column so pruning reads fewer bytes.
7. Data is stored as micro-partitions each carrying min/max on a clustering column; a range query reads only partitions whose [min,max] overlaps — the same zone-map idea as Day 31, but the warehouse MAINTAINS the min/max automatically (no manual index). Clustering/sorting on the filter column keeps pruning effective.

## Real-Time OLAP & HTAP
1. Real-time OLAP answers a USER-FACING query in MILLISECONDS on data that's SECONDS old (10k dashboard queries/sec at p99 < 100ms). A cloud warehouse answers the ANALYST'S query in seconds-to-minutes on data that's minutes-to-hours old. Different job: user-facing analytics vs batch reporting.
2. Data is kept SORTED by a sorting key. The primary index is SPARSE — one mark per GRANULE (~8192 rows), storing the sort-key value at the granule's start, not one entry per row. A range query binary-searches the marks and reads only the tiny contiguous band of granules that overlap the range.
3. AGGREGATE events AT INGEST into per-bucket/per-dimension summed rows (e.g. count/sum per minute per region), so dashboard queries are a single lookup instead of scanning millions of raw events (sub-ms). You lose the ability to ask questions the rollup didn't anticipate and lose raw-event drill-down, and you must pick the granularity up front.
4. HTAP = Hybrid Transactional/Analytical Processing: run OLTP + OLAP on ONE system on fresh data instead of OLTP DB + nightly ETL + separate warehouse. SingleStore does it with an in-memory ROWSTORE (point ops) + a disk COLUMNSTORE (scans) under one SQL surface, routing each query. Win: no ETL lag, one copy. Catch: tuning one system for two opposite workloads is hard and rarely beats a specialized OLTP or warehouse at that workload's extreme.
5. ClickHouse = column store built for speed (MergeTree: sorted storage, sparse index, background merges, heavy vectorization; batch inserts, weak updates). Druid/Pinot = segment-based real-time OLAP (Kafka ingest, optional rollup, bitmap indexes, thousands of concurrent sub-second queries). SingleStore = distributed HTAP (in-memory rowstore + disk columnstore in one system).
6. MergeTree writes immutable sorted parts merged in the background (LSM-like), so a single-row insert or an UPDATE/DELETE (mutation) is expensive — inserts should be BATCHED. That's the exact opposite of an OLTP system, which is built for many tiny single-row writes/updates.
7. Point at extreme QPS -> specialized OLTP (Postgres/DynamoDB). Petabyte batch -> specialized warehouse (Snowflake/BigQuery). Fresh MIXED workload without ETL -> HTAP (SingleStore). User-facing sub-second analytics -> real-time OLAP (Druid/Pinot/ClickHouse).

## Lakehouse & Table Formats
1. It takes the cheap open object storage of a data LAKE and bolts on the guarantees of a data WAREHOUSE — ACID, snapshot isolation, time travel, safe schema evolution — via a METADATA LAYER over the Parquet files.
2. NO atomicity (a job that dies mid-write leaves a torn table), NO isolation (a reader listing the dir mid-write sees partial data), SLOW metadata (listing millions of partitions/files on S3), UNSAFE schema changes (name-based rename silently mismatches old files), and no time travel/rollback/reliable upserts.
3. The table = a LOG OF SNAPSHOTS; each snapshot explicitly names the set of data files (+ per-file stats) that ARE the table at that version. A COMMIT creates new data files, then ATOMICALLY swaps the metadata pointer to a new snapshot that includes them. Atomicity, isolation, time travel, and rollback all fall out of that one design.
4. OPTIMISTIC CONCURRENCY: a writer commits against the base snapshot it read; if someone else committed first the base has MOVED, so the commit is rejected and the writer re-reads and retries. The atomic pointer swap (CAS / atomic create/rename) is the only primitive needed — no locks on S3.
5. Readers pin a snapshot, which is immutable and lists a fixed file set. A concurrent writer's in-flight files aren't in that snapshot and only become visible after its commit swaps the pointer — so the pinned reader never sees a torn/partial write.
6. Old data files reference a stable COLUMN ID, not the name. Renaming/dropping/reordering by ID can't silently mismatch data in existing files — the Hive name-based failure mode where a rename makes old files silently misread.
7. ICEBERG (Netflix, now Apache): engine-agnostic, hidden partitioning (partition transforms in metadata, so partitioning can EVOLVE), manifest-tree metadata; the momentum leader. DELTA (Databricks, now Linux Foundation): `_delta_log` of JSON commit actions + Parquet checkpoints, tightest Spark integration, MERGE/time travel/OPTIMIZE-Z-ORDER. HUDI (Uber, Apache): built for UPSERTS and incremental/CDC pulls, record-level indexes.
8. COPY-ON-WRITE rewrites the affected data files on update -> reads are fast (no merge), writes expensive; good for read-heavy tables. MERGE-ON-READ writes a small delete/delta file and reads MERGE base + deltas on the fly (background compaction folds them in) -> writes cheap/low-latency, reads pay a merge cost; good for write/CDC-heavy tables.
