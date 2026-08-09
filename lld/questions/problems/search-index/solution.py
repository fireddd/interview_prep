"""Search Index Engine — an in-memory inverted index with a pluggable scoring model.

Central abstraction: the `InvertedIndex`, a term -> `PostingList` map built by an `Analyzer`
pipeline (tokenizer + a chain of `TokenFilter`s). Queries are a small algebra (`TermQuery`,
`AndQuery`, `OrQuery`, `NotQuery`) evaluated against posting lists, then ranked by a `Scorer`.

Patterns: Strategy (Scorer: TF-IDF vs BM25), Chain of Responsibility (TokenFilter pipeline),
Composite + Interpreter (the Query tree), Builder (IndexWriter). A single RWLock-ish RLock
guards the index because indexing and search interleave on shared dicts.
"""

from __future__ import annotations

import math
import re
import threading
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Mapping, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SearchError(Exception):
    """Base class for every failure this engine raises."""


class UnknownDocumentError(SearchError):
    """No document indexed under that id."""


class DuplicateDocumentError(SearchError):
    """Raised when a doc id is indexed twice without an explicit delete."""


class UnknownFieldError(SearchError):
    """Raised when a query names a field that no analyzer was configured for."""


# ---------------------------------------------------------------------------
# Analysis pipeline: tokenizer + filter chain
# ---------------------------------------------------------------------------

_WORD = re.compile(r"[a-z0-9']+")


class TokenFilter(ABC):
    """One link in the analysis chain. Consumes tokens, emits tokens."""

    @abstractmethod
    def apply(self, tokens: Iterable[str]) -> Iterator[str]: ...


class LowercaseFilter(TokenFilter):
    def apply(self, tokens: Iterable[str]) -> Iterator[str]:
        return (t.lower() for t in tokens)


class StopWordFilter(TokenFilter):
    DEFAULT = frozenset({"a", "an", "and", "the", "of", "to", "in", "is", "for", "on"})

    def __init__(self, words: frozenset[str] = DEFAULT) -> None:
        self._words = words

    def apply(self, tokens: Iterable[str]) -> Iterator[str]:
        return (t for t in tokens if t not in self._words)


class PorterLiteStemFilter(TokenFilter):
    """A deliberately tiny suffix stripper. Real systems use Snowball; the seam is the point."""

    _SUFFIXES = ("ational", "ing", "ies", "ers", "er", "es", "s")

    def apply(self, tokens: Iterable[str]) -> Iterator[str]:
        for token in tokens:
            for suffix in self._SUFFIXES:
                if len(token) > len(suffix) + 2 and token.endswith(suffix):
                    token = token[: -len(suffix)]
                    break
            yield token


class Analyzer:
    """Tokenizer plus an ordered filter chain. Indexing and querying must share one."""

    def __init__(self, filters: Sequence[TokenFilter] | None = None) -> None:
        self._filters: tuple[TokenFilter, ...] = tuple(
            filters if filters is not None else (LowercaseFilter(), StopWordFilter(), PorterLiteStemFilter())
        )

    def analyze(self, text: str) -> list[str]:
        tokens: Iterable[str] = _WORD.findall(text.lower())
        for token_filter in self._filters:
            tokens = token_filter.apply(tokens)
        return list(tokens)


# ---------------------------------------------------------------------------
# Documents and posting lists
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Document:
    doc_id: str
    fields: Mapping[str, str]


@dataclass(slots=True)
class Posting:
    """One document's occurrence record for one term."""

    doc_id: str
    term_freq: int = 0
    positions: list[int] = field(default_factory=list)


class PostingList:
    """Postings for a single term, kept sorted by doc id so intersection is a merge."""

    __slots__ = ("_by_doc",)

    def __init__(self) -> None:
        self._by_doc: dict[str, Posting] = {}

    def add(self, doc_id: str, position: int) -> None:
        posting = self._by_doc.get(doc_id)
        if posting is None:
            posting = self._by_doc[doc_id] = Posting(doc_id)
        posting.term_freq += 1
        posting.positions.append(position)

    def remove(self, doc_id: str) -> None:
        self._by_doc.pop(doc_id, None)

    def doc_ids(self) -> set[str]:
        return set(self._by_doc)

    def term_freq(self, doc_id: str) -> int:
        posting = self._by_doc.get(doc_id)
        return posting.term_freq if posting else 0

    @property
    def doc_freq(self) -> int:
        return len(self._by_doc)

    def __bool__(self) -> bool:
        return bool(self._by_doc)


