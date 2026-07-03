"""
Machine Coding Exercise — Day 83: Listing Search with Filters
Time limit: 90 minutes

Asked (in various forms) at: Airbnb, Booking.com.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the search backend for a listings marketplace. An in-memory catalog holds
listings (id, city, price_per_night, guests, amenities, rating). A search
composes any subset of FILTERS, applies a multi-key SORT, then PAGINATES,
returning the requested page plus the total match count. Filtering, sorting, and
pagination are three separate composable stages.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Catalog.add(listing); listing = id, city, price_per_night, guests (capacity),
   amenities (set), rating.
2. Composable filters, each a Strategy predicate: CityFilter, PriceRangeFilter,
   MinGuestsFilter, AmenitiesFilter (require ALL of a subset), MinRatingFilter.
   Search AND-combines whatever filters it gets. New filter = zero engine edits.
3. Multi-key sort via pluggable comparators (e.g. price asc then rating desc).
4. Pagination (page 1-based, page_size) returns the page AND the total count of
   matches; out-of-range page returns empty with the true total.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
Pure in-memory, Python 3 stdlib only, deterministic (ties broken by id), no input().

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Add a geo-distance filter (within N km of a lat/lng) OR a free-text keyword
filter WITHOUT changing the search engine — prove the Filter Strategy seam holds.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (Filter / SortSpec / Paginator / engine) |
extensibility & OCP (new filter = zero engine edits) | correctness & edge cases
(combined filters, sort direction, pagination boundaries, empty result,
amenities-subset) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why make each filter its own class instead of passing flags into one big
    search(city=..., min_price=..., ...) method?
Q2. To sort by price ASC then rating DESC with a stable sort, in which order do
    you apply the keys and why?
Q3. Why must the paginated response carry the total count separately from the
    returned page items?
Q4. What makes AmenitiesFilter a "subset" check, and does the listing need ANY
    or ALL of the requested amenities?
Q5. How do you guarantee a fully deterministic result order across runs?

--- ANSWERS ---
A1. Open/Closed: a new filter is a new class, the engine is untouched. One giant
    method must be edited (and re-tested) for every new criterion, and its
    signature grows without bound. Separate predicates also compose freely.
A2. Apply the LOWEST-priority key first and the primary key LAST. A stable sort
    preserves the earlier ordering among equal primary keys, so sorting by
    rating desc first, then price asc, yields "price asc, rating desc within
    equal price".
A3. The page holds only page_size items, but the UI needs the full count to show
    "1-20 of 137" and compute the number of pages. The total is the match count
    BEFORE slicing.
A4. It checks that the REQUESTED amenity set is a subset of the listing's
    amenities — i.e. the listing must have ALL requested amenities (not any).
A5. Break every tie deterministically: sort on a unique field (id) as the base
    order before applying the declared sort keys with a stable sort.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass(frozen=True)
class Listing:
    id: str
    city: str
    price_per_night: float
    guests: int
    amenities: frozenset = field(default_factory=frozenset)
    rating: float = 0.0
    lat: float = 0.0
    lng: float = 0.0
    title: str = ""


class Catalog:
    def __init__(self):
        # TODO(you): store listings by id
        raise NotImplementedError

    def add(self, listing: Listing) -> None:
        raise NotImplementedError

    def all(self) -> list:
        raise NotImplementedError


class Filter(ABC):
    @abstractmethod
    def matches(self, listing: Listing) -> bool: ...


class CityFilter(Filter):
    # TODO(you): match listing.city (case-insensitive)
    def matches(self, listing: Listing) -> bool:
        raise NotImplementedError


class PriceRangeFilter(Filter):
    # TODO(you): inclusive [min, max]
    def matches(self, listing: Listing) -> bool:
        raise NotImplementedError


class MinGuestsFilter(Filter):
    def matches(self, listing: Listing) -> bool:
        raise NotImplementedError


class AmenitiesFilter(Filter):
    # TODO(you): listing must have ALL requested amenities (subset check)
    def matches(self, listing: Listing) -> bool:
        raise NotImplementedError


class MinRatingFilter(Filter):
    def matches(self, listing: Listing) -> bool:
        raise NotImplementedError


@dataclass(frozen=True)
class SortSpec:
    key: Callable[[Listing], object]
    descending: bool = False


class SearchEngine:
    def __init__(self, catalog: Catalog):
        # TODO(you): keep the catalog + a paginator
        raise NotImplementedError

    def search(self, query) -> object:
        # TODO(you): filter -> multi-key sort -> paginate; return a Page
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _Catalog:
    def __init__(self):
        self._items: dict = {}

    def add(self, listing: Listing) -> None:
        self._items[listing.id] = listing

    def all(self) -> list:
        return list(self._items.values())


class _CityFilter(Filter):
    def __init__(self, city: str):
        self._city = city.lower()

    def matches(self, listing: Listing) -> bool:
        return listing.city.lower() == self._city


class _PriceRangeFilter(Filter):
    def __init__(self, lo: float = 0.0, hi: float = float("inf")):
        self._lo, self._hi = lo, hi

    def matches(self, listing: Listing) -> bool:
        return self._lo <= listing.price_per_night <= self._hi


class _MinGuestsFilter(Filter):
    def __init__(self, guests: int):
        self._g = guests

    def matches(self, listing: Listing) -> bool:
        return listing.guests >= self._g


class _AmenitiesFilter(Filter):
    def __init__(self, required):
        self._req = frozenset(a.lower() for a in required)

    def matches(self, listing: Listing) -> bool:
        return self._req <= {a.lower() for a in listing.amenities}


class _MinRatingFilter(Filter):
    def __init__(self, r: float):
        self._r = r

    def matches(self, listing: Listing) -> bool:
        return listing.rating >= self._r


def _multi_key_sort(items: list, specs: list) -> list:
    ordered = sorted(items, key=lambda l: l.id)
    for spec in reversed(specs):
        ordered = sorted(ordered, key=spec.key, reverse=spec.descending)
    return ordered


@dataclass(frozen=True)
class _Page:
    items: list
    total: int
    page: int
    page_size: int

    @property
    def num_pages(self) -> int:
        if self.page_size <= 0:
            return 0
        return (self.total + self.page_size - 1) // self.page_size


class _Paginator:
    def paginate(self, items: list, page: int, page_size: int) -> _Page:
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be >= 1")
        start = (page - 1) * page_size
        return _Page(items[start:start + page_size], len(items), page, page_size)


@dataclass
class _Query:
    filters: list = field(default_factory=list)
    sorts: list = field(default_factory=list)
    page: int = 1
    page_size: int = 10


class _Engine:
    def __init__(self, catalog: _Catalog):
        self._catalog = catalog
        self._paginator = _Paginator()

    def search(self, query: _Query) -> _Page:
        matched = [l for l in self._catalog.all()
                   if all(f.matches(l) for f in query.filters)]
        ordered = _multi_key_sort(matched, query.sorts)
        return self._paginator.paginate(ordered, query.page, query.page_size)


class _GeoDistanceFilter(Filter):
    _EARTH_KM = 6371.0

    def __init__(self, lat: float, lng: float, max_km: float):
        self._lat, self._lng, self._max = lat, lng, max_km

    def matches(self, listing: Listing) -> bool:
        from math import radians, sin, cos, asin, sqrt
        dlat = radians(listing.lat - self._lat)
        dlng = radians(listing.lng - self._lng)
        a = (sin(dlat / 2) ** 2
             + cos(radians(self._lat)) * cos(radians(listing.lat))
             * sin(dlng / 2) ** 2)
        return 2 * self._EARTH_KM * asin(sqrt(a)) <= self._max


class _KeywordFilter(Filter):
    def __init__(self, keyword: str):
        self._kw = keyword.lower()

    def matches(self, listing: Listing) -> bool:
        return self._kw in listing.title.lower()


# =============================================================================
# TESTS
# =============================================================================

def _seed() -> _Catalog:
    c = _Catalog()
    c.add(Listing("L1", "Paris", 120, 4, frozenset({"wifi", "kitchen"}), 4.8,
                  48.8566, 2.3522, "Cozy loft near Louvre"))
    c.add(Listing("L2", "Paris", 90, 2, frozenset({"wifi"}), 4.5,
                  48.8600, 2.3400, "Studio by the Seine"))
    c.add(Listing("L3", "Paris", 200, 6, frozenset({"wifi", "kitchen", "pool"}),
                  4.9, 48.8000, 2.4000, "Family flat with pool"))
    c.add(Listing("L4", "London", 150, 4, frozenset({"wifi", "kitchen"}), 4.2,
                  51.5074, -0.1278, "Flat near Hyde Park"))
    c.add(Listing("L5", "Paris", 90, 4, frozenset({"kitchen"}), 4.6,
                  48.8700, 2.3300, "Charming Montmartre apt"))
    return c


def tests() -> None:
    engine = _Engine(_seed())

    # single filter
    res = engine.search(_Query(filters=[_CityFilter("Paris")]))
    assert res.total == 4
    assert {l.id for l in res.items} == {"L1", "L2", "L3", "L5"}

    # combined filters
    res = engine.search(_Query(filters=[
        _CityFilter("Paris"), _PriceRangeFilter(0, 120),
        _MinGuestsFilter(4), _AmenitiesFilter({"wifi"})]))
    assert {l.id for l in res.items} == {"L1"}

    # amenities subset (ALL required)
    res = engine.search(_Query(filters=[_AmenitiesFilter({"wifi", "pool"})]))
    assert {l.id for l in res.items} == {"L3"}

    # multi-key sort: price asc, rating desc
    res = engine.search(_Query(
        filters=[_CityFilter("Paris")],
        sorts=[SortSpec(lambda l: l.price_per_night),
               SortSpec(lambda l: l.rating, descending=True)]))
    assert [l.id for l in res.items] == ["L5", "L2", "L1", "L3"]

    # pagination boundaries
    q = _Query(filters=[_CityFilter("Paris")],
               sorts=[SortSpec(lambda l: l.id)], page=1, page_size=2)
    p1 = engine.search(q)
    assert [l.id for l in p1.items] == ["L1", "L2"]
    assert p1.total == 4 and p1.num_pages == 2
    q.page = 2
    assert [l.id for l in engine.search(q).items] == ["L3", "L5"]
    q.page = 3
    p3 = engine.search(q)
    assert p3.items == [] and p3.total == 4

    # empty result
    res = engine.search(_Query(filters=[_CityFilter("Tokyo")]))
    assert res.items == [] and res.total == 0 and res.num_pages == 0

    # EXTENSION: geo-distance, engine unchanged
    res = engine.search(_Query(filters=[
        _CityFilter("Paris"),
        _GeoDistanceFilter(48.8606, 2.3376, 3.0)]))
    ids = {l.id for l in res.items}
    assert "L1" in ids and "L2" in ids and "L3" not in ids

    # EXTENSION: keyword, engine unchanged
    res = engine.search(_Query(filters=[_KeywordFilter("pool")]))
    assert {l.id for l in res.items} == {"L3"}


if __name__ == "__main__":
    tests()
    print("All tests passed.")
