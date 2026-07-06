# Firm Notes — Databricks (Senior/Staff SWE Loop)

_Loop-shape notes representative as of drafting; `[VERIFY: re-check against
recent candidate reports ~1 month before a real process.]`_

## Loop shape

Typical: coding round(s) with a high bar, system design (senior: large-scale
data/infra flavored; staff: open-ended architecture), a **hiring-manager round
that is substantially behavioral**, and often a cross-functional/"culture"
conversation. Databricks interviews reward **depth-on-your-own-work** —
their behavioral style is less scripted-question, more "take me into the
weeds of something you built, and I'll push until it bends." That style is
unusually favorable to this prep: the 3-level probe drills in each story file
are exactly their format.

## Their axes (and the mapped stories)

| Databricks axis | What they probe | Primary story | Backup |
|-----------------|-----------------|---------------|--------|
| **Customer obsession** | Built for real users, measured by their success | 01 SDK (merchant developers) | 06 (eval-defined success) |
| **Ownership / "company first"** | Outcomes over lanes; no "not my job" | 04 RBAC (self-defined task) | 03 (org-wide fix) |
| **Craftsmanship / raise the bar** | Quality mechanisms, not quality intentions | 10 (design contract, review gates) | 07 (reconciliation discipline) |
| **Truth-seeking / first principles** | Evidence over opinion in disputes | 05 (pre-committed metric) | 08 `[FILL]` |
| **Open source DNA** | Genuine OSS behavior, not resume OSS | **04 RBAC — the headline story here** | epoch-cli, SDK repo |
| Ambiguity/0→1 | Frontier work without a playbook | 06 browser agent | — |
| Failure/conflict (always) | Same as everywhere | 09 / 08 `[FILL]` | — |

## Why your profile lands here

- **Open source is their founding culture** (Spark, Delta, MLflow, Unity
  Catalog ecosystem). You contributed access control to an open-source
  LLM-observability tool their own customers use — RBAC at Langfuse is the
  single best story in the bank for this firm. Lead with it when given any
  opening. `[VERIFY: merge status per story 04's fact gate — at Databricks
  specifically, an interviewer may literally open the PR.]`
- **They are the data+AI platform company**; the Zamp thread (LLM
  observability, agent platforms, browser agent) plus Langfuse specifically
  (an observability tool — adjacent to MLflow's tracing space) is currency.
- Enterprise-grade **governance/access-control** (Unity Catalog) makes your
  RBAC design fluency (auth track phase 5) directly relevant technical
  vocabulary.
- The SDK story maps to their developer-platform surface (they ship SDKs and
  care about API-surface craftsmanship).

**The turn sentence**: `[FILL: 1–2 true sentences near application time —
candidates: their agent/GenAI platform work, MLflow tracing vs your Langfuse
experience, or Unity Catalog governance vs your RBAC work. Pick ONE you can
discuss for five minutes, not three you can name.]`

## Round-by-round story allocation

- **Hiring-manager round**: 04 (RBAC — the culture-fit anchor) + 09 + 08.
- **System design**: 05 (Actions Hub — registry/platform design) and 03
  (migration mechanics) as credibility anchors.
- **Cross-functional/culture round**: 01 (customer-defined quality) + 10
  (raising others' bar) + 11 (the gap, aimed).
- 02 and 07 float as reliability/correctness evidence.

## Databricks-specific prep notes

- Their probing style goes **deep before wide** — expect 10+ minutes on ONE
  story. The story you open with must be your deepest-verified, not your
  shiniest. Until 04's fact gate clears, that means 01 or 03.
- Expect **"why Databricks over [big cloud]?"** — the honest structural
  answer: platform company where the product IS the engineering, plus the OSS
  posture; make it specific with the researched turn sentence.
- They calibrate **craftsmanship** with questions like "what does code quality
  mean on your team, and what did YOU do about it" — answer with mechanisms
  (contract, review gates, CI/CD-as-product from story 01/10), never adjectives.
- Comp conversations at Databricks come with growth-equity framing
  `[VERIFY: their comp structure at process time]` — not a behavioral topic,
  but don't let the "why us" answer accidentally sound like it's about that.
