"""Extension 3 (Staff) — Starvation: the driver who is perpetually just-too-far.

Park a car one ring out from a busy pickup and watch what happens. Ring 1 always has someone, so
`assign` returns from ring 1 and never enumerates ring 2. That driver is not *losing* the ranking —
they are never in the candidate set at all. Their app shows "online" for nine hours and they earn
nothing, and no amount of fairness logic inside `MatchingStrategy` can help them, because a
strategy only ever sees the candidates it is handed.

That is the whole lesson of this extension, and it is why the obvious answer (add a fairness term to
the matcher) is only half an answer.

THE TENSION. The client contract says `assign` "widens outward from the pickup up to `max_rings`
and gives up" — closest ring first, stop at the first ring that produces a match. That ordering is
exactly what starves the just-too-far driver, and it is also what keeps rider ETAs honest. The two
requirements are in direct conflict and one of them has to give.

RESOLUTION, and what it costs:

1. Fairness is a *ranking* decorator (`FairnessMatcher`) that can promote a starving driver over the
   nearest one, but only when the extra pickup distance is within `max_detour_km`. Rider cost is
   bounded and named, not "usually small". The bound is asserted below on every dispatch.

2. Candidate generation changes, because ranking alone cannot reach an invisible driver. When a
   background sweep reports that a starving driver sits in a cell inside the caller's ring budget,
   `assign` evaluates the *entire* budget in one pass rather than innermost-first.

Client contract delta:
  - KEPT: `assign` never scans the fleet and never exceeds `max_rings`. The caller's latency dial
    means exactly what it meant before.
  - DROPPED: "closest ring first". On a rescue request the whole budget is evaluated together, so a
    ring-2 car can win while a ring-1 car is free. Callers who inferred "the returned driver is the
    closest available" from the ring ordering were relying on something the contract never actually
    promised — but they were relying on it, so it is called out here.
  - NEW, AND DELIBERATELY CONDITIONAL: no driver goes longer than `starve_after_s` without a
    dispatch *provided* a request arrives whose ring budget covers their cell and whose winning
    driver is within `max_detour_km` of them. The unconditional version of that sentence is a lie:
    a car parked where nobody hails cannot be rescued by dispatch at any price. That is a supply
    positioning problem, and the demo below asserts the guarantee does NOT fire for such a driver
    rather than pretending otherwise.
  - The starvation sweep is explicitly *not* on the request path. It is O(online drivers) and runs
    on its own cadence, publishing a small set of starving cells; `assign` does an O(rings^2) set
    intersection against it. Putting the scan inline would have traded one scalability bug for
    another.

    python3 problems/ride-sharing/extension_3_starvation.py
"""
from __future__ import annotations

from typing import Callable, Iterable

from solution import (
    CellId,
    Driver,
    DriverBusyError,
    DriverIndex,
    FarePolicy,
    GridIndex,
    Location,
    MatchingStrategy,
    NearestDriverStrategy,
    NoDriverAvailableError,
    RideService,
    Rider,
    StandardFarePolicy,
    Trip,
    TripState,
    VehicleClass,
)


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class DispatchLedger:
    """Who was dispatched, and when. Fed by the Observer seam; swept off the request path.

    It keeps its own `GridIndex` rather than reaching into `DriverIndex`, because in production
    this is a separate process reading a driver-state stream. Sharing the dispatcher's lock to
    compute a fairness metric would be the worst of both worlds.
    """

    def __init__(self, clock: FakeClock, grid: GridIndex, starve_after_s: float) -> None:
        self._clock = clock
        self._grid = grid
        self.starve_after_s = starve_after_s
        self._drivers: dict[str, Driver] = {}
        self._last_dispatch: dict[str, float] = {}
        self.starving: frozenset[str] = frozenset()
        self.starving_cells: frozenset[CellId] = frozenset()

    def note_online(self, driver: Driver) -> None:
        self._drivers[driver.driver_id] = driver
        self._last_dispatch.setdefault(driver.driver_id, self._clock.now())

    def on_trip_event(self, trip: Trip, event: str) -> None:
        if event == "ASSIGNED" and trip.driver is not None:
            self._last_dispatch[trip.driver.driver_id] = self._clock.now()

    def idle_for(self, driver_id: str) -> float:
        now = self._clock.now()
        return now - self._last_dispatch.get(driver_id, now)

    def sweep(self) -> frozenset[str]:
        """The background job. O(online drivers), off the hot path, publishes two small sets."""
        starving = {d for d in self._drivers if self.idle_for(d) >= self.starve_after_s}
        self.starving = frozenset(starving)
        self.starving_cells = frozenset(
            self._grid.cell_of(self._drivers[d].location) for d in starving
        )
        return self.starving


