# Progress Tracker — AI / ML Systems Design

> **End-of-phase quiz:** No per-day scores are tracked. At the end of each phase, Claude quizzes me verbally on that phase's material to test retention; weak spots are noted for review.

## Status Legend

| Symbol | Meaning |
|--------|---------|
| ⬜ | Not started |
| 🟡 | In progress |
| ✅ | Completed |
| 🔁 | Needs review |

---

## Phase 1: Foundations

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 1 | The ML/AI systems design frame ⭐ | ⬜ | ⬜ | |
| 2 | Embeddings & vector search (ANN) | ⬜ | ⬜ | |
| 2b | How an LLM works under the hood (attention, decoding) ⭐ | ⬜ | ⬜ | tokens→attention→sampling; sets up Day 7 |
| 2c | HNSW: the graph vector index | ⬜ | ⬜ | graph ANN + efSearch knob; the runnable companion to day_02's IVF; IVF vs HNSW |
| 2d | Vector databases (the system around the index) | ⬜ | ⬜ | filtered ANN (pre/post/single-stage), CRUD/upsert, scatter-gather sharding, pgvector vs dedicated |

## Phase 2: Retrieval & RAG (the Glean core)

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 3 | RAG architecture end-to-end ⭐ | ⬜ | ⬜ | |
| 4 | Hybrid retrieval & reranking | ⬜ | ⬜ | |
| 5 | Permissions, freshness & incremental indexing | ⬜ | ⬜ | |
| 5b | Model adaptation: prompt vs RAG vs fine-tune vs pretrain | ⬜ | ⬜ | the adaptation spectrum; LoRA/PEFT param math, distillation; RAG for knowledge, fine-tune for behavior |

## Phase 3: Ranking & Serving

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 6 | Recommendation & ranking systems | ⬜ | ⬜ | |
| 6b | Feature stores: the data layer that keeps train == serve | ⬜ | ⬜ | point-in-time correctness (no label leak), online/offline parity, dual-store; the fix for training-serving skew |
| 7 | LLM inference & serving | ⬜ | ⬜ | |
| 7c | Semantic caching (response cache by meaning) | ⬜ | ⬜ | embedding-keyed cache for paraphrases; threshold = hit-rate vs false-hit; scope + TTL/invalidation |

## Phase 4: Evaluation & Case Studies

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 8 | Evaluating LLM & RAG systems ⭐ | ⬜ | ⬜ | |
| 8b | LLM application security: prompt injection & layered defense ⭐ | ⬜ | ⬜ | direct/indirect injection, the LLM is not a security boundary, tool gating + egress control; matters most for agents (Days 10-15) |
| 8c | LLM observability & tracing | ⬜ | ⬜ | spans per request (tokens/cost/latency), latency+cost attribution, online eval/drift, tail-based sampling; debug one bad answer |
| 9 | Capstone — Design Glean (enterprise RAG search) | ⬜ | — | day 9 IS the integration exercise |

## Phase 5: AI Agents

| Day | Topic | Content | Exercise | Notes |
|-----|-------|---------|----------|-------|
| 10 | The agent loop & tool use (function calling) ⭐ | ⬜ | ⬜ | |
| 11 | MCP — Model Context Protocol | ⬜ | ⬜ | |
| 12 | Skills & progressive disclosure | ⬜ | ⬜ | |
| 13 | Agentic harness — CLI agents, context engineering, multi-agent | ⬜ | ⬜ | |
| 14 | Evaluating AI agents (trajectory/outcome/efficiency/safety) ⭐ | ⬜ | ⬜ | |
| 15 | Token efficiency & cost engineering (prompt caching, budgets) ⭐ | ⬜ | ⬜ | |

---

## Milestones

| Milestone | Status | Confidence |
|-----------|--------|------------|
| Phase 1 complete (frame + embeddings/ANN) | ⬜ | |
| Phase 2 complete (RAG + hybrid + permissions) — the Glean core | ⬜ | |
| Phase 3 complete (ranking + serving) | ⬜ | |
| Phase 4 complete (eval + Glean capstone) | ⬜ | |
| Phase 5 complete (agents: loop + MCP + skills + harness + eval + cost) | ⬜ | |
| Can design an enterprise-RAG system end-to-end, out loud, with an eval story | ⬜ | |
