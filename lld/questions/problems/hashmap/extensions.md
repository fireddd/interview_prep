# Extensions — HashMap

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Digest cache for expensive keys *(SDE-1)*

**Ask.** Our keys are long strings — canonicalised URLs, serialised composite keys, session
blobs. Profiling says we spend most of the map's time hashing, not probing, and it gets worse
every time the table grows because a rehash re-digests every surviving key. Make the map stop
computing the same digest over and over.

**Requirements.**
1. A key's digest is computed at most once, however many times the map asks for it.
2. Resizing from 8 slots to 1024 must recompute **zero** digests for entries already present.
3. The cache is bounded. An unbounded memo keeps every key the map has ever seen alive forever,
   including deleted ones.
4. Overflowing the bound must not produce a wrong answer, only a slower one.
5. Works with both collision strategies, and with `get` / `pop` / `setdefault` unchanged.

**Contract delta.** None. `get`, `pop`, `setdefault` and `items()` behave exactly as before; the
map does not know the cache exists.

**Why this tier.** The hash function is already injected as a plain callable (`hash_fn=`), so
this is a decorator around a function — no change to `HashMap`, `CollisionStrategy`, or either
collision plan. Worth asking yourself: why is it not circular to memoise a hash in a `dict`, and
what does the cache silently assume about keys?

Solution: [`extension_1_digest_cache.py`](extension_1_digest_cache.py)

## Extension 2 — Treeified buckets under hash flooding *(Senior)*

**Ask.** A caller can choose our keys — they arrive as form field names on a public endpoint. An
attacker who picks keys that all land in the same slot turns every lookup into a full scan of the
map, and n inserts into O(n²). Chaining "degrades gracefully" only when the hash is accidentally
bad, not when it is chosen to be bad. Do what Java 8 did: promote a pathological bucket to an
ordered structure so probing it is logarithmic.

**Requirements.**
1. A bucket that grows past 8 entries converts to an ordered bin; below 6 it converts back.
2. Conversion in either direction loses nothing: every key still resolves to its value.
3. Keys are `Hashable` and nothing more — you may not require `__lt__` or `Comparable`.
4. A well-distributed workload must never pay for any of this: no conversions, no extra memory.
5. Resizes still work; `len`, iteration and overwrite semantics are unchanged.
6. Report probe counts so the improvement is measured rather than asserted.

**Contract delta.** None the caller may rely on — but note *why* it is none. Within a converted
bin, `items()` yields entries in digest order rather than insertion order. That is legal only
because the contract already says iteration order is unspecified and may change across resizes.

**Why this tier.** The seam is `CollisionStrategy`, but dropping into it is the easy half. The
hard half is that a search tree needs an order and the map's own type bound refuses to supply
one — so you must find an ordering key that always exists, decide what happens when it ties, and
be honest about which attack that does and does not stop.

Solution: [`extension_2_treeified_buckets.py`](extension_2_treeified_buckets.py)

## Extension 3 — Incremental resize *(Staff)*

**Ask.** The map is behind a latency SLO. "Amortised O(1)" is true and useless to us: at 3000
entries one unlucky insert copies 1536 of them while every other caller waits, and that is our
p99.9. Spread the rehash across the operations that caused it — keep both tables and migrate a
few slots at a time, the way Redis does — so no single operation is ambushed by O(n) work.

**Requirements.**
1. No single write copies more than a bounded number of entries, independent of map size.
2. Lookups during a migration are correct and still O(1), checking both tables.
3. `len()` stays exact: a key must live in exactly one table at a time, so a write to a key still
   sitting in the old table has to relocate it rather than clone it.
4. `items()` yields every live key exactly once during a migration.
5. Only one migration may be in flight; state what happens if growth outruns the drain rate.
6. Both collision strategies. Open addressing needs care: a drained slot cannot simply be
   emptied, or keys behind it in a probe chain become unreachable in the old table.
7. Provide a way for a caller to finish the migration deliberately, and say what it costs.

**Contract delta.** `get` / `pop` / `setdefault` / `items()` semantics unchanged and `len()` still
exact. New: `migrating` and `finish_migration()`. Changed: the *amortised* O(1) insert bound
becomes a *worst-case* O(1) bound — strictly stronger, and the only reason to do this. Lookups
gain a constant factor of two during migration, and a map that stops being written to keeps both
tables alive until someone finishes it.

**The tension.** Incremental migration puts the map in two pieces, which collides with both
sentences the contract says about iteration. "Order is unspecified and may change across resizes"
is the promise that makes this legal at all — a map that had promised insertion order could not
ship this. But "the caller must not mutate during iteration" is the one at risk: the obvious
implementation drains on *every* operation, so a plain `get` inside an iteration loop becomes a
mutation and the caller loses any way to obey the rule they were given. The resolution here is to
drive migration **only from `__setitem__` and `__delitem__`** — reads never advance the cursor —
so the existing sentence keeps meaning what it said. The price is a migration that can stall
indefinitely under a read-only workload, paid in ~1.5× memory and a doubled miss cost, with
`finish_migration()` as the caller's explicit escape hatch. Draining on reads would finish sooner
and cost the only iteration guarantee this map has; for a data structure whose iteration
semantics are its most-quoted line, that is not a trade worth making.

Solution: [`extension_3_incremental_resize.py`](extension_3_incremental_resize.py)
