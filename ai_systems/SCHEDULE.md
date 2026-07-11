# AI / ML Systems Design — Study Schedule

**Target loops**: Glean, Databricks, DE Shaw, Stripe, Uber, and any senior/staff
SWE loop with an AI-product design round. Highest-leverage track for the
**primary** tier (see [`../SWE_HFT_PLAN.md`](../SWE_HFT_PLAN.md)).

**Format**: 16 content days across 5 phases. Concepts ship with runnable,
standard-library-only in-process models, each paired with an exercise (stub +
reference solution + tests) and a per-phase `pop_quiz.md`. ~5-6 weekends at
~2 lessons/weekend.

**Language**: Python 3 standard library only — vectors are plain lists + `math`,
serving is a deterministic tick-based simulator. No numpy, no network, no GPU.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Session 1 → read content/day_NN_*.py, RUN it, read the model's output.
  Session 2 → do the docstring's design prompt before revealing; run the exercise.
  Phase end → answer interview_questions.md from cold memory, OUT LOUD, on a whiteboard.
```

---

## Fast-Track Order (high interview-yield first)

1. **Day 1** — the ML-systems design frame. Non-negotiable; it's the skeleton of every answer.
2. **Phase 2 (Days 3–5)** — RAG + retrieval + permissions. This *is* the Glean/enterprise-AI round.
3. **Day 8** — evaluation. "How do you know it's good?" wins or loses the round.
4. **Day 9** — the Glean capstone: run the whole frame end-to-end.
5. **Day 2, Days 6–7** — the supporting depth (ANN, ranking funnel, serving economics).

If you only have three weekends: Days 1, 3, 8, 9 — frame, RAG, eval, capstone.

---

## Phase 1 — Foundations (Days 1–2d)

| Day | Topic | What it covers |
|----|-------|----------------|
| 1 | The ML/AI systems design frame ⭐ | How the AI-systems round differs from HLD; the 7-layer frame; offline vs online; the metric-first habit; the failure-mode catalog (long-tail query, stale index, hallucination, permission leak) |
| 2 | Embeddings & vector search (ANN) | Dense embeddings, cosine/dot/L2, exact kNN is O(N·d); IVF vs HNSW; the recall-vs-latency knob (`nprobe`); quantization — runnable brute-force vs IVF index |
| 2b | How an LLM works under the hood ⭐ | The forward pass at systems altitude: tokenize → embed + positional → self-attention (softmax(q·k/√d), causal mask) → block (residual/norm/FFN) → logits → sampling (greedy/temperature/top-k) → autoregression; **why the KV cache exists** (sets up Day 7) and why cost is per-token — runnable tiny decoder, KV-cache == full recompute |
| 2c | HNSW: the graph vector index | The runnable companion to day_02's IVF: a navigable small-world proximity GRAPH searched by greedy walk, ~O(log N) hops; hierarchical layers (skip list in metric space); **efSearch** as the recall↔latency dial (IVF's `nprobe` analog); IVF vs HNSW (memory/deletes vs recall-at-latency); recall@k measured against a brute-force oracle |
| 2d | Vector databases | The SYSTEM around the index: metadata + **filtered ANN** (post-filter under-fills, pre-filter loses ANN speed, filter-aware single-stage by selectivity; ACL must be pre-filter), CRUD/upsert + tombstone deletes, **scatter-gather** sharding (each shard returns top-k, coordinator re-ranks), pgvector vs dedicated (Pinecone/Milvus/Qdrant); runnable filtered-ANN + sharding model |

## Phase 2 — Retrieval & RAG (Days 3–5, +5b) — the Glean core

| Day | Topic | What it covers |
|----|-------|----------------|
| 3 | RAG architecture end-to-end ⭐ | Chunking, embed, retrieve, rerank, generate-with-citations; context-window budget; when RAG beats fine-tuning; the failure modes — runnable RAG pipeline |
| 4 | Hybrid retrieval & reranking | Lexical (BM25) + dense, why each fails alone, **RRF fusion**, cross-encoder reranking, MMR diversity — runnable hybrid retriever |
| 5 | Permissions, freshness & incremental indexing | Enterprise reality: **permission-aware retrieval** (post/pre-filter ACLs — the security round), staleness, incremental/streaming index updates, tombstones — runnable ACL-filtered index |
| 5b | Model adaptation: prompt vs RAG vs fine-tune | The cheapest-first adaptation spectrum (prompt → RAG → fine-tune/LoRA → pretrain); **RAG for knowledge, fine-tune for behavior**; LoRA/PEFT parameter math, QLoRA, distillation — runnable LoRA-savings + decision router + toy distillation |

## Phase 3 — Ranking & Serving (Days 6–7, +6b/7c)

| Day | Topic | What it covers |
|----|-------|----------------|
| 6 | Recommendation & ranking systems | The multi-stage funnel (candidate gen → rank → policy), **two-tower** retrieval, feature ranking, NDCG/Recall@k/MRR, training-serving skew — runnable funnel |
| 6b | Feature stores | The data layer that prevents **training-serving skew**: **point-in-time (as-of) joins** (no label leakage), online/offline parity, the dual online-KV/offline-warehouse store — runnable feature store with a leak-vs-correct join |
| 7 | LLM inference & serving | Prefill vs decode, the **KV cache**, TTFT vs TPOT, **continuous vs static batching**, quantization/speculative decoding, cost-per-token — runnable serving simulator |
| 7c | Semantic caching | Cache the whole RESPONSE by MEANING: embedding-keyed so paraphrases hit; the similarity **threshold** trades hit-rate vs a wrong **false hit**; scope the key (no cross-user leak) + TTL/event invalidation; complements prompt/KV caching — runnable cache with paraphrase-hit, false-hit, scope, and TTL demos |

## Phase 4 — Evaluation & Case Studies (Days 8–9, +8b/8c)

| Day | Topic | What it covers |
|----|-------|----------------|
| 8 | Evaluating LLM & RAG systems ⭐ | Retrieval eval (Recall/Precision/MRR) + generation eval (**faithfulness/groundedness**, answer relevance); offline vs online (golden sets, LLM-as-judge, A/B); guardrails; drift — runnable eval harness |
| 8b | LLM application security: prompt injection ⭐ | **The LLM is not a security boundary**; direct vs indirect (via retrieved docs) injection; with agents it becomes tool abuse / data exfiltration; the LAYERED defense (least privilege, gate irreversible/egress actions, content-as-data, authorize at the resource) — runnable naive-hijack vs hardened-block |
| 8c | LLM observability & tracing | The ONLINE half of eval: a request is a TRACE of SPANS carrying tokens/cost/latency + captured prompt/response + eval scores; **latency & cost attribution**, online faithfulness/drift alerting, and **tail-based sampling** (always keep errors/outliers); how you debug one bad answer out of a million — runnable tracer |
| 9 | **Capstone — Design Glean** (enterprise RAG search) | The full 7-layer frame end-to-end on enterprise search: connectors, permission-aware hybrid retrieval, reranking, grounded generation with citations, eval + guardrails, freshness — runnable core |

## Phase 5 — AI Agents (Days 10–15)

The agent stack, bottom to top. Each day is a runnable in-process simulation of
the mechanism (no network / no real model), so the part you design is what runs.

| Day | Topic | What it covers |
|----|-------|----------------|
| 10 | **The agent loop & tool use** ⭐ | An agent = an LLM in a loop with tools. tool_use vs tool_result, who executes, the loop + invariants (append-before-run, one result per id), parallel tool calls, is_error recovery, iteration caps |
| 11 | **MCP — Model Context Protocol** | The open protocol that decouples tools from agents (N×M → N+M). Host/client/server, tools vs resources vs prompts, runtime discovery + namespacing, stdio vs Streamable HTTP, OAuth |
| 12 | **Skills & progressive disclosure** | File-based expertise (SKILL.md). Three loading levels (menu → body → bundled files) keep the always-loaded context tiny; skill vs prompt vs tool vs MCP; composability |
| 13 | **The agentic harness** | The engineering around the loop: tool-surface design (bash breadth vs dedicated gated tools), context engineering (caching/editing/compaction/memory), coordinator + sub-agent orchestration |
| 14 | **Evaluating AI agents** ⭐ | Trajectory eval, not just output eval: the four axes (outcome/task-success, trajectory/tool-use, efficiency, safety), grading via rubric/LLM-as-judge, offline regression suite vs online A/B, cost & latency as first-class metrics |
| 15 | **Token efficiency & cost** ⭐ | The cost discipline: prompt caching (prefix match, read/write pricing, break-even, silent invalidators), context management economics, model/effort selection, token budgets, batching, cost-per-task |

---

## What this track leaves external / adjacent

- **Model TRAINING internals** (backprop, the loss, how the weights were
  learned) — this is the *systems* round, not the ML-theory round. Note Day 2b
  now opens the box on the **forward pass** (attention, KV cache, decoding,
  sampling) at systems altitude — enough to reason about serving and cost — but
  training math still lives in external ML courses if a research-heavy DE Shaw
  seat needs it.
- **A real vector DB / GPU** — the models teach the mechanic; run pgvector /
  FAISS / a hosted vector store and a real inference server to make it muscle memory.
- **Prompt engineering craft** — covered only where it's a system concern
  (context budget, grounding, guardrails).
