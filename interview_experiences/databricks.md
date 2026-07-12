# Databricks — Interview Experiences (Medium deep-dive)

_Sourced exclusively from Medium interview write-ups (2023–2026). Round-by-round, verbatim where given, follow-ups, the candidate's approach/lesson, links. Track tags: [SD] [LLD] [Concurrency] [OS] [Networks] [DBMS] [AI] [Python] [Behavioral] [Infra] [Auth] [DevTools]._

## Coverage summary

- **9 Medium articles mined.** Databricks' Medium footprint splits into two piles: (a) a handful of genuine round-by-round *experience* write-ups (internship, campus placement, VO reviews, a "barred" post-mortem), and (b) a very large pile of Spark/Delta *question-bank* content aimed at data engineers. The interview loops that surface are consistent: **2 DSA + 1 concurrency/machine-coding + 1 system design + 1 behavioral/HR**, with the system-design and follow-up depth being the real filter.
- **Tracks probed (by strength of Medium evidence):**
  - **[LLD] / machine-coding — STRONG.** M×N tic-tac-toe class, rate-limiter with a deque, "implementation-type" build-a-component rounds, transactional KV store. Databricks loves "build this component, now make it robust."
  - **[SD] — STRONG.** "Design a Spark job that processes TB every 10 min," "design a black-box AutoML service," design a cloud-infrastructure control/data plane. Follow-ups go very deep.
  - **[Concurrency] — MEDIUM-STRONG.** Thread-safe rate limiter, distributed frequency counting, snapshot-isolation/MVCC KV store, ThreadPool themes.
  - **[DBMS] / Spark-Delta internals — STRONG (but mostly question-bank, not live loops).** Shuffle, broadcast vs sort-merge join, data skew/salting, AQE, Delta OCC/MVCC, predicate pushdown.
  - **[Behavioral] — STRONG.** STAR-format resume deep-dives, "hardest project," conflict, end-to-end ownership, "why Databricks."
  - **[AI] — MEDIUM.** AutoML service design, MLflow/MLlib pipeline scenarios.
  - **[Python] — MEDIUM.** PySpark expressions, ThreadPoolExecutor.
  - **[OS] [Networks] [Auth] [Infra] [DevTools] — THIN.** Only touched indirectly (Auth/RBAC inside the cloud-infra SD piece; Networks/OS mentioned as "prepare anyway" but not asked in the campus loops).
- **Honesty note:** Several of the richest technical write-ups (bugfree.ai cloud-infra, Dilip Kumar KV store, DataExpert Spark problems) are **study/teaching pieces**, not first-person "I sat the interview" reports — flagged inline. Two of the strongest first-person loops (programhelp VO review, caoxinyi945 VO) are attached to interview-coaching services, so treat the framing as directional. Several question-bank articles are Medium member-only and truncated on fetch; only what was visible is reported.

---

## Experience 1 — "Databricks Internship: Code, Effort, and Offer" (Soukhin, Jan 30 2024) · SWE Intern (Summer 2024, campus/international), **OFFER**
Link: https://medium.com/@soukhinkgp2/databricks-internship-code-effort-and-offer-6cad5c4c6736
Loop shape: 3 rounds, ~2 hours total (2 technical + 1 HR/cultural). Offer extended ~1 hour after the loop finished (same-day, 11 AM). Context: came after Day-1 rejections from 7 other firms (NK Securities, Glean, Rubrik, Quantbox, Sprinklr, DE Shaw) — Databricks was the win.

### Round 1 — DSA / data structures [LLD][DBMS]
- Q (paraphrased; not quoted verbatim): implement / reason about a **priority queue and a multiset**.
  - Candidate approach / lesson: framed it as a "healthy discussion" about the data structure rather than a race to code; interviewer was an IIT-KGP alum and the conversation drifted into KGP + Databricks culture. Rapport mattered as much as the code.

### Round 2 — Machine coding / "implementation-type" [LLD]
- Q (paraphrased): an **"implementation-type question"** — build it, then walk edge cases.
  - Follow-ups: discussion of edge cases; conversation about the kinds of projects and tech used at Databricks.
  - Lesson: driving the requirements/edge-case discussion yourself is graded, not just a passing test suite.

### Round 3 — HR / cultural [Behavioral]
- Q (paraphrased): full CV walk — "all the projects, my role in them, how we built them" — plus a company-knowledge check.
  - Lesson: they probe depth on everything on your resume; know your own projects cold.

