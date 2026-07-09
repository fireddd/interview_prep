"""
=============================================================================
Day 24 — Redis: Data Structures, TTL/Eviction, Caching, Pub/Sub, Persistence
=============================================================================

Probed at: Uber, Netflix, Discord, Stripe, Amazon — anywhere with a cache tier.

Redis is a data-structure server that lives in RAM. The reason it comes up in
every interview is that it is not "just a cache" — it exposes STRINGS, HASHES,
LISTS, SETS, SORTED SETS (ZSET), and STREAMS as first-class server-side types,
each with O(1)/O(log n) operations, plus TTLs, eviction, pub/sub, and two
persistence models. Knowing WHICH structure solves WHICH problem (leaderboard =>
ZSET, rate limit => counter+TTL, queue => list/stream) is the tell of someone
who has actually used it.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. We build a tiny Redis-like
store — `MiniRedis` — in one Python process. There is NO network, NO real Redis
server, NO RESP protocol. We model the DATA MODEL and ACCESS PATTERN so the
semantics (per-key TTL, LRU eviction, ZADD/ZRANGE ordering, cache-aside,
pub/sub fan-out, RDB-vs-AOF) are concrete and testable against an injected clock.

-----------------------------------------------------------------------------
THE STRUCTURES AND THEIR KILLER USE-CASE
-----------------------------------------------------------------------------
  STRING    SET/GET/INCR         -> cache values, counters, rate limits, flags
  HASH      HSET/HGET            -> an object's fields ("user:1" -> {name,age})
  LIST      LPUSH/RPOP           -> queues, recent-activity, simple job pipes
  SET       SADD/SISMEMBER       -> unique membership, tags, dedup, intersections
  ZSET      ZADD/ZRANGE by score -> LEADERBOARDS, priority queues, rate windows
  STREAM    XADD/XRANGE          -> append-only event log with consumer groups

-----------------------------------------------------------------------------
TTL & EVICTION
-----------------------------------------------------------------------------
- Per-key TTL (EXPIRE / SET ... EX). Redis expires keys LAZILY (on access) plus
  a background sampler; we model the lazy path against an injected clock.
- When memory is full, an EVICTION POLICY decides what to drop. The famous ones:
    noeviction            -> reject writes (fail closed)
    allkeys-lru           -> evict least-recently-used key (our demo)
    allkeys-lfu           -> evict least-frequently-used
    volatile-ttl / -lru   -> only among keys that have a TTL
  Real Redis uses SAMPLED (approximate) LRU for memory reasons; we implement
  exact LRU via access order — the semantics an interviewer wants, simpler impl.

-----------------------------------------------------------------------------
CACHING PATTERN: CACHE-ASIDE (lazy loading)
-----------------------------------------------------------------------------
    read(key):
        v = cache.get(key)
        if v is None:                 # MISS
            v = db.load(key)          # go to the slow source of truth
            cache.set(key, v, ttl)    # populate for next time
        return v
The app owns the cache. The gotchas an interviewer probes: STALENESS (fix with
TTL or write-through/invalidation), the THUNDERING HERD on a hot miss (fix with a
lock / single-flight), and cache PENETRATION on keys that don't exist (cache the
negative result). Write patterns: write-through (write cache+db together) and
write-behind (queue the db write) trade freshness for latency.

-----------------------------------------------------------------------------
PUB/SUB
-----------------------------------------------------------------------------
PUBLISH to a channel fans out to every current SUBSCRIBER. It is FIRE-AND-FORGET
(at-most-once, no persistence) — a subscriber that is offline misses the message.
When you need durability/replay, use a STREAM (XADD + consumer groups) instead.

-----------------------------------------------------------------------------
PERSISTENCE: RDB vs AOF (know the trade cold)
-----------------------------------------------------------------------------
  RDB (snapshot): fork + dump the whole dataset to disk every N minutes. Compact,
      fast restart, but you LOSE everything since the last snapshot on a crash.
  AOF (append-only file): log every write command; replay on restart. Far more
      durable (fsync every second or every write) but a bigger file and slower
      restart. Rewritten/compacted periodically.
  In practice: run BOTH — AOF for durability, RDB for fast restarts/backups.
=============================================================================
"""

