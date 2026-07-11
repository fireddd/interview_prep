# Recall — Phase 1: AI Systems Foundations

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track ai_systems/phase1_foundations`.

## Day 01 — The ML / AI Systems Design Frame
- Q: What single habit separates a strong AI-systems answer from an average one?
  A: Answering "how do you know it's good?" with a concrete METRIC (Recall@k,
     NDCG, faithfulness) AND an eval loop (golden set + A/B). A design with no
     eval story reads as never-shipped.
- Q: Which four layers does the AI-systems frame ADD on top of a plain HLD answer?
  A: data/labels, an offline pipeline (ingest→embed→index→train), an online
     funnel (candidate-gen→rank→generate/guardrails), and — above all — an
     EVALUATION loop. Plain HLD covers QPS/latency/consistency; these are extra.
- Q: The online path is a funnel — what are its three stages and each stage's job?
  A: Candidate generation (cheap, high-recall) → ranking (expensive, precise) →
     generation/policy/guardrails. Give each a latency slice; end-to-end p99 ≈
     the SUM of the critical-path stages.
- Q: What's the classic self-catch when budgeting an AI serving path's latency?
  A: Don't run the expensive stage (rerank / LLM) over the WHOLE recall set —
     only over the top-k. Reranking all 5000 retrieved docs blows a 300ms budget;
     reranking the top-50 fits it.
- Q: Name the AI-specific failure tails an interviewer steers the deep-dive toward.
  A: long-tail/OOD query (retrieval junk), STALE INDEX (fresh content missing),
     HALLUCINATION (ungrounded answer), PERMISSION LEAK (ACL at query time), and
     feedback loops (model trains on its own biased outputs).
- Q: Why insist "product metric ≠ model metric," and why "log what you serve"?
  A: Recall@k can rise while task success / deflection doesn't — name both and
     the gap. Logging served features + retrieved context + outputs gives you
     future training data and defends against training-serving skew.

## Day 02 — Embeddings & Vector Search (ANN)
- Q: What does an embedding actually DO, and how does that turn search into geometry?
  A: A model folds SEMANTICS into a dense vector so "close in meaning" == "close
     in space." Once every item is a point in R^d, search becomes nearest-neighbor
     lookup.
- Q: Why doesn't exact kNN scale, and what does ANN trade to beat it?
  A: Exact kNN scans all N vectors of dim d → O(N·d) per query, linear in the
     corpus (hopeless at 1e9). ANN buys SUBLINEAR search by giving up exactness
     (recall < 1.0).
- Q: How does IVF search, and what is its one recall/latency knob?
  A: Cluster the corpus into K centroids; file each vector under its nearest.
     At query time probe only the `nprobe` nearest centroids' posting lists.
     nprobe=K reproduces brute force exactly (recall 1.0); small nprobe is fast
     but misses neighbors in unprobed clusters.
- Q: How does HNSW find neighbors, its complexity and knob — and its cost vs IVF?
  A: A multi-layer proximity graph you greedily walk toward the query, descending
     layers like a skip list in metric space — ~O(log N). Knob is efSearch. Best
     recall-at-latency but the graph eats MEMORY; IVF is leaner and pairs with
     quantization for billion-scale.
- Q: What is quantization, and why is it "orthogonal" to IVF/HNSW?
  A: A MEMORY-vs-recall lever: scalar (float32→int8, 4x, tiny loss) or Product
     Quantization (sub-vector codebook ids, 10-30x). It shrinks storage, not the
     search structure — IVF+PQ is the classic billion-scale combo.
- Q: Why must you quote recall alongside latency, and why must the metric match training?
  A: An index can be arbitrarily fast at terrible recall, so latency alone is
     meaningless — the honest unit is "p99 8ms @ recall@10=0.96." The metric
     (cosine/dot/L2) must match how the embeddings were TRAINED; on L2-normalized
     vectors all three rank identically, but a mismatch silently wrecks recall.

## Day 02b — How an LLM Works Under the Hood (tokens, attention, decoding)
- Q: State the whole mechanism in one breath: prompt -> next token.
  A: TOKENIZE text to integer ids -> EMBED each id to a vector -> ADD a
     positional signal -> run TRANSFORMER BLOCKS -> project the LAST position to
     one LOGIT per vocab token -> softmax -> SAMPLE a token -> append it and
     repeat. That repeat is AUTOREGRESSION.
- Q: What does self-attention compute, and why is it the only cross-token mechanism?
  A: For each token it computes softmax(query . key / sqrt(d)) over the earlier
     tokens — a probability distribution saying "how much do I read from each?"
     — then takes the weighted average of those tokens' VALUE vectors. It is the
     ONLY place tokens exchange information; everything else (FFN, norm) is
     per-position. This is why "context window" and "lost in the middle" are real.
- Q: What does the causal mask do, and what does it enable at serving time?
  A: A position may attend only to itself and earlier tokens, never the future.
     That's what makes generation left-to-right AND lets PREFILL run the whole
     prompt in one parallel pass (every position's inputs already exist).
- Q: Why is positional encoding load-bearing (not optional)?
  A: Attention is a permutation-invariant average — without a position signal
     "the cat sat" and "sat cat the" are identical to the model. Position is
     injected by adding a (e.g. sinusoidal) encoding to each token embedding.
- Q: Why does the KV cache exist, and what systems fact falls out of it?
  A: A token's KEY and VALUE depend only on its own hidden state, not on the
     query, so they never change — cache them and each decode step computes K/V
     for only the NEW token. The cache grows O(seq_len) per request in scarce GPU
     memory, which is why serving concurrency is bounded by MEMORY, not FLOPs
     (Day 07). Cached decode is bit-identical to full recompute.
- Q: How do logits become the next token, and why can the same prompt vary?
  A: softmax(logits) is the next-token distribution; a SAMPLER picks from it —
     greedy (argmax, deterministic), TEMPERATURE (T->0 = greedy, larger = more
     random), top-k/top-p (cap the tail). Non-zero temperature is exactly why
     "same prompt, different answer" happens, and why eval (Day 08) must pin or
     account for it.
- Q: Why are cost and latency "per token," and what stays out of scope here?
  A: Decode is serial — token t+1 can't start until token t exists — so you pay
     per output token (Day 07 prefill-vs-decode, Day 15 cost). Out of scope:
     training internals (backprop, the loss). This is the FORWARD pass, the part
     that runs at serving time and drives the systems.

## Day 02c — HNSW: the graph vector index
- Q: How does HNSW turn nearest-neighbor search into a graph walk?
  A: Every vector is a node linked to near neighbors; from an entry node you
     greedily hop to whichever neighbor is closest to the query until none
     improves. On a good proximity graph that reaches the true neighborhood in
     ~O(log N) hops instead of scanning all N (Day 02's exact kNN).
- Q: What is the HIERARCHY (layers) for?
  A: A single flat greedy walk can get stuck in a local minimum far from the
     query. Stacking layers (sparse long-range links at top, dense short-range at
     the bottom, like a skip list in metric space) lets the search jump coarsely
     across the space, then refine — coarse-to-fine — so it doesn't get trapped.
- Q: What is efSearch, and what does it trade?
  A: The layer-0 beam width. Small ef = fast, narrow, lower recall; large ef =
     more distance computations, higher recall. It is HNSW's recall<->latency
     dial — the analog of IVF's `nprobe` — and quoting recall WITHOUT its cost is
     meaningless ("recall@10=0.97 at ~320 comps").
- Q: HNSW vs IVF — when each?
  A: HNSW (graph) usually wins recall-at-latency and supports incremental insert,
     but the edges cost MEMORY and deletes are awkward (tombstone + reinsert).
     IVF (clusters + nprobe) is leaner and pairs with Product Quantization for
     billion-scale on a budget, at lower recall per latency and needing a
     training step. HNSW when RAM allows and latency matters; IVF(+PQ) when the
     corpus is huge and memory/$ binds.
- Q: Why is level assignment random, and what shape does it take?
  A: Each node's height comes from a geometric distribution (most nodes live only
     at layer 0; a few reach high layers as long-range express lanes). No global
     rebalance runs — inserts are local, which keeps the structure cheap to build
     incrementally.

## Day 02d — Vector Databases (the system around the index)
- Q: What does a vector DATABASE add on top of a raw ANN index?
  A: Metadata + filtering (filtered ANN), CRUD/upsert, persistence/recovery,
     sharding + replication, and freshness/consistency. The index (IVF/HNSW)
     answers "nearest q"; the database makes it an operable system.
- Q: What is filtered ANN, and why is post-filter risky?
  A: "Nearest vectors that ALSO match a metadata predicate." POST-filter (search
     then drop non-matching) UNDER-FILLS — returns < k — when the predicate is
     selective; PRE-filter (restrict to matches, then search) is correct but loses
     the ANN speedup on non-selective filters. Production uses FILTER-AWARE
     single-stage traversal, picking the strategy by the filter's selectivity.
- Q: For an ACL filter, which strategy is mandatory?
  A: PRE-filter (or single-stage filter-aware) — never post-filter. An ACL leak is
     a SECURITY incident (Day 05): a forbidden vector must never reach the ranked
     results or logs, so exclude it BEFORE search.
- Q: How does search work once the corpus is sharded?
  A: SCATTER-GATHER: the query fans out to every shard, each returns its LOCAL
     top-k (not k/S), and a coordinator merges/re-ranks into the global top-k.
     Replicas add QPS/HA. It matches a single index only if each shard's recall
     (efSearch/nprobe) is high enough.
- Q: pgvector vs a dedicated vector DB — when each?
  A: pgvector = vectors as a Postgres column (SQL filters, JOINs, transactions,
     one system) — great at moderate scale. Dedicated (Pinecone/Milvus/Qdrant/
     Weaviate) = purpose-built horizontal sharding + filtered-ANN + billions of
     vectors, at the cost of running another system. Start with pgvector if
     Postgres is there; go dedicated when scale/QPS/filtered-ANN forces it.
