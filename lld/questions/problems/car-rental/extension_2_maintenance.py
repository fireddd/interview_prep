"""Extension 2 (Senior) — Taking cars off the road for service.

Every car needs a 30,000-mile service, a windscreen, a recall. A shop visit is inventory withheld
from a branch for a window, and it has to obey the same rule a rental does: **it may not strand a
reservation that is already confirmed**. Booking a car into the shop on Tuesday when the last
economy at that branch leaves on Wednesday is the same bug as the walk-up customer taking the last
car, seen from the other side.

The delta model makes the arithmetic free — a service visit is `-1` at the shop-in instant and
`+1` at the shop-out instant, exactly the primitive `_try_move` already uses. What makes this
Senior rather than SDE-1 is everything around it:

* **Validation cannot be predicted, so it is applied and rolled back.** A rental's `-1` runs to the
  end of the horizon and `min_balance_from(pickup) >= 1` answers it. A shop visit is a *bounded*
  dip, so the honest check is "apply both events, then assert the suffix minimum is still >= 0,
  and revert if it is not". Because the bucket lock is held across all three steps, no other
  thread can observe the intermediate state — it is a validate-then-mutate with the same
  guarantee, written the only way the interval shape allows.
* **Coming back late is not refusable.** `release_from_shop` moves the `+1` exactly like
  `drop_off` moves a return credit, and if the part did not arrive, the branch is genuinely short.
  The model cannot refuse physics, so it surfaces the shortage and names the reservations drawing
  on it instead of silently going negative.

Because `RentalService` owns `_timelines` and `_locks` privately, this subclasses rather than
wraps. That is the honest report: the class has no public hook for "apply a delta to a bucket",
and adding one is the change the core would need.

Client contract delta: `availability` and `stock` now account for scheduled maintenance, which is
what callers want and is invisible at the call site. The new surface is additive:
`schedule_maintenance`, `release_from_shop`, `cancel_maintenance`, `shortage`, `at_risk`. A late
release can drive a bucket's true balance below zero — `availability` still clamps at 0, so
`shortage()` is the only place that number is visible.

    python3 problems/car-rental/extension_2_maintenance.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from solution import (
    Branch,
    DailyRateCard,
    NoVehicleAvailableError,
    RentalService,
    RentalWindow,
    Reservation,
    ReservationState,
    VehicleClass,
)

PER_DAY = {
    VehicleClass.ECONOMY: 4_500,
    VehicleClass.SEDAN: 6_000,
    VehicleClass.SUV: 9_000,
    VehicleClass.VAN: 12_000,
}


class ShopState(Enum):
    SCHEDULED = "scheduled"
    RELEASED = "released"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class MaintenanceOrder:
    order_id: str
    branch: str
    klass: VehicleClass
    start: datetime
    end: datetime
    state: ShopState = ShopState.SCHEDULED

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.order_id} {self.branch}/{self.klass.name} {self.start:%m-%d}->{self.end:%m-%d}"


class FleetMaintenanceService(RentalService):
    """`RentalService` plus a shop calendar sharing the same inventory timelines."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._orders: dict[str, MaintenanceOrder] = {}
        self._shop_ids = itertools.count(1)

    # -- shop calendar -----------------------------------------------------

    def schedule_maintenance(
        self, branch: str, klass: VehicleClass, start: datetime, end: datetime
    ) -> MaintenanceOrder:
        """Withhold one car for [start, end).

        Raises `NoVehicleAvailableError` — the same error a rental gets — when the branch cannot
        spare the car without stranding a confirmed departure. Nothing is left applied on failure.
        """
        if end <= start:
            raise ValueError("a shop visit must end after it starts")
        key = (branch, klass)
        timeline = self._timeline(branch, klass)
        with self._locks[key]:
            timeline.apply(start, -1)
            timeline.apply(end, +1)
            if timeline.min_balance_from(start) < 0:
                timeline.revert(end, +1)
                timeline.revert(start, -1)
                raise NoVehicleAvailableError(
                    f"a shop visit at {branch} from {start:%m-%d} would strand a confirmed rental"
                )
            order = MaintenanceOrder(f"wo-{next(self._shop_ids):03d}", branch, klass, start, end)
            self._orders[order.order_id] = order
            return order

    def release_from_shop(self, order_id: str, actual_end: datetime) -> MaintenanceOrder:
        """Move the return-to-service credit, early or late. Late is not refusable."""
        order = self._orders[order_id]
        if order.state is not ShopState.SCHEDULED:
            raise NoVehicleAvailableError(f"{order_id} is {order.state.value}")
        key = (order.branch, order.klass)
        with self._locks[key]:
            timeline = self._timelines[key]
            timeline.revert(order.end, +1)
            timeline.apply(actual_end, +1)
        order.end = actual_end
        order.state = ShopState.RELEASED
        return order

    def cancel_maintenance(self, order_id: str) -> MaintenanceOrder:
        order = self._orders[order_id]
        if order.state is not ShopState.SCHEDULED:
            raise NoVehicleAvailableError(f"{order_id} is {order.state.value}")
        key = (order.branch, order.klass)
        with self._locks[key]:
            timeline = self._timelines[key]
            timeline.revert(order.start, -1)
            timeline.revert(order.end, +1)
        order.state = ShopState.CANCELLED
        return order

    # -- reconciliation ----------------------------------------------------

    def shortage(self, branch: str, klass: VehicleClass, when: datetime) -> int:
        """Cars this bucket is short at its worst moment from `when` onwards.

        `availability` clamps at zero because you cannot rent a negative car. This does not,
        because the operations team needs to see the hole before the customer does.
        """
        with self._locks[(branch, klass)]:
            return max(0, -self._timeline(branch, klass).min_balance_from(when))

    def at_risk(self, branch: str, klass: VehicleClass) -> list[Reservation]:
        """Live reservations drawing on a bucket whose balance is negative at their pickup.

        Deliberately a *set* of candidates and not a victim: the model knows a car is missing,
        not whose. Choosing who gets re-accommodated is a commercial decision, and pretending
        otherwise is how systems quietly cancel the wrong customer.
        """
        with self._locks[(branch, klass)]:
            timeline = self._timeline(branch, klass)
            with self._registry_lock:
                return sorted(
                    (
                        res
                        for res in self._reservations.values()
                        if res.origin == branch
                        and res.assigned_class is klass
                        and res.state in (ReservationState.HELD, ReservationState.CONFIRMED)
                        and timeline.balance_at(res.window.pickup_at) < 0
                    ),
                    key=lambda res: res.window.pickup_at,
                )


