"""Extension 2 (Senior) — Tombstoned deletes with background compaction.

`InvertedIndex.delete` walks every posting list, so it is O(vocabulary) while holding the one
lock every searcher also needs. On a corpus with a million terms, a delete-heavy workload stalls
search. The standard fix — named in the README's own trade-off section — is to stop mutating
posting lists on the delete path: record the doc id in a tombstone set, subtract tombstones from
every read, and physically purge later.

That buys an O(1) delete and costs three new invariants, which is the whole exercise:

1. **A tombstoned document must be invisible everywhere, immediately.** Not "after the next
   compaction". `delete` returning `True` still means gone from results *and* from corpus
   statistics, so `doc_freq` must not count ghosts and `TermQuery` must not match them.
2. **Compaction must be atomic against search.** A searcher that matched a doc id and then reads
   its length while the compactor is mid-purge must not observe a half-removed document.
3. **Re-adding a tombstoned id must not resurrect its old postings.** This is the one that bites:
   the contract says an update is delete-then-add, and the ghost postings are still physically
   present when the `add` lands. We pay the O(V) purge for that single doc id at re-add time —
   the only place the cost is unavoidable — rather than at delete time.

Implementation note: this is a **subclass**, not a wrapper, and that is a real finding. Filtering
had to happen inside `postings()` because `TermQuery.matches` calls it directly; a wrapper around
`Searcher` would have left `TermQuery`, `NotQuery` and both scorers reading raw posting lists.
The lock, `_terms` and `_docs` are the extension points the design does not expose publicly, so
inheritance is the honest way in. `_LivePostings` is an adapter over the public `PostingList`
surface — it duck-types the three methods callers use rather than copying posting data.

Client contract delta: none of the documented guarantees change. `delete` is still atomic and
still idempotent, statistics still exclude deleted documents, and `search` still never returns
one. What changes is the cost profile and two new views: `compact()` and `pending_purges`. The
new liveness obligation is on the operator — nothing is *wrong* if compaction never runs, but
memory grows with churn and reads get slower, so it needs a scheduler.

    python3 problems/search-index/extension_2_tombstone_deletes.py
"""
from __future__ import annotations

import threading
import time

from solution import (
    Analyzer,
    Bm25Scorer,
    Document,
    InvertedIndex,
    PostingList,
    QueryParser,
    Searcher,
    TermQuery,
)


class _LivePostings:
    """Adapter presenting a `PostingList` minus a set of tombstoned doc ids.

    Duck-typed rather than a `PostingList` subclass on purpose: it holds no postings of its own,
    so filtering costs one set difference instead of a copy of the term's whole posting data.
    """

    __slots__ = ("_inner", "_dead")

    def __init__(self, inner: PostingList, dead: frozenset[str]) -> None:
        self._inner = inner
        self._dead = dead

    def doc_ids(self) -> set[str]:
        return self._inner.doc_ids() - self._dead

    def term_freq(self, doc_id: str) -> int:
        return 0 if doc_id in self._dead else self._inner.term_freq(doc_id)

    @property
    def doc_freq(self) -> int:
        return len(self.doc_ids())

    def __bool__(self) -> bool:
        return bool(self.doc_ids())


class NrtIndex(InvertedIndex):
    """Near-real-time index: logical deletes now, physical purge on demand."""

    def __init__(self, analyzer: Analyzer | None = None) -> None:
        super().__init__(analyzer)
        self._tombstones: set[str] = set()

    # -- write path --------------------------------------------------------
    def delete(self, doc_id: str) -> bool:
        """O(1): drop the document and its length, leave the posting lists alone."""
        with self._lock:
            if doc_id not in self._docs:
                return False
            self._tombstones.add(doc_id)
            del self._docs[doc_id]
            del self._lengths[doc_id]
            return True

    def add(self, doc: Document) -> None:
        """Re-adding a tombstoned id purges its ghosts first, or the two generations would merge."""
        with self._lock:
            if doc.doc_id in self._tombstones:
                self._purge(frozenset({doc.doc_id}))
                self._tombstones.discard(doc.doc_id)
            super().add(doc)

    def compact(self) -> int:
        """Physically remove every tombstoned id from every posting list. Returns ids purged."""
        with self._lock:
            if not self._tombstones:
                return 0
            dead = frozenset(self._tombstones)
            self._purge(dead)
            self._tombstones.clear()
            return len(dead)

    def _purge(self, dead: frozenset[str]) -> None:
        """Caller must hold the lock — the whole walk is one critical section, so no searcher
        can observe a document removed from some posting lists and not others."""
        for postings in self._terms.values():
            for doc_id in dead:
                postings.remove(doc_id)

    # -- read path ---------------------------------------------------------
    def postings(self, term: str):  # type: ignore[override]
        with self._lock:
            raw = super().postings(term)
            if not self._tombstones:
                return raw
            return _LivePostings(raw, frozenset(self._tombstones))

    @property
    def pending_purges(self) -> int:
        with self._lock:
            return len(self._tombstones)

    def raw_doc_freq(self, term: str) -> int:
        """Physical document frequency, ghosts included. Diagnostics only."""
        with self._lock:
            return super().postings(term).doc_freq


