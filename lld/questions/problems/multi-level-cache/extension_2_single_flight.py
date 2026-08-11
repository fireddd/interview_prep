"""Extension 2 (Senior) — Single-flight origin loads, with the hierarchy lock released.

Read `MultiLevelCache.get` again and notice what the coarse lock is quietly doing: it is held
across `store.load`. So the hierarchy already has no stampede — but only because every reader
on the box, for every key, serialises behind whichever thread is currently waiting on a
200 ms origin call. That is not cache protection, it is a global stop-the-world on every miss.

This extension does the two halves of the fix, which only make sense together:

  1. **Release the lock around the origin call.** The tier walk stays under the lock (a
     promotion touches several tiers and must stay atomic); only the load happens outside.
  2. **Add single-flight**, because step 1 creates the stampede that step 1's absence was
     hiding. The first thread to miss a key becomes the loader; every other thread parks on
     that key's `Event` and takes the loader's result — value *or* exception.

Step 1 opens a hazard that is the real content of this tier. Between "leader reads the origin"
and "leader fills the tiers", a writer can land. Write-through saves the new value to the
origin and fills every tier; the leader then wakes up holding a value it read *before* that
write and would happily overwrite it, leaving the cache stale against an origin the caller was
told is authoritative. The fix is a per-key version counter, bumped by every `put` and every
`invalidate`: the loader stamps the version before it leaves, and on return refuses to install
its value if the stamp moved. It retries the load instead, so the write always wins.

Client contract delta:
  * `get` still returns the value or `None`. New: N concurrent misses on one key produce
    **exactly one** origin load, and all N callers receive the same value or the same
    exception object.
  * A `put` that completes while a load is in flight always wins. A read can therefore never
    install a value older than a completed write — but the cost is that one logical `get` may
    call the origin more than once (bounded at three attempts, then it gives up and returns
    what it has without caching it).
  * `get` no longer holds the hierarchy lock for the duration of an origin call, so a `put`
    issued during a cold read is no longer blocked behind it.

    python3 problems/multi-level-cache/extension_2_single_flight.py
"""
from __future__ import annotations

import threading
import time
from typing import Generic, Hashable, TypeVar

from solution import (
    BackingStore,
    FIFOTier,
    InMemoryStore,
    LRUTier,
    MultiLevelCache,
    Record,
    StoreUnavailableError,
    WriteThrough,
)

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")

_MISS = object()
MAX_LOAD_ATTEMPTS = 3


class _Flight(Generic[V]):
    """One in-progress origin load, and the slot its followers read the answer out of."""

    __slots__ = ("event", "value", "error")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.value: V | None = None
        self.error: BaseException | None = None


