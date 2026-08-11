"""LFU Cache: eviction by access frequency, in O(1) for get, put and evict.

Central abstraction: `LFUCache` keeps entries in *frequency buckets* — one insertion
ordered set per counter value — plus a `_min_freq` pointer, which is the Shah/Mitra/
Matani trick that makes "find the least frequently used key" a constant-time lookup
instead of a heap pop. Patterns: Strategy (`AdmissionPolicy`, the TinyLFU doorkeeper),
Value Object (`CacheStats`), and injected clock/hash for deterministic tests.
"""

from __future__ import annotations

import hashlib
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Generic, Hashable, Iterator, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class LFUError(Exception):
    """Base class for LFU cache failures."""


class InvalidCapacityError(LFUError):
    """Raised when capacity is not a positive integer."""


class CacheEmptyError(LFUError):
    """Raised when eviction is requested but nothing is cached."""


# --------------------------------------------------------------------------------------
# Strategy seam: admission control (should a newcomer be allowed to displace a resident?)
# --------------------------------------------------------------------------------------
class AdmissionPolicy(ABC):
    """Consulted only when the cache is full and a new key wants in.

    Plain LFU has a well-known pathology: a fresh key arrives with frequency 1, so a
    long scan of one-hit-wonders evicts the genuinely hot working set one key at a time.
    A doorkeeper fixes it by asking "is this newcomer historically hotter than the
    victim we are about to lose?" before letting it displace anything.
    """

    name: str = "admission"

    @abstractmethod
    def record(self, key: Hashable) -> None:
        """Observe a request, hit or miss. This is the whole history the policy gets."""

    @abstractmethod
    def admit(self, candidate: Hashable, victim: Hashable, victim_freq: int) -> bool:
        """True to evict `victim` and admit `candidate`; False to drop `candidate`."""


class AlwaysAdmit(AdmissionPolicy):
    """Textbook LFU: the newest key always gets a slot. Simple, and scan-vulnerable."""

    name = "always"

    def record(self, key: Hashable) -> None:
        return None

    def admit(self, candidate: Hashable, victim: Hashable, victim_freq: int) -> bool:
        return True


class TinyLFUAdmission(AdmissionPolicy):
    """Count-min sketch doorkeeper: admit only if the candidate looks at least as hot.

    Four rows of 4-bit-ish counters keyed by a stable digest (not `hash()`, which is
    salted per process and would make results irreproducible). Counters halve every
    `sample_size` observations so the sketch tracks a moving window rather than all
    history; that decay is what keeps yesterday's hot key from being immortal.
    """

    name = "tiny-lfu"
    _ROWS = 4

    def __init__(self, width: int = 256, sample_size: int = 512) -> None:
        self._width = width
        self._sample_size = sample_size
        self._rows = [[0] * width for _ in range(self._ROWS)]
        self._observed = 0

    def _slots(self, key: Hashable) -> list[int]:
        digest = hashlib.blake2b(repr(key).encode(), digest_size=self._ROWS * 2).digest()
        return [
            int.from_bytes(digest[i * 2 : i * 2 + 2], "big") % self._width
            for i in range(self._ROWS)
        ]

    def record(self, key: Hashable) -> None:
        for row, slot in zip(self._rows, self._slots(key)):
            if row[slot] < 15:
                row[slot] += 1
        self._observed += 1
        if self._observed >= self._sample_size:
            self._halve()

    def estimate(self, key: Hashable) -> int:
        return min(row[slot] for row, slot in zip(self._rows, self._slots(key)))

    def admit(self, candidate: Hashable, victim: Hashable, victim_freq: int) -> bool:
        # The cache's own counter is exact history for the resident; the sketch is all we
        # know about the newcomer. Ties go to the incumbent, so an unseen key cannot
        # displace anything. That is deliberate, and it is why production W-TinyLFU keeps
        # a small window-LRU admission area in front of the doorkeeper for new arrivals.
        resident = max(self.estimate(victim), min(victim_freq, 15))
        return self.estimate(candidate) > resident

    def _halve(self) -> None:
        for row in self._rows:
            for i, count in enumerate(row):
                row[i] = count >> 1
        self._observed = 0


# --------------------------------------------------------------------------------------
# Entries and statistics
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class _Entry(Generic[V]):
    value: V
    freq: int


@dataclass(slots=True)
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    rejected: int = 0  # newcomers the doorkeeper refused

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return 0.0 if total == 0 else self.hits / total


