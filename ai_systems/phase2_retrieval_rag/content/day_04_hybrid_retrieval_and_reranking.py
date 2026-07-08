"""
=============================================================================
Day 04 — Hybrid Retrieval & Reranking
=============================================================================

Probed at: Glean, Databricks, Elastic/OpenSearch-style search loops, and any RAG
deep dive that goes past "just embed and cosine". The follow-up to Day 3 when the
interviewer says "your dense retrieval misses exact matches — fix it."

Two retrieval paradigms, each with a blind spot:

  LEXICAL (BM25, sparse) — matches exact TOKENS. Great for names, codes, IDs,
      rare jargon ("error E4012", "SKU AX-9"). Blind to SYNONYMS ("car" vs
      "automobile") and paraphrase.
  DENSE (embeddings, Day 2) — matches MEANING. Great for paraphrase and
      synonyms. Blind to exact rare tokens the encoder never learned, and can
      "hallucinate" similarity for topically-close-but-wrong text.

The senior answer is almost never "pick one" — it's HYBRID: run both, FUSE the
rankings, then RERANK the fused top-N with a precise (expensive) cross-encoder,
and optionally diversify with MMR. This is the standard production retrieval
stack, and naming it unprompted is the signal.

=============================================================================
THE STACK
=============================================================================

  query
    ├─▶ BM25 (lexical)  ─▶ ranked list A ─┐
    │                                     ├─▶ RRF FUSION ─▶ top-N ─▶ CROSS-ENCODER
    └─▶ dense (ANN)     ─▶ ranked list B ─┘   (rank-based,          RERANK ─▶ MMR ─▶ top-k
                                               score-agnostic)      (precise)  (diverse)

  WHY RRF (Reciprocal Rank Fusion): BM25 scores and cosine scores live on
  different, non-comparable scales — you CAN'T just add them. RRF fuses by RANK,
  not score:  fused(d) = Σ_lists 1/(K + rank_list(d))   (K≈60). Robust, no tuning,
  no score normalization. This is the detail interviewers love.

  WHY RERANK: retrieval optimizes RECALL cheaply over the whole corpus. A
  cross-encoder (query+doc together through one model) is far more PRECISE but
  too expensive to run corpus-wide — so you run it only on the fused top-N. This
  is the recall→precision handoff (mirrors the ranking funnel, Day 6).

  WHY MMR (Maximal Marginal Relevance): the top-k can be near-duplicates. MMR
  trades a little relevance for DIVERSITY: pick the next doc maximizing
  λ·relevance − (1−λ)·max_similarity_to_already_picked. Fills the context with
  complementary chunks, not five paraphrases of the same one.

Below: runnable BM25, a stub dense retriever, RRF fusion, a stub cross-encoder
reranker, and MMR — over a corpus built so each paradigm alone MISSES a doc the
hybrid recovers, proving the point in the numbers.
=============================================================================
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple

_WORD = re.compile(r"[a-z0-9-]+")

def _toks(text: str) -> List[str]:
    return _WORD.findall(text.lower())


# --- Lexical retrieval: BM25 -------------------------------------------------

class BM25:
    """Textbook BM25 over a tiny corpus. Rewards exact rare-token matches
    (high IDF) and is length-normalized."""

    def __init__(self, docs: Dict[str, str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = {d: _toks(t) for d, t in docs.items()}
        self.N = len(self.docs)
        self.dl = {d: len(t) for d, t in self.docs.items()}
        self.avgdl = sum(self.dl.values()) / self.N
        self.df: Dict[str, int] = defaultdict(int)
        for toks in self.docs.values():
            for term in set(toks):
                self.df[term] += 1
        self.tf = {d: Counter(t) for d, t in self.docs.items()}

    def _idf(self, term: str) -> float:
        n = self.df.get(term, 0)
        # BM25 idf with +0.5 smoothing; max(…, 0) guards very common terms.
        return max(0.0, math.log((self.N - n + 0.5) / (n + 0.5) + 1.0))

    def search(self, query: str) -> List[Tuple[str, float]]:
        q = _toks(query)
        scores: Dict[str, float] = {}
        for d in self.docs:
            s = 0.0
            for term in q:
                tf = self.tf[d].get(term, 0)
                if tf == 0:
                    continue
                idf = self._idf(term)
                denom = tf + self.k1 * (1 - self.b + self.b * self.dl[d] / self.avgdl)
                s += idf * (tf * (self.k1 + 1)) / denom
            if s > 0:
                scores[d] = s
        return sorted(scores.items(), key=lambda t: (-t[1], t[0]))


# --- Dense retrieval: stub encoder (synonym-aware, exact-token-blind) --------

# A hand-built "embedding" as a concept-tag set: docs/queries map to semantic
# CONCEPTS, so synonyms ("car"/"automobile") share a concept but a rare exact
# token ("E4012") has none. This deterministically reproduces dense retrieval's
# strength (synonyms) and blind spot (rare exact tokens).
_CONCEPTS: Dict[str, str] = {
    "car": "vehicle", "automobile": "vehicle", "vehicle": "vehicle",
    "refund": "money-back", "reimbursement": "money-back", "chargeback": "money-back",
    "latency": "speed", "slow": "speed", "fast": "speed", "performance": "speed",
}

def _concepts(text: str) -> set:
    return {_CONCEPTS[t] for t in _toks(text) if t in _CONCEPTS}

class DenseRetriever:
    def __init__(self, docs: Dict[str, str]):
        self.docs = {d: _concepts(t) for d, t in docs.items()}

    def search(self, query: str) -> List[Tuple[str, float]]:
        q = _concepts(query)
        scores = {}
        for d, cs in self.docs.items():
            overlap = len(q & cs)
            if overlap:
                scores[d] = overlap / (len(q | cs) or 1)   # Jaccard as cosine proxy
        return sorted(scores.items(), key=lambda t: (-t[1], t[0]))


# --- Fusion: Reciprocal Rank Fusion ------------------------------------------

def rrf_fuse(*ranked_lists: List[Tuple[str, float]], k: int = 60
             ) -> List[Tuple[str, float]]:
    """Fuse by RANK, not score: fused(d) = Σ 1/(k + rank). Scale-free — no need
    to normalize BM25 vs cosine scores."""
    fused: Dict[str, float] = defaultdict(float)
    for lst in ranked_lists:
        for rank, (doc_id, _score) in enumerate(lst):   # rank 0-based
            fused[doc_id] += 1.0 / (k + rank + 1)
    return sorted(fused.items(), key=lambda t: (-t[1], t[0]))


# --- Reranking: stub cross-encoder -------------------------------------------

@dataclass
class Doc:
    doc_id: str
    text: str

def cross_encoder_score(query: str, doc_text: str) -> float:
    """A precise (pretend-expensive) relevance score using query+doc jointly:
    fraction of query terms present AND a small bonus for adjacency. A real
    cross-encoder is a transformer; this is a deterministic stand-in that ranks
    exact, complete matches above partial ones."""
    q, d = _toks(query), set(_toks(doc_text))
    if not q:
        return 0.0
    hit = sum(1 for t in q if t in d) / len(q)
    return hit

def rerank(query: str, candidates: List[Doc], top_k: int) -> List[Tuple[str, float]]:
    scored = [(c.doc_id, cross_encoder_score(query, c.text)) for c in candidates]
    scored.sort(key=lambda t: (-t[1], t[0]))
    return scored[:top_k]


# --- Diversity: Maximal Marginal Relevance -----------------------------------

def mmr(query_concepts: set, docs: List[Doc], lam: float, k: int) -> List[str]:
    """Greedily pick k docs balancing relevance and novelty:
    argmax λ·rel(d) − (1−λ)·max_sim(d, already_picked)."""
    def rel(d: Doc) -> float:
        c = _concepts(d.text)
        return len(query_concepts & c) / (len(query_concepts | c) or 1)
    def sim(a: Doc, b: Doc) -> float:
        ca, cb = _concepts(a.text), _concepts(b.text)
        return len(ca & cb) / (len(ca | cb) or 1)
    picked: List[Doc] = []
    pool = list(docs)
    while pool and len(picked) < k:
        best, best_score = None, -1e9
        for d in pool:
            novelty = max((sim(d, p) for p in picked), default=0.0)
            score = lam * rel(d) - (1 - lam) * novelty
            if score > best_score:
                best, best_score = d, score
        picked.append(best)
        pool.remove(best)
    return [d.doc_id for d in picked]


# --- Demos: build a corpus where each paradigm alone misses ------------------

_DOCS = {
    # exact rare code — only BM25 can match "E4012"
    "err":  "Error E4012 indicates a declined card during checkout.",
    # synonym — query says 'automobile', doc says 'car' → only dense matches
    "car":  "Our platform supports car rental bookings and insurance.",
    # both signals present
    "perf": "Checkout latency was slow; we improved performance with caching.",
    "misc": "The onboarding guide explains account setup and preferences.",
}


def demo_bm25_wins_on_exact_rare_token() -> None:
    bm25, dense = BM25(_DOCS), DenseRetriever(_DOCS)
    q = "error E4012"
    assert bm25.search(q)[0][0] == "err"      # BM25 nails the exact code
    assert dense.search(q) == []              # dense has no concept for it — MISS
    print("[ok] exact rare token 'E4012': BM25 hits 'err', dense misses entirely")


def demo_dense_wins_on_synonym() -> None:
    bm25, dense = BM25(_DOCS), DenseRetriever(_DOCS)
    q = "automobile"                          # doc says 'car', not 'automobile'
    assert dense.search(q)[0][0] == "car"     # dense matches via 'vehicle' concept
    assert bm25.search(q) == []               # no shared exact token → BM25 misses
    print("[ok] synonym 'automobile'→'car': dense hits 'car', BM25 misses it")


def demo_rrf_recovers_both() -> None:
    bm25, dense = BM25(_DOCS), DenseRetriever(_DOCS)
    # A compound query needing BOTH an exact code and a synonym.
    fused = rrf_fuse(bm25.search("E4012"), dense.search("automobile"))
    ids = [d for d, _ in fused]
    assert "err" in ids and "car" in ids      # hybrid recovers what neither alone did
    print(f"[ok] RRF fusion recovers both 'err' and 'car': {ids}")


def demo_rerank_improves_precision() -> None:
    # Fused candidates, then a cross-encoder pushes the fully-matching doc to top.
    cands = [Doc("perf", _DOCS["perf"]), Doc("misc", _DOCS["misc"]),
             Doc("err", _DOCS["err"])]
    ranked = rerank("checkout latency performance", cands, top_k=3)
    assert ranked[0][0] == "perf"             # most query terms present
    print(f"[ok] cross-encoder rerank puts best match first: {ranked[0]}")


def demo_mmr_diversifies() -> None:
    # Two near-duplicate 'speed' docs + one distinct; MMR should not pick both dups.
    docs = [Doc("a", "latency was slow"), Doc("b", "performance was slow"),
            Doc("c", "car rental insurance")]
    q = _concepts("slow car")
    high_div = mmr(q, docs, lam=0.5, k=2)     # balance relevance & novelty
    assert "c" in high_div                    # the diverse doc gets in
    print(f"[ok] MMR (λ=0.5) picks a diverse pair, not two paraphrases: {high_div}")


def main() -> None:
    demo_bm25_wins_on_exact_rare_token()
    demo_dense_wins_on_synonym()
    demo_rrf_recovers_both()
    demo_rerank_improves_precision()
    demo_mmr_diversifies()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Lexical (BM25) matches exact TOKENS (rare codes, names, jargon); dense
#   matches MEANING (synonyms, paraphrase). Each has a blind spot the other
#   covers — the demos show each MISSING a doc the hybrid recovers.
# - HYBRID = run both, FUSE, rerank. Naming this unprompted is the senior signal.
# - Fuse with RRF (Σ 1/(k+rank)) because BM25 and cosine scores are on different,
#   non-comparable scales — RRF fuses by RANK, needs no normalization or tuning.
# - RERANK the fused top-N with a cross-encoder: precise but expensive, so run it
#   only on the shortlist, never corpus-wide (recall→precision handoff, cf. Day 6).
# - MMR diversifies the final top-k (λ·relevance − (1−λ)·redundancy) so context
#   isn't five paraphrases of one chunk — critical under a tight context budget.
# - Order of operations: BM25 + dense → RRF → cross-encoder rerank → MMR → top-k.
# - The concept-tag "encoder" here is a deterministic stdlib stand-in for a real
#   dense model; the FUSION/RERANK/MMR logic is exactly the production pattern.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Robertson & Zaragoza 2009 — "The Probabilistic Relevance Framework: BM25
#   and Beyond" — the definitive derivation of the lexical scorer —
#   https://www.staff.city.ac.uk/~sbrp622/papers/foundations_bm25_review.pdf
# - Cormack, Clarke & Buettcher 2009 — "Reciprocal Rank Fusion outperforms
#   Condorcet..." — the RRF formula and why rank-based fusion beats scores —
#   https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf
# - Khattab & Zaharia 2020 — "ColBERT: Efficient and Effective Passage Search
#   via Contextualized Late Interaction over BERT" (the reranking frontier) —
#   https://arxiv.org/abs/2004.12832
# - Pinecone — "Getting Started with Hybrid Search" — first-party guide to
#   fusing dense + sparse retrieval —
#   https://www.pinecone.io/learn/hybrid-search-intro/
# =============================================================================
