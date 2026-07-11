"""
Exercise — Day 2c: HNSW greedy graph search

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the heart of HNSW query: the greedy best-first search within one
layer, and recall@k against a brute-force oracle. You are given a prebuilt
proximity graph (adjacency lists) and the vectors; implement `search_layer` and
`recall_at_k`. The whole recall<->latency story rides on this beam-width `ef`.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. In one sentence, how does HNSW turn nearest-neighbor search into a graph
    walk, and roughly how many hops does it take on a good graph?
Q2. What does the `ef` (beam width) parameter trade off, and which HNSW quantity
    does it directly increase?
Q3. What is the hierarchy (layers) FOR — what failure of a single flat proximity
    graph does it prevent?
Q4. Why is "recall@10 = 0.95" meaningless on its own, and what must you quote
    with it?
Q5. Give one reason to pick IVF(+PQ) over HNSW.

--- ANSWERS ---
A1. Each vector is a node linked to near neighbors; from an entry node you
    repeatedly hop to whichever neighbor is closest to the query until none
    improves. On a good proximity graph that reaches the true neighborhood in
    about O(log N) hops instead of scanning all N.
A2. `ef` is the layer-0 beam width: it trades LATENCY for RECALL. A larger ef
    keeps a wider frontier, finds more of the true neighbors, and directly
    increases the number of DISTANCE COMPUTATIONS (the latency proxy).
A3. A single flat greedy walk can get stuck in a local minimum far from the
    query. The layers (sparse long-range links at top, dense short-range at the
    bottom) let the search jump coarsely across the space first, then refine —
    coarse-to-fine — so it doesn't get trapped.
A4. An index can be arbitrarily FAST at terrible recall, so recall alone hides
    the cost. Quote it WITH the work/latency: "recall@10=0.95 at ~300 distance
    comps" (or a p99 latency at a concurrency level).
A5. IVF(+Product Quantization) uses far less memory and scales to billions of
    vectors on a budget; HNSW's graph edges cost a lot of RAM. (Also: deletes
    are simpler in IVF; HNSW usually tombstones + reinserts.)

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  search_layer(vectors, adj, q, entry_pts, ef) -> list[int]
    Greedy best-first search over the graph `adj` (adj[node] = list of neighbor
    ids), starting from `entry_pts`. Maintain a frontier of candidates to expand
    and a result set of the up-to-`ef` closest nodes seen. Repeatedly expand the
    closest un-expanded candidate; stop when the closest remaining candidate is
    farther than the current worst result AND you already hold `ef` results.
    Return the ids of the ef nearest, sorted nearest-first. Use sq_l2 for
    distance. Do not revisit a node.

  recall_at_k(approx, truth) -> float
    Fraction of the `truth` ids that appear in `approx`.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List

Vector = List[float]


def sq_l2(a: Vector, b: Vector) -> float:
    return sum((x - y) * (x - y) for x, y in zip(a, b))


def search_layer(vectors: List[Vector], adj: Dict[int, List[int]], q: Vector,
                 entry_pts: List[int], ef: int) -> List[int]:
    # TODO(you): greedy best-first walk; keep the ef nearest; stop when the
    # frontier can't beat the current worst. Remove the line below and implement.
    raise NotImplementedError


def recall_at_k(approx: List[int], truth: List[int]) -> float:
    # TODO(you): fraction of truth ids found in approx. Remove and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_search_layer(vectors, adj, q, entry_pts, ef):
    visited = set(entry_pts)
    cand = sorted((sq_l2(q, vectors[p]), p) for p in entry_pts)
    results = list(cand)
    while cand:
        d_c, c = cand.pop(0)
        if results and d_c > results[-1][0] and len(results) >= ef:
            break
        for nb in adj.get(c, []):
            if nb in visited:
                continue
            visited.add(nb)
            d = sq_l2(q, vectors[nb])
            if len(results) < ef or d < results[-1][0]:
                cand.append((d, nb)); cand.sort()
                results.append((d, nb)); results.sort()
                if len(results) > ef:
                    results.pop()
    return [n for _, n in results]


def _ref_recall_at_k(approx, truth):
    return len(set(approx) & set(truth)) / len(truth)


# =============================================================================
# TESTS
# =============================================================================

def _brute(vectors, q, k):
    return [i for _, i in sorted((sq_l2(q, v), i) for i, v in enumerate(vectors))[:k]]


def _knn_graph(vectors, degree):
    """Build a simple undirected k-nearest-neighbor graph as the search fixture."""
    adj: Dict[int, List[int]] = {i: [] for i in range(len(vectors))}
    for i, v in enumerate(vectors):
        near = [j for _, j in sorted((sq_l2(v, w), j)
                for j, w in enumerate(vectors) if j != i)[:degree]]
        for j in near:
            if j not in adj[i]:
                adj[i].append(j)
            if i not in adj[j]:
                adj[j].append(i)
    return adj


def tests() -> None:
    rng = random.Random(0)
    vectors = [[rng.gauss(0, 1) for _ in range(8)] for _ in range(200)]
    adj = _knn_graph(vectors, degree=10)
    queries = [[rng.gauss(0, 1) for _ in range(8)] for _ in range(20)]
    k = 10

    # recall_at_k basics
    assert _ref_recall_at_k([1, 2, 3], [1, 2, 3]) == 1.0
    assert _ref_recall_at_k([1, 9, 9], [1, 2, 3]) == 1 / 3

    # ef increases recall (monotone non-decreasing) and never exceeds 1.0
    def avg_recall(ef):
        tot = 0.0
        for q in queries:
            res = _ref_search_layer(vectors, adj, q, entry_pts=[0], ef=ef)
            tot += _ref_recall_at_k(res[:k], _brute(vectors, q, k))
        return tot / len(queries)

    r_small, r_big = avg_recall(10), avg_recall(80)
    assert 0.0 <= r_small <= r_big <= 1.0
    assert r_big > r_small                     # wider beam -> better recall

    # a very wide beam over a connected graph recovers most true neighbors
    assert avg_recall(150) >= 0.85

    # if the student implemented the stubs, they must match the reference
    try:
        got = search_layer(vectors, adj, queries[0], [0], ef=20)
        gr = recall_at_k([1, 2], [1, 2, 4])
    except NotImplementedError:
        got, gr = None, None
    if got is not None:
        assert got == _ref_search_layer(vectors, adj, queries[0], [0], ef=20)
        assert gr == _ref_recall_at_k([1, 2], [1, 2, 4])


if __name__ == "__main__":
    tests()
    print("All tests passed.")