# ---------------------------------------------------------------------------
# Scoring strategies
# ---------------------------------------------------------------------------


class Scorer(ABC):
    """Ranking seam. Given corpus statistics, score one (term, doc) pair."""

    @abstractmethod
    def score(self, index: InvertedIndex, term: str, doc_id: str) -> float: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class TfIdfScorer(Scorer):
    """Classic log-scaled tf times smoothed idf, length-normalised."""

    def score(self, index: InvertedIndex, term: str, doc_id: str) -> float:
        tf = index.term_freq(term, doc_id)
        if tf == 0:
            return 0.0
        idf = math.log((index.doc_count + 1) / (index.doc_freq(term) + 1)) + 1.0
        return (1.0 + math.log(tf)) * idf / math.sqrt(index.doc_length(doc_id) or 1)


class Bm25Scorer(Scorer):
    """Okapi BM25: saturating tf, explicit length normalisation via b."""

    def __init__(self, k1: float = 1.2, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b

    def score(self, index: InvertedIndex, term: str, doc_id: str) -> float:
        tf = index.term_freq(term, doc_id)
        if tf == 0:
            return 0.0
        n, df = index.doc_count, index.doc_freq(term)
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        dl, avgdl = index.doc_length(doc_id), index.avg_doc_length
        denom = tf + self.k1 * (1 - self.b + self.b * dl / (avgdl or 1))
        return idf * tf * (self.k1 + 1) / denom


# ---------------------------------------------------------------------------
# The index
# ---------------------------------------------------------------------------


class InvertedIndex:
    """term -> PostingList, plus the corpus statistics every scorer needs.

    Thread safety: one RLock guards `_terms`, `_lengths` and `_docs`. Indexing mutates all
    three and search reads all three, so a partially applied document must never be visible.
    """

    def __init__(self, analyzer: Analyzer | None = None) -> None:
        self._analyzer = analyzer or Analyzer()
        self._terms: dict[str, PostingList] = defaultdict(PostingList)
        self._lengths: dict[str, int] = {}
        self._docs: dict[str, Document] = {}
        self._lock = threading.RLock()

    # -- write path --------------------------------------------------------
    def add(self, doc: Document) -> None:
        with self._lock:
            if doc.doc_id in self._docs:
                raise DuplicateDocumentError(f"{doc.doc_id!r} already indexed; delete first")
            length = 0
            for text in doc.fields.values():
                for position, term in enumerate(self._analyzer.analyze(text), start=length):
                    self._terms[term].add(doc.doc_id, position)
                    length += 1
            self._docs[doc.doc_id] = doc
            self._lengths[doc.doc_id] = length

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            if doc_id not in self._docs:
                return False
            for postings in self._terms.values():
                postings.remove(doc_id)
            del self._docs[doc_id]
            del self._lengths[doc_id]
            return True

    # -- read path ---------------------------------------------------------
    def postings(self, term: str) -> PostingList:
        with self._lock:
            return self._terms.get(term, PostingList())

    def all_doc_ids(self) -> set[str]:
        with self._lock:
            return set(self._docs)

    def document(self, doc_id: str) -> Document:
        with self._lock:
            try:
                return self._docs[doc_id]
            except KeyError as exc:
                raise UnknownDocumentError(doc_id) from exc

    def term_freq(self, term: str, doc_id: str) -> int:
        return self.postings(term).term_freq(doc_id)

    def doc_freq(self, term: str) -> int:
        return self.postings(term).doc_freq

    def doc_length(self, doc_id: str) -> int:
        with self._lock:
            return self._lengths.get(doc_id, 0)

    @property
    def doc_count(self) -> int:
        with self._lock:
            return len(self._docs)

    @property
    def avg_doc_length(self) -> float:
        with self._lock:
            return (sum(self._lengths.values()) / len(self._lengths)) if self._lengths else 0.0

    def analyze(self, text: str) -> list[str]:
        return self._analyzer.analyze(text)


# ---------------------------------------------------------------------------
# Query algebra (Composite + Interpreter)
# ---------------------------------------------------------------------------


class Query(ABC):
    """A node in the boolean query tree."""

    @abstractmethod
    def matches(self, index: InvertedIndex) -> set[str]: ...

    @abstractmethod
    def terms(self) -> set[str]: ...


@dataclass(frozen=True, slots=True)
class TermQuery(Query):
    term: str

    def matches(self, index: InvertedIndex) -> set[str]:
        return index.postings(self.term).doc_ids()

    def terms(self) -> set[str]:
        return {self.term}


@dataclass(frozen=True, slots=True)
class AndQuery(Query):
    children: tuple[Query, ...]

    def matches(self, index: InvertedIndex) -> set[str]:
        if not self.children:
            return set()
        # Intersect smallest-first: the cheapest ordering for posting-list merges.
        results = sorted((c.matches(index) for c in self.children), key=len)
        out = results[0]
        for other in results[1:]:
            out &= other
        return out

    def terms(self) -> set[str]:
        return set().union(*(c.terms() for c in self.children)) if self.children else set()


@dataclass(frozen=True, slots=True)
class OrQuery(Query):
    children: tuple[Query, ...]

    def matches(self, index: InvertedIndex) -> set[str]:
        out: set[str] = set()
        for child in self.children:
            out |= child.matches(index)
        return out

    def terms(self) -> set[str]:
        return set().union(*(c.terms() for c in self.children)) if self.children else set()


@dataclass(frozen=True, slots=True)
class NotQuery(Query):
    """Pure negation is unbounded, so it is only meaningful under an AND. We scope it to
    the whole corpus here and let AndQuery's intersection do the narrowing."""

    child: Query

    def matches(self, index: InvertedIndex) -> set[str]:
        return index.all_doc_ids() - self.child.matches(index)

    def terms(self) -> set[str]:
        return set()


# ---------------------------------------------------------------------------
# Searcher
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Hit:
    doc_id: str
    score: float


class QueryParser:
    """Turns `python AND (index OR search) NOT java` style text into a Query tree.

    Deliberately minimal: uppercase AND/OR/NOT operators, no parentheses. It exists to show
    that parsing is separate from evaluation, not to be a real grammar.
    """

    def __init__(self, analyzer: Analyzer) -> None:
        self._analyzer = analyzer

    def parse(self, text: str) -> Query:
        tokens = text.split()
        positives: list[Query] = []
        negatives: list[Query] = []
        mode = "AND"
        or_group: list[Query] = []
        for token in tokens:
            if token in {"AND", "OR", "NOT"}:
                mode = token
                continue
            analyzed = self._analyzer.analyze(token)
            if not analyzed:
                continue
            node: Query = TermQuery(analyzed[0])
            if mode == "NOT":
                negatives.append(node)
            elif mode == "OR" and (or_group or positives):
                if not or_group:
                    or_group.append(positives.pop())
                or_group.append(node)
            else:
                if or_group:
                    positives.append(OrQuery(tuple(or_group)))
                    or_group = []
                positives.append(node)
            mode = "AND"
        if or_group:
            positives.append(OrQuery(tuple(or_group)))
        clauses = list(positives) + [NotQuery(n) for n in negatives]
        if not clauses:
            raise UnknownFieldError("query analyzed to zero terms")
        return AndQuery(tuple(clauses))


class Searcher:
    """Evaluates a Query and ranks the surviving doc ids with the injected Scorer."""

    def __init__(self, index: InvertedIndex, scorer: Scorer | None = None) -> None:
        self._index = index
        self._scorer = scorer or Bm25Scorer()

    def search(self, query: Query, top_k: int = 10) -> list[Hit]:
        matched = query.matches(self._index)
        terms = query.terms()
        hits = [
            Hit(doc_id, sum(self._scorer.score(self._index, t, doc_id) for t in terms))
            for doc_id in matched
        ]
        hits.sort(key=lambda h: (-h.score, h.doc_id))
        return hits[:top_k]

    @property
    def scorer_name(self) -> str:
        return self._scorer.name


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

CORPUS = [
    Document("d1", {"title": "Python search engines", "body": "Building a search index in Python is fun."}),
    Document("d2", {"title": "Java indexing", "body": "Lucene is the canonical Java search index library."}),
    Document("d3", {"title": "Search ranking", "body": "BM25 ranks search results better than raw tf idf."}),
    Document("d4", {"title": "Python data", "body": "Pandas, numpy and Python for tabular data work."}),
    Document("d5", {"title": "Index internals", "body": "An inverted index maps terms to posting lists."}),
]


def demo() -> None:
    analyzer = Analyzer()
    index = InvertedIndex(analyzer)
    for doc in CORPUS:
        index.add(doc)
    print(f"indexed {index.doc_count} documents, avg length {index.avg_doc_length:.1f} tokens")

    stem = analyzer.analyze("searching")[0]
    assert analyzer.analyze("search") == [stem], "stemmer must fold search/searching together"
    print(f"analyzer folds 'searching' and 'search' to the same term: {stem!r}")

    # --- boolean retrieval -------------------------------------------------
    parser = QueryParser(analyzer)
    q = parser.parse("python search")
    matched = q.matches(index)
    assert matched == {"d1"}, f"AND of python+search should be d1 only, got {matched}"
    print(f"'python search' (implicit AND) -> {sorted(matched)}")

    q_or = parser.parse("python OR java")
    assert q_or.matches(index) == {"d1", "d2", "d4"}, "OR should union the three docs"
    print(f"'python OR java' -> {sorted(q_or.matches(index))}")

    q_not = parser.parse("search NOT python")
    matched_not = q_not.matches(index)
    assert "d1" not in matched_not and "d3" in matched_not, "NOT must exclude the python doc"
    print(f"'search NOT python' -> {sorted(matched_not)}")

    # --- ranking: the two scorers disagree, and that is the point ----------
    for scorer in (TfIdfScorer(), Bm25Scorer()):
        hits = Searcher(index, scorer).search(TermQuery(analyzer.analyze("index")[0]), top_k=3)
        rendered = ", ".join(f"{h.doc_id}={h.score:.3f}" for h in hits)
        print(f"{scorer.name:<12} top hits for 'index': {rendered}")
        assert hits and hits[0].score > 0, "a matching term must score above zero"

    bm25 = Searcher(index, Bm25Scorer())
    hits = bm25.search(parser.parse("search"), top_k=5)
    assert len(hits) >= 3, "several docs mention search"
    assert all(hits[i].score >= hits[i + 1].score for i in range(len(hits) - 1)), "hits must be sorted"
    print(f"BM25 ranked {len(hits)} hits for 'search'; best is {hits[0].doc_id}")

    # --- rare terms must outrank common ones -------------------------------
    rare = index.doc_freq(analyzer.analyze("lucene")[0])
    common = index.doc_freq(analyzer.analyze("search")[0])
    assert rare < common, "lucene appears in fewer docs than search"
    print(f"idf sanity: df(lucene)={rare} < df(search)={common}, so lucene discriminates more")

    # --- edge case 1: duplicate document id --------------------------------
    try:
        index.add(Document("d1", {"title": "clone"}))
        raise AssertionError("re-indexing d1 should have been rejected")
    except DuplicateDocumentError as exc:
        print(f"duplicate rejected: {exc}")

    # --- edge case 2: delete must purge every posting list ------------------
    before = index.doc_freq(analyzer.analyze("python")[0])
    assert index.delete("d4") is True, "d4 existed"
    after = index.doc_freq(analyzer.analyze("python")[0])
    assert after == before - 1, "deleting d4 must drop it from the python posting list"
    assert index.delete("d4") is False, "second delete is a no-op"
    print(f"deleted d4: df(python) {before} -> {after}, corpus now {index.doc_count} docs")

    # --- edge case 3: a query of only stop words analyzes to nothing --------
    try:
        parser.parse("the of and")
        raise AssertionError("stop-word-only query should raise")
    except UnknownFieldError:
        print("stop-word-only query 'the of and' correctly rejected as empty")

    print("all search index invariants hold")


if __name__ == "__main__":
    demo()
