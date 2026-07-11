"""
=============================================================================
Day 02c — HNSW: the graph vector index (the one production actually runs)
=============================================================================

Probed at: Glean, Databricks, DE Shaw, Pinecone/pgvector/FAISS-adjacent infra,
and any AI-systems loop that gets past "use a vector DB" into "which index, and
what does it cost?" Day 02 built an IVF index (cluster + probe). This lesson
builds the OTHER dominant ANN index — HNSW — because it is what pgvector, FAISS,
Elasticsearch/Lucene, Weaviate, and Qdrant reach for by default, and "IVF vs
HNSW, and when each" is the exact tradeoff an interviewer wants named.

-----------------------------------------------------------------------------
WHY A GRAPH (the mental model)
-----------------------------------------------------------------------------
Exact kNN is O(N*d) per query — you score every vector (Day 02). IVF made it
sublinear by CLUSTERING and probing a few lists. HNSW makes it sublinear a
different way: it builds a NAVIGABLE GRAPH where each vector is a node linked to
a few near neighbors, and you SEARCH by greedy walk — from some entry node,
repeatedly hop to whichever neighbor is closer to the query, until no neighbor
improves. On a good proximity graph that walk reaches the true neighborhood in
about O(log N) hops instead of scanning N.

The "H" (Hierarchical) is the trick that makes the walk robust. A single flat
proximity graph can get stuck in a local minimum far from the query. HNSW stacks
LAYERS like a skip list in metric space: the top layer has very few nodes with
long-range links (big jumps across the space), and each layer down is denser and
shorter-range. You enter at the sparse top, greedily descend to the entry node's
best position, drop a layer, repeat — coarse-to-fine — and only at the bottom
(layer 0, which holds every node) do you do the careful `ef`-width search.

  layer 2:   A ------------------- E                (few nodes, long hops)
  layer 1:   A ---- C ---- D ------ E                (denser)
  layer 0:   A-B-C-D-E-F-G-H-... (all nodes, short hops; the real search)

-----------------------------------------------------------------------------
THE ONE KNOB: efSearch (recall vs latency), and why you MUST quote both
-----------------------------------------------------------------------------
At layer 0 the search keeps a candidate frontier of width `ef` (the beam). Small
ef = a narrow, fast, greedy walk that can miss the true top-k; large ef = a wide
search that finds more true neighbors but touches more nodes (more distance
computations => more latency). ef is the recall<->latency dial, the HNSW analog
of IVF's `nprobe`. As with IVF: an index can be arbitrarily fast at terrible
recall, so the honest unit is a TUPLE — "recall@10 = 0.97 at ~320 distance
comps", never latency alone.

-----------------------------------------------------------------------------
HNSW vs IVF (say this unprompted)
-----------------------------------------------------------------------------
  HNSW: proximity GRAPH, ~O(log N) hops, knob efSearch. Best recall-at-latency,
        supports incremental insert. COST: the graph (many edges/node) eats
        MEMORY, and deletes are awkward (tombstone + reinsert).
  IVF:  inverted lists over CLUSTERS, knob nprobe. Leaner memory, trivially
        pairs with Product Quantization for billion-scale on a budget; but recall
        at a given latency is usually below HNSW, and it needs a training step.
  Rule of thumb: HNSW when recall-at-low-latency matters and RAM is available;
  IVF(+PQ) when the corpus is huge and memory/$ is the binding constraint.

-----------------------------------------------------------------------------
WHAT WE BUILD (stdlib only: plain lists + math + seeded random; deterministic)
-----------------------------------------------------------------------------
A real, if compact, HNSW: multi-layer graph, geometric level assignment, greedy
descent through upper layers, an ef-width search at layer 0, and bidirectional
neighbor links pruned to a degree cap. We COUNT distance computations (the
latency proxy) and measure recall@k against a brute-force oracle, then watch:
  1. bigger efSearch  -> higher recall, more distance comps (the dial);
  2. HNSW does FAR fewer distance comps than brute force at high recall;
  3. at large ef, HNSW recovers the exact top-k (recall 1.0).
=============================================================================
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Vector = List[float]


# --- distance, with a global counter so we can price the search --------------

class Counter:
    """Counts distance computations — our hardware-independent latency proxy."""
    def __init__(self) -> None:
        self.n = 0

    def reset(self) -> None:
        self.n = 0


DIST = Counter()


def sq_l2(a: Vector, b: Vector) -> float:
    """Squared Euclidean distance (monotone in L2, cheaper — no sqrt). Lower =
    closer. Every call is one 'distance computation'."""
    DIST.n += 1
    return sum((x - y) * (x - y) for x, y in zip(a, b))


# --- the index ---------------------------------------------------------------

@dataclass
class _Node:
    vec: Vector
    # neighbors[layer] = list of neighbor node-ids present at that layer
    neighbors: List[List[int]] = field(default_factory=list)


class HNSW:
    """A compact HNSW. M = target neighbor degree per layer (layer 0 gets 2*M,
    the standard widening at the base). efConstruction = beam width while
    building. mL scales the geometric level distribution."""

    def __init__(self, M: int = 8, ef_construction: int = 32, seed: int = 0):
        self.M = M
        self.M0 = 2 * M
        self.ef_construction = ef_construction
        self.mL = 1.0 / math.log(M)          # level ~ Exp(1/mL): sparse at top
        self.rng = random.Random(seed)
        self.nodes: List[_Node] = []
        self.entry: int = -1                 # id of the top-layer entry point
        self.top_layer: int = -1

    # ---- build helpers ----
    def _random_level(self) -> int:
        # floor(-ln(U) * mL): geometric decay -> most nodes are layer 0 only,
        # a few reach high layers (the long-range express lanes).
        return int(-math.log(self.rng.random()) * self.mL)

    def _search_layer(self, q: Vector, entry_pts: List[int], ef: int,
                      layer: int) -> List[Tuple[float, int]]:
        """Greedy best-first search within ONE layer. Returns up to `ef` nearest
        (dist, id) found, expanding the closest candidate and stopping when the
        frontier can no longer improve on the current worst result."""
        visited = set(entry_pts)
        # candidate frontier and result set as plain sorted lists (small ef).
        cand = sorted((sq_l2(q, self.nodes[p].vec), p) for p in entry_pts)
        results = list(cand)
        while cand:
            d_c, c = cand.pop(0)             # closest unexpanded candidate
            worst = results[-1][0] if results else math.inf
            if d_c > worst and len(results) >= ef:
                break                        # nothing closer can be found -> stop
            for nb in self.nodes[c].neighbors[layer]:
                if nb in visited:
                    continue
                visited.add(nb)
                d = sq_l2(q, self.nodes[nb].vec)
                if len(results) < ef or d < results[-1][0]:
                    cand.append((d, nb)); cand.sort()
                    results.append((d, nb)); results.sort()
                    if len(results) > ef:
                        results.pop()
        return results

    def _connect(self, node_id: int, layer: int, cap: int) -> None:
        """Prune node_id's neighbor list at `layer` to the `cap` nearest."""
        me = self.nodes[node_id]
        ranked = sorted((sq_l2(me.vec, self.nodes[n].vec), n)
                        for n in me.neighbors[layer])
        me.neighbors[layer] = [n for _, n in ranked[:cap]]

    def insert(self, vec: Vector) -> int:
        node_id = len(self.nodes)
        level = self._random_level()
        node = _Node(vec=vec, neighbors=[[] for _ in range(level + 1)])
        self.nodes.append(node)

        if self.entry == -1:                 # first node becomes the entry point
            self.entry, self.top_layer = node_id, level
            return node_id

        # 1) descend from the top to just above `level`, greedily (ef=1).
        ep = [self.entry]
        for lyr in range(self.top_layer, level, -1):
            ep = [self._search_layer(vec, ep, ef=1, layer=lyr)[0][1]]

        # 2) from min(level, top) down to 0: find neighbors, link both ways.
        for lyr in range(min(level, self.top_layer), -1, -1):
            found = self._search_layer(vec, ep, self.ef_construction, lyr)
            cap = self.M0 if lyr == 0 else self.M
            chosen = [n for _, n in found[:cap]]
            node.neighbors[lyr] = list(chosen)
            for n in chosen:                 # bidirectional edges, then prune n
                self.nodes[n].neighbors[lyr].append(node_id)
                self._connect(n, lyr, cap)
            ep = [n for _, n in found]       # descend from this layer's results

        # 3) a taller node becomes the new entry point.
        if level > self.top_layer:
            self.entry, self.top_layer = node_id, level
        return node_id

    # ---- query ----
    def search(self, q: Vector, k: int, ef: int) -> List[int]:
        """Return the ids of the approximate k nearest neighbors of q. Greedy
        descent through the upper layers, then an ef-width search at layer 0."""
        if self.entry == -1:
            return []
        ep = [self.entry]
        for lyr in range(self.top_layer, 0, -1):
            ep = [self._search_layer(q, ep, ef=1, layer=lyr)[0][1]]
        found = self._search_layer(q, ep, max(ef, k), layer=0)
        return [n for _, n in found[:k]]


