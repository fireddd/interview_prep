# Firm Notes — Glean (Senior SWE Loop)

_Loop-shape notes representative as of drafting; `[VERIFY: re-check loop format
~1 month before your process — formats drift.]`_

## Loop shape

Recruiter → **hiring-manager screen** (your most-impactful project, judged on
technical *and* business impact) → technical phone screen (coding). Onsite is
4–5 rounds: two coding (LeetCode med–hard, **high code-quality bar** — naming,
edge cases, tests), a **system design that is search/RAG/IR-flavored** ("design
a search engine over internal company docs"), a **practical/take-home build
round** (implement a module *with unit tests* — must run and pass), a
behavioral/HM round, and for senior+ an **exec round**. ML-track roles add a
separate **RAG round**. `[VERIFY: exact onsite count + whether take-home is
live or offline for your req.]` The recurring theme: **permission-aware,
multi-tenant search** — candidates without IR/search-domain depth struggle, so
your design story must go there unprompted.

## Their axes (and how to answer each)

For each axis, bring one story of the described shape; the aligned Amazon
Leadership Principle (see `../amazon_leadership_principles.md`) tells you what
"good" looks like, since most tech behavioral rubrics are Amazon-derived.

| Glean axis | What they probe | Kind of story that answers it | Closest LP |
|------------|-----------------|-------------------------------|------------|
| **Ownership** | Drove a system end-to-end, not just a task | You owned an SDK/service from design through on-call and adoption | Ownership |
| **Customer / enterprise focus** | Built for real enterprise buyers, not for the tech | A decision driven by an enterprise requirement (security, isolation, SLA) | Customer Obsession |
| **Dive deep (IR/AI depth)** | Genuine retrieval/AI systems depth | Building or evaluating a RAG/agent system — chunking, retrieval, eval metrics | Dive Deep |
| **Ambiguity / 0→1** | Frontier build with no playbook | A new AI capability you shipped under ambiguity (browser agent, RBAC design) | Think Big; Invent and Simplify |
| **Security / permission-awareness** | Access control taken seriously | You designed per-tenant/role isolation and reasoned about cost-vs-isolation | Ownership; Earn Trust |
| Failure / conflict (always) | Same as everywhere | A real failure you owned + a disagreement you argued then committed | Earn Trust; Have Backbone |

## How to position for Glean

- **This loop is a near-perfect fit for your AI + permissions background.** Lead
  with the **browser-agent** and **Langfuse RBAC** stories — an AI agent you
  built plus a real access-control/permission system is exactly Glean's center
  of gravity (agentic enterprise search + permission-aware retrieval).
- Use the **Langfuse RBAC** story again in the design round as your proof you've
  reasoned about **multi-tenant isolation** (per-tenant index vs shared index +
  metadata filtering, cost-vs-isolation trade-off) — speak their vocabulary.
- Your repo's `ai_systems/` track (RAG, retrieval, permission-aware search,
  the Design-Glean capstone) is literally built for this loop — prep the IR
  fundamentals (inverted index, BM25 + dense hybrid, reranking, incremental
  crawl/index freshness, federated connectors) until they're reflexive.
- **The turn sentence**: write 1–2 true sentences on one retrieval/RAG design
  choice you can defend for five minutes (hybrid retrieval, RAG eval:
  faithfulness/relevance/recall) — pick ONE, go deep.

## Round-by-round allocation

- **HM / most-impactful-project screen**: your **SDK ownership** story, framed
  for both technical depth *and* business impact — rehearse the impact number.
- **System-design (search/RAG)**: drive to inverted index → hybrid retrieval →
  reranking → **permission-aware multi-tenant** isolation unprompted.
- **Practical build round**: treat unit tests as first-class — a runnable,
  tested module is the bar; the conflict-resolution/merge shape is fair game.
- **Behavioral/HM + exec**: failure + conflict + a customer/enterprise-focus
  anchor; the **template-management** and **mentorship** stories float here.

## Glean-specific prep notes

- Expect **"design search over internal company docs"** — if you don't reach
  permission-aware / multi-tenant retrieval on your own, you've missed the
  signature theme. Rehearse the isolation trade-off explicitly.
- The **build round is graded like production code**: no tests, no pass. Budget
  time to write and run them.
- Expect **"why Glean?"** — the honest answer: enterprise search/RAG is where AI
  actually meets the workday, and permission-aware retrieval is the hard,
  interesting part. Ground it with your researched turn sentence.
- For ML-track reqs, the separate **RAG round** wants eval literacy (chunking,
  embeddings, faithfulness/relevance/recall) — not just "I used a vector DB."