from __future__ import annotations

import bisect
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# --- Injectable clock (deterministic TTL, no wall-clock sleep) --------------

class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


# --- A stored value plus its optional expiry --------------------------------

@dataclass
class _Value:
    data: Any
    expires_at: Optional[float] = None
    plain: bool = False    # True if written by SET (an opaque payload), not a
                           # structure container built by hset/lpush/sadd/zadd.

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at


# --- The mini Redis-like store ----------------------------------------------

class MiniRedis:
    """An in-process caricature of Redis: typed values, TTL, LRU eviction.

    Storage is an OrderedDict so we get access-order for exact LRU. Each value's
    `data` is the native Python analogue of the Redis type:
        string -> str/int      list -> list         set -> set
        hash   -> dict         zset -> ZSet         stream -> list[(id, dict)]
    """

    def __init__(self, clock: Optional[FakeClock] = None, maxkeys: Optional[int] = None,
                 policy: str = "allkeys-lru"):
        self._clock = clock or FakeClock()
        self._store: "OrderedDict[str, _Value]" = OrderedDict()
        self._maxkeys = maxkeys              # None = unbounded
        self._policy = policy
        self.evictions = 0                   # observability for the demo/tests

    # -- internals -----------------------------------------------------------

    def _touch(self, key: str) -> None:
        """Mark key as most-recently-used (move to the end)."""
        self._store.move_to_end(key)

    def _live(self, key: str) -> Optional[_Value]:
        """Return the value if present and not expired; lazy-expire otherwise."""
        v = self._store.get(key)
        if v is None:
            return None
        if v.is_expired(self._clock.now()):
            del self._store[key]             # LAZY expiry on access
            return None
        return v

    def _admit(self, key: str) -> None:
        """Enforce maxkeys before inserting a NEW key (LRU eviction)."""
        if self._maxkeys is None:
            return
        while len(self._store) >= self._maxkeys and key not in self._store:
            if self._policy == "noeviction":
                raise MemoryError("maxmemory reached (noeviction)")
            # allkeys-lru: OrderedDict front == least recently used.
            evicted, _ = self._store.popitem(last=False)
            self.evictions += 1

    def _obj(self, key: str, factory: Callable[[], Any], typ: type) -> Any:
        """Get-or-create a container value of the expected type at `key`."""
        v = self._live(key)
        if v is None:
            self._admit(key)
            v = _Value(factory())
            self._store[key] = v
        elif not isinstance(v.data, typ):
            raise TypeError(f"WRONGTYPE key {key!r} holds {type(v.data).__name__}")
        self._touch(key)
        return v.data

    # -- generic key ops -----------------------------------------------------

    def exists(self, key: str) -> bool:
        return self._live(key) is not None

    def delete(self, key: str) -> bool:
        existed = self._live(key) is not None
        self._store.pop(key, None)
        return existed

    def expire(self, key: str, ttl: float) -> bool:
        v = self._live(key)
        if v is None:
            return False
        v.expires_at = self._clock.now() + ttl
        return True

    def ttl(self, key: str) -> Optional[float]:
        v = self._live(key)
        if v is None or v.expires_at is None:
            return None
        return v.expires_at - self._clock.now()

    def keys(self) -> list[str]:
        now = self._clock.now()
        return [k for k, v in self._store.items() if not v.is_expired(now)]

    # -- STRING --------------------------------------------------------------

    def set(self, key: str, value: Any, ex: Optional[float] = None) -> None:
        self._admit(key)
        expires = None if ex is None else self._clock.now() + ex
        self._store[key] = _Value(value, expires, plain=True)
        self._touch(key)

    def get(self, key: str) -> Optional[Any]:
        v = self._live(key)
        if v is None:
            return None
        # WRONGTYPE guard: GET is for values written by SET/INCR, not for the
        # structure containers (hash/list/set/zset/stream) — use their own ops.
        if isinstance(v.data, (dict, list, set, ZSet)) and not v.plain:
            raise TypeError(f"WRONGTYPE key {key!r} holds a structure, use its ops")
        self._touch(key)
        return v.data

    def incr(self, key: str, by: int = 1) -> int:
        v = self._live(key)
        if v is None:
            self._admit(key)
            v = _Value(0)
            self._store[key] = v
        if not isinstance(v.data, int):
            raise TypeError(f"value at {key!r} is not an integer")
        v.data += by
        self._touch(key)
        return v.data

    # -- HASH ----------------------------------------------------------------

    def hset(self, key: str, field: str, value: Any) -> None:
        self._obj(key, dict, dict)[field] = value

    def hget(self, key: str, field: str) -> Optional[Any]:
        v = self._live(key)
        return None if v is None else v.data.get(field)

    def hgetall(self, key: str) -> dict:
        v = self._live(key)
        return {} if v is None else dict(v.data)

    # -- LIST ----------------------------------------------------------------

    def lpush(self, key: str, *vals: Any) -> int:
        lst = self._obj(key, list, list)
        for x in vals:
            lst.insert(0, x)
        return len(lst)

    def rpush(self, key: str, *vals: Any) -> int:
        lst = self._obj(key, list, list)
        lst.extend(vals)
        return len(lst)

    def rpop(self, key: str) -> Optional[Any]:
        v = self._live(key)
        if v is None or not v.data:
            return None
        return v.data.pop()

    def lrange(self, key: str, start: int, stop: int) -> list:
        v = self._live(key)
        if v is None:
            return []
        # Redis stop is INCLUSIVE; -1 means last element.
        n = len(v.data)
        end = n if stop == -1 else stop + 1
        return v.data[start:end]

    # -- SET -----------------------------------------------------------------

    def sadd(self, key: str, *members: Any) -> int:
        s = self._obj(key, set, set)
        before = len(s)
        s.update(members)
        return len(s) - before

    def sismember(self, key: str, member: Any) -> bool:
        v = self._live(key)
        return v is not None and member in v.data

    def smembers(self, key: str) -> set:
        v = self._live(key)
        return set() if v is None else set(v.data)

    # -- ZSET (sorted set) ---------------------------------------------------

    def zadd(self, key: str, member: str, score: float) -> None:
        self._obj(key, ZSet, ZSet).add(member, score)

    def zscore(self, key: str, member: str) -> Optional[float]:
        v = self._live(key)
        return None if v is None else v.data.score(member)

    def zrange(self, key: str, start: int, stop: int) -> list[str]:
        v = self._live(key)
        if v is None:
            return []
        return v.data.range(start, stop)

    def zrevrange(self, key: str, start: int, stop: int) -> list[str]:
        v = self._live(key)
        if v is None:
            return []
        return v.data.revrange(start, stop)

    # -- STREAM --------------------------------------------------------------

    def xadd(self, key: str, fields: dict) -> str:
        stream = self._obj(key, list, list)
        # Monotonic id: "<seq>-0"; real Redis uses "<ms>-<seq>".
        entry_id = f"{len(stream)}-0"
        stream.append((entry_id, dict(fields)))
        return entry_id

    def xrange(self, key: str) -> list[tuple[str, dict]]:
        v = self._live(key)
        return [] if v is None else list(v.data)

    def dbsize(self) -> int:
        return len(self.keys())