# --- brute-force oracle + recall ---------------------------------------------

def brute_force_knn(data: List[Vector], q: Vector, k: int) -> List[int]:
    return [i for _, i in sorted((sq_l2(q, v), i) for i, v in enumerate(data))[:k]]


def recall_at_k(approx: List[int], truth: List[int]) -> float:
    return len(set(approx) & set(truth)) / len(truth)


# --- demos -------------------------------------------------------------------

def _dataset(n: int, d: int, seed: int) -> List[Vector]:
    rng = random.Random(seed)
    return [[rng.gauss(0.0, 1.0) for _ in range(d)] for _ in range(n)]


def demo_efsearch_is_the_recall_latency_dial() -> None:
    # Bigger ef -> higher recall AND more distance computations. That is the
    # whole knob: you buy recall with latency.
    data = _dataset(400, 12, seed=1)
    index = HNSW(M=8, ef_construction=40, seed=2)
    for v in data:
        index.insert(v)

    queries = _dataset(30, 12, seed=99)
    k = 10
    rows = []
    for ef in (10, 20, 40, 80):
        DIST.reset()
        total = 0.0
        for q in queries:
            truth = brute_force_knn(data, q, k)   # (also counts, so measure after)
        DIST.reset()
        for q in queries:
            approx = index.search(q, k, ef=ef)
            # recompute truth WITHOUT charging the index's counter
            saved = DIST.n
            truth = brute_force_knn(data, q, k)
            DIST.n = saved
            total += recall_at_k(approx, truth)
        rows.append((ef, total / len(queries), DIST.n // len(queries)))

    for ef, rec, comps in rows:
        print(f"  ef={ef:>3}  recall@{k}={rec:.3f}  ~{comps} distance-comps/query")
    # recall is monotonic non-decreasing in ef
    recs = [r for _, r, _ in rows]
    assert all(b >= a - 1e-9 for a, b in zip(recs, recs[1:])), recs
    # comps grow with ef (more search work)
    comps = [c for _, _, c in rows]
    assert comps[-1] > comps[0]
    print(f"[ok] efSearch is the recall<->latency dial: recall rises "
          f"{recs[0]:.2f}->{recs[-1]:.2f} as comps rise {comps[0]}->{comps[-1]}")


def demo_hnsw_beats_brute_force_on_work() -> None:
    # At a good ef, HNSW reaches high recall while touching FAR fewer vectors
    # than brute force (which scores all N every query).
    data = _dataset(800, 16, seed=7)
    index = HNSW(M=10, ef_construction=48, seed=3)
    for v in data:
        index.insert(v)
    queries = _dataset(25, 16, seed=123)
    k = 10

    DIST.reset()
    rec = 0.0
    for q in queries:
        approx = index.search(q, k, ef=48)
        saved = DIST.n
        truth = brute_force_knn(data, q, k)
        DIST.n = saved
        rec += recall_at_k(approx, truth)
    rec /= len(queries)
    hnsw_comps = DIST.n // len(queries)
    brute_comps = len(data)                 # brute force = N distance comps/query

    assert rec >= 0.90                       # high recall...
    assert hnsw_comps < brute_comps // 2     # ...at a fraction of the work
    print(f"[ok] HNSW: recall@{k}={rec:.3f} at ~{hnsw_comps} comps/query vs "
          f"brute force's {brute_comps} — sublinear search, not a full scan")


def demo_large_ef_recovers_exact_topk() -> None:
    # Crank ef up and HNSW converges to the exact answer: the approximation is a
    # budget choice, not a permanent loss.
    data = _dataset(300, 10, seed=5)
    index = HNSW(M=12, ef_construction=64, seed=4)
    for v in data:
        index.insert(v)
    queries = _dataset(20, 10, seed=55)
    k = 10
    rec = 0.0
    for q in queries:
        approx = index.search(q, k, ef=200)   # very wide beam
        truth = brute_force_knn(data, q, k)
        rec += recall_at_k(approx, truth)
    rec /= len(queries)
    assert rec >= 0.99
    print(f"[ok] at large ef, HNSW recovers the exact top-{k} "
          f"(recall={rec:.3f}) — recall is a knob, not a ceiling")


def main() -> None:
    demo_efsearch_is_the_recall_latency_dial()
    demo_hnsw_beats_brute_force_on_work()
    demo_large_ef_recovers_exact_topk()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - HNSW is a NAVIGABLE PROXIMITY GRAPH searched by greedy walk: from an entry
#   node, hop to the neighbor closest to the query until none improves. On a good
#   graph that reaches the true neighborhood in ~O(log N) hops, not O(N).
# - The HIERARCHY (layers, sparse at top -> dense at bottom) is a skip list in
#   metric space: coarse long-range hops up top, careful ef-width search at
#   layer 0. It stops the greedy walk from getting stuck far from the query.
# - efSearch is the ONE knob: the layer-0 beam width. Small ef = fast, lower
#   recall; large ef = more distance comps, higher recall. It is HNSW's `nprobe`.
# - Quote recall AND cost together: "recall@10=0.97 at ~320 comps." Latency
#   alone is meaningless — an index can be instant at terrible recall.
# - HNSW vs IVF: HNSW (graph) usually wins recall-at-latency and supports
#   incremental insert, but the edges cost MEMORY and deletes are awkward. IVF
#   (clusters + nprobe) is leaner and pairs with PQ for billion-scale on a
#   budget. HNSW when RAM allows and latency matters; IVF(+PQ) when huge/cheap.
# - Level assignment is geometric (most nodes live only at layer 0; a few reach
#   high layers as express lanes). Layer 0 uses a wider degree cap (2*M).
# - This build keeps neighbor selection simple (M nearest). Real HNSW adds a
#   diversity HEURISTIC when choosing neighbors (keep links that reach DIFFERENT
#   regions, not five neighbors in one cluster) — a recall win, same idea as
#   MMR (Day 04). That, plus a delete/tombstone story, is the extension.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Malkov & Yashunin 2016 — "Efficient and robust approximate nearest neighbor
#   search using Hierarchical Navigable Small World graphs" (the HNSW paper) —
#   https://arxiv.org/abs/1603.09320
# - pgvector — HNSW & IVFFlat index types in Postgres —
#   https://github.com/pgvector/pgvector
# - Pinecone — "Hierarchical Navigable Small Worlds (HNSW)" explainer —
#   https://www.pinecone.io/learn/series/faiss/hnsw/
# =============================================================================
