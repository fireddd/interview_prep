"""
=============================================================================
Day 02 — Embeddings & Vector Search (ANN)
=============================================================================

Probed at: Glean, Databricks, DE Shaw, Pinecone-style vector-DB / search infra,
and essentially every RAG / semantic-search SWE loop.

The signature "how do you find the k nearest vectors out of a billion, fast?"
question. An interviewer wants three things: (1) what an embedding even is,
(2) why the brute-force baseline is correct but doesn't scale, and (3) the two
dominant Approximate Nearest Neighbor (ANN) index families and the ONE knob
each exposes to trade recall for latency.

=============================================================================
WHAT IS AN EMBEDDING?
=============================================================================
An embedding is a DENSE vector (e.g. 768 floats) produced by a model such that
SEMANTIC similarity becomes GEOMETRIC proximity. "king" and "queen" land near
each other; "king" and "bicycle" land far apart. The model has folded meaning
into coordinates, so "find similar meaning" becomes "find nearby points".

    text ──[embedding model]──▶  [0.02, -0.91, 0.33, ... ]  (a point in R^d)

Once everything is a point, SEARCH = nearest-neighbor lookup in R^d.

=============================================================================
SIMILARITY METRICS — cosine vs dot vs L2
=============================================================================
  cosine(a,b) = (a·b) / (|a||b|)   angle only; ignores magnitude. The default
                                   for text embeddings (length varies, meaning
                                   lives in direction). Range [-1, 1], higher=closer.
  dot(a,b)    = a·b                 angle AND magnitude. Equals cosine when
                                   vectors are L2-normalized. Used when the model
                                   was TRAINED with dot-product objectives.
  l2(a,b)     = |a-b|              straight-line distance; LOWER = closer.

CRITICAL: the metric must MATCH how the embeddings were trained. Using cosine
on dot-product embeddings (or vice versa) silently wrecks recall. On normalized
vectors, ranking by cosine == ranking by dot == ranking by (negated) L2.

=============================================================================
WHY EXACT kNN DOESN'T SCALE
=============================================================================
Exact k-nearest-neighbors = compare the query against ALL N vectors, each of
dimension d, then keep the top k. That is O(N * d) per query. At N = 1e9 and
d = 768 that is ~7.7e11 multiply-adds PER QUERY — hopeless at interactive
latency. Correct, but linear in the corpus. We need SUBLINEAR search, and we
buy it by giving up EXACTNESS: Approximate Nearest Neighbor (ANN).

=============================================================================
THE TWO DOMINANT ANN INDEX FAMILIES
=============================================================================
1) IVF  (Inverted File / cluster-then-search)  ── "narrow the haystack"
   BUILD:  cluster the corpus into K centroids (k-means). Each vector is filed
           under its nearest centroid's posting list. Build ~ O(N * K * iters).
   QUERY:  find the `nprobe` centroids nearest the query, scan ONLY those lists.
           Cost ~ O(K + nprobe * (N/K) * d). Small nprobe => scan a fraction of
           N => fast but may MISS neighbors that fell in an unprobed cluster.
   KNOB:   nprobe. nprobe = K probes everything => exact (recall 1.0, no speedup).
           nprobe = 1 is fastest, lowest recall. This file BUILDS this index.

       query q
          │  1. rank centroids by distance to q
          ▼
       [c0][c1][c2][c3][c4]      2. probe the nprobe nearest (say c2, c0)
         │        ▲   │
         │        └───┼── posting lists (vectors filed per centroid)
         ▼            ▼
       scan c2's list + c0's list only ─▶ exact kNN WITHIN the probed subset

2) HNSW (Hierarchical Navigable Small World graph)  ── "walk to the answer"
   A multi-layer proximity graph. Upper layers are sparse long-range hops;
   lower layers are dense. QUERY greedily walks toward the query, descending
   layers — like a skip list in metric space. Query ~ O(log N). Excellent
   recall/latency, but the graph itself costs MEMORY (many edges per node) and
   build is O(N log N). The knob is `efSearch` (candidate list width): larger
   ef => higher recall, more hops, more latency.

   IVF vs HNSW rule of thumb: HNSW usually wins recall-at-latency but eats RAM;
   IVF is leaner and pairs naturally with quantization for billion-scale.

=============================================================================
QUANTIZATION — the memory-vs-recall lever (conceptual)
=============================================================================
Storing 1e9 * 768 * 4 bytes = ~3 TB of raw float32 is often the real bottleneck.
  - Scalar quantization: float32 -> int8, 4x smaller, tiny recall loss.
  - Product Quantization (PQ): split the vector into m sub-vectors, replace each
    with the id of its nearest sub-centroid from a small codebook. 10-30x
    smaller; distances computed approximately from codebook tables. Trades
    recall for a huge memory (and often speed) win. IVF+PQ is the classic
    billion-scale combo. Quantization is orthogonal to IVF/HNSW — a memory knob,
    not a search-structure choice.

=============================================================================
THE ONE LAW OF QUOTING ANN NUMBERS
=============================================================================
Latency is meaningless without recall. ALWAYS cite recall@k alongside latency
("p99 8ms at recall@10 = 0.96"). An ANN index can be arbitrarily fast at
arbitrarily bad recall; the tuple is the honest unit.

Below: brute-force exact kNN (the correctness baseline), an IVF index with an
nprobe knob, and demos that make the recall-vs-latency tradeoff visible in
numbers — including nprobe = K reproducing brute force EXACTLY.
=============================================================================
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Vector = List[float]


# --- Metric helpers ---------------------------------------------------------

def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b))


def l2(a: Vector, b: Vector) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def cosine_similarity(a: Vector, b: Vector) -> float:
    """Angle-only similarity in [-1, 1]; higher = more similar. The default
    metric for text embeddings. Guards the zero-vector degenerate case."""
    na = math.sqrt(dot(a, a))
    nb = math.sqrt(dot(b, b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot(a, b) / (na * nb)


# --- Shared top-k with a SINGLE canonical tie-break -------------------------

def _topk(scored: List[Tuple[int, float]], k: int) -> List[Tuple[int, float]]:
    """Rank by (-score, id): higher cosine first, ties broken by smaller id.
    EVERY index in this file uses this exact ordering so that a full-probe IVF
    is byte-for-byte identical to brute force (no tie-break ambiguity)."""
    return sorted(scored, key=lambda t: (-t[1], t[0]))[:k]


# --- Baseline: exact kNN (correct, but O(N*d) per query) --------------------

class BruteForceIndex:
    """The correctness oracle. Scans every vector on every query.

    Query cost = O(N * d). Recall is 1.0 by definition — this is ground truth
    that every ANN index is measured against."""

    def __init__(self) -> None:
        self._ids: List[int] = []
        self._vecs: List[Vector] = []
        self.scanned = 0  # vectors compared across queries (cost proxy)

    def add(self, vec_id: int, vec: Vector) -> None:
        self._ids.append(vec_id)
        self._vecs.append(vec)

    def search(self, query: Vector, k: int) -> List[Tuple[int, float]]:
        scored: List[Tuple[int, float]] = []
        for vid, v in zip(self._ids, self._vecs):
            self.scanned += 1                       # scanned ALL N
            scored.append((vid, cosine_similarity(query, v)))
        return _topk(scored, k)


# --- IVF: cluster-then-search with an nprobe recall/latency knob -------------

@dataclass
class _Centroid:
    center: Vector
    members: List[int] = field(default_factory=list)  # vector ids filed here


class IVFIndex:
    """Inverted-file ANN index.

    BUILD: deterministic k-means (fixed init = first-K distinct vectors, fixed
           iteration count, no randomness) partitions vectors into `n_clusters`
           posting lists.
    QUERY: rank centroids by cosine to the query, probe the `nprobe` nearest,
           and run exact kNN over ONLY those lists.

    `nprobe` is THE knob: nprobe = n_clusters probes everything => identical to
    brute force (recall 1.0); smaller nprobe scans fewer vectors (lower latency)
    but can miss true neighbors in unprobed clusters (recall < 1.0)."""

    def __init__(self, n_clusters: int, iters: int = 10) -> None:
        self.n_clusters = n_clusters
        self.iters = iters
        self._ids: List[int] = []
        self._vecs: List[Vector] = []
        self._by_id: Dict[int, Vector] = {}
        self._centroids: List[_Centroid] = []
        self.scanned = 0  # member vectors compared across queries (cost proxy)

    def add(self, vec_id: int, vec: Vector) -> None:
        self._ids.append(vec_id)
        self._vecs.append(vec)
        self._by_id[vec_id] = vec

    # -- build ---------------------------------------------------------------

    @staticmethod
    def _mean(vecs: List[Vector]) -> Vector:
        n = len(vecs)
        d = len(vecs[0])
        return [sum(v[i] for v in vecs) / n for i in range(d)]

    def _nearest_centroid(self, vec: Vector, centers: List[Vector]) -> int:
        # Assignment uses the SAME metric as search (cosine): argmax similarity.
        best_i, best_s = 0, -2.0
        for i, c in enumerate(centers):
            s = cosine_similarity(vec, c)
            if s > best_s or (s == best_s and i < best_i):
                best_i, best_s = i, s
        return best_i

    def build(self) -> None:
        assert len(self._vecs) >= self.n_clusters, "need >= n_clusters vectors"
        # Deterministic init: n_clusters EVENLY-SPACED seed vectors (indices
        # 0, N/K, 2N/K, ...). No randomness; spreads seeds across the corpus so
        # Lloyd's converges to the natural clusters instead of one dense corner.
        step = len(self._vecs) / self.n_clusters
        centers: List[Vector] = [
            list(self._vecs[int(i * step)]) for i in range(self.n_clusters)
        ]
        # Fixed-iteration Lloyd's algorithm (no randomness, no convergence race).
        for _ in range(self.iters):
            buckets: Dict[int, List[Vector]] = defaultdict(list)
            for v in self._vecs:
                buckets[self._nearest_centroid(v, centers)].append(v)
            new_centers: List[Vector] = []
            for ci in range(self.n_clusters):
                members = buckets.get(ci)
                # Empty cluster => keep the old center (stable, deterministic).
                new_centers.append(self._mean(members) if members else centers[ci])
            centers = new_centers
        # Final assignment into posting lists.
        self._centroids = [_Centroid(center=c) for c in centers]
        for vid in self._ids:
            ci = self._nearest_centroid(self._by_id[vid], centers)
            self._centroids[ci].members.append(vid)

    # -- query ---------------------------------------------------------------

    def search(self, query: Vector, k: int, nprobe: int) -> List[Tuple[int, float]]:
        assert self._centroids, "call build() first"
        nprobe = max(1, min(nprobe, self.n_clusters))
        # 1) rank centroids by similarity to the query, take the nprobe nearest.
        ranked = _topk(
            [(ci, cosine_similarity(query, c.center)) for ci, c in enumerate(self._centroids)],
            nprobe,
        )
        # 2) exact kNN over the union of the probed posting lists ONLY.
        scored: List[Tuple[int, float]] = []
        for ci, _ in ranked:
            for vid in self._centroids[ci].members:
                self.scanned += 1
                scored.append((vid, cosine_similarity(query, self._by_id[vid])))
        return _topk(scored, k)


# --- Deterministic fixtures --------------------------------------------------

def _fixture_corpus() -> List[Tuple[int, Vector]]:
    """40 hand-built 3-D vectors in 4 tight, well-separated angular clusters
    (10 each). Fully deterministic. Cluster membership is obvious by direction
    so we can reason about correctness by hand."""
    seeds = [
        (1.0, 0.05, 0.0),   # cluster A: +x axis
        (0.0, 1.0, 0.05),   # cluster B: +y axis
        (0.05, 0.0, 1.0),   # cluster C: +z axis
        (1.0, 1.0, 0.0),    # cluster D: xy diagonal
    ]
    corpus: List[Tuple[int, Vector]] = []
    vid = 0
    for c, (sx, sy, sz) in enumerate(seeds):
        for j in range(10):
            # Deterministic jitter along the seed direction; stays in-cluster.
            f = 1.0 + j * 0.03
            g = j * 0.01
            corpus.append((vid, [sx * f + g, sy * f + g, sz * f + g]))
            vid += 1
    return corpus


def _named_corpus() -> Tuple[List[Tuple[int, Vector]], Dict[int, str]]:
    """A tiny labeled corpus for the cosine-ranking sanity demo: toy 4-D
    'semantic' vectors where axes ~ [royalty, feline, vehicle, tech]."""
    rows = {
        0: ("king",    [0.9, 0.0, 0.0, 0.1]),
        1: ("queen",   [0.85, 0.0, 0.0, 0.15]),
        2: ("cat",     [0.0, 0.95, 0.0, 0.0]),
        3: ("tiger",   [0.0, 0.9, 0.0, 0.05]),
        4: ("car",     [0.0, 0.0, 0.9, 0.2]),
        5: ("laptop",  [0.05, 0.0, 0.1, 0.95]),
    }
    corpus = [(vid, vec) for vid, (_, vec) in rows.items()]
    names = {vid: name for vid, (name, _) in rows.items()}
    return corpus, names


# --- Demos -------------------------------------------------------------------

def demo_cosine_ranking_sanity() -> None:
    # A query near "king" must rank the royalty terms above cat/car/laptop.
    corpus, names = _named_corpus()
    bf = BruteForceIndex()
    for vid, vec in corpus:
        bf.add(vid, vec)
    query = [0.88, 0.0, 0.0, 0.12]                # a royal-ish query vector
    top = bf.search(query, k=2)
    top_names = [names[vid] for vid, _ in top]
    assert top_names == ["king", "queen"], top_names
    # And "cat" must beat "car" for a feline query — direction is meaning.
    feline = bf.search([0.0, 0.9, 0.0, 0.0], k=1)
    assert names[feline[0][0]] == "cat"
    print(f"[ok] cosine ranking: royal query -> {top_names} (semantics = geometry)")


def demo_ivf_full_probe_equals_bruteforce() -> None:
    # nprobe = n_clusters probes EVERY posting list, so IVF must reproduce the
    # brute-force top-k EXACTLY (same vectors, same order) — recall@k = 1.0.
    corpus = _fixture_corpus()
    bf = BruteForceIndex()
    ivf = IVFIndex(n_clusters=4, iters=10)
    for vid, vec in corpus:
        bf.add(vid, vec)
        ivf.add(vid, vec)
    ivf.build()
    query = [1.0, 0.9, 0.0]                        # between clusters A and D
    exact = bf.search(query, k=5)
    full = ivf.search(query, k=5, nprobe=4)        # probe everything
    assert full == exact, (full, exact)
    print(f"[ok] IVF nprobe=n_clusters == brute force exactly (recall@5=1.0): "
          f"{[vid for vid, _ in full]}")


def demo_nprobe_latency_recall_tradeoff() -> None:
    # The heart of ANN: small nprobe scans far fewer vectors (low latency) but
    # can MISS true neighbors that live in unprobed clusters (recall < 1.0).
    corpus = _fixture_corpus()
    bf = BruteForceIndex()
    ivf_full = IVFIndex(n_clusters=4, iters=10)
    ivf_one = IVFIndex(n_clusters=4, iters=10)
    for vid, vec in corpus:
        bf.add(vid, vec)
        ivf_full.add(vid, vec)
        ivf_one.add(vid, vec)
    ivf_full.build()
    ivf_one.build()

    # Query points AT cluster A, but we ask for k=15 > any single cluster's 10
    # members. So the true top-15 MUST span two clusters, and a single probe
    # (which can only return one ~10-member list) provably cannot recover them.
    query = [1.0, 0.05, 0.0]
    k = 15
    truth = [vid for vid, _ in bf.search(query, k=k)]

    full = [vid for vid, _ in ivf_full.search(query, k=k, nprobe=4)]
    one = [vid for vid, _ in ivf_one.search(query, k=k, nprobe=1)]

    recall_full = len(set(full) & set(truth)) / len(truth)
    recall_one = len(set(one) & set(truth)) / len(truth)

    # Full probe: perfect recall but scanned all 40 vectors.
    assert recall_full == 1.0
    assert ivf_full.scanned == 40
    # Single probe: fewer vectors scanned, and recall strictly worse.
    assert ivf_one.scanned < ivf_full.scanned
    assert recall_one < 1.0
    print(f"[ok] tradeoff: nprobe=4 scanned {ivf_full.scanned} vecs recall@{k}="
          f"{recall_full:.2f} | nprobe=1 scanned {ivf_one.scanned} vecs recall@{k}="
          f"{recall_one:.2f}")


def demo_recall_monotone_in_nprobe() -> None:
    # More probing never hurts recall: recall is monotonically non-decreasing in
    # nprobe, reaching 1.0 at nprobe = n_clusters. Cost rises in lockstep.
    corpus = _fixture_corpus()
    bf = BruteForceIndex()
    for vid, vec in corpus:
        bf.add(vid, vec)
    # k=12 > one cluster's 10 members, so nprobe=1 starts below 1.0 and climbs.
    query = [0.05, 0.0, 1.0]                          # cluster C direction
    k = 12
    truth = set(vid for vid, _ in bf.search(query, k=k))

    prev_recall, prev_scan = -1.0, -1
    recalls = []
    for nprobe in range(1, 5):
        ivf = IVFIndex(n_clusters=4, iters=10)
        for vid, vec in corpus:
            ivf.add(vid, vec)
        ivf.build()
        got = set(vid for vid, _ in ivf.search(query, k=k, nprobe=nprobe))
        recall = len(got & truth) / len(truth)
        recalls.append(recall)
        assert recall >= prev_recall                 # never decreases
        assert ivf.scanned >= prev_scan              # cost never decreases
        prev_recall, prev_scan = recall, ivf.scanned
    assert recalls[-1] == 1.0                         # full probe = perfect
    print(f"[ok] recall monotone in nprobe: {[f'{r:.2f}' for r in recalls]} "
          f"(more probes -> more recall, more scan)")


def demo_metric_equivalence_on_normalized() -> None:
    # On L2-normalized vectors, ranking by cosine == by dot == by (neg) L2.
    # This is why "which metric" must match TRAINING, not taste.
    def norm(v: Vector) -> Vector:
        n = math.sqrt(dot(v, v))
        return [x / n for x in v]

    corpus, _ = _named_corpus()
    q = norm([0.88, 0.0, 0.0, 0.12])
    vecs = [(vid, norm(vec)) for vid, vec in corpus]
    by_cos = _topk([(vid, cosine_similarity(q, v)) for vid, v in vecs], 6)
    by_dot = _topk([(vid, dot(q, v)) for vid, v in vecs], 6)
    by_l2 = sorted(((vid, l2(q, v)) for vid, v in vecs), key=lambda t: (t[1], t[0]))
    assert [vid for vid, _ in by_cos] == [vid for vid, _ in by_dot]
    assert [vid for vid, _ in by_cos] == [vid for vid, _ in by_l2]
    print("[ok] on normalized vectors: cosine == dot == negated-L2 ranking")


def main() -> None:
    demo_cosine_ranking_sanity()
    demo_ivf_full_probe_equals_bruteforce()
    demo_nprobe_latency_recall_tradeoff()
    demo_recall_monotone_in_nprobe()
    demo_metric_equivalence_on_normalized()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An embedding turns SEMANTICS into GEOMETRY: a dense vector where "close in
#   meaning" == "close in space". Search then becomes nearest-neighbor lookup.
# - Exact kNN is the correctness baseline but costs O(N*d) per query — linear in
#   the corpus, hopeless at billion scale. ANN buys sublinear search by trading
#   away exactness.
# - IVF = cluster-then-search: file vectors under K centroids, probe only the
#   `nprobe` nearest lists. nprobe is the recall/latency knob; nprobe=K reproduces
#   brute force exactly (recall 1.0), small nprobe is fast but can miss neighbors.
# - HNSW = a navigable small-world graph you greedily walk in O(log N). Usually
#   the best recall-at-latency, but the graph costs MEMORY; efSearch is its knob.
# - Quantization (scalar int8, or Product Quantization) is a MEMORY-vs-recall
#   lever, orthogonal to IVF/HNSW. IVF+PQ is the classic billion-scale combo.
# - Recall is monotone in probing effort: more nprobe (or efSearch) never lowers
#   recall, only raises cost. That's the tuning curve you operate on.
# - ALWAYS quote recall@k with latency ("p99 8ms @ recall@10=0.96"). Latency
#   alone is meaningless — an index can be arbitrarily fast at terrible recall.
# - The metric (cosine / dot / L2) MUST match how the embeddings were trained;
#   on L2-normalized vectors all three rank identically, but mismatched metrics
#   silently destroy recall.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Mikolov et al. 2013 — "Efficient Estimation of Word Representations in
#   Vector Space" (word2vec) — where semantics-as-geometry began —
#   https://arxiv.org/abs/1301.3781
# - Malkov & Yashunin 2016 — "Efficient and robust ANN search using HNSW
#   graphs" — the navigable-small-world index and its efSearch knob —
#   https://arxiv.org/abs/1603.09320
# - Johnson et al. 2017 — "Billion-scale similarity search with GPUs" (FAISS) —
#   IVF, Product Quantization, and IVF+PQ at scale —
#   https://arxiv.org/abs/1702.08734
# - Pinecone — "Hierarchical Navigable Small Worlds (HNSW)" — a visual,
#   first-party walkthrough of the graph search —
#   https://www.pinecone.io/learn/series/faiss/hnsw/
# =============================================================================
