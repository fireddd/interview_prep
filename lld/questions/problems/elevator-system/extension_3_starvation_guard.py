"""Extension 3 (Staff) — Starvation: bounding it, and admitting what cannot be bounded.

The README names the hard case in one line: *under continuous requests in one direction, a request
for the opposite direction must eventually be served*, and then admits in "What still breaks" that
there is no starvation guard. This file builds the pathological input, proves the obvious fix is
the wrong fix, installs the right one, and renegotiates the contract to say exactly what is now
promised — which is less than you would like it to be.

THE TENSION
-----------
Follow-up 2 in the README answers the starvation question with "add an age term to the dispatch
cost". That answer is wrong for this system, and the demo below proves it rather than asserting it:
the identical traffic schedule starves the identical rider under `NearestCarDispatch`,
`LookDispatch` **and** `DestinationDispatch`. It has to. The starving call is *already assigned* to
a car — correctly, by every policy — and that car *does* come, *does* stop at his floor, and
*does* open its doors for his direction. He simply does not fit. `_exchange` re-issues the call,
the button lights again, and the whole thing repeats every twenty ticks forever. Starvation here is
a **boarding** failure sitting downstream of dispatch, and no scoring function, however aged, can
reach it. Rescoring a call that is already on the right car changes nothing.

So the fix cannot live in the `DispatchStrategy` seam that carried extensions 1 and 2's variation.
It has to live at the passenger exchange, which is `ElevatorBank`'s job, so `FairElevatorBank`
**subclasses the bank**. What it does there is the smallest intervention that works: when a landing
call has waited longer than `deadline`, the car holding that call gives up **one seat** — its
advertised capacity drops by one — until the aged rider is aboard. The blunt alternatives (stop
dispatching new hall calls to that car, or run it empty to the aged floor) cost a whole cabin to
buy the same guarantee.

AND WHAT IT STILL CANNOT PROMISE
-------------------------------
Not a wait bound. If riders arrive faster than the fleet can move them, every queue grows without
limit and no controller can bound anyone's wait; claiming "served within N ticks" would be a lie
that the first real morning peak exposes. What the guard actually buys is **bounded overtaking**:

    Once a call is the oldest call past `deadline`, at most `capacity - 1` further riders board
    its car ahead of it, and its car serves it within one sweep. Aged calls are targeted strictly
    oldest-first, so a call's remaining wait is a function of how many calls are older than it —
    a number that only ever decreases — and never of how long the arrival stream continues.

That is the difference between "you are 4th in line" and "you are 4th in line and the line is
being refilled from the front". The demo shows the plain bank giving the same rider a wait of 90
ticks at t=90 and 150 ticks at t=150 — wait growing with runtime is the signature of true
starvation — against a fixed 26 in the guarded bank at both horizons.

CONTRACT DELTA
--------------
  * `request` gains a **liveness guarantee it did not have**: every accepted hall call is
    eventually served, as long as the car holding it stays in service. The base contract promised
    only assignment-or-parking, which is a promise about the controller's bookkeeping and not about
    anybody actually being picked up.
  * `request` still does **not** guarantee a wait bound, and the new guard does not add one. Say
    this out loud to whoever asked for the feature, because "no starvation" is usually heard as
    "bounded wait".
  * `ElevatorCar.capacity` becomes **controller-managed**. While an aged call is outstanding, its
    car's `capacity` reads one lower than the physical cabin, and `free_space` reads `-1` for the
    duration of the one exchange where the held seat is handed over. `free_space` still means what
    a caller wants it to mean — seats a new rider may take — but it is no longer
    `physical_capacity - load`, and monitoring that assumed so must be corrected.
  * `take_out_of_service` finally does what the README already claims it does. The base bank
    re-dispatches the people who were aboard but silently drops the landing calls the car had
    accepted, so a waiting rider whose car goes on jacks is never picked up — demonstrated below
    against the unmodified bank. Liveness is not optional about that one, so the guard re-issues
    the aged call when its holder becomes unavailable.
  * New read-only views: `aged_call`, `reserved_car`, `seats_held`, `windows_opened`.

A detail worth keeping, because getting it wrong livelocks the building: the reserved seat has to
persist *between* stops, not just during one exchange. Reserve inside `_exchange` alone and the
passenger squeezed out at the lobby re-issues the hall call for the floor the car is standing on,
the restored capacity makes the car eligible for it again, it re-stops at the same floor next tick,
and it never leaves the lobby.

    python3 problems/elevator-system/extension_3_starvation_guard.py
"""
from __future__ import annotations

