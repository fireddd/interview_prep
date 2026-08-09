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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Suggestion` | Immutable result: term, score, and the edit distance that produced it. |
| `TermStats` | Raw usage for one term — count and last-seen timestamp. The only input a ranker sees. |
| `Ranker` | Scoring strategy interface: turn `TermStats` plus the current time into a score. |
| `FrequencyRanker` | Pure popularity. |
| `RecencyWeightedRanker` | Count decayed exponentially by age, with a configurable half-life. |
| `TrieNode` | One character of prefix space: children, terminal flag, and its own cached top-K list. |
| `Trie` | Owns the root, the prefix walk, path creation, and refreshing caches along a path. |
| `FuzzyMatcher` | Bounded edit-distance search that returns prefix *nodes* within budget, so their caches can be reused. |
| `AutocompleteService` | Public API: `record`, `suggest`, `set_ranker`. Owns the lock and the stats map. |
| `AutocompleteError` | Base exception; `InvalidTermError` specialises it. |
| `FakeClock` | Test double for the injected clock, so recency decay is exercised without sleeping. |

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

## Design evolution

### V1 — a dict of counts, filtered on read

`{term: count}`; `suggest` filters on `str.startswith`, sorts by count, returns the first K.

**What breaks.** Every keystroke costs O(vocabulary). At two million terms that is a full scan per
character typed against a budget of tens of milliseconds — and the shortest prefix, `j`, is both the
most commonly typed and the most expensive to answer.

### V2 — a trie, walked then descended

`TrieNode` per character. `suggest` walks `len(prefix)` nodes, then depth-first-searches the subtree
collecting terminals and sorts them.

**What breaks.** The cost only moved. `a` roots a subtree holding most of the vocabulary, so the DFS
visits millions of nodes to return ten. The contract needs cost proportional to `len(prefix)` and
independent of how many terms share it, which no read-time traversal gives.

### V3 — top-K materialised at every node

`TrieNode.top` caches the best K terms under that prefix, so `suggest` is a walk plus a slice.
`record` pays: `_paths` remembers the term's node path and `Trie.refresh` merges the new score into
every ancestor.

**What breaks.** Coverage. A user who types `jaz` against a vocabulary holding `jazz` gets an empty
box, as does any prefix with fewer than K exact hits, and the obvious fix — edit distance over every
term — reintroduces the O(vocabulary) scan V2 removed. A cached list also has a ranking baked in, so
switching from popularity to recency makes every one of them wrong.

### V4 — a fallback chain that reuses the cache

`FuzzyMatcher.search` returns *nodes* and stops at the first inside the edit budget, so the
expensive path borrows the cheap path's precomputation; hits are scored by `1 + edits` and carry
`edits` so the UI can tier them. Raw `TermStats` live apart from derived scores, so `set_ranker`
rebuilds caches without touching the truth.

**What it costs.** A write is O(len(term) × K log K) — re-recording a term is a full re-weight, not
a counter bump. `_paths` is a second structure tracking the trie, and the first thing that would
leak if deletion were added. Recency scores are cached at write time and go stale silently.

## Design patterns

**Strategy** appears as `Ranker`. `FrequencyRanker` and `RecencyWeightedRanker` implement the same
one-method interface, and `AutocompleteService` holds one by injection. The demo swaps them on a
live service and the suggestion order changes while the underlying counts do not — which is the
whole argument for keeping raw statistics and derived scores in separate places. A CTR-weighted or
personalised ranker is one more class.

**Caching as a first-class structural decision** is the pattern that actually defines this
problem, even though it does not have a Gang of Four name. `TrieNode.top` is a materialised view
of a query ("best K terms under this prefix") stored at the node that answers it. `Trie.refresh`
is the incremental view maintenance: on a write it walks the term's path and merges the new score
into each ancestor's list. Everything else in the design follows from that choice.

**Fallback chain** governs `suggest`. Exact prefix lookup runs first; only if it returns fewer than
the requested number of hits does the fuzzy matcher run, and its results are appended with an edit
penalty rather than merged as equals. Structuring it as an ordered chain rather than an if-else
means a third tier — synonym expansion, or a category fallback — is an insertion, not a rewrite.

**Reuse of the cache by the fuzzy path** is worth calling out separately. `FuzzyMatcher.search`
returns nodes, not terms, and stops descending the moment a node's prefix is within the edit
budget. That node's `top` list already summarises its subtree, so the expensive path borrows the
cheap path's precomputation instead of scanning.

## Key decisions and trade-offs

I chose to materialise top-K at every node over computing it on read because the read/write ratio
in a search box is enormous — every user types many prefixes and only occasionally contributes a
new query. The cost is write amplification: recording one usage touches `len(term)` nodes and
re-sorts a K-element list at each, so a write is O(len(term) times K log K). I would flip if the
vocabulary were being bulk-loaded continuously — a write-heavy ingest makes the amplification
dominate, and the standard answer there is to rebuild the caches in a background pass rather than
maintaining them synchronously.

I chose to store the whole path per term in `_paths` rather than re-walking the trie on every
update. It costs O(total characters) memory and turns the refresh into a straight iteration over a
list. The trade-off is that the paths dictionary is a second structure that must stay consistent
with the trie; if deletion were supported it would be the thing most likely to leak. Since terms
are only ever added and re-weighted here, the simplicity wins.

I chose to have `FuzzyMatcher` return nodes and stop at the first node within budget, rather than
returning terms. This is what keeps fuzzy matching affordable: an accepted node hands back its
cached top-K, so the fuzzy path never scans a subtree either. The trade-off is a mild loss of
precision — a deeper node might match at a lower edit distance than the ancestor that accepted
first, and the code will report the ancestor's distance. For a suggestion list, that is a
cosmetic ranking difference; for a spell corrector it would not be acceptable.

I chose an edit-distance penalty of dividing the score by `1 + edits`, rather than a fixed
demotion or a separate ranked section in the UI. It keeps everything in one comparable list and
guarantees that a very popular term two edits away can still beat an unpopular exact match. That
is a product judgement as much as an engineering one, and I would want to A/B test it; the reason
it is one line in `_fuzzy_fill` is so that testing it costs nothing.

I chose to rebuild every cache on `set_ranker` rather than lazily invalidating. Rebuilding is
O(vocabulary times term length) and would be unacceptable per request, which is exactly why the
method is documented as a control-plane action rather than something a request handler calls. The
alternative — versioned caches with lazy recomputation — adds a version check to the hot read
path to optimise an operation that happens once a deploy.

## Concurrency and failure modes

The shared mutable state is the node caches, the stats map and the paths map. One `RLock` guards
all three. The race that matters is a reader slicing `node.top` while `refresh` is rebuilding it.
`refresh` builds a fresh list and rebinds the attribute rather than mutating in place, so on
CPython a reader would see either the old list or the new one — but relying on that is relying on
an implementation detail of the interpreter, so `suggest` takes the lock and copies the slice
anyway. The correctness argument should not depend on the GIL.

The second race is the read-modify-write in `record`: two threads recording the same term must
not both read `count` and both write `count + 1`. The lock covers the whole method, so the
increment, the rescore and the path refresh are one atomic unit. That also means a `suggest`
never observes a term whose count has been bumped but whose caches have not been updated, which
would be a visible inconsistency between the score returned and the ordering.

What still breaks. The lock is global to the service, so a burst of writes serialises reads —
under real load this becomes the bottleneck and the fix is either sharding the trie by first
character with a lock per shard, or the copy-on-write approach where writes accumulate into a
shadow trie that is published by an atomic swap. Recency scores go stale silently: a score
computed at record time is cached, so a term that was fresh an hour ago keeps its high cached
score until something touches its path again. Correcting that means either periodic rebuilds or
recomputing decay at read time, which puts arithmetic back on the hot path. And `set_ranker` is
not atomic with respect to readers in a useful sense — it holds the lock throughout, so it blocks
every request for the duration of a full rebuild, which is fine at demo scale and unacceptable at
production vocabulary size.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** A term that already exists surges in popularity. Its own node reorders; the cached top-K on `p`, `py` and `pyt` do not, so the surging term is invisible at every prefix a user would actually type. Insert-only demos never expose this, because insertion builds the path as a side effect.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A trie answers prefix queries, and `suggest` returns terms ordered by some score rather than in trie order.
- Terms and their usage statistics are objects with counts and timestamps, not a `dict[str, int]` threaded through every method.

### Senior — expected
- Top-K is materialised on **every** node of a term's path, and a re-weight refreshes all of them — not only the terminal node.
- Raw statistics and derived scores live in separate places, so the ranking policy can be swapped without losing history.
- Ties break on the term itself, so the list does not reshuffle between two keystrokes that resolve to the same prefix.
- The fuzzy fallback is gated on the exact path returning fewer than K, and its results carry an edit penalty rather than being merged as equals.

### Staff — differentiators
- States the write amplification out loud — one usage touches `len(term)` nodes — and says at what ingest rate that flips the decision to background rebuilds.
- Notices that a cached recency score goes stale without any write to invalidate it, and names the choice: periodic rebuild versus arithmetic on the read path.
- Says why the fuzzy matcher should return prefix *nodes* rather than terms: the expensive path borrows the cheap path's precomputation instead of scanning a subtree.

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
| 6 | API hygiene | ×1 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Doing a DFS under the prefix node on every keystroke. It is the first thing everyone writes and it
is the thing the problem exists to make you avoid. The tell is that latency degrades as the prefix
gets *shorter*, which is backwards from what a user expects.

Caching top-K only at leaf or terminal nodes. The cache is only useful on the node the prefix walk
lands on, which is usually an interior node with no terminal flag at all. Every node on the path
needs its own list.

Forgetting to refresh ancestors when a term is re-weighted. Insertion updates the path naturally;
a popularity bump often does not, and the bug is invisible until a term surges and the suggestions
do not move. The demo asserts precisely this.

Mixing the fuzzy results into the exact results without a penalty, so a typo correction outranks
something the user literally typed the prefix of. The `edits` field on `Suggestion` exists so this
is visible in the output rather than buried in a score.

Running fuzzy matching unconditionally. It is orders of magnitude more expensive than the cached
lookup, and for the overwhelming majority of keystrokes the exact path already returns a full
list. Gating it on "fewer than K exact hits" is what makes it affordable.

Conflating raw counts with scores. If you store the score and throw away the count, you cannot
change the ranking policy without losing history. `TermStats` holds facts; `Ranker` produces
opinions.

Ignoring the write amplification entirely. A candidate who proposes per-node caching and cannot
state its write cost has not finished the trade-off.

## Follow-up questions

1. **How do you support multi-word completion, like "cheap flights to boston"?** Index n-grams or
   whole query strings as single trie keys rather than tokens, and accept the vocabulary blow-up;
   alternatively keep the token trie and add a phrase layer that joins completions. The first is
   what production typeahead systems actually do, because query strings repeat heavily.
2. **How would you personalise suggestions?** Keep the global trie as the candidate generator and
   add a per-user re-ranking pass over the K it returns, blending a user-level frequency signal.
   Personalising the trie itself does not scale — you would be building one trie per user.
3. **How do you shard this across machines?** By prefix: route on the first one or two characters,
   so a request touches exactly one shard and no fan-out is needed. The cost is hot shards for
   common first letters, mitigated by splitting those further.
4. **How do you keep suggestions fresh without rebuilding constantly?** Two tries: a large batch
   trie rebuilt offline from the query log, and a small hot trie of recent queries updated live.
   Merge the two top-K lists at read time. This is also how you handle trending terms.
5. **What if K needs to vary per request?** Cache at the largest K you will ever serve and slice
   down. Caching at K = 5 and being asked for 10 means falling back to a subtree scan, so the
   cache size is a capacity decision made once.
6. **How would you avoid the write amplification on a very hot term?** Debounce it: accumulate
   counts in a side map and only refresh the path when the score has moved enough to plausibly
   change an ordering. This trades a bounded staleness for a large reduction in cache churn.
7. **How would you handle deletion — a term that must never be suggested again?** A blocklist
   filter applied to results is the cheap correct answer, because physically removing a term means
   recomputing every ancestor's top-K from a subtree scan. For compliance deletions you do both.
8. **Why not a ternary search tree or a DAWG?** A DAWG shares suffixes and cuts memory
   substantially for a fixed dictionary, but it makes per-node top-K caching meaningless, since a
   shared node no longer corresponds to a single prefix. That conflict is the reason production
   typeahead uses tries with caches rather than the more memory-efficient structure.

## Complexity

Let `p` be the prefix length, `L` a term's length, `K` the cache size, `V` the vocabulary, and
`E` the edit budget.

`suggest` on the exact path is O(p + K): a pointer walk plus a slice. This is the number the whole
design exists to produce, and note that it is independent of how many terms share the prefix.
`record` is O(L times K log K) — one merge and re-sort per node on the path. `set_ranker` is
O(V times L times K log K) because it rebuilds every cache, which is why it is not a request-path
operation.

The fuzzy path is the expensive one: worst case it visits every node whose DP row minimum is
within `E`, which is bounded by the trie size but in practice pruned hard by the row minimum
check, and it terminates at the shallowest accepted node rather than descending. Each visited node
costs O(p) for the DP row.

Space is O(total characters in the vocabulary) for the trie itself, plus O(nodes times K) for the
caches — the caches are the dominant term and the price paid for the read latency. The `_paths`
map adds another O(total characters) in node references.

## Run it

```bash
python3 problems/typeahead-autocomplete/solution.py
```

The demo seeds eight terms with realistic traffic weights, shows the same top-3 answered from four
different prefix nodes, and inspects a node directly to prove the answer is materialised rather
than computed. It then drives a popularity surge and asserts the cached order flips, corrects the
typo `jazs` to `jazz` through the bounded fuzzy path, tops up a thin prefix with penalised fuzzy
hits, returns empty for a prefix with no near miss, rejects a malformed term, and finally swaps
the ranker on a fake clock advanced by six half-lives so a stale popular term loses to a fresh
unpopular one.
