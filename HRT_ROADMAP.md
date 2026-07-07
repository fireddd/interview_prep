# HRT Roadmap — the executable tracker (SWE-Python door)

> **This is not another strategy doc.** The strategy lives in
> [`DREAM_PLAN_SWE.md`](DREAM_PLAN_SWE.md) (highest-probability door) and the hub
> [`DREAM_PLAN.md`](DREAM_PLAN.md). **This file is the thing you tick as you go.**
> Its only job is to convert the plan into ordered action and to attack the one
> variable that decides everything: **you have studied ~0% of this repo.**
>
> **No timeline. No week cap.** You advance a phase when its gate is green and you
> can *demonstrate* the skill — not when a calendar says. Take as long as the best
> shot requires; depth over speed. Extra time is not waste here — it's what turns
> "clears the SWE bar" into "comfortable in an HRT loop, with the Infra and QR
> doors still open."

## The one rule that makes this work

**Stop authoring. Start consuming.** Every study session ends by ticking a row in
that track's `PROGRESS.md` (⬜ → ✅). No commit to this repo should be new *content*
unless it's your artifact. A session with no PROGRESS tick didn't count.

## The weekly spine — un-crammable, runs EVERY week, forever

These are the long poles. They cannot be crammed later, so they run continuously
from now through the day you apply — regardless of which phase you're in.

| Cadence | Item | Why |
|---|---|---|
| **~4 hrs/wk** | **Hard DSA at HRT / Jane-Street tags**, timed, *explained out loud* | Gate A — the #1 filter, above FAANG bar |
| **1+ session/wk** | **`cpp/fundamentals`** → later `cpp/concurrency` | Gate D (literacy) → deeper C++ for the best shot |
| **~15 min/day** | **Mental math + weekly `quant/` EV** | your edge; DE-Shaw quant-flavored SWE + "why trading" |
| **~90 min/wk** | **The artifact** (Python backtester / matching engine), in public | closes the zero-public-artifact gap — your biggest HRT miss |

## The phases (advance when the gate is green — not on a clock)

Ordered, not timed. Finish a phase when its PROGRESS rows are ✅ **and** you can
demonstrate the skill cold. The spine runs on top of every phase.

### Phase 0 — Ignition (do first, fast)
- Finish the Python course — **table-stakes, do not deep-dive.**
- Create the **public artifact repo** + skeleton + build-in-public README.
- Turn on the **weekly spine** (DSA + C++ + daily math + artifact). It never stops.
- _Exit when:_ course done, artifact repo live, spine running for 2+ weeks.

### Phase 1 — SWE-door core (the bulk of Gates B/C/E)
- `system_design/` phases 1–5 (framework + core cases, **out loud, timed**).
- `dbms/` targeted (indexing, txns/MVCC, sharding) · `infra/` (Kafka, pipelines) · `auth/` (home turf, fast).
- `concurrency/` fundamentals · `os/` fundamentals + **DE-Shaw OS-internals slice** (VM/paging/semaphores) · `networks/` fundamentals.
- `lld/` machine-coding + thread-safe build (timed).
- **Behavioral: fill the ~21 `[FILL]`/`[VERIFY]` markers** in `behavioral/shubhransh/`.
- _Exit when:_ Gate C green (fundamentals fluent), design cases solid, markers filled.

### Phase 2 — Accelerant-ready (clear Gates A + B to the interview bar)
- `system_design/` **phase 6 (staff driving)** — 6–8 drills out loud, graded via `cross_curriculum/verbal_rehearsal/`.
- `ai_systems/` (the DE Shaw/Databricks/Glean accelerant differentiator).
- Behavioral out-loud reps (DR-drill/SDK/Epoch) + land the **"why trading"** through-line (`firm_specific/hft.md`).
- **Mocks** under a real clock (`cross_curriculum/mock_interview.py`) — coding + design; patch weak areas.
- _Exit when:_ Gates A + B green → **you are accelerant-ready (DE Shaw-tier). Apply to accelerants now, in parallel with Phase 3.**

### Phase 3 — Go deep for the best shot (uncapped — this is what the extra time buys)
The SWE bar is cleared; now build the depth that makes an HRT loop *comfortable*
and reopens the other two doors. Pick the strand(s) that match where you're
landing offers:
- **Systems depth (widens → Infra door):** `cpp/concurrency` (lock-free: Treiber, MS-queue, hazard pointers, MPMC, seqlock) → `cpp/lowlatency_systems` (SIMD/NUMA/kernel-bypass) → deep `os/` + `networks/` ⭐ phases. Pair with real Linux hardware.
- **Quant depth (widens → QR door):** `quant/` phases 9–13 (options/Greeks → Itô/BS → GM/Kyle → Avellaneda-Stoikov → stat-arb/GARCH/PCA) **+ external math** (measure-theoretic probability, linear algebra, ML-for-signals, real-data research). See [`DREAM_PLAN_QR.md`](DREAM_PLAN_QR.md).
- **Artifact v2:** upgrade it — latency writeup (C++), or a real-data backtest with honest overfit/capacity caveats (QR). This is the piece that most separates you.
- _Exit when:_ you can hold a deep systems **or** research conversation at HRT bar, and the artifact shows real depth. There is no rush here — this phase is the moat.

### Phase 4 — Mastery & apply (ongoing)
- Continuous mocks to bar · keep the spine warm · verbal rehearsal to STAFF grade.
- Join the **HRT Experienced Talent Community**; watch the board (it cycles).
- **Apply to HRT SWE-Python (Chicago/London/NYC) the moment Gates A+B+C are green** — don't wait for Phase 3 to be "finished"; it never fully is. Re-apply as you deepen.

## Readiness checkpoints (be honest at each)

- **After Phase 1:** fundamentals fluent, design cases solid, behavioral usable. Behind? Cut `dbms`/`infra` *depth* — never DSA, staff design, or the artifact.
- **After Phase 2:** could you pass a DE-Shaw-tier loop *today*? If yes → apply to accelerants. If no → name the failing gate and stay in Phase 2.
- **During Phase 3:** is the depth real, or are you collecting ⬜→✅ ticks without being able to explain it cold? The tick is not the skill.

## Gate tracker (the real scorecard — tick as you clear)

- [ ] **A — Algorithms at HRT bar** — hard sets consistent under time, explained cold
- [ ] **B — Staff-grade system design** — drive a distributed/data-pipeline design out loud
- [ ] **C — CS fundamentals fluent** — OS/networks/concurrency internals explained cold
- [ ] **D — C++ literacy** — read/reason about core C++ (→ deeper in Phase 3)
- [ ] **E — Story + fit** — production-SWE STAR bank filled + "why trading" landed
- [ ] **Artifact public** — Python backtester/sim (or C++ matching engine) on your GitHub
- [ ] **Depth (Phase 3, best-shot)** — systems OR research depth at HRT-loop comfort
- [ ] **Talent community** — joined HRT Experienced Talent Community; watching the board
- [ ] **→ APPLY** to HRT SWE-Python when A + B + C are green (don't wait on Phase 3 or an accelerant)

## This week

1. **Phase 0:** finish the Python course fast (table-stakes only).
2. Start the **weekly spine today**: one DSA hard-tag set + one `cpp/fundamentals`
   session + daily mental math. These never stop.
3. Create the **public artifact repo**.

## Weekly log (append one line per session block — this is your consumption proof)

- _(none yet — first tick goes here. If this list is empty, the plan hasn't started.)_
