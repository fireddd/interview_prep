# LFU Cache

> Build a bounded cache that evicts the key nobody asks for, in constant time, without a heap.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/lfu-cache)

## Problem

Same brief as LRU — a fixed-capacity store in front of something slow — with one word changed:
evict the *least frequently used* key rather than the least recently used one. That word changes
the entire data structure. Recency is a total order you can maintain with a linked list. Frequency
is a multiset: many keys share a counter value, counters only ever go up by one, and the question
"which key has the smallest counter" has to be answerable without looking at every key.

The obvious implementation is a min-heap keyed on the counter, which gives you O(log n) on every
single `get` because a hit changes a counter and therefore reorders the heap. The interviewer is
looking for the O(1) construction: bucket keys by counter value, keep the buckets in a map from
frequency to an ordered set of keys, and hold a `_min_freq` pointer. An access moves a key from
bucket f to bucket f+1 — adjacent, so the pointer only ever needs to advance by one — and
eviction reads the front of the bucket at `_min_freq`. Nothing searches, nothing sorts.

The second half of the problem is the part candidates skip. Pure LFU has two well-known
pathologies. A key that was hot during startup keeps its enormous counter forever and outranks
keys that are hot right now; the fix is aging, periodically halving every counter. And a
sequential scan of keys nobody will ever ask for again arrives with frequency 1 and evicts your
working set one entry at a time; the fix is admission control, asking whether the newcomer is
plausibly hotter than the resident it wants to displace before letting it in. Naming those two
and showing where they plug in is what a senior answer looks like.

## Requirements

### Functional

1. `get(key)` returns the value and increments that key's frequency counter.
2. `put(key, value)` inserts or overwrites; an overwrite also counts as a use.
3. When the cache is full, eviction removes a key with the minimum frequency.
4. Ties within a frequency are broken by insertion order — the oldest key at that count loses.
5. `age()` halves every counter, floored at one, preserving relative order.
6. Admission control is pluggable, so a scan-resistant doorkeeper can be swapped in.
7. `delete(key)` removes a key and leaves buckets and `_min_freq` consistent.
8. The cache reports hits, misses, evictions and admissions it refused.

### Non-functional

`get`, `put` and eviction are O(1) with no amortisation hand-waving. `age()` is O(n) and is
explicitly an off-hot-path operation. The structure is safe under concurrent access. Frequency
estimates used by the doorkeeper must be reproducible run to run, which rules out Python's
salted `hash()` for sketch indexing. Memory overhead is one dict entry per key plus one small
dict per live frequency value.

### Out of scope

TTL and expiry — that is the LRU problem in this repo and mixing both here would obscure the
frequency machinery. Distributed or multi-process caches. Size-aware eviction where entries have
different byte costs. The window-LRU front section of a full W-TinyLFU implementation.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `LFUCache` | Owns entries, frequency buckets, the `_min_freq` pointer and the lock |
| `_Entry` | A stored value and its exact frequency counter |
| `AdmissionPolicy` | Abstract seam: may this newcomer displace this victim? |
| `AlwaysAdmit` | Textbook LFU behaviour: newcomers always get a slot |
| `TinyLFUAdmission` | Count-min sketch doorkeeper with periodic halving |
| `CacheStats` | Hit, miss, eviction and rejection counters plus hit rate |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `get(key, default=None) -> V | None`
- **Guarantees** a hit increments that key's frequency. A miss does not create an entry.

### `put(key, value) -> bool`
- **Returns `False`** when a newcomer was **rejected by the doorkeeper** rather than stored. The
  caller must not assume a `put` succeeded — this is the clause most clients get wrong.
- **Guarantees** at capacity, the evicted key is least-frequently-used, breaking ties by least-recent.

### `delete(key) -> bool` — `True` if present.

### `age() -> None`
Halve every frequency counter, floored at 1.
- **Guarantees** relative order is preserved; no key's rank changes. Only the ability of an old
  hot key to dominate forever changes.

