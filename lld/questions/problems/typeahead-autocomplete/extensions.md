# Extensions — Typeahead Autocomplete

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Curated boosts *(SDE-1)*

**Ask.** Marketing wants `pytest` pinned above organic traffic for a campaign.

**Requirements.**
1. A curated term outranks organic ones while the campaign is live.
2. **Raw usage counters are not touched.** Calling `record("pytest", 5000)` would let the counter
   carry the lie, and the statistics are the feature store that the ranker, analytics and any
   future model all read. Once inflated, nobody can separate campaign from demand.
3. Boosts are removable, restoring the original order exactly.

**Contract delta.** None. Ranking is already pluggable.

**Why this tier.** It drops into the existing ranker seam.

Solution: [`extension_1_curated_boost.py`](extension_1_curated_boost.py)

## Extension 2 — Trending via a rotating hot window *(Senior)*

**Ask.** An all-time frequency trie cannot surface a breaking query. `python` has half a million
lifetime uses; a term exploding this hour stays buried for weeks.

**Requirements.**
1. Recent usage is weighted far above lifetime usage.
2. Trending decays as the window rotates, without a background thread.
3. Cached suggestions cannot serve a stale trending score.

**Contract delta.** Suggestions for an unchanged prefix may change over time with no intervening write.

**Why this tier.** The subtlety is invalidation: a decayed score goes stale with **no write to
invalidate it**, and caches are keyed on writes.

Solution: [`extension_2_trending_window.py`](extension_2_trending_window.py)

## Extension 3 — Per-request filtering *(Staff)*

**Ask.** The box now sits on a storefront. A suggestion is shown only if the product is in stock in
the shopper's region — which varies per request and cannot be baked into the index.

**Requirements.**
1. Filtering is applied per request against a caller-supplied predicate.
2. State what recall you can still promise.
3. Bound the work per request; do not walk the entire subtree.

**The tension.** Product's ask, verbatim: *"if there is a matching in-stock product under what they
typed, show it."* That is a **total recall** promise, and it is incompatible with bounded work — the
only in-stock match may be the ten-thousandth node under the prefix. Pick the bound, state the
weaker guarantee honestly, and make the truncation observable rather than silent.

Solution: [`extension_3_filtered_suggestions.py`](extension_3_filtered_suggestions.py)
