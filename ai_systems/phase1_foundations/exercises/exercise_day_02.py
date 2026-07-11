"""
Exercise — Day 2: Embeddings & Vector Search (cosine + a tiny IVF index)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
An embedding turns SEMANTICS into GEOMETRY: search becomes nearest-neighbor
lookup in R^d. Exact kNN scans all N vectors (O(N*d)) and is the correctness
oracle — recall 1.0 by definition. IVF (inverted file) buys sublinear search:
cluster the corpus into K centroids, and at query time probe only the `nprobe`
nearest centroids' posting lists. `nprobe` is THE recall/latency knob.

Your job is to implement `cosine(a, b)` — the similarity primitive the whole
index is built on. A REFERENCE IVF index (deterministic k-means, nprobe knob)
and a brute-force oracle are provided so the tests can prove the two facts an
interviewer wants:
  * nprobe == K reproduces the brute-force top-k EXACTLY (recall@k = 1.0), and
  * small nprobe scans fewer vectors (lower latency) but recall < 1.0.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does an embedding do, and how does that turn search into geometry?
Q2. Why doesn't exact kNN scale, and what does ANN trade to beat it?
Q3. How does IVF search, and what is its one recall/latency knob?
Q4. Why does nprobe == K reproduce brute force exactly (recall 1.0)?
Q5. Why must you quote recall@k ALONGSIDE latency, and why must the similarity
    metric match how the embeddings were trained?

--- ANSWERS ---
A1. A model folds SEMANTICS into a dense vector so "close in meaning" == "close
    in space." Once every item is a point in R^d, search is nearest-neighbor
    lookup by a similarity metric (cosine for text embeddings).
A2. Exact kNN scans all N vectors of dim d -> O(N*d) per query, linear in the
    corpus (hopeless at 1e9). ANN buys SUBLINEAR search by giving up EXACTNESS
    (recall < 1.0).
A3. BUILD: cluster the corpus into K centroids; file each vector under its
    nearest. QUERY: rank centroids by similarity to the query, probe only the
    `nprobe` nearest posting lists, run exact kNN over that union. Knob: nprobe.
A4. nprobe == K probes EVERY posting list, so the union of probed lists is the
    whole corpus — IVF then does exact kNN over all N and matches the oracle
    byte-for-byte (given a single canonical tie-break). No speedup at nprobe=K.
A5. An index can be arbitrarily FAST at terrible recall, so latency alone is
    meaningless — the honest unit is "p99 8ms @ recall@10 = 0.96." The metric
    (cosine/dot/L2) must match the training objective; on L2-normalized vectors
    all three rank identically, but a mismatch silently wrecks recall.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement cosine(a, b) = (a . b) / (|a| * |b|):
  - the dot product over the angle between the two vectors,
  - range [-1, 1], higher = more similar,
  - return 0.0 if either vector has zero magnitude (degenerate guard).
Everything else (brute force, IVF, tests) uses your cosine.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Vector = List[float]


def cosine(a: Vector, b: Vector) -> float:
    # TODO(you): return (a.b)/(|a||b|); guard zero-magnitude -> 0.0.
    # Remove the line below and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b))


def _ref_cosine(a: Vector, b: Vector) -> float:
    na = math.sqrt(_dot(a, a))
    nb = math.sqrt(_dot(b, b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return _dot(a, b) / (na * nb)


def _topk(scored: List[Tuple[int, float]], k: int) -> List[Tuple[int, float]]:
    # Single canonical tie-break: higher cosine first, ties by smaller id. This
    # makes a full-probe IVF byte-for-byte identical to brute force.
    return sorted(scored, key=lambda t: (-t[1], t[0]))[:k]


def _brute_force(corpus: List[Tuple[int, Vector]], query: Vector, k: int,
                 counter: Dict[str, int]) -> List[Tuple[int, float]]:
    scored: List[Tuple[int, float]] = []
    for vid, v in corpus:
        counter["scanned"] += 1
        scored.append((vid, _ref_cosine(query, v)))
    return _topk(scored, k)


@dataclass
class _Centroid:
    center: Vector
    members: List[int] = field(default_factory=list)


class _IVFIndex:
    """Inverted-file ANN index. Deterministic k-means (evenly-spaced seed init,
    fixed iterations, no randomness). `nprobe` is the recall/latency knob."""

    def __init__(self, n_clusters: int, iters: int = 10) -> None:
        self.n_clusters = n_clusters
        self.iters = iters
        self._ids: List[int] = []
        self._by_id: Dict[int, Vector] = {}
        self._centroids: List[_Centroid] = []
        self.scanned = 0

    def add(self, vec_id: int, vec: Vector) -> None:
        self._ids.append(vec_id)
        self._by_id[vec_id] = vec

    @staticmethod
    def _mean(vecs: List[Vector]) -> Vector:
        n = len(vecs)
        d = len(vecs[0])
        return [sum(v[i] for v in vecs) / n for i in range(d)]

    def _nearest_centroid(self, vec: Vector, centers: List[Vector]) -> int:
        best_i, best_s = 0, -2.0
        for i, c in enumerate(centers):
            s = _ref_cosine(vec, c)
            if s > best_s:
                best_i, best_s = i, s
        return best_i

    def build(self) -> None:
        vecs = [self._by_id[v] for v in self._ids]
        assert len(vecs) >= self.n_clusters, "need >= n_clusters vectors"
        step = len(vecs) / self.n_clusters
        centers: List[Vector] = [list(vecs[int(i * step)]) for i in range(self.n_clusters)]
        for _ in range(self.iters):
            buckets: Dict[int, List[Vector]] = defaultdict(list)
            for v in vecs:
                buckets[self._nearest_centroid(v, centers)].append(v)
            centers = [
                self._mean(buckets[ci]) if buckets.get(ci) else centers[ci]
                for ci in range(self.n_clusters)
            ]
        self._centroids = [_Centroid(center=c) for c in centers]
        for vid in self._ids:
            ci = self._nearest_centroid(self._by_id[vid], centers)
            self._centroids[ci].members.append(vid)

    def search(self, query: Vector, k: int, nprobe: int) -> List[Tuple[int, float]]:
        assert self._centroids, "call build() first"
        nprobe = max(1, min(nprobe, self.n_clusters))
        ranked = _topk(
            [(ci, _ref_cosine(query, c.center)) for ci, c in enumerate(self._centroids)],
            nprobe,
        )
        scored: List[Tuple[int, float]] = []
        for ci, _ in ranked:
            for vid in self._centroids[ci].members:
                self.scanned += 1
                scored.append((vid, _ref_cosine(query, self._by_id[vid])))
        return _topk(scored, k)


def _fixture_corpus() -> List[Tuple[int, Vector]]:
    """40 deterministic 3-D vectors in 4 tight, well-separated angular clusters
    (10 each), one per +x / +y / +z / xy-diagonal direction."""
    seeds = [(1.0, 0.05, 0.0), (0.0, 1.0, 0.05), (0.05, 0.0, 1.0), (1.0, 1.0, 0.0)]
    corpus: List[Tuple[int, Vector]] = []
    vid = 0
    for sx, sy, sz in seeds:
        for j in range(10):
            f = 1.0 + j * 0.03
            g = j * 0.01
            corpus.append((vid, [sx * f + g, sy * f + g, sz * f + g]))
            vid += 1
    return corpus


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- cosine primitive: identical dir = 1, orthogonal = 0, opposite = -1 ---
    assert abs(_ref_cosine([1.0, 0.0], [2.0, 0.0]) - 1.0) < 1e-12   # same direction
    assert abs(_ref_cosine([1.0, 0.0], [0.0, 1.0]) - 0.0) < 1e-12   # orthogonal
    assert abs(_ref_cosine([1.0, 0.0], [-1.0, 0.0]) + 1.0) < 1e-12  # opposite
    assert _ref_cosine([0.0, 0.0], [1.0, 1.0]) == 0.0               # zero-vector guard

    corpus = _fixture_corpus()

    # --- nprobe == K reproduces brute force EXACTLY (recall@k = 1.0) ----------
    bf_counter = {"scanned": 0}
    query_a = [1.0, 0.05, 0.0]     # points at cluster A
    k = 15                         # > one cluster's 10 members => truth spans 2
    exact = _brute_force(corpus, query_a, k, bf_counter)
    truth = set(vid for vid, _ in exact)

    ivf_full = _IVFIndex(n_clusters=4, iters=10)
    for vid, vec in corpus:
        ivf_full.add(vid, vec)
    ivf_full.build()
    full = ivf_full.search(query_a, k=k, nprobe=4)   # probe EVERY list
    assert full == exact                              # byte-for-byte identical
    assert ivf_full.scanned == 40                     # scanned the whole corpus
    recall_full = len(set(v for v, _ in full) & truth) / len(truth)
    assert recall_full == 1.0

    # --- small nprobe is faster (fewer scans) but recall < 1.0 ---------------
    ivf_one = _IVFIndex(n_clusters=4, iters=10)
    for vid, vec in corpus:
        ivf_one.add(vid, vec)
    ivf_one.build()
    one = ivf_one.search(query_a, k=k, nprobe=1)      # probe ONE list only
    recall_one = len(set(v for v, _ in one) & truth) / len(truth)
    assert ivf_one.scanned < ivf_full.scanned         # cheaper: fewer vectors scanned
    assert recall_one < 1.0                            # but misses neighbors in unprobed clusters

    # --- recall is MONOTONE non-decreasing in nprobe, reaching 1.0 at K ------
    recalls: List[float] = []
    prev_scan = -1
    for nprobe in range(1, 5):
        ivf = _IVFIndex(n_clusters=4, iters=10)
        for vid, vec in corpus:
            ivf.add(vid, vec)
        ivf.build()
        got = set(v for v, _ in ivf.search(query_a, k=k, nprobe=nprobe))
        recalls.append(len(got & truth) / len(truth))
        assert ivf.scanned >= prev_scan                # cost never decreases
        prev_scan = ivf.scanned
    assert all(recalls[i] <= recalls[i + 1] for i in range(len(recalls) - 1))
    assert recalls[-1] == 1.0                          # full probe = perfect


if __name__ == "__main__":
    tests()
    print("All tests passed.")
