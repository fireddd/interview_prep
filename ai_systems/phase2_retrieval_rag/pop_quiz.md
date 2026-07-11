# Pop Quiz — AI Systems, Phase 2: Retrieval & RAG

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech ai_systems_phase2_retrieval_rag`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## RAG Architecture End-to-End — `day_03_rag_architecture.py`
1. Why does RAG beat fine-tuning for a knowledge base, and when do you fine-tune instead?
2. Walk the RAG pipeline — the offline half and the online half.
3. Why is chunking called the most underrated lever — what breaks if chunks are too big vs too small, and what's the sweet spot?
4. What does OVERLAP between chunks buy you, and roughly how much?
5. Why retrieve N high but pass a small top-k instead of just a large k? Name the effect this dodges.
6. What is the anti-hallucination contract, and why does a grounded "I don't know" win?
7. Name the RAG failure modes you should raise unprompted.

## Hybrid Retrieval & Reranking — `day_04_hybrid_retrieval_and_reranking.py`
1. What is each retrieval paradigm's blind spot — lexical (BM25) vs dense?
2. Why fuse with RRF instead of just adding BM25 and cosine scores?
3. Write the RRF formula and say what K controls.
4. Why rerank with a cross-encoder, and why only on the fused top-N?
5. What does MMR fix, and what does it trade off to do it?
6. State the full production hybrid retrieval order of operations.

## Permissions, Freshness & Incremental Indexing — `day_05_permissions_freshness_indexing.py`
1. Contrast pre-filter vs post-filter for ACLs, and why is post-filter risky?
2. What's the real production answer, and how do you protect pre-filter's recall?
3. Why must you never use the LLM prompt for access control?
4. Why are deletes/revokes the hard case, and what's the mechanism?
5. How do you keep the index fresh without rebuilding the world?
6. What's the interview "tell" that separates real enterprise search from a toy demo?

## Model Adaptation — `day_05b_model_adaptation_finetuning.py`
1. State the adaptation spectrum cheapest-first, and the one-line RAG-vs-fine-tune rule.
2. Why does LoRA train r*(d+k) params instead of d*k, and what stays frozen?
3. Why should you NOT fine-tune to add facts?
4. What is distillation, and when do you reach for it?
5. Why do most production systems combine RAG and fine-tuning?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## RAG Architecture End-to-End
1. RAG gives FRESHNESS (add a doc → answerable now), ATTRIBUTION (cite the
   chunk), ACCESS CONTROL (filter retrieval by permission), and LOW COST (no
   retrain, swap the base model freely). Fine-tune ONLY to change
   STYLE/FORMAT/SKILL — never to add FACTS.
2. OFFLINE (indexing, done ahead): chunk → embed → vector index. ONLINE (per
   query, under a latency budget): embed the query → retrieve N high-recall via
   ANN → rerank to a small top-k → fit the context budget → grounded generate
   with citations, refusing if support is weak.
3. Too BIG dilutes the embedding and wastes the context budget on irrelevant
   spans; too SMALL loses context and splits one answer across chunks. Sweet
   spot ~200-500 tokens, structure-aware (split by heading/paragraph). It's
   underrated because it silently caps retrieval quality upstream of everything.
4. ~10-20% OVERLAP means a fact that straddles a chunk boundary still appears
   WHOLE in at least one chunk, so it embeds well and is retrievable. Without
   overlap a cut sentence is in neither chunk fully.
5. More context is not free: token COST, LATENCY, and "LOST IN THE MIDDLE" (LLMs
   under-attend to the middle of long contexts). Retrieve N for recall, rerank,
   then pass a small precise top-k.
6. Instruct the model to answer ONLY from the retrieved context and REFUSE when
   the context doesn't support an answer. A grounded refusal beats a confident
   wrong answer, and it's exactly what faithfulness (Day 8) measures.
7. Retrieval miss (no relevant chunk → model guesses), stale index (Day 5),
   conflicting chunks, context-window overflow, and a citation that doesn't
   actually support the claim.

## Hybrid Retrieval & Reranking
1. BM25 (lexical) matches exact TOKENS — rare codes, names, IDs, jargon — but is
   blind to synonyms/paraphrase. Dense (embeddings) matches MEANING — synonyms,
   paraphrase — but misses rare exact tokens the encoder never learned (and can
   score topically-close-but-wrong text as similar). Each covers the other's
   blind spot.
2. BM25 scores and cosine scores live on DIFFERENT, non-comparable scales — you
   can't just add them without one magnitude dominating. RRF fuses by RANK, not
   score, so it's scale-free: no normalization, no tuning.
3. fused(d) = Σ_lists 1/(K + rank_list(d)), with K≈60. K controls how much the
   very top ranks are emphasized: a larger K FLATTENS the curve (down-weights the
   top) and makes fusion more forgiving of any one list's exact ordering.
4. A cross-encoder scores query+doc JOINTLY through one model — far more precise
   but too expensive to run corpus-wide. Retrieval optimizes RECALL cheaply; the
   cross-encoder runs only on the fused top-N — the recall→precision handoff.
5. The top-k can be near-duplicates. MMR trades a little relevance for DIVERSITY:
   pick the next doc maximizing λ·relevance − (1−λ)·max_similarity_to_already_picked,
   filling the context with complementary chunks, not five paraphrases.
6. BM25 + dense → RRF fusion → cross-encoder rerank → MMR → top-k. Naming this
   stack unprompted is the senior signal.

## Permissions, Freshness & Incremental Indexing
1. PRE-FILTER (filter-then-rank) restricts to the user's permitted set BEFORE
   retrieval — forbidden docs never enter the pipeline. POST-FILTER
   (rank-then-drop) retrieves ignoring ACLs then drops forbidden docs: it's
   simpler but lets forbidden content into the ranker/logs AND can collapse
   recall if the top-N is mostly forbidden.
2. PRE-FILTER for correctness + OVER-FETCH to protect recall, with ACLs
   DENORMALIZED onto each chunk for O(1) visibility checks at query time.
3. The model is NOT a security boundary — "please don't reveal forbidden docs"
   can be bypassed. A permission leak is a SECURITY INCIDENT, not a relevance
   bug; filter at RETRIEVAL.
4. Physically removing a vector from an ANN graph/list is expensive, but a
   deleted/access-revoked doc must stop returning IMMEDIATELY. Use TOMBSTONES
   (mark deleted, filter at query) + async compaction later.
5. INCREMENTAL indexing: re-embed only CHANGED chunks (upserts bump a version),
   driven by a CHANGE STREAM (CDC/webhooks), not polling — never a nightly full
   rebuild.
6. Raise the permission-leak question YOURSELF ("can user B see user A's private
   doc through search?"). It's the #1 differentiator on an enterprise-RAG round.

## Model Adaptation
1. Cheapest-first: prompting/few-shot → RAG → fine-tuning (LoRA/PEFT) → continued pretraining. Rule: RAG for KNOWLEDGE (facts, fresh/private, citations, access control), fine-tuning for BEHAVIOR (skill, format, style). Escalate only when the cheaper rung is provably insufficient on an eval set.
2. LoRA freezes the base weight W (d×k) and learns a low-rank update Δ = B·A with B (d×r) and A (r×k), r ≪ min(d,k). You train only A and B — r*(k+d) params, often <1% of the model — and serve W·x + B·(A·x). The full base weights stay frozen (so no catastrophic forgetting, and many adapters hot-swap over one base).
3. Facts fine-tuned into weights go STALE, can't be updated per-request or access-controlled, and the model confabulates around them. Facts belong in a retrievable store (RAG); fine-tuning teaches behavior, not knowledge.
4. Run a big TEACHER model to label data, then train a small STUDENT to imitate it — most of the quality at a fraction of latency/cost. Reach for it to make a proven-but-expensive capability cheap at scale.
5. Knowledge and behavior are different problems: RAG injects the FACTS at inference (fresh, cited, access-controlled) while fine-tuning teaches the model the SKILL/FORMAT to use them. Production RAG-fetches the facts AND fine-tunes the model to present them in the house style.
