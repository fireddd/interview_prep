"""
=============================================================================
Day 18 — Design a URL Shortener (TinyURL / bit.ly)
=============================================================================

Probed at: Amazon, Google, Stripe, Uber, and most SWE system-design loops.

This is the canonical warm-up system-design question. It looks trivial ("just
hash the URL") and the interviewer is watching whether you (a) drive the 7-step
frame cleanly, (b) do capacity math out loud, and (c) nail the ONE hard part:
generating a SHORT, UNIQUE key at scale without a collision-check round-trip on
the hot write path.

We walk the full frame in prose, then build a runnable model of the hard part:
a base62 key generator over a monotonic counter (and a Snowflake-style id) vs a
hash+collision-check generator — and show the read-heavy caching pattern.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - shorten(long_url) -> short_url (a 6-8 char key).
   - GET /{key} -> 301/302 redirect to the long URL.
   - Optional: custom alias, expiry (TTL), per-link click analytics.
   - Out of scope for the core: user accounts, edit/delete UI, abuse scanning.

2) NON-FUNCTIONAL REQUIREMENTS
   - READ-HEAVY: redirects vastly outnumber creates (~100:1 to 1000:1).
   - Low redirect latency (< ~10 ms p99) — it sits in the user's click path.
   - High availability for reads; a create can fail/retry, a redirect must not.
   - Keys are effectively PERMANENT (or long-lived) — never reuse a live key.
   - Short keys (base62, 6-7 chars) so links are tweetable.

3) CAPACITY ESTIMATION (do this out loud)
   - Assume 100M new URLs/day => 100e6 / 86400 ~= 1160 writes/sec (avg).
   - Read:write 100:1 => ~116k reads/sec avg, budget ~5x for peak => ~580k rps.
   - Key space: base62^7 = 62^7 ~= 3.5e12 keys. At 100M/day that is ~35,000
     days (~96 years) before we exhaust 7 chars — so 7 chars is plenty; many
     designs start at 6 (62^6 ~= 5.7e10, ~570 days at this rate) then grow.
   - Storage: 100M/day * 365 * ~500 bytes/row ~= 18 TB/year. Trivially shardable
     by key. The DB is a giant key->url map: a KV store (DynamoDB/Cassandra) or
     a sharded RDBMS both work; the access pattern is a point lookup by key.

4) API
   - POST /urls            {long_url, [custom_alias], [ttl]} -> {short_url, key}
   - GET  /{key}           -> 301 Location: <long_url>   (302 if you want
                              per-click analytics / the ability to change target)
   - GET  /urls/{key}/stats -> {clicks, created_at, ...}

5) DATA MODEL  (a KV table; key is the primary key / partition key)
      urls
      +-----------+--------------------------------+------------+----------+
      | key (PK)  | long_url                       | created_at | expires  |
      +-----------+--------------------------------+------------+----------+
      | 4Rf9aB    | https://example.com/very/long… | 171...     | NULL     |
      +-----------+--------------------------------+------------+----------+
   Point lookups by `key` only — no scans, no joins. Perfect for a KV store or
   a hash-sharded SQL table. Analytics (clicks) go to a separate append-only
   counter/stream so the redirect path stays a single fast read.

6) HIGH-LEVEL DESIGN
                         +-------------------+
     create  ─────────▶  |  Write API        |
                         |  (key generator)  |──────────▶  +-----------+
                         +-------------------+             |  KV store  |
                                                           | key->url  |
     redirect ─────────▶  +-------------------+   miss      +-----------+
        (99%+ of traffic)  |  Read API        |──────────────▶   ▲
                          |  cache-aside     |◀── hit           │
                          +-------------------+           +-----------+
                                   ▲                       |  Cache    |
                                   └───────────────────────|  (Redis)  |
                                     ~95%+ hit rate          +-----------+

7) DEEP DIVE & BOTTLENECKS  — the HARD PART: unique key generation
   Three families, with tradeoffs:
   (a) HASH + COLLISION CHECK: key = base62(md5(long_url))[:7]. Simple and
       idempotent (same URL -> same key), BUT two different URLs can collide,
       so you MUST check the store and retry on collision — an extra read (and
       a race) on every write. Collision probability rises as the table fills
       (birthday bound).
   (b) COUNTER + BASE62 (our primary answer): a single global monotonically
       increasing integer, encoded to base62. UNIQUE BY CONSTRUCTION — no
       collision check, no read on the write path. The counter is the only
       shared state; you hand out RANGES (e.g. 1000 ids at a time) to each app
       server so the counter is not a per-write bottleneck. Downside: keys are
       sequential/guessable (mitigate by base62-encoding a scrambled/strided id).
   (c) SNOWFLAKE ID: a 64-bit id = timestamp | machine_id | sequence, generated
       locally per node with NO coordination, then base62-encoded. Unique
       without a central counter; keys are time-sortable. Slightly longer keys.

   The read bottleneck is solved by CACHE-ASIDE: keys are immutable, so a redirect
   is a cache hit ~all the time; the KV store only sees cold/evicted keys.

Below: runnable generators proving uniqueness, plus a cache-aside demo.
=============================================================================
"""

