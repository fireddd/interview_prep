"""
Exercise — Day 3: The Building-Blocks Catalog

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Two parts:

(A) Given a design SYMPTOM (a phrase describing a problem you're facing), pick
    the right building block(s) and, for each, be able to state the ONE tradeoff
    it forces. You implement a `recommend(symptom)` that returns block keys.

(B) A hands-on model: implement an eviction-bounded cache (LRU) and show the
    tradeoff a cache forces — a bounded cache with a hot working set gets a high
    hit rate, but if the working set exceeds capacity the hit rate collapses.

Fill the stubs; the reference solution and `tests()` follow.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. You have a read-heavy endpoint whose responses rarely change and whose users
    are global. Which TWO blocks do you reach for, and what does each cost?
Q2. A burst of writes occasionally overwhelms your database. Which block absorbs
    the burst, and what new problem does it introduce?
Q3. Why is a search index (Elasticsearch) NOT your system of record, and what
    must you run to keep it correct?
Q4. What does a coordination service (ZooKeeper/etcd) give you, and why must you
    NOT put bulk data or per-request locks in it?
Q5. Your cache has a fixed memory budget. What determines whether it delivers a
    high hit rate, and what happens when the working set exceeds capacity?

--- ANSWERS ---
A1. A CACHE (buys read speed; costs staleness + invalidation) and a CDN (buys
    edge locality + origin offload; costs slow/eventual invalidation and poor
    fit for personalized data).
A2. A MESSAGE QUEUE buffers the burst and lets consumers drain at their own pace
    (backpressure). It introduces async complexity: ordering, at-least-once
    duplicates (need idempotent consumers), retries, and DLQs.
A3. It's a DERIVED store built from the DB; a dual-write or CDC pipeline keeps it
    in sync, so it's eventually consistent and can be rebuilt — never the truth.
A4. Strongly-consistent coordination: locks, leader election, membership/config.
    Consensus is low-throughput and latency-costly, so it's for a little critical
    state, not bulk data or hot-path locking (that makes it the bottleneck).
A5. The hit rate depends on whether the hot WORKING SET fits in the capacity. If
    the working set fits, most reads hit; if it exceeds capacity, LRU evicts
    entries that are still needed and the hit rate collapses (thrashing).

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import OrderedDict


def recommend(symptom: str) -> list[str]:
    """Map a symptom phrase to candidate building-block keys.

    Keys to use: 'load_balancer', 'cache', 'cdn', 'message_queue', 'database',
    'blob_store', 'search_index', 'coordination_service', 'api_gateway'.
    TODO(you): handle at least the symptoms exercised in tests().
    """
    raise NotImplementedError


class LRUCache:
    """A capacity-bounded cache with least-recently-used eviction.

    TODO(you): implement get/put with an OrderedDict; evict the LRU entry when
    over capacity; count hits and misses.
    """

    def __init__(self, capacity: int):
        raise NotImplementedError

    def get(self, key: str):
        raise NotImplementedError

    def put(self, key: str, value) -> None:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

_REF_INDEX = {
    "read-heavy-global": ["cache", "cdn"],
    "bursty-writes": ["message_queue"],
    "full-text-search": ["search_index"],
    "leader-election": ["coordination_service"],
    "large-media": ["blob_store"],
    "many-app-servers": ["load_balancer"],
    "cross-cutting-auth": ["api_gateway"],
}


def _ref_recommend(symptom: str) -> list[str]:
    return _REF_INDEX.get(symptom, [])


class _RefLRUCache:
    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._cap = capacity
        self._data: "OrderedDict[str, object]" = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: str):
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)     # mark most-recently-used
            return self._data[key]
        self.misses += 1
        return None

    def put(self, key: str, value) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        if len(self._data) > self._cap:
            self._data.popitem(last=False)  # evict least-recently-used

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0


def _simulate(cache, working_set: int, rounds: int) -> float:
    """Read keys 0..working_set-1 repeatedly; populate on miss. Return hit rate."""
    for _ in range(rounds):
        for i in range(working_set):
            k = f"k{i}"
            if cache.get(k) is None:
                cache.put(k, i)
    return cache.hit_rate


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # (A) symptom -> blocks, and each recommendation is non-empty & sensible.
    assert _ref_recommend("read-heavy-global") == ["cache", "cdn"]
    assert _ref_recommend("bursty-writes") == ["message_queue"]
    assert _ref_recommend("full-text-search") == ["search_index"]
    assert _ref_recommend("leader-election") == ["coordination_service"]
    assert _ref_recommend("unknown-symptom") == []

    # (B) LRU mechanics: capacity is enforced, LRU victim is evicted.
    c = _RefLRUCache(capacity=2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1          # touch 'a' -> 'b' is now LRU
    c.put("c", 3)                    # evicts 'b'
    assert c.get("b") is None
    assert c.get("a") == 1 and c.get("c") == 3

    # The CACHE TRADEOFF, in numbers:
    # working set FITS in capacity -> high hit rate.
    fits = _simulate(_RefLRUCache(capacity=100), working_set=50, rounds=20)
    # working set EXCEEDS capacity -> LRU thrashes, hit rate collapses.
    thrash = _simulate(_RefLRUCache(capacity=10), working_set=1000, rounds=20)
    assert fits > 0.9, fits
    assert thrash < 0.1, thrash
    assert fits > thrash * 5        # the collapse is dramatic


if __name__ == "__main__":
    tests()
    print("All tests passed.")
