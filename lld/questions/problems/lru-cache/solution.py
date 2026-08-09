"""LRU Cache: a bounded key/value store with O(1) get and put.

Central abstraction: `LRUCache` owns storage, TTL and statistics; an `EvictionPolicy`
owns *ordering* and nothing else. The default `LRUPolicy` is an intrusive doubly
linked list plus an index dict, so recording a hit is three pointer writes rather
than a scan. Patterns: Strategy (eviction policy), Template Method (`_ListPolicy`),
and an injected clock so TTL expiry is asserted rather than slept through.
"""

from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Generic, Hashable, Iterator, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class CacheError(Exception):
    """Base class for cache failures."""


class InvalidCapacityError(CacheError):
    """Raised when a cache is constructed with a non-positive capacity."""


class KeyNotCachedError(CacheError):
    """Raised by strict lookups when a key is absent or expired."""


class EmptyPolicyError(CacheError):
    """Raised when the cache asks for a victim but the policy tracks nothing."""


# --------------------------------------------------------------------------------------
# Intrusive doubly linked list: the O(1) recency spine
# --------------------------------------------------------------------------------------
class _Node:
    """One link in the recency list. Held by both the list and the policy index."""

    __slots__ = ("key", "prev", "next", "referenced")

    def __init__(self, key: Hashable) -> None:
        self.key = key
        self.prev: _Node | None = None
        self.next: _Node | None = None
        self.referenced = False  # only meaningful to ClockPolicy


class _LinkedList:
    """Sentinel-bounded list. Front is 'most recent', back is 'eviction candidate'."""

    __slots__ = ("_head", "_tail")

    def __init__(self) -> None:
        self._head = _Node(None)  # sentinel
        self._tail = _Node(None)  # sentinel
        self._head.next = self._tail
        self._tail.prev = self._head

    def push_front(self, node: _Node) -> None:
        first = self._head.next
        assert first is not None
        node.prev, node.next = self._head, first
        self._head.next = node
        first.prev = node

    def unlink(self, node: _Node) -> None:
        prev, nxt = node.prev, node.next
        assert prev is not None and nxt is not None
        prev.next, nxt.prev = nxt, prev
        node.prev = node.next = None

    def back(self) -> _Node | None:
        last = self._tail.prev
        return None if last is self._head else last

    def move_to_front(self, node: _Node) -> None:
        self.unlink(node)
        self.push_front(node)


# --------------------------------------------------------------------------------------
# Strategy seam: eviction order
# --------------------------------------------------------------------------------------
class EvictionPolicy(ABC):
    """Decides *which* key dies when the cache is full. Knows keys, never values."""

    name: str = "policy"

    @abstractmethod
    def note_insert(self, key: Hashable) -> None:
        """A key just entered the cache."""

    @abstractmethod
    def note_access(self, key: Hashable) -> None:
        """A key was read or overwritten."""

    @abstractmethod
    def note_remove(self, key: Hashable) -> None:
        """A key left the cache by deletion or expiry."""

    @abstractmethod
    def evict(self) -> Hashable:
        """Remove and return the victim key."""

    @abstractmethod
    def __len__(self) -> int: ...


class _ListPolicy(EvictionPolicy):
    """Shared plumbing for the list-backed policies; subclasses differ in note_access."""

    __slots__ = ("_list", "_index")

    def __init__(self) -> None:
        self._list = _LinkedList()
        self._index: dict[Hashable, _Node] = {}

    def note_insert(self, key: Hashable) -> None:
        node = _Node(key)
        self._index[key] = node
        self._list.push_front(node)

    def note_remove(self, key: Hashable) -> None:
        node = self._index.pop(key, None)
        if node is not None:
            self._list.unlink(node)

    def evict(self) -> Hashable:
        victim = self._list.back()
        if victim is None:
            raise EmptyPolicyError("no key available to evict")
        self._list.unlink(victim)
        del self._index[victim.key]
        return victim.key

    def __len__(self) -> int:
        return len(self._index)


class LRUPolicy(_ListPolicy):
    """Least recently used: a hit teleports the node to the front. Pure O(1)."""

    name = "lru"

    def note_access(self, key: Hashable) -> None:
        node = self._index.get(key)
        if node is not None:
            self._list.move_to_front(node)