def main() -> None:
    now = [0.0]
    service = FleetMaintenanceService(DailyRateCard(PER_DAY), clock=lambda: now[0])
    service.open_branch(Branch("SFO", "San Francisco"), {VehicleClass.ECONOMY: 2})
    day = lambda d, h: datetime(2026, 4, d, h, 0)  # noqa: E731 - terse demo helper

    trip = RentalWindow(day(10, 9), day(12, 17))  # returns, with turnaround, on 04-12 19:00
    ana = service.hold("cust-ana", "SFO", "SFO", VehicleClass.ECONOMY, trip)
    service.confirm(ana.reservation_id)
    print(f"{ana.reservation_id} confirmed {trip}; SFO economy stock during the trip: "
          f"{service.stock('SFO', VehicleClass.ECONOMY, day(11, 9))}")
    assert service.stock("SFO", VehicleClass.ECONOMY, day(11, 9)) == 1

    # A service visit that finishes before the confirmed departure: plenty of slack.
    early = service.schedule_maintenance("SFO", VehicleClass.ECONOMY, day(5, 8), day(8, 18))
    print(f"scheduled {early}")
    assert service.stock("SFO", VehicleClass.ECONOMY, day(6, 12)) == 1
    assert service.stock("SFO", VehicleClass.ECONOMY, day(9, 12)) == 2

    # A visit that overlaps the rental leaves the branch at zero — allowed, nobody is stranded.
    overlap = service.schedule_maintenance("SFO", VehicleClass.ECONOMY, day(9, 8), day(14, 18))
    print(f"scheduled {overlap}; stock during the overlap = "
          f"{service.stock('SFO', VehicleClass.ECONOMY, day(11, 9))}")
    assert service.stock("SFO", VehicleClass.ECONOMY, day(11, 9)) == 0
    assert service.availability("SFO", VehicleClass.ECONOMY, RentalWindow(day(9, 9), day(9, 18))) == 0

    # A third car does not exist. The check is what stops the shop from selling one.
    before_events = service.stock("SFO", VehicleClass.ECONOMY, day(11, 9))
    try:
        service.schedule_maintenance("SFO", VehicleClass.ECONOMY, day(9, 8), day(14, 18))
    except NoVehicleAvailableError as exc:
        print(f"third overlapping shop visit refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("that visit would leave the confirmed rental with no car")
    assert service.stock("SFO", VehicleClass.ECONOMY, day(11, 9)) == before_events, "rolled back cleanly"
    assert service.stock("SFO", VehicleClass.ECONOMY, day(15, 9)) == 2

    # A walk-in during the shop window is refused by the ordinary availability path.
    try:
        service.hold("cust-bo", "SFO", "SFO", VehicleClass.ECONOMY, RentalWindow(day(11, 9), day(11, 18)))
    except NoVehicleAvailableError as exc:
        print(f"walk-in during the shop window refused by the normal path: {exc}")
    else:  # pragma: no cover
        raise AssertionError("both cars are accounted for on 04-11")

    # Two rentals booked against the car the shop promised to return on the 14th.
    after_shop = RentalWindow(day(15, 9), day(16, 17))
    assert service.availability("SFO", VehicleClass.ECONOMY, after_shop) == 2
    later = [
        service.hold(f"cust-{name}", "SFO", "SFO", VehicleClass.ECONOMY, after_shop)
        for name in ("cy", "di")
    ]
    for res in later:
        service.confirm(res.reservation_id)
    print(f"{[r.reservation_id for r in later]} booked for 04-15 on the post-service fleet")
    assert service.shortage("SFO", VehicleClass.ECONOMY, day(15, 9)) == 0

    # The part does not arrive. The car comes out of the shop two days late.
    service.release_from_shop(overlap.order_id, day(16, 18))
    short = service.shortage("SFO", VehicleClass.ECONOMY, day(15, 9))
    exposed = service.at_risk("SFO", VehicleClass.ECONOMY)
    print(f"late release: SFO economy is short {short} car; "
          f"{len(exposed)} confirmed rentals draw on that window: {[r.reservation_id for r in exposed]}")
    assert short == 1
    assert [r.reservation_id for r in exposed] == [r.reservation_id for r in later]
    assert service.availability("SFO", VehicleClass.ECONOMY, after_shop) == 0, "clamped, not negative"

    # Closing the hole is a commercial act, not an arithmetic one: one of the two rentals moves.
    service.cancel(later[1].reservation_id)
    assert service.shortage("SFO", VehicleClass.ECONOMY, day(15, 9)) == 0
    assert service.at_risk("SFO", VehicleClass.ECONOMY) == []
    print(f"re-accommodating {later[1].reservation_id} closes the hole: 0 short, 0 at risk")

    # Cancelling a scheduled visit hands the car straight back to that window.
    service.cancel_maintenance(early.order_id)
    assert service.stock("SFO", VehicleClass.ECONOMY, day(6, 12)) == 2
    print("cancelling wo-001 restores 04-06 stock to 2")

    # An early release is the same edit in the other direction, and it unblocks a rental.
    tight = service.schedule_maintenance("SFO", VehicleClass.ECONOMY, day(20, 8), day(28, 18))
    assert service.availability("SFO", VehicleClass.ECONOMY, RentalWindow(day(21, 9), day(27, 9))) == 1
    service.release_from_shop(tight.order_id, day(21, 8))
    assert service.availability("SFO", VehicleClass.ECONOMY, RentalWindow(day(21, 9), day(27, 9))) == 2
    print("early release on 04-21 puts the car back on the lot six days sooner")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
