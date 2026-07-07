# Dream Plan — HRT Software Engineer (Python-primary / Core)

> One of the door-specific Dream plans. Read the shared thesis, trunk, and
> apply-trigger in the hub first: **[`DREAM_PLAN.md`](DREAM_PLAN.md)**. This file
> is the execution plan for HRT's **Software Engineer – Python** (and **Software
> Engineer, C++ *or* Python** / **Core**) seats.
>
> **This is very likely your single highest-probability HRT door** — it stacks
> your two real strengths (native Python + genuine production-SWE experience) and
> requires *neither* of your two liabilities (C++ hot-path mastery, a PhD).
>
> Siblings: [`DREAM_PLAN_INFRA.md`](DREAM_PLAN_INFRA.md) (deeper C++ systems),
> [`DREAM_PLAN_QR.md`](DREAM_PLAN_QR.md) (the PhD-skewed research door).
>
> **To execute this plan, use [`HRT_ROADMAP.md`](HRT_ROADMAP.md)** — the
> milestone-gated, no-timeline tickable tracker that turns these gates into
> ordered phases you advance through at your own pace.

## Verified: the role exists and is Python-first

From HRT's own live postings (July 2026):
- **Software Engineer – Python** (experienced) — Chicago · London · NYC. **Python-primary.**
- **Software Engineer (C++ *or* Python)** — 2026 grads, London · NYC · Singapore,
  **$300k base**; req reads "working experience with C/C++ **or** Python, and
  **good CS fundamentals**" — the language is explicitly interchangeable.
- **Core Engineer** — infra/platform SWE; system design, data pipelines, "same
  rigor as algorithm developers."

**The gate is never the language.** HRT tests **algorithms + system design + CS
fundamentals + design/debugging** at a bar harder than FAANG. Python fluency is
table stakes (and you already have it); it does not clear the gate. *(See the hub
for why "studying Python in depth" ≠ qualifying.)*

## Why this door fits you

