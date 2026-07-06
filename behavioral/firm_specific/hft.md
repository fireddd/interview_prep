# Firm Notes — HFT / Prop Trading Fit Rounds (Optiver, IMC, HRT, Jump)

_The stretch loops. Technical bars differ per firm (see SWE_HFT_PLAN.md), but
the FIT rounds share one shape — and a wrong-footed fit answer ends the
process regardless of technical scores. `[VERIFY: per-firm process details at
application time; these firms change formats and some (Optiver notably) run
personality/behavioral screens very early.]`_

## How trading-firm fit rounds differ from big tech

Different genome. Big-tech behavioral rounds score stories against leveling
rubrics; trading-firm fit rounds are **calibration tests of the person**:

- **Directness is the register.** Hedged, PR-polished answers that would be
  "professional" at Uber read as evasive here. Short declarative sentences,
  real numbers, "I was wrong" without garnish.
- **Updating speed > narrative arc.** Their favorite failure probe isn't "what
  did you learn" — it's *how fast did you flip when the evidence landed*. A
  trader who defends a losing position is a fired trader; they screen
  engineers on the same reflex.
- **Money is a legitimate motivation** — but an insufficient one (see below).
- **"Why trading" is THE round.** Everything else is texture.

## "Why trading" — your answer is a return, not a leap

Most SWE candidates have to manufacture this answer. You don't — the lineage
is real and documented, which is rare and worth stating plainly:

1. **WorldQuant (2017–19)**: research consultant through college; alphas
   selected and **traded live in market**. Alphathon gold — 2nd in India,
   23rd internationally.
2. **AlphaGrep (2019)**: quant trading analyst; built Indian-equities
   strategies with **Sharpe 4+ pre-cost** `[VERIFY: be ready for "pre-cost at
   what turnover?" — a Sharpe-4-pre-cost claim invites exactly one follow-up
   and it's that one; know honestly whether costs killed it and say so
   unprompted if asked]`.
3. **UNSW research**: dark-pool and hedge-fund activity on the ASX —
   market-microstructure exposure on the academic side.
4. **Citadel Terminal-One**: runner-up, representing MIT in the
   Harvard-vs-MIT finals.
5. **Morgan Stanley FID (2021–22)**: macro valuation adjustment strat —
   sell-side, desk-adjacent, valuation methodology across structured notes/FX.
6. **The gap year's centerpiece is a C++ matching engine** — you spent your
   own unpaid time building exchange infrastructure for the pleasure of it.
   That is the single most credible why-trading evidence money can't buy.

**The answer structure (60–90s):** "I started in this industry and never
really left the discipline" → the lineage in two sentences → what pulled me
through payments/AI (building production systems where wrong answers cost
money — the same nervous system as trading) → the return: matching engine +
systems depth, aimed deliberately at this class of firm → why THIS firm
`[FILL: per-firm sentence — Optiver: options market-making, education culture;
IMC: `[FILL: research their current tech narrative]`; HRT: research-driven,
algo depth; Jump: `[FILL]`]`.

**The hard probe to pre-answer:** "You left the industry for PhonePe — why,
and why won't you leave again?" Honest structure: `[FILL: the true MS→PhonePe
reason from why_leave_why_us.md]` + "the year I just spent is the disproof —
nobody builds a matching engine on sabbatical to stay out of trading."

## High-pressure fit

They will probe pressure tolerance directly ("markets don't pause; how do you
operate when it's on fire?"). Evidence, not adjectives:

- **02 DR drill, HFT-cut**: live failover of money-moving services, go/no-go
  gates, pre-agreed abort criteria — delivered in half the big-tech length,
  mechanism-first. The abort-criteria detail lands especially well: traders
  respect pre-committed exits.
- **07 MS**: controls-grade correctness under desk pressure; numbers that hit
  books.
- **Production payments generally**: kill switches, reconciliation — you have
  operated systems where an incident is measured in money per minute.
- Deliver all of it in the direct register: what broke, what you decided, in
  what time, what it cost.

## Compensation-motivation honesty

They ask ("how much do you want to make?", "is this about the money?") and
they are screening for BOTH failure modes:

- **Pretending money doesn't matter** → dishonest or naive; nobody joins an
  HFT firm indifferent to comp.
- **Only money** → leaves in two years for a bigger number; bad hire.

The honest structure: "The compensation matters and I won't pretend otherwise
— it's part of why this industry gets the best problems and the best people.
But I had well-paid options through the gap year `[VERIFY: only if true]` and
spent it building a matching engine instead — the problems are the reason;
the comp is why the problems get to be my full-time obsession." Then stop
talking. Over-explaining this answer un-answers it.

## Story mapping (compressed register)

| Their probe | Story (HFT cut) |
|---|---|
| Why trading | The lineage + matching engine (above) |
| Pressure / incidents | 02 DR drill, mechanism-first |
| Being wrong / updating fast | 09 `[FILL]` — re-cut: detection speed and flip speed, minimal remorse arc |
| How you argue | 08 `[FILL]` — evidence mechanism, drop the stakeholder choreography |
| Correctness discipline | 07 MS + 03 double-run analysis |
| Raw capability / learning rate | 11 gap year — curriculum + C++ from scratch in a year |
| Team fit (esp. Optiver/IMC — collaborative floors) | 10 mentorship, 02 coordination — they DO screen out lone wolves |

## Firm-specific one-liners to research at application time

- [ ] `[FILL: Optiver — behavioral/personality screen format; their stated
      values; why-Optiver sentence]`
- [ ] `[FILL: IMC — same]`
- [ ] `[FILL: HRT — same; note HRT's fit round leans intellectual-curiosity]`
- [ ] `[FILL: Jump — same]`
- [ ] `[VERIFY: whether each firm's SWE loop includes a dedicated fit round
      or folds it into final-round partner conversations]`
