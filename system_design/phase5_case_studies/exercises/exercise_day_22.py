"""
Exercise — Day 22: Ride-Hailing (geospatial nearby-driver search)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the HARD PART: a geohash-based nearby-driver index. Encode driver
positions to geohash cells, bucket drivers by cell, and answer a nearby query by
scanning the rider's cell PLUS its 8 neighbors (border-safe), ranked by true
haversine distance. Then do an atomic match so no driver is double-booked.

Fill in the stubs, then run: tests() asserts the reference works.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is "SELECT * WHERE distance < r" a bad nearby-driver query at scale?
Q2. What property of geohashes makes them useful for proximity search?
Q3. Why must a nearby search scan the 8 NEIGHBOR cells, not just the rider's cell?
Q4. Driver locations update every few seconds. What does that imply about the
    index (vs a SQL row update)?
Q5. Two riders see the same nearest driver. How do you prevent a double-booking?

--- ANSWERS ---
A1. It's a full scan (or an expensive spatial filter) over millions of moving
    drivers per query — far too slow at hundreds of thousands of location writes
    per second and thousands of match queries per second.
A2. Interleaving lat/lng bits and base-32 encoding means a shared PREFIX implies
    spatial proximity: nearby points fall in the same or adjacent cells, so you
    can bucket by cell and only scan a few buckets.
A3. Cell boundaries are arbitrary: a driver just across an edge is physically
    close but has a DIFFERENT geohash. Searching only the rider's own cell would
    miss those near-but-across-the-border drivers, so you include the 3x3 block.
A4. The index must be an in-memory O(1)-update structure (Redis GEO / a geohash
    map), rebucketing a driver when its cell changes. A durable SQL row update
    per ping (750k/sec) would not keep up.
A5. Match atomically: the first rider to CLAIM the driver flips it to unavailable
    (a conditional write / lock); the second rider sees it's taken and re-queries.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def geohash_encode(lat: float, lng: float, precision: int = 6) -> str:
    """Encode (lat, lng) to a base-32 geohash of `precision` chars."""
    # TODO(you): interleave lng/lat bit halving; pack 5 bits per char.
    raise NotImplementedError


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km."""
    # TODO(you)
    raise NotImplementedError


class DriverIndex:
    def __init__(self, precision: int = 6):
        # TODO(you): drivers table, cell -> set(driver_id).
        raise NotImplementedError

    def update_location(self, driver_id: str, lat: float, lng: float) -> None:
        # TODO(you): rebucket if the cell changed.
        raise NotImplementedError

    def nearby(self, lat: float, lng: float, limit: int) -> List[Tuple[str, float]]:
        # TODO(you): scan query cell + 8 neighbors; rank available by distance.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_encode(lat: float, lng: float, precision: int = 6) -> str:
    lat_r = [-90.0, 90.0]
    lng_r = [-180.0, 180.0]
    out = []
    bit = ch = 0
    even = True
    while len(out) < precision:
        if even:
            mid = (lng_r[0] + lng_r[1]) / 2
            if lng >= mid:
                ch = (ch << 1) | 1
                lng_r[0] = mid
            else:
                ch <<= 1
                lng_r[1] = mid
        else:
            mid = (lat_r[0] + lat_r[1]) / 2
            if lat >= mid:
                ch = (ch << 1) | 1
                lat_r[0] = mid
            else:
                ch <<= 1
                lat_r[1] = mid
        even = not even
        bit += 1
        if bit == 5:
            out.append(_BASE32[ch])
            bit = ch = 0
    return "".join(out)


def _ref_decode_err(cell: str) -> Tuple[float, float, float, float]:
    lat_r = [-90.0, 90.0]
    lng_r = [-180.0, 180.0]
    even = True
    for c in cell:
        idx = _BASE32.index(c)
        for b in range(4, -1, -1):
            bit = (idx >> b) & 1
            if even:
                mid = (lng_r[0] + lng_r[1]) / 2
                lng_r[0 if bit else 1] = mid
            else:
                mid = (lat_r[0] + lat_r[1]) / 2
                lat_r[0 if bit else 1] = mid
            even = not even
    return ((lat_r[0] + lat_r[1]) / 2, (lng_r[0] + lng_r[1]) / 2,
            (lat_r[1] - lat_r[0]) / 2, (lng_r[1] - lng_r[0]) / 2)


