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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Document` | Immutable value object: a doc id plus a field-name to text mapping. |
| `TokenFilter` | Abstract link in the analysis chain; consumes tokens and emits tokens. |
| `LowercaseFilter` | Case folds every token. |
| `StopWordFilter` | Drops high-frequency words that carry no discriminating signal. |
| `PorterLiteStemFilter` | Strips common suffixes so `searching` and `search` share a term. |
| `Analyzer` | Owns the tokenizer regex and the ordered filter chain; the single source of truth for text to terms. |
| `Posting` | One document's occurrence record for one term: frequency and positions. |
| `PostingList` | All postings for a single term, plus its document frequency. |
| `InvertedIndex` | term to `PostingList` map, document store, length statistics, and the lock that guards them. |
| `Scorer` | Ranking strategy interface: score one (term, doc) pair given corpus statistics. |
| `TfIdfScorer` | Log-scaled term frequency times smoothed inverse document frequency, length normalised. |
| `Bm25Scorer` | Okapi BM25 with tunable `k1` saturation and `b` length normalisation. |
| `Query` | Abstract node of the boolean query tree. |
| `TermQuery` | Leaf: the posting list for one analysed term. |
| `AndQuery` | Intersects children, smallest posting set first. |
| `OrQuery` | Unions children. |
| `NotQuery` | Complements a child against the corpus; only meaningful under an AND. |
| `QueryParser` | Turns query text into a `Query` tree using the same analyzer as indexing. |
| `Hit` | A scored result: doc id plus score. |
| `Searcher` | Evaluates a query, scores the survivors with the injected `Scorer`, returns top K. |
| `SearchError` | Base exception; `DuplicateDocumentError` and `UnknownFieldError` specialise it. |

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

## Design evolution

### V1 — keep the documents, scan them per query

A list of `Document`s; a query is `term in text.lower()` over every field of every document. No
index to keep consistent, and instant at a hundred documents.

**What breaks.** It is O(corpus × document length) per query — fine at 100 documents, hopeless at
100,000. It is also wrong in both directions: `cat` matches `concatenate`, and `Searching` misses a
document that says `search`, because matching substrings is not matching words.

### V2 — an inverted index, and one analyzer for both sides

`term -> set(doc_id)`, built by an `Analyzer` that tokenizes, lowercases, drops stop words and
stems. The *same* analyzer analyses queries — the only reason `Searching` and `search` meet.

**What breaks.** A set answers "which documents", not "which one first". A term appearing forty
times in a 20,000-word manual ranks identically to the same term in a twelve-word title that is
obviously the better hit. Ordering needs the numbers the set threw away.

### V3 — postings with counts, and TF-IDF over corpus statistics

`Posting` records frequency and positions; `InvertedIndex` tracks document count, per-term document
frequency, per-document length and the corpus average. Ties break by ascending `doc_id`.

**What breaks.** Raw term frequency does not saturate — a page repeating `python` two hundred times
beats the one explaining it, which is BM25's `k1`. Relevance turns out to be a policy. Meanwhile
`python OR java NOT lucene` is not a lookup at all, and an `if` per operator makes every new
operator edit retrieval.

### V4 — a query tree, a pluggable scorer, one lock

`Query` is a composite interpreter: `TermQuery`, `AndQuery` intersecting smallest-first, `OrQuery`,
`NotQuery`; `QueryParser` stays separate because grammars get rewritten and evaluation does not.
`Scorer` is injected, and one index yields two orderings. An `RLock` makes a multi-field `add`
atomically absent or present.

**What it costs.** Mutual exclusion, not a reader-writer lock, so concurrent queries serialise; the
real fix is immutable segments. `delete` is O(vocabulary) and `NotQuery` materialises the whole
corpus id set. And nothing detects analyzer drift: change the stemmer and recall degrades silently
until you re-index.

## Design patterns

**Strategy** governs ranking. `Scorer` is an ABC with `TfIdfScorer` and `Bm25Scorer` behind it,
and `Searcher` takes one by constructor injection. The demo runs both over the identical index and
prints two different orderings, which is the honest way to show that relevance is a policy and not
a fact. Adding a learning-to-rank model or a field-boosted variant means one new class.

**Chain of Responsibility** governs analysis. `Analyzer` holds a tuple of `TokenFilter`s and pipes
a generator through each in order. Every filter's `apply` takes an iterable and returns an
iterator, so the whole chain stays lazy and adding a synonym expander or an ASCII folder is an
insertion into a list rather than an edit to `Analyzer`.

**Composite plus Interpreter** govern queries. `Query` is the component, `TermQuery` is the leaf,
and `AndQuery`, `OrQuery` and `NotQuery` are composites that hold children. Each node implements
`matches(index)` — the interpreter step — and `terms()`, which the scorer uses to know which terms
contributed. Nesting is free, and a new operator (`PhraseQuery`, `RangeQuery`) is another leaf or
composite that nobody else has to know about.

**Separation of parsing from evaluation** is why `QueryParser` is its own class rather than a
method on `Searcher`. Parsing is a grammar problem that will get rewritten; evaluation is an
algorithm that will not. Keeping them apart means a real grammar can replace the toy one without
touching retrieval.

## Key decisions and trade-offs

I chose a term-to-posting-list dictionary over a document-to-terms forward index because the query
workload is "which documents contain this term," and answering it with a forward index means a
full scan. The cost is that deletion is expensive: `delete` walks every posting list, which is
O(vocabulary). Real engines do not pay this — they mark the doc id in a deleted-docs bitset,
filter it out at query time, and reclaim the space during segment merge. I would flip to that the
moment the corpus stopped fitting the "rebuild is cheap" assumption, and it is the first change I
would make if the interviewer said deletes are frequent.

I chose to make `Scorer` score a single (term, doc) pair and have `Searcher` sum across query
terms, rather than handing the scorer the whole query. The narrow interface makes both scorers
trivial to write and to unit test, and it makes the sum-of-terms model explicit. The trade-off is
real: a scorer that needs to see term co-occurrence, or a proximity bonus, cannot express it
through this interface. If proximity scoring came up I would widen the signature to
`score(index, query_terms, doc_id)` and accept that each scorer then has more to do.

I chose sets of doc ids as the intermediate representation for boolean evaluation, rather than
merging sorted posting lists with skip pointers. Sets make the code readable and the intersection
is still smallest-first, which is the optimisation that actually matters at this scale. At corpus
sizes where posting lists do not fit in memory this is wrong — you want sorted lists, galloping
search, and early termination via WAND so you never score documents that cannot make the top K.
I would flip as soon as the top-K cutoff started dominating latency.

I chose to record positions during indexing even though no query uses them. It costs memory now
and buys phrase queries later for the price of one new `Query` subclass. This is the one place I
deliberately paid for a feature I did not build, because the alternative — discovering at follow-up
time that positions were thrown away — means re-indexing the corpus.

I chose to reject duplicate doc ids with a specific exception rather than silently replacing.
Silent replacement looks convenient and hides the bug where two producers claim the same id; an
explicit delete-then-add makes the intent visible at the call site.

## Concurrency and failure modes

The shared mutable state is three dictionaries inside `InvertedIndex`: the term map, the length
map and the document store. A single `RLock` guards all three. The race that matters is a query
running while `add` is halfway through a multi-field document: without the lock a searcher could
see the document in some posting lists but not others, and the length statistics would be wrong
for whatever scoring happened in that window. Holding the lock across the whole of `add` makes a
document atomically absent or atomically present. `delete` is guarded for the same reason — a
partial purge leaves the doc id in some posting lists and gone from the document store, which
would make `Searcher` raise a `KeyError` on a hit it just matched.

The honest cost is that this is a mutual-exclusion lock and not a reader-writer lock, so
concurrent queries serialise against each other even though they only read. At real query volume
that is unacceptable; the standard fix is the segment model, where searches run lock-free against
immutable segments and writes go to a fresh in-memory segment that is published by an atomic
pointer swap. I would name that as the next step rather than reach for a hand-rolled RW lock,
which is easy to get subtly wrong.

What still breaks. Analyzer drift is the classic silent failure: change the stop-word list or the
stemmer and every already-indexed document is now analysed under different rules than incoming
queries, so recall quietly degrades until the corpus is re-indexed. Nothing in this design detects
that; a production system stores an analyzer version with each segment. Corpus statistics are
computed live, so a burst of deletions shifts the idf of every term and previously stable
rankings move — usually fine, occasionally alarming to whoever is watching a dashboard. And
`NotQuery` materialises the whole corpus id set, so a query that is nothing but a negation is
O(corpus); scoping negation to an enclosing AND is a convention here rather than something the
type system enforces.

## Expectations by level

Target level for this problem: **Senior / Staff**. Level definitions and scoring bands are in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Two documents with identical relevance scores — ranking must be a total order, or pagination silently duplicates and drops results.
>
> This is what dimension 2 is scored against. Decide how you will handle it *before* you read the solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- An inverted index maps terms to postings; querying does not scan every document.
- Tokenization is one place, not repeated at each call site.

### Senior — expected
- Scoring is separable from retrieval, so relevance can change without touching the index.
- Ties break deterministically on a documented secondary key.
- Top-k selection uses a heap, not a full sort of the candidate set.
- Document update is delete-then-insert on postings, leaving no stale entries.

### Staff — differentiators
- Derives that a non-total order breaks pagination, unprompted.
- Discusses score normalization: raw scorer outputs on different scales make weights meaningless.
- Bounds the cost of updating a term that appears in a very large number of documents.

## Self-review rubric

Score each dimension 0–2 using the definitions in [docs/grading.md](../../docs/grading.md), multiply by the weight, and total out of 36. Weights are tuned for this problem — they are not the same across the repo.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score after. A gap of ~6 points is normal; 15 means you graded your intentions.


## Common mistakes

Analysing queries differently from documents. If indexing stems and lowercases but the query path
splits on whitespace, `Searching` matches nothing and the bug is invisible in a unit test that
only uses lowercase single-word queries. Sharing one `Analyzer` instance between `InvertedIndex`
and `QueryParser`, as the code does, is the fix.

Inlining the scoring formula. It always starts as "just multiply tf by idf here" and it always
ends with a scoring change requiring an edit to the retrieval loop. Relevance is the most
frequently changed part of a search engine; it deserves the interface.

Computing idf from a stale document count. The denominator has to reflect the corpus at query
time, which means either recomputing statistics or invalidating a cache on every write. A
candidate who caches idf per term and never invalidates it has introduced a bug that only appears
after the corpus grows.

Intersecting posting lists in query order rather than by size. `AndQuery` over a term appearing in
every document and a term appearing in three should start from the three. It is a one-line sort
and it is the difference between a merge that touches the corpus and one that does not.

Forgetting length normalisation entirely. Without it, long documents win every query simply by
containing more words. Both scorers here normalise, differently, and the difference is worth being
able to explain: TF-IDF divides by the square root of length, BM25 blends length into the tf
saturation term with a tunable `b`.

Modelling fields as a flat concatenation and then claiming to support per-field boosts. This code
concatenates on purpose and says so in "out of scope" — that is a stated narrowing, not an
oversight, and stating it is the point.

## Follow-up questions

1. **How would you support phrase queries like "inverted index"?** Positions are already recorded,
   so add a `PhraseQuery` composite that intersects the doc sets of its terms, then for each
   surviving document checks that the position lists contain a consecutive run. Cost is O(total
   positions in the candidate docs).
2. **How would you handle deletes efficiently at scale?** Stop mutating posting lists. Keep a
   deleted-docs set, filter matches through it at query time, and physically purge during a
   periodic rebuild or segment merge. Deletion becomes O(1) at the cost of memory and slightly
   slower queries.
3. **How would you avoid scoring every matching document?** Top-K retrieval with WAND or
   block-max WAND: keep a per-term upper bound on contribution, maintain a heap of the current
   best K, and skip any document whose maximum possible score cannot beat the current threshold.
   This is where the sorted-posting-list representation becomes necessary.
4. **How would you add per-field boosts, so a title match outranks a body match?** Index each
   field into its own term space (`title:python`), give `TermQuery` a field and a boost, and have
   the searcher multiply. That is also the point at which `Scorer.score` needs the field passed in.
5. **How would you make the index concurrent for real?** The segment model: writes accumulate in a
   mutable in-memory segment, which is periodically frozen into an immutable one and published by
   an atomic reference swap. Readers snapshot the segment list and never take a lock. Merging
   happens in the background.
6. **How would you support fuzzy matching for typos?** Build a term dictionary that supports
   edit-distance lookup — a Levenshtein automaton over an FST, or a simpler n-gram index over the
   vocabulary — expand the typed term into candidates, and turn the leaf into an `OrQuery` of the
   candidates with a score penalty per edit.
7. **How would you A/B test BM25 parameters?** `Bm25Scorer` already takes `k1` and `b` as
   constructor arguments, so a bucketing layer picks a scorer instance per request. The result is
   two `Searcher`s over one shared index, which is exactly why the scorer holds no index state.
8. **Where does relevance feedback fit?** Between retrieval and ranking: take the top hits, extend
   the query with their high-idf terms (Rocchio), and re-run. It slots in as a `Searcher` wrapper
   that rewrites the `Query` tree, with no change to the index.

## Complexity

Let `n` be the corpus size, `V` the vocabulary, `L` a document's token count, and `d_t` the
document frequency of term `t`.

Indexing a document is O(L) — one dictionary touch per token. Deleting is O(V), since every
posting list is visited; this is the operation the segment model exists to fix. A `TermQuery`
match is O(d_t) to build the doc id set. An `AndQuery` over terms is O(sum of d_t) dominated by
the smallest list once sorted smallest-first; `OrQuery` is O(sum of d_t). `NotQuery` is O(n)
because it complements against the whole corpus. Scoring is O(matched documents times query
terms), and the final sort is O(m log m) in the number of matches — replaceable by a heap of size
K for O(m log K).

Space is O(total tokens) for the positional posting lists, which is the dominant term, plus O(V)
for the term dictionary and O(n) for lengths and the document store. Dropping positions would cut
the posting-list term to O(distinct term-document pairs).

## Run it

```bash
python3 problems/search-index/solution.py
```

The demo indexes five documents, shows the analyzer folding `searching` into `search`, runs AND,
OR and NOT queries over the posting lists, then ranks the same query with both TF-IDF and BM25 so
the two orderings can be compared side by side. It then exercises three failures the design is
meant to catch: re-indexing an existing doc id, deleting a document and confirming it vanished
from the posting lists and the statistics, and a query made entirely of stop words that analyses
to zero terms.
