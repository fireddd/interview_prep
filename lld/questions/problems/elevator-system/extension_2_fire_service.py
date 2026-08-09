"""Extension 2 (Senior) — Fire service mode: Phase I recall and Phase II manual control.

The fire alarm sounds. Every car drops whatever it was doing, runs non-stop to the recall floor,
opens up and stays there. Nobody may call a lift; the landing buttons are dead. Then a firefighter
arrives, takes one named car, and drives it by hand — cabin buttons only.

This is README follow-up 1, and the interesting part is the sentence in it: fire service is *a
state on the bank, not a strategy*, because it suspends the policy rather than replacing it. A
`DispatchStrategy` that returns `None` for everything would look superficially similar and would be
wrong in three separate ways — the cars already holding calls would keep serving them, `_assign`
would park the suppressed calls and replay them the moment the alarm cleared, and `press_inside` is
documented to bypass dispatch entirely so cabin buttons would stay live during the recall.

So this is the tier where composition stops being free. `ElevatorBank` gives no way to say "forget
your stops", and it must not — `take_out_of_service` is the only existing stop-clearing path, and
it sets `MAINTENANCE` and strands the riders on the landing, which during a fire is exactly the
wrong thing to do with the people in the shaft. Both classes are therefore **subclassed**:
`RecallCar` adds `recall_to` (clear all three stop sets, press one floor) and `disembark_all`, and
`FireServiceBank` adds the phase state machine. That fact is worth stating out loud rather than
hiding: the seam that existed for dispatch does not exist for "suspend the whole controller", and
recognising which of the two you need is the actual question.

Contract delta — four changes, all deliberate:

  * `request` **raises `FireServiceActive`** in any phase but NORMAL. This is a third "no car"
    condition and it is not `NoCarAvailableError`: the fleet is healthy, it is refusing you. The
    call is *rejected*, not parked, because a call parked during a fire would be replayed onto a
    building people have left.
  * `press_inside` also raises during Phase I — the one place the base contract's "cabin buttons
    never go through dispatch" is overridden, because in Phase I nobody should be in a cabin. In
    Phase II it works again, for the released car only.
  * `take_out_of_service`'s promise that nobody is stranded is kept, differently: riders aboard are
    carried *down* to the recall floor rather than put out at whatever floor the car had reached.
    A fire recall is the one time you must not open the doors on an intermediate floor.
  * Evacuees do **not** appear in `delivered` and do not increment `stats.delivered`. They are in
    the new `evacuated` view. Nobody reached the floor they asked for, and recording an evacuation
    as a delivery would corrupt the only wait-time series the building has.

Atomicity: `trigger_alarm` takes the bank's own `RLock`, the same one `step` holds. Half a recall
— two cars redirected, the third still climbing towards a call placed a microsecond before the
alarm — is the failure this prevents, and it is why the lock is on the bank rather than per car.

    python3 problems/elevator-system/extension_2_fire_service.py
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from enum import Enum

from solution import (
    DispatchStrategy,
    DoorState,
    ElevatorBank,
    ElevatorCar,
    ElevatorError,
    LookDispatch,
    Passenger,
)


class FireServiceActive(ElevatorError):
    """Raised when a caller presses a button that fire service has taken away."""


class FirePhase(Enum):
    NORMAL = "normal"
    RECALL = "recall"        # Phase I in progress: cars driving to the recall floor
    PARKED = "parked"        # Phase I complete: every in-service car is at the recall floor
    PHASE_TWO = "phase_two"  # one car released to a firefighter, cabin buttons live for it


class RecallCar(ElevatorCar):
    """`ElevatorCar` plus the two operations fire service needs and normal service must not have.

    Both reach into the car's private stop sets, which is precisely why they live on a subclass and
    not on a helper: "abandon every stop you hold" is an operation the base class deliberately does
    not expose, because in normal service it loses hall calls that the bank believes are assigned.
    """

    def recall_to(self, floor: int) -> None:
        self._check_floor(floor)
        # Cabin calls go too. During a recall the car does not stop for its own riders — the whole
        # point is a non-stop run — and they are let off at the recall floor instead.
        self._cabin.clear()
        self._hall_up.clear()
        self._hall_down.clear()
        if floor != self.floor or self.door is DoorState.CLOSED:
            self._cabin.add(floor)

    def disembark_all(self) -> list[Passenger]:
        leaving, self._onboard = self._onboard, []
        return leaving


class FireServiceBank(ElevatorBank):
    """`ElevatorBank` plus a building-level mode that suspends the controller."""

    def __init__(self, cars: Iterable[RecallCar], strategy: DispatchStrategy,
                 min_floor: int = 0, max_floor: int = 10, recall_floor: int = 0) -> None:
        super().__init__(cars, strategy, min_floor, max_floor)
        self._check_floor(recall_floor)
        self.recall_floor = recall_floor
        self.phase = FirePhase.NORMAL
        self._released_car: str | None = None
        self._evacuated: list[Passenger] = []

    # -- views --------------------------------------------------------------
    @property
    def evacuated(self) -> tuple[Passenger, ...]:
        """Everyone the alarm stopped serving: riders put out at the recall floor, and the
        landing queues, who are told to take the stairs. Not deliveries."""
        return tuple(self._evacuated)

    @property
    def recall_complete(self) -> bool:
        """Every car that is *in service* is standing at the recall floor with nothing to do.

        A car already withdrawn for maintenance is not part of the recall. It is not going
        anywhere, its stop sets were emptied when it was withdrawn, and blocking Phase II on it
        would mean a fire crew waiting for a lift that is on jacks.
        """
        return all(c.floor == self.recall_floor and not c.pending()
                   for c in self._cars if c.available)

    # -- the mode -----------------------------------------------------------
    def trigger_alarm(self) -> int:
        """Phase I. Returns how many people the building stopped serving. Idempotent."""
        with self._lock:
            if self.phase is not FirePhase.NORMAL:
                return 0
            self.phase = FirePhase.RECALL
            affected = 0
            for floor, queue in self._waiting.items():
                self._evacuated.extend(queue)
                affected += len(queue)
                self._waiting[floor] = []
            # Parked calls are dropped, not held. Replaying them after the all-clear would send
            # cars to landings that were evacuated an hour ago.
            self._unassigned.clear()
            for car in self._cars:
                if car.available:
                    car.recall_to(self.recall_floor)
                    affected += car.load
            return affected

    def enter_phase_two(self, car_id: str) -> None:
        with self._lock:
            if self.phase is not FirePhase.PARKED:
                raise FireServiceActive(
                    f"phase II needs the recall to have finished (phase is {self.phase.value})")
            car = self.car(car_id)
            if not car.available:
                raise FireServiceActive(f"{car_id} is in maintenance")
            self._released_car = car_id
            self.phase = FirePhase.PHASE_TWO

    def reset(self) -> None:
        """The all-clear. Normal dispatch resumes with no memory of the calls it dropped."""
        with self._lock:
            self.phase = FirePhase.NORMAL
            self._released_car = None

    # -- overridden contract surface ----------------------------------------
    def request(self, origin: int, destination: int) -> Passenger:
        with self._lock:
            if self.phase is not FirePhase.NORMAL:
                raise FireServiceActive("hall buttons are disabled: fire service is active")
            return super().request(origin, destination)

    def press_inside(self, car_id: str, floor: int) -> None:
        with self._lock:
            if self.phase is FirePhase.PHASE_TWO and car_id == self._released_car:
                return super().press_inside(car_id, floor)
            if self.phase is not FirePhase.NORMAL:
                raise FireServiceActive(
                    f"cabin buttons in {car_id} are disabled: fire service is active")
            return super().press_inside(car_id, floor)

    def _exchange(self, car: ElevatorCar) -> None:
        if self.phase is FirePhase.NORMAL:
            return super()._exchange(car)
        # Under fire service nobody boards, and everyone aboard gets out where the car stopped —
        # which the recall guarantees is the recall floor, because it is the only pending stop.
        assert isinstance(car, RecallCar)
        leaving = car.disembark_all()
        self._evacuated.extend(leaving)
        self.log.append(f"t{self.now:02d} {car.car_id} recall f{car.floor} evac {len(leaving)}")

    def step(self) -> None:
        with self._lock:
            super().step()
            if self.phase is FirePhase.RECALL and self.recall_complete:
                self.phase = FirePhase.PARKED


def build_fire_bank(cars: int = 3, top: int = 10, starts: Sequence[int] = (0, 0, 0),
                    capacity: int = 8, recall_floor: int = 0) -> FireServiceBank:
    return FireServiceBank(
        [RecallCar(f"C{i + 1}", 0, top, capacity=capacity, start_floor=starts[i])
         for i in range(cars)],
        LookDispatch(), 0, top, recall_floor=recall_floor)


def main() -> None:
    bank = build_fire_bank(cars=3, top=10, starts=(0, 4, 9))

    # --- 1. an ordinary morning, mid-flight ---------------------------------
    riding = bank.request(4, 10)     # boards almost immediately from C2's floor
    waiting = bank.request(2, 8)
    high = bank.request(9, 1)
    bank.run(4)
    assert riding.boarded_at == 1, riding.boarded_at
    aboard = [c for c in bank.cars if c.load]
    assert len(bank.delivered) == 0
    print(f"  t{bank.now}: {bank.snapshot()}  waiting={bank.waiting_count} "
          f"aboard={[c.car_id for c in aboard]}")

    # --- 2. the alarm: one atomic redirect ----------------------------------
    stops_before = {c.car_id: c.stats.stops for c in bank.cars}
    affected = bank.trigger_alarm()
    assert bank.phase is FirePhase.RECALL
    assert affected == 3, affected                       # all three had boarded by t4
    assert bank.waiting_count == 0, bank.waiting_count
    for car in bank.cars:
        assert car.pending() == {0} or (car.floor == 0 and not car.pending()), car
    print(f"  alarm: {affected} people stop being served, every car re-targeted to f0 "
          f"in one critical section")

    # --- 3. the buttons are dead --------------------------------------------
    for label, thunk in (("request(3, 7)", lambda: bank.request(3, 7)),
                         ("press_inside('C2', 6)", lambda: bank.press_inside("C2", 6))):
        try:
            thunk()
            raise AssertionError(f"{label} should have been refused")
        except FireServiceActive as exc:
            print(f"  {label} -> FireServiceActive: {exc}")

    # --- 4. the recall runs non-stop ----------------------------------------
    # The hard part of Phase I: a car carrying someone to floor 10 must not stop at 10 on the way
    # down. Watching the doors every tick is the honest way to assert "non-stop".
    ticks = 0
    while bank.phase is FirePhase.RECALL and ticks < 40:
        bank.step()
        ticks += 1
        for car in bank.cars:
            assert not (car.door is DoorState.OPEN and car.floor != 0), \
                f"{car.car_id} opened its doors at f{car.floor} during a recall"
    assert bank.phase is FirePhase.PARKED, bank.phase
    assert ticks == 8, ticks                        # C3 from f7: 7 floors, then a tick to open
    assert all(c.floor == 0 for c in bank.cars)
    for car in bank.cars:
        assert car.stats.stops - stops_before[car.car_id] == 1, car.car_id
    print(f"  phase I complete in {ticks} ticks: every car at f0, exactly one stop each, "
          f"no doors opened above the lobby")

    # --- 5. an evacuation is not a delivery ---------------------------------
    assert len(bank.evacuated) == 3, bank.evacuated
    assert {p.pid for p in bank.evacuated} == {riding.pid, waiting.pid, high.pid}
    assert bank.delivered == () and bank.stats.delivered == 0
    assert riding.arrived_at is None                # wanted f10, is standing in the lobby
    assert all(c.load == 0 for c in bank.cars)
    print(f"  {len(bank.evacuated)} evacuated, {bank.stats.delivered} delivered: "
          f"the rider bound for f10 is out at f0 with arrived_at={riding.arrived_at}")

    # --- 6. phase II: one car, by hand --------------------------------------
    bank.enter_phase_two("C1")
    bank.press_inside("C1", 6)
    try:
        bank.press_inside("C2", 6)
        raise AssertionError("only the released car answers its cabin buttons")
    except FireServiceActive:
        pass
    try:
        bank.request(3, 7)
        raise AssertionError("hall buttons stay dead in phase II")
    except FireServiceActive:
        pass
    bank.run(7)
    assert bank.car("C1").floor == 6, bank.car("C1").floor
    assert bank.car("C2").floor == 0 and bank.car("C3").floor == 0
    print(f"  phase II: C1 driven by hand to f{bank.car('C1').floor}; C2 and C3 stay parked; "
          f"hall buttons still dead")

    # --- 7. phase II cannot be entered before phase I finishes --------------
    fresh = build_fire_bank(cars=2, top=10, starts=(0, 8))
    fresh.trigger_alarm()
    try:
        fresh.enter_phase_two("C1")
        raise AssertionError("phase II before the cars have arrived")
    except FireServiceActive as exc:
        print(f"  early enter_phase_two -> FireServiceActive: {exc}")

    # --- 8. a withdrawn car does not hold the recall hostage ----------------
    fresh.take_out_of_service("C2")                       # still at f8, on jacks
    fresh.run(3)
    assert fresh.phase is FirePhase.PARKED, fresh.phase
    assert fresh.car("C2").floor == 8                     # never moved, and never had to
    fresh.enter_phase_two("C1")
    print(f"  C2 withdrawn at f{fresh.car('C2').floor}: recall still completed on the cars that "
          f"can actually move")

    # --- 9. the all-clear ----------------------------------------------------
    # Two idle ticks first, to let C1's doors close and its direction fall back to IDLE. There is a
    # one-tick window in the base system where a car is still directional with an empty pending
    # set, and `LookDispatch._cost` takes `max(pending)` on that path — a latent hole in the base
    # scoring function, reachable without fire service, and not something to paper over silently.
    bank.run(2)
    bank.reset()
    assert bank.phase is FirePhase.NORMAL
    rider = bank.request(2, 8)
    bank.run_until_idle()
    assert rider.arrived_at is not None and len(bank.delivered) == 1
    assert bank.stats.calls_deferred == 0                 # no dropped call came back to haunt us
    print(f"  all-clear: normal dispatch resumes, next rider delivered at t{rider.arrived_at}, "
          f"and none of the dropped calls were replayed")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