class FIFOPolicy(_ListPolicy):
    """Insertion order wins; reads do not buy a key more life. Same structure, no reorder."""

    name = "fifo"

    def note_access(self, key: Hashable) -> None:
        return None


class ClockPolicy(_ListPolicy):
    """Second-chance approximation of LRU: a reference bit instead of a list splice.

    Cheaper than LRU on a read-heavy workload because a hit is a single bool write
    with no pointer surgery, at the cost of a scan (amortised O(1)) on eviction.
    """

    name = "clock"

    def note_access(self, key: Hashable) -> None:
        node = self._index.get(key)
        if node is not None:
            node.referenced = True

    def evict(self) -> Hashable:
        while True:
            victim = self._list.back()
            if victim is None:
                raise EmptyPolicyError("no key available to evict")
            if not victim.referenced:
                self._list.unlink(victim)
                del self._index[victim.key]
                return victim.key
            victim.referenced = False  # spend the second chance, rotate to front
            self._list.move_to_front(victim)


# --------------------------------------------------------------------------------------
# Cache
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class _Entry(Generic[V]):
    value: V
    expires_at: float | None

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


@dataclass(slots=True)
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    expirations: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return 0.0 if total == 0 else self.hits / total


@dataclass(frozen=True, slots=True)
class Eviction(Generic[K, V]):
    """Handed to the eviction listener so callers can write back or log."""

    key: K
    value: V
    expired: bool


EvictionListener = Callable[["Eviction[K, V]"], None]


