"""HashMap: a dictionary built from an array, a hash function and a collision plan.

Central abstraction: `HashMap` owns the load factor and the resize decision; a
`CollisionStrategy` owns the slot layout. `SeparateChaining` and `OpenAddressing`
(linear probing with tombstones) are the two implementations, so the classic interview
follow-up — "now do it the other way" — is a constructor argument. `StripedHashMap`
adds lock striping on top. Patterns: Strategy, Template Method, Iterator, Null Object
(the `_MISSING` and `_DELETED` sentinels).
"""

from __future__ import annotations

import hashlib
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Generic, Hashable, Iterator, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


# --------------------------------------------------------------------------------------
# Errors and sentinels
# --------------------------------------------------------------------------------------
class HashMapError(Exception):
    """Base class for hash map failures."""


class KeyNotFoundError(HashMapError, KeyError):
    """Raised by `__getitem__` and `pop` when a key is absent.

    Inherits from KeyError so idiomatic `except KeyError` still works, and from
    HashMapError so callers can catch everything this module raises.
    """


class UnhashableKeyError(HashMapError, TypeError):
    """Raised when a key cannot be hashed by the configured hash function."""


class CapacityError(HashMapError):
    """Raised when an open-addressed table is asked to hold more than it can."""


class _Sentinel:
    """Distinguishable placeholder objects; `repr` matters because they appear in dumps."""

    __slots__ = ("label",)

    def __init__(self, label: str) -> None:
        self.label = label

    def __repr__(self) -> str:
        return self.label


_MISSING = _Sentinel("<missing>")  # "no value", distinct from a stored None
_DELETED = _Sentinel("<tombstone>")  # open addressing: slot was used, keep probing


# --------------------------------------------------------------------------------------
# Hash functions (seam #1)
# --------------------------------------------------------------------------------------
HashFunction = Callable[[Hashable], int]


def stable_hash(key: Hashable) -> int:
    """Deterministic across processes, unlike CPython's salted `hash()` for str/bytes.

    A real implementation would use the built-in hash; this one exists so the demo's
    probe counts and bucket layouts are reproducible, and so the salting issue gets
    named rather than glossed over.
    """
    try:
        payload = repr(key).encode("utf-8")
    except Exception as exc:  # pragma: no cover - exotic reprs only
        raise UnhashableKeyError(f"cannot hash {type(key).__name__}") from exc
    return int.from_bytes(hashlib.blake2b(payload, digest_size=8).digest(), "big")


def poor_hash(key: Hashable) -> int:
    """Deliberately terrible: four distinct values. Used to demonstrate degradation."""
    return stable_hash(key) % 4


# --------------------------------------------------------------------------------------
# Collision strategies (seam #2)
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class ProbeStats:
    probes: int = 0
    collisions: int = 0
    longest_probe: int = 0

    def record(self, probes: int) -> None:
        self.probes += probes
        if probes > 1:
            self.collisions += 1
        self.longest_probe = max(self.longest_probe, probes)


class CollisionStrategy(ABC, Generic[K, V]):
    """Owns the slot array and what happens when two keys want the same slot."""

    name: str = "strategy"

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.size = 0
        self.stats = ProbeStats()

    @abstractmethod
    def get(self, key: K, digest: int) -> object:
        """Return the value or `_MISSING`."""

    @abstractmethod
    def put(self, key: K, value: V, digest: int) -> bool:
        """Insert or overwrite. Returns True when the key is new."""

    @abstractmethod
    def delete(self, key: K, digest: int) -> bool: ...

    @abstractmethod
    def items(self) -> Iterator[tuple[K, V]]: ...

    @property
    def slot_load(self) -> float:
        """Occupied slots over capacity. Chaining counts entries, probing counts slots."""
        return self.size / self.capacity


class SeparateChaining(CollisionStrategy[K, V]):
    """Each slot holds a bucket of entries. Degrades to a list scan, never to a failure.

    Java 8 turns a bucket into a red-black tree past eight entries; that is the right
    follow-up and it is why the bucket is kept behind this interface.
    """

    name = "chaining"

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._buckets: list[list[tuple[K, V]]] = [[] for _ in range(capacity)]

    def _bucket(self, digest: int) -> list[tuple[K, V]]:
        return self._buckets[digest % self.capacity]

    def get(self, key: K, digest: int) -> object:
        bucket = self._bucket(digest)
        for probes, (stored_key, value) in enumerate(bucket, start=1):
            if stored_key == key:
                self.stats.record(probes)
                return value
        self.stats.record(max(1, len(bucket)))
        return _MISSING

    def put(self, key: K, value: V, digest: int) -> bool:
        bucket = self._bucket(digest)
        for index, (stored_key, _) in enumerate(bucket):
            if stored_key == key:
                bucket[index] = (key, value)
                self.stats.record(index + 1)
                return False
        bucket.append((key, value))
        self.stats.record(len(bucket))
        self.size += 1
        return True

    def delete(self, key: K, digest: int) -> bool:
        bucket = self._bucket(digest)
        for index, (stored_key, _) in enumerate(bucket):
            if stored_key == key:
                del bucket[index]
                self.size -= 1
                return True
        return False

    def items(self) -> Iterator[tuple[K, V]]:
        for bucket in self._buckets:
            yield from bucket

    def longest_bucket(self) -> int:
        return max((len(b) for b in self._buckets), default=0)


