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

The one thing a candidate who has run Redis says that a reader doesn't: Redis
executes every command on ONE thread, so its entire performance model — and its
single most common outage — flows from that. It never touches disk on the data
path, so it optimizes for memory density and cache-line locality rather than for
minimizing disk seeks, which is why it uses none of the B+ trees or LSM trees
you would expect from a database. This file is the "single node, in RAM" half of
Redis; Day 24b is the "what happens when it dies / doesn't fit" half.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. We build a tiny Redis-like
store — `MiniRedis` — in one Python process. There is NO network, NO real Redis
server, NO RESP protocol, NO fork. We model the DATA MODEL and ACCESS PATTERN so
the semantics (per-key TTL, LRU eviction, ZADD/ZRANGE ordering, cache-aside,
pub/sub fan-out, RDB-vs-AOF) are concrete and testable against an injected clock.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE SINGLE-THREADED COMMAND LOOP

   Redis processes commands one at a time on a single thread: it dequeues a
   command, runs it to completion, then takes the next. This is why every
   individual command is atomic and why you rarely need locks inside one command.
   Since 6.0 there ARE other threads — I/O threads that parse and write bytes on
   client sockets, and background threads for the RDB fork, the AOF fsync, and
   lazy freeing of large objects — but there is still exactly ONE command loop.
   Consequence: the cost of the command currently executing is added to the
   latency of every command queued behind it. Hold that thought for the
   pathology below.

b) THE DATA STRUCTURES AND THEIR KILLER USE-CASE

     STRING  SET/GET/INCR         -> cache values, counters, rate limits, flags
     HASH    HSET/HGET            -> an object's fields ("user:1" -> {name,age})
     LIST    LPUSH/RPOP           -> queues, recent-activity, simple job pipes
     SET     SADD/SISMEMBER       -> unique membership, tags, dedup, intersect
     ZSET    ZADD/ZRANGE by score -> LEADERBOARDS, priority queues, rate windows
     STREAM  XADD/XRANGE          -> append-only event log with consumer groups

c) THE DUAL-ENCODING SCHEME (why Redis is memory-dense)

   Every type has TWO encodings: a compact one for small collections and a full
   structure once it crosses a threshold. Small collections are stored as a
   LISTPACK — a flat, contiguous run of bytes. A listpack has no per-element
   pointers, so it is O(N) to scan, but for a handful of entries that scan stays
   inside L1/L2 cache and beats a pointer-chasing structure that thrashes cache
   lines. The defaults (roughly 128 entries, 64-byte values) are where Redis
   upgrades:
     - hash / small zset / small set -> listpack, then hashtable (or skiplist).
     - list  -> QUICKLIST: a linked list of listpack nodes, so a huge list is
       many cache-friendly chunks rather than one giant array or N tiny nodes.
     - all-integer set -> INTSET: a sorted array of ints, binary-searched.
     - large sorted set -> a SKIP LIST *and* a hashtable kept in sync: the skip
       list gives ordered range operations, the hashtable gives O(1) ZSCORE.
     - stream -> a radix tree of listpacks, so range-by-id stays compact.

   WHY none of B+ trees or LSM trees? Those structures exist to minimize DISK
   I/O — B+ trees pack many keys per disk page; LSM trees turn random writes into
   sequential ones. Redis never touches disk on the data path, so it has no seeks
   to amortize. It optimizes the two things that actually cost it: bytes of RAM
   and CPU cache-line locality. Hence listpacks and skip lists, not trees of
   disk pages.

d) SORTED SET INTERNALS (the most-asked structure)

   A large ZSET is a SKIP LIST plus a hashtable. A skip list is a linked list
   with extra "express-lane" forward pointers at higher, probabilistically
   assigned levels: about half the nodes have a level-2 pointer, a quarter a
   level-3, and so on. A search drops down levels, giving expected O(log N).
   Why a skip list rather than a balanced BST (red-black / AVL)? Three reasons an
   interviewer wants to hear: (1) no rotations — insert/delete just relink a few
   pointers, so the code is far simpler and there is no rebalancing storm; (2)
   the levels are probabilistic, not maintained invariants, so no bookkeeping;
   (3) a range query is "find the start node once, then walk the bottom-level
   forward pointers" — sequential and cache-friendly — whereas a BST range scan
   is an in-order traversal that jumps all over memory. The paired hashtable is
   what makes ZSCORE O(1): the skip list alone would be O(log N) to find a
   member's score.