# --- ZSET backing structure: a member->score map + sorted (score,member) ----

class ZSet:
    """Sorted set: unique members ordered by score (ties broken lexicographically).

    Real Redis backs this with a skiplist + hash for O(log n) ops; we keep a
    sorted list of (score, member) tuples — same ordering semantics, simpler.
    """

    def __init__(self) -> None:
        self._scores: dict[str, float] = {}
        self._sorted: list[tuple[float, str]] = []

    def add(self, member: str, score: float) -> None:
        if member in self._scores:
            old = (self._scores[member], member)
            self._sorted.pop(bisect.bisect_left(self._sorted, old))
        self._scores[member] = score
        bisect.insort(self._sorted, (score, member))

    def score(self, member: str) -> Optional[float]:
        return self._scores.get(member)

    def range(self, start: int, stop: int) -> list[str]:
        end = len(self._sorted) if stop == -1 else stop + 1
        return [m for _, m in self._sorted[start:end]]

    def revrange(self, start: int, stop: int) -> list[str]:
        rev = [m for _, m in reversed(self._sorted)]
        end = len(rev) if stop == -1 else stop + 1
        return rev[start:end]


# --- Pub/Sub (fire-and-forget fan-out) --------------------------------------

class PubSub:
    """Channel -> list of subscriber callbacks. PUBLISH is at-most-once: only
    CURRENT subscribers receive it; there is no persistence or replay."""

    def __init__(self) -> None:
        self._subs: dict[str, list[Callable[[str, Any], None]]] = defaultdict(list)

    def subscribe(self, channel: str, callback: Callable[[str, Any], None]) -> None:
        self._subs[channel].append(callback)

    def publish(self, channel: str, message: Any) -> int:
        receivers = self._subs.get(channel, [])
        for cb in receivers:
            cb(channel, message)
        return len(receivers)     # how many subscribers got it


