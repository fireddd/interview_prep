# Story 07 — Template management at PhonePe Partner service (the heart of dynamic pricing v2)

**Amazon LPs:** Ownership · Deliver Results · Insist on Highest Standards.

> **Hook (one line):** "At PhonePe's Partner service I designed and built the
> template-management system that became the heart of dynamic pricing v2 — the
> piece that referral, the partner dashboards, and the Salesforce integration all
> depended on. I owned it as a platform other teams would build on: I ran the HLD
> and LLD with every stakeholder, released a snapshot version of the models as a
> reference others could build against, published the contracts and UML, wrote the
> event docs and set up alerts after deployment, and ran handover sessions — so a
> foundational component could be depended on safely without funnelling back
> through me."

**Company**: PhonePe · **Team**: Partner service (Online Merchants POD lineage →
partner service) · **Role**: `[FILL: exact title/level at the time]`

> **Slot note:** this story replaced a thin Morgan Stanley valuation-adjustment
> slot (the owner chose the swap). Morgan Stanley FID still lives in my
> tell-me-about-yourself lineage as pre-PhonePe front-office experience — it just
> isn't carried as a deep-probe behavioral story, because this PhonePe work stands
> on far more verifiable detail.

---

## Why this story matters

It's a clean **Ownership + Deliver Results + Insist on Highest Standards** triple:
I owned a *foundational* component (not a leaf feature), it sat on the critical
path of a headline business capability (dynamic pricing v2), *and* I held a high
engineering bar around it — snapshot-versioned models, published contracts and
UML, event docs with alerts, and handover sessions — so the component could be
built on safely. Foundational + business-critical + raised-the-bar is exactly the
senior-altitude signal a loop is listening for.

## STAR (first person)

### Situation

Partner service was moving to **dynamic pricing v2**. The business "why": PhonePe's
partners onboard merchants, and each partner wants to put its merchants on a
**custom MDR — merchant discount rate — structure**. PhonePe allows effectively any
rate a partner negotiates, as long as PhonePe still makes money on the transaction.
Historically that custom-rate onboarding was a **manual process**, and as the
business scaled they wanted to automate as much of it as possible so partners could
onboard merchants on bespoke pricing self-serve, at scale — that's what dynamic
pricing v2 was for, and template management is the piece that expresses those
pricing definitions. Pricing wasn't a standalone screen. **Referral, the partner dashboards, and the Salesforce
integration all needed to read and act on the same pricing definitions.** Without a
shared, well-modelled way to define and version those definitions, every one of
those consumers would have hard-coded its own interpretation and drifted apart.

### Task

I designed and implemented **template management at Partner** — the system that
defines, versions, and serves pricing templates. It became the **heart of dynamic
pricing v2**: the component the rest of the capability was built on. `[FILL: scope
numbers — how many desks/products/template types used the templates, # of consuming
systems, partners live.]`

### Action — what I decided vs what I executed

- **Owned the modelling, with every stakeholder in the loop.** I ran the **HLD and
  LLD with all the involved stakeholders** — `[FILL: who — dashboard team, referral
  owners, Salesforce integration owners, product]` — so the model reflected every
  consumer's needs, not just Partner's. This is the Ownership beat: I treated the
  templates as a *platform* other teams would build on, not a private data
  structure of my own.
- **Released a snapshot version of the models as a reference.** I **cut a snapshot
  version of the models** so consumers could build against a stable, referenceable
  definition instead of chasing a moving schema. `[FILL: the mechanism — how a
  snapshot was cut, how consumers pinned to it, how a new version rolled out
  without breaking existing readers.]`
- **Published the contracts + UML.** I **published the contracts and the UML of the
  component interactions** so referral, dashboards, and Salesforce could integrate
  off a documented interface rather than reading my code. (Insist on Highest
  Standards: the interface, not the implementation, is the product.)
- **Wrote event docs + set up alerts after deployment.** Template changes emit
  events; post-deployment I **wrote the event documentation and set up alerts** so
  consumers and on-call could see and trust what the system was doing. `[FILL:
  which events, what the alerts fire on.]`
