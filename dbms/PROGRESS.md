# Progress Tracker — Databases & SQL

> **End-of-phase quiz:** No per-day scores are tracked. At the end of each phase (or week for weekly-structured tracks), Claude quizzes me verbally on that phase's material to test retention; weak spots are noted for review.

## Status Legend

| Symbol | Meaning |
|--------|---------|
| ⬜ | Not started |
| 🟡 | In progress |
| ✅ | Completed |
| 🔁 | Needs review |

---

## Phase 1: Relational Foundations

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 1 | Relational model & keys | ⬜ | ⬜ | |
| 2 | Normalization | ⬜ | ⬜ | |
| 3 | ER modeling → schema | ⬜ | ⬜ | |
| 4 | SQL DDL & DML | ⬜ | ⬜ | |
| — | **Capstone: normalize and model** | ⬜ | — | |

## Phase 2: Querying

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 5 | SELECT, WHERE & NULL | ⬜ | ⬜ | |
| 6 | JOINs | ⬜ | ⬜ | |
| 7 | Aggregation | ⬜ | ⬜ | |
| 8 | Subqueries & CTEs | ⬜ | ⬜ | |
| 9 | Window functions ⭐ | ⬜ | ⬜ | |
| — | **Capstone: analytics query lab** | ⬜ | — | |

## Phase 3: Indexing

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 10 | B-tree index internals | ⬜ | ⬜ | |
| 11 | Index types & leftmost-prefix | ⬜ | ⬜ | |
| 12 | EXPLAIN & query plans ⭐ | ⬜ | ⬜ | |
| 12b | Physical join algorithms | ⬜ | — | |
| 12c | Cost-based optimizer internals | ⬜ | — | |
| 13 | Index design & pitfalls | ⬜ | ⬜ | |
| 13b | Spatial indexes: the R-tree | ⬜ | — | MBR, overlap, quadratic split, best-first k-NN; vs geohash/S2/H3 |
| — | **Capstone: index tuning lab** | ⬜ | — | |

## Phase 4: Transactions & Concurrency

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 14 | ACID & transactions | ⬜ | ⬜ | |
| 15 | Isolation levels & anomalies ⭐ | ⬜ | ⬜ | |
| 16 | Locking & deadlocks | ⬜ | ⬜ | |
| 16b | Optimistic vs pessimistic concurrency ⭐ | ⬜ | ⬜ | |
| 17 | MVCC | ⬜ | ⬜ | |
| 18 | The anomaly grid | ⬜ | ⬜ | |
| 18b | Distributed transactions: 2PC/3PC/Saga | ⬜ | — | Why 2PC blocks, why 3PC is unsafe, Paxos commit, saga compensation |
| — | **Capstone: transaction anomaly lab** | ⬜ | — | |

## Phase 5: Scaling & Operations

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 19 | Replication | ⬜ | ⬜ | |
| 20 | Partitioning & sharding | ⬜ | ⬜ | |
| 21 | CAP & SQL-vs-NoSQL | ⬜ | ⬜ | |
| 22 | App-tier data patterns | ⬜ | ⬜ | |
| 22b | Postgres single node → cluster | ⬜ | — | Streaming repl, slots, quorum commit, Patroni failover, Citus |
| 22c | MariaDB single node → Galera cluster | ⬜ | — | Async binlog vs virtually-synchronous multi-primary certification; GCache/IST/SST, TOI vs RSU |
| 22d | Connection pools & failover | ⬜ | — | Pool sweeper, socketTimeout, the VIP-switch pool-exhaustion incident; LVS/VRRP vs client-side discovery |
| — | **Capstone: e-commerce schema lab** | ⬜ | — | |

## Phase 6: NoSQL & Specialized Stores

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 23 | NoSQL taxonomy & when to use | ⬜ | ⬜ | |
| 24 | Key-value & in-memory: Redis | ⬜ | ⬜ | |
| 24b | Redis in production: persistence, replication, Sentinel, Cluster | ⬜ | — | RDB/COW, AOF rewrite, PSYNC, SDOWN/ODOWN, 16384 hash slots, MOVED vs ASK, MULTI vs WATCH vs Lua |
| 24c | Skip list (the structure inside a Redis ZSET) | ⬜ | ⬜ | Express-lane linked list, coin-flip levels, expected O(log n) search/insert/delete + range scans; why not a balanced tree |
| 25 | Low-latency KV: Aerospike & Cassandra | ⬜ | ⬜ | |
| 25b | Aerospike internals | ⬜ | — | Sprigs, deterministic succession list (no election), roster/regime SC mode, durable deletes, XDR |
| 26 | Wide-column: DynamoDB ⭐ | ⬜ | ⬜ | |
| 27 | Document: MongoDB | ⬜ | ⬜ | |
| 27b | Graph: Neo4j / property graph | ⬜ | ⬜ | |
| 27c | Graph processing frameworks (Pregel/BSP) | ⬜ | — | Vertex-centric "think like a vertex", supersteps + vote-to-halt, GraphFrames/GraphX/Giraph, edge-cut vs vertex-cut, BSP barrier stragglers, TigerGraph OLTP+OLAP |
| 28 | Time-series DBs | ⬜ | ⬜ | |
| 29 | Search: Elasticsearch ⭐ | ⬜ | ⬜ | |
| 29b | Elasticsearch: the distributed layer | ⬜ | — | Segments/translog/refresh, coordinating→primary→replica, query-then-fetch, cluster health |
| — | **Capstone: polyglot persistence** | ⬜ | — | |

## Phase 7: OLAP / Analytics / Lakehouse & Distributed Query

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 30 | OLAP vs OLTP & the landscape | ⬜ | ⬜ | |
| 31 | Columnar storage & file formats | ⬜ | ⬜ | |
| 32 | Hive & the metastore | ⬜ | ⬜ | |
| 33 | Trino/Presto ⭐ | ⬜ | ⬜ | |
| 34 | Cloud warehouses | ⬜ | ⬜ | |
| 34b | HyperLogLog: approximate distinct count | ⬜ | ⬜ | The algorithm behind APPROX_COUNT_DISTINCT / Redis PFCOUNT; leading-zero rank, harmonic mean, 1.04/√m, linear-counting correction, merge = union |
| 34c | Count-Min Sketch: approximate frequencies | ⬜ | ⬜ | Heavy hitters / top-K in fixed memory; d×w counters, min across rows, one-sided error <= εN, merge = sum; CMS vs HLL vs Bloom |
| 35 | Real-time OLAP & HTAP ⭐ | ⬜ | ⬜ | |
| 36 | Lakehouse & table formats | ⬜ | ⬜ | |
| — | **Capstone: pick-the-engine analytics lab** | ⬜ | — | |

## Phase 8: Spark Internals / Query Engine / Delta Lakehouse

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 37 | Spark execution model ⭐ | ⬜ | ⬜ | |
| 38 | Catalyst optimizer & AQE ⭐ | ⬜ | ⬜ | |
| 39 | Vectorized (Photon) execution ⭐ | ⬜ | ⬜ | |
| 40 | Delta Lake internals ⭐ | ⬜ | ⬜ | |
| 41 | Lakehouse architecture round | ⬜ | ⬜ | |
| — | **Capstone: mini lakehouse end to end** | ⬜ | — | |
