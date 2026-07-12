# Interview Questions — phase8_spark_lakehouse

_DBMS curriculum, Phase 8 (Spark Internals / Query Engine / Delta Lakehouse). Calibrated for Databricks senior/staff loops (also lands at Snowflake, Uber, Netflix, Amazon). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that prepares you for each._

## Internals probes (Days 37–39: engine, optimizer, Photon)

- "Walk me through EXACTLY what happens between `df.groupBy(...).sum().collect()` and bytes coming back — lineage, stages, tasks, shuffle." — Databricks (Day 37)
- "Narrow vs wide dependency — define them by which parent partitions an output partition needs, and tell me why one forces a stage cut and the other fuses." — Databricks (Day 37)
- "Why is the shuffle the expensive step? Name every cost a record pays crossing it, and why the stage boundary is also a scheduling barrier." — Uber (Day 37)
- "Stage 4 of 5 has 200 tasks; 198 finished in a minute, 2 have run for an hour and are spilling. Diagnose and give me three fixes." — Databricks, the skew incident (Day 37)
- "An executor dies mid-job. Explain recovery via lineage — and where the lineage story breaks down, and what checkpointing buys you." — Amazon EMR (Day 37)
- "Why does `reduceByKey` beat `groupByKey` for a word count at scale?" — Netflix (Day 37; map-side combine shrinks the exchange)
- "What is Catalyst, phase by phase: logical plan, rule-based rewrites, physical planning, codegen. Why are rewrites tree transforms run to fixed point?" — Databricks (Day 38)
- "Prove predicate pushdown and column pruning are pure wins: what counter goes down, and what must never change?" — Snowflake (Day 38)
- "When does Spark broadcast a join vs shuffle-hash vs sort-merge? What inputs drive the decision and why is sort-merge the robust default?" — Databricks (Day 38)
- "Your stats said 10M rows, the filtered input was 200. What did the planner do wrong, and how does AQE fix it at runtime — where does it get true sizes for free?" — Databricks (Day 38)
- "AQE splits a skewed partition of a sort-merge join. Why is that legal for a join, and what must be duplicated? Why is it NOT legal for an aggregation?" — Databricks (Day 38)
- "Cardinality estimation: how does 1/NDV selectivity and the 1/max(NDV) join estimator go wrong in practice? (Correlated columns, skew, UDFs.)" — Google (Day 38, building on day_12c)
- "Volcano iterator model: what does next()-per-row cost at a billion rows, and what are the THREE mechanisms by which vectorized execution wins?" — Databricks (Day 39)
- "What is a selection vector and what is late materialization? Walk a filter + aggregate through a column batch." — Databricks/Photon (Day 39)
- "Why did Databricks build Photon in C++ instead of extending Tungsten's whole-stage codegen? Give the engineering argument, not just 'SIMD'." — Databricks, the house question (Day 39)
- "How does dictionary encoding speed up execution, not just storage?" — ClickHouse-style (Day 39, ties Day 31)
- "My executor keeps getting OOM-killed with exit 137 but the JVM heap looks fine — what is memoryOverhead and why is IT the culprit?" — Databricks (Day 37)
- "Why is `spark.sql.shuffle.partitions=200` almost always wrong, and debunk 'Spark is in-memory so it's fast.'" — Uber (Day 37)
- "I wrapped a filter in a Python UDF and the job crawled — name the THREE things that UDF did to the optimizer." — Databricks (Day 38)
- "Read me this physical plan: what do `PushedFilters`, `BroadcastHashJoin` vs `SortMergeJoin`, `WholeStageCodegen`, and `AdaptiveSparkPlan isFinalPlan=true` each tell you?" — Databricks (Day 38)
- "Photon silently fell back to the row engine on one column — why did we lose the speedup, how would you catch it, and why does vectorization do nothing for a shuffle-bound job?" — Databricks/Photon (Day 39)

## Internals probes (Day 40: Delta)

