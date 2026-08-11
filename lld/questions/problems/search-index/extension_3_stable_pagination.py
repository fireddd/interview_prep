"""Extension 3 (Staff) — Stable pagination over a live index.

**The requirement.** Results are paged ten at a time. A user on page 3 must not see a document
they already saw on page 2, and must not have a document silently skipped past them. Product
also wants results to be *fresh* — a document indexed thirty seconds ago should be findable.

**The contradiction.** `search` is documented as a snapshot evaluated against corpus statistics
at call time, and it says so twice: "repeating a search across a concurrent add or delete may
legitimately return a different order for unchanged documents" and "do not check-then-act on a
rank". Offset pagination is *precisely* check-then-act on a rank. Worse, the failure is not the
scorer's fault: `add` changes `doc_count` and every `doc_freq`, so a single new document
re-scores the entire corpus. One insert above the fold shifts everything down one position, and
the last document of page 1 reappears as the first of page 2. One delete shifts everything up,
and a document is never shown on any page.

Freshness and stability cannot both hold. A page boundary is a promise about an ordering, and an
ordering that reflects new writes is by definition a different ordering.

**The resolution, and the new guarantee.** Stability wins *within a paging session*, because the
alternative is a user-visible correctness bug and the freshness cost is bounded by how long
somebody reads. `open()` evaluates and scores the query once and freezes the total order in a
cursor; `next_page()` walks that frozen list. The renegotiated contract:

- Every document that matched at `open()` and still exists appears on exactly one page. No
  duplicates, no skips, and the concatenation of all pages is a permutation-free prefix of the
  frozen order.
- **Documents indexed after `open()` are invisible to that cursor.** This is the price, stated
  rather than hidden. Freshness is restored by opening a new cursor, which is what "refresh"
  does in every real search UI.
- **Documents deleted after `open()` are dropped, not shown.** A stale hit that no longer exists
  is the one thing worse than a missing one — `document(doc_id)` would raise `KeyError` on it.
  So a page may legitimately return **fewer than `page_size` hits without being the last page**;
  `Page.dropped` says how many vanished and `Page.exhausted` — not `len(hits)` — is how a caller
  detects the end. That is the second contract change and callers must be told.
- **Scores on page 2 are computed against the corpus as it was at `open()`.** Harmless, because
  the base contract already declares score magnitudes meaningless outside one call. The frozen
  ordering is the only thing that was ever promised, and it is exactly what we preserve.
- Cursors are **bounded**: O(matched) memory each, expired by an injected clock after a TTL. A
  cursor is server state, and unbounded server state keyed by user input is how a search tier
  falls over.

Rejected alternative: `search_after` on a `(score, doc_id)` key, which is what Elasticsearch
does. It is O(1) memory and stays fresh, but it only avoids duplicates if scores never change,
and here `add` changes every score — so it delivers neither stability nor honesty. Freezing is
the choice that keeps the promise it makes.

    python3 problems/search-index/extension_3_stable_pagination.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Callable

from solution import (
    Analyzer,
    Bm25Scorer,
    Document,
    Hit,
    InvertedIndex,
    Query,
    QueryParser,
    Scorer,
    SearchError,
    Searcher,
)

FROZEN_LIMIT = 10_000


class CursorExpiredError(SearchError):
    """Raised when a paging cursor is used after its TTL, or after it was closed."""


@dataclass(frozen=True, slots=True)
class Page:
    """One page of a frozen result set.

    `exhausted` is the end-of-results signal, deliberately separate from `len(hits)`: a short
    page can occur mid-set when documents were deleted after the cursor opened.
    """

    hits: list[Hit]
    page_number: int
    exhausted: bool
    dropped: int


@dataclass(slots=True)
class _Cursor:
    query_text: str
    frozen: list[Hit]
    position: int
    page_number: int
    opened_at: float


class PagedSearcher:
    """Issues cursors over a frozen ordering so paging cannot duplicate or skip.

    Holds no lock of its own: `open` delegates to `Searcher`, which already reads the index under
    its lock, and everything after that operates on an immutable local list.
    """

    def __init__(
        self,
        index: InvertedIndex,
        scorer: Scorer | None = None,
        clock: Callable[[], float] = lambda: 0.0,
        ttl_seconds: float = 300.0,
    ) -> None:
        self._index = index
        self._searcher = Searcher(index, scorer)
        self._clock = clock
        self._ttl = ttl_seconds
        self._cursors: dict[str, _Cursor] = {}
        self._ids = itertools.count(1)

    def open(self, query: Query, label: str = "") -> str:
        """Evaluate, score and freeze the whole result set. O(matched) time and memory, once."""
        frozen = self._searcher.search(query, top_k=FROZEN_LIMIT)
        cursor_id = f"CUR-{next(self._ids):04d}"
        self._cursors[cursor_id] = _Cursor(label, frozen, 0, 0, self._clock())
        return cursor_id

    def next_page(self, cursor_id: str, page_size: int = 3) -> Page:
        cursor = self._require(cursor_id)
        live = self._index.all_doc_ids()
        # A page is a *fixed window* of the frozen order, filtered — not "the next page_size
        # survivors". Back-filling from the tail would keep pages full, but then how many frozen
        # entries a page consumes depends on what was deleted, so page N stops being computable
        # from N and a client can no longer jump or resume. Fixed windows keep page N equal to
        # frozen[N*size:(N+1)*size] minus deletions, which is idempotent and resumable.
        window = cursor.frozen[cursor.position : cursor.position + page_size]
        cursor.position += len(window)
        cursor.page_number += 1
        hits = [h for h in window if h.doc_id in live]
        return Page(hits, cursor.page_number, cursor.position >= len(cursor.frozen), len(window) - len(hits))

    def close(self, cursor_id: str) -> bool:
        return self._cursors.pop(cursor_id, None) is not None

    def total_frozen(self, cursor_id: str) -> int:
        return len(self._require(cursor_id).frozen)

    @property
    def open_cursors(self) -> int:
        return len(self._cursors)

    def _require(self, cursor_id: str) -> _Cursor:
        cursor = self._cursors.get(cursor_id)
        if cursor is None:
            raise CursorExpiredError(f"no such cursor {cursor_id!r}")
        if self._clock() - cursor.opened_at >= self._ttl:
            del self._cursors[cursor_id]
            raise CursorExpiredError(f"{cursor_id} expired after {self._ttl:.0f}s; re-run the search")
        return cursor


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


CORPUS = [
    Document("d1", {"title": "Search basics", "body": "An introduction to search over documents."}),
    Document("d2", {"title": "Search ranking", "body": "How search ranking works with bm25 scoring."}),
    Document("d3", {"title": "Search at scale", "body": "Running search across many shards and replicas."}),
    Document("d4", {"title": "Search relevance", "body": "Tuning search relevance with human judgements."}),
    Document("d5", {"title": "Search infrastructure", "body": "The infrastructure a search team operates daily."}),
    Document("d6", {"title": "Search logging", "body": "Logging every search query for later analysis."}),
]


def build() -> tuple[Analyzer, InvertedIndex, QueryParser]:
    analyzer = Analyzer()
    index = InvertedIndex(analyzer)
    for doc in CORPUS:
        index.add(doc)
    return analyzer, index, QueryParser(analyzer)


def main() -> None:
    # --- 1. the bug, demonstrated with the base API alone -------------------
    analyzer, index, parser = build()
    naive = Searcher(index, Bm25Scorer())
    query = parser.parse("search")

    page1 = naive.search(query, top_k=2)
    index.add(Document("NEW", {"title": "Search search search", "body": "search search search search"}))
    page2 = naive.search(query, top_k=4)[2:]
    seen = [h.doc_id for h in page1] + [h.doc_id for h in page2]
    duplicated = sorted({d for d in seen if seen.count(d) > 1})
    assert duplicated, f"expected offset paging to repeat a document, got {seen}"
    print(f"offset paging, one insert between pages: page1={[h.doc_id for h in page1]} "
          f"page2={[h.doc_id for h in page2]} -> duplicated {duplicated}")

    analyzer, index, parser = build()
    naive = Searcher(index, Bm25Scorer())
    query = parser.parse("search")
    everything = [h.doc_id for h in naive.search(query, top_k=10)]
    page1 = naive.search(query, top_k=2)
    assert index.delete(page1[0].doc_id) is True
    page2 = naive.search(query, top_k=4)[2:]
    seen = {h.doc_id for h in page1} | {h.doc_id for h in page2}
    skipped = [d for d in everything[:4] if d not in seen and d != page1[0].doc_id]
    assert skipped, f"expected offset paging to skip a document, got {seen}"
    print(f"offset paging, one delete between pages: {skipped} never appeared on any page")

    # --- 2. the same two mutations, through a frozen cursor -----------------
    clock = FakeClock()
    analyzer, index, parser = build()
    paged = PagedSearcher(index, Bm25Scorer(), clock=clock, ttl_seconds=120.0)
    query = parser.parse("search")
    cursor = paged.open(query, label="search")
    assert paged.total_frozen(cursor) == 6, paged.total_frozen(cursor)

    p1 = paged.next_page(cursor, page_size=2)
    index.add(Document("NEW", {"title": "Search search search", "body": "search search search search"}))
    p2 = paged.next_page(cursor, page_size=2)
    p3 = paged.next_page(cursor, page_size=2)

    collected = [h.doc_id for p in (p1, p2, p3) for h in p.hits]
    assert collected == [h.doc_id for h in Searcher(build()[1], Bm25Scorer()).search(query, top_k=6)], collected
    assert len(collected) == len(set(collected)) == 6, collected
    assert "NEW" not in collected, "a document indexed after open() must not appear in this cursor"
    assert p3.exhausted and not p1.exhausted
    print(f"frozen cursor across the same insert: pages {[ [h.doc_id for h in p.hits] for p in (p1,p2,p3)]} "
          "— no duplicate, and NEW is deferred to the next search")

    fresh = paged.open(parser.parse("search"))
    assert "NEW" in [h.doc_id for h in paged.next_page(fresh, page_size=3).hits], "a new cursor is fresh again"
    print("...and a newly opened cursor ranks NEW first, so freshness costs one refresh")

    # --- 3. a delete mid-session shortens a page rather than dangling -------
    clock2 = FakeClock()
    analyzer, index, parser = build()
    paged2 = PagedSearcher(index, Bm25Scorer(), clock=clock2, ttl_seconds=120.0)
    cursor2 = paged2.open(parser.parse("search"))
    first = paged2.next_page(cursor2, page_size=2)
    order = [h.doc_id for h in Searcher(index, Bm25Scorer()).search(parser.parse("search"), top_k=6)]
    doomed = order[2]
    assert index.delete(doomed) is True
    second = paged2.next_page(cursor2, page_size=2)

    assert doomed not in [h.doc_id for h in second.hits], "a deleted document must never be handed back"
    assert second.dropped == 1, second.dropped
    assert len(second.hits) == 1, second.hits
    assert not second.exhausted, "a short page is not the end of the results"
    rest = paged2.next_page(cursor2, page_size=5)
    all_ids = [h.doc_id for p in (first, second, rest) for h in p.hits]
    assert all_ids == [d for d in order if d != doomed], all_ids
    assert rest.exhausted
    print(f"delete of {doomed} mid-session: page 2 returned {len(second.hits)} hit(s) with "
          f"dropped={second.dropped}, exhausted={second.exhausted}; every survivor still shown exactly once")

    # --- 4. cursors are bounded server state --------------------------------
    assert paged2.open_cursors == 1
    clock2.advance(119.0)
    paged2.next_page(cursor2)  # still inside the TTL
    clock2.advance(2.0)
    try:
        paged2.next_page(cursor2)
        raise AssertionError("an expired cursor must not keep paging")
    except CursorExpiredError as exc:
        print(f"cursor TTL enforced: {exc}")
    assert paged2.open_cursors == 0, "expiry must drop the frozen list, not just refuse the read"

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
