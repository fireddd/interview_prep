# Story 07 — Valuation-Adjustment Automation at Morgan Stanley (Impact via Automation)

> **Hook (one line):** "As a quant strategist in Morgan Stanley's FID Macro
> Valuation Adjustment team, I led the implementation of 10+ valuation
> adjustments across desks — structured notes, FX — and automated the reporting
> so thoroughly it saved about 25 SWE-hours a month for the Valuation Control
> and Strats teams."

**Company**: Morgan Stanley, Fixed Income Division · **Role**: Quantitative
Strategist (Associate), Macro Valuation Adjustment team

---

## Why this story matters

Two jobs in one story. For **SWE loops** (Uber/Databricks): impact-via-
automation — you found repeated manual toil in a controls process, automated
it, and can quantify the savings; plus it proves you can operate in a
correctness-über-alles domain (numbers that hit the books). For **HFT/quant
fit rounds**: this is your front-office finance credibility — you worked with
desk risk, structured notes, FX, and the language of valuation, which makes
"why trading" a return, not a leap (see `firm_specific/hft.md`).

---

## STAR draft (first person — full version)

### Situation

I sat in FID's Macro Valuation Adjustment team — the group that computes and
reports the adjustments applied on top of front-office marks [FILL: which VA
types concretely — funding/credit/liquidity-style adjustments? bid-offer?
model-reserve-style? Use the real categories you can discuss; do not name-drop
XVA Greeks you can't defend]. These numbers feed valuation control and,
ultimately, the books — so the process is a *controls* process: auditability
and correctness dominate. The state I found: [FILL: the honest before-state —
per-desk spreadsheets? manual monthly runs? strats hand-producing reports for
Valuation Control?].

### Task

I led the implementation of **10+ valuation adjustments across desks** —
including structured notes and FX — and owned automating the VA reporting
pipeline so that accurate reporting happened without a human re-deriving it
every cycle.

### Action (what I decided vs what I executed)

- **Per-adjustment implementation.** Each VA meant: understand the methodology
  with the desk strats and Valuation Control, implement it in [FILL: the stack
  — MS's internal risk systems? Python layer?], and reconcile my output against
  the existing manual numbers before cutover. The reconciliation discipline —
  *never replace a manual number until the automated one has matched it across
  [FILL: N] cycles* — was the trust mechanism that let a controls team accept
  automation at all.
- **Cross-desk generalization (my main design call).** Ten adjustments across
  different desks could have been ten scripts. I built [FILL/VERIFY: the actual
  shape — a common framework/pipeline where each VA plugged in its methodology?
  reconstruct honestly] so that the marginal adjustment got cheaper — which is
  why the count reached 10+ instead of 3.
- **Stakeholder mechanics.** Every adjustment had three parties who don't
  naturally agree: the desk (wants the adjustment minimal and fast), Valuation
  Control (wants it conservative and auditable), and us (own the
  implementation). [FILL: one concrete instance of mediating a methodology
  disagreement — this doubles as conflict-story material.]

### Result

- 10+ VAs implemented and live across desks including structured notes and FX.
- **~25 SWE-hours/month saved** for the Valuation Control and Strats teams
  [VERIFY: how this was estimated — headcount-time survey? before/after cycle
  timing? Know the method; "saved 25 hours" without a method sounds invented
  even when true].
- Reduced cognitive load on a controls process: reporting went from
  hand-produced to automated-with-checks [FILL: what the checks were].
- [VERIFY: longevity — did the framework remain the team's standard after I
  left for PhonePe?]

---

## Metrics to verify

- [ ] `[FILL]` The concrete VA types I can discuss fluently (interviewer may
      be an ex-quant — especially at DE Shaw/HFT).
- [ ] `[VERIFY]` The 25 hrs/month estimation method.
- [ ] `[FILL]` The before-state specifics and the stack.
- [ ] `[FILL]` The reconciliation/parallel-run protocol details.
- [ ] `[FILL]` One methodology-disagreement anecdote with desk/VC.
- [ ] `[VERIFY]` "Led implementation of 10+" — led how many people, or led as
      in drove them end-to-end personally? Exact phrasing matters.

## Follow-up probes (3 levels deep)

**Thread A — the domain:**
1. "Pick one of the valuation adjustments and explain it to me."
2. "Why does that adjustment exist — what would be mispriced without it?"
3. "How did you validate your implementation was right when the 'right answer'
   is itself a methodology choice?"
   *(This thread is where quant-literate interviewers decide if the finance
   background is real. Prepare ONE adjustment to full depth rather than ten
   shallowly.)*

**Thread B — the automation judgment:**
1. "Automating a controls process concentrates risk — a bug now misstates
   every desk at once. How did you think about that?"
2. "What checks run on the automated output, and who looks at them?"
3. "Did the automation ever produce a wrong number that got caught late? What
   was the blast radius?"
   *(If the answer is 'never that I know of', follow with the controls that
   made that true — parallel runs, tolerance checks, sign-offs.)*

**Thread C — the people:**
1. "Valuation Control's job is skepticism. How did you earn their sign-off?"
2. "Tell me about a desk that disliked what your adjustment did to their P&L."
3. "You were an Associate mediating between a desk and a control function.
   Where did your leverage come from?"

## Question categories this story answers

- Impact through automation / eliminating toil
- Working in a high-correctness/regulated domain
- Cross-stakeholder work (desk vs control function)
- Quant/finance credibility for trading-firm fit rounds
- "Tell me about work from earlier in your career that shaped you"
- (Feeder) methodology-disagreement anecdote → conflict story candidate

## 2-minute spoken compression (outline)

1. **Where I sat (20s)**: FID Macro VA team — adjustments on top of desk marks;
   a controls process where correctness and auditability dominate.
2. **The work (25s)**: led 10+ VAs across desks (structured notes, FX):
   methodology with desk + Valuation Control, implement, reconcile, cut over.
3. **The design call (30s)**: framework over ten scripts — marginal adjustment
   got cheaper; the parallel-run reconciliation rule that earned a control
   team's trust in automation.
4. **Result (20s)**: 10+ live, ~25 SWE-hours/month saved [with the estimation
   method ready].
5. **Why it still matters (15s)**: it's where I learned to build software where
   a wrong number is an incident — which is exactly the posture payments needed
   at PhonePe.
6. *(Reserve: the one deep adjustment, the controls-on-the-automation answer,
   the desk-disagreement anecdote.)*
