"""
=============================================================================
Day 73 — Autocomplete / Typeahead (Machine Coding Round)
=============================================================================

Asked (in various forms) at: LinkedIn, Google, Amazon.

This is a 90-minute "machine coding" round: you build a working, tested
program end-to-end with no interviewer hand-holding. Marks are for a running
demo, clean SRP-respecting classes, and the ability to bolt on the mid-round
"live extension" without rewriting the trie engine.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the engine behind a search box's typeahead. It indexes terms, each with
a weight (popularity / frequency). Given a prefix and k, it returns the top-k
terms that start with the prefix, ranked by weight (ties broken
lexicographically). It learns from usage — inserting or incrementing a term's
weight — and supports deletion and an optional case-insensitive mode.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. insert(term, weight): index a term with an absolute weight (overwrites any
   existing weight for that term).
2. increment(term, by=1): learning-from-usage. Add `by` to the term's weight,
   creating it at that weight if absent. This can change ranking.
3. delete(term): remove a term from the index.
4. suggest(prefix, k): return up to k terms starting with `prefix`, ordered by
   weight DESCENDING, ties broken by term ASCENDING (lexicographic). An empty
   prefix ranks across all terms; a no-match prefix returns [].
5. Case-insensitivity is an option chosen at construction. When on, terms and
   prefixes are normalized (lowercased) on the way in and out.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services.
- Deterministic and unattended: no input(), fixed tie-break so output is
  stable and reproducible.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- How are ties in weight broken? (Lexicographically ascending, so results are
  deterministic.)
- Does insert set an absolute weight or add to it? (insert sets; increment
  adds — two distinct operations.)
- Should an empty prefix return the global top-k? (Yes — the root node is the
  prefix node for "".)
- Is matching case-sensitive? (Configurable; default case-sensitive.)
- Do we need results as-you-type latency guarantees? (Discuss caching top-k at
  each node vs. searching the subtree — see DESIGN.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Persistence / serialization of the trie.
- Spelling correction beyond the live-extension fuzzy/boost hook.
- Multi-word / phrase ranking, tokenization, stemming.
- Distributed sharding, network layer, concurrency/locking.
- Unicode normalization beyond str.lower().

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Personalize results by boosting terms this user clicks." Enabled by the
  Strategy seam: the ranking KEY is pluggable, so a PersonalizedRanking that
  adds a per-term bonus is a new strategy passed to suggest(). The trie,
  collection, and top-k code do not change.
- (Others they might throw:) 1-edit fuzzy tolerance (collect from a few
  neighbor prefixes), a recency decay factor in the weight, min-weight filter.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: TrieNode holds structure, Trie owns insert/collect,
  RankingStrategy owns the sort key, Autocomplete is the facade.
- Extensibility & OCP: a new ranking (personalized/recency) plugs into suggest
  with zero engine edits.
- Correctness & edge cases: top-k ordering (weight then lex), increment changes
  rank, delete, empty prefix, no-match, k larger than matches.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  TrieNode                    — children map + optional (weight, term) if a
                                terminal node marks a full indexed term.
  Trie                        — insert/increment/delete + subtree collection.
  RankingStrategy (Strategy)  — maps (term, weight) -> a sort key. Default is
                                WeightThenLex; PersonalizedRanking is the seam.
  Autocomplete                — facade: normalization + suggest orchestration.

Patterns & why:
  Trie       — prefix lookup is O(len(prefix)); all matches share a subtree.
  Strategy   — the ranking key is swappable, so personalization/recency is a
               new class, not an engine edit (OCP).
  Facade     — Autocomplete is the single public surface (normalization lives
               here, so the Trie stays a pure structure).

  Top-k with heapq: collecting the whole subtree then FULL-sorting is
  O(m log m) for m matches. We instead use a BOUNDED selection —
  heapq.nsmallest(k, ...) keeps a heap of size k, giving O(m log k). For a
  broad prefix ("a") with millions of matches and small k that is the win.

  Caching top-k at nodes (the alternative): store each node's precomputed
  top-k list so suggest is O(k). It makes reads O(k) but writes costly — an
  insert/increment must refresh every ancestor's cached list, and memory grows
  by k per node. We take the search-the-subtree approach here (simpler, writes
  are cheap); the cache is a documented optimization for read-heavy loads.

TIME BUDGET (90 min):
  10 read/clarify + sketch trie + strategy seam
  20 TrieNode + Trie.insert / increment / delete
  15 subtree collection (_collect) + bounded top-k with heapq
  10 RankingStrategy (WeightThenLex) + Autocomplete facade + case option
  20 suggest() ordering + empty/no-match + increment-changes-rank
  15 main() demo + asserts + PersonalizedRanking live extension
=============================================================================
"""

