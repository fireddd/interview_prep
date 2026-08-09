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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `MultiLevelCache` | Walks the tiers, promotes hits, cascades demotions, owns the lock |
| `CacheTier` | Abstract level: bounded storage that returns its victim instead of dropping it |
| `_DictTier` | Shared insertion-ordered storage; subclasses pick the eviction order |
| `LRUTier` | Small hot tier: re-orders on access |
| `FIFOTier` | Large cheap tier: insertion order only, no per-hit bookkeeping |
| `Record` | A cached value plus the dirty bit write-back depends on |
| `BackingStore` | Abstract origin: load, save, delete |
| `InMemoryStore` | Test origin that counts calls and can simulate an outage |
| `WritePolicy` | Abstract write path, including the last-tier eviction hook |
| `WriteThrough` | Origin first, then every tier |
| `WriteBack` | L1 only, dirty, flushed on eviction or on demand |
| `WriteAround` | Origin only, cached copies invalidated |
| `TierStats` | Per-tier hits, misses, admissions, evictions |
| `HierarchyStats` | Origin traffic, promotions, demotions, flushes, modelled read cost |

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

## Design evolution

### V1 — one bounded LRU over the origin

A dict with a capacity and an eviction order in front of a slow store: miss, load, insert, evict
the oldest. The right first cache.

**What breaks.** One capacity serves two jobs. Size it at 2 for the fast memory you can afford and
every third distinct key pays the full origin round trip; size it at 8 and cheap capacity is priced
as if it were L1.

### V2 — three independent caches, checked in order

`L1(2) -> L2(4) -> L3(8)`, each with its own dict and declared latency; `get` asks them in turn and
the origin answers last.

**What breaks.** Nothing connects them. `k1` evicted from L1 is dropped while L2 has three empty
slots, so it reloads at the full 0.061 modelled cost — and a key found at L3 stays there, so a hot
key pays the deepest walk every time.

### V3 — victims demote, hits promote

`CacheTier.put` returns the displaced `(key, Record)` rather than dropping it, `_admit` cascades it
down until it falls off L3, and `_promote` copies a hit into every tier above.

**What breaks.** Write-back needs the origin untouched at `put` and flushed the moment a dirty
record falls off L3 — so a mode flag has to be re-read inside the eviction cascade, not just at the
entry point.

### V4 — write path behind a policy

`WritePolicy` adds the `on_final_eviction` hook only `WriteBack` implements, so the cascade calls a
method instead of checking a flag.

**What it costs.** The one reentrant `RLock` serialises even L1 hits; per-tier locks would let a
reader see a key that has left L2 and not yet reached L1. Inclusion costs capacity: a hot key
occupies a slot in all three tiers.

## Design patterns

**Strategy** carries the write path. `WritePolicy` has two methods — `write`, and the
`on_final_eviction` hook that only write-back implements — and the three concrete classes are
each about five lines. The point of putting them behind an interface rather than an enum is the
hook: write-back needs to participate in eviction, which an `if policy == WRITE_BACK` branch
inside the eviction loop would express far worse. `CacheTier` is a second, independent strategy
axis: the demo runs LRU at L1 and L2 and FIFO at L3 without the hierarchy knowing the difference.

**Chain of Responsibility** describes the read path. `get` walks the tiers in order and the first
one that can answer does; the origin is the terminal handler that always answers. The tiers do
not know about each other, which is what makes inserting an L2.5 a list change rather than a
rewrite.

**Template Method** is `_DictTier`. It owns storage, capacity, eviction and statistics; the only
thing subclasses override is `_touch`, the one-line hook that decides whether a read reorders.
That is the smallest honest difference between LRU and FIFO and it is nice to see it isolated.

**Value Object** covers `Record`, `TierStats` and `HierarchyStats`. `Record` is deliberately
shared by reference across tiers so that clearing the dirty bit after a flush is visible
everywhere the record lives — an important detail in an inclusive hierarchy.

