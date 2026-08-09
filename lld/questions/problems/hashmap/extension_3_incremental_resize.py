"""Extension 3 (Staff) — Incremental resize: paying the rehash in instalments.

"Amortised O(1)" is an average over a workload, and averages are exactly the wrong summary
statistic for a latency budget. `HashMap` today rehashes the entire table inside one
`__setitem__`: at 3000 entries, one unlucky insert copies 1536 of them while every other caller
of that map waits. The amortised bound is honest and the p99.9 is a cliff. Redis, Java's
`ConcurrentHashMap` and every allocator with a compaction phase solve it the same way — keep two
tables and migrate a few slots per operation, so the O(n) work is spread across the O(n)
operations that caused it.

THE TENSION. Making the migration incremental means the map is *in two pieces* for a while, and
that collides with two things the client contract already says.

  1. "Iteration order is unspecified and may change across resizes" — a promise this needs.
     Draining moves entries from the old table to the new one, so a key's position changes while
     the caller is looking at it. The existing wording covers that; a map that had promised
     insertion order could not do incremental resize at all. This is the note that was cheap to
     write and is now load-bearing.
  2. "The caller must not mutate the map during iteration" — a promise this could quietly
     invalidate. The obvious implementation drains on *every* operation, including `get`. Then a
     read is a mutation: a `for k in m: ... m.get(other)` loop moves entries mid-walk, and the
     caller can see a key twice or not at all despite never having written anything. The
     prohibition would still be technically satisfied and yet completely misleading, because the
     caller no longer has any way to obey it.

RESOLUTION, and why. Migration is driven **only by mutating operations** — `__setitem__` and
`__delitem__`. Reads never advance the cursor. The existing sentence therefore keeps meaning what
it said: if you do not mutate, the map does not move under you, and `items()` is safe. The
alternative — draining on reads too — buys a faster finish for a read-heavy map and costs the
only iteration guarantee the contract has. Not a trade worth making for a data structure whose
iteration semantics are its most-quoted line.

What that resolution costs, stated rather than hidden:
  * A map written to and then only read keeps both tables alive indefinitely. Memory sits at
    ~1.5x and every *miss* probes twice. `finish_migration()` is public so a caller who knows a
    write burst has ended can pay the O(n) once, deliberately, off the hot path.
  * Lookups during migration are still O(1), with a constant of two table probes instead of one.
  * Shrink decisions are deferred while a migration is in flight — one migration at a time, or
    the bookkeeping becomes a chain of tables.
  * `len()` is exact (old.size + new.size), because a key lives in exactly one table at a time:
    a write to a key still sitting in the old table deletes it there before inserting here.

NEW GUARANTEE, replacing "amortised O(1) per insert": *worst-case* O(1) per insert, with a
constant proportional to `slots_per_write` times the longest bucket. That is a strictly stronger
statement than the one it replaces, and it is the only reason to do any of this.

Client contract delta: `get`/`pop`/`setdefault`/`items()` semantics unchanged. `len()` still
exact. New: `migrating`, `finish_migration()`. Changed: the amortised bound becomes a worst-case
bound; iteration remains unordered but a mutation now perturbs *more* of it than before.

    python3 problems/hashmap/extension_3_incremental_resize.py
"""
from __future__ import annotations

from typing import Iterator

from solution import (
    CollisionStrategy,
    HashMap,
    K,
    KeyNotFoundError,
    OpenAddressing,
    SeparateChaining,
    V,
    _DELETED,
    _MISSING,
)


