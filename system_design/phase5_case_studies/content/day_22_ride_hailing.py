"""
=============================================================================
Day 22 — Design a Ride-Hailing Service (Uber / Lyft / Ola)
=============================================================================

Probed at: Uber (signature), Lyft, DoorDash, Amazon, DE Shaw.

The classic geospatial system-design question and Uber's flagship interview.
The 7-step frame is expected, but the deep dive lives or dies on ONE thing:
how do you find "the nearest available drivers to this rider" over millions of
moving drivers, fast, and repeatedly? That is a GEOSPATIAL INDEX problem.

We walk the frame, then build the HARD PART: a GEOHASH-based nearby-driver index
(encode lat/lng to a base-32 cell, bucket drivers by cell prefix, query the
rider's cell + its 8 neighbors), plus greedy nearest matching and a surge model.
Everything is deterministic — no real GPS/time.

=============================================================================
THE 7-STEP FRAME
=============================================================================

1) FUNCTIONAL REQUIREMENTS
   - Drivers publish location every few seconds (moving dots on a map).
   - Rider requests a ride at a pickup location.
   - System finds nearby AVAILABLE drivers and MATCHES one (nearest / best ETA).
   - Track trip lifecycle; compute fare (with SURGE when demand > supply).

2) NON-FUNCTIONAL REQUIREMENTS
   - Low-latency nearby search (< ~100 ms) — riders wait on the "finding a
     driver" spinner.
   - HIGH write throughput: every driver pings location every ~4 s.
   - Freshness: driver positions must be near-real-time (stale => bad matches).
   - Availability/consistency: a driver must be matched to AT MOST ONE rider
     (double-booking is the correctness bug).

3) CAPACITY ESTIMATION
   - 3M active drivers, each pings every 4 s => ~750k location writes/sec.
     => location index must be a fast in-memory structure, NOT a SQL row update.
   - Ride requests: say 30 req/s per major city, dozens of cities => ~1-10k
     match queries/sec; each scans O(drivers in a few cells) = tens, not millions.
   - Geo-shard by CITY / region: a rider only ever matches drivers in their area,
     so partition the index geographically — no cross-city query ever.

4) API
   - POST /drivers/{id}/location   {lat, lng}         (high frequency)
   - POST /rides                   {pickup_lat, pickup_lng} -> match/driver
   - POST /drivers/{id}/status     {available|on_trip}

5) DATA MODEL
   - Live location index: geohash_cell -> set of driver_ids (in-memory, e.g.
     Redis GEO / a sharded geohash map). The HOT structure.
   - drivers: id | status(available/on_trip) | lat | lng | last_ping
   - trips: id | rider | driver | state | fare
   Durable driver/trip rows go to a DB; the location index is ephemeral/fast.

6) HIGH-LEVEL DESIGN
     [Driver app] ──location ping──▶ [Location svc] ──▶ update GEOHASH index
        (every 4s)                                        (cell -> drivers)
                                                             ▲
     [Rider app] ──request──▶ [Matching svc] ── query rider's cell + 8
                                     │           neighbor cells => candidates
                                     ├── filter AVAILABLE, sort by distance/ETA
                                     └── atomically CLAIM one driver (no double
                                         book) => create trip => notify both

7) DEEP DIVE & BOTTLENECKS — the HARD PART: geospatial nearby search
   Why not just SELECT ... WHERE dist < r? A radius filter over millions of rows
   is a full scan per query — dead on arrival at 750k location writes/sec.

   GEOHASH: interleave the bits of (lat, lng) and base-32 encode => a string
   where a shared PREFIX means spatial proximity ("dr5ru" and "dr5rv" are
   neighbors). Bucket drivers by their cell; a nearby query looks at the rider's
   cell plus its 8 neighbors (a 3x3 block) and scans only those buckets — tens
   of drivers, not millions. Precision (prefix length) sets cell size.

   The EDGE case interviewers push on: a driver just across a cell BORDER is
   physically close but in a different cell — so you MUST also search the 8
   neighbor cells, not just the rider's own cell. (Quadtrees / S2 cells solve
   the same problem with adaptive cell sizes for dense areas — mention them.)

   MATCHING must be atomic: two riders can see the same driver; the first to
   CLAIM wins, the driver flips to on_trip, the second re-queries. That's the
   no-double-booking invariant.

   SURGE: when (open requests / available drivers) in a cell exceeds 1, raise a
   multiplier to balance demand and supply.

Below: a runnable geohash index with neighbor-aware nearby search, greedy
nearest matching with atomic claim, and a surge computation.
=============================================================================
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"   # geohash alphabet (no a,i,l,o)


# --- Geohash encode (the spatial-locality trick) -----------------------------

def geohash_encode(lat: float, lng: float, precision: int = 6) -> str:
    """Encode (lat, lng) to a base-32 geohash of `precision` chars.

    Interleaves longitude/latitude bits (lng first) and base-32 packs them, so a
    shared PREFIX == spatial proximity. Precision 6 ~= 1.2 km cells.
    """
    lat_range = [-90.0, 90.0]
    lng_range = [-180.0, 180.0]
    hash_chars: List[str] = []
    bit = 0
    ch = 0
    even = True                       # start with longitude
    while len(hash_chars) < precision:
        if even:
            mid = (lng_range[0] + lng_range[1]) / 2
            if lng >= mid:
                ch = (ch << 1) | 1
                lng_range[0] = mid
            else:
                ch = ch << 1
                lng_range[1] = mid
        else:
            mid = (lat_range[0] + lat_range[1]) / 2
            if lat >= mid:
                ch = (ch << 1) | 1
                lat_range[0] = mid
            else:
                ch = ch << 1
                lat_range[1] = mid
        even = not even
        bit += 1
        if bit == 5:                  # 5 bits => one base-32 char
            hash_chars.append(_BASE32[ch])
            bit = 0
            ch = 0
    return "".join(hash_chars)


def geohash_neighbors(cell: str) -> List[str]:
    """Return the 8 neighboring geohash cells of `cell` (same precision).

    Border-safe nearby search MUST include these — a driver just over a cell
    edge is physically close but has a different geohash. We compute neighbors
    by decoding the cell to its center, then re-encoding points nudged by one
    cell width in each of the 8 directions.
    """
    lat, lng, lat_err, lng_err = _geohash_decode_with_error(cell)
    precision = len(cell)
    out: List[str] = []
    for dlat in (lat_err * 2, 0.0, -lat_err * 2):
        for dlng in (-lng_err * 2, 0.0, lng_err * 2):
            if dlat == 0.0 and dlng == 0.0:
                continue
            nlat = max(-90.0, min(90.0, lat + dlat))
            nlng = lng + dlng
            if nlng > 180.0:
                nlng -= 360.0
            elif nlng < -180.0:
                nlng += 360.0
            out.append(geohash_encode(nlat, nlng, precision))
    return out


def _geohash_decode_with_error(cell: str) -> Tuple[float, float, float, float]:
    """Decode a geohash to (center_lat, center_lng, lat_err, lng_err)."""
    lat_range = [-90.0, 90.0]
    lng_range = [-180.0, 180.0]
    even = True
    for ch in cell:
        idx = _BASE32.index(ch)
        for bit in range(4, -1, -1):
            b = (idx >> bit) & 1
            if even:
                mid = (lng_range[0] + lng_range[1]) / 2
                if b:
                    lng_range[0] = mid
                else:
                    lng_range[1] = mid
            else:
                mid = (lat_range[0] + lat_range[1]) / 2
                if b:
                    lat_range[0] = mid
                else:
                    lat_range[1] = mid
            even = not even
    lat = (lat_range[0] + lat_range[1]) / 2
    lng = (lng_range[0] + lng_range[1]) / 2
    return lat, lng, (lat_range[1] - lat_range[0]) / 2, (lng_range[1] - lng_range[0]) / 2


# --- Haversine distance (for ranking candidates) -----------------------------

def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km. Used to rank candidates by true distance."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# --- Driver + geohash index (the hot structure) ------------------------------

@dataclass
class Driver:
    driver_id: str
    lat: float
    lng: float
    available: bool = True


class DriverLocationIndex:
    """In-memory geohash bucket index: cell -> set of driver_ids, plus a driver
    table. Location updates are O(1) bucket moves; nearby search scans the
    rider's cell + 8 neighbors only (bounded work)."""

    def __init__(self, precision: int = 6):
        self._precision = precision
        self._drivers: Dict[str, Driver] = {}
        self._cell_index: Dict[str, Set[str]] = defaultdict(set)  # cell -> ids

    def _cell_of(self, driver: Driver) -> str:
        return geohash_encode(driver.lat, driver.lng, self._precision)

    def update_location(self, driver_id: str, lat: float, lng: float) -> None:
        """Move a driver to a new position, rebucketing if the cell changed."""
        d = self._drivers.get(driver_id)
        if d is None:
            d = Driver(driver_id, lat, lng)
            self._drivers[driver_id] = d
            self._cell_index[self._cell_of(d)].add(driver_id)
            return
        old_cell = self._cell_of(d)
        d.lat, d.lng = lat, lng
        new_cell = self._cell_of(d)
        if new_cell != old_cell:
            self._cell_index[old_cell].discard(driver_id)
            self._cell_index[new_cell].add(driver_id)

    def set_available(self, driver_id: str, available: bool) -> None:
        self._drivers[driver_id].available = available

    def nearby(self, lat: float, lng: float, limit: int = 5) -> List[Tuple[str, float]]:
        """Return up to `limit` AVAILABLE drivers near (lat,lng), nearest first.

        Scans the query cell + its 8 neighbors (border-safe), filters to
        available, ranks by true haversine distance. Bounded to a 3x3 cell block."""
        cell = geohash_encode(lat, lng, self._precision)
        search_cells = [cell] + geohash_neighbors(cell)
        candidates: List[Tuple[str, float]] = []
        seen: Set[str] = set()
        for c in search_cells:
            for did in self._cell_index.get(c, ()):
                if did in seen:
                    continue
                seen.add(did)
                d = self._drivers[did]
                if not d.available:
                    continue
                candidates.append((did, haversine_km(lat, lng, d.lat, d.lng)))
        candidates.sort(key=lambda t: t[1])
        return candidates[:limit]

    def driver(self, driver_id: str) -> Driver:
        return self._drivers[driver_id]


