# LRU Cache

> Build a fixed-capacity key/value store where every read and write is O(1) and the least
> recently used key is the one that dies.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/lru-cache)

## Problem


You are building the in-process cache that sits in front of a slow dependency: a database, a
remote service, a disk. It has a hard memory ceiling expressed as a maximum number of entries.
When a write would push it past that ceiling, something already in the cache has to go, and the
policy the interviewer names first is "least recently used" — the key nobody has touched for the
longest time. Both `get` and `put` must be constant time, which immediately rules out the obvious
implementation of scanning for the oldest timestamp.

The reason this is the most-asked cache question is that the naive answer is quadratic and the
good answer requires two data structures cooperating. A dict gives you O(1) lookup but no notion
of order. A list gives you order but O(n) removal from the middle. The trick is an intrusive
doubly linked list — every node knows its neighbours, and the dict maps a key straight to its
node, so promoting a key on a hit is a handful of pointer writes with no search.

What separates a passing answer from a strong one is everything around the data structure. Real
caches expire entries on a TTL as well as evicting on pressure. Real caches are read by many
threads at once. And real caches get a follow-up within thirty seconds of you finishing: "now
make it LFU," or "now make it FIFO." If eviction order is welded into the cache class you rewrite
the class; if it lives behind an interface you write one small new class and change one argument.

## Requirements


### Functional

1. `get(key)` returns the cached value or a default, and counts as a use of that key.
2. `put(key, value)` inserts or overwrites, evicting exactly one victim when at capacity.
3. Eviction order is pluggable; LRU, FIFO and CLOCK (second chance) all ship.
4. Entries support an optional TTL, both a cache-wide default and a per-write override.
5. Expired entries never surface from a read, even if nothing has swept them yet.
6. `delete(key)` removes an entry; `purge_expired()` reclaims memory eagerly.
7. Callers can register an eviction listener to write back or log what left the cache.
8. The cache reports hits, misses, evictions, expirations and a derived hit rate.

### Non-functional

Every operation is O(1) in the number of entries, with CLOCK amortised. The structure holds
under concurrent access from many threads without corrupting the linked list. TTL is measured
against an injected clock so behaviour is testable without sleeping. Memory is bounded by
capacity plus a constant per entry — no unbounded side tables that grow with the miss stream.

### Out of scope

Distributed caching, replication, and cache coherence between processes. Serialisation and
size-based (bytes, not entries) capacity accounting. Persistence across restarts. Negative
caching and stampede protection — worth naming as follow-ups, not worth building here.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `get(key, default=None) -> V | None`
- **Guarantees** a hit refreshes recency. An expired entry is a **miss** — never returned, never
  counted as a hit — and `default` comes back.
- Ambiguous by design when values can be `None`; use `require` to distinguish absent from stored-null.

### `require(key) -> V`
- **Raises** `KeyNotCachedError` for absent *or* expired. The unambiguous read.

### `put(key, value, *, ttl=None) -> None`
- **Guarantees** the key becomes most-recently-used and, at capacity, exactly one least-recently-used
  entry is evicted. `ttl=None` means no expiry, and overwriting **replaces** any previous ttl.

### `delete(key) -> bool` — `True` if it was live.

### `purge_expired() -> int`
Reclaims memory eagerly; returns the count swept.
- **Guarantees** nothing about correctness — lazy expiry on read already guarantees that. Calling it
  never changes what any subsequent `get` returns.

### `keys() -> Iterator[K]` — live keys only, most-recent first. Snapshot semantics.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