e) GEO IS JUST A SORTED SET

   GEOADD stores each member in a ZSET whose SCORE is a 52-bit geohash (the 2D
   lat/long interleaved into one integer so that nearby points have nearby
   scores). GEOSEARCH computes the set of geohash ranges that COVER the query
   circle/box, runs a ZRANGEBYSCORE on each range, then post-filters the
   candidates by exact haversine distance to drop the corners the ranges
   over-covered. No special index — it is the ZSET machinery with a clever score.

f) EXPIRY AND EVICTION MECHANICS

   TTL is per-key (EXPIRE / SET ... EX). Redis removes an expired key two ways:
     - LAZY: on access, if the key is past its TTL it is deleted then and there.
       (This is the path we model against an injected clock.)
     - ACTIVE: a background cycle samples 20 random keys that have a TTL, deletes
       the expired ones, and if MORE THAN 25% of the sample was expired it
       immediately repeats — so a burst of expirations gets cleaned quickly
       without a full keyspace scan.

   When memory hits `maxmemory`, the `maxmemory-policy` decides what to drop:
     noeviction            -> reject writes with an error (THE DEFAULT)
     allkeys-lru           -> approximate LRU over all keys
     allkeys-lfu           -> approximate LFU over all keys
     volatile-lru/-lfu/-ttl-> same, but only among keys that carry a TTL
     allkeys-random / volatile-random
   The word APPROXIMATE matters. Redis does NOT keep a true LRU list, because a
   real doubly-linked LRU list costs a pointer pair PER KEY. Instead it samples
   `maxmemory-samples` keys (default 5) and evicts the oldest-accessed among that
   sample — a small, bounded amount of work that is usually close to true LRU.
   LFU is similar but each key carries an 8-bit LOGARITHMIC counter that
   increments probabilistically (so it saturates slowly) and DECAYS over time, so
   a key that was hot last week but cold today loses its protection.

g) CACHE-ASIDE (the default caching pattern)

       read(key):
           v = cache.get(key)
           if v is None:                 # MISS
               v = db.load(key)          # go to the slow source of truth
               cache.set(key, v, ttl)    # populate for next time
           return v
   The app owns the cache. The gotchas an interviewer probes: STALENESS (fix with
   TTL or write-through/invalidation), the THUNDERING HERD on a hot miss (fix with
   a lock / single-flight), and cache PENETRATION on keys that don't exist (cache
   the negative result). Write patterns: write-through (write cache+db together)
   and write-behind (queue the db write) trade freshness for latency.

h) PUB/SUB

   PUBLISH to a channel fans out to every CURRENT subscriber. It is
   FIRE-AND-FORGET (at-most-once, no persistence) — a subscriber that is offline
   misses the message. When you need durability/replay, use a STREAM (XADD +
   consumer groups) instead.

i) PERSISTENCE: RDB vs AOF (summary — Day 24b has the fork/fsync depth)

     RDB (snapshot): fork + dump the whole dataset to disk every N minutes.
         Compact, fast restart, but you LOSE everything since the last snapshot
         on a crash.
     AOF (append-only file): log every write command; replay on restart. Far more
         durable (fsync every second, or every write) but a bigger file and
         slower restart. Rewritten/compacted periodically.
   In practice run BOTH — AOF for durability, RDB for fast restarts/backups. The
   COW memory spike of the RDB fork and the AOF fsync policies live in Day 24b.

