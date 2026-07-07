# HRT Roadmap — the executable tracker (SWE-Python door)

> **This is not another strategy doc.** The strategy lives in
> [`DREAM_PLAN_SWE.md`](DREAM_PLAN_SWE.md) (highest-probability door) and the hub
> [`DREAM_PLAN.md`](DREAM_PLAN.md). **This file is the thing you tick every
> weekend.** Its only job is to convert the plan into weekly action and to attack
> the one variable that decides everything: **you have studied ~0% of this repo.**
>
> Horizon: ~26 productive weekends (Jul 2026 → Mar 2027). Goal for the window:
> **clear SWE-door Gates A + C, become accelerant-ready (DE Shaw-tier), and get the
> artifact public.** Direct-HRT is the ~1–2 yr arc this window launches.

## The one rule that makes this work

**Stop authoring. Start consuming.** Every study session ends by ticking a row in
that track's `PROGRESS.md` (⬜ → ✅). No commit to this repo should be new *content*
unless it's your artifact. If a weekend produced no PROGRESS tick, it didn't count.

## The weekly spine — un-crammable, runs EVERY week regardless of the block

These four cannot be crammed later; they are the long poles. Protect them first.

| Cadence | Item | Why |
|---|---|---|
| **~4 hrs/wk** | **Hard DSA at HRT / Jane-Street tags**, timed, *explained out loud* | Gate A — the #1 filter, above FAANG bar |
| **1 session/wk** | **`cpp/fundamentals`** (reader-level) | Gate D — C++ *literacy* (core is C++) |
| **~15 min/day** | **Mental math + weekly `quant/` EV** | your edge; DE-Shaw quant-flavored SWE + "why trading" |
| **~90 min/wk** | **The artifact** (Python backtester / matching-engine-in-Python), in public | closes the zero-public-artifact gap — your biggest HRT miss |

## The 26-weekend schedule (tick the box when the block's PROGRESS rows are ✅)

Blocks are **caps, not targets** — if one overruns, fast-track (skip flagged
low-yield days) rather than borrow from the design/behavioral weeks. Spine runs on
top of every row.

| # | Wknd focus (study → tick PROGRESS) | Tracks / where | Gate |
|:-:|---|---|:-:|
| 1 | Finish the Python course (table-stakes; **do not deep-dive**) | the course | D |
| 2 | Kick off artifact repo (public) + skeleton + build-in-public README | your artifact | — |
| 3–4 | System-design framework | `system_design/` ph.1–2 | B |
| 5–6 | Core design cases (out loud, timed) | `system_design/` ph.3–4 | B |
| 7 | Concurrency fundamentals (threads/locks/GIL/async) | `concurrency/` (skip lock-free depth) | C |
| 8–9 | DBMS design slice (indexing, txns/MVCC, sharding) | `dbms/` targeted | B |
| 10 | Auth (home turf; fast) | `auth/` | — |
| 11–12 | Infra / streaming (Kafka, data pipelines) | `infra/` | B |
| 13 | **Mid-point gate — see below.** Behavioral: fill the ~21 `[FILL]`/`[VERIFY]` | `behavioral/shubhransh/` | E |
| 14–15 | OS fundamentals + **DE-Shaw OS-internals slice** (VM/paging/semaphores) | `os/` (fundamentals only) | C |
| 16 | Networks fundamentals (TCP/UDP, sockets, multicast) | `networks/` (fundamentals) | C |
| 17–19 | **Staff system design (phase 6, driving)** — 6–8 drills out loud, graded | `system_design/` ph.6 + `cross_curriculum/verbal_rehearsal/` | B |
| 20 | LLD machine-coding + thread-safe build (timed) | `lld/` ph.8 + concurrent | A/B |
| 21 | AI-systems (accelerant differentiator; DE Shaw/Databricks/Glean) | `ai_systems/` | — |
| 22 | Behavioral out-loud reps (DR-drill/SDK/Epoch) + "why trading" | `behavioral/` + `firm_specific/hft.md` | E |
| 23–24 | **Mocks** — coding + design under a real clock; patch weak areas | `cross_curriculum/mock_interview.py` | A/B |
| 25 | Company-specific (DE Shaw OS rider, HRT SWE prep) + artifact polish | — | — |
| 26 | Buffer / verbal rehearsal to bar / **apply when board opens** | — | all |

**De-scoped for this window** (revisit post-accelerant or if you commit to a door):
deep `cpp/concurrency` lock-free + `cpp/lowlatency_systems` (infra door),
`quant/` QR layer 11–13 (QR door), `os/`+`networks/` deep phases, `devtools/`.

## Mid-point gate (≈ weekend 13 — check honestly)

By here you must have: system-design framework + core cases done, DSA visibly
harder, the artifact *running* (not perfect), behavioral markers filled. Behind?
Cut design/DBMS *depth* — never cut DSA, staff-design (17–19), or the artifact.

## Gate tracker (the real scorecard — tick as you clear)

- [ ] **A — Algorithms at HRT bar** — hard sets consistent under time, explained cold
- [ ] **B — Staff-grade system design** — drive a distributed/data-pipeline design out loud
- [ ] **C — CS fundamentals fluent** — OS/networks/concurrency internals explained cold
- [ ] **D — C++ literacy** — read/reason about core C++ (not hot-path mastery)
- [ ] **E — Story + fit** — production-SWE STAR bank filled + "why trading" landed
- [ ] **Artifact public** — Python backtester/sim (or C++ matching engine) on your GitHub
- [ ] **Talent community** — joined HRT Experienced Talent Community; watching the board
- [ ] **→ APPLY** to HRT SWE-Python (Chicago/London/NYC) when A + B + C are green

## This week

1. Weekend block **#1** (finish the Python course — fast, table-stakes only).
2. Start the **weekly spine today**: one DSA hard-tag set + one `cpp/fundamentals`
   session + daily mental math. These never stop.
3. Create the **public artifact repo** (block #2 can start in parallel).

## Weekly log (append one line per weekend — this is your consumption proof)

- _(none yet — first tick goes here. If this list is empty, the plan hasn't started.)_
