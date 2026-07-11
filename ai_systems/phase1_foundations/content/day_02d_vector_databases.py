"""
=============================================================================
Day 02d — Vector Databases: the system around the index
=============================================================================

Probed at: Glean, Databricks, Pinecone/Weaviate-adjacent infra, and any loop
that follows "use a vector database" with "...okay, what IS one, and what's hard
about building it?" Day 02 built the IVF index and Day 02c built HNSW — the
ANN ALGORITHM. This lesson is the DATABASE around that algorithm: the parts an
interviewer means by "design a vector DB" that a raw index doesn't give you.

-----------------------------------------------------------------------------
AN INDEX IS NOT A DATABASE (what a vector DB actually adds)
-----------------------------------------------------------------------------
An ANN index answers one question: "nearest vectors to q." A vector DATABASE
wraps that index with everything a production system needs:

  1. METADATA + FILTERING  — each vector has attributes (tenant, ACL, category,
     timestamp), and queries filter on them ("nearest docs WHERE tenant=X AND
     lang='en'"). This — FILTERED ANN — is the hard part (below).
  2. CRUD / UPSERT         — vectors are added, re-embedded, and deleted live; the
     index must absorb changes without a full rebuild (HNSW tombstones, Day 02c).
  3. PERSISTENCE + RECOVERY— the index and vectors survive a restart (snapshot +
     WAL), not just live in RAM.
  4. SHARDING + REPLICATION— the corpus outgrows one node -> shard for capacity,
     replicate for QPS/HA. Search becomes SCATTER-GATHER across shards (below).
  5. CONSISTENCY / FRESHNESS — a just-written vector should become searchable
     within some bound; index builds lag ingestion (Day 05's freshness story).

-----------------------------------------------------------------------------
THE HARD PART: FILTERED ANN (the #1 vector-DB interview topic)
-----------------------------------------------------------------------------
"Find the nearest vectors THAT ALSO satisfy a metadata predicate." The two naive
strategies each break, and naming the failure is the senior signal:

  POST-FILTER (search then filter): run ANN for top-N, then drop results failing
    the predicate. Simple, but if the predicate is SELECTIVE (few vectors match),
    almost all N are dropped and you return FEWER than k — or nothing. You can
    over-fetch (grab top-500 to hopefully keep k after filtering), but you can't
    know how big N must be, and it wastes work.

  PRE-FILTER (filter then search): restrict to the vectors matching the predicate,
    then search only those. Always returns k correct results, but if you do it by
    brute force over the matching set it's O(matches*d) — fine when the filter is
    selective, terrible when it matches most of the corpus (you lose the ANN
    speedup entirely).

  The production answer is FILTER-AWARE / SINGLE-STAGE search: the index traversal
  itself skips vectors that fail the predicate (a filtered HNSW walk, or IVF lists
  intersected with an attribute index / bitmap). You get ANN speed AND the k
  results, choosing pre- vs post- vs single-stage by the filter's SELECTIVITY.
  (This is exactly Day 05's ACL pre-filter, generalized to arbitrary metadata —
  and for ACLs it's a SECURITY boundary, so pre-filter, never post-filter.)

-----------------------------------------------------------------------------
SHARDING: search becomes SCATTER-GATHER
-----------------------------------------------------------------------------
Split the corpus across S shards, each with its own index. A query fans out to
every shard, each returns its local top-k, and a coordinator MERGES the S*k
candidates into a global top-k. Correctness note: because "nearest" is global,
each shard must return its top-k (not top-k/S) and the merge re-ranks — the same
query-then-fetch fan-out pattern as a search engine. Recall at the shard level
still depends on each shard's efSearch/nprobe.

-----------------------------------------------------------------------------
pgvector vs a DEDICATED vector DB (the build-vs-buy tradeoff)
-----------------------------------------------------------------------------
  pgvector (Postgres extension): vectors are a COLUMN; you get SQL filtering,
    JOINs, transactions, and one system to operate. IVFFlat/HNSW indexes live in
    Postgres. Great when you already run Postgres and are at moderate scale
    (~single-node millions). Limits: scaling ANN across many nodes and very high
    QPS is not its strength.
  Dedicated (Pinecone / Milvus / Qdrant / Weaviate): purpose-built for horizontal
    sharding, high recall-at-scale, filtered-ANN, and billions of vectors — at
    the cost of running ANOTHER system, its own consistency model, and syncing it
    with your source of truth.
  Rule of thumb: start with pgvector if Postgres is already there; reach for a
  dedicated store when scale, QPS, or filtered-ANN performance forces it.

This is a CLEARLY-LABELED IN-PROCESS MODEL. We build a tiny VectorDB (exact NN
stands in for the ANN index — Day 02/02c are the index) with metadata, and
demonstrate: post-filter UNDER-FILLS while pre-filter returns k; scatter-gather
sharding merges to the SAME top-k as one index; and upsert/delete change results.
=============================================================================
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

Vector = List[float]
Predicate = Callable[[Dict[str, str]], bool]


def l2(a: Vector, b: Vector) -> float:
    return math.sqrt(sum((x - y) * (x - y) for x, y in zip(a, b)))


@dataclass
class _Record:
    rid: int
    vec: Vector
    meta: Dict[str, str]
    deleted: bool = False        # tombstone (Day 02c: HNSW deletes are lazy)


class VectorDB:
    """A vector store = an index (here, exact NN standing in for IVF/HNSW) +
    metadata + filtered query + upsert/delete. One shard's worth."""

    def __init__(self) -> None:
        self.records: Dict[int, _Record] = {}

    def upsert(self, rid: int, vec: Vector, meta: Optional[Dict[str, str]] = None) -> None:
        # Insert or REPLACE (re-embed): same id, new vector/metadata, un-deleted.
        self.records[rid] = _Record(rid, vec, meta or {}, deleted=False)

    def delete(self, rid: int) -> None:
        if rid in self.records:
            self.records[rid].deleted = True     # tombstone, not physical removal

    def _live(self) -> List[_Record]:
        return [r for r in self.records.values() if not r.deleted]

    def _ann(self, q: Vector, n: int, pool: Optional[List[_Record]] = None
             ) -> List[Tuple[float, int]]:
        """Stand-in for the ANN index: exact top-n by distance over `pool`
        (default: all live records). Real systems run IVF/HNSW here."""
        recs = pool if pool is not None else self._live()
        return sorted((l2(q, r.vec), r.rid) for r in recs)[:n]

    # ---- the two filtered-ANN strategies ----
    def search_post_filter(self, q: Vector, k: int, pred: Predicate,
                           fetch_n: int) -> List[int]:
        """Search first (top fetch_n), THEN drop non-matching. Can return < k
        when the predicate is selective — the classic under-fill."""
        hits = self._ann(q, fetch_n)
        kept = [rid for _, rid in hits if pred(self.records[rid].meta)]
        return kept[:k]

    def search_pre_filter(self, q: Vector, k: int, pred: Predicate) -> List[int]:
        """Filter to the matching set FIRST, then search only those. Always
        returns k (if k matches exist). Correct; cost scales with match count."""
        pool = [r for r in self._live() if pred(r.meta)]
        return [rid for _, rid in self._ann(q, k, pool=pool)]


