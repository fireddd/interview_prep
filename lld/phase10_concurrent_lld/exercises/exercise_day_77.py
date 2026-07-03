"""
Machine Coding Exercise — Day 77: Thread-Safe LRU Cache (single-lock + sharded)
Time limit: 90 minutes

Asked (in various forms) at: Uber, Google, Amazon, and HFT firms
(Jane Street / Optiver style rounds).

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build an O(1) LRU cache that is safe under many threads:
  - get(key)      -> value or MISS; a HIT also promotes the key to
                     most-recently-used (recency update is part of the read).
  - put(key, val) -> insert/update; evict the least-recently-used key on
                     overflow.
Then build a SHARDED version: N independent LRU shards each with its own lock,
keys routed by hash — the interview differentiator for reducing lock
contention.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. get promotes on hit; put evicts LRU on overflow; both O(1)
   (OrderedDict.move_to_end / popitem(last=False)).
2. capacity fixed at construction (> 0); len()/__contains__.
3. ShardedLRUCache: same interface, capacity split across shards, key ->
   hash(key) % num_shards.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- INVARIANT size <= capacity at all times, per shard AND total; dict and
  recency order never disagree.
- The recency promotion in get() is ATOMIC with the lookup (same critical
  section) — else concurrent gets corrupt the OrderedDict mid-move.
- Single-lock cache: one mutex guards the OrderedDict. Sharded cache: each
  shard has its OWN lock; a key is always guarded by the same lock; no cross-
  shard operation, so no deadlock.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add per-entry TTL: put(key, val, ttl=seconds); expiry is LAZY on get() against
an INJECTED clock (no sleep). Reuse the parent's locking/eviction.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Correctness under contention (size<=cap, no KeyError/RuntimeError, consistent
reads) | no data races (lock discipline) | no deadlock (per-shard independent
locks) | class design (single-lock LRU reused as the shard) | cleanliness.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does get() need a WRITE lock, not merely a read lock?
Q2. Why must the recency promotion be in the SAME critical section as the
    lookup?
Q3. How does SHARDING reduce contention, and why doesn't it break per-key
    correctness?
Q4. Why is a sharded cache free of deadlock even with one lock per shard?
Q5. How do you guarantee total size <= capacity across all shards?

--- ANSWERS ---
A1. Because a get() MUTATES state: it moves the key to most-recently-used. A
    read lock would allow concurrent gets, but they would all be writing to the
    recency order simultaneously and corrupt it. "Reads are writes" here.
A2. If lookup and move_to_end are separate critical sections, another thread
    can evict or re-order the key in between, so you promote a stale/removed
    node — a RuntimeError or a lost/duplicated entry. One lock span makes
    test-and-promote atomic.
A3. It partitions the keyspace into N caches, each with its own lock. Threads
    touching different shards never wait on each other, cutting contention
    ~N-fold. A given key always hashes to the same shard, so it is always
    guarded by the same lock — per-key ordering/atomicity is preserved.
A4. Deadlock needs a thread to hold one lock while waiting for another. No
    operation ever touches two shards, so no thread ever holds two shard locks;
    the hold-and-wait precondition can't occur.
A5. Give each shard capacity = capacity/num_shards (distributing the remainder)
    so the shard capacities SUM to the total. Since each shard enforces its own
    bound, the total is bounded by construction.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Hashable, List, Optional

MISS = object()


class LRUCache:
    def __init__(self, capacity: int):
        # TODO(you): validate capacity; create one Lock and an OrderedDict.
        raise NotImplementedError

    def get(self, key: Hashable) -> Any:
        # TODO(you): under the lock, return MISS on absent; else promote
        # (move_to_end) and return the value.
        raise NotImplementedError

    def put(self, key: Hashable, value: Any) -> None:
        # TODO(you): under the lock, update+promote if present; else evict LRU
        # (popitem(last=False)) when full, then insert at the back.
        raise NotImplementedError

    def __len__(self) -> int:
        raise NotImplementedError


class ShardedLRUCache:
    def __init__(self, capacity: int, num_shards: int = 8):
        # TODO(you): build num_shards LRUCache shards splitting capacity;
        # remember num_shards.
        raise NotImplementedError

    def get(self, key: Hashable) -> Any:
        # TODO(you): route to hash(key) % num_shards and delegate.
        raise NotImplementedError

    def put(self, key: Hashable, value: Any) -> None:
        raise NotImplementedError

    def __len__(self) -> int:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefLRU:
    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._lock = threading.Lock()                 # guards _data
        self._data: "OrderedDict[Hashable, Any]" = OrderedDict()

    @property
    def capacity(self) -> int:
        return self._capacity

    def get(self, key: Hashable) -> Any:
        with self._lock:
            if key not in self._data:
                return MISS
            self._data.move_to_end(key)               # promote to MRU
            return self._data[key]

    def put(self, key: Hashable, value: Any) -> None:
        with self._lock:
            if key in self._data:
                self._data[key] = value
                self._data.move_to_end(key)
                return
            if len(self._data) >= self._capacity:
                self._data.popitem(last=False)        # evict LRU (front)
            self._data[key] = value

    def __contains__(self, key: Hashable) -> bool:
        with self._lock:
            return key in self._data

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class _RefSharded:
    def __init__(self, capacity: int, num_shards: int = 8):
        self._n = num_shards
        base, rem = divmod(capacity, num_shards)
        self._shards: List[_RefLRU] = [
            _RefLRU(max(1, base + (1 if i < rem else 0))) for i in range(num_shards)
        ]
        self._capacity = sum(s.capacity for s in self._shards)

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def shards(self) -> List[_RefLRU]:
        return self._shards

    def _shard(self, key: Hashable) -> _RefLRU:
        return self._shards[hash(key) % self._n]

    def get(self, key: Hashable) -> Any:
        return self._shard(key).get(key)

    def put(self, key: Hashable, value: Any) -> None:
        self._shard(key).put(key, value)

    def __len__(self) -> int:
        return sum(len(s) for s in self._shards)


class _RefTTL(_RefLRU):
    """Extension: per-entry TTL, lazy expiry on an injected clock."""

    def __init__(self, capacity: int, clock=None):
        super().__init__(capacity)
        self._clock = clock or time.monotonic

    def put(self, key: Hashable, value: Any, ttl: Optional[float] = None) -> None:
        exp = None if ttl is None else self._clock() + ttl
        super().put(key, (value, exp))

    def get(self, key: Hashable) -> Any:
        with self._lock:
            if key not in self._data:
                return MISS
            value, exp = self._data[key]
            if exp is not None and self._clock() >= exp:
                del self._data[key]
                return MISS
            self._data.move_to_end(key)
            return value


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # ---- single-threaded semantics ----------------------------------------
    c = _RefLRU(2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1        # promote a -> b is LRU
    c.put("c", 3)                 # evict b
    assert c.get("b") is MISS
    assert c.get("a") == 1 and c.get("c") == 3
    assert len(c) == 2

    # ---- concurrent single-lock: size<=cap, no corruption -----------------
    cap = 64
    sc = _RefLRU(cap)
    errors: List[str] = []

    def worker_single(tid: int) -> None:
        try:
            for i in range(4000):
                k = (tid * 7 + i) % 128
                if i % 2 == 0:
                    sc.put(k, tid * 1_000_000 + i)
                else:
                    sc.get(k)
        except Exception as exc:
            errors.append(repr(exc))

    ts = [threading.Thread(target=worker_single, args=(t,)) for t in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors, errors[:3]
    assert len(sc) <= cap

    # ---- concurrent sharded: total + per-shard within cap, consistent -----
    shc = _RefSharded(128, num_shards=8)
    errs2: List[str] = []
    kpt = 40

    def worker_sharded(tid: int) -> None:
        try:
            base = tid * kpt
            for i in range(4000):
                k = base + (i % kpt)
                if i % 2 == 0:
                    shc.put(k, k)              # value == key
                else:
                    v = shc.get(k)
                    if v is not MISS:
                        assert v == k
        except Exception as exc:
            errs2.append(repr(exc))

    ts2 = [threading.Thread(target=worker_sharded, args=(t,)) for t in range(8)]
    for t in ts2:
        t.start()
    for t in ts2:
        t.join()
    assert not errs2, errs2[:3]
    assert len(shc) <= shc.capacity
    for shard in shc.shards:
        assert len(shard) <= shard.capacity

    # ---- TTL extension: lazy expiry on injected clock ---------------------
    now = [1000.0]
    tc = _RefTTL(4, clock=lambda: now[0])
    tc.put("k", "v", ttl=5)
    assert tc.get("k") == "v"
    now[0] += 5
    assert tc.get("k") is MISS
    tc.put("forever", 1)
    now[0] += 9999
    assert tc.get("forever") == 1


if __name__ == "__main__":
    tests()
    print("All tests passed.")