# --- Cache-aside helper (the importable, testable one) ----------------------

def cache_aside_get(cache: MiniRedis, key: str, loader: Callable[[str], Any],
                    ttl: Optional[float] = None) -> tuple[Any, bool]:
    """Cache-aside read. Returns (value, was_hit).

    On MISS, call `loader` (the slow source of truth), populate the cache with a
    TTL, and return. Deterministic and pure aside from the cache — unit-testable.
    """
    v = cache.get(key)
    if v is not None:
        return v, True
    v = loader(key)              # slow path
    cache.set(key, v, ex=ttl)
    return v, False


# --- Conceptual persistence: RDB snapshot vs AOF log ------------------------

def rdb_snapshot(cache: MiniRedis) -> dict[str, Any]:
    """RDB = a point-in-time dump of the current live keys. Compact; anything
    written AFTER this snapshot is lost on a crash."""
    return {k: cache._store[k].data for k in cache.keys()}


@dataclass
class AOF:
    """AOF = an append-only log of write commands. Replay reconstructs state,
    so it is far more durable than a periodic snapshot."""
    log: list[tuple[str, tuple]] = field(default_factory=list)

    def record(self, op: str, *args: Any) -> None:
        self.log.append((op, args))

    def replay(self, into: MiniRedis) -> None:
        for op, args in self.log:
            getattr(into, op)(*args)


# --- Demos ------------------------------------------------------------------

def demo_data_structures() -> None:
    print("Demo 1: the core data structures and their killer use-case")
    r = MiniRedis()
    # STRING + counter
    r.set("page:home:views", 0)
    r.incr("page:home:views")
    r.incr("page:home:views", 4)
    assert r.get("page:home:views") == 5
    # HASH = an object
    r.hset("user:1", "name", "alice")
    r.hset("user:1", "age", 30)
    assert r.hgetall("user:1") == {"name": "alice", "age": 30}
    # LIST = queue
    r.rpush("jobs", "a", "b", "c")
    assert r.rpop("jobs") == "c" and r.lrange("jobs", 0, -1) == ["a", "b"]
    # SET = unique membership
    r.sadd("tags:post:9", "redis", "cache", "redis")
    assert r.smembers("tags:post:9") == {"redis", "cache"}
    print("  string/hash/list/set OK -> counters, objects, queues, membership")
    print("  [ok] each structure maps to a distinct problem shape")


def demo_zset_leaderboard() -> None:
    print("\nDemo 2: ZSET is THE leaderboard structure (ordered by score)")
    r = MiniRedis()
    for player, pts in [("alice", 50), ("bob", 90), ("carol", 70)]:
        r.zadd("leaderboard", player, pts)
    r.zadd("leaderboard", "alice", 95)      # alice improves -> re-sorts
    top = r.zrevrange("leaderboard", 0, 2)  # highest first
    assert top == ["alice", "bob", "carol"], top
    assert r.zscore("leaderboard", "alice") == 95
    print(f"  top 3 by score: {top}")
    print("  [ok] O(log n) score updates keep a live ranking")