def _ref_neighbors(cell: str) -> List[str]:
    lat, lng, le, lne = _ref_decode_err(cell)
    p = len(cell)
    out = []
    for dlat in (le * 2, 0.0, -le * 2):
        for dlng in (-lne * 2, 0.0, lne * 2):
            if dlat == 0.0 and dlng == 0.0:
                continue
            out.append(_ref_encode(max(-90, min(90, lat + dlat)), lng + dlng, p))
    return out


def _ref_haversine(lat1, lng1, lat2, lng2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@dataclass
class _Driver:
    id: str
    lat: float
    lng: float
    available: bool = True


class _RefIndex:
    def __init__(self, precision: int = 6):
        self._p = precision
        self._drivers: Dict[str, _Driver] = {}
        self._cells: Dict[str, Set[str]] = defaultdict(set)

    def _cell(self, d: _Driver) -> str:
        return _ref_encode(d.lat, d.lng, self._p)

    def update_location(self, driver_id: str, lat: float, lng: float) -> None:
        d = self._drivers.get(driver_id)
        if d is None:
            d = _Driver(driver_id, lat, lng)
            self._drivers[driver_id] = d
            self._cells[self._cell(d)].add(driver_id)
            return
        old = self._cell(d)
        d.lat, d.lng = lat, lng
        new = self._cell(d)
        if old != new:
            self._cells[old].discard(driver_id)
            self._cells[new].add(driver_id)

    def set_available(self, driver_id: str, val: bool) -> None:
        self._drivers[driver_id].available = val

    def nearby(self, lat: float, lng: float, limit: int) -> List[Tuple[str, float]]:
        cell = _ref_encode(lat, lng, self._p)
        cands: List[Tuple[str, float]] = []
        seen: Set[str] = set()
        for c in [cell] + _ref_neighbors(cell):
            for did in self._cells.get(c, ()):
                if did in seen:
                    continue
                seen.add(did)
                d = self._drivers[did]
                if d.available:
                    cands.append((did, _ref_haversine(lat, lng, d.lat, d.lng)))
        cands.sort(key=lambda t: t[1])
        return cands[:limit]

    def match(self, lat: float, lng: float) -> Optional[str]:
        for did, _ in self.nearby(lat, lng, 10):
            if self._drivers[did].available:
                self.set_available(did, False)
                return did
        return None


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # geohash prefix locality
    sf = _ref_encode(37.7749, -122.4194, 7)
    sf2 = _ref_encode(37.7750, -122.4195, 7)
    ny = _ref_encode(40.7128, -74.0060, 7)
    assert sf[:5] == sf2[:5]
    assert sf[:2] != ny[:2]

    idx = _RefIndex(precision=6)
    base = (37.7749, -122.4194)
    idx.update_location("d1", base[0], base[1] + 0.001)
    idx.update_location("d2", base[0], base[1] + 0.003)
    idx.update_location("d_far", 40.0, -120.0)
    res = idx.nearby(base[0], base[1], 5)
    ids = [r[0] for r in res]
    assert ids[:2] == ["d1", "d2"]          # ranked by distance
    assert "d_far" not in ids               # far driver excluded

    # border-safe: a driver in a neighbor cell is still found
    idx.update_location("d_border", 37.7760, -122.4210)
    assert "d_border" in [r[0] for r in idx.nearby(base[0], base[1], 5)]

    # atomic match: no double book
    idx2 = _RefIndex(6)
    idx2.update_location("only", base[0], base[1] + 0.001)
    assert idx2.match(*base) == "only"
    assert idx2.match(*base) is None

    # rebucket on move
    idx3 = _RefIndex(6)
    idx3.update_location("m", *base)
    idx3.update_location("m", 40.7128, -74.0060)
    assert idx3.nearby(base[0], base[1], 5) == []


if __name__ == "__main__":
    tests()
    print("All tests passed.")