class SingleFlightCache(MultiLevelCache[K, V]):
    """Subclass overriding `get` only. Everything else — tiers, promotion, demotion
    cascade, write policies — is inherited untouched.

    Two locks now, and the ordering between them matters: the flight registry lock is a leaf.
    It is never held while the hierarchy lock is taken, so there is no lock-order inversion to
    reason about, and neither is ever held across the origin call.
    """

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._flights: dict[K, _Flight[V]] = {}
        self._flight_lock = threading.Lock()
        self._versions: dict[K, int] = {}
        self.coalesced = 0  # reads that rode along on somebody else's origin call
        self.stale_loads_discarded = 0

    # -- version stamps ---------------------------------------------------------------
    def put(self, key: K, value: V) -> None:
        with self._lock:
            self._versions[key] = self._versions.get(key, 0) + 1
            super().put(key, value)

    def invalidate(self, key: K) -> None:
        # Called directly, by `delete`, and by WriteAround. Bumping here covers all three.
        with self._lock:
            self._versions[key] = self._versions.get(key, 0) + 1
            super().invalidate(key)

    # -- reads ------------------------------------------------------------------------
    def _read_cached(self, key: K) -> object:
        """The tier walk, unchanged and still fully under the hierarchy lock."""
        with self._lock:
            for level, tier in enumerate(self.tiers):
                record = tier.get(key)
                if record is not None:
                    if level > 0:
                        self._promote(key, record, level)
                    self.stats.simulated_read_cost += self._cost(level)
                    return record.value
            return _MISS

    def get(self, key: K) -> V | None:
        cached = self._read_cached(key)
        if cached is not _MISS:
            return cached  # type: ignore[return-value]

        leader = False
        with self._flight_lock:
            flight = self._flights.get(key)
            if flight is None:
                flight = _Flight()
                self._flights[key] = flight
                leader = True
            else:
                self.coalesced += 1

        if not leader:
            if not flight.event.wait(timeout=10.0):  # pragma: no cover - watchdog
                raise TimeoutError(f"loader for {key!r} never finished")
            if flight.error is not None:
                raise flight.error
            return flight.value

        try:
            value = self._load_authoritative(key)
            flight.value = value
            return value
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            with self._flight_lock:
                self._flights.pop(key, None)
            flight.event.set()

    def _load_authoritative(self, key: K) -> V | None:
        """Load from the origin without holding the hierarchy lock, and refuse to install a
        result that a concurrent write has already superseded."""
        value: V | None = None
        for _ in range(MAX_LOAD_ATTEMPTS):
            with self._lock:
                stamp = self._versions.get(key, 0)

            value = self.store.load(key)  # the slow call, lock-free

            with self._lock:
                self.stats.store_loads += 1
                self.stats.simulated_read_cost += self._cost(len(self.tiers))
                if self._versions.get(key, 0) == stamp:
                    if value is not None:
                        self.fill_all(key, Record(value, dirty=False))
                    return value
            # A writer landed while we were at the origin. Our value is already history;
            # dropping it is the only way `put` can keep meaning "the origin is correct".
            self.stale_loads_discarded += 1
        return value  # gave up racing the writer; return uncached rather than cache a guess


# --------------------------------------------------------------------------------------
# A deterministic slow origin: blocks the first load of one key until it is released.
# --------------------------------------------------------------------------------------
class BlockingStore(BackingStore[str, str]):
    def __init__(self, inner: InMemoryStore[str, str], block_key: str) -> None:
        self._inner = inner
        self._block_key = block_key
        self.entered = threading.Event()
        self.release = threading.Event()
        self._blocked_once = False

    def load(self, key: str) -> str | None:
        value = self._inner.load(key)  # read the origin *now*, then stall
        if key == self._block_key and not self._blocked_once:
            self._blocked_once = True
            self.entered.set()
            assert self.release.wait(timeout=10.0), "test harness never released the loader"
        return value

    def save(self, key: str, value: str) -> None:
        self._inner.save(key, value)

    def delete(self, key: str) -> None:
        self._inner.delete(key)

    def peek(self, key: str) -> str | None:
        return self._inner.peek(key)

    @property
    def loads(self) -> int:
        return self._inner.loads


def build(block_key: str) -> tuple[SingleFlightCache[str, str], BlockingStore, InMemoryStore[str, str]]:
    origin: InMemoryStore[str, str] = InMemoryStore({f"k{i}": f"v{i}" for i in range(10)})
    store = BlockingStore(origin, block_key)
    tiers = [
        LRUTier[str, str]("L1", capacity=2, latency=0.001),
        LRUTier[str, str]("L2", capacity=4, latency=0.010),
        FIFOTier[str, str]("L3", capacity=8, latency=0.050),
    ]
    return SingleFlightCache(tiers, store, write_policy=WriteThrough()), store, origin


