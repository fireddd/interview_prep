# Story 07 — Slot in flux: Morgan Stanley VA automation **OR** PhonePe template-management / dynamic-pricing-v2

> ## ⚠️ OWNER DECISION — read first
>
> This slot was drafted as a Morgan Stanley valuation-adjustment automation
> story. **The source facts are THIN for MS** — the résumé line exists
> ("automated valuation adjustments across desks, FID"), but there are no
> verified specifics: which adjustments, the before-state, the stack, the
> cycle-time saved. Everything is `[FILL]` and none of it can be invented — an
> ex-quant interviewer (DE Shaw / HFT) will probe it to the floor.
>
> **You have two PDF-supported alternatives from the PhonePe Partner service,
> both of which stand on real facts:**
>
> - **Task 12 — Template management / dynamic-pricing-v2** (drafted as a
>   SKELETON below). LPs: Ownership · Deliver Results · Insist on Highest
>   Standards. This is the stronger swap: it was the *heart* of dynamic pricing
>   v2, several other systems depended on it, and it has real design/handover
>   artifacts.
> - **Task 10 — Accounting integration at Partner service** (also PDF-supported;
>   note that the Flox schema conflict in `08_*` already draws on this same
>   Partner-service accounting work, so watch for overlap if you pick it).
>
> **Three options:**
> 1. **Keep MS** — only if you can fill every `[FILL]` in Part A below with facts
>    you can defend fluently. Real front-office quant credibility is valuable for
>    trading-firm fit rounds; a hollow version is worse than no story.
> 2. **Swap to template-management** (recommended) — promote Part B, delete Part A.
> 3. **Swap to accounting integration** — say the word and this gets drafted from
>    task 10 + the "Universal accounting-events API" reusable material.
>
> The rest of this file has both drafts so you can choose. Decide, then delete
> the loser.

---
---

# PART A — Morgan Stanley VA automation (KEEP-ONLY-IF-FILLABLE)

> **Hook (one line):** "As a quant strategist in Morgan Stanley's FID, I
> automated valuation adjustments across desks — `[FILL: which adjustments]` —
> in a controls process where a wrong number hits the books, and `[FILL:
> the honest, verifiable impact — cycle time / hours saved, with the estimation
> method]`."

**Company**: Morgan Stanley, Fixed Income Division · **Role**: Quantitative
Strategist. `[FILL: exact team + title — the résumé's "Macro VA" framing and the
"10+ adjustments / ~25 SWE-hrs" numbers were carried over from an earlier draft
and are NOT verified in source facts. Do not state them until confirmed.]`

> **Why this could still be worth keeping:** for HFT/quant fit rounds this is
> front-office finance credibility — desk risk, structured notes, FX, the
> language of valuation — which makes "why trading" a *return*, not a leap. But
> only if real. See `firm_specific/hft.md`.

### STAR (all specifics unverified → `[FILL]`)

- **Situation** — `[FILL: the honest before-state. Per-desk spreadsheets?
  manual monthly runs? strats hand-producing reports for Valuation Control?
  These numbers feed the books, so it's a controls process — correctness and
  auditability dominate.]`
- **Task** — `[FILL: what you actually owned. "Automated valuation adjustments
  across desks" is the only source-verified phrase; the count and desk list are
  unconfirmed.]`
- **Action** — `[FILL: per-adjustment implementation; the stack; the
  reconciliation/parallel-run protocol that let a controls team trust
  automation; any cross-desk generalization design call; one methodology
  disagreement with a desk vs Valuation Control.]`
- **Result** — `[FILL: the impact with its estimation method. "Saved N hours"
  without a method sounds invented even when true. Also: did the framework
  outlive your tenure?]`

### Metrics to verify (all currently open)

- [ ] `[FILL]` The concrete VA types you can discuss fluently.
- [ ] `[FILL]` The before-state specifics and the stack.
- [ ] `[FILL]` The reconciliation / parallel-run protocol.
- [ ] `[FILL]` One methodology-disagreement anecdote (desk vs VC).
- [ ] `[FILL]` The real impact number + how it was estimated.
- [ ] `[FILL]` Team size / whether you "led" people or drove it personally.

### Follow-up probes (3 levels — answers depend on the `[FILL]`s)

**Thread A — the domain:**
1. "Pick one adjustment and explain it to me."
2. "Why does it exist — what's mispriced without it?"
3. "How did you validate your implementation when the 'right answer' is itself a
   methodology choice?"
   *(Prepare ONE adjustment to full depth, not ten shallowly. This is where a
   quant-literate interviewer decides if the finance background is real.)*

**Thread B — automation judgment:**
1. "Automating a controls process concentrates risk — one bug misstates every
   desk at once. How did you think about that?"
2. "What checks run on the output, and who looks at them?"
3. "Did the automation ever produce a wrong number caught late? Blast radius?"

