"""
Machine Coding Exercise — Day 73: Autocomplete / Typeahead
Time limit: 90 minutes

Asked (in various forms) at: LinkedIn, Google, Amazon.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the engine behind a search box's typeahead. Index terms, each with a
weight (popularity). Given a prefix and k, return the top-k terms starting with
that prefix, ranked by weight descending with ties broken lexicographically.
Learn from usage by incrementing weights, support deletion, and offer an
optional case-insensitive mode. Use a TRIE, and keep the ranking key pluggable.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. insert(term, weight): set an absolute weight (overwrites).
2. increment(term, by=1): add to the weight, creating the term if absent.
3. delete(term): remove a term.
4. suggest(prefix, k): up to k terms under prefix, weight DESC, ties by term
   ASC. Empty prefix ranks globally; a no-match prefix returns [].
5. Case-insensitivity is chosen at construction; when on, normalize terms and
   prefixes.
Use a bounded top-k selection (heapq), not a full sort of the whole subtree.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic (fixed tie-break), no
input().

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Make the ranking key pluggable (Strategy). Add a PersonalizedRanking that adds
a per-term bonus and can be passed to suggest() for one call — WITHOUT editing
the trie, the subtree collection, or the top-k code.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (TrieNode vs Trie vs RankingStrategy vs
facade) | extensibility & OCP (new ranking = new class, no engine edits) |
correctness & edge cases (top-k order, increment changes rank, delete, empty
prefix, no-match, k>matches) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why a trie rather than a hash map from term -> weight for prefix queries?
Q2. What sort key gives "weight descending, ties broken lexicographically
    ascending" when you select the SMALLEST keys?
Q3. Why prefer heapq.nsmallest(k, ...) over sorted(...)[:k] for a broad prefix?
Q4. What is the trade-off of caching each node's precomputed top-k list?
Q5. How does the Strategy seam let you add personalized boosting without
    touching the trie or the collection code?

--- ANSWERS ---
A1. A trie resolves a prefix in O(len(prefix)) and localizes all matches to one
    subtree; a hash map would require scanning every key to test startswith.
A2. (-weight, term). Negating weight makes larger weights sort smaller (so they
    come first), and term ascending breaks ties deterministically.
A3. nsmallest keeps a bounded heap of size k -> O(m log k) for m matches, vs a
    full sort at O(m log m). For a short prefix matching millions with small k,
    that is a large win and less memory churn.
A4. Reads become O(k), but every insert/increment must refresh the cached list
    on all ancestor nodes, and memory grows by ~k per node. It pays off only
    for read-heavy workloads with infrequent writes.
A5. suggest() asks a RankingStrategy for each candidate's sort key. Swapping in
    a PersonalizedRanking that adds a per-term bonus changes only the key
    function; the trie structure, collection walk, and heap selection are
    unchanged (Open/Closed).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple


class RankingStrategy(ABC):
    @abstractmethod
    def key(self, term: str, weight: int) -> Tuple:
        ...


class WeightThenLex(RankingStrategy):
    def key(self, term: str, weight: int) -> Tuple:
        # TODO(you): weight desc, ties lex asc, for SMALLEST-key selection
        raise NotImplementedError


class TrieNode:
    def __init__(self):
        # TODO(you): children map, optional weight, optional stored term
        raise NotImplementedError


class Trie:
    def __init__(self):
        raise NotImplementedError

    def insert(self, term: str, weight: int) -> None:
        raise NotImplementedError

    def increment(self, term: str, by: int) -> None:
        raise NotImplementedError

    def delete(self, term: str) -> bool:
        raise NotImplementedError

    def find_prefix_node(self, prefix: str) -> Optional["TrieNode"]:
        raise NotImplementedError

    def collect(self, node: "TrieNode") -> List[Tuple[str, int]]:
        raise NotImplementedError


class Autocomplete:
    def __init__(self, case_insensitive: bool = False,
                 ranking: Optional[RankingStrategy] = None):
        # TODO(you): trie, case flag, default ranking strategy
        raise NotImplementedError

    def insert(self, term: str, weight: int = 1) -> None:
        raise NotImplementedError

    def increment(self, term: str, by: int = 1) -> None:
        raise NotImplementedError

    def delete(self, term: str) -> bool:
        raise NotImplementedError

    def suggest(self, prefix: str, k: int,
                ranking: Optional[RankingStrategy] = None) -> List[str]:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefWeightThenLex(RankingStrategy):
    def key(self, term: str, weight: int) -> Tuple:
        return (-weight, term)


class _RefPersonalized(RankingStrategy):
    def __init__(self, boosts: Dict[str, int]):
        self._boosts = boosts

    def key(self, term: str, weight: int) -> Tuple:
        return (-(weight + self._boosts.get(term, 0)), term)


class _RefNode:
    __slots__ = ("children", "weight", "term")

    def __init__(self):
        self.children: Dict[str, "_RefNode"] = {}
        self.weight: Optional[int] = None
        self.term: Optional[str] = None

    @property
    def is_terminal(self) -> bool:
        return self.weight is not None


class _RefTrie:
    def __init__(self):
        self._root = _RefNode()

    def insert(self, term: str, weight: int) -> None:
        node = self._root
        for ch in term:
            node = node.children.setdefault(ch, _RefNode())
        node.weight = weight
        node.term = term

    def increment(self, term: str, by: int) -> None:
        node = self._root
        for ch in term:
            node = node.children.setdefault(ch, _RefNode())
        node.weight = (node.weight or 0) + by
        node.term = term

    def delete(self, term: str) -> bool:
        path: List[Tuple[_RefNode, str]] = []
        node = self._root
        for ch in term:
            child = node.children.get(ch)
            if child is None:
                return False
            path.append((node, ch))
            node = child
        if not node.is_terminal:
            return False
        node.weight = None
        node.term = None
        for parent, ch in reversed(path):
            child = parent.children[ch]
            if child.children or child.is_terminal:
                break
            del parent.children[ch]
        return True

    def find_prefix_node(self, prefix: str) -> Optional[_RefNode]:
        node = self._root
        for ch in prefix:
            node = node.children.get(ch)
            if node is None:
                return None
        return node

    def collect(self, node: _RefNode) -> List[Tuple[str, int]]:
        out: List[Tuple[str, int]] = []
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.is_terminal:
                out.append((cur.term, cur.weight))  # type: ignore[arg-type]
            stack.extend(cur.children.values())
        return out


class _RefAutocomplete:
    def __init__(self, case_insensitive: bool = False,
                 ranking: Optional[RankingStrategy] = None):
        self._trie = _RefTrie()
        self._ci = case_insensitive
        self._ranking = ranking or _RefWeightThenLex()

    def _norm(self, s: str) -> str:
        return s.lower() if self._ci else s

    def insert(self, term: str, weight: int = 1) -> None:
        self._trie.insert(self._norm(term), weight)

    def increment(self, term: str, by: int = 1) -> None:
        self._trie.increment(self._norm(term), by)

    def delete(self, term: str) -> bool:
        return self._trie.delete(self._norm(term))

    def suggest(self, prefix: str, k: int,
                ranking: Optional[RankingStrategy] = None) -> List[str]:
        if k <= 0:
            return []
        node = self._trie.find_prefix_node(self._norm(prefix))
        if node is None:
            return []
        strategy = ranking or self._ranking
        candidates = self._trie.collect(node)
        best = heapq.nsmallest(
            k, candidates, key=lambda tw: strategy.key(tw[0], tw[1])
        )
        return [term for term, _w in best]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    ac = _RefAutocomplete()
    ac.insert("apple", 50)
    ac.insert("app", 30)
    ac.insert("application", 20)
    ac.insert("apply", 40)
    ac.insert("banana", 100)
    ac.insert("band", 60)

    # prefix filtering + weight order
    assert ac.suggest("app", 10) == ["apple", "apply", "app", "application"]
    assert ac.suggest("app", 2) == ["apple", "apply"]
    assert ac.suggest("app", 1) == ["apple"]
    assert ac.suggest("ban", 99) == ["banana", "band"]  # k > matches

    # lexicographic tie-break
    tie = _RefAutocomplete()
    tie.insert("cat", 10); tie.insert("car", 10); tie.insert("can", 10)
    assert tie.suggest("ca", 3) == ["can", "car", "cat"]
    assert tie.suggest("ca", 2) == ["can", "car"]

    # empty prefix = global top-k
    assert ac.suggest("", 2) == ["banana", "band"]

    # no-match
    assert ac.suggest("xyz", 5) == []

    # increment changes rank + creates absent
    assert ac.suggest("app", 1) == ["apple"]
    ac.increment("app", by=100)
    assert ac.suggest("app", 1) == ["app"]
    ac.increment("apricot", by=5)
    assert ac.suggest("apr", 1) == ["apricot"]

    # delete
    assert ac.delete("apple") is True
    assert ac.delete("apple") is False
    assert "apple" not in ac.suggest("app", 10)

    # case-insensitive
    ci = _RefAutocomplete(case_insensitive=True)
    ci.insert("Hello", 5); ci.insert("HELMET", 3)
    assert ci.suggest("he", 2) == ["hello", "helmet"]
    assert ci.suggest("HE", 2) == ["hello", "helmet"]

    # EXTENSION: personalized ranking, zero engine change
    p = _RefAutocomplete()
    p.insert("react", 100); p.insert("redux", 40); p.insert("redis", 30)
    assert p.suggest("re", 1) == ["react"]
    personalized = _RefPersonalized(boosts={"redis": 1000})
    assert p.suggest("re", 1, ranking=personalized) == ["redis"]
    assert p.suggest("re", 2, ranking=personalized) == ["redis", "react"]
    assert p.suggest("re", 1) == ["react"]  # default unaffected


if __name__ == "__main__":
    tests()
    print("All tests passed.")
