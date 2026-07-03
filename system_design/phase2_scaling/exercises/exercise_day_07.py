"""
Exercise — Day 7: Caching & the Thundering Herd

Asked (in various forms) at: Meta, Amazon, Uber, Stripe, Airbnb.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a cache-aside cache over a backing store whose loads you COUNT, then kill
a cache stampede. When one hot key expires and N requests miss at once, naive
cache-aside does N loads; single-flight coalescing must collapse that to ONE.

-----------------------------------------------------------------------------
TASK
-----------------------------------------------------------------------------
1. Cache(db, clock): get(key, ttl) is cache-aside (hit -> value; miss -> load
   db, populate with expiry, return). Honor TTL against the injected clock.
2. get_coalesced(key, n, ttl): model N simultaneous missers — only the first
   loads the db; the other N-1 read the freshly-populated entry.
3. Track db.loads so tests can prove the stampede collapsed to one load.

-----------------------------------------------------------------------------
EXTENSION
-----------------------------------------------------------------------------
Add stale-while-revalidate: on an expired entry, return the STALE value
immediately and trigger exactly one refresh (model the refresh inline). No
request blocks on a cold miss after the first populate.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What exactly is a cache stampede (thundering herd), and when does it fire?
Q2. Name three mitigations for a stampede.
Q3. Cache-aside vs write-through: which guarantees a read right after a write
    sees the new value, and why?
Q4. Why jitter TTLs across keys?
Q5. Why is write-back (write-behind) fast but dangerous?

--- ANSWERS ---
A1. A single hot key expires and many concurrent requests all miss and stampede
    to the database to recompute the SAME value at once — a self-inflicted load
    spike that can topple the DB. It fires the instant a popular key goes cold.
A2. (1) Single-flight / request coalescing (one recompute, others wait/share).
    (2) Early or probabilistic recompute (refresh just before expiry).
    (3) Stale-while-revalidate (serve stale, refresh in background). Also:
    jitter TTLs so keys don't expire in lockstep.
A3. Write-through: it updates the cache synchronously with the DB, so the next
    read hits a fresh cache entry. Cache-aside typically invalidates on write,
    so the next read reloads from the DB (still correct, just a reload).
A4. If many keys share the same TTL and were populated together, they expire in
    the same instant and stampede together. Jitter spreads expiries out.
A5. Writes return after hitting only the cache and are flushed to the DB later,
    so they're fast — but a crash before the flush loses the not-yet-persisted
    writes. Only safe where loss is tolerable or the write log is durable.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from typing import Any, Optional


class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class CountingDB:
    def __init__(self, data: dict[str, Any]):
        self._data = dict(data)
        self.loads = 0

    def load(self, key: str) -> Any:
        self.loads += 1
        return self._data.get(key)


class Cache:
    def __init__(self, db: CountingDB, clock: FakeClock):
        # TODO(you): store db, clock, and {key: (value, expires_at)}
        raise NotImplementedError

    def get(self, key: str, ttl: Optional[float] = None) -> Any:
        # TODO(you): cache-aside with TTL against the injected clock
        raise NotImplementedError

    def get_coalesced(self, key: str, n: int, ttl: Optional[float] = None) -> Any:
        # TODO(you): only the first of n missers loads; rest read the populate
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefCache:
    def __init__(self, db: CountingDB, clock: FakeClock):
        self._db = db
        self._clock = clock
        self._store: dict[str, tuple[Any, Optional[float]]] = {}

    def _live(self, key: str):
        if key not in self._store:
            return None
        value, exp = self._store[key]
        if exp is not None and self._clock.now() >= exp:
            del self._store[key]
            return None
        return value

    def _put(self, key: str, value: Any, ttl: Optional[float]) -> None:
        exp = None if ttl is None else self._clock.now() + ttl
        self._store[key] = (value, exp)

    def get(self, key: str, ttl: Optional[float] = None) -> Any:
        v = self._live(key)
        if v is not None or key in self._store:
            return v
        v = self._db.load(key)
        self._put(key, v, ttl)
        return v

    def get_coalesced(self, key: str, n: int, ttl: Optional[float] = None) -> Any:
        v = self._live(key)
        if v is not None or key in self._store:
            return v
        # leader loads once; followers see the populated entry (no db calls)
        v = self._db.load(key)
        self._put(key, v, ttl)
        return v


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # cache-aside + TTL: 3 reads = 1 load; after TTL, one reload.
    clock = FakeClock(1000.0)
    db = CountingDB({"u1": "alice"})
    cache = _RefCache(db, clock)
    assert cache.get("u1", ttl=10) == "alice"
    assert cache.get("u1", ttl=10) == "alice"
    assert cache.get("u1", ttl=10) == "alice"
    assert db.loads == 1
    clock.advance(11)
    assert cache.get("u1", ttl=10) == "alice"
    assert db.loads == 2

    # STAMPEDE: 500 naive concurrent misses => 500 loads.
    db2 = CountingDB({"hot": "x"})
    cache2 = _RefCache(db2, FakeClock())
    for _ in range(500):
        cache2._store.pop("hot", None)   # simulate independent concurrent misses
        cache2.get("hot", ttl=30)
    assert db2.loads == 500

    # FIX: single-flight coalescing => exactly 1 load for 500 missers.
    db3 = CountingDB({"hot": "x"})
    cache3 = _RefCache(db3, FakeClock())
    val = cache3.get_coalesced("hot", n=500, ttl=30)
    assert val == "x"
    assert db3.loads == 1

    # A missing key caches the negative (None) without reloading.
    db4 = CountingDB({})
    cache4 = _RefCache(db4, FakeClock())
    assert cache4.get("nope", ttl=5) is None
    assert cache4.get("nope", ttl=5) is None
    assert db4.loads == 1                # negative cached


if __name__ == "__main__":
    tests()
    print("All tests passed.")
