"""Extension 3 (Staff) — Make the hierarchy exclusive: a promotion becomes a move.

The shipped hierarchy is *inclusive*: a key may sit in L1 and L2 and L3 at once, promotion is a
copy, and a cold fill writes the value into all three tiers. With 2/4/8 slots that means the
whole hierarchy holds at most 8 distinct keys — L1 and L2 are entirely redundant copies of part
of L3. The README says exactly when to stop paying for that: "I would flip to exclusive if L1
and L2 were within a factor of two of each other." 2 and 4 *are* within a factor of two. This
extension takes the design at its word.

THE TENSION. Inclusion is not a storage decision, it is what makes three of the contract's
promises cheap:

  * "A hit in any tier is promoted upward" is a *copy*. Copies are idempotent, they cannot
    fail halfway, and a reader that arrives mid-promotion sees the key in the old tier.
  * "`delete` guarantees the key is gone from every tier" needs a loop over tiers, but nothing
    subtler — there is no question of *which* copy was authoritative.
  * `Record` is shared by reference across tiers, so clearing the dirty bit after a flush is
    visible everywhere the record lives. Write-back's bookkeeping is correct by aliasing.

Exclusivity breaks the first one and quietly changes the third. A promotion now *deletes* from
the lower tier and inserts into the upper one, and in between, that record — possibly the only
copy of an acknowledged write-back write — exists in a local variable and nowhere else. A `get`
stops being a read: it mutates two tiers, and on a full cache it mutates all three, because
L1's displaced key swaps down into the slot the promoted key just vacated.

THE RESOLUTION, and why it is defensible:

  1. **Take the capacity.** The demo measures it rather than asserting it in prose: the same 14
     cold reads leave 8 distinct keys resident under inclusion and 14 under exclusion, and the
     re-read of an early key costs an extra origin load under inclusion and none under
     exclusion. That is a 75% larger cache for free, at these tier sizes.
  2. **Keep the coarse lock, and this is now the load-bearing reason for it.** Under inclusion
     the single hierarchy lock was a convenience. Under exclusion it is the only thing standing
     between a concurrent reader and a key that exists in no tier. The `_promote` override does
     delete-then-insert inside the lock the base class already holds for the whole `get`. The
     demo runs six threads over a fully resident key set and asserts the origin is never
     touched again — a single lost key would show up immediately as an origin load.
  3. **Restate the contract rather than pretend nothing changed** (see below).

What we give up and accept: per-tier hit rates stop composing. Under inclusion, L2's hit rate
answers "of the reads L1 missed, how many did L2 have" over a fairly stable population. Under
exclusion a key changes tier on every read, so L2's hit rate now mostly measures how recently
L1 evicted things. Tier-level metrics become a diagnostic for churn, not for sizing; the
hierarchy-level `store_loads` is the number that still means what it meant.

What we get for free: the bug this whole problem is built on — "invalidate clears L1 but leaves
stale data in L2, and the next read repopulates L1 with the stale value" — becomes structurally
impossible. There is only ever one copy to be stale.

Client contract delta:
  * `get` may **move** a key between tiers. The hierarchy guarantees the key is resident in
    exactly one tier at every point a caller could observe it; it does not guarantee which.
  * A cold fill populates **L1 only**, and displaced keys cascade down. `fill_all` therefore no
    longer means "all"; it means "insert once, uniquely", and it purges lower copies first so a
    write can never leave an older duplicate behind it.
  * Effective capacity is the **sum** of the tier capacities, not the largest one.
  * `flush()` sees each dirty record exactly once instead of up to T times. Same result, and
    now it is a consequence of the structure rather than of the dirty bit being cleared early.

    python3 problems/multi-level-cache/extension_3_exclusive_tiers.py
"""
from __future__ import annotations

import threading
from typing import Hashable, TypeVar

