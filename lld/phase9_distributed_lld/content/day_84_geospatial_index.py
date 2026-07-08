"""
=============================================================================
Day 84 — Geospatial Proximity Index / "Nearby Drivers" (Machine Coding Round)
=============================================================================

Asked (in various forms) at: Uber, Uber Freight, DoorDash, Lyft.

This is a 90-minute "machine coding" round. We simulate the core of a
location-matching service IN-PROCESS: drivers/carriers report a (lat, lng) and
the dispatcher answers "who is near this pickup?" There is NO real database,
no PostGIS, no external library — the spatial index is a plain Python object so
the design is testable and instant.

Marks are for a running demo, clean SRP-respecting classes, and being able to
bolt on the mid-round "live extension" (filter "nearby AND available" / by
equipment type) without rewriting the index.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the index behind "nearby drivers". Entities (drivers for Uber, carriers
for Uber Freight, dashers for DoorDash) each live at a (lat, lng) that changes
as they move. The dispatcher must answer proximity queries FAST without scanning
all N entities on every request. We bucket entities into a uniform GRID (a
poor-man's geohash): a cell is (floor(lat / cell_size), floor(lng / cell_size)).
A radius query only scans the handful of cells that could possibly contain a
point within the radius, then does an EXACT distance filter. This turns an O(N)
scan into roughly O(entities in the covered cells).

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. insert(id, lat, lng): add an entity at a location. Duplicate id is rejected.
2. move(id, new_lat, new_lng): relocate an entity — it must leave its old cell
   and join the new one so later queries see the new position.
3. remove(id): drop an entity from the index entirely.
4. query_radius(lat, lng, r): return every entity id within `r` meters of the
   query point. Scan only the covering cells, then exact-distance filter.
5. k_nearest(lat, lng, k): return the k closest entity ids, nearest first,
   growing the search ring outward until k are found (or the index is exhausted).
6. The distance function is pluggable (Strategy) so planar vs. haversine can be
   swapped; the default is a documented equirectangular approximation.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory SIMULATION only. Python 3, standard library only (math, collections).
  No numpy, no shapely, no real geo database.
- Deterministic and unattended: no input(), no randomness in the index, no
  wall-clock reads. Same inputs -> same query results and same ordering
  (ties broken by id so k_nearest is reproducible).
- Distances use a planar approximation (see DISTANCE below), which is accurate
  for the small radii a dispatch query actually cares about (a few km).

-----------------------------------------------------------------------------
DISTANCE (documented approximation)
-----------------------------------------------------------------------------
We use the EQUIRECTANGULAR approximation: project lat/lng to local meters via
    x = R * radians(lng - lng0) * cos(radians(lat0))   # east-west shrinks by cos(lat)
    y = R * radians(lat - lat0)                          # north-south
    distance = sqrt(x^2 + y^2)                           # R = Earth radius
This is cheap (no trig per pair beyond one cos) and within ~0.5% of the true
great-circle (haversine) distance for the sub-10-km ranges dispatch uses. For
global-scale distances you would swap in haversine — which is exactly why the
distance function is a Strategy. Cell size is expressed in DEGREES of lat/lng;
we derive a safe cell size from a target radius so the covering-cell math holds.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these before coding)
-----------------------------------------------------------------------------
- Grid or quadtree? A uniform grid is O(1) insert/move/remove and trivial to
  reason about when driver density is roughly uniform per city; a quadtree
  adapts to skew (downtown vs. suburb) but is more code. We build the grid and
  note the quadtree as the density-skew upgrade.
- What cell size? Too big => each query scans too many entities (back toward
  O(N)); too small => a radius query touches many empty cells. Rule of thumb:
  cell edge ~ the typical query radius, so a query covers a 3x3-ish block.
- Do positions change often? Yes (drivers move constantly), so move() must be
  O(1): remove from old cell, insert into new — never rebuild the grid.
- Great-circle accuracy needed? Not for city-scale dispatch; planar is fine and
  documented. Distance is a Strategy so haversine drops in with zero index edits.
- Are ties possible in k_nearest? Yes; we break ties by id for determinism.

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Real geohash string encoding, S2/H3 cells, PostGIS, R-trees.
- Persistence, sharding the grid across machines, concurrency/locking.
- Road-network / ETA distance (we use straight-line planar distance).
- Anti-meridian and polar wraparound (city-scale queries don't cross ±180°).

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- "Also filter by availability / equipment type." Enabled by attaching an
  ATTRIBUTES dict to each entity and letting query_radius/k_nearest take an
  optional predicate. The bucketing is untouched — the predicate is applied
  during the exact-distance filter. Uber Freight: "nearby carriers whose
  equipment == 'reefer' AND status == 'available'." (main() proves this.)
- (Others they might throw:) swap the distance Strategy to haversine; return
  distances alongside ids; a quadtree for density skew.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo: main() runs, asserts pass, exit 0.
- Class design & SRP: DistanceStrategy, GridIndex, and Entity each own one
  concern; the grid does placement, the strategy does math.
- Extensibility & OCP: a new distance function or an attribute predicate needs
  zero changes to the bucketing code.
- Correctness & edge cases: a point just inside vs. just outside the radius,
  move() updating results, k_nearest ordering, empty index, k > N.
- Cleanliness: no dead code, clear names, main() exercises every path.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  DistanceStrategy (Strategy) / EquirectangularDistance / HaversineDistance
                                  — (lat,lng),(lat,lng) -> meters.
  Entity                          — id + current (lat,lng) + attributes dict.
  GridIndex                       — the spatial index: cell -> set of ids, plus
                                    id -> Entity; insert/move/remove/query.

Patterns & why:
  Strategy            — distance function swapped (planar <-> haversine) with no
                        index change (OCP).
  Uniform grid / spatial hashing — bucket by (floor(lat/c), floor(lng/c)) so a
                        radius query only inspects the cells overlapping the
                        query's bounding box instead of all N entities.
  Predicate injection — query filters ("available", "reefer") passed in, so the
                        index stays generic (OCP again).

Why bucketing beats scanning all N: a radius query only needs points near the
query. With a grid, we compute the range of cells the query circle can touch
(the bounding box in cell coordinates) and scan only those, then exact-filter.
For uniform density that is O(k) points examined, not O(N). The cell-size
tradeoff: cell ~= query radius keeps the covered block small (about 3x3) while
each cell holds few points — big cells drift back toward O(N), tiny cells waste
time iterating empty cells.

TIME BUDGET (90 min):
  10 read/clarify + pick grid + planar distance, sketch cell math
  15 DistanceStrategy (equirectangular) + Entity
  20 GridIndex: cell_of, insert/move/remove (O(1) bucket moves)
  20 query_radius: covering-cell range + exact filter
  15 k_nearest: expanding-ring search + tie-break by id
  10 main() demo + asserts + attribute-predicate live extension
=============================================================================
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Optional


# --- Distance strategy (Strategy pattern) -----------------------------------

_EARTH_RADIUS_M = 6_371_000.0  # mean Earth radius in meters


class DistanceStrategy(ABC):
    """Great-circle-ish distance in METERS between two (lat, lng) points.

    Swapping this changes the metric without touching the grid (OCP).
    """

    @abstractmethod
    def meters(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float: ...


class EquirectangularDistance(DistanceStrategy):
    """Planar approximation: project to local meters, then Euclidean distance.

    East-west degrees shrink by cos(latitude); north-south degrees are constant.
    Within ~0.5% of haversine for sub-10-km ranges — ideal for dispatch, and far
    cheaper (one cos per query point, not trig per pair).
    """

    def meters(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        mean_lat = math.radians((lat1 + lat2) / 2.0)
        x = math.radians(lng2 - lng1) * math.cos(mean_lat)
        y = math.radians(lat2 - lat1)
        return _EARTH_RADIUS_M * math.hypot(x, y)


class HaversineDistance(DistanceStrategy):
    """True great-circle distance. Correct at global scale; here it exists to
    prove the distance metric is swappable with zero index changes."""

    def meters(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlam = math.radians(lng2 - lng1)
        a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
        return 2 * _EARTH_RADIUS_M * math.asin(math.sqrt(a))


# --- Entity -----------------------------------------------------------------

@dataclass
class Entity:
    """A tracked mover: id, current position, and free-form attributes.

    Attributes carry business facts the dispatcher filters on (status,
    equipment, rating). The index treats them as an opaque dict — SRP.
    """

    id: str
    lat: float
    lng: float
    attributes: dict = field(default_factory=dict)


# --- Grid index (uniform spatial hashing) -----------------------------------

Predicate = Callable[[Entity], bool]


class GridIndex:
    """A uniform grid over lat/lng. Cell = (floor(lat/c), floor(lng/c)).

    Maintains cell -> set of ids and id -> Entity so insert/move/remove are O(1)
    bucket operations. Radius queries scan only the cells overlapping the query
    circle's bounding box, then exact-distance filter.
    """

    def __init__(self, cell_size_deg: float = 0.01,
                 distance: Optional[DistanceStrategy] = None):
        if cell_size_deg <= 0:
            raise ValueError("cell_size_deg must be positive")
        self._cell = cell_size_deg
        self._distance = distance or EquirectangularDistance()
        self._cells: dict[tuple[int, int], set[str]] = defaultdict(set)
        self._entities: dict[str, Entity] = {}

    # -- cell math -----------------------------------------------------------

    def _cell_of(self, lat: float, lng: float) -> tuple[int, int]:
        return (math.floor(lat / self._cell), math.floor(lng / self._cell))

    # -- membership ----------------------------------------------------------

    def insert(self, id: str, lat: float, lng: float,
               attributes: Optional[dict] = None) -> None:
        if id in self._entities:
            raise ValueError(f"id {id!r} already indexed; use move()")
        entity = Entity(id, lat, lng, dict(attributes or {}))
        self._entities[id] = entity
        self._cells[self._cell_of(lat, lng)].add(id)

    def move(self, id: str, new_lat: float, new_lng: float) -> None:
        entity = self._require(id)
        old = self._cell_of(entity.lat, entity.lng)
        new = self._cell_of(new_lat, new_lng)
        if old != new:
            self._cells[old].discard(id)
            if not self._cells[old]:
                del self._cells[old]  # keep the grid sparse, no empty cells
            self._cells[new].add(id)
        entity.lat, entity.lng = new_lat, new_lng

    def remove(self, id: str) -> None:
        entity = self._require(id)
        cell = self._cell_of(entity.lat, entity.lng)
        self._cells[cell].discard(id)
        if not self._cells[cell]:
            del self._cells[cell]
        del self._entities[id]

    def set_attribute(self, id: str, key: str, value) -> None:
        self._require(id).attributes[key] = value

    def _require(self, id: str) -> Entity:
        if id not in self._entities:
            raise KeyError(f"unknown id {id!r}")
        return self._entities[id]

    # -- queries -------------------------------------------------------------

    def query_radius(self, lat: float, lng: float, radius_m: float,
                     where: Optional[Predicate] = None) -> list[str]:
        """Ids within `radius_m` meters of (lat, lng), optional attribute filter.

        Scans only cells overlapping the query circle's bounding box, then
        applies exact distance (and the predicate) to the candidates.
        """
        results: list[str] = []
        for cell in self._covering_cells(lat, lng, radius_m):
            for id in self._cells.get(cell, ()):
                entity = self._entities[id]
                if self._distance.meters(lat, lng, entity.lat, entity.lng) <= radius_m:
                    if where is None or where(entity):
                        results.append(id)
        return results

    def k_nearest(self, lat: float, lng: float, k: int,
                  where: Optional[Predicate] = None) -> list[str]:
        """The k closest matching ids, nearest first (ties broken by id).

        Grows the search radius by whole cells until at least k matches are
        confirmed AND the confirmed set can't be beaten by an unscanned cell,
        then sorts by (distance, id).
        """
        if k <= 0:
            return []
        origin = self._cell_of(lat, lng)
        ring = 0
        scanned: set[tuple[int, int]] = set()
        candidates: list[tuple[float, str]] = []
        max_ring = self._max_ring(origin)
        while True:
            for cell in self._ring_cells(origin, ring):
                if cell in scanned:
                    continue
                scanned.add(cell)
                for id in self._cells.get(cell, ()):
                    entity = self._entities[id]
                    if where is not None and not where(entity):
                        continue
                    d = self._distance.meters(lat, lng, entity.lat, entity.lng)
                    candidates.append((d, id))
            # A point in ring R is at least (R-1) cell-widths away; once we hold
            # k candidates all closer than that guaranteed floor, we can stop.
            if len(candidates) >= k:
                floor_m = self._distance.meters(lat, lng, lat, lng + ring * self._cell)
                candidates.sort(key=lambda t: (t[0], t[1]))
                if candidates[k - 1][0] <= floor_m or ring > max_ring:
                    return [id for _, id in candidates[:k]]
            if ring > max_ring:
                candidates.sort(key=lambda t: (t[0], t[1]))
                return [id for _, id in candidates[:k]]
            ring += 1

    # -- covering-cell math --------------------------------------------------

    def _covering_cells(self, lat: float, lng: float, radius_m: float):
        """Every cell whose area could hold a point within radius_m.

        Convert the radius to a span in lat/lng degrees (lng inflated by
        1/cos(lat) since lng degrees are shorter), then yield the cell block
        covering [lat±dlat, lng±dlng].
        """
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

    def _ring_cells(self, origin: tuple[int, int], ring: int):
        """Cells exactly `ring` steps (Chebyshev distance) from origin."""
        cy, cx = origin
        if ring == 0:
            yield origin
            return
        for dy in range(-ring, ring + 1):
            for dx in range(-ring, ring + 1):
                if max(abs(dy), abs(dx)) == ring:
                    yield (cy + dy, cx + dx)

    def _max_ring(self, origin: tuple[int, int]) -> int:
        """Furthest ring that could still contain any occupied cell."""
        if not self._cells:
            return 0
        cy, cx = origin
        return max(max(abs(y - cy), abs(x - cx)) for (y, x) in self._cells)

    # -- inspection ----------------------------------------------------------

    def __len__(self) -> int:
        return len(self._entities)

    def position(self, id: str) -> tuple[float, float]:
        e = self._require(id)
        return (e.lat, e.lng)


# --- Demo -------------------------------------------------------------------

def main() -> None:
    # A grid over a city; cell ~0.01deg (~1.1 km) matches typical query radius.
    index = GridIndex(cell_size_deg=0.01)

    # ---- Populate: a few drivers around downtown SF ------------------------
    # (lat, lng) roughly around 37.7749, -122.4194.
    index.insert("d1", 37.7749, -122.4194, {"status": "available", "equipment": "sedan"})
    index.insert("d2", 37.7760, -122.4180, {"status": "available", "equipment": "reefer"})
    index.insert("d3", 37.7800, -122.4100, {"status": "busy", "equipment": "reefer"})
    index.insert("d4", 37.8000, -122.4000, {"status": "available", "equipment": "flatbed"})
    assert len(index) == 4

    # Duplicate insert is rejected.
    try:
        index.insert("d1", 0.0, 0.0)
        assert False, "duplicate id should raise"
    except ValueError:
        pass
    print("[ok] insert + duplicate rejection")

    # ---- Radius correctness: just inside vs. just outside ------------------
    # Distances from the query point, measured with the same planar metric.
    dist = EquirectangularDistance()
    q_lat, q_lng = 37.7749, -122.4194
    d1_m = dist.meters(q_lat, q_lng, 37.7749, -122.4194)  # 0 m (itself)
    d2_m = dist.meters(q_lat, q_lng, 37.7760, -122.4180)  # ~170 m
    assert d1_m == 0.0
    # Query with a radius that includes d1 and d2 but excludes the far ones.
    near = set(index.query_radius(q_lat, q_lng, radius_m=500))
    assert near == {"d1", "d2"}, near
    # Tighten to just under d2's distance: only d1 survives (boundary test).
    just_inside = set(index.query_radius(q_lat, q_lng, radius_m=d2_m + 0.5))
    just_outside = set(index.query_radius(q_lat, q_lng, radius_m=d2_m - 0.5))
    assert "d2" in just_inside and "d2" not in just_outside
    print(f"[ok] radius boundary: d2 at ~{d2_m:.0f}m in/out of radius")

    # ---- move() updates results -------------------------------------------
    # d4 is far away; move it right next to the query point and it appears.
    assert "d4" not in index.query_radius(q_lat, q_lng, radius_m=500)
    index.move("d4", 37.7750, -122.4195)
    assert "d4" in index.query_radius(q_lat, q_lng, radius_m=500)
    # And it left its old cell — moving back removes it from the near set again.
    index.move("d4", 37.8000, -122.4000)
    assert "d4" not in index.query_radius(q_lat, q_lng, radius_m=500)
    print("[ok] move updates which cell an entity is found in")

    # ---- k_nearest ordering ------------------------------------------------
    # Nearest-first: d1 (0m) then d2 (~170m) then d3 then d4.
    order = index.k_nearest(q_lat, q_lng, k=3)
    assert order[0] == "d1", order
    assert order[1] == "d2", order
    # Distances must be non-decreasing along the result.
    ds = [dist.meters(q_lat, q_lng, *index.position(i)) for i in order]
    assert ds == sorted(ds), ds
    # k larger than N just returns everyone, still ordered.
    everyone = index.k_nearest(q_lat, q_lng, k=99)
    assert len(everyone) == len(index)
    print(f"[ok] k_nearest ordering: {order}")

    # ---- remove() ----------------------------------------------------------
    index.remove("d3")
    assert "d3" not in index.query_radius(q_lat, q_lng, radius_m=10_000)
    assert len(index) == 3
    print("[ok] remove")

    # ---- LIVE EXTENSION: "nearby AND available reefer" (Uber Freight) ------
    # Predicate applied during the exact-distance filter; grid untouched.
    def available_reefer(e: Entity) -> bool:
        return e.attributes.get("status") == "available" and \
            e.attributes.get("equipment") == "reefer"

    matches = index.query_radius(q_lat, q_lng, radius_m=1000, where=available_reefer)
    # d2 is an available reefer near the point; d1 is a sedan; d3 (busy) removed.
    assert matches == ["d2"], matches
    # Flip d2 to busy -> no available reefer nearby.
    index.set_attribute("d2", "status", "busy")
    assert index.query_radius(q_lat, q_lng, radius_m=1000, where=available_reefer) == []
    print("[ok] attribute-filtered proximity (nearby AND available reefer)")

    # ---- Distance Strategy is swappable (planar vs. haversine) -------------
    hav = GridIndex(cell_size_deg=0.01, distance=HaversineDistance())
    hav.insert("h1", 37.7749, -122.4194)
    hav.insert("h2", 37.7760, -122.4180)
    assert set(hav.query_radius(37.7749, -122.4194, radius_m=500)) == {"h1", "h2"}
    print("[ok] haversine strategy drops in with zero index changes")

    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Spatial hashing is the whole trick: bucket entities into a uniform grid by
#   (floor(lat/c), floor(lng/c)) so a radius query scans only the cells its
#   bounding box overlaps, not all N. move() is an O(1) old-cell/new-cell swap.
# - Cell size is the key tuning knob: cell edge ~ typical query radius keeps the
#   covered block ~3x3. Too big drifts back to O(N) per query; too small wastes
#   time iterating empty cells. A quadtree adapts to density skew if needed.
# - Always exact-filter after the coarse cell scan: cells over-approximate the
#   circle (they cover its bounding box), so the haversine/planar check removes
#   corner points that are in a covered cell but outside the true radius.
# - Distance is a Strategy: an equirectangular planar approximation (cheap, ~0.5%
#   error at city scale, documented) is the default; haversine swaps in with zero
#   index edits — OCP. Determinism comes from tie-breaking k_nearest by id.
# - Attributes + a query predicate turn "nearby" into "nearby AND available AND
#   equipment==reefer" (Uber Freight) without touching the bucketing — the index
#   stays generic and the business filter lives at the call site. SRP + OCP.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Geohash — the grid-cell encoding behind your poor-man's
#   nearby-index —
#   https://en.wikipedia.org/wiki/Geohash
# - Uber H3 docs — a production hexagonal geospatial index (the Uber
#   approach) —
#   https://h3geo.org/docs/highlights/indexing
# =============================================================================
