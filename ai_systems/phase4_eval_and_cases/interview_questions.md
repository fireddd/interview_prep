# Interview Questions — phase4_eval_and_cases

_AI/ML Systems Design, Phase 4: Evaluation & Case Studies. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each._

## Evaluating LLM & RAG systems (Day 8)

- "You shipped a RAG assistant. How do you know it's good — and how do you know when it regresses?" — Glean (Day 8)
- "Break RAG evaluation into its two halves. How do you measure each?" — Databricks (Day 8) *(answer: retrieval quality + generation faithfulness)*
- "Define faithfulness / groundedness and how you'd measure it without a human on every query." — Glean (Day 8)
- "Offline eval vs online eval — why do you need both, and what's the gap between them?" — DE Shaw (Day 8)
- "LLM-as-judge — what's the catch, and how do you make it trustworthy?" — Databricks (Day 8) *(answer: bias/noise; calibrate to human labels)*
- "How do you catch a silent quality regression after a model or prompt change?" — Glean (Day 8) *(answer: golden set + regression gate in CI)*
- "What guardrails do you put in front of an enterprise AI assistant, and how do you measure them?" — Stripe (Day 8)

## Capstone — Design Glean (Day 9)

- "Design Glean: AI search and an assistant over all of a company's internal tools." — Glean (Day 9)
- "How do you connect 20 different sources with 20 different permission models into one search?" — Glean (Day 9)
- "Take me through the query path from the user's question to a cited, permission-safe answer." — Glean (Day 9)
- "What's the single biggest risk in this system, and how does your design prevent it?" — Glean (Day 9) *(answer: permission leak → pre-filter + ACL-on-chunk + leak canary)*
- "How do you keep the index fresh across all those sources without rebuilding nightly?" — Databricks (Day 9)
- "Close the loop: how do you measure whether Glean is actually helping people find things?" — Glean (Day 9)

## Drill notes

- Day 8 is the round-winner: "how do you know it's good?" must be answered with a concrete metric AND an eval loop, every time. If you can't, the whole design reads as never-shipped.
- The Day 9 capstone composes Days 2–8. Rehearse it OUT LOUD end to end in ~35 min, naming the tradeoffs unprompted, until it's fluent — it's the flagship enterprise-AI answer.
