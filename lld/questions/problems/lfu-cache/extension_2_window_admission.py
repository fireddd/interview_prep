"""Extension 2 (Senior) — A W-TinyLFU admission window in front of the main cache.

`TinyLFUAdmission` has a cost the solution names out loud: ties go to the incumbent, so a key
the doorkeeper has never seen cannot displace anything. `put` returns `False`, the value is
dropped, and a genuinely new-but-hot key has to be *missed* several times before it is allowed
in. This extension adds the fix production W-TinyLFU uses: a small LRU probation window that
admits everything unconditionally. The doorkeeper is only consulted when a key falls off the
window and asks to enter the main region — by which point it has a request history to be
judged on.

The lifecycle grows a stage. A key is now: in the window (probation), in the main cache
(admitted), or gone. Three things follow, and they are the interview:

  * **Rejection is deferred, and it is deferred onto a different key.** A `put` no longer
    decides the fate of the key you just wrote; it decides the fate of whichever key the
    window displaces. `rejected` is therefore a property of the workload, not of any one call.
  * **The two stores must move as one.** A window victim is removed from the window and
    offered to the main cache; if that pair is not atomic a reader can see the key in neither.
    The wrapper holds its own lock across the whole hand-off, and the demo asserts
    `window_evictions == promoted + rejected` — nothing evaporates in the middle.
  * **The sketch has to see window traffic.** Requests served by the window never reach
    `LFUCache`, so the wrapper records them into the policy itself. Miss that and the window
    silently starves every key it protects: they leave probation with no history at all.

Client contract delta, and it is a real one:
  * `put` now returns `True` for every newcomer. It means "stored, and servable now" — it no
    longer means "admitted to the main cache". A caller who needs that must ask `key in cache`
    after the window has turned over. The `False` return survives only for the case where a
    window victim is refused entry, so `False` is now about a key you did not name.
  * `frequency(key)` is 0 for a key that is still in probation: the main cache has never seen
    it. Window residency is reported separately by `in_window(key)`.
  * Eviction order inside the main cache is unchanged — still least-frequently-used, ties by
    insertion order. The window is strictly LRU and strictly in front.

Known wart, stated rather than hidden: offering a window victim to the main cache goes through
`LFUCache.put`, which records that key in the sketch one extra time. It inflates every
candidate by exactly one at the moment it is judged, so candidates keep their relative order
and only the tie against the incumbent shifts. Removing it would need a non-recording promote
entry point on `LFUCache` — a core change, which this tier does not get to make.

    python3 problems/lfu-cache/extension_2_window_admission.py
"""
from __future__ import annotations

import threading
from typing import Generic, Hashable, Iterator, TypeVar

from solution import AdmissionPolicy, CacheStats, LFUCache, TinyLFUAdmission

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class WindowedLFU(Generic[K, V]):
    """A small LRU probation window composed in front of an unmodified `LFUCache`.

    Composition, not subclassing: the window is a different eviction discipline (recency) on
    a different population (unproven keys), and pushing it into `LFUCache` would put two
    orderings in one class. The main region keeps its frequency buckets and its `_min_freq`
    pointer exactly as they are.
    """

    def __init__(
        self,
        capacity: int,
        *,
        window: int = 1,
        admission: AdmissionPolicy | None = None,
    ) -> None:
        if window <= 0:
            raise ValueError("window must be positive")
        self._window_size = window
        self._policy: AdmissionPolicy = admission if admission is not None else TinyLFUAdmission()
        self._main: LFUCache[K, V] = LFUCache(capacity, admission=self._policy)
        self._window: dict[K, V] = {}
        self._lock = threading.RLock()
        self.window_evictions = 0
        self.promoted = 0
        self.rejected = 0
        self.window_hits = 0

    # -- reads ------------------------------------------------------------------------
    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            if key in self._window:
                self._policy.record(key)  # the sketch must see probation traffic
                value = self._window.pop(key)
                self._window[key] = value  # re-insert = most recently used
                self.window_hits += 1
                self._main.stats.hits += 1
                return value
            return self._main.get(key, default)

    def in_window(self, key: K) -> bool:
        with self._lock:
            return key in self._window

    def frequency(self, key: K) -> int:
        """0 while a key is on probation — the main cache has genuinely never seen it."""
        with self._lock:
            return self._main.frequency(key)

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._window or key in self._main

    def __len__(self) -> int:
        with self._lock:
            return len(self._window) + len(self._main)

    def keys(self) -> Iterator[K]:
        with self._lock:
            return iter(list(self._window) + list(self._main.keys()))

    @property
    def stats(self) -> CacheStats:
        return self._main.stats

    def describe(self) -> str:
        with self._lock:
            return f"window={list(self._window)} main={self._main.snapshot()}"

    # -- writes -----------------------------------------------------------------------
    def put(self, key: K, value: V) -> bool:
        """Always stores. Returns False only when a *displaced* window key was refused."""
        with self._lock:
            if key in self._main:
                return self._main.put(key, value)
            if key in self._window:
                self._policy.record(key)
                del self._window[key]
                self._window[key] = value
                return True
            self._policy.record(key)
            self._window[key] = value
            if len(self._window) > self._window_size:
                return self._graduate()
            return True

    def delete(self, key: K) -> bool:
        with self._lock:
            if key in self._window:
                del self._window[key]
                return True
            return self._main.delete(key)

    def age(self) -> None:
        with self._lock:
            self._main.age()

    # -- internals --------------------------------------------------------------------
    def _graduate(self) -> bool:
        """Hand the oldest probation key to the doorkeeper. Atomic with the window removal.

        The pop and the offer happen under one lock precisely so that no reader can observe
        the key in neither store. Split them and you get the classic hand-off bug: the key is
        out of the window, not yet in the main cache, and a concurrent `get` reports a miss
        for a value the cache is holding in a local variable.
        """
        victim_key = next(iter(self._window))
        victim_value = self._window.pop(victim_key)
        self.window_evictions += 1
        if self._main.put(victim_key, victim_value):
            self.promoted += 1
            return True
        self.rejected += 1
        return False