_Honesty: no DSA question quoted verbatim; this is a light but genuine first-person account._

---

## Experience 2 — "Databricks VO Full Interview Review｜Algorithm is Easy, System Design is the Real Challenge" (Program, Mar 6 2026) · level unspecified, outcome not stated (coaching-service post)
Link: https://medium.com/@programhelp/databricks-vo-full-interview-review-algorithm-is-easy-system-design-is-the-real-challenge-7723bc6ee018
Loop shape: **4 rounds** — engineering/algorithms, coding (machine-coding), system design, communication/behavioral. Thesis of the post: questions themselves are not tricky, but **"follow-ups are extremely deep."**

### Round 1 — Algorithm (graph) [LLD][DBMS]
- Q (verbatim fragment): a **Transportation Problem** — "Find a valid path from start to end" across multiple transportation methods/routes, then compute overall cost. Model as a graph + BFS.
  - Follow-up (verbatim): **"How to find the minimum cost path when each method has a different cost?"** (pushes BFS → weighted shortest path / Dijkstra).

### Round 2 — Machine coding [LLD]
- Q (paraphrased): implement an **M×N Tic-Tac-Toe class** (variable board size, not fixed 3×3) — design the class, move API, and win-detection.

### Round 3 — System design [SD][AI]
- Q (verbatim): **"Design a black-box AutoML service."**
  - Expected coverage: API design, database schema, data flow, training scheduling, experiment storage, model versioning, multi-user resource management.
  - Lesson (author's): SD "heavily favors candidates with ML-platform or data-infra background"; candidates fail by not progressing through follow-ups or losing logical structure.

### Round 4 — Behavioral (STAR) [Behavioral]
- Topics: resume deep-dive, most challenging project, technical difficulties, team-conflict resolution, motivation for Databricks.

_Honesty: strong round map and two near-verbatim prompts, but it's a coaching-service write-up with no stated personal outcome._

---

## Experience 3 — "How I Answered: 'Design a Spark Job That Processes Terabytes of Data Every 10 Minutes on Databricks'" (Nnaemezue Obi-Eyisi, May 1 2025) · Senior Data Engineer (Capgemini), design walk-through
Link: https://afroinfotech.medium.com/how-i-answered-design-a-spark-job-that-processes-terabytes-of-data-every-10-minutes-on-d4e25e89f6b2
Loop shape: single system-design question dissected. (Member-only article — body truncated on fetch; the question and opening approach are what's fully visible.)

### Round — System design (streaming pipeline) [SD][DBMS][Python]
- Q (verbatim): **"Let's say we need to process terabytes of data every 10 minutes. You're using Databricks. How would you design that?"**
  - Candidate approach: **clarify before designing** — asked about data source (Kafka / Event Hubs / cloud storage), data format (JSON / Parquet / CSV), and other requirements before proposing anything.
  - Author's framing: this "tests much more than your Spark syntax knowledge" — it's about architecting under a hard latency/throughput constraint (TB / 10 min), tradeoffs, reliability, and cost.
  - Lesson: the opening move that earns points is requirements-gathering, not jumping to `spark.read`.

_Honesty: full tradeoff detail (partitioning, joins, streaming vs batch, autoscaling) is behind the paywall and not quoted here — only the verbatim prompt and the clarify-first approach were recoverable._

---

## Experience 4 — "Just finished the interview for Databricks, Share the interview questions" (oa_vo interview support, Sep 21 2025) · VO, outcome not stated
Link: https://medium.com/@caoxinyi945/just-finished-the-interview-for-databricks-share-the-interview-questions-2593ee2b863b
Loop shape: VO split into **BQ (behavioral) + coding**. Described as relaxed, low-pressure; interviewer easy to communicate with.

### Round — Behavioral (BQ) [Behavioral]
- Q1 (verbatim): **"Describe the most complex or challenging data-related project you have handled. What specific difficulties did you encounter, and how did you ultimately resolve them?"**
- Q2 (verbatim): **"Please share a major optimization project you worked on that significantly improved system performance, reliability, or scalability."**
- Q3 (verbatim): **"Can you tell me about an example where your work had a direct and significant positive impact on customers or end users?"**
- Q4 (verbatim): **"Describe a project that you led end-to-end — from initial concept and technical design all the way through to final delivery."**
  - Lesson: BQ "goes smoothly as long as answers are logical and demonstrate professionalism."

### Round — Coding: sliding-window rate limiter [LLD][Concurrency][Python]
- Q (paraphrased, two linked parts): build a **request rate-limiting system over a 300-second (5-minute) window**. Core: **"maintain a deque (double-ended queue) to record the number of requests for each recent second,"** evict entries older than 300 s, and compute average access rate = total counts / 300.
  - Follow-up 1 (twist — memory): optimize memory when requests are **sparse over a large time span** (don't keep a bucket per empty second).
  - Follow-up 2 (twist — distribute it): **global frequency tracking across distributed machines** (count requests across a fleet, not one process).
  - This is the classic Databricks pattern: build a component, then "now make it memory-efficient / now make it distributed."

---

## Experience 5 — "FORESIGHT(2025) | Placement at Databricks | Mayukha Marla" (Student Welfare Group, IIT KGP, Sep 26 2025) · SWE new-grad (campus, joining Jul 2025), **OFFER (Day 0)**
Link: https://medium.com/@swgiitkgp/foresight-2025-placement-at-databricks-mayukha-marla-6dc1238f04fd
Loop shape: direct CV shortlist (CS dept, 9+ CGPA gate) → **3 interviews over ~2.5 hours** (2 technical DSA + 1 HR/leadership). Offer landed on Day 0 (notified mid–DE-Shaw interview).

### Rounds 1 & 2 — DSA [LLD][DBMS]
- Q (paraphrased): **"medium to hard LeetCode level"** standard problems — "nothing too crazy or out-of-the-box." No core-CS (OS/DBMS/Networks) questions actually asked, though the candidate prepared them anyway.
  - Prep that worked: Codeforces (1800+), CSES (DP, graphs, range queries), LeetCode Hard, contests.

### Round 3 — HR / leadership [Behavioral]
- 30–45 min, conversational, with a 15+-year interviewer. Graded on "clear communication and presence of mind"; more behavioral than technical.
  - Lessons: plan your interview order before Day 0; prioritize role fit over comp; interviewers ask about **everything on the CV**, so prepare the whole resume.

_Honesty: no verbatim DSA problems; strongest as a loop-shape + prep-strategy datapoint._

---

## Experience 6 — "How I Got Barred From Databricks — A Tale of Fragile Egos" (eternal_blizzard, Nov 21 2024) · SWE, Databricks India, **BARRED after passing**
Link: https://medium.com/@eternal_blizzard/how-i-got-barred-from-databricks-a-tale-of-fragile-egos-d02c0918fd71
Loop shape: multiple technical interviews → site-lead call (non-technical) → final round → team-match call with hiring manager. Candidate got **"LH (Leaning Hire) in all but one"** interview and cleared the **hiring committee (HC)**.
- Q content: **none quoted** — the author says only "I had great conversations with the interviewers" and gives no technical questions.
- What happened: after accepting a team match he cooled on it, tried to explore other locations, contacted other recruiters, and posted on Blind seeking feedback about the site lead — after which he was **barred**; a different HM who wanted to interview him was told not to.
- Value here: a rare data point on Databricks' **rubric vocabulary (LH / Leaning Hire, HC / hiring committee)** and the team-match stage — not a question source.

_Honesty: zero technical questions; included only for process/rubric color, tagged [Behavioral]._

---

## Experience 7 — "Databricks System Design Interview — Designing a Cloud Infrastructure" (bugfree.ai, Nov 22 2025) · SD study/teaching piece
Link: https://medium.com/@bugfreeai/databricks-system-design-interview-designing-a-cloud-infrastructure-d445c1f39ebd
Loop shape: single SD topic worked end-to-end. **Not a first-person sit-down** — a modeled answer to the kind of infra-design question Databricks asks. Useful because it mirrors the AutoML/provisioning flavor of their real SD rounds.

### Round — System design: multi-tenant cloud infra control/data plane [SD][Infra][Concurrency][Auth][DBMS]
- Prompt (framing, verbatim): **"Building a cloud infrastructure platform is fundamentally about orchestrating compute, storage, and networking abstractions into reliable, multi-tenant, self-service APIs."**
- Design skeleton the piece pushes:
  - **Control plane:** stateless load-balanced API gateway; JWT-based auth service [Auth]; Resource Management Service as a **state machine**; relational + time-series stores.
  - **Data plane:** async provisioning workers; host/hypervisor manager; monitoring & logging.
  - **Task queue + dedup [Concurrency]:** a **durable message queue**, idempotent provisioning via a **task UUID + `operations_log`**, exponential-backoff retries, dead-letter queues.
  - **Provisioning FSM:** `provisioning → running → stopping → stopped → deleting → deleted`; best-fit bin-packing for allocation.
  - **Durability:** WAL / write-ahead logs, persistent queues, transactional updates.
  - **Concurrency/scaling:** stateless services scale horizontally; composite index `(project_id, type, status)` for filtered queries.
- Tradeoffs it flags: relational vs NoSQL for metadata; time-series DB vs general storage for metrics; async vs sync provisioning APIs; metric granularity (1 s vs 1 min) vs storage cost.
- Why it matters for Databricks: the "durable queue + UUID dedup + FSM + WAL" toolkit is exactly what their **"now make it survive a crash / now distribute it"** follow-ups are testing.

_Honesty: teaching content, not an experience report — tagged accordingly._

---

## Experience 8 — "Design and Implement Transactional-Style Key-Value Stores: A Deep Dive into Time-Travel and Concurrency" (Dilip Kumar, Dec 22 2025) · LLD/Concurrency deep-dive (NOT explicitly Databricks-framed)
Link: https://dilipkumar.medium.com/design-and-implement-transactional-style-key-value-stores-a-deep-dive-into-time-travel-and-2c12a1d18eb3
Loop shape: single build-a-component problem taken to production depth. **Author does not label it a Databricks question**, but it maps almost 1:1 onto the durable-KV / snapshot-iterator / MVCC machine-coding rounds Databricks is known for, so it's included as a preparation analog.

### Round — Machine coding: transactional in-memory KV store [LLD][Concurrency][DBMS]
- Problem (verbatim): **"design a high-concurrency, in-memory Key-Value store that mirrors the operational integrity of production systems like Redis or RocksDB"** with ACID transactions and Snapshot Isolation.
- Requirements: `BEGIN` / `COMMIT` / `ROLLBACK`, **nested transactions**, **MVCC**, **"time-travel" queries** at a version/timestamp, **snapshot isolation**, thread safety.
- Follow-ups / twists (the canonical progression):
  1. **Survive a crash:** add a **Write-Ahead Log (WAL)** for recovery.
  2. **Make it thread-safe:** `std::shared_mutex` reader-writer locking (readers don't block writers, writers don't block readers).
  3. **Distribute it:** CAP theorem, consistent hashing, sharding.
- Design approach shown: hash map + version vectors for MVCC; binary search (`std::upper_bound`) for temporal reads; stack-of-deltas for nested transactions; optimistic concurrency with **first-committer-wins** validation.

_Honesty: strongest single mapping to the "durable KV / snapshot iterator, then thread-safe / crash-safe / distributed" Databricks LLD pattern, but attribution to Databricks is inferred, not stated by the author._

---

## Experience 9 — "The 10 Spark Interview Problems I Kept Getting Wrong" (DataExpert, Jun 16 2026) · Spark internals question set (data-engineering interviews; no explicit Databricks tag)
Link: https://dataexpert.medium.com/the-10-spark-interview-problems-i-kept-getting-wrong-14a1325309a5
Loop shape: 10 scenario problems. **Not Databricks-labeled**, but this is exactly the Spark-internals vocabulary the Databricks DBMS/data-engineering loops draw on — included for the [DBMS] track.

### Round — Spark internals scenarios [DBMS][SD][Python]
- Verbatim scenarios worth drilling:
  1. **Broadcast join threshold:** *"You have 2 DataFrames: 1 with 500 million rows (transactions) and 1 with 50,000 rows (store_locations). You join them on store_id. The join takes 45 minutes."*
  2. **repartition vs coalesce:** *"You have a DataFrame with 2,000 partitions after a wide transformation. You need to write it out to 100 Parquet files. Do you use repartition(100) or coalesce(100)?"*
  3. **Data skew + salting:** *"Your join between a fact table and a dimension table runs for 6 hours. The Spark UI shows 199 tasks complete in 2 minutes and 1 task running for the remaining 5 hours and 58 minutes."*
  4. **Window frame:** *"Write a PySpark expression to calculate a 7-day rolling average of daily_revenue, partitioned by store_id and ordered by transaction_date."*
  5. **Predicate pushdown through joins:** *"You read a 10TB Parquet table, join it with a 1GB table, then filter the result where region equals 'US'. You notice Spark reads all 10TB before applying the filter."*
  6. **Cache storage level:** reused DataFrame cached; storage memory at 95%, tasks 10× slower — pick the right `StorageLevel` (MEMORY_ONLY vs MEMORY_AND_DISK).
  7. **Executor OOM during shuffle:** *"Your Spark job fails with java.lang.OutOfMemoryError: Java heap space during a groupBy aggregation. The data fits in the cluster's total memory."*
  8. **Wide vs narrow:** classify map, filter, union, groupByKey, reduceByKey, join, coalesce, repartition.
  9. **AQE:** describe 2 runtime optimizations Adaptive Query Execution performs and where they surprise developers.
  10. **Sort-merge vs shuffle-hash join:** *"Under what conditions should you force a shuffle hash join instead of Spark's default sort-merge join?"*

_Honesty: not tied to a Databricks loop, but the highest-signal single list of the Spark-internals questions Databricks data/AI-infra interviewers pull from._

---

## Cross-track index

- **[LLD] / machine-coding** — M×N tic-tac-toe class (Exp 2); "implementation-type" build round (Exp 1); sliding-window rate limiter with a deque (Exp 4); transactional KV store (Exp 8); priority-queue/multiset (Exp 1). Pattern: **build the component, then harden it.**
- **[SD]** — "Design a Spark job that processes TB every 10 min on Databricks" (Exp 3, verbatim); "Design a black-box AutoML service" (Exp 2, verbatim); multi-tenant cloud-infra control/data plane with durable queue + FSM + WAL (Exp 7).
- **[Concurrency]** — thread-safe + distributed rate limiter, "count across the fleet" (Exp 4); snapshot isolation / MVCC / `shared_mutex` / WAL / first-committer-wins (Exp 8); durable-queue UUID dedup + idempotency (Exp 7).
- **[DBMS] / Spark-Delta internals** — shuffle, broadcast vs sort-merge join, data skew + salting, AQE skew handling, predicate pushdown, repartition/coalesce, OOM-in-shuffle (Exp 9); Delta Lake OCC/MVCC (coverage from the question-bank searches); graph shortest-path modeling of the Transportation Problem (Exp 2).
- **[AI]** — AutoML service design: training scheduling, experiment storage, model versioning, multi-user resource management (Exp 2); MLflow / MLlib pipeline scenarios (from search-level coverage).
- **[Python]** — PySpark window/rolling-average expression, `StorageLevel`, ThreadPoolExecutor (Exp 9, Exp 4, and search-level ThreadPoolExecutor pieces).
- **[Behavioral]** — 4 verbatim BQ prompts (Exp 4); STAR resume deep-dive + hardest project + conflict + "why Databricks" (Exp 2); HR/leadership round graded on communication (Exp 1, Exp 5); LH/HC rubric + team-match process (Exp 6).
- **[Auth]** — JWT auth service + per-layer RBAC inside the cloud-infra SD (Exp 7). Only appears as an SD sub-component, never a standalone round.
- **[Infra]** — provisioning workers, host/hypervisor manager, bin-packing, dead-letter queues, autoscaling under a TB/10-min SLA (Exp 3, Exp 7).
- **[OS]** — not directly asked in any experience; candidates prepared it (Exp 5) but reported it wasn't tested. THIN.
- **[Networks]** — same as OS: prep-recommended, not observed in the loops. THIN.
- **[DevTools]** — no Medium evidence of a dedicated round. THIN/absent.

### Notable verbatim questions (highest signal)
1. **"Let's say we need to process terabytes of data every 10 minutes. You're using Databricks. How would you design that?"** (Exp 3)
2. **"Design a black-box AutoML service."** (Exp 2)
3. **"How to find the minimum cost path when each method has a different cost?"** (Exp 2, the Transportation-Problem follow-up)
4. Rate limiter: **"maintain a deque ... to record the number of requests for each recent second"** → then *make it memory-efficient*, then *make it work across distributed machines* (Exp 4).
5. **"Describe a project that you led end-to-end — from initial concept and technical design all the way through to final delivery."** (Exp 4, BQ)
6. Transactional KV: **"design a high-concurrency, in-memory Key-Value store that mirrors the operational integrity of production systems like Redis or RocksDB"** → WAL for crash recovery → `shared_mutex` thread safety → shard/distribute (Exp 8).
7. Data skew: **"199 tasks complete in 2 minutes and 1 task running for the remaining 5 hours and 58 minutes"** (Exp 9).