def scatter_gather(shards: List[VectorDB], q: Vector, k: int,
                   pred: Predicate) -> List[int]:
    """Fan a query out to every shard, take each shard's local top-k (pre-filter
    for correctness), then MERGE into a global top-k. This is how a sharded
    vector DB stays correct: each shard returns k, the coordinator re-ranks."""
    merged: List[Tuple[float, int]] = []
    for sh in shards:
        for rid in sh.search_pre_filter(q, k, pred):
            merged.append((l2(q, sh.records[rid].vec), rid))
    merged.sort()
    return [rid for _, rid in merged[:k]]


# --- demos -------------------------------------------------------------------

def _grid_corpus(db: VectorDB, n: int, meta_of: Callable[[int], Dict[str, str]]):
    # Deterministic spread of points on a line in R^2, with per-id metadata.
    for i in range(n):
        db.upsert(i, [float(i), float((i * 7) % 11)], meta_of(i))


def demo_post_filter_underfills_prefilter_does_not() -> None:
    # A SELECTIVE predicate (only ~1 in 10 records match) makes post-filter
    # return fewer than k, while pre-filter returns a full k.
    db = VectorDB()
    _grid_corpus(db, 200, lambda i: {"tenant": "A" if i % 10 == 0 else "B"})
    q = [100.0, 3.0]
    want_tenant_A: Predicate = lambda m: m["tenant"] == "A"

    post = db.search_post_filter(q, k=5, pred=want_tenant_A, fetch_n=20)
    pre = db.search_pre_filter(q, k=5, pred=want_tenant_A)

    assert len(post) < 5            # under-filled: few of the top-20 are tenant A
    assert len(pre) == 5            # pre-filter always fills k
    assert all(db.records[r].meta["tenant"] == "A" for r in pre)
    print(f"[ok] filtered ANN: post-filter under-fills ({len(post)}/5 with "
          f"fetch_n=20) while pre-filter returns {len(pre)}/5 correct matches")


