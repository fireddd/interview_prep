# Firm Notes — Databricks (Senior/Staff SWE Loop)

_Loop-shape notes representative as of drafting; `[VERIFY: re-check loop format
~1 month before your process — formats drift.]`_

## Loop shape

Typical: coding round(s) with a high bar, system design (senior: large-scale
data/infra flavored; staff: open-ended architecture), a **hiring-manager round
that is substantially behavioral**, and often a cross-functional/"culture"
conversation. Databricks interviews reward **depth-on-your-own-work** — their
behavioral style is less scripted-question, more "take me into the weeds of
something you built, and I'll push until it bends." Prepare your deepest,
best-verified stories: expect 10+ minutes on a single one, with the interviewer
drilling until the details give out. Pick your opener for depth, not shine.

## Their axes (and how to answer each)

For each axis, bring one story of the described shape; the aligned Amazon
Leadership Principle (see `../amazon_leadership_principles.md`) tells you what
"good" looks like, since most tech behavioral rubrics are Amazon-derived.

| Databricks axis | What they probe | Kind of story that answers it | Closest LP |
|-----------------|-----------------|-------------------------------|------------|
| **Customer obsession** | Built for real users, measured by their success | A decision driven by real user success/feedback, not by the tech you liked | Customer Obsession |
| **Ownership / "company first"** | Outcomes over lanes; no "not my job" | You fixed something outside your lane, or drove an org-wide problem to done | Ownership |
| **Craftsmanship / raise the bar** | Quality mechanisms, not quality intentions | You built a mechanism (contract, review gate, CI check) that made quality durable — not just "I care about quality" | Insist on Highest Standards |
| **Truth-seeking / first principles** | Evidence over opinion in disputes | You resolved a dispute with a pre-committed metric or data rather than seniority/opinion | Dive Deep; Are Right, A Lot |
| **Open-source DNA** | Genuine OSS behavior, not resume OSS | A real contribution to an open-source project — ideally one their customers use; be ready for an interviewer to open the PR | Ownership; Earn Trust |
| Ambiguity / 0→1 | Frontier work without a playbook | You built something new with no established playbook, under ambiguity | Think Big; Invent and Simplify |
| Failure / conflict (always) | Same as everywhere | A genuine failure you owned + a real disagreement where you argued then committed | Earn Trust; Have Backbone |

## How to position for Databricks

- **Open source is their founding culture** (Spark, Delta, MLflow, Unity Catalog
  ecosystem). A genuine OSS contribution — especially to a tool their own
  customers use — is the single most valuable kind of story here. Lead with it
  when given any opening, and make sure it's true and verifiable: an interviewer
  may literally open the PR.
- **They are the data+AI platform company.** Stories about data platforms, ML
  observability/tracing, agent platforms, or governance/access-control (Unity
  Catalog territory) are direct currency — use their vocabulary.
- If you have SDK / developer-platform / API-surface craftsmanship work, it maps
  to their product surface (they ship SDKs and care about API craft).
- **The turn sentence**: near application time, write 1–2 true sentences on a
  specific Databricks technology you can discuss for five minutes (their GenAI/
  agent platform, MLflow tracing, Unity Catalog governance). Pick ONE you can go
  deep on, not three you can only name.

## Round-by-round allocation

- **Hiring-manager round**: your culture-fit anchor (OSS/craftsmanship story) +
  failure + conflict.
- **System design**: registry/platform-design and migration-mechanics stories as
  credibility anchors.
- **Cross-functional/culture round**: customer-defined-quality + raising-others'-
  bar + any gap/transition framing.
- Float reliability/correctness stories where they fit best.

## Databricks-specific prep notes

- Their probing style goes **deep before wide** — expect 10+ minutes on ONE
  story. Open with your deepest-verified story, not your shiniest.
- Expect **"why Databricks over [big cloud]?"** — the honest structural answer:
  platform company where the product IS the engineering, plus the OSS posture.
  Make it specific with your researched turn sentence.
- They calibrate **craftsmanship** with "what does code quality mean on your
  team, and what did YOU do about it" — answer with mechanisms (contracts,
  review gates, CI/CD-as-product), never adjectives.
- Comp conversations may come with growth-equity framing `[VERIFY: their comp
  structure at process time]` — not a behavioral topic, but don't let the "why
  us" answer accidentally sound like it's about that.