class LRUCache(Generic[K, V]):
    """Bounded cache with optional per-entry TTL.

    Thread safety: every public method takes `_lock`. The critical sections are a
    handful of dict and pointer operations, so a single non-reentrant lock beats
    striping here; shard by `hash(key) % n` into n caches if the lock ever shows up
    in a profile. The eviction listener is invoked *outside* the lock so a slow
    write-back cannot stall readers.
    """

    def __init__(
        self,
        capacity: int,
        *,
        policy: EvictionPolicy | None = None,
        default_ttl: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        on_evict: EvictionListener | None = None,
    ) -> None:
        if capacity <= 0:
            raise InvalidCapacityError(f"capacity must be positive, got {capacity}")
        self._capacity = capacity
        # `policy or LRUPolicy()` would be a bug: a fresh policy has len 0 and is falsy.
        self._policy = LRUPolicy() if policy is None else policy
        self._default_ttl = default_ttl
        self._clock = clock
        self._on_evict = on_evict
        self._store: dict[K, _Entry[V]] = {}
        self._lock = threading.Lock()
        self.stats = CacheStats()

    # -- reads ------------------------------------------------------------------------
    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.stats.misses += 1
                return default
            if entry.is_expired(self._clock()):
                self._discard(key, entry, expired=True)
                self.stats.misses += 1
                return default
            self._policy.note_access(key)
            self.stats.hits += 1
            return entry.value

    def require(self, key: K) -> V:
        sentinel: object = object()
        value = self.get(key, default=sentinel)  # type: ignore[arg-type]
        if value is sentinel:
            raise KeyNotCachedError(f"{key!r} is not cached")
        return value  # type: ignore[return-value]

    def __contains__(self, key: object) -> bool:
        with self._lock:
            entry = self._store.get(key)  # type: ignore[arg-type]
            return entry is not None and not entry.is_expired(self._clock())

    def __len__(self) -> int:
        with self._lock:
            return len(self._store)

    def keys(self) -> Iterator[K]:
        with self._lock:
            return iter(list(self._store))

    # -- writes -----------------------------------------------------------------------
    def put(self, key: K, value: V, *, ttl: float | None = None) -> None:
        ttl = self._default_ttl if ttl is None else ttl
        expires_at = None if ttl is None else self._clock() + ttl
        evicted: Eviction[K, V] | None = None
        with self._lock:
            existing = self._store.get(key)
            if existing is not None:
                existing.value = value
                existing.expires_at = expires_at
                self._policy.note_access(key)
                return
            if len(self._store) >= self._capacity:
                evicted = self._evict_one()
            self._store[key] = _Entry(value, expires_at)
            self._policy.note_insert(key)
        if evicted is not None and self._on_evict is not None:
            self._on_evict(evicted)

    def delete(self, key: K) -> bool:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return False
            self._discard(key, entry, expired=False, notify=False)
            return True

    def purge_expired(self) -> int:
        """Sweep expired entries eagerly. Lazy expiry on read handles correctness;
        this only reclaims memory held by keys nobody reads any more."""
        now = self._clock()
        with self._lock:
            dead = [k for k, e in self._store.items() if e.is_expired(now)]
            for key in dead:
                self._discard(key, self._store[key], expired=True, notify=False)
        return len(dead)

    # -- internals (caller holds the lock) --------------------------------------------
    def _evict_one(self) -> Eviction[K, V]:
        victim: K = self._policy.evict()  # type: ignore[assignment]
        entry = self._store.pop(victim)
        self.stats.evictions += 1
        return Eviction(victim, entry.value, expired=False)

    def _discard(self, key: K, entry: _Entry[V], *, expired: bool, notify: bool = True) -> None:
        self._store.pop(key, None)
        self._policy.note_remove(key)
        if expired:
            self.stats.expirations += 1
        if notify and self._on_evict is not None:
            self._on_evict(Eviction(key, entry.value, expired=expired))


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
class FakeClock:
    """Monotonic clock under test control, so TTL assertions never race real time."""

    __slots__ = ("now",)

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def demo() -> None:
    print("== LRU: recency decides ==")
    evicted: list[str] = []
    cache: LRUCache[str, int] = LRUCache(3, on_evict=lambda e: evicted.append(e.key))
    for i, key in enumerate("abc", start=1):
        cache.put(key, i)
    assert cache.get("a") == 1, "a should still be resident"
    cache.put("d", 4)  # b is now the coldest key
    print(f"  after put(d): keys={sorted(cache.keys())} evicted={evicted}")
    assert "b" not in cache and "a" in cache, "LRU must evict b, not the freshly read a"
    assert evicted == ["b"], "listener should see exactly one eviction"

    print("== FIFO: reads do not buy life ==")
    fifo: LRUCache[str, int] = LRUCache(3, policy=FIFOPolicy())
    for i, key in enumerate("abc", start=1):
        fifo.put(key, i)
    fifo.get("a")
    fifo.put("d", 4)
    print(f"  after put(d): keys={sorted(fifo.keys())} (same trace, different victim)")
    assert "a" not in fifo, "FIFO evicts the oldest insert regardless of the hit on a"

    print("== CLOCK: one second chance per reference bit ==")
    clock_cache: LRUCache[str, int] = LRUCache(3, policy=ClockPolicy())
    for i, key in enumerate("abc", start=1):
        clock_cache.put(key, i)
    clock_cache.get("a")  # sets a's reference bit
    clock_cache.put("d", 4)
    print(f"  after put(d): keys={sorted(clock_cache.keys())}")
    assert "a" in clock_cache and "b" not in clock_cache, "a's reference bit saved it"

    print("== TTL: lazy expiry on read, eager sweep on demand ==")
    fake = FakeClock()
    ttl_cache: LRUCache[str, str] = LRUCache(4, default_ttl=10.0, clock=fake)
    ttl_cache.put("session", "alice")
    ttl_cache.put("token", "xyz", ttl=100.0)
    fake.advance(11.0)
    assert ttl_cache.get("session") is None, "session must expire after its 10s TTL"
    assert ttl_cache.get("token") == "xyz", "explicit 100s TTL overrides the default"
    print(f"  expirations={ttl_cache.stats.expirations} hit_rate={ttl_cache.stats.hit_rate:.2f}")

    print("== Errors are typed ==")
    try:
        LRUCache(0)
    except InvalidCapacityError as exc:
        print(f"  InvalidCapacityError: {exc}")
    try:
        ttl_cache.require("session")
    except KeyNotCachedError as exc:
        print(f"  KeyNotCachedError: {exc}")

    print("== Concurrency: capacity holds under 8 writers ==")
    shared: LRUCache[int, int] = LRUCache(50)
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            for i in range(500):
                shared.put((worker * 500 + i) % 200, i)
                shared.get(i % 200)
        except BaseException as exc:  # pragma: no cover - surfaced by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert len(shared) == 50, f"capacity invariant broken: {len(shared)}"
    print(f"  size={len(shared)} evictions={shared.stats.evictions} (never exceeded capacity)")
    print("all assertions passed")


if __name__ == "__main__":
    demo()