from collections.abc import Iterable

from solution import (
    DestinationDispatch,
    Direction,
    DispatchStrategy,
    ElevatorBank,
    ElevatorCar,
    ElevatorError,
    HallCall,
    LookDispatch,
    NearestCarDispatch,
    Passenger,
)


# ---------------------------------------------------------------------------
# A bug the pathological input found on the way in
# ---------------------------------------------------------------------------


class SafeLookDispatch(LookDispatch):
    """`LookDispatch` with one hole plugged, found by building the schedule below not by reading.

    `_cost` takes `max(car.pending())` on the reverse branch, but there is a one-tick window in
    which a car still reports a direction while its pending set is empty: it opened its doors for
    its last stop this tick, `_open_for` discarded the floor and set `direction`, and nothing has
    re-evaluated the direction yet. Saturating traffic hits that window constantly and the base
    cost function raises `ValueError: max() iterable argument is empty` from inside `request` — a
    hall button press crashing the controller. An extension may not edit `solution.py`, so it is
    fixed by subclass here; in the real tree it is a two-line guard in `_cost`.
    """

    def _cost(self, car: ElevatorCar, call: HallCall) -> int:
        if car.direction is not Direction.IDLE and not car.pending():
            return car.distance_to(call.floor) + self._idle_penalty
        return super()._cost(car, call)


class SafeDestinationDispatch(DestinationDispatch):
    """Same fix: `DestinationDispatch` delegates to a `LookDispatch` it constructs itself."""

    def __init__(self, shared_stop_bonus: int = 6) -> None:
        super().__init__(shared_stop_bonus)
        self._fallback = SafeLookDispatch()


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------