### `frequency(key) -> int` / `snapshot() -> dict[int, list[K]]` / `keys()`
Diagnostic reads. `snapshot` maps frequency to keys, oldest first. Do not build logic on these —
they exist because eviction order is otherwise invisible to tests.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — a counter per key, scanned on eviction

`key -> (value, count)` in one dict. `get` increments the count; when a write overflows capacity,
walk the dict for the smallest count and drop that key. Reads and writes are O(1) and the eviction
rule reads exactly like the requirement.

**What breaks.** Eviction is an O(n) scan of every resident. The reflex fix — a min-heap on the
counter — is worse in a subtler way: a hit changes a counter, so *every* `get` reorders the heap
and the read path becomes O(log n), and you cannot even find the key's node in the heap without a
second index. Frequency is a multiset, not a total order, and a heap keeps paying for order you
never asked for.

### V2 — frequency buckets plus a `_min_freq` pointer

`_buckets` maps a counter value to an insertion-ordered dict of keys, and `_min_freq` names the
coldest live bucket. `_bump` deletes from bucket *f* and inserts into *f+1* — adjacent, so when the
old bucket empties the pointer advances by exactly one. `_victim` is `next(iter(...))` on the
`_min_freq` bucket: the oldest key at the coldest count, which hands you LRU tie-breaking inside a
frequency class for free, with no second linked list.

**What breaks.** Counters only ever go up. A key hammered 500 times during a startup warm-up
outranks the key that is hot right now for the rest of the process's life. Frequency without a
window is not "popular", it is "was popular once".

### V3 — `age()`

Halve every counter, floored at 1, preserving relative order. Nobody's rank changes; only the size
of the lead does. It is O(n), so it is an explicit periodic call and never touches the hot path.

**What breaks.** Aging compresses the working set's counters toward 1 — exactly where every
newcomer starts. A 20-key sequential scan of ids nobody will request again now arrives at
frequency 1 against a freshly aged resident, and each one evicts a member of the working set in
turn. Eviction order was never the problem here; *admission* was.

### V4 — a doorkeeper in front of the slot

`AdmissionPolicy` is consulted only when the cache is full: `admit(candidate, victim, victim_freq)`.
`AlwaysAdmit` is textbook LFU. `TinyLFUAdmission` keeps a four-row count-min sketch keyed on a
`blake2b` digest — not `hash()`, which is salted per process and would make runs irreproducible —
and halves every row after `sample_size` observations, so the sketch is a window rather than all
history. In the demo the same 20-key scan leaves `popular` resident and 19 newcomers rejected.

**What it costs.** `put` now returns `bool`, and a caller that ignores a `False` silently loses a
write. The sketch is approximate — shared slots mean a cold key can inherit a hot key's count — and
ties go to the incumbent, so a genuinely new key cannot displace anything until it has missed
enough times to be seen. That is the gap a real W-TinyLFU closes with a window-LRU admission area
in front of the doorkeeper; name it, do not build it unasked.

## Design patterns

**Strategy** is applied to admission rather than to eviction, which is the interesting choice
here. Eviction order *is* the problem — swapping it out would make this a different cache — so
it stays concrete. What genuinely varies in a production LFU is the doorkeeper policy, so
`AdmissionPolicy` is the interface, with `AlwaysAdmit` and `TinyLFUAdmission` as the two
implementations. The demo runs the same scan workload through both and prints the difference.

**Value Object** covers `_Entry` and `CacheStats`, both `@dataclass(slots=True)`. `_Entry` is
mutable on purpose: the counter is bumped in place so the bucket move is two dict operations
rather than a rebuild.

**Sketch as an approximation seam** is worth calling out even though it is not a Gang of Four
pattern. `TinyLFUAdmission` deliberately trades exactness for memory: four rows of 256 counters
approximate the frequency of an unbounded key space in a fixed footprint. The interface hides
that trade-off completely, so a caller who wants exact history can implement the same two methods
with a real dict and accept the memory.