from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple


# --- Ranking strategy (the pluggable sort key) ------------------------------

class RankingStrategy(ABC):
    """Maps a candidate (term, weight) to a sort key. suggest() picks the
    SMALLEST keys, so 'better' candidates must produce smaller keys."""

    @abstractmethod
    def key(self, term: str, weight: int) -> Tuple:
        ...


class WeightThenLex(RankingStrategy):
    """Default: highest weight first, ties broken lexicographically ascending.
    -weight makes bigger weights sort smaller; term breaks ties ascending."""

    def key(self, term: str, weight: int) -> Tuple:
        return (-weight, term)


class PersonalizedRanking(RankingStrategy):
    """Live extension: add a per-term bonus for this user before ranking.
    Same shape as the default key, so it drops into suggest() unchanged."""

    def __init__(self, boosts: Dict[str, int]):
        self._boosts = boosts

    def key(self, term: str, weight: int) -> Tuple:
        return (-(weight + self._boosts.get(term, 0)), term)


# --- Trie -------------------------------------------------------------------

class TrieNode:
    __slots__ = ("children", "weight", "term")

    def __init__(self):
        self.children: Dict[str, TrieNode] = {}
        self.weight: Optional[int] = None  # set only on a terminal node
        self.term: Optional[str] = None    # the full indexed term, if terminal

    @property
    def is_terminal(self) -> bool:
        return self.weight is not None


class Trie:
    """Owns the structure and the walks. Knows nothing about ranking or case —
    it stores whatever normalized strings it is given (SRP)."""

    def __init__(self):
        self._root = TrieNode()

    def insert(self, term: str, weight: int) -> None:
        """Set an absolute weight for term (create the path if needed)."""
        node = self._root
        for ch in term:
            node = node.children.setdefault(ch, TrieNode())
        node.weight = weight
        node.term = term

    def increment(self, term: str, by: int) -> None:
        """Add `by` to term's weight, creating it at `by` if absent."""
        node = self._root
        for ch in term:
            node = node.children.setdefault(ch, TrieNode())
        node.weight = (node.weight or 0) + by
        node.term = term

    def delete(self, term: str) -> bool:
        """Unmark the terminal and prune now-dead branches. Returns existed."""
        path: List[Tuple[TrieNode, str]] = []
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
        # prune empty, non-terminal nodes bottom-up
        for parent, ch in reversed(path):
            child = parent.children[ch]
            if child.children or child.is_terminal:
                break
            del parent.children[ch]
        return True

    def find_prefix_node(self, prefix: str) -> Optional[TrieNode]:
        node = self._root
        for ch in prefix:
            node = node.children.get(ch)
            if node is None:
                return None
        return node

    def collect(self, node: TrieNode) -> List[Tuple[str, int]]:
        """All (term, weight) pairs in this subtree (iterative DFS)."""
        out: List[Tuple[str, int]] = []
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.is_terminal:
                out.append((cur.term, cur.weight))  # type: ignore[arg-type]
            stack.extend(cur.children.values())
        return out


# --- Autocomplete facade ----------------------------------------------------

class Autocomplete:
    """Public surface. Handles case-normalization and top-k selection; the
    Trie stays a pure structure and RankingStrategy owns the sort key."""

    def __init__(self, case_insensitive: bool = False,
                 ranking: Optional[RankingStrategy] = None):
        self._trie = Trie()
        self._ci = case_insensitive
        self._ranking = ranking or WeightThenLex()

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
        """Top-k terms under prefix. `ranking` overrides the default strategy
        for this call (the live-extension seam) without touching the trie."""
        if k <= 0:
            return []
        node = self._trie.find_prefix_node(self._norm(prefix))
        if node is None:
            return []
        strategy = ranking or self._ranking
        candidates = self._trie.collect(node)
        # Bounded selection: heap of size k -> O(m log k), not a full sort.
        best = heapq.nsmallest(
            k, candidates, key=lambda tw: strategy.key(tw[0], tw[1])
        )
        return [term for term, _weight in best]


# --- Demo -------------------------------------------------------------------

