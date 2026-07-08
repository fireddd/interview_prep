"""
=============================================================================
Day 77 — Thread-Safe LRU Cache (Concurrent Machine Coding Round)
=============================================================================

Asked (in various forms) at: Uber, Google, Amazon, and HFT firms (Jane Street,
Optiver style rounds).

A 90-minute machine-coding round: build an LRU cache that is correct AND safe
under many threads reading and writing at once. The single-threaded LRU (dict +
recency order) is table stakes; the interview differentiator is how you make it
thread-safe WITHOUT serializing every operation behind one global lock — i.e.
lock STRIPING / SHARDING.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Implement an LRU cache with:
  - get(key)        -> value or a MISS sentinel; a hit also marks the key as
                       most-recently-used (recency update is part of the read).
  - put(key, value) -> insert/update; if over capacity, evict the
                       least-recently-used key.
Both operations are O(1). It must be safe under concurrent get/put from many
threads: no KeyError, no corrupted recency structure, size never exceeds
capacity.

Then discuss and IMPLEMENT a SHARDED cache: N independent LRU shards, each with
its own lock, keys routed by hash. This cuts lock contention ~N-fold because
threads touching different shards never block each other.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. get(key): return value on hit (and promote to most-recently-used), or a MISS
   sentinel on miss. O(1).
2. put(key, value): insert or update; on overflow evict the LRU key. O(1).
3. Fixed capacity set at construction (> 0).
4. len()/__contains__ for observability.
5. Sharded variant with the same interface, capacity split across shards.

-----------------------------------------------------------------------------
CONCURRENCY REQUIREMENTS
-----------------------------------------------------------------------------
- INVARIANT: size <= capacity at every observable moment, per shard AND in
  total. The dict and the recency order never disagree (every key in the map is
  in the order and vice-versa).
- The recency-update inside get() must be ATOMIC with the lookup: reading a key
  and moving it to most-recently-used is one critical section, or two threads
  can interleave and corrupt an OrderedDict mid-move (RuntimeError / lost node).
- SHARED STATE and its guard (single-lock cache):
    * `_data` (OrderedDict of key -> value) is guarded by `_lock`. Every get,
      put, move_to_end, and popitem happens under that one lock.
- SHARDED cache: each shard is an independent single-lock cache with its OWN
  lock. A key maps to exactly one shard via `hash(key) % num_shards`, so a
  given key is always guarded by the same lock; different shards proceed in
  parallel. There is no cross-shard operation, hence no lock ordering / deadlock
  concern.
- No operation may observe or leave a partially-updated structure.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only (`threading`, `collections`).
- No input(); unattended; deterministic final-state assertions only.
- O(1) get/put — use OrderedDict.move_to_end / popitem(last=False).

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Does get() update recency? (Yes — a read is a use; it promotes the key. This
  is exactly why get() needs the write lock, not just a read lock.)
- One global lock or sharded? (Start with one lock for correctness; shard to
  reduce contention. We build both and route keys by hash to shards.)
- Do we need a real reader/writer lock? (No: because get() mutates recency,
  "reads" are writes, so an RW-lock buys little. Sharding is the real win.)
- Is per-shard capacity capacity//shards? (Yes; total capacity is the sum, so
  total size <= capacity holds by construction.)
- Should hashing be stable across runs for strings? (We route on Python's
  hash(); for reproducible shard tests we route on int keys or a fixed hash.)

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Correctness under contention: many threads get/put; size never exceeds
  capacity; no KeyError/RuntimeError; values read back are consistent.
- No data races: dict + order only touched under the (right) lock.
- No deadlock: single lock, or per-shard independent locks with no cross-shard
  hold.
- Class design: single-lock LRU reused as the shard; sharded cache is a thin
  router. SRP + composition.
- Cleanliness: `with lock`, O(1) ops, no dead code.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  LRUCache        — OrderedDict + one Lock. get promotes; put evicts LRU.
  ShardedLRUCache — a list of LRUCache shards; routes key -> shard by hash.
  TTLCache        — live extension: LRUCache subclass adding per-entry TTL.

Synchronization strategy & why:
  Because get() mutates recency (move_to_end), a "read" is really a write, so a
  single mutex per cache is the honest primitive — an RW-lock would still need
  the write side for every get. To scale, we SHARD: partition the keyspace into
  N caches each with its own lock. Two threads on different shards never
  contend; contention drops ~N-fold with no change to per-op correctness, and
  since no operation ever holds two shard locks, deadlock is impossible.

TIME BUDGET (90 min):
  10 read/clarify + design (why get is a write; sharding rationale)
  20 single-lock LRUCache (OrderedDict, promote-on-get, evict-on-overflow)
  15 ShardedLRUCache router + capacity split
  20 main(): concurrent hammer, size<=capacity + consistency asserts
  15 lost-update demo (print, don't assert) + observations
  10 TTL live extension
=============================================================================
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Hashable, List, Optional

# MISS is a unique sentinel so that a stored value of None is distinguishable
# from an absent key. `is MISS` is the miss test.
MISS = object()


# --- Single-lock LRU cache (also serves as one shard) -----------------------

class LRUCache:
    """O(1) LRU cache. One mutex guards the OrderedDict; get() promotes the key
    to most-recently-used inside the same critical section as the lookup."""

    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity

        # _lock guards _data. Every read (including recency promotion), write,
        # and eviction happens under it.
        self._lock = threading.Lock()

        # INVARIANT: len(_data) <= _capacity, and _data's key order is
        # least-recently-used (front) .. most-recently-used (back).
        # Guarded by _lock.
        self._data: "OrderedDict[Hashable, Any]" = OrderedDict()

    def get(self, key: Hashable) -> Any:
        """Return the value or MISS. On a hit, promote the key to MRU — this
        promotion MUST be atomic with the lookup, hence under the lock."""
        with self._lock:
            if key not in self._data:
                return MISS
            self._data.move_to_end(key)   # promote to most-recently-used
            return self._data[key]

    def put(self, key: Hashable, value: Any) -> None:
        """Insert or update; evict the LRU key if over capacity."""
        with self._lock:
            if key in self._data:
                self._data[key] = value
                self._data.move_to_end(key)
                return
            if len(self._data) >= self._capacity:
                # popitem(last=False) removes the front = least-recently-used.
                self._data.popitem(last=False)
            self._data[key] = value       # new key lands at the back (MRU)

    def __contains__(self, key: Hashable) -> bool:
        with self._lock:
            return key in self._data

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    @property
    def capacity(self) -> int:
        return self._capacity


# --- Sharded / striped LRU cache -------------------------------------------

class ShardedLRUCache:
    """Partitions the keyspace across N independent LRUCache shards, each with
    its own lock. A key always maps to the same shard, so per-key correctness is
    preserved; threads on different shards never contend."""

    def __init__(self, capacity: int, num_shards: int = 8):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        if num_shards <= 0:
            raise ValueError("num_shards must be positive")
        self._num_shards = num_shards
        # Split total capacity across shards; ensure every shard holds >= 1 so
        # a small capacity with many shards still works. Total capacity is the
        # SUM of shard capacities, so total size <= capacity by construction.
        base = capacity // num_shards
        remainder = capacity % num_shards
        self._shards: List[LRUCache] = []
        for i in range(num_shards):
            cap_i = base + (1 if i < remainder else 0)
            self._shards.append(LRUCache(max(1, cap_i)))
        # Effective total capacity (>= requested when we bumped tiny shards).
        self._capacity = sum(s.capacity for s in self._shards)

    def _shard_for(self, key: Hashable) -> LRUCache:
        # Same key -> same shard, always guarded by the same lock. No cross-
        # shard operation exists, so no lock-ordering / deadlock concern.
        return self._shards[hash(key) % self._num_shards]

    def get(self, key: Hashable) -> Any:
        return self._shard_for(key).get(key)

    def put(self, key: Hashable, value: Any) -> None:
        self._shard_for(key).put(key, value)

    def __contains__(self, key: Hashable) -> bool:
        return key in self._shard_for(key)

    def __len__(self) -> int:
        return sum(len(s) for s in self._shards)

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def shards(self) -> List[LRUCache]:
        return self._shards


# --- Live extension: per-entry TTL ------------------------------------------

class TTLCache(LRUCache):
    """LRUCache + per-entry TTL. Stores (value, expires_at); expiry is lazy
    (checked on get) against an injectable clock so tests never sleep."""

    def __init__(self, capacity: int, clock=None):
        super().__init__(capacity)
        self._clock = clock or time.monotonic

    def put(self, key: Hashable, value: Any, ttl: Optional[float] = None) -> None:
        expires_at = None if ttl is None else self._clock() + ttl
        # Reuse the parent's locked put; the stored value is the (value, exp)
        # pair, so all the recency/eviction logic is inherited unchanged.
        super().put(key, (value, expires_at))

    def get(self, key: Hashable) -> Any:
        with self._lock:
            if key not in self._data:
                return MISS
            value, expires_at = self._data[key]
            if expires_at is not None and self._clock() >= expires_at:
                del self._data[key]        # lazily evict the expired entry
                return MISS
            self._data.move_to_end(key)
            return value


# --- Demo -------------------------------------------------------------------

def _test_single_lock_semantics() -> None:
    """Single-threaded correctness: promote-on-get + evict-LRU."""
    c = LRUCache(capacity=2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1        # touch a -> b is now LRU
    c.put("c", 3)                 # full -> evict b
    assert c.get("b") is MISS
    assert c.get("a") == 1
    assert c.get("c") == 3
    assert len(c) == 2
    print("[ok] single-lock LRU: promote-on-get + evict-LRU")


def _test_concurrent_single_lock() -> None:
    """Many threads hammer one lock: assert size<=capacity and no corruption."""
    cap = 64
    c = LRUCache(capacity=cap)
    n_threads = 8
    iters = 4000
    errors: List[str] = []

    def worker(tid: int) -> None:
        try:
            for i in range(iters):
                k = (tid * 7 + i) % 128   # keyspace bigger than capacity
                if i % 2 == 0:
                    c.put(k, tid * 1_000_000 + i)
                else:
                    c.get(k)              # promotes; must not KeyError/RuntimeError
        except Exception as exc:  # capture instead of crashing the thread
            errors.append(f"thread {tid}: {exc!r}")

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
    for t in threads:
        t.start()
    try:
        for t in threads:
            t.join()
    finally:
        for t in threads:
            t.join()

    assert not errors, f"corruption under contention: {errors[:3]}"
    assert len(c) <= cap, f"size {len(c)} exceeded capacity {cap}"
    print(f"[ok] single-lock under {n_threads} threads: size {len(c)} <= {cap}, "
          f"no corruption")


def _test_concurrent_sharded() -> None:
    """Sharded cache under contention: total size AND every shard stay within
    their capacities; no corruption; keys read back consistent with last write
    to a monotonically-written keyspace."""
    cap = 128
    shards = 8
    c = ShardedLRUCache(capacity=cap, num_shards=shards)
    n_threads = 8
    iters = 4000
    errors: List[str] = []

    # Each thread owns a disjoint key range and writes value == key, so any
    # successful get(key) that hits MUST return exactly key. That equality is a
    # scheduling-independent consistency invariant.
    keys_per_thread = 40

    def worker(tid: int) -> None:
        try:
            base = tid * keys_per_thread
            for i in range(iters):
                k = base + (i % keys_per_thread)
                if i % 2 == 0:
                    c.put(k, k)           # value == key
                else:
                    v = c.get(k)
                    if v is not MISS:
                        assert v == k, f"read {v} != key {k}"
        except Exception as exc:
            errors.append(f"thread {tid}: {exc!r}")

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
    for t in threads:
        t.start()
    try:
        for t in threads:
            t.join()
    finally:
        for t in threads:
            t.join()

    assert not errors, f"corruption/inconsistency under contention: {errors[:3]}"
    assert len(c) <= c.capacity, f"total size {len(c)} > capacity {c.capacity}"
    for i, shard in enumerate(c.shards):
        assert len(shard) <= shard.capacity, (
            f"shard {i} size {len(shard)} > capacity {shard.capacity}")
    print(f"[ok] sharded ({shards} shards) under {n_threads} threads: "
          f"total {len(c)} <= {c.capacity}, per-shard within cap, consistent")


def _demo_unsynchronized_is_broken() -> None:
    """Illustrate WHY the lock is needed. Two threads increment a shared
    counter WITHOUT synchronization; lost updates make final < expected. We
    PRINT observed vs expected — we do NOT assert the corruption occurred,
    because it is nondeterministic (may or may not race on a given run)."""
    class UnsafeCounter:
        def __init__(self):
            self.value = 0

        def inc(self):
            tmp = self.value      # read-modify-write with no lock: racy
            self.value = tmp + 1

    counter = UnsafeCounter()
    n_threads = 8
    iters = 20000
    expected = n_threads * iters

    def hammer():
        for _ in range(iters):
            counter.inc()

    threads = [threading.Thread(target=hammer) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lost = expected - counter.value
    print(f"[info] unsynchronized counter: expected {expected}, "
          f"got {counter.value} (lost {lost}). "
          f"{'Race observed' if lost else 'No race this run'} — "
          f"this is why shared state needs a lock (not asserted: nondeterministic)")


def _test_ttl_extension() -> None:
    """Live extension: per-entry TTL with an injectable clock (no sleep)."""
    now = [1000.0]
    c = TTLCache(capacity=4, clock=lambda: now[0])
    c.put("k", "v", ttl=5)
    assert c.get("k") == "v"
    now[0] += 4
    assert c.get("k") == "v"     # not yet expired
    now[0] += 1
    assert c.get("k") is MISS    # expired lazily on access
    assert len(c) == 0
    # A key with no TTL never expires.
    c.put("forever", 1)
    now[0] += 10_000
    assert c.get("forever") == 1
    print("[ok] TTL extension: lazy per-entry expiry on injected clock")


def main() -> None:
    _test_single_lock_semantics()
    _test_concurrent_single_lock()
    _test_concurrent_sharded()
    _demo_unsynchronized_is_broken()
    _test_ttl_extension()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - In an LRU cache, get() is a WRITE: it promotes the key to most-recently-
#   used. That promotion must be ATOMIC with the lookup, so a plain mutex (not a
#   read lock) guards every operation. This is the subtle point interviewers
#   probe — "reads mutate recency."
# - move_to_end / popitem(last=False) on OrderedDict give O(1) promote and
#   O(1) LRU eviction; the whole op stays inside one `with self._lock`.
# - SHARDING is the scaling answer and the interview differentiator: partition
#   the keyspace into N independently-locked caches, route by hash(key) % N.
#   A key is always guarded by the same lock (correctness preserved), and
#   threads on different shards never contend (~N-fold less contention). No
#   operation holds two shard locks, so deadlock is impossible.
# - Split total capacity across shards so total size <= capacity by
#   construction; assert BOTH the total and every per-shard size in tests.
# - Prove the need for the lock by demoing an unsynchronized read-modify-write
#   losing updates — but PRINT observed-vs-expected; never assert a race
#   happened, because races are nondeterministic and would make tests flaky.
# - TTL drops in as a subclass storing (value, expires_at) with lazy expiry on
#   an injected clock — reusing the parent's locking and eviction unchanged.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: OrderedDict — O(1) move-to-end recency tracking behind an
#   LRU cache —
#   https://docs.python.org/3/library/collections.html#collections.OrderedDict
# - Python docs: Lock objects — the mutex that keeps get/put and the recency
#   list consistent —
#   https://docs.python.org/3/library/threading.html#lock-objects
# - Python docs: functools.lru_cache — the stdlib LRU decorator — semantics
#   to compare your design against —
#   https://docs.python.org/3/library/functools.html#functools.lru_cache
# =============================================================================
