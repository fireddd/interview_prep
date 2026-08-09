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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `HashMap` | Public dict-like API; owns load factor, resize decisions and the hash function |
| `CollisionStrategy` | Abstract slot layout: get, put, delete, iterate, report load |
| `SeparateChaining` | One bucket list per slot; collisions append |
| `OpenAddressing` | One entry per slot, linear probing, tombstones on delete |
| `StripedHashMap` | N maps behind N locks, so writers to different keys rarely contend |
| `ProbeStats` | Probe count, collision count and longest probe, for measurement |
| `_Sentinel` | Distinguishable `_MISSING` and `_DELETED` markers |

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

## Design evolution

### V1 — fixed array, one bucket per slot

Eight slots, `hash(key) % 8`, a list in each, append on collision. Correct for any key type and any
hash function, which is more than most first attempts manage.

**What breaks.** Capacity never changes. Load a thousand keys and every bucket holds about 125
entries, so `m[key]` is a 125-comparison scan wearing an O(1) signature. A bigger constant is not
the fix — the slot depends on capacity, so growing means rehashing every key.

### V2 — double at 0.75, and probe instead of chain

`__setitem__` rehashes into a table twice the size when `slot_load` crosses `max_load`, which
amortises to O(1). With growth handled, the per-entry list objects look like pure overhead: switch
to one entry per slot and probe linearly.

**What breaks.** Deletion. Insert `a` and `b`, both hashing to slot 3 so `b` lands in slot 4. Delete
`a`, empty slot 3, and `get("b")` sees `_MISSING` at 3, stops, and reports the key absent. `b` is
still in the table and is now unreachable.

### V3 — tombstones, and a load factor that counts them

`_DELETED` is a distinct sentinel: `get` probes past it, `put` remembers the first one and reclaims
it. Chains stay intact.

**What breaks.** Memory, not correctness. A queue-shaped workload that inserts and deletes equally
keeps `size` flat forever, so 0.75 is never crossed while every slot quietly becomes a tombstone
and every miss probes the whole table. Hence `slot_load` as `(size + tombstones) / capacity`, and a
cleanup rehash at the *same* capacity.

### V4 — collision plan as a seam

`HashMap` owns load factor, resize and hashing; `CollisionStrategy` owns slot layout, so one
workload runs through both plans and prints the probe-length difference.

**What it costs.** A dispatch on every get, and `slot_load` promoted to a strategy-level concept
purely so tombstones can vote. `StripedHashMap` keeps concurrency out of the data structure, at the
price of a `__len__` that takes every lock in fixed index order.

## Design patterns

**Strategy** appears twice, on the two axes that genuinely vary. `CollisionStrategy` is the
important one: `HashMap` never learns whether it is chaining or probing, which is why the demo
can run the identical workload through both and print the difference in probe length. The hash
function is the second axis, injected as a plain callable rather than an interface because it has
exactly one method — `poor_hash` exists to prove the map stays correct when the hash is terrible.

**Template Method** is the `CollisionStrategy` base: it fixes `capacity`, `size`, `stats` and the
default `slot_load` computation, and `OpenAddressing` overrides only `slot_load` because
tombstones must count towards the resize decision even though they are not entries.

**Null Object** covers the two sentinels. `_MISSING` means "no value here", which cannot be
`None` because `None` is a perfectly good value to store, and `_DELETED` means "this slot was
occupied, keep probing". Giving both a `repr` makes debugging a probe chain possible.

**Iterator** is `items()`, implemented as a generator in each strategy so the map can iterate
without knowing whether it is walking buckets or slots.

**Lock striping** in `StripedHashMap` is the concurrency pattern, and putting it in a separate
class rather than inside `HashMap` is the design point: a data structure should not charge every
single-threaded caller for a lock they do not need.

## Key decisions and trade-offs

