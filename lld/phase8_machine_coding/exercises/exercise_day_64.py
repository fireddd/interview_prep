"""
Machine Coding Exercise — Day 64: In-Memory Key-Value Store / Cache
Time limit: 90 minutes

Asked (in various forms) at: Meesho, Flipkart, Atlassian, Arcesium.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the engine of an in-memory key-value store (a Redis-without-the-network).
String keys map to arbitrary values. Keys can expire on a per-key TTL. When the
store is full, a pluggable policy evicts a victim. Transactions can be opened,
committed, or rolled back, and they NEST.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. get(key) / set(key, value) / delete(key).
2. Per-key TTL via set(key, value, ttl=seconds). Expiry is LAZY (on access) and
   computed against an INJECTED clock — no real sleep.
3. Capacity limit; when full, insert of a NEW key evicts via a Strategy.
   Implement LRU and LFU.
4. begin() / commit() / rollback(), nestable. Uncommitted writes are isolated;
   rollback discards the innermost layer; outer commit lands in the base store.
   Reads see your own uncommitted writes (read-your-writes).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic (inject the clock), no
input(), no wall-clock sleep in tests.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add a FIFO eviction policy WITHOUT changing the store engine — prove the
Strategy seam holds.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP | extensibility & OCP (new policy = zero
engine edits) | correctness & edge cases (TTL, evict-when-full, nested
rollback, delete-missing) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why inject a Clock instead of calling time.time() inside the store?
Q2. Which GoF pattern lets you add FIFO eviction without editing KVStore?
Q3. In a nested transaction, what should commit() of the INNER layer do to the
    inner layer's pending writes?
Q4. Why do we need a tombstone sentinel for deletes inside a transaction rather
    than just popping the key from the overlay?
Q5. Before evicting a live key when full, what cheap reclamation should you try
    first, and why?

--- ANSWERS ---
A1. Determinism/testability: tests advance a FakeClock to trigger expiry
    instantly and reproducibly; the store stays free of wall-clock coupling
    (Dependency Injection).
A2. Strategy — EvictionPolicy is an interface; FIFO is one more subclass
    injected at construction. Open/Closed Principle.
A3. Merge them DOWN into the parent (outer) layer's pending map, not into the
    base store — only the OUTERMOST commit touches the base.
A4. Popping would fall through to a lower layer or the base and reveal the old
    value; a tombstone explicitly records "deleted here" so reads stop and
    return absent, and rollback can restore the prior value by discarding it.
A5. Purge already-expired entries first — they still occupy capacity; removing
    them may free room and avoids evicting a still-valid key needlessly.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Optional


class Clock(ABC):
    @abstractmethod
    def now(self) -> float: ...


class FakeClock(Clock):
    def __init__(self, start: float = 0.0):
        # TODO(you): store the start time
        raise NotImplementedError

    def now(self) -> float:
        # TODO(you): return current fake time
        raise NotImplementedError

    def advance(self, seconds: float) -> None:
        # TODO(you): move fake time forward
        raise NotImplementedError


class EvictionPolicy(ABC):
    @abstractmethod
    def record_access(self, key: str) -> None: ...
    @abstractmethod
    def remove(self, key: str) -> None: ...
    @abstractmethod
    def evict_candidate(self) -> str: ...


class LRUPolicy(EvictionPolicy):
    # TODO(you): track access order, evict least-recently-used
    def record_access(self, key: str) -> None:
        raise NotImplementedError

    def remove(self, key: str) -> None:
        raise NotImplementedError

    def evict_candidate(self) -> str:
        raise NotImplementedError


class LFUPolicy(EvictionPolicy):
    # TODO(you): track access counts, evict least-frequently-used
    def record_access(self, key: str) -> None:
        raise NotImplementedError

    def remove(self, key: str) -> None:
        raise NotImplementedError

    def evict_candidate(self) -> str:
        raise NotImplementedError


class KVStore:
    def __init__(self, capacity: int, policy: EvictionPolicy,
                 clock: Optional[Clock] = None):
        # TODO(you): base map, txn stack, capacity, policy, clock
        raise NotImplementedError

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        raise NotImplementedError

    def get(self, key: str) -> Optional[Any]:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError

    def begin(self) -> None:
        raise NotImplementedError

    def commit(self) -> None:
        raise NotImplementedError

    def rollback(self) -> None:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefFakeClock(Clock):
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass
class _Entry:
    value: Any
    expires_at: Optional[float] = None

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


class _RefLRU(EvictionPolicy):
    def __init__(self):
        self._order: "OrderedDict[str, None]" = OrderedDict()

    def record_access(self, key: str) -> None:
        self._order.pop(key, None)
        self._order[key] = None

    def remove(self, key: str) -> None:
        self._order.pop(key, None)

    def evict_candidate(self) -> str:
        return next(iter(self._order))


class _RefLFU(EvictionPolicy):
    def __init__(self):
        self._counts: dict[str, int] = {}
        self._seq: dict[str, int] = {}
        self._tick = 0

    def record_access(self, key: str) -> None:
        self._counts[key] = self._counts.get(key, 0) + 1
        if key not in self._seq:
            self._tick += 1
            self._seq[key] = self._tick

    def remove(self, key: str) -> None:
        self._counts.pop(key, None)
        self._seq.pop(key, None)

    def evict_candidate(self) -> str:
        return min(self._counts, key=lambda k: (self._counts[k], self._seq[k]))


class _RefFIFO(EvictionPolicy):
    """Extension: FIFO — access does not change eviction order."""

    def __init__(self):
        self._order: "OrderedDict[str, None]" = OrderedDict()

    def record_access(self, key: str) -> None:
        if key not in self._order:
            self._order[key] = None

    def remove(self, key: str) -> None:
        self._order.pop(key, None)

    def evict_candidate(self) -> str:
        return next(iter(self._order))


_TOMB = object()


class _RefLayer:
    def __init__(self):
        self.pending: dict[str, Any] = {}


class _RefKVStore:
    def __init__(self, capacity, policy, clock=None):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._cap = capacity
        self._policy = policy
        self._clock = clock or _RefFakeClock()
        self._base: dict[str, _Entry] = {}
        self._txns: list[_RefLayer] = []

    def _resolve(self, key):
        for layer in reversed(self._txns):
            if key in layer.pending:
                val = layer.pending[key]
                return True, (None if val is _TOMB else val)
        if key in self._base:
            return True, self._base[key]
        return False, None

    def set(self, key, value, ttl=None):
        exp = None if ttl is None else self._clock.now() + ttl
        entry = _Entry(value, exp)
        if self._txns:
            self._txns[-1].pending[key] = entry
        else:
            self._commit_entry(key, entry)

    def get(self, key):
        found, entry = self._resolve(key)
        if not found or entry is None:
            return None
        if entry.is_expired(self._clock.now()):
            self._lazy_delete(key)
            return None
        if not self._txns and key in self._base:
            self._policy.record_access(key)
        return entry.value

    def delete(self, key):
        found, entry = self._resolve(key)
        existed = found and entry is not None and not entry.is_expired(self._clock.now())
        if self._txns:
            self._txns[-1].pending[key] = _TOMB
        elif key in self._base:
            del self._base[key]
            self._policy.remove(key)
        return existed

    def begin(self):
        self._txns.append(_RefLayer())

    def rollback(self):
        if not self._txns:
            raise RuntimeError("no active transaction")
        self._txns.pop()

    def commit(self):
        if not self._txns:
            raise RuntimeError("no active transaction")
        layer = self._txns.pop()
        target = self._txns[-1].pending if self._txns else None
        for key, val in layer.pending.items():
            if target is not None:
                target[key] = val
            elif val is _TOMB:
                if key in self._base:
                    del self._base[key]
                    self._policy.remove(key)
            else:
                self._commit_entry(key, val)

    def _commit_entry(self, key, entry):
        if key not in self._base:
            self._make_room()
        self._base[key] = entry
        self._policy.record_access(key)

    def _make_room(self):
        if len(self._base) < self._cap:
            return
        self._purge_expired()
        if len(self._base) < self._cap:
            return
        victim = self._policy.evict_candidate()
        del self._base[victim]
        self._policy.remove(victim)

    def _purge_expired(self):
        now = self._clock.now()
        for k in [k for k, e in self._base.items() if e.is_expired(now)]:
            del self._base[k]
            self._policy.remove(k)

    def _lazy_delete(self, key):
        if self._txns:
            self._txns[-1].pending[key] = _TOMB
        elif key in self._base:
            del self._base[key]
            self._policy.remove(key)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = _RefFakeClock(1000.0)

    s = _RefKVStore(3, _RefLRU(), clock)
    s.set("a", 1)
    s.set("b", 2)
    assert s.get("a") == 1
    assert s.get("missing") is None
    assert s.delete("a") is True
    assert s.delete("a") is False

    # TTL against injected clock, no sleep
    s.set("t", "x", ttl=5)
    clock.advance(4)
    assert s.get("t") == "x"
    clock.advance(1)
    assert s.get("t") is None

    # LRU eviction
    lru = _RefKVStore(2, _RefLRU(), clock)
    lru.set("x", 1); lru.set("y", 2)
    lru.get("x")
    lru.set("z", 3)
    assert lru.get("y") is None and lru.get("x") == 1 and lru.get("z") == 3

    # LFU eviction
    lfu = _RefKVStore(2, _RefLFU(), clock)
    lfu.set("p", 1); lfu.set("q", 2)
    lfu.get("p"); lfu.get("p"); lfu.get("q")
    lfu.set("r", 3)
    assert lfu.get("q") is None and lfu.get("p") == 1

    # rollback
    tx = _RefKVStore(5, _RefLRU(), clock)
    tx.set("k", "base")
    tx.begin(); tx.set("k", "dirty")
    assert tx.get("k") == "dirty"
    tx.rollback()
    assert tx.get("k") == "base"

    # commit
    tx.begin(); tx.set("k", "committed"); tx.set("new", 42); tx.commit()
    assert tx.get("k") == "committed" and tx.get("new") == 42

    # nested
    n = _RefKVStore(5, _RefLRU(), clock)
    n.set("v", 0)
    n.begin(); n.set("v", 1)
    n.begin(); n.set("v", 2)
    assert n.get("v") == 2
    n.rollback()
    assert n.get("v") == 1
    n.commit()
    assert n.get("v") == 1

    # transactional delete undo/persist
    d = _RefKVStore(5, _RefLRU(), clock)
    d.set("g", 1)
    d.begin(); d.delete("g")
    assert d.get("g") is None
    d.rollback()
    assert d.get("g") == 1
    d.begin(); d.delete("g"); d.commit()
    assert d.get("g") is None

    # EXTENSION: FIFO, zero engine change
    fifo = _RefKVStore(2, _RefFIFO(), clock)
    fifo.set("1", 1); fifo.set("2", 2)
    fifo.get("1")
    fifo.set("3", 3)
    assert fifo.get("1") is None and fifo.get("2") == 2 and fifo.get("3") == 3


if __name__ == "__main__":
    tests()
    print("All tests passed.")
