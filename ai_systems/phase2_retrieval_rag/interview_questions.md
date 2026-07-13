# Interview Questions — phase2_retrieval_rag

_AI/ML Systems Design, Phase 2: Retrieval & RAG (the Glean core). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each._

## RAG architecture (Day 3)

- "Design RAG over a company knowledge base. Take me through indexing and the query path." — Glean (Day 3)
- "When do you use RAG vs fine-tuning vs a bigger context window? Defend the choice." — Databricks (Day 3)
- "How do you chunk documents, and why is chunk size and overlap such a big deal?" — Stripe (Day 3)
- "The model made up an answer that wasn't in the retrieved docs. How do you prevent that by design?" — Glean (Day 3)
- "More retrieved context is always better — true or false? Explain 'lost in the middle'." — DE Shaw (Day 3)
- "Where do citations come from, and what do you do when the top chunk doesn't actually support the claim?" — Glean (Day 3)
- "Nothing relevant is retrieved. What should the system do?" — Databricks (Day 3) *(answer: refuse, don't hallucinate)*
- "Design retrieval for a chat assistant that must ground its answers in a user's uploaded documents. Cover chunking, retrieval, and how you prevent hallucination." — Anthropic (Day 3)
- "Design an AI agent with tool use, planning, and memory. How do you handle tool errors, multi-step planning, context/memory, and guardrails?" — Anthropic (Day 3)
- "Your RAG retrieves the right chunk but the LLM still answers wrong. Walk the three most likely failure points and how you'd instrument each." — OpenAI (Day 3)
- "Fixed-size chunking works fine on prose. Give me a document type where it silently destroys answer quality, and what you'd do instead." — Notion (Day 3) *(answer: tables/code/spec lists — split by structure, not token count)*
- "A user asks a follow-up: 'what about the second one?' Your retriever embeds it verbatim and gets garbage. Fix it by design." — Perplexity (Day 3) *(answer: query rewriting / conversational query expansion before retrieval)*
- "Context windows are 200k tokens now. Why not stuff every document into the prompt and delete the retriever? Give the cost, latency, and quality reasons." — Anthropic (Day 3) *(answer: cost/latency scale with tokens; 'lost in the middle'; no attribution)*

## Hybrid retrieval & reranking (Day 4)

- "Your dense retriever misses exact matches like error codes and SKUs. Fix it." — Glean (Day 4)
- "BM25 vs embeddings — what does each catch that the other misses?" — Databricks (Day 4)
- "You have a BM25 ranking and a cosine ranking. How do you combine them, and why can't you just add the scores?" — Elastic/OpenSearch-style (Day 4) *(answer: RRF, scores aren't comparable)*
- "What is a cross-encoder reranker, why is it more accurate, and why can't you run it over the whole corpus?" — Glean (Day 4)
- "Your top-5 results are five paraphrases of the same doc. Fix it." — Databricks (Day 4) *(answer: MMR)*
- "Give me the full retrieval stack in order." — Glean (Day 4)
- "Write the RRF formula and defend the constant K≈60 — what does K→0 do to the fusion, and what does K→∞ do?" — Databricks (Day 4) *(answer: small K over-weights rank-1; large K flattens toward equal votes)*
- "Your cross-encoder reranker adds 40 ms and 2 NDCG points. When is that trade not worth it, and what's your cheaper stand-in?" — Pinterest (Day 4) *(answer: latency-critical paths; distill to a bi-encoder or a lighter late-interaction reranker)*

## Permissions, freshness & incremental indexing (Day 5)

- "Can user B see user A's private document through your search? Prove that they can't." — Glean (Day 5)
- "Pre-filter vs post-filter for access control — which and why? What breaks with the other?" — Glean (Day 5)
- "A doc was just shared / just deleted / access just revoked. How fast does search reflect it, and how?" — Databricks (Day 5)
- "Why can't you rebuild the whole index nightly at enterprise scale? What do you do instead?" — Stripe (Day 5)
- "Deleting from an ANN index is expensive. How do you make a delete take effect immediately anyway?" — Glean (Day 5) *(answer: tombstones + async compaction)*
- "Can you just tell the LLM in the prompt not to reveal secret docs?" — Glean (Day 5) *(answer: no — the model is not an access boundary; filter at retrieval)*
- "You pre-filter by ACL and recall collapses — most of the user's permitted docs sit in IVF clusters your query never probes. Fix it without falling back to post-filter." — Glean (Day 5) *(answer: over-fetch, ACL-partitioned indexes, or filtered ANN)*

## Model adaptation (Day 5b)

- "The base model is bad at our task. Walk me through your options before you reach for fine-tuning." — Databricks (Day 5b) *(answer: the cheapest-first spectrum — prompt → RAG → fine-tune → pretrain)*
- "RAG or fine-tuning — how do you decide?" — Glean (Day 5b) *(answer: RAG for knowledge/facts, fine-tune for behavior/skill/format)*
- "Why is LoRA so much cheaper than full fine-tuning? Give me the parameter math." — OpenAI (Day 5b) *(answer: freeze base, train r*(d+k) low-rank params, often <1%)*
- "You proved a big model can do the task but it's too slow/expensive. Now what?" — DE Shaw (Day 5b) *(answer: distill it into a small student)*
- "Can you fine-tune facts into a model so you can drop RAG?" — Anthropic (Day 5b) *(answer: no — facts go stale, confabulate, can't be access-controlled; keep RAG)*

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / interviewing.io and company engineering blogs. ML-system-design rounds reward the data/serving/eval path, not model math; the follow-up "twist" is the point._

- "Design a RAG system for retrieval over our internal data assets — Delta tables of documents, an embedding step, a vector index, and generation. Make retrieval permission-aware and keep results fresh as the lakehouse changes." — Databricks (Day 3)
  - ↳ Twist: chunking strategy, embedding-model choice, ACL-filtered retrieval enforced at query time (never in the prompt), and how a just-updated Delta table becomes searchable — freshness + governance are the follow-ups. (Day 5)
- "A single multi-tenant vector index backs RAG for many customers. Prove one tenant's query can never retrieve another tenant's passage." — Databricks (Day 5)
  - ↳ Twist: partition or pre-filter by tenant BEFORE the ANN search, not after — post-filter can leak a forbidden chunk into the prompt and the logs.

## Drill notes

- Phase 2 IS the enterprise-search / Glean round. The permission-leak question (Day 5) is the one candidates forget — RAISE IT YOURSELF before being asked.
- Rehearse the full retrieval stack (BM25 ⊕ dense → RRF → cross-encoder → MMR → top-k) as a single fluent sentence.