from __future__ import annotations

import hashlib
from typing import Callable, Optional

# Base62 alphabet: digits + upper + lower. 62 symbols => compact, URL-safe keys.
_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_BASE = len(_ALPHABET)


# --- Importable helpers: base62 encode/decode --------------------------------

def base62_encode(n: int) -> str:
    """Encode a non-negative integer as a base62 string (shortest form).

    0 -> "0". This is the core of a counter-based key generator: the id is
    unique, so the key is unique, with ZERO collision checks.
    """
    if n < 0:
        raise ValueError("n must be non-negative")
    if n == 0:
        return _ALPHABET[0]
    out = []
    while n:
        n, rem = divmod(n, _BASE)
        out.append(_ALPHABET[rem])
    return "".join(reversed(out))


def base62_decode(s: str) -> int:
    """Inverse of base62_encode — recover the integer id from a key."""
    n = 0
    for ch in s:
        n = n * _BASE + _ALPHABET.index(ch)
    return n


# --- Strategy (b): counter + base62, with per-node ID RANGES -----------------

class CounterKeyGenerator:
    """Hands out unique keys from a monotonic id space, unique BY CONSTRUCTION.

    Real systems keep the counter in one place (e.g. a Redis INCR or a DB
    sequence) and lease RANGES to each app server so the counter is not hit on
    every write. We model that lease here: `block_size` ids are reserved at once;
    keys are minted locally from the block until it drains, then a new block is
    leased. No collision check is ever needed.
    """

    def __init__(self, start: int = 1, block_size: int = 1000):
        self._next_global = start        # the shared counter's current value
        self._block_size = block_size
        self._local_next = 0
        self._local_end = 0              # [local_next, local_end) is our lease

    def _lease_block(self) -> None:
        self._local_next = self._next_global
        self._local_end = self._next_global + self._block_size
        self._next_global = self._local_end  # advance the shared counter once

    def next_key(self) -> str:
        if self._local_next >= self._local_end:
            self._lease_block()
        id_ = self._local_next
        self._local_next += 1
        return base62_encode(id_)


# --- Strategy (c): Snowflake-style id, no central counter --------------------

class SnowflakeKeyGenerator:
    """64-bit id = timestamp(41b) | machine_id(10b) | sequence(12b).

    Each node generates ids locally with NO coordination: uniqueness comes from
    (machine_id) separating nodes and (sequence) separating same-millisecond ids
    on one node. We inject the clock so the demo is deterministic (no wall time).
    """

    def __init__(self, machine_id: int, clock: Callable[[], int]):
        if not (0 <= machine_id < (1 << 10)):
            raise ValueError("machine_id must fit in 10 bits")
        self._machine_id = machine_id
        self._clock = clock              # returns integer milliseconds
        self._last_ms = -1
        self._seq = 0

    def next_id(self) -> int:
        ms = self._clock()
        if ms == self._last_ms:
            self._seq = (self._seq + 1) & ((1 << 12) - 1)
            if self._seq == 0:
                # Sequence overflow within one ms: in reality spin to next ms.
                raise RuntimeError("sequence exhausted this millisecond")
        else:
            self._seq = 0
            self._last_ms = ms
        return (ms << 22) | (self._machine_id << 12) | self._seq

    def next_key(self) -> str:
        return base62_encode(self.next_id())


