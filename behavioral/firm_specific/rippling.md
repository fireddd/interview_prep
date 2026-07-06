# Firm Notes — Rippling (Senior SWE Loop)

_Loop-shape notes representative as of drafting; `[VERIFY: re-check loop format
~1 month before your process — formats drift.]`_

## Loop shape

Recruiter → **technical phone screen** (LeetCode-style; **AI tools / your own
IDE are allowed**, graded on a different rubric) → hiring-manager screen →
onsite of 3–5 rounds (long, demanding, explicitly used for **leveling**). The
onsite pillars: a **90-min practical "build it then defend it" round** — build a
running HTTP server + REST APIs, or a rules engine, judged on **clean,
modular, extensible, testable code over DS/algo cleverness** (their *signature*
round); an **algorithmic round** (LeetCode med–hard with interconnected
follow-ups, e.g. currency-arbitrage / negative-cycle); a **system-design/LLD
round that is domain-anchored** (payroll ledgers, billing, employee-as-source-
of-truth identity, device/IT provisioning, integrations, rules engines) and
**multi-tenant** (sharding, SQL-vs-NoSQL modeling, idempotency/no-double-pay,
thread-safe cache, consistency-over-latency, GDPR/SOC2/HIPAA residency); and a
behavioral/HM round. `[VERIFY: exact onsite count + whether the build round is
HTTP-server or rules-engine flavored for your req.]`

## Their axes (and how to answer each)

For each axis, bring one story of the described shape; the aligned Amazon
Leadership Principle (see `../amazon_leadership_principles.md`) tells you what
"good" looks like, since most tech behavioral rubrics are Amazon-derived.

| Rippling axis | What they probe | Kind of story that answers it | Closest LP |
|---------------|-----------------|-------------------------------|------------|
| **Ownership** | End-to-end responsibility, incl. correctness | You owned a payments/SDK surface through design, on-call, and adoption | Ownership |
| **Velocity / bias for action** | Shipped fast without breaking trust | You made a fast, reversible call under pressure and moved | Bias for Action |
| **Product / customer focus** | Built for the business outcome | A decision driven by a customer/compliance requirement, not the tech | Customer Obsession |
| **Correctness under money/identity** | No double-pay, no data leak | You designed idempotency / multi-tenant isolation where a bug = money or PII loss | Ownership; Deliver Results |
| **Craftsmanship** | Clean, extensible code as a habit | A mechanism (contract, module boundary, tests) that made quality durable | Insist on Highest Standards |
| Failure / conflict (always) | Same as everywhere | A real failure you owned + a disagreement you argued then committed | Earn Trust; Have Backbone |

## How to position for Rippling

- **Your payments + idempotency + multi-tenant/RBAC + compliance exposure is a
  direct fit.** Lead with the **payments-SDK** story (idempotency, no-double-pay
  correctness), the **DR drill** (reliability under failure), and **Langfuse
  RBAC** (multi-tenant access control) — this is exactly Rippling's domain.
- In the domain-anchored design round, reach for **idempotency, tenant sharding,
  consistency-over-latency, and compliance/residency** unprompted — payroll and
  identity are unforgiving about money and PII, so show you think that way.
- Your repo's **multi-tenant SaaS design case**, **auth/RBAC track**, and
  **payment-idempotency LLD** map straight onto this loop — drill them.
- **The turn sentence**: write 1–2 true sentences on one correctness mechanism
  you can defend for five minutes (idempotency keys, exactly-once payout,
  per-tenant isolation) — pick ONE, go deep.

## Round-by-round allocation

- **Behavioral / HM**: **payments-SDK ownership** + a velocity/bias-for-action
  story + failure + conflict.
- **Build-it-then-defend-it round**: optimize for **clean, modular, testable**
  code and be ready to *defend* every boundary — extensibility and tests beat
  cleverness; write tests even unprompted.
- **Algorithmic round**: expect interconnected follow-ups (arbitrage /
  negative-cycle) — verbalize the graph model before coding.
- **Domain LLD/system design**: **DR drill** + **Langfuse RBAC** as anchors;
  drive to idempotency + multi-tenant + compliance.

## Rippling-specific prep notes

- The **build round is the signature filter**: they want production-shaped code
  (clean OOP, modular, extensible, testable), *not* algorithm golf. Practice
  standing up a small HTTP server + REST endpoints and a rules engine cold.
- **AI tools are allowed** in some rounds — but interviewers may **nitpick LLM
  output**, so own every line: don't paste code you can't defend, and read
  generated code before submitting.
- Expect **"why Rippling?"** — the honest answer: compound HR/IT/payroll/identity
  on one employee-source-of-truth graph is a genuinely hard multi-tenant systems
  problem. Make it specific with your researched turn sentence.
- The onsite is **long and used for leveling** — pace yourself; consistency
  across all rounds matters more than one brilliant round.
