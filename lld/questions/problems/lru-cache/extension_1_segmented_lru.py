"""Extension 1 (SDE-1) — Scan-resistant Segmented LRU.

A single sequential scan — a backfill job reading a million keys once — walks the whole
cache out the back door under plain LRU. Every one-hit wonder enters at the front and
pushes a proven hot key one step closer to the tail, so a cache with a 95% hit rate wakes
up empty. Segmented LRU (SLRU) fixes it by splitting the cache into a *probation* segment
that new keys enter and a *protected* segment that keys graduate into on their second
touch. Victims are taken from probation first, so a key that was never read twice can
never displace a key that was.

The point of this extension is that it costs the cache *nothing*. `EvictionPolicy` is
already the seam, and the new policy is built by composing two `LRUPolicy` instances
rather than reaching for `_LinkedList` or `_Node` — the private list plumbing stays
private. If you found yourself editing `LRUCache`, `put`, or `_evict_one`, the Strategy
seam was not being used.

Client contract delta: none. `get`/`put`/`delete` behave exactly as documented; only the
identity of the victim changes, and the contract never promised which key that is beyond
"least recently used", which SLRU still honours within each segment. Every operation is
still O(1): a promotion is one `note_remove` plus one `note_insert` plus at most one
demotion, all constant-time on the underlying lists.

    python3 problems/lru-cache/extension_1_segmented_lru.py
"""
from __future__ import annotations

from typing import Hashable

from solution import (
    LRUCache,
    LRUPolicy,
    EmptyPolicyError,
    EvictionPolicy,
)

PROBATION = "probation"
PROTECTED = "protected"


class SegmentedLRUPolicy(EvictionPolicy):
    """Two LRU segments; a key graduates on its second touch and is demoted, never dropped.

    Composition rather than inheritance: the two segments are ordinary `LRUPolicy`
    objects, so this policy inherits their O(1) splice without knowing that a linked
    list exists. `protected_capacity` is the only tuning knob — the classic default is
    ~80% of total capacity, and the caller owns that choice because the policy is
    deliberately ignorant of the cache's capacity.
    """

    name = "slru"

    def __init__(self, protected_capacity: int) -> None:
        if protected_capacity <= 0:
            raise ValueError(f"protected_capacity must be positive, got {protected_capacity}")
        self._protected_capacity = protected_capacity
        self._probation = LRUPolicy()
        self._protected = LRUPolicy()
        self._segment: dict[Hashable, str] = {}
        self.promotions = 0
        self.demotions = 0

    # -- EvictionPolicy ----------------------------------------------------------------
    def note_insert(self, key: Hashable) -> None:
        """Everything enters on probation. Nothing is born protected."""
        self._probation.note_insert(key)
        self._segment[key] = PROBATION

    def note_access(self, key: Hashable) -> None:
        where = self._segment.get(key)
        if where is None:
            return
        if where is PROTECTED:
            self._protected.note_access(key)
            return
        # Second touch: graduate. Constant time — two dict ops and two splices.
        self._probation.note_remove(key)
        self._protected.note_insert(key)
        self._segment[key] = PROTECTED
        self.promotions += 1
        if len(self._protected) > self._protected_capacity:
            demoted = self._protected.evict()
            self._probation.note_insert(demoted)
            self._segment[demoted] = PROBATION
            self.demotions += 1

    def note_remove(self, key: Hashable) -> None:
        where = self._segment.pop(key, None)
        if where is PROBATION:
            self._probation.note_remove(key)
        elif where is PROTECTED:
            self._protected.note_remove(key)

    def evict(self) -> Hashable:
        """Probation dies first; that is the entire scan-resistance argument."""
        source = self._probation if len(self._probation) else self._protected
        if not len(source):
            raise EmptyPolicyError("no key available to evict")
        victim = source.evict()
        self._segment.pop(victim, None)
        return victim

    def __len__(self) -> int:
        return len(self._segment)

    # -- introspection for the demo ----------------------------------------------------
    def segment_of(self, key: Hashable) -> str | None:
        return self._segment.get(key)


def _warm(cache: LRUCache[str, int]) -> None:
    """Two hot keys, each read once so they have been touched twice in total."""
    cache.put("hot-a", 1)
    cache.put("hot-b", 2)
    cache.get("hot-a")
    cache.get("hot-b")


def _scan(cache: LRUCache[str, int], count: int) -> None:
    """A backfill: `count` keys written once and never read again."""
    for i in range(count):
        cache.put(f"scan-{i}", 1000 + i)


def main() -> None:
    # --- plain LRU loses the working set to the scan ----------------------------------
    plain: LRUCache[str, int] = LRUCache(4)
    _warm(plain)
    _scan(plain, 4)
    plain_live = sorted(plain.keys())
    assert plain_live == ["scan-0", "scan-1", "scan-2", "scan-3"], plain_live
    assert "hot-a" not in plain and "hot-b" not in plain
    print(f"plain LRU  after 4-key scan: {plain_live}  (working set gone)")

    # --- SLRU keeps it ----------------------------------------------------------------
    policy = SegmentedLRUPolicy(protected_capacity=2)
    slru: LRUCache[str, int] = LRUCache(4, policy=policy)
    _warm(slru)
    assert policy.segment_of("hot-a") == PROTECTED
    assert policy.segment_of("hot-b") == PROTECTED
    _scan(slru, 4)
    slru_live = sorted(slru.keys())
    assert slru_live == ["hot-a", "hot-b", "scan-2", "scan-3"], slru_live
    assert slru.get("hot-a") == 1 and slru.get("hot-b") == 2
    print(f"SLRU       after 4-key scan: {slru_live}  (working set survives)")
    print(f"           promotions={policy.promotions} demotions={policy.demotions}")

    # --- demotion, not deletion: an over-full protected segment spills to probation ----
    demo_policy = SegmentedLRUPolicy(protected_capacity=2)
    cache: LRUCache[str, int] = LRUCache(4, policy=demo_policy)
    for k in ("p", "q", "r"):
        cache.put(k, 0)
        cache.get(k)  # every key graduates
    assert demo_policy.demotions == 1, demo_policy.demotions
    assert demo_policy.segment_of("p") == PROBATION, "oldest protected key is demoted"
    assert demo_policy.segment_of("q") == PROTECTED
    assert demo_policy.segment_of("r") == PROTECTED
    assert len(cache) == 3, "demotion must not drop the key from the cache"
    assert cache.get("p") == 0, "a demoted key is still resident and readable"
    print("demotion:  p protected -> probation, still cached, re-reading re-promotes it")
    assert demo_policy.segment_of("p") == PROTECTED
    assert demo_policy.demotions == 2, "re-promoting p demotes q in turn"

    # --- the accounting the cache relies on stays exact --------------------------------
    cache.delete("q")
    assert demo_policy.segment_of("q") is None
    assert len(demo_policy) == len(cache) == 2, (len(demo_policy), len(cache))
    print(f"bookkeeping: policy len={len(demo_policy)} cache len={len(cache)} (in step)")

    # --- and the cache class itself was never touched ---------------------------------
    assert slru.stats.evictions == 2, slru.stats.evictions
    assert LRUCache(4, policy=SegmentedLRUPolicy(3)).stats.hit_rate == 0.0

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
