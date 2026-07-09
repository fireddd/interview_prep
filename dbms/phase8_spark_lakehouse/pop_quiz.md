# Pop Quiz — Databases, Phase 8: Spark & Lakehouse

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech spark`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Spark Execution Model — `day_37_spark_execution_model.py`
1. What is an RDD/DataFrame really — and what does building a chain of transformations actually compute?
2. Define NARROW vs WIDE dependency, give examples of each, and say which one forces a shuffle.
3. Where does the DAG scheduler cut a STAGE, and what is a "task"?
4. Why is the SHUFFLE the expensive thing — what physically happens to a record at a shuffle boundary?
5. What is SKEW, why does one hot key define stage runtime, and name three fixes.
6. What is SPILLING and how is it connected to skew?
7. Fault tolerance: how does lineage recover a lost partition, where does that story break, and what does CHECKPOINTING buy you?
8. RDD vs DataFrame — why can Catalyst optimize a DataFrame but not an RDD?
9. Walk the stage/shuffle count for: (a) map->filter, (b) groupByKey->mapValues, (c) a join.
10. The shuffle writes map output to LOCAL DISK and reducers do an M×R fetch — how does that same on-disk shuffle data also let Spark recompute only a lost partition after an executor dies?
11. Contrast Spark's unified EXECUTION vs STORAGE memory, and what is `spark.executor.memoryOverhead` — why is it what actually gets your container OOM-killed?
12. Why is the default `spark.sql.shuffle.partitions=200` almost never right, and what goes wrong when it's too low or too high?
13. Misconception: "Spark is in-memory, so it's fast." Correct it.

## Catalyst & AQE — `day_38_catalyst_optimizer_aqe.py`
1. Name the four phases of the Catalyst pipeline, from SQL/DataFrame ops down to execution.
2. What is Catalyst's core representation and how are optimizations expressed?
3. Name the three classic rule-based rewrites and what each does.
4. Physical join selection: name the three strategies and the size condition that picks each.
5. Why is broadcast hash join special — what does it avoid?
6. Why is sort-merge the "robust default" over shuffle-hash?
7. What problem does AQE solve, and why is the shuffle boundary the perfect place to do it?
8. Name the three things AQE does at runtime.
9. Give the one-line interview contrast between what Catalyst optimizes and what AQE optimizes.
10. THE pathology: you wrap a filter in a Python UDF and the job crawls. Name the THREE things a UDF does to the optimizer.
11. For the cost-based optimizer to pick joins well it needs statistics — how do you get them, and what happens to the plan when they're missing or stale?
12. What is a BROADCAST NESTED LOOP JOIN and why is it the disaster case for a non-equi join?
13. Reading a physical plan: what do `PushedFilters`, `BroadcastHashJoin` vs `SortMergeJoin`, `WholeStageCodegen`, and `AdaptiveSparkPlan isFinalPlan=true` each tell you?
14. Misconception: "the optimizer will fix my bad query." Where does that break down?

## Vectorized / Photon Execution — `day_39_vectorized_photon_execution.py`
1. Describe the Volcano iterator model and the exact per-row tax it pays.
2. What does a vectorized operator's `next()` return, and what's the interpretation-cost consequence?
3. What is a SELECTION VECTOR and how does it enable LATE MATERIALIZATION?
4. How does dictionary encoding (Day 31) double as an EXECUTION optimization?
5. Tungsten vs Photon — what does each attack the overhead with, and where does each run?
6. Why did Databricks choose vectorization over whole-stage codegen for Photon — the argument beyond raw speed?
7. Photon isn't all-or-nothing — what does it do for operators it can't vectorize?
8. Give the one-liner tying columnar storage (Day 31) to vectorized execution.
9. There's a sweet spot for batch size (~1-4K values) — why not much bigger, and why not much smaller?
10. THE pathology: your query uses one unsupported expression/type and Photon SILENTLY falls back to the row engine. Why is that expensive, and how do you catch it?
11. Misconception: "vectorized means parallel/multithreaded." What does vectorized actually mean?
12. On which jobs does vectorization buy you nothing, and why?

## Delta Lake Internals — `day_40_delta_lake_internals.py`
1. What IS a Delta table on disk, and how do you get the state at version V?
2. Name the five log actions and what each carries.
3. What is the exact commit point, and how do two writers racing on version N+1 resolve?
4. How does a loser reconcile BY OPERATION TYPE — when is a retry safe vs an abort?
5. How does time travel work, and why do CHECKPOINTS exist?
6. What powers DATA SKIPPING in Delta, and what does Z-ORDER add over a single-column sort?
7. What is the small-files problem, what does OPTIMIZE do, and why is `dataChange=false` critical?
8. Schema enforcement vs evolution — what does each do, and what happens to old files on evolution?
9. How does the log double as a CHANGE FEED, and why must OPTIMIZE contribute nothing to it?
10. Z-ORDER vs a plain multi-column ORDER BY — why does ordinary sorting only make the FIRST column prunable?
11. What are DELETION VECTORS, and how do they turn Delta's copy-on-write DELETE into merge-on-read?
12. THE pathology: what does VACUUM do, and why does running it with a retention shorter than the time-travel window BREAK time travel and endanger a long-running reader?

## Lakehouse Architecture — `day_41_lakehouse_architecture.py`
1. Contrast warehouse vs data lake vs lakehouse — what does each get right and wrong?
2. What two-tier pain does the lakehouse exist to kill?
3. Explain two-level data skipping, and how the log also replaces directory LISTing.
4. Commit protocols compared: how do Delta, Iceberg, and Hudi each perform the atomic swap?
5. What are the medallion bronze/silver/gold layers, and what happens to bad records at the silver gate?
6. What does a Unity-style catalog add on top of a transactional table format?
7. Walk the Databricks design round: ride-hailing events (1M/min) to BI dashboards — name the phase-8 nouns.
8. When does a plain warehouse still WIN over a lakehouse?
9. THE pathology: "object storage is not a filesystem." Name the three ways it differs from POSIX and how each shaped lakehouse design.
10. Misconception: "the lakehouse is just Parquet on S3." What's actually missing from raw Parquet-on-S3, and what does the metadata layer add?
11. What are the four decoupled layers of a lakehouse stack, and why does decoupling them matter?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Spark Execution Model
1. A LAZY LINEAGE GRAPH — a recipe (source + the chain of transformations). Building the chain computes NOTHING; only an ACTION (collect/count/write) makes the DAG scheduler run it.
2. NARROW: each output partition depends on ONE parent partition (map, filter, mapValues) — these fuse into one pipelined pass. WIDE: each output partition depends on ALL parent partitions (groupByKey, join, repartition, distinct) — this REQUIRES a shuffle.
3. The scheduler cuts a STAGE at every wide dependency (stage boundaries == shuffle boundaries, nothing else). A stage = a maximal run of narrow deps. A TASK = one stage on one partition; #tasks = #partitions per stage. A stage is also a BARRIER — nothing downstream starts until it finishes.
4. Inside a stage data streams through fused functions in memory (no serialization/network/disk). At a shuffle boundary every surviving record is: serialized, written to local shuffle files (map side), pulled across the network by every reducer (each fetches its bucket from EVERY map task), deserialized, and often re-sorted/hashed. It's also a full barrier.
5. Hash partitioning sends each KEY to exactly one reducer; a hot key (null ids, a mega-customer, a default value) sends most of the data to one task, so the whole stage waits on that straggler — the max task IS the stage runtime. Fixes: salt the hot key (key -> (key, i%N)), broadcast the small side instead of shuffling, or let AQE split the skewed partition at runtime.
6. A reduce task whose bucket can't fit in execution memory spills sorted runs to disk and merges them later — the job "works" but quietly does multiples of the I/O. Skew causes spilling on the ONE overloaded task, which is why a straggler also shows huge "spill (disk)" in the Spark UI.
7. An RDD is a recipe, so Spark replays the recipe to recompute JUST the lost partition — for a narrow chain that touches exactly one source partition (cheap, free). It BREAKS at a wide dep: the lost output partition depended on ALL parent partitions, so you'd replay the whole previous stage (Spark keeps shuffle files to mitigate; lose those too and it cascades). CHECKPOINTING materializes an RDD to reliable storage and TRUNCATES lineage — recovery re-reads instead of recomputing; essential for iterative jobs whose lineage grows forever.
8. Catalyst can SEE a DataFrame's named columns and predicates, so it prunes and pushes them down. It cannot see inside an RDD's opaque closures (arbitrary user functions), so an RDD is a black box it must run exactly as written. Prefer DataFrames unless you truly need per-record control.
9. (a) map->filter = 1 stage, 0 shuffles (narrow ops fuse). (b) groupByKey->mapValues = 2 stages, 1 shuffle. (c) a join = 3 stages (two map-side inputs + one reduce-side), 2 shuffles (each join input is exchanged).
10. Map tasks write their partitioned output to LOCAL DISK as indexed shuffle files, and each reducer fetches its bucket from EVERY map task (the M×R fetch). Those files PERSIST after the map stage, so a reduce-task retry doesn't rerun the map stage, and after an executor dies Spark recomputes only the lost partitions (replaying lineage for what's gone) instead of the whole job. It only cascades to recomputing the prior stage when an executor loss takes its shuffle files with it.
11. Spark's unified pool splits into EXECUTION memory (shuffle/sort/aggregation/join buffers) and STORAGE memory (cached blocks); they borrow from each other, and execution can evict storage under pressure. `spark.executor.memoryOverhead` is OFF-HEAP memory (JVM overhead, netty buffers, Python workers) OUTSIDE the heap — and it's what YARN/K8s meters; exceed the container's total (heap + overhead) and the container is OOM-killed (exit 137), which is why bumping memoryOverhead is the usual fix for mysterious executor deaths.
12. It's a fixed default independent of your data size. Too FEW partitions -> each is huge, spills to disk or OOMs and you lose parallelism; too MANY -> tiny partitions where per-task scheduling overhead dominates and you get a flood of small shuffle files. The right count tracks shuffle data volume (~128-200MB per partition); AQE's post-shuffle coalescing exists precisely because 200 is almost never right.
13. Spark spills to LOCAL DISK whenever a shuffle/sort/aggregation exceeds execution memory, and every WIDE dependency writes shuffle files to disk and pulls them over the network — so a shuffle-heavy job is disk- and network-bound, not "in memory." Speed comes from shuffling LESS (filter/project/pre-aggregate early), shuffling EVENLY (no skew), and sane partitioning — not from a slogan about RAM.

## Catalyst & AQE
1. SQL/DataFrame ops -> LOGICAL PLAN (tree of Scan/Filter/Project/Join/Aggregate) -> OPTIMIZED LOGICAL plan (rule-based rewrites to fixed point) -> PHYSICAL PLAN (pick algorithms using cost/size estimates) -> RDD/codegen (stages, shuffles, tasks).
2. Plans are IMMUTABLE TREES and optimizations are PATTERN-MATCHING TREE TRANSFORMS applied in batches until fixed point.
3. PREDICATE PUSHDOWN (move a filter below a join/shuffle so fewer rows flow). COLUMN PRUNING (read only referenced columns — makes columnar scans pay off). CONSTANT FOLDING (evaluate literal math like `0.9 * 1000` once at plan time, not per row). All provably preserve results.
4. Smaller side fits in one executor's memory (< broadcast threshold) -> BROADCAST HASH JOIN (ship the small table to every task; big side never shuffled). Else cheap to hash one side per partition -> SHUFFLE HASH JOIN (exchange both, build a hash table per partition; 2 exchanges, no sort). Else -> SORT-MERGE JOIN (exchange both, sort each partition, merge; the robust default).
5. It ships the small table to every task so the BIG side is NEVER shuffled — deleting the big table's exchange entirely (only the final aggregate shuffles). The others exchange BOTH sides.
6. Sort-merge's sorts SPILL gracefully to disk when a partition outgrows memory (Day 37), so it survives bad size estimates and skew. Shuffle-hash builds an in-memory hash table that blows up (OOM) if the per-partition build side is bigger than expected.
7. The optimizer's estimates are guesses from stale/correlated/opaque stats — a filter's TRUE selectivity is unknowable until you run it (stats say 10M rows, runtime gives 200). AQE re-runs the planner mid-query with TRUE sizes. The shuffle boundary is already a FULL BARRIER where map-output statistics are sitting right there, so re-planning there is essentially free.
8. (1) Late-decide join strategy (flip sort-merge -> broadcast when the actual filtered input is tiny). (2) Split a SKEWED shuffle partition into sub-tasks (duplicating the other side's matching bucket) so one hot partition stops defining stage runtime. (3) Coalesce hundreds of near-empty post-shuffle partitions into a few.
9. "Catalyst optimizes the plan it can PROVE; AQE re-optimizes with the numbers it can only OBSERVE."
10. A UDF is an OPAQUE BLACK BOX to the optimizer: (1) it BLOCKS predicate pushdown / column pruning — Catalyst can't see the columns/predicates inside, so it materializes everything and runs the UDF on all rows; (2) it BREAKS whole-stage codegen — the fused generated loop stops at the UDF boundary; (3) a PYTHON UDF forces per-row SERIALIZATION to a separate Python worker process (row out, result back). Prefer built-in expressions or vectorized (pandas) UDFs.
11. Run `ANALYZE TABLE ... COMPUTE STATISTICS` (and FOR COLUMNS) so the catalog has row counts and per-column NDV/min/max. Without stats — or with STALE stats after a big load/purge — the cost-based optimizer falls back to crude guesses: it may pick sort-merge when broadcast was free, get join order wrong, and mis-size shuffles. AQE later corrects some of this at the shuffle barrier using TRUE runtime sizes.
12. A BROADCAST NESTED LOOP JOIN broadcasts one side and, for every probe row, LOOPS over the entire broadcast side — O(L×R). It's the fallback for a NON-EQUI join (e.g. `a.x < b.y`) because there's no key to hash or sort on. It's a disaster when both sides are non-trivial: the quadratic blow-up makes the query effectively hang — the sign you need an equi-key or a rewritten condition.
13. `PushedFilters` = predicates pushed into the scan (pruning worked). `BroadcastHashJoin` vs `SortMergeJoin` = the chosen join (broadcast means the big side isn't shuffled; sort-merge means both sides were exchanged + sorted). `WholeStageCodegen` = operators fused into one generated loop (no per-row virtual calls). `AdaptiveSparkPlan isFinalPlan=true` = AQE re-planned with runtime stats and this is the plan that actually ran.
14. The optimizer only rewrites what it can PROVE equivalent and only sees what's transparent to it. It can't fix an opaque UDF, a non-sargable predicate (a function wrapped around a column defeats pushdown), a bad join from missing/stale stats, or a genuinely expensive algorithm you asked for. Garbage query in, optimized-but-still-garbage plan out — you still write pushdown-friendly, column-lean SQL.

## Vectorized / Photon Execution
1. Graefe's Volcano: every operator implements `next()` returning ONE row; the plan is a pull-pipeline of iterators. Per row you pay a virtual `next()` call per operator (1M rows x 3 ops = 3M+ calls), re-interpret the same predicate/expression, and chase branchy, cache-hostile row layouts. Fine for OLTP (10 rows), brutal for OLAP (10^9 rows).
2. `next()` returns a COLUMN BATCH (~1-4K values per column). The interpretation cost is paid ONCE per batch (one `next()` per ~4096 rows, not per row), and the inner loop becomes a tight primitive over a contiguous array — SIMD-able, cache-friendly.
3. A filter doesn't copy survivors; it emits the batch untouched plus an array of surviving INDICES (the selection vector). Downstream operators loop over those indices — no materialization, fewer branches. LATE MATERIALIZATION: rows are assembled only for survivors, only for the columns actually needed (touch 2*survivors cells, not 3N).
4. `region == 'US'` on a dictionary-encoded column translates the literal to its integer CODE ONCE per query, then the per-row work is a cheap integer compare instead of a string compare. Day 31's storage encoding doubles as an execution optimization (real SIMD engines gain far more).
5. TUNGSTEN (2015): whole-stage CODE GENERATION — Catalyst fuses a stage's operators into one generated Java loop to kill virtual calls, but still runs on the JVM (GC pauses, object headers, hard-to-guarantee SIMD) processing rows. PHOTON (2022): a from-scratch NATIVE C++ vectorized engine with explicit SIMD, sitting UNDER Catalyst (the optimizer still plans; Photon executes supported operators).
6. Comparable peak speed, but it's far easier to build adaptivity, profiling, and memory control into an INTERPRETER of vectorized primitives than into generated code you must compile per query. Codegen has no batch-boundary cost but is hard to debug/profile and resists runtime adaptivity.
7. It FALLS BACK to Spark's row-based/Tungsten path per plan node, transparently — a hybrid plan, node by node, not all-or-nothing.
8. "Columnar storage saves the bytes you read; vectorized execution saves the instructions you spend per byte."
9. The batch (~1-4K values) should fit in L1/L2 CACHE so the tight kernel streams from cache, not RAM. Too BIG and the batch spills out of L2 and you lose cache locality (plus memory pressure); too SMALL and per-batch interpretation/dispatch overhead returns — you drift back toward the Volcano per-row tax. The sweet spot amortizes interpretation while staying cache-resident.
10. If ONE expression/type/operator in the plan isn't supported, Photon SILENTLY falls back to the row-based Tungsten path for that node — you still pay for the (expensive) Photon-enabled cluster but lose the vectorized speedup, sometimes for the whole hot stage. You catch it by reading the query plan / Spark UI for which nodes are Photon vs not (Photon annotates its operators); an un-Photonized node is the tell.
11. Vectorized means processing one COLUMN BATCH at a time through tight per-column kernels (amortizing interpretation, enabling SIMD within a core) — it's about INSTRUCTION efficiency per tuple on a SINGLE thread. Multi-core parallelism is orthogonal; a vectorized engine still relies on the scheduler to parallelize across partitions. SIMD (data-parallel within one instruction) is not the same as multithreading.
12. On I/O-bound or SHUFFLE-bound jobs. Vectorization only cuts the CPU spent per tuple in the compute operators; if the job waits on disk/network reads or a giant shuffle, CPU wasn't the bottleneck, so a faster execution engine changes little. It pays off on scan/filter/aggregate-heavy CPU-bound queries.

## Delta Lake Internals
1. Immutable Parquet data files (never edited) + a `_delta_log/` of JSON commit files. The state at version V is a FOLD of the log actions — files ADDed minus files REMOVEd, plus the latest metaData — from the newest checkpoint through V.
2. `protocol` (minReader/minWriter versions — old clients must refuse); `metaData` (schema, partition columns, table id); `add` (path, size, partitionValues, stats {numRecords, min/max}, dataChange); `remove` (path, deletionTimestamp, dataChange); `commitInfo` (operation type, who, when — audit).
3. The commit point is atomically CREATING `_delta_log/N+1.json` via put-if-absent — exactly one creator wins. Two writers both prepare their data files (safe, nobody references them), then race to create N+1; the loser re-reads the winner's commit and reconciles by operation type, retrying at N+2 if safe.
4. A blind APPEND reads nothing, so it always retries safely on top. A DELETE/OPTIMIZE that read files the winner REMOVED -> ConcurrentDelete, abort (retry is unsafe). A DELETE whose predicate might match rows the winner APPENDed -> ConcurrentAppend, abort. So appends retry; ops whose read set was invalidated abort loudly.
5. Time travel = fold the log to an older version V (`read(version=V)`) — the fold is deterministic. Checkpoints (every ~10 commits) persist the folded state and a `_last_checkpoint` pointer, so a new read replays checkpoint + tail instead of every commit — keeping the fold O(tail), not O(history).
6. Each `add` action carries per-column stats (numRecords, minValues, maxValues); a reader consults them and skips any file whose [min,max] can't match the predicate. Z-ORDER interleaves the bits of multiple columns (Morton order) so contiguous files cover square TILES of the value space instead of thin slices of one dimension — so min/max prunes files on EVERY z-ordered column, not just the sort column.
7. A chatty streaming writer commits tiny files every 30s -> queries spend longer LISTing/opening files than scanning. OPTIMIZE (compaction) rewrites many small files into few big ones. It sets `dataChange=false`, so the rows are unchanged — concurrent readers and the change feed must NOT replay compacted data as new.
8. Enforcement REJECTS nonconforming writes at write time (extra columns or wrong types), the lakehouse's answer to swamp data. Evolution is an additive change committed as a new `metaData` action (mergeSchema). Old data files are NEVER rewritten — readers null-fill the new column for old rows.
9. Each commit's `add` actions with `dataChange=true` are new rows; a streaming reader checkpoints a VERSION and consumes per-commit increments exactly once. OPTIMIZE commits have `dataChange=false` and contribute an EMPTY change set — otherwise compaction would replay old rows the stream already consumed.
10. A plain ORDER BY sorts lexicographically: ordered by col1, ties broken by col2, etc. So per-file min/max is TIGHT only on the FIRST column — each file covers a narrow col1 range but the FULL col2 range, so a predicate on col2 prunes nothing. Z-ORDER interleaves the bits of multiple columns (Morton order) so contiguous files cover square TILES of the (col1,col2) space, making min/max selective on BOTH columns.
11. Deletion vectors are a per-file bitmap sidecar marking which rows are logically deleted WITHOUT rewriting the data file. Instead of copy-on-write (rewrite the whole file to drop a few rows), a DELETE/UPDATE writes a tiny DV and readers MERGE it on read (skip flagged rows) — merge-on-read arriving in Delta: cheap writes, at the cost of a read-time filter until a later OPTIMIZE rewrites the file.
12. VACUUM physically DELETES data files no longer referenced by the CURRENT table version, reclaiming storage. Files still referenced by OLD snapshots (for time travel) are only safe to delete once older than the retention window; run VACUUM with a retention SHORTER than your time-travel window and it deletes files those old versions point to (time-traveling to them now errors — files missing) AND files a long-running reader pinned to an old snapshot is STILL reading (that reader fails). Keep retention ≥ your max time-travel/read horizon.

## Lakehouse Architecture
1. WAREHOUSE: closed columnar format + coupled engine — ACID, fast BI, great governance, but proprietary, expensive, bad at unstructured/ML data. DATA LAKE: open Parquet on cheap object storage, any engine, ML-friendly — but no ACID/isolation, torn writes, schema drift (the "data swamp"). LAKEHOUSE: open files + cheap storage + a transactional metadata layer (Delta/Iceberg/Hudi) so the lake gives ACID/time-travel/schema-enforcement, with warehouse-grade engines on top — one copy, open format, both workloads.
2. The two-tier architecture: a lake for ML + a separate warehouse for BI, joined by a fragile ETL bridge — two copies of the truth and a reconciliation on-call rotation. The lakehouse keeps one copy.
3. The table format's per-file min/max stats prune whole FILES; the Parquet footer prunes ROW GROUPS inside surviving files. And because a snapshot NAMES its files, the read path never LISTs the object store (slow, per-request-charged) — the log replaces directory listing.
4. DELTA: atomically CREATE `_delta_log/N+1.json` (file creation is the arbiter). ICEBERG: CAS the CATALOG's pointer from metadata-file vN to vN+1 (the catalog — Hive/REST/Glue — arbitrates), over a metadata TREE (snapshot -> manifest list -> manifests -> files). HUDI: append timeline events (.commit/.deltacommit) on a TIMELINE, with COPY-ON-WRITE vs MERGE-ON-READ table types and record-level indexes for upserts.
5. BRONZE = raw ingested facts, append-only, keep everything (reprocessing insurance). SILVER = validated, deduplicated, conformed entities with enforced schema. GOLD = business aggregates/serving marts, BI-facing. Bad records at the silver gate are QUARANTINED (routed to a quarantine table), NOT silently dropped — conservation: bronze == silver + quarantine.
6. Organizational governance the format can't give: a 3-level namespace (catalog.schema.table), centralized engine-independent ACLs (not per-engine grants), column/row-level security + masking, lineage capture, and credential vending (engines get short-lived tokens to exactly the files behind a table; nobody holds bucket-wide keys). "The format is one source of truth for DATA; the catalog for ACCESS."
7. LANDING: streaming ingest in ~1-min micro-batches, each an APPEND commit to bronze (OCC makes concurrent ingest tasks safe; blind appends never conflict). BRONZE->SILVER: a job tails bronze's CHANGE FEED, validates/dedupes, quarantines rejects, MERGEs into silver (schema enforcement stops drift). LAYOUT: OPTIMIZE + Z-ORDER silver on (city, ts) so both dashboard filters prune, handling the small files the 1-min batches create. QUERY: dashboards hit gold aggregates; ad-hoc SQL gets Catalyst plans (pushdown/pruning) run vectorized (Photon), with AQE covering unknown stats. OPS: time travel for forensics + reprocessing from bronze, VACUUM old versions, catalog ACLs per layer.
8. A pure-BI shop with no ML, needing sub-second concurrency at high user counts, with no appetite for operating a lake (small-files/VACUUM/OPTIMIZE become your ops burden). One-sided "lakehouse always" answers read as junior.
9. Object storage is not POSIX: (1) NO atomic rename/overwrite (historically no conditional write) -> commits use put-if-absent / catalog-CAS and never rename-to-publish; (2) LIST is O(number of objects) and rate-limited -> the metadata layer NAMES its files in a snapshot so the read path never LISTs, and manifests/checkpoints keep that name-set compact; (3) per-request latency is high (~10-100ms) and per-request billed -> favor few big files (compaction) over many small ones. Manifests, checkpoints, put-if-absent commits, and compaction each exist because of one of these facts.
10. Raw Parquet-on-S3 is a data LAKE: no ACID, no atomic multi-file commit, no isolation (readers see torn writes), no schema enforcement, no safe evolution, no time travel — and reads must LIST directories. The metadata/transaction layer (Delta/Iceberg/Hudi) adds all of those (atomic snapshot commits, isolation, schema enforcement/evolution, time travel, per-file stats + no-LIST planning). The lakehouse is Parquet-on-S3 PLUS that layer — the layer is the whole point.
11. STORAGE (cheap object store), TABLE FORMAT (Delta/Iceberg/Hudi — the transactional metadata over the files), CATALOG/GOVERNANCE (namespace, ACLs, lineage — e.g. Unity/Polaris), and the COMPUTE ENGINE (Spark/Trino/Photon/Flink). Decoupling lets you swap or scale any layer independently — many engines over one copy of the data, change the engine without migrating storage, centralize governance regardless of engine — which is the lakehouse's core advantage over a closed, coupled warehouse.