from solution import (
    FIFOTier,
    InMemoryStore,
    LRUTier,
    MultiLevelCache,
    Record,
    WriteBack,
    WritePolicy,
    WriteThrough,
)

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class ExclusiveCache(MultiLevelCache[K, V]):
    """Every key lives in exactly one tier. Three overrides, no new storage.

    Subclassed rather than composed because the inclusion policy is expressed entirely in two
    private hooks (`_promote`, `fill_all`) that the public API funnels through; there is no way
    to change the policy from outside without reimplementing `get`. Worth noticing: the tiers,
    the demotion cascade, the write policies and the lock are all reused verbatim. Inclusion
    turned out to be a five-line decision, which is a good sign it was factored correctly.
    """

    def _promote(self, key: K, record: Record[V], level: int) -> None:
        """A hit below L1 *moves* up. The freed slot is what the L1 victim swaps into.

        Order matters and is not arbitrary: delete first, then insert. Insert-then-delete would
        transiently duplicate the key, and the demotion cascade could then write the stale copy
        back over the fresh one. Delete-then-insert transiently *loses* it, which is only safe
        because the caller holds the hierarchy lock for the whole of `get`.
        """
        self.tiers[level].delete(key)
        self._admit(self.tiers[0], key, record)
        self.stats.promotions += 1

    def fill_all(self, key: K, record: Record[V]) -> None:
        """Insert once, at the top, after proving no lower copy survives.

        The purge is not optional. Writing a key that already sits in L3 without it would
        leave two records for one key — and since the L3 copy is older, a later promotion of
        it would resurrect a value the caller overwrote.
        """
        self.invalidate(key)
        self._admit(self.tiers[0], key, record)

    def fill_top(self, key: K, record: Record[V]) -> None:
        # Under exclusion "top only" and "everywhere" are the same instruction.
        self.fill_all(key, record)

    # -- diagnostics ------------------------------------------------------------------
    def resident_keys(self) -> list[K]:
        with self._lock:
            return [k for tier in self.tiers for k, _ in tier.items()]

    def duplicates(self) -> list[K]:
        keys = self.resident_keys()
        return sorted({k for k in keys if keys.count(k) > 1})


def tiers() -> list[LRUTier[str, str] | FIFOTier[str, str]]:
    return [
        LRUTier[str, str]("L1", capacity=2, latency=0.001),
        LRUTier[str, str]("L2", capacity=4, latency=0.010),
        FIFOTier[str, str]("L3", capacity=8, latency=0.050),
    ]


def build(exclusive: bool, policy: WritePolicy[str, str]) -> tuple[MultiLevelCache[str, str], InMemoryStore[str, str]]:
    store: InMemoryStore[str, str] = InMemoryStore({f"k{i}": f"v{i}" for i in range(30)})
    cls = ExclusiveCache if exclusive else MultiLevelCache
    return cls(tiers(), store, write_policy=policy), store


