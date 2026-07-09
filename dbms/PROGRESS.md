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
| — | **Capstone: transaction anomaly lab** | ⬜ | — | |

## Phase 5: Scaling & Operations

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 19 | Replication | ⬜ | ⬜ | |
| 20 | Partitioning & sharding | ⬜ | ⬜ | |
| 21 | CAP & SQL-vs-NoSQL | ⬜ | ⬜ | |
| 22 | App-tier data patterns | ⬜ | ⬜ | |
| 22b | Postgres single node → cluster | ⬜ | — | Streaming repl, slots, quorum commit, Patroni failover, Citus |
| 22c | MariaDB single node → Galera cluster | ⬜ | — | Async binlog vs synchronous multi-primary certification |
| — | **Capstone: e-commerce schema lab** | ⬜ | — | |

## Phase 6: NoSQL & Specialized Stores

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 23 | NoSQL taxonomy & when to use | ⬜ | ⬜ | |
| 24 | Key-value & in-memory: Redis | ⬜ | ⬜ | |
| 25 | Low-latency KV: Aerospike & Cassandra | ⬜ | ⬜ | |
| 26 | Wide-column: DynamoDB ⭐ | ⬜ | ⬜ | |
| 27 | Document: MongoDB | ⬜ | ⬜ | |
| 28 | Time-series DBs | ⬜ | ⬜ | |
| 29 | Search: Elasticsearch ⭐ | ⬜ | ⬜ | |
| — | **Capstone: polyglot persistence** | ⬜ | — | |

## Phase 7: OLAP / Analytics / Lakehouse & Distributed Query

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 30 | OLAP vs OLTP & the landscape | ⬜ | ⬜ | |
| 31 | Columnar storage & file formats | ⬜ | ⬜ | |
| 32 | Hive & the metastore | ⬜ | ⬜ | |
| 33 | Trino/Presto ⭐ | ⬜ | ⬜ | |
| 34 | Cloud warehouses | ⬜ | ⬜ | |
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
