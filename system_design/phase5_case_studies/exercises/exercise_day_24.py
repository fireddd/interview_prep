"""
Exercise — Day 24: Typeahead / Autocomplete (trie + top-k)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: a trie whose every node caches the TOP-K completions of
its subtree by frequency, so suggest(prefix) is O(len(prefix) + k) — it returns
the cached list without scanning all matching terms.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why cache top-k AT EACH NODE instead of finding all matches then sorting?
Q2. What is the read complexity of suggest with the cached-top-k trie?
Q3. Why is autocomplete extremely read-heavy, and what follows for the write path?
Q4. What is prefix SHARDING and what does it buy you?
Q5. Explain the freshness-vs-cost tradeoff and how offline aggregation resolves it.

--- ANSWERS ---
A1. Finding all matches then sorting is O(#matches log #matches) PER keystroke —
    hopeless at ~900k suggest calls/sec. Caching top-k at each node moves that
    work to build time; a query just returns the precomputed list.
A2. O(len(prefix) + k): walk down len(prefix) nodes, return the node's cached
    list of size k. Independent of how many terms share the prefix.
A3. Suggestions fire on every keystroke (thousands of reads per term update), so
    the read path must be a fast in-memory trie; writes (popularity updates) are
    batched offline and merged, not applied per query.
A4. Partitioning the trie by leading characters so a query touches exactly one
    shard (routed by prefix); hot prefixes get more replicas. It bounds per-node
    memory and spreads load.
A5. Rebuilding caches on every query is too expensive; but instant freshness
    isn't required. Aggregate popularity OFFLINE (hourly/daily) and rebuild/merge
    the top-k caches, so new/trending terms appear with bounded staleness at a
    fraction of the cost.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from typing import Dict, List, Tuple


class TrieNode:
    def __init__(self) -> None:
        # TODO(you): children map, cached top_k list of (score, term), is_word.
        raise NotImplementedError


class AutocompleteTrie:
    def __init__(self, k: int = 5):
        # TODO(you): root, k.
        raise NotImplementedError

    def insert(self, term: str, score: int) -> None:
        # TODO(you): walk/create path; refresh each prefix node's top-k.
        raise NotImplementedError

    def suggest(self, prefix: str) -> List[Tuple[str, int]]:
        # TODO(you): walk to prefix node; return cached top-k as (term, score).
        raise NotImplementedError


def merge_top_k(existing: List[Tuple[int, str]], updates: List[Tuple[int, str]],
                k: int) -> List[Tuple[int, str]]:
    """Merge (score, term) lists; keep best k by score then term."""
    # TODO(you)
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefNode:
    __slots__ = ("children", "top_k", "is_word", "score")

    def __init__(self):
        self.children: Dict[str, _RefNode] = {}
        self.top_k: List[Tuple[int, str]] = []
        self.is_word = False
        self.score = 0


class _RefTrie:
    def __init__(self, k: int = 5):
        self._root = _RefNode()
        self._k = k

    def _offer(self, node: _RefNode, score: int, term: str) -> None:
        node.top_k = [(s, t) for (s, t) in node.top_k if t != term]
        node.top_k.append((score, term))
        node.top_k.sort(key=lambda st: (-st[0], st[1]))
        del node.top_k[self._k:]

    def insert(self, term: str, score: int) -> None:
        node = self._root
        path = [node]
        for ch in term:
            node = node.children.setdefault(ch, _RefNode())
            path.append(node)
        node.is_word = True
        node.score = score
        for p in path:
            self._offer(p, score, term)

    def suggest(self, prefix: str) -> List[Tuple[str, int]]:
        node = self._root
        for ch in prefix:
            node = node.children.get(ch)
            if node is None:
                return []
        return [(t, s) for (s, t) in node.top_k]


def _ref_merge(existing, updates, k):
    best: Dict[str, int] = {}
    for score, term in list(existing) + list(updates):
        best[term] = max(best.get(term, score), score)
    merged = sorted(((s, t) for t, s in best.items()), key=lambda st: (-st[0], st[1]))
    return merged[:k]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    trie = _RefTrie(k=3)
    for term, score in [("cat", 90), ("car", 100), ("card", 70),
                        ("care", 60), ("cart", 80), ("dog", 50)]:
        trie.insert(term, score)

    # top-k by frequency
    assert trie.suggest("car") == [("car", 100), ("cart", 80), ("card", 70)]
    # narrowing
    assert trie.suggest("ca")[0] == ("car", 100)
    assert trie.suggest("card") == [("card", 70)]
    # unknown prefix
    assert trie.suggest("xyz") == []

    # incremental update refreshes cache
    trie.insert("card", 999)
    assert trie.suggest("car")[0] == ("card", 999)

    # offline merge
    y = [(100, "car"), (80, "cart"), (70, "card")]
    t = [(150, "cargo"), (90, "car")]
    assert _ref_merge(y, t, 3) == [(150, "cargo"), (100, "car"), (80, "cart")]


if __name__ == "__main__":
    tests()
    print("All tests passed.")
