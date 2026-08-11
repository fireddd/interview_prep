"""Typeahead Autocomplete — a trie with top-K completions materialised at every node.

Central abstraction: `TrieNode`, which caches its own best-K suggestions so a keystroke is a
prefix walk and a memory read, never a subtree scan. `AutocompleteService` owns the trie, the
write lock and the fuzzy fallback used when a prefix has too few exact completions.

Patterns: Strategy (Ranker: frequency vs recency-weighted), Template Method-ish fallback chain
(exact prefix then bounded edit distance), Object Pool-free immutable value objects for results.
"""

from __future__ import annotations

import heapq
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Iterable, Iterator

# ---------------------------------------------------------------------------
# Errors and value objects
# ---------------------------------------------------------------------------


class AutocompleteError(Exception):
    """Base class for typeahead failures."""


class InvalidTermError(AutocompleteError):
    """Raised when a term is empty or contains characters outside the configured alphabet."""


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A completion offered back to the caller."""

    term: str
    score: float
    edits: int = 0  # 0 means an exact prefix match; >0 means fuzzy fallback

    def __lt__(self, other: Suggestion) -> bool:  # heap ordering: best first
        return (-self.score, self.term) < (-other.score, other.term)


@dataclass(slots=True)
class TermStats:
    """Everything a ranker is allowed to see about one term."""

    term: str
    count: int = 0
    last_seen: float = 0.0


# ---------------------------------------------------------------------------
# Ranking strategies
# ---------------------------------------------------------------------------


class Ranker(ABC):
    """Turns raw usage statistics into the score that orders suggestions."""

    @abstractmethod
    def score(self, stats: TermStats, now: float) -> float: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class FrequencyRanker(Ranker):
    """Pure popularity. Stable, and wrong the day a term stops being popular."""

    def score(self, stats: TermStats, now: float) -> float:
        return float(stats.count)


class RecencyWeightedRanker(Ranker):
    """Exponential decay on age, so yesterday's spike fades out of the suggestions."""

    def __init__(self, half_life_seconds: float = 3600.0) -> None:
        self.half_life = half_life_seconds

    def score(self, stats: TermStats, now: float) -> float:
        age = max(0.0, now - stats.last_seen)
        return stats.count * (0.5 ** (age / self.half_life))


# ---------------------------------------------------------------------------
# Trie with per-node top-K cache
# ---------------------------------------------------------------------------


class TrieNode:
    """One character of the prefix space.

    `top` is the materialised answer for this exact prefix, kept sorted best-first and capped at
    K. Caching it here is the whole design: a keystroke becomes a walk of len(prefix) pointer
    hops plus a list slice, instead of a DFS over everything under the prefix.
    """

    __slots__ = ("children", "is_term", "top")

    def __init__(self) -> None:
        self.children: dict[str, TrieNode] = {}
        self.is_term: bool = False
        self.top: list[Suggestion] = []

    def child_items(self) -> Iterator[tuple[str, TrieNode]]:
        return iter(self.children.items())


class Trie:
    """Prefix tree that maintains a top-K cache on every node along an insert path."""

    def __init__(self, k: int = 5) -> None:
        self.k = k
        self._root = TrieNode()

    @property
    def root(self) -> TrieNode:
        return self._root

    def walk(self, prefix: str) -> TrieNode | None:
        node = self._root
        for ch in prefix:
            nxt = node.children.get(ch)
            if nxt is None:
                return None
            node = nxt
        return node

    def insert_path(self, term: str) -> list[TrieNode]:
        """Create the path for `term` and return every node on it, root included."""
        node = self._root
        path = [node]
        for ch in term:
            node = node.children.setdefault(ch, TrieNode())
            path.append(node)
        node.is_term = True
        return path

    def refresh(self, path: Iterable[TrieNode], suggestion: Suggestion) -> None:
        """Push a (re)scored suggestion into the top-K cache of every node on its path."""
        for node in path:
            merged = [s for s in node.top if s.term != suggestion.term]
            merged.append(suggestion)
            merged.sort()
            node.top = merged[: self.k]


# ---------------------------------------------------------------------------
# Fuzzy matching (bounded edit distance over the trie)
# ---------------------------------------------------------------------------


