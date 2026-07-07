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