def demo_ttl_expiry() -> None:
    print("\nDemo 3: per-key TTL, expired LAZILY against an injected clock")
    clock = FakeClock(1000.0)
    r = MiniRedis(clock=clock)
    r.set("session:abc", "token", ex=5)
    assert r.get("session:abc") == "token"
    clock.advance(4)
    assert r.get("session:abc") == "token"   # still alive
    clock.advance(1)
    assert r.get("session:abc") is None       # expired on access
    assert "session:abc" not in r.keys()
    print("  key set with EX=5 gone after 5s of fake time (no real sleep)")
    print("  [ok] lazy TTL expiry")


def demo_lru_eviction() -> None:
    print("\nDemo 4: allkeys-LRU eviction when maxkeys is hit")
    r = MiniRedis(maxkeys=3, policy="allkeys-lru")
    r.set("a", 1); r.set("b", 2); r.set("c", 3)
    r.get("a")                 # touch 'a' -> now b is the LRU
    r.set("d", 4)              # over capacity -> evict LRU (b)
    assert r.evictions == 1
    assert not r.exists("b") and r.exists("a") and r.exists("d")
    print(f"  inserted d over cap -> evicted LRU 'b' (evictions={r.evictions})")
    print("  [ok] least-recently-used key dropped, hot keys retained")


def demo_cache_aside() -> None:
    print("\nDemo 5: cache-aside — miss loads from source, hit serves from cache")
    r = MiniRedis(clock=FakeClock())
    db = {"user:1": {"name": "alice"}}
    loads = {"n": 0}

    def loader(key: str):
        loads["n"] += 1
        return db[key]

    v1, hit1 = cache_aside_get(r, "user:1", loader, ttl=60)
    v2, hit2 = cache_aside_get(r, "user:1", loader, ttl=60)
    assert (v1, hit1) == ({"name": "alice"}, False)   # first = MISS -> load
    assert (v2, hit2) == ({"name": "alice"}, True)    # second = HIT  -> cached
    assert loads["n"] == 1                            # source hit exactly once
    print(f"  1st read = miss (loaded), 2nd read = hit (cached); db loads={loads['n']}")
    print("  [ok] cache-aside collapses repeated reads onto one source load")


def demo_pubsub() -> None:
    print("\nDemo 6: pub/sub fan-out is fire-and-forget (at-most-once)")
    ps = PubSub()
    received: list[tuple[str, Any]] = []
    ps.subscribe("news", lambda ch, m: received.append((ch, m)))
    ps.subscribe("news", lambda ch, m: received.append(("mirror", m)))
    n = ps.publish("news", "hello")
    assert n == 2 and ("news", "hello") in received
    # A message published to a channel with NO subscribers is simply lost.
    assert ps.publish("empty", "gone") == 0
    print(f"  'hello' delivered to {n} subscribers; no-subscriber publish -> 0")
    print("  [ok] offline subscribers miss messages — use a STREAM for durability")


def demo_persistence() -> None:
    print("\nDemo 7: persistence — RDB snapshot vs AOF replay")
    r = MiniRedis()
    aof = AOF()
    # Every write is mirrored to the AOF log (as the real server would).
    for op, args in [("set", ("k1", "v1")), ("set", ("k2", "v2")),
                     ("incr", ("counter",)), ("incr", ("counter",))]:
        getattr(r, op)(*args)
        aof.record(op, *args)

    snap = rdb_snapshot(r)                 # point-in-time dump
    r.set("k3", "written-after-snapshot")  # this write is NOT in the RDB
    aof.record("set", "k3", "written-after-snapshot")

    # RDB restore loses the post-snapshot write:
    restored_rdb = MiniRedis()
    for k, val in snap.items():
        restored_rdb.set(k, val)
    assert restored_rdb.get("k3") is None          # lost since last snapshot!

    # AOF replay reconstructs EVERYTHING, including the post-snapshot write:
    restored_aof = MiniRedis()
    aof.replay(restored_aof)
    assert restored_aof.get("k3") == "written-after-snapshot"
    assert restored_aof.get("counter") == 2        # incr replayed twice
    print("  RDB restore: k3 (post-snapshot) LOST; AOF replay: k3 recovered")
    print("  [ok] RDB=compact/lossy-on-crash, AOF=durable/replayable")


