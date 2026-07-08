"""
=============================================================================
Day 06 — Recommendation & Ranking Systems
=============================================================================

Probed at: Databricks, DE Shaw, Uber, LinkedIn, Meta, and essentially every
ML-platform / ranking-SWE loop that touches feed, ads, search, or recsys.

You cannot rank a catalog of 100M items with a heavy model per request. The
industry answer everywhere — YouTube, Meta feed, LinkedIn, Uber Eats, ad
auctions — is the MULTI-STAGE RANKING FUNNEL: a sequence of models, each one
cheaper-and-broader or expensive-and-narrower than the last, so total compute
stays bounded while quality stays high.

    STAGE 1  CANDIDATE GENERATION (retrieval)
        - Input:  the entire corpus (millions of items).
        - Output: a few hundred / few thousand candidates.
        - Goal:   HIGH RECALL. Don't miss anything good; precision comes later.
        - Cost:   must be O(1)-ish per item -> cheap models + an ANN index.
        - Model:  TWO-TOWER / dual-encoder (below). Often several retrieval
                  sources unioned (collaborative, content-based, trending...).

    STAGE 2  RANKING (scoring)
        - Input:  the ~hundreds of candidates from stage 1.
        - Output: an ordered list; keep the top tens.
        - Goal:   PRECISE ORDERING. Get the top few exactly right.
        - Cost:   you can afford an EXPENSIVE model here (GBDT / deep net with
                  hundreds of cross features) because the set is already small.

    STAGE 3  RE-RANKING / POLICY
        - Diversity (don't show 10 near-duplicates), business rules, freshness
          boosts, dedup, ads blending, fairness / exploration. Cheap, rule-y.

ASCII funnel (numbers illustrative):

        corpus          10,000,000 items
           |   candidate generation  (two-tower + ANN, high recall, cheap)
           v
        candidates             1,000
           |   ranking          (heavy model, precise ordering)
           v
        ranked                    50
           |   re-rank / policy  (diversity, dedup, business rules)
           v
        final page                10   <- what the user actually sees

WHY TWO MODELS, NOT ONE?
Retrieval and ranking optimize DIFFERENT objectives and live under DIFFERENT
constraints, so they use different models on purpose:

    RETRIEVAL must score the WHOLE corpus, so it must be factorizable. The
    two-tower / dual-encoder does exactly this: a USER TOWER maps (user,
    context) -> a vector u; an ITEM TOWER maps item -> a vector v; the score
    is just the dot product u . v. Because the item tower does not depend on
    the user, every item vector is PRECOMPUTED OFFLINE and stored in an
    Approximate-Nearest-Neighbor (ANN) index. At request time you embed the
    user ONCE and ask the ANN index for the top-N items by dot product in
    ~logarithmic time. No cross features between user and item are possible
    (that is the price of factorization) — which is fine, because recall,
    not fine ordering, is the retrieval job.

    RANKING sees only a few hundred candidates, so it CAN afford rich
    user x item CROSS features (does THIS user like THIS item's category,
    price, seller, recency...) and a heavy non-factorizable model. That is
    where fine ordering — the precision that drives the metric — is won.

OFFLINE METRICS (you optimize these before you dare ship an A/B test):

    Recall@k  — RETRIEVAL metric. Of all the truly-relevant items, what
                fraction landed in the top-k candidates? Retrieval is judged
                on "did the good stuff survive the funnel", not on order.

    NDCG@k    — RANKING metric. Rewards putting highly-relevant items HIGH.
                DCG@k = sum_{i=1..k} rel_i / log2(i+1)   (i is 1-indexed rank)
                NDCG@k = DCG@k / IDCG@k, where IDCG@k is the DCG of the ideal
                (relevance-sorted) ordering. So NDCG in [0,1], 1.0 = perfect.

    MRR       — Mean Reciprocal Rank. 1 / (rank of the first relevant item),
                averaged over queries. Great when there is one right answer
                (search, "did we surface it near the top").

TRAINING-SERVING SKEW — the classic production bug: the features (or their
computation) used to TRAIN the model differ from those computed at SERVING
time. A freshness feature computed in batch as "age at label time" but at
serving as "age now"; a category id mapped by a stale vocabulary; a feature
the offline job has but the online path silently defaults to 0. Offline NDCG
looks great, online metrics tank. THE FIX: log the exact feature vector you
SCORED WITH at serving time, and train on those logged features — you learn
on precisely what you will serve.

Below: a runnable two-tower retrieval, a feature-based ranker that reorders the
retrieved candidates, and from-scratch Recall@k / NDCG@k / MRR — with the funnel
shrinking a candidate set and ranking measurably beating raw retrieval order.
=============================================================================
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Set, Tuple


# =============================================================================
# Fixtures (hand-built, deterministic — no randomness anywhere)
# =============================================================================

@dataclass(frozen=True)
class Item:
    item_id: str
    embedding: Tuple[float, ...]   # item-tower output vector (precomputed)
    freshness: float               # ranking feature: recency, 0..1
    affinity: float                # ranking feature: user<->item fit, 0..1
    popularity: float              # ranking feature: global engagement, 0..1
    relevance: int                 # GROUND-TRUTH graded label (0..3) for metrics


def _catalog() -> List[Item]:
    """8-item corpus. Embeddings are laid out so the top-6 by dot product with
    the user vector (1,1,1) come out in a deliberately SUBOPTIMAL relevance
    order (a good recall set, mediocre ordering) — exactly the situation the
    ranking stage exists to fix. The `affinity` feature, by contrast, tracks
    the true relevance, so the ranker can recover the ideal order."""
    return [
        #        id     embedding          fresh  affin  pop   rel
        Item("i0", (3.0, 0.0, 0.0), 0.90, 1.000, 0.5, 3),
        Item("i1", (0.0, 2.9, 0.0), 0.10, 0.000, 0.4, 0),
        Item("i2", (0.0, 0.0, 2.8), 0.40, 0.667, 0.6, 2),
        Item("i3", (2.7, 0.0, 0.0), 0.50, 1.000, 0.5, 3),
        Item("i4", (0.0, 2.6, 0.0), 0.30, 0.333, 0.3, 1),
        Item("i5", (0.0, 0.0, 2.5), 0.10, 0.000, 0.2, 0),
        Item("i6", (0.5, 0.0, 0.0), 0.05, 0.000, 0.1, 0),  # excluded by retrieval
        Item("i7", (0.4, 0.0, 0.0), 0.05, 0.000, 0.1, 0),  # excluded by retrieval
    ]


USER_VECTOR: Tuple[float, ...] = (1.0, 1.0, 1.0)   # user-tower output


# =============================================================================
# Stage 1 — Two-tower retrieval (candidate generation)
# =============================================================================

def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def two_tower(user_vec: Sequence[float], items: Sequence[Item], n: int) -> List[Item]:
    """Retrieve top-N candidates by user.item dot product.

    In production the item vectors live in an ANN index and this is a
    sub-linear nearest-neighbor query; here we score all items exactly (small
    corpus) and sort. Same semantics — top-N by dot product — no cross
    features, because the item tower can't see the user. Ties break by id for
    determinism."""
    scored = [(dot(user_vec, it.embedding), it) for it in items]
    scored.sort(key=lambda s: (-s[0], s[1].item_id))
    return [it for _, it in scored[:n]]


# =============================================================================
# Stage 2 — Feature-based ranker (reorder the candidates)
# =============================================================================

# Interpretable linear weights. Affinity dominates (it's the personalized
# signal); freshness and popularity nudge. In reality this is a GBDT / deep
# net, but a weighted linear combo is the honest teaching stand-in.
RANK_WEIGHTS: Dict[str, float] = {"freshness": 0.2, "affinity": 0.6, "popularity": 0.2}


def rank_score(item: Item, weights: Dict[str, float] = RANK_WEIGHTS) -> float:
    """Weighted linear combination of interpretable features -> a scalar score.
    THIS is where cross-feature-driven fine ordering happens in the funnel."""
    return (
        weights["freshness"] * item.freshness
        + weights["affinity"] * item.affinity
        + weights["popularity"] * item.popularity
    )


def rank(candidates: Sequence[Item], weights: Dict[str, float] = RANK_WEIGHTS) -> List[Item]:
    """Reorder retrieved candidates by rank_score, descending (ties by id)."""
    return sorted(candidates, key=lambda it: (-rank_score(it, weights), it.item_id))


# =============================================================================
# Offline metrics (from scratch — the math is the whole point)
# =============================================================================

def recall_at_k(ranked_ids: Sequence[str], relevant: Set[str], k: int) -> float:
    """Fraction of the truly-relevant items that appear in the top-k.
    The RETRIEVAL metric: judged on coverage, not order."""
    if not relevant:
        return 0.0
    topk = set(ranked_ids[:k])
    return len(topk & relevant) / len(relevant)


def dcg_at_k(gains: Sequence[float], k: int) -> float:
    """DCG@k = sum_{i=1..k} rel_i / log2(i+1), i 1-indexed (so pos 1 -> /log2(2)=1)."""
    total = 0.0
    for i, rel in enumerate(gains[:k], start=1):
        total += rel / math.log2(i + 1)
    return total


def ndcg_at_k(gains: Sequence[float], k: int) -> float:
    """NDCG@k = DCG@k / IDCG@k. `gains` is the graded relevance in PREDICTED
    order; IDCG uses the ideal (relevance-sorted-descending) order. In [0,1]."""
    idcg = dcg_at_k(sorted(gains, reverse=True), k)
    if idcg == 0.0:
        return 0.0
    return dcg_at_k(gains, k) / idcg


def mrr(ranked_lists: Sequence[Sequence[str]], relevant_sets: Sequence[Set[str]]) -> float:
    """Mean Reciprocal Rank: average of 1/(rank of first relevant item) over
    queries. A query with no relevant item hit contributes 0."""
    total = 0.0
    for ranked, relevant in zip(ranked_lists, relevant_sets):
        for rank_pos, item_id in enumerate(ranked, start=1):
            if item_id in relevant:
                total += 1.0 / rank_pos
                break
    return total / len(ranked_lists) if ranked_lists else 0.0


# =============================================================================
# Demos
# =============================================================================

def demo_funnel_shrinks_candidates() -> None:
    """Show the funnel: corpus -> retrieval candidates -> ranked -> final page."""
    items = _catalog()
    corpus_n = len(items)
    candidates = two_tower(USER_VECTOR, items, n=6)    # stage 1: high-recall set
    ranked = rank(candidates)                          # stage 2: precise order
    final_page = ranked[:3]                            # stage 3 (here: just top-k)
    assert corpus_n == 8
    assert len(candidates) == 6
    assert len(final_page) == 3
    # Each stage is <= the previous one: the funnel only ever narrows.
    assert corpus_n >= len(candidates) >= len(ranked) >= len(final_page)
    print(f"[ok] funnel shrinks: corpus={corpus_n} -> candidates={len(candidates)} "
          f"-> ranked={len(ranked)} -> page={len(final_page)}")


def demo_ranking_beats_raw_retrieval() -> None:
    """Ranking REORDERS the retrieval output and improves NDCG against a labeled
    relevance fixture. Retrieval order (by dot product) is a good recall set but
    a mediocre ORDER; the ranker recovers the ideal order."""
    items = _catalog()
    candidates = two_tower(USER_VECTOR, items, n=6)

    retrieval_order = [it.item_id for it in candidates]
    ranked_order = [it.item_id for it in rank(candidates)]
    # The ranker genuinely reorders (it is not a no-op).
    assert ranked_order != retrieval_order

    # Graded relevance in each predicted order.
    retr_gains = [it.relevance for it in candidates]
    rank_gains = [it.relevance for it in rank(candidates)]

    ndcg_retrieval = ndcg_at_k(retr_gains, k=6)
    ndcg_ranked = ndcg_at_k(rank_gains, k=6)
    assert ndcg_ranked > ndcg_retrieval, (ndcg_ranked, ndcg_retrieval)
    # The feature ranker here recovers the ideal ordering exactly.
    assert abs(ndcg_ranked - 1.0) < 1e-12
    print(f"[ok] ranking reorders retrieval and lifts NDCG@6 "
          f"{ndcg_retrieval:.4f} -> {ndcg_ranked:.4f}")


def demo_ndcg_math() -> None:
    """Pin the NDCG math to hand-computed values."""
    # Perfect ranking: predicted order already relevance-sorted -> NDCG == 1.0.
    assert ndcg_at_k([3, 2, 1, 0], k=4) == 1.0
    assert ndcg_at_k([3, 3, 2, 0], k=4) == 1.0

    # Known imperfect ranking, computed by hand:
    #   gains (predicted order) = [2, 3, 3, 0]
    #   DCG@4  = 2/log2(2) + 3/log2(3) + 3/log2(4) + 0/log2(5)
    #          = 2/1 + 3/1.5849625 + 3/2 + 0 = 2 + 1.8927892 + 1.5 = 5.3927892
    #   ideal  = [3, 3, 2, 0]
    #   IDCG@4 = 3/1 + 3/1.5849625 + 2/2 + 0 = 3 + 1.8927892 + 1.0 = 5.8927892
    #   NDCG@4 = 5.3927892 / 5.8927892 = 1 - 0.5/5.8927892 = 0.915151...
    val = ndcg_at_k([2, 3, 3, 0], k=4)
    assert abs(val - 0.915151) < 1e-5, val
    print(f"[ok] NDCG math: perfect==1.0, imperfect [2,3,3,0]@4={val:.6f} (hand-checked)")


def demo_recall_rises_with_k() -> None:
    """Recall@k is non-decreasing in k: as the funnel keeps more candidates,
    more of the truly-relevant items survive. Uses the full retrieval ranking."""
    items = _catalog()
    ranked_ids = [it.item_id for it in two_tower(USER_VECTOR, items, n=len(items))]
    relevant = {it.item_id for it in items if it.relevance > 0}   # {i0,i2,i3,i4}
    assert relevant == {"i0", "i2", "i3", "i4"}

    r1 = recall_at_k(ranked_ids, relevant, 1)
    r3 = recall_at_k(ranked_ids, relevant, 3)
    r5 = recall_at_k(ranked_ids, relevant, 5)
    assert r1 == 0.25              # top-1 {i0}: 1 of 4 relevant
    assert r3 == 0.50              # top-3 {i0,i1,i2}: 2 of 4 relevant
    assert r5 == 1.00              # top-5 {i0,i1,i2,i3,i4}: all 4 relevant
    assert r1 <= r3 <= r5          # monotone non-decreasing in k
    print(f"[ok] recall rises with k: @1={r1:.2f} <= @3={r3:.2f} <= @5={r5:.2f}")


def demo_mrr() -> None:
    """MRR over two queries: first relevant at rank 1 (RR=1) and rank 2 (RR=0.5)
    -> MRR = (1 + 0.5) / 2 = 0.75."""
    q1 = ["i0", "i1", "i2"]        # i0 relevant, at rank 1 -> RR = 1
    q2 = ["i5", "i3", "i9"]        # i3 relevant, at rank 2 -> RR = 1/2
    relevant = [{"i0", "i2"}, {"i3"}]
    score = mrr([q1, q2], relevant)
    assert abs(score - 0.75) < 1e-12, score
    print(f"[ok] MRR over 2 queries (ranks 1 and 2) = {score:.2f}")


def main() -> None:
    demo_funnel_shrinks_candidates()
    demo_ranking_beats_raw_retrieval()
    demo_ndcg_math()
    demo_recall_rises_with_k()
    demo_mrr()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - THE FUNNEL is the answer to "you can't run a heavy model on 100M items":
#   candidate generation (cheap, high-recall, millions->thousands) -> ranking
#   (expensive, precise, thousands->tens) -> re-rank/policy. Recall-cheap first,
#   precision-expensive last.
# - TWO-TOWER / dual-encoder makes retrieval tractable: user tower and item
#   tower produce vectors, score = dot product. Item vectors are FACTORIZABLE
#   and precomputed, so retrieval is an ANN nearest-neighbor query over the
#   whole corpus in sub-linear time.
# - RETRIEVAL and RANKING use DIFFERENT models on purpose: retrieval must
#   factorize (no user x item cross features) to scan the corpus; ranking sees
#   few candidates so it can afford rich cross features and a heavy model.
# - RETRIEVAL optimizes RECALL (did the good stuff survive?); RANKING optimizes
#   ORDERING (NDCG / MRR — is the top few exactly right?). Different jobs,
#   different metrics.
# - FEATURES BEAT RAW SIMILARITY for the final order: the demo's dot-product
#   order scores NDCG@6 ~0.90; the feature ranker recovers the ideal 1.0. The
#   cheap retrieval score is for recall, not for the final ordering.
# - NDCG@k = DCG@k / IDCG@k with DCG = sum rel_i / log2(i+1); it's normalized to
#   [0,1] so it's comparable across queries. Recall@k is monotone in k.
# - OFFLINE METRIC != ONLINE METRIC: NDCG/Recall gains are necessary, not
#   sufficient. You still need an A/B test — proxy labels, position bias, and
#   feedback loops mean offline wins don't always move real engagement.
# - TRAINING-SERVING SKEW is the classic bug: train-time and serve-time features
#   silently diverge and offline-great models flop online. THE FIX: LOG THE
#   FEATURES YOU SERVED WITH and train on exactly those.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Huang et al. 2013 — "Learning Deep Structured Semantic Models for Web
#   Search using Clickthrough Data" (DSSM) — the original two-tower encoder —
#   https://posenhuang.github.io/papers/cikm2013_DSSM_fullversion.pdf
# - Covington, Adams & Sargin 2016 — "Deep Neural Networks for YouTube
#   Recommendations" — the canonical candidate-generation → ranking funnel —
#   https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/45530.pdf
# - Yi et al. 2019 — "Sampling-Bias-Corrected Neural Modeling for Large Corpus
#   Item Recommendations" — how the two-tower retrieval model is actually
#   trained at scale —
#   https://research.google/pubs/sampling-bias-corrected-neural-modeling-for-large-corpus-item-recommendations/
# =============================================================================