**Thread C — the people:**
1. "Valuation Control's job is skepticism. How did you earn their sign-off?"
2. "Tell me about a desk that disliked what your adjustment did to their P&L."
3. "As an Associate mediating desk vs control function — where was your leverage?"

### 2-minute compression (outline — fill before use)

1. Where I sat (20s) — FID, a controls process; wrong number = incident.
2. The work (25s) — `[FILL]` adjustments across desks; methodology → implement →
   reconcile → cut over.
3. The design call (30s) — `[FILL: the generalization / parallel-run rule]`.
4. Result (20s) — `[FILL: impact + estimation method]`.
5. Why it still matters (15s) — where I learned to build software where a wrong
   number is an incident, which is exactly the posture payments needed at PhonePe.

---
---

# PART B — PhonePe template-management / dynamic-pricing-v2 (RECOMMENDED SWAP · SKELETON)

**Amazon LPs:** Ownership · Deliver Results · Insist on Highest Standards.

> **Hook (one line):** "At PhonePe's Partner service I designed and built the
> template-management system that became the heart of dynamic pricing v2 — the
> piece that referral, dashboards, and the Salesforce integration all depended
> on — and I ran it to a bar where the models, contracts, and events were
> documented and version-snapshotted so other teams could build on them without
> coming back to me."

**Company**: PhonePe · **Team**: Partner service (Online Merchants POD lineage →
partner service) · **Role**: `[FILL: exact title/level at the time]`