class FairnessMatcher(MatchingStrategy):
    """Decorator: promote the most-starved candidate over the inner pick, but only inside a
    hard detour bound. Wraps any matcher — nearest, highest-rated, surge-aware.

    `max_detour_km` is the price the rider pays for the marketplace staying liquid. It is a
    constructor argument and not a constant precisely because that price is a business decision.
    """

    def __init__(
        self,
        inner: MatchingStrategy,
        ledger: DispatchLedger,
        max_detour_km: float = 1.75,
    ) -> None:
        self._inner = inner
        self._ledger = ledger
        self.max_detour_km = max_detour_km
        self.detours_km: list[float] = []
        self.promotions = 0

    def choose(self, pickup: Location, candidates: Iterable[Driver]) -> Driver | None:
        pool = list(candidates)
        best = self._inner.choose(pickup, pool)
        if best is None:
            return None
        best_km = pickup.distance_km(best.location)
        eligible = [
            d
            for d in pool
            if d.driver_id in self._ledger.starving
            and pickup.distance_km(d.location) - best_km <= self.max_detour_km
        ]
        if not eligible:
            self.detours_km.append(0.0)
            return best
        winner = max(
            eligible,
            key=lambda d: (self._ledger.idle_for(d.driver_id), -pickup.distance_km(d.location)),
        )
        detour = pickup.distance_km(winner.location) - best_km
        self.detours_km.append(detour)
        if winner is not best:
            self.promotions += 1
        return winner


class StarvationAwareRideService(RideService):
    """Overrides `assign` to change *candidate generation*, which a strategy cannot do.

    Subclassed rather than wrapped: the ring loop is the thing being modified, and it lives in
    the body of `assign` with no seam inside it. Saying that out loud is part of the answer —
    the base class has an extension point for "which driver", not for "which drivers".
    """

    def __init__(
        self,
        index: DriverIndex,
        matcher: MatchingStrategy,
        fares: FarePolicy,
        clock: Callable[[], float],
        grid: GridIndex,
        ledger: DispatchLedger,
    ) -> None:
        super().__init__(index, matcher, fares, clock)
        self._grid = grid
        self._ledger = ledger
        self.rescues = 0
        self.wide_passes = 0

    def _rescue_warranted(self, trip: Trip, max_rings: int) -> bool:
        if not self._ledger.starving_cells:
            return False
        budget = set(self._grid.neighbours(trip.pickup, max_rings))
        return bool(budget & self._ledger.starving_cells)

    def assign(self, trip: Trip, max_rings: int = 2) -> Driver:
        if not self._rescue_warranted(trip, max_rings):
            return super().assign(trip, max_rings)

        self.wide_passes += 1
        # One pass over the caller's whole ring budget. Still bounded by max_rings, still not a
        # fleet scan — but no longer innermost-first, which is the guarantee we spent.
        candidates = self._index.candidates(trip.pickup, trip.vehicle, max_rings)
        while candidates:
            choice = self._matcher.choose(trip.pickup, candidates)
            if choice is None:
                break
            try:
                driver = self._index.reserve(choice.driver_id)
            except DriverBusyError:
                candidates = [d for d in candidates if d.driver_id != choice.driver_id]
                continue
            if driver.driver_id in self._ledger.starving:
                self.rescues += 1
            trip.transition_to(TripState.ASSIGNED)
            trip.driver = driver
            self._emit(trip, "ASSIGNED")
            return driver
        raise NoDriverAvailableError(f"no {trip.vehicle.value} driver near {trip.pickup}")


# ---------------------------------------------------------------------------
# Demo scaffolding
# ---------------------------------------------------------------------------

PICKUP = Location(12.9716, 77.5946)
DROPOFF = Location(12.9352, 77.6245)
HOMES = {
    "near-1": Location(12.9720, 77.5946),  # 0.04 km — same cell as the pickup
    "near-2": Location(12.9736, 77.5946),  # 0.22 km — ring 1
    "far": Location(12.9860, 77.5946),  # 1.60 km — ring 2, perpetually just-too-far
    "exile": Location(13.5000, 78.2000),  # 70 km — no demand will ever reach them
}


def build_fleet(index: DriverIndex, ledger: DispatchLedger | None = None) -> dict[str, Driver]:
    fleet = {
        did: Driver(did, did.title(), VehicleClass.ECONOMY, 4.8, loc)
        for did, loc in HOMES.items()
    }
    for driver in fleet.values():
        index.register(driver)
        index.go_online(driver.driver_id)
        if ledger is not None:
            ledger.note_online(driver)
    return fleet


