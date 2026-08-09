"""Extension 1 (SDE-1) — Synonym folding in the analysis chain.

Users type `js`, the corpus says `javascript`, and nothing matches. The fix belongs in the
analysis chain, not in the query parser and not in the scorer: `Analyzer` already pipes tokens
through an ordered tuple of `TokenFilter`s, and indexing and querying share one `Analyzer`
instance, so a rewrite inserted there is automatically applied on both sides. That symmetry is
the entire reason this is a five-line class instead of a query-rewriting layer.

The one real design choice is **fold to a canonical term (1:1) rather than expand to several
(1:N)**. `InvertedIndex.add` derives token positions by enumerating what the analyzer emits, so a
filter that emits two tokens for one input inflates `doc_length` and shifts every later position —
which would silently corrupt the length normalisation both scorers rely on and break the phrase
queries the positions were recorded for. Folding keeps the chain 1:1 and the statistics honest.

Client contract delta: none. `add`, `parse` and `search` are untouched; `analyze` — which the
contract exposes precisely so a caller can see what a string becomes — now reports that `"js"`
becomes `"javascript"`. The honest cost is that the synonym table is part of the analyzer, so
editing it is analyzer drift: already-indexed documents were folded under the old table and the
corpus must be re-indexed, exactly as the README warns for stop words and stemming.

    python3 problems/search-index/extension_1_synonym_filter.py
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence

from solution import (
    Analyzer,
    Bm25Scorer,
    Document,
    InvertedIndex,
    LowercaseFilter,
    PorterLiteStemFilter,
    QueryParser,
    Searcher,
    StopWordFilter,
    TokenFilter,
)


class SynonymFilter(TokenFilter):
    """Folds every surface form of a concept onto one canonical term.

    Each group is written head-first: the first entry is the canonical term, the rest are
    variants. Nothing outside the table is touched, so the filter is a no-op on the 99% of the
    vocabulary nobody has an opinion about.
    """

    def __init__(self, groups: Iterable[Sequence[str]]) -> None:
        self._canonical: dict[str, str] = {}
        for group in groups:
            head, *variants = group
            for variant in (head, *variants):
                self._canonical[variant.lower()] = head.lower()

    def apply(self, tokens: Iterable[str]) -> Iterator[str]:
        # Exactly one token out for every token in: positions and doc_length stay truthful.
        return (self._canonical.get(t, t) for t in tokens)

    def __len__(self) -> int:
        return len(self._canonical)


GROUPS = [
    ("javascript", "js", "ecmascript"),
    ("kubernetes", "k8s"),
    ("database", "db", "datastore"),
]

CORPUS = [
    Document("d1", {"title": "JavaScript at scale", "body": "Typed JavaScript keeps a big app sane."}),
    Document("d2", {"title": "Learning JS", "body": "A short JS tutorial for beginners."}),
    Document("d3", {"title": "ECMAScript modules", "body": "How ecmascript modules load in a browser."}),
    Document("d4", {"title": "Running k8s", "body": "Operating a Kubernetes cluster without crying."}),
    Document("d5", {"title": "Picking a db", "body": "Choosing a database for a write heavy service."}),
    Document("d6", {"title": "Python typing", "body": "Gradual types in a large Python codebase."}),
]


def build_analyzer(with_synonyms: bool) -> Analyzer:
    """Same chain both ways; the synonym link is inserted before stemming so that a variant and
    its canonical form reach the stemmer identically ('k8s' -> 'kubernetes' -> 'kubernet')."""
    filters: list[TokenFilter] = [LowercaseFilter(), StopWordFilter()]
    if with_synonyms:
        filters.append(SynonymFilter(GROUPS))
    filters.append(PorterLiteStemFilter())
    return Analyzer(filters)


def build_index(analyzer: Analyzer) -> InvertedIndex:
    index = InvertedIndex(analyzer)
    for doc in CORPUS:
        index.add(doc)
    return index


def main() -> None:
    plain = build_analyzer(with_synonyms=False)
    folded = build_analyzer(with_synonyms=True)
    baseline, index = build_index(plain), build_index(folded)

    # --- the fold itself ---------------------------------------------------
    assert folded.analyze("js") == ["javascript"], folded.analyze("js")
    assert folded.analyze("ECMAScript") == ["javascript"], folded.analyze("ECMAScript")
    assert folded.analyze("k8s") == folded.analyze("Kubernetes") == ["kubernet"], folded.analyze("k8s")
    assert plain.analyze("js") == ["js"], "without the filter the two stay different terms"
    print(f"analyze('js')  plain -> {plain.analyze('js')}   folded -> {folded.analyze('js')}")
    print(f"analyze('k8s') plain -> {plain.analyze('k8s')}  folded -> {folded.analyze('k8s')}")

    # --- recall: one query now reaches all three spellings -----------------
    before = Searcher(baseline, Bm25Scorer()).search(QueryParser(plain).parse("js"), top_k=10)
    after = Searcher(index, Bm25Scorer()).search(QueryParser(folded).parse("js"), top_k=10)
    assert [h.doc_id for h in before] == ["d2"], before
    assert sorted(h.doc_id for h in after) == ["d1", "d2", "d3"], after
    assert index.doc_freq("javascript") == 3, index.doc_freq("javascript")
    print(f"query 'js': plain matched {[h.doc_id for h in before]}, folded matched "
          f"{sorted(h.doc_id for h in after)}")

    # --- the 1:1 property, which is what keeps the statistics honest -------
    for doc in CORPUS:
        assert index.doc_length(doc.doc_id) == baseline.doc_length(doc.doc_id), doc.doc_id
    assert index.avg_doc_length == baseline.avg_doc_length
    print(f"doc lengths identical to the unfolded index (avg {index.avg_doc_length:.1f} tokens): "
          "folding is a rewrite, not an expansion")

    # --- symmetry: the same table applies at index time and at query time --
    assert index.term_freq("kubernet", "d4") == 2, index.term_freq("kubernet", "d4")
    hits = Searcher(index, Bm25Scorer()).search(QueryParser(folded).parse("k8s"), top_k=5)
    assert [h.doc_id for h in hits] == ["d4"], hits
    print("d4 wrote 'k8s' in the title and 'Kubernetes' in the body; both landed on one term "
          f"(tf={index.term_freq('kubernet', 'd4')})")

    # --- and a term nobody declared a synonym for is untouched -------------
    assert folded.analyze("python") == plain.analyze("python") == ["python"]
    assert index.doc_freq("python") == baseline.doc_freq("python") == 1
    print("terms outside the table analyse exactly as before")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
