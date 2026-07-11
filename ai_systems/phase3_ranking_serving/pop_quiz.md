# Pop Quiz — AI Systems, Phase 3: Ranking & Serving

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech ranking_serving`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Recommendation & Ranking — `day_06_recommendation_and_ranking.py`
1. What is the multi-stage ranking funnel, and why does it exist?
2. Name the three stages, and for each: input size, output size, and goal.
3. How does the two-tower model make retrieval over the whole corpus tractable?
4. Why use DIFFERENT models for retrieval and ranking instead of one? What does the two-tower factorization give up?
5. Which metric judges retrieval vs ranking, and why the split?
6. Define DCG@k and NDCG@k, and why NDCG is normalized. What does NDCG = 1.0 mean?
7. What is training-serving skew, why does it flop online, and what's the fix?

## Feature Stores — `day_06b_feature_stores.py`
1. Why does a feature store exist — what bug is it built to prevent?
2. What is point-in-time correctness, and what goes wrong without it?
3. Why is joining a feature's CURRENT value onto a historical label a leak?
4. Name two ways online/offline parity breaks (training-serving skew).
5. What lives in the online store vs the offline store?

## LLM Inference & Serving — `day_07_llm_inference_serving.py`
1. Contrast prefill and decode: the phase, the bottleneck, and the cost driver of each.
2. Why does the KV cache — not FLOPs — cap how many requests you can serve at once? State the concurrency formula.
3. Quantization halves KV bytes/token — what happens to max concurrency and why?
4. Define TTFT, TPOT, and E2E latency, and give the formula for E2E from TTFT and TPOT.
5. Which latency SLO does a chat/agent product optimize, and which metric does an offline batch job optimize instead?
6. Why does continuous (in-flight) batching beat static batching on both throughput and tail latency?
7. Why does batching give a big throughput win for so little per-token latency cost?
8. What do quantization and speculative decoding each buy you at serving time?

## Semantic Caching — `day_07c_semantic_caching.py`
1. What does a semantic cache key on, and what does that buy over an exact-string cache?
2. What does the similarity threshold trade off, and what is the classic false-hit?
3. Why must the cache key include the tenant/user scope?
4. Name two ways a cached answer goes stale and how you handle each.
5. How does semantic caching relate to prompt/KV caching (Day 07/15)?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Recommendation & Ranking
1. You can't run a heavy model on 100M items per request, so you chain models:
   candidate generation (cheap, high-recall, millions→thousands) → ranking
   (expensive, precise, thousands→tens) → re-rank/policy. Recall-cheap first,
   precision-expensive last, so total compute stays bounded while quality stays
   high. It's the industry answer everywhere (feed, ads, search, recsys).
2. STAGE 1 CANDIDATE GENERATION: input = whole corpus (millions); output = a few
   hundred/thousand; goal = HIGH RECALL (don't miss anything good), cheap models
   + ANN index. STAGE 2 RANKING: input = the hundreds of candidates; output = the
   top tens, ordered; goal = PRECISE ORDERING with an expensive cross-feature
   model. STAGE 3 RE-RANK/POLICY: diversity, dedup, freshness, business rules,
   ads blending — cheap and rule-y.
3. A USER TOWER maps (user, context)→u; an ITEM TOWER maps item→v; score = u·v.
   Because the item tower doesn't depend on the user, every item vector is
   PRECOMPUTED OFFLINE into an ANN index. At request time you embed the user
   ONCE and do a sub-linear top-N nearest-neighbor lookup over the whole corpus.
4. Retrieval must score the WHOLE corpus, so it must FACTORIZE — the two-tower
   dot product allows NO user×item cross features (that's the price). Ranking
   sees only a few hundred candidates, so it can afford rich cross features and a
   heavy non-factorizable model, which is where fine ordering is won. Different
   objectives, different constraints → different models on purpose.
5. Retrieval → Recall@k (did the good stuff SURVIVE the funnel? — coverage, not
   order). Ranking → NDCG@k / MRR (are the top few in exactly the right ORDER?).
   Different jobs, different metrics.
6. DCG@k = Σ rel_i / log2(i+1) (i 1-indexed) — a graded, position-discounted sum.
   NDCG@k = DCG@k / IDCG@k, where IDCG is the DCG of the ideal
   relevance-sorted-descending order. Normalized to [0,1] so it's comparable
   across queries; NDCG = 1.0 means the ordering is the best possible for that
   query.
7. Train-time and serve-time features silently diverge (e.g. "age at label time"
   vs "age now", a stale vocab, a feature defaulted to 0 online). Offline NDCG
   looks great, online tanks. Fix: LOG THE EXACT FEATURE VECTOR YOU SCORED WITH
   at serve time and train on those logged features.

## Feature Stores
1. To prevent TRAINING-SERVING SKEW — features computed differently (or with different freshness/defaults) offline for training vs online for serving. A feature store defines a feature ONCE and materializes it to both an offline table and an online store, so the same value is used in both places.
2. To build a training row for a label at time T, each feature must be joined AS OF T (its latest value with event_time ≤ T) — what was known at prediction time. Without it you leak future info: offline metrics inflate and the model collapses in production.
3. The current value reflects events AFTER T that the model won't have at serving time for that prediction, so training on it teaches the model from the future.
4. Any two: online defaults a missing feature to 0 while offline drops the row; different units (s vs ms); the online value is staler than training assumed; two separate code paths compute "the same" feature differently.
5. Online store: latest value per entity in a low-latency KV (Redis/DynamoDB) for ~ms serving reads. Offline store: full history in a warehouse/columnar store for point-in-time joins to build training sets.

## LLM Inference & Serving
1. PREFILL pushes the whole prompt through in ONE parallel pass to make the first
   token → COMPUTE-bound (FLOP-limited), cost ~ prompt_len. DECODE emits one
   token at a time autoregressively, each step reading all weights + KV from HBM
   to produce a single token → MEMORY-BANDWIDTH-bound, cost ~ output_len. The two
   phases stress different hardware (hence separate scheduling / disaggregation).
2. To avoid recomputing attention over the prefix each decode step, you cache K/V
   for every token. That cache grows O(seq_len) PER request and lives in scarce
   GPU HBM, dominating memory once a few long sequences are in flight. So
   concurrency ≈ (GPU mem − weights) / (KV bytes/token · seq_len) — memory binds
   before FLOPs do.
3. It roughly DOUBLES max concurrency: the per-sequence KV footprint
   (kv_bytes/token · seq_len) is halved, so the same free HBM holds ~2× as many
   sequences. That bigger KV budget is exactly why quantization raises throughput
   (bigger batches per step), for a small accuracy hit.
4. TTFT = Time To First Token (dominated by prefill + queueing) — how soon the
   user sees anything. TPOT = Time Per Output Token (decode cadence) — perceived
   streaming speed. E2E = TTFT + (output_tokens − 1) · TPOT (+ queueing): the
   first token is TTFT, each remaining token adds one TPOT.
5. Chat/agents optimize TTFT (with TPOT for streaming feel) — a human is waiting.
   An offline/batch job has no human waiting, so it optimizes THROUGHPUT /
   cost-per-token instead (keep the batch full), accepting worse per-request
   latency. Latency and throughput fight.
6. Static frees a batch slot only when its LONGEST sequence finishes → short
   requests idle in occupied slots (head-of-line blocking, wasted padding), and
   new arrivals wait for the batch to drain. Continuous (in-flight) batching
   schedules per token: evict finished sequences, admit waiting ones into freed
   slots every step (up to max batch AND the KV budget) → the GPU never idles and
   no request waits behind a long neighbor. This is what vLLM/TGI/TensorRT-LLM do.
7. Decode is bandwidth-bound: you pay to read the weights ONCE per step
   regardless of batch size, so running 32 sequences in the same step is nearly
   free per token. Amortizing that fixed weight-read over more tokens is the
   primary lever on cost-per-token — keeping the batch full is the whole game.
8. QUANTIZATION (INT8/FP8) shrinks weights + KV → faster bandwidth-bound decode
   AND more KV budget → bigger batches → higher throughput (small accuracy hit).
   SPECULATIVE DECODING: a cheap draft model proposes k tokens, the big model
   VERIFIES them in ONE parallel pass → collapses serial decode steps, lowering
   TPOT with identical output.

## Semantic Caching
1. The query EMBEDDING, not the exact string. NL queries are phrased a thousand ways for one answer, so exact-string hit rates are ~0; embedding keys let paraphrases (near in vector space) HIT one cached response — the biggest cost-per-query lever for repetitive-question products.
2. Hit rate vs correctness. Too LOW a threshold serves a cached answer to a merely-similar query — the false hit ("capital of Germany" getting France's answer, worse than a miss); too HIGH kills the hit rate. Tune on a labeled set measuring cache precision + hit rate; err high, and re-validate hits in risky domains.
3. Otherwise user B's query hits user A's personalized/permission-scoped cached answer — a permission leak (Day 05). Put the tenant/user scope in the key and cache only the shared, non-personalized layer.
4. TTL expiry (age entries out) and event-driven invalidation (drop cached answers whose grounding chunks changed — tie the entry to the chunks it cited, Day 05 freshness).
5. Complementary. Semantic caching caches the whole RESPONSE by meaning; prompt/KV caching reuses the model's work on a shared prefix a layer down. Stack cheapest-first: exact → semantic → generate.
