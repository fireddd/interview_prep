"""Extension 3 (Staff) — Occupancy-based surge pricing.

The operator wants the price to rise when the lot is nearly full. The code is trivial; deciding
what to promise is not.

The tension. The README states the guarantee twice — "pricing is a strategy taking
`(vehicle, duration)` with **no clock inside it**", and "the fee computation must be a pure
function of vehicle and duration so it can be unit tested without waiting three hours". Occupancy
is neither the vehicle nor the duration, so surge cannot be added without touching that promise.
There are exactly two places to put it and they are not equivalent:

  (a) *Live occupancy at checkout.* `compute` reads the lot. The strategy is no longer a function
      of its arguments, `quote()` stops being reproducible, and — the part that actually matters —
      the number the driver was shown at the barrier is not the number they are charged. The fee
      for a three-hour stay depends on how full the lot happens to be when they walk to the pay
      station, which is caused by other people and is not something they can act on. It is also
      untestable without a lot, which is the concrete form of the same complaint.

  (b) *Occupancy captured at entry, carried with the stay.* The band is fixed the moment the
      barrier lifts and never moves again.

I chose (b). `main()` builds (a) as well and asserts that it charges $12.00 for a stay it quoted at
$6.00, because a design decision is worth more when the rejected branch is executable.

The new guarantee, replacing the old one. `FeeStrategy.compute` is a pure function of
`(vehicle, duration, the entry snapshot recorded for that vehicle)`. The third input is written
exactly once per stay, inside the lot's critical section, and is immutable until the vehicle
leaves — so the *stay* is still priced deterministically and `quote(ticket, seconds)` is still a
pure projection that returns the same money before and after the lot fills up. What is lost is
context-freedom: you can no longer price a hypothetical vehicle by handing the strategy a duration,
because a plate with no snapshot has no band. That is resolved by defining the missing case rather
than leaving it: **no snapshot prices at base**, never surge. A pricing bug must not be able to
surprise a customer upward.

Client contract delta:
  * `set_fee_strategy` still swaps pricing at runtime, and pricing is still applied at checkout —
    but the *surge band* is fixed at entry, so tickets issued under one occupancy keep it. This is
    the first place the base contract's "the strategy in force at checkout wins" is only half true.
  * `quote(ticket_id, seconds)` gains a promise it did not have: it is now *stable* for the life of
    a ticket. That stability is the whole payoff of (b) and is asserted below.
  * Surge is bounded and disclosed: the multiplier comes from a fixed band table, so the fee is at
    most `max(band)` times base. It is a published tariff, not a variable one.
  * Money stays integer cents — multipliers are rationals, applied with ceiling division, so the
    operator never loses a fraction of a cent and rounding has one stated direction.

    python3 problems/parking-lot/extension_3_surge_pricing.py
"""
from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable

from solution import (
    AllocationStrategy,
    FakeClock,
    FeeStrategy,
    HourlyRate,
    Level,
    Money,
    ParkingLot,
    ParkingSpot,
    SpotSize,
    Ticket,
    Vehicle,
    VehicleType,
)


