# Interview Questions — phase7_olap_analytics

_DBMS curriculum, Phase 7 (OLAP / Analytics / Lakehouse & Distributed Query). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that prepares you for each._

- "Your app's Postgres is melting under the analysts' `GROUP BY` over a billion rows. What class of system do you reach for, and WHY is it a different engine rather than a bigger box?" — Uber (Day 30)
- "Contrast OLTP and OLAP across workload, query shape, storage layout, and latency. Give the one-sentence question each answers." — DE Shaw (Day 30)
- "What is a star schema, and why do analytics systems DENORMALIZE when OLTP normalizes to 3NF?" — Amazon (Day 30)
- "ETL vs ELT — what changed, and why did the industry move to ELT?" — Databricks (Day 30)
- "Why does a column store read so much less than a row store for `SUM(amount)` on a 200-column table? Put a number on it." — Snowflake (Day 31)
- "Walk me through how a columnar file compresses a low-cardinality column. When does dictionary encoding win, and when does RLE?" — Databricks (Day 31)
- "What lives in a Parquet footer, and how does predicate pushdown use it to skip data? Why must the data be sorted on the filter column?" — Uber (Day 31)
- "Explain vectorized execution and why it's the other half of the column-store win beyond I/O." — ClickHouse-style (Day 31)
- "What does the Hive metastore actually store, and why did decoupling the catalog from the engine matter?" — Airbnb (Day 32)
- "Explain partition pruning. What goes wrong if you partition a table on a high-cardinality column like user_id?" — Uber (Day 32)
- "Schema-on-read vs schema-on-write — where does a schema/data mismatch surface, and what's the operational consequence?" — Meta (Day 32)
- "Managed vs external table: what does DROP do to the data, and which do you default to on a shared lake?" — Cloudera-style (Day 32)
- "You have data in HDFS/S3, a Postgres, and a Kafka topic. How do you run ONE SQL query across all of it without copying everything into one place?" — Uber (Day 33)
- "Walk me through how Trino executes a distributed GROUP BY — coordinator, workers, splits, partial vs final aggregate, exchange." — Meta (Day 33)
- "Why is Trino interactive where Hive is batch? What's the price of its in-memory pipelined model?" — Netflix (Day 33)
- "What is pushdown, and why can one federated query be fast and another painfully slow across the same two connectors?" — Amazon/Athena (Day 33)
- "What single architectural change defines the cloud data warehouse, and what does it let you do that a classic MPP database couldn't?" — Snowflake (Day 34)
- "Snowflake bills credits; BigQuery bills bytes scanned. How does each pricing model change the way you optimize the SAME query?" — Google (Day 34)
- "What is a micro-partition, and how does automatic pruning use it? How is that different from a manual index?" — Snowflake (Day 34)
- "Explain concurrency isolation in a cloud warehouse — how do the ETL job, the BI dashboard, and a data scientist run without contending?" — Amazon/Redshift (Day 34)
- "Your `APPROX_COUNT_DISTINCT` returned 4.99M, not 5M — is that a bug? What algorithm runs under it, and why would you accept the error?" — Google (Day 34b)
- "Explain HyperLogLog: why is `COUNT(DISTINCT)` O(n) memory, and how does HLL count billions of uniques in ~12 KB? What's the accuracy knob?" — Snowflake (Day 34b)
- "How would you count distinct users across 365 daily shards without re-scanning the raw events? What property of the sketch makes that work?" — Databricks (Day 34b)
- "When would you NOT use HyperLogLog / `APPROX_COUNT_DISTINCT`, and can you use it for membership or intersections?" — Redis-style (Day 34b)
- "Find the top-K trending search terms from a firehose you can't store. What structure, and what's its error guarantee?" — Databricks (Day 34c)
- "How does a Count-Min Sketch estimate a key's frequency, and why does it never under-count?" — Google (Day 34c) *(answer: d×w counters, min across rows; collisions only add)*
- "Count-Min vs HyperLogLog vs Bloom filter — which answers which question?" — DE Shaw (Day 34c) *(answer: frequency vs cardinality vs membership)*
- "Why can't a Count-Min Sketch alone tell you WHICH keys are the heavy hitters?" — Reddit-style (Day 34c) *(answer: it stores no keys; pair with a heap of candidates)*
- "A batch warehouse can't power a live user-facing dashboard. What's the difference in latency and freshness, and what engine do you use instead?" — Uber/Pinot (Day 35)
- "Explain ClickHouse's MergeTree sparse primary index. Why 'sparse', and how does it make a range scan touch only a few granules?" — ClickHouse-style (Day 35)
- "What does rollup-at-ingest (Druid/Pinot) buy you, and what do you give up?" — LinkedIn/Pinot (Day 35)
- "What is HTAP, and what problem does SingleStore's rowstore+columnstore design solve? When would you still NOT use it?" — SingleStore-style (Day 35)
- "What's wrong with the Hive 'a table is a directory of files' model — atomicity, isolation, schema evolution — and how does a table format fix it?" — Netflix (Day 36)
- "Explain how Iceberg/Delta give ACID on object storage with no locks. Walk me through the optimistic-commit protocol when two writers race." — Databricks (Day 36)
- "How does time travel and rollback fall out of the snapshot-log design? Why evolve schema by column ID instead of name?" — Netflix (Day 36)
- "Copy-on-write vs merge-on-read — which do you pick for a write-heavy CDC table, and what does each cost at read time?" — Uber/Hudi (Day 36)
- "An analyst's `GROUP BY` is hammering the OLTP primary — explain WHY it also slows the unrelated point lookups, not just itself." — DE Shaw (Day 30)
- "Someone says 'columnar is always faster, migrate everything' — push back." — Amazon (Day 30)
- "Walk the full Parquet hierarchy (file → row group → column chunk → page) and tell me why row-group size is a tuning knob." — Snowflake (Day 31)
- "Distinguish projection pushdown from predicate pushdown, and debunk 'Parquet is fast because it's compressed.'" — Databricks (Day 31)
- "Why is changing one row in a Parquet-backed table a whole-file rewrite, and how does Parquet keep a nested/repeated field columnar?" — Uber (Day 31)
- "Our Hive table has millions of partitions and `MSCK REPAIR` took planning down for an hour — diagnose it." — Uber (Day 32)
- "Name the four decoupled layers behind 'Hive,' and explain how its lack of atomicity gave birth to Iceberg/Delta." — Netflix (Day 32)
- "A Trino query dies at 90% with `EXCEEDED_LOCAL_MEMORY_LIMIT` — talk me out of just adding memory." — Amazon/Athena (Day 33)
- "When does Trino broadcast vs partition a join, why does its CBO get it wrong on a data lake, and what is dynamic filtering?" — Meta (Day 33)
- "A team's Snowflake/BigQuery bill 10x'd overnight — give me the three usual suspects and the fix for each." — Google (Day 34)
- "Explain zero-copy clone and time travel, and why 'separation of storage and compute' does NOT mean compute is free." — Snowflake (Day 34)
- "Our Pinot p99 fell off a cliff right after we switched to streaming ingestion — walk the diagnosis." — Uber/Pinot (Day 35)
- "Explain Pinot's star-tree and its upsert primary-key→docId map, including the two constraints upserts impose." — LinkedIn (Day 35)
- "Why do I still see duplicate rows in ClickHouse right after insert, and what is the `Too many parts` error protecting against?" — ClickHouse-style (Day 35)
- "With no atomic rename on S3, how do Iceberg/Delta make a commit atomic — and why was Delta-on-S3 special before 2024?" — Databricks (Day 36)
- "You set VACUUM retention to 1 day on a table people time-travel and long-running jobs read. What just broke?" — Netflix (Day 36)
- "Design the analytics platform for a ride-hailing company end to end: where do raw events land, which engine serves the finance report, the analyst's ad-hoc federated query, the live driver dashboard, and how do you give the lake ACID — and justify the cost of each." — Uber (Capstone)
- "Give me a data-platform design where you deliberately used more than one analytical engine. How did you decide the boundary, and how did you keep costs sane?" — DE Shaw (Capstone)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point. `↳ Src:` links the Medium article each item traces to._

