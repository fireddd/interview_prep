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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `LRUCache` | Owns the entry map, TTL, statistics and the lock; delegates ordering to a policy |
| `EvictionPolicy` | Abstract seam: which key dies next, given only key identity |
| `_ListPolicy` | Shared linked-list plumbing for the ordering policies |
| `LRUPolicy` | Moves a key to the front on every access; evicts from the back |
| `FIFOPolicy` | Same list, no reordering on access: insertion order decides |
| `ClockPolicy` | Second-chance approximation using a reference bit instead of a splice |
| `_LinkedList` | Sentinel-bounded doubly linked list with O(1) unlink and move-to-front |
| `_Node` | One link: key, neighbours, and the reference bit CLOCK uses |
| `_Entry` | Stored value plus its absolute expiry instant |
| `CacheStats` | Hit, miss, eviction and expiry counters with a derived hit rate |
| `Eviction` | Value object handed to the eviction listener |
| `FakeClock` | Test double making TTL assertions deterministic |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — dict plus a last-used timestamp

Values live in a dict; every touch stamps the entry with the current time. When a write overflows
capacity, scan for the smallest stamp and drop that key. Reads and writes are one dict lookup and
the whole thing fits on a whiteboard.

**What breaks.** Eviction is an O(n) scan. At capacity 100 000 with a write-heavy stream, every
insert walks the entire dict to find one victim, so the cache that exists to hide a slow
dependency becomes the slow dependency. A heap of stamps does not rescue it either: a hit changes
a key's position, and repositioning inside a heap means finding it first.

### V2 — dict plus an intrusive doubly linked list

Each key gets a `_Node` in a sentinel-bounded `_LinkedList`, and a dict indexes key to node. A hit
is `move_to_front` — unlink, push front, a handful of pointer writes, no search. The victim is
`back()`. Both `get` and `put` are genuinely O(1).

**What breaks.** The cache now has exactly one hard-wired opinion, and the follow-up arrives within
thirty seconds: "now make it FIFO." Recency and insertion order differ in one line — whether a read
reorders the list — but with that line inlined in `get` you rewrite the cache class to change it.

### V3 — ordering behind `EvictionPolicy`

Ordering moves out to `EvictionPolicy` (`note_insert`, `note_access`, `note_remove`, `evict`).
`_ListPolicy` keeps the shared plumbing; `LRUPolicy` splices on access, `FIFOPolicy` deliberately
does not, `ClockPolicy` flips a reference bit instead. The policy sees keys, never values.

**What breaks.** TTL. A session written with a 10s TTL and read at t=11 is still in `_store` and
still in the policy's list, so it is served as a hit *and* it holds a slot. A capacity-3 cache can
be full of three dead sessions and evict the one live key to admit a fourth — full of nothing.

### V4 — expiry as a first-class miss

`_Entry` carries `expires_at`. `get` checks it before it touches the policy and routes an expired
entry through `_discard`, which drops it from store *and* policy, increments `stats.expirations`,
and counts a miss — an expired hit is never a hit, so `hit_rate` stays honest. Expiry is lazy, with
`purge_expired()` as the opt-in sweep. One lock covers every method; the eviction listener fires
outside it so a slow write-back cannot stall readers.

**What it costs.** Two lookups on a hit — store, then policy index — a node and an expiry float per
entry, and a virtual call on every access. Lazy expiry still lets an unread dead entry hold its slot
until somebody reads or sweeps. A heap-driven reaper closes that; name it, do not build it unasked.

## Design patterns

**Strategy** is the load-bearing pattern. `EvictionPolicy` declares four notifications
(`note_insert`, `note_access`, `note_remove`, `evict`) and the cache calls them at the obvious
points. `LRUPolicy` and `FIFOPolicy` differ in exactly one method body — whether a hit reorders
the list — which is the clearest possible demonstration that the seam is in the right place.
`ClockPolicy` differs more substantially and still fits without the cache knowing.