## Key decisions and trade-offs

I chose frequency buckets with a `_min_freq` pointer over a min-heap because a heap makes `get`
O(log n), and `get` is the operation that runs a hundred times more often than eviction. The
pointer is only correct because counters increase by exactly one — when the bucket at `_min_freq`
empties after a bump, the new minimum is exactly `_min_freq + 1`. If frequencies could jump
arbitrarily (weighted access, say, where a range scan counts as ten uses) the pointer argument
collapses and I would go back to a heap or a bucket-index skip list.

I chose a plain dict as the per-frequency bucket rather than a doubly linked list. Python dicts
preserve insertion order, so `next(iter(bucket))` gives the oldest key at that frequency in O(1)
and `del bucket[key]` is O(1); that is LRU tie-breaking for free with no second structure to keep
in sync. In a language without ordered dicts this becomes an intrusive linked list per bucket and
the code roughly doubles. Worth saying out loud so the interviewer knows you know.

I chose explicit `age()` over decaying on every access. Decay-on-access means every `get` either
touches a global epoch counter or does floating-point math on a counter, and it makes the demo
non-deterministic. An explicit halving pass called from a maintenance loop is O(n), which is fine
at cache sizes measured in thousands and wrong at millions; at that size I would switch to a
per-entry epoch stamp and lazily decay a counter when the entry is touched.

I chose ties-go-to-the-incumbent in `TinyLFUAdmission`. It means a genuinely new key cannot enter
a full cache until it has been *requested* a few times — misses are recorded in the sketch, so
proving yourself is possible, and the demo shows it. This is a real cost, and the production
answer is W-TinyLFU's small window-LRU that admits everything for a short probation before the
doorkeeper sees it. I would build that as soon as the workload had a meaningful stream of new
keys with genuine reuse.

I chose an `RLock` over a plain `Lock` because `put` composes with the internal eviction path and
I want that composition to stay safe if eviction later becomes a public method. The cost is a
slightly slower uncontended acquire, which is invisible next to the dict work in the same
critical section.

## Concurrency and failure modes

The invariant under contention is that a key appears in `_entries` and in exactly one bucket, and
that `_min_freq` names a non-empty bucket. Every mutation that could break either — bump, insert,
evict, delete, age — runs inside the lock, and the demo asserts the invariant after eight threads
finish hammering the cache. Doing the bucket move outside the lock is the classic bug: two
threads bumping the same key both delete from bucket f, one raises `KeyError`, and the key ends
up in two buckets or none.

`_min_freq` is the subtle piece. It is repaired only when the bucket it points at becomes empty
during a bump, and it is reset to 1 on every insert. Both are correct because a new key always
enters at frequency 1, which is a floor. A deletion that empties the `_min_freq` bucket leaves
the pointer stale, pointing at a missing bucket — that is safe here because the next insert
resets it to 1 and `_victim` raises `CacheEmptyError` rather than misbehaving, but it is exactly
the kind of thing to state rather than leave for the interviewer to find.

What still breaks: the sketch is shared mutable state updated under the same lock, so a
high-throughput cache pays for doorkeeper bookkeeping on every request, hit or miss. Sketch
collisions mean a cold key can inherit a hot key's estimate and get admitted undeservedly — that
is a hit-rate cost, never a correctness one. And `age()` walking the whole cache under the lock
is a latency spike proportional to cache size; on a large cache it should be chunked.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A tie in frequency. Two keys both used twice, one must go — the choice must be deterministic (least-recently-used among the least-frequent), not whatever the dict yields.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- get/put work and eviction removes a least-frequently-used key.
- Frequency is tracked per key rather than recomputed.

### Senior — expected
- Eviction is O(1): frequency buckets with a min-frequency pointer, not a scan or a sort.
- Ties inside a frequency bucket break by recency, deterministically.
- Overwriting an existing key counts as an access and bumps its frequency.
- Frequency of a newly inserted key is defined and stated (1, not 0).