| HRT SWE-Python wants… | You already have… |
|---|---|
| Robust systems at scale/performance, in Python | Native Python; PhonePe payment-gateway SDK author (~$1M rev), Epoch framework owner, `epoch-cli` |
| Reliability / correctness under real money | **OMX DR drill** (shortened RTO), mid-based kill switches, reconciliation, Mahape DC migration |
| Distributed-systems judgment | Kafka, RabbitMQ, Aerospike, Temporal, AWS, service decoupling (Zamp Actions-Hub) |
| "Comfort with markets / why trading" | Real quant lineage — AlphaGrep (Sharpe 4+), WorldQuant (live alphas), MS FID strat |
| C++ *literacy* (core is C++) | Learning C++ from the `cpp/` track — needs *reader/contributor*, **not** hot-path master |
| No PhD required | — (this door doesn't gate on it) |

This is the door where your résumé already *reads* like a fit. Your job over the
next window is to (1) lift **algorithms** to HRT's bar, (2) sharpen **system
design** to staff bar, (3) reach **C++ literacy**, and (4) package the
production-SWE + markets story. That's a shorter climb than the other two doors.

## What HRT's SWE loop tests (and where the repo covers it)

| Round | What it probes | Repo coverage |
|---|---|---|
| Coding (hard, multiple) | Algorithms + data structures under time, **above FAANG bar**; clean design & debugging | **external DSA (HRT tags)** · `lld/` · `cross_curriculum/` |
| System design | Distributed systems, data pipelines, storage, performance/scale | `system_design/` (incl. staff ph. 6) · `infra/` · `dbms/` |
| CS fundamentals | OS internals, networking, concurrency — verbally fluent | `os/` `networks/` `concurrency/` (fundamentals) |
| Python / practical build | Correct, idiomatic, well-tested Python under a clock; debugging | `lld/` (machine-coding) · `concurrency/` (thread-safe) · the Python course |
| C++ literacy | Read/reason about C++; not architect hot paths | `cpp/fundamentals` (weeks 1–6) |
| Behavioral / fit | Direct register, updating speed, "why trading", pressure-mechanism-first | `behavioral/` + `firm_specific/hft.md` |

## The gates (milestone, not date — this door's cut)

| Gate | "Green" means | Tracks |
|---|---|---|
| **A — Algorithms at HRT bar** | Hard LeetCode consistently under time; can solve + explain + optimize cold. **The #1 filter.** | external DSA (HRT/Jane-Street tags) · `cross_curriculum/` |
| **B — Staff-grade system design** | Drive a distributed-systems / data-pipeline design end-to-end at staff bar; performance- and failure-aware. | `system_design/` ph. 6 · `infra/` · `dbms/` |
| **C — CS fundamentals fluent** | OS/networks/concurrency internals explained cold; the DE-Shaw-style VM/paging/semaphore probes. | `os/` `networks/` `concurrency/` |
| **D — C++ literacy** | Read core-systems C++, reason about it, make small contributions; sanitizer-aware. *(Not hot-path mastery.)* | `cpp/fundamentals` wk 1–6 |
| **E — Story + fit** | Production-SWE STAR bank complete (DR drill, SDK, Epoch) + a landed "why trading" through-line. | `behavioral/` (fill the ~21 markers) · `firm_specific/hft.md` |

**Apply trigger:** A + B + C green (D + E strong) → apply to HRT SWE-Python
directly, regardless of whether you've landed an accelerant.

## What you actually need to DO (the full checklist)

**1. Algorithms — your #1 gate, start now, never stop.**
- Drill **hard** LeetCode at HRT / Jane Street / Two Sigma tags — not volume, *difficulty + speed + clean explanation*. You're near-bar (1734); the lift is the top end: hard graphs, DP, greedy-with-proof, tricky data structures, and *talking while solving*.
- Weekly timed mock-coding out loud (`cross_curriculum/` + a peer/Claude-as-interviewer). The bar is "solve, justify complexity, debug, optimize" — not just AC.

**2. System design — lift your real strength to staff bar.**
- Work `system_design/` phases 1–5 then **phase 6 (staff driving)**; drill the 8 design cases *out loud* under a clock.
- Bias cases toward HRT-shaped systems: **market-data pipelines, backtesting/simulation platforms, time-series storage, low-latency-aware distributed systems, exactly-once/idempotent processing** (your payments idempotency edge applies directly).

**3. CS fundamentals — make them verbal.**
- `os/` (VM/paging, scheduling, futexes/semaphores, memory model), `networks/`
  (TCP/UDP, multicast, sockets), `concurrency/` fundamentals (threads/locks/GIL/async).
- Target: explain any of these cold. Pull the thin **DE-Shaw OS-internals slice**
  (VM/paging + synchronization) — it doubles for HRT's fundamentals round.

**4. C++ — reach literacy, not mastery.**
- `cpp/fundamentals` weeks 1–6 (object model, RAII/smart pointers, move semantics,
  templates, STL, modern idioms). Enough to **read and contribute** to a C++ core
  codebase and reason about performance. Skip deep lock-free/kernel-bypass unless
  you later commit to the [infra door](DREAM_PLAN_INFRA.md).

**5. The artifact — Python-first, public, build-in-public.**
- Ship a **Python market-data / backtesting / matching-engine-in-Python** project
  (grows from `lld/` machine-coding + `quant/` MM capstone), *or* the **C++
  matching engine** if you want to prove C++ literacy hard. For this door a
  clean, well-tested, well-documented **Python simulation/backtester** is on-target
  and plays to your strengths. It's also your first **public** artifact (the repo
  currently ships nothing public).

**6. Behavioral + "why trading" — cheap, high-weight, currently zero.**
- Fill the **~21 `[FILL]`/`[VERIFY]` markers** in `behavioral/shubhransh/` with
  real numbers; rehearse the DR-drill / SDK / Epoch / RBAC stories out loud in the
  **direct, mechanism-first register** HRT wants (`firm_specific/hft.md`).
