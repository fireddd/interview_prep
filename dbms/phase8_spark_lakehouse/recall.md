# Recall — Phase 8: Spark & Lakehouse

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase8_spark_lakehouse`.

## Day 37 — Spark's Execution Model
- Q: What does "an RDD is lazy" mean, and when does anything actually run?
  A: An RDD/DataFrame is a LAZY LINEAGE GRAPH — a recipe. Transformations (map,
     filter, groupByKey) just build nodes and compute NOTHING; only an ACTION
     (collect/count/write) makes the DAG scheduler run it. The plan is data-free
     until you cook it.
- Q: Contrast narrow and wide dependencies and what each implies for execution.
  A: NARROW: each output partition depends on ONE parent partition (map/filter);
     these FUSE into one pipelined in-memory pass. WIDE: each output partition
     depends on ALL parent partitions (groupByKey/join/repartition); requires a
     hash-partitioned SHUFFLE. The DAG scheduler cuts a STAGE exactly at every wide
     dep (task = stage × partition); a stage is also a BARRIER.
- Q: Why is the shuffle THE cost, and what two levers reduce it?
  A: Inside a stage data streams through fused functions in memory. At a shuffle
     boundary every surviving record is serialized, written to shuffle files,
     pulled across the network by every reducer, and deserialized — plus it's a
     full barrier. Levers: shuffle LESS data (filter/project/pre-aggregate early)
     and shuffle EVENLY (avoid skew).
- Q: How does skew create a straggler and spilling, and how does lineage vs
     checkpointing handle recovery?
  A: Hash partitioning sends each key to exactly one reducer, so a hot key (nulls,
     a mega-customer) gives one task most of the data — that straggler defines
     stage runtime and SPILLS to disk when its bucket outgrows memory. Recovery:
     lineage replays exactly the lost partition (cheap for narrow chains); a wide
     dep needs the whole parent stage, so CHECKPOINTING materializes an RDD and
     truncates lineage to cap recovery cost.

- Q: How does the on-disk shuffle also enable partition-level recovery?
  A: Map tasks write partitioned output to LOCAL DISK as indexed shuffle files;
     reducers fetch their bucket from every map task (M×R). Those files PERSIST, so
     a reduce retry doesn't rerun the map stage, and after an executor dies Spark
     recomputes only the lost partitions from surviving shuffle files. It cascades
     to recomputing the prior stage only when an executor loss takes its shuffle
     files with it.
- Q: Execution vs storage memory, and what is `memoryOverhead`?
  A: The unified pool splits into EXECUTION (shuffle/sort/agg/join buffers) and
     STORAGE (cached blocks); they borrow, and execution can evict storage.
     `spark.executor.memoryOverhead` is OFF-HEAP memory (JVM overhead, netty, Python
     workers) outside the heap — and it's what YARN/K8s meters; exceed the container
     total (heap + overhead) → OOM-killed (exit 137). That's why bumping
     memoryOverhead fixes mysterious executor deaths.
- Q: Why is `shuffle.partitions=200` usually wrong, and correct "Spark is in-memory
     so it's fast".
  A: 200 is fixed regardless of data size: too few → huge partitions spill/OOM and
     lose parallelism; too many → tiny partitions with scheduling overhead and
     small-file floods (~128-200MB/partition is the aim; AQE coalesces because 200
     is wrong). And Spark spills to disk and writes/pulls shuffle files over the
     network at every wide dep — shuffle-heavy jobs are disk/network-bound; speed
     comes from shuffling less and evenly, not from RAM.

## Day 38 — Catalyst & AQE
- Q: Name the four phases of the Catalyst pipeline and its core trick.
  A: SQL/DataFrame -> LOGICAL plan -> OPTIMIZED logical (rule-based rewrites) ->
     PHYSICAL plan (pick algorithms by cost/size estimates) -> RDD/codegen. The
     trick: plans are IMMUTABLE TREES and optimizations are pattern-matching tree
     transforms run to fixed point.
- Q: What are the three classic rewrites and what does each save?
  A: PREDICATE PUSHDOWN (move a filter below the join/shuffle -> fewer records
     exchanged), COLUMN PRUNING (scan only referenced columns -> fewer bytes read,
     Day 31), CONSTANT FOLDING (evaluate literal math once at plan time, not per
     row). Same answer, provably fewer rows/bytes in flight.
- Q: How does Spark choose a physical join strategy?
  A: A SIZE decision from stats. Small side under the broadcast threshold ->
     BROADCAST HASH JOIN (ship the small table to every task; the big side is never
     shuffled). Else cheap to hash one side per partition -> SHUFFLE HASH JOIN
     (exchange both, memory-risky). Else SORT-MERGE JOIN (exchange both, sort+merge;
     spills gracefully — the robust default).
- Q: What problem does AQE solve, and how does it exploit the shuffle barrier?
  A: Optimizer estimates LIE (stale stats, correlated predicates, opaque UDFs). A
     shuffle boundary is already a full barrier with map-output sizes sitting
     there, so Spark RE-PLANS mid-query with TRUE sizes — flipping sort-merge to
     broadcast when the filtered input is tiny, SPLITTING skewed partitions into
     sub-tasks (duplicate the other side's bucket), and coalescing tiny partitions.
     One-liner: "Catalyst optimizes what it can PROVE; AQE re-optimizes what it can
     only OBSERVE."

- Q: The UDF pathology — three things a UDF does to the optimizer.
  A: A UDF is an opaque black box: (1) it BLOCKS predicate pushdown / column pruning
     (Catalyst can't see inside, so it materializes everything and runs the UDF on
     all rows); (2) it BREAKS whole-stage codegen (the fused loop stops at the UDF);
     (3) a PYTHON UDF forces per-row serialization to a separate Python worker.
     Prefer built-in expressions or vectorized (pandas) UDFs.
- Q: Why does the CBO need ANALYZE TABLE, and what is a broadcast-nested-loop join?
  A: `ANALYZE TABLE ... COMPUTE STATISTICS` gives row counts + per-column NDV/min/
     max; without or with stale stats the CBO guesses crudely (wrong join strategy/
     order, mis-sized shuffles) — AQE corrects some at the shuffle barrier. A
     broadcast-nested-loop join broadcasts one side and loops over it for every
     probe row (O(L×R)) — the fallback for a NON-EQUI join (no key to hash/sort), a
     disaster when both sides are big.
- Q: Reading a physical plan, and correcting "the optimizer will fix my bad query".
  A: `PushedFilters` (pruning worked), `BroadcastHashJoin` vs `SortMergeJoin` (join
     strategy — was the big side shuffled), `WholeStageCodegen` (operators fused),
     `AdaptiveSparkPlan isFinalPlan=true` (AQE re-planned with runtime stats). The
     optimizer only rewrites what it can PROVE equivalent and sees only what's
     transparent — it can't fix an opaque UDF, a non-sargable predicate, a
     stale-stats join, or a genuinely expensive algorithm you asked for.

## Day 39 — Vectorized Execution
- Q: Why is the Volcano iterator model slow on analytics but fine for OLTP?
  A: Every operator's next() returns ONE row, so PER ROW PER OPERATOR you pay a
     virtual call, re-interpret the predicate, and chase branchy cache-hostile row
     layouts (1M rows × 3 ops = 3M+ calls). Fine for OLTP (10 rows), brutal for
     OLAP (10^9 rows).
- Q: What three tricks make vectorized execution fast?
  A: (1) AMORTIZED INTERPRETATION: next() returns a COLUMN BATCH (~4096 values),
     so per-tuple interpretation drops by the batch size and the inner loop is a
     tight SIMD-able kernel over a contiguous array. (2) SELECTION VECTORS: a
     filter emits surviving INDICES, not copied rows. (3) LATE MATERIALIZATION:
     assemble rows only for survivors, only for needed columns.
- Q: How does Day 31's dictionary encoding double as an execution optimization?
  A: `region == 'US'` on a dictionary-encoded column translates the literal to its
     integer code ONCE, then per-row work is an integer compare instead of a
     string compare — storage encoding becomes an execution win (a real SIMD engine
     gains far more).
- Q: Contrast Tungsten and Photon, and why Databricks chose vectorization.
  A: TUNGSTEN = whole-stage Java CODE GENERATION (Catalyst fuses a stage's operators
     into one compiled JVM loop, killing virtual calls) — but still JVM-bound (GC,
     object headers, hard SIMD) and row-oriented. PHOTON = a from-scratch NATIVE C++
     vectorized engine under the same Catalyst plans, falling back to Tungsten per
     operator. Vectorization was chosen for easier adaptivity/profiling/memory
     control than generated code you compile per query.

- Q: Batch-size sweet spot — why ~1-4K values?
  A: The batch must fit in L1/L2 CACHE so the tight kernel streams from cache, not
     RAM. Too big → it spills out of L2 and loses locality; too small → per-batch
     interpretation/dispatch overhead returns (toward the Volcano per-row tax). The
     sweet spot amortizes interpretation while staying cache-resident.
- Q: The silent-fallback pathology, and correct "vectorized = parallel/multithreaded".
  A: One unsupported expression/type makes Photon SILENTLY fall back to the
     row-based Tungsten path for that node — you pay for the pricey cluster but lose
     the speedup (sometimes for the whole hot stage); catch it by checking which
     plan nodes are Photon. Vectorized means one COLUMN BATCH through tight
     per-column kernels (SIMD within a core) — instruction efficiency per tuple on a
     SINGLE thread; multi-core parallelism is orthogonal.
- Q: When does vectorization buy nothing?
  A: On I/O-bound or SHUFFLE-bound jobs. Vectorization only cuts CPU per tuple in the
     compute operators; if the job waits on disk/network or a giant shuffle, CPU
     wasn't the bottleneck. It pays off on scan/filter/aggregate-heavy CPU-bound
     queries.

## Day 40 — Delta Lake Internals
- Q: What IS a Delta table, and what are the five log actions?
  A: Immutable data files + a `_delta_log` of JSON actions. The state at version V
     is a FOLD of actions from the latest checkpoint through V — files ADDed minus
     files REMOVEd, plus the latest metaData; nothing is edited in place. Actions:
     protocol (min reader/writer versions), metaData (schema/partition cols), add
     (path + stats + dataChange), remove, commitInfo (operation/who/when).
- Q: What is the commit point, and how do losers of a race reconcile?
  A: COMMIT = atomically creating `_delta_log/N+1.json` via put-if-absent — exactly
     one creator wins, and that atomic create IS the commit (ACID from a filesystem
     primitive, no locks). Losers reconcile BY OPERATION TYPE: blind appends retry
     safely at N+2; a DELETE/OPTIMIZE whose read files a winner removed throws
     ConcurrentDelete and aborts loudly.
- Q: Why do checkpoints exist, and what do add-action stats plus Z-order enable?
  A: Folding the whole log per read is O(history); a CHECKPOINT (every ~10 commits)
     persists the folded state so replay is O(tail). add.stats (numRecords/min/max
     per column) power DATA SKIPPING at the file level; Z-ORDER interleaves bits of
     multiple columns so contiguous files cover TILES of the value space and min/max
     prunes on EVERY z-ordered column.
- Q: What does OPTIMIZE do, and why is dataChange=false crucial?
  A: OPTIMIZE (compaction) rewrites many small files into few big ones — the #1
     lakehouse operational incident is the small-files problem (queries spend longer
     LISTING/OPENING than scanning). It marks the rewrites dataChange=false — same
     rows, just rearranged bytes — so concurrent readers and the change feed ignore
     it and don't replay old data.

- Q: Z-ORDER vs a plain multi-column ORDER BY — why does sorting only prune the
     first column?
  A: A plain ORDER BY sorts lexicographically (col1, then col2...), so per-file
     min/max is tight only on col1 — each file covers a narrow col1 range but the
     FULL col2 range, so a col2 predicate prunes nothing. Z-ORDER interleaves the
     bits of multiple columns (Morton order) so files cover square TILES, making
     min/max selective on BOTH columns.
- Q: What are deletion vectors?
  A: A per-file bitmap sidecar marking logically-deleted rows WITHOUT rewriting the
     data file — turning Delta's copy-on-write DELETE into merge-on-read: a DELETE/
     UPDATE writes a tiny DV and readers skip flagged rows on read (cheap writes, a
     read-time filter until a later OPTIMIZE rewrites the file).
- Q: The VACUUM/retention pathology.
  A: VACUUM physically deletes files no CURRENT version references; with a retention
     shorter than your time-travel window it deletes files older snapshots point to
     (time travel errors — files missing) AND files a long-running reader pinned to
     an old snapshot still needs (that reader fails). Keep retention ≥ your max
     time-travel/read horizon.

## Day 41 — The Lakehouse Architecture Round
- Q: Give the one-paragraph history: warehouse vs data lake vs lakehouse.
  A: WAREHOUSE: closed columnar storage + coupled engine — ACID/fast BI/good
     governance but proprietary, pricey, bad at ML/unstructured. DATA LAKE: open
     Parquet on cheap object storage — cheap/ML-friendly but no ACID, torn writes,
     schema drift (the "swamp"), forcing a fragile two-tier lake+warehouse split.
     LAKEHOUSE: keep the open cheap files, add a transactional metadata layer
     (Delta/Iceberg/Hudi) so the lake itself gives ACID + time travel, then point
     warehouse-grade engines (Photon/Trino) at it — one copy, both workloads.
- Q: What is the medallion architecture and what invariant must each hop preserve?
  A: A staging-quality CONVENTION: BRONZE = raw append-only, keep everything
     (reprocessing insurance); SILVER = validated, deduped, schema-enforced, with
     bad records QUARANTINED not dropped; GOLD = business aggregates/serving marts.
     Hops are incremental (via the change feed) and idempotent. The invariant:
     conservation — bronze rows == silver + quarantine, nothing silently dropped.
- Q: What is two-level data skipping in a lakehouse?
  A: The table format's per-file add-action stats prune whole FILES; Parquet footers
     prune ROW GROUPS inside the surviving files. The log ALSO replaces slow object-
     store LISTing — a snapshot NAMES its files, so there's no directory LIST on the
     read path.
- Q: Beyond the table format, what does a Unity-style catalog add and why does it
     matter?
  A: Once the lake is transactional, the remaining chaos is ORGANIZATIONAL: a 3-level
     namespace (catalog.schema.table), engine-independent centralized ACLs, column/
     row-level security, lineage, and credential vending (short-lived tokens to
     exactly a table's files). Sound bite: "the table format is one source of truth
     for DATA; the catalog is one source of truth for ACCESS" — and the catalog is
     the emerging moat as formats converge.
- Q: "Object storage is not a filesystem" — three differences and their consequences.
  A: (1) No atomic rename / conditional write → commits use put-if-absent /
     catalog-CAS, never rename-to-publish; (2) LIST is O(objects) and rate-limited →
     a snapshot NAMES its files so the read path never LISTs (manifests/checkpoints
     keep it compact); (3) high per-request latency (~10-100ms), per-request billed
     → favor few big files (compaction). Manifests, checkpoints, put-if-absent
     commits, and compaction each exist because of one of these facts.
- Q: Correct "the lakehouse is just Parquet on S3."
  A: Raw Parquet-on-S3 is a data LAKE: no ACID, no atomic multi-file commit, no
     isolation, no schema enforcement/evolution, no time travel, and reads must
     LIST. The metadata/transaction layer (Delta/Iceberg/Hudi) adds all of those.
     The lakehouse is Parquet-on-S3 PLUS that layer — the layer is the whole point.
- Q: What are the four decoupled layers of a lakehouse stack, and why decouple them?
  A: STORAGE (object store), TABLE FORMAT (Delta/Iceberg/Hudi — transactional
     metadata over the files), CATALOG/GOVERNANCE (namespace, ACLs, lineage —
     Unity/Polaris), COMPUTE ENGINE (Spark/Trino/Photon/Flink). Decoupling lets you
     swap or scale each independently — many engines over one copy of the data,
     change the engine without migrating storage, centralize governance regardless
     of engine.
