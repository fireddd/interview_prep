"""
Exercise — Day 6: Recommendation & Ranking Metrics (NDCG + two-tower retrieval)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
A ranker returns an ORDERED list of items; each item has a graded relevance
(2 = perfect, 1 = ok, 0 = irrelevant). You must score how good that ordering is
with NDCG@k — the metric interviewers use for the RANKING stage of the funnel
(order matters, not just coverage).

Implement:
  - dcg_at_k(rels, k)  = Σ rel_i / log2(i+1)  over the first k items (i 1-indexed)
  - ndcg_at_k(rels, k) = DCG@k / IDCG@k, where IDCG is the DCG of the ideal
    (relevance-sorted-descending) order. NDCG is in [0,1]; 1.0 = perfect order.

Then a tiny two-tower retrieval: item vectors are PRECOMPUTED offline; at
request time you embed the user once and take the top-N by dot product.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does retrieval use Recall@k while ranking uses NDCG@k / MRR? What is
    each metric actually measuring?
Q2. Why is NDCG NORMALIZED (divided by IDCG) instead of using raw DCG?
Q3. In the two-tower model, why can every item vector be precomputed offline
    while the user vector cannot? What capability does that buy at request time?
Q4. What does the two-tower factorization give up versus the heavy ranking
    model, and why is that acceptable for retrieval?
Q5. What is training-serving skew and what's the standard fix?

--- ANSWERS ---
A1. RECALL@k asks "did the good items SURVIVE the funnel?" — coverage, order-
    agnostic. That's retrieval's job (millions→thousands, don't miss anything).
    NDCG@k / MRR judge whether the TOP FEW are in exactly the right ORDER —
    ranking's job (thousands→tens, fine ordering is where quality is won).
A2. Raw DCG isn't comparable across queries: a query with more/higher-relevance
    items can score higher just from having more to gain. Dividing by IDCG (the
    DCG of the ideal ordering) maps every query onto [0,1], where 1.0 = the best
    possible ordering for THAT query, so you can average across queries.
A3. The item tower maps item→v and does NOT depend on the user, so all v are
    computed once, offline, and stored in an ANN index. The user tower depends
    on (user, context), which only exist at request time. So you embed the user
    ONCE per request and do a sub-linear top-N lookup over the whole corpus.
A4. It gives up USER×ITEM CROSS FEATURES — the score is just a dot product u·v,
    a factorized form with no interaction terms. Acceptable because retrieval
    only needs high recall (get the good stuff into the candidate set); precise
    ordering with rich cross features is the ranking stage's job.
A5. Train-time and serve-time feature values silently diverge (e.g. "age at
    label time" vs "age now", a stale vocab, a feature defaulted to 0 online):
    offline NDCG looks great, online tanks. Fix: LOG THE EXACT FEATURE VECTOR
    you scored with at serve time and train on those logged features.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement dcg_at_k, ndcg_at_k, and topn_two_tower below. See the docstrings and
the REFERENCE SOLUTION contract. Then run this file; TESTS must pass.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple


def dcg_at_k(rels: Sequence[float], k: int) -> float:
    """DCG over the first k relevances (i 1-indexed): Σ rel_i / log2(i + 1)."""
    # TODO(you): sum rel / log2(position + 1) for the first k items.
    # Remove the line below and implement.
    raise NotImplementedError


def ndcg_at_k(rels: Sequence[float], k: int) -> float:
    """DCG@k / IDCG@k, where IDCG@k is DCG of rels sorted descending. 0 if IDCG==0."""
    # TODO(you): normalize DCG by the ideal DCG. Return 0.0 when IDCG is 0.
    raise NotImplementedError


def topn_two_tower(user_vec: Sequence[float],
                   item_vecs: Dict[str, Sequence[float]], n: int) -> List[str]:
    """Return the n item ids with highest dot(user_vec, item_vec), desc order.

    Ties break by item id (ascending) for determinism.
    """
    # TODO(you): score every item by dot product, sort, return top-n ids.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_dcg_at_k(rels: Sequence[float], k: int) -> float:
    total = 0.0
    for i, rel in enumerate(rels[:k], start=1):
        total += rel / math.log2(i + 1)
    return total


def _ref_ndcg_at_k(rels: Sequence[float], k: int) -> float:
    idcg = _ref_dcg_at_k(sorted(rels, reverse=True), k)
    if idcg == 0.0:
        return 0.0
    return _ref_dcg_at_k(rels, k) / idcg


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _ref_topn_two_tower(user_vec: Sequence[float],
                        item_vecs: Dict[str, Sequence[float]], n: int) -> List[str]:
    # sort by (-score, id): highest score first, id ascending on ties
    ranked = sorted(item_vecs, key=lambda iid: (-_dot(user_vec, item_vecs[iid]), iid))
    return ranked[:n]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- NDCG ---
    # Perfect (already relevance-sorted-descending) order => NDCG 1.0
    perfect = [2, 2, 1, 0, 0]
    assert abs(_ref_ndcg_at_k(perfect, 5) - 1.0) < 1e-9

    # A worse order (a 0 promoted above the 2s) scores strictly < 1.0
    worse = [0, 2, 2, 1, 0]
    assert _ref_ndcg_at_k(worse, 5) < 1.0

    # Same multiset, better ordering scores higher
    assert _ref_ndcg_at_k(perfect, 5) > _ref_ndcg_at_k(worse, 5)

    # All-zero relevance => IDCG 0 => define NDCG as 0.0 (no divide-by-zero)
    assert _ref_ndcg_at_k([0, 0, 0], 3) == 0.0

    # DCG sanity: first item is undiscounted (log2(2)=1), second divided by log2(3)
    dcg = _ref_dcg_at_k([3, 2], 2)
    assert abs(dcg - (3.0 / math.log2(2) + 2.0 / math.log2(3))) < 1e-9

    # k truncates: DCG@1 ignores everything after the first item
    assert abs(_ref_dcg_at_k([2, 5, 5], 1) - 2.0) < 1e-9

    # --- two-tower retrieval ---
    user = [1.0, 0.0]
    items = {
        "a": [0.9, 0.1],   # dot 0.9  (best aligned with user)
        "b": [0.2, 1.0],   # dot 0.2
        "c": [0.5, 0.5],   # dot 0.5
        "d": [0.9, 0.9],   # dot 0.9  (ties with a -> id breaks tie)
    }
    top2 = _ref_topn_two_tower(user, items, 2)
    assert top2 == ["a", "d"], top2          # 0.9 tie: 'a' before 'd' by id
    assert _ref_topn_two_tower(user, items, 1) == ["a"]
    # asking for more than exists just returns all, ranked
    assert _ref_topn_two_tower(user, items, 10) == ["a", "d", "c", "b"]

    # cross-check the learner's own implementations against the reference,
    # but only if they've been implemented (otherwise skip the NotImplementedError)
    try:
        assert dcg_at_k([3, 2], 2) == _ref_dcg_at_k([3, 2], 2)
        assert ndcg_at_k(worse, 5) == _ref_ndcg_at_k(worse, 5)
        assert topn_two_tower(user, items, 2) == _ref_topn_two_tower(user, items, 2)
    except NotImplementedError:
        pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")
