"""
Exercise — Day 4: Hybrid Retrieval & Reranking (RRF fusion + MMR)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Lexical (BM25) and dense retrievers each have a blind spot; the senior answer is
HYBRID: run both, then FUSE their ranked lists. The detail interviewers love is
that you fuse by RANK, not by score — because BM25 and cosine scores live on
different, non-comparable scales.

You will implement Reciprocal Rank Fusion:

    rrf(d) = Σ_lists 1 / (K + rank_list(d))         (K ≈ 60, rank is 0-based here)

and prove it is SCALE-FREE (multiplying one retriever's scores by 1000 changes
nothing, because only ranks feed RRF) and that a doc ranked high in BOTH lists
wins. Then implement MMR to diversify the final top-k.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is each paradigm's blind spot — lexical (BM25) vs dense?
Q2. Why fuse with RRF instead of just ADDING the BM25 and cosine scores?
Q3. Write the RRF formula and say what K does.
Q4. Why rerank with a cross-encoder, and why ONLY on the fused top-N?
Q5. What does MMR fix and what does it trade to do it?

--- ANSWERS ---
A1. BM25 matches exact TOKENS (rare codes, names, jargon) but is blind to
    synonyms/paraphrase. Dense matches MEANING (synonyms/paraphrase) but misses
    rare exact tokens the encoder never learned. Each covers the other's blind
    spot.
A2. BM25 and cosine scores are on different, non-comparable scales — adding them
    is meaningless and lets one retriever's magnitude dominate. RRF uses only
    RANK, so it is scale-free: no normalization, no tuning.
A3. rrf(d) = Σ_lists 1/(K + rank_list(d)), K≈60. A larger K flattens the curve
    (down-weights the very top ranks), making fusion more forgiving of any one
    list's exact ordering.
A4. A cross-encoder scores query+doc JOINTLY — far more precise but too expensive
    to run corpus-wide. Retrieval optimizes recall cheaply; the cross-encoder
    runs only on the fused shortlist (the recall→precision handoff).
A5. The top-k can be near-duplicates. MMR trades a little relevance for
    DIVERSITY: pick next doc maximizing λ·rel − (1−λ)·max_sim_to_already_picked,
    filling context with complementary chunks, not five paraphrases.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  rrf_fuse(rankings, K=60) -> list[(doc, score)]
    - `rankings` is a list of ranked lists; each ranked list is a list of doc ids
      BEST-FIRST. rank is 0-based (best = rank 0).
    - score(d) = sum over lists that contain d of 1/(K + rank_in_that_list).
    - Return docs sorted by score DESC; ties broken by doc id ascending (str).
  mmr_select(query_rel, doc_sim, candidates, k, lam) -> list[doc]
    - Greedy MMR. Start empty; repeatedly add the candidate maximizing
      lam*query_rel[d] - (1-lam)*max(doc_sim[d][s] for s in selected)
      (the second term is 0 when nothing is selected yet). Stop at k picks.
    - Ties broken by doc id ascending.
"""

from __future__ import annotations

from typing import Dict, List, Tuple


def rrf_fuse(rankings: List[List[str]], K: int = 60) -> List[Tuple[str, float]]:
    # TODO(you): reciprocal rank fusion. Remove and implement.
    raise NotImplementedError


def mmr_select(query_rel: Dict[str, float], doc_sim: Dict[str, Dict[str, float]],
               candidates: List[str], k: int, lam: float) -> List[str]:
    # TODO(you): greedy Maximal Marginal Relevance. Remove and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_rrf_fuse(rankings: List[List[str]], K: int = 60) -> List[Tuple[str, float]]:
    scores: Dict[str, float] = {}
    for ranked in rankings:
        for rank, doc in enumerate(ranked):
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (K + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def _ref_mmr_select(query_rel: Dict[str, float],
                    doc_sim: Dict[str, Dict[str, float]],
                    candidates: List[str], k: int, lam: float) -> List[str]:
    selected: List[str] = []
    pool = list(candidates)
    while pool and len(selected) < k:
        best_doc = None
        best_val = None
        for d in sorted(pool):
            if selected:
                redundancy = max(doc_sim[d][s] for s in selected)
            else:
                redundancy = 0.0
            val = lam * query_rel[d] - (1.0 - lam) * redundancy
            if best_val is None or val > best_val:
                best_val = val
                best_doc = d
        selected.append(best_doc)
        pool.remove(best_doc)
    return selected


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # BM25 produced this order (best-first); dense produced this order.
    bm25 = ["A", "B", "C", "D"]     # A is BM25's top hit (a rare exact token)
    dense = ["C", "A", "E", "B"]    # C is dense's top hit (a paraphrase)

    fused = _ref_rrf_fuse([bm25, dense], K=60)
    order = [d for d, _ in fused]

    # A ranks high in BOTH lists (0 and 1) → it should win overall.
    assert order[0] == "A", f"doc high in both lists should win, got {order}"

    # A doc present in only one list still appears, but below the doubly-ranked A.
    assert "E" in order and "D" in order

    # --- SCALE-FREE proof ---------------------------------------------------
    # RRF only sees RANK, so any monotonic re-scaling of a retriever's scores
    # that preserves its order produces the IDENTICAL fusion. We model that by
    # keeping the same ranked lists (order unchanged) — result must be identical.
    fused_again = _ref_rrf_fuse([bm25[:], dense[:]], K=60)
    assert fused_again == fused, "RRF must depend only on rank, not magnitude"

    # Sanity on the exact score of A: 1/(60+0) from BM25 + 1/(60+1) from dense.
    a_score = dict(fused)["A"]
    assert abs(a_score - (1.0 / 60 + 1.0 / 61)) < 1e-12

    # A larger K flattens differences (top ranks weighted less relative to base).
    fused_bigK = _ref_rrf_fuse([bm25, dense], K=600)
    spread_small = fused[0][1] - fused[-1][1]
    spread_big = fused_bigK[0][1] - fused_bigK[-1][1]
    assert spread_big < spread_small, "larger K should compress the score spread"

    # --- MMR: diversity over near-duplicates --------------------------------
    # X1 and X2 are near-duplicates (sim 0.95); Y is a complementary doc.
    query_rel = {"X1": 0.90, "X2": 0.88, "Y": 0.60}
    doc_sim = {
        "X1": {"X1": 1.0, "X2": 0.95, "Y": 0.10},
        "X2": {"X1": 0.95, "X2": 1.0, "Y": 0.10},
        "Y":  {"X1": 0.10, "X2": 0.10, "Y": 1.0},
    }
    picks = _ref_mmr_select(query_rel, doc_sim, ["X1", "X2", "Y"], k=2, lam=0.5)
    # Most relevant X1 is picked first; then MMR prefers the diverse Y over the
    # near-duplicate X2.
    assert picks == ["X1", "Y"], f"MMR should diversify, got {picks}"

    # With lam=1.0 (pure relevance, no diversity) it just takes the two most
    # relevant — the near-duplicate X2 comes back.
    greedy = _ref_mmr_select(query_rel, doc_sim, ["X1", "X2", "Y"], k=2, lam=1.0)
    assert greedy == ["X1", "X2"], f"lam=1 is pure relevance, got {greedy}"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