class IncrementalHashMap(HashMap[K, V]):
    """A `HashMap` whose resize is drained a few slots at a time instead of all at once.

    Subclasses rather than wraps because the resize *policy* lives in `_rehash`, which is not a
    strategy — it is a private method on the map. That is worth naming: `HashMap` made the
    collision plan and the hash function injectable and left the growth plan hard-coded. Every
    read and write path has to be overridden here purely because they all say `self._table` and
    there are now two of them.
    """

    def __init__(self, *, slots_per_write: int = 2, **map_kwargs: object) -> None:
        if slots_per_write < 1:
            raise ValueError("slots_per_write must be at least 1")
        self._old: CollisionStrategy[K, V] | None = None
        self._cursor = 0
        self._slots_per_write = slots_per_write
        self.entries_moved = 0
        self.max_moved_in_one_op = 0
        self.migrations = 0
        self.synchronous_finishes = 0
        super().__init__(**map_kwargs)  # type: ignore[arg-type]

    # -- migration -----------------------------------------------------------------------
    @property
    def migrating(self) -> bool:
        return self._old is not None

    def _rehash(self, capacity: int) -> None:
        """Start a migration instead of performing one. Nothing is copied here."""
        if self._old is not None:
            # The map grew faster than the drain rate. Fall back to a stop-the-world finish
            # rather than chaining tables: two in flight is a bug, three is a linked list.
            self.finish_migration()
            self.synchronous_finishes += 1
        self._old = self._table
        self._table = self._strategy_cls(max(capacity, self.MIN_CAPACITY))
        self._cursor = 0
        self.resizes += 1
        self.migrations += 1

    def finish_migration(self) -> int:
        """Drain the rest of the old table now. O(remaining); the caller chose to pay it.

        Deliberately not counted in `max_moved_in_one_op`: that metric answers "how much work
        can a write be ambushed by", and this is work the caller asked for by name.
        """
        moved = 0
        while self._old is not None:
            moved += self._drain(self._old.capacity, measure=False)
        return moved

    def _drain(self, slots: int, *, measure: bool = True) -> int:
        if self._old is None:
            return 0
        moved = 0
        for _ in range(slots):
            if self._cursor >= self._old.capacity:
                break
            moved += self._move_slot(self._old, self._cursor)
            self._cursor += 1
        if self._cursor >= self._old.capacity:
            self._old = None
        self.entries_moved += moved
        if measure:
            self.max_moved_in_one_op = max(self.max_moved_in_one_op, moved)
        return moved

    def _move_slot(self, table: CollisionStrategy[K, V], index: int) -> int:
        """Move one slot's worth of entries into the new table. Returns how many.

        `CollisionStrategy` has no slot cursor in its ABC — that is the missing seam, and the
        honest fix is to add `drain_slot(index) -> list[tuple[K, V]]` to the base class so a
        third collision plan gets incremental resize for free. Doing that means editing
        `solution.py`, so this dispatches on the two known implementations instead: precisely
        the isinstance chain the Strategy pattern exists to avoid, kept visible rather than
        hidden so the cost of the missing seam is obvious.
        """
        if isinstance(table, SeparateChaining):
            bucket = table._buckets[index]
            if not bucket:
                return 0
            table._buckets[index] = []
            table.size -= len(bucket)
            for key, value in bucket:
                self._table.put(key, value, self._hash_fn(key))
            return len(bucket)

        assert isinstance(table, OpenAddressing), f"no drain plan for {type(table).__name__}"
        stored = table._keys[index]
        if stored is _MISSING or stored is _DELETED:
            return 0
        value = table._values[index]
        # A tombstone, not an empty slot: keys behind this one in a probe chain must stay
        # reachable in the old table until their own slot is drained. Emptying it here is the
        # exact bug the base class's delete path exists to avoid.
        table._keys[index] = _DELETED
        table._values[index] = _MISSING
        table.size -= 1
        table.tombstones += 1
        self._table.put(stored, value, self._hash_fn(stored))  # type: ignore[arg-type]
        return 1

    # -- reads: never advance the cursor --------------------------------------------------
    def _lookup(self, key: K) -> object:
        digest = self._hash_fn(key)
        value = self._table.get(key, digest)
        if value is _MISSING and self._old is not None:
            return self._old.get(key, digest)
        return value

    def __getitem__(self, key: K) -> V:
        value = self._lookup(key)
        if value is _MISSING:
            raise KeyNotFoundError(repr(key))
        return value  # type: ignore[return-value]

    def get(self, key: K, default: V | None = None) -> V | None:
        value = self._lookup(key)
        return default if value is _MISSING else value  # type: ignore[return-value]

    def __contains__(self, key: object) -> bool:
        return self._lookup(key) is not _MISSING  # type: ignore[arg-type]

    def __len__(self) -> int:
        return self._table.size + (self._old.size if self._old is not None else 0)

    def items(self) -> Iterator[tuple[K, V]]:
        yield from self._table.items()
        if self._old is not None:
            yield from self._old.items()

    def keys(self) -> list[K]:
        return [key for key, _ in self.items()]

    def values(self) -> list[V]:
        return [value for _, value in self.items()]

    def __iter__(self) -> Iterator[K]:
        return (key for key, _ in self.items())

    # -- writes: the only thing that moves entries ----------------------------------------
    def __setitem__(self, key: K, value: V) -> None:
        self._drain(self._slots_per_write)
        digest = self._hash_fn(key)
        if self._old is not None:
            # The key may still be sitting in the old table. Evict it there first, or the two
            # tables disagree and `len` counts it twice.
            self._old.delete(key, digest)
        if self._table.put(key, value, digest):
            if self._table.slot_load > self._max_load:
                self._rehash(self._table.capacity * 2)

    def __delitem__(self, key: K) -> None:
        self._drain(self._slots_per_write)
        if self._old is None:
            super().__delitem__(key)  # base shrink and tombstone-cleanup policy, unchanged
            return
        digest = self._hash_fn(key)
        if not self._table.delete(key, digest) and not self._old.delete(key, digest):
            raise KeyNotFoundError(repr(key))
        # No shrink decision while a migration is in flight: one migration at a time.

    def __repr__(self) -> str:
        state = f" migrating({self._cursor}/{self._old.capacity})" if self._old else ""
        return (
            f"<IncrementalHashMap {self._table.name} size={len(self)} "
            f"cap={self.capacity}{state}>"
        )


class MeasuredHashMap(HashMap[K, V]):
    """Baseline instrumentation: how many entries did the worst single operation copy?"""

    max_moved_in_one_op = 0

    def _rehash(self, capacity: int) -> None:
        self.max_moved_in_one_op = max(self.max_moved_in_one_op, self._table.size)
        super()._rehash(capacity)


