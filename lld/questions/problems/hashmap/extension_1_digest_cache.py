"""Extension 1 (SDE-1) — A digest cache for keys that are expensive to hash.

Keys here are long strings (session blobs, canonicalised URLs, serialised composite keys), and
`stable_hash` runs blake2b over `repr(key)` — O(len(key)) every single time it is called. The map
calls it far more often than the caller does: once per `__setitem__`, once per lookup, and once
per surviving entry on *every* rehash. Growing from 8 slots to 512 re-digests the whole table
seven times over. That is the cost this extension removes.

The seam is already there: `HashMap` takes `hash_fn` as a plain callable, not an interface, so a
memoising wrapper is a decorator around a function and the map never learns it happened. Nothing
in `HashMap`, `CollisionStrategy` or either collision plan changes.

Why the memo is not circular: the memo is a `dict` keyed by the key object, so it pays CPython's
built-in `hash()` — which for `str` is computed once and cached on the object itself — in order to
skip a blake2b digest over hundreds of bytes. Cheap hash guarding an expensive one.

Why it is sound: the map already requires immutable keys (`K` is bound to `Hashable`, and a key
mutated after insertion is unfindable regardless). Caching the digest does not add that
requirement, it only makes the consequence of breaking it arrive sooner.

Client contract delta: none. `get`, `pop`, `setdefault` and `items()` behave identically; the map
is not even aware it has a cache. That is the tell that this was a well-placed extension point.

    python3 problems/hashmap/extension_1_digest_cache.py
"""
from __future__ import annotations

from typing import Callable, Hashable

from solution import HashMap, OpenAddressing, stable_hash

_ABSENT = object()  # a local Null Object: `None` is a legal digest cache miss marker for nothing


class CountingHash:
    """Instrumentation only: counts how many times the *real* digest was computed."""

    __slots__ = ("_inner", "calls")

    def __init__(self, inner: Callable[[Hashable], int]) -> None:
        self._inner = inner
        self.calls = 0

    def __call__(self, key: Hashable) -> int:
        self.calls += 1
        return self._inner(key)


class CachedHash:
    """Decorator over a hash function: compute a key's digest at most once.

    Bounded on purpose. An unbounded memo is a leak with a friendly name — it keeps every key
    the map has ever seen alive forever, including the ones the caller deleted. When the memo is
    full it is flushed wholesale rather than evicted one at a time: there is no recency
    information here worth maintaining, and a flush is one O(1) `clear` instead of a heap.
    """

    __slots__ = ("_inner", "_memo", "_max", "hits", "misses", "flushes")

    def __init__(self, inner: Callable[[Hashable], int], *, max_entries: int = 4096) -> None:
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        self._inner = inner
        self._max = max_entries
        self._memo: dict[Hashable, int] = {}
        self.hits = 0
        self.misses = 0
        self.flushes = 0

    def __call__(self, key: Hashable) -> int:
        cached = self._memo.get(key, _ABSENT)
        if cached is not _ABSENT:
            self.hits += 1
            return cached  # type: ignore[return-value]
        self.misses += 1
        digest = self._inner(key)
        if len(self._memo) >= self._max:
            self._memo.clear()
            self.flushes += 1
        self._memo[key] = digest
        return digest

    @property
    def calls(self) -> int:
        return self.hits + self.misses

    def __repr__(self) -> str:
        return f"<CachedHash entries={len(self._memo)} hits={self.hits} misses={self.misses}>"


def _fat_key(index: int) -> str:
    """A key big enough that digesting it is the expensive part of a lookup."""
    return f"session:{index}:" + "payload" * 40


def main() -> None:
    keys = [_fat_key(i) for i in range(300)]

    print("== Baseline: every put, every get and every rehash re-digests the key ==")
    raw = CountingHash(stable_hash)
    plain: HashMap[str, int] = HashMap(capacity=8, hash_fn=raw)
    for i, key in enumerate(keys):
        plain[key] = i
    for key in keys:
        _ = plain[key]
    print(f"  300 puts + 300 gets, capacity={plain.capacity}, resizes={plain.resizes}")
    print(f"  blake2b digests computed: {raw.calls}")
    assert raw.calls > 900, raw.calls  # 300 puts + 300 gets + everything the 6 rehashes copied

    print("== Cached: one digest per distinct key, ever ==")
    real = CountingHash(stable_hash)
    cache = CachedHash(real)
    fast: HashMap[str, int] = HashMap(capacity=8, hash_fn=cache)
    for i, key in enumerate(keys):
        fast[key] = i
    for key in keys:
        _ = fast[key]
    assert cache.calls == raw.calls, (cache.calls, raw.calls)  # identical workload
    assert real.calls == 300, real.calls  # exactly one digest per distinct key
    print(f"  hash_fn invoked {cache.calls} times, blake2b ran {real.calls} times "
          f"({cache.hits} hits)")
    print(f"  saved {raw.calls - real.calls} digests over {len(keys)} keys")

    print("== The rehash is where it pays: growing re-digests nothing ==")
    before_resizes, before_digests = fast.resizes, real.calls
    for i in range(300, 700):
        fast[_fat_key(i)] = i
    assert fast.resizes > before_resizes, "the table must actually have grown"
    assert real.calls == 700, real.calls  # 400 new keys, zero recomputation for the old 300
    assert real.calls - before_digests == 400, real.calls - before_digests
    print(f"  +400 keys, capacity {plain.capacity}->{fast.capacity}, "
          f"resizes={fast.resizes}, new digests={real.calls - before_digests} (nothing re-hashed)")

    print("== Correctness is untouched: same keys, same values, same errors ==")
    assert len(fast) == 700 and len(plain) == 300
    assert sorted(plain.keys()) == sorted(keys)
    assert all(fast[key] == i for i, key in enumerate(keys))
    assert fast.get(_fat_key(9999), -1) == -1
    assert fast.pop(keys[0]) == 0 and fast.pop(keys[0], -1) == -1
    assert fast.setdefault(keys[0], 42) == 42 and fast[keys[0]] == 42
    print(f"  {fast!r} pop/setdefault/get all behave as before")

    print("== A bounded memo cannot leak, and flushing cannot corrupt ==")
    small_real = CountingHash(stable_hash)
    small = CachedHash(small_real, max_entries=64)
    probed: HashMap[str, int] = HashMap(capacity=8, strategy=OpenAddressing, hash_fn=small)
    for i in range(400):
        probed[_fat_key(i)] = i
    assert small.flushes >= 3, small.flushes  # the memo really did overflow, repeatedly
    assert len(probed) == 400 and all(probed[_fat_key(i)] == i for i in range(400))
    assert small_real.calls > 400, small_real.calls  # flushes cost recomputation, as designed
    print(f"  {small!r} flushes={small.flushes} recomputes={small_real.calls - 400} "
          f"— still 400/400 correct under open addressing")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