I chose to make the collision plan a strategy rather than picking one, because the interviewer
always asks for the other one and because the two have genuinely different operational profiles.
If I had to ship one, it would be open addressing with a good hash and a 0.7 threshold: no
per-entry allocation, contiguous probes, and modern memory hierarchies reward that heavily. I
would pick chaining instead when keys are large, deletes are frequent, or the hash function is
outside my control.

I chose linear probing over quadratic probing or double hashing. Linear probing has the best
cache behaviour and the worst clustering — a run of occupied slots grows by absorbing neighbours,
so probe lengths degrade faster than the load factor alone suggests. Quadratic probing scatters
the sequence and reduces clustering at the cost of touching distant cache lines, and it is a
one-line change to `_probe`. I would switch at a load threshold above 0.7 or if measurement
showed a long tail on probe length; the demo prints that number for exactly that reason.

I chose a stable digest over Python's built-in `hash()`. CPython salts string hashing per process
to defend against hash-flooding attacks, which is the right default and makes bucket layouts
irreproducible between runs. For a teaching implementation I want the demo's probe counts to be
the same every time, and I want to have named the salting issue rather than tripped over it.

I chose to count tombstones towards the load factor. Without that, a workload that inserts and
deletes the same number of keys forever will fill the table with tombstones, keep the entry count
low, never trigger a resize, and slow to a crawl with every lookup scanning a table-length probe
chain. Counting them means a delete-heavy workload triggers a cleanup rehash at the same
capacity, which is a rehash that costs O(n) and buys back O(1) lookups.

I chose to leave `HashMap` unsynchronised and add `StripedHashMap` beside it. A single global
lock makes a hash map a bottleneck at exactly the moment it becomes useful, and fine-grained
per-bucket locking interacts horribly with resizing — the table you locked a bucket in may not be
the table you end up writing to. Striping sidesteps that by giving each stripe its own
independent table, and it makes the cost explicit: any operation that must observe all stripes
(here, `__len__`) has to take every lock, which is why real implementations return an approximate
size.

## Concurrency and failure modes

The race that makes concurrent hash maps hard is resize. A writer that reads the bucket array,
gets descheduled, and writes after another thread has swapped in a doubled array will write into
a table nobody will ever read again — the update is silently lost. Java's pre-8 `HashMap` could
additionally corrupt a bucket into a cycle under concurrent resize and spin forever on lookup.
`StripedHashMap` avoids the whole class of problem by making each stripe an independent map with
its own lock: a resize inside a stripe happens under that stripe's lock, and no other thread has
a reference to that stripe's table.

`StripedHashMap.__len__` acquires every lock in a fixed index order and releases in reverse.
Fixed ordering is what makes it deadlock-free; a version that took locks in key order, or that
allowed two global operations to interleave, would deadlock. The comment in the code says so
because "I took the locks in a consistent order" is the sentence the interviewer is waiting for.

What still breaks: a key whose `__eq__` and hash disagree — two keys that compare equal but hash
differently — will land in different slots and both be findable, which silently violates the map
contract. A mutable key mutated after insertion is unfindable, because its digest no longer
matches the slot it lives in. Neither is detectable cheaply; the defence is a documented
requirement that keys be immutable, which is why `K` is bound to `Hashable`. And an adversary who
can choose keys can force every one of them into one bucket, turning lookups linear — that is the
hash-flooding attack, and the defence is a salted or keyed hash.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Resize while iterating, and deletion in an open-addressed table — a naive delete leaves a hole that makes later lookups of displaced keys fail.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Buckets, hashing and collision handling exist; get/put/delete work for simple keys.
- Load factor triggers a resize.

### Senior — expected
- Deletion is correct for the chosen collision scheme — tombstones for open addressing, or unlinking for chaining. Silently wrong deletes are the classic failure.
- Resize rehashes everything and is amortized O(1) per operation.
- Custom key objects work via `__hash__`/`__eq__`; equal keys never coexist.
- `pop` with and without a default behaves like the stdlib, including raising when absent.

