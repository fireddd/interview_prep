"""Extension 2 (Senior) — Treeified buckets: surviving a hash-flooding attack.

Separate chaining is documented as degrading *gracefully*: a bad hash makes lookups linear but
never makes them wrong. "Linear" is fine when the hash is merely mediocre. It is not fine when an
adversary picks the keys. If a caller can choose keys that all land in one slot — a hash-flooding
attack, named in the README and defended in CPython by salting `str` hashes — one bucket holds
every entry and a single lookup walks the whole map. n inserts then cost O(n^2), from one HTTP
handler stuffing a form dictionary.

Java 8's answer, and this extension: when a bucket grows past eight entries, convert it into an
ordered structure so probing it is O(log n) instead of O(n), and convert it back when it shrinks.

**The ordering problem is the interesting part.** A search tree needs an order, and map keys are
only `Hashable` — never `Comparable`. `HashMap` cannot demand `<` from a key type it accepts
today. So the bin is ordered by the *digest*, which every key has by construction, and the short
run of entries sharing one digest is scanned linearly. That is exactly what Java does (hash
first, `Comparable` second, identity tiebreak last), and it is why treeification bounds the
attack rather than eliminating it: an attacker who can force digest *collisions* rather than
merely slot collisions still gets a linear run. Forcing a full 64-bit blake2b collision is a much
harder problem than forcing `digest % capacity` to agree, which is the whole point.

Two more decisions carried over from Java, both deliberate:
  * `MIN_TREEIFY_CAPACITY = 64`. A long bucket in a tiny table means the table is tiny, not that
    the hash is hostile. Below 64 slots, grow instead — resizing is the cheaper fix.
  * `UNTREEIFY_AT = 6`, below `TREEIFY_AT = 8`. The gap is hysteresis: converting at the same
    number in both directions makes a bucket oscillating around the threshold pay a conversion
    on every other operation.

Client contract delta: none that a caller may rely on, and that is load-bearing rather than
lucky. Within a treeified bin, `items()` yields entries in digest order instead of insertion
order — legal *only* because the contract already says iteration order is unspecified and may
change across resizes. A map that had promised insertion order could not ship this at all.
Keys gain no new requirement: still `Hashable`, still no `__lt__`.

    python3 problems/hashmap/extension_2_treeified_buckets.py
"""
from __future__ import annotations

import bisect
from typing import Iterator

from solution import (
    HashMap,
    K,
    SeparateChaining,
    V,
    _MISSING,
    stable_hash,
)


class _OrderedBin:
    """A treeified bucket, kept as a digest-ordered run searched with `bisect`.

    A real implementation uses a red-black tree; rotations are not the lesson and would bury it.
    A sorted array gives the same O(log n) probe count with O(n) memmove on insert — which for
    the sizes a bin ever reaches (this only exists because a bucket got pathological) is a memcpy,
    not a scan. The lesson is the *ordering key*, and that is identical either way.
    """

    __slots__ = ("digests", "entries")

    def __init__(self) -> None:
        self.digests: list[int] = []
        self.entries: list[tuple[K, V]] = []

    def __len__(self) -> int:
        return len(self.digests)

    def locate(self, key: K, digest: int) -> tuple[int, int]:
        """Return (index or -1, probe count). Probes = binary search + equal-digest run."""
        steps = max(1, len(self.digests).bit_length())
        index = bisect.bisect_left(self.digests, digest)
        while index < len(self.digests) and self.digests[index] == digest:
            steps += 1
            if self.entries[index][0] == key:
                return index, steps
            index += 1
        return -1, steps

    def insert(self, key: K, value: V, digest: int) -> tuple[bool, int]:
        index, steps = self.locate(key, digest)
        if index >= 0:
            self.entries[index] = (key, value)
            return False, steps
        at = bisect.bisect_right(self.digests, digest)
        self.digests.insert(at, digest)
        self.entries.insert(at, (key, value))
        return True, steps

    def remove(self, key: K, digest: int) -> bool:
        index, _ = self.locate(key, digest)
        if index < 0:
            return False
        del self.digests[index]
        del self.entries[index]
        return True

    def triples(self) -> list[tuple[int, K, V]]:
        return [(d, k, v) for d, (k, v) in zip(self.digests, self.entries)]


