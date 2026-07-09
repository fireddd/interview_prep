# Progress Log

Running log of what I've done. I append here and push. Newest at the top.

| Date | What I did | Next |
|------|-----------|------|
| 2026-07-09 | **Depth parity across every technology day.** Adopted the `infra/` five-section contract (how it works / when to use / when NOT + what instead / what to monitor incl. the 3am page / interview framing + a corrected misconception) across all 24 `dbms` technology days, and lifted the four thin `infra` days. Each day now also names a **production pathology**: Postgres XID wraparound, Galera hot-row certification conflicts, Cassandra tombstone resurrection past `gc_grace_seconds`, Redis "one slow command stalls everybody", DynamoDB hot-partition throttling, time-series cardinality explosion, Trino's query killed at 90%, Spark shuffle skew, Delta's VACUUM breaking time travel, Hive's partition-listing bottleneck, k8s CFS throttling at 40% average CPU, Envoy retry amplification. +7.3k lines of content. **+186 pop-quiz questions** (2848→3034) plus interview_questions/recall across 9 phases — every pathology and misconception got a question. ZooKeeper and Temporal audited and left alone: they already met the bar. 219 tests pass; all files deterministic across hash seeds. | Drill the new quizzes (`pop_quiz_runner.py --list` shows 446 techs). Fix the Google Doc against `infra_doc_errata.md` |
| 2026-07-09 | **Ported my "Infrastructure Learning" doc (165pp) into the curriculum.** Six new days: `dbms` 13b (spatial indexes / R-tree, with a real R-tree + best-first k-NN), 18b (2PC/3PC/Saga — incl. a demo where 3PC *diverges* under partition), 22d (connection pools & the VIP-switch pool-exhaustion incident), 24b (Redis persistence/replication/Sentinel/Cluster, real CRC16 slot routing), 25b (Aerospike internals: sprigs, deterministic succession list, durable deletes, XDR), 29b (ES distributed layer: segments/translog/refresh, query-then-fetch, cluster health). Extended Kafka (offset triad, partition/replica state machines, coordinator vs group leader, configs, durability math), RabbitMQ (channels, 3-level credit flow control, connection isolation, queue sharding), Flink (watermark min-of-mins + the idle-source stall), Pinot (architecture + star-tree index), Galera (GCache/IST/SST, TOI vs RSU, `wsrep_*` metrics), sharding (salted/composite keys, pre-splitting), B-tree day (heap vs clustered, ctid vs PK pointers, LSM contrast), and added materialized views. Fixed 3 factual errors already in the repo. **Wrote `shubhransh/infra_doc_errata.md` — 31 errors found in my own doc**, incl. Aerospike partition mastership being deterministic (not Paxos-elected), the lost-update example being backwards, binlog-after-commit (it's an internal XA), Galera GTID format, Kafka auto-commit semantics, and "adding an ES node turns the cluster yellow". 219 tests pass. | Read the errata; fix the Google Doc. Then finish the doc's stub sections (clock sync, HBase, Zookeeper, Cassandra, savepoints) |
| 2026-07-09 | **Workspace rules:** added root `CLAUDE.md` codifying (a) curriculum vs. `shubhransh/` personal-work separation, (b) personal progress lives only in `shubhransh/`, (c) update `shubhransh/PROGRESS.md` on every git push, (d) multi-session git hygiene. Moved my progress tracking out of `lld/PROGRESS.md` into this folder. | Continue Day 3 |
| 2026-07-09 | **Completed Phase 0 Day 2** (Dunder methods) — all 7 sections + exercises (Money/Playlist/Timer/Counter). Deep-dived `__call__`-as-decorator (class→instance→wrapper), class-decorator metadata loss + `functools.update_wrapper`, parameterized-decorator layering. Doc work: `__exit__` params explained before the code, `__call__` "why" + RateLimiter decorator-flow walkthrough. Hygiene: stripped answer-leak `X` markers from LLD quiz options (7 files); removed retired Actions Hub story; synced branch with main. Committed my Money exercise attempt (3 bugs to fix). | Day 3 (Python-Specific OOP: `@property`/`@dataclass`/ABC/`Protocol`/MRO) |
| 2026-07-04 | Phase 0 **Day 2** (Dunder methods) in progress — studied `__repr__`/`__str__`, the `!r` conversion flag, `__eq__`/`__hash__` consistency. Added to the doc: `!r` explainer + `BrokenMoney` example proving `__eq__`-only → `__hash__ = None` → unhashable. | Finish Day 2 (ordering, container/context dunders) + exercise |
| 2026-07-04 | Reworked tracking: dropped per-day quiz scores from all 11 track `PROGRESS.md` files; new convention = Claude quizzes me verbally at the end of each phase/week (noted under each tracker's title). | — |
| 2026-07-04 | Studied Phase 0 **Day 1** (Classes vs Java) — content + exercise done. Expanded the doc with deep-dives: `__new__`/`__init__` ordering, `*args/**kwargs`, classmethod alternative constructors, class variables (`employee_count`); added forward refs to factory (Module 2.x) and MRO (Day 3). | Phase 0 Day 2 (Dunder methods) |
| 2026-07-04 | Set up workspace + branch `shubhransh/matching-engine`. Added matching-engine problem statement + staged build plan. Starting Stage 0 (LLD content). | Go through `lld/phase0_python_oop`; then post Stage-1 design sketch |

---

## Matching engine — stage tracker

- [ ] **Stage 0** — learn the LLD fundamentals properly (all of phases 0–5 + the `day_59` playbook, every lesson + exercise). Do NOT read `day_67` yet.
  - [ ] phase0_python_oop (2/6) · [ ] phase1_solid (5) · [ ] phase2_creational (5) · [ ] phase3_structural (7) · [ ] phase4_behavioral (11) · [ ] phase5_real_world (12) · [ ] day_59 playbook
- [ ] **Stage 1** — design sketch (classes, interfaces, book data structures, complexity/op) → Claude reviews before coding
- [ ] **Stage 2** — implement add/cancel/match (LIMIT) + fills
- [ ] **Stage 3** — tests (partial fill, price-improvement, self-trade, empty book)
- [ ] **Stage 4** — extend: MARKET / IOC / FOK, modify, event bus
- [ ] **Stage 5** — diff against `day_67` reference
- [ ] **Stage 6** — port hot path to C++ + latency benchmark + writeup

## Notes to self
- Trades execute at the **resting (maker)** price.
- A pluggable match strategy is a **callable**, not a Strategy class (Pythonic collapse).
- Keep wall-clock out of matching logic → deterministic tests.
