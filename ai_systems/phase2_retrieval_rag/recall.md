# Recall — Phase 2: Retrieval & RAG

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track ai_systems/phase2_retrieval_rag`.

## Day 03 — RAG Architecture End-to-End
- Q: Why does RAG beat fine-tuning for a knowledge base, and when do you fine-tune instead?
  A: RAG gives freshness (add a doc → answerable now), attribution (cite the
     chunk), access control (filter by permission), and low cost (no retrain).
     Fine-tune only to change STYLE/FORMAT/SKILL — not to add FACTS.
- Q: Walk the RAG pipeline — the offline half and the online half.
  A: Offline: chunk → embed → vector index. Online: embed query → retrieve N
     high-recall → rerank to top-k → fit context budget → grounded generate with
     citations (refuse if support weak).
- Q: Why is chunking called the most underrated lever, and what's the sweet spot?
  A: Too big dilutes the embedding and wastes context; too small loses context
     and splits an answer across chunks. ~200-500 tokens with ~10-20% OVERLAP
     (structure-aware) so a fact spanning a boundary survives.
- Q: Why not just retrieve a large k of chunks — why retrieve N high but pass a small top-k?
  A: More context isn't free: cost, latency, and "lost in the middle" (LLMs
     under-attend to the middle of long contexts). Retrieve N for recall, rerank,
     then pass a SMALL precise top-k.
- Q: What is the anti-hallucination contract, and why does a grounded "I don't know" win?
  A: Instruct the model to answer ONLY from context and REFUSE when support is
     weak. A grounded refusal beats a confident wrong answer, and it's exactly
     what faithfulness (Day 8) measures.
- Q: Name the RAG failure modes you should raise unprompted.
  A: retrieval miss (no relevant chunk → model guesses), stale index (Day 5),
     conflicting chunks, context-window overflow, and a citation that doesn't
     actually support the claim.

## Day 04 — Hybrid Retrieval & Reranking
- Q: What is each retrieval paradigm's blind spot — lexical vs dense?
  A: BM25 (lexical) matches exact TOKENS (rare codes, names, jargon) but is blind
     to synonyms/paraphrase. Dense matches MEANING (synonyms) but misses rare
     exact tokens the encoder never learned. Each covers the other's blind spot.
- Q: Why fuse with RRF instead of just adding BM25 and cosine scores?
  A: BM25 and cosine scores live on different, non-comparable scales — you can't
     add them. RRF fuses by RANK: fused(d)=Σ 1/(K+rank), K≈60. Scale-free, no
     normalization, no tuning.
- Q: Why rerank with a cross-encoder, and why only on the top-N?
  A: A cross-encoder scores query+doc JOINTLY — far more precise but too
     expensive to run corpus-wide. Retrieval optimizes recall cheaply; the
     cross-encoder runs only on the fused shortlist (the recall→precision handoff).
- Q: What does MMR fix, and what does it trade off to do it?
  A: The top-k can be near-duplicates. MMR trades a little relevance for
     DIVERSITY: pick next doc maximizing λ·relevance − (1−λ)·max_sim_to_picked,
     filling the context with complementary chunks, not five paraphrases.
- Q: State the full production hybrid retrieval order of operations.
  A: BM25 + dense → RRF fusion → cross-encoder rerank → MMR → top-k. Naming this
     stack unprompted is the senior signal.

## Day 05 — Permissions, Freshness & Incremental Indexing
- Q: Contrast pre-filter vs post-filter for ACLs, and why is post-filter risky?
  A: Pre-filter (filter-then-rank) restricts to the user's permitted set before
     retrieval — forbidden docs never enter the pipeline. Post-filter (rank-then-drop)
     is simpler but lets forbidden content into the ranker/logs AND can collapse
     recall if the top-N is mostly forbidden.
- Q: What's the real production answer, and how do you protect pre-filter's recall?
  A: Pre-filter for correctness + OVER-FETCH to protect recall, with ACLs
     DENORMALIZED onto each chunk for O(1) visibility checks at query time.
- Q: Why must you never use the LLM prompt for access control?
  A: The model is not a security boundary — "please don't reveal secret docs" can
     be bypassed. A permission leak is a SECURITY INCIDENT, not a relevance bug;
     filter at RETRIEVAL.
- Q: Why are deletes/revokes the hard case, and what's the mechanism?
  A: Physically removing from an ANN graph/list is expensive, but a
     deleted/access-revoked doc must stop returning IMMEDIATELY. Use TOMBSTONES
     (mark deleted, filter at query) + async compaction.
- Q: How do you keep the index fresh without rebuilding the world?
  A: INCREMENTAL indexing: re-embed only changed chunks (upserts bump a version),
     driven by a CHANGE STREAM (CDC/webhooks), not polling — never a nightly full
     rebuild.
- Q: What's the interview "tell" that separates real enterprise search from a toy demo?
  A: Raise the permission-leak question YOURSELF ("can user B see user A's private
     doc through search?"). It's the #1 differentiator on an enterprise-RAG round.

## Day 05b — Model Adaptation (prompt vs RAG vs fine-tune vs pretrain)
- Q: State the adaptation spectrum and the one-line rule.
  A: Cheapest-first: prompting/few-shot → RAG → fine-tuning (LoRA/PEFT) →
     continued pretraining. Rule: RAG for KNOWLEDGE (facts, fresh/private,
     citations, access control), fine-tuning for BEHAVIOR (skill, format, style).
     Escalate only when the cheaper rung is provably insufficient on an eval set.
- Q: Why not fine-tune to add facts?
  A: Facts baked into weights go STALE, can't be updated per-request or
     access-controlled, and the model confabulates around them. Facts belong in a
     retrievable store (RAG); fine-tuning teaches behavior, not knowledge.
- Q: How does LoRA make fine-tuning cheap?
  A: Freeze the base weights W (d×k); learn a low-rank update Δ=B·A (B is d×r, A is
     r×k, r≪min(d,k)). You train only r*(d+k) params — often <1% — so adapters are
     cheap to train, tiny to store, and hot-swappable per tenant/task over ONE
     frozen base. QLoRA quantizes the base to fit a big model on one GPU.
- Q: What is distillation, and when do you use it?
  A: Run a big TEACHER to label data, train a small STUDENT to imitate it — most of
     the quality at a fraction of latency/cost. Reach for it to make a proven-but-
     expensive capability cheap at scale.
- Q: What do most production systems actually do?
  A: COMBINE — RAG-fetch the facts AND fine-tune the model to use them in your
     format. Knowledge and behavior are different problems with different fixes.