def main() -> None:
    print("== Same 14 cold reads, two hierarchies ==")
    incl, incl_store = build(False, WriteThrough())
    excl, excl_store = build(True, WriteThrough())
    for i in range(14):
        assert incl.get(f"k{i}") == f"v{i}"
        assert excl.get(f"k{i}") == f"v{i}"

    incl_keys = [k for t in incl.tiers for k, _ in t.items()]
    excl_keys = excl.resident_keys()
    print(f"  inclusive: {sum(len(t) for t in incl.tiers)} slots used, "
          f"{len(set(incl_keys))} distinct keys")
    print(f"  exclusive: {sum(len(t) for t in excl.tiers)} slots used, "
          f"{len(set(excl_keys))} distinct keys")
    assert sum(len(t) for t in incl.tiers) == 14 and len(set(incl_keys)) == 8
    assert sum(len(t) for t in excl.tiers) == 14 and len(set(excl_keys)) == 14
    assert excl.duplicates() == [], excl.duplicates()

    print("== Which is a real hit-rate difference, not an accounting one ==")
    incl_loads, excl_loads = incl_store.loads, excl_store.loads
    assert incl.get("k2") == "v2" and excl.get("k2") == "v2"
    print(f"  re-reading k2: inclusive origin loads +{incl_store.loads - incl_loads}, "
          f"exclusive +{excl_store.loads - excl_loads}")
    assert incl_store.loads == incl_loads + 1, "k2 fell out of the inclusive hierarchy entirely"
    assert excl_store.loads == excl_loads, "the exclusive hierarchy still had it, in L3"

    print("== A promotion is a swap: nothing is created, nothing is lost ==")
    before = sorted(excl.resident_keys())
    excl.get("k1")  # sits low; promoting it must displace L1's victim downward into its slot
    after = sorted(excl.resident_keys())
    print(f"  L1/L2/L3 after promoting k1: {excl.describe()}")
    assert before == after, f"the resident set must be identical\n{before}\n{after}"
    assert "k1" in excl.tier_named("L1"), "the hit was promoted"
    assert excl.duplicates() == [], excl.duplicates()

    print("== Invalidation cannot leave a stale lower copy — there is no lower copy ==")
    excl.put("k1", "rewritten")
    assert excl.get("k1") == "rewritten"
    assert sum(1 for t in excl.tiers if "k1" in t) == 1, "exactly one copy, always"
    excl.delete("k1")
    assert all("k1" not in t for t in excl.tiers) and excl_store.peek("k1") is None
    assert excl.get("k1") is None, "and no tier can resurrect it"
    print("  put -> single copy, delete -> gone everywhere, read -> None")

    print("== Write-back: the single copy is moved, so nothing may be dropped ==")
    wb, wb_store = build(True, WriteBack())
    acknowledged = {}
    for i in range(20):
        key, value = f"k{i}", f"dirty-{i}"
        wb.put(key, value)
        acknowledged[key] = value
        if i % 3 == 0:
            wb.get(f"k{max(0, i - 5)}")  # promotions interleaved with the churn
    resident = wb.resident_keys()
    print(f"  resident={len(resident)} distinct={len(set(resident))} "
          f"auto_flushes={wb.stats.write_back_flushes}")
    assert len(resident) == len(set(resident)) == 14, resident
    flushed = wb.flush()
    print(f"  flush() wrote {flushed} dirty records")
    for key, value in acknowledged.items():
        assert wb_store.peek(key) == value, (
            f"lost an acknowledged write: {key} is {wb_store.peek(key)!r}, expected {value!r}"
        )
    assert flushed == 14, flushed  # each dirty record seen once, not once per tier
    print(f"  all {len(acknowledged)} acknowledged writes reached the origin")

    print("== Concurrency: 6 threads over a fully resident set, origin never touched ==")
    conc, conc_store = build(True, WriteThrough())
    for i in range(14):
        conc.get(f"k{i}")
    cold_loads = conc_store.loads
    assert cold_loads == 14, cold_loads
    errors: list[BaseException] = []

    def hammer(worker: int) -> None:
        try:
            for i in range(300):
                key = f"k{(worker * 5 + i) % 14}"
                assert conc.get(key) == f"v{key[1:]}", key
        except BaseException as exc:  # pragma: no cover - surfaced by the assert
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(w,)) for w in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"workers raised: {errors}"
    # Every one of those 1800 reads was a promotion, i.e. a delete followed by an insert. A
    # single key dropped in the gap would have become an origin load. There were none.
    assert conc_store.loads == cold_loads, (
        f"a key was lost mid-swap: {conc_store.loads - cold_loads} extra origin loads"
    )
    assert conc.duplicates() == [], conc.duplicates()
    assert len(set(conc.resident_keys())) == 14, sorted(conc.resident_keys())
    for tier in conc.tiers:
        assert len(tier) <= tier.capacity, f"{tier.name} exceeded capacity"
    print(f"  origin_loads still {conc_store.loads}, promotions={conc.stats.promotions}, "
          f"duplicates={conc.duplicates()}")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
