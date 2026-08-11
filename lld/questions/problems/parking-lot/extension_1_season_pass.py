"""Extension 1 (SDE-1) — Season passes.

Pass holders park free; everyone else pays whatever the lot already charges.

The whole point of this extension is that it costs you *nothing* in the lot. `FeeStrategy` is
already the seam, so a season pass is a strategy that wraps another strategy and short-circuits
for known plates. If you found yourself editing `ParkingLot`, `checkout`, or adding an
`if vehicle.plate in passes` anywhere in the core, the original design's Strategy seam was not
being used.

Client contract delta: none. `checkout` still returns a `Receipt`; pass holders simply see
`$0.00`. That is the tell that this was a well-placed extension point.

    python3 problems/parking-lot/extension_1_season_pass.py
"""
from __future__ import annotations

from collections.abc import Iterable

from solution import (
    ZERO,
    FakeClock,
    FeeStrategy,
    HourlyRate,
    Money,
    SpotSize,
    Vehicle,
    VehicleType,
    build_lot,
)


class SeasonPassRate(FeeStrategy):
    """Decorator: zero for pass holders, delegate for everyone else.

    Composition rather than inheritance, so it wraps *any* FeeStrategy — hourly today,
    tiered next quarter — without knowing anything about how that strategy prices.
    """

    def __init__(self, inner: FeeStrategy, pass_holders: Iterable[str]) -> None:
        self._inner = inner
        self._passes = {p.upper() for p in pass_holders}

    def compute(self, vehicle: Vehicle, seconds: float) -> Money:
        if vehicle.plate.upper() in self._passes:
            return ZERO
        return self._inner.compute(vehicle, seconds)

    def issue(self, plate: str) -> None:
        self._passes.add(plate.upper())

    def revoke(self, plate: str) -> None:
        self._passes.discard(plate.upper())

    @property
    def name(self) -> str:
        return f"SeasonPass({self._inner.name})"


def main() -> None:
    clock = FakeClock()
    hourly = HourlyRate({VehicleType.MOTORCYCLE: 100, VehicleType.CAR: 200, VehicleType.VAN: 400})
    rate = SeasonPassRate(hourly, pass_holders=["PASS-1"])
    lot = build_lot([{SpotSize.SMALL: 2, SpotSize.COMPACT: 2, SpotSize.LARGE: 2}], rate, clock=clock)

    payer = Vehicle("CAR-9", VehicleType.CAR)
    holder = Vehicle("pass-1", VehicleType.CAR)  # lower case on purpose

    t_payer = lot.park(payer)
    t_holder = lot.park(holder)
    clock.advance(3 * 3600)

    r_payer = lot.checkout(t_payer.ticket_id)
    r_holder = lot.checkout(t_holder.ticket_id)

    assert r_payer.amount == Money(600), r_payer.amount
    assert r_holder.amount == ZERO, r_holder.amount
    assert r_holder.priced_by == "SeasonPass(HourlyRate)"
    print(f"regular  {payer.plate}: {r_payer.amount} via {r_payer.priced_by}")
    print(f"pass     {holder.plate}: {r_holder.amount} via {r_holder.priced_by}")

    # Revoking mid-stay prices at checkout time, not entry time — the base contract already
    # says the strategy in force at checkout wins, and that carries over unchanged.
    lot.exit_gate(t_payer.ticket_id)
    lot.exit_gate(t_holder.ticket_id)
    rate.revoke("PASS-1")
    t2 = lot.park(holder)
    clock.advance(3600)
    r2 = lot.checkout(t2.ticket_id)
    assert r2.amount == Money(200), r2.amount
    print(f"revoked  {holder.plate}: {r2.amount}")

    # And a pass issued while parked applies at checkout too.
    lot.exit_gate(t2.ticket_id)
    t3 = lot.park(payer)
    rate.issue("CAR-9")
    clock.advance(5 * 3600)
    assert lot.checkout(t3.ticket_id).amount == ZERO
    print("issued mid-stay: $0.00")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