- Land the "why trading" through-line: your quant lineage + a self-directed
  artifact + payments-as-"wrong-answers-cost-money-in-real-time" bridge.

**7. Application logistics — this door cycles.**
- HRT's board often shows "no jobs fit filter" on default — roles open/close and
  are talent-community-gated. **Join the Experienced Talent Community, watch the
  board, and apply the moment the experienced *Software Engineer – Python* req is
  open** (Chicago/London/NYC). You're relocating abroad — target those offices.
- Apply directly the moment Gates A+B+C are green; don't wait on an accelerant.

## Repo priority for this door

| Weight | Tracks |
|---|---|
| ✅✅✅ | **external DSA (HRT tags)** · `system_design/` incl. staff ph. 6 |
| ✅✅ | `infra/` · `dbms/` · `os/` `networks/` `concurrency/` (fundamentals) · `lld/` (machine-coding/thread-safe) · `behavioral/` |
| ✅ | `cpp/fundamentals` wk 1–6 (literacy) · `quant/` ph. 1–8 (markets fluency + "why trading") · the Python artifact · `cross_curriculum/verbal_rehearsal/` |
| ○ | deep `cpp/concurrency` + `cpp/lowlatency_systems` (infra door) · `quant/` QR layer (QR door) · `auth/` `ai_systems/` (accelerant only) |

## Accelerant firms for this door (ranked)

1. **DE Shaw** (SWE) — markets-adjacent, Python-heavy, relocation path; serves this door + seeds the others. Best.
2. **Two Sigma / Squarepoint / Citadel** — strong Python + distributed-systems platform orgs.
3. **Jane Street / Jump / Optiver** platform/tooling teams — HFT-infra directly.
4. **Uber / Google — a systems/infra/data-platform org** (not generic product) — relocation + algo-sharpening + brand.
5. **Databricks / Confluent / Stripe** — elite distributed-systems Python/JVM shops; weaker markets adjacency.

## Honest probability & the timeline reality

- **Your most reachable HRT door, and the shortest realistic path** — because your
  résumé already fits the *profile*; the gap is the *bar* (algorithms + system
  design at HRT level), not a multi-year skill you lack.
- **Still not a 6–9 month "get in" — it's a 6–9 month "get accelerant-ready +
  clear Gate A/C."** HRT's algorithm bar is above FAANG and its roles cycle; a
  realistic direct-HRT window for this door is ~1–2 years of sustained drilling,
  faster if an accelerant (DE Shaw-tier) re-dates your markets exposure meanwhile.
- **Risk: algorithms plateau below HRT bar.** The dominant failure mode for this
  door. Mitigation: it gets the most-protected weekly hours; drill *hard* tags and
  *out-loud* explanation, not easy volume.
- **Risk: C++ illiteracy screens you.** Mitigation: `cpp/fundamentals` to
  reader-level; you don't need mastery, but zero C++ is a red flag for a C++ core.
- **Risk: roles never open in your office/timing.** Mitigation: talent community +
  accelerant-in-parallel so you're not idle-waiting.

## Gate checklist (tick as you clear)

- [ ] **A** — hard algorithms consistent under time, explained cold (HRT bar)
- [ ] **B** — staff-grade distributed-systems / data-pipeline design, out loud
- [ ] **C** — OS/networks/concurrency internals verbally fluent
- [ ] **D** — C++ literate (read/contribute; sanitizer-aware)
- [ ] **E** — production-SWE STAR bank filled + "why trading" landed
- [ ] artifact public (Python backtester/sim, or C++ matching engine)
- [ ] joined HRT Experienced Talent Community; watching the board
- [ ] **→ APPLY TO HRT SWE-PYTHON** when A + B + C are green (don't wait on an accelerant)
