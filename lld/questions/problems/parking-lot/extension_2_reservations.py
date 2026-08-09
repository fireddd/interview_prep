"""Extension 2 (Senior) — Advance reservations with hold expiry.

A driver books a bay from the app before leaving home. The bay must be withheld from walk-ins
immediately, handed to that driver when they arrive, and returned to the pool if they never show.

The interesting constraint is that a hold is a *second* way to consume capacity, and `park`'s
guarantee — "the check-for-space and the take are a single critical section" — has to keep holding
across both. That forces the design: `ReservableLot` **subclasses** `ParkingLot` rather than
wrapping it, because the lot's lock is private and atomicity is not composable from outside. A
`ReservationDesk` façade holding a `ParkingLot` could only do `reserve` *after* `park` released the
lock, which is exactly the check-then-act race the base class exists to prevent. That is the lesson
of this tier: you can add *policy* from outside (extension 1 did), but a new operation that must be
atomic with respect to an existing one has to live inside the same critical section.

Given the subclass, the take itself is free: a hold reserves a real bay through the existing
`AllocationStrategy` seam, so the bay leaves the free heap and walk-ins stop seeing it with no
change to `Level`, and `claim` reinstalls a one-shot pinned strategy and calls `super().park`, so
duplicate-plate checking, ticket ids, the plate index and the stats all come from the base path.

Client contract delta:
  * New: `reserve(vehicle, hold_seconds) -> Hold`, `claim(hold_id) -> Ticket`,
    `cancel(hold_id) -> ParkingSpot`, `sweep_expired_holds() -> list[str]`, `held_spots`.
  * Changed: `park` may now raise `LotFullError` while `spot(id).is_free` is true for some bay —
    a held bay is physically empty and logically taken. `availability()` and `free_spots` count
    held bays as *unavailable*, which is the number the display board must show.
  * Unchanged: `park`, `checkout`, `exit_gate` keep every guarantee they had. A claimed hold
    produces an ordinary `Ticket`; nothing downstream can tell it was reserved.
  * Expiry is lazy — swept at the start of `park`, `reserve` and `claim`. Between the expiry
    instant and the next such call the board under-reports free bays by the number of dead holds.
    `sweep_expired_holds()` exists so a timer can close that window; a wall-clock sweeper is the
    production answer and is deliberately not started here.

    python3 problems/parking-lot/extension_2_reservations.py
"""
from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable

from solution import (
    AllocationStrategy,
    DuplicateVehicleError,
    FakeClock,
    FeeStrategy,
    FlatRate,
    Level,
    LotFullError,
    Money,
    ParkingError,
    ParkingLot,
    ParkingSpot,
    SpotSize,
    Ticket,
    Vehicle,
    VehicleType,
)


class HoldExpiredError(ParkingError):
    """The hold timed out and its bay went back to the walk-in pool."""


class UnknownHoldError(ParkingError):
    """No such hold: never issued, already claimed, or already cancelled."""


@dataclass(frozen=True, slots=True)
class Hold:
    """A bay withheld for a named vehicle until `expires_at`. Value object, like `Ticket`."""

    hold_id: str
    vehicle: Vehicle
    spot_id: str
    level_index: int
    expires_at: float


class _PinnedSpot(AllocationStrategy):
    """One-shot strategy that hands back a single already-reserved bay.

    It ignores the vehicle, which would be indefensible as a general policy and is safe here
    because it is installed and removed inside one hold of the lot's reentrant lock, so no other
    caller can ever observe it.
    """

    def __init__(self, spot: ParkingSpot) -> None:
        self._spot = spot

    def allocate(self, levels: Sequence[Level], vehicle: Vehicle) -> ParkingSpot | None:
        return self._spot


