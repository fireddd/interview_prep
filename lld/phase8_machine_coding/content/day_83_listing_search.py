"""
=============================================================================
Day 83 — Listing Search with Filters (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Airbnb, Booking.com.

This is a 90-minute "machine coding" round. Marks are for a running demo, clean
SRP-respecting classes, and bolting on the mid-round "live extension" without
touching the search engine.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the search backend for a listings marketplace (Airbnb / Booking-style).
An in-memory catalog holds listings (id, city, price_per_night, guests,
amenities, rating). A search request composes any subset of FILTERS (city,
price range, minimum guests, required amenities, minimum rating), then applies a
multi-key SORT, then PAGINATION, returning the requested page plus the total
count of matches.

Filtering, sorting, and pagination are three separate, composable stages so
adding a new filter or sort key never touches the engine.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. In-memory catalog: add(listing); a listing has id, city, price_per_night,
   guests (capacity), amenities (a set), rating.
2. Composable filters, each a predicate/Strategy: CityFilter(city),
   PriceRangeFilter(min, max), MinGuestsFilter(n), AmenitiesFilter(required
   subset), MinRatingFilter(r). A search AND-combines whatever filters it is
   given. Adding a new filter type needs ZERO engine changes (OCP).
3. Multi-key sort via pluggable comparators, e.g. price ascending then rating
   descending. Sort keys are declared, not hardcoded in the engine.
4. Pagination: (page, page_size) returns that page of results AND the total
   number of matches (for "showing 1-20 of 137").

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. Python 3, standard library only. No external services.
- Deterministic and unattended: no input(), stable ordering (ties broken by id).

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Are filters AND-combined or OR-combined? (AND — every filter must pass.)
- Amenities: does the listing need ALL requested amenities or ANY? (ALL — the
  request set must be a subset of the listing's amenities.)
- Is price range inclusive on both ends? (Yes, [min, max] inclusive.)
- Page indexing: 1-based or 0-based? (1-based; page 1 is the first page.)
- What does an out-of-range page return? (Empty page, but the real total.)
- Is sort stable and deterministic? (Yes — final tiebreak on id.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Indexing / query optimization (linear scan is fine for the round).
- Relevance scoring / ranking models, personalization.
- Persistence, concurrency, availability/calendar, pricing rules.
- Fuzzy matching (exact city match; keyword filter is a live extension).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Add a geo-distance filter (within N km of a lat/lng)." Enabled by the Filter
  Strategy: implement one more Filter with a matches() predicate and pass it in.
  The engine does not change.
- "Add a free-text keyword filter over the title/description." Same seam — one
  more Filter subclass.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: Filter, SortSpec, Paginator, SearchEngine each own one job.
- Extensibility & OCP: new filter / sort key = zero engine edits.
- Correctness & edge cases: combined filters, multi-key sort direction,
  pagination boundaries, empty result, amenities-subset semantics.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  Listing            — immutable value object (dataclass).
  Filter (Strategy)  — matches(listing) -> bool. City/Price/Guests/Amenities/Rating.
  SortSpec           — (key_fn, descending) pair; a list = multi-key priority.
  SearchQuery        — bundles filters + sort specs + page + page_size.
  Page               — items + total + page + page_size (the response DTO).
  SearchEngine       — Facade: filter -> sort -> paginate pipeline.

Patterns & why:
  Strategy   — each Filter is an interchangeable predicate; new filter = new
               class, engine unchanged (OCP).
  Pipeline   — filter, sort, paginate are separate stages composed in order;
               each is independently testable and swappable.
  Facade     — SearchEngine.search(query) is the single public surface.
  DTO        — Page carries the page plus the true total for UI paging.

Why separate stages (vs one big function):
  Filtering, sorting, and pagination change for different reasons (new filter,
  new sort key, new page size). Keeping them separate means each varies without
  disturbing the others — SRP + OCP. A monolithic search() would need editing
  for every new capability.

TIME BUDGET (90 min):
  10 read/clarify + design classes
  15 Listing + Catalog + Filter Strategy hierarchy
  15 multi-key SortSpec + stable comparator
  10 Paginator + Page DTO
  15 SearchEngine pipeline + SearchQuery
  15 main() demo + asserts + geo/keyword live extension
  10 buffer / edge cases
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional


# --- Domain -----------------------------------------------------------------

@dataclass(frozen=True)
class Listing:
    id: str
    city: str
    price_per_night: float
    guests: int                       # max guest capacity
    amenities: frozenset[str] = field(default_factory=frozenset)
    rating: float = 0.0
    lat: float = 0.0                  # optional; used by the geo extension
    lng: float = 0.0
    title: str = ""                   # optional; used by the keyword extension


class Catalog:
    """In-memory store of listings. Single responsibility: hold + hand out
    listings. Search logic lives in the engine, not here."""

    def __init__(self):
        self._items: dict[str, Listing] = {}

    def add(self, listing: Listing) -> None:
        self._items[listing.id] = listing

    def all(self) -> list[Listing]:
        return list(self._items.values())


# --- Filters (Strategy) -----------------------------------------------------

class Filter(ABC):
    """A composable predicate over a listing. Add a new filter = a new subclass;
    the search engine never changes (Open/Closed Principle)."""

    @abstractmethod
    def matches(self, listing: Listing) -> bool: ...


class CityFilter(Filter):
    def __init__(self, city: str):
        self._city = city.lower()

    def matches(self, listing: Listing) -> bool:
        return listing.city.lower() == self._city


class PriceRangeFilter(Filter):
    def __init__(self, min_price: float = 0.0, max_price: float = float("inf")):
        self._min, self._max = min_price, max_price

    def matches(self, listing: Listing) -> bool:
        return self._min <= listing.price_per_night <= self._max


class MinGuestsFilter(Filter):
    def __init__(self, guests: int):
        self._guests = guests

    def matches(self, listing: Listing) -> bool:
        return listing.guests >= self._guests


class AmenitiesFilter(Filter):
    """Listing must have ALL requested amenities (request is a subset)."""

    def __init__(self, required):
        self._required = frozenset(a.lower() for a in required)

    def matches(self, listing: Listing) -> bool:
        have = {a.lower() for a in listing.amenities}
        return self._required <= have


class MinRatingFilter(Filter):
    def __init__(self, min_rating: float):
        self._min = min_rating

    def matches(self, listing: Listing) -> bool:
        return listing.rating >= self._min


# --- Sorting ----------------------------------------------------------------

@dataclass(frozen=True)
class SortSpec:
    """One sort key: a function to extract the sort value, and a direction.
    A list of SortSpecs is a priority order (first = primary key)."""
    key: Callable[[Listing], object]
    descending: bool = False


def _multi_key_sort(items: list[Listing], specs: list[SortSpec]) -> list[Listing]:
    """Stable multi-key sort by successive single-key passes.

    WHY LOWEST PRIORITY FIRST (the whole trick — and it's easy to get backwards):
    Python's sort is STABLE — records comparing equal on the current key keep
    the order they already had going in. We exploit that: run one pass PER key,
    from the LEAST important key up to the MOST important. Each later (more
    important) pass reorders by its own key but, on ties, PRESERVES the order the
    earlier (less important) passes established. So the last pass — the primary
    key — dominates, and every pass beneath it survives only as the tiebreaker.
    Result reads exactly like "primary, then secondary, then ...".

    WHY THE FORWARD ORDER (high -> low) IS WRONG:
    If you sorted by the PRIMARY key first and the secondary key last, the final
    (secondary) pass would be free to move rows across primary-key boundaries
    whenever their secondary keys differ — scrambling the primary ordering you
    just paid for. The high-priority order must be applied LAST so nothing after
    it can disturb it.

    TINY 2-KEY EXAMPLE — "price asc, then rating desc" on:
        A=(price 90, rating 4.5)
        B=(price 90, rating 4.9)
        C=(price 80, rating 4.0)

      CORRECT (low prio first): sort by rating desc, THEN price asc.
        after rating desc:  B(4.9), A(4.5), C(4.0)
        after price asc (stable): C(80), then the 90s keep B-before-A
          -> C(80), B(90,4.9), A(90,4.5)   # price asc, ties broken rating desc. RIGHT.

      BROKEN (high prio first): sort by price asc, THEN rating desc.
        after price asc:    C(80), A(90,4.5), B(90,4.9)
        after rating desc (stable): B(4.9), A(4.5), C(4.0)
          -> B(90), A(90), C(80)           # the final rating pass yanked C(80)
                                           # to the BOTTOM — price is no longer
                                           # sorted at all. WRONG.

    Final tiebreak on id makes the result fully deterministic (it's the very
    first, lowest-priority pass here, so any keys that tie on everything else
    fall back to id order)."""
    ordered = sorted(items, key=lambda l: l.id)  # deterministic base tiebreak
    for spec in reversed(specs):
        ordered = sorted(ordered, key=spec.key, reverse=spec.descending)
    return ordered


# --- Pagination -------------------------------------------------------------

@dataclass(frozen=True)
class Page:
    """Response DTO: the requested slice + everything the UI needs to paginate."""
    items: list[Listing]
    total: int          # total matches BEFORE pagination
    page: int           # 1-based
    page_size: int

    @property
    def num_pages(self) -> int:
        if self.page_size <= 0:
            return 0
        return (self.total + self.page_size - 1) // self.page_size


class Paginator:
    """Slices an ordered list into a 1-based page. Out-of-range -> empty page,
    but the total always reflects the true match count."""

    def paginate(self, items: list[Listing], page: int, page_size: int) -> Page:
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be >= 1")
        total = len(items)
        start = (page - 1) * page_size
        end = start + page_size
        return Page(items[start:end], total, page, page_size)


# --- Query + Engine (Facade) ------------------------------------------------

@dataclass
class SearchQuery:
    filters: list[Filter] = field(default_factory=list)
    sorts: list[SortSpec] = field(default_factory=list)
    page: int = 1
    page_size: int = 10


class SearchEngine:
    """Facade over the filter -> sort -> paginate pipeline. Each stage is a
    separate, independently testable concern."""

    def __init__(self, catalog: Catalog):
        self._catalog = catalog
        self._paginator = Paginator()

    def search(self, query: SearchQuery) -> Page:
        matched = self._apply_filters(self._catalog.all(), query.filters)
        ordered = _multi_key_sort(matched, query.sorts)
        return self._paginator.paginate(ordered, query.page, query.page_size)

    @staticmethod
    def _apply_filters(items: list[Listing], filters: list[Filter]) -> list[Listing]:
        # AND-combine: a listing survives only if every filter matches.
        return [l for l in items if all(f.matches(l) for f in filters)]


# --- Live-extension filters (added mid-round, engine untouched) -------------

class GeoDistanceFilter(Filter):
    """Within max_km of (lat, lng). Haversine on a spherical Earth."""

    _EARTH_KM = 6371.0

    def __init__(self, lat: float, lng: float, max_km: float):
        self._lat, self._lng, self._max_km = lat, lng, max_km

    def matches(self, listing: Listing) -> bool:
        return self._distance_km(listing) <= self._max_km

    def _distance_km(self, listing: Listing) -> float:
        from math import radians, sin, cos, asin, sqrt
        dlat = radians(listing.lat - self._lat)
        dlng = radians(listing.lng - self._lng)
        a = (sin(dlat / 2) ** 2
             + cos(radians(self._lat)) * cos(radians(listing.lat))
             * sin(dlng / 2) ** 2)
        return 2 * self._EARTH_KM * asin(sqrt(a))


class KeywordFilter(Filter):
    """Case-insensitive substring match over the listing title."""

    def __init__(self, keyword: str):
        self._kw = keyword.lower()

    def matches(self, listing: Listing) -> bool:
        return self._kw in listing.title.lower()


# --- Demo -------------------------------------------------------------------

def _seed() -> Catalog:
    cat = Catalog()
    cat.add(Listing("L1", "Paris", 120, 4, frozenset({"wifi", "kitchen"}), 4.8,
                    48.8566, 2.3522, "Cozy loft near Louvre"))
    cat.add(Listing("L2", "Paris", 90, 2, frozenset({"wifi"}), 4.5,
                    48.8600, 2.3400, "Studio by the Seine"))
    cat.add(Listing("L3", "Paris", 200, 6, frozenset({"wifi", "kitchen", "pool"}),
                    4.9, 48.8000, 2.4000, "Family flat with pool"))
    cat.add(Listing("L4", "London", 150, 4, frozenset({"wifi", "kitchen"}), 4.2,
                    51.5074, -0.1278, "Flat near Hyde Park"))
    cat.add(Listing("L5", "Paris", 90, 4, frozenset({"kitchen"}), 4.6,
                    48.8700, 2.3300, "Charming Montmartre apt"))
    return cat


def main() -> None:
    engine = SearchEngine(_seed())

    # ---- Single filter: city -------------------------------------------
    q = SearchQuery(filters=[CityFilter("Paris")], page=1, page_size=10)
    res = engine.search(q)
    assert res.total == 4                       # L1, L2, L3, L5
    assert {l.id for l in res.items} == {"L1", "L2", "L3", "L5"}
    print("[ok] city filter")

    # ---- Combined filters: Paris + price<=120 + >=4 guests + wifi -------
    q = SearchQuery(filters=[
        CityFilter("Paris"),
        PriceRangeFilter(0, 120),
        MinGuestsFilter(4),
        AmenitiesFilter({"wifi"}),
    ])
    res = engine.search(q)
    # L1 (120,4,wifi) yes; L2 (2 guests) no; L3 (200) no; L5 (no wifi) no
    assert {l.id for l in res.items} == {"L1"}
    print("[ok] AND-combined filters")

    # ---- Amenities subset semantics (need ALL requested) ---------------
    q = SearchQuery(filters=[AmenitiesFilter({"wifi", "pool"})])
    res = engine.search(q)
    assert {l.id for l in res.items} == {"L3"}   # only L3 has both
    print("[ok] amenities-subset (ALL required)")

    # ---- Multi-key sort: price asc, then rating desc -------------------
    q = SearchQuery(
        filters=[CityFilter("Paris")],
        sorts=[SortSpec(key=lambda l: l.price_per_night),
               SortSpec(key=lambda l: l.rating, descending=True)],
    )
    res = engine.search(q)
    # prices: L2=90,L5=90,L1=120,L3=200 ; tie at 90 -> rating desc: L5(4.6)>L2(4.5)
    assert [l.id for l in res.items] == ["L5", "L2", "L1", "L3"]
    print("[ok] multi-key sort (price asc, rating desc)")

    # ---- Pagination boundaries -----------------------------------------
    q = SearchQuery(filters=[CityFilter("Paris")],
                    sorts=[SortSpec(key=lambda l: l.id)],
                    page=1, page_size=2)
    p1 = engine.search(q)
    assert [l.id for l in p1.items] == ["L1", "L2"]
    assert p1.total == 4 and p1.num_pages == 2
    q.page = 2
    p2 = engine.search(q)
    assert [l.id for l in p2.items] == ["L3", "L5"]
    q.page = 3                                   # past the end
    p3 = engine.search(q)
    assert p3.items == [] and p3.total == 4      # empty page, true total
    print("[ok] pagination boundaries + out-of-range page")

    # ---- Empty result ---------------------------------------------------
    q = SearchQuery(filters=[CityFilter("Tokyo")])
    res = engine.search(q)
    assert res.items == [] and res.total == 0 and res.num_pages == 0
    print("[ok] empty result")

    # ---- LIVE EXTENSION: geo-distance filter, zero engine change -------
    # Center on the Louvre; keep only listings within ~3 km.
    q = SearchQuery(filters=[
        CityFilter("Paris"),
        GeoDistanceFilter(lat=48.8606, lng=2.3376, max_km=3.0),
    ])
    res = engine.search(q)
    ids = {l.id for l in res.items}
    assert "L1" in ids and "L2" in ids           # both near the center
    assert "L3" not in ids                        # ~5 km away, filtered out
    print("[ok] geo-distance live extension")

    # ---- LIVE EXTENSION: keyword filter, same seam ---------------------
    q = SearchQuery(filters=[KeywordFilter("pool")])
    res = engine.search(q)
    assert {l.id for l in res.items} == {"L3"}    # only L3's title mentions pool
    print("[ok] keyword live extension")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Filters are a Strategy family: each is a matches() predicate, AND-combined
#   by the engine. Adding geo-distance or keyword search mid-round is one new
#   Filter subclass passed into the query — the engine is never edited (OCP).
# - Search is a three-stage PIPELINE: filter -> sort -> paginate. Each stage
#   changes for a different reason and is independently testable (SRP). A single
#   monolithic search() would need editing for every new capability.
# - Multi-key sort = a list of (key_fn, descending) SortSpecs applied stably
#   from lowest to highest priority, with a final id tiebreak for full
#   determinism. Sort keys are declared by the caller, not baked into the engine.
# - Pagination returns a Page DTO carrying the slice AND the true total match
#   count, so the UI can render "showing 1-20 of 137" and out-of-range pages
#   come back empty without losing the total.
# - The Catalog only stores; the SearchEngine only orchestrates. Clean seams
#   mean each concern (storage, filtering, sorting, paging) evolves alone.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Inverted index — the term->postings structure that powers
#   keyword search —
#   https://en.wikipedia.org/wiki/Inverted_index
# - Wikipedia: Faceted search — combining filters and facets on top of the
#   base search —
#   https://en.wikipedia.org/wiki/Faceted_search
# =============================================================================
