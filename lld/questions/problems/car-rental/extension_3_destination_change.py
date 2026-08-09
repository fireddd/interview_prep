"""Extension 3 (Staff) — Changing the drop-off branch mid-rental.

The customer is halfway to Los Angeles and calls: they want to drop the car in San Jose instead.
Mechanically this is trivial and the follow-up in the README says so — revert the pending `+1` at
the old destination, apply it at the new one, reprice the one-way fee. Three lines.

**The tension.** That pending `+1` is not a projection. `hold` guarantees "a car of that class is
committed for the window, and the destination's future supply is credited for the drop-off", and
the branch has already *sold* the car this customer is driving. Moving the drop-off retracts a
promise the system made to a second customer who did nothing wrong. So two guarantees collide:

  (a) a confirmed reservation is backed by a car — the whole point of the suffix-minimum rule;
  (b) a rental in progress belongs to the customer, including where it ends.

You cannot keep both. The options:

  * **Refuse the change when it would strand someone.** Keeps (a) absolute. The customer hears
    "no" for a reason that is about a stranger's booking, and the branch eats a one-way fee it
    could have collected.
  * **Accept and let the balance go negative.** Keeps (b), and turns (a) into a lie discovered at
    a counter in Los Angeles at 8am by somebody holding a confirmation number.
  * **Accept, and re-accommodate the loser.** Correct, and it is a different feature: it needs an
    alternative-supply search and a compensation policy, neither of which exists here.

**The resolution.** Refuse by default, and make the refusal *legible*: `ChangeRefusedError` names
the reservations that block the change, because "no" without a reason is what makes agents call
the override. Provide `force=True` as an explicit, auditable escape hatch that returns an
`AtRiskReport` naming exactly who is now unbacked — the caller must accept the report to get the
change. The new guarantee reads:

    A car promised to you by somebody else's one-way drop is as firm as that rental's destination.
    The system will not silently break that promise: an edit that would strand a confirmed
    reservation is refused, and the only way through is an override that names the victims and
    hands the caller a report it has to do something with.

Client contract delta: `hold`'s promise gains a named dependency (above). The new operation is
additive — `change_destination(reservation_id, new_destination, force=False)` — and, like
`cancel`, it conserves the fleet: whatever it does, the two legs move together or not at all.

    python3 problems/car-rental/extension_3_destination_change.py
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from solution import (
    Branch,
    DailyRateCard,
    InventoryTimeline,
    Quote,
    RentalError,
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


@dataclass(frozen=True, slots=True)
class AtRiskReport:
    """Who loses, and by how much, when an override goes through."""

    branch: str
    klass: VehicleClass
    shortfall: int
    reservation_ids: tuple[str, ...]

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return (
            f"{self.branch}/{self.klass.name} short {self.shortfall}: "
            f"{', '.join(self.reservation_ids)}"
        )


@dataclass(frozen=True, slots=True)
class ChangeOutcome:
    reservation_id: str
    old_destination: str
    new_destination: str
    old_quote: Quote
    new_quote: Quote
    at_risk: AtRiskReport | None

    @property
    def repriced_by_cents(self) -> int:
        return self.new_quote.total_cents - self.old_quote.total_cents


class ChangeRefusedError(RentalError):
    """Raised when a drop-off change would leave a confirmed reservation with no car."""

    def __init__(self, message: str, report: AtRiskReport) -> None:
        super().__init__(message)
        self.report = report


class ReroutableRentalService(RentalService):
    """`RentalService` with an editable drop-off branch.

    Subclasses because the inventory timelines and their locks are private; the operation is a
    sibling of `drop_off`, which does the same edit for a different reason.
    """

    def change_destination(
        self, reservation_id: str, new_destination: str, *, force: bool = False
    ) -> ChangeOutcome:
        with self._registry_lock:
            res = self._reservations[reservation_id]
            if res.state not in (ReservationState.CONFIRMED, ReservationState.PICKED_UP):
                raise RentalError(f"cannot re-route a {res.state.value} reservation")
        origin = self._branch(res.origin)
        destination = self._branch(new_destination)
        if not destination.accepts_return_from(origin):
            raise RentalError(f"{origin.code} does not permit one-way returns to {destination.code}")
        self._timeline(new_destination, res.assigned_class)  # UnknownBranchError before we mutate
        if new_destination == res.destination:
            return ChangeOutcome(reservation_id, res.destination, new_destination, res.quote, res.quote, None)

        old_key = (res.destination, res.assigned_class)
        new_key = (new_destination, res.assigned_class)
        locks = self._locked_pair(old_key, new_key)
        for lock in locks:
            lock.acquire()
        try:
            old_timeline = self._timelines[old_key]
            new_timeline = self._timelines.setdefault(new_key, InventoryTimeline(0))
            # Apply, inspect, and revert if the answer is no. The bucket locks are held across
            # all three, so no reader can observe the intermediate state — same guarantee as the
            # validate-then-mutate in `_try_move`, written for an edit whose effect on the
            # suffix minimum cannot be predicted from a single number.
            old_timeline.revert(res.return_credit_at, +1)
            new_timeline.apply(res.return_credit_at, +1)
            report = self._at_risk(old_key)
            if report is not None and not force:
                new_timeline.revert(res.return_credit_at, +1)
                old_timeline.apply(res.return_credit_at, +1)
                raise ChangeRefusedError(
                    f"dropping {reservation_id} at {new_destination} strands "
                    f"{', '.join(report.reservation_ids)} at {res.destination}",
                    report,
                )
        finally:
            for lock in reversed(locks):
                lock.release()

        old_quote, old_destination = res.quote, res.destination
        res.destination = new_destination
        res.quote = self.quote(res.origin, new_destination, res.requested_class, res.window)
        return ChangeOutcome(reservation_id, old_destination, new_destination, old_quote, res.quote, report)

    # -- internals ---------------------------------------------------------

    def _at_risk(self, key: tuple[str, VehicleClass]) -> AtRiskReport | None:
        """Live reservations leaving `key`'s branch at an instant when its balance is negative."""
        branch, klass = key
        timeline = self._timelines[key]
        with self._registry_lock:
            exposed = sorted(
                (
                    res
                    for res in self._reservations.values()
                    if res.origin == branch
                    and res.assigned_class is klass
                    and res.state in (ReservationState.HELD, ReservationState.CONFIRMED, ReservationState.PICKED_UP)
                    and timeline.balance_at(res.window.pickup_at) < 0
                ),
                key=lambda res: res.window.pickup_at,
            )
        if not exposed:
            return None
        worst = min(timeline.balance_at(res.window.pickup_at) for res in exposed)
        return AtRiskReport(branch, klass, -worst, tuple(res.reservation_id for res in exposed))


