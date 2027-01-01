# Progress Log

Running log of what I've done. I append here and push. Newest at the top.

| Date | What I did | Next |
|------|-----------|------|
| 2026-08-01 | **Rewrote the weekly-review rubric to backtrack from the targets instead of from comfort.** The old one scored Week 4 (3 LeetCode + 1 commit, nothing built) a **3/10**; that week is now a **1/10**. Four changes: (1) **LeetCode is no longer scored at all** — at 794 solved / 1734 rating volume isn't the gap, so it contributes zero points and no longer makes a day count as "active" (that leak alone was worth ~4 points a week); it stays in the evidence block as context. (2) The five sub-scores are **weighted, not averaged** — new **Flagship ×4** (lines into `shubhransh/matching_engine/`) dominates, with `lld/` study earning only partial credit **capped at 5**, because studying isn't building; Consistency/Depth/Ship are ×2, and **Speed drops to ×1** and is now measured on new lesson files alone (LeetCode still prints beside it, marked *not scored*). Kept the compact 3-column `Attribute · Score · Measured on` table — the weights live in the rubric header, not as a column. (3) **Hard caps** tied to the dates: no engine code this week → max 6; <2 working days → max 5; zero commits → max 1; engine untouched 6+ weeks → max 4. (4) Every section now carries a **Runway** line (weeks left to DE Shaw/Uber 2027-02-01 and Jane Street 2028-02-01), a **Track record** line (running mean + weeks at target pace), a blunt one-line **verdict**, and a **"What was missing"** gap list naming the exact thresholds missed. Recalibrated against this repo's own history so it's harsh but not degenerate: Week 1 (99 commits, 66k lines, engine touched) = **8**, Week 2 (39 commits, 14k lines, engine untouched) = **6** (engine cap), Weeks 3–4 = **1**. Re-scored the two auto-written weeks; left the hand-written Weeks 1–2 prose alone. Uncomfortable finding the rubric now surfaces every week: **the matching engine hasn't been touched since 2026-07-04.** | Ship matching-engine code — it's the binding constraint and the 6-cap until Stage 1's design sketch lands |
| 2026-07-25 | **Added the `dsa/` track — an advanced-topics question bank, questions only, no teaching content.** Deliberately unlike every other track here: no `content/day_NN_*.py` lessons, because I'll learn the theory from blogs/videos/editorials (CP-Algorithms, USACO Guide, Codeforces EDU). What the repo adds is the part those don't have — a curated, ordered, tickable problem list per topic. **14 topics, 348 problem slots / 325 distinct problems** (11 Easy · 148 Med · 189 Hard, 34 premium-flagged). Scope is the tier *above* the standard grind (794 solved already — more volume isn't the gap): the four I asked for — **Union-Find/MST, DP on trees (incl. rerooting), segment tree/Fenwick (incl. lazy propagation), bitmask DP (subset-state / `dp[mask][last]` TSP / broken-profile / SOS)** — plus their neighbours: shortest paths (0-1 BFS, hop-limited Bellman-Ford), topo/SCC/bridges/Euler, binary lifting & LCA, trie & XOR, KMP/Z/rolling-hash/Manacher, monotonic stack & deque (contribution counting), digit & interval DP, line sweep & ordered structures, bipartite matching & meet-in-the-middle, number theory & game theory. Each file opens with the named sub-patterns to go find sources for, then problems grouped warm-up → core → hard with a one-line note on *what it drills* (never how to solve it); ~23 problems are cross-listed on purpose (e.g. 1631 under both MST and Dijkstra) to force solving them two ways. Every entry's number/title/slug/difficulty/premium flag was **validated programmatically against LeetCode's public problem API**, not written from memory — that caught 3 errors (1489's slug, 308's difficulty, a malformed line). `dsa/PROGRESS.md` is a curriculum checklist (impersonal, per the repo rule) and carries a 35-item "write this primitive cold from a blank file" grid. | Start with the README's suggested order — **10 (monotonic stack) → 01 (DSU/MST) → 05 (shortest paths)**, highest frequency and cheapest fluency. Read a blog + implement the primitive from scratch BEFORE opening each list |
| 2026-07-14 | **Added a new LLD unit for the "design a `<made-up-name>`" data-structure genre** (prompted by my Akuna "design a StickyList" round, where I anchored on "List" → vector and ran out of time before the design landed). New `lld/phase8_machine_coding` Day **59b — Data-Structure Design Playbook**, sibling to the Day 59 machine-coding playbook. Content file teaches the genre skill: **the ADJECTIVE is the test, not the noun** (decode "Sticky" with a stable-handle scenario before picking a representation); **derive the structure from the operation profile** (ops × frequency × guarantees), not the name; the **vector / node-hashmap / flat-hashmap / slot-map tradeoff** (where reference stability lives; why "use a hashmap" unqualified kills the cache locality you wanted; realloc/rehash **tail-latency** spikes → pre-`reserve()`); the **false binary** dissolved by hybrids (slot map, vector+index-map); and the real deliverable — the **API + invalidation contract** ("erase invalidates only that handle"). Runnable worked example: StickyList as a **slot map** (contiguous storage + free-list + generational handles) whose asserts prove the sticky contract (neighbour erase doesn't move/break other handles; stale handle safely rejected, no ABA). Plus a timed exercise (stub→reference→tests) with a key-lookup **extension** (the vector+index-map hybrid), and full wiring into interview_questions/recall/pop_quiz/SCHEDULE. 200 lld tests green (harness auto-discovers the 2 new files). | Do the StickyList exercise from memory; then have Claude run the Akuna round cold as a mock and grade against this rubric |
| 2026-07-14 | **Completed Phase 0 Day 4** (First-Class Functions & Closures) — content + exercises. Deepened `day_04` to the depth bar: `nonlocal` vs `global`, the late-binding loop gotcha (*why* + default-arg & factory fixes), the decorator-factory 3-layer desugaring, and the class-decorator-on-a-method **descriptor/`__get__`** gotcha + chaining order. Added a `Validator` callable-class solution beside the closure. Then **audited all 88 `lld` content files against that bar** — deepened ~25 thin/OK files (across 4 agents) and fixed **4 latent bugs**: elevator `_update_direction` straddle-stall, booking-hold `HOLD_TTL` never enforced (added lazy sweep), parking "nearest"=first-fit + unbuilt thread-safety (documented the TOCTOU), idempotency check-then-act double-charge (walked the reserve-key fix). Phase-0 pop_quiz +4 Qs (nonlocal/global, late-binding, decorator desugaring, pipeline). Stripped answer-leak `x` markers from phase-0 exercise quizzes. 198 lld tests green; every changed demo runs. | Day 5 (Python idioms that replace patterns) |
| 2026-07-13 | **Added the OTHER half of the graph story — graph PROCESSING frameworks (day_27c).** Day 27b covered graph *databases* (Neo4j, OLTP anchor+few-hop traversal) but the whole distributed-analytics family — GraphFrames, Spark GraphX, Apache Giraph, Pregel, TigerGraph's OLAP side — was absent. Added `dbms/phase6_nosql/content/day_27c_graph_processing.py` (~660 lines, matches 27b's five-section teaching contract): the **vertex-centric "think like a vertex" / Pregel BSP model** (supersteps, message passing along edges, vote-to-halt, the barrier), **why a framework beats an iterated SQL self-join** (partition & cache the graph once, shuffle only live messages, converged vertices drop out), supersteps **≈ graph diameter** for propagation, **edge-cut vs vertex-cut** partitioning (the supernode/power-law fix, ties back to 27b's "graphs shard badly"), the **BSP barrier straggler**, and where each tool sits (Giraph=Pregel-on-Hadoop, GraphX=RDD/vertex-cut, GraphFrames=DataFrame+motif-finding, **TigerGraph=OLTP+OLAP in one**). Runnable in-process BSP engine with 8 passing demos (connected components, SSSP, PageRank, cross-partition messages, straggler, vertex-centric-vs-naive-join, GraphFrames-style motif find). Wired into PROGRESS + SCHEDULE curriculum trackers. | Quiz me on the OLTP-vs-OLAP graph split + the Pregel superstep model at the phase boundary |
| 2026-07-11 | **Closed the system_design/phase6_staff_design gap** — it was the only SD phase with no exercises/ or capstone/. Added a runnable exercise per day (stub → reference → tests, all exit 0): day_27 the **moving-bottleneck finder** (under a load multiplier, find the least-headroom component, scale it, find the next; a coordination point flags REDESIGN), day_26 the **senior-vs-staff round scorer** (driving vs being-led behaviors → the "had to drive the conversation" downgrade), day_28 **`tradeoffs_to_raise`** + the choice→give-up→condition shape checker. Plus a **capstone** (`capstone_drive_the_staff_round.py`) that drives one problem end to end — surfaces the tradeoffs unprompted, handles the 10x + multi-region curveballs, and shows the SAME design earning a staff vs a senior verdict. system_design harness green (69 tests); fixed the SCHEDULE day/phase undercount. | Run the phase6 drills to a consistent staff grade; do the exercises from memory |
| 2026-07-11 | **Closed the last two ai_systems gaps + brought devtools to full parity.** ai_systems: added **Semantic Caching** (phase3 day_07c — embedding-keyed response cache; the threshold trades hit-rate vs a wrong false-hit; scope the key to avoid cross-user leaks; TTL/event invalidation) and **LLM Observability & Tracing** (phase4 day_08c — a request as a trace of spans with tokens/cost/latency + captured prompt/response + eval scores; latency & cost attribution; online drift alerting; tail-based sampling; debug one bad answer of a million). devtools: it was the only track with no active-recall or quizzes — added a **pop_quiz.md, recall.md, and a runnable capstone** to all 4 phases (content-addressed build cache; Terraform-style desired-state reconciler; content-addressed layered image builder; GitOps controller + progressive-delivery rollout with auto-rollback). All new content+exercise+capstone files exit 0; ai_systems+dbms+devtools harnesses green (261 tests). devtools capstones fanned out to 4 parallel agents; the 2 ai_systems lessons hand-authored. | Drill the new ai_systems pop-quizzes; run each devtools capstone and read the cache-invalidation / reconcile output |
| 2026-07-11 | **Audited the ai_systems module for missing fundamentals and filled the top three gaps.** Grep-audited the module against the canonical AI-systems interview surface; retrieval/ranking/serving/eval/agents were comprehensive, but three fundamentals were only one-liners: model adaptation, LLM security, and feature stores. Added all three as runnable lessons (content + stub/reference/test exercise + full recall/interview_questions/pop_quiz/PROGRESS/SCHEDULE wiring): **day_05b Model Adaptation** (phase2 — the cheapest-first prompt→RAG→fine-tune→pretrain spectrum, LoRA/PEFT parameter math [99.6% savings], distillation; "RAG for knowledge, fine-tune for behavior"); **day_06b Feature Stores** (phase3 — point-in-time/as-of joins to prevent label leakage, online/offline parity, the dual store; the systemic fix for training-serving skew); **day_08b LLM Application Security** (phase4 — the LLM is not a security boundary, direct/indirect prompt injection, and a runnable naive-agent-hijack vs hardened-block with least-privilege + tool-gating + egress control). All 6 files exit 0; ai_systems+dbms harnesses green (236 tests). | Quiz me on the three new lessons at the phase boundary; do their exercises (LoRA math, as-of join, the action-gate) from memory |
| 2026-07-11 | **Added Count-Min Sketch + a Vector Databases lesson.** Count-Min Sketch as `dbms` phase7 day_34c (heavy hitters / approximate frequencies — d×w counters, min-across-rows, one-sided error ≤ εN, merge=sum, CMS vs HLL vs Bloom), the streaming-frequency sibling to day_34b's HLL. And — checking that ai_systems wasn't missing fundamentals like vector DBs — added **Vector Databases** as `ai_systems` phase1 day_02d: the SYSTEM around the ANN index (day_02 IVF / day_02c HNSW), with a runnable model of the genuinely-missing part — FILTERED ANN (post-filter under-fills, pre-filter loses ANN speed, filter-aware single-stage; ACL must be pre-filter), CRUD/upsert + tombstone deletes, scatter-gather sharding (matches a single index), and pgvector-vs-dedicated. Both are content + stub/reference/test exercise + full recall/interview_questions/pop_quiz/PROGRESS/SCHEDULE wiring; all 4 files exit 0, harnesses green (230 tests). | Audit the rest of the ai_systems module for other missing fundamentals (fine-tuning/LoRA, feature stores, prompt-injection/guardrails) and report |
| 2026-07-11 | **Coverage audit of classic index/probabilistic data structures + filled the gaps.** Swept the whole repo for bloom filter, skip list, HyperLogLog, HNSW, Lucene/inverted index, and the "etc." neighbors. Found: Bloom filter (Cassandra day_25) and Lucene/inverted index + BM25 (Elasticsearch day_29) already IMPLEMENTED; but **HNSW and skip list were only described, never built, and HyperLogLog was essentially absent** (one passing mention). Added three runnable, stdlib-only, deterministic lessons (content + stub/reference/test exercise + full recall/interview_questions/pop_quiz/PROGRESS/SCHEDULE wiring): **HNSW** as `ai_systems` day_02c (navigable small-world graph, greedy layered search, efSearch = recall↔latency dial, measured recall vs a brute-force oracle, IVF-vs-HNSW) — the runnable companion to day_02's IVF; **HyperLogLog** as `dbms` phase7 day_34b (the algorithm behind APPROX_COUNT_DISTINCT / Redis PFCOUNT — leading-zero rank into 2^p registers, harmonic-mean estimate, 1.04/√m, merge=union); **skip list** as `dbms` phase6 day_24c (the structure inside a Redis ZSET — coin-flip express lanes, expected O(log n), range scans). All 6 files exit 0; both track test harnesses green (226 tests). Skipped count-min/cuckoo (the "etc." extras) unless asked. | Drill the three new pop-quizzes; do the HNSW `search_layer`, HLL `add/estimate`, and skip-list `search/insert` exercises from memory |
| 2026-07-11 | **Closed the `ai_systems/` scaffolding gap + added the "how an LLM works under the hood" lesson.** The track had substantive content but was the only in-lane track with ZERO exercises and ZERO pop-quizzes (its own PROGRESS marked exercises "—"). Now every phase (1–5) has an `exercises/` dir with one exercise per day — auth-format: inline quiz → `TODO(you)` stub → reference solution → tests that run to exit 0 — and a gated `pop_quiz.md`. 16 exercises total, all deterministic/stdlib-only/exit 0; the track's 42-test harness still green. New content day **`day_02b_how_an_llm_works_under_the_hood.py`**: a runnable tiny stdlib decoder (tokenize → embed+positional → scaled-dot-product self-attention w/ causal mask+softmax → residual/norm/FFN → logits → greedy/temperature/top-k sampling → autoregression), pitched at *systems* altitude — it proves the KV cache is bit-identical to full recompute (max err 0.0) to set up Day 7 serving, and shows why cost is per-token. Wired 02b into recall/interview_questions/pop_quiz/PROGRESS/SCHEDULE and reconciled the "leaves external" note (forward pass now taught; training/backprop still external). Exercise-authoring fanned out across 5 parallel agents, one per phase; I hand-authored 02b + its exercise and verified every file runs. | Drill the new `ai_systems` pop-quizzes; do day_02b's attention/sampler exercise from memory (arms the Anthropic ML-implementation round) |
| 2026-07-09 | **Depth parity across every technology day.** Adopted the `infra/` five-section contract (how it works / when to use / when NOT + what instead / what to monitor incl. the 3am page / interview framing + a corrected misconception) across all 24 `dbms` technology days, and lifted the four thin `infra` days. Each day now also names a **production pathology**: Postgres XID wraparound, Galera hot-row certification conflicts, Cassandra tombstone resurrection past `gc_grace_seconds`, Redis "one slow command stalls everybody", DynamoDB hot-partition throttling, time-series cardinality explosion, Trino's query killed at 90%, Spark shuffle skew, Delta's VACUUM breaking time travel, Hive's partition-listing bottleneck, k8s CFS throttling at 40% average CPU, Envoy retry amplification. +7.3k lines of content. **+186 pop-quiz questions** (2848→3034) plus interview_questions/recall across 9 phases — every pathology and misconception got a question. ZooKeeper and Temporal audited and left alone: they already met the bar. 219 tests pass; all files deterministic across hash seeds. | Drill the new quizzes (`pop_quiz_runner.py --list` shows 446 techs). Fix the Google Doc against `infra_doc_errata.md` |
| 2026-07-09 | **Ported my "Infrastructure Learning" doc (165pp) into the curriculum.** Six new days: `dbms` 13b (spatial indexes / R-tree, with a real R-tree + best-first k-NN), 18b (2PC/3PC/Saga — incl. a demo where 3PC *diverges* under partition), 22d (connection pools & the VIP-switch pool-exhaustion incident), 24b (Redis persistence/replication/Sentinel/Cluster, real CRC16 slot routing), 25b (Aerospike internals: sprigs, deterministic succession list, durable deletes, XDR), 29b (ES distributed layer: segments/translog/refresh, query-then-fetch, cluster health). Extended Kafka (offset triad, partition/replica state machines, coordinator vs group leader, configs, durability math), RabbitMQ (channels, 3-level credit flow control, connection isolation, queue sharding), Flink (watermark min-of-mins + the idle-source stall), Pinot (architecture + star-tree index), Galera (GCache/IST/SST, TOI vs RSU, `wsrep_*` metrics), sharding (salted/composite keys, pre-splitting), B-tree day (heap vs clustered, ctid vs PK pointers, LSM contrast), and added materialized views. Fixed 3 factual errors already in the repo. **Wrote `shubhransh/infra_doc_errata.md` — 31 errors found in my own doc**, incl. Aerospike partition mastership being deterministic (not Paxos-elected), the lost-update example being backwards, binlog-after-commit (it's an internal XA), Galera GTID format, Kafka auto-commit semantics, and "adding an ES node turns the cluster yellow". 219 tests pass. | Read the errata; fix the Google Doc. Then finish the doc's stub sections (clock sync, HBase, Zookeeper, Cassandra, savepoints) |
| 2026-07-09 | **Workspace rules:** added root `CLAUDE.md` codifying (a) curriculum vs. `shubhransh/` personal-work separation, (b) personal progress lives only in `shubhransh/`, (c) update `shubhransh/PROGRESS.md` on every git push, (d) multi-session git hygiene. Moved my progress tracking out of `lld/PROGRESS.md` into this folder. | Continue Day 3 |
| 2026-07-09 | **Completed Phase 0 Day 2** (Dunder methods) — all 7 sections + exercises (Money/Playlist/Timer/Counter). Deep-dived `__call__`-as-decorator (class→instance→wrapper), class-decorator metadata loss + `functools.update_wrapper`, parameterized-decorator layering. Doc work: `__exit__` params explained before the code, `__call__` "why" + RateLimiter decorator-flow walkthrough. Hygiene: stripped answer-leak `X` markers from LLD quiz options (7 files); removed retired Actions Hub story; synced branch with main. Committed my Money exercise attempt (3 bugs to fix). | Day 3 (Python-Specific OOP: `@property`/`@dataclass`/ABC/`Protocol`/MRO) |
| 2026-07-04 | Phase 0 **Day 2** (Dunder methods) in progress — studied `__repr__`/`__str__`, the `!r` conversion flag, `__eq__`/`__hash__` consistency. Added to the doc: `!r` explainer + `BrokenMoney` example proving `__eq__`-only → `__hash__ = None` → unhashable. | Finish Day 2 (ordering, container/context dunders) + exercise |
| 2026-07-04 | Reworked tracking: dropped per-day quiz scores from all 11 track `PROGRESS.md` files; new convention = Claude quizzes me verbally at the end of each phase/week (noted under each tracker's title). | — |
| 2026-07-04 | Studied Phase 0 **Day 1** (Classes vs Java) — content + exercise done. Expanded the doc with deep-dives: `__new__`/`__init__` ordering, `*args/**kwargs`, classmethod alternative constructors, class variables (`employee_count`); added forward refs to factory (Module 2.x) and MRO (Day 3). | Phase 0 Day 2 (Dunder methods) |
| 2026-07-04 | Set up workspace + branch `shubhransh/matching-engine`. Added matching-engine problem statement + staged build plan. Starting Stage 0 (LLD content). | Go through `lld/phase0_python_oop`; then post Stage-1 design sketch |

---

## Daily auto-capture (LeetCode + commits)

Filled automatically each day by GitHub Actions (`.github/workflows/daily-capture.yml`)
so it's recorded **even when the laptop is off**. Newest on top. LeetCode is pulled from
the public API for [`fireddd`](https://leetcode.com/u/fireddd/); "Learning" = that IST
day's commits to this repo. Runs at **21:00 IST (9pm)** — capturing the day so far — and
sends the single daily prep-nudge Telegram (no more rotating quote).

| Date | LeetCode solved | Learning (commits) |
|------|-----------------|--------------------|
<!-- AUTO-CAPTURE:INSERT-BELOW — the daily job inserts new rows immediately under this line -->
| 2027-01-02 | 0 | — |
| 2027-01-01 | 0 | — |
| 2026-12-31 | **1** — Binary Tree Cameras | — |
| 2026-12-30 | 0 | — |
| 2026-12-29 | 0 | — |
| 2026-12-28 | **1** — LFU Cache | — |
| 2026-12-27 | **1** — Maximum Subsequence Score | — |
| 2026-12-26 | **3** — Copy List with Random Pointer;Decode String Reverse Linked List | — |
| 2026-12-25 | **4** — Find Eventual Safe States;Letter Combinations of a Phone Number Longest Cycle in a Graph;N-Queens II | — |
| 2026-12-24 | 0 | — |
| 2026-12-23 | **4** — Course Schedule;Course Schedule II N-Queens;Permutations | — |
| 2026-12-22 | **1** — Check if an Original String Exists Given Two Encoded Strings | — |
| 2026-12-21 | 0 | — |
| 2026-12-20 | **1** — Search in Rotated Sorted Array | — |
| 2026-12-19 | 0 | — |
| 2026-12-18 | 0 | — |
| 2026-12-17 | 0 | — |
| 2026-12-16 | 0 | — |
| 2026-12-15 | 0 | — |
| 2026-12-14 | 0 | — |
| 2026-12-13 | 0 | — |
| 2026-12-12 | 0 | — |
| 2026-12-11 | 0 | — |
| 2026-12-10 | 0 | — |
| 2026-12-09 | **2** — Find the Index of the First Occurrence in a String;Insert Delete GetRandom O(1) | — |
| 2026-12-08 | **3** — Basic Calculator II;Best Time to Buy and Sell Stock III Maximal Rectangle | — |
| 2026-12-07 | 0 | — |
| 2026-12-06 | 0 | — |
| 2026-12-05 | 0 | — |
| 2026-12-03 | 0 | — |
| 2026-12-02 | 0 | — |
| 2026-12-01 | 0 | — |
| 2026-11-30 | 0 | — |
| 2026-11-29 | 0 | — |
| 2026-11-28 | 0 | — |
| 2026-11-27 | 0 | — |
| 2026-11-26 | 0 | — |
| 2026-11-25 | 0 | — |
| 2026-11-24 | 0 | — |
| 2026-11-23 | 0 | — |
| 2026-11-22 | 0 | — |
| 2026-11-21 | 0 | — |
| 2026-11-20 | 0 | — |
| 2026-11-19 | **2** — Add Two Numbers;Reverse Linked List II | — |
| 2026-11-18 | 0 | — |
| 2026-11-17 | 0 | — |
| 2026-11-16 | 0 | — |
| 2026-11-15 | 0 | — |
| 2026-11-14 | 0 | — |
| 2026-11-13 | **1** — Merge Intervals | — |
| 2026-11-12 | 0 | — |
| 2026-11-11 | **2** — Coin Change;Coin Change II | — |
| 2026-11-10 | 0 | — |
| 2026-11-09 | 0 | — |
| 2026-11-08 | 0 | — |
| 2026-11-07 | 0 | — |
| 2026-11-06 | 0 | — |
| 2026-11-05 | 0 | — |
| 2026-11-04 | 0 | — |
| 2026-11-03 | 0 | — |
| 2026-11-02 | 0 | — |
| 2026-11-01 | 0 | — |
| 2026-10-31 | 0 | — |
| 2026-10-30 | 0 | — |
| 2026-10-29 | 0 | — |
| 2026-10-28 | 0 | — |
| 2026-10-27 | **2** — Count Islands With Total Value Divisible by K;Satisfiability of Equality Equations | — |
| 2026-10-25 | **6** — Building H2O;Fizz Buzz Multithreaded Number of Closed Islands;Print FooBar Alternately Print Zero Even Odd;Print in Order | — |
| 2026-10-24 | 0 | **1** — weekly-review: Week 16 (2026-10-17→2026-10-23) — 1/10 |
| 2026-10-23 | 0 | — |
| 2026-10-22 | 0 | — |
| 2026-10-21 | 0 | — |
| 2026-10-20 | 0 | — |
| 2026-10-18 | 0 | — |
| 2026-10-17 | **1** — Maximum Alternating Sum of Squares | **1** — weekly-review: Week 15 (2026-10-10→2026-10-16) — 1/10 |
| 2026-10-16 | 0 | — |
| 2026-10-15 | **1** — Maximize Sum of Squares of Digits | — |
| 2026-10-14 | 0 | — |
| 2026-10-13 | 0 | — |
| 2026-10-12 | 0 | — |
| 2026-10-11 | 0 | — |
| 2026-10-10 | 0 | — |
| 2026-10-09 | 0 | — |
| 2026-10-08 | 0 | — |
| 2026-10-07 | 0 | — |
| 2026-10-06 | 0 | — |
| 2026-10-05 | 0 | — |
| 2026-10-04 | 0 | — |
| 2026-10-03 | 0 | — |
| 2026-10-02 | 0 | — |
| 2026-10-01 | 0 | — |
| 2026-09-30 | 0 | — |
| 2026-09-29 | 0 | — |
| 2026-09-28 | 0 | — |
| 2026-09-27 | 0 | — |
| 2026-09-26 | 0 | — |
| 2026-09-25 | 0 | — |
| 2026-09-24 | 0 | — |
| 2026-09-23 | 0 | — |
| 2026-09-22 | 0 | — |
| 2026-09-20 | 0 | — |
| 2026-09-19 | 0 | **1** — weekly-review: Week 11 (2026-09-12→2026-09-18) — 1/10 |
| 2026-09-18 | 0 | — |
| 2026-09-17 | 0 | — |
| 2026-09-16 | 0 | — |
| 2026-09-15 | 0 | — |
| 2026-09-13 | 0 | — |
| 2026-09-12 | **2** — Count Commas in Range II;Count Nodes Equal to Average of Subtree | **1** — weekly-review: Week 10 (2026-09-05→2026-09-11) — 1/10 |
| 2026-09-11 | 0 | — |
| 2026-09-10 | 0 | — |
| 2026-09-09 | 0 | — |
| 2026-09-08 | 0 | — |
| 2026-09-06 | **7** — Distinct Subsequences;Minimum Moves to Clean the Classroom Shortest Path in a Grid with Obstacles Elimination;Shortest Path to Get All Keys Shortest Path with Alternating Colors;Smallest Stable Index I Smallest Stable Index II | — |
| 2026-09-05 | 0 | **1** — weekly-review: Week 9 (2026-08-29→2026-09-04) — 0/10 |
| 2026-09-04 | 0 | — |
| 2026-09-03 | 0 | — |
| 2026-09-02 | 0 | — |
| 2026-09-01 | 0 | — |
| 2026-08-31 | 0 | — |
| 2026-08-30 | 0 | — |
| 2026-08-29 | 0 | — |
| 2026-08-28 | 0 | — |
| 2026-08-26 | 0 | — |
| 2026-08-25 | 0 | — |
| 2026-08-24 | 0 | — |
| 2026-08-23 | **2** — Kth Smallest Amount With Single Denomination Combination;Sum Game | — |
| 2026-08-22 | **6** — Binary Tree Cameras;Check Divisibility by Digit Sum and Product Cinema Seat Allocation;Distribute Elements Into Two Arrays I Find the Largest Almost Missing Integer;Merge k Sorted Lists | — |
| 2026-08-21 | 0 | — |
| 2026-08-20 | 0 | — |
| 2026-08-19 | 0 | — |
| 2026-08-18 | 0 | — |
| 2026-08-17 | 0 | — |
| 2026-08-16 | **1** — Number of Islands | — |
| 2026-08-15 | **5** — Coin Change;Coin Change II Inverse Coin Change;Longest Subsequence With Non-Zero Bitwise XOR Maximum Number of Points From Grid Queries | — |
| 2026-08-14 | 0 | — |
| 2026-08-13 | **1** — Length of Longest Subarray With at Most K Frequency | — |
| 2026-08-12 | 0 | — |
| 2026-08-11 | 0 | **1** — README: perf and bcc do not work in the suggested container |
| 2026-08-10 | 0 | — |
| 2026-08-09 | **2** — Smallest Divisible Digit Product I;Stone Game II | — |
| 2026-08-08 | 0 | — |
| 2026-08-07 | 0 | — |
| 2026-08-05 | 0 | — |
| 2026-08-04 | **2** — Stone Game;Stone Game III | — |
| 2026-08-03 | **1** — Maximum Number of Events That Can Be Attended | — |
| 2026-08-02 | **1** — Maximum Product of Two Elements in an Array | — |
| 2026-08-01 | **6** — Minimum Number of Pushes to Type Word I;Minimum Number of Pushes to Type Word II Predict the Winner;Smallest Palindromic Rearrangement I Stone Game;Stone Game II | **1** — weekly-review: backtrack the rubric from the Jane Street / DE Shaw dates |
| 2026-07-31 | 0 | — |
| 2026-07-30 | 0 | — |
| 2026-07-29 | 0 | — |
| 2026-07-28 | 0 | — |
| 2026-07-27 | 0 | — |
| 2026-07-26 | 0 | — |
| 2026-07-25 | **3** — Find the Safest Path in a Grid;Maximum Product of Two Digits Shift 2D Grid | **1** — dsa: add advanced-topics question bank (14 topics, 348 problems) |
| 2026-07-24 | **1** — Maximize Active Section with Trade I | — |
| 2026-07-23 | 0 | — |
| 2026-07-22 | 0 | — |
| 2026-07-21 | 0 | — |
| 2026-07-20 | 0 | — |
| 2026-07-19 | **3** — Random Pick with Weight;Smallest Subsequence of Distinct Characters Sorted GCD Pair Queries | **2** — weekly-review: Week 3 (2026-07-18→2026-07-24) — 2/10;weekly-review: automate the weekly rating (Fri 22:00 IST, GitHub Actions) |
| 2026-07-18 | **1** — Find Greatest Common Divisor of Array | — |
| 2026-07-17 | 0 | — |
| 2026-07-16 | **3** — Longest Increasing Subsequence;Sum of GCD of Formed Pairs Uncrossed Lines | — |
| 2026-07-15 | 0 | **1** — WEEKLY_REVIEW: put the rating out of 10 as the first line of each week |
| 2026-07-14 | 0 | **5** — epoch story: the CLI paid off during the DC cutover;epoch story: capture the setup scope and the docs' org-wide reach track: mark Phase 0 Day 4 complete (content + exercises);lld(day04): class-decorator __get__ gotcha, chaining demo, Validator, quiz Q9 lld: deepen content to the day-04 depth bar + fix 4 latent bugs |
| 2026-07-13 | **1** — Sequential Digits | — |
| 2026-07-12 | **11** — Count the Number of Complete Components;Create Grid With Exactly K Paths I Create Grid With Exactly One Path;Minimum Total Cost to Process All Elements Number of 1 Bits;Number of Elapsed Seconds Between Two Times Number of Steps to Reduce a Number to Zero;Power of Two Rank Transform of an Array;Single Number Single Number II | **20** — dbms/phase6: add Graph Databases deep-dive (day_27b) — the missing NoSQL family;interview_questions: full-repo filler audit (one more removal) ai_systems: cut filler from reported-experience subsection;interview_questions: fold Medium interview-experience detail into the banks interview_questions: add Python internals/ecosystem prompts (reported experiences);interview_questions: extend reported-experience prompts to os/networks/ai_systems/dbms interview_questions: add firm-specific prompts from reported experiences;lld(exercise_day03): add my Day 3 practice attempts (as-is) shubhransh: merge daily capture into the single 9pm Telegram, drop the quote;track: mark Phase 0 Day 3 complete (content + exercises) lld(day03): condense cooperative-MI section (~111 -> ~57 lines);lld(day03): clarify base can read all attrs AFTER construction (shared self) lld(day03): add **kwargs packing-vs-unpacking primer to cooperative MI;lld(phase0 pop_quiz): add Q9 on MRO resolution failure (inconsistent MRO) lld(day03): add consumed-argument vs shared-self-state note to cooperative MI;lld(day03): define 'cooperative' MI + add diamond double-init + **kwargs idiom docs: fix ambiguous references flagged by the multi-agent sweep;lld: add CPython + why-NumPy-beats-loops lesson (day_52b); fix day_03 module twin lld(day03): disambiguate pydantic-dataclass notes (whose validation, which module);lld(day03): expand pydantic.dataclasses.dataclass (dataclass syntax + validation) |
| 2026-07-11 | **3** — Concatenate Non-Zero Digits and Multiply by Sum II; Rotting Oranges; Count the Number of Complete Components | daily-capture setup: LeetCode+commits → PROGRESS.md via always-on GitHub Actions; Week 2 weekly review |

---

## Matching engine — stage tracker

- [ ] **Stage 0** — learn the LLD fundamentals properly (all of phases 0–5 + the `day_59` playbook, every lesson + exercise). Do NOT read `day_67` yet.
  - [ ] phase0_python_oop (3/6) · [ ] phase1_solid (5) · [ ] phase2_creational (5) · [ ] phase3_structural (7) · [ ] phase4_behavioral (11) · [ ] phase5_real_world (12) · [ ] day_59 playbook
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
