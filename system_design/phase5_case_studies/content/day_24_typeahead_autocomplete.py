"""
=============================================================================
Day 24 — Design Typeahead / Search Autocomplete
=============================================================================

Probed at: Google, Amazon, Meta, Uber, LinkedIn.

The "as-you-type suggestions" question. The 7-step frame matters, but the deep
dive is a specific data-structure problem: serve the TOP-K most popular
completions for a prefix in single-digit milliseconds, over billions of queries,
while keeping suggestions reasonably FRESH.

We walk the frame, then build the HARD PART: a TRIE where each node caches its
top-k completions by frequency, so a lookup is O(prefix length), not a scan of
all matches. We also model prefix SHARDING and the freshness-vs-cost tradeoff.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - suggest(prefix, k) -> the k most popular query completions of `prefix`,
     ranked by frequency (popularity).
   - Ingest query stream to update popularity (what people actually search).
   - Optional: personalization, typo tolerance, recency weighting (out of core).

2) NON-FUNCTIONAL REQUIREMENTS
   - VERY low latency (< ~10 ms, ideally < 5) — it fires on every keystroke.
   - READ-HEAVY: suggestion reads dwarf term updates (~thousands:1).
   - Freshness: new trending terms should appear within minutes/hours, not
     instantly — a small staleness is acceptable for a big cost saving.
   - Scale: billions of queries/day; millions of distinct terms.

3) CAPACITY ESTIMATION
   - 5B searches/day => ~58k/sec. Each keystroke triggers a suggest => multiply
     by ~query length (~15 keystrokes) => ~900k suggest calls/sec. => must be an
     in-memory prefix structure with precomputed top-k, not a DB LIKE 'pre%'.
   - Distinct terms ~ 100M; a trie with cached top-k per node is a few GB —
     shard by first 1-2 characters across nodes (prefix sharding).
   - Popularity updates are batched offline (aggregate a day of logs) and the
     trie rebuilt/merged — that's the freshness-vs-cost lever.

4) API
   - GET /suggest?q={prefix}&k={k} -> [ {term, score}, ... ]
   - (ingest) query logs -> offline aggregation -> term frequencies

5) DATA MODEL
   - Trie: node per character; each node caches top-k (term, freq) of the
     subtree beneath it. Lookup = walk to the prefix node, return its cache.
   - term_freq: term -> frequency (source of truth, updated from logs)

6) HIGH-LEVEL DESIGN
   query logs ─▶ [offline aggregation] ─▶ term frequencies ─▶ BUILD trie
                    (hourly/daily)                              (top-k per node)
                                                                    │
   user types "ca" ─▶ [Suggest svc] ── route by prefix shard ──▶ [Trie replica]
                                        (shard on first chars)      walk to "ca"
                                                                    return cached
                                                                    top-k (O(len))

7) DEEP DIVE & BOTTLENECKS — the HARD PART: trie + cached top-k + sharding
   - Naive: on each keystroke, find all terms with the prefix and sort by freq.
     O(#matches log #matches) per call — far too slow for 900k calls/sec.
   - TRIE with PRECOMPUTED TOP-K: store at each node the k best completions of
     its subtree. A suggest is: walk the prefix (O(len)), return the node's
     cached list — O(prefix length + k), independent of how many terms match.
     This is the whole trick.
   - PREFIX SHARDING: partition the trie by leading characters (a-f on shard 1,
     g-m on shard 2, ...) so no single node holds the whole tree; route queries
     by prefix. Hot prefixes ("a", "the") get more replicas.
   - FRESHNESS vs COST: rebuilding the trie's top-k caches on every single query
     is prohibitively expensive. Instead aggregate popularity OFFLINE (hourly/
     daily) and rebuild/merge — new terms appear with bounded staleness for a
     large compute saving. Sampling the write stream trims cost further.

Below: a runnable trie with per-node cached top-k, proving O(prefix)-ish reads
that don't scan all matches, incremental inserts, and a freshness knob.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


class TrieNode:
    """A trie node caching the top-k completions of the subtree beneath it.

    `top_k` holds (negative-free) (score, term) pairs kept sorted best-first so a
    suggest just returns this list — no subtree scan at query time."""

    __slots__ = ("children", "top_k", "is_word", "score")

    def __init__(self) -> None:
        self.children: Dict[str, "TrieNode"] = {}
        self.top_k: List[Tuple[int, str]] = []   # (score, term), best first
        self.is_word: bool = False
        self.score: int = 0


class AutocompleteTrie:
    """Prefix trie with precomputed top-k per node. suggest(prefix) walks to the
    prefix node and returns its cached list in O(prefix length + k) — it does NOT
    enumerate or sort all matching terms at query time."""

    def __init__(self, k: int = 5):
        self._root = TrieNode()
        self._k = k
        self.nodes_scanned_last_query = 0        # instrumentation for the demo

    def insert(self, term: str, score: int) -> None:
        """Add/replace a term with a popularity score, refreshing cached top-k
        along the term's path. This is the offline BUILD/MERGE step."""
        # walk/create the path, marking the leaf as a word
        node = self._root
        path = [node]
        for ch in term:
            node = node.children.setdefault(ch, TrieNode())
            path.append(node)
        node.is_word = True
        node.score = score
        # refresh each prefix node's cached top-k with this (score, term)
        for prefix_node in path:
            self._offer(prefix_node, score, term)

    def _offer(self, node: TrieNode, score: int, term: str) -> None:
        """Insert/replace (score, term) into a node's cached top-k, keep best k."""
        # remove any existing entry for this term (score may have changed)
        node.top_k = [(s, t) for (s, t) in node.top_k if t != term]
        node.top_k.append((score, term))
        # sort best-first: higher score, then lexicographic for ties/determinism
        node.top_k.sort(key=lambda st: (-st[0], st[1]))
        del node.top_k[self._k:]

    def suggest(self, prefix: str) -> List[Tuple[str, int]]:
        """Return cached top-k completions of `prefix` as (term, score), best
        first. O(len(prefix) + k): walk to the node, return its list."""
        node = self._root
        self.nodes_scanned_last_query = 0
        for ch in prefix:
            self.nodes_scanned_last_query += 1
            node = node.children.get(ch)
            if node is None:
                return []                        # no term with this prefix
        return [(t, s) for (s, t) in node.top_k]


