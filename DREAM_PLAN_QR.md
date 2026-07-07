# Dream Plan — HRT Quantitative Researcher

> One of two door-specific Dream plans. Read the shared thesis, trunk, and
> apply-trigger in the hub first: **[`DREAM_PLAN.md`](DREAM_PLAN.md)**. This file
> is the execution plan for HRT's **Quantitative / Algo Researcher** seats — **your
> most background-aligned door** (it leans on a genuine trading track record), but
> **the harder one by credential** (it wants current deep math and is PhD-skewed).
>
> Sibling: [`DREAM_PLAN_INFRA.md`](DREAM_PLAN_INFRA.md) (the infra door).

## Why this door fits you — and where it doesn't

**It fits your history better than anything.** QR is about finding, validating, and
deploying statistical signals. You have *done the real thing*:
- **AlphaGrep** — Quant Trading Analyst; Indian-equities strategies, **Sharpe 4+
  pre-cost**, traded live.
- **WorldQuant** — Research Consultant; **alphas traded live**, Gold in the Spring
  Alphathon (**2nd in India**, 23rd international).
- **Morgan Stanley FID** — Quantitative Strategist; 10+ Valuation Adjustments
  across desks (structured notes, FX).
- **MSc Economics** (BITS dual degree) + **UNSW dark-pool / ASX microstructure
  research** + **MIT Media Lab RL research** + **Citadel Terminal-One** runner-up.

Almost no applicant walks in with a *live, positive-Sharpe trading record*. That is
your wedge, and it's the strongest possible "why trading."

**Where it doesn't fit (be honest):**
- **Currency.** The lineage is 2017–2022; you've been a payments/AI SWE since.
  Research fluency decays — you must bring it back to *present tense*.
- **Depth.** The repo grades your QR-math slice weakest (**C+/B−**): **no
  stochastic calculus, no Glosten-Milgrom/Kyle/Avellaneda-Stoikov reflex, no
  stat-arb/time-series/linear-algebra core.** QR loops probe exactly these.
- **Credential.** HRT QR is **PhD-skewed**. Your MSc-Econ + BITS-dual + research
  stints are respectable but not a quant PhD — you offset that with the **live
  track record + a public research artifact**, or you don't get past the filter.

So: *most aligned by background, hardest by credential.* The plan below is a
math-and-research rebuild on top of a real trading spine.

## What HRT's QR loop tests (and where the repo covers it)

| Round | What it probes | Repo coverage |
|---|---|---|
| Probability / brainteasers (hard) | Fast, correct probability + EV + combinatorics under pressure | `quant/` ph. 2–6 · `cross_curriculum` MM game |
| Math | Linear algebra, calculus, **stochastic processes** | `quant/` ph. 11 (Itô/BS) — **thin; supplement externally** |
| Statistics / ML | Estimation, regression, time-series, overfitting, validation | `quant/` ph. 12–13 (pairs/GARCH/PCA) — **thin; supplement** |
| Research thinking | "How would you find/validate a signal? guard against overfit?" | your AlphaGrep/WorldQuant experience + a research artifact |
| Coding | Python (native ✅), data manipulation; some C++ | `quant/` (Python) · `cpp/` (light) |
| Markets / microstructure | Market-making, adverse selection, order flow | `quant/` ph. 7–8 · `networks/` market-data · UNSW research |
| Fit / "why trading" | Direct register, updating speed, comp honesty | `behavioral/firm_specific/hft.md` |

## The gates (milestone, not date — this door's cut)

| Gate | "Green" means | Tracks |
|---|---|---|
| **A — Accelerant offer** | A research/quant seat at a systematic shop, relocation-viable (re-enters markets, re-dates your lineage). | see accelerant list below |
| **B — QR math + stats, current** | Stochastic calculus, linear algebra, time-series/econometrics, ML-for-signals — fluent, not just seen. | `quant/` ph. 11–13 **+ substantial external math** |
| **C — Probability + research reasoning** | Hard probability/EV under a clock; can design + defend a signal-research process (validation, overfit guards, capacity). | `quant/` ph. 2–8 · your live-alpha experience |
| **D — Research artifact, public** | A backtested strategy / signal-research writeup / market-making simulator that shows *research taste*, not just code. | `quant/` MM capstone → the MM simulator |

