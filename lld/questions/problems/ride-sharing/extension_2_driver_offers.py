"""Extension 2 (Senior) — Offer / accept / decline with a hold timeout.

Real dispatch does not assign a driver, it *offers* a trip and waits. The driver taps accept,
taps decline, or leaves the phone face-down on the passenger seat. Between the offer going out and
the answer coming back, that car must be invisible to every other rider — otherwise two riders get
offered the same driver and one of them gets a phantom assignment — but it must also come back into
the pool the instant the offer dies, or a driver who ignores three offers is parked out of the
marketplace forever.

So the seam that matters here is not the matcher, it is the *hold*. `DriverIndex.reserve` is
already a compare-and-swap; this extension keeps the CAS and adds a lifecycle on top of it, with a
compensating `release` on every path that is not an acceptance.

`RideService.assign` is subclassed rather than wrapped, and that is the honest report: `assign`'s
retry loop already has exactly the right shape (reserve, on failure drop the candidate and re-ask,
then widen) but it has no extension point *inside* the loop between reserve and the ASSIGNED
transition. A wrapper would have to re-implement the loop anyway; a subclass reuses the geometry
and overrides the one method whose body changes.

Client contract delta:
  - `assign` no longer returns as soon as a driver is reserved. It returns when a driver has
    *accepted*, so its latency now includes driver think-time. Callers that treated it as a fast
    in-memory call need to know that.
  - New guarantee: while an offer is outstanding the driver is held exclusively (unmatched by
    anyone else) and is released within `offer_timeout_s` of the offer if no acceptance arrives.
    Declined, ignored and late-accepting drivers are excluded from the rest of *this* assign only —
    they are not penalised on the next request.
  - An acceptance that arrives after the timeout is rejected. The driver has already been released,
    and honouring it would mean assigning a car another rider may hold.
  - Unchanged: `NoDriverAvailableError` still leaves the trip in `REQUESTED` and legal to retry,
    still means "not yet". It now also fires when every reachable driver declines, which is a new
    reason for an old error rather than a new error.

    python3 problems/ride-sharing/extension_2_driver_offers.py
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

from solution import (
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


class OfferOutcome(Enum):
    ACCEPT = "ACCEPT"
    DECLINE = "DECLINE"
    IGNORE = "IGNORE"


class FakeClock:
    """Monotonic seconds under test control. Injected everywhere so the timeout is a decision,
    not a race with the wall clock."""

    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass(slots=True)
class Offer:
    """A hold with an expiry. The driver is already ON_TRIP in the index while this lives."""

    trip_id: str
    driver_id: str
    sent_at: float
    expires_at: float
    outcome: OfferOutcome | None = None
    answered_at: float | None = None

    @property
    def honoured(self) -> bool:
        return (
            self.outcome is OfferOutcome.ACCEPT
            and self.answered_at is not None
            and self.answered_at <= self.expires_at
        )


class ScriptedResponder:
    """Stands in for the driver app. `respond` burns the driver's think-time on the clock, so a
    slow accept genuinely crosses the timeout instead of being faked with a flag."""

    def __init__(
        self,
        clock: FakeClock,
        script: dict[str, tuple[OfferOutcome, float]],
        default: tuple[OfferOutcome, float] = (OfferOutcome.ACCEPT, 3.0),
        on_offer: Callable[[Driver, Trip], None] | None = None,
    ) -> None:
        self._clock = clock
        self._script = script
        self._default = default
        self._on_offer = on_offer
        self.seen: list[str] = []

    def respond(self, driver: Driver, trip: Trip) -> OfferOutcome:
        self.seen.append(driver.driver_id)
        if self._on_offer is not None:
            self._on_offer(driver, trip)
        outcome, think_s = self._script.get(driver.driver_id, self._default)
        self._clock.advance(think_s)
        return outcome


class OfferingRideService(RideService):
    """`assign` becomes offer-until-someone-accepts.

    The invariant to defend: at every instant, a driver is held by at most one trip, and every
    hold either becomes an assignment or is released. There is exactly one place that acquires
    (`_index.reserve`) and, in this subclass, exactly one place that compensates.
    """

    def __init__(
        self,
        index: DriverIndex,
        matcher: MatchingStrategy,
        fares: FarePolicy,
        clock: FakeClock,
        responder: ScriptedResponder,
        offer_timeout_s: float = 15.0,
    ) -> None:
        super().__init__(index, matcher, fares, clock.now)
        self._fake_clock = clock
        self._responder = responder
        self._offer_timeout_s = offer_timeout_s
        self.offers: list[Offer] = []

    def assign(self, trip: Trip, max_rings: int = 2) -> Driver:
        refused: set[str] = set()
        for rings in range(1, max_rings + 1):
            candidates = [
                d
                for d in self._index.candidates(trip.pickup, trip.vehicle, rings)
                if d.driver_id not in refused
            ]
            while candidates:
                choice = self._matcher.choose(trip.pickup, candidates)
                if choice is None:
                    break
                try:
                    driver = self._index.reserve(choice.driver_id)
                except DriverBusyError:
                    # Lost the CAS to a racing request — unchanged from the base class.
                    candidates = [d for d in candidates if d.driver_id != choice.driver_id]
                    continue

                offer = self._send_offer(trip, driver)
                if offer.honoured:
                    trip.transition_to(TripState.ASSIGNED)
                    trip.driver = driver
                    self._emit(trip, "ASSIGNED")
                    return driver

                # Every non-acceptance path releases the hold at the driver's *current* location,
                # the same rule cancellation already uses. Nothing else may leak a car.
                self._index.release(driver.driver_id, driver.location)
                self._emit(trip, self._decline_event(offer))
                refused.add(driver.driver_id)
                candidates = [d for d in candidates if d.driver_id != driver.driver_id]
        raise NoDriverAvailableError(
            f"no {trip.vehicle.value} driver near {trip.pickup} accepted "
            f"({len(refused)} refused)"
        )

    # -- internals ----------------------------------------------------------

    def _send_offer(self, trip: Trip, driver: Driver) -> Offer:
        now = self._fake_clock.now()
        offer = Offer(
            trip_id=trip.trip_id,
            driver_id=driver.driver_id,
            sent_at=now,
            expires_at=now + self._offer_timeout_s,
        )
        self.offers.append(offer)
        self._emit(trip, "OFFERED")
        offer.outcome = self._responder.respond(driver, trip)
        offer.answered_at = self._fake_clock.now()
        return offer

    @staticmethod
    def _decline_event(offer: Offer) -> str:
        if offer.outcome is OfferOutcome.DECLINE:
            return "OFFER_DECLINED"
        if offer.outcome is OfferOutcome.ACCEPT:
            return "OFFER_ACCEPTED_TOO_LATE"
        return "OFFER_EXPIRED"


class EventLog:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def on_trip_event(self, trip: Trip, event: str) -> None:
        self.events.append((trip.trip_id, event))

    def for_trip(self, trip: Trip) -> list[str]:
        return [e for tid, e in self.events if tid == trip.trip_id]


def _fleet() -> tuple[DriverIndex, list[Driver]]:
    index = DriverIndex(GridIndex(cell_km=2.0))
    fleet = [
        Driver("d1", "Asha", VehicleClass.ECONOMY, 4.9, Location(12.9718, 77.5948)),  # 0.03 km
        Driver("d2", "Bala", VehicleClass.ECONOMY, 4.3, Location(12.9726, 77.5946)),  # 0.11 km
        Driver("d3", "Chen", VehicleClass.ECONOMY, 4.7, Location(12.9740, 77.5946)),  # 0.27 km
    ]
    for driver in fleet:
        index.register(driver)
        index.go_online(driver.driver_id)
    return index, fleet


def main() -> None:
    pickup, dropoff = Location(12.9716, 77.5946), Location(12.9352, 77.6245)
    rider = Rider("r1", "Priya")

    # --- 1. decline cascades to the next-nearest, and nothing leaks --------------------
    clock = FakeClock()
    index, fleet = _fleet()
    held_during_offer: list[tuple[str, int]] = []

    def check_exclusivity(driver: Driver, trip: Trip) -> None:
        # The whole point: while the offer is outstanding, this car belongs to nobody else.
        visible = index.candidates(trip.pickup, trip.vehicle, rings=2)
        held_during_offer.append((driver.driver_id, len(visible)))
        assert driver.status.value == "ON_TRIP", driver.status
        assert all(d.driver_id != driver.driver_id for d in visible), "offered car is still matchable"

    responder = ScriptedResponder(
        clock,
        script={
            "d1": (OfferOutcome.DECLINE, 2.0),
            "d2": (OfferOutcome.ACCEPT, 4.0),
        },
        on_offer=check_exclusivity,
    )
    log = EventLog()
    service = OfferingRideService(
        index, NearestDriverStrategy(), StandardFarePolicy(), clock, responder, offer_timeout_s=15.0
    )
    service.subscribe(log)

    trip = service.request_trip(rider, pickup, dropoff, VehicleClass.ECONOMY)
    driver = service.assign(trip)
    assert driver.driver_id == "d2", driver.driver_id
    assert responder.seen == ["d1", "d2"], responder.seen
    assert log.for_trip(trip) == ["REQUESTED", "OFFERED", "OFFER_DECLINED", "OFFERED", "ASSIGNED"]
    # Two others visible each time: while d1 is held only d2/d3 are matchable, and by the time
    # d2 is held d1 has already been handed back.
    assert held_during_offer == [("d1", 2), ("d2", 2)], held_during_offer
    # d1 declined and is back; d3 was never asked; only d2 is held.
    assert index.available_count() == 2, index.available_count()
    assert fleet[0].status.value == "AVAILABLE", "a decline must return the car immediately"
    print(f"{fleet[0].name} declined -> {driver.name} accepted; "
          f"{index.available_count()}/3 cars back in the pool")

    # --- 2. an acceptance that arrives after the hold expired is refused ---------------
    clock = FakeClock()
    index, fleet = _fleet()
    responder = ScriptedResponder(
        clock,
        script={
            "d1": (OfferOutcome.ACCEPT, 22.0),  # taps accept 7s after the hold died
            "d2": (OfferOutcome.IGNORE, 15.0),  # phone face-down; hold expires exactly on time
            "d3": (OfferOutcome.ACCEPT, 1.0),
        },
    )
    log = EventLog()
    service = OfferingRideService(
        index, NearestDriverStrategy(), StandardFarePolicy(), clock, responder, offer_timeout_s=15.0
    )
    service.subscribe(log)
    trip2 = service.request_trip(rider, pickup, dropoff, VehicleClass.ECONOMY)
    driver2 = service.assign(trip2)

    late = service.offers[0]
    assert late.driver_id == "d1" and late.outcome is OfferOutcome.ACCEPT
    assert late.answered_at is not None and late.answered_at > late.expires_at
    assert not late.honoured, "a late accept is not an assignment"
    assert fleet[0].status.value == "AVAILABLE", "the late accepter's hold was released"
    assert driver2.driver_id == "d3", driver2.driver_id
    assert trip2.driver is not None and trip2.driver.driver_id == "d3"
    assert log.for_trip(trip2) == [
        "REQUESTED", "OFFERED", "OFFER_ACCEPTED_TOO_LATE", "OFFERED", "OFFER_EXPIRED",
        "OFFERED", "ASSIGNED",
    ], log.for_trip(trip2)
    # An offer that dies at exactly the timeout is dead; boundary is inclusive on `expires_at`.
    ignored = service.offers[1]
    assert ignored.answered_at == ignored.expires_at and not ignored.honoured
    print(f"{fleet[0].name} accepted {late.answered_at - late.expires_at:.0f}s late -> rejected; "
          f"{fleet[1].name} ignored -> expired; {driver2.name} got the ride")

    # --- 3. everybody refuses: full rollback, trip still retryable --------------------
    clock = FakeClock()
    index, fleet = _fleet()
    before = index.available_count()
    responder = ScriptedResponder(clock, script={}, default=(OfferOutcome.DECLINE, 1.0))
    service = OfferingRideService(
        index, NearestDriverStrategy(), StandardFarePolicy(), clock, responder, offer_timeout_s=15.0
    )
    trip3 = service.request_trip(rider, pickup, dropoff, VehicleClass.ECONOMY)
    try:
        service.assign(trip3)
    except NoDriverAvailableError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a full refusal must surface as NoDriverAvailableError")

    assert sorted(responder.seen) == ["d1", "d2", "d3"], responder.seen
    assert trip3.state is TripState.REQUESTED, trip3.state
    assert trip3.driver is None
    assert index.available_count() == before == 3, index.available_count()
    print(f"all {before} cars refused; every hold compensated, trip still {trip3.state.value}")

    # And the refusal was scoped to that assign — a retry offers d1 again.
    responder2 = ScriptedResponder(clock, script={"d1": (OfferOutcome.ACCEPT, 2.0)})
    service._responder = responder2  # same service, next request
    trip4 = service.request_trip(rider, pickup, dropoff, VehicleClass.ECONOMY)
    assert service.assign(trip4).driver_id == "d1"
    print("retry re-offers the earlier decliner: refusal is per-assign, not a penalty box")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