class FuzzyMatcher:
    """Bounded-edit-distance search for *prefix* nodes, using one incremental DP row per node.

    Two things make this cheap enough to run on a keystroke. First, a row whose minimum already
    exceeds the budget prunes its entire subtree. Second, once a node's prefix is within budget
    we stop descending and hand back the node itself — its cached top-K already summarises
    everything beneath it, so the fuzzy path reuses the same materialised answer the exact path
    does. Only runs when exact prefix matching returned fewer than the requested number of hits.
    """

    def __init__(self, max_edits: int = 1) -> None:
        self.max_edits = max_edits

    def search(self, trie: Trie, prefix: str) -> list[tuple[TrieNode, int]]:
        """Return (node, edits) for the shallowest nodes whose path is within the edit budget."""
        results: list[tuple[TrieNode, int]] = []
        first_row = list(range(len(prefix) + 1))
        for ch, child in trie.root.child_items():
            self._descend(child, ch, first_row, prefix, results)
        return results

    def _descend(
        self,
        node: TrieNode,
        letter: str,
        prev_row: list[int],
        prefix: str,
        out: list[tuple[TrieNode, int]],
    ) -> None:
        row = [prev_row[0] + 1]
        for i in range(1, len(prefix) + 1):
            cost = 0 if prefix[i - 1] == letter else 1
            row.append(min(row[i - 1] + 1, prev_row[i] + 1, prev_row[i - 1] + cost))
        if row[-1] <= self.max_edits:
            # Accepted. Its subtree is covered by node.top, so do not descend or we double count.
            out.append((node, row[-1]))
            return
        # Prune: if no cell can still reach the budget, this whole subtree is hopeless.
        if min(row) <= self.max_edits:
            for ch, child in node.child_items():
                self._descend(child, ch, row, prefix, out)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class AutocompleteService:
    """Query-time reads are lock-free-ish list reads; writes take the lock.

    Thread safety: `_lock` guards the trie's node caches and the stats map. Reads copy the
    cached list under the lock so a concurrent `record` cannot mutate a list mid-iteration.
    """

    def __init__(
        self,
        k: int = 5,
        ranker: Ranker | None = None,
        clock: Callable[[], float] = time.monotonic,
        max_edits: int = 1,
    ) -> None:
        self._trie = Trie(k)
        self._stats: dict[str, TermStats] = {}
        self._paths: dict[str, list[TrieNode]] = {}
        self._ranker: Ranker = ranker or FrequencyRanker()
        self._clock = clock
        self._fuzzy = FuzzyMatcher(max_edits)
        self._lock = threading.RLock()

    # -- write path --------------------------------------------------------
    def record(self, term: str, weight: int = 1) -> Suggestion:
        """Register one usage of `term`, refreshing every cached top-K it appears in."""
        term = term.strip().lower()
        if not term or any(ch.isspace() for ch in term):
            raise InvalidTermError(f"term must be a non-empty single token, got {term!r}")
        with self._lock:
            stats = self._stats.get(term)
            if stats is None:
                stats = self._stats[term] = TermStats(term)
                self._paths[term] = self._trie.insert_path(term)
            stats.count += weight
            stats.last_seen = self._clock()
            suggestion = Suggestion(term, self._ranker.score(stats, stats.last_seen))
            self._trie.refresh(self._paths[term], suggestion)
            return suggestion

    def set_ranker(self, ranker: Ranker) -> None:
        """Swap the scoring policy and rebuild every cache. Expensive; a control-plane action."""
        with self._lock:
            self._ranker = ranker
            now = self._clock()
            for node in self._all_nodes():
                node.top = []
            for term, stats in self._stats.items():
                self._trie.refresh(self._paths[term], Suggestion(term, ranker.score(stats, now)))

    def _all_nodes(self) -> Iterator[TrieNode]:
        stack = [self._trie.root]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(node.children.values())

    # -- read path ---------------------------------------------------------
    def suggest(self, prefix: str, limit: int | None = None) -> list[Suggestion]:
        """Exact prefix completions from the node cache, topped up with fuzzy matches."""
        prefix = prefix.strip().lower()
        limit = limit or self._trie.k
        with self._lock:
            node = self._trie.walk(prefix)
            exact = list(node.top[:limit]) if node else []
            if len(exact) >= limit:
                return exact
            return exact + self._fuzzy_fill(prefix, exact, limit)

    def _fuzzy_fill(self, prefix: str, exact: list[Suggestion], limit: int) -> list[Suggestion]:
        """Caller must hold the lock. Fills the tail of a thin result set with near misses."""
        seen = {s.term for s in exact}
        candidates: list[Suggestion] = []
        for node, edits in self._fuzzy.search(self._trie, prefix):
            if edits == 0:
                continue  # that is the exact node; already handled
            for cached in node.top:
                if cached.term in seen:
                    continue
                seen.add(cached.term)
                # Penalise per edit so a typo correction never outranks a true prefix match.
                candidates.append(Suggestion(cached.term, cached.score / (1 + edits), edits))
        return heapq.nsmallest(limit - len(exact), candidates)

    def stats_for(self, term: str) -> TermStats | None:
        with self._lock:
            return self._stats.get(term)

    @property
    def vocabulary_size(self) -> int:
        with self._lock:
            return len(self._stats)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Injectable monotonic clock so recency decay is testable without sleeping."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