class FairElevatorBank(ElevatorBank):
    """`ElevatorBank` that holds a seat open for the oldest call past `deadline`."""

    def __init__(self, cars: Iterable[ElevatorCar], strategy: DispatchStrategy,
                 min_floor: int = 0, max_floor: int = 10, deadline: int = 10) -> None:
        super().__init__(cars, strategy, min_floor, max_floor)
        if deadline < 1:
            raise ValueError("deadline must be at least one tick")
        self.deadline = deadline
        # Which car holds which landing call. The base bank knows this and does not say, because
        # its contract deliberately keeps assignment private; the guard has to reserve the seat on
        # a specific car, so it records the answer `_assign` already computed.
        self._holder: dict[tuple[int, Direction], str] = {}
        self._aged: Passenger | None = None
        self._reserved_on: str | None = None
        self.seats_held = 0
        self.windows_opened = 0

    # -- views --------------------------------------------------------------
    @property
    def aged_call(self) -> Passenger | None:
        """The rider currently being protected, if any."""
        return self._aged

    @property
    def reserved_car(self) -> str | None:
        return self._reserved_on

    # -- mechanism ----------------------------------------------------------
    def _assign(self, call: HallCall) -> ElevatorCar | None:
        car = super()._assign(call)
        if car is not None:
            self._holder[(call.floor, call.direction)] = car.car_id
        return car

    def _reserve_on(self, car_id: str | None) -> None:
        """Move the held seat, releasing whichever car was giving one up before."""
        if car_id == self._reserved_on:
            return
        if self._reserved_on is not None:
            self.car(self._reserved_on).capacity += 1
        self._reserved_on = car_id
        if car_id is not None:
            self.car(car_id).capacity -= 1
            self.seats_held += 1

    def _rehome_if_orphaned(self, aged: Passenger) -> str | None:
        """Re-issue the aged call if the car holding it has gone on jacks.

        A second hole, found by asking what the liveness promise means when a car is withdrawn.
        `take_out_of_service` re-dispatches the people who were *aboard* — and the README says the
        car's pending hall calls are re-dispatched too — but the code only does the former:
        `ElevatorCar.take_out_of_service` clears all three stop sets and the bank never re-issues
        them. A rider standing on a landing whose assigned car is withdrawn is dropped, and
        `run_until_idle` then hits its cap. Under light traffic somebody presses the button again
        and nobody notices; under a liveness guarantee it is the whole ballgame.
        """
        key = (aged.origin, aged.direction)
        holder = self._holder.get(key)
        if holder is not None and self.car(holder).available:
            return holder
        if any(c.available for c in self._cars):
            self._assign(HallCall(aged.origin, aged.direction, aged.destination))
        holder = self._holder.get(key)
        return holder if holder is not None and self.car(holder).available else None

    def _refresh_priority(self) -> None:
        """Strictly oldest-first. That total order is what makes the queue a queue.

        Picking "any call past the deadline" would let two aged calls trade places forever, which
        is starvation again with extra steps.
        """
        aged = [p for queue in self._waiting.values() for p in queue
                if self.now - p.requested_at >= self.deadline]
        previous, self._aged = self._aged, (
            min(aged, key=lambda p: (p.requested_at, p.pid)) if aged else None)
        if self._aged is not None and self._aged is not previous:
            self.windows_opened += 1
        self._reserve_on(
            self._rehome_if_orphaned(self._aged) if self._aged is not None else None)

    def _exchange(self, car: ElevatorCar) -> None:
        aged = self._aged
        if aged is not None and car.car_id == self._reserved_on and car.floor == aged.origin:
            # We have arrived where the held seat was being held for. Hand it over: the aged rider
            # is at the head of his landing queue, because the queue is in arrival order and he is
            # by construction the oldest person on it.
            car.capacity += 1
            try:
                super()._exchange(car)
            finally:
                car.capacity -= 1
        else:
            super()._exchange(car)

    def step(self) -> None:
        with self._lock:
            self._refresh_priority()
            super().step()


# ---------------------------------------------------------------------------
# The pathological input
# ---------------------------------------------------------------------------
#
# A two-car, capacity-2 building. One rider waits at floor 3 to go up. Every twelve ticks — one
# round trip — four people arrive in the lobby wanting floor 8. Both cars fill at the lobby, climb
# past floor 3 with no room, drop everyone at 8, and come straight back down for the lobby crowd
# that arrived while they were up there. Floor 3 is never reached with a free seat.
#
# The demand is sustained and one-directional, which is the README's hard case verbatim, and it is
# also just a morning peak.

RUSH_PERIOD = 12
RUSH_BURST = 4
TOP = 10
CAPACITY = 2


def _cars(count: int = 2) -> list[ElevatorCar]:
    return [ElevatorCar(f"C{i + 1}", 0, TOP, capacity=CAPACITY, start_floor=0)
            for i in range(count)]


def morning_rush(bank: ElevatorBank, ticks: int) -> Passenger:
    """Drive the schedule. Deterministic: the tick loop is explicit, nothing sleeps."""
    victim = bank.request(3, 9)
    for t in range(ticks):
        if t % RUSH_PERIOD == 0:
            for _ in range(RUSH_BURST):
                bank.request(0, 8)
        bank.step()
    return victim


def worst_wait(bank: ElevatorBank) -> int:
    """Longest landing wait in the building, counting people still standing there."""
    standing = [bank.now - p.requested_at for q in bank._waiting.values() for p in q]
    return max(standing + [p.wait_ticks for p in bank.delivered])


