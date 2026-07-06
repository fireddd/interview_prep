# Interview Questions — phase3_ranking_serving

_AI/ML Systems Design, Phase 3: Ranking & Serving. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each._

## Recommendation & ranking (Day 6)

- "Design a recommendation / ranking system for a feed. Walk me through the stages." — Uber (Day 6)
- "Why is ranking a multi-stage funnel? Why not one model over all items?" — Meta/LinkedIn (Day 6)
- "Explain the two-tower model and why it enables ANN retrieval." — Databricks (Day 6)
- "What metric do you optimize for candidate generation vs for the final ranker?" — DE Shaw (Day 6) *(answer: recall@k vs NDCG)*
- "Compute NDCG for this ranking." — Meta (Day 6)
- "What is training-serving skew and how do you avoid it?" — Databricks (Day 6) *(answer: log features at serving time)*
- "Your offline NDCG went up but the online metric didn't move. What happened?" — Uber (Day 6)

## LLM inference & serving (Day 7)

- "Design the serving layer for an LLM feature. What makes it different from serving a normal model?" — Databricks (Day 7)
- "Explain prefill vs decode. Which is compute-bound and which is memory-bandwidth-bound?" — GenAI infra (Day 7)
- "What is the KV cache, why does it dominate GPU memory, and how does it cap concurrency?" — Databricks (Day 7)
- "Static vs continuous batching — which and why? What does it do to tail latency?" — Glean (Day 7)
- "TTFT vs TPOT — which SLO matters for a chat product vs a batch summarization job?" — Databricks (Day 7)
- "You need to serve 2x the traffic on the same GPUs. What levers do you pull?" — GenAI infra (Day 7) *(answer: batching, quantization, spec decoding)*
- "How do you size an LLM deployment — by FLOPs or by something else?" — Databricks (Day 7) *(answer: KV-cache memory)*

## Drill notes

- Ranking (Day 6) and serving (Day 7) are where the systems interviewer probes depth. Have the NDCG math cold and the continuous-batching mechanic (evict finished, admit waiting) in one sentence.
- Always quote LLM latency AT A CONCURRENCY LEVEL — an un-qualified latency number is a tell.