def _fill(m: HashMap[str, int], count: int) -> None:
    for i in range(count):
        m[f"key:{i}"] = i


def main() -> None:
    n = 3000

    print("== Baseline: one insert in three thousand copies half the map ==")
    baseline: MeasuredHashMap[str, int] = MeasuredHashMap(capacity=8)
    _fill(baseline, n)
    print(f"  {baseline!r} resizes={baseline.resizes} "
          f"worst single insert copied {baseline.max_moved_in_one_op} entries")
    assert baseline.max_moved_in_one_op >= 1000, baseline.max_moved_in_one_op

    print("== Incremental: the same growth, drained two slots per write ==")
    inc: IncrementalHashMap[str, int] = IncrementalHashMap(capacity=8, slots_per_write=2)
    _fill(inc, n)
    print(f"  {inc!r} resizes={inc.resizes} moved={inc.entries_moved} "
          f"worst single insert copied {inc.max_moved_in_one_op} entries")
    # The hard part: a bounded worst case, and no hidden stop-the-world fallback.
    assert inc.max_moved_in_one_op <= 24, inc.max_moved_in_one_op
    assert inc.synchronous_finishes == 0, inc.synchronous_finishes
    assert baseline.max_moved_in_one_op > 60 * inc.max_moved_in_one_op
    assert inc.resizes == baseline.resizes, (inc.resizes, baseline.resizes)
    print(f"  worst case {baseline.max_moved_in_one_op} -> {inc.max_moved_in_one_op} entries, "
          f"same {inc.resizes} resizes, zero synchronous fallbacks")

    print("== Correctness across the split: len, lookups and iteration ==")
    assert len(inc) == n == len(baseline)
    assert all(inc[f"key:{i}"] == i for i in range(n))
    assert inc.get("key:missing") is None
    assert sorted(inc.keys()) == sorted(baseline.keys())

    print("== Mid-migration: reads do not move anything, and that is the promise ==")
    live: IncrementalHashMap[str, int] = IncrementalHashMap(capacity=8, slots_per_write=1)
    i = 0
    while not live.migrating or live._cursor == 0:
        live[f"key:{i}"] = i
        i += 1
    frozen_cursor, frozen_moved = live._cursor, live.entries_moved
    old_size, new_size = live._old.size, live._table.size  # type: ignore[union-attr]
    assert old_size > 0 and new_size > 0, "the map really is in two pieces right now"
    for j in range(i):
        assert live[f"key:{j}"] == j
    walked = list(live.items())
    assert (live._cursor, live.entries_moved) == (frozen_cursor, frozen_moved), "a read migrated"
    assert live.migrating, "reads must not finish the migration either"
    print(f"  {i} entries split {old_size} old / {new_size} new; "
          f"{i} gets + a full items() walk moved {live.entries_moved - frozen_moved} entries")

    print("== A key lives in exactly one table: no duplicates, no double counting ==")
    keys = [key for key, _ in walked]
    assert len(keys) == len(set(keys)) == len(live) == i, (len(keys), len(set(keys)), len(live))
    live["key:0"] = -1  # key:0 is still in the old table; the write must relocate, not clone
    assert len(live) == i, len(live)
    assert live["key:0"] == -1 and live.keys().count("key:0") == 1
    del live[f"key:{i - 1}"]  # this one is in the new table
    assert len(live) == i - 1 and live.get(f"key:{i - 1}") is None
    assert live.pop("key:1") == 1 and live.pop("key:1", -99) == -99
    assert live.setdefault("key:1", 7) == 7 and live["key:1"] == 7
    print(f"  after an overwrite across tables and two deletes: len={len(live)}, "
          f"still migrating={live.migrating}")

    print("== finish_migration() is the caller's escape hatch, priced honestly ==")
    remaining = len(live)
    moved = live.finish_migration()
    assert not live.migrating and live._old is None
    assert len(live) == remaining
    assert live["key:0"] == -1 and live["key:1"] == 7
    print(f"  drained {moved} entries on demand; one table again, len={len(live)}")

    print("== Open addressing drains through tombstones, not empty slots ==")
    probed: IncrementalHashMap[str, int] = IncrementalHashMap(
        capacity=8, slots_per_write=2, strategy=OpenAddressing
    )
    _fill(probed, 800)
    # One slot holds at most one entry under open addressing, so the bound is exact.
    assert probed.max_moved_in_one_op <= 2, probed.max_moved_in_one_op
    assert probed.synchronous_finishes == 0, probed.synchronous_finishes
    assert len(probed) == 800
    assert all(probed[f"key:{i}"] == i for i in range(800)), "probe chains survived the drain"
    probed.finish_migration()
    assert all(probed[f"key:{i}"] == i for i in range(800)), "and survive the finish"
    for i in range(0, 800, 2):
        del probed[f"key:{i}"]
    assert len(probed) == 400
    assert all(probed[f"key:{i}"] == i for i in range(1, 800, 2))
    assert probed.get("key:0") is None
    print(f"  {probed!r} 400 deletes later, every odd key still reachable")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
