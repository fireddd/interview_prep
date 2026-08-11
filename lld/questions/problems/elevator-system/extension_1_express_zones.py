"""Extension 1 (SDE-1) — Express zones: a low-rise car and a high-rise car.

The building splits its shafts into groups: one car serves the lobby and floors 1-10, the other
serves the lobby and floors 11-20. A hall call at floor 15 must never be answered by the low-rise
car, however close it happens to be standing.

This costs nothing in the core. `DispatchStrategy` is already the seam and the README's follow-up 7
says the quiet part out loud: the answer is "a predicate change rather than a new concept", because
`_serviceable` is already filtering cars for maintenance. So a zone is a `DispatchStrategy` that
wraps another one, narrows the candidate list, and delegates the actual scoring. It composes with
all three shipped policies — nearest-car, LOOK and destination dispatch — because it never learns
how any of them score.

If you found yourself adding a `serviceable_floors` field to `ElevatorCar`, or an
`if car.is_high_rise` inside `LookDispatch`, the Strategy seam was there and you did not use it.

Client contract delta: none. `request` still returns a `Passenger`, `press_inside` still bypasses
dispatch entirely, and the errors are unchanged. Two consequences are worth writing down, and both
are behaviours the base contract already defines rather than new ones:

  * A zone constrains *hall* calls only. `press_inside` is documented to skip dispatch, so a rider
    who boards the low-rise car and presses 15 is taken to 15. Physically restricting a shaft is
    a building problem, not a controller one.
  * If every car whose zone covers a floor is out of service, the call is **parked and retried**
    exactly as if the fleet were full — not raised. `NoCarAvailableError` still means what it
    always meant: *no car at all* is in service. That distinction is the whole reason the base
    design kept the two cases apart, and zoning inherits it for free.

    python3 problems/elevator-system/extension_1_express_zones.py
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from solution import (
    Direction,
    DispatchStrategy,
    ElevatorBank,
    ElevatorCar,
    HallCall,
    LookDispatch,
    build_bank,
)


@dataclass(frozen=True, slots=True)
class Zone:
    """The floors one car answers hall calls for: a contiguous band plus any extras.

    `also` exists for the lobby. Every car in a real high-rise group serves the ground floor —
    that is where the traffic comes from — while sharing none of the floors above it.
    """

    car_id: str
    low: int
    high: int
    also: frozenset[int] = field(default_factory=frozenset)

    def serves(self, floor: int) -> bool:
        return self.low <= floor <= self.high or floor in self.also


class ZonedDispatch(DispatchStrategy):
    """Decorator over any `DispatchStrategy`: filter the candidates, then delegate the choice.

    Origin is a *hard* filter — a car that does not serve your landing cannot answer your button.
    Destination is a *soft* preference: when the call declares one (destination dispatch, or any
    call placed through `request`), cars that serve both ends are preferred, and if none does the
    origin-serving cars are used anyway. Hard-filtering on the destination too would orphan every
    cross-zone journey, which is a sky-lobby transfer problem and not something a dispatcher can
    solve by refusing to send a car.
    """

    def __init__(self, inner: DispatchStrategy, zones: Iterable[Zone],
                 min_floor: int, max_floor: int) -> None:
        self._inner = inner
        self._zones = {z.car_id: z for z in zones}
        gaps = [f for f in range(min_floor, max_floor + 1)
                if not any(z.serves(f) for z in self._zones.values())]
        if gaps:
            # A call to an unzoned floor would be parked and retried forever, and
            # `run_until_idle` would fail at the cap. Catch the misconfiguration at wiring time.
            raise ValueError(f"floors {gaps} are in no zone: calls there could never be assigned")

    def _serves(self, car: ElevatorCar, floor: int) -> bool:
        zone = self._zones.get(car.car_id)
        return True if zone is None else zone.serves(floor)

    def select(self, cars: Sequence[ElevatorCar], call: HallCall) -> ElevatorCar | None:
        origin_ok = [c for c in cars if self._serves(c, call.floor)]
        if call.destination is not None:
            both = [c for c in origin_ok if self._serves(c, call.destination)]
            origin_ok = both or origin_ok
        # An empty candidate list is a legitimate answer: every shipped strategy returns None for
        # it, and the bank parks the call and retries on the next tick.
        return self._inner.select(origin_ok, call)

    @property
    def name(self) -> str:
        return f"Zoned({self._inner.name})"


LOW_RISE = Zone("C1", low=1, high=10, also=frozenset({0}))
HIGH_RISE = Zone("C2", low=11, high=20, also=frozenset({0}))


def _zoned_bank() -> ElevatorBank:
    return build_bank(ZonedDispatch(LookDispatch(), [LOW_RISE, HIGH_RISE], 0, 20),
                      cars=2, top=20, starts=[0, 0])


def main() -> None:
    bank = _zoned_bank()
    plain = build_bank(LookDispatch(), cars=2, top=20, starts=[0, 0])

    # --- 1. the same call, with and without zoning --------------------------
    plain.request(15, 20)
    assert 15 in plain.car("C1").pending(), "undecorated LOOK ties on distance and takes C1"
    bank.request(15, 20)
    assert 15 in bank.car("C2").pending(), sorted(bank.car("C2").pending())
    assert not bank.car("C1").pending(), sorted(bank.car("C1").pending())
    print(f"  f15 call: plain {plain._strategy.name} -> C1 (wrong group); "
          f"{bank._strategy.name} -> C2")

    # --- 2. the destination preference splits a shared landing ---------------
    # Both cars serve the lobby, so the origin filter cannot choose. The declared destination can.
    bank.request(0, 18)
    assert 0 in bank.car("C2").pending() and 0 not in bank.car("C1").pending()
    bank.request(2, 8)
    assert 2 in bank.car("C1").pending(), sorted(bank.car("C1").pending())
    print("  lobby->f18 goes high (C2), f2->f8 goes low (C1): both ends of the trip respected")

    # --- 3. cars stay in their band for the whole run ------------------------
    highest = {c.car_id: c.floor for c in bank.cars}
    for _ in range(200):
        if bank.waiting_count == 0 and not any(c.busy for c in bank.cars):
            break
        bank.step()
        for c in bank.cars:
            highest[c.car_id] = max(highest[c.car_id], c.floor)
    assert len(bank.delivered) == 3, bank.delivered
    assert highest["C1"] == 8, highest          # its passenger's destination, nothing above it
    assert highest["C2"] == 20, highest
    print(f"  settled in {bank.stats.ticks} ticks; C1 never went above f{highest['C1']}, "
          f"C2 reached f{highest['C2']}")

    # --- 4. a zone with no car left is a *parked* call, not an outage --------
    orphan = _zoned_bank()
    orphan.take_out_of_service("C2")
    rider = orphan.request(15, 20)                 # only C2 serves f15, and C2 is withdrawn
    assert orphan.stats.calls_deferred == 1, orphan.stats
    assert orphan.stats.calls_placed == 1
    orphan.run(5)
    assert rider.boarded_at is None and orphan.waiting_count == 1
    print(f"  C2 withdrawn: the f15 call is parked ({orphan.stats.calls_deferred} deferred), "
          f"not dropped and not raised")

    orphan.car("C2").return_to_service()
    orphan.run_until_idle()
    assert rider.arrived_at is not None and len(orphan.delivered) == 1
    assert rider.wait_ticks >= 5, rider.wait_ticks
    print(f"  C2 back in service: the parked call was retried and the rider arrived at "
          f"t{rider.arrived_at} after waiting {rider.wait_ticks} ticks")

    # --- 5. a misconfigured zone table is a wiring bug, caught at wiring -----
    try:
        ZonedDispatch(LookDispatch(), [LOW_RISE], 0, 20)
        raise AssertionError("floors 11-20 belong to no zone")
    except ValueError as exc:
        print(f"  ValueError: {exc}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
