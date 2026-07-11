"""
Exercise — Day 7c: Semantic cache lookup

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the heart of a semantic cache: `cosine` similarity and the `lookup`
that decides HIT vs MISS. A lookup must respect the SCOPE (never serve one user's
cached answer to another) and the similarity THRESHOLD (a merely-similar query
must MISS, not get a wrong cached answer).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does a semantic cache key on the query EMBEDDING instead of the exact
    string, and what does that buy you?
Q2. What does the similarity threshold trade off? Give the classic false-hit.
Q3. Why must the cache key include the tenant/user scope?
Q4. Name two ways a cached answer goes stale and how you handle it.
Q5. How does a semantic cache relate to prompt/KV caching (Day 07/15)?

--- ANSWERS ---
A1. NL queries are phrased a thousand ways for one answer ("refund policy" vs
    "how do refunds work"), so exact-string hit rates are ~0. Keying on the
    embedding lets paraphrases (near in vector space) HIT one cached response —
    the biggest cost-per-query lever for repetitive-question products.
A2. Hit rate vs correctness. Too LOW a threshold serves a cached answer to a query
    that only LOOKS similar (e.g. "capital of Germany" getting France's answer — a
    false hit, worse than a miss); too HIGH kills the hit rate. Tune on a labeled
    set measuring cache precision and hit rate.
A3. Otherwise user B's query hits user A's personalized/permission-scoped cached
    answer — a permission leak. Include scope in the key; cache only the shared,
    non-personalized layer across users.
A4. TTL expiry (age entries out) and event-driven invalidation (drop cached
    answers whose grounding docs changed — tie the entry to the chunks it cited).
A5. Complementary. Semantic caching caches the whole RESPONSE by meaning; prompt/
    KV caching reuses the model's work on a shared prefix a layer down. Stack them
    cheapest-first: exact -> semantic -> generate.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  cosine(a, b) -> float   : cosine similarity (0.0 if either vector is zero-norm).
  lookup(entries, embedding, scope, threshold) -> Optional[str]
    entries is a list of (emb, response, scope). Among entries whose scope ==
    the query scope, find the one with the highest cosine to `embedding`; return
    its response if that similarity >= threshold, else None (a miss).
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

Vector = List[float]
Entry = Tuple[Vector, str, str]      # (embedding, response, scope)


def cosine(a: Vector, b: Vector) -> float:
    # TODO(you): cosine similarity; 0.0 if either norm is 0. Remove and implement.
    raise NotImplementedError


def lookup(entries: List[Entry], embedding: Vector, scope: str,
           threshold: float) -> Optional[str]:
    # TODO(you): nearest in-scope entry by cosine; HIT iff sim >= threshold.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_cosine(a: Vector, b: Vector) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def _ref_lookup(entries, embedding, scope, threshold):
    best_sim, best = -1.0, None
    for emb, resp, sc in entries:
        if sc != scope:
            continue
        s = _ref_cosine(embedding, emb)
        if s > best_sim:
            best_sim, best = s, resp
    return best if (best is not None and best_sim >= threshold) else None


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    refund = [1.0, 0.0, 0.0]
    refund_para = [0.99, 0.1, 0.0]       # ~0.995 to refund
    france = [0.0, 1.0, 0.0]
    germany = [0.0, 1.0, 0.4]            # ~0.93 to france

    assert abs(_ref_cosine(refund, refund) - 1.0) < 1e-12
    assert _ref_cosine([0, 0, 0], refund) == 0.0
    assert _ref_cosine(refund, france) == 0.0        # orthogonal

    entries = [(refund, "refund-answer", "public"),
               (france, "paris", "public")]

    # a paraphrase of a cached query HITS at a sane threshold
    assert _ref_lookup(entries, refund_para, "public", 0.95) == "refund-answer"
    # a merely-similar query MISSES at a strict threshold (no false hit)
    assert _ref_lookup(entries, germany, "public", 0.95) is None
    # ...but a too-low threshold FALSE-HITS france's answer
    assert _ref_lookup(entries, germany, "public", 0.90) == "paris"
    # scope isolation: same embedding, different scope -> miss
    assert _ref_lookup(entries, refund, "user:B", 0.80) is None

    # match the student stubs if implemented
    try:
        c = cosine(refund, refund)
        r = lookup(entries, refund_para, "public", 0.95)
    except NotImplementedError:
        c = None
    if c is not None:
        assert abs(cosine(refund, refund) - 1.0) < 1e-12
        assert lookup(entries, refund_para, "public", 0.95) == "refund-answer"
        assert lookup(entries, germany, "public", 0.95) is None


if __name__ == "__main__":
    tests()
    print("All tests passed.")
