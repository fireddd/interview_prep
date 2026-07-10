# Databases — SQL & NoSQL — From Fundamentals to the Interview

A hands-on curriculum that takes a working engineer to **interview-ready on
databases** — the relational model, SQL query design, indexing internals,
transactions & isolation levels, how databases scale, and the **NoSQL / specialized
stores** (Redis, Aerospike, DynamoDB, MongoDB, time-series DBs, Elasticsearch)
you're expected to reach for when relational isn't the right tool. This is the
material that **Uber, DE Shaw, and general strong-tech SWE loops** actually probe:
"write this query," "why is this query slow," "what isolation level prevents this
anomaly," "how would you index this table," "how do you shard this," and "which
datastore would you pick for this workload and why."

Where the companion `system_design/` track teaches how systems fit together at
scale, this track teaches the **data layer underneath them** in depth.

## The differentiator: everything runs on real SQL

Most of this repo's systems tracks teach in Python and are honest that Python
only *simulates* the real thing. **This track is different.** It uses Python's
built-in `sqlite3` (no install, no server, stdlib only), so every lesson runs
**real SQL against a real database engine** — real joins, real transactions,
real `EXPLAIN QUERY PLAN` output showing an index being used or a full scan
happening. Where SQLite differs from Postgres/MySQL (isolation-level names, MVCC,
index types), each lesson says so explicitly and maps the concept back to what
the big engines do — because *that* is what the interviewer means.

Every `.py` file is a **standalone program with its own `main()`** — read it,
then run it and watch the queries execute.

## Technology days answer the five questions an interviewer actually asks

Days about *concepts* (the relational model, normalization, joins, isolation
levels) are written as explanations. Days about a **technology you would operate**
— Postgres, Galera, Redis, Cassandra, DynamoDB, MongoDB, Elasticsearch, Trino,
Spark, Delta Lake — follow the same five-section contract the `infra/` track uses,
because that is the shape of the conversation:

1. **How it works** — the real mechanism and the real data structures, plus the
   write path and the read path. Not marketing.
2. **When to use it** — the workloads it is genuinely right for.
3. **When NOT to use it** — the anti-patterns, *and what to reach for instead*.
4. **What to monitor** — real metric names, thresholds, and which one is the 3am
   page.
5. **Interview framing** — the questions asked, and at least one **common
   misconception** stated and corrected.

Each also names a **production pathology** — the failure that separates someone
who has run the thing from someone who has read about it. Postgres has transaction
ID wraparound; Cassandra brings deleted rows back if you skip `nodetool repair`
inside `gc_grace_seconds`; Redis stalls every client on one slow command; Spark's
runtime is its most skewed task; a time-series database dies of cardinality
explosion; Kubernetes throttles you at 40% average CPU.

## Layout

Layout is phase-first; each phase folder has `content/`, `exercises/`,
`capstone/`, `interview_questions.md`, `pop_quiz.md`, and `recall.md`:

```
dbms/
  phase1_relational_foundations/  # Days 1-4   — relational model, keys, normalization, ER→schema, SQL DDL/DML
  phase2_querying/                # Days 5-9   — SELECT/WHERE/NULL, JOINs, aggregation, subqueries/CTEs, window functions
  phase3_indexing/                # Days 10-13 — B-tree internals, index types, EXPLAIN/query plans, index design & pitfalls
  phase4_transactions/            # Days 14-18 — ACID, isolation levels & anomalies, locking & deadlocks, MVCC, the anomaly grid
  phase5_scaling/                 # Days 19-22 — replication, partitioning/sharding, CAP & SQL-vs-NoSQL, app-tier data patterns
  phase6_nosql/                   # Days 23-29 — NoSQL taxonomy, Redis, Aerospike, DynamoDB, MongoDB, time-series, Elasticsearch
  phase7_olap_analytics/          # Days 30-36 — OLAP vs OLTP, columnar storage, Hive metastore, Trino/Presto, cloud warehouses, real-time OLAP & HTAP (SingleStore), lakehouse table formats
  tests/                          # pytest harness (real-SQL unit tests + "every file runs" smoke test)
  SCHEDULE.md  PROGRESS.md
```

## How to use it

```
Per lesson:
  1. Read content/day_NN_*.py top to bottom, then RUN it and read the SQL output.
  2. Do exercises/exercise_day_NN.py — answer the quiz and write the query/DDL
     before revealing the reference solution below the "don't peek" line.
  3. At the end of a phase, answer interview_questions.md from cold memory.
```

Run anything directly:

```bash
cd dbms/phase2_querying/content && python3 day_09_window_functions.py
cd dbms/tests && python3 -m pytest -q
```

## NoSQL & specialized stores (Phase 6)

Phase 6 covers the non-relational families you're expected to know by name and
by workload fit: **key-value / in-memory** (Redis, Aerospike), **wide-column**
(DynamoDB, Cassandra), **document** (MongoDB), **time-series** (InfluxDB/
TimescaleDB/Prometheus), and **search** (Elasticsearch). Python's stdlib can't
run these engines, so — exactly like the repo's `lld/` distributed-systems
lessons — each is taught as a **clearly-labeled in-process simulation** that
reproduces the *data model and access pattern* (DynamoDB partition+sort keys and
single-table design, Redis data structures, an Elasticsearch inverted index with
BM25 scoring, time-series retention/downsampling), plus the tradeoffs and "when
would you pick this" that interviewers actually test. Every simulation says what
the real engine does differently.

## OLAP, warehousing & distributed query (Phase 7)

Phase 6 covers the *operational* stores; Phase 7 covers the **analytical** layer
above them — the OLAP/warehouse/lakehouse world that Uber and DE Shaw data-
platform rounds probe. It answers "why not just Postgres for analytics" and teaches
the engine-by-workload decision: **columnar storage** and the I/O math that makes
it fast (Day 31), the **Hive metastore** and partition pruning (Day 32),
**Trino/Presto** federated MPP query (Day 33), **cloud warehouses** and their
storage/compute-separation pricing — Snowflake vs BigQuery vs Redshift (Day 34),
**real-time OLAP & HTAP** — ClickHouse, Druid/Pinot, SingleStore (Day 35), and
**lakehouse table formats** — Iceberg/Delta/Hudi giving ACID + time travel on a
data lake (Day 36). Day 30 uses a real `sqlite3` star schema to make the OLAP
query shape concrete; the engine-specific days are labeled in-process simulations
that reproduce each mechanism (granule skipping, optimistic-commit ACID, MPP
partial/final aggregation) with the "how the real engine differs" caveats.

## Why databases for Uber / DE Shaw / SWE loops

These loops reliably include a database round or heavy database sub-questions:

- **Query design under a clock** — joins, `GROUP BY … HAVING`, correlated
  subqueries, and especially **window functions** (running totals, top-N-per-
  group, `LAG`/`LEAD`), which are the single most common "advanced SQL" ask.
- **"Why is this slow?"** — reading a query plan, understanding B-tree indexes,
  the leftmost-prefix rule, covering indexes, and when an index is *not* used.
- **Transactions & isolation** — DE Shaw in particular probes ACID, the four
  isolation levels, and exactly which anomaly (dirty read, non-repeatable read,
  phantom, lost update, write skew) each one permits.
- **Scaling the data tier** — replication and read replicas, sharding/partition
  keys, when to denormalize, and SQL-vs-NoSQL tradeoffs — the bridge into the
  `system_design/` track.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day plan and
[`PROGRESS.md`](PROGRESS.md) to track completion.
