# Typeahead Autocomplete

> Return the best five completions for a partial query on every keystroke, in single-digit
> milliseconds, from a vocabulary that keeps changing.

**Archetype:** Catalog & Search · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/typeahead-autocomplete)

## Problem


A search box fires a request on every character the user types. By the time someone has typed
`pyt` you have already served three requests, and each one has a latency budget measured in
milliseconds because the suggestion list has to redraw before the next keypress lands. The
vocabulary is not a fixed dictionary either — it is derived from what people actually search for,
so terms are added and re-weighted continuously as traffic arrives.

The naive design is a trie: walk the prefix, then do a depth-first scan of everything below it and
take the top five. That works and it is too slow, because the branch factor under a one-character
prefix like `p` is the entire vocabulary starting with `p`. The insight that makes typeahead a
real design problem is that the answer for every prefix can be precomputed and stored on the node
for that prefix. A keystroke then costs a pointer walk of length equal to the prefix and a list
slice. You have traded write cost for read cost, which is the correct trade when reads outnumber
writes by orders of magnitude.

That single decision opens the interesting follow-ups. What happens when a term's popularity
changes — how many cached lists have to be rewritten? What do you show when the user has a typo,
and the exact prefix has no completions at all? And what is "best," given that raw frequency
surfaces terms that were popular last month and recency alone surfaces noise? Those three
questions are what the interviewer is actually there for.

## Requirements


### Functional

1. Record a usage of a term with a weight, creating it in the vocabulary if it is new.
2. Return the top K completions for a prefix, ordered best-first, in time proportional to the
   prefix length rather than the size of the subtree.
3. Maintain the top-K answer on every node along a term's path, so any prefix of that term is
   answerable directly from cache.
4. Re-rank correctly when a term's popularity changes: a surge must reorder every ancestor's
   cached list.
5. Fall back to bounded edit-distance matching when exact prefix matching returns fewer than K
   hits, so typos and thin prefixes still produce suggestions.
6. Rank fuzzy hits below exact hits, with a penalty that grows with edit distance.
7. Support swapping the ranking policy at runtime (frequency, recency-weighted) and rebuilding the
   caches without losing the raw usage statistics.
8. Reject malformed terms — empty strings and multi-token input — with a specific error.

### Non-functional

Reads dominate writes by a wide margin, so read latency is the metric that matters and write
amplification is an acceptable price. The whole structure is in memory. Suggestions must be
deterministic — the same statistics and the same ranker produce the same ordering, with ties
broken by term so the list does not shuffle between keystrokes. Thread safety is required: request
threads read the caches while an ingestion thread mutates them. Time enters the design through
recency scoring, so the clock is injected rather than called inline.

### Out of scope

Multi-word and phrase completion (this indexes single tokens). Personalisation per user, and the
session context that makes it work. Spell correction as a product feature, as opposed to the
one-edit fallback here. Persistence and cold-start rebuild from a query log. Sharding by prefix
across machines, and the fan-out-and-merge that follows from it.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `record(term: str, weight: int = 1) -> Suggestion`
The write path, and the only one that costs more than a pointer walk.
- **Caller must** pass a single token. The term is stripped and lower-cased first, so `" Jazz "`
  and `"jazz"` are the same term — normalisation is the service's job, not the caller's.
- **Guarantees** that when it returns, **every prefix of the term** answers with the new ordering,
  not just the term's own node. Recording an existing term is a re-weight, and a re-weight is
  exactly as expensive as an insert: it is not a cheap counter bump.
- **Guarantees** read-modify-write atomicity: concurrent `record("jazz")` from two threads yields
  a count of two, and no `suggest` ever observes a bumped count against a stale cached order.
- **Raises** `InvalidTermError` for an empty string or anything containing whitespace, before any
  state is touched. Multi-word input is rejected rather than silently split, because this index is
  single-token and a silent split would fabricate vocabulary.

### `suggest(prefix: str, limit: int | None = None) -> list[Suggestion]`
The hot path. Prefix is normalised the same way as `record`.
- **Guarantees** cost proportional to `len(prefix)`, **independent of how many terms share that
  prefix**. A one-character prefix is not more expensive than a ten-character one. This is the
  entire product requirement, and it is the one guarantee a caller builds a UI around.
- **Guarantees** a deterministic order for identical statistics and ranker, ties broken by term, so
  the list does not visibly reshuffle between two keystrokes that produce the same prefix.
- **Guarantees** exact prefix matches come first; anything beyond them is a near miss carrying a
  non-zero `edits` on the `Suggestion`, scored down so a correction rarely outranks something the
  user literally typed. The caller can therefore render the two tiers differently without a
  second call — `edits` is on the result for exactly that reason.
- **Never raises.** An unknown prefix with no near miss returns `[]`, which is a normal answer.
- **Capacity is not elastic.** Asking for a `limit` above the service's configured cache size `K`
  cannot be satisfied from the caches, so the shortfall is filled from the fuzzy path rather than
  by a deeper scan. `K` is a capacity decision made at construction, not per request.
- Returns a fresh list of immutable values; holding it is safe, but it is a **snapshot** and is
  stale the moment a concurrent `record` lands.

### `set_ranker(ranker) -> None`
A **control-plane** operation, not a request-path one. Documented as expensive and meant it:
it rebuilds every cached list in the vocabulary and blocks all reads for the duration.
- **Guarantees** raw usage statistics survive the swap untouched — only derived scores change. A
  caller can swap back and get the previous ordering exactly.

### Read-only views
`stats_for(term)` and `vocabulary_size`. `stats_for` returns `None` for an unknown term rather than
raising. Note it hands back the **live** stats record, not a copy: read it, do not mutate it —
mutating it changes scores without refreshing any cache, which is precisely the inconsistency the
lock exists to prevent.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