**Dependency injection** appears twice, for the clock and for the eviction listener. Passing
`clock: Callable[[], float]` instead of calling `time.monotonic()` inline turns "does this expire
after ten seconds" from a sleeping test into an assertion. The listener is the write-back seam:
a write-through cache logs, a write-back cache flushes the dirty value to the store.

**Null Object** shows up quietly: `expires_at is None` means "never expires", so the TTL path
costs one comparison rather than a separate code path or a second map of expiry times.

**Template Method** is the relationship between `_ListPolicy` and its three subclasses. The
base fixes insert, remove and the default evict; subclasses override only what genuinely varies.

## Key decisions and trade-offs

I chose an intrusive doubly linked list over `collections.OrderedDict` because the interviewer
is asking to see the mechanism, not the standard library. `OrderedDict.move_to_end` is the right
production answer and I would say so out loud; it is C-level and faster than anything I write
here. I would ship the stdlib version and keep this one for the whiteboard.

I chose lazy expiry on read plus an opt-in sweep over an active timer per entry. A timer thread
per key is absurd at scale, and a single heap of expiries is real machinery that only pays off
when entries are large and reads are rare. Lazy expiry means an unread expired entry keeps
occupying a slot, which is why `purge_expired` exists as an explicit call. I would flip to a
heap-driven reaper if entries were large enough that dead memory mattered before the next read.

I chose one lock over the whole cache rather than striping. The critical section is a few dict
and pointer operations, and the linked list is inherently global state — a striped design would
need a separate per-shard list, which means the cache becomes N independent caches with N/8
capacity each. That is genuinely the right answer above a few million operations per second, and
the migration is clean: wrap N `LRUCache` instances behind a shard router keyed on `hash(key)`.

I chose to keep the policy ignorant of values. It sees keys only. That keeps the interface
narrow enough that a size-aware policy (evict the biggest thing, not the oldest) would need a
deliberate interface change rather than sneaking in, and it makes the policy trivially testable
on its own.

I chose to invoke the eviction listener outside the lock. A write-back handler that talks to a
database must not be able to stall every reader in the process. The cost is a window where the
value is gone from the cache but not yet flushed — that is a real durability hole, and if the
listener were doing write-back for real I would want an explicit dirty queue rather than a
callback.

## Concurrency and failure modes

The race that matters is two threads calling `put` on a full cache at the same time. Without a
lock both can observe `len(store) == capacity`, both evict, and the cache silently drops to
capacity minus one — or worse, both splice the same node and the list becomes a cycle. Holding
`_lock` across the read-decide-mutate sequence closes it, which is why capacity checking and
eviction are inside the same critical section as the insert, not before it.

A subtler one: `get` mutates. It reorders the list on a hit, so it is a writer as far as the lock
is concerned, and read-write lock schemes buy nothing for LRU specifically. That is a genuine
argument for CLOCK under heavy read concurrency — setting a bool is idempotent enough that some
implementations do it without the lock at all.

What still breaks: the eviction listener runs after the entry is gone, so a crash between the
eviction and the flush loses the write. Clock skew is contained by using `time.monotonic` rather
than wall time, so an NTP correction cannot resurrect expired entries or expire fresh ones. And
nothing here bounds a stampede — when a hot key expires, every thread misses at once and hits the
backing store together. The fix is a per-key in-flight marker so one thread refills and the rest
wait, and it is the follow-up I would expect.

## Expectations by level

Target level for this problem: **Senior**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A key whose TTL expires while it is still the most-recently-used entry — it must be absent to readers, must not be returned as a hit, and must not corrupt the recency order or the size accounting.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- get/put are O(1) via a hash map plus a doubly-linked list, not an OrderedDict-shaped hand wave.
- Eviction happens at capacity and evicts the correct end of the list.

