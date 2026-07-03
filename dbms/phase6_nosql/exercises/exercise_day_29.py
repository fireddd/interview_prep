"""
Exercise — Day 29: Elasticsearch — Inverted Index & BM25 Scoring

Asked (in various forms) at: Amazon, Uber, Airbnb, Shopify.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a real inverted index with BM25 ranking over a small doc set. This one
genuinely runs the search algorithm — no engine simulated. Deterministic, stdlib.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does an inverted index map, and why does it make search fast?
Q2. Why must the analyzer run identically at index time and query time?
Q3. In BM25, what do IDF, the k1 parameter, and the b parameter each control?
Q4. Why is a rare query term more valuable to relevance than a common one?
Q5. Why is Elasticsearch usually NOT your system of record?

--- ANSWERS ---
A1. term -> postings list (the docs containing it, plus term frequency). A query
    looks up terms and scores the small candidate set instead of scanning every
    document, so retrieval is fast.
A2. If the two differ, analyzed query terms won't match the analyzed index terms
    (e.g. "Foxes" vs "fox"), so relevant docs silently fail to match.
A3. IDF weights rare terms higher (more discriminating). k1 controls term-frequency
    SATURATION (diminishing returns of repeating a term). b controls length
    normalization (0 = ignore length, 1 = fully penalize long docs).
A4. A rare term (high IDF) appears in few documents, so matching it is strong
    evidence a doc is relevant; a common term barely distinguishes documents.
A5. It is near-real-time (a refresh delay), eventually consistent, and not
    transactional. Keep authoritative data in a primary store and index INTO ES;
    on disagreement the primary wins and you reindex.

=============================================================================
YOUR TASK
=============================================================================
Implement:
  analyze(text) -> lowercase + split on non-letters + drop stopwords (given set).
  Index.add(doc_id, text); Index.search(query) -> [(doc_id, score)] desc by score.
  Use BM25 with k1=1.2, b=0.75:
    idf(t)   = ln(1 + (N - n_t + 0.5)/(n_t + 0.5))
    score    = sum over query terms of idf * f*(k1+1) / (f + k1*(1-b + b*dl/avgdl))
"""

from __future__ import annotations

import math
from collections import defaultdict


STOPWORDS = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "on"}


def analyze(text: str) -> list[str]:
    # TODO(you): lowercase, tokenize on non-letters, drop stopwords
    raise NotImplementedError


class Index:
    def __init__(self, k1: float = 1.2, b: float = 0.75):
        raise NotImplementedError

    def add(self, doc_id: int, text: str) -> None:
        raise NotImplementedError

    def search(self, query: str) -> list[tuple[int, float]]:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_analyze(text: str) -> list[str]:
    tokens, word = [], []
    for ch in text.lower():
        if ch.isalpha():
            word.append(ch)
        elif word:
            tokens.append("".join(word))
            word = []
    if word:
        tokens.append("".join(word))
    return [t for t in tokens if t not in STOPWORDS]


class _RefIndex:
    def __init__(self, k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.doc_len: dict[int, int] = {}

    def add(self, doc_id: int, text: str) -> None:
        terms = _ref_analyze(text)
        self.doc_len[doc_id] = len(terms)
        tf: dict[str, int] = defaultdict(int)
        for t in terms:
            tf[t] += 1
        for term, f in tf.items():
            self.postings[term].append((doc_id, f))

    def _avgdl(self) -> float:
        return sum(self.doc_len.values()) / len(self.doc_len) if self.doc_len else 1.0

    def _idf(self, term: str) -> float:
        n = len(self.postings.get(term, []))
        if n == 0:
            return 0.0
        N = len(self.doc_len)
        return math.log(1 + (N - n + 0.5) / (n + 0.5))

    def search(self, query: str) -> list[tuple[int, float]]:
        avgdl = self._avgdl()
        scores: dict[int, float] = defaultdict(float)
        for term in _ref_analyze(query):
            idf = self._idf(term)
            for doc_id, f in self.postings.get(term, []):
                dl = self.doc_len[doc_id]
                denom = f + self.k1 * (1 - self.b + self.b * dl / avgdl)
                scores[doc_id] += idf * (f * (self.k1 + 1)) / denom
        return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


# =============================================================================
# TESTS
# =============================================================================

def _build(IndexCls) -> "object":
    idx = IndexCls()
    idx.add(0, "The quick brown fox")
    idx.add(1, "A quick quick fox is a fast fox")
    idx.add(2, "The lazy dog sleeps")
    idx.add(3, "an inverted index powers fast full text search")
    return idx


def _run(analyze_fn, IndexCls) -> None:
    assert analyze_fn("The Quick Brown Fox") == ["quick", "brown", "fox"]
    idx = _build(IndexCls)
    ranked = idx.search("quick fox")
    # doc1 has higher tf for both terms and is short -> ranks first
    assert ranked[0][0] == 1, ranked
    assert {d for d, _ in ranked} == {0, 1}          # only matching docs
    assert ranked[0][1] > ranked[1][1]               # strictly ordered
    # a term in no doc contributes nothing / returns empty
    assert idx.search("aardvark") == []


def tests() -> None:
    _run(_ref_analyze, _RefIndex)
    try:
        _run(analyze, Index)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
