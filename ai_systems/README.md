# AI / ML Systems Design — Retrieval, RAG, Ranking, LLM Serving

The track the rest of the repo was missing: **the ML/AI-systems interview**, the
round that now shows up in every senior/staff loop at **Glean, Databricks, DE
Shaw, Stripe, Uber** and any firm putting AI into production. It is *not* the
"train a model / derive backprop" ML-theory interview — it's the **systems**
interview for AI products: how you retrieve, rank, serve, and *evaluate* an
LLM/ML system at scale, and the tradeoffs you name unprompted.

This is the deliberate counterweight to the repo's HFT-heavy center of gravity.
For the primary targets (DE Shaw, the data/AI SWE cluster), this track plus
`system_design/` (incl. the staff-design layer) plus `behavioral/` is where the
offer is actually won — not kernel bypass.

## Why this track exists (and why it's high-leverage for *your* background)

Your differentiator is quant + payments + **AI**. Most SWE candidates have to
*learn* the AI-product domain; you can *own* it — but only if you can talk about
it at systems altitude: embeddings and ANN, RAG and reranking, the ranking
funnel, LLM inference economics, and above all **evaluation** ("how do you know
it's good?"). This track converts your background into interview-round dominance.

## Runnable, not just diagrams — same discipline as the rest of the repo

Every concept ships with a small, **runnable, standard-library-only** model you
run and watch a tradeoff appear in the numbers:

- an exact kNN vs an **IVF ANN** index, with `nprobe` as the recall-vs-latency knob;
- a **RAG pipeline** (chunk → retrieve → rerank → generate-with-citations) you can trace end to end;
- **hybrid retrieval** (BM25 + dense, fused with RRF) and a cross-encoder rerank;
- a **two-tower** retrieval + feature ranker with correct NDCG/Recall@k/MRR from scratch;
- an **LLM serving simulator** showing continuous vs static batching (throughput ⇄ tail latency);
- a **RAG eval harness** (retrieval recall + generation faithfulness/groundedness).

No numpy, no network, no GPU — pure Python that *runs deterministically* and
teaches the mechanic. Where the real thing needs a GPU or a vector DB, the
docstring says so and gives the production framing.

## Layout

```
ai_systems/
  phase1_foundations/     # Days 1-2  — the ML-systems design frame; embeddings & ANN
  phase2_retrieval_rag/   # Days 3-5  — RAG architecture; hybrid retrieval + rerank; permissions/freshness (the Glean core)
  phase3_ranking_serving/ # Days 6-7  — recommendation/ranking funnel; LLM inference & serving
  phase4_eval_and_cases/  # Days 8-9  — evaluating LLM/RAG systems; capstone: design Glean
  tests/                  # pytest: unit tests on the models + "every file runs" smoke test
  SCHEDULE.md  PROGRESS.md
```

## The method — the ML-systems design frame (drilled in Day 1)

The HLD 7-step frame still applies, but ML systems add layers a pure-systems
answer misses. The frame this track drills:

1. **Clarify the ML task & product goal** — what's predicted/generated, and the
   *business* metric it moves (not just the model metric).
2. **Non-functional requirements** — scale (QPS, corpus size), latency budget,
   freshness, and the quality/safety bar.
3. **Data & labels** — where training signal comes from; logging what you serve;
   training-serving skew.
4. **Offline architecture** — indexing/embedding/feature pipelines, batch vs streaming.
5. **Online architecture** — the serving path: candidate generation → ranking →
   generation/guardrails; the latency budget spent per stage.
6. **Evaluation** — offline metrics *and* online A/B; the metric that proves it works.
7. **Deep dive & failure modes** — the hard part (celebrity/hot-key analog here is
   the *long-tail query*, *stale index*, *hallucination*, *permission leak*).

The one thing that separates a strong AI-systems answer from a hand-wave:
**you always answer "how do you know it's good?" with a metric and an eval loop.**

## How to use it

```
Per lesson:
  1. Read content/day_NN_*.py, then RUN it and read the model's output.
  2. Do the thinking prompt in the docstring; design before revealing.
  3. End each phase: answer interview_questions.md from cold memory, OUT LOUD.
```

## Why this beats "more low-latency" for your primary targets

DE Shaw / Databricks / Glean / Stripe senior loops test whether you can design a
*data/AI-intensive* system and defend its tradeoffs — retrieval quality, serving
cost, eval rigor — not whether you can shave nanoseconds off a NIC. This track is
the highest-ROI addition for that goal. Keep the HFT low-latency tracks as capped
upside; spend the marginal weekend here.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day plan and
[`PROGRESS.md`](PROGRESS.md) to track completion.