- **Ran handover sessions.** I **ran handover / KT sessions** so the dependent teams
  could own their integrations — and so template management wasn't a single-person
  dependency. (This also directly answers my growth-edge feedback: broadcast the
  work and spread the knowledge, don't hoard it.)

### Result

- Template management shipped as the **foundation of dynamic pricing v2**; the
  **referral flow, the partner dashboards, and the Salesforce integration all built
  on top of it.** The business outcome: it **replaced the manual custom-rate
  onboarding process** with **self-serve, automated onboarding of merchants onto
  bespoke MDR structures at scale** — partners could put their merchants on custom
  pricing (any rate where PhonePe still profits) without a human running each setup,
  which is exactly what the business needed as partner volume grew. Concretely, it
  put **~15 partners** onto custom-MDR templates, and those partners **referred 100+
  merchants** onboarded on bespoke pricing through the automated flow.
- The component was **depended on safely**: snapshot-versioned models, published
  contracts + UML, documented events with alerts, and handed-over integrations — so
  consumers moved independently without funnelling back through me.
- `[FILL: longevity — is it still the pricing backbone? did later capabilities build
  on the same templates?]`

## Metrics to verify

- [ ] `[FILL]` Exact title/level and dates.
- [x] Scope — RESOLVED: ~**15 partners** onboarded on custom-MDR templates, **referring
      100+ merchants**. (# of template types / consuming systems still `[FILL]`.)
- [x] Business outcome — RESOLVED: template management replaced a **manual**
      custom-rate onboarding process with **self-serve, automated onboarding of
      merchants onto custom MDR structures at scale** (PhonePe allows any rate where
      it still profits). Scope numbers still `[FILL]`.
- [ ] `[FILL]` Snapshot-versioning mechanism specifics (how consumers pinned/rolled).
- [ ] `[FILL]` Which events + what the alerts fire on.
- [ ] `[FILL]` Any incident avoided / caught because the contracts + alerts existed.

## Follow-up probes (3 levels deep, with answers)

**Thread A — the design (Insist on Highest Standards / Dive Deep):**
1. *"Why was template management the 'heart' of dynamic pricing v2 rather than just
   one service among several?"*
   → "Because pricing definitions were the shared truth every other piece read —
   referral, dashboards, Salesforce. If that truth wasn't modelled and versioned in
   one place, each consumer would fork its own interpretation and they'd drift.
   Owning the templates meant owning the contract the whole capability agreed on.
   And the business point of the whole capability was to let partners onboard their
   merchants onto custom MDR structures self-serve — replacing a manual process that
   didn't scale — so the templates were the thing that made that automation
   possible; without them there's nothing for the automation to act on."
2. *"Why snapshot the models — what breaks without it?"*
   → "Consumers were integrating in parallel while the model was still evolving. A
   snapshot gave them a stable, referenceable version to build against so they
   weren't chasing a moving schema, and it let me evolve the model forward without
   breaking existing readers. `[FILL: the concrete pin/rollout mechanism.]`"
3. *"How did a downstream team know a template change wouldn't silently break
   them?"*
   → "Published contracts + UML defined the interface, template changes emitted
   documented events, and I set alerts on those events — so a consumer integrated
   off a documented surface and could see changes, rather than reading my
   implementation and hoping. `[FILL: event + alert specifics.]`"

**Thread B — Ownership & stakeholders:**
1. *"You said you pulled every stakeholder into the HLD/LLD — why not just design it
   and publish?"*
   → "Because three teams were going to build on this. If I modelled it only for
   Partner's needs, referral or Salesforce would hit a wall later and I'd be
   redesigning under a deadline. Getting them into the design meant the model was
   right for its actual consumers the first time."
2. *"Where did a consumer's need conflict with the cleanest model, and what did you
   do?"* → `[FILL: a concrete modelling trade-off you made — a real instance.]`
3. *"How did you make sure this didn't become a you-shaped bottleneck?"*
   → "That's exactly what the contracts, UML, event docs, and handover sessions were
   for — I ran KT so each team could own its integration. It's also the direct fix
   to feedback I'd gotten about making my work more visible: document and hand it
   over, don't hoard it."

**Thread C — Deliver Results / the bar under pressure:**
1. *"Dynamic pricing v2 presumably had a business deadline. Did the
   documentation/versioning discipline cost you time you didn't have?"*
   → `[FILL: honest answer — did you scope it, sequence it, or hold the bar? A
   defensible line: the versioning + contracts were what let consumers work in
   parallel, so the up-front modelling bought back more time than it cost.]`
2. *"What did you cut, and what did you refuse to cut?"* → `[FILL.]`
3. *"If you rebuilt it, what would you change?"* → `[FILL: a genuine retro — e.g.,
   involve a consumer even earlier, or a versioning edge you'd design
   differently.]`

## Question categories this story answers

- Ownership of a foundational / platform component
- Delivering a business-critical capability with dependencies
- Insist on Highest Standards (versioning, contracts, docs, alerts)
- Stakeholder management across dependent teams
- Making your work visible / not being a single-person dependency
- (Feeder) a modelling trade-off → design-judgment or conflict material

## Amazon-LP mapping

- **Ownership:** owned template management as a platform other teams built on — ran
  the HLD/LLD with consumers, snapshot-versioned it, documented it, handed it over
  so it could be depended on without me in the loop.
- **Deliver Results:** shipped the heart of dynamic pricing v2 on the critical
  path, with referral, dashboards, and Salesforce all delivering on top of it.
- **Insist on Highest Standards:** snapshot-versioned models, published contracts +
  UML, documented events with alerts, and handover sessions — a bar that made a
  foundational component safe to build on.

## 2-minute compression (outline)

1. Where I sat (20s) — Partner service moving to dynamic pricing v2; pricing
   definitions were shared truth for referral, dashboards, Salesforce.
2. What I owned (25s) — designed + built template management, the heart of v2.
3. The Ownership call (30s) — treated it as a platform: HLD/LLD with all the
   consuming teams, released a snapshot version of the models, published contracts +
   UML.
4. The bar (20s) — event docs + alerts + handover sessions so teams built on it
   safely and independently — no single-person bottleneck.
5. Result (15s) — it replaced a manual custom-rate onboarding process with
   self-serve, automated onboarding of merchants onto bespoke MDR structures at
   scale; and it directly fixed my own growth edge — making the work visible and
   shared.