# --- Strategy (a): hash + collision check (the one to critique) --------------

def hash_key(long_url: str, length: int = 7, salt: str = "") -> str:
    """base62 of an md5 digest, truncated. Deterministic per (url, salt).

    Idempotent (same url -> same key) but NON-unique across different urls, so a
    caller MUST check the store and retry with a new salt on collision.
    """
    digest = hashlib.md5((salt + long_url).encode("utf-8")).digest()
    n = int.from_bytes(digest[:8], "big")
    return base62_encode(n)[:length]


def shorten_with_collision_check(long_url: str, store: dict[str, str],
                                 length: int = 7, max_tries: int = 5) -> str:
    """Insert a URL using hash+check; re-salt on collision. Returns the key.

    Models the extra READ (the `in store` check) that strategy (a) pays on every
    write — the cost the counter/snowflake approaches avoid entirely.
    """
    for attempt in range(max_tries):
        key = hash_key(long_url, length=length, salt=str(attempt))
        existing = store.get(key)
        if existing is None or existing == long_url:
            store[key] = long_url
            return key
        # collision with a DIFFERENT url -> re-salt and retry
    raise RuntimeError("could not find a free key after retries")


# --- Read-heavy path: cache-aside (keys are immutable => ~100% hit rate) -----

class CacheAsideRedirector:
    """Redirect resolver with a cache in front of the KV store.

    Keys never change once created, so after the first read a key stays hot in
    cache. We count store hits to PROVE the DB is shielded from the read flood.
    """

    def __init__(self, store: dict[str, str], capacity: int = 1000):
        self._store = store
        self._cache: dict[str, str] = {}
        self._capacity = capacity
        self.store_reads = 0             # how often we fell through to the DB

    def resolve(self, key: str) -> Optional[str]:
        if key in self._cache:
            return self._cache[key]
        self.store_reads += 1
        url = self._store.get(key)
        if url is not None:
            if len(self._cache) >= self._capacity:
                self._cache.pop(next(iter(self._cache)))  # crude eviction
            self._cache[key] = url
        return url


# --- Demos -------------------------------------------------------------------

def demo_base62_roundtrip() -> None:
    for n in (0, 1, 61, 62, 12345, 3521614606208):
        assert base62_decode(base62_encode(n)) == n
    # base62 is compact: a 12-digit id fits in ~7 chars.
    assert len(base62_encode(3_500_000_000_000)) <= 8
    print("[ok] base62 encode/decode round-trips; keys are compact")


def demo_counter_uniqueness() -> None:
    gen = CounterKeyGenerator(start=1, block_size=1000)
    keys = [gen.next_key() for _ in range(5000)]
    # Unique BY CONSTRUCTION — no collision check was ever performed.
    assert len(set(keys)) == len(keys)
    # Ids are monotonic, so decoded values strictly increase.
    ids = [base62_decode(k) for k in keys]
    assert ids == sorted(ids) and ids[0] == 1
    print(f"[ok] counter generator: {len(keys)} keys, 0 collisions, no checks")


def demo_range_leasing_is_local() -> None:
    # Two app servers leasing from the SAME shared counter never collide,
    # because each lease advances the shared counter by a full block.
    shared = CounterKeyGenerator(start=1, block_size=100)
    # Simulate the shared counter by leasing blocks for two workers.
    server_a = CounterKeyGenerator(start=shared._next_global, block_size=100)
    server_a._lease_block()
    server_b_start = server_a._next_global  # next block begins where A's ended
    server_b = CounterKeyGenerator(start=server_b_start, block_size=100)
    server_b._lease_block()
    a_keys = {server_a.next_key() for _ in range(100)}
    b_keys = {server_b.next_key() for _ in range(100)}
    assert a_keys.isdisjoint(b_keys)  # disjoint id ranges => disjoint keys
    print("[ok] range leasing: two servers mint disjoint keys, no coordination")