def run_round(service: RideService, index: DriverIndex, clock: FakeClock, n: int) -> Driver:
    """One request, start to finish, then the driver drives back to their usual patch.

    Completion releases the car at the *dropoff* (that is the contract), so without the return
    trip the geometry would drift and the experiment would measure the wrong thing.
    """
    trip = service.request_trip(Rider(f"r{n}", f"rider-{n}"), PICKUP, DROPOFF, VehicleClass.ECONOMY)
    driver = service.assign(trip)
    service.start_trip(trip)
    service.complete_trip(trip)
    index.update_location(driver.driver_id, HOMES[driver.driver_id])
    clock.advance(60.0)
    return driver


def main() -> None:
    grid = GridIndex(cell_km=1.0)

    # --- geometry check: the far driver really is invisible from ring 1 -----------------
    probe_index = DriverIndex(GridIndex(cell_km=1.0))
    build_fleet(probe_index)
    ring1 = {d.driver_id for d in probe_index.candidates(PICKUP, VehicleClass.ECONOMY, 1)}
    ring2 = {d.driver_id for d in probe_index.candidates(PICKUP, VehicleClass.ECONOMY, 2)}
    assert ring1 == {"near-1", "near-2"}, ring1
    assert ring2 == {"near-1", "near-2", "far"}, ring2
    print(f"ring 1 sees {sorted(ring1)}; only ring 2 sees 'far' "
          f"({PICKUP.distance_km(HOMES['far']):.2f} km out)")

    # --- baseline: stock service, stock matcher, twelve requests ------------------------
    clock = FakeClock()
    index = DriverIndex(grid)
    fleet = build_fleet(index)
    plain = RideService(index, NearestDriverStrategy(), StandardFarePolicy(), clock.now)
    for n in range(12):
        run_round(plain, index, clock, n)
    assert fleet["near-1"].completed_trips == 12, fleet["near-1"].completed_trips
    assert fleet["near-2"].completed_trips == 0
    assert fleet["far"].completed_trips == 0
    print(f"baseline over 12 rides: near-1={fleet['near-1'].completed_trips}, "
          f"near-2={fleet['near-2'].completed_trips}, far={fleet['far'].completed_trips} "
          "— ring ordering, not ranking, is what starves them")

    # --- with the fairness rescue -------------------------------------------------------
    clock = FakeClock()
    index = DriverIndex(grid)
    ledger = DispatchLedger(clock, GridIndex(cell_km=1.0), starve_after_s=300.0)
    fleet = build_fleet(index, ledger)
    matcher = FairnessMatcher(NearestDriverStrategy(), ledger, max_detour_km=1.75)
    service = StarvationAwareRideService(
        index, matcher, StandardFarePolicy(), clock.now, grid, ledger
    )
    service.subscribe(ledger)

    first_far_ride_at: int | None = None
    for n in range(12):
        ledger.sweep()  # the background job, modelled as an explicit tick
        driver = run_round(service, index, clock, n)
        if driver.driver_id == "far" and first_far_ride_at is None:
            first_far_ride_at = n

    counts = {d: fleet[d].completed_trips for d in HOMES}
    assert counts["far"] >= 1, counts
    assert counts["near-2"] >= 1, counts
    assert first_far_ride_at is not None
    # Rounds advance 60s; starvation threshold is 300s. The rescue must land promptly after the
    # threshold trips, not eventually — that is the expiry actually firing.
    assert 5 <= first_far_ride_at <= 8, first_far_ride_at
    print(f"with rescue: {counts} — 'far' first dispatched on round {first_far_ride_at} "
          f"({first_far_ride_at * 60}s in, threshold {ledger.starve_after_s:.0f}s)")

    # --- the bound the rider was promised actually held, on every single dispatch --------
    worst = max(matcher.detours_km)
    assert worst <= matcher.max_detour_km + 1e-9, worst
    assert matcher.promotions >= 2, matcher.promotions
    assert service.rescues >= 2, service.rescues
    print(f"{matcher.promotions} fairness promotions, worst rider detour "
          f"{worst:.2f} km <= bound {matcher.max_detour_km} km")

    # --- the wide pass is not free, and it is not always on -----------------------------
    # 'exile' is permanently starving but their cell is never inside any ring budget, so the
    # sweep's cell set keeps them from dragging every request onto the rescue path.
    assert "exile" in ledger.starving, ledger.starving
    assert counts["exile"] == 0, counts
    quiet = service.request_trip(Rider("rq", "quiet"), Location(1.0, 1.0), DROPOFF,
                                 VehicleClass.ECONOMY)
    before = service.wide_passes
    try:
        service.assign(quiet)
    except NoDriverAvailableError:
        pass
    else:  # pragma: no cover
        raise AssertionError("empty map must still raise")
    assert service.wide_passes == before, "a request nowhere near a starving cell stays on the fast path"
    assert quiet.state is TripState.REQUESTED
    print("'exile' starves forever and we say so: dispatch cannot fix a car parked where "
          "nobody hails. The guarantee is conditional on purpose.")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