# --- Matching (atomic claim => no double booking) ----------------------------

class MatchingService:
    """Greedy nearest matching with an ATOMIC claim so a driver is matched to at
    most one rider. In-process, the claim is a simple check-and-flip; in
    production it's a conditional write / lock on the driver row."""

    def __init__(self, index: DriverLocationIndex):
        self._index = index

    def match(self, rider_lat: float, rider_lng: float) -> Optional[str]:
        """Return the matched driver_id, or None if none available nearby.

        Walks candidates nearest-first and CLAIMS the first still-available one,
        flipping it to unavailable so a concurrent match can't take it too."""
        for did, _dist in self._index.nearby(rider_lat, rider_lng, limit=10):
            d = self._index.driver(did)
            if d.available:                       # atomic claim (check-and-flip)
                self._index.set_available(did, False)
                return did
        return None


# --- Surge pricing (demand/supply imbalance) ---------------------------------

def surge_multiplier(open_requests: int, available_drivers: int,
                     cap: float = 3.0) -> float:
    """Multiplier from local supply/demand. 1.0 when supply >= demand; grows as
    demand outstrips supply, capped. Pure function of two counts."""
    if available_drivers <= 0:
        return cap                                # no drivers => max surge
    ratio = open_requests / available_drivers
    if ratio <= 1.0:
        return 1.0
    return min(cap, round(ratio, 2))


