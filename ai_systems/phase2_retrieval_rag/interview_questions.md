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

## Hybrid retrieval & reranking (Day 4)

- "Your dense retriever misses exact matches like error codes and SKUs. Fix it." — Glean (Day 4)
- "BM25 vs embeddings — what does each catch that the other misses?" — Databricks (Day 4)
- "You have a BM25 ranking and a cosine ranking. How do you combine them, and why can't you just add the scores?" — Elastic/OpenSearch-style (Day 4) *(answer: RRF, scores aren't comparable)*
- "What is a cross-encoder reranker, why is it more accurate, and why can't you run it over the whole corpus?" — Glean (Day 4)
- "Your top-5 results are five paraphrases of the same doc. Fix it." — Databricks (Day 4) *(answer: MMR)*
- "Give me the full retrieval stack in order." — Glean (Day 4)

## Permissions, freshness & incremental indexing (Day 5)

- "Can user B see user A's private document through your search? Prove that they can't." — Glean (Day 5)
- "Pre-filter vs post-filter for access control — which and why? What breaks with the other?" — Glean (Day 5)
- "A doc was just shared / just deleted / access just revoked. How fast does search reflect it, and how?" — Databricks (Day 5)
- "Why can't you rebuild the whole index nightly at enterprise scale? What do you do instead?" — Stripe (Day 5)
- "Deleting from an ANN index is expensive. How do you make a delete take effect immediately anyway?" — Glean (Day 5) *(answer: tombstones + async compaction)*
- "Can you just tell the LLM in the prompt not to reveal secret docs?" — Glean (Day 5) *(answer: no — the model is not an access boundary; filter at retrieval)*

## Drill notes

- Phase 2 IS the enterprise-search / Glean round. The permission-leak question (Day 5) is the one candidates forget — RAISE IT YOURSELF before being asked.
- Rehearse the full retrieval stack (BM25 ⊕ dense → RRF → cross-encoder → MMR → top-k) as a single fluent sentence.