def build_plain(capacity: int) -> LFUCache[str, int]:
    return LFUCache(capacity, admission=TinyLFUAdmission())


def main() -> None:
    print("== Baseline: plain TinyLFU refuses a key it has never seen ==")
    plain = build_plain(2)
    plain.put("popular", 1)
    for _ in range(30):
        plain.get("popular")
    plain.put("filler", 0)
    admitted = plain.put("newcomer", 99)
    print(f"  put('newcomer') -> {admitted}; keys={sorted(plain.keys())}")
    assert admitted is False, "the doorkeeper has no history for a brand-new key"
    assert plain.get("newcomer") is None, "and the value was dropped on the floor"

    print("== With a probation window, the same key is stored and servable at once ==")
    cache: WindowedLFU[str, int] = WindowedLFU(2, window=2, admission=TinyLFUAdmission())
    cache.put("popular", 1)
    for _ in range(30):
        cache.get("popular")
    cache.put("a", 0)
    cache.put("b", 0)  # pushes 'popular' out of probation and into the main region
    print(f"  {cache.describe()}")
    assert "popular" in cache and cache.frequency("popular") >= 1, cache.describe()
    for _ in range(10):
        cache.get("popular")
    assert cache.frequency("popular") == 11, cache.frequency("popular")

    stored = cache.put("newcomer", 99)
    print(f"  put('newcomer') -> {stored}; in_window={cache.in_window('newcomer')}")
    assert stored is True, "the window admits unconditionally"
    assert cache.get("newcomer") == 99, "and serves it immediately"
    assert cache.frequency("newcomer") == 0, "while the main cache has still never seen it"

    print("== A key that keeps being asked for graduates; a one-hit-wonder does not ==")
    for _ in range(8):
        cache.get("newcomer")  # builds sketch history while still on probation
    before = (cache.promoted, cache.rejected)
    cache.put("throwaway-1", 0)
    cache.put("throwaway-2", 0)  # evicts 'newcomer' from the window, doorkeeper judges it
    print(f"  {cache.describe()}  promoted={cache.promoted} rejected={cache.rejected}")
    assert "newcomer" in cache, "a key requested 10 times must earn its way into the main cache"
    assert cache.frequency("newcomer") == 1, "it enters the main region at frequency 1"
    assert cache.promoted == before[0] + 1, (before, cache.promoted)

    print("== Scan resistance survives the window ==")
    hot_freq = cache.frequency("popular")
    rejected_before = cache.rejected
    for i in range(20):
        cache.put(f"scan-{i}", i)
    print(f"  {cache.describe()}")
    print(f"  rejected {cache.rejected - rejected_before} of 20 scan keys")
    assert "popular" in cache, "a 20-key scan must not dislodge the hot key"
    assert cache.frequency("popular") == hot_freq, "and must not disturb its counter"
    assert cache.rejected - rejected_before >= 15, cache.rejected - rejected_before
    assert len(cache) == 4, f"2 main slots + 2 window slots, no more: {len(cache)}"

    print("== Nothing is lost in the hand-off ==")
    assert cache.window_evictions == cache.promoted + cache.rejected, (
        f"{cache.window_evictions} != {cache.promoted} + {cache.rejected}"
    )
    print(f"  window_evictions={cache.window_evictions} = promoted={cache.promoted} "
          f"+ rejected={cache.rejected}")

    print("== Concurrency: 8 threads, the conservation law still holds ==")
    shared: WindowedLFU[int, int] = WindowedLFU(32, window=4, admission=TinyLFUAdmission())
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            for i in range(300):
                shared.put((worker * 7 + i) % 120, i)
                shared.get(i % 60)
        except BaseException as exc:  # pragma: no cover - reported by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert shared.window_evictions == shared.promoted + shared.rejected, "hand-off leaked"
    assert len(shared._window) <= 4, len(shared._window)
    assert len(shared._main) <= 32, len(shared._main)
    bucketed = sum(len(b) for b in shared._main._buckets.values())
    assert bucketed == len(shared._main), "the main region's buckets stayed consistent"
    print(f"  size={len(shared)} evictions={shared.window_evictions} "
          f"promoted={shared.promoted} rejected={shared.rejected}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
