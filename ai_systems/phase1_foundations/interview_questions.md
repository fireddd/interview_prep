# Interview Questions — phase1_foundations

_AI/ML Systems Design, Phase 1: Foundations. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each._

## The ML/AI systems design frame (Day 1)

- "Design a system that answers questions over our internal documents. Walk me through your approach before drawing anything." — Glean (Day 1)
- "How is designing an ML/AI system different from designing a regular web service? What extra layers do you add?" — Databricks (Day 1)
- "You've drawn a retrieval + LLM pipeline. How do you know it's any good? Be specific." — DE Shaw (Day 1)
- "Give me the latency budget for an interactive AI-search box and tell me where the time goes." — Stripe (Day 1)
- "What's the difference between the model metric and the product metric here, and which do you optimize?" — Uber (Day 1)
- "What are the failure modes specific to an AI system that a normal system doesn't have?" — Glean (Day 1)
- "You retrieve 5000 candidates and want to rerank. Where's the trap?" — Databricks (Day 1)

## Embeddings & vector search / ANN (Day 2)

- "What is an embedding, and why can you do semantic search with vectors but not with a SQL LIKE?" — Databricks (Day 2)
- "Exact nearest-neighbor search is O(N·d). At a billion vectors that's dead. What do you do?" — Glean (Day 2)
- "Compare IVF and HNSW. When would you pick each, and what's the memory cost?" — Pinecone-style infra (Day 2)
- "Your ANN recall dropped and nobody noticed. What knob controls recall vs latency, and how do you monitor it?" — DE Shaw (Day 2)
- "Cosine, dot product, or L2 — how do you choose, and why must it match how the embeddings were trained?" — Databricks (Day 2)
- "What does quantization buy you and what does it cost?" — Glean (Day 2)
- "You quote '15 ms ANN latency'. What's the missing number that makes that claim meaningless without it?" — Uber (Day 2) *(answer: recall@k)*

## Drill notes

- For each, answer OUT LOUD in ≤ 90 seconds, then run the matching `content/day_0N_*.py` and check your mental model against the demo output.
- Day 1's habit — "how do you know it's good?" answered with a metric + eval loop — should appear in EVERY answer in this track, not just Day 1's.