class OpenAddressing(CollisionStrategy[K, V]):
    """One entry per slot, linear probing, tombstones on delete.

    Cache-friendly because a probe sequence is a contiguous scan, and allocation-free
    after the table exists. The price is tombstones: a deleted slot cannot simply be
    emptied or every key that probed past it becomes unreachable, so deletions
    accumulate dead slots until a rehash clears them.
    """

    name = "open-addressing"

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._keys: list[object] = [_MISSING] * capacity
        self._values: list[object] = [_MISSING] * capacity
        self.tombstones = 0

    def _probe(self, digest: int) -> Iterator[int]:
        start = digest % self.capacity
        for step in range(self.capacity):
            yield (start + step) % self.capacity  # linear; quadratic is a one-line change

    def get(self, key: K, digest: int) -> object:
        for probes, slot in enumerate(self._probe(digest), start=1):
            stored = self._keys[slot]
            if stored is _MISSING:
                self.stats.record(probes)
                return _MISSING
            if stored is not _DELETED and stored == key:
                self.stats.record(probes)
                return self._values[slot]
        return _MISSING

    def put(self, key: K, value: V, digest: int) -> bool:
        first_tombstone: int | None = None
        for probes, slot in enumerate(self._probe(digest), start=1):
            stored = self._keys[slot]
            if stored is _DELETED:
                first_tombstone = slot if first_tombstone is None else first_tombstone
                continue
            if stored is _MISSING:
                target = slot if first_tombstone is None else first_tombstone
                if first_tombstone is not None:
                    self.tombstones -= 1
                self._keys[target], self._values[target] = key, value
                self.size += 1
                self.stats.record(probes)
                return True
            if stored == key:
                self._values[slot] = value
                self.stats.record(probes)
                return False
        raise CapacityError("open-addressed table is full; resize threshold was missed")

    def delete(self, key: K, digest: int) -> bool:
        for slot in self._probe(digest):
            stored = self._keys[slot]
            if stored is _MISSING:
                return False
            if stored is not _DELETED and stored == key:
                self._keys[slot] = _DELETED
                self._values[slot] = _MISSING
                self.size -= 1
                self.tombstones += 1
                return True
        return False

    def items(self) -> Iterator[tuple[K, V]]:
        for key, value in zip(self._keys, self._values):
            if key is not _MISSING and key is not _DELETED:
                yield key, value  # type: ignore[misc]

    @property
    def slot_load(self) -> float:
        """Tombstones occupy slots, so they count towards the resize decision."""
        return (self.size + self.tombstones) / self.capacity