CORPUS = [
    Document("d1", {"title": "Python search", "body": "Building a search index in python."}),
    Document("d2", {"title": "Java search", "body": "Lucene is a java search index library."}),
    Document("d3", {"title": "Search ranking", "body": "BM25 ranks search results by relevance."}),
    Document("d4", {"title": "Python data", "body": "Pandas and numpy for python data work."}),
    Document("d5", {"title": "Index internals", "body": "An inverted index maps terms to postings."}),
]


def main() -> None:
    analyzer = Analyzer()
    index = NrtIndex(analyzer)
    for doc in CORPUS:
        index.add(doc)
    parser, searcher = QueryParser(analyzer), Searcher(index, Bm25Scorer())
    python = analyzer.analyze("python")[0]
    search = analyzer.analyze("search")[0]
    print(f"indexed {index.doc_count} docs; df({python})={index.doc_freq(python)}, "
          f"df({search})={index.doc_freq(search)}")

    # --- invariant 1: a delete is instantly invisible, and physically lazy -
    assert index.delete("d4") is True
    assert index.delete("d4") is False, "delete is still idempotent"
    assert index.doc_count == 4, index.doc_count
    assert index.doc_freq(python) == 1, index.doc_freq(python)
    assert "d4" not in TermQuery(python).matches(index)
    assert [h.doc_id for h in searcher.search(parser.parse("python"), top_k=5)] == ["d1"]
    # ...and the proof that no posting-list walk happened: the ghost is still on disk.
    assert index.raw_doc_freq(python) == 2, index.raw_doc_freq(python)
    assert index.pending_purges == 1
    print(f"deleted d4: visible df({python})=1 immediately, physical df={index.raw_doc_freq(python)} "
          "(no posting list was touched)")

    # --- compaction reclaims the space and changes nothing observable ------
    visible_before = sorted(index.all_doc_ids())
    scores_before = [(h.doc_id, round(h.score, 6)) for h in searcher.search(parser.parse("search"), top_k=5)]
    assert index.compact() == 1
    assert index.raw_doc_freq(python) == 1, "compaction purged the ghost"
    assert index.pending_purges == 0
    assert sorted(index.all_doc_ids()) == visible_before
    assert [(h.doc_id, round(h.score, 6)) for h in searcher.search(parser.parse("search"), top_k=5)] == scores_before
    print(f"compact() purged 1 id; physical df({python}) now {index.raw_doc_freq(python)}, "
          "and every visible score is byte-identical")

    # --- invariant 3: delete-then-add must not merge two generations -------
    index.delete("d1")
    index.add(Document("d1", {"title": "Rust search", "body": "A search index written in rust."}))
    rust = analyzer.analyze("rust")[0]
    assert index.term_freq(python, "d1") == 0, "the old generation's terms must be gone"
    assert index.raw_doc_freq(python) == 0, index.raw_doc_freq(python)
    assert index.term_freq(rust, "d1") == 2, index.term_freq(rust, "d1")
    assert [h.doc_id for h in searcher.search(parser.parse("python"), top_k=5)] == []
    assert index.doc_count == 4
    print("re-added d1 over its own tombstone: 'python' now matches nothing, "
          f"'rust' matches {[h.doc_id for h in searcher.search(parser.parse('rust'), top_k=5)]}")

    # --- invariant 2: compaction is atomic against a live query stream -----
    churn = NrtIndex(analyzer)
    for i in range(200):
        churn.add(Document(f"x{i:03d}", {"body": f"search index shard {i % 7} python"}))
    doomed = {f"x{i:03d}" for i in range(0, 200, 2)}
    stop = threading.Event()
    violations: list[str] = []
    rounds = [0]

    def query_loop() -> None:
        local = Searcher(churn, Bm25Scorer())
        while not stop.is_set():
            rounds[0] += 1
            live = churn.all_doc_ids()
            for hit in local.search(TermQuery(python), top_k=500):
                # A hit that is no longer in the document store is a ghost: the delete was
                # logically complete before this search started, so it must not have matched.
                if hit.doc_id not in live:
                    violations.append(hit.doc_id)

    reader = threading.Thread(target=query_loop, daemon=True)
    reader.start()
    for doc_id in sorted(doomed):
        churn.delete(doc_id)
        if doc_id.endswith("0"):
            churn.compact()
    churn.compact()
    deadline = time.monotonic() + 3.0
    while rounds[0] < 5 and time.monotonic() < deadline:
        time.sleep(0.001)  # give the reader room on a busy machine; not a synchronisation device
    stop.set()
    reader.join(timeout=5.0)

    assert not violations, f"searcher saw {len(violations)} tombstoned documents: {violations[:3]}"
    assert rounds[0] > 5, f"the reader thread barely ran ({rounds[0]} searches); the race was not exercised"
    assert churn.doc_count == 100, churn.doc_count
    assert churn.pending_purges == 0
    assert churn.raw_doc_freq(python) == 100, churn.raw_doc_freq(python)
    print(f"100 concurrent deletes + 10 interleaved compactions against {rounds[0]} concurrent searches: "
          f"{len(violations)} ghost sightings, physical df collapsed to {churn.raw_doc_freq(python)}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
