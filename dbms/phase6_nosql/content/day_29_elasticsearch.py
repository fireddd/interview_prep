"""
=============================================================================
Day 29 — Elasticsearch: Inverted Index, Analyzers, BM25 Relevance, Aggregations
=============================================================================

Probed at: Amazon, Uber, Airbnb, Shopify, Elastic — anywhere with a search box or
a log platform. The interviewer wants two things: (1) can you explain HOW an
inverted index + relevance scoring turns text into ranked results, and (2) do you
know that search is usually a LAYER over your system of record, not the truth.

UNLIKE most files in this phase, this one GENUINELY RUNS FOR REAL. An inverted
index with BM25 scoring is just an ALGORITHM — no server needed. We build a real
index over a small document set, tokenize/analyze the text, score queries with
BM25, and rank results. This day is scoped to the RETRIEVAL LAYER — how text
becomes ranked results on one machine. The DISTRIBUTED layer (shards, segments,
the translog, refresh, replication, cluster health, and query-then-fetch scatter-
gather) lives in Day 29b; this file cross-references it and does not repeat it.

The one thing a candidate who has actually run Elasticsearch says that a reader
hasn't: "the same analyzer must run at index time AND query time, or your query
silently matches nothing" — and its cousin, "don't `term`-query a `text` field."
Both are the same bug wearing two hats, and both are in section 1 below.

This is a CLEARLY-LABELED PARTIAL SIMULATION with an honest split. The retrieval
math is NOT simulated: the inverted index, the analyzer, and the BM25 formula are
the real algorithm (same IDF / TF-saturation / length-normalization Lucene uses,
default k1=1.2, b=0.75). What is modeled rather than run is the storage engine
(no on-disk compressed segments, skip lists, or FST term dictionaries) and the
whole distributed layer, which is Day 29b's subject.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE INVERTED INDEX. A forward index maps doc -> its terms. An INVERTED index
   flips it: term -> the sorted list of doc ids (a POSTINGS list) that contain
   it, plus the term frequency and the term POSITIONS within each doc.

       "quick" -> [(doc1, tf=2, pos=[0,4]), (doc3, tf=1, pos=[7])]
       "fox"   -> [(doc1, tf=1, pos=[2])]

   A query for "quick fox" fetches the postings for "quick" and "fox", unions/
   intersects the doc-id lists, and scores each candidate. This is why search is
   fast: you never scan documents, you look up terms. POSITIONS are what make a
   PHRASE query ("quick fox" adjacent, in order) possible — without them you can
   only test co-occurrence, not adjacency. Positions are not free: they inflate
   the index, which is why some fields are mapped to skip them.

b) THE ANALYSIS CHAIN. Text is ANALYZED into terms before indexing AND before
   querying. The pipeline, in order:
     CHARACTER FILTERS: rewrite the raw string (strip HTML, map "&"->"and").
     TOKENIZER: split into tokens (the standard tokenizer breaks on Unicode word
       boundaries — roughly on non-letters).
     TOKEN FILTERS, applied in sequence: LOWERCASE; drop STOP WORDS ("the","a");
       STEM ("running"->"run", "foxes"->"fox") so morphological variants collapse
       to one term; expand SYNONYMS ("laptop"->"laptop","notebook"); optionally
       emit NGRAMS (character n-grams for substring/autocomplete matching).
   THE CLASSIC BUG: the SAME analyzer must run at index time and query time. If
   you index with a stemming/lowercasing analyzer but query with a different one
   (or with a raw, unanalyzed term), the terms never line up and the query
   matches NOTHING — silently, with no error. This is the single most common
   "why does my search return zero hits" incident.

c) keyword VS text, AND WHY FIELDS WANT BOTH. A `text` field is ANALYZED: it is
   tokenized/stemmed/lowercased and made full-text SEARCHABLE, but it is NOT
   aggregatable or sortable by default (the analyzed tokens aren't the original
   value). A `keyword` field is NOT analyzed: the whole string is stored as ONE
   exact term — good for exact-match filters, sorting, and aggregations, useless
   for "find the word inside the sentence". Almost every real field therefore
   wants BOTH via a MULTI-FIELD mapping: `title` (text, for relevance search)
   plus `title.keyword` (keyword, for "group by title" and "sort by title").
   Getting this wrong is the second face of the analyzer bug — see (h).

d) SCORING: BM25 = IDF x saturating TF x length normalization. For a query term
   t in document d (the formula this file computes for real):

       IDF(t) = ln( 1 + (N - n_t + 0.5) / (n_t + 0.5) )
       score(t,d) = IDF(t) * ( f(t,d) * (k1 + 1) )
                             / ( f(t,d) + k1 * (1 - b + b * |d| / avgdl) )

     N = total docs, n_t = docs containing t, f(t,d) = term freq in d, |d| = doc
     length, avgdl = average doc length. Each term earns its keep:
       IDF downweights common terms — a word in every doc ("data") scores ~0; a
         rare word ("aardvark") scores high because it discriminates.
       k1 (~1.2) SATURATES term frequency: the 2nd occurrence of a word adds a
         lot, the 10th adds almost nothing. Contrast PLAIN TF-IDF, whose TF is
         UNBOUNDED — 100 repetitions would score 100x, which keyword-stuffing
         exploits. BM25's saturation is exactly the fix.
       b (~0.75) controls LENGTH NORMALIZATION: a long document is penalized so
         it doesn't win just by containing more words. b=0 turns normalization
         off; b=1 normalizes fully by |d|/avgdl.
     A document's score for a query is the SUM of BM25 over the query terms it
     matches.

e) QUERY DSL: query CONTEXT vs filter CONTEXT. Every clause runs in one of two
   contexts, and picking the right one is a large, commonly-missed win:
     QUERY context asks "how WELL does this match?" — it computes a BM25 score.
       Use it for the relevance part (the `match` on the search box).
     FILTER context asks "does this match, yes or no?" — a boolean with NO score.
       Because the answer doesn't depend on scoring, filter results are CACHEABLE
       in the node query cache and reused across requests. Putting a date range,
       a status flag, or a tenant id in a `filter` clause instead of a scored
       `query` clause is a big, frequently-missed performance win: it skips
       scoring AND gets cached.
   `match` vs `term`: a `match` query ANALYZES its input the same way the field
   was analyzed, then looks up the resulting terms — this is what you want on a
   `text` field. A `term` query does NOT analyze: it looks up the literal string.
   A `term` query on a `text` field therefore usually returns NOTHING, because
   the field stored the ANALYZED term ("fox") and you asked for the raw surface
   form ("Foxes"). Use `term` only on `keyword`/numeric/date fields.

f) AGGREGATIONS RUN ON doc_values, NOT THE INVERTED INDEX. Beyond ranking, ES
   computes AGGREGATIONS over the matching set: term buckets ("how many results
   per category"), metrics (avg price), date histograms — the machinery behind
   facets and analytics dashboards. But aggregations do NOT read the inverted
   index (which is term->docs, the wrong direction). They read DOC_VALUES: a
   COLUMNAR, on-disk, per-field store built at index time that is doc->value —
   exactly the layout an aggregation or a sort needs. This is why you can
   aggregate a `keyword` field cheaply (it has doc_values) but CANNOT aggregate a
   `text` field without enabling FIELDDATA — see (h).

g) SEARCH IS A LAYER, NOT THE SOURCE OF TRUTH. Elasticsearch is near-real-time (a
   ~1s refresh before a write is searchable — the mechanism is in Day 29b),
   eventually consistent, and NOT a transactional system of record. You keep the
   authoritative data in Postgres/Dynamo and INDEX INTO ES (via CDC / a pipeline).
   If ES and the DB disagree, the DB wins and you reindex. Treat it as a derived,
   rebuildable read model — never the source of truth for money or accounts.

h) THE NAMED PATHOLOGIES (the tell of having operated ES):
     MAPPING / FIELD EXPLOSION. DYNAMIC MAPPING auto-creates a field mapping the
       first time it sees a new JSON key. Point that at user-supplied or high-
       cardinality keys (log lines with arbitrary attributes, `metrics.<uuid>`)
       and you create THOUSANDS of fields. Every field lives in the CLUSTER STATE,
       which is replicated to every node and rebuilt by the master on changes —
       so a huge mapping makes the cluster state enormous and the master slow to
       the point of instability. The guardrail is `index.mapping.total_fields
       .limit` (default 1000); the fix is a strict mapping or `flattened` type
       for open-ended keys.
     FIELDDATA ON A text FIELD. If you force an aggregation/sort on a `text`
       field, ES must build FIELDDATA: it un-inverts the field into the heap at
       query time — potentially the WHOLE field for every doc. On a large index
       this OOMs the node. Modern ES trips a CIRCUIT BREAKER (fielddata / request
       breaker) to abort the query instead of dying, but the real fix is: don't
       aggregate `text`; aggregate the `keyword` multi-field, which has doc_values.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Full-text search / relevance ranking: a search box, product search, anything
  where "best match first" beats "exact match only". BM25 out of the box is
  genuinely good.
- Log / event / observability platforms (the ELK stack): high-volume append,
  ad-hoc filtering, and aggregations over recent data.
- Faceted navigation and analytics dashboards where you need ranked results AND
  aggregations (counts per category, avg per bucket) over the same query.
- As a SECONDARY read model fed by CDC from your OLTP store, when your primary
  DB is bad at text search or ad-hoc aggregation.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As a SYSTEM OF RECORD. No multi-document transactions, only near-real-time
  visibility. Keep the truth in Postgres/Dynamo; index INTO ES.
- As a PRIMARY key-value store. If you only ever GET by id, a KV store (Redis,
  Dynamo) is simpler, cheaper, and stronger — reach for those.
- For FREQUENT UPDATES of the same documents. Segments are immutable, so every
  update is a delete-tombstone + reindex under the hood (Day 29b); a high update
  rate churns merges and wastes work. Prefer a mutable store and reindex in bulk.
- For JOINS across indexes at scale. ES has `nested`/`join` field types but they
  are limited and expensive; if your workload is relational, use a relational DB.
- When you need STRONG CONSISTENCY / read-your-writes on search. Search is
  near-real-time and eventually consistent by design.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- QUERY LATENCY p99 and SEARCH THREAD-POOL REJECTIONS. Rising p99 is the leading
  indicator; a nonzero `thread_pool.search.rejected` count is THE 3AM PAGE — the
  search queue is full and you are dropping queries on the floor, not just
  serving them slowly.
- JVM HEAP USAGE and GC PAUSE TIME. Sustained heap >75% is trouble; long GC
  pauses surface as latency spikes and can get a node dropped from the cluster.
- FIELDDATA CACHE SIZE and CIRCUIT-BREAKER TRIPS. A tripping breaker means a
  query/agg tried to use more memory than allowed (often fielddata on a `text`
  field — see 1h); better than an OOM, but a signal to fix the query.
- SEGMENT COUNT and MERGE THROTTLING. Too many small segments (merges falling
  behind) hurts search; heavy merge-I/O throttling means writes are outrunning
  disk. (Segment mechanics are Day 29b.)
- INDEXING RATE vs REFRESH INTERVAL. A short `refresh_interval` under heavy
  indexing burns CPU creating tiny segments; the classic bulk-load tuning is to
  raise or disable refresh during the load and refresh once at the end.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why does my search return zero results even though the document is there?"
   Almost always an ANALYZER MISMATCH: the field was analyzed at index time
   (lowercased/stemmed) but the query used a different analyzer or an unanalyzed
   `term`, so the terms never line up. Fix: use `match` (which analyzes) on a
   `text` field, and make sure index-time and query-time analyzers agree.

Q: "COMMON MISCONCEPTION — I'll just `term`-query my `text` field for an exact
   match." That usually returns nothing. A `text` field stored the ANALYZED term
   ("fox"), not the raw string ("Foxes"), and `term` does not analyze its input.
   For exact match, query the `keyword` multi-field (`title.keyword`), not the
   analyzed `text` field.

Q: "COMMON MISCONCEPTION — search and aggregation use the same structure." No.
   SEARCH reads the INVERTED index (term -> docs). AGGREGATIONS and SORTS read
   DOC_VALUES (doc -> value, columnar). That's why a `keyword` aggregates cheaply
   and a `text` field can't aggregate at all without fielddata (a heap bomb).

Q: "Where should I put a date range in a query, and why does it matter?"
   In a FILTER context, not a scored query. A filter is a yes/no boolean with no
   BM25 score, so it's cheaper AND cacheable in the node query cache. Reserve
   the scored `query` context for the relevance part (the `match`).

Q: "How does BM25 differ from plain TF-IDF?" TF-IDF's term-frequency term is
   UNBOUNDED, so 100 repetitions score ~100x — easy to keyword-stuff. BM25
   SATURATES TF via k1 (the 10th occurrence adds far less than the 2nd) and adds
   LENGTH NORMALIZATION via b so a long doc doesn't win by sheer size.

Q: "Your cluster's master went unstable and mappings are huge. What happened?"
   MAPPING/FIELD EXPLOSION: dynamic mapping over user-supplied keys created
   thousands of fields, bloating the cluster state that's replicated everywhere
   and managed by the master. Cap it with `index.mapping.total_fields.limit`, use
   strict mappings or the `flattened` type, and stop indexing arbitrary keys.

Q: "When would you NOT pick Elasticsearch?" As the system of record (no
   transactions), as a plain KV store (use Redis/Dynamo), for high-frequency
   single-document updates (immutable segments make every update a reindex), or
   when you need strong read-your-writes consistency.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a real analyzer (lowercase/tokenize/stopword/stem) and a real inverted
index with a real BM25 scorer — those genuinely run. Added on top are small
in-process MODELS of the ES query semantics an interview probes: a filter-context
cache (unscored, cacheable) contrasted with scored search; a pure BM25 term
function used to demonstrate TF saturation and length normalization directly; and
a `term`-vs-`match` demonstration of the analyzer-mismatch bug. The storage
engine and the entire distributed layer (Day 29b) are deliberately omitted.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional


# --- Analyzer: text -> normalized tokens ------------------------------------

_STOPWORDS = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "on", "over"}


def analyze(text: str) -> list[str]:
    """Lowercase -> tokenize on non-letters -> drop stopwords -> tiny stem.

    The SAME analyzer must run at index time and query time, or terms won't line
    up. Pure + importable — this is the deterministic core of matching.
    """
    tokens: list[str] = []
    word = []
    for ch in text.lower():
        if ch.isalpha():
            word.append(ch)
        elif word:
            tokens.append("".join(word))
            word = []
    if word:
        tokens.append("".join(word))
    out = []
    for tok in tokens:
        if tok in _STOPWORDS:
            continue
        out.append(_stem(tok))
    return out


def _stem(token: str) -> str:
    """A deliberately tiny suffix stemmer (Porter-lite): fold common plural/verb
    endings so 'foxes'/'fox' and 'running'/'run' match. Real ES uses Snowball."""
    for suffix in ("ing", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            base = token[: -len(suffix)]
            # crude double-consonant fix: 'running' -> 'runn' -> 'run'
            if suffix == "ing" and len(base) >= 2 and base[-1] == base[-2]:
                base = base[:-1]
            return base
    return token


# --- The inverted index with BM25 scoring -----------------------------------

@dataclass
class _Posting:
    doc_id: int
    tf: int                       # term frequency in that doc


@dataclass
class InvertedIndex:
    """A real inverted index: term -> postings, plus the stats BM25 needs.

    This class actually retrieves and ranks — nothing here is simulated. Only the
    single-machine / no-shards aspect is a simplification of Elasticsearch.
    """
    k1: float = 1.2
    b: float = 0.75
    _postings: dict[str, list[_Posting]] = field(default_factory=lambda: defaultdict(list))
    _doc_len: dict[int, int] = field(default_factory=dict)
    _docs: dict[int, dict] = field(default_factory=dict)   # stored _source
    _next_id: int = 0

    # -- indexing ------------------------------------------------------------

    def index(self, source: dict, text_field: str = "text") -> int:
        """Analyze source[text_field], add its terms to the postings. Returns id.

        Also stores the full _source (like ES) so aggregations can use other
        fields (category, price)."""
        doc_id = self._next_id
        self._next_id += 1
        self._docs[doc_id] = dict(source)
        terms = analyze(source.get(text_field, ""))
        self._doc_len[doc_id] = len(terms)
        tf: dict[str, int] = defaultdict(int)
        for t in terms:
            tf[t] += 1
        for term, freq in tf.items():
            self._postings[term].append(_Posting(doc_id, freq))
        return doc_id

    # -- stats ---------------------------------------------------------------

    @property
    def num_docs(self) -> int:
        return len(self._docs)

    @property
    def avgdl(self) -> float:
        if not self._doc_len:
            return 0.0
        return sum(self._doc_len.values()) / len(self._doc_len)

    def idf(self, term: str) -> float:
        """BM25 IDF: rare terms score higher; a term in every doc scores ~0."""
        n_t = len(self._postings.get(term, []))
        if n_t == 0:
            return 0.0
        return math.log(1 + (self.num_docs - n_t + 0.5) / (n_t + 0.5))

    # -- scoring / search ----------------------------------------------------

    def _bm25_term(self, term: str, doc_id: int, tf: int) -> float:
        idf = self.idf(term)
        dl = self._doc_len[doc_id]
        denom = tf + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
        return idf * (tf * (self.k1 + 1)) / denom

    def search(self, query: str, top_k: Optional[int] = None) -> list[tuple[int, float]]:
        """Analyze the query, score every candidate doc with summed BM25, and
        return (doc_id, score) ranked highest-first. This is the real ranking."""
        q_terms = analyze(query)
        scores: dict[int, float] = defaultdict(float)
        for term in q_terms:
            for posting in self._postings.get(term, []):
                scores[posting.doc_id] += self._bm25_term(term, posting.doc_id, posting.tf)
        # Deterministic order: score desc, then doc_id asc for ties.
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked if top_k is None else ranked[:top_k]

    def search_docs(self, query: str, top_k: Optional[int] = None) -> list[dict]:
        return [self._docs[doc_id] for doc_id, _ in self.search(query, top_k)]

    # -- aggregation ---------------------------------------------------------

    def terms_aggregation(self, query: str, field_name: str) -> dict:
        """Bucket the matching docs by a field value (a 'terms' agg / facet)."""
        buckets: dict = defaultdict(int)
        for doc_id, _ in self.search(query):
            val = self._docs[doc_id].get(field_name)
            if val is not None:
                buckets[val] += 1
        return dict(buckets)

    def avg_aggregation(self, query: str, field_name: str) -> Optional[float]:
        """Average of a numeric field over the matching docs (a metric agg)."""
        vals = [self._docs[d].get(field_name) for d, _ in self.search(query)]
        vals = [v for v in vals if isinstance(v, (int, float))]
        return sum(vals) / len(vals) if vals else None


# --- BM25 as a pure function (to demonstrate saturation & length norm) ------

def bm25_term_score(idf: float, tf: int, dl: int, avgdl: float,
                    k1: float = 1.2, b: float = 0.75) -> float:
    """The BM25 contribution of ONE term, as a pure function of its inputs.

    Same formula as InvertedIndex._bm25_term, exposed standalone so a demo can
    hold idf/dl/avgdl fixed and vary ONLY tf (to show TF saturation) or vary
    ONLY dl (to show length normalization). Nothing here is simulated — it is
    the real BM25 term.
    """
    denom = tf + k1 * (1 - b + b * dl / (avgdl or 1))
    return idf * (tf * (k1 + 1)) / denom


# --- Query context vs filter context ----------------------------------------

@dataclass
class QueryCache:
    """Models the ES node QUERY CACHE, which caches FILTER-context results.

    A filter is a yes/no boolean with NO BM25 score, so its result depends only
    on (field, value) — not on how the surrounding query scores — and is safe to
    cache and reuse across requests. We count hits/misses to prove reuse.
    """
    hits: int = 0
    misses: int = 0
    _store: dict = field(default_factory=dict)


def filter_docs(idx: InvertedIndex, field_name: str, value,
                cache: QueryCache) -> list[int]:
    """FILTER context: does each doc match `field_name == value`? Returns a
    sorted list of doc ids with NO score attached, and CACHES the answer.

    Contrast idx.search(), which runs in QUERY context and returns
    (doc_id, score) pairs. Putting a cheap boolean predicate (a status flag, a
    date range, a tenant id) here instead of in a scored query skips BM25 AND
    is cacheable — the commonly-missed performance win from section 1e.
    """
    key = (field_name, value)
    if key in cache._store:
        cache.hits += 1
        return cache._store[key]
    cache.misses += 1
    result = sorted(
        doc_id for doc_id, src in idx._docs.items() if src.get(field_name) == value
    )
    cache._store[key] = result
    return result


def term_query(idx: InvertedIndex, raw_term: str) -> list[int]:
    """A `term`-style lookup: does NOT analyze its input. Looks the LITERAL
    string up in the postings and returns matching doc ids.

    On a `text` field (whose terms were analyzed at index time) this usually
    finds nothing, because the stored term is the analyzed form ("fox") and the
    caller passed the raw surface form ("Foxes"). This is the `term`-vs-`match`
    trap from section 1e made concrete.
    """
    return sorted(p.doc_id for p in idx._postings.get(raw_term, []))


# --- Demos (these run the REAL algorithm) -----------------------------------

def build_index() -> InvertedIndex:
    idx = InvertedIndex()
    idx.index({"text": "The quick brown fox jumps over the lazy dog",
               "category": "animals", "price": 10})
    idx.index({"text": "A quick quick fox is a fast fox",
               "category": "animals", "price": 20})
    idx.index({"text": "The lazy dog sleeps all day in the sun",
               "category": "animals", "price": 15})
    idx.index({"text": "Databases store and index data efficiently",
               "category": "tech", "price": 100})
    idx.index({"text": "An inverted index powers fast full text search",
               "category": "tech", "price": 200})
    return idx


def demo_inverted_index_and_analyzer() -> None:
    print("Demo 1: analyzer normalizes text; the index maps term -> postings")
    # Analyzer folds case, drops stopwords, stems plurals/verbs.
    assert analyze("The Quick Brown Foxes") == ["quick", "brown", "fox"]
    assert analyze("running runs") == ["run", "run"]      # stemmed to same term
    idx = build_index()
    # "fox" appears in docs 0 and 1 (twice in doc 1) -> its postings reflect that.
    fox = idx._postings["fox"]
    tf_by_doc = {p.doc_id: p.tf for p in fox}
    assert tf_by_doc == {0: 1, 1: 2}
    print(f"  analyze('The Quick Brown Foxes') -> {analyze('The Quick Brown Foxes')}")
    print(f"  postings['fox'] -> tf per doc {tf_by_doc}")
    print("  [ok] same analyzer at index+query time; term->postings is the index")


def demo_bm25_ranking() -> None:
    print("\nDemo 2: BM25 ranks the most relevant doc first (real scoring)")
    idx = build_index()
    ranked = idx.search("quick fox")
    top_doc, top_score = ranked[0]
    # Doc 1 ("quick quick fox ... fox") has the highest TF for both query terms
    # AND is short -> BM25 ranks it above doc 0.
    assert top_doc == 1, ranked
    assert top_score > ranked[1][1]                # strictly higher than #2
    # Only docs actually containing a query term are returned.
    returned = {d for d, _ in ranked}
    assert returned == {0, 1}                      # docs with 'quick'/'fox'
    print(f"  query 'quick fox' -> ranked {[ (d, round(s,3)) for d,s in ranked ]}")
    print("  [ok] higher TF + shorter doc -> higher BM25; non-matches excluded")


def demo_idf_rare_terms_win() -> None:
    print("\nDemo 3: IDF makes rare terms more discriminating than common ones")
    idx = build_index()
    # 'index' appears in 2 of 5 docs; 'inverted' in only 1 -> 'inverted' has
    # higher IDF (it is more discriminating).
    assert idx.idf("inverted") > idx.idf("index")
    # Query "index inverted": doc4 matches BOTH the common term and the rare one,
    # so it outranks doc3 which only has the common 'index'. The rare term is the
    # tie-breaker that pushes the truly relevant doc to the top.
    ranked = idx.search("index inverted")
    assert ranked[0][0] == 4, ranked
    assert {d for d, _ in ranked} == {3, 4}         # only docs with a match
    print(f"  idf(inverted)={idx.idf('inverted'):.3f} > idf(index)={idx.idf('index'):.3f}")
    print(f"  'index inverted' -> {[(d, round(s,3)) for d,s in ranked]} (rare term lifts doc4)")
    print("  [ok] rarer query terms contribute more to the relevance score")


def demo_length_normalization() -> None:
    print("\nDemo 4: BM25 length-normalizes so long docs don't win by sheer size")
    idx = InvertedIndex()
    idx.index({"text": "cat"})                                    # doc0: |d|=1
    idx.index({"text": "cat " + " ".join(["filler"] * 50)})       # doc1: long
    ranked = idx.search("cat")
    # Both have tf('cat')=1, but doc0 is short -> ranks higher under BM25's b term.
    assert ranked[0][0] == 0, ranked
    print(f"  same tf('cat')=1: short doc0 outranks the padded doc1 {[(d,round(s,3)) for d,s in ranked]}")
    print("  [ok] the b parameter penalizes length so padding can't inflate score")


def demo_aggregations() -> None:
    print("\nDemo 5: aggregations bucket/measure over the matching set (facets)")
    idx = build_index()
    # 'terms' aggregation: how many matches per category for a broad query.
    by_cat = idx.terms_aggregation("fox data index", "category")
    assert by_cat == {"animals": 2, "tech": 2}, by_cat
    # 'avg' metric aggregation over a numeric field of the matches.
    avg_price = idx.avg_aggregation("index", "price")   # docs 3,4 -> (100+200)/2
    assert avg_price == 150.0
    print(f"  terms agg by category -> {by_cat}; avg price of 'index' matches -> {avg_price}")
    print("  [ok] search + aggregations is what powers faceted analytics")


def demo_analyzer_mismatch_returns_nothing() -> None:
    print("\nDemo 6: analyzer mismatch — a raw `term` on a `text` field misses")
    idx = build_index()
    # The field was analyzed at index time: "Foxes" was folded to "fox".
    assert analyze("Foxes") == ["fox"]
    assert "fox" in idx._postings          # the ANALYZED term is what got stored
    assert "Foxes" not in idx._postings    # the raw surface form never was
    # A `term` query does NOT analyze -> looks up "Foxes" -> finds nothing.
    assert term_query(idx, "Foxes") == []
    assert term_query(idx, "fox") == [0, 1]        # the analyzed term does match
    # A `match` query analyzes "Foxes" -> "fox" -> hits, and scores them.
    matched = {d for d, _ in idx.search("Foxes")}
    assert matched == {0, 1}, matched
    print("  term('Foxes') -> [] (raw form absent); term('fox') -> [0, 1]")
    print("  match('Foxes') analyzes to 'fox' -> hits {0, 1}")
    print("  [ok] same analyzer at index+query time, or the query silently misses")


def demo_filter_context_is_cacheable_and_unscored() -> None:
    print("\nDemo 7: filter context is unscored AND cacheable (query cache)")
    idx = build_index()
    cache = QueryCache()
    first = filter_docs(idx, "category", "tech", cache)
    assert first == [3, 4]                          # docs 3,4 are category=tech
    assert cache.misses == 1 and cache.hits == 0    # cold: computed once
    again = filter_docs(idx, "category", "tech", cache)
    assert again == first
    assert cache.hits == 1                          # warm: served from cache
    # The filter result carries NO score — it's a set of ids, not (id, score).
    assert all(isinstance(d, int) for d in first)
    # Contrast: search() runs in QUERY context and DOES attach BM25 scores.
    scored = idx.search("index")
    assert all(isinstance(s, float) for _, s in scored)
    print(f"  filter category=tech -> {first} (miss then HIT: "
          f"{cache.misses} miss / {cache.hits} hit)")
    print("  [ok] filters are boolean+cacheable; only the query context is scored")


def demo_bm25_saturation_and_length_norm() -> None:
    print("\nDemo 8: BM25 saturates TF and penalizes length (pure formula)")
    idf, avgdl, dl = 2.0, 10.0, 10       # hold everything but the varied knob
    # TF saturation: the jump from tf=1->2 dwarfs tf=9->10.
    delta_early = (bm25_term_score(idf, 2, dl, avgdl)
                   - bm25_term_score(idf, 1, dl, avgdl))
    delta_late = (bm25_term_score(idf, 10, dl, avgdl)
                  - bm25_term_score(idf, 9, dl, avgdl))
    assert delta_late < delta_early, (delta_early, delta_late)
    # Length normalization: same tf, a LONGER doc scores LOWER.
    short = bm25_term_score(idf, tf=3, dl=5, avgdl=avgdl)
    long_ = bm25_term_score(idf, tf=3, dl=40, avgdl=avgdl)
    assert long_ < short, (short, long_)
    # Plain TF-IDF (unbounded TF) would grow linearly and never saturate.
    tfidf_delta_early = idf * (2 - 1)
    tfidf_delta_late = idf * (10 - 9)
    assert tfidf_delta_early == tfidf_delta_late     # each occurrence adds equally
    print(f"  BM25 TF gain 1->2 = {delta_early:.3f}, 9->10 = {delta_late:.3f} "
          f"(saturates); plain TF-IDF adds {idf:.1f} EVERY time")
    print(f"  same tf=3: short doc {short:.3f} > long doc {long_:.3f} (length norm)")
    print("  [ok] k1 saturates repetition; b penalizes length; TF-IDF does neither")


def demo_how_real_elasticsearch_differs() -> None:
    """One honest print about the gap between this model and production ES."""
    print(
        "[note] How the real system differs: real Elasticsearch stores postings "
        "in compressed on-disk Lucene segments (skip lists, FST term "
        "dictionaries, block-packed positions), and aggregations read columnar "
        "doc_values on disk rather than the Python dicts here. Analyzers are "
        "configurable pipelines (char filters, tokenizers, token filters: "
        "lowercase, stop, Snowball stemmer, synonyms, ngrams), and the query DSL "
        "supports phrase/boolean/fuzzy/boosting we don't implement. The query "
        "cache, circuit breakers, and the whole distributed layer (shards, "
        "refresh, translog, replication, query-then-fetch) are Day 29b. This "
        "file runs the retrieval MATH for real and models the query SEMANTICS."
    )


def main() -> None:
    demo_inverted_index_and_analyzer()
    demo_bm25_ranking()
    demo_idf_rare_terms_win()
    demo_length_normalization()
    demo_aggregations()
    demo_analyzer_mismatch_returns_nothing()
    demo_filter_context_is_cacheable_and_unscored()
    demo_bm25_saturation_and_length_norm()
    demo_how_real_elasticsearch_differs()
    print("\nAll demos passed — the inverted index + BM25 ranking ran FOR REAL.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - The RETRIEVAL MATH here is the real thing: this is genuinely how Lucene/
#   Elasticsearch score with BM25 (same IDF/TF-saturation/length-norm formula,
#   default k1=1.2, b=0.75). What we simplify is the PLUMBING, not the algorithm.
# - Real ES stores postings in compressed on-disk segments (skip lists, FST term
#   dictionaries), splits an index into SHARDS across nodes, and each query is
#   scatter-gather + merge across shards with replicas for HA. We run one in-memory
#   index. Indexing is near-real-time (a ~1s refresh) and eventually consistent.
# - Analyzers in ES are configurable pipelines (char filters, tokenizers, token
#   filters: lowercase, stop, snowball stemmer, synonyms, n-grams); we ship a
#   tiny lowercase+stop+suffix-stem analyzer. Queries also support phrase/boolean/
#   fuzzy/boosting we don't implement.
# - Because it is a derived, near-real-time, non-transactional store, ES is a
#   SEARCH LAYER, not a system of record: index INTO it from your authoritative DB
#   and reindex on drift. That architectural point is the one to say out loud.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An INVERTED INDEX maps term -> postings (docs + term frequency), so a query
#   looks up terms instead of scanning documents — that is why search is fast.
# - The ANALYZER (lowercase, tokenize, stopwords, stem) must run identically at
#   index time and query time; a mismatch silently drops matches. It is the most
#   common "why doesn't my search work" bug.
# - Relevance = BM25: IDF rewards RARE terms, TF rewards repetition with
#   DIMINISHING returns (k1 saturation), and b length-normalizes so long docs
#   don't win by size. A doc's score is the SUM of BM25 over matched query terms.
#   This file computes it for real. Plain TF-IDF's TF is UNBOUNDED — that's the
#   keyword-stuffing hole BM25's saturation closes.
# - `match` analyzes its input; `term` does not. A `term` query on a `text`
#   field usually returns NOTHING because the field stored the analyzed term.
#   Almost every field wants BOTH a `text` and a `keyword` multi-field.
# - QUERY context is scored (BM25); FILTER context is a boolean, unscored, and
#   CACHEABLE — put date ranges / status flags / tenant ids in a filter.
# - AGGREGATIONS and SORTS read columnar DOC_VALUES (doc->value), NOT the
#   inverted index (term->docs) — which is why you can aggregate a `keyword` but
#   not a `text` field without fielddata (a heap bomb, now caught by a breaker).
# - PATHOLOGY: dynamic mapping over user-supplied keys causes MAPPING EXPLOSION —
#   thousands of fields bloat the cluster state and destabilize the master. Cap
#   with index.mapping.total_fields.limit; use strict/`flattened` mappings.
# - Elasticsearch is a near-real-time, eventually-consistent SEARCH LAYER, not a
#   transactional source of truth. Keep authoritative data in your primary store
#   and INDEX INTO ES; on disagreement, the primary wins and you reindex.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Elasticsearch Guide — Text analysis concepts — the analyzer pipeline
#   (char filters, tokenizer, token filters) that builds the inverted
#   index taught here —
#   https://www.elastic.co/guide/en/elasticsearch/reference/current/analysis-concepts.html
# - Elasticsearch docs — Similarity (BM25) — the k1/b saturation and
#   length-normalization knobs on the default BM25 scorer —
#   https://www.elastic.co/docs/reference/elasticsearch/index-settings/similarity
# - Elastic blog — "Practical BM25, Part 2" — a from-scratch derivation of
#   the BM25 formula and what each variable does —
#   https://www.elastic.co/blog/practical-bm25-part-2-the-bm25-algorithm-and-its-variables
# - Robertson, S. & Zaragoza, H., "The Probabilistic Relevance Framework:
#   BM25 and Beyond" (2009) — the formal derivation of BM25 from
#   probabilistic IR — https://www.staff.city.ac.uk/~sbrp622/papers/foundations_bm25_review.pdf
# =============================================================================