- "`ls` a Delta table for me. What's in `_delta_log/`, and what are the five action types in a commit file?" — Databricks (Day 40)
- "Two jobs commit version N+1 simultaneously. Walk the loser's exact steps for a blind append vs a DELETE racing an OPTIMIZE. Where does ACID come from with no lock server?" — Databricks (Day 40)
- "Why was running Delta on S3 harder than on ADLS/GCS until 2024, and what changed?" — Databricks (Day 40; atomic put-if-absent / conditional writes)
- "What is time travel mechanically? Why do checkpoints exist and what breaks operationally without them on a table with 100k commits?" — Netflix (Day 40)
- "The small-files problem: how does a streaming writer create it, why does it murder read performance on object storage, and what does OPTIMIZE do — including why dataChange=false matters to a downstream stream?" — Databricks war story (Day 40)
- "Explain Z-ordering from the bits up: why can't a linear sort prune on a second column, and what does interleaving bits do to each file's min/max stats?" — Databricks (Day 40)
- "Schema enforcement vs schema evolution — what happens to old data files when I add a column, and what do readers do?" — Databricks (Day 40)
- "How would you stream incrementally out of a Delta table? What does the reader checkpoint, and which commits must it skip?" — Uber (Day 40, change feed)
- "Delta vs Iceberg vs Hudi: compare the COMMIT protocols specifically — file-create race vs catalog pointer CAS vs timeline — and tell me when each design bites." — Netflix/Databricks (Day 41, building on Day 36)
- "Z-ORDER vs `ORDER BY (a, b)`: why does the plain sort only let me prune on `a`?" — Databricks (Day 40)
- "What are deletion vectors, and how do they move Delta toward merge-on-read?" — Databricks (Day 40)

## Design probes (Day 41 + capstone)

- "Design ingestion + analytics for 1M ride events/min on a lakehouse: landing, bronze/silver/gold, late and malformed data, small files, and what the BI dashboard actually queries. Justify every layer." — Databricks design round (Day 41)
- "Where do bad records go? Defend quarantine against both 'drop them' and 'fail the batch'." — Databricks (Day 41)
- "Lakehouse vs warehouse vs two-tier lake+warehouse: argue all three, then tell me when you'd STILL pick the plain warehouse." — Snowflake vs Databricks framing (Day 41)
- "You own a 500TB silver table queried by region and by date. Partitioning, Z-ordering, OPTIMIZE cadence, VACUUM policy — what do you set and why?" — Databricks staff-level ops probe (Days 40–41)
- "What does Unity Catalog add on top of the table format? Namespace, ACLs, lineage, credential vending — why per-engine grants don't scale." — Databricks (Day 41)
- "Take your mini stack end to end: a query arrives — show me file pruning from table-format stats, then the optimizer's pushdown, then vectorized execution, then where AQE kicks in." — the capstone walk (capstone_mini_lakehouse)
- "'Object storage is not a filesystem' — give me the three ways it differs from POSIX and how each one shaped Delta/Iceberg's design (manifests, checkpoints, put-if-absent, compaction)." — Databricks (Day 41)
- "A colleague says the lakehouse is 'just Parquet on S3' — correct them precisely." — Snowflake vs Databricks framing (Day 41)
- "Tell me about a data pipeline you'd rebuild today as a lakehouse and exactly which failure it would have prevented." — behavioral-technical hybrid (whole phase)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point. `↳ Src:` links the Medium article each item traces to._

- "Walk me through EXACTLY what happens internally when I run a Spark DataFrame join on two billion-row tables." — Databricks (Day 37, 38)
  - ↳ Twist: logical plan → Catalyst rewrites → physical planning picks the join STRATEGY (broadcast vs sort-merge vs shuffle-hash) from stats; then the shuffle mechanics — partition by join key, spill to disk when a partition won't fit, and what happens when one key is SKEWED.
