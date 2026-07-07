# Study Plan — Learn Everything (full-corpus mastery)

The completionist path through the **entire repo** — all 14 tracks, every phase,
every exercise and capstone — ordered so each block only needs what came before
it. No firm targeting, no deadline pressure: the goal is genuine mastery of
systems, C++, quant, data, design, and AI. If you have a fixed interview date,
use [`SWE_AI_PLAN.md`](SWE_AI_PLAN.md) or [`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md)
instead — see [`PLANS.md`](PLANS.md).

> This is the current full-corpus completionist plan (it took over that role from
> an older, narrower systems-HFT-only draft). Note: [`STUDY_PLAN.md`](STUDY_PLAN.md)
> is **not** a roadmap — it's now the live "current focus" pointer for whatever
> single thing is being worked on right now.

## Who this is for

Someone who wants to *own* the material for its own sake — not to pass a
particular loop by a particular date. You'll finish able to teach any of it. The
tradeoff is time: done thoroughly this is a **multi-year, weekend-paced**
commitment.

## Timeline (weekend-paced, ~1 productive session/weekend)

| Approach | Study weekends | Calendar\* |
|----------|:---:|:---:|
| High-yield (skip each `SCHEDULE.md`'s flagged low-ROI weeks) | ~150 | **~3 years** |
| Push harder (~3 lessons/weekend, fewer buffers) | ~120 | ~2.5 years |
| Fully thorough (every lesson + exercise + capstone, no skips) | ~230+ | ~4–4.5 years |

\* Calendar runs longer than weekends ÷ 52 (travel, life). Track completion in
each track's `PROGRESS.md`.

## The order (dependency- and pedagogy-ordered)

Each block only requires what precedes it. Within a block, follow that track's
`SCHEDULE.md` fast-track ordering.

### Block 1 — Python + LLD fundamentals  (`lld/` phases 0–7) · ~26 wknds
The Pythonic base everything else is written in. Object model, SOLID, all 23 GoF
patterns, real-world design problems, testing/TDD, and Python memory internals
(refcounting, GC, `__slots__`, weakref, profiling). **Milestone:** model a system
in idiomatic Python and explain GC/refcounting cold.

### Block 2 — CS fundamentals: Concurrency + OS core  (`concurrency/` + `os/` 1–6) · ~40 wknds
Threads, locks, condition variables, semaphores, deadlock, producer/consumer,
thread pools, the GIL, async, lock-free (with the honest Python-sim caveat); then
processes/threads, scheduling, the memory hierarchy + cache + false sharing,
virtual memory/TLB/huge pages, futexes from scratch, memory ordering, I/O &
filesystems (`mmap`, page cache, io_uring). **Milestone:** explain a context
switch, a cache miss, and a futex wait.

### Block 3 — Networks + the low-latency convergence  (`networks/` + `os/` 7–9 + `cpp/lowlatency_systems`) · ~34 wknds
TCP internals/tuning, UDP multicast + market-data feeds (A/B, gap recovery),
sockets/epoll, the kernel network stack, kernel bypass (DPDK/AF_XDP/Onload as
honest sims + C refs), NUMA, CPU pinning/isolation, TSC/PTP, SIMD, an FPGA
supplement, and a tick-to-trade latency-budget capstone. **Milestone:** walk a
packet wire-to-app and name every latency source.

### Block 4 — C++ for real  (`cpp/fundamentals` + `cpp/concurrency` + `cpp_drills/`) · ~30 wknds
The demonstrable low-latency skill the Python tracks can only *simulate*: object
model, RAII/smart pointers, move semantics, templates, STL, UB & performance
(TSC/`rdtscp`, p50/p99/p99.9), and lock-free concurrency (hazard pointers, bounded
MPMC, seqlock), verified ThreadSanitizer-clean. Pair with real Linux hardware.
**Milestone:** implement and defend a lock-free structure in C++20.

### Block 5 — The data layer  (`dbms/` all 8 phases) · ~20 wknds
Relational model, normalization, SQL depth, indexing & B-trees, query plans &
join algorithms & the cost-based optimizer, transactions/MVCC/isolation,
replication & sharding, NoSQL, OLAP/columnar, and the Spark/lakehouse phase.
**Milestone:** read an EXPLAIN plan and design a schema + index for a workload.

### Block 6 — Design: HLD + infra + auth  (`system_design/` all 6 phases + `infra/` + `auth/`) · ~26 wknds
The 7-step HLD framework, estimation, scaling (LB/cache/consistent-hashing/
sharding/multi-region/cells), communication (APIs/queues/realtime/rate-limiting),
reliability (CAP/consensus/saga/CDC), a dozen case studies, and **phase 6 —
staff-level driving the conversation**. Then streaming infra (Kafka/Flink/etc.)
and auth (OAuth2/OIDC, JWT/JWKS, RBAC, PKCE). **Milestone:** drive an open-ended
design to a staff grade with tradeoffs named unprompted.

### Block 7 — AI / ML systems  (`ai_systems/` all 4 phases) · ~10 wknds
The ML-systems design frame, embeddings & ANN, RAG, hybrid retrieval + reranking,
permission-aware retrieval/freshness, ranking funnels, LLM inference & serving,
evaluation, and the Design-Glean capstone. **Milestone:** design an enterprise-RAG
system end-to-end with an eval story.

### Block 8 — Quant  (`quant/` all 13 phases) · ~26 wknds
Mental math (Optiver 80-in-8), combinatorics, probability/EV/Bayes, distributions,
random processes, brainteasers + Kelly, market making (scored game), options
(fair value + Greeks), and the QR layer (stochastic calculus, microstructure
models, stat-arb/time-series). **Milestone:** run a scored market-making game and
options round out loud.

### Woven throughout — Behavioral, verbal rehearsal, tooling, devtools
- **`behavioral/`** — build and rehearse the STAR bank continuously from Block 1 on.
- **`cross_curriculum/`** — the mock interview, estimation drill, debugging
  playbook, LeetCode-concurrency, C++ drills, and `verbal_rehearsal/` (design
  drills, oral quiz, math sprint, market-making dealer). Use these to *rehearse*
  material at least one block behind where you're studying.
- **`devtools/`** — Bazel/build systems etc.; slot in where relevant.
- **DSA / LeetCode** — drill externally throughout; intentionally not duplicated here.

## Review cadence

Every ~6th weekend is REVIEW, not new material: cold-recall the
`interview_questions.md` from your two oldest phases + the most recent, and re-run
one prior capstone. The block totals include these buffers.

## The last mile (off the page)

- **Hands-on Linux profiling & kernel bypass on real hardware** — `perf c2c`/
  `perf stat`, TSC timing, DPDK/AF_XDP; the lessons scaffold with C refs, but the
  running happens on real Linux + NICs.
- **AI systems / DBMS on real infra** — run RAG on a real vector DB + inference
  server, and SQL on a real engine, to convert the models into muscle memory.
- **OCaml** (Jane Street) — uncovered; add externally if you want that door.

---

**Bottom line:** eight blocks, dependency-ordered, ~150 high-yield weekends
(~3 years) up to ~230+ fully thorough (~4+ years). This is the mastery path, not
the interview path — if a real deadline exists, switch to the targeted plans in
[`PLANS.md`](PLANS.md), which draw on these same tracks in a compressed,
firm-focused subset.
