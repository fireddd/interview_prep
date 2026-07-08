"""
=============================================================================
Day 29 — Elasticsearch: Inverted Index, Analyzers, BM25 Relevance, Aggregations
=============================================================================

Probed at: Amazon, Uber, Airbnb, Shopify, Elastic — anywhere with a search box or
a log platform. The interviewer wants two things: (1) can you explain HOW an
inverted index + relevance scoring turns text into ranked results, and (2) do you
know that search is usually a LAYER over your system of record, not the truth.

UNLIKE the other files in this phase, this one GENUINELY RUNS FOR REAL. An
inverted index with BM25 scoring is just an ALGORITHM — no server needed. We
build a real index over a small document set, tokenize/analyze the text, score
queries with BM25, and rank results. The only thing simulated is the distributed
plumbing (shards, cluster); the retrieval math is the actual thing.

-----------------------------------------------------------------------------
THE INVERTED INDEX
-----------------------------------------------------------------------------
A forward index maps doc -> its terms. An INVERTED index flips it: term -> the
list of docs (a POSTINGS list) that contain it, plus the term frequency in each.

    "quick" -> [(doc1, tf=2), (doc3, tf=1)]
    "fox"   -> [(doc1, tf=1)]

A query for "quick fox" fetches the postings for "quick" and "fox", intersects/
unions them, and scores each candidate. This is why search is fast: you never
scan documents, you look up terms.

-----------------------------------------------------------------------------
ANALYZERS / TOKENIZATION
-----------------------------------------------------------------------------
Text is ANALYZED before indexing AND before querying (the same way, or results
won't match): lowercase, split on non-letters (tokenize), drop STOP WORDS
("the", "a"), optionally STEM ("running" -> "run"). "The Quick Brown Foxes" might
analyze to ["quick", "brown", "fox"]. Get this wrong and a query silently fails
to match. We implement lowercase + tokenize + stopwords + a tiny stemmer.

-----------------------------------------------------------------------------
RELEVANCE: TF-IDF -> BM25 (the real scoring function)
-----------------------------------------------------------------------------
Not all matches are equal. Two intuitions:
  TF  (term frequency): a doc mentioning "fox" 5 times is more about foxes than
      one mentioning it once — but with DIMINISHING returns.
  IDF (inverse document frequency): a term in FEW docs ("aardvark") is more
      discriminating than a common one ("data"); rare terms score higher.

BM25 is the modern default (what Elasticsearch/Lucene use). For query term t in
document d:

    IDF(t) = ln( 1 + (N - n_t + 0.5) / (n_t + 0.5) )
    score(t,d) = IDF(t) * ( f(t,d) * (k1 + 1) )
                          / ( f(t,d) + k1 * (1 - b + b * |d| / avgdl) )

  N = total docs, n_t = docs containing t, f(t,d) = term freq in d, |d| = doc
  length, avgdl = average doc length. k1 (~1.2) controls TF saturation; b (~0.75)
  controls length normalization (long docs don't win just by being long).
  A document's score for a query = SUM of BM25 over the query terms it matches.

-----------------------------------------------------------------------------
AGGREGATIONS
-----------------------------------------------------------------------------
Beyond ranking, ES computes AGGREGATIONS over the matching set: term buckets
("how many results per category"), metrics (avg price), date histograms. This is
what powers facets/analytics dashboards on top of search.

-----------------------------------------------------------------------------
WHEN SEARCH != PRIMARY STORE
-----------------------------------------------------------------------------
Elasticsearch is near-real-time (a ~1s refresh before a write is searchable),
eventually consistent, and NOT a transactional system of record. You keep the
authoritative data in Postgres/Dynamo and INDEX INTO ES (via CDC / a pipeline).
If ES and the DB disagree, the DB wins and you reindex. Treat it as a derived,
rebuildable read model — never the source of truth for money or accounts.
=============================================================================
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


def main() -> None:
    demo_inverted_index_and_analyzer()
    demo_bm25_ranking()
    demo_idf_rare_terms_win()
    demo_length_normalization()
    demo_aggregations()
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
#   This file computes it for real.
# - AGGREGATIONS (term buckets, avg/metric) run over the matching set and power
#   facets and analytics dashboards on top of ranked search.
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