@dataclass(frozen=True, slots=True)
class SurgeBand:
    """Published tariff row: at or above `from_percent_full`, multiply base by num/den."""

    from_percent_full: int
    numerator: int
    denominator: int

    def apply(self, base: Money) -> Money:
        # Ceiling division keeps money integral and states the rounding direction once.
        return Money(-(-base.cents * self.numerator // self.denominator))


def _band_for(bands: Sequence[SurgeBand], percent_full: int) -> SurgeBand:
    for band in bands:                      # stored high-to-low, so first match is the tightest
        if percent_full >= band.from_percent_full:
            return band
    raise ValueError("band table must cover 0% full")


class SurgeAtEntryRate(FeeStrategy):
    """Decorator over any `FeeStrategy`, banding on the occupancy recorded at entry.

    The snapshot table is keyed by plate, which is free: the base design already enforces
    one-plate-one-entry through its plate index, so a plate identifies at most one live stay.
    That is the same structure earning a second use that the README points at for lost tickets.
    """

    def __init__(self, inner: FeeStrategy, bands: Sequence[SurgeBand]) -> None:
        if not any(b.from_percent_full == 0 for b in bands):
            raise ValueError("band table must include a 0% base band")
        self._inner = inner
        self._bands = sorted(bands, key=lambda b: -b.from_percent_full)
        self._at_entry: dict[str, int] = {}

    # -- written by the lot, once per stay, under the lot's lock ------------
    def record_entry(self, plate: str, percent_full: int) -> None:
        self._at_entry[plate] = percent_full

    def forget(self, plate: str) -> None:
        self._at_entry.pop(plate, None)

    def recorded(self, plate: str) -> int | None:
        return self._at_entry.get(plate)

    # -- pricing ------------------------------------------------------------
    def compute(self, vehicle: Vehicle, seconds: float) -> Money:
        base = self._inner.compute(vehicle, seconds)
        percent = self._at_entry.get(vehicle.plate, 0)   # no snapshot => base, never surge
        return _band_for(self._bands, percent).apply(base)

    @property
    def max_multiplier(self) -> float:
        return max(b.numerator / b.denominator for b in self._bands)

    @property
    def name(self) -> str:
        return f"SurgeAtEntry({self._inner.name})"


class SurgeLot(ParkingLot):
    """Takes the occupancy snapshot inside `park`'s critical section.

    Subclassed rather than wrapped for the same reason extension 2 was: a wrapper could only read
    occupancy *after* `park` returned and the lock dropped, so a concurrent arrival could move the
    lot across a band edge between the take and the snapshot. Here the snapshot is part of the
    admission, which is what makes "the price you were quoted at the barrier" a defensible claim.

    The occupancy recorded *includes* this vehicle: you are charged for the lot you are joining,
    not the one you found. Either rule is defensible; the point is that it must be written down.
    """

    def __init__(
        self,
        levels: Sequence[Level],
        fee_strategy: FeeStrategy,
        allocation: AllocationStrategy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(levels, fee_strategy, allocation, clock)
        self._surge = fee_strategy if isinstance(fee_strategy, SurgeAtEntryRate) else None

    def park(self, vehicle: Vehicle) -> Ticket:
        with self._lock:
            ticket = super().park(vehicle)
            if self._surge is not None:
                self._surge.record_entry(vehicle.plate, self.percent_full)
            return ticket

    def set_fee_strategy(self, strategy: FeeStrategy) -> None:
        """Runtime swapping still works; the lot just stops snapshotting for a plain strategy."""
        with self._lock:
            super().set_fee_strategy(strategy)
            self._surge = strategy if isinstance(strategy, SurgeAtEntryRate) else None

    def _release(self, ticket: Ticket) -> ParkingSpot:
        # Covers exit_gate *and* reclaim_abandoned, so snapshots cannot outlive their stay.
        spot = super()._release(ticket)
        if self._surge is not None:
            self._surge.forget(ticket.vehicle.plate)
        return spot

    @property
    def percent_full(self) -> int:
        with self._lock:
            return (self.capacity - self.free_spots) * 100 // self.capacity


class LiveOccupancySurgeRate(FeeStrategy):
    """The design NOT chosen. Kept because `main()` asserts what is wrong with it."""

    def __init__(self, inner: FeeStrategy, lot: ParkingLot, bands: Sequence[SurgeBand]) -> None:
        self._inner = inner
        self._lot = lot
        self._bands = sorted(bands, key=lambda b: -b.from_percent_full)

    def compute(self, vehicle: Vehicle, seconds: float) -> Money:
        percent = (self._lot.capacity - self._lot.free_spots) * 100 // self._lot.capacity
        return _band_for(self._bands, percent).apply(self._inner.compute(vehicle, seconds))

    @property
    def name(self) -> str:
        return f"LiveSurge({self._inner.name})"


TARIFF = (
    SurgeBand(from_percent_full=80, numerator=2, denominator=1),
    SurgeBand(from_percent_full=50, numerator=3, denominator=2),
    SurgeBand(from_percent_full=0, numerator=1, denominator=1),
)


def _compact_level(index: int, count: int) -> Level:
    return Level(index, [
        ParkingSpot(f"L{index}-C{n:02d}", index, SpotSize.COMPACT, distance=10 * n)
        for n in range(count)
    ])


def car(plate: str) -> Vehicle:
    return Vehicle(plate, VehicleType.CAR)


def base_rate() -> HourlyRate:
    return HourlyRate({VehicleType.CAR: 200}, grace_seconds=0)


def main() -> None:
    clock = FakeClock()
    surge = SurgeAtEntryRate(base_rate(), TARIFF)
    lot = SurgeLot([_compact_level(0, 10)], surge, clock=clock)
    three_hours = 3 * 3600

    # --- 1. quiet lot, base price ------------------------------------------
    early = lot.park(car("EARLY"))
    quoted_at_entry = lot.quote(early.ticket_id, three_hours)
    assert lot.percent_full == 10, lot.percent_full
    assert quoted_at_entry == Money(600), quoted_at_entry
    assert surge.recorded("EARLY") == 10
    print(f"  EARLY entered a {lot.percent_full}% full lot; barrier quoted {quoted_at_entry} for 3h")

    # --- 2. the lot fills; every arrival gets its own band ------------------
    fillers = [lot.park(car(f"F{n}")) for n in range(2, 9)]
    assert lot.percent_full == 80, lot.percent_full
    assert surge.recorded("F5") == 50 and surge.recorded("F8") == 80
    print(f"  seven more arrive -> {lot.percent_full}% full "
          f"(F5 banded at 50%, F8 at 80%)")

    # --- 3. THE assertion: the quote did not move under EARLY's feet --------
    assert lot.quote(early.ticket_id, three_hours) == quoted_at_entry
    print(f"  EARLY's 3h quote at {lot.percent_full}% full: still {quoted_at_entry} — stable")

    clock.advance(three_hours)
    r_f5 = lot.checkout(fillers[3].ticket_id)          # F5
    assert r_f5.amount == Money(900), r_f5.amount      # 600 base x 3/2
    assert r_f5.priced_by == "SurgeAtEntry(HourlyRate)"
    print(f"  F5 stayed 3h from a 50%-full lot -> {r_f5.amount} ({r_f5.priced_by})")

    # --- 4. and it survives the lot emptying again --------------------------
    for ticket in fillers[:6]:                          # F2..F7 pay up and drive out
        lot.checkout(ticket.ticket_id)
        lot.exit_gate(ticket.ticket_id)
    assert lot.percent_full == 20, lot.percent_full
    assert surge.recorded("F5") is None                 # snapshot released with the bay

    r_early = lot.checkout(early.ticket_id)
    r_f8 = lot.checkout(fillers[-1].ticket_id)          # F8
    assert r_early.amount == quoted_at_entry == Money(600), r_early.amount
    assert r_f8.amount == Money(1200), r_f8.amount
    assert r_f8.amount.cents <= int(surge.max_multiplier * 600)   # bounded by the published tariff
    print(f"  lot back to {lot.percent_full}% full, yet EARLY pays {r_early.amount} and "
          f"F8 pays {r_f8.amount} — both the price they were told")

    # --- 5. a plate with no snapshot prices at base, never surge -------------
    fresh = SurgeAtEntryRate(base_rate(), TARIFF)       # empty snapshot table
    lot.set_fee_strategy(fresh)
    assert lot.quote(r_f8.ticket_id, three_hours) == Money(600)
    print("  strategy swapped mid-stay; an unknown plate prices at base, never upward")

    # --- 6. the rejected design, executed --------------------------------
    live_clock = FakeClock()
    live_lot = ParkingLot([_compact_level(0, 10)], base_rate(), clock=live_clock)
    live_lot.set_fee_strategy(LiveOccupancySurgeRate(base_rate(), live_lot, TARIFF))

    victim = live_lot.park(car("VICTIM"))
    live_quote = live_lot.quote(victim.ticket_id, three_hours)
    assert live_quote == Money(600), live_quote
    for n in range(2, 11):
        live_lot.park(car(f"L{n}"))
    live_clock.advance(three_hours)
    live_receipt = live_lot.checkout(victim.ticket_id)
    assert live_receipt.amount == Money(1200), live_receipt.amount
    assert live_receipt.amount != live_quote, "this is the whole objection to design (a)"
    print(f"  rejected design (a): quoted {live_quote} at entry, billed {live_receipt.amount} at "
          f"checkout for the same 3h — congestion caused by other drivers")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
