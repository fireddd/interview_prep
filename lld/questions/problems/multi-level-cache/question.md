# Multi-Level Cache

> Build an L1/L2/L3 cache hierarchy over a slow origin, with read-through fills, promotion on
> hit, demotion on eviction, and a write path you can swap.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/multi-level-cache)

## Problem


One cache in front of one database is a solved problem. This question is what happens when you
have three caches with different economics: a tiny in-process map measured in microseconds, a
larger shared cache measured in milliseconds, and a big local disk or regional cache measured in
tens of milliseconds, all in front of an origin measured in hundreds. The design question is not
"how do I store things" — every level is a bounded map — it is how the levels *talk to each
other*.

A read walks down until something hits. That is the easy half. The interesting half is what
happens on the way back up: a value found in L2 should be promoted into L1, because the fact that
somebody asked for it is evidence they will ask again. And a value evicted from L1 should be
demoted into L2 rather than dropped, because it was worth caching a moment ago and L2 has room.
Get those two right and the hierarchy behaves like one large cache with a fast front; get them
wrong and you have three independent caches that each pay full price for a miss.

The write path is where the interviewer will push, because it is a genuine three-way trade-off
with no default answer. Write-through updates the origin synchronously and every tier
immediately: correct, durable, and it makes writes as slow as the origin. Write-back updates only
L1, marks the record dirty, and pays the origin later on eviction or flush: fast writes, and a
window in which an acknowledged write exists nowhere durable. Write-around updates the origin and
*invalidates* the cached copies, which is exactly right for a bulk import nobody is going to read
and exactly wrong for a hot key. Naming the workload each one suits is the answer they want.

## Requirements


### Functional

1. `get(key)` searches L1, then L2, then L3, then the origin, returning the first hit.
2. A hit below L1 is promoted into every tier above it.
3. A miss everywhere loads from the origin and fills every tier (an inclusive hierarchy).
4. A tier evicting a record demotes it into the next tier down rather than discarding it.
5. The write path is pluggable: write-through, write-back and write-around all ship.
6. Under write-back, a dirty record falling off the last tier is flushed to the origin.
7. `flush()` forces every dirty record to the origin; `delete(key)` purges all tiers and origin.
8. Each tier reports its own hit rate, admissions and evictions, separately from the hierarchy's
   promotion, demotion and origin-traffic counters.

### Non-functional

Every hierarchy operation is O(number of tiers), which is a small constant — the tiers themselves
are O(1). The hierarchy is safe under concurrent readers and writers, and a reader must never
observe a key that has left one tier but not yet arrived in another. Tier capacities must be
non-decreasing going down, which is validated at construction. Access cost is modelled as a
declared per-tier constant rather than measured, so metrics are reproducible in tests.

### Out of scope

Cross-process coherence and invalidation broadcast — one process here. Compression or
serialisation between tiers, which is where a real L3 differs most from L1. Exclusive and
non-inclusive hierarchies, discussed below but not built. TTL, which belongs to the LRU problem
in this repo.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `get(key) -> V | None`
- **Guarantees** a hit in any tier is promoted upward, so a repeat read is served higher. A full
  miss returns `None` and populates nothing.

### `put(key, value) -> None`
- **Guarantees** the value is visible to `get` immediately. **Does not** guarantee it reached the
  origin — that depends on the tier's write policy. For write-back, only `flush` promises that.

### `delete(key)` / `invalidate(key) -> None`
- **Guarantees** the key is gone from **every** tier. A read afterwards cannot resurrect a stale
  value from a lower tier.

### `flush() -> int`
Push every dirty record to the origin; returns the count written.
- **This is the only durability guarantee in the contract.** Without it, a write-back tier's data
  exists solely in memory.

### `fill_all(key, record)` / `fill_top(key, record)`
Seed tiers directly, bypassing normal population — for warming, not for application writes.

### `describe() -> str` / `tier_named(name) -> CacheTier`
Introspection. `tier_named` **raises** `KeyError` for an unknown tier.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