def main() -> None:
    # --- 1. the starvation, and the proof that it is unbounded ---------------
    runs: dict[int, tuple[ElevatorBank, Passenger]] = {}
    for horizon in (90, 150):
        bank = ElevatorBank(_cars(), SafeLookDispatch(), 0, TOP)
        runs[horizon] = (bank, morning_rush(bank, horizon))

    short_bank, short_victim = runs[90]
    long_bank, long_victim = runs[150]
    assert short_victim.boarded_at is None and long_victim.boarded_at is None
    assert short_bank.now - short_victim.requested_at == 90
    assert long_bank.now - long_victim.requested_at == 150       # wait grows with runtime: starving
    assert len(short_bank.delivered) == 16 and len(long_bank.delivered) == 26
    print(f"  plain LOOK: the f3 rider has waited {short_bank.now} ticks at t90 and "
          f"{long_bank.now} at t150 while {len(long_bank.delivered)} later arrivals completed")

    # The signature of *this* system's starvation: the car answers the call and moves nobody.
    passes = [line for line in long_bank.log if "f3 up +0" in line]
    assert len(passes) == 13, len(passes)
    assert long_bank.stats.calls_reissued == 26, long_bank.stats
    print(f"    his call was answered {len(passes)} times, boarding zero people each time: "
          f"{passes[0]} ... {passes[-1]}")

    # --- 2. no dispatch policy fixes this -----------------------------------
    # README follow-up 2 says "add an age term to the dispatch cost". Here is why that is the wrong
    # seam: the three shipped policies disagree about everything except this rider.
    for name, strategy in (("nearest-car", NearestCarDispatch()),
                           ("LOOK", SafeLookDispatch()),
                           ("destination", SafeDestinationDispatch())):
        bank = ElevatorBank(_cars(), strategy, 0, TOP)
        victim = morning_rush(bank, 90)
        assert victim.boarded_at is None, name
        assert len(bank.delivered) == 16, (name, len(bank.delivered))
        print(f"    {name:>12}: victim boarded={victim.boarded_at}, "
              f"{len(bank.delivered)} others delivered — dispatch is not where this breaks")

    # --- 3. the guard ---------------------------------------------------------
    guarded: dict[int, tuple[FairElevatorBank, Passenger]] = {}
    for horizon in (90, 150):
        bank = FairElevatorBank(_cars(), SafeLookDispatch(), 0, TOP, deadline=10)
        guarded[horizon] = (bank, morning_rush(bank, horizon))

    fair90, fair_victim = guarded[90]
    fair150, fair_victim_long = guarded[150]
    assert fair_victim.boarded_at == 26, fair_victim
    assert fair_victim.arrived_at == 36, fair_victim
    assert fair_victim_long.boarded_at == 26                 # identical at both horizons: bounded
    print(f"  guarded (deadline=10): boarded at t{fair_victim.boarded_at}, delivered at "
          f"t{fair_victim.arrived_at} — the same tick whether the rush runs 90 or 150 ticks")

    served = [line for line in fair90.log if "f3" in line]
    assert served == ["t06 C1 stop f3 up +0 load=2", "t26 C2 stop f3 up +1 load=2"], served
    print(f"    t06 C1 passed him full; t26 C2 arrived with the held seat: {served[1]}")

    # --- 4. the bound that is actually claimed -------------------------------
    # Bounded overtaking: after the window opened at t10, at most capacity-1 riders boarded ahead
    # of him anywhere in the fleet, and the seat-holding car took exactly one.
    everyone = list(fair90.delivered) + [p for q in fair90._waiting.values() for p in q]
    ahead = [p for p in everyone
             if p.boarded_at is not None and 10 <= p.boarded_at < fair_victim.boarded_at]
    assert len(ahead) == CAPACITY - 1 == 1, [(p.pid, p.boarded_at) for p in ahead]
    assert fair90.windows_opened >= 1 and fair90.seats_held >= 1
    print(f"    exactly {len(ahead)} rider ({ahead[0].pid}) boarded ahead of him after the "
          f"deadline fired — the held seat leaves capacity-1={CAPACITY - 1} for everyone else")

    # ...and the bound that is *not* claimed: the building is genuinely overloaded, so the worst
    # wait in the fleet still grows. It grows far more slowly, and nobody is passed over forever.
    assert worst_wait(short_bank) == 90 and worst_wait(long_bank) == 150
    assert worst_wait(fair90) == 43, worst_wait(fair90)
    assert worst_wait(fair150) == 67, worst_wait(fair150)
    print(f"    worst wait in the building: plain {worst_wait(short_bank)}->"
          f"{worst_wait(long_bank)} (tracks runtime), guarded {worst_wait(fair90)}->"
          f"{worst_wait(fair150)} (tracks queue length, which is an overload problem, not a "
          f"fairness one)")

    # --- 5. what fairness cost -----------------------------------------------
    assert len(fair90.delivered) == len(short_bank.delivered) == 16
    assert len(fair150.delivered) == 28 > len(long_bank.delivered) == 26
    print(f"  throughput: {len(fair90.delivered)} vs {len(short_bank.delivered)} delivered at t90, "
          f"{len(fair150.delivered)} vs {len(long_bank.delivered)} at t150 — holding a seat cost "
          f"nothing here, because the stops it avoided were stops that boarded nobody")

    # --- 6. the guard is inert when nobody is starving ------------------------
    quiet = FairElevatorBank(_cars(), SafeLookDispatch(), 0, TOP, deadline=20)
    a = quiet.request(2, 8)
    b = quiet.request(7, 1)
    quiet.run_until_idle()
    assert (a.boarded_at, a.arrived_at) == (3, 11), a
    assert (b.boarded_at, b.arrived_at) == (14, 22), b       # 14 ticks waiting, under the deadline
    assert quiet.windows_opened == 0 and quiet.seats_held == 0
    assert quiet.aged_call is None
    assert all(c.capacity == CAPACITY for c in quiet.cars), [c.capacity for c in quiet.cars]
    print(f"  light traffic: {quiet.windows_opened} windows, {quiet.seats_held} seats held, every "
          f"car back at its physical capacity of {CAPACITY} — the guard costs nothing off-peak")

    # --- 7. the liveness promise survives a car being withdrawn ---------------
    # The plain bank does not: withdrawing a car clears the landing calls it had accepted and
    # nobody re-issues them, so the rider waits forever and `run_until_idle` hits its cap.
    dropped = ElevatorBank(_cars(), SafeLookDispatch(), 0, TOP)
    orphan = dropped.request(9, 2)
    dropped.run(1)
    dropped.take_out_of_service("C1")                          # C1 is the car holding his call
    assert all(not c.pending() for c in dropped.cars) and dropped.stats.calls_reissued == 0
    try:
        dropped.run_until_idle(max_ticks=60)
        raise AssertionError("the base bank should never settle: his call no longer exists")
    except ElevatorError:
        pass
    assert orphan.arrived_at is None and dropped.waiting_count == 1
    print(f"  plain bank, C1 withdrawn while holding a landing call: the call is gone, "
          f"{orphan.pid} still on f9 after {dropped.now} ticks, nothing re-issued")

    handover = FairElevatorBank(_cars(), SafeLookDispatch(), 0, TOP, deadline=4)
    stuck = handover.request(9, 2)
    handover.run(6)
    assert handover.aged_call is stuck and handover.reserved_car == "C1"
    handover.take_out_of_service("C1")
    handover.step()
    assert handover.reserved_car == "C2", handover.reserved_car
    assert handover.car("C1").capacity == CAPACITY             # seat handed back to the sick car
    assert handover.car("C2").capacity == CAPACITY - 1
    settled = handover.run_until_idle()
    assert stuck.arrived_at == 25, stuck
    assert all(c.capacity == CAPACITY for c in handover.cars)
    print(f"  guarded bank, same withdrawal: the aged call was re-issued to C2, the held seat "
          f"moved with it, and {stuck.pid} arrived at t{stuck.arrived_at} "
          f"({settled} ticks to idle)")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