def main() -> None:
    now = [0.0]
    service = ReroutableRentalService(DailyRateCard(PER_DAY, one_way_cents=9_900), clock=lambda: now[0])
    service.open_branch(Branch("SFO", "San Francisco", frozenset({"LAX", "SJC"})), {VehicleClass.ECONOMY: 2})
    service.open_branch(Branch("LAX", "Los Angeles", frozenset({"SFO"})), {VehicleClass.ECONOMY: 0})
    service.open_branch(Branch("SJC", "San Jose"), {VehicleClass.ECONOMY: 0})
    service.open_branch(Branch("BOS", "Boston"), {VehicleClass.ECONOMY: 0})
    day = lambda d, h: datetime(2026, 4, d, h, 0)  # noqa: E731 - terse demo helper

    trip = RentalWindow(day(10, 9), day(12, 17))
    ana = service.hold("cust-ana", "SFO", "LAX", VehicleClass.ECONOMY, trip)
    service.confirm(ana.reservation_id)
    service.pick_up(ana.reservation_id)
    print(f"{ana.reservation_id}: SFO->LAX, {ana.quote.total_cents} cents "
          f"({ana.quote.base_cents} + {ana.quote.one_way_fee_cents} one-way), car lands LAX "
          f"{ana.return_credit_at:%m-%d %H:%M}")

    # LAX has no fleet of its own: this booking exists only because of ana's drop-off.
    assert service.stock("LAX", VehicleClass.ECONOMY, day(13, 8)) == 1
    bo = service.hold("cust-bo", "LAX", "LAX", VehicleClass.ECONOMY, RentalWindow(day(13, 8), day(14, 17)))
    service.confirm(bo.reservation_id)
    print(f"{bo.reservation_id}: LAX->LAX on 04-13, sold against that promised drop-off")

    # An unsupported lane is rejected before anything moves.
    try:
        service.change_destination(ana.reservation_id, "BOS")
    except RentalError as exc:
        print(f"re-route to an unsupported lane rejected: {exc}")
    assert ana.destination == "LAX"

    # The interesting refusal: legal lane, but somebody has already bought that car.
    try:
        service.change_destination(ana.reservation_id, "SJC")
    except ChangeRefusedError as exc:
        print(f"re-route to SJC refused: {exc}  [{exc.report}]")
        assert exc.report.reservation_ids == (bo.reservation_id,)
        assert exc.report.shortfall == 1
    else:  # pragma: no cover
        raise AssertionError("moving the drop-off would strand bo")
    # Nothing moved: the refusal is atomic, not a partially applied edit. Probe the LAX
    # timeline on both sides of bo's pickup — the +1 is back where it was (1 car sitting on
    # the lot on the 12th), and bo's own -1 is still covered by it (balance 0, not negative).
    assert ana.destination == "LAX" and ana.quote.one_way_fee_cents == 9_900
    assert service.stock("LAX", VehicleClass.ECONOMY, day(12, 20)) == 1
    assert service.stock("LAX", VehicleClass.ECONOMY, day(13, 8)) == 0
    assert service.stock("SJC", VehicleClass.ECONOMY, day(12, 20)) == 0
    print("  ...and the timelines are exactly where they were")

    # The override goes through, and hands back the list of people it just broke.
    outcome = service.change_destination(ana.reservation_id, "SJC", force=True)
    print(f"forced: {outcome.old_destination}->{outcome.new_destination}, at risk = [{outcome.at_risk}]")
    assert outcome.at_risk is not None and outcome.at_risk.reservation_ids == (bo.reservation_id,)
    assert service.stock("LAX", VehicleClass.ECONOMY, day(12, 20)) == 0, "the car never arrives"
    assert service.stock("LAX", VehicleClass.ECONOMY, day(13, 8)) == -1, "the promise is now visibly unbacked"
    assert service.stock("SJC", VehicleClass.ECONOMY, day(13, 8)) == 1
    assert ana.destination == "SJC" and outcome.repriced_by_cents == 0  # both lanes carry the same fee

    # The edit is reversible: putting the car back where it was un-strands bo.
    back = service.change_destination(ana.reservation_id, "LAX")
    assert back.at_risk is None
    assert service.stock("LAX", VehicleClass.ECONOMY, day(12, 20)) == 1
    assert service.stock("LAX", VehicleClass.ECONOMY, day(13, 8)) == 0, "bo is backed again"
    assert service.stock("SJC", VehicleClass.ECONOMY, day(13, 8)) == 0
    print(f"re-routed back to LAX with no blockers; {bo.reservation_id} has its car again")

    # With nobody depending on the drop, the customer gets what they asked for and a new price.
    service.cancel(bo.reservation_id)
    home = service.change_destination(ana.reservation_id, "SFO")
    print(f"{ana.reservation_id} now returns to SFO: {home.old_quote.total_cents} -> "
          f"{home.new_quote.total_cents} cents ({home.repriced_by_cents:+d})")
    assert home.at_risk is None
    assert home.new_quote.one_way_fee_cents == 0 and home.repriced_by_cents == -9_900
    assert home.new_quote.base_cents == home.old_quote.base_cents, "only the lane fee moves"
    assert service.stock("SFO", VehicleClass.ECONOMY, day(13, 8)) == 2
    assert service.stock("LAX", VehicleClass.ECONOMY, day(13, 8)) == 0

    # And the fleet still conserves: the car is counted once, at exactly one branch.
    total = sum(
        service.stock(code, VehicleClass.ECONOMY, day(20, 9)) for code in ("SFO", "LAX", "SJC", "BOS")
    )
    print(f"fleet-wide economy count after all of that: {total}")
    assert total == 2

    # A rental that has already been dropped off is not editable.
    service.drop_off(ana.reservation_id, day(12, 17))
    try:
        service.change_destination(ana.reservation_id, "LAX")
    except RentalError as exc:
        print(f"re-routing a returned rental rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the car is already back on a lot")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
