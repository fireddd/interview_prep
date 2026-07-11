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
- "Design a multi-tenant feature store serving 50K QPS at sub-50ms for online inference." — Databricks (Day 6)
- "Design the feature-store read path: point-in-time correctness for training vs sub-10 ms lookups for serving. Why is one store serving both a trap?" — Uber (Day 6) *(answer: offline needs as-of joins to avoid label leakage; online needs a low-latency KV cache — different access patterns)*
- "A brand-new item has zero interactions, so your two-tower model can't retrieve it. How do you give it a fair shot without hurting everyone's feed?" — Pinterest (Day 6) *(answer: content-tower / metadata embedding + exploration bucket)*
- "Your ranker's strongest feature is click-through rate, computed from logs the ranker itself biased. Name the loop and how you break it." — Netflix (Day 6) *(answer: feedback/position-bias loop → propensity weighting, randomized exploration, position feature)*
- "Offline NDCG and online CTR disagree constantly. Beyond the generic 'metric gap', name two DATA reasons your offline eval is systematically optimistic." — LinkedIn (Day 6) *(answer: selection bias in logged labels; feature/label leakage)*

## Feature stores (Day 6b)

- "Your model regressed online but offline metrics were great. Where do you look first?" — Uber (Day 6b) *(answer: training-serving skew — point-in-time correctness + online/offline parity)*
- "What is point-in-time correctness, and what breaks without it?" — DoorDash (Day 6b) *(answer: as-of join; joining current values leaks the future into training)*
- "Why do you need a feature store rather than just computing features in the training job and again in the service?" — DE Shaw (Day 6b) *(answer: two code paths diverge → skew; define once, serve both)*
- "Walk the online vs offline store split, and how you keep them consistent." — Uber (Day 6b)

## LLM inference & serving (Day 7)

- "Design the serving layer for an LLM feature. What makes it different from serving a normal model?" — Databricks (Day 7)
- "Explain prefill vs decode. Which is compute-bound and which is memory-bandwidth-bound?" — GenAI infra (Day 7)
- "What is the KV cache, why does it dominate GPU memory, and how does it cap concurrency?" — Databricks (Day 7)
- "Static vs continuous batching — which and why? What does it do to tail latency?" — Glean (Day 7)
- "TTFT vs TPOT — which SLO matters for a chat product vs a batch summarization job?" — Databricks (Day 7)
- "You need to serve 2x the traffic on the same GPUs. What levers do you pull?" — GenAI infra (Day 7) *(answer: batching, quantization, spec decoding)*
- "How do you size an LLM deployment — by FLOPs or by something else?" — Databricks (Day 7) *(answer: KV-cache memory)*
- "Design an LLM inference-serving system for millions of requests/sec. Walk through prefill vs decode, the KV cache, continuous batching, and how you size the GPU fleet." — OpenAI (Day 7)
- "Your p99 time-to-first-token is too high under load. What levers do you pull — continuous batching, paged KV cache, speculative decoding, quantization?" — Anthropic (Day 7)
- "How do you serve many models and many tenants on a shared GPU fleet without one workload starving another?" — OpenAI (Day 7)
- "Estimate the cost per token to serve a large model, then design for a 10x traffic increase on a fixed GPU budget." — Anthropic (Day 7)
- "Add speculative decoding to a serving stack — where does the speedup come from, and what breaks if the draft model is poorly matched?" — OpenAI (Day 7)
- "Design an inference batching system: a GPU processes up to 100 inputs per batch and users submit synchronously and wait — how do you map async batch results back to the right waiting caller, and handle the case where no GPU has capacity?" — Anthropic (Day 7)
- "Design distributed search over ~1B documents at ~1M QPS combined with LLM inference: sharding, caching, avoiding hotspots, and optimizing GPU memory." — Anthropic (Day 7)
- "You cache LLM responses to cut cost. What's the cache key, what's the real hit rate for open-ended chat, and where does prefix/KV caching help when exact-match caching can't?" — Anthropic (Day 7)
- "Estimate KV-cache bytes per token for a 70B model, show how that caps concurrency at fixed HBM, then give the one config change that roughly doubles concurrency." — Databricks (Day 7) *(answer: GQA/MQA or quantized KV shrinks bytes-per-token)*

## Semantic caching (Day 7c)

- "The same questions come in a thousand times a day. Cut the cost — what's your cache, and what's the key?" — Perplexity (Day 7c) *(answer: semantic cache keyed on the query embedding, not the string)*
- "What's the danger of a semantic cache, and how do you tune it?" — Glean (Day 7c) *(answer: false hits on merely-similar queries; tune the similarity threshold on a labeled set)*
- "Can you cache a personalized or permission-scoped answer? What breaks if you do it naively?" — Databricks (Day 7c) *(answer: no — scope the key or you leak one user's answer to another)*
- "How do you keep a response cache from serving stale answers after the docs change?" — Glean (Day 7c) *(answer: TTL + event-driven invalidation tied to the grounding chunks)*

## Drill notes

- Ranking (Day 6) and serving (Day 7) are where the systems interviewer probes depth. Have the NDCG math cold and the continuous-batching mechanic (evict finished, admit waiting) in one sentence.
- Always quote LLM latency AT A CONCURRENCY LEVEL — an un-qualified latency number is a tell.
