# Extensions — Multi-Level Cache

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Per-key write routing *(SDE-1)*

**Ask.** One write policy for the whole cache does not match the traffic. The nightly bulk
import should go *around* the cache — nobody reads those rows and filling three tiers with them
evicts the working set. Session scratch data should be write-*back*, because it is cheap to
regenerate and nobody wants to pay origin latency for it. Everything else stays
write-*through*. Let the key decide.

**Requirements.**
1. A `WritePolicy` that dispatches to one of the three existing policies based on a predicate
   over the key, with a default.
2. `MultiLevelCache` must not change.
3. Prove the routing: a bulk key updates the origin and pollutes no tier; a session key is dirty
   in L1 only; a normal key is in the origin and in every tier the instant `put` returns.
4. Route the eviction hook as well, and show it working — a dirty session record falling off the
   bottom of L3 must still reach the origin.

**Contract delta.** None. `put` still guarantees the value is visible to `get` immediately, and
still does not promise the origin has it. What was a per-cache property is now a per-key one,
which is exactly what the existing wording already allows.

**Why this tier.** `WritePolicy` is already the seam and the whole extension is a decorator over
three classes that already exist. The one thing that makes it more than boilerplate is the
second method: forward `write` but forget `on_final_eviction` and the cache silently loses
acknowledged writes.

Solution: [`extension_1_write_routing.py`](extension_1_write_routing.py)

## Extension 2 — Single-flight origin loads *(Senior)*

**Ask.** Look at where the hierarchy lock is held: across `store.load`. Every reader on the box,
for every key, serialises behind whichever thread is currently waiting on a 200 ms origin call.
That is not cache protection, it is a global stall on every miss. Release the lock around the
origin call — and then deal with the stampede its absence was hiding.

**Requirements.**
1. The tier walk and the promotion stay fully under the hierarchy lock; only the origin call
   happens outside it.
2. N concurrent misses on one key produce exactly one origin load, and every caller gets the
   same value — or the same exception, because an outage must not become a wave of `None`.
3. A `put` that completes while a load is in flight must win. The loader must not install a
   value it read before that write.
4. Prove both properties deterministically, without sleeping on a guessed interval. The test for
   (1) should also be the proof that the lock really was released.

**Contract delta.** `get` still returns the value or `None`, and gains two guarantees: exactly
one origin load per key per in-flight batch, and a read can never install a value older than a
completed write. The price is that one logical `get` may call the origin more than once (bounded
at three attempts, then it returns what it has without caching it), and callers can no longer
assume a `put` issued during a cold read is blocked behind it.

**Why this tier.** It is a new piece of coordination state with its own lifecycle and its own
lock, layered on an existing lock without inverting the order, and the interesting bug — a
loader overwriting a newer write — only exists because of the change you just made.

Solution: [`extension_2_single_flight.py`](extension_2_single_flight.py)

## Extension 3 — Exclusive tiering *(Staff)*

**Ask.** With 2/4/8 slots the hierarchy holds at most 8 distinct keys: L1 and L2 are redundant
copies of part of L3. Make the hierarchy exclusive — each key lives in exactly one tier — so the
effective capacity is the sum of the tiers instead of the largest one. A hit at L2 must remove
the key as it inserts into L1, and the key L1 displaces swaps down into the freed slot.

**Requirements.**
1. A hit below L1 *moves* the record upward rather than copying it.
2. A cold fill and a write populate exactly one tier, and must purge any lower copy first.
3. Measure the gain rather than asserting it: the same cold reads, both hierarchies, distinct
   keys resident and origin loads on a re-read.
4. Nothing may be lost in a swap. Show it under write-back, where the record being moved is the
   only copy of an acknowledged write, and under six threads where a lost key becomes an origin
   load you can count.
5. Say what the change does to per-tier statistics.

**Contract delta.** `get` may now move a key between tiers; the hierarchy guarantees the key is
resident in exactly one tier at any point a caller could observe it, not which one. `fill_all`
no longer means "all" — it means "insert once, uniquely". Effective capacity becomes the sum of
the tier capacities. `flush()` sees each dirty record once instead of up to T times.

**The tension.** Inclusion is not a storage decision — it is what makes the contract's promises
cheap. Promotion is a *copy*, so it is idempotent, cannot fail halfway, and a reader arriving
mid-promotion still sees the key in the old tier. `Record` is shared by reference across tiers,
so clearing the dirty bit after a flush is visible everywhere. Exclusivity breaks the first and
quietly changes the second: a promotion is now a delete followed by an insert, and in between,
the only copy of a possibly-dirty acknowledged write exists in a local variable. A `get` stops
being a read. The resolution taken here is to accept the swap and keep the coarse hierarchy
lock — which under inclusion was a convenience and is now the load-bearing reason the design is
correct — then restate the contract instead of pretending nothing changed. Two things are given
up: per-tier hit rates stop composing (a key changes tier on every read, so L2's hit rate now
measures churn, not coverage), and every read is a write. One thing comes free: the bug this
problem is built on — invalidate clears L1, stale data survives in L2, the next read promotes it
back — becomes structurally impossible, because there is only ever one copy to be stale.

Solution: [`extension_3_exclusive_tiers.py`](extension_3_exclusive_tiers.py)
