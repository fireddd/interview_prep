# Extensions — LFU Cache

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — An exact doorkeeper *(SDE-1)*

**Ask.** The doorkeeper decides what gets into the cache at all, and right now it is guessing:
`TinyLFUAdmission` compresses the entire key space into 4×256 counters, so two unrelated keys
can share a slot. Before anyone trusts it in production, they want to see the same workload
judged by a doorkeeper that keeps an exact count per key, and a straight comparison of what the
approximation actually costs.

**Requirements.**
1. Implement `AdmissionPolicy` with an exact per-key counter and the same admission rule as
   `TinyLFUAdmission` (ties go to the incumbent, resident scored on the better of its cached
   frequency and its history).
2. Replay one identical trace through two caches, one per policy, and report what each kept.
3. Demonstrate the count-min sketch's one-sided error: its estimate is never *below* the true
   count. Say which direction a doorkeeper can afford to be wrong in, and why.
4. Show the memory trade in numbers, not adjectives.

**Contract delta.** None. `AdmissionPolicy` is the seam, `put` still returns `False` for a
refused newcomer, and `LFUCache` is untouched. If you found yourself editing the cache, the
Strategy seam was not being used.

**Why this tier.** It drops straight into the `admission=` constructor parameter — the same
shape as writing a new `FeeStrategy` — while teaching the property the sketch actually
guarantees.

Solution: [`extension_1_exact_doorkeeper.py`](extension_1_exact_doorkeeper.py)

## Extension 2 — A W-TinyLFU admission window *(Senior)*

**Ask.** Support has a complaint: brand-new keys are being dropped outright. `put` returns
`False`, the value never lands, and the key only gets in after it has been *missed* several
times — which for a fresh product page means several slow origin reads before the cache will
help at all. Add the standard fix: a small probation window in front of the main cache that
admits everything, so the doorkeeper only judges a key once it has a request history.

**Requirements.**
1. A small LRU window (a fraction of the main capacity) that admits every newcomer
   unconditionally and serves reads out of it.
2. A key falling off the window is offered to the main cache, where the existing doorkeeper
   decides. Nothing else changes about main-cache eviction order.
3. Requests served by the window must still be recorded in the admission policy — otherwise
   every key leaves probation with an empty history and the window starves what it protects.
4. The window removal and the main-cache offer must be atomic: prove that
   `window_evictions == promoted + rejected` holds, including under threads.
5. Scan resistance must survive. A 20-key one-hit-wonder scan must still not dislodge a hot key.

**Contract delta.** Real, and worth stating before you build it. `put` now returns `True` for
every newcomer — it means "stored and servable", not "admitted to the main cache". The `False`
return survives only for a *displaced* window key, so it is now about a key the caller did not
name. `frequency(key)` reads 0 while a key is on probation, because the main cache has genuinely
never seen it; window residency is reported separately.

**Why this tier.** It adds a second store with its own eviction discipline, a new lifecycle
stage (probation → admitted → gone), and a hand-off between two structures that is a lost-key
bug if it is not atomic.

Solution: [`extension_2_window_admission.py`](extension_2_window_admission.py)

## Extension 3 — Weighted access *(Staff)*

**Ask.** Not every access is worth the same. A point lookup is one use; a 10-row range scan over
a key is worth ten; the nightly integrity sweep should be worth nothing at all. Give `get` and
`put` a `weight`, so callers can say how much a use was worth.

**Requirements.**
1. `get(key, weight=w)` and `put(key, value, weight=w)`, defaulting to 1 so every existing call
   site keeps its meaning.
2. `get`, `put` and eviction stay O(1) — with the constant written down, not hand-waved.
3. State precisely what eviction now guarantees, and assert that guarantee holds under a
   randomised weighted workload.
4. `age()` must still preserve relative order.
5. Prove the bound is independent of `n`: the same worst-case work at 50 entries and at 500.

**Contract delta.** Eviction no longer removes *the* least-used key; it removes one whose usage
credit is within a factor of two of the minimum, ties broken by insertion order. `frequency(key)`
returns the log2 band rather than the access count, and `credit(key)` is added for the exact
figure. `snapshot()` is keyed by band.

**The tension.** The O(1) claim rests on one sentence in the README: the `_min_freq` pointer is
only correct because counters increase by *exactly one*, so an emptied minimum bucket means the
new minimum is exactly `_min_freq + 1`. A weighted bump jumps buckets, and that argument
collapses. The three exits: recompute `min(self._buckets)` and lose the O(1) bound on a skewed
workload; apply weight `w` as `w` separate +1 bumps and make the cheapest signal in the system
the most expensive call; or quantise. The extension quantises — buckets are keyed on
`credit.bit_length()`, so there are at most 64 live bands whatever the traffic, and repairing the
pointer by scanning upward is bounded by a constant that does not depend on cache size. The
defence is that exact frequency was never on offer anyway: `age()` halves counters and the
doorkeeper is a sketch that openly overcounts. What the cache needs is a total order that is
right about *magnitude*, and that is what a band gives — with the error bounded, stated, and
asserted rather than discovered later.

Solution: [`extension_3_weighted_access.py`](extension_3_weighted_access.py)