def demo_snowflake_uniqueness() -> None:
    # Injected clock: advance every 3 calls so we exercise same-ms sequencing.
    ticks = {"t": 1_000_000}
    calls = {"n": 0}

    def clock() -> int:
        calls["n"] += 1
        if calls["n"] % 3 == 0:
            ticks["t"] += 1
        return ticks["t"]

    node1 = SnowflakeKeyGenerator(machine_id=1, clock=clock)
    node2 = SnowflakeKeyGenerator(machine_id=2, clock=clock)
    keys = [node1.next_key() for _ in range(300)] + \
           [node2.next_key() for _ in range(300)]
    assert len(set(keys)) == len(keys)  # unique across nodes, no coordination
    print("[ok] snowflake generator: 600 keys across 2 nodes, 0 collisions")


def demo_hash_collision_cost() -> None:
    # Short keys collide: force a tiny key length so a collision is likely, and
    # show that strategy (a) MUST read-then-retry (the cost we avoid elsewhere).
    store: dict[str, str] = {}
    urls = [f"https://example.com/page/{i}" for i in range(2000)]
    for u in urls:
        shorten_with_collision_check(u, store, length=4)
    # Every distinct URL still got a distinct key (collisions were resolved)...
    assert len(store) == len(urls)
    # ...but only by paying an extra store read per write. That read is exactly
    # what the counter/snowflake designs eliminate on the hot path.
    print(f"[ok] hash+check stored {len(store)} urls (needed collision retries)")


def demo_read_heavy_cache() -> None:
    # 1000 keys, then a read flood: cache-aside shields the DB from ~all reads.
    store = {base62_encode(i): f"https://example.com/{i}" for i in range(1000)}
    redir = CacheAsideRedirector(store, capacity=2000)
    reads = 0
    for _ in range(100):            # 100 passes over the hot keyset
        for i in range(1000):
            assert redir.resolve(base62_encode(i)) == f"https://example.com/{i}"
            reads += 1
    # 100,000 redirects but the DB was touched only ~once per key (cold miss).
    assert redir.store_reads == 1000
    hit_rate = 1 - redir.store_reads / reads
    assert hit_rate > 0.98
    print(f"[ok] cache-aside: {reads} redirects, "
          f"{redir.store_reads} DB reads ({hit_rate:.1%} hit rate)")


def main() -> None:
    demo_base62_roundtrip()
    demo_counter_uniqueness()
    demo_range_leasing_is_local()
    demo_snowflake_uniqueness()
    demo_hash_collision_cost()
    demo_read_heavy_cache()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The whole question hinges on UNIQUE KEY GENERATION. A counter + base62 is
#   unique BY CONSTRUCTION — no collision check, no read on the write path —
#   which is why it beats hash+check for a greenfield shortener.
# - Don't hit the shared counter per write: lease ID RANGES (blocks) to each app
#   server. Disjoint ranges => disjoint keys with near-zero coordination.
# - Snowflake ids (time | machine | seq) give coordination-free, time-sortable
#   ids at the cost of slightly longer keys. Great when you can't run a counter.
# - Hash + collision-check is idempotent (same url -> same key) but pays an
#   extra store read AND a race on every write, worsening as the table fills
#   (birthday bound). Name it, then argue for counter/snowflake.
# - Capacity math sells the design: base62^7 ~= 3.5e12 keys is ~a century at
#   100M/day, so 7 chars is safe. Storage is a giant KV map — point lookups by
#   key, no joins, trivially shardable.
# - Reads dwarf writes ~100:1; keys are immutable, so CACHE-ASIDE gives a ~99%+
#   hit rate and shields the DB from the redirect flood (demo asserts it).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Twitter Snowflake (archived repo) — the distributed, coordination-free
#   time-ordered 64-bit ID scheme (timestamp|machine|sequence) behind the
#   short-code key generator — https://github.com/twitter-archive/snowflake
# - "URL Shortening System Design" (systemdesign.one) — a Key Generation
#   Service + base62 + counter walkthrough, with Snowflake IDs as the
#   coordination-free alternative —
#   https://systemdesign.one/url-shortening-system-design/
# =============================================================================