class TreeifiedChaining(SeparateChaining[K, V]):
    """`SeparateChaining` where a pathological bucket promotes itself to an ordered bin.

    Subclasses rather than wraps because `CollisionStrategy` *is* the slot-layout seam and the
    only thing that changes is the slot layout; capacity, size and `ProbeStats` bookkeeping are
    inherited untouched. `HashMap` instantiates it with `strategy=TreeifiedChaining` and is none
    the wiser — including on resize, where it builds a fresh strategy and the bins re-form
    naturally from whichever buckets are still pathological at the new capacity.

    Buckets hold `(digest, key, value)` rather than `(key, value)` so a promotion does not need
    the hash function, which the strategy deliberately does not have. Storing the digest also
    lets every comparison start with an int check and only touch `__eq__` on a digest match —
    free, and it matters when keys are large.
    """

    name = "chaining+treeified"
    TREEIFY_AT = 8
    UNTREEIFY_AT = 6
    MIN_TREEIFY_CAPACITY = 64

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._bins: dict[int, _OrderedBin] = {}
        self.treeify_events = 0
        self.untreeify_events = 0

    @property
    def treeified_bins(self) -> int:
        return len(self._bins)

    def _slot(self, digest: int) -> int:
        return digest % self.capacity

    # -- core operations -----------------------------------------------------------------
    def get(self, key: K, digest: int) -> object:
        slot = self._slot(digest)
        ordered = self._bins.get(slot)
        if ordered is not None:
            index, steps = ordered.locate(key, digest)
            self.stats.record(steps)
            return _MISSING if index < 0 else ordered.entries[index][1]
        bucket = self._buckets[slot]
        for probes, (stored_digest, stored_key, value) in enumerate(bucket, start=1):
            if stored_digest == digest and stored_key == key:
                self.stats.record(probes)
                return value
        self.stats.record(max(1, len(bucket)))
        return _MISSING

    def put(self, key: K, value: V, digest: int) -> bool:
        slot = self._slot(digest)
        ordered = self._bins.get(slot)
        if ordered is not None:
            inserted, steps = ordered.insert(key, value, digest)
            self.stats.record(steps)
            self.size += inserted
            return inserted
        bucket = self._buckets[slot]
        for index, (stored_digest, stored_key, _) in enumerate(bucket):
            if stored_digest == digest and stored_key == key:
                bucket[index] = (digest, key, value)
                self.stats.record(index + 1)
                return False
        bucket.append((digest, key, value))
        self.stats.record(len(bucket))
        self.size += 1
        if len(bucket) > self.TREEIFY_AT and self.capacity >= self.MIN_TREEIFY_CAPACITY:
            self._treeify(slot)
        return True

    def delete(self, key: K, digest: int) -> bool:
        slot = self._slot(digest)
        ordered = self._bins.get(slot)
        if ordered is not None:
            if not ordered.remove(key, digest):
                return False
            self.size -= 1
            if len(ordered) < self.UNTREEIFY_AT:
                self._untreeify(slot)
            return True
        bucket = self._buckets[slot]
        for index, (stored_digest, stored_key, _) in enumerate(bucket):
            if stored_digest == digest and stored_key == key:
                del bucket[index]
                self.size -= 1
                return True
        return False

    def items(self) -> Iterator[tuple[K, V]]:
        for slot, bucket in enumerate(self._buckets):
            ordered = self._bins.get(slot)
            if ordered is not None:
                yield from ordered.entries
            else:
                for _, key, value in bucket:
                    yield key, value

    def longest_bucket(self) -> int:
        plain = max((len(b) for b in self._buckets), default=0)
        return max([plain, *(len(b) for b in self._bins.values())])

    # -- shape transitions ---------------------------------------------------------------
    def _treeify(self, slot: int) -> None:
        ordered = _OrderedBin()
        for digest, key, value in self._buckets[slot]:
            ordered.insert(key, value, digest)
        self._buckets[slot].clear()
        self._bins[slot] = ordered
        self.treeify_events += 1

    def _untreeify(self, slot: int) -> None:
        ordered = self._bins.pop(slot)
        self._buckets[slot] = ordered.triples()
        self.untreeify_events += 1


def flood_hash(key: object) -> int:
    """The attacker's gift: distinct digests that all land in slot 0 for any capacity <= 4096.

    This is what a real hash-flooding attack produces — the keys are not equal and their digests
    are not equal, they simply agree modulo the table size, which is the only thing the map
    actually uses.
    """
    return stable_hash(key) * 4096


def _probe_report(m: HashMap[str, int]) -> str:
    return f"probes={m.stats.probes} longest={m.stats.longest_probe}"