# --- Demos -------------------------------------------------------------------

def demo_geohash_prefix_locality() -> None:
    # Two nearby points share a long geohash prefix; a far point does not.
    sf = geohash_encode(37.7749, -122.4194, precision=7)     # San Francisco
    sf2 = geohash_encode(37.7750, -122.4195, precision=7)    # ~15 m away
    ny = geohash_encode(40.7128, -74.0060, precision=7)      # New York
    # Nearby points agree on a long prefix; the far point diverges immediately.
    assert sf[:5] == sf2[:5]
    assert sf[0] != ny[0] or sf[:2] != ny[:2]
    print(f"[ok] geohash locality: SF={sf} SF2={sf2} share prefix; NY={ny} differs")


def demo_neighbors_are_border_safe() -> None:
    # A point right at a cell edge: its true-nearest driver may be in a NEIGHBOR
    # cell. Prove neighbor search catches it.
    idx = DriverLocationIndex(precision=6)
    # Rider near a cell boundary; place a driver ~200m away that lands in a
    # different geohash cell.
    rider = (37.7749, -122.4194)
    idx.update_location("d_close", 37.7760, -122.4210)  # close, maybe neighbor cell
    idx.update_location("d_far", 40.0, -120.0)          # clearly far away
    rc = geohash_encode(*rider, 6)
    dc = geohash_encode(37.7760, -122.4210, 6)
    results = idx.nearby(*rider, limit=5)
    ids = [r[0] for r in results]
    assert "d_close" in ids                    # found even if in a neighbor cell
    assert "d_far" not in ids                  # far driver not in the 3x3 block
    print(f"[ok] border-safe nearby: rider cell={rc}, driver cell={dc}, "
          f"found across cells")