# --------------------------------------------------------------------------------------
# The map
# --------------------------------------------------------------------------------------
class HashMap(Generic[K, V]):
    """Array-backed dictionary with automatic growth and shrink.

    Load factor is the whole game. Too high and probe sequences lengthen (open
    addressing degrades sharply past ~0.7 because clusters merge) or buckets get long
    (chaining degrades gracefully, roughly linearly). Too low and the table wastes
    memory and cache lines. 0.75 is the usual compromise and is what this uses; open
    addressing counts tombstones towards the load so deletions trigger a cleanup rehash.

    Not thread-safe by design: a hash map is a data structure, and paying for a lock on
    every read when the caller already holds one is waste. `StripedHashMap` below adds
    concurrency as a separate, composable concern.
    """

    MIN_CAPACITY = 8

    def __init__(
        self,
        *,
        capacity: int = MIN_CAPACITY,
        strategy: type[CollisionStrategy[K, V]] = SeparateChaining,
        hash_fn: HashFunction = stable_hash,
        max_load: float = 0.75,
        min_load: float = 0.15,
    ) -> None:
        if not 0.0 < min_load < max_load < 1.0:
            raise CapacityError(f"invalid load bounds {min_load}..{max_load}")
        self._strategy_cls = strategy
        self._hash_fn = hash_fn
        self._max_load = max_load
        self._min_load = min_load
        self._table: CollisionStrategy[K, V] = strategy(max(capacity, self.MIN_CAPACITY))
        self.resizes = 0

    # -- core operations ---------------------------------------------------------------
    def __getitem__(self, key: K) -> V:
        value = self._table.get(key, self._hash_fn(key))
        if value is _MISSING:
            raise KeyNotFoundError(repr(key))
        return value  # type: ignore[return-value]

    def get(self, key: K, default: V | None = None) -> V | None:
        value = self._table.get(key, self._hash_fn(key))
        return default if value is _MISSING else value  # type: ignore[return-value]

    def __setitem__(self, key: K, value: V) -> None:
        if self._table.put(key, value, self._hash_fn(key)):
            if self._table.slot_load > self._max_load:
                self._rehash(self._table.capacity * 2)

    def __delitem__(self, key: K) -> None:
        if not self._table.delete(key, self._hash_fn(key)):
            raise KeyNotFoundError(repr(key))
        shrunk = max(self.MIN_CAPACITY, self._table.capacity // 2)
        crowded_by_tombstones = self._table.slot_load > self._max_load
        too_empty = self._table.size / self._table.capacity < self._min_load
        if crowded_by_tombstones or (too_empty and shrunk < self._table.capacity):
            self._rehash(shrunk if too_empty else self._table.capacity)

    def pop(self, key: K, *args: V) -> V:
        try:
            value = self[key]
        except KeyNotFoundError:
            if args:
                return args[0]
            raise
        del self[key]
        return value

    def setdefault(self, key: K, default: V) -> V:
        value = self.get(key, _MISSING)  # type: ignore[arg-type]
        if value is _MISSING:
            self[key] = default
            return default
        return value  # type: ignore[return-value]

    def __contains__(self, key: object) -> bool:
        return self._table.get(key, self._hash_fn(key)) is not _MISSING  # type: ignore[arg-type]

    def __len__(self) -> int:
        return self._table.size

    def __iter__(self) -> Iterator[K]:
        return (key for key, _ in self._table.items())

    def items(self) -> Iterator[tuple[K, V]]:
        return self._table.items()

    def keys(self) -> list[K]:
        return [key for key, _ in self._table.items()]

    def values(self) -> list[V]:
        return [value for _, value in self._table.items()]

    # -- growth ------------------------------------------------------------------------
    def _rehash(self, capacity: int) -> None:
        """Rebuild into a fresh table. O(n), amortised O(1) per insert by doubling.

        Every key's slot depends on capacity, so nothing can be copied verbatim; this is
        also what clears tombstones, which is why a delete-heavy workload benefits.
        """
        old = self._table
        self._table = self._strategy_cls(max(capacity, self.MIN_CAPACITY))
        for key, value in old.items():
            self._table.put(key, value, self._hash_fn(key))
        self.resizes += 1

    @property
    def capacity(self) -> int:
        return self._table.capacity

    @property
    def load_factor(self) -> float:
        return len(self) / self.capacity

    @property
    def stats(self) -> ProbeStats:
        return self._table.stats

    def __repr__(self) -> str:
        return (
            f"<HashMap {self._table.name} size={len(self)} cap={self.capacity} "
            f"load={self.load_factor:.2f}>"
        )


class StripedHashMap(Generic[K, V]):
    """Concurrency as composition: N independent maps, N locks, key decides the stripe.

    This is the ConcurrentHashMap trick. Writers to different stripes never contend, and
    the only globally serialised operations are the ones that must observe every stripe
    (`__len__` here) — which is precisely why size is approximate in real implementations.
    """

    def __init__(self, stripes: int = 8, **map_kwargs: object) -> None:
        if stripes <= 0:
            raise CapacityError("need at least one stripe")
        self._maps: list[HashMap[K, V]] = [
            HashMap(**map_kwargs) for _ in range(stripes)  # type: ignore[arg-type]
        ]
        self._locks = [threading.Lock() for _ in range(stripes)]
        self._stripes = stripes

    def _stripe(self, key: K) -> int:
        return stable_hash(key) % self._stripes

    def put(self, key: K, value: V) -> None:
        index = self._stripe(key)
        with self._locks[index]:
            self._maps[index][key] = value

    def get(self, key: K, default: V | None = None) -> V | None:
        index = self._stripe(key)
        with self._locks[index]:
            return self._maps[index].get(key, default)

    def delete(self, key: K) -> bool:
        index = self._stripe(key)
        with self._locks[index]:
            try:
                del self._maps[index][key]
                return True
            except KeyNotFoundError:
                return False

    def __len__(self) -> int:
        # Acquiring every lock in a fixed order avoids deadlock and gives an exact count;
        # dropping the locks would give a cheap approximate count instead.
        for lock in self._locks:
            lock.acquire()
        try:
            return sum(len(m) for m in self._maps)
        finally:
            for lock in reversed(self._locks):
                lock.release()


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
def demo() -> None:
    print("== Basic operations ==")
    m: HashMap[str, int] = HashMap()
    for i, word in enumerate("alpha beta gamma delta".split()):
        m[word] = i
    m["beta"] = 99  # overwrite, not insert
    print(f"  {m!r} keys={sorted(m.keys())}")
    assert len(m) == 4 and m["beta"] == 99, "overwrite must not grow the map"
    assert m.get("missing") is None and "gamma" in m, "lookups behave"
    assert m.pop("delta") == 3 and "delta" not in m, "pop removes and returns"
    try:
        _ = m["delta"]
    except KeyNotFoundError as exc:
        print(f"  KeyNotFoundError raised for {exc.args[0]}")

    print("== Resizing: doubling keeps the load factor under the threshold ==")
    grow: HashMap[int, int] = HashMap(capacity=8)
    capacities = []
    for i in range(200):
        grow[i] = i * i
        if grow.capacity not in capacities:
            capacities.append(grow.capacity)
    print(f"  capacity ladder={capacities} resizes={grow.resizes} load={grow.load_factor:.2f}")
    assert grow.load_factor <= 0.75, "load factor invariant"
    assert all(grow[i] == i * i for i in range(200)), "every key survives every rehash"
    assert capacities == [8, 16, 32, 64, 128, 256, 512], "clean doubling"

    print("== Shrinking: deleting most of the keys reclaims the table ==")
    for i in range(190):
        del grow[i]
    print(f"  size={len(grow)} capacity={grow.capacity} load={grow.load_factor:.2f}")
    assert grow.capacity < 512 and len(grow) == 10, "table shrinks as it empties"
    assert sorted(grow.keys()) == list(range(190, 200)), "survivors intact"

    print("== Collisions: a terrible hash function still gives correct answers ==")
    for strategy in (SeparateChaining, OpenAddressing):
        bad: HashMap[str, int] = HashMap(capacity=8, strategy=strategy, hash_fn=poor_hash)
        for i in range(24):
            bad[f"key-{i}"] = i
        assert all(bad[f"key-{i}"] == i for i in range(24)), "correctness is never optional"
        print(
            f"  {strategy.name:>15}: size={len(bad)} cap={bad.capacity} "
            f"longest_probe={bad.stats.longest_probe} collisions={bad.stats.collisions}"
        )

    print("== Open addressing: tombstones keep probe chains intact ==")
    probing: HashMap[str, int] = HashMap(capacity=8, strategy=OpenAddressing, hash_fn=poor_hash)
    for i in range(5):
        probing[f"k{i}"] = i
    del probing["k1"]  # sits in the middle of a probe chain
    assert probing.get("k1") is None, "deleted key is gone"
    assert all(probing[f"k{i}"] == i for i in (0, 2, 3, 4)), "later keys still reachable"
    table = probing._table
    assert isinstance(table, OpenAddressing) and table.tombstones == 1
    print(f"  tombstones={table.tombstones} slot_load={table.slot_load:.2f} (drives cleanup)")
    probing["k1"] = 1  # reuses the tombstone rather than appending past it
    assert table.tombstones == 0, "re-inserting a deleted key reclaims its slot"
    print(f"  after re-insert: tombstones={table.tombstones} size={len(probing)}")

    print("== Chaining vs probing under a good hash ==")
    for strategy in (SeparateChaining, OpenAddressing):
        good: HashMap[str, int] = HashMap(capacity=16, strategy=strategy)
        for i in range(500):
            good[f"user:{i}"] = i
        for i in range(500):
            _ = good[f"user:{i}"]
        avg = good.stats.probes / max(1, good.stats.collisions + 500)
        print(
            f"  {strategy.name:>15}: cap={good.capacity} load={good.load_factor:.2f} "
            f"avg_probes={avg:.2f} longest={good.stats.longest_probe}"
        )
        assert good.stats.longest_probe < 12, "a decent hash keeps probe chains short"

    print("== Striped map: 8 threads, 8 locks, no lost updates ==")
    striped: StripedHashMap[str, int] = StripedHashMap(stripes=8)
    errors: list[BaseException] = []

    def writer(worker: int) -> None:
        try:
            for i in range(250):
                striped.put(f"w{worker}:{i}", i)
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(w,)) for w in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert len(striped) == 2000, f"expected 2000 distinct keys, got {len(striped)}"
    print(f"  entries={len(striped)} after 8 threads x 250 inserts")
    assert striped.get("w3:100") == 100 and striped.delete("w3:100"), "reads and deletes work"
    assert len(striped) == 1999, "the delete is visible to a locked global count"
    print("all assertions passed")


if __name__ == "__main__":
    demo()