SEED_TRAFFIC: list[tuple[str, int]] = [
    ("python", 120),
    ("pytorch", 90),
    ("pytest", 60),
    ("pypi", 40),
    ("pyramid", 10),
    ("java", 200),
    ("javascript", 150),
    ("jazz", 5),
]


def demo() -> None:
    clock = FakeClock()
    service = AutocompleteService(k=3, ranker=FrequencyRanker(), clock=clock)
    for term, weight in SEED_TRAFFIC:
        service.record(term, weight)
    print(f"seeded {service.vocabulary_size} terms, top-K cache size K=3")

    # --- happy path: a keystroke is a prefix walk plus a cached read -------
    for prefix in ("p", "py", "pyt", "ja"):
        names = [s.term for s in service.suggest(prefix)]
        print(f"suggest({prefix!r}) -> {names}")

    top_py = service.suggest("py")
    assert [s.term for s in top_py] == ["python", "pytorch", "pytest"], top_py
    assert all(s.edits == 0 for s in top_py), "prefix hits must be exact"
    print("cached top-3 for 'py' is ordered by frequency, as expected")

    # --- the cache really is materialised at each node --------------------
    node = service._trie.walk("pyt")  # noqa: SLF001 - inspecting internals for the demo
    assert node is not None and [s.term for s in node.top] == ["python", "pytorch", "pytest"]
    print("node 'pyt' stores its own answer: no subtree scan happens on a keystroke")

    # --- a new query re-sorts every ancestor's cache -----------------------
    for _ in range(3):
        service.record("pytest", 40)
    after = [s.term for s in service.suggest("py")]
    assert after[0] == "pytest", f"pytest should now lead, got {after}"
    print(f"after a pytest surge, suggest('py') -> {after}")

    # --- edge case 1: typo falls through to bounded fuzzy matching ---------
    fuzzy = service.suggest("jazs")
    assert fuzzy and fuzzy[0].term == "jazz" and fuzzy[0].edits == 1, fuzzy
    print(f"typo 'jazs' -> {fuzzy[0].term!r} at edit distance {fuzzy[0].edits} (fuzzy fallback)")

    # --- edge case 2: a thin prefix is topped up rather than left short ----
    thin = service.suggest("pyr")
    assert thin[0].term == "pyramid", thin
    assert len(thin) > 1 and any(s.edits > 0 for s in thin[1:]), "tail should be fuzzy fill"
    print(f"thin prefix 'pyr' -> {[(s.term, s.edits) for s in thin]}")

    # --- edge case 3: unknown prefix with no near miss returns empty -------
    assert service.suggest("zzzz") == [], "no completions and nothing within one edit"
    print("unknown prefix 'zzzz' -> [] (no exact hits, nothing within one edit)")

    # --- edge case 4: invalid input is rejected loudly ---------------------
    try:
        service.record("two words")
        raise AssertionError("multi-token term should have been rejected")
    except InvalidTermError as exc:
        print(f"rejected bad term: {exc}")

    # --- swapping the ranker changes the answer, same data ----------------
    clock.advance(21600)  # six half-lives since every term was last seen
    service.record("pyramid", 1)  # ...except this one, just now
    service.set_ranker(RecencyWeightedRanker(half_life_seconds=3600.0))
    recency = [s.term for s in service.suggest("py")]
    assert recency[0] == "pyramid", f"recency ranker should surface the fresh term, got {recency}"
    print(f"switched to RecencyWeightedRanker: suggest('py') -> {recency}")

    freq_stats = service.stats_for("python")
    assert freq_stats is not None and freq_stats.count == 120, "raw counts survive a ranker swap"
    print("raw TermStats untouched by the swap; only the derived scores were rebuilt")

    print("all typeahead invariants hold")


if __name__ == "__main__":
    demo()
