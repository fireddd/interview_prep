# Extensions — Search Index Engine

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

## Extension 1 — Synonym folding *(SDE-1)*

**Ask.** Support says our users search for `js` and get nothing, because every document in the
corpus says `javascript`. Same for `k8s` versus `kubernetes` and `db` versus `database`. We want a
small, editable table of equivalent terms so that any spelling of a concept finds every document
that used any other spelling — without maintaining a second copy of the corpus.

**Requirements.**
1. A configurable table of synonym groups, each with one canonical term and any number of
   variants; terms outside the table must analyse exactly as they do today.
2. The same table must apply at index time and at query time — a variant typed in a query and a
   variant written in a document must land on the same term.
3. Corpus statistics must stay truthful: `doc_length`, `avg_doc_length` and the recorded token
   positions must be exactly what they would have been without the feature.
4. `doc_freq` of the canonical term must reflect every document that used any spelling.

**Contract delta.** None. `add`, `parse` and `search` are untouched; `analyze` — which the
contract exposes so a caller can see what a string becomes — now reports `"js" -> "javascript"`.
Editing the table afterwards is analyzer drift and requires a re-index, exactly as the README
already warns for stop words and stemming.

**Why this tier.** `Analyzer` is a tuple of `TokenFilter`s and the same instance is shared by
`InvertedIndex` and `QueryParser`. This is one new filter and one constructor argument. The only
judgement required is choosing to *fold* (one token in, one token out) rather than *expand* — an
expanding filter would shift every position and inflate every document length.

Solution: [`extension_1_synonym_filter.py`](extension_1_synonym_filter.py)

## Extension 2 — Tombstoned deletes with compaction *(Senior)*

**Ask.** We are moving from a nightly bulk load to a stream, and roughly a fifth of the traffic is
deletes. `delete` currently visits every posting list while holding the lock that every query
needs, so a burst of deletions stalls search. Make deletion cheap, without a searcher ever being
able to see a deleted document.

**Requirements.**
1. `delete` must not walk the term dictionary. It stays atomic and idempotent, and still returns
   `False` for an unknown id.
2. A deleted document must be invisible **immediately** — absent from every query result and from
   `doc_count`, `doc_freq`, `avg_doc_length` and `all_doc_ids` — not after the next purge.
3. A new `compact()` reclaims the space, is safe to run while queries are executing, and leaves
   every visible score and ordering bit-identical to before it ran.
4. `add` of a doc id that was deleted but not yet compacted must not merge the two generations.
   The contract says an update is delete-then-add; make that actually work.
5. Expose how much work is outstanding so a scheduler can decide when to compact.

**Contract delta.** None of the documented guarantees change — only the cost profile. Two new
members appear (`compact()`, `pending_purges`) and one new *liveness* obligation lands on the
operator: nothing is incorrect if compaction never runs, but memory grows with churn.

**Why this tier.** The state is easy; the invariants are not. Filtering must sit inside
`postings()` because `TermQuery` calls it directly, the purge must be one critical section or a
searcher sees a half-removed document, and the delete-then-add case is the one most candidates
miss until it resurrects a document in production.

Solution: [`extension_2_tombstone_deletes.py`](extension_2_tombstone_deletes.py)

## Extension 3 — Stable pagination over a live index *(Staff)*

**Ask.** The results page shows ten hits at a time with a "next" button. Users report seeing the
same document twice, and editors report documents that never appear on any page. The index is
written continuously and the product also wants results to be fresh. Decide what we can promise
and build it.

**Requirements.**
1. Every document matching at the start of a paging session appears on **exactly one** page — no
   duplicates, no skips — even while documents are added and deleted throughout.
2. A document deleted mid-session must never be handed back; a caller must be able to tell "this
   page is short" from "there are no more results".
3. Whatever staleness the design accepts must be recoverable by an explicit, cheap action.
4. Server-side paging state must be bounded in both size and lifetime, and expiry must be
   observable rather than silent corruption.

**Contract delta.** `search` is unchanged. The new `PagedSearcher` sits beside it and makes a
*different*, weaker-on-freshness promise: within one cursor, results are as of `open()`.
Documents indexed afterwards are invisible until a new cursor is opened, pages may be short
without being last, and scores are frozen at open time. `CursorExpiredError` is new.

**The tension.** The contract already states that `search` is a snapshot and that repeating it
across a concurrent write may reorder unchanged documents — and offset pagination is exactly the
check-then-act on a rank it warns against. This is not a scorer problem: `add` changes
`doc_count` and every `doc_freq`, so one new document re-scores the whole corpus, shifts the fold
by one, and repeats a hit. Stability and freshness are the same knob turned opposite ways. The
extension picks stability *inside a paging session* — the failure it prevents is user-visible and
permanent, while the staleness it introduces is bounded by how long somebody reads a page and is
cleared by a refresh — and pays for it with O(matched) server state per cursor plus a TTL. The
`search_after` alternative is rejected in the docstring for a stated reason: it is O(1) memory but
only avoids duplicates when scores are stable, which here they are not.

Solution: [`extension_3_stable_pagination.py`](extension_3_stable_pagination.py)