## Key decisions and trade-offs

I chose an inclusive hierarchy — a key can live at several levels at once — over an exclusive one
where each key lives in exactly one tier. Inclusive wastes capacity, because the same value
occupies a slot at every level, but promotion and demotion are trivially correct and a hit never
has to remove anything. Exclusive gets you a total effective capacity of L1+L2+L3 instead of
roughly L3, which matters a lot when tiers are of similar size, and it forces a swap on every
hit. I would flip to exclusive if L1 and L2 were within a factor of two of each other; with the
usual 1:10:100 sizing, inclusion costs about one percent of capacity and buys much simpler code.

I chose to have `CacheTier.put` return its victim rather than drop it. That single signature
decision is what makes demotion possible without the tier knowing there is a hierarchy at all. A
tier that dropped its victim internally would force the hierarchy to check membership before
every insert to find out what got displaced, which is both slower and racy.

I chose to promote on every hit rather than after N hits. Promote-on-first-hit is what makes an
L1 sized for the working set converge fast, and it is what people expect. It is also exactly
wrong for a scan: one pass over cold data promotes every key and evicts the real working set.
The fix is the same as in the LFU problem — an admission filter in front of L1 — and I would add
it the moment the workload had scans in it.

I chose one lock for the whole hierarchy over per-tier locks. A promotion mutates three tiers and
a demotion cascade can mutate all of them; with per-tier locks a reader can arrive between the
L2 delete and the L1 insert and see a miss for a key that is definitely cached, which turns into
an unnecessary origin load. The lock is reentrant because `WritePolicy` implementations call back
into the cache. Under real contention I would shard by key hash first and keep the coarse lock
per shard, rather than trying to make the hierarchy lock-free.

I chose to model tier latency as a declared constant instead of measuring wall-clock time. It
keeps the demo deterministic and it keeps the cost model explicit: you can compare two tier
layouts analytically instead of benchmarking them. A production build would measure, and the
comparison would be noisier for it.

## Concurrency and failure modes

The race the coarse lock exists to prevent is promotion versus eviction. Thread A finds a key in
L2 and starts copying it into L1; thread B's write evicts that key from L2 and cascades. Without
a single lock the record can end up in neither tier, or in L1 with a stale value while a newer
value sits in L3. Holding the hierarchy lock across the whole walk-promote sequence makes the
read atomic with respect to every writer.

The failure that the design deliberately accepts is write-back's durability window. Between
`put` returning and the record reaching the origin, the only copy of an acknowledged write is in
process memory. A crash loses it. The demo makes this explicit by asserting the origin still
holds the old value immediately after a write-back `put`. Mitigations are a bounded flush
interval, a write-ahead log in front of L1, or simply not using write-back for data you cannot
regenerate.

Origin failure is the other one. `InMemoryStore` can be switched offline and `get` then raises
`StoreUnavailableError` rather than returning `None`, because a miss and an outage are not the
same event and collapsing them turns an incident into a silent wave of nulls written back into
the cache. In production the read path would fall back to serving stale cached data with a
degraded-mode flag, and the write path would either buffer or fail fast depending on whether the
caller can retry.

Two more that remain unhandled: nothing here dedupes concurrent misses for the same key, so a
cold hot key produces one origin load per thread; and a partially completed demotion cascade
interrupted by an exception in the middle would leave the evicted record dropped rather than
demoted, losing a dirty write under write-back.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A write-back tier holding dirty data when the process dies, or an invalidate that clears L1 but leaves stale data in L2 — the read then repopulates L1 with the stale value.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Tiers are objects with a uniform interface, not hardcoded L1/L2 variables.
- A miss at one tier falls through to the next and the value is returned.

### Senior — expected
- A hit at a lower tier promotes into the higher ones, so the next read is fast.
- Write-through and write-back are distinct, selectable per tier, with different durability.
- `invalidate` clears **every** tier — partial invalidation is the bug this problem is built on.
- Each tier has its own capacity and eviction policy without the coordinator knowing them.