def main() -> None:
    demo_data_structures()
    demo_zset_leaderboard()
    demo_ttl_expiry()
    demo_lru_eviction()
    demo_cache_aside()
    demo_pubsub()
    demo_persistence()
    print("\nAll demos passed (in-process MiniRedis — not a real Redis server).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - Network + RESP: real Redis is a server you reach over TCP with the RESP
#   protocol; here everything is one in-process object. No serialization, no
#   round-trip latency, no pipelining/MULTI transactions.
# - Eviction is APPROXIMATE: real Redis samples a few keys for LRU/LFU rather
#   than tracking exact access order (memory cost); we do exact LRU via an
#   OrderedDict. Same intent, different precision.
# - Expiry is lazy + a background sampler in real Redis; we only model the lazy-
#   on-access path. Structures are backed by specialized encodings — LISTPACK
#   (the compact flat-array encoding that superseded ziplist) for small hashes/
#   zsets/sets, QUICKLIST (a linked list of listpacks) for lists, INTSET for
#   all-integer sets, SKIP LIST + hashtable for large zsets, and a radix tree of
#   listpacks for streams — all of which we approximate with plain Python
#   containers.
# - Single-threaded command loop, replication, Cluster (hash-slot sharding),
#   Lua/functions, and real persistence fsync policies are all out of scope here.
#   Day 24b covers persistence (RDB fork/COW, AOF rewrite), async replication and
#   PSYNC, Sentinel failover, Cluster hash slots with MOVED/ASK, and the
#   MULTI/EXEC vs WATCH vs Lua atomicity ladder.
#   The SEMANTICS you'd design against are what this file captures.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Redis is a DATA-STRUCTURE server in RAM: pick the structure that matches the
#   problem — ZSET for leaderboards/priority, counter+TTL for rate limits, LIST/
#   STREAM for queues, SET for membership/dedup, HASH for objects.
# - TTL is per-key and expired lazily on access (plus a sampler); when memory is
#   full an EVICTION POLICY (allkeys-lru is the default mental model) drops keys.
#   noeviction fails writes instead.
# - Cache-aside is the default caching pattern: miss -> load source -> populate
#   with TTL. Interviewers probe staleness (TTL/invalidation), thundering herd
#   (single-flight lock), and penetration (cache the negative).
# - Pub/Sub is fire-and-forget, at-most-once: offline subscribers miss messages.
#   Need durability or replay? Use a STREAM with consumer groups instead.
# - Persistence is a trade: RDB snapshots are compact and restart fast but lose
#   everything since the last dump; AOF logs every write for durability at the
#   cost of file size and slower restart. Production usually runs BOTH.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Redis docs — Data types — strings, hashes, lists, sets, sorted sets,
#   streams and their per-operation Big-O, the heart of this lesson —
#   https://redis.io/docs/latest/develop/data-types/
# - Redis docs — Key eviction — how maxmemory plus the LRU/LFU/TTL
#   maxmemory-policy modes decide what gets dropped when memory fills —
#   https://redis.io/docs/latest/develop/reference/eviction/
# - Redis docs — Persistence — RDB snapshots vs the AOF write log, their
#   durability/restart trade-offs, and why production runs both —
#   https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/
# - Redis docs — Pub/sub — the fire-and-forget messaging model, SUBSCRIBE/
#   PUBLISH, and why undelivered messages are simply lost —
#   https://redis.io/docs/latest/develop/pubsub/
# =============================================================================