### Staff — differentiators
- Can state the amortized bound and why doubling gives it.
- Discusses tombstone accumulation degrading probes, and when to compact rather than grow.
- Notices that iteration order is unspecified and refuses to let callers depend on it.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Emptying the slot on delete under open addressing. The table appears to work until a key that
probed past that slot goes missing, and the bug reproduces only for specific insertion orders.
Tombstones are not optional.

Forgetting to rehash on resize. Slot assignment depends on capacity, so entries cannot be copied
across; a resize that preserves slot indices scrambles the map.

Using the raw hash as the slot index without masking to capacity, or masking with a non-power-of
two capacity and a poor low-bit distribution. If capacity is a power of two, only the low bits of
the hash are used, which makes hash quality in the low bits critical — Java's `HashMap` XORs the
high bits down for exactly this reason.

Treating `None` as "absent". A map that cannot store `None` as a value is subtly broken and the
bug shows up in a caller months later; that is what `_MISSING` is for.

Claiming O(1) without mentioning load factor or hash quality. The honest statement is "O(1)
expected under a uniform hash and a bounded load factor, O(n) worst case", and the interviewer is
listening for the qualifier.

Not handling the resize-during-iteration case. Iterating while inserting is undefined here, as it
is in most implementations, and saying so out loud is better than pretending it works.

## Follow-up questions

1. **Why 0.75?** It is the point where expected probe length is still near 1 for chaining and
   memory waste is 25 percent. Open addressing wants something lower, around 0.6 to 0.7, because
   probe length grows roughly as `1/(1-load)` and that curve turns vertical.
2. **What does Java 8 do about long buckets?** Converts a bucket to a red-black tree past eight
   entries, capping the worst case at O(log n) per bucket and blunting hash-flooding attacks.
   That is a change inside `SeparateChaining` only.
3. **Implement Robin Hood hashing.** On insert, if the existing entry's probe distance is shorter
   than the incoming key's, swap them. This equalises probe lengths and dramatically shortens the
   worst case, and it makes deletion by backward-shifting possible, removing tombstones.
4. **How do you resize without a stop-the-world pause?** Incremental rehashing: keep both tables,
   migrate a few buckets on each operation, and have lookups check both until migration finishes.
   Redis does this.
5. **How would you make it fully concurrent rather than striped?** Per-bucket CAS on a linked
   node, with resize coordinated by marking buckets as forwarded — this is essentially Java 8's
   `ConcurrentHashMap`. Much harder, and only worth it above heavy write contention.
6. **What if keys are enormous, like long strings?** Cache the hash on the entry so rehash and
   comparison do not recompute it, and compare hashes before comparing keys.
7. **How do you test this properly?** Differential testing against `dict` with a randomised
   operation stream, plus adversarial hash functions like `poor_hash` here to force the collision
   paths that never occur naturally.
8. **When would you not use a hash map?** When you need ordered iteration or range queries — a
   balanced tree or skip list gives O(log n) with order — or when keys are small dense integers,
   where a plain array beats every hash map.

## Complexity

Lookup, insert and delete are O(1) expected and O(n) worst case. Under chaining, the expected
probe length is `1 + load/2`; under linear probing it is roughly `(1 + 1/(1-load)^2)/2` for
inserts, which is why the threshold matters so much more there. Resize is O(n) and doubling makes
it amortised O(1) per insert: n inserts trigger rehashes totalling `n + n/2 + n/4 + ... < 2n`
work. Iteration is O(capacity + size) for chaining and O(capacity) for open addressing, so a
sparse table is slow to iterate — that is one more argument for shrinking. Space is O(capacity)
plus O(size) entry objects for chaining, and exactly two arrays of capacity for open addressing.
`StripedHashMap` adds O(stripes) locks and makes `__len__` O(stripes) lock acquisitions.

## Run it

```bash
python3 problems/hashmap/solution.py
```

The demo exercises the dict-like API, prints the capacity ladder as the table doubles from 8 to
512 and shrinks again, runs a deliberately terrible hash function through both collision
strategies to show correctness surviving where performance does not, walks a tombstone through
delete and re-insert, and finishes with eight threads writing across eight stripes.
