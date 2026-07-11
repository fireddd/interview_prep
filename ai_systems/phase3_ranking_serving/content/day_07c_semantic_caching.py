"""
=============================================================================
Day 07c — Semantic Caching: serve the answer you already computed
=============================================================================

Probed at: Glean, Databricks, Perplexity-style loops, and any cost/latency
review of a RAG or LLM product — "you're paying for the same question a thousand
times a day; what do you do?" Day 07 cut the cost of ONE generation (batching,
KV cache); Day 15 caches the PROMPT PREFIX. This lesson caches the whole
RESPONSE — and does it by MEANING, so paraphrases hit too.

-----------------------------------------------------------------------------
WHY EXACT-MATCH CACHING BARELY HELPS (the problem)
-----------------------------------------------------------------------------
A normal cache keys on the exact string. For natural-language queries that hit
rate is near zero: "what's our refund policy?", "how do refunds work?", and "can
I get my money back?" are three different keys for ONE answer. A SEMANTIC CACHE
keys on the query's EMBEDDING (Day 02) instead: embed the query, find the nearest
cached query by cosine similarity, and if it's close enough (>= a threshold),
return that cached answer — a HIT — skipping retrieval + generation entirely. So
paraphrases collapse to one cached response. This is the single biggest lever on
cost-per-query for a product with repetitive questions (support, docs, FAQ).

-----------------------------------------------------------------------------
THE THRESHOLD IS THE WHOLE GAME (precision vs recall vs cost)
-----------------------------------------------------------------------------
The similarity threshold trades HIT RATE against CORRECTNESS:
  - Too LOW: you serve a cached answer to a query that only LOOKS similar. The
    classic failure: "capital of France?" vs "capital of Germany?" are close in
    embedding space but need DIFFERENT answers — a false hit serves the wrong
    response. This is worse than a miss.
  - Too HIGH: almost nothing hits; you keep the savings small but stay safe.
You TUNE the threshold on a labeled set (pairs that should/shouldn't share an
answer), measuring cache PRECISION (of served hits, how many were correct) and
hit rate — exactly the recall-vs-precision framing from retrieval (Day 04/08).
A safe design errs high and, for risky domains, re-validates a hit cheaply.

-----------------------------------------------------------------------------
INVALIDATION — the other hard half
-----------------------------------------------------------------------------
A cached answer goes STALE when the underlying knowledge changes (a doc is
edited, a price updates — Day 05 freshness). A semantic cache therefore needs:
  - a TTL (expire entries so stale answers age out), and/or
  - EVENT-DRIVEN invalidation (when a source doc changes, drop cached answers that
    cited it — tie the cache entry to the chunks it was grounded on).
Never cache a PERSONALIZED or PERMISSION-SCOPED answer across users: the cache
key must include the tenant/user scope, or user B gets user A's answer (a
permission leak — Day 05). Cache the SHARED, non-personalized layer only.

-----------------------------------------------------------------------------
WHERE IT SITS (and what else caches nearby)
-----------------------------------------------------------------------------
  - EXACT response cache: same-string key, trivial, near-zero hit rate for NL.
  - SEMANTIC response cache (this lesson): embedding-keyed, catches paraphrases.
  - PROMPT/KV caching (Day 07/15): reuse the model's work on a shared prefix —
    complementary, operates a layer down, not a response cache.
Stack them: exact → semantic → generate, cheapest first.

This is a CLEARLY-LABELED IN-PROCESS MODEL. We build a semantic cache over toy
embeddings and show: it hits paraphrases an exact cache misses; the threshold
trades hit-rate against a dangerous FALSE HIT; scoping prevents cross-user leaks;
and TTL expiry ages out stale answers.
=============================================================================
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Vector = List[float]


def cosine(a: Vector, b: Vector) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


@dataclass
class _Entry:
    query: str
    embedding: Vector
    response: str
    scope: str            # tenant/user scope; a hit must match the caller's scope
    created: int          # logical time of insertion (for TTL)


@dataclass
class SemanticCache:
    """Keys on query EMBEDDING. A lookup returns a cached response iff the nearest
    entry (within the caller's scope, not expired) is >= `threshold` similar."""
    threshold: float = 0.92
    ttl: int = 1_000_000
    entries: List[_Entry] = field(default_factory=list)
    hits: int = 0
    misses: int = 0

    def get(self, embedding: Vector, scope: str, now: int) -> Optional[str]:
        best_sim, best = -1.0, None
        for e in self.entries:
            if e.scope != scope:
                continue                       # never cross scopes (no leak)
            if now - e.created > self.ttl:
                continue                       # expired
            s = cosine(embedding, e.embedding)
            if s > best_sim:
                best_sim, best = s, e
        if best is not None and best_sim >= self.threshold:
            self.hits += 1
            return best.response               # HIT
        self.misses += 1
        return None                            # MISS

    def put(self, query: str, embedding: Vector, response: str, scope: str,
            now: int) -> None:
        self.entries.append(_Entry(query, embedding, response, scope, now))

    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0


# A "backend" that is expensive: retrieval + generation. We count calls as the
# cost proxy — every cache hit is one avoided backend call.
class Backend:
    def __init__(self) -> None:
        self.calls = 0

    def answer(self, query: str) -> str:
        self.calls += 1
        return f"answer({query})"


def serve(cache: SemanticCache, backend: Backend, query: str, emb: Vector,
          scope: str, now: int) -> str:
    """The cache-aside serving path: try the cache, else call the backend and
    populate the cache."""
    cached = cache.get(emb, scope, now)
    if cached is not None:
        return cached
    resp = backend.answer(query)
    cache.put(query, emb, resp, scope, now)
    return resp


# --- toy embeddings: paraphrases are near; different topics are far ----------

# Each query maps to a hand-set unit-ish vector. Paraphrases of the same intent
# point the same way; a different question points elsewhere.
_EMB: Dict[str, Vector] = {
    "what is our refund policy":      [1.00, 0.00, 0.0, 0.0],
    "how do refunds work":           [0.99, 0.10, 0.0, 0.0],   # paraphrase (~0.995)
    "can i get my money back":       [0.98, 0.15, 0.0, 0.0],   # paraphrase (~0.988)
    "capital of france":             [0.0, 1.00, 0.0, 0.0],
    "capital of germany":            [0.0, 1.00, 0.4, 0.0],     # ~0.93 to france: tempting but WRONG
    "how do i reset my password":    [0.0, 0.00, 0.0, 1.0],
}


def emb(q: str) -> Vector:
    return _EMB[q]


# --- demos -------------------------------------------------------------------

def demo_semantic_hits_paraphrases() -> None:
    # An exact cache would miss all three phrasings; the semantic cache serves
    # the first and HITS the next two, so the backend is called ONCE.
    cache = SemanticCache(threshold=0.90)
    backend = Backend()
    for q in ("what is our refund policy", "how do refunds work",
              "can i get my money back"):
        serve(cache, backend, q, emb(q), scope="public", now=0)
    assert backend.calls == 1                  # only the first missed
    assert cache.hits == 2                      # two paraphrases hit
    print(f"[ok] semantic cache: 3 paraphrases -> {backend.calls} backend call "
          f"({cache.hits} hits) — an exact-string cache would make 3 calls")


def demo_threshold_controls_false_hits() -> None:
    # "capital of germany" is close to a cached "capital of france". A LOW
    # threshold serves France's answer to a Germany question (a false hit — wrong);
    # a proper threshold forces a miss and a correct fresh answer.
    def germany_served_answer(threshold: float) -> Tuple[str, int]:
        cache = SemanticCache(threshold=threshold)
        backend = Backend()
        serve(cache, backend, "capital of france", emb("capital of france"),
              "public", 0)
        ans = serve(cache, backend, "capital of germany",
                    emb("capital of germany"), "public", 0)
        return ans, backend.calls

    loose_ans, loose_calls = germany_served_answer(0.90)   # too low
    safe_ans, safe_calls = germany_served_answer(0.95)     # strict enough

    assert loose_ans == "answer(capital of france)"        # WRONG answer served
    assert loose_calls == 1                                # backend not consulted
    assert safe_ans == "answer(capital of germany)"        # correct, fresh
    assert safe_calls == 2
    print(f"[ok] threshold guards correctness: at 0.90 Germany got FRANCE's "
          f"answer (false hit); at 0.95 it correctly missed and answered fresh")


def demo_scope_prevents_cross_user_leak() -> None:
    # A personalized/permission-scoped answer must NOT be served to another user.
    cache = SemanticCache(threshold=0.80)
    backend = Backend()
    q, e = "what is our refund policy", emb("what is our refund policy")
    serve(cache, backend, q, e, scope="user:A", now=0)    # A's answer cached
    # Same query, different user: must MISS (different scope) -> fresh backend call.
    assert cache.get(e, scope="user:B", now=0) is None
    print("[ok] scoping: an identical query from user B misses A's cached entry "
          "(no cross-user/permission leak) — cache only the shared, unscoped layer")


def demo_ttl_expiry() -> None:
    # A cached answer ages out after its TTL so stale knowledge isn't served
    # forever (pair with event-driven invalidation on source-doc change).
    cache = SemanticCache(threshold=0.80, ttl=10)
    backend = Backend()
    q, e = "how do i reset my password", emb("how do i reset my password")
    serve(cache, backend, q, e, "public", now=0)
    assert cache.get(e, "public", now=5) is not None       # fresh -> hit
    assert cache.get(e, "public", now=20) is None          # expired -> miss
    print("[ok] TTL: a hit at t=5 becomes a MISS at t=20 after the entry expires "
          "— stale answers age out (also invalidate on source change, Day 05)")


def main() -> None:
    demo_semantic_hits_paraphrases()
    demo_threshold_controls_false_hits()
    demo_scope_prevents_cross_user_leak()
    demo_ttl_expiry()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A SEMANTIC CACHE keys on the query EMBEDDING, not the exact string, so
#   paraphrases of one question collapse to one cached response — the biggest
#   cost-per-query lever for repetitive-question products (support/docs/FAQ),
#   where exact-match hit rates are ~0.
# - The similarity THRESHOLD is the knob: too low serves a cached answer to a
#   merely-similar query (a FALSE HIT — e.g. "capital of Germany" getting France's
#   answer — worse than a miss); too high kills the hit rate. Tune it on a labeled
#   set, measuring cache PRECISION and hit rate (the Day 04/08 precision-recall
#   framing). Err high; re-validate hits in risky domains.
# - INVALIDATION is the other hard half: TTLs age answers out, and event-driven
#   invalidation drops cached answers whose grounding chunks changed (Day 05
#   freshness). Never cache a personalized/permission-scoped answer across users —
#   include the scope in the key or you leak (Day 05).
# - Stack caches cheapest-first: exact response cache -> semantic response cache ->
#   generate. Prompt/KV caching (Day 07/15) is complementary and operates a layer
#   down (reusing model work on a shared prefix), not a response cache.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - GPTCache — an open-source semantic cache for LLM apps (embedding key +
#   similarity threshold + eviction) — https://github.com/zilliztech/GPTCache
# - Zilliz/Milvus — "What is a Semantic Cache?" (design + the false-hit tradeoff)
#   — https://zilliz.com/learn/what-is-semantic-cache
# - Anthropic / OpenAI docs — prompt caching (the complementary prefix-level
#   cache, Day 15).
# =============================================================================
