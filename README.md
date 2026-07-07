# interview_prep

A self-authored, senior/staff-level interview-prep curriculum spanning systems,
C++, quant, and design. Every track is **runnable, stdlib-only, and test-covered**
— you learn by reading and executing real code and simulations, not slideware.

> **Start here:** pick a roadmap in **[`PLANS.md`](PLANS.md)**, then follow the
> live "what am I working on right now" pointer in **[`STUDY_PLAN.md`](STUDY_PLAN.md)**.

## The tracks

| Track | What it covers |
|---|---|
| [`quant/`](quant/) | Probability, EV, mental math, market-making, options, QR layer (Itô/BS, stat-arb) |
| [`cpp/`](cpp/) | C++20 fundamentals + concurrency (lock-free) + low-latency systems (SIMD/NUMA/kernel-bypass) |
| [`concurrency/`](concurrency/) | Python concurrency — threads, locks, GIL, async, memory model |
| [`os/`](os/) | OS internals — VM/paging, scheduling, futexes, NUMA, kernel bypass, timestamping |
| [`networks/`](networks/) | TCP/UDP, multicast market data, FIX/ITCH, feed handlers |
| [`system_design/`](system_design/) | HLD framework, case studies, **staff-level "driving the conversation"** layer |
| [`lld/`](lld/) | OOP, SOLID, the 23 GoF patterns, machine-coding rounds, thread-safe design |
| [`dbms/`](dbms/) | Indexing, transactions/MVCC, sharding, OLAP, Spark/lakehouse internals |
| [`infra/`](infra/) | Kafka/streaming, etcd/Raft, distributed-systems building blocks |
| [`auth/`](auth/) | AuthN/AuthZ, sessions/JWT, OAuth2/OIDC, mTLS, RBAC |
| [`ai_systems/`](ai_systems/) | ML-systems design, embeddings/ANN, RAG, retrieval/ranking, LLM serving, eval |
| [`behavioral/`](behavioral/) | STAR story bank, probe banks, firm-specific fit (incl. HFT) |
| [`devtools/`](devtools/) | Build systems (Bazel), tooling |
| [`cross_curriculum/`](cross_curriculum/) | Mock interviews, estimation, debugging playbook, **verbal rehearsal** (run out loud, under a clock) |

Most tracks carry a `SCHEDULE.md` (weekend-by-weekend), a `PROGRESS.md` (per-day
tracker), a `README.md`, and a `tests/` harness (`cpp/` builds via CMake instead;
`cross_curriculum/` is a tools/rehearsal directory).

## Roadmaps

Three sprint plans (indexed by **[`PLANS.md`](PLANS.md)**) and a long-horizon arc:

- **[`SWE_AI_PLAN.md`](SWE_AI_PLAN.md)** — data/AI SWE offer (~10 months); drops the HFT hedge.
- **[`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md)** — same primary core, keeps the HFT stretch alive.
- **[`LEARN_EVERYTHING_PLAN.md`](LEARN_EVERYTHING_PLAN.md)** — full-corpus mastery, no deadline.
- **[`DREAM_PLAN.md`](DREAM_PLAN.md)** — the no-timeline arc toward HRT (hub → the
  [SWE-Python](DREAM_PLAN_SWE.md), [infra](DREAM_PLAN_INFRA.md), and
  [QR](DREAM_PLAN_QR.md) door-specific plans). Execute it via
  **[`HRT_ROADMAP.md`](HRT_ROADMAP.md)** — the milestone-gated, tickable tracker.

Companion docs: [`STUDY_PLAN.md`](STUDY_PLAN.md) (live focus pointer),
[`COACH_REVIEW.md`](COACH_REVIEW.md) (firm-readiness grades),
[`REVIEW.md`](REVIEW.md) (per-track content review), [`PLAN.md`](PLAN.md) /
[`TODO.md`](TODO.md) (open work).

## Running the code

Content files are runnable directly, and most tracks carry a pytest harness:

```sh
python3 <track>/.../day_NN_*.py     # run a lesson/sim
pytest <track>/tests/               # run a track's test suite
```

C++ builds via CMake, e.g.:

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build && cmake --build cpp/fundamentals/build
```
