"""Extension 3 (Staff) — Weighted access, where a range scan counts as ten reads.

The ask is small and it detonates the core invariant. Not every access is worth the same: a
point lookup is one use, a 10-row range scan over a key is worth ten, a background integrity
sweep should be worth zero. So `get` grows a `weight`.

THE TENSION. `LFUCache`'s O(1) claim rests on one sentence in the README: "the pointer is only
correct because counters increase by exactly one — when the bucket at `_min_freq` empties after
a bump, the new minimum is exactly `_min_freq + 1`." A weighted bump moves a key from bucket f
to bucket f+w. The bucket it vacates may be the minimum, and the new minimum is now *somewhere*
above f with nothing to say where. Three ways out, and they are all bad in different ways:

  1. Recompute `min(self._buckets)` on every emptying bump. Correct, and O(distinct
     frequencies) — which on a skewed workload is O(n). The stated non-functional requirement
     ("O(1) with no amortisation hand-waving") is gone.
  2. Apply weight w as w separate +1 bumps. Keeps every existing proof intact and costs O(w).
     A weight of 10,000 for a full-table scan then costs 10,000 dict operations, which turns
     the cheapest possible signal into the most expensive call in the system.
  3. Give up exactness instead of giving up the bound.

THE RESOLUTION: option 3. Bucket on `credit.bit_length()` — a logarithmic band — instead of on
the raw counter. Credit is still tracked exactly, per key, and still increases by the weight.
Only the *bucketing* is quantised. Two things follow immediately:

  * The number of live bands is bounded by 64 whatever the traffic, because credit is a
    64-bit-ish integer. So repairing `_min_freq` by scanning upward from the emptied band is
    bounded by a constant that does not depend on the number of cached keys — the O(1) claim
    survives, with the constant written down instead of hidden.
  * "Least frequently used" becomes "least frequently used to within a factor of two, ties by
    insertion order". The demo asserts that bound holds exactly: the evicted key's credit is
    always strictly less than twice the smallest credit in the cache.

Why that is the right trade here and not a cop-out: the frequency counter was never exact
history in the first place. `age()` halves it, and the doorkeeper that decides what gets in at
all is a count-min sketch that openly overcounts. Precision to the individual access was
already gone; what the cache actually needs is a total order that is *right about magnitude*.
Banding gives that and keeps the bound. If a caller genuinely needs exact ordering they should
say so, and the answer is option 1 plus an honest O(distinct frequencies) on eviction — not a
banded cache pretending to be exact.

Client contract delta, stated plainly:
  * `get(key, weight=w)` and `put(key, value, weight=w)` accept a positive integer weight; the
    default of 1 makes every existing call site mean what it meant before.
  * Eviction guarantees the victim's credit is within a factor of two of the minimum, ties
    broken by insertion order into the band. It is no longer "the minimum".
  * `frequency(key)` now returns the *band* (1, 2, 3, ... = log2 class), not the access count.
    `credit(key)` returns the exact accumulated weight. `snapshot()` is keyed by band.
  * `age()` halves credits, not bands, so relative order is still preserved.

    python3 problems/lfu-cache/extension_3_weighted_access.py
"""
from __future__ import annotations

import random
import threading

from solution import AdmissionPolicy, LFUCache, _Entry

MAX_BAND = 64  # a credit never exceeds 2**64, so this is the whole address space of bands