### Staff — differentiators
- Treats dirty-data-on-crash as a real exposure and says what `flush` does and does not promise.
- Discusses inclusive vs exclusive tiering and which one the design implements.
- Notices that promotion on read makes a scan evict the whole hot set, and names the mitigation.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Filling only L1 on a read-through miss. The value then evaporates as soon as the tiny L1 turns
over, and L2 and L3 never warm up at all — the hierarchy degenerates into a single small cache
with two idle levels attached.

Dropping evictions instead of demoting them. It is the most common structural error, and the
symptom is a hierarchy whose hit rate is barely better than L1 alone.

Forgetting that write-back has to participate in eviction. If a dirty record can fall off the
bottom of L3 without being written, the cache silently loses acknowledged writes; this is the
single worst bug in the problem because it is invisible until you compare the origin to what
callers think they wrote.

Treating the tiers as independent caches with their own miss handling. Each tier then talks to
the origin on its own and the traffic reduction you were buying disappears.

Not validating tier sizes. A hierarchy where L2 is smaller than L1 is not a hierarchy — every
demotion immediately evicts something — and it is worth failing loudly at construction, which is
what `TierOrderError` does.

## Follow-up questions

1. **Make the hierarchy exclusive instead of inclusive.** A hit at L2 must remove the key from L2
   as it inserts into L1, and the key L1 displaces swaps down into the freed slot. You gain
   capacity and lose the simple "promote is a copy" invariant.
2. **How do you invalidate across processes?** Publish invalidation messages on a bus and have
   each process purge locally, accepting a window of staleness; or version keys so a stale read
   is detectable. This is the point where the design stops being LLD and becomes HLD.
3. **What happens on a cache stampede?** Add a per-key in-flight map so the first thread to miss
   loads from the origin and the rest wait on the result, instead of every thread loading.
4. **Add TTL per tier.** Shorter at L1 than L3 is a common and slightly counter-intuitive
   configuration: the fast tier is the one most likely to serve stale data to the most callers.
5. **How would you size the tiers?** Measure the working-set curve — hit rate as a function of
   capacity — and put each tier at the knee. The rule of thumb is an order of magnitude between
   levels; if two adjacent tiers have similar hit rates, one of them is not earning its keep.
6. **Make write-back safe against crashes.** A write-ahead log in front of L1, or a bounded
   flusher with a maximum dirty age, so the loss window is a stated number of milliseconds rather
   than "until eviction".
7. **How do you protect L1 from a scan?** Admission control in front of L1 (frequency sketch), or
   promote only on the second hit by keeping a small ghost list of recently seen keys.
8. **What metrics would you page on?** Origin load rate is the real one — it is what the
   hierarchy exists to suppress. Per-tier hit rate tells you which level is misconfigured, and
   demotion rate tells you whether L1 is thrashing.

## Complexity

`get` is O(T) where T is the number of tiers — three dict lookups in the hit case, plus up to T
inserts for the promotion. `put` is O(T) for write-through and write-around, O(1) for write-back
(it touches L1 only), with the demotion cascade adding at most T dict operations amortised. Each
tier's own `get`, `put` and `delete` are O(1) on the insertion-ordered dict. `flush()` is O(n)
across all cached records and is an explicit maintenance call. Space is the sum of tier
capacities; inclusion means the same value may be counted up to T times, which is the capacity
cost discussed above.

## Run it

```bash
python3 problems/multi-level-cache/solution.py
```

The demo cold-fills the hierarchy, shows an L2 hit being promoted back into L1 without touching
the origin, then runs the same write through write-through, write-back and write-around so you
can watch the origin stay stale under write-back until a dirty record is either flushed or pushed
off the bottom of L3 — and finishes with six threads on a skewed workload.