### Senior — expected
- TTL and recency are independent axes: expiry does not reorder, and access does not extend a deadline unless that is stated.
- Expiry is lazy, checked on read, with the entry unlinked and the size decremented on discovery.
- Clock is injected; no test sleeps.
- Statistics (hits, misses, evictions) never count an expired hit as a hit.

### Staff — differentiators
- Names the interaction that breaks naive implementations: an expired entry occupying capacity, so a cache can be 'full' of nothing.
- Discusses whether eviction policy should be pluggable and what the interface costs.
- Bounds memory under a workload that writes keys which are never read again.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Reaching for a timestamp on each entry and scanning for the minimum. It looks fine on a
whiteboard and it is O(n) per eviction; the interviewer is specifically testing whether you know
that trick does not work.

Forgetting that `get` has to reorder. A cache that only reorders on write is FIFO wearing an LRU
name badge, and the demo in this file exists precisely to make that difference visible.

Using a singly linked list. Removal from the middle needs the predecessor, so a singly linked
list forces an O(n) walk and quietly destroys the complexity claim.

Losing the sentinel discipline. Head and tail sentinels remove every empty-list and
single-element special case from `unlink`; hand-rolled null checks around the ends are where the
bugs live.

Mutating the dict without maintaining the list, or vice versa. The two structures must be
updated in the same critical section — every code path that removes a key here goes through one
`_discard` method for exactly that reason.

Finally, the trap this file hit while being written: `self._policy = policy or LRUPolicy()`
silently ignores an injected policy, because a freshly constructed policy has length zero and is
therefore falsy. Test `is None` when a legitimate argument can be falsy.

## Follow-up questions

1. **Make it LFU instead.** Write a new `EvictionPolicy` backed by frequency buckets and a
   min-frequency pointer; the cache class does not change. That is the whole point of the seam.
2. **Bound by bytes rather than entry count.** The policy interface has to learn about size, or
   the cache keeps a running total and evicts in a loop until it fits. The second is less
   invasive and handles a single oversized entry more gracefully.
3. **How do you prevent a cache stampede on a hot key?** Keep a per-key future or event; the
   first missing thread becomes the loader and the rest wait on it, so the backing store sees one
   request instead of a thundering herd.
4. **Make it thread-safe at ten million ops per second.** Shard into N caches keyed by
   `hash(key) % N`, each with its own lock and its own capacity. Hit rate drops slightly because
   capacity is no longer globally fungible, and lock contention drops by roughly N.
5. **Add write-back instead of write-through.** Mark entries dirty, flush on eviction through the
   listener, and add a periodic flusher so a long-lived dirty entry is not unbounded data loss.
   You now need to answer what happens on process crash.
6. **Support `get_or_load(key, loader)`.** Merges lookup and fill, which is where stampede
   protection and negative caching naturally live. Negative results need their own short TTL so
   a missing key does not become a permanent miss.
7. **How would you test eviction ordering without depending on real time?** Exactly what
   `FakeClock` does here — inject the clock. For ordering specifically, assert on `keys()` after
   a scripted trace rather than on internal pointers.
8. **What changes if values are mutable and shared?** Either hand out copies or document that
   the cache stores references; an evicted-but-still-referenced object is fine in Python but the
   memory ceiling becomes advisory rather than real.

## Complexity

`get`, `put` and `delete` are O(1) time under LRU and FIFO: one dict lookup plus a constant
number of pointer writes. `ClockPolicy.evict` is O(k) for a single call where k is the number of
referenced keys it clears, but amortised O(1) because each key's reference bit is set at most
once per access. `purge_expired` is O(n) and is the only linear operation, which is why it is an
explicit call rather than something running on every write. Space is O(capacity): one dict entry,
one node and one entry record per key, all constant size.

## Run it

```bash
python3 problems/lru-cache/solution.py
```

The demo runs the same access trace through LRU, FIFO and CLOCK so you can watch the three
policies pick three different victims, then exercises TTL expiry against a fake clock, the typed
error paths, and eight threads hammering a shared cache to show the capacity invariant holding.