- "Let's say we need to process terabytes of data every 10 minutes — pick the source, the format, and defend the scale/cost/reliability tradeoffs." — Databricks (Day 41)
  - ↳ Src: [Design a Spark job that processes TB every 10 min](https://afroinfotech.medium.com/how-i-answered-design-a-spark-job-that-processes-terabytes-of-data-every-10-minutes-on-d4e25e89f6b2)
  - ↳ Twist: micro-batch Structured Streaming off Kafka or cloud files (Auto Loader); land raw/semi-structured data as-is (schema-on-read), then bronze→silver→gold; handle LATE and OUT-OF-ORDER events with event-time WATERMARKS, and keep the small-files problem in check (OPTIMIZE) so the BI layer stays fast.
  - ↳ Lesson: clarify source / format / SLA BEFORE designing — the reported prompt rewards requirements-gathering over jumping to `spark.read`.
- "Write a PySpark expression for a 7-day rolling average of daily_revenue, partitioned by store_id and ordered by transaction_date." — Databricks (Day 09-adjacent window frames)
  - ↳ Src: [The 10 Spark Interview Problems I Kept Getting Wrong](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: `avg(...).over(Window.partitionBy("store_id").orderBy("transaction_date").rowsBetween(-6, 0))` — the trap is ROWS vs RANGE: ROWS counts 7 physical rows, RANGE counts a 7-DAY window, and they diverge the moment a store has a gap day.
- "A dashboard filters by region and by day but the files aren't laid out for it — explain data skipping and Z-ordering, and when a plain partition + sort beats Z-order." — Databricks (Day 36)
  - ↳ Twist: data skipping prunes files via min/max stats, so the filter column must correlate with physical layout; Z-order interleaves bits so BOTH region and day prune from one layout; but if you almost always filter ONE column, partition by it and sort — a linear sort prunes the leading column better than Z-order does.
