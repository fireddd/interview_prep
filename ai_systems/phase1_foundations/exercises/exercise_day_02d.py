"""
Exercise — Day 2d: Filtered ANN (pre-filter vs post-filter)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the two filtered-ANN strategies a vector database must choose between,
on a provided VectorDB skeleton (records, metadata, and an exact-NN `_ann` stand-
in are given). Then feel the difference: post-filter under-fills on a selective
predicate; pre-filter always returns k.

You implement `search_post_filter` and `search_pre_filter`.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does a vector DATABASE add on top of a raw ANN index (name three)?
Q2. Why can POST-filtering (search then drop) return fewer than k results?
Q3. Why is PRE-filtering always correct, and when is it nonetheless a bad idea?
Q4. What is the production answer that gets both ANN speed and k correct results?
Q5. For an ACL filter specifically, which strategy is mandatory and why?

--- ANSWERS ---
A1. Metadata + filtering (filtered ANN), CRUD/upsert, persistence/recovery,
    sharding + replication, and freshness/consistency. (Any three.) The index
    only answers "nearest q"; the database makes it an operable system.
A2. It runs ANN for a fixed top-N, then drops results failing the predicate. If
    the predicate is SELECTIVE (few matches), almost all N are dropped, so you're
    left with fewer than k (or zero). You can over-fetch a bigger N, but you're
    guessing how big it must be.
A3. Pre-filter restricts to the matching set FIRST, then searches only those, so
    it always returns k correct matches (if k exist). It's bad when the filter is
    NON-selective (matches most of the corpus) and you do it by brute force —
    you lose the ANN speedup and pay O(matches).
A4. FILTER-AWARE / single-stage traversal: the index walk itself skips vectors
    failing the predicate (filtered HNSW, or IVF lists intersected with an
    attribute bitmap). You pick pre/post/single-stage by the filter's selectivity.
A5. PRE-filter (or single-stage filter-aware) — never post-filter. An ACL leak is
    a SECURITY incident; a forbidden vector must never enter the ranked results or
    logs, so it must be excluded BEFORE search, not dropped after.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement, on the VectorDB class:
  search_post_filter(q, k, pred, fetch_n) -> list[int]
    Call self._ann(q, fetch_n) for the top fetch_n (dist, rid); keep only rids
    whose metadata satisfies pred; return the first k of those.
  search_pre_filter(q, k, pred) -> list[int]
    Build the pool of live records whose metadata satisfies pred; call
    self._ann(q, k, pool=pool); return the rids.
`pred` takes a metadata dict and returns bool. Use self.records[rid].meta.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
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
    deleted: bool = False


class VectorDB:
    def __init__(self) -> None:
        self.records: Dict[int, _Record] = {}

    def upsert(self, rid: int, vec: Vector, meta: Optional[Dict[str, str]] = None) -> None:
        self.records[rid] = _Record(rid, vec, meta or {}, deleted=False)

    def _live(self) -> List[_Record]:
        return [r for r in self.records.values() if not r.deleted]

    def _ann(self, q: Vector, n: int, pool: Optional[List[_Record]] = None
             ) -> List[Tuple[float, int]]:
        recs = pool if pool is not None else self._live()
        return sorted((l2(q, r.vec), r.rid) for r in recs)[:n]

    def search_post_filter(self, q: Vector, k: int, pred: Predicate,
                           fetch_n: int) -> List[int]:
        # TODO(you): ANN top fetch_n, keep those satisfying pred, return first k.
        raise NotImplementedError

    def search_pre_filter(self, q: Vector, k: int, pred: Predicate) -> List[int]:
        # TODO(you): pool = live records satisfying pred; ANN over pool; return k.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefVectorDB(VectorDB):
    def search_post_filter(self, q, k, pred, fetch_n):
        hits = self._ann(q, fetch_n)
        kept = [rid for _, rid in hits if pred(self.records[rid].meta)]
        return kept[:k]

    def search_pre_filter(self, q, k, pred):
        pool = [r for r in self._live() if pred(r.meta)]
        return [rid for _, rid in self._ann(q, k, pool=pool)]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    db = _RefVectorDB()
    for i in range(200):
        db.upsert(i, [float(i), float((i * 7) % 11)],
                  {"tenant": "A" if i % 10 == 0 else "B"})
    q = [100.0, 3.0]
    want_A: Predicate = lambda m: m["tenant"] == "A"

    # selective predicate: post-filter under-fills, pre-filter fills k
    post = db.search_post_filter(q, k=5, pred=want_A, fetch_n=20)
    pre = db.search_pre_filter(q, k=5, pred=want_A)
    assert len(post) < 5
    assert len(pre) == 5
    assert all(db.records[r].meta["tenant"] == "A" for r in pre)

    # over-fetch fills post-filter, but you had to guess N
    big = db.search_post_filter(q, k=5, pred=want_A, fetch_n=100)
    assert len(big) == 5

    # a permissive predicate: both agree on the nearest k
    allow: Predicate = lambda m: True
    assert db.search_post_filter(q, 5, allow, fetch_n=5) == db.search_pre_filter(q, 5, allow)

    # if the student implemented the stubs, they must match the reference
    student = VectorDB()
    for i in range(60):
        student.upsert(i, [float(i), 0.0], {"c": "x" if i % 5 == 0 else "y"})
    try:
        sp = student.search_pre_filter([30.0, 0.0], 3, lambda m: m["c"] == "x")
        spo = student.search_post_filter([30.0, 0.0], 3, lambda m: m["c"] == "x", 10)
    except NotImplementedError:
        sp = None
    if sp is not None:
        ref = _RefVectorDB()
        for i in range(60):
            ref.upsert(i, [float(i), 0.0], {"c": "x" if i % 5 == 0 else "y"})
        assert sp == ref.search_pre_filter([30.0, 0.0], 3, lambda m: m["c"] == "x")
        assert spo == ref.search_post_filter([30.0, 0.0], 3, lambda m: m["c"] == "x", 10)


if __name__ == "__main__":
    tests()
    print("All tests passed.")