def demo_overfetch_helps_post_filter_but_is_a_guess() -> None:
    # Over-fetching (bigger fetch_n) mitigates post-filter under-fill, but you're
    # GUESSING how big N must be — the reason production prefers pre/single-stage.
    db = VectorDB()
    _grid_corpus(db, 400, lambda i: {"tenant": "A" if i % 10 == 0 else "B"})
    q = [200.0, 5.0]
    pred: Predicate = lambda m: m["tenant"] == "A"
    small = db.search_post_filter(q, k=5, pred=pred, fetch_n=15)
    large = db.search_post_filter(q, k=5, pred=pred, fetch_n=80)
    assert len(large) >= len(small)
    assert len(large) == 5
    print(f"[ok] over-fetch trades work for fill: fetch_n=15 -> {len(small)}/5, "
          f"fetch_n=80 -> {len(large)}/5 (but N is a guess -> prefer pre-filter)")


def demo_sharding_matches_single_index() -> None:
    # Scatter-gather across S shards must return the SAME global top-k as one
    # index over the whole corpus.
    n = 300
    meta = lambda i: {"tenant": "A" if i % 3 == 0 else "B"}
    q = [150.0, 4.0]
    pred: Predicate = lambda m: m["tenant"] == "A"

    single = VectorDB()
    _grid_corpus(single, n, meta)
    single_top = single.search_pre_filter(q, k=5, pred=pred)

    shards = [VectorDB(), VectorDB(), VectorDB()]
    for i in range(n):                       # round-robin the corpus across shards
        shards[i % 3].upsert(i, [float(i), float((i * 7) % 11)], meta(i))
    sharded_top = scatter_gather(shards, q, k=5, pred=pred)

    assert sharded_top == single_top         # identical global top-k
    print(f"[ok] scatter-gather over 3 shards == single index top-5 "
          f"({sharded_top}) — each shard returns k, coordinator re-ranks")


def demo_upsert_and_delete_change_results() -> None:
    # CRUD: re-embedding (upsert same id) and tombstone-delete change what a
    # query returns — a raw static index can't do this.
    db = VectorDB()
    _grid_corpus(db, 50, lambda i: {"tenant": "A"})
    q = [10.0, 0.0]
    allow: Predicate = lambda m: True

    before = db.search_pre_filter(q, k=3, pred=allow)
    # move a far record right onto the query -> it must now rank #1.
    db.upsert(999, [10.0, 0.0], {"tenant": "A"})
    after_upsert = db.search_pre_filter(q, k=3, pred=allow)
    assert after_upsert[0] == 999 and 999 not in before

    # delete it -> it disappears from results immediately (tombstone).
    db.delete(999)
    after_delete = db.search_pre_filter(q, k=3, pred=allow)
    assert 999 not in after_delete
    print(f"[ok] CRUD: upsert makes id 999 the nearest {after_upsert}; "
          f"delete (tombstone) removes it {after_delete}")


def main() -> None:
    demo_post_filter_underfills_prefilter_does_not()
    demo_overfetch_helps_post_filter_but_is_a_guess()
    demo_sharding_matches_single_index()
    demo_upsert_and_delete_change_results()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A vector DATABASE is an ANN index (Day 02 IVF / Day 02c HNSW) PLUS metadata +
#   filtering, CRUD/upsert, persistence, sharding/replication, and a freshness
#   guarantee. The index answers "nearest q"; the database makes it a system.
# - FILTERED ANN is the hard part: POST-filter (search then drop) UNDER-FILLS when
#   the predicate is selective; PRE-filter (filter then search) is correct but can
#   lose the ANN speedup on non-selective filters; production uses FILTER-AWARE
#   single-stage traversal and picks the strategy by the filter's selectivity.
#   For ACLs (Day 05) it MUST be pre-filter — a leak is a security incident.
# - SHARDING makes search SCATTER-GATHER: every shard returns its local top-k and
#   a coordinator merges/re-ranks to the global top-k (each shard returns k, not
#   k/S). Replicas add QPS/HA. It matches a single index only if each shard's
#   recall (efSearch/nprobe) is high enough.
# - CRUD is real: vectors are re-embedded (upsert) and deleted (HNSW tombstones,
#   Day 02c), and freshness bounds how fast a write becomes searchable (Day 05).
# - pgvector (vectors as a Postgres column: SQL filters, JOINs, transactions, one
#   system) vs a DEDICATED store (Pinecone/Milvus/Qdrant/Weaviate: horizontal
#   sharding, high recall-at-scale, filtered-ANN — another system to run). Start
#   with pgvector if Postgres is there; go dedicated when scale/QPS/filtered-ANN
#   forces it.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - pgvector — IVFFlat & HNSW indexes, filtering, and the iterative-scan option
#   for selective filters — https://github.com/pgvector/pgvector
# - Pinecone — "Filtering: The Missing WHERE Clause in Vector Search" (pre- vs
#   post-filtering) — https://www.pinecone.io/learn/vector-search-filtering/
# - Qdrant — "Filtrable HNSW" (filter-aware graph traversal, the single-stage
#   answer) — https://qdrant.tech/articles/filtrable-hnsw/
# - Milvus docs — architecture: sharding, segments, and scatter-gather search —
#   https://milvus.io/docs
# =============================================================================
