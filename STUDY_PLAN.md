# My Study Plan — chosen path, time-budgeted for April–May 2027

> My personal, ordered roadmap through the repo, budgeted against a real
> interview date, plus the **live "now" pointer**. Effectively the
> [`SWE_AI_PLAN.md`](SWE_AI_PLAN.md) lane (data/AI SWE — no HFT hedge, so `quant/`
> and `cpp/` are out of scope). See [`PLANS.md`](PLANS.md) to compare roadmaps.

## Now

**🎯 Completing the Python course** (Stage 1). Everything else is on hold until
this is done — except the **riders** (behavioral + DSA), which ride on top of
existing sessions and need no weekends of their own.

## Timeline (the constraint that shapes everything)

- **Interview loops: April–May 2027.** Recruiter screens / OAs can start
  Feb–March, so **first-round-ready by end of February**, fully ready by end of March.
- **Prep window: Jul 2026 → Mar 2027** ≈ **~26 productive weekends** (weekends
  only, ~80% attendance, December dips for holidays).
- **The hard truth:** the Core (Stages 1–8) wants ~40 weekends at full depth and
  I have ~26. So this plan is **compression-first** — every stage is hard-capped,
  each track's `SCHEDULE.md` fast-track (skip the flagged low-yield weeks) is the
  **default not the exception**, and the "great to have" tail (Stages 9–11) is
  **out of scope pre-interview** (do it only if I'm ahead, or after first loops).

## The order + weekend budget

Core = decides the outcome. Budgets are **caps**, not targets — if a stage runs
over, cut its depth, don't borrow from Stages 7–8. If weekends slip, cut from the
bottom (11 → 9), **never 7–8**.

| # | Stage | Track(s) | Cap | Tier |
|---|-------|----------|:---:|------|
| 1 | Python | *(the course — gap-fill, not a full beginner course)* + `lld/` ph. 0 & 7 tie-in | **3** | Core (now) |
| 2 | Python LLD | `lld/` (skim as senior: ph. 0 pythonic, ph. 5 real-world, ph. 8 machine-coding; skip pattern-by-pattern) | **3** | Core |
| 3 | Python concurrency | `concurrency/` (fundamentals: threads/locks/CV/GIL/async; skip lock-free depth) | **2** | Core |
| 4 | Infra | `infra/` (Kafka/streaming — data-firm design vocabulary) | **2** | Core |
| 5 | Auth | `auth/` (payments home-turf; fast, high-confidence) | **2** | Core |
| 6 | DBMS | `dbms/` (indexing, txns/MVCC, sharding, OLAP/lakehouse — the design-relevant slice) | **3** | Core |
| 7 | **System design + behavioral (mixed)** | `system_design/` (incl. **ph. 6 staff-driving**) + `behavioral/` | **6** | **Core ✅✅** |
| 8 | **AI systems** | `ai_systems/` (all 4 phases; the Glean/Databricks/DE-Shaw differentiator) | **4** | **Core ✅✅** |
| — | Buffer + mocks + company-specific | `cross_curriculum/` | **~1–2** | — |
| 9 | OS | `os/` | 0 (post-interview) | Great to have |
| 10 | Networks | `networks/` | 0 (post-interview) | Great to have |
| 11 | Devtools | `devtools/` | 0 (post-interview) | Great to have |

**Core total: ~25 weekends** against ~26 available — near-zero slack, so the caps
are load-bearing.

## Month-by-month

| Month | Focus | Riders running |
|-------|-------|----------------|
| **Jul** | Stage 1 — Python (cap 3, gap-fill) | Start behavioral fact-verification + DSA spine |
| **Aug** | Stage 2 — LLD (skim senior) | behavioral cool-downs · DSA |
| **Sep** | Stage 3 — Concurrency · Stage 4 — Infra | ″ |
| **Oct** | Stage 5 — Auth · start Stage 6 — DBMS · **start the system-design rider** (framework + 1 case study / 2 wknds) | ″ |
| **Nov** | Finish Stage 6 — DBMS · system-design rider continues | ″ · **mid-point gate (below)** |
| **Dec** | Stage 7 begins — system design deep (framework already seeded) + behavioral mixing | ″ *(holiday dip — plan light)* |
| **Jan** | Stage 7 continues — staff ph. 6, case studies, out-loud drills | behavioral reps · DSA |
| **Feb** | Stage 8 — AI systems (all 4 phases) · **first-round-ready** | ″ |
| **Mar** | Buffer — mocks, weak-area patching, company-specific prep | verbal rehearsal to STAFF grade |
| **Apr–May** | **INTERVIEW LOOPS** — company-specific, mocks, keep DSA warm | OS/networks only if idle |

## Mid-point gate (end of November — check honestly)

By end of November I must have **finished Stages 1–6** (foundations + data layer)
and have the **system-design rider underway**. If I'm behind: cut LLD /
concurrency / DBMS *depth* to protect Dec–Feb — the decisive tracks (system
design, behavioral, AI systems) are non-negotiable and must not get squeezed.

## Riders — no dedicated weekends; ride on top of other stages

- **Behavioral — no separate weekends.** ~20–30 min on the *end* of a session:
  clear the ~21 `[FILL]`/`[VERIFY]` markers in `behavioral/shubhransh/` early (low
  cognitive load — cool-down during Stages 1–5), then out-loud story reps later.
  One focused pass is folded into Stage 7. Can't be crammed → little-and-often.
- **DSA / LeetCode spine** — ~3–4 hrs/week, weekday evenings or as a warm-up.
  Near-bar (1734) so it's maintenance; the #1 gate — never let it lapse.
- **System-design rider (from Oct)** — the framework + one case study every other
  weekend, *before* Stage 7, so the highest-weight round gets long slow exposure
  and Stage 7 is deepening, not starting cold.

## Notes to self

- Stages 1–3 build the Python-and-fundamentals base everything assumes.
- Stages 4–6 are the domain/data layer (infra → auth → dbms).
- Stages 7–8 are where the offer is won — protect them; seed Stage 7 early via the rider.
- Stages 9–11 are post-interview unless I'm ahead. If I ever revive the HFT
  stretch, `quant/` + `cpp/` + OS/networks low-latency come back via
  [`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md) — a different bet.

## Firm coverage (verified) — see [`INTERVIEW_COVERAGE.md`](INTERVIEW_COVERAGE.md)

The plan's Stages 1–8 were checked against the real senior/staff loops at
Databricks, Confluent, Google, Stripe, Glean, Rippling, DE Shaw, and Uber. Verdict:
**covered end-to-end** after adding a multi-tenant SaaS design case, per-firm
behavioral fit notes (`behavioral/firm_specific/`), and a practical-rounds guide
(`cross_curriculum/practical_coding_rounds.md`). **One open decision:**

- **DE Shaw OS-internals.** DE Shaw's SWE loop genuinely drills OS internals
  (virtual memory, paging, semaphores) — which Stage 9 (`os/`) de-scopes. **If DE
  Shaw is a serious target, pull a thin OS-internals slice in as a rider** (VM/
  paging + synchronization). Its SWE probability is only a light brainteaser (not
  a gate), so keeping `quant/` out is fine.

## How to use this file

Keep it current. When a stage is done, tick it in the log and move the **Now**
pointer. If a cap is blown, that's the signal to fast-track harder, not to slip.

### Focus log

- _(in progress: Stage 1 — Python course. Nothing completed yet.)_