j) THE NAMED PATHOLOGIES

   Pathology #1 — ONE SLOW COMMAND STALLS EVERYBODY. Because there is one command
   loop, a single expensive command freezes the whole server for its entire
   duration and every other client's latency is that duration. The usual culprits:
   `KEYS *` (scans the entire keyspace), a big `ZUNIONSTORE`, an unbounded
   `SMEMBERS` on a million-element set, a long Lua script, or a synchronous `DEL`
   of a 10M-element collection (freeing all that memory is itself the slow part).
   The fixes: use `SCAN` (a cursor that returns a few keys per call and lets other
   commands run in between), `UNLINK` instead of `DEL` (frees the object on a
   background thread), and keep Lua scripts short. The SLOWLOG is where you find
   the offending command after the fact.

   Pathology #2 — THE BGSAVE FORK MEMORY SPIKE. On a write-heavy instance the
   copy-on-write pages touched during an RDB snapshot can push RSS toward ~2x, and
   the `fork()` call itself pauses the process for a time that scales with the
   page-table size (large on a big instance). Cross-reference Day 24b for the COW
   mechanics and how `save`/AOF-rewrite triggers interact.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- A cache in front of a slower store (cache-aside), where a miss is cheap to
  recompute and staleness is bounded by a TTL. This is the bread-and-butter use.
- Ephemeral shared state that is a natural fit for one of the built-in types:
  leaderboards and priority queues (ZSET), rate limiters and counters
  (INCR + TTL), session stores, feature flags, dedup sets, recent-activity lists.
- Cross-process coordination where the primitive is a single command: distributed
  locks (`SET NX EX`), atomic counters, one-shot claims — the atomicity ladder is
  in Day 24b.
- Fan-out messaging where losing a message is acceptable (pub/sub), or a durable
  append log with consumer groups when it is not (streams).
- Anything latency-critical whose working set fits comfortably in RAM.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As the PRIMARY store for data you cannot lose. Replication is asynchronous and
  failover is lossy by design (Day 24b): an acked write can vanish. Keep the
  durable copy in a real database and treat Redis as a derived view.
- When the dataset is bigger than RAM. Redis is not a disk store; once you exceed
  memory you are evicting or failing writes. Reach for a disk-based KV/LSM store
  (Cassandra, RocksDB) or a database with a buffer cache.
- When you need to query by an arbitrary field. Redis has no secondary indexes —
  you must pre-structure the data for the exact access path, maintain your own
  index keys, or run the RediSearch module. Ad-hoc queries belong in a database.
- Relational joins or aggregation across entities. Compute them in the app or use
  a real SQL/analytical database; do not emulate joins with round-trips.
- Long-term archival or anything needing strict ACID with rollback. Redis
  transactions (MULTI/EXEC) have isolation but no rollback (Day 24b); use an OLTP
  database for money-movement semantics.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- MEMORY: `used_memory` vs `maxmemory` (headroom), and `mem_fragmentation_ratio`
  (RSS / used_memory). A ratio rising past ~1.5 means the allocator is holding
  memory it isn't using — turn on `activedefrag`.
- `evicted_keys` and `expired_keys`. On a pure cache, evictions are normal. On a
  DATA store, a NONZERO `evicted_keys` is DATA LOSS — alert on it.
- `instantaneous_ops_per_sec` for load, and `blocked_clients` (clients parked on
  a blocking command such as BLPOP).
- THE 3AM PAGE: `latency_percentiles_usec` plus the SLOWLOG. On a single-threaded
  server one slow command is a latency incident for EVERY client, so a p99 spike
  correlated with a SLOWLOG entry is the smoking gun.
- `rdb_last_bgsave_status` and `aof_last_bgrewrite_status` — a failed background
  save is silent until the moment you need the file, so treat "err" as a page.
- `connected_clients` vs `maxclients` (connection exhaustion), and
  `keyspace_hits` / `keyspace_misses` for the cache hit ratio (a collapsing hit
  ratio is the LEADING indicator of a cache problem before latency moves).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Redis is single-threaded, so my multi-command logic is atomic. Right?"
   The classic misconception. Each COMMAND is atomic; a sequence of commands you
   issue is not — another connection's command runs in between. To make a
   check-then-act atomic, collapse it into ONE command (`SET NX`) or ONE Lua
   script/FUNCTION. The full atomicity ladder (MULTI/EXEC, WATCH, Lua) is Day 24b.