# --- Prefix sharding (route a query to the shard owning its prefix) -----------

def shard_for_prefix(prefix: str, num_shards: int) -> int:
    """Deterministically map a prefix to a shard by its FIRST character.

    Real systems shard on leading chars so a query touches exactly one shard and
    hot prefixes can be replicated. Empty prefix -> shard 0."""
    if not prefix:
        return 0
    return (ord(prefix[0].lower()) - ord("a")) % num_shards if prefix[0].isalpha() \
        else 0


class ShardedAutocomplete:
    """A ring of independent tries keyed by prefix. Demonstrates that a query
    routes to ONE shard (no cross-shard scatter for a given prefix)."""

    def __init__(self, num_shards: int, k: int = 5):
        self._shards = [AutocompleteTrie(k) for _ in range(num_shards)]
        self._n = num_shards

    def insert(self, term: str, score: int) -> None:
        self._shards[shard_for_prefix(term, self._n)].insert(term, score)

    def suggest(self, prefix: str) -> List[Tuple[str, int]]:
        return self._shards[shard_for_prefix(prefix, self._n)].suggest(prefix)


# --- Importable helper: pure top-k merge (offline rebuild primitive) ----------

def merge_top_k(existing: List[Tuple[int, str]], updates: List[Tuple[int, str]],
                k: int) -> List[Tuple[int, str]]:
    """Merge two (score, term) lists, keep the best k by score then term.

    The core of an OFFLINE rebuild/merge: combine yesterday's cache with today's
    fresh counts. Pure and deterministic."""
    best: Dict[str, int] = {}
    for score, term in list(existing) + list(updates):
        best[term] = max(best.get(term, score), score)  # latest/higher wins
    merged = sorted(((s, t) for t, s in best.items()), key=lambda st: (-st[0], st[1]))
    return merged[:k]


# --- Demos -------------------------------------------------------------------

def _seed() -> AutocompleteTrie:
    trie = AutocompleteTrie(k=3)
    # (term, popularity) — deterministic, no randomness.
    for term, score in [
        ("cat", 90), ("car", 100), ("card", 70), ("care", 60), ("cart", 80),
        ("dog", 50), ("dove", 30), ("door", 40),
    ]:
        trie.insert(term, score)
    return trie


def demo_top_k_by_frequency() -> None:
    trie = _seed()
    # Prefix "car": top-3 by popularity are car(100), cart(80), card(70).
    out = trie.suggest("car")
    assert out == [("car", 100), ("cart", 80), ("card", 70)], out
    print(f"[ok] top-k by frequency for 'car': {out}")


