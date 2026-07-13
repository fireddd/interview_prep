# Databases & SQL — Study Schedule

**Target loops**: Uber, DE Shaw, and general strong-tech SWE database rounds
(also Amazon, Google, Stripe, Databricks, and product-firm backend loops).

**Format**: 41 content days across 8 phases + capstones. Phases 1–5 are runnable
`sqlite3` programs (real SQL); Phase 6 (NoSQL) and Phase 7 (OLAP/analytics) use
clearly-labeled in-process simulations (Phase 7 keeps real `sqlite3` where it
helps — e.g. the Day 30 star schema). ~18 weekends at ~2 lessons/weekend.

**Language**: Python 3 standard library only — **`sqlite3`** runs real SQL. C-
level engine internals (B-tree page layout, MVCC visibility) are explained in the
docstrings; SQLite runs the behavior you can observe. NoSQL engines (Redis,
DynamoDB, Elasticsearch, …) can't run under stdlib, so their data models and
access patterns are simulated in-process and labeled as such.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Session 1 → read the content/day_NN_*.py file, RUN it, read the SQL output.
  Session 2 → do the exercise (write the query before revealing the solution).
  Phase end → answer interview_questions.md from cold memory.
```

**Each content file** (`day_NN_topic.py`):
- Theory in the top docstring with ASCII diagrams and the interview framing.
- Runnable demos that execute **real SQL** via `sqlite3` and print results/plans.
- "How this differs in Postgres/MySQL" notes wherever SQLite diverges.
- Key takeaways at the bottom.

**Each exercise file** (`exercise_day_NN.py`):
- Quiz questions with answers.
- Hands-on tasks (write the query / design the schema / read the plan) with a
  reference solution below a "don't peek" line, plus `tests()` that run green.

---

## Fast-Track Order (high interview-yield first)

If you are short on time before a loop, do these in order and stop when you run
out of runway:

1. **Phase 2 — Querying** (joins, aggregation, **window functions**) — the most
   likely live-coding ask.
2. **Phase 3 — Indexing** ("why is this slow", EXPLAIN, index design).
3. **Phase 4 — Transactions & isolation** (DE Shaw favorite: the anomaly grid).
4. **Phase 1 — Relational foundations** (skim if you already model schemas well).
5. **Phase 5 — Scaling** (the bridge to `system_design/`).

---

## Phase 1 — Relational Foundations (Days 1–4)

| Day | Topic | What it covers |
|----|-------|----------------|
| 1 | Relational model & keys | Relations/tuples, primary/foreign/candidate/composite keys, constraints (NOT NULL, UNIQUE, CHECK, referential actions) — runnable |
| 2 | Normalization | Functional dependencies, 1NF→2NF→3NF→BCNF, update/insert/delete anomalies, when to **denormalize** |
| 3 | ER modeling → schema | Entities/relationships, 1:1 / 1:N / M:N, junction tables, translating an ER diagram to DDL |
| 4 | SQL DDL & DML | `CREATE`/`ALTER`, types & affinity, `INSERT`/`UPDATE`/`DELETE`, `UPSERT`, transactions preview |

## Phase 2 — Querying (Days 5–9)

| Day | Topic | What it covers |
|----|-------|----------------|
| 5 | SELECT, WHERE & NULL | Projection/selection, predicates, **three-valued logic** and NULL traps, `DISTINCT`, `ORDER BY`, `LIMIT` |
| 6 | JOINs | INNER / LEFT / RIGHT / FULL / CROSS / SELF, **anti-join & semi-join**, join order intuition |
| 7 | Aggregation | `GROUP BY`, `HAVING` vs `WHERE`, aggregate functions, `COUNT(*)` vs `COUNT(col)`, grouping sets |
| 8 | Subqueries & CTEs | Scalar/`IN`/`EXISTS`, **correlated** subqueries, CTEs, recursive CTEs (hierarchies) |
| 9 | Window functions ⭐ | `ROW_NUMBER`/`RANK`/`DENSE_RANK`, `PARTITION BY`, `LAG`/`LEAD`, running totals, **top-N-per-group** |

## Phase 3 — Indexing (Days 10–13, +12b/12c/13b)

| Day | Topic | What it covers |
|----|-------|----------------|
| 10 | B-tree index internals | Why B+-trees, O(log n) lookups, clustered vs secondary, the rowid/heap distinction |
| 11 | Index types & the leftmost-prefix rule | Composite, **covering**, unique, partial, hash vs B-tree; why column order matters |
| 12 | EXPLAIN & query plans ⭐ | Reading `EXPLAIN QUERY PLAN`, index scan vs full scan, selectivity/cardinality, `SEARCH` vs `SCAN` |
| 12b | Physical join algorithms | Nested-loop / index-NLJ / **hash join** / **sort-merge** as real Python; cost curves & when each wins; SQLite NLJ + automatic indexes vs Postgres/MySQL |
| 12c | Cost-based optimizer internals | Selectivity & cardinality estimation, a **Selinger** cost model, left-deep **join-order DP**, why order matters (intermediate blow-up), plan-tree emission |
| 13 | Index design & pitfalls | Over-indexing & write amplification, functions-on-columns killing an index, `N+1`, composite-index design |
| 13b | Spatial indexes: the R-tree | Why a B+ tree can't answer a box query; MBRs and why siblings **overlap**; ChooseLeaf/quadratic split/CondenseTree; best-first k-NN on MINDIST; R-tree vs geohash/S2/H3 vs quadtree |

## Phase 4 — Transactions & Concurrency (Days 14–18, +16b/18b)

| Day | Topic | What it covers |
|----|-------|----------------|
| 14 | ACID & transactions | Atomicity/consistency/isolation/durability, `COMMIT`/`ROLLBACK`, savepoints, the WAL |
| 15 | Isolation levels & anomalies ⭐ | READ UNCOMMITTED→SERIALIZABLE, dirty read, non-repeatable read, phantom, lost update, write skew |
| 16 | Locking & deadlocks | Shared/exclusive locks, row vs table, two-phase locking, deadlock detection & prevention |
| 16b | Optimistic vs pessimistic concurrency ⭐ | The lost update; `SELECT ... FOR UPDATE` (pessimistic) vs a version-column CAS + retry loop (optimistic, the `@Version` pattern); when to pick each — real-SQL optimistic demo |
| 17 | MVCC | Snapshot isolation, how Postgres/InnoDB avoid read locks, versions & visibility, vacuum |
| 18 | The anomaly grid | Which isolation level prevents which anomaly, and how to pick one — the DE Shaw table |
| 18b | Distributed transactions ⭐ | 2PC and exactly where it blocks; why **3PC is a trap** (partition → atomicity violation); Paxos/Raft commit as the real answer; sagas, compensation, and why they have no isolation |

## Phase 5 — Scaling & Operations (Days 19–22, +22b/22c/22d)

| Day | Topic | What it covers |
|----|-------|----------------|
| 19 | Replication | Leader-follower, sync vs async, read replicas, **replication lag** & read-your-writes |
| 20 | Partitioning & sharding | Range/hash/directory sharding, the partition key, hot shards, resharding |
| 21 | CAP & SQL-vs-NoSQL | Consistency models, when relational vs document/KV/wide-column/graph, denormalization |
| 22 | App-tier data patterns | Connection pooling, the N+1 problem, batching, caching, outbox/idempotency across services |
| 22b | Postgres single node → cluster | One named engine end to end: WAL streaming replication, replication **slots**, `ANY k` quorum commit, Patroni failover & split-brain fencing, declarative partitioning vs **Citus** sharding |
| 22c | MariaDB single node → Galera cluster | Async binlog+GTID replication vs **Galera** virtually-synchronous multi-primary: certification-based replication, quorum/split-brain, flow control, GCache/IST/SST, TOI vs RSU, `wsrep_*` metrics — and when to pick it over Postgres |
| 22d | Connection pools & failover ⭐ | Pool knobs (`socketTimeout`, `maxConnectionAge`, validation interval) and the sweeper; the **VIP-switch pool-exhaustion incident** where RTO is set by the client, not the DB; LVS/IPVS/keepalived/VRRP vs client-side discovery (Sentinel) |
| — | **Capstone: e-commerce schema lab** | Design a schema, index it, run analytical queries, and demonstrate a transaction anomaly + its fix — all in `sqlite3` |

## Phase 6 — NoSQL & Specialized Stores (Days 23–29, +24b/24c/25b/27b/27c/29b)

Non-relational families by workload fit. Each is a labeled in-process simulation
of the engine's data model + access pattern (Python can't run the real engine).

| Day | Topic | What it covers |
|----|-------|----------------|
| 23 | NoSQL taxonomy & when to use | KV / document / wide-column / time-series / search / in-memory; BASE vs ACID; the "why not just Postgres" answer |
| 24 | Key-value & in-memory: Redis | Strings/hashes/lists/sets/sorted-sets/streams, TTL & eviction, caching patterns, pub/sub, persistence (RDB/AOF) |
| 24b | Redis in production ⭐ | RDB fork + copy-on-write, AOF rewrite; **async replication loses acked writes**; replication backlog, PSYNC partial vs full; Sentinel SDOWN→ODOWN→promote; Cluster's 16384 slots, CRC16, MOVED vs ASK, hash tags; pipelining vs MULTI/EXEC vs WATCH vs Lua |
| 24c | Skip list | The structure inside a Redis ZSET: an ordered linked list with geometric express lanes; coin-flip level assignment (no rebalance), expected O(log n) search/insert/delete, ZRANGEBYSCORE range scans; expected-vs-worst-case, and when a hash/balanced-tree/B+ tree wins instead — a **real** runnable skip list |
| 25 | Low-latency KV: Aerospike & Cassandra | Hybrid memory, partition-by-key, tunable consistency, LSM-tree vs B-tree, wide-column model |
| 25b | Aerospike internals | Digest → 4096 partitions → **sprigs** (red-black trees); the succession list is **deterministic, not elected**; roster/regime numbers in SC mode; durable deletes, tombstones & the tomb raider; XDR queues and hot-key batching |
| 26 | Wide-column: DynamoDB ⭐ | Partition key + sort key, **single-table design**, GSI/LSI, hot partitions, capacity/throttling, eventual vs strong reads |
| 27 | Document: MongoDB | Documents/collections, **embed vs reference**, schema flexibility, indexes, aggregation pipeline, sharding |
| 27b | Graph: Neo4j / property graph | Property-graph model (nodes/edges + properties), **index-free adjacency** (O(degree) hop vs O(log N) relational join), the anchor lookup, Cypher vs Gremlin, k-hop traversal / shortest path / fraud-ring cycles / co-purchase recs, and **why graphs shard badly** (min-cut, supernodes, cross-partition hops) |
| 27c | Graph processing frameworks (OLAP) | The OTHER half: whole-graph iterative analytics vs 27b's OLTP traversal. **Vertex-centric "think like a vertex" / Pregel BSP** (supersteps, message passing, vote-to-halt, barrier), why it beats an iterated SQL self-join, supersteps ≈ **diameter**, **edge-cut vs vertex-cut** partitioning (the supernode fix), BSP **barrier stragglers**; Pregel/**Giraph**/Spark **GraphX**/**GraphFrames** (motif finding) + **TigerGraph** (OLTP+OLAP in one) |
| 28 | Time-series DBs | InfluxDB/TimescaleDB/Prometheus model: tags vs fields, retention & downsampling, why relational struggles with metrics |
| 29 | Search: Elasticsearch ⭐ | Inverted index, analyzers/tokenization, **BM25 relevance**, aggregations, when search ≠ database |
| 29b | Elasticsearch: the distributed layer | Shard = Lucene index; immutable segments, refresh vs flush, the translog; coordinating→primary→replica indexing; **query-then-fetch** and deep-pagination cost; red/yellow/green (and why adding a node does *not* go yellow); node roles, shard sizing |
| — | **Capstone: polyglot persistence** | Pick the right store per workload for a product and justify it (cache + primary + search + metrics) |

## Phase 7 — OLAP / Analytics / Lakehouse & Distributed Query (Days 30–36, +34b/34c)

The analytical layer above Phase 6's operational stores — the OLAP/warehouse/
lakehouse world Uber and DE Shaw data-platform rounds probe. Day 30 uses a real
`sqlite3` star schema; the engine-specific days are labeled in-process simulations
of each mechanism.

| Day | Topic | What it covers |
|----|-------|----------------|
| 30 | OLAP vs OLTP & the landscape | Row vs column layout, the star schema, the engine-by-workload decision, ETL vs ELT — real `sqlite3` star schema + a decision model |
| 31 | Columnar storage & file formats | Parquet/ORC, projection I/O, dictionary/RLE encoding, zone-map data skipping / predicate pushdown, vectorized execution — the I/O math made concrete |
| 32 | Hive & the metastore | SQL-on-Hadoop, the metastore as shared catalog, partition pruning, schema-on-read, managed vs external tables |
| 33 | Trino/Presto ⭐ | Coordinator/worker MPP, partial/final aggregation, federated connectors (query in place), pushdown, the in-memory-pipeline speed/OOM tradeoff |
| 34 | Cloud warehouses | Storage/compute separation, micro-partition pruning, Snowflake credits vs BigQuery bytes-scanned pricing, concurrency isolation — Snowflake/BigQuery/Redshift |
| 34b | HyperLogLog: approximate distinct count | The algorithm behind `APPROX_COUNT_DISTINCT` (BigQuery/Redshift/Presto) and Redis `PFCOUNT`: why `COUNT(DISTINCT)` is O(n)+shuffle, leading-zero rank into m=2^p registers, harmonic-mean estimator, 1.04/√m accuracy knob, linear-counting small-range correction, merge=union — a **real** runnable HLL, not a simulation |
| 34c | Count-Min Sketch: approximate frequencies | Heavy hitters / top-K trending in fixed memory: a d×w counter grid + d hashes, add=bump-per-row, estimate=min-across-rows; ONE-SIDED error (never under-counts) bounded by εN w.p. 1−δ; merge=elementwise sum; CMS (frequency) vs HLL (cardinality) vs Bloom (membership) — a **real** runnable sketch |
| 35 | Real-time OLAP & HTAP ⭐ | ClickHouse MergeTree sparse index, Druid/Pinot rollup-at-ingest, SingleStore rowstore+columnstore HTAP, user-facing sub-second analytics |
| 36 | Lakehouse & table formats | Iceberg/Delta/Hudi: snapshot-log ACID, optimistic-commit concurrency, time travel, schema evolution by column ID, copy-on-write vs merge-on-read |
| — | **Capstone: pick-the-engine analytics lab** | Design a ride-hailing analytics stack — route each workload (OLTP, warehouse, Trino, real-time OLAP, Iceberg) to the right engine and price each choice |

## Phase 8 — Spark Internals / Query Engine / Delta Lakehouse (Days 37-41)

Databricks-loop depth: build the engine, the optimizer, the vectorized executor,
and the table format as working in-process models, then compose them. Day 36's
Iceberg/Delta/Hudi survey is the prerequisite; Day 40 goes deeper into Delta
specifically.

| Day | Topic | What it covers |
|-----|-------|----------------|
| 37 | Spark execution model ⭐ | Lazy lineage DAG, narrow vs wide deps, stage cutting at shuffle boundaries, simulated hash exchange, skew/spill, lineage recovery vs checkpointing — a working mini-Spark |
| 38 | Catalyst optimizer & AQE ⭐ | Logical-plan tree rewrites (pushdown, pruning, constant folding), size-based join strategy (broadcast/shuffle-hash/sort-merge, builds on Day 12c), AQE re-planning + skew-split at the stage barrier |
| 39 | Vectorized (Photon) execution ⭐ | Volcano next()-per-row vs columnar batches, selection vectors, late materialization, dictionary-aware filters — both engines built, 10^6-row measured speedup; Photon vs Tungsten |
| 40 | Delta Lake internals ⭐ | The _delta_log JSON actions, put-if-absent optimistic commits & conflict-by-op-type, time travel, checkpoints, OPTIMIZE/small files, Z-order bit interleaving + data skipping, schema enforcement/evolution, change feed |
| 41 | Lakehouse architecture round | Warehouse vs lake vs lakehouse, medallion (bronze/silver/gold + quarantine), Delta/Iceberg/Hudi commit protocols, Unity-style governance, the Databricks design-question walkthrough |
| — | **Capstone: mini lakehouse** | Delta ingest (writers racing) → file skipping → Catalyst rewrites → vectorized gold → AQE, every layer's win asserted against brute force |

---

## What this track deliberately leaves external

- **A specific engine's operational depth** (Postgres `VACUUM` tuning, MySQL
  replication config) — learn on the engine your target firm uses.
- **Query optimization at the executor level** — physical join algorithms
  (hash/merge/nested-loop) and cost-based-optimizer internals (selectivity,
  cardinality, join-order enumeration) are now covered in **Days 12b and 12c**.
  What remains external is your specific engine's *executor tuning knobs*
  (`work_mem`, `join_collapse_limit`, planner GUCs) — learn those on the engine
  your target firm runs.
