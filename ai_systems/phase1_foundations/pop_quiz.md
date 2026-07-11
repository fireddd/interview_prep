# Pop Quiz — AI Systems, Phase 1: Foundations

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech ai_systems_foundations`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## The ML / AI Systems Design Frame — `day_01_ml_systems_design_frame.py`
1. What single habit separates a strong AI-systems answer from an average one?
2. Which four layers does the AI-systems frame ADD on top of a plain HLD answer?
3. The online path is a funnel — name its three stages and each stage's job.
4. To first order, how does end-to-end p99 relate to the stages, and why "critical path" rather than "all stages"?
5. What is the classic self-catch when budgeting an AI serving path's latency, and which knob fixes it?
6. Why insist "product metric != model metric," and what does "log what you serve" buy you?
7. Name the AI-specific failure tails an interviewer steers the deep-dive toward.

## Embeddings & Vector Search (ANN) — `day_02_embeddings_and_vector_search.py`
1. What does an embedding actually DO, and how does that turn search into geometry?
2. Why doesn't exact kNN scale, and what does ANN trade to beat it?
3. How does IVF search, and what is its one recall/latency knob?
4. Why does nprobe == K reproduce brute force exactly (recall 1.0)?
5. How does HNSW find neighbors — its complexity, its knob, and its cost versus IVF?
6. What is quantization, and why is it called "orthogonal" to IVF/HNSW?
7. Why must you quote recall@k alongside latency, and why must the metric match training?
8. cosine vs dot vs L2 — what does each measure, and when do they rank identically?

## How an LLM Works Under the Hood — `day_02b_how_an_llm_works_under_the_hood.py`
1. State the whole mechanism in one breath: prompt in, next token out.
2. What does self-attention compute, and why is it the ONLY mechanism that mixes tokens?
3. What does the causal mask do, and what two things does it enable (generation order + prefill)?
4. Why is positional encoding load-bearing rather than optional?
5. Why can Keys and Values be cached (the KV cache) but the Query is recomputed each step — and what systems fact falls out of it?
6. How do logits become the next token, and why can the same prompt give a different answer?
7. Why are LLM cost and latency "per output token," and what is deliberately left out of scope here?

## HNSW: the Graph Vector Index — `day_02c_hnsw_vector_index.py`
1. How does HNSW turn nearest-neighbor search into a graph walk, and roughly how many hops?
2. What is the hierarchy (layers) for — what failure of a flat proximity graph does it fix?
3. What is efSearch, what does it trade, and which IVF knob is it the analog of?
4. Why is "recall@10 = 0.97" meaningless on its own?
5. HNSW vs IVF(+PQ) — the tradeoff, and when you pick each.
6. How are node levels assigned, and why does that keep inserts cheap?

## Vector Databases — `day_02d_vector_databases.py`
1. What does a vector DATABASE add on top of a raw ANN index (name three)?
2. What is filtered ANN, and why does POST-filter under-fill?
3. Why is PRE-filter always correct, and when is it a bad idea anyway?
4. What's the production answer that gets both ANN speed and k correct results?
5. For an ACL filter, which strategy is mandatory and why?
6. How does search work once the corpus is sharded, and what must each shard return?
7. pgvector vs a dedicated vector DB — when each?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The ML / AI Systems Design Frame
1. Answering "how do you know it's good?" with a concrete METRIC (Recall@k, NDCG,
   faithfulness) AND an eval loop (golden set + A/B). A design with no eval story
   reads as never-shipped — you can't detect a regression or bound hallucination
   without one.
2. DATA/LABELS (where training signal comes from), an OFFLINE pipeline
   (ingest -> embed -> index -> train), an ONLINE funnel (candidate-gen -> rank ->
   generate/guardrails), and — above all — an EVALUATION loop. Plain HLD already
   covers QPS/latency/consistency; these four are the AI-specific additions.
3. CANDIDATE GENERATION (cheap, high-recall — narrow N to a shortlist) -> RANKING
   (expensive, precise — reorder the shortlist) -> GENERATION / POLICY / GUARDRAILS
   (produce the answer, apply safety). Each gets a latency slice.
4. End-to-end p99 is (to first order) the SUM of the p99s of the stages ON THE
   CRITICAL PATH — the sequential dependency chain the request must traverse.
   Work off the critical path (async prefetch, un-awaited parallel branches) does
   not add to it, so you sum only the blocking chain.
5. Don't run the expensive stage (rerank / LLM) over the WHOLE recall set — only
   over the TOP-K. The knob is k: reranking all 5000 retrieved docs blows a 300 ms
   budget; reranking the top-50 fits it. Rerank cost ~ per_pair_ms * n_pairs, so
   the number of pairs you feed the reranker is the lever.
6. Recall@k can rise while task success / deflection doesn't — name both metrics
   and the gap between them, or you sound like you optimized the proxy. "Log what
   you serve" (features + retrieved context + outputs) gives you future training
   data and defends against training-serving skew.
7. LONG-TAIL / out-of-distribution query (retrieval returns junk), STALE INDEX
   (fresh content missing), HALLUCINATION (answer not grounded in retrieved
   context), PERMISSION LEAK (surfacing a doc the user can't see — ACL at query
   time), and FEEDBACK LOOPS (the model trains on its own biased outputs).

## Embeddings & Vector Search (ANN)
1. A model folds SEMANTICS into a dense vector so "close in meaning" == "close in
   space." Once every item is a point in R^d, search becomes nearest-neighbor
   lookup by a similarity metric.
2. Exact kNN scans all N vectors of dim d -> O(N*d) per query, linear in the
   corpus (hopeless at 1e9). ANN buys SUBLINEAR search by giving up EXACTNESS
   (recall < 1.0).
3. BUILD: cluster the corpus into K centroids (k-means); file each vector under
   its nearest centroid's posting list. QUERY: rank centroids by similarity to
   the query, probe only the `nprobe` nearest lists, run exact kNN over that
   union. The one knob is `nprobe`: nprobe = K reproduces brute force (recall 1.0,
   no speedup); small nprobe is fast but misses neighbors in unprobed clusters.
4. nprobe = K probes EVERY posting list, so the union of probed lists is the whole
   corpus — IVF then runs exact kNN over all N and matches the brute-force oracle
   byte-for-byte (given a single canonical tie-break). There is no speedup at
   nprobe = K; it is the exact baseline.
5. A multi-layer proximity graph you greedily walk toward the query, descending
   layers like a skip list in metric space — ~O(log N). Its knob is efSearch
   (candidate list width): larger ef => higher recall, more hops, more latency.
   HNSW usually wins recall-at-latency, but the graph eats MEMORY (many edges per
   node); IVF is leaner and pairs with quantization for billion-scale.
6. A MEMORY-vs-recall lever: scalar quantization (float32 -> int8, ~4x smaller,
   tiny loss) or Product Quantization (split into sub-vectors, store codebook ids,
   10-30x smaller). It shrinks STORAGE, not the search structure, so it composes
   with either index — hence "orthogonal." IVF+PQ is the classic billion-scale
   combo.
7. An index can be arbitrarily FAST at terrible recall, so latency alone is
   meaningless — the honest unit is a tuple, "p99 8ms @ recall@10 = 0.96." The
   metric (cosine/dot/L2) must match how the embeddings were TRAINED; a mismatch
   (e.g. cosine on dot-product embeddings) silently wrecks recall.
8. cosine = (a.b)/(|a||b|) measures ANGLE only, ignoring magnitude — the default
   for text embeddings, range [-1, 1], higher = closer. dot = a.b measures angle
   AND magnitude. L2 = |a-b| is straight-line distance, LOWER = closer. On
   L2-normalized vectors all three rank identically (cosine == dot == negated L2).

## How an LLM Works Under the Hood
1. TOKENIZE text into integer ids -> look each id up in an EMBEDDING table ->
   ADD a positional signal -> run a stack of TRANSFORMER BLOCKS -> project the
   LAST position's vector to one LOGIT per vocab token -> softmax to a
   distribution -> SAMPLE a token -> append it and repeat. That repeat is
   AUTOREGRESSION.
2. For each token it computes softmax(query . key / sqrt(d)) over the earlier
   tokens — a probability distribution over "how much do I read from each?" —
   then returns the weighted average of those tokens' VALUE vectors. It is the
   only place tokens exchange information; the FFN and layernorm act per-position.
   This is why "context window" and "lost in the middle" are real.
3. It forbids a position from attending to any FUTURE token (j > t). That makes
   generation strictly LEFT-TO-RIGHT (you predict t+1 from 0..t only) AND lets
   PREFILL push the whole prompt through in ONE parallel pass, since every
   position's inputs already exist. (Two consequences of the same mask.)
4. Attention is a permutation-invariant weighted average, so with no position
   signal "the cat sat" and "sat cat the" are identical to the model. A
   positional encoding (e.g. sinusoidal) added to each embedding injects order.
5. K and V for a token depend ONLY on that token's own hidden state, not on which
   query is asking, so they never change and can be cached and reused every future
   step; the QUERY is the current token asking "what should I read?", so it is
   recomputed. The cache grows O(seq_len) per request in scarce GPU memory, which
   is why serving concurrency is bounded by MEMORY, not FLOPs (Day 07) — and
   cached decode is bit-identical to full recompute.
6. softmax(logits) is the next-token distribution; a SAMPLER picks from it —
   greedy (argmax, deterministic), TEMPERATURE (divide logits by T before softmax:
   T -> 0 is greedy, larger T is more random), top-k / top-p (cap the tail).
   Because sampling draws from a distribution, a non-zero temperature means the
   same prompt can yield different tokens — which eval (Day 08) must pin or account
   for.
7. Decode is SERIAL — token t+1 cannot begin until token t exists — so you pay per
   output token (Day 07 prefill-vs-decode, Day 15 cost). Left out of scope:
   TRAINING internals (backprop, the loss, how the weights were learned). This is
   the forward pass — the part that runs at serving time and drives the systems.

## HNSW: the Graph Vector Index
1. Each vector is a node linked to near neighbors; from an entry node you greedily
   hop to whichever neighbor is closest to the query until none improves. On a good
   proximity graph that reaches the true neighborhood in ~O(log N) hops instead of
   scanning all N vectors (Day 02's exact kNN).
2. A single flat greedy walk can get STUCK in a local minimum far from the query.
   The layers (sparse long-range links at the top, dense short-range at the bottom
   — a skip list in metric space) let the search jump coarsely across the space,
   then refine coarse-to-fine, so it doesn't get trapped. Only layer 0 holds every
   node and does the careful ef-width search.
3. efSearch is the layer-0 BEAM WIDTH. Small ef = fast, narrow, lower recall; large
   ef = more distance computations (latency), higher recall. It is the
   recall<->latency dial, and the direct analog of IVF's `nprobe`.
4. An index can be arbitrarily FAST at terrible recall, so recall alone hides the
   cost — you must quote it WITH the work/latency: "recall@10=0.97 at ~320 distance
   comps" (or a p99 latency at a concurrency level).
5. HNSW (graph): usually the best recall-at-latency, supports incremental insert —
   but the edges cost MEMORY and deletes are awkward (tombstone + reinsert). IVF+PQ
   (clusters + quantization): far leaner memory, scales to billions on a budget,
   simpler deletes — but lower recall per latency and needs a training step. Pick
   HNSW when RAM allows and latency matters; IVF(+PQ) when the corpus is huge and
   memory/$ is the binding constraint.
6. Each node's height is drawn from a GEOMETRIC distribution (most nodes live only
   at layer 0; a few reach high layers as long-range express lanes). There is no
   global rebalance — a new node just links to its M nearest neighbors per layer —
   so the index is cheap to build incrementally.

## Vector Databases
1. Metadata + FILTERING (filtered ANN), CRUD/UPSERT, PERSISTENCE/recovery,
   SHARDING + replication, and FRESHNESS/consistency. (Any three.) The index only
   answers "nearest q"; the database wraps it into an operable system.
2. Filtered ANN = "nearest vectors that ALSO satisfy a metadata predicate."
   POST-filter runs ANN for a fixed top-N then drops non-matching results; if the
   predicate is SELECTIVE, almost all N are dropped and you return fewer than k
   (or zero). Over-fetching a bigger N helps but is a guess.
3. PRE-filter restricts to the matching set FIRST, then searches only those, so it
   always returns k correct matches (if k exist). It's bad when the filter is
   NON-selective (matches most of the corpus) and done by brute force — you pay
   O(matches) and lose the ANN speedup.
4. FILTER-AWARE / single-stage traversal: the index walk itself skips vectors
   failing the predicate (filtered HNSW, or IVF lists intersected with an
   attribute bitmap). You choose pre/post/single-stage by the filter's selectivity.
5. PRE-filter (or single-stage filter-aware) — never post-filter. An ACL leak is a
   SECURITY incident (Day 05): a forbidden vector must never enter the ranked
   results or logs, so it must be excluded BEFORE search, not dropped after.
6. SCATTER-GATHER: the query fans out to every shard; each returns its LOCAL top-k
   (not k/S — "nearest" is global), and a coordinator merges/re-ranks the S*k
   candidates into the global top-k. Replicas add QPS/HA.
7. pgvector = vectors as a Postgres column (SQL filters, JOINs, transactions, one
   system to run) — great at moderate/single-node scale. Dedicated (Pinecone/
   Milvus/Qdrant/Weaviate) = purpose-built horizontal sharding, high recall-at-
   scale, filtered-ANN, billions of vectors — at the cost of another system and
   its own consistency model. Start with pgvector if Postgres is already there;
   go dedicated when scale, QPS, or filtered-ANN performance forces it.
