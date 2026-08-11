# HashMap

> Build a dictionary out of an array, a hash function and a plan for what happens when two keys
> land in the same slot.

**Archetype:** Cache & Storage · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/hashmap)

## Problem


You are asked to implement the data structure every other problem in this repo takes for granted:
constant-time insert, lookup and delete over an arbitrary key type, backed by nothing but a plain
array. Three decisions make it work. A hash function turns a key into an integer. A modulo turns
that integer into a slot. And a collision plan handles the fact that the pigeonhole principle
guarantees two keys will eventually want the same slot.

There are exactly two collision plans worth knowing. Separate chaining puts a bucket in each
slot and appends colliding entries to it, so the table can hold more entries than it has slots
and degrades gracefully — a bad hash makes lookups linear but never makes them fail. Open
addressing keeps one entry per slot and, on collision, probes forward for the next free one; it
is faster and more memory-compact because there are no per-entry objects and a probe sequence is
a contiguous scan, but it degrades sharply as the table fills, and deletion becomes genuinely
tricky because emptying a slot in the middle of a probe chain makes everything after it
unreachable. The answer is a tombstone, and tombstones are the detail that separates a candidate
who has implemented this from one who has read about it.

The third thing the interviewer is listening for is load factor. The table has to grow, growth
means rehashing every key because the slot depends on capacity, and rehashing is O(n). Doubling
makes it amortised O(1) per insert. The threshold you pick — 0.75 conventionally — is a direct
trade between memory and probe length, and the right answer differs between the two collision
plans: chaining tolerates a load above 1.0, open addressing falls off a cliff around 0.8 as
clusters merge.

## Requirements


### Functional

1. `m[key] = value`, `m[key]`, `del m[key]`, `key in m` and `len(m)` behave like a dict.
2. `get`, `pop` with an optional default, and `setdefault` are supported.
3. Both separate chaining and open addressing are available and interchangeable.
4. The table doubles when the load factor exceeds a configurable maximum.
5. The table halves when it falls below a configurable minimum, down to a floor capacity.
6. Deleting from an open-addressed table leaves a tombstone so probe chains stay intact, and
   re-inserting a deleted key reclaims that slot.
7. Tombstone accumulation triggers a cleanup rehash even when the entry count has not changed.
8. Iteration yields every live key exactly once, in unspecified order.
9. `StripedHashMap` offers the same operations safely across threads.

### Non-functional

Average O(1) for insert, lookup and delete under a hash function that distributes well; O(n)
worst case, which is acceptable for chaining and is what the resize threshold exists to prevent
for probing. Rehashing is amortised across inserts by doubling. Correctness must not depend on
hash quality — a hash function that returns four distinct values makes the map slow, never wrong.
The core map is deliberately not thread-safe; concurrency is a separate, composable class.

### Out of scope

Cryptographic hashing and hash-flooding defence beyond noting that CPython salts `str` hashing
for exactly that reason. Persistence and serialisation. Ordered iteration, weak references, and
copy-on-write semantics. Robin Hood and cuckoo hashing, which are named as follow-ups.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `get(key, default=None) -> V | None` — no insertion on miss.

### `pop(key, *args) -> V`
- **Raises** `KeyError` when absent **and** no default was supplied. With a default, returns it.
  Matches stdlib `dict.pop` semantics exactly.

### `setdefault(key, default) -> V`
- **Guarantees** insert-if-absent is atomic from the caller's view: you always get the value now
  associated with the key, whether it was already there or just inserted.

### `keys() -> list[K]` / `values() -> list[V]` — materialized snapshots.

### `items() -> Iterator[tuple[K, V]]`
- **Caller must not** mutate the map during iteration. Order is **unspecified** and may change
  across resizes; never depend on it.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