### Staff — differentiators
- Implements aging so a key that was hot last hour cannot pin itself forever — the classic LFU failure.
- Can explain why LFU beats LRU on scan-resistant workloads and where it loses.
- Notices that an admission filter changes what `put` can promise, and says so before adding one.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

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

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Using a heap and claiming O(1). The heap is the honest wrong answer and the interviewer will ask
for the complexity of `get` specifically.

Forgetting that an overwrite counts as an access. If `put` on an existing key does not bump the
counter, a write-heavy key stays permanently evictable, and the buckets and `_entries` disagree
about its frequency.

Losing the `_min_freq` repair. Advancing the pointer only when the emptied bucket *was* the
minimum is the whole trick; recomputing `min(self._buckets)` instead is O(number of distinct
frequencies) and quietly turns the cache superlinear on a skewed workload.

Not handling the new-key frequency floor. A fresh key enters at 1, so `_min_freq` must be reset
to 1 on insert. Skipping that means the next eviction looks in the wrong bucket.

Ignoring the scan pathology entirely. Plain LFU is genuinely bad on a workload with a long tail
of one-hit keys, and a candidate who does not mention aging or admission control has only solved
the data-structure half of the question.

## Follow-up questions

1. **Why not LRU?** LFU wins when popularity is stable and skewed — a CDN edge, a query result
   cache. LRU wins when the working set shifts, because LFU needs aging to forget. Real systems
   run hybrids like ARC or W-TinyLFU for exactly this reason.
2. **How do you keep frequency counters from growing without bound?** Cap them (the sketch caps
   at 15) and age periodically. An uncapped counter is a memory non-issue but a fairness issue:
   it makes early keys unevictable.
3. **Make eviction size-aware.** Divide frequency by entry size to get a value density and bucket
   on that; you lose exact O(1) because density is not an integer that steps by one, so you end
   up bucketing into quantised bands.
4. **What if two keys tie at the minimum frequency?** Insertion order here, which is LRU within
   the frequency class. Random choice is also defensible and cheaper in a linked-list
   implementation; the demo asserts the deterministic version.
5. **How would you shard this?** Same answer as LRU — `hash(key) % N` into independent caches —
   but the cost is higher, because frequency information does not aggregate across shards and a
   key's history is confined to its shard.
6. **Implement W-TinyLFU properly.** Add a small LRU window (about 1% of capacity) that admits
   everything, and only run the doorkeeper when a key is promoted out of the window into the main
   region. This fixes the "new key can never get in" cost noted above.
7. **How do you measure whether the doorkeeper is helping?** Compare hit rate and eviction count
   against `AlwaysAdmit` on a replayed production trace; the demo does a toy version of exactly
   this. Rejections that later turn into misses are the metric that tells you it is too strict.
8. **What breaks if `age()` runs concurrently with heavy traffic?** It rebuilds every bucket
   under the lock, so throughput stalls for the duration. Chunk it by frequency band, or move to
   lazy per-entry decay keyed on an epoch counter.

## Complexity

`get` is O(1): one dict lookup, one delete from a bucket, one insert into the next bucket.
`put` is O(1) for both the update and the insert path, including eviction, because `_victim` is
`next(iter(...))` on the bucket at `_min_freq`. `delete` is O(1). `age()` is O(n) in the number
of cached entries and is the only linear operation. `TinyLFUAdmission.record` and `estimate` are
O(rows) — four hash slot updates, constant — and its halving pass is O(rows × width), constant in
cache size. Space is O(capacity) for entries plus O(distinct live frequencies) bucket dicts, plus
the sketch's fixed 4 × 256 counters.

## Run it

```bash
python3 problems/lfu-cache/solution.py
```

The demo shows frequency beating recency, tie-breaking inside a bucket, aging compressing a
startup-hot key's lead, and the same one-hit-wonder scan run with and without the TinyLFU
doorkeeper — then checks the bucket invariant after eight threads hammer a shared cache.
