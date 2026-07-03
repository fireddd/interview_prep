"""
Machine Coding Exercise — Day 84: Geospatial Proximity Index / "Nearby Drivers"
Time limit: 90 minutes

Asked (in various forms) at: Uber, Uber Freight, DoorDash, Lyft.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the index behind "nearby drivers". Entities (drivers / carriers) each live
at a (lat, lng) that changes as they move. Answer "who is near this pickup?"
WITHOUT scanning all N entities per query. Bucket entities into a uniform GRID:
a cell is (floor(lat / cell_size), floor(lng / cell_size)). A radius query scans
only the cells its bounding box overlaps, then does an EXACT distance filter.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. insert(id, lat, lng, attributes): add an entity; reject a duplicate id.
2. move(id, new_lat, new_lng): O(1) relocate — leave the old cell, join the new.
3. remove(id): drop an entity entirely.
4. query_radius(lat, lng, r, where=None): ids within r meters, scanning only the
   covering cells then exact-distance filtering; optional attribute predicate.
5. k_nearest(lat, lng, k, where=None): the k closest ids, nearest first, ties
   broken by id for determinism; grow the search outward by cell rings.
6. Distance is a Strategy: default is a documented planar (equirectangular)
   approximation; haversine must drop in with no index change.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
In-memory only, Python 3 stdlib only (math, collections), deterministic (no
randomness, ties broken by id), no input(), no wall-clock. Planar distance is
fine for city-scale radii and must be documented.

-----------------------------------------------------------------------------
EXTENSION (attempt after the core works)
-----------------------------------------------------------------------------
Attach an ATTRIBUTES dict per entity and let query_radius/k_nearest take a
predicate so you can ask "nearby AND available AND equipment=='reefer'" (Uber
Freight) — WITHOUT touching the bucketing code.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
Working demo | class design & SRP (DistanceStrategy / GridIndex / Entity apart)
| extensibility & OCP (swap distance, add predicate with zero bucket edits) |
correctness & edge cases (point just inside vs. just outside, move updates
results, k_nearest ordering, k > N, empty index) | cleanliness (no dead code).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why does grid bucketing beat scanning all N entities on a radius query?
Q2. How do you choose the cell size, and what breaks at each extreme?
Q3. After scanning the covering cells, why must you STILL run an exact distance
    check on each candidate?
Q4. Why compute the longitude span as (radius-in-degrees / cos(lat)) rather than
    the same span as latitude?
Q5. Why is the distance function a Strategy instead of a hardcoded haversine?

--- ANSWERS ---
A1. A radius query only cares about points near the query point. The grid lets
    you compute the small block of cells the query circle could touch and scan
    only those, then exact-filter — roughly O(points in covered cells), not O(N).
A2. Rule of thumb: cell edge ~ the typical query radius, so a query covers about
    a 3x3 block. Too big => each cell holds many points and you scan too many
    (back toward O(N)). Too small => the query touches many mostly-empty cells,
    wasting iteration.
A3. Cells over-approximate the circle: they cover its bounding BOX, so corner
    points sit inside a covered cell but outside the true radius. The exact
    distance check removes those false positives.
A4. Longitude degrees get shorter toward the poles by a factor of cos(latitude).
    A fixed metric radius therefore spans MORE degrees of longitude than of
    latitude, so you divide the degree span by cos(lat) to cover enough columns.
A5. Different callers need different metrics: cheap planar for city-scale
    dispatch, true great-circle (haversine) for long hauls. A Strategy swaps the
    metric without touching insert/move/remove/query — Open/Closed Principle.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Optional

_EARTH_RADIUS_M = 6_371_000.0


class DistanceStrategy(ABC):
    @abstractmethod
    def meters(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float: ...


class EquirectangularDistance(DistanceStrategy):
    def meters(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        # TODO(you): project to local meters (lng shrinks by cos(lat)), Euclidean
        raise NotImplementedError


@dataclass
class Entity:
    id: str
    lat: float
    lng: float
    attributes: dict = field(default_factory=dict)


class GridIndex:
    def __init__(self, cell_size_deg: float = 0.01,
                 distance: Optional[DistanceStrategy] = None):
        # TODO(you): cell size, distance strategy, cell->set(ids), id->Entity
        raise NotImplementedError

    def insert(self, id: str, lat: float, lng: float,
               attributes: Optional[dict] = None) -> None:
        # TODO(you): reject duplicate id; store entity; add to its cell
        raise NotImplementedError

    def move(self, id: str, new_lat: float, new_lng: float) -> None:
        # TODO(you): if the cell changed, move between buckets; update position
        raise NotImplementedError

    def remove(self, id: str) -> None:
        raise NotImplementedError

    def query_radius(self, lat: float, lng: float, radius_m: float,
                     where: Optional[Callable[[Entity], bool]] = None) -> list[str]:
        # TODO(you): scan covering cells, exact-distance filter, optional predicate
        raise NotImplementedError

    def k_nearest(self, lat: float, lng: float, k: int,
                  where: Optional[Callable[[Entity], bool]] = None) -> list[str]:
        # TODO(you): expand cell rings until k confirmed; sort by (distance, id)
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefEquirect(DistanceStrategy):
    def meters(self, lat1, lng1, lat2, lng2) -> float:
        mean_lat = math.radians((lat1 + lat2) / 2.0)
        x = math.radians(lng2 - lng1) * math.cos(mean_lat)
        y = math.radians(lat2 - lat1)
        return _EARTH_RADIUS_M * math.hypot(x, y)


class _RefHaversine(DistanceStrategy):
    def meters(self, lat1, lng1, lat2, lng2) -> float:
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlam = math.radians(lng2 - lng1)
        a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
        return 2 * _EARTH_RADIUS_M * math.asin(math.sqrt(a))


class _RefGrid:
    def __init__(self, cell_size_deg=0.01, distance=None):
        if cell_size_deg <= 0:
            raise ValueError("cell_size_deg must be positive")
        self._cell = cell_size_deg
        self._distance = distance or _RefEquirect()
        self._cells: dict[tuple[int, int], set[str]] = defaultdict(set)
        self._entities: dict[str, Entity] = {}

    def _cell_of(self, lat, lng):
        return (math.floor(lat / self._cell), math.floor(lng / self._cell))

    def _require(self, id):
        if id not in self._entities:
            raise KeyError(f"unknown id {id!r}")
        return self._entities[id]

    def insert(self, id, lat, lng, attributes=None):
        if id in self._entities:
            raise ValueError(f"id {id!r} already indexed")
        self._entities[id] = Entity(id, lat, lng, dict(attributes or {}))
        self._cells[self._cell_of(lat, lng)].add(id)

    def move(self, id, new_lat, new_lng):
        e = self._require(id)
        old, new = self._cell_of(e.lat, e.lng), self._cell_of(new_lat, new_lng)
        if old != new:
            self._cells[old].discard(id)
            if not self._cells[old]:
                del self._cells[old]
            self._cells[new].add(id)
        e.lat, e.lng = new_lat, new_lng

    def remove(self, id):
        e = self._require(id)
        cell = self._cell_of(e.lat, e.lng)
        self._cells[cell].discard(id)
        if not self._cells[cell]:
            del self._cells[cell]
        del self._entities[id]

    def set_attribute(self, id, key, value):
        self._require(id).attributes[key] = value

    def position(self, id):
        e = self._require(id)
        return (e.lat, e.lng)

    def _covering_cells(self, lat, lng, radius_m):
        dlat = math.degrees(radius_m / _EARTH_RADIUS_M)
        cos_lat = max(math.cos(math.radians(lat)), 1e-9)
        dlng = dlat / cos_lat
        lat_lo, _ = self._cell_of(lat - dlat, lng)
        lat_hi, _ = self._cell_of(lat + dlat, lng)
        _, lng_lo = self._cell_of(lat, lng - dlng)
        _, lng_hi = self._cell_of(lat, lng + dlng)
        for cy in range(lat_lo, lat_hi + 1):
            for cx in range(lng_lo, lng_hi + 1):
                yield (cy, cx)

    def query_radius(self, lat, lng, radius_m, where=None):
        out = []
        for cell in self._covering_cells(lat, lng, radius_m):
            for id in self._cells.get(cell, ()):
                e = self._entities[id]
                if self._distance.meters(lat, lng, e.lat, e.lng) <= radius_m:
                    if where is None or where(e):
                        out.append(id)
        return out

    def _ring_cells(self, origin, ring):
        cy, cx = origin
        if ring == 0:
            yield origin
            return
        for dy in range(-ring, ring + 1):
            for dx in range(-ring, ring + 1):
                if max(abs(dy), abs(dx)) == ring:
                    yield (cy + dy, cx + dx)

    def _max_ring(self, origin):
        if not self._cells:
            return 0
        cy, cx = origin
        return max(max(abs(y - cy), abs(x - cx)) for (y, x) in self._cells)

    def k_nearest(self, lat, lng, k, where=None):
        if k <= 0:
            return []
        origin = self._cell_of(lat, lng)
        ring = 0
        scanned = set()
        cands: list[tuple[float, str]] = []
        max_ring = self._max_ring(origin)
        while True:
            for cell in self._ring_cells(origin, ring):
                if cell in scanned:
                    continue
                scanned.add(cell)
                for id in self._cells.get(cell, ()):
                    e = self._entities[id]
                    if where is not None and not where(e):
                        continue
                    d = self._distance.meters(lat, lng, e.lat, e.lng)
                    cands.append((d, id))
            if len(cands) >= k:
                floor_m = self._distance.meters(lat, lng, lat, lng + ring * self._cell)
                cands.sort(key=lambda t: (t[0], t[1]))
                if cands[k - 1][0] <= floor_m or ring > max_ring:
                    return [id for _, id in cands[:k]]
            if ring > max_ring:
                cands.sort(key=lambda t: (t[0], t[1]))
                return [id for _, id in cands[:k]]
            ring += 1

    def __len__(self):
        return len(self._entities)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    dist = _RefEquirect()
    index = _RefGrid(cell_size_deg=0.01)

    index.insert("d1", 37.7749, -122.4194, {"status": "available", "equipment": "sedan"})
    index.insert("d2", 37.7760, -122.4180, {"status": "available", "equipment": "reefer"})
    index.insert("d3", 37.7800, -122.4100, {"status": "busy", "equipment": "reefer"})
    index.insert("d4", 37.8000, -122.4000, {"status": "available", "equipment": "flatbed"})
    assert len(index) == 4

    # duplicate id rejected
    try:
        index.insert("d1", 0.0, 0.0)
        assert False
    except ValueError:
        pass

    q_lat, q_lng = 37.7749, -122.4194

    # radius boundary: just inside vs. just outside for d2
    d2_m = dist.meters(q_lat, q_lng, 37.7760, -122.4180)
    assert set(index.query_radius(q_lat, q_lng, 500)) == {"d1", "d2"}
    assert "d2" in index.query_radius(q_lat, q_lng, d2_m + 0.5)
    assert "d2" not in index.query_radius(q_lat, q_lng, d2_m - 0.5)

    # move updates results
    assert "d4" not in index.query_radius(q_lat, q_lng, 500)
    index.move("d4", 37.7750, -122.4195)
    assert "d4" in index.query_radius(q_lat, q_lng, 500)
    index.move("d4", 37.8000, -122.4000)
    assert "d4" not in index.query_radius(q_lat, q_lng, 500)

    # k_nearest ordering (nearest first, non-decreasing distance)
    order = index.k_nearest(q_lat, q_lng, 3)
    assert order[0] == "d1" and order[1] == "d2"
    ds = [dist.meters(q_lat, q_lng, *index.position(i)) for i in order]
    assert ds == sorted(ds)
    # k > N returns everyone
    assert len(index.k_nearest(q_lat, q_lng, 99)) == len(index)
    # empty index / k<=0
    assert _RefGrid().k_nearest(0, 0, 5) == []
    assert index.k_nearest(q_lat, q_lng, 0) == []

    # remove
    index.remove("d3")
    assert "d3" not in index.query_radius(q_lat, q_lng, 10_000)
    assert len(index) == 3

    # EXTENSION: nearby AND available reefer (Uber Freight)
    def available_reefer(e: Entity) -> bool:
        return e.attributes.get("status") == "available" and \
            e.attributes.get("equipment") == "reefer"

    assert index.query_radius(q_lat, q_lng, 1000, where=available_reefer) == ["d2"]
    index.set_attribute("d2", "status", "busy")
    assert index.query_radius(q_lat, q_lng, 1000, where=available_reefer) == []

    # distance Strategy swappable
    hav = _RefGrid(cell_size_deg=0.01, distance=_RefHaversine())
    hav.insert("h1", 37.7749, -122.4194)
    hav.insert("h2", 37.7760, -122.4180)
    assert set(hav.query_radius(37.7749, -122.4194, 500)) == {"h1", "h2"}


if __name__ == "__main__":
    tests()
    print("All tests passed.")
