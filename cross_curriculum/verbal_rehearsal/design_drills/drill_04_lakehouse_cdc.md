# Design Drill 04 — Lakehouse Ingestion + CDC (Target: Databricks)

_A 45-minute HLD round, out loud. Continuously replicate operational databases into an analytics lakehouse via change-data-capture — the exact shape of problem Databricks interviews for, testing log-based CDC, exactly-once semantics, schema evolution, and table-format mechanics._

## For Claude (interviewer instructions)

You are the interviewer, 45-minute clock (framework in `cross_curriculum/system_design_methodology.py`). Prompt verbatim; hold reveals; ≥6 interruptions. The traps: candidates who say "Debezium + Kafka + Delta, done" without owning ordering/dedup/schema-drift, and candidates who batch-dump nightly and ignore the freshness requirement. Push mechanics: HOW is a deleted row represented, HOW is exactly-once achieved, WHERE do late events go. Grade with the rubric, then run the checklist together.

## Opening prompt (read verbatim)

> "We have 200 operational Postgres and MySQL databases across the company. Analysts want to query current-state replicas of those tables in the lakehouse with data no more than 5 minutes stale. Design the ingestion platform: change capture, transport, landing, and the tables analysts actually query."

## Staged reveals

- **Scale (when asked):** ~8,000 tables total; aggregate change rate ~150K row-changes/s at peak, heavily skewed (top 20 tables = 80% of volume); largest table 5B rows. Analysts run ~5K queries/day; a few tables also feed ML features.
- **Semantics (when asked):** analysts need *current state* (upserted), not append-only history — but the audit team ALSO wants full change history for 5 tables (ledger-adjacent).
- **Stage 2 (~min 15):** "A team runs `ALTER TABLE orders ADD COLUMN refund_reason TEXT` at noon, and another renames a column next week. What happens in your pipeline — automatically — for add, rename, and type-narrowing?"
- **Stage 3 (~min 30, the twist):** "Postgres replication slot for the busiest DB was misconfigured and you lost 6 hours of WAL. The lakehouse copy is now silently wrong. How do you *detect* silent divergence, and how do you repair a 5B-row table without a week of downtime?"

## Scripted interruptions (fire ≥6)

1. **(early)** "Log-based CDC, query-based (polling with `updated_at`), or trigger-based — pick and defend." *(Strong: log-based (WAL/binlog) — sees deletes, no load on source queries, ordering per key, low latency; names the cost: replication-slot management, WAL retention risk (foreshadows stage 3). Knows polling misses deletes and hard-orders nothing; triggers tax the OLTP write path.)*
2. **(estimation)** "150K changes/s, say ~1KB per change event — what's your transport and landing throughput, and daily raw volume?" *(Strong: ~150MB/s ≈ ~13TB/day raw; fine for a partitioned Kafka tier; landing files must be sized (~128MB–1GB) so the table doesn't drown in small files — connects rate → file-size → compaction needs.)*
3. **"Exactly-once: your connector crashes and replays 10 minutes of binlog. Analysts see doubled rows — or do they? Walk the mechanism."** *(Strong: at-least-once transport + idempotent apply = effectively-once: MERGE on primary key with LSN/binlog-position ordering guard (apply only if event LSN > stored LSN per key); checkpointed offsets. Weak: "Kafka has exactly-once" as a magic phrase with no apply-side story.)*
4. **"How is a DELETE represented** end to end, and what does the analyst see?" *(Strong: tombstone event with key + LSN → MERGE deletes the row in the current-state table; in the history table it's an append with op=delete. Bonus: GDPR hard-delete vs soft-delete tension, vacuuming old versions from the table format.)*
5. **"Merge-on-read or copy-on-write** for the top-20 hot tables? You're upserting 100K rows/s into a 5B-row table." *(Strong: explains both: CoW rewrites files per commit (read-fast, write-amplified), MoR writes deltas/deletion-vectors (write-fast, read pays merge until compaction); picks MoR + scheduled compaction for hot tables, CoW acceptable for cold; mentions clustering/Z-order by merge key.)*
6. **(stage 2 follow-up)** "Rename specifically — the naive pipeline sees `DROP col, ADD col`. What do you do?" *(Strong: schema registry + column-mapping (id-based, not name-based) in the table format; add = auto-evolve, rename = mapping update without rewrite, narrowing = quarantine/DLQ + human gate because it can lose data. States policy: never silently drop data.)*
7. **(stage 3 follow-up)** "Detection first — how do you find silent divergence at 8,000 tables?" *(Strong: continuous reconciliation: per-table row counts + chunked checksums/merkle-style hashes comparing source vs lake on a schedule, freshness watermarks per table on a dashboard, alert on drift; repair: chunked backfill snapshot merged by key WHILE CDC keeps flowing, cutover by watermark — no downtime. This answer separates seniors from staff.)*
8. **"Why land in a lakehouse table format at all** — why not replicate into a warehouse (Snowflake/BigQuery) or read replicas?" *(Strong: open format + one copy serving SQL/ML/streaming, cheap object storage, time travel for the audit case; honest about warehouse strengths; read replicas don't scale analyst scans and pollute OLTP.)*
9. **(if time)** "The audit team's 5 history tables — same pipeline or different?" *(Strong: same transport, different sink mode: append-only with op/LSN/ts columns, no MERGE; retention and immutability guarantees stated.)*

## Grading rubric (staff bar: 1–4 per axis, pass = 15/20, no axis < 2)

| Axis | What a 4 looks like in this drill |
|---|---|
| **Problem structuring** | Clean layering: capture → transport → apply → table format → serving; separates current-state vs history semantics early |
| **Trade-off defense** | CDC mode, MoR vs CoW, lakehouse vs warehouse each argued with mechanics and named costs, not vendor slogans |
| **Quantitative estimation** | Throughput → file sizing → compaction chain done with numbers; skew (top-20 tables) shapes the sharding answer |
| **Operational thinking** | Idempotent MERGE with LSN guards; schema-drift policy incl. quarantine; reconciliation + zero-downtime backfill for stage 3 |
| **Communication** | Explains WAL/LSN mechanics accessibly; keeps analyst experience (freshness, correctness) as the north star |

## Self-review checklist (candidate)

- [ ] Did I choose log-based CDC with its costs named — including WAL retention — before the stage-3 reveal punished it?
- [ ] Could I state the exactly-once story as a mechanism (offsets + LSN-guarded idempotent MERGE), in two sentences?
- [ ] Did I handle add/rename/narrow as three different policies?
- [ ] Did my stage-3 answer include *detection* (checksums/watermarks), not just repair?
- [ ] Did I do the throughput → file-size → compaction chain with numbers?
- [ ] Did I keep current-state vs history as two sink modes over one pipeline?
- [ ] One thing to re-drill next session: ______