def main() -> None:
    attack = [f"evil-{i}" for i in range(400)]

    print("== Under attack, plain chaining walks the whole map on every lookup ==")
    plain: HashMap[str, int] = HashMap(capacity=8, hash_fn=flood_hash)
    for i, key in enumerate(attack):
        plain[key] = i
    insert_probes = plain.stats.probes
    plain.stats.probes = plain.stats.longest_probe = plain.stats.collisions = 0
    for key in attack:
        _ = plain[key]
    assert plain._table.longest_bucket() == 400, plain._table.longest_bucket()  # one bucket, all
    assert plain.stats.longest_probe == 400, plain.stats.longest_probe
    print(f"  cap={plain.capacity} longest_bucket=400 insert_probes={insert_probes}")
    print(f"  400 lookups: {_probe_report(plain)}")
    flat_lookup_probes = plain.stats.probes

    print("== Treeified: the same attack, bounded to a binary search ==")
    treed: HashMap[str, int] = HashMap(
        capacity=8, strategy=TreeifiedChaining, hash_fn=flood_hash
    )
    for i, key in enumerate(attack):
        treed[key] = i
    table = treed._table
    assert isinstance(table, TreeifiedChaining)
    treed.stats.probes = treed.stats.longest_probe = treed.stats.collisions = 0
    for key in attack:
        _ = treed[key]
    print(f"  cap={treed.capacity} treeified_bins={table.treeified_bins} "
          f"promotions={table.treeify_events}")
    print(f"  400 lookups: {_probe_report(treed)}")

    # The hard part: a bounded worst case, not merely a smaller average.
    assert table.treeified_bins == 1, table.treeified_bins
    assert treed.stats.longest_probe <= 12, treed.stats.longest_probe
    assert treed.stats.probes * 15 < flat_lookup_probes, (treed.stats.probes, flat_lookup_probes)
    print(f"  worst single lookup: 400 probes -> {treed.stats.longest_probe} "
          f"({flat_lookup_probes // treed.stats.probes}x less total work)")

    print("== Correctness is not traded away: 400/400, and misses still miss ==")
    assert len(treed) == 400
    assert all(treed[key] == i for i, key in enumerate(attack))
    assert treed.get("evil-400") is None and "evil-399" in treed
    assert sorted(treed.keys()) == sorted(attack)
    assert len(list(treed.items())) == 400, "iteration yields every live key exactly once"
    treed[attack[7]] = -7
    assert treed[attack[7]] == -7 and len(treed) == 400, "overwrite inside a bin is not an insert"
    print(f"  {treed!r} overwrite-in-bin ok")

    print("== The bin converts back, and nothing is lost on the way down ==")
    # min_load kept out of the way so the shrink rehash is not what we are observing.
    shrinking: HashMap[str, int] = HashMap(
        capacity=64, strategy=TreeifiedChaining, hash_fn=flood_hash, min_load=0.001
    )
    for i, key in enumerate(attack):
        shrinking[key] = i
    bin_table = shrinking._table
    assert isinstance(bin_table, TreeifiedChaining) and bin_table.treeified_bins == 1
    for key in attack[:396]:
        del shrinking[key]
    assert bin_table is shrinking._table, "no resize happened; this is a pure shape change"
    assert bin_table.untreeify_events == 1, bin_table.untreeify_events
    assert bin_table.treeified_bins == 0, bin_table.treeified_bins
    assert len(shrinking) == 4
    assert sorted(shrinking.keys()) == sorted(attack[396:])
    assert all(shrinking[key] == i for i, key in enumerate(attack) if i >= 396)
    print(f"  400 -> 4 entries: untreeified once, survivors={sorted(shrinking.keys())}")

    print("== A well-behaved workload never pays for any of this ==")
    honest: HashMap[str, int] = HashMap(capacity=8, strategy=TreeifiedChaining)
    for i in range(2000):
        honest[f"user:{i}"] = i
    honest_table = honest._table
    assert isinstance(honest_table, TreeifiedChaining)
    assert honest_table.treeify_events == 0, honest_table.treeify_events
    assert honest_table.longest_bucket() <= 6, honest_table.longest_bucket()
    assert all(honest[f"user:{i}"] == i for i in range(2000))
    print(f"  2000 keys under stable_hash: promotions={honest_table.treeify_events} "
          f"longest_bucket={honest_table.longest_bucket()} — plain lists all the way")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
