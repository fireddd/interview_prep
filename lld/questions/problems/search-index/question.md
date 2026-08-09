# Search Index Engine

> Build the retrieval core of a search engine: an inverted index, a boolean query algebra, and a
> swappable relevance model.

**Archetype:** Catalog & Search · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/search-index)

## Problem


You are asked to build the piece of a search product that sits between "we have a pile of
documents" and "here are the ten best ones for this query." Documents arrive as a bag of named
text fields — title, body, tags — and they arrive continuously: new ones get indexed, old ones get
deleted, and searches run against the index the whole time. The API surface is small. Index a
document. Delete a document. Run a query and get back ranked hits.

What makes it non-trivial is that none of the three stages is a single obvious algorithm. Text has
to be turned into terms, and the choices there — case folding, stop words, stemming — must be
applied identically at index time and at query time or nothing matches. Retrieval has to answer
boolean questions ("python AND search, but NOT java") over posting lists without scanning the
corpus. And ranking is a research area, not a function: TF-IDF and BM25 disagree about which
document wins, and a real system swaps between them, tunes their parameters, and A/B tests the
result. If the scoring formula is inlined into the retrieval loop you cannot do any of that.

The interviewer is watching for three seams: the analysis chain, the query tree, and the scorer.
A candidate who produces one `search(query: str)` method that lowercases, splits, intersects and
scores inline has written something that works and cannot be extended. The design question is how
to keep those three concerns from growing into each other.

## Requirements


### Functional

1. Index a document consisting of a stable `doc_id` and a mapping of field name to text; record
   term frequency and token positions for each term.
2. Delete a document by id and purge it from every posting list, so it disappears from results
   and from corpus statistics.
3. Analyse text through a configurable pipeline: tokenizer plus an ordered chain of filters
   (lowercase, stop words, stemming), used identically for indexing and querying.
4. Evaluate boolean queries composed of term, AND, OR and NOT nodes over posting lists.
5. Parse a simple query string (`python OR java NOT lucene`) into that query tree.
6. Rank matched documents with a pluggable scorer; ship at least TF-IDF and Okapi BM25.
7. Return the top K hits sorted by descending score with a deterministic tie-break.
8. Expose corpus statistics — document count, document frequency per term, document length,
   average document length — since every scorer needs them.

### Non-functional

Search is read-heavy and index-write-light, so reads must not block each other more than
necessary and a document must never be visible half-indexed. The whole structure is in memory, so
posting lists should be compact and intersection should touch the smallest list first. Thread
safety is required: indexing threads and query threads share the same dictionaries. Scoring must
be deterministic — identical corpus and query produce identical ordering, ties broken by doc id.

### Out of scope

Persistence, segment merging and crash recovery (a real engine writes immutable segments to disk
and merges them in the background). Distributed sharding and replication. Phrase and proximity
queries, though positions are recorded so they are a small addition. Faceting, highlighting,
spell correction, and per-field boosts. Incremental update — updating a document means delete then
add.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

Every id lookup raises a `SearchError` on a miss — `UnknownDocumentError` for a document id. A caller never sees a bare `KeyError`.

### `add(doc: Document) -> None`
- **Caller must** supply a `doc_id` that is not currently indexed. There is no update operation;
  an update is `delete` then `add`.
- **Guarantees** atomicity across the whole document. A concurrent searcher sees the document in
  *every* posting list for *every* field, or in none of them — never in the title's terms but not
  the body's, and never with a length statistic that disagrees with its postings.
- **Raises** `DuplicateDocumentError`, leaving the index byte-for-byte unchanged. This is not
  silent replacement on purpose: two producers claiming one id is a bug you want to hear about.

### `delete(doc_id: str) -> bool`
Returns `False` for an unknown id rather than raising, so deletion is idempotent and safe to retry.
- **Guarantees** that on `True`, the id is gone from every posting list, the document store and the
  length statistics as one atomic step.
- **Warning:** deletion is not local to the deleted document. Every term it contained now has a
  lower document frequency, so the *scores and relative ranking of other documents change*. A
  caller comparing scores across a deletion boundary is comparing two different corpora.

### `parse(text: str) -> Query`
- **Guarantees** the query text is analysed by the *same* analyzer instance that indexed the
  corpus — the reason `Searching` finds a document containing `search`.
- **Raises** `UnknownFieldError` when the text analyses to zero terms (e.g. all stop words). This is
  deliberately distinct from "matched nothing": one means the query was empty after analysis, the
  other means it was well-formed and the corpus had no answer. Collapsing them hides a
  configuration bug behind an empty result page.

### `search(query: Query, top_k: int = 10) -> list[Hit]`
- **Guarantees a total order.** Hits sort by descending score, then by ascending `doc_id`. There is
  no arbitrary tie-break, so two calls over an unchanged index return the identical sequence and
  slicing the result for pagination cannot duplicate or drop a document.
- **Guarantees** the result is a **snapshot** evaluated against corpus statistics at call time.
  Repeating a search across a concurrent `add` or `delete` may legitimately return a different
  order for unchanged documents. Do not check-then-act on a rank.
- **Weakly guaranteed on purpose:** score *magnitudes* are meaningless outside one call. They are
  not comparable across scorers, and not comparable between two searches over different corpus
  states. Only the ordering within one returned list is.
- `top_k` truncates *after* scoring — every matched document is scored, so a broad query is
  expensive regardless of how few hits the caller wants.

### Read-only views
`doc_count`, `avg_doc_length`, `doc_freq(term)`, `term_freq(term, doc_id)`, `doc_length(doc_id)`,
`all_doc_ids()`, `postings(term)`, `document(doc_id)`, `analyze(text)`. Each is an independently
consistent snapshot, but **a sequence of them is not** — reading `doc_count` and then `doc_freq`
can straddle a write and yield an idf that never actually existed. `postings` on an unknown term
returns an empty list rather than raising; `document` on an unknown id raises `KeyError`.
`analyze` is exposed so a caller can see exactly what a string becomes before trusting a result.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
