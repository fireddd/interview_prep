"""Extension 1 (SDE-1) — Airport FIFO queue matching.

At an airport, "nearest car wins" is the wrong rule and every operator knows it. Drivers park in a
holding lot and take fares in the order they arrived, because a proximity rule at a terminal means
the car that just circled the loop cuts ahead of the car that has waited ninety minutes, and the lot
turns into a demolition derby of drivers creeping toward the curb.

The point of this extension is that it costs nothing in the dispatcher. `MatchingStrategy` is
already the seam, so an airport queue is a strategy that wraps another strategy and short-circuits
inside the geofence. If you found yourself adding `if pickup.is_airport:` to `RideService.assign`,
the Strategy seam was not being used.

Client contract delta: none. `assign` still returns an exclusively-held driver, still widens by
rings, still raises `NoDriverAvailableError`. Only *which* car it picks changes, and only inside the
geofence.

    python3 problems/ride-sharing/extension_1_airport_queue.py
"""
from __future__ import annotations

import itertools
from typing import Iterable

from solution import (
    Driver,
    DriverIndex,
    GridIndex,
    Location,
    MatchingStrategy,
    NearestDriverStrategy,
    RideService,
    Rider,
    StandardFarePolicy,
    VehicleClass,
)


class AirportQueueStrategy(MatchingStrategy):
    """Decorator: first-in-first-out inside a terminal geofence, delegate everywhere else.

    Composition rather than inheritance, so it wraps *any* MatchingStrategy — nearest today,
    a learned ranker next quarter — and only overrides behaviour in the geofence.

    Queue position is a ticket number, not a timestamp: the lot cares about order, not duration,
    and an integer sequence is trivially deterministic in tests. A driver who shows up at the curb
    without checking in is not rejected — they are lazily issued a ticket at the back, which is
    exactly what the marshal does.
    """

    def __init__(
        self,
        inner: MatchingStrategy,
        terminal: Location,
        radius_km: float = 1.5,
    ) -> None:
        self._inner = inner
        self._terminal = terminal
        self.radius_km = radius_km
        self._tickets = itertools.count(1)
        self._queue: dict[str, int] = {}

    def join_queue(self, driver_id: str) -> int:
        """Check in at the holding lot. Idempotent: re-checking in does not jump the queue."""
        return self._queue.setdefault(driver_id, next(self._tickets))

    def leave_queue(self, driver_id: str) -> None:
        self._queue.pop(driver_id, None)

    def position_of(self, driver_id: str) -> int | None:
        ticket = self._queue.get(driver_id)
        if ticket is None:
            return None
        return sorted(self._queue.values()).index(ticket) + 1

    def choose(self, pickup: Location, candidates: Iterable[Driver]) -> Driver | None:
        pool = list(candidates)
        if pickup.distance_km(self._terminal) > self.radius_km:
            return self._inner.choose(pickup, pool)
        if not pool:
            return None
        # Lazily ticket anyone standing in the lot who never checked in — back of the queue.
        for driver in pool:
            self.join_queue(driver.driver_id)
        winner = min(pool, key=lambda d: self._queue[d.driver_id])
        # Dequeue on selection, not on reservation. `choose` is called once per dispatch attempt;
        # the winner is either reserved by us or was reserved a microsecond ago by a racing
        # request, and either way they are leaving the lot. `assign`'s retry loop then asks again
        # and gets the next ticket, which is the behaviour the marshal would expect.
        self.leave_queue(winner.driver_id)
        return winner


def main() -> None:
    ticks = iter([60.0 * i for i in range(1, 500)])
    clock = lambda: next(ticks)  # noqa: E731 - deterministic monotonic stub

    terminal = Location(13.1986, 77.7066)
    index = DriverIndex(GridIndex(cell_km=2.0))
    lot = [
        Driver("q1", "Asha", VehicleClass.ECONOMY, 4.9, Location(13.2013, 77.7066)),  # 0.30 km
        Driver("q2", "Bala", VehicleClass.ECONOMY, 4.3, Location(13.1995, 77.7066)),  # 0.10 km
        Driver("q3", "Chen", VehicleClass.ECONOMY, 4.7, Location(13.2031, 77.7066)),  # 0.50 km
        Driver("q4", "Dara", VehicleClass.ECONOMY, 4.5, Location(13.1993, 77.7060)),  # walk-in
    ]
    for driver in lot:
        index.register(driver)
        index.go_online(driver.driver_id)

    queue = AirportQueueStrategy(NearestDriverStrategy(), terminal=terminal, radius_km=1.5)
    # Marshal checks them in as they roll into the lot. Chen has waited longest.
    queue.join_queue("q3")
    queue.join_queue("q2")
    queue.join_queue("q1")
    assert queue.position_of("q3") == 1 and queue.position_of("q1") == 3

    service = RideService(index, queue, StandardFarePolicy(), clock)
    city = Location(12.9716, 77.5946)
    rider = Rider("r1", "Priya")

    # Proximity would send Bala at 0.10 km; the lot sends Chen, who has waited longest at 0.50 km.
    nearest_pick = NearestDriverStrategy().choose(terminal, lot)
    assert nearest_pick is not None and nearest_pick.driver_id == "q2", nearest_pick
    trip = service.request_trip(rider, terminal, city, VehicleClass.ECONOMY)
    first = service.assign(trip)
    assert first.driver_id == "q3", first.driver_id
    print(f"terminal: nearest would send {nearest_pick.name} (0.10 km); "
          f"queue sends {first.name} (0.50 km, ticket #1)")

    # Strict FIFO for the rest of the lot, and the never-checked-in walk-in goes last.
    order: list[str] = []
    for n in range(3):
        t = service.request_trip(Rider(f"r{n+2}", f"rider{n+2}"), terminal, city,
                                 VehicleClass.ECONOMY)
        order.append(service.assign(t).driver_id)
    assert order == ["q2", "q1", "q4"], order
    print(f"queue drains in check-in order: {['q3'] + order}")

    # Outside the geofence the decorator is invisible: the inner strategy decides.
    for driver in lot:
        index.release(driver.driver_id, Location(12.9720, 77.5950))
    index.update_location("q1", Location(12.9718, 77.5948))  # 0.03 km from the city pickup
    city_trip = service.request_trip(rider, city, terminal, VehicleClass.ECONOMY)
    city_driver = service.assign(city_trip)
    assert city_driver.driver_id == "q1", city_driver.driver_id
    assert city.distance_km(city_driver.location) < 0.1
    print(f"city pickup {city.distance_km(city_driver.location):.2f} km away -> "
          f"{city_driver.name}, chosen by the inner nearest-driver rule")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