def demo_read_is_prefix_length_not_scan() -> None:
    trie = _seed()
    trie.suggest("car")
    # A suggest touches only len(prefix) nodes, NOT all matching terms — the
    # whole point of caching top-k at each node.
    assert trie.nodes_scanned_last_query == 3     # 'c','a','r'
    # Even though 4 terms start with "car", we scanned 3 nodes, not 4 matches.
    print(f"[ok] suggest scanned {trie.nodes_scanned_last_query} nodes "
          f"(= len('car')), not all matches")


def demo_prefix_narrows() -> None:
    trie = _seed()
    assert [t for t, _ in trie.suggest("ca")][0] == "car"     # broad
    assert trie.suggest("card") == [("card", 70)]             # narrow
    assert trie.suggest("xyz") == []                          # no match
    print("[ok] longer prefix narrows suggestions; unknown prefix -> []")


def demo_incremental_update_refreshes_cache() -> None:
    trie = _seed()
    # "card" surges in popularity and should climb the cached top-k for "car".
    trie.insert("card", 999)
    out = trie.suggest("car")
    assert out[0] == ("card", 999)                # cache refreshed on insert
    print(f"[ok] incremental update: 'card' surged to top -> {out[0]}")


def demo_prefix_sharding_routes_to_one_shard() -> None:
    sharded = ShardedAutocomplete(num_shards=4, k=3)
    for term, score in [("cat", 90), ("car", 100), ("dog", 50), ("apple", 200)]:
        sharded.insert(term, score)
    # A "ca" query resolves within a single shard (no cross-shard scatter).
    assert sharded.suggest("ca") == [("car", 100), ("cat", 90)]
    assert sharded.suggest("app") == [("apple", 200)]
    # 'c' and 'a' route to different shards deterministically.
    assert shard_for_prefix("car", 4) != shard_for_prefix("apple", 4)
    print("[ok] prefix sharding: each prefix routes to exactly one shard")


def demo_freshness_merge_helper() -> None:
    # Offline rebuild: merge yesterday's cache with today's fresh counts.
    yesterday = [(100, "car"), (80, "cart"), (70, "card")]
    today = [(150, "cargo"), (90, "car")]         # 'cargo' trends; 'car' updated
    merged = merge_top_k(yesterday, today, k=3)
    assert merged == [(150, "cargo"), (100, "car"), (80, "cart")]
    print(f"[ok] offline merge (freshness knob): {merged}")


def main() -> None:
    demo_top_k_by_frequency()
    demo_read_is_prefix_length_not_scan()
    demo_prefix_narrows()
    demo_incremental_update_refreshes_cache()
    demo_prefix_sharding_routes_to_one_shard()
    demo_freshness_merge_helper()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The trick is PRECOMPUTED TOP-K per trie node: a suggest walks the prefix and
#   returns the node's cached list in O(prefix length + k) — it never enumerates
#   or sorts all matching terms at query time (demo asserts the node count).
# - Naive "find all matches, sort by frequency" is O(#matches log #matches) per
#   keystroke — hopeless at ~900k suggest calls/sec. Caching top-k moves that
#   cost OFFLINE (at build time).
# - PREFIX SHARDING partitions the trie by leading characters so a query hits one
#   shard; hot prefixes ("a", "the") get extra replicas. No cross-shard scatter.
# - FRESHNESS vs COST is the key tradeoff: don't rebuild caches per query.
#   Aggregate popularity offline (hourly/daily) and merge — new/trending terms
#   appear with bounded staleness for a large compute saving (merge_top_k helper).
# - It's extremely READ-HEAVY (thousands of reads per update), so optimize the
#   read path relentlessly (in-memory trie replicas) and batch the writes.
# - Extensions to name: typo tolerance (edit-distance / fuzzy trie), personalized
#   and recency-weighted ranking, and sampling the write stream to cut cost.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Elasticsearch Reference — "Completion field type": the FST-backed
#   completion suggester that serves prefix autocomplete from memory (the
#   production analog of our top-k trie) —
#   https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/completion
# - Mike McCandless — "Using Finite State Transducers in Lucene": how a minimal
#   FST compresses a sorted prefix dictionary for fast as-you-type lookup —
#   https://blog.mikemccandless.com/2010/12/using-finite-state-transducers-in.html
# =============================================================================