Q: "Why doesn't Redis use a B+ tree or an LSM tree like a database?"
   Those structures exist to minimize disk I/O — pack keys per page, turn random
   writes sequential. Redis never touches disk on the data path, so it has no
   seeks to amortize. It optimizes RAM density and cache-line locality instead:
   listpacks for small collections, skip lists for ordered ones.

Q: "How does a sorted set give both O(log N) ranges and O(1) score lookup?"
   Two structures kept in sync: a skip list ordered by (score, member) for range
   operations, and a hashtable from member to score for O(1) ZSCORE. The skip
   list is chosen over a balanced BST because it needs no rotations and its range
   scan is a sequential walk of forward pointers rather than a scattered in-order
   traversal.

Q: "What breaks first when Redis is under memory pressure?"
   Depends on `maxmemory-policy`. With the DEFAULT (`noeviction`) writes start
   FAILING with an OOM error while reads keep working — which surprises people who
   assumed Redis would just evict. With an `allkeys-lru`/`-lfu` policy it evicts
   (approximately, by sampling), and on a data store those evictions are silent
   data loss. Separately, an RDB fork on a write-heavy box can spike RSS toward
   ~2x and OOM the process outright.

Q: "Why is eviction 'approximate'?"
   A true LRU needs a doubly-linked list threaded through every key — a pointer
   pair per key, which is a lot of RAM. Redis instead samples `maxmemory-samples`
   keys (default 5) and evicts the oldest-accessed of that sample. Raising the
   sample size gets closer to true LRU at more CPU per eviction.

Q: "When would you NOT pick Redis?"
   When losing data is unacceptable (async replication is lossy — use a durable
   DB), when the dataset exceeds RAM, when you need queries by arbitrary fields or
   joins (no secondary indexes), or when you need real transactions with rollback.

Q: "What's the one outage you'd expect from Redis?"
   A single slow command — `KEYS *`, a giant `ZUNIONSTORE`, an unbounded
   `SMEMBERS`, a long Lua, or a synchronous `DEL` of a huge key — stalling the one
   command loop and spiking latency for every client. Fix with `SCAN`, `UNLINK`,
   short scripts; find it in the SLOWLOG.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code below models the DATA MODEL and ACCESS SEMANTICS: typed values with