def spin_until(predicate, what: str, timeout: float = 5.0) -> None:
    """Poll instead of sleeping a guessed interval, so the demo is fast and deterministic."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.002)
    raise AssertionError(f"timed out waiting for {what}")


def main() -> None:
    print("== Eight concurrent misses on one key, one origin load ==")
    cache, store, origin = build("k1")
    results: list[str | None] = [None] * 8

    def reader(slot: int) -> None:
        results[slot] = cache.get("k1")

    threads = [threading.Thread(target=reader, args=(i,)) for i in range(8)]
    threads[0].start()
    assert store.entered.wait(timeout=5.0), "the leader never reached the origin"
    for t in threads[1:]:
        t.start()
    # If `get` still held the hierarchy lock across the origin call, the seven followers could
    # not even complete their tier walk and this would time out. Reaching 7 *is* the proof.
    spin_until(lambda: cache.coalesced == 7, "seven followers to join the flight")
    print(f"  leader is inside store.load; coalesced={cache.coalesced} store_loads={origin.loads}")
    store.release.set()
    for t in threads:
        t.join()

    assert results == ["v1"] * 8, results
    assert origin.loads == 1, f"single-flight failed: {origin.loads} origin loads"
    assert cache.coalesced == 7, cache.coalesced
    assert cache.get("k1") == "v1" and origin.loads == 1, "and it is cached afterwards"
    print(f"  8 readers, 1 load, all got {results[0]!r}")

    print("== A write that lands mid-load wins; the stale read is discarded ==")
    cache2, store2, origin2 = build("k7")
    seen: list[str | None] = [None]

    def slow_reader() -> None:
        seen[0] = cache2.get("k7")

    t = threading.Thread(target=slow_reader)
    t.start()
    assert store2.entered.wait(timeout=5.0), "the leader never reached the origin"
    # The leader is parked in store.load holding the OLD value. The hierarchy lock is free,
    # which is the only reason this write can proceed at all.
    cache2.put("k7", "fresh")
    print(f"  wrote k7=fresh while the loader was in flight; origin={origin2.peek('k7')!r}")
    store2.release.set()
    t.join()

    assert seen[0] == "fresh", f"the reader installed a stale value: {seen[0]!r}"
    assert cache2.stale_loads_discarded == 1, cache2.stale_loads_discarded
    assert origin2.loads == 2, f"one retry expected, got {origin2.loads} loads"
    for tier in cache2.tiers:
        record = tier.get("k7")
        assert record is None or record.value == "fresh", f"{tier.name} holds {record}"
    print(f"  reader returned {seen[0]!r}; discarded={cache2.stale_loads_discarded} "
          f"loads={origin2.loads}")

    print("== A failing origin fails every rider, not just the leader ==")
    cache3, store3, origin3 = build("k3")
    origin3.available = False
    errors: list[BaseException] = []
    barrier = threading.Barrier(4)

    def failing_reader() -> None:
        barrier.wait()
        try:
            cache3.get("k3")
        except BaseException as exc:
            errors.append(exc)

    fail_threads = [threading.Thread(target=failing_reader) for _ in range(4)]
    for th in fail_threads:
        th.start()
    for th in fail_threads:
        th.join()
    assert len(errors) == 4, errors
    assert all(isinstance(e, StoreUnavailableError) for e in errors), errors
    assert all("k3" in str(e) for e in errors), errors
    assert all(t.get("k3") is None for t in cache3.tiers), "an outage caches nothing"
    print(f"  4 readers, 4 x {type(errors[0]).__name__} — an outage is never a silent None")

    print("== Throughput sanity: 6 threads, skewed workload, tiers intact ==")
    conc, conc_store, conc_origin = build("nothing")
    worker_errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            for i in range(200):
                conc.get(f"k{i % 2}" if i % 4 else f"k{(worker + i) % 10}")
                if i % 50 == 0:
                    conc.put(f"k{i % 10}", f"w{worker}")
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            worker_errors.append(exc)

    workers = [threading.Thread(target=hammer, args=(w,)) for w in range(6)]
    for th in workers:
        th.start()
    for th in workers:
        th.join()
    assert not worker_errors, worker_errors
    for tier in conc.tiers:
        assert len(tier) <= tier.capacity, f"{tier.name} exceeded capacity"
    assert not conc._flights, "every flight must be retired"
    assert conc_origin.loads <= 60, f"single-flight should keep origin traffic low: {conc_origin.loads}"
    print(
        f"  origin_loads={conc_origin.loads} coalesced={conc.coalesced} "
        f"discarded={conc.stale_loads_discarded} promotions={conc.stats.promotions}"
    )

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
