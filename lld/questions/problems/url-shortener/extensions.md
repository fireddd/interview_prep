# Extensions — URL Shortener

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Codes you can read down a phone line *(SDE-1)*

**Ask.** Support keeps taking calls where `sho.rt/l1I0O5` was typed as `sho.rt/1lI0Os` — base62
contains several glyph groups that are identical in most fonts. And marketing found a code folding
to a word they will not put on a billboard.

**Requirements.**
1. Confusable glyphs are excluded from the alphabet.
2. Generated codes are screened against a blocklist.
3. Existing codes keep resolving — this changes generation, not lookup.

**Contract delta.** None. `resolve` is unaffected; only newly minted codes differ.

**Why this tier.** Code generation is already a strategy.

Solution: [`extension_1_readable_codes.py`](extension_1_readable_codes.py)

## Extension 2 — Reaping expired links without scanning *(Senior)*

**Ask.** Expiry is lazy: `resolve` notices a dead link and deletes it. Correct, and not enough — a
promo link nobody clicks again is never resolved, so it is never reaped.

**Requirements.**
1. Expired links are reclaimed without scanning the table.
2. Codes return to circulation.
3. Owner idempotency entries are released too.

**Contract delta.** `stats` for a long-dead code may now report not-found where it previously
reported stale numbers.

**Why this tier.** The part that actually bites is third-order: the dead entry keeps the owner's
idempotency record alive, so dashboards keep counting it.

Solution: [`extension_2_expiry_sweep.py`](extension_2_expiry_sweep.py)

## Extension 3 — Unique visitors *(Staff)*

**Ask.** "1.2 million clicks" is the number nobody trusts — one person refreshing is two hundred
clicks. Report unique visitors, per day, per week, and for the whole campaign.

**Requirements.**
1. Uniques for arbitrary, overlapping periods.
2. Memory must not grow with visitor count.
3. State the error bound.

**The tension.** Exact uniques require remembering every visitor, which is unbounded memory and,
for a link served billions of times, not something you can hold. Exactness is not available —
so the deliverable is a stated approximation with a defended error bound, and a clear line about
which reported numbers are exact and which are estimates.

Solution: [`extension_3_unique_visitors.py`](extension_3_unique_visitors.py)