- "Let's say we need to process terabytes of data every 10 minutes. You're using Databricks. How would you design that?" — Databricks (Day 41)
  - ↳ Src: [Design a Spark job that processes TB every 10 min](https://afroinfotech.medium.com/how-i-answered-design-a-spark-job-that-processes-terabytes-of-data-every-10-minutes-on-d4e25e89f6b2)
  - ↳ Twist: Auto Loader / Kafka source with CHECKPOINTED offsets for exactly-once, MERGE into silver for idempotent upserts, watermarks for late data, and OPTIMIZE (with `dataChange=false`) so the streaming writer's small files don't murder downstream reads or break an incremental reader.
  - ↳ Lesson: the opening move that scores is CLARIFY-first — ask source (Kafka / Event Hubs / cloud files), format (JSON / Parquet / CSV), and SLA before you touch `spark.read`. This "tests much more than Spark syntax": architecting under a hard TB/10-min latency+throughput constraint.
- "Your join between a fact table and a dimension table runs for 6 hours. The Spark UI shows 199 tasks complete in 2 minutes and 1 task running for the remaining 5 hours and 58 minutes — diagnose and fix. Salt, skew-join hint, or broadcast?" — Databricks (Day 37, 38)
  - ↳ Src: [The 10 Spark Interview Problems I Kept Getting Wrong](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: one hot key funnels all its rows to a single task (data skew). BROADCAST if the OTHER side fits in memory (kills the shuffle entirely); AQE skew-join or a manual SALT (random suffix on the hot key, join, then re-aggregate) when both sides are large and one key is hot; a plain repartition just redistributes evenly — it does NOT fix a single hot key.
- "You have 2 DataFrames — 500 million rows (transactions) and 50,000 rows (store_locations). You join on store_id and it takes 45 minutes. Why, and what's the fix?" — Databricks (Day 38)
  - ↳ Src: [The 10 Spark Interview Problems](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: the small side is under the broadcast threshold — a default sort-merge join shuffles all 500M rows for nothing. `broadcast(store_locations)` ships the 50k dim to every executor and drops the exchange; the follow-up is "what if it grows past `autoBroadcastJoinThreshold`" (10MB default) and why AQE can flip the strategy at runtime once it sees the true post-filter size.
- "You have a DataFrame with 2,000 partitions after a wide transformation and need to write 100 Parquet files. Do you use `repartition(100)` or `coalesce(100)`?" — Databricks (Day 37)
  - ↳ Src: [The 10 Spark Interview Problems](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: `coalesce` avoids a full shuffle (merges existing partitions) but can leave the 100 unbalanced and starve parallelism upstream; `repartition` forces a shuffle for even sizes. Coalesce for a pure narrowing write, repartition when skew across the 2,000 would make the 100 lopsided.
- "You read a 10TB Parquet table, join it with a 1GB table, then filter `region = 'US'` — but Spark reads all 10TB before applying the filter. Why, and how do you push it down?" — Databricks (Day 38)
  - ↳ Src: [The 10 Spark Interview Problems](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: the filter sits ABOVE the join in the logical plan, so Catalyst can't automatically push it through to the scan; filter before the join (or partition/Z-order on region so file-skipping prunes at the source) to turn a 10TB scan into a few hundred GB.
- "Your Spark job fails with `java.lang.OutOfMemoryError: Java heap space` during a `groupBy` aggregation, yet the data fits in the cluster's total memory. Why?" — Databricks (Day 37)
  - ↳ Src: [The 10 Spark Interview Problems](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: "fits in total memory" is the trap — a single skewed group must fit on ONE executor's heap during the shuffle. Fix with more shuffle partitions, a salted pre-aggregate, or `reduceByKey`-style map-side combine so no one reducer holds the whole hot key.
- "Under what conditions would you force a shuffle-hash join instead of Spark's default sort-merge join?" — Databricks (Day 38)
  - ↳ Src: [The 10 Spark Interview Problems](https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5)
  - ↳ Twist: sort-merge is the robust default because it spills; shuffle-hash wins when one side is small enough to build an in-memory hash table per partition and you skip the sort, but it risks OOM if that side is bigger than you think — that's exactly why Spark defaults to sort-merge.