class ReservableLot(ParkingLot):
    """`ParkingLot` plus a hold lifecycle. Subclassed on purpose — see the module docstring."""

    def __init__(
        self,
        levels: Sequence[Level],
        fee_strategy: FeeStrategy,
        allocation: AllocationStrategy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(levels, fee_strategy, allocation, clock)
        self._holds: dict[str, Hold] = {}
        self._held_by_plate: dict[str, str] = {}
        self._dead_holds: dict[str, str] = {}       # so `claim` can say *why* a hold is gone
        self._hold_ids = itertools.count(1)
        self.holds_expired = 0

    # -- the new lifecycle --------------------------------------------------
    def reserve(self, vehicle: Vehicle, hold_seconds: float) -> Hold:
        """Withhold a fitting bay for this vehicle. Same critical section as `park`."""
        if hold_seconds <= 0:
            raise ValueError("a hold must last a positive number of seconds")
        with self._lock:
            self._expire_holds()
            if vehicle.plate in self._by_plate:
                raise DuplicateVehicleError(f"{vehicle.plate} is already inside")
            if vehicle.plate in self._held_by_plate:
                raise DuplicateVehicleError(f"{vehicle.plate} already holds a reservation")
            spot = self._allocation.allocate(self._levels, vehicle)
            if spot is None:
                self.stats.rejected_full += 1
                raise LotFullError(f"no free {vehicle.kind.label} bay to hold for {vehicle.plate}")
            hold = Hold(
                hold_id=f"H{next(self._hold_ids):04d}",
                vehicle=vehicle,
                spot_id=spot.spot_id,
                level_index=spot.level_index,
                expires_at=self._clock() + hold_seconds,
            )
            self._holds[hold.hold_id] = hold
            self._held_by_plate[vehicle.plate] = hold.hold_id
            return hold

    def claim(self, hold_id: str) -> Ticket:
        """Turn a live hold into an ordinary ticket on the bay that was held."""
        with self._lock:
            self._expire_holds()
            hold = self._holds.get(hold_id)
            if hold is None:
                reason = self._dead_holds.get(hold_id)
                if reason == "expired":
                    raise HoldExpiredError(f"hold {hold_id} expired; the bay was released")
                if reason is not None:
                    raise UnknownHoldError(f"hold {hold_id} was already {reason}")
                raise UnknownHoldError(f"no such hold {hold_id!r}")
            self._forget_hold(hold, "claimed")
            _level, spot = self._spots[hold.spot_id]
            saved = self._allocation
            self._allocation = _PinnedSpot(spot)
            try:
                return super().park(hold.vehicle)
            finally:
                self._allocation = saved

    def cancel(self, hold_id: str) -> ParkingSpot:
        """Give the bay back before the hold expires. Idempotency is not promised: cancelling
        twice raises, because a caller who cancels a hold id they no longer own has a bug."""
        with self._lock:
            self._expire_holds()
            hold = self._holds.get(hold_id)
            if hold is None:
                raise UnknownHoldError(f"no live hold {hold_id!r}")
            self._forget_hold(hold, "cancelled")
            return self._release_held_spot(hold)

    # -- expiry -------------------------------------------------------------
    def park(self, vehicle: Vehicle) -> Ticket:
        """Base behaviour, with dead holds swept first so a walk-in never loses to a ghost."""
        with self._lock:
            self._expire_holds()
            return super().park(vehicle)

    def sweep_expired_holds(self) -> list[str]:
        """Public hook for a timer, so the display board is not stale until the next arrival."""
        with self._lock:
            return self._expire_holds()

    def _expire_holds(self) -> list[str]:
        now = self._clock()
        dead = [h for h in self._holds.values() if h.expires_at <= now]
        for hold in dead:
            self._forget_hold(hold, "expired")
            self._release_held_spot(hold)
            self.holds_expired += 1
        return [h.hold_id for h in dead]

    def _forget_hold(self, hold: Hold, reason: str) -> None:
        del self._holds[hold.hold_id]
        del self._held_by_plate[hold.vehicle.plate]
        self._dead_holds[hold.hold_id] = reason

    def _release_held_spot(self, hold: Hold) -> ParkingSpot:
        level, spot = self._spots[hold.spot_id]
        level.release(spot)
        return spot

    # -- views --------------------------------------------------------------
    @property
    def held_spots(self) -> int:
        with self._lock:
            return len(self._holds)


def _compact_level(index: int, count: int) -> Level:
    """Demo fixture: one floor of `count` compact bays, distance increasing with bay number."""
    return Level(index, [
        ParkingSpot(f"L{index}-C{n:02d}", index, SpotSize.COMPACT, distance=10 * n)
        for n in range(count)
    ])


def car(plate: str) -> Vehicle:
    return Vehicle(plate, VehicleType.CAR)


def main() -> None:
    clock = FakeClock()
    lot = ReservableLot([_compact_level(0, 3)], FlatRate(500), clock=clock)
    print(f"== 3-bay lot opens: {lot.display_board()} ==")

    # --- 1. a hold withholds real capacity ---------------------------------
    hold = lot.reserve(car("RES-1"), hold_seconds=1800)
    assert lot.held_spots == 1
    assert lot.free_spots == 2, lot.free_spots
    print(f"  reserved {hold.spot_id} for RES-1 until t={hold.expires_at:.0f}s; {lot.display_board()}")

    lot.park(car("WALK-1"))
    lot.park(car("WALK-2"))
    assert lot.free_spots == 0
    try:
        lot.park(car("WALK-3"))
        raise AssertionError("a bay held for RES-1 must not be sold to a walk-in")
    except LotFullError as exc:
        # The point of the tier: the bay is physically empty and logically taken.
        assert lot.spot(hold.spot_id).is_free is False  # held bays read as occupied by the holder
        print(f"  LotFullError: {exc} — while {hold.spot_id} stands empty, held")

    # --- 2. claiming lands on exactly the held bay --------------------------
    ticket = lot.claim(hold.hold_id)
    assert ticket.spot_id == hold.spot_id, (ticket.spot_id, hold.spot_id)
    assert lot.held_spots == 0 and lot.free_spots == 0
    assert lot.stats.admitted == 3
    print(f"  RES-1 arrived and claimed {ticket.spot_id} as ticket {ticket.ticket_id}")

    # --- 3. a claimed hold is spent ----------------------------------------
    try:
        lot.claim(hold.hold_id)
        raise AssertionError("a hold is single-use")
    except UnknownHoldError as exc:
        # Distinguished from expiry on purpose: "you already used this" and "you were too slow"
        # are different support calls.
        print(f"  second claim rejected: {exc}")

    # --- 4. expiry returns the capacity ------------------------------------
    assert lot.checkout(ticket.ticket_id).amount == Money(500)
    lot.exit_gate(ticket.ticket_id)
    assert lot.free_spots == 1

    stale = lot.reserve(car("NO-SHOW"), hold_seconds=600)
    try:
        lot.park(car("WALK-4"))
        raise AssertionError("the held bay must be withheld")
    except LotFullError:
        pass
    clock.advance(601)
    late = lot.park(car("WALK-4"))          # the sweep runs first, so this now succeeds
    assert late.spot_id == stale.spot_id, (late.spot_id, stale.spot_id)
    assert lot.holds_expired == 1 and lot.held_spots == 0
    print(f"  NO-SHOW's hold on {stale.spot_id} expired; WALK-4 took that exact bay")

    try:
        lot.claim(stale.hold_id)
        raise AssertionError("an expired hold must not be claimable")
    except HoldExpiredError as exc:
        print(f"  claim after expiry rejected: {exc}")

    # --- 5. cancel returns capacity immediately -----------------------------
    assert lot.checkout(late.ticket_id).amount == Money(500)
    lot.exit_gate(late.ticket_id)
    cancelled = lot.reserve(car("CHANGED-MIND"), hold_seconds=3600)
    assert lot.free_spots == 0
    freed = lot.cancel(cancelled.hold_id)
    assert freed.spot_id == cancelled.spot_id and lot.free_spots == 1
    print(f"  CHANGED-MIND cancelled; {freed.spot_id} back in the index immediately")

    # --- 6. the hard part: holds and walk-ins race for the same heap --------
    contended = ReservableLot([_compact_level(0, 6), _compact_level(1, 6)],
                              FlatRate(500), clock=FakeClock())
    taken: list[str] = []
    guard = threading.Lock()

    def rush(worker: int) -> None:
        for attempt in range(6):
            try:
                if attempt % 2 == 0:
                    spot_id = contended.reserve(car(f"W{worker}-R{attempt}"), 3600).spot_id
                else:
                    spot_id = contended.park(car(f"W{worker}-P{attempt}")).spot_id
            except LotFullError:
                return
            with guard:
                taken.append(spot_id)

    threads = [threading.Thread(target=rush, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
    assert not any(t.is_alive() for t in threads), "worker threads must finish"
    assert len(taken) == 12, f"expected 12 consumed bays, got {len(taken)}"
    assert len(set(taken)) == 12, "a bay was both held and parked on"
    assert contended.free_spots == 0
    assert contended.held_spots + contended.stats.admitted == 12
    print(f"  8 threads interleaving reserve/park over 12 bays -> {len(set(taken))} distinct bays, "
          f"{contended.held_spots} held + {contended.stats.admitted} parked, 0 collisions")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
