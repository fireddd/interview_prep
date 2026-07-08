"""
=============================================================================
Day 7 — Caching (and the Thundering Herd)
=============================================================================

Probed at: Meta, Amazon, Uber, Stripe, Airbnb, Databricks.

A cache is a fast, small store of a possibly-STALE COPY in front of a slow,
authoritative source. It trades consistency for latency and load relief. The
interview probes: which READ/WRITE PATTERN you use, how you EVICT, how you
handle TTL — and, the money question, how you survive a CACHE STAMPEDE
(thundering herd) when a hot key expires and every request falls through to
the database at once.

We build a runnable in-process cache with an injectable clock and a backing
"database" whose calls we COUNT. Because we count DB hits, the stampede — and
each fix's effect — shows up directly in the numbers. No Redis; the caching
BEHAVIOR is real, the "network" is simulated.

-----------------------------------------------------------------------------
READ/WRITE PATTERNS
-----------------------------------------------------------------------------
- CACHE-ASIDE (lazy loading): app checks cache; on MISS it reads the DB and
  populates the cache. Writes go to the DB and invalidate/replace the cache
  entry. Most common. Cache only holds what's actually requested.
- READ-THROUGH: the cache library itself loads from the DB on a miss (app only
  talks to the cache). Same effect as cache-aside, encapsulated.
- WRITE-THROUGH: writes go to the cache AND the DB synchronously. Cache is
  always fresh; writes are slower. Good for read-after-write correctness.
- WRITE-BACK (write-behind): writes go to the cache and are flushed to the DB
  asynchronously/batched. Fast writes, higher throughput — but a crash before
  flush LOSES data. Use only where some loss is tolerable or the log is durable.

-----------------------------------------------------------------------------
EVICTION & TTL
-----------------------------------------------------------------------------
- The cache is bounded; when full it EVICTS. LRU (least-recently-used) evicts
  the coldest-by-recency entry — great for temporal locality. LFU (least-
  frequently-used) evicts the least-popular — better when a stable hot set
  should survive a burst of one-off scans.
- TTL (time-to-live): entries expire after a duration so stale data self-heals
  even without an explicit invalidation. TTL is the safety net; explicit
  invalidation on write is the precision tool. Both together in practice.

-----------------------------------------------------------------------------
THE THUNDERING HERD / CACHE STAMPEDE (the headline gotcha)
-----------------------------------------------------------------------------
A single very hot key expires. In the same instant, thousands of concurrent
requests MISS, and ALL of them stampede to the database to recompute the same
value — a self-inflicted DDoS that can topple the DB right when traffic is
highest. Mitigations:
  1. PER-KEY LOCK / request COALESCING: only the FIRST miss recomputes; the
     others wait for it and share the result. (a.k.a. "single-flight".)
  2. EARLY / PROBABILISTIC RECOMPUTE: refresh a hot key slightly BEFORE it
     expires (one request volunteers) so it never actually goes cold.
  3. STALE-WHILE-REVALIDATE: serve the stale value while one background
     refresh runs — no request ever blocks on the DB.
  4. JITTER TTLs so many keys don't expire at the exact same second.

-----------------------------------------------------------------------------
CDN (edge caching)
-----------------------------------------------------------------------------
A CDN is a geographically distributed cache of static (and cacheable dynamic)
content at the edge, close to users. It cuts latency (fewer, shorter hops) and
offloads origin bandwidth. Cache-Control/ETag headers and TTLs govern
freshness; purge/versioned-URLs handle invalidation. Same cache ideas, applied
to bytes at the network edge.

-----------------------------------------------------------------------------
THE GOTCHA THEY'RE TESTING
-----------------------------------------------------------------------------
"What happens the microsecond a hot key expires?" If you don't say
coalescing / single-flight / early-recompute, you've missed the point. Also:
cache invalidation is one of the two hard problems — write-through vs
cache-aside-invalidate determines whether a read right after a write sees old
data.
=============================================================================
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Optional


# --- Injectable clock (deterministic TTL, no real sleep) ---------------------

class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- Backing store whose loads we COUNT (so stampede shows in the numbers) ---

class CountingDB:
    """Authoritative store. Every `load` is an expensive DB call we tally."""

    def __init__(self, data: dict[str, Any]):
        self._data = dict(data)
        self.loads = 0                 # how many times we hit the "DB"

    def load(self, key: str) -> Any:
        self.loads += 1
        return self._data.get(key)

    def write(self, key: str, value: Any) -> None:
        self._data[key] = value


# --- Cache entry -------------------------------------------------------------

@dataclass
class _Entry:
    value: Any
    expires_at: Optional[float]        # absolute clock time, or None = never

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


# --- LRU cache with TTL, cache-aside/write-through, and stampede control ------

class Cache:
    """Bounded LRU cache in front of a CountingDB.

    Supports cache-aside reads (`get`), write-through (`write_through`), TTL
    expiry against an injected clock, and a single-flight `get_coalesced` that
    stops a stampede by letting only ONE miss recompute per key.
    """

    def __init__(self, db: CountingDB, capacity: int, clock: FakeClock):
        self._db = db
        self._cap = capacity
        self._clock = clock
        self._store: "OrderedDict[str, _Entry]" = OrderedDict()
        self.hits = 0
        self.misses = 0

    # -- internals -----------------------------------------------------------

    def _evict_if_needed(self) -> None:
        while len(self._store) > self._cap:
            self._store.popitem(last=False)     # pop least-recently-used

    def _live(self, key: str) -> Optional[_Entry]:
        entry = self._store.get(key)
        if entry is None:
            return None
        if entry.is_expired(self._clock.now()):
            del self._store[key]                # lazy expiry
            return None
        self._store.move_to_end(key)            # touch => most-recently-used
        return entry

    def _put(self, key: str, value: Any, ttl: Optional[float]) -> None:
        exp = None if ttl is None else self._clock.now() + ttl
        self._store[key] = _Entry(value, exp)
        self._store.move_to_end(key)
        self._evict_if_needed()

    # -- cache-aside read ----------------------------------------------------

    def get(self, key: str, ttl: Optional[float] = None) -> Any:
        """Cache-aside: hit -> return; miss -> load DB, populate, return.

        This is the NAIVE path: under concurrency every simultaneous miss would
        independently call the DB (the stampede). See `get_coalesced`.
        """
        entry = self._live(key)
        if entry is not None:
            self.hits += 1
            return entry.value
        self.misses += 1
        value = self._db.load(key)
        self._put(key, value, ttl)
        return value

    # -- write patterns ------------------------------------------------------

    def write_through(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        """Write to DB AND cache synchronously => cache never stale for this key."""
        self._db.write(key, value)
        self._put(key, value, ttl)

    def write_around_invalidate(self, key: str, value: Any) -> None:
        """Cache-aside write: update DB, INVALIDATE cache; next read reloads."""
        self._db.write(key, value)
        self._store.pop(key, None)

    # -- STAMPEDE CONTROL: single-flight / request coalescing ----------------

    def get_coalesced(self, key: str, concurrent_missers: int,
                      ttl: Optional[float] = None) -> Any:
        """Model N simultaneous requests missing the SAME key at once.

        Naive cache-aside would do N DB loads. With single-flight, only the
        FIRST miss recomputes and populates; the other N-1 waiters read the
        freshly-populated entry => exactly ONE DB load. We model the 'wait'
        by having the leader populate before the followers read (no threads).
        """
        entry = self._live(key)
        if entry is not None:
            self.hits += concurrent_missers
            return entry.value
        # LEADER: the single recompute.
        self.misses += 1
        value = self._db.load(key)
        self._put(key, value, ttl)
        # FOLLOWERS: they wake to a populated cache — hits, no DB calls.
        self.hits += (concurrent_missers - 1)
        return value


def hit_ratio(cache: Cache) -> float:
    """Importable helper: hits / (hits + misses); 0.0 if no lookups yet."""
    total = cache.hits + cache.misses
    return cache.hits / total if total else 0.0


# --- Demos -------------------------------------------------------------------

def demo_cache_aside_and_ttl() -> None:
    """First read misses (loads DB); repeats hit; after TTL it reloads once."""
    clock = FakeClock(1000.0)
    db = CountingDB({"user:1": "alice"})
    cache = Cache(db, capacity=100, clock=clock)

    assert cache.get("user:1", ttl=10) == "alice"     # miss -> 1 DB load
    assert cache.get("user:1", ttl=10) == "alice"     # hit  -> no DB load
    assert cache.get("user:1", ttl=10) == "alice"     # hit
    assert db.loads == 1, db.loads
    print(f"[ok] cache-aside: 3 reads, {db.loads} DB load; hit ratio {hit_ratio(cache):.2f}")

    clock.advance(11)                                  # TTL (10s) elapsed
    assert cache.get("user:1", ttl=10) == "alice"     # expired -> reload
    assert db.loads == 2, db.loads
    print("[ok] TTL expiry: stale entry reloads exactly once after TTL")


def demo_lru_eviction() -> None:
    """A full LRU cache evicts the least-recently-used key first."""
    clock = FakeClock()
    db = CountingDB({f"k{i}": i for i in range(10)})
    cache = Cache(db, capacity=2, clock=clock)         # holds only 2

    cache.get("k0")                                    # store k0
    cache.get("k1")                                    # store k1  -> [k0, k1]
    cache.get("k0")                                    # touch k0  -> [k1, k0]
    cache.get("k2")                                    # store k2 evicts k1 (LRU)
    # k1 was least-recently-used, so it should have been evicted (reload => miss).
    before = db.loads
    cache.get("k1")                                    # miss -> DB load
    assert db.loads == before + 1
    print("[ok] LRU eviction: coldest-by-recency (k1) was evicted")


def demo_write_through_vs_invalidate() -> None:
    """Write-through keeps the cache fresh; cache-aside invalidate forces reload."""
    clock = FakeClock()
    db = CountingDB({"price": 100})
    cache = Cache(db, capacity=100, clock=clock)

    cache.get("price")                                 # cache now holds 100
    # Write-through updates cache immediately => read-after-write is fresh, no reload.
    cache.write_through("price", 150)
    loads_before = db.loads
    assert cache.get("price") == 150 and db.loads == loads_before
    print("[ok] write-through: read-after-write sees 150 with no DB reload")

    # Cache-aside invalidate: DB updated, cache dropped => next read reloads DB.
    cache.write_around_invalidate("price", 200)
    loads_before = db.loads
    assert cache.get("price") == 200 and db.loads == loads_before + 1
    print("[ok] cache-aside invalidate: next read reloads fresh value from DB")


def demo_stampede_and_fix() -> None:
    """The headline: hot key expires, 1000 requests miss at once.

    Naive cache-aside => 1000 DB loads (the thundering herd). Single-flight
    coalescing => exactly 1 DB load. The fix is visible in the count.
    """
    concurrent = 1000

    # --- NAIVE: every simultaneous miss hits the DB independently ---
    clock = FakeClock(0.0)
    db = CountingDB({"hot": "payload"})
    cache = Cache(db, capacity=100, clock=clock)
    naive_loads = 0
    for _ in range(concurrent):                        # all miss the empty cache
        # simulate independent concurrent misses by clearing before each load
        cache._store.pop("hot", None)                  # noqa: SLF001 (demo only)
        cache.get("hot", ttl=30)
        naive_loads = db.loads
    print(f"  naive cache-aside: {concurrent} concurrent misses -> {naive_loads} DB loads")
    assert naive_loads == concurrent

    # --- FIXED: single-flight — only the leader recomputes ---
    clock2 = FakeClock(0.0)
    db2 = CountingDB({"hot": "payload"})
    cache2 = Cache(db2, capacity=100, clock=clock2)
    value = cache2.get_coalesced("hot", concurrent_missers=concurrent, ttl=30)
    assert value == "payload"
    print(f"  single-flight:     {concurrent} concurrent misses -> {db2.loads} DB load")
    assert db2.loads == 1                              # the whole point
    # 999 of the 1000 were served as hits off the leader's populated entry.
    assert cache2.hits == concurrent - 1
    print("[ok] stampede fixed: 1000 misses collapsed to 1 DB load via coalescing")


def main() -> None:
    print("=== Day 7: Caching — patterns, eviction, TTL, and the stampede ===\n")
    demo_cache_aside_and_ttl();          print()
    demo_lru_eviction();                 print()
    demo_write_through_vs_invalidate();  print()
    demo_stampede_and_fix()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Cache-aside (lazy) is the default: app reads cache, loads DB on miss,
#   populates. Read-through hides that in the cache library. Both only cache
#   what's actually requested.
# - Write patterns decide freshness: write-through keeps the cache correct for
#   read-after-write at the cost of slower writes; write-back is fastest but can
#   LOSE data on crash; cache-aside + invalidate-on-write is the common middle.
# - Eviction fits the access pattern: LRU for temporal locality, LFU to protect
#   a stable hot set from one-off scans. TTL is the self-healing safety net;
#   explicit invalidation is the precision tool — use both.
# - THE STAMPEDE is the headline gotcha: when one hot key expires, every
#   concurrent request misses and floods the DB at once. Fix with single-flight/
#   request coalescing (one recompute), early/probabilistic recompute, or
#   stale-while-revalidate — and jitter TTLs so keys don't expire in lockstep.
# - The demo makes it literal: naive cache-aside does 1000 DB loads for 1000
#   simultaneous misses; coalescing collapses it to ONE.
# - A CDN is the same idea at the network edge: cache bytes near users to cut
#   latency and offload origin bandwidth; Cache-Control/ETag/TTL govern freshness.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Rajesh Nishtala et al., "Scaling Memcache at Facebook" (2013, USENIX NSDI)
#   — leases as the production fix for the cache stampede / thundering herd —
#   https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf
# - Vattani, Chierichetti & Lowenstein, "Optimal Probabilistic Cache Stampede
#   Prevention" (2015, VLDB) — the XFetch algorithm: refresh a hot key at a
#   random moment just BEFORE it expires so it never goes cold —
#   https://cseweb.ucsd.edu/~avattani/papers/cache_stampede.pdf
# =============================================================================