# --------------------------------------------------------------------------------------
# The cache
# --------------------------------------------------------------------------------------
class LFUCache(Generic[K, V]):
    """Least-frequently-used cache with O(1) get, put and evict.

    Layout:
      `_entries`  key -> (value, freq)
      `_buckets`  freq -> insertion-ordered set of keys at that frequency
      `_min_freq` the smallest live frequency, so eviction never searches

    A Python dict preserves insertion order, so `next(iter(bucket))` is the oldest key
    at that frequency in O(1) and `del bucket[key]` is O(1) too. That gives LRU
    tie-breaking inside a frequency class for free, without a second linked list.

    Thread safety: one `RLock`, because `put` calls into `_evict` which is also a public
    entry point in spirit; the reentrant lock keeps that composition honest. All counter
    updates and bucket moves happen inside the critical section, so no thread can observe
    a key that is in `_entries` but missing from its bucket.
    """

    def __init__(
        self,
        capacity: int,
        *,
        admission: AdmissionPolicy | None = None,
    ) -> None:
        if capacity <= 0:
            raise InvalidCapacityError(f"capacity must be positive, got {capacity}")
        self._capacity = capacity
        # `admission or AlwaysAdmit()` would be fine here, but `is None` is the habit
        # that survives a policy class later growing a __len__.
        self._admission = AlwaysAdmit() if admission is None else admission
        self._entries: dict[K, _Entry[V]] = {}
        self._buckets: dict[int, dict[K, None]] = {}
        self._min_freq = 0
        self._lock = threading.RLock()
        self.stats = CacheStats()

    # -- reads ------------------------------------------------------------------------
    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            self._admission.record(key)
            entry = self._entries.get(key)
            if entry is None:
                self.stats.misses += 1
                return default
            self._bump(key, entry)
            self.stats.hits += 1
            return entry.value

    def frequency(self, key: K) -> int:
        """Exposed because eviction order is otherwise invisible; tests assert on it."""
        with self._lock:
            entry = self._entries.get(key)
            return 0 if entry is None else entry.freq

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._entries

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def keys(self) -> Iterator[K]:
        with self._lock:
            return iter(list(self._entries))

    def snapshot(self) -> dict[int, list[K]]:
        """freq -> keys, oldest first. Purely diagnostic; the demo prints it."""
        with self._lock:
            return {f: list(b) for f, b in sorted(self._buckets.items()) if b}

    # -- writes -----------------------------------------------------------------------
    def put(self, key: K, value: V) -> bool:
        """Insert or overwrite. Returns False when the doorkeeper rejected a newcomer."""
        with self._lock:
            self._admission.record(key)
            entry = self._entries.get(key)
            if entry is not None:
                entry.value = value
                self._bump(key, entry)
                return True
            if len(self._entries) >= self._capacity:
                victim = self._victim()
                victim_freq = self._entries[victim].freq
                if not self._admission.admit(key, victim, victim_freq):
                    self.stats.rejected += 1
                    return False
                self._remove(victim)
                self.stats.evictions += 1
            self._entries[key] = _Entry(value, freq=1)
            self._buckets.setdefault(1, {})[key] = None
            self._min_freq = 1
            return True

    def delete(self, key: K) -> bool:
        with self._lock:
            if key not in self._entries:
                return False
            self._remove(key)
            return True

    def age(self) -> None:
        """Halve every counter, floored at 1, preserving relative order.

        This is the answer to LFU's real weakness: without aging, a key that was hot at
        startup outranks a key that is hot right now, forever. O(n) and therefore an
        explicit periodic call rather than something on the hot path.
        """
        with self._lock:
            rebuilt: dict[int, dict[K, None]] = {}
            for freq in sorted(self._buckets):
                for key in self._buckets[freq]:
                    entry = self._entries[key]
                    entry.freq = max(1, freq // 2)
                    rebuilt.setdefault(entry.freq, {})[key] = None
            self._buckets = rebuilt
            self._min_freq = min(rebuilt) if rebuilt else 0

    # -- internals (caller holds the lock) --------------------------------------------
    def _bump(self, key: K, entry: _Entry[V]) -> None:
        """Move a key from bucket f to bucket f+1 and repair `_min_freq`. O(1)."""
        freq = entry.freq
        bucket = self._buckets[freq]
        del bucket[key]
        if not bucket:
            del self._buckets[freq]
            if self._min_freq == freq:
                self._min_freq = freq + 1  # buckets are adjacent, so this is exact
        entry.freq = freq + 1
        self._buckets.setdefault(freq + 1, {})[key] = None

    def _victim(self) -> K:
        bucket = self._buckets.get(self._min_freq)
        if not bucket:
            raise CacheEmptyError("nothing to evict")
        return next(iter(bucket))  # oldest key in the coldest bucket

    def _remove(self, key: K) -> None:
        entry = self._entries.pop(key)
        bucket = self._buckets[entry.freq]
        del bucket[key]
        if not bucket:
            del self._buckets[entry.freq]


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
def demo() -> None:
    print("== Frequency, not recency, decides ==")
    cache: LFUCache[str, int] = LFUCache(3)
    for i, key in enumerate("abc", start=1):
        cache.put(key, i)
    for _ in range(3):
        cache.get("a")
    cache.get("b")
    print(f"  buckets={cache.snapshot()}  min_freq={cache._min_freq}")
    cache.put("d", 4)
    print(f"  after put(d): keys={sorted(cache.keys())}")
    assert "c" not in cache, "c had frequency 1 and must go first"
    assert cache.frequency("a") == 4, "3 reads plus the write that created it"

    print("== Ties inside a bucket break by insertion order (LRU within frequency) ==")
    ties: LFUCache[str, int] = LFUCache(3)
    for key in ("x", "y", "z"):
        ties.put(key, 0)
    ties.get("z")  # z leaves bucket 1; x and y remain, x older
    ties.put("w", 0)
    print(f"  buckets={ties.snapshot()}")
    assert "x" not in ties and "y" in ties, "oldest key in the coldest bucket loses"

    print("== Recency does not save a cold key ==")
    cold: LFUCache[str, int] = LFUCache(2)
    cold.put("hot", 1)
    for _ in range(5):
        cold.get("hot")
    cold.put("fresh", 2)  # written a microsecond ago, frequency 1
    cold.put("newer", 3)
    assert "hot" in cold and "fresh" not in cold, "an LRU cache would have kept fresh"
    print(f"  keys={sorted(cold.keys())} (LRU would have evicted 'hot' here)")

    print("== Aging stops yesterday's hot key from being immortal ==")
    aged: LFUCache[str, int] = LFUCache(2)
    aged.put("legacy", 1)
    for _ in range(19):
        aged.get("legacy")
    aged.put("rising", 2)
    for _ in range(3):
        aged.get("rising")
    before = (aged.frequency("legacy"), aged.frequency("rising"))
    for _ in range(3):
        aged.age()
    after = (aged.frequency("legacy"), aged.frequency("rising"))
    print(f"  legacy/rising freq {before} -> {after} after three aging passes")
    assert after[0] < before[0] and after[0] <= 3, "aging must compress the lead"

    print("== TinyLFU doorkeeper survives a one-hit-wonder scan ==")
    guarded: LFUCache[str, int] = LFUCache(2, admission=TinyLFUAdmission())
    guarded.put("popular", 1)
    for _ in range(30):
        guarded.get("popular")
    guarded.put("filler", 0)
    for scan_id in range(20):
        guarded.put(f"scan-{scan_id}", scan_id)
    print(f"  keys={sorted(guarded.keys())} rejected={guarded.stats.rejected}")
    assert "popular" in guarded, "the doorkeeper must protect the hot key from the scan"
    assert guarded.stats.rejected >= 19, "one-hit-wonders should be refused entry"

    for _ in range(6):
        guarded.get("worthy")  # six misses, all recorded in the sketch
    assert guarded.put("worthy", 1), "a key that proved itself should now be admitted"
    print(f"  after 6 misses on 'worthy': keys={sorted(guarded.keys())}")

    naive: LFUCache[str, int] = LFUCache(2)
    naive.put("popular", 1)
    for _ in range(30):
        naive.get("popular")
    naive.put("filler", 0)
    for scan_id in range(20):
        naive.put(f"scan-{scan_id}", scan_id)
    print(f"  same scan without a doorkeeper: keys={sorted(naive.keys())}")
    assert "popular" in naive, "frequency 31 still beats every scan key here"
    assert naive.stats.evictions > guarded.stats.evictions, "AlwaysAdmit churns more"

    print("== Errors are typed ==")
    try:
        LFUCache(-1)
    except InvalidCapacityError as exc:
        print(f"  InvalidCapacityError: {exc}")

    print("== Concurrency: bucket bookkeeping stays consistent under 8 threads ==")
    shared: LFUCache[int, int] = LFUCache(64)
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            for i in range(400):
                shared.put((worker * 7 + i) % 200, i)
                shared.get(i % 100)
        except BaseException as exc:  # pragma: no cover - reported by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert len(shared) == 64, f"capacity invariant broken: {len(shared)}"
    bucketed = sum(len(b) for b in shared._buckets.values())
    assert bucketed == len(shared), "every entry must live in exactly one bucket"
    print(f"  size={len(shared)} bucketed={bucketed} hit_rate={shared.stats.hit_rate:.2f}")
    print("all assertions passed")


if __name__ == "__main__":
    demo()