**Apply trigger:** B + C + D green → apply to HRT QR directly, regardless of A.

## The highest-leverage artifact for THIS door

> **A market-making simulator (Avellaneda-Stoikov inventory model over a limit-order
> book) OR a documented, honestly-backtested signal-research writeup** — public,
> with the *research reasoning* foregrounded (hypothesis → data → validation →
> overfit/capacity caveats).

For QR, the artifact must show **research judgment**, not engineering polish. It
re-dates your AlphaGrep/WorldQuant lineage into present tense and gives the loop a
concrete thing to interrogate. Grows from the `quant/` market-making capstone. Pair
it with the build-in-public log ("returning to markets research — rebuilding the
math from the ground up").

*(The matching engine from the infra plan is still a decent secondary signal, but
for QR the market-making / signal artifact is more on-point.)*

## Repo priority for this door

| Weight | Tracks |
|---|---|
| ✅✅✅ | `quant/` **all phases, esp. 11–13 (QR layer)** · **external math** (stochastic calc, linear algebra, time-series, ML) · external DSA (HRT tags) |
| ✅✅ | `quant/` ph. 2–8 (probability/EV/MM) · the research artifact · `behavioral/firm_specific/hft.md` |
| ✅ | `networks/` market-data/microstructure · `cross_curriculum/verbal_rehearsal/` (MM game, 80-in-8) · `cpp/fundamentals` (light — QR codes some C++) |
| ○ | `os/` `infra/` `dbms/` `lld/` `auth/` `ai_systems/` — Gate A (accelerant) only |

**The external-math reality:** the repo is a *starting scaffold* for QR math, not
sufficient. Budget real study outside it — a stochastic-calculus text, a
time-series/econometrics course, linear algebra, and an ML-for-finance track. This
is the single biggest lift on this door.

## Accelerant firms for this door (ranked)

1. **DE Shaw / Two Sigma / Squarepoint** — systematic research; markets-adjacent + relocation. Best.
2. **WorldQuant / AlphaGrep (re-entry)** — you have *history* here; a fast way to re-date the lineage, though weaker as a direct HRT springboard.
3. **Cubist / Point72, Man-AHL, Millennium/Balyasny pods** — research seats.
4. **Graviton / other India-based quant research** — India-first re-entry, then relocate.
5. **Optiver / IMC quant-trader door** — adjacent (the `quant/` track's home target); trading not research, but re-enters markets.

## Start-now long-lead items

1. **Rebuild the math, weekly, forever** — this is the long pole for QR and cannot
   be crammed. Start `quant/` ph. 11 now + a stochastic-calculus/linear-algebra
   text in parallel with the current pointer.
2. **The research artifact**, incrementally, in public — a backtest or MM sim with
   honest validation. Start the log.
3. **Daily probability/EV + mental-math** (`quant/` ph. 1–8) — your home turf; keep
   it sharp and present-tense.
4. **Trunk items** (shared): DSA warm at HRT tags, "why trading" narrative.

## Honest probability & risk

- **Best-aligned, hardest-credentialed.** Your live track record is a genuine
  differentiator, but the **PhD skew + math-currency gap** is the real filter.
  "Realistic" = years of math rebuild + a research artifact that speaks for itself.
- **Risk: math never reaches current QR depth.** Dominant failure mode. Mitigation:
  weekly external math is the most-protected block; the artifact forces applied
  reps. If it stalls, the **Infra door** ([`DREAM_PLAN_INFRA.md`](DREAM_PLAN_INFRA.md))
  is the live alternative — which is exactly why you run both trunks.
- **Risk: lineage keeps aging in a non-markets job.** Mitigation: bias Gate A hard
  toward a *research/systematic* accelerant so markets domain accrues as salary.
- **Risk: credential filter screens you out pre-loop.** Mitigation: the public
  research artifact + live-Sharpe record are your way past a missing PhD — invest
  in them early and visibly.

## Gate checklist (tick as you clear)

- [ ] **A** — research/quant accelerant offer (relocation-viable) in hand
- [ ] **B** — QR math + stats current (stochastic calc, linear algebra, time-series, ML)
- [ ] **C** — hard probability under a clock + can design/defend a signal-research process
- [ ] **D** — public research artifact (backtest / MM sim) foregrounding research taste
- [ ] **→ APPLY TO HRT QR** when B + C + D are green (don't wait on A)