def main() -> None:
    ac = Autocomplete()
    ac.insert("apple", 50)
    ac.insert("app", 30)
    ac.insert("application", 20)
    ac.insert("apply", 40)
    ac.insert("banana", 100)
    ac.insert("band", 60)

    # ---- Prefix filters the candidate set --------------------------------
    assert ac.suggest("app", 10) == ["apple", "apply", "app", "application"]
    assert ac.suggest("ban", 10) == ["banana", "band"]
    print("[ok] prefix filtering")

    # ---- Top-k ordered by weight DESC ------------------------------------
    assert ac.suggest("app", 2) == ["apple", "apply"]  # 50, 40
    assert ac.suggest("app", 1) == ["apple"]
    print("[ok] top-k by weight")

    # ---- k larger than the match count returns all ----------------------
    assert ac.suggest("ban", 99) == ["banana", "band"]
    print("[ok] k > matches")

    # ---- Tie-break is lexicographic ascending ----------------------------
    tie = Autocomplete()
    tie.insert("cat", 10)
    tie.insert("car", 10)
    tie.insert("can", 10)
    assert tie.suggest("ca", 3) == ["can", "car", "cat"]  # equal weight -> lex
    assert tie.suggest("ca", 2) == ["can", "car"]
    print("[ok] lexicographic tie-break")

    # ---- Empty prefix ranks across everything ---------------------------
    assert ac.suggest("", 2) == ["banana", "band"]  # 100, 60
    print("[ok] empty prefix = global top-k")

    # ---- No-match prefix returns [] --------------------------------------
    assert ac.suggest("xyz", 5) == []
    print("[ok] no-match")

    # ---- Learning: increment changes rank --------------------------------
    assert ac.suggest("app", 1) == ["apple"]
    ac.increment("app", by=100)  # app: 30 -> 130, now the leader
    assert ac.suggest("app", 1) == ["app"]
    assert ac.suggest("app", 2) == ["app", "apple"]
    print("[ok] increment changes rank")

    # ---- increment creates an absent term --------------------------------
    ac.increment("apricot", by=5)  # did not exist
    assert ac.suggest("apr", 1) == ["apricot"]
    print("[ok] increment creates absent term")

    # ---- Delete removes a term -------------------------------------------
    assert ac.delete("apple") is True
    assert ac.delete("apple") is False  # already gone
    assert "apple" not in ac.suggest("app", 10)
    print("[ok] delete")

    # ---- Case-insensitive mode ------------------------------------------
    ci = Autocomplete(case_insensitive=True)
    ci.insert("Hello", 5)
    ci.insert("HELMET", 3)
    assert ci.suggest("he", 2) == ["hello", "helmet"]  # normalized
    assert ci.suggest("HE", 2) == ["hello", "helmet"]  # query normalized too
    print("[ok] case-insensitive")

    # ---- LIVE EXTENSION: personalized boosting, zero engine change -------
    p = Autocomplete()
    p.insert("react", 100)
    p.insert("redux", 40)
    p.insert("redis", 30)
    assert p.suggest("re", 1) == ["react"]  # default ranking
    personalized = PersonalizedRanking(boosts={"redis": 1000})
    # Same trie, a different strategy passed at query time.
    assert p.suggest("re", 1, ranking=personalized) == ["redis"]
    assert p.suggest("re", 2, ranking=personalized) == ["redis", "react"]
    # Default ranking is unaffected afterwards.
    assert p.suggest("re", 1) == ["react"]
    print("[ok] personalized ranking live extension")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A trie makes prefix lookup O(len(prefix)); every match for a prefix lives
#   in one subtree, so suggest = walk to the prefix node, then collect + rank.
# - Ranking is a Strategy. The default key (-weight, term) gives weight-desc
#   with a deterministic lexicographic tie-break. Personalization/recency is a
#   NEW RankingStrategy passed to suggest() — no trie or collection edits (OCP).
# - Use a BOUNDED top-k. heapq.nsmallest(k, ...) keeps a size-k heap for
#   O(m log k) instead of O(m log m) full-sort — the right call when a broad
#   prefix matches far more terms than k.
# - Know the read/write trade-off: caching each node's top-k makes suggest
#   O(k) but pushes cost onto every write (refresh all ancestors) and onto
#   memory. Searching the subtree keeps writes cheap; cache only if read-heavy.
# - SRP keeps it clean: Trie is pure structure, RankingStrategy owns the sort
#   key, Autocomplete owns normalization + orchestration. insert (absolute) and
#   increment (additive) are deliberately separate operations.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Trie — the prefix tree that indexes terms for typeahead
#   lookup —
#   https://en.wikipedia.org/wiki/Trie
# - Python docs: heapq module — selecting the top-k weighted completions
#   efficiently —
#   https://docs.python.org/3/library/heapq.html
# =============================================================================
