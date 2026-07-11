# Recall — Phase 3: Ranking & Serving

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track ai_systems/phase3_ranking_serving`.

## Day 06 — Recommendation & Ranking Systems
- Q: What is the multi-stage ranking funnel and why does it exist?
  A: You can't run a heavy model on 100M items per request. So: candidate
     generation (cheap, high-recall, millions→thousands) → ranking (expensive,
     precise, thousands→tens) → re-rank/policy. Recall-cheap first, precision-
     expensive last, so total compute stays bounded.
- Q: How does the two-tower model make retrieval over the whole corpus tractable?
  A: A user tower maps (user,context)→u, an item tower maps item→v, score = u·v.
     Because the item tower doesn't depend on the user, every item vector is
     PRECOMPUTED offline into an ANN index; at request time embed the user once
     and do a sub-linear top-N lookup.
- Q: Why use DIFFERENT models for retrieval and ranking instead of one?
  A: Retrieval must score the whole corpus, so it must FACTORIZE — no user×item
     cross features (that's the price). Ranking sees only a few hundred candidates,
     so it can afford rich cross features and a heavy non-factorizable model where
     fine ordering is won.
- Q: Which metric judges retrieval vs ranking, and why the split?
  A: Retrieval → Recall@k (did the good stuff survive the funnel? — coverage, not
     order). Ranking → NDCG@k / MRR (is the top few exactly right? — order).
     Different jobs, different metrics.
- Q: Define NDCG@k and why it's normalized.
  A: DCG@k = Σ rel_i / log2(i+1) (i 1-indexed); NDCG@k = DCG@k / IDCG@k where IDCG
     is the DCG of the ideal relevance-sorted order. Normalized to [0,1] so it's
     comparable across queries; 1.0 = perfect ordering.
- Q: What is training-serving skew, why does it flop online, and what's the fix?
  A: Train-time and serve-time features silently diverge (e.g. "age at label time"
     vs "age now," a stale vocab, a feature defaulted to 0 online). Offline NDCG
     looks great, online tanks. Fix: LOG THE EXACT FEATURE VECTOR YOU SCORED WITH
     and train on those logged features.

## Day 06b — Feature Stores (train == serve)
- Q: Why does a feature store exist?
  A: To prevent TRAINING-SERVING SKEW: it DEFINES a feature once and materializes
     it to both an offline table (training) and an online low-latency store
     (serving), so the same value is used in both places rather than two code
     paths that silently diverge.
- Q: What is point-in-time correctness, and what breaks without it?
  A: To build a training row for a label at time T, join each feature's value AS
     OF T (latest event_time ≤ T) — what was known at prediction time. Without it
     you join the CURRENT value and leak FUTURE information into training; offline
     metrics inflate and the model collapses online.
- Q: Why is joining the current feature value onto a historical label a leak?
  A: The current value reflects events AFTER T that the model won't have at serving
     time for that prediction — so training on it teaches the model from the future.
- Q: Name two ways online/offline parity breaks.
  A: Any two: online defaults a missing feature to 0 while offline drops the row;
     different units (s vs ms); the online value is staler than training assumed;
     two code paths compute "the same" feature differently. Fix: define the
     transformation and default ONCE, and monitor the online distribution vs train.
- Q: What's in the online store vs the offline store?
  A: Online = latest value per entity in a low-latency KV (Redis/DynamoDB) for ~ms
     serving reads. Offline = full history in a warehouse/columnar store for
     point-in-time joins to build training sets.

## Day 07 — LLM Inference & Serving
- Q: Contrast prefill and decode — the phase, bottleneck, and cost driver of each.
  A: PREFILL pushes the whole prompt through in one parallel pass to make the first
     token → COMPUTE-bound, cost ~ prompt_len. DECODE emits one token at a time
     autoregressively, reading all weights+KV each step → MEMORY-BANDWIDTH-bound,
     cost ~ output_len.
- Q: Why does the KV cache — not FLOPs — cap how many requests you can serve at once?
  A: To avoid recomputing attention over the prefix each step, you cache K/V for
     every token. That cache grows O(seq_len) per request and lives in scarce GPU
     HBM, so concurrency ≈ (GPU mem − weights) / (KV bytes/token · seq_len).
- Q: Why does continuous (in-flight) batching beat static batching on both throughput and tail latency?
  A: Static frees a batch slot only when its LONGEST sequence finishes → short
     requests idle in occupied slots (head-of-line blocking, wasted padding).
     Continuous schedules per token: evict finished, admit waiting into freed slots
     every step → GPU never idles, no request waits behind a long neighbor.
- Q: TTFT vs TPOT — what does each measure, and which SLO for which use case?
  A: TTFT = Time To First Token (dominated by prefill+queueing) — chat/agents live
     on it. TPOT = Time Per Output Token (decode cadence) — sets perceived streaming
     speed. Chat optimizes TTFT; batch/offline jobs optimize throughput/cost-per-token.
- Q: Why does batching give a big throughput win for so little per-token latency cost?
  A: Decode is bandwidth-bound: you pay to read the weights once per step regardless
     of batch size, so running 32 sequences in the same step is nearly free per
     token. Keeping the batch full is the primary lever on cost-per-token.
- Q: What do quantization and speculative decoding each buy you at serving time?
  A: Quantization (INT8/FP8) shrinks weights+KV → faster bandwidth-bound decode AND
     more KV budget → bigger batches → higher throughput (small accuracy hit).
     Speculative decoding: a cheap draft model proposes k tokens, the big model
     VERIFIES them in one parallel pass → collapses serial decode steps, lower TPOT,
     identical output.

## Day 07c — Semantic Caching
- Q: What does a semantic cache key on, and what does that buy over an exact cache?
  A: The query EMBEDDING, not the exact string. Paraphrases of one question ("refund
     policy" / "how do refunds work") are near in vector space, so they HIT one
     cached response — the biggest cost-per-query lever for repetitive-question
     products, where exact-string hit rates are ~0.
- Q: What does the similarity threshold trade, and what's the classic failure?
  A: Hit rate vs correctness. Too LOW serves a cached answer to a merely-similar
     query — the FALSE HIT ("capital of Germany" getting France's answer, worse
     than a miss); too HIGH kills the hit rate. Tune it on a labeled set measuring
     cache precision and hit rate; err high.
- Q: Why must the cache key include scope, and what can't you cache across users?
  A: Otherwise user B's query hits user A's personalized/permission-scoped answer —
     a permission leak (Day 05). Include the tenant/user scope in the key; cache
     only the shared, non-personalized layer.
- Q: How does a cached answer go stale, and how do you handle it?
  A: The grounding knowledge changes (Day 05 freshness). Use a TTL to age entries
     out AND event-driven invalidation — drop cached answers whose source chunks
     changed (tie the entry to the chunks it cited).
- Q: How does semantic caching relate to prompt/KV caching?
  A: Complementary. Semantic caching caches the whole RESPONSE by meaning; prompt/
     KV caching (Day 07/15) reuses the model's work on a shared prefix a layer down.
     Stack cheapest-first: exact → semantic → generate.