per-key TTL expired lazily against an injected clock, ZADD/ZRANGE ordering,
cache-aside, pub/sub fan-out, and RDB-vs-AOF restore. It ALSO models the two
things that make Redis's operational behaviour distinctive: a single command
loop where one slow command delays every queued client (contrasted with SCAN's
incremental cursor), and sampled/approximate LRU next to the exact LRU the store
uses internally. It deliberately omits the network, the RESP protocol, the fork,
real encodings (listpack/quicklist/skiplist), and replication/Cluster — those are
Day 24b.
"""

from __future__ import annotations

import bisect
import random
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


# --- The single command loop (why one slow command stalls everybody) --------

@dataclass
class Command:
    """One queued command: which client issued it and how long it runs.

    `cost` is in abstract time units; a command occupies the single command loop
    for exactly that long, and everything queued behind it waits.
    """
    client: str
    cost: int


class SingleCommandLoop:
    """Models Redis's one command loop: commands run to completion, one at a
    time, in arrival order. There is no pre-emption — a command's whole `cost` is
    added to the completion time of every command queued behind it.
    """

    def run(self, commands: list[Command]) -> dict[str, int]:
        """Return {client: completion_time}. The loop is busy until `t`; each
        command finishes at the running total of costs so far."""
        completion: dict[str, int] = {}
        t = 0
        for cmd in commands:
            t += cmd.cost           # the loop is occupied for the whole command
            completion[cmd.client] = t
        return completion


def scan_as_chunks(total_cost: int, chunk_cost: int, client: str) -> list[Command]:
    """Model SCAN: one big traversal expressed as many small commands so OTHER
    clients' commands can run in the gaps. Each chunk is a separate trip through
    the loop, i.e. a cursor step — the loop is never held for the whole scan.
    """
    n_chunks = total_cost // chunk_cost
    return [Command(client, chunk_cost) for _ in range(n_chunks)]


# --- Sampled (approximate) LRU — the eviction Redis actually uses ------------

def sampled_lru_victim(access_order: list[str], sample_size: int,
                       rng: "random.Random") -> str:
    """Pick an eviction victim the way real Redis does: sample `sample_size`
    keys uniformly, then evict the OLDEST-accessed among the sample.

    `access_order` is oldest-first, so `access_order[0]` is the true-LRU key and
    the closer the returned key is to the front, the better the choice. A small
    sample can miss the true-LRU key entirely; a sample as large as the keyspace
    always finds it.
    """
    k = min(sample_size, len(access_order))
    sample = rng.sample(access_order, k)
    rank = {key: i for i, key in enumerate(access_order)}     # smaller = older
    return min(sample, key=lambda key: rank[key])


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


def demo_slow_command_blocks_the_loop() -> None:
    print("\nDemo 8: one slow command stalls every client on the single loop")
    loop = SingleCommandLoop()
    # Baseline: three cheap commands from clients A, B, C behind a fast op.
    fast = [Command("A", 1), Command("B", 1), Command("C", 1)]
    base = loop.run(fast)
    assert base == {"A": 1, "B": 2, "C": 3}

    # Now a KEYS * (cost 100) jumps the queue ahead of B and C.
    slow = [Command("A", 1), Command("KEYS*", 100), Command("B", 1), Command("C", 1)]
    with_slow = loop.run(slow)
    # Every client queued AFTER the slow command is delayed by its full cost.
    assert with_slow["B"] == base["B"] + 100
    assert with_slow["C"] == base["C"] + 100

    # SCAN does the SAME total work (100 chunks of 1), but as a cursor it yields
    # the loop between chunks, so B's command can run after just ONE chunk. The
    # blocking KEYS* forces B to wait for all 100; the interleaved SCAN does not.
    chunks = scan_as_chunks(100, 1, "SCAN")
    assert len(chunks) == 100 and all(c.cost == 1 for c in chunks)
    interleaved = [chunks[0], Command("B", 1)]      # one chunk, then B runs
    assert loop.run(interleaved)["B"] == 2          # t=2, not t=101
    print("  KEYS* (cost 100) delays B and C by 100; between SCAN chunks B "
          "finishes at t=2, not t=101")
    print("  [ok] blocking op freezes the loop; SCAN's cursor yields between steps")


def demo_approximate_lru_samples() -> None:
    print("\nDemo 9: sampled (approximate) LRU can miss the true-LRU key")
    # Oldest-first: 'a' is the true-LRU victim; 'j' is the hottest.
    keys = list("abcdefghij")
    rng = random.Random(7)   # fixed seed -> deterministic sample

    # Small sample of 3: it does NOT contain 'a', so it evicts a sub-optimal key.
    victim_small = sampled_lru_victim(keys, sample_size=3, rng=random.Random(7))
    assert victim_small != "a", "small sample happened to miss the true LRU"

    # Sampling the whole keyspace always finds the true LRU.
    victim_full = sampled_lru_victim(keys, sample_size=len(keys), rng=random.Random(7))
    assert victim_full == "a"

    # Raising the sample size improves (never worsens) the choice, measured by
    # how close the victim is to the front (position 0 = perfect).
    pos = {k: i for i, k in enumerate(keys)}
    best_seen = len(keys)
    ranks = []
    for s in (1, 3, 5, 10):
        v = sampled_lru_victim(keys, sample_size=s, rng=random.Random(7))
        best_seen = min(best_seen, pos[v])
        ranks.append(pos[v])
    assert best_seen == 0, "with a large enough sample we reach the true LRU"
    assert ranks[-1] <= ranks[0], "full-keyspace sample is at least as good as size 1"
    _ = rng  # documents that real Redis re-samples per eviction
    print(f"  sample=3 evicted {victim_small!r} (not true-LRU 'a'); "
          f"sample={len(keys)} evicted {victim_full!r}")
    print("  [ok] approximate LRU trades accuracy for a fixed pointer-free cost")


def demo_noeviction_fails_writes() -> None:
    print("\nDemo 10: the DEFAULT policy (noeviction) fails writes when full")
    r = MiniRedis(maxkeys=2, policy="noeviction")
    r.set("a", 1)
    r.set("b", 2)                    # now at capacity
    failed = False
    try:
        r.set("c", 3)                # a NEW key over capacity -> OOM, not evict
    except MemoryError:
        failed = True
    assert failed, "noeviction must reject the write, not evict"
    assert r.exists("a") and r.exists("b") and not r.exists("c")
    assert r.evictions == 0          # nothing was dropped
    # Overwriting an EXISTING key is still fine (no new key admitted).
    r.set("a", 99)
    assert r.get("a") == 99
    print("  set('c') raised MemoryError; nothing evicted; overwrite of 'a' still ok")
    print("  [ok] noeviction fails writes rather than dropping data — the default")


def demo_how_real_redis_differs() -> None:
    print(
        "\n[note] How the real system differs: real Redis is a server reached over "
        "TCP with the RESP protocol; commands run on ONE command loop (with 6.0+ "
        "I/O threads for sockets and background threads for RDB fork / AOF fsync / "
        "lazy free). Values use specialized encodings — LISTPACK for small "
        "collections, QUICKLIST for lists, INTSET for integer sets, a SKIP LIST + "
        "hashtable for large sorted sets, a radix tree of listpacks for streams — "
        "all of which we approximate with plain Python containers. Eviction is "
        "SAMPLED (default maxmemory-samples=5), not the exact OrderedDict LRU our "
        "MiniRedis keeps; expiry is lazy PLUS an active 20-key sampling cycle. "
        "Persistence forks a real child with copy-on-write memory pressure. "
        "Replication, Sentinel, Cluster and the MULTI/WATCH/Lua atomicity ladder "
        "are Day 24b. This file models the data model and the access/latency "
        "semantics, not the protocol, the fork, or the encodings."
    )


def main() -> None:
    demo_data_structures()
    demo_zset_leaderboard()
    demo_ttl_expiry()
    demo_lru_eviction()
    demo_cache_aside()
    demo_pubsub()
    demo_persistence()
    demo_slow_command_blocks_the_loop()
    demo_approximate_lru_samples()
    demo_noeviction_fails_writes()
    demo_how_real_redis_differs()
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
# - ONE COMMAND LOOP: every command runs to completion on a single thread, so a
#   single slow command (KEYS *, big ZUNIONSTORE, unbounded SMEMBERS, long Lua,
#   synchronous DEL of a huge key) freezes the server and spikes p99 for every
#   client. Use SCAN, UNLINK, and short scripts; find the culprit in the SLOWLOG.
# - Eviction is APPROXIMATE by design: no true LRU list (a pointer pair per key is
#   too much RAM), just a sample of maxmemory-samples (default 5) keys with the
#   oldest evicted. And the DEFAULT policy is noeviction — a full instance FAILS
#   writes rather than evicting, which surprises people.
# - No B+/LSM trees because Redis never hits disk on the data path: it optimizes
#   RAM density and cache locality (listpack/quicklist/intset) instead. A sorted
#   set is a skip list (ordered ranges) plus a hashtable (O(1) ZSCORE).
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
# - Redis docs — SCAN — the cursor that iterates the keyspace incrementally so it
#   never blocks the command loop the way KEYS * does —
#   https://redis.io/docs/latest/commands/scan/
# =============================================================================