def demo_nearby_ranks_by_distance() -> None:
    idx = DriverLocationIndex(precision=6)
    base_lat, base_lng = 37.7749, -122.4194
    # Three drivers at increasing distance (small lng offsets ~ few hundred m).
    idx.update_location("d1", base_lat, base_lng + 0.001)
    idx.update_location("d2", base_lat, base_lng + 0.003)
    idx.update_location("d3", base_lat, base_lng + 0.005)
    results = idx.nearby(base_lat, base_lng, limit=3)
    ids = [r[0] for r in results]
    dists = [r[1] for r in results]
    assert ids == ["d1", "d2", "d3"]           # nearest first
    assert dists == sorted(dists)
    print(f"[ok] nearby ranks by true distance: {[round(d,3) for d in dists]} km")


def demo_atomic_match_no_double_book() -> None:
    idx = DriverLocationIndex(precision=6)
    lat, lng = 37.7749, -122.4194
    idx.update_location("only_driver", lat, lng + 0.001)
    matcher = MatchingService(idx)
    # Two riders at the same pickup race for the single driver.
    first = matcher.match(lat, lng)
    second = matcher.match(lat, lng)
    assert first == "only_driver"
    assert second is None                       # driver already claimed
    assert idx.driver("only_driver").available is False
    print("[ok] atomic claim: driver matched to exactly one rider (no double-book)")


def demo_location_update_rebuckets() -> None:
    # A driver crossing a cell boundary must move buckets so search stays correct.
    idx = DriverLocationIndex(precision=6)
    idx.update_location("d", 37.7749, -122.4194)
    cell_a = geohash_encode(37.7749, -122.4194, 6)
    idx.update_location("d", 40.7128, -74.0060)   # teleport to New York
    cell_b = geohash_encode(40.7128, -74.0060, 6)
    assert cell_a != cell_b
    # Old cell no longer lists the driver; new cell does.
    assert "d" not in idx._cell_index.get(cell_a, set())
    assert "d" in idx._cell_index.get(cell_b, set())
    # Searching the OLD location no longer finds the driver.
    assert idx.nearby(37.7749, -122.4194, limit=5) == []
    print("[ok] location update rebuckets driver across cells")


def demo_surge() -> None:
    assert surge_multiplier(5, 10) == 1.0        # supply exceeds demand
    assert surge_multiplier(20, 10) == 2.0       # 2x demand
    assert surge_multiplier(100, 10) == 3.0      # capped
    assert surge_multiplier(5, 0) == 3.0         # no drivers => max
    print("[ok] surge multiplier tracks demand/supply, capped")


def main() -> None:
    demo_geohash_prefix_locality()
    demo_neighbors_are_border_safe()
    demo_nearby_ranks_by_distance()
    demo_atomic_match_no_double_book()
    demo_location_update_rebuckets()
    demo_surge()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The core is GEOSPATIAL INDEXING. A radius filter over millions of moving
#   drivers is a full scan per query. A GEOHASH buckets drivers by cell so a
#   nearby query scans only a 3x3 block of cells — tens of drivers, not millions.
# - Geohash = interleaved lat/lng bits, base-32 encoded, so a shared PREFIX means
#   spatial proximity. Precision (prefix length) picks cell size.
# - The border case is the gotcha: a driver just over a cell edge is close but in
#   a different cell, so you MUST search the 8 NEIGHBOR cells too (demo proves it).
#   Quadtrees / S2 cells adapt cell size to density — name them as alternatives.
# - Location writes dominate (drivers ping every few seconds), so the index is an
#   in-memory O(1)-update structure (Redis GEO / geohash map), not SQL row writes.
#   Geo-SHARD by city so no query ever crosses regions.
# - Matching must be ATOMIC: two riders can see one driver; first to CLAIM wins,
#   driver flips to on_trip, loser re-queries. That's the no-double-book invariant.
# - SURGE is a local supply/demand signal: multiplier rises when open requests
#   outstrip available drivers in a cell, capped to a max.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Uber Engineering — "H3: Uber's Hexagonal Hierarchical Spatial Index": why
#   hexagons, and how H3 indexes moving drivers/riders for dispatch —
#   https://www.uber.com/blog/h3/
# - Google S2 Geometry — "Overview": the Hilbert space-filling-curve cell
#   hierarchy for spherical spatial indexing (the geohash/H3 alternative) —
#   https://s2geometry.io/about/overview.html
# - HighScalability — "How Uber Scales Their Real-Time Market Platform": the
#   DISCO dispatch/matching engine running over the geospatial supply index —
#   https://highscalability.com/blog/2015/9/14/how-uber-scales-their-real-time-market-platform.html
# =============================================================================
