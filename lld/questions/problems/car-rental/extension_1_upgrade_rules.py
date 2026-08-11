"""Extension 1 (SDE-1) — Upgrade rules that protect the fleet.

`FreeUpgradeLadder` walks the whole class ladder, so a branch whose only remaining cars are vans
hands a van to someone who booked an economy at 4,500 a day. Fleet management wants two rules:
never give a protected class away as a free upgrade, and never jump more than one class — a
customer who booked an economy and gets an SUV tells their friends the SUV is free.

`UpgradePolicy` is the seam and `hold` already iterates `policy.candidates(klass)` without knowing
what a ladder is, so this is one class and no edits anywhere. Note what stays true: the customer is
still billed at the class they *requested*, because `hold` prices `klass` and not the assigned
class. That was already the base design's decision and this extension does not touch it.

Client contract delta: none. `hold` still returns a `Reservation` whose `assigned_class` may
differ from `requested_class`, and still raises `NoVehicleAvailableError` when nothing on the
permitted ladder is free — there are simply fewer rungs on the ladder now.

    python3 problems/car-rental/extension_1_upgrade_rules.py
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

from solution import (
    Branch,
    DailyRateCard,
    FreeUpgradeLadder,
    NoVehicleAvailableError,
    RentalService,
    RentalWindow,
    UpgradePolicy,
    VehicleClass,
)

PER_DAY = {
    VehicleClass.ECONOMY: 4_500,
    VehicleClass.SEDAN: 6_000,
    VehicleClass.SUV: 9_000,
    VehicleClass.VAN: 12_000,
}


class ProtectedFleetLadder(UpgradePolicy):
    """Walk up at most `max_steps` rungs, and never offer a protected class as a substitute.

    A protected class is removed from the ladder rather than counting as a consumed step: the
    rule is "vans are never given away", not "vans block the rung above them". A customer who
    asks for a van still gets one — protection is about substitution, not about selling.
    """

    def __init__(
        self,
        max_steps: int = 1,
        protected: Iterable[VehicleClass] = (VehicleClass.VAN,),
    ) -> None:
        if max_steps < 0:
            raise ValueError("max_steps cannot be negative")
        self._max_steps = max_steps
        self._protected = frozenset(protected)

    def candidates(self, requested: VehicleClass) -> list[VehicleClass]:
        ladder = [
            klass
            for klass in sorted(VehicleClass, key=lambda k: k.value)
            if klass.value > requested.value and klass not in self._protected
        ]
        return [requested] + ladder[: self._max_steps]


def open_sfo(service: RentalService) -> None:
    service.open_branch(
        Branch("SFO", "San Francisco"),
        {VehicleClass.ECONOMY: 0, VehicleClass.SEDAN: 1, VehicleClass.SUV: 1, VehicleClass.VAN: 2},
    )


def main() -> None:
    now = [0.0]
    rates = DailyRateCard(PER_DAY)
    day = lambda d, h: datetime(2026, 4, d, h, 0)  # noqa: E731 - terse demo helper
    trip = RentalWindow(day(10, 9), day(11, 9))  # one billable day

    # The rule the fleet team actually asked for.
    strict = RentalService(rates, upgrade_policy=ProtectedFleetLadder(), clock=lambda: now[0])
    open_sfo(strict)

    first = strict.hold("cust-ana", "SFO", "SFO", VehicleClass.ECONOMY, trip)
    strict.confirm(first.reservation_id)
    print(
        f"{first.reservation_id}: economy sold out, upgraded one rung to "
        f"{first.assigned_class.name}, billed {first.quote.total_cents} cents"
    )
    assert first.assigned_class is VehicleClass.SEDAN
    assert first.quote.base_cents == PER_DAY[VehicleClass.ECONOMY], "still billed at the class asked for"

    # With the sedan gone, the SUV is two rungs up and the vans are protected: refuse.
    try:
        strict.hold("cust-bo", "SFO", "SFO", VehicleClass.ECONOMY, trip)
    except NoVehicleAvailableError as exc:
        print(f"second economy request refused: {exc}")
    else:  # pragma: no cover - the assert is the guard
        raise AssertionError("SUV is two rungs up and vans are protected")
    assert strict.stock("SFO", VehicleClass.SUV, trip.pickup_at) == 1
    assert strict.stock("SFO", VehicleClass.VAN, trip.pickup_at) == 2
    print("  ...while an SUV and two vans sit on the lot, deliberately")

    # Protection is about substitution only: a van customer still gets a van.
    van = strict.hold("cust-cy", "SFO", "SFO", VehicleClass.VAN, trip)
    assert van.assigned_class is VehicleClass.VAN and not van.upgraded
    print(f"{van.reservation_id}: a van *request* is still served ({van.quote.total_cents} cents)")

    # An SUV request is served exactly, and never upgraded into the protected class.
    suv = strict.hold("cust-di", "SFO", "SFO", VehicleClass.SUV, trip)
    assert suv.assigned_class is VehicleClass.SUV
    strict.cancel(suv.reservation_id)
    assert ProtectedFleetLadder().candidates(VehicleClass.SUV) == [VehicleClass.SUV]
    print("SUV ladder is [SUV] — the only rung above it is protected")

    # The same request against the old policy, for contrast.
    generous = RentalService(rates, upgrade_policy=FreeUpgradeLadder(), clock=lambda: now[0])
    open_sfo(generous)
    generous.confirm(generous.hold("cust-ana", "SFO", "SFO", VehicleClass.ECONOMY, trip).reservation_id)
    generous.confirm(generous.hold("cust-cy", "SFO", "SFO", VehicleClass.SUV, trip).reservation_id)
    giveaway = generous.hold("cust-bo", "SFO", "SFO", VehicleClass.ECONOMY, trip)
    print(
        f"FreeUpgradeLadder on the same fleet: {giveaway.reservation_id} gets a "
        f"{giveaway.assigned_class.name} for {giveaway.quote.total_cents} cents"
    )
    assert giveaway.assigned_class is VehicleClass.VAN
    assert giveaway.quote.base_cents == PER_DAY[VehicleClass.ECONOMY]
    print(f"  a {PER_DAY[VehicleClass.VAN]}-a-day vehicle rented for {PER_DAY[VehicleClass.ECONOMY]}")

    # Two rungs, no protection: the same policy class covers "generous within reason".
    two_rungs = ProtectedFleetLadder(max_steps=2, protected=())
    assert two_rungs.candidates(VehicleClass.ECONOMY) == [
        VehicleClass.ECONOMY,
        VehicleClass.SEDAN,
        VehicleClass.SUV,
    ]
    assert ProtectedFleetLadder(max_steps=0).candidates(VehicleClass.ECONOMY) == [VehicleClass.ECONOMY]
    print("max_steps=0 degenerates to ExactClassOnly; max_steps=2, unprotected, reaches the SUV")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