> **Note:** this is a SKELETON built from source facts (task 12 + the "Extra
> reusable material"). The *shape* is real; the MS-style specifics — exact
> numbers, dates, headcount — are marked `[FILL]`. Do not invent them.

---

## Why this story matters

It's a clean **Ownership + Deliver Results + Insist on Highest Standards**
triple: you owned a foundational component (not a leaf feature), it was on the
critical path of a headline business capability (dynamic pricing v2), *and* you
held a high engineering bar around it — snapshot versioning, published contracts
and UML, event docs + alerts, and handover sessions — so the component could be
depended on safely. That combination (foundational + business-critical +
raised-the-bar) is exactly the senior-altitude signal a loop is listening for.

## STAR draft (first person)

### Situation

Partner service was moving to **dynamic pricing v2** — `[FILL: the one-line
business "why" — e.g., partners needed pricing that varied by construct/segment
rather than a static rate, and the old model couldn't express it]`. Pricing
wasn't a standalone screen: **referral, the partner dashboards, and the
Salesforce integration all needed to read and act on the same pricing
definitions**. Without a shared, well-modelled way to define and version those
definitions, every one of those consumers would have hard-coded its own
interpretation and drifted.

### Task

I designed and implemented **template management at Partner** — the system that
defines, versions, and serves pricing templates. It became the **heart of
dynamic pricing v2**: the component the rest of the capability was built on.
`[FILL: scope numbers if you have them — # of template types, # of consuming
systems, partners live.]`

### Action (what I decided vs what I executed)

- **Owned the modelling, with stakeholders in the loop.** I ran the **LLD and
  HLD** with the involved stakeholders `[FILL: who — dashboard team, referral
  owners, Salesforce integration owners, product]` so the model reflected every
  consumer's needs, not just Partner's. This is the Ownership beat: I treated the
  templates as a *platform* other teams would build on, not a private data structure.
- **Snapshot-versioned the models as a reference.** I **released a snapshot
  version of the models** so consumers could build against a stable, referenceable
  definition instead of chasing a moving schema. `[FILL: the mechanism — how a
  snapshot was cut, how consumers pinned to it, how a new version rolled out
  without breaking existing readers.]`
- **Published contracts + UML.** I **published the contracts and UML** for the
  template system so referral, dashboards, and Salesforce could integrate off a
  documented interface rather than reading my code. (Insist on Highest Standards:
  the interface, not the implementation, is the product.)
- **Wrote event docs + alerts.** Template changes emit events; I **wrote the
  event documentation and set up alerts** so consumers and on-call could see and
  trust what the system was doing. `[FILL: which events, what the alerts fire on.]`
- **Ran handover sessions.** I **ran handover / KT sessions** so the dependent
  teams could own their integrations — and so template management wasn't a
  single-person dependency. (This also directly answers your growth-edge feedback:
  broadcasting the work and spreading knowledge.)

### Result

- Template management shipped as the **foundation of dynamic pricing v2**; the
  **referral flow, partner dashboards, and Salesforce integration all built on
  top of it**. `[FILL: the business outcome dynamic pricing v2 unlocked — new
  pricing constructs live, partners onboarded, revenue/TPV if attributable.]`
- The component was **depended on safely**: snapshot-versioned models, published
  contracts + UML, documented events with alerts, and handed-over integrations —
  so consumers moved independently without funnelling back through me.
- `[FILL: longevity — is it still the pricing backbone? did later capabilities
  build on the same templates?]`

## Metrics to verify

- [ ] `[FILL]` Exact title/level and dates.
- [ ] `[FILL]` Scope: # template types, # consuming systems, partners live.
- [ ] `[FILL]` The business outcome dynamic pricing v2 delivered.
- [ ] `[FILL]` Snapshot-versioning mechanism specifics (how consumers pinned/rolled).
- [ ] `[FILL]` Which events + what the alerts fire on.
- [ ] `[FILL]` Any incident avoided / caught because contracts+alerts existed.

## Follow-up probes (3 levels deep, with answers)

**Thread A — the design (Insist on Highest Standards / Dive Deep):**
1. *"Why was template management the 'heart' of dynamic pricing v2 rather than
   just one service among several?"*
   → "Because pricing definitions were the shared truth every other piece read —
   referral, dashboards, Salesforce. If that truth wasn't modelled and versioned
   in one place, each consumer would fork its own interpretation and they'd drift.
   Owning the templates meant owning the contract the whole capability agreed on."
2. *"Why snapshot the models — what breaks without it?"*
   → "Consumers were integrating in parallel while the model was still evolving.
   A snapshot gave them a stable, referenceable version to build against so they
   weren't chasing a moving schema, and it let me evolve the model forward without
   breaking existing readers. `[FILL: the concrete pin/rollout mechanism.]`"
3. *"How did a downstream team know a template change wouldn't silently break
   them?"*
   → "Published contracts + UML defined the interface, template changes emitted
   documented events, and I set alerts on those events — so a consumer integrated
   off a documented surface and could see changes, rather than reading my
   implementation and hoping. `[FILL: event + alert specifics.]`"

**Thread B — Ownership & stakeholders:**
1. *"You said you pulled stakeholders into the LLD/HLD — why not just design it
   and publish?"*
   → "Because three teams were going to build on this. If I modelled it only for
   Partner's needs, referral or Salesforce would hit a wall later and I'd be
   redesigning under a deadline. Getting them into the design meant the model was
   right for its actual consumers the first time."
2. *"Where did a consumer's need conflict with the cleanest model, and what did
   you do?"* → `[FILL: a concrete modelling trade-off you made — real instance.]`
3. *"How did you make sure this didn't become a you-shaped bottleneck?"*
   → "That's exactly what the contracts, UML, event docs, and handover sessions
   were for — I ran KT so each team could own its integration. It's also the
   direct fix to feedback I'd gotten about making my work more visible: document
   and hand it over, don't hoard it."

**Thread C — Deliver Results / the bar under pressure:**
1. *"Dynamic pricing v2 presumably had a business deadline. Did the
   documentation/versioning discipline cost you time you didn't have?"*
   → `[FILL: honest answer — did you scope it, sequence it, or hold the bar? A
   defensible line: the versioning + contracts were what let consumers work in
   parallel, so the up-front modelling bought back more time than it cost.]`
2. *"What did you cut, and what did you refuse to cut?"* → `[FILL.]`
3. *"If you rebuilt it, what would you change?"* → `[FILL: a genuine retro —
   e.g., involve a consumer even earlier, or a versioning edge you'd design
   differently.]`

## Question categories this story answers

- Ownership of a foundational / platform component
- Delivering a business-critical capability with dependencies
- Insist on Highest Standards (versioning, contracts, docs, alerts)
- Stakeholder management across dependent teams
- Making your work visible / not being a single-person dependency
- (Feeder) a modelling trade-off → design-judgment or conflict material

## Amazon-LP mapping

- **Ownership:** owned template management as a platform other teams built on —
  ran the HLD/LLD with consumers, versioned it, documented it, handed it over so
  it could be depended on without you in the loop.
- **Deliver Results:** shipped the heart of dynamic pricing v2 on the critical
  path, with referral, dashboards, and Salesforce all delivering on top of it.
- **Insist on Highest Standards:** snapshot-versioned models, published contracts
  + UML, documented events with alerts, and handover sessions — a bar that made a
  foundational component safe to build on.

## 2-minute compression (outline)

1. Where I sat (20s) — Partner service moving to dynamic pricing v2; pricing
   definitions were shared truth for referral, dashboards, Salesforce.
2. What I owned (25s) — designed + built template management, the heart of v2.
3. The Ownership call (30s) — treated it as a platform: HLD/LLD with the
   consuming teams, snapshot-versioned models, published contracts + UML.
4. The bar (20s) — event docs + alerts + handover sessions so teams built on it
   safely and independently — no single-person bottleneck.
5. Result (15s) — `[FILL: the v2 business outcome]`; and it directly fixed my own
   growth edge — making the work visible and shared.
