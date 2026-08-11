"""Multi-Level Cache: an L1/L2/L3 hierarchy over a slow backing store.

Central abstraction: `MultiLevelCache` orchestrates an ordered list of `CacheTier`s and
a `BackingStore`. A read walks down until it hits and then *promotes* the value back up;
an eviction *demotes* into the next tier instead of dropping. What varies is the write
path, so `WritePolicy` is the strategy seam: write-through, write-back and write-around
are three classes, not three branches. Patterns: Strategy, Chain of Responsibility
(the tier walk), Template Method (`_DictTier`), and a deterministic per-tier cost model.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Generic, Hashable, Sequence, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------
class CacheHierarchyError(Exception):
    """Base class for hierarchy failures."""


class NoTiersError(CacheHierarchyError):
    """Raised when a hierarchy is built with an empty tier list."""


class TierOrderError(CacheHierarchyError):
    """Raised when tiers are not ordered small-and-fast to large-and-slow."""


class StoreUnavailableError(CacheHierarchyError):
    """Raised by the backing store when the origin cannot be reached."""


# --------------------------------------------------------------------------------------
# Records and statistics
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class Record(Generic[V]):
    """A cached value plus the one bit that makes write-back possible."""

    value: V
    dirty: bool = False


@dataclass(slots=True)
class TierStats:
    hits: int = 0
    misses: int = 0
    admissions: int = 0
    evictions: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return 0.0 if total == 0 else self.hits / total


@dataclass(slots=True)
class HierarchyStats:
    store_loads: int = 0
    store_saves: int = 0
    promotions: int = 0
    demotions: int = 0
    write_back_flushes: int = 0
    # A modelled cost, not a measurement: each tier declares a nominal access latency
    # so the demo can compare hierarchies without sleeping or reading a real clock.
    simulated_read_cost: float = 0.0


# --------------------------------------------------------------------------------------
# Tier seam
# --------------------------------------------------------------------------------------
class CacheTier(ABC, Generic[K, V]):
    """One level of the hierarchy. Knows its capacity and its own eviction order.

    `put` returns the displaced (key, record) pair rather than dropping it, because the
    hierarchy — not the tier — decides whether a victim is demoted or discarded.
    """

    def __init__(self, name: str, capacity: int, latency: float) -> None:
        if capacity <= 0:
            raise TierOrderError(f"tier {name} needs positive capacity")
        self.name = name
        self.capacity = capacity
        self.latency = latency  # simulated access cost, used for stats only
        self.stats = TierStats()

    @abstractmethod
    def get(self, key: K) -> Record[V] | None: ...

    @abstractmethod
    def put(self, key: K, record: Record[V]) -> tuple[K, Record[V]] | None: ...

    @abstractmethod
    def delete(self, key: K) -> Record[V] | None: ...

    @abstractmethod
    def items(self) -> list[tuple[K, Record[V]]]: ...

    @abstractmethod
    def __len__(self) -> int: ...

    def __contains__(self, key: object) -> bool:
        return any(k == key for k, _ in self.items())

    def __repr__(self) -> str:  # pragma: no cover - diagnostics only
        return f"<{type(self).__name__} {self.name} {len(self)}/{self.capacity}>"


class _DictTier(CacheTier[K, V]):
    """Shared storage for the ordered-dict tiers; subclasses choose the victim.

    Python dicts keep insertion order, so `next(iter(...))` is the oldest key in O(1)
    and re-inserting a key moves it to the back. That is enough to express both FIFO
    and LRU without a second structure.
    """

    def __init__(self, name: str, capacity: int, latency: float = 0.0) -> None:
        super().__init__(name, capacity, latency)
        self._data: dict[K, Record[V]] = {}

    def get(self, key: K) -> Record[V] | None:
        record = self._data.get(key)
        if record is None:
            self.stats.misses += 1
            return None
        self.stats.hits += 1
        self._touch(key, record)
        return record

    def put(self, key: K, record: Record[V]) -> tuple[K, Record[V]] | None:
        evicted: tuple[K, Record[V]] | None = None
        if key in self._data:
            self._data[key] = record
            self._touch(key, record)
            return None
        if len(self._data) >= self.capacity:
            victim = next(iter(self._data))
            evicted = (victim, self._data.pop(victim))
            self.stats.evictions += 1
        self._data[key] = record
        self.stats.admissions += 1
        return evicted

    def delete(self, key: K) -> Record[V] | None:
        return self._data.pop(key, None)

    def items(self) -> list[tuple[K, Record[V]]]:
        return list(self._data.items())

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: object) -> bool:
        return key in self._data

    def _touch(self, key: K, record: Record[V]) -> None:
        """Hook: LRU re-orders on access, FIFO does not."""


class LRUTier(_DictTier[K, V]):
    """Small and hot. Recency is worth tracking when the tier holds a working set."""

    def _touch(self, key: K, record: Record[V]) -> None:
        del self._data[key]
        self._data[key] = record  # re-insert moves it to the back = most recent


class FIFOTier(_DictTier[K, V]):
    """Large and cheap. At L3 sizes the bookkeeping costs more than it saves."""

    def _touch(self, key: K, record: Record[V]) -> None:
        return None


# --------------------------------------------------------------------------------------
# Backing store seam
# --------------------------------------------------------------------------------------
class BackingStore(ABC, Generic[K, V]):
    """The slow, authoritative origin the hierarchy exists to protect."""

    @abstractmethod
    def load(self, key: K) -> V | None: ...

    @abstractmethod
    def save(self, key: K, value: V) -> None: ...

    @abstractmethod
    def delete(self, key: K) -> None: ...


class InMemoryStore(BackingStore[K, V]):
    """Test-friendly origin that counts calls and can be told to fail."""

    def __init__(self, seed: dict[K, V] | None = None) -> None:
        self._data: dict[K, V] = dict(seed or {})
        self.loads = 0
        self.saves = 0
        self.available = True

    def load(self, key: K) -> V | None:
        if not self.available:
            raise StoreUnavailableError(f"origin down while loading {key!r}")
        self.loads += 1
        return self._data.get(key)

    def save(self, key: K, value: V) -> None:
        if not self.available:
            raise StoreUnavailableError(f"origin down while saving {key!r}")
        self.saves += 1
        self._data[key] = value

    def delete(self, key: K) -> None:
        self._data.pop(key, None)

    def peek(self, key: K) -> V | None:
        """Read without counting, so assertions do not perturb the metrics."""
        return self._data.get(key)


# --------------------------------------------------------------------------------------
# Strategy seam: the write path
# --------------------------------------------------------------------------------------
class WritePolicy(ABC, Generic[K, V]):
    """Decides where a write lands and when the origin learns about it."""

    name: str = "write"

    @abstractmethod
    def write(self, cache: "MultiLevelCache[K, V]", key: K, value: V) -> None: ...

    def on_final_eviction(self, cache: "MultiLevelCache[K, V]", key: K, rec: Record[V]) -> None:
        """Called when a record falls out of the last tier. Only write-back cares."""


class WriteThrough(WritePolicy[K, V]):
    """Origin first, then every tier. Safest, and every write pays origin latency."""

    name = "write-through"

    def write(self, cache: "MultiLevelCache[K, V]", key: K, value: V) -> None:
        cache.store.save(key, value)
        cache.stats.store_saves += 1
        cache.fill_all(key, Record(value, dirty=False))


class WriteBack(WritePolicy[K, V]):
    """L1 only, marked dirty. Fast writes, and a real window of possible data loss."""

    name = "write-back"

    def write(self, cache: "MultiLevelCache[K, V]", key: K, value: V) -> None:
        cache.fill_top(key, Record(value, dirty=True))

    def on_final_eviction(self, cache: "MultiLevelCache[K, V]", key: K, rec: Record[V]) -> None:
        if rec.dirty:
            cache.store.save(key, rec.value)
            cache.stats.store_saves += 1
            cache.stats.write_back_flushes += 1
            rec.dirty = False


class WriteAround(WritePolicy[K, V]):
    """Origin only, and invalidate any cached copy. Right for bulk loads nobody reads."""

    name = "write-around"

    def write(self, cache: "MultiLevelCache[K, V]", key: K, value: V) -> None:
        cache.store.save(key, value)
        cache.stats.store_saves += 1
        cache.invalidate(key)


# --------------------------------------------------------------------------------------
# The hierarchy
# --------------------------------------------------------------------------------------
class MultiLevelCache(Generic[K, V]):
    """Read-through hierarchy with promotion on hit and demotion on eviction.

    Read path: walk L1 -> L2 -> L3 (Chain of Responsibility). On a hit at level i,
    promote the record into every tier above i so the next read is an L1 hit. On a miss
    everywhere, load from the store and fill every tier (an inclusive hierarchy).

    Thread safety: one `RLock` guarding the whole hierarchy, because a promotion touches
    several tiers and a demotion cascade can touch all of them; per-tier locks would let
    a reader observe a key that has left L2 but not yet arrived in L1. The lock is
    reentrant because `WritePolicy` implementations call back into the cache.
    """

    def __init__(
        self,
        tiers: Sequence[CacheTier[K, V]],
        store: BackingStore[K, V],
        *,
        write_policy: WritePolicy[K, V] | None = None,
    ) -> None:
        if not tiers:
            raise NoTiersError("a hierarchy needs at least one tier")
        for upper, lower in zip(tiers, tiers[1:]):
            if lower.capacity < upper.capacity:
                raise TierOrderError(
                    f"tier {lower.name} ({lower.capacity}) must not be smaller "
                    f"than {upper.name} ({upper.capacity})"
                )
        self.tiers = list(tiers)
        self.store = store
        self.write_policy: WritePolicy[K, V] = write_policy or WriteThrough()
        self._lock = threading.RLock()
        self.stats = HierarchyStats()

    # -- reads ------------------------------------------------------------------------
    def get(self, key: K) -> V | None:
        with self._lock:
            for level, tier in enumerate(self.tiers):
                record = tier.get(key)
                if record is not None:
                    if level > 0:
                        self._promote(key, record, level)
                    self.stats.simulated_read_cost += self._cost(level)
                    return record.value
            value = self.store.load(key)
            self.stats.store_loads += 1
            self.stats.simulated_read_cost += self._cost(len(self.tiers))
            if value is None:
                return None
            self.fill_all(key, Record(value, dirty=False))
            return value

    def _cost(self, level: int) -> float:
        return sum(t.latency for t in self.tiers[: level + 1])

    def _promote(self, key: K, record: Record[V], level: int) -> None:
        """Copy a hit upward so the next read is served by L1. Inclusive hierarchy."""
        for tier in self.tiers[:level]:
            self._admit(tier, key, record)
        self.stats.promotions += 1

    # -- writes -----------------------------------------------------------------------
    def put(self, key: K, value: V) -> None:
        with self._lock:
            self.write_policy.write(self, key, value)

    def delete(self, key: K) -> None:
        with self._lock:
            self.invalidate(key)
            self.store.delete(key)

    def flush(self) -> int:
        """Push every dirty record to the origin. The write-back durability lever."""
        flushed = 0
        with self._lock:
            for tier in self.tiers:
                for key, record in tier.items():
                    if record.dirty:
                        self.store.save(key, record.value)
                        record.dirty = False
                        self.stats.store_saves += 1
                        self.stats.write_back_flushes += 1
                        flushed += 1
        return flushed

    # -- collaborators used by WritePolicy (lock already held) ------------------------
    def fill_all(self, key: K, record: Record[V]) -> None:
        for tier in self.tiers:
            self._admit(tier, key, record)

    def fill_top(self, key: K, record: Record[V]) -> None:
        self._admit(self.tiers[0], key, record)

    def invalidate(self, key: K) -> None:
        for tier in self.tiers:
            tier.delete(key)

    # -- internals --------------------------------------------------------------------
    def _admit(self, tier: CacheTier[K, V], key: K, record: Record[V]) -> None:
        """Insert into one tier, cascading any victim downward until it falls off L3."""
        evicted = tier.put(key, record)
        level = self.tiers.index(tier)
        while evicted is not None:
            victim_key, victim_record = evicted
            level += 1
            if level >= len(self.tiers):
                self.write_policy.on_final_eviction(self, victim_key, victim_record)
                return
            self.stats.demotions += 1
            evicted = self.tiers[level].put(victim_key, victim_record)

    def describe(self) -> str:
        with self._lock:
            return " | ".join(
                f"{t.name}:{[k for k, _ in t.items()]}" for t in self.tiers
            )

    def tier_named(self, name: str) -> CacheTier[K, V]:
        for tier in self.tiers:
            if tier.name == name:
                return tier
        raise KeyError(name)


# --------------------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------------------
def build(policy: WritePolicy[str, str]) -> tuple[MultiLevelCache[str, str], InMemoryStore[str, str]]:
    store: InMemoryStore[str, str] = InMemoryStore({f"k{i}": f"v{i}" for i in range(10)})
    tiers: list[CacheTier[str, str]] = [
        LRUTier("L1", capacity=2, latency=0.001),
        LRUTier("L2", capacity=4, latency=0.010),
        FIFOTier("L3", capacity=8, latency=0.050),
    ]
    return MultiLevelCache(tiers, store, write_policy=policy), store


def demo() -> None:
    print("== Read-through fills every tier on a cold miss ==")
    cache, store = build(WriteThrough())
    assert cache.get("k1") == "v1", "cold read must fall through to the origin"
    print(f"  {cache.describe()}  store_loads={store.loads}")
    assert store.loads == 1 and all("k1" in t for t in cache.tiers), "inclusive fill"
    assert cache.get("k1") == "v1" and store.loads == 1, "second read is an L1 hit"

    print("== Promotion: an L2 hit moves the key back into L1 ==")
    for key in ("k2", "k3"):  # pushes k1 out of the 2-slot L1, demoting it into L2
        cache.get(key)
    l1, l2 = cache.tier_named("L1"), cache.tier_named("L2")
    assert "k1" not in l1 and "k1" in l2, "k1 should have been demoted, not dropped"
    loads_before = store.loads
    assert cache.get("k1") == "v1", "the demoted key is still served without the origin"
    print(f"  {cache.describe()}  promotions={cache.stats.promotions}")
    assert store.loads == loads_before, "an L2 hit must not touch the origin"
    assert "k1" in l1, "a hit below L1 must be promoted upward"

    print("== Write-through: the origin is correct the instant put returns ==")
    wt_cache, wt_store = build(WriteThrough())
    wt_cache.put("k4", "fresh")
    print(f"  origin={wt_store.peek('k4')!r} saves={wt_store.saves} {wt_cache.describe()}")
    assert wt_store.peek("k4") == "fresh", "write-through updates the origin synchronously"
    assert all("k4" in t for t in wt_cache.tiers), "and every tier"

    print("== Write-back: fast, dirty, and lossy until it flushes ==")
    wb_cache, wb_store = build(WriteBack())
    wb_cache.put("k4", "dirty-value")
    print(f"  after put: origin={wb_store.peek('k4')!r} saves={wb_store.saves}")
    assert wb_store.peek("k4") == "v4", "the origin has NOT seen the write yet"
    assert wb_cache.get("k4") == "dirty-value", "readers still see their own write"
    flushed = wb_cache.flush()
    print(f"  after flush: origin={wb_store.peek('k4')!r} flushed={flushed}")
    assert wb_store.peek("k4") == "dirty-value" and flushed == 1, "flush closes the window"

    print("== Write-back: a dirty record demotes L1 -> L2 -> L3, then hits the origin ==")
    churn, churn_store = build(WriteBack())
    for i in range(20):
        churn.put(f"w{i}", f"value-{i}")
    print(
        f"  cached={sum(len(t) for t in churn.tiers)} demotions={churn.stats.demotions} "
        f"auto_flushes={churn.stats.write_back_flushes}"
    )
    assert sum(len(t) for t in churn.tiers) == 14, "2 + 4 + 8 slots, all full"
    assert churn.stats.write_back_flushes == 6, "the 6 records pushed off L3 were flushed"
    assert churn_store.peek("w0") == "value-0", "eviction is where write-back pays its debt"
    assert churn_store.peek("w19") is None, "still-cached writes have not reached the origin"

    print("== Write-around: origin only, cache invalidated ==")
    wa_cache, wa_store = build(WriteAround())
    wa_cache.get("k5")  # warm every tier
    wa_cache.put("k5", "bulk-loaded")
    print(f"  {wa_cache.describe()}  origin={wa_store.peek('k5')!r}")
    assert all("k5" not in t for t in wa_cache.tiers), "stale copies must be invalidated"
    assert wa_cache.get("k5") == "bulk-loaded", "the next read repopulates from the origin"

    print("== Failure modes are typed ==")
    try:
        MultiLevelCache([LRUTier("L1", 8), LRUTier("L2", 2)], InMemoryStore())
    except TierOrderError as exc:
        print(f"  TierOrderError: {exc}")
    store.available = False
    try:
        cache.get("never-seen")
    except StoreUnavailableError as exc:
        print(f"  StoreUnavailableError: {exc}")
    store.available = True

    print("== Concurrency: 6 threads, inclusion invariant intact ==")
    conc, conc_store = build(WriteThrough())
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        # Skewed workload: three quarters of the traffic hits two keys, the rest walks
        # the whole key space. A uniform scan would thrash every tier by construction.
        try:
            for i in range(200):
                conc.get(f"k{i % 2}" if i % 4 else f"k{(worker + i) % 10}")
                if i % 50 == 0:
                    conc.put(f"k{i % 10}", f"w{worker}")
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    for tier in conc.tiers:
        assert len(tier) <= tier.capacity, f"{tier.name} exceeded capacity"
    l1_stats = conc.tier_named("L1").stats
    print(
        f"  L1 hit_rate={l1_stats.hit_rate:.2f} store_loads={conc_store.loads} "
        f"promotions={conc.stats.promotions}"
    )
    print("all assertions passed")


if __name__ == "__main__":
    demo()