class WeightedLFUCache(LFUCache[str, int]):
    """LFU with weighted accesses, bucketed by `credit.bit_length()`.

    Subclassed rather than wrapped because the thing that changes is `_bump` — the private
    hook that decides which bucket a key moves to — and there is no seam for that. That is
    itself the finding: `AdmissionPolicy` is the extension point for *who gets in*, and this
    cache has no extension point for *how uses are counted*. If weighted access were a
    requirement from the start, `_bump` would be a strategy.

    Weight reaches `_bump` through `_pending_weight`, set inside the same `RLock` the base
    class re-acquires. That is safe only because the lock is reentrant and we hold it across
    the `super()` call; with a plain `Lock` this trick would deadlock, and with no lock it
    would be a data race on a shared field.
    """

    def __init__(self, capacity: int, *, admission: AdmissionPolicy | None = None) -> None:
        super().__init__(capacity, admission=admission)
        self._credit: dict[str, int] = {}
        self._pending_weight = 1
        self.max_repair_scan = 0  # instrumentation for the O(1) claim

    # -- public API -------------------------------------------------------------------
    def get(self, key: str, default: int | None = None, *, weight: int = 1) -> int | None:
        if weight < 0:
            raise ValueError("weight must not be negative")
        with self._lock:
            self._pending_weight = weight
            try:
                return super().get(key, default)
            finally:
                self._pending_weight = 1

    def put(self, key: str, value: int, *, weight: int = 1) -> bool:
        if weight < 0:
            raise ValueError("weight must not be negative")
        with self._lock:
            fresh = key not in self._entries
            self._pending_weight = weight
            try:
                stored = super().put(key, value)
            finally:
                self._pending_weight = 1
            if stored and fresh:
                self._credit[key] = 1  # a newcomer enters at credit 1, band 1
            return stored

    def credit(self, key: str) -> int:
        """The exact accumulated weight. `frequency()` returns the band it falls in."""
        with self._lock:
            return self._credit.get(key, 0)

    def band_of(self, credit: int) -> int:
        return max(1, credit.bit_length())

    def age(self) -> None:
        """Halve credits, then re-band. Order-preserving, because halving is monotonic.

        Not reusable from the base class: the base halves the bucket key, and here the bucket
        key is a logarithm, so halving it would divide the credit by 2**(band/2).
        """
        with self._lock:
            rebuilt: dict[int, dict[str, None]] = {}
            for band in sorted(self._buckets):
                for key in self._buckets[band]:
                    halved = max(1, self._credit[key] // 2)
                    self._credit[key] = halved
                    entry = self._entries[key]
                    entry.freq = self.band_of(halved)
                    rebuilt.setdefault(entry.freq, {})[key] = None
            self._buckets = rebuilt
            self._min_freq = min(rebuilt) if rebuilt else 0

    # -- internals (caller holds the lock) --------------------------------------------
    def _bump(self, key: str, entry: _Entry[int]) -> None:
        """Move a key to the band its new credit falls in, and repair `_min_freq`.

        The base class can assert the new band is `old + 1`; here it may be any band above,
        or the same one. Same-band bumps still re-insert, so recency inside a band stays the
        tie-break, exactly as the contract promises.
        """
        credit = self._credit.get(key, 1) + self._pending_weight
        self._credit[key] = credit
        band = self.band_of(credit)
        old = entry.freq

        bucket = self._buckets[old]
        del bucket[key]
        if not bucket:
            del self._buckets[old]
        entry.freq = band
        self._buckets.setdefault(band, {})[key] = None

        if old not in self._buckets and self._min_freq == old:
            self._min_freq = self._repair_from(old)

    def _repair_from(self, start: int) -> int:
        """Scan upward for the lowest live band. Bounded by MAX_BAND, not by cache size."""
        steps = 0
        band = start
        while band <= MAX_BAND:
            steps += 1
            if self._buckets.get(band):
                self.max_repair_scan = max(self.max_repair_scan, steps)
                return band
            band += 1
        self.max_repair_scan = max(self.max_repair_scan, steps)
        return min(self._buckets) if self._buckets else 0

    def _remove(self, key: str) -> None:
        self._credit.pop(key, None)
        super()._remove(key)


def main() -> None:
    print("== A weighted access outranks several cheap ones ==")
    cache = WeightedLFUCache(2)
    cache.put("scanned", 1)
    cache.get("scanned", weight=32)  # one range scan
    cache.put("polled", 2)
    for _ in range(5):
        cache.get("polled")  # five point lookups
    print(f"  credits: scanned={cache.credit('scanned')} polled={cache.credit('polled')}")
    print(f"  bands:   scanned={cache.frequency('scanned')} polled={cache.frequency('polled')}")
    assert cache.credit("scanned") == 33 and cache.credit("polled") == 6
    assert cache.frequency("scanned") == 6 and cache.frequency("polled") == 3
    cache.put("newcomer", 3)
    assert "polled" not in cache and "scanned" in cache, sorted(cache.keys())
    print(f"  after put(newcomer): keys={sorted(cache.keys())}")

    print("== The approximation, and its exact bound ==")
    banded = WeightedLFUCache(3)
    banded.put("A", 1)
    banded.put("B", 2)
    banded.get("A", weight=14)  # credit 15 -> band 4
    banded.get("B", weight=7)   # credit  8 -> band 4, same band, and A got there first
    victim = banded._victim()
    residents = {k: banded.credit(k) for k in banded.keys()}
    print(f"  credits={residents} bands={banded.snapshot()} victim={victim!r}")
    assert residents == {"A": 15, "B": 8}, residents
    assert banded.frequency("A") == banded.frequency("B") == 4, "same band, ordering lost"
    assert victim == "A", "insertion order into the band decides, so the hotter key loses"
    # Exact LFU would have evicted B. This is the cost, and it is bounded:
    assert banded.credit(victim) < 2 * min(residents.values()), residents
    print(f"  evicted credit {banded.credit(victim)} < 2 x minimum {min(residents.values())}")

    print("== The bound holds across a randomised weighted workload ==")
    rng = random.Random(7)
    fuzz = WeightedLFUCache(40)
    worst_ratio = 0.0
    for step in range(4_000):
        key = f"k{rng.randrange(120)}"
        weight = rng.choice([1, 1, 1, 2, 5, 10, 100])
        if fuzz.get(key, weight=weight) is None:
            if len(fuzz) >= 40:
                candidate = fuzz._victim()
                credits = [fuzz.credit(k) for k in fuzz.keys()]
                ratio = fuzz.credit(candidate) / min(credits)
                worst_ratio = max(worst_ratio, ratio)
                assert fuzz.credit(candidate) < 2 * min(credits), (candidate, credits)
            fuzz.put(key, step, weight=weight)
    print(f"  4000 weighted accesses, worst victim/minimum ratio = {worst_ratio:.3f}")
    assert 1.0 < worst_ratio < 2.0, worst_ratio  # non-trivial, and inside the promise

    print("== The O(1) claim survives: repair cost does not depend on cache size ==")
    scans = []
    for capacity in (50, 500):
        big = WeightedLFUCache(capacity)
        rng = random.Random(11)
        for step in range(capacity * 40):
            key = f"k{rng.randrange(capacity * 3)}"
            weight = rng.choice([1, 4, 64, 4096, 1_000_000])
            if big.get(key, weight=weight) is None:
                big.put(key, step, weight=weight)
        live_bands = sorted(big._buckets)
        scans.append(big.max_repair_scan)
        print(
            f"  capacity={capacity:<4} entries={len(big):<4} live bands={len(live_bands):<3}"
            f" max band={max(live_bands):<3} worst _min_freq scan={big.max_repair_scan}"
        )
        assert max(live_bands) <= MAX_BAND
        assert big.max_repair_scan <= MAX_BAND, big.max_repair_scan
    assert scans[1] <= scans[0], (
        f"ten times the entries must not cost more repair: {scans[0]} at 50, {scans[1]} at 500"
    )
    assert max(scans) <= MAX_BAND, scans
    print(f"  worst scans {scans[0]} (n=50) and {scans[1]} (n=500): bounded by bands, not by n")

    print("== Aging halves credits, not bands ==")
    aged = WeightedLFUCache(2)
    aged.put("legacy", 1)
    aged.get("legacy", weight=1_000)
    aged.put("rising", 2)
    aged.get("rising", weight=30)
    aged.age()
    print(f"  legacy {aged.credit('legacy')} (band {aged.frequency('legacy')}), "
          f"rising {aged.credit('rising')} (band {aged.frequency('rising')})")
    assert aged.credit("legacy") == 500 and aged.credit("rising") == 15
    assert aged.frequency("legacy") == 9 and aged.frequency("rising") == 4
    assert aged.frequency("legacy") > aged.frequency("rising"), "order preserved"

    print("== Concurrency: bands stay consistent under 8 threads ==")
    shared = WeightedLFUCache(64)
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            local = random.Random(worker)
            for i in range(400):
                key = f"k{(worker * 7 + i) % 200}"
                shared.put(key, i, weight=local.choice([1, 3, 50]))
                shared.get(f"k{i % 100}", weight=local.choice([1, 250]))
        except BaseException as exc:  # pragma: no cover - reported by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    assert len(shared) == 64, len(shared)
    bucketed = sum(len(b) for b in shared._buckets.values())
    assert bucketed == len(shared), "every entry lives in exactly one band"
    assert set(shared._credit) == set(shared.keys()), "credit table tracks the entry table"
    assert shared._min_freq == min(shared._buckets), "the pointer still names the coldest band"
    print(f"  size={len(shared)} bands={sorted(shared._buckets)} min_band={shared._min_freq}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
