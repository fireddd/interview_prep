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
- "Design the end-to-end system behind a production LLM assistant: the offline vs online components, and where the latency budget goes." — OpenAI (Day 1)
- "How do you know your AI assistant is actually good? Define the metrics and the eval loop before designing anything." — Anthropic (Day 1)
- "Walk the offline vs online split for an AI feature, then name the one thing that MUST be logged on the online path or you can never improve the model." — Databricks (Day 1) *(answer: log the served features/context/outputs — training data + skew defense)*
- "After a launch your offline NDCG is up but the product's deflection rate is down. Which metric lied, and how do you debug the gap without shipping again?" — Netflix (Day 1)

## Embeddings & vector search / ANN (Day 2)

- "What is an embedding, and why can you do semantic search with vectors but not with a SQL LIKE?" — Databricks (Day 2)
- "Exact nearest-neighbor search is O(N·d). At a billion vectors that's dead. What do you do?" — Glean (Day 2)
- "Compare IVF and HNSW. When would you pick each, and what's the memory cost?" — Pinecone-style infra (Day 2)
- "Your ANN recall dropped and nobody noticed. What knob controls recall vs latency, and how do you monitor it?" — DE Shaw (Day 2)
- "Cosine, dot product, or L2 — how do you choose, and why must it match how the embeddings were trained?" — Databricks (Day 2)
- "What does quantization buy you and what does it cost?" — Glean (Day 2)
- "You quote '15 ms ANN latency'. What's the missing number that makes that claim meaningless without it?" — Uber (Day 2) *(answer: recall@k)*
- "You're embedding a billion documents for semantic search. How do you pick the embedding model, dimension, and ANN index, and what's the recall/latency/cost tradeoff?" — OpenAI (Day 2)
- "You cut the embedding dimension from 1536 to 384 to save index RAM. What degrades, what's unaffected, and how do you find the floor without guessing?" — Cohere (Day 2)
- "Product Quantization buys you 20x memory. Walk the exact encode/search mechanic and point to the two places recall leaks out." — Databricks (Day 2)
- "Recall@10 measured 0.96 offline, but users say search got worse right after the corpus 10x'd. What changed geometrically, and which knob do you re-tune?" — Glean (Day 2) *(answer: denser space → same nprobe/efSearch now under-probes; re-tune the recall knob)*
- "You want to upgrade the encoder from v1 to v2. Can you re-embed only the new documents and leave the old vectors? Prove why not." — Pinecone-style infra (Day 2) *(answer: no — mixed embedding spaces aren't comparable; full re-index or dual-serve)*
- "Your query encoder and document encoder started identical, but you fine-tuned only on documents. What silently breaks, and how would recall@k reveal it?" — OpenAI (Day 2)

## How an LLM works under the hood (Day 2b)

- "Design a retrieval + LLM pipeline — and now tell me what the model is actually DOING when it generates a token." — Databricks (Day 2b)
- "Why is LLM cost and latency 'per token'? Walk me from the prompt to the next token." — DE Shaw (Day 2b) *(answer: autoregression — decode is serial, one token at a time)*
- "Where does the KV cache come from, mechanically, and why does it — not FLOPs — bound how many requests you serve at once?" — Databricks (Day 2b, sets up Day 7)
- "Why can the same prompt give a different answer on two runs? What's the exact knob?" — Glean (Day 2b) *(answer: sampling; temperature)*
- "Attention lets a token 'see' other tokens — so why do you also need positional encoding?" — OpenAI (Day 2b) *(answer: attention is order-invariant; position must be injected)*
- "Explain why prefill is one parallel pass but decode is serial." — Stripe (Day 2b, causal mask + autoregression)

## HNSW & the graph vector index (Day 2c)

- "You said 'use a vector database.' Which index — IVF or HNSW — and defend the tradeoff." — Databricks (Day 2c)
- "Walk me through how HNSW answers a nearest-neighbor query. Why is it roughly O(log N)?" — Glean (Day 2c)
- "What does efSearch control, and what's the number you must quote alongside recall?" — DE Shaw (Day 2c) *(answer: it's the recall/latency dial; quote recall@k WITH the distance-comp/latency cost)*
- "Why does HNSW use layers at all — what goes wrong with a single flat proximity graph?" — Pinecone-style infra (Day 2c) *(answer: greedy search gets stuck in a local minimum; layers give coarse-to-fine)*
- "When would you pick IVF+PQ over HNSW?" — OpenAI (Day 2c) *(answer: huge corpus, memory/$ bound — HNSW's edges cost RAM; IVF+PQ is leaner)*
- "How does HNSW handle deletes, and why is that its weak spot?" — Databricks (Day 2c) *(answer: tombstone + reinsert; in-graph deletion degrades connectivity)*

## Vector databases (Day 2d)

- "Design a vector database. What does it add on top of the ANN index?" — Pinecone-style infra (Day 2d)
- "Nearest docs WHERE tenant = X — how do you do filtered ANN, and what breaks with the naive approaches?" — Glean (Day 2d) *(answer: post-filter under-fills, pre-filter loses ANN speed; filter-aware single-stage by selectivity)*
- "You filter search results by the user's ACL. Pre-filter or post-filter, and why does it matter here specifically?" — Databricks (Day 2d, security) *(answer: pre-filter — post-filter can leak a forbidden doc into results/logs)*
- "Your vector index outgrew one node. How does search work across shards?" — DE Shaw (Day 2d) *(answer: scatter-gather; each shard returns top-k, coordinator re-ranks)*
- "pgvector or a dedicated vector DB (Pinecone/Milvus/Qdrant) — how do you choose?" — Stripe (Day 2d)
- "How do you keep the vector index fresh as documents change, and how are deletes handled?" — Glean (Day 2d, ties to Day 05 freshness + Day 2c tombstones)

## ML-implementation coding (ML-eng / research tracks)

_From-scratch coding rounds, not systems design — these appear on ML-engineer / research-engineer loops (e.g. Anthropic), not generalist SWE ones. Day 2b + its exercise arm these: write nanoGPT/minGPT-style components from memory._

- "Implement multi-head self-attention from scratch in PyTorch. Explain the O(n²·d) complexity and why you scale the scores by √dₖ." — Anthropic (Day 2b)
- "Implement a BPE tokenizer, or a temperature + top-k sampler, from scratch." — Anthropic (Day 2b)
- "Implement top-p (nucleus) sampling, and explain the failure mode of fixed top-k that nucleus fixes." — Anthropic (Day 2b)
- "Here's a broken model-training loop — debug it." — Anthropic

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / interviewing.io and company engineering blogs. ML-system-design rounds reward the data/serving/eval path, not model math; the follow-up "twist" is the point._

- "Design a scalable ML system for a realistic use case — ETA prediction or fraud detection — and walk me through the components, the data flow, and how you handle failures." — Uber (Day 1)
  - ↳ Twist: latency, scalability, and observability are the graded themes, not the model choice — name the offline/online split first.
- "You get 45–60 minutes and one open-ended problem. How do you structure an ML system-design answer so you don't rabbit-hole on the model?" — Databricks (Day 1)
- "We don't hire ML engineers to build models — we hire them to design decision systems. Frame fraud detection that way." — Stripe (Day 1)

## Drill notes

- For each, answer OUT LOUD in ≤ 90 seconds, then run the matching `content/day_0N_*.py` and check your mental model against the demo output.
- Day 1's habit — "how do you know it's good?" answered with a metric + eval loop — should appear in EVERY answer in this track, not just Day 1's.
