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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
