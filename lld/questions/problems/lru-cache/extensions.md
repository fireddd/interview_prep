# Extensions — LRU Cache

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Scan-resistant Segmented LRU *(SDE-1)*

**Ask.** A nightly backfill job reads a million rows once each. Every morning the cache wakes up
with a 4% hit rate because that single pass swept the entire working set out the back. Product
wants the cache to stop letting one-hit wonders evict keys that are read constantly. Give new
keys a probationary slot and only let a key into the "real" cache once it has been read a second
time.

**Requirements.**
1. Split the tracked keys into a *probation* segment and a *protected* segment; new keys always
   enter probation.
2. A key is promoted to protected on its second touch (i.e. its first `note_access`).
3. The protected segment has its own capacity. When it overflows, the coldest protected key is
   **demoted to probation, not evicted** — it is still resident and still readable.
4. Victims come from probation first; protected keys only die once probation is empty.
5. Every operation stays O(1). Read the policy's own recency order; do not scan.
6. `LRUCache` must not be edited.

**Contract delta.** None. `get`, `put`, `delete` and `keys` behave exactly as documented. Only
*which* key is chosen as the victim changes, and the contract never named that key beyond "least
recently used" — which SLRU still honours, one segment at a time.

**Why this tier.** `EvictionPolicy` is the seam and it is already the right shape. The interesting
constraint is that the segments should be built by composing two `LRUPolicy` instances rather than
importing `_LinkedList` and `_Node`; if you reach for the private plumbing, the seam is not being
used, it is being bypassed.

Solution: [`extension_1_segmented_lru.py`](extension_1_segmented_lru.py)

## Extension 2 — Read-through loading with stampede protection *(Senior)*

**Ask.** The cache sits in front of a database. When a hot key expires at 09:00, four hundred
request threads miss simultaneously and all four hundred issue the same query; the database
briefly falls over. Add `get_or_load(key, loader)` so that one thread refills and the rest wait
for it. While you are there: a key that genuinely does not exist in the database currently misses
forever, so cache that fact too — briefly.

**Requirements.**
1. `get_or_load(key, loader)` returns the cached value if live, otherwise loads and caches it.
2. For a given key, at most one loader call is in flight at a time; concurrent callers block on
   it and receive its result.
3. The loader runs with **no cache lock held**. A slow query must not stall unrelated keys.
4. If the loader raises, every waiter sees that exception, the in-flight marker is torn down, and
   the key is immediately loadable again. A transient failure must not become permanent.
5. A loader returning "not found" is cached as a distinct negative entry with its own
   `negative_ttl`, separate from the normal TTL. It must not be confused with a stored `None`.
6. Statistics stay honest: coalesced waiters must not be counted as cache hits they did not have.

**Contract delta.** Additive. Everything `LRUCache` promises still holds. The new method adds one
guarantee — *at most one loader call per key is in flight at a time, and all concurrent callers
see its outcome* — and explicitly declines a stronger one: the loader may run again after the
value is evicted, so this is not memoisation.

**Why this tier.** New state (the in-flight table) that spans a window in which no lock is held,
plus a lifecycle with three exits: success, negative, exception. The atomicity question is exactly
where the critical section ends — *electing* the loader is inside it, *running* the loader is not
— and the poison-pill case is the one most candidates ship broken.

Solution: [`extension_2_loading_cache.py`](extension_2_loading_cache.py)

## Extension 3 — Byte budget instead of entry count *(Staff)*

**Ask.** The cache holds rendered HTML fragments ranging from 200 bytes to 3 MB. `LRUCache(10_000)`
is therefore a memory ceiling somewhere between 2 MB and 30 GB, which is not a ceiling. Bound the
cache by total bytes, measured by a caller-supplied sizer.

**Requirements.**
1. `max_bytes` is the binding ceiling; entry capacity may remain as a secondary limit.
2. After any completed call, total tracked bytes never exceed `max_bytes`.
3. A single `put` may need to evict several entries, or none. Return the victims.
4. A value larger than the entire budget must be handled deliberately — decide and state whether
   it is admitted, rejected, or silently dropped, and what the cache looks like afterwards.
5. Byte accounting must stay exact across all four ways an entry can leave: overwrite, byte
   pressure, entry-capacity eviction, and lazy TTL expiry on read.
6. `EvictionPolicy` is documented as value-blind. Decide whether to widen it, and justify it.
7. The accounting must hold under concurrent writers.

**Contract delta.**
- `put` returns `list[K]` rather than `None`, and evicts **zero or more** entries, not exactly one.
- `put` raises `ValueTooLargeError` when `sizer(value) > max_bytes`, leaving the cache untouched.
- `byte_size <= max_bytes` becomes the headline invariant; entry count becomes secondary.
- `purge_expired` remains an optimisation for the caller — the write path now calls it — but its
  documented irrelevance to correctness no longer holds in general, only for reads.

**The tension.** Two written guarantees break at once, and the second is the interesting one.

`put` promises "at capacity, **exactly one** least-recently-used entry is evicted". Under a byte
budget that is unsatisfiable in both directions, so it is renegotiated to zero-or-many, and an
oversized value is *rejected* rather than allowed to empty a warm cache and still fail.

`purge_expired` promises "**nothing** about correctness — lazy expiry on read already guarantees
that. Calling it never changes what any subsequent `get` returns." That is true only while
capacity counts entries and only reads observe expiry. Once bytes are the ceiling, an
expired-but-unswept entry still spends its bytes, so whether the sweep has run decides whether the
next write is admitted and which *live* keys it destroys. Writes have become observers of expiry,
and a note that was a footnote is now load-bearing.

The resolution is to fold the sweep into the write path: before evicting anything live, `put`
reclaims the dead. The new guarantee — *a live entry is only evicted when the budget cannot be met
by reclaiming dead ones* — restores what the original note was really protecting, that
`purge_expired` is never an obligation on the caller. The price is that an overflowing `put` is
amortised O(n) rather than O(1); a deadline-ordered heap buys back O(log n) and is the next move
if overflow writes are common rather than occasional. The solution file ships a
`sweep_on_pressure=False` switch purely so the demo can evict a live key while 400 bytes of
expired data sit next to it, which is what the unresolved version does.

Solution: [`extension_3_byte_budget.py`](extension_3_byte_budget.py)
