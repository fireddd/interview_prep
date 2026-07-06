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

## Design probes (Day 41 + capstone)

- "Design ingestion + analytics for 1M ride events/min on a lakehouse: landing, bronze/silver/gold, late and malformed data, small files, and what the BI dashboard actually queries. Justify every layer." — Databricks design round (Day 41)
- "Where do bad records go? Defend quarantine against both 'drop them' and 'fail the batch'." — Databricks (Day 41)
- "Lakehouse vs warehouse vs two-tier lake+warehouse: argue all three, then tell me when you'd STILL pick the plain warehouse." — Snowflake vs Databricks framing (Day 41)
- "You own a 500TB silver table queried by region and by date. Partitioning, Z-ordering, OPTIMIZE cadence, VACUUM policy — what do you set and why?" — Databricks staff-level ops probe (Days 40–41)
- "What does Unity Catalog add on top of the table format? Namespace, ACLs, lineage, credential vending — why per-engine grants don't scale." — Databricks (Day 41)
- "Take your mini stack end to end: a query arrives — show me file pruning from table-format stats, then the optimizer's pushdown, then vectorized execution, then where AQE kicks in." — the capstone walk (capstone_mini_lakehouse)
- "Tell me about a data pipeline you'd rebuild today as a lakehouse and exactly which failure it would have prevented." — behavioral-technical hybrid (whole phase)
