"""Extension 3 (Staff) — Denied boarding: replacing "first come, first served" at the gate.

**The tension.** The client contract says: "boarding is first-come-first-served where the flight
is oversold. A checked-in passenger is not guaranteed a seat; that is what overbooking means."
That clause promises a *procedure*, and the procedure is the cheapest possible one to implement
for exactly one reason — FCFS is the only rule that can be decided incrementally. When a
passenger scans their boarding pass, FCFS needs to know one number: how many seats are left.

Every rule anyone actually wants — bump the volunteer, bump the cheapest fare, never split a
family — needs the *whole contender set*, which does not exist until the gate closes. So the two
requirements are in direct conflict:

    (a) board people as they arrive, and
    (b) deny boarding to the right person.

You cannot have both. The three ways out, and why two of them are wrong:

  1. Board nobody until the gate closes, then run the policy. Correct, and it empties the jet
     bridge for forty minutes; the airline will not accept it.
  2. Board everyone FCFS and offload someone already seated. This is what "bump" colloquially
     means, and it is the worst of all: the seat is physically occupied, the offload is a scene
     at row 24, and after the door closes it is not available at all.
  3. **Chosen.** Split the cabin. With `capacity` seats and `contested = checked_in - capacity`
     oversold, the first `capacity - contested` arrivals board instantly and are *guaranteed*.
     Everyone after that is deferred into a contender pool and resolved by policy when the gate
     closes. Only the passengers who could actually have lost a seat wait, and the number who
     wait is bounded by `2 * contested`.

**The renegotiated guarantee.** The old clause is replaced, not weakened:

    Boarding is first-come-first-served for the first `capacity - contested` arrivals, who are
    guaranteed a seat the moment they board. The remaining seats are allocated by `BumpPolicy`
    among everyone still contending when the gate closes. `contested` is a snapshot taken when
    boarding opens; a passenger who checks in after that lands in the contender pool by
    construction, which is the approximation's cost — the threshold can never be recomputed
    upward, because that would retroactively un-guarantee somebody already sitting down.

**What is deliberately *not* moved.** `BumpPolicy` does not decide who is denied. It decides the
order in which contenders meet the aircraft. `CabinInventory.board()` remains the only code that
can refuse anyone, and `AirlineService.board` remains the only code that writes
`PnrState.DENIED_BOARDING` — the gate controller boards the winners first and then walks the
losers into the same capacity check, which raises exactly as it always did. A policy that wrote
the denial itself would be a second place where the physical-capacity invariant lives.

Client contract delta:
  - `board(locator, flight_no)` is untouched and still available for a gate with no controller.
  - New: `GateController.board(locator) -> str` returns `"boarded"` or `"deferred"`; `"deferred"`
    is a state the old contract could not express and is the price of clause (b).
  - New: `GateController.volunteer(locator, bid_cents)` before the gate closes.
  - `denied_boarding_compensation` still returns the statutory 200% and still raises for a
    passenger who was not denied. **A volunteer is paid their accepted bid instead**, which is
    lower, so compensation must be read through `GateController.compensation(locator)`; the base
    method now answers only the involuntary question. Paying the auction price through the
    statutory method would have made a legally-fixed number configurable, which is the one thing
    it must not be.

    python3 problems/airline-management/extension_3_denied_boarding.py
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from solution import (
    FARES,
    AirlineService,
    Cabin,
    DeniedBoardingError,
    InvalidTransitionError,
    Itinerary,
    Leg,
    NoShowRateOverbooking,
    Pnr,
    PnrState,
)


@dataclass(slots=True)
class Contender:
    """A passenger who reached the gate after the guaranteed prefix was used up."""

    pnr: Pnr
    arrival: int
    bid_cents: int | None = None

    @property
    def volunteered(self) -> bool:
        return self.bid_cents is not None


class BumpPolicy(ABC):
    """Strategy: order the contenders, most-bumpable first. Never mutates a PNR."""

    @abstractmethod
    def bump_order(self, contenders: list[Contender]) -> list[Contender]: ...


class LastToArrive(BumpPolicy):
    """The old contract, written down as a policy so it can be compared against.

    Kept because it is the baseline the demo prices: it is what the system did before, and the
    argument for replacing it is a number, not a preference.
    """

    def bump_order(self, contenders: list[Contender]) -> list[Contender]:
        return sorted(contenders, key=lambda c: -c.arrival)


class VolunteersThenCheapestFare(BumpPolicy):
    """Buy the seat back if anyone will sell it; otherwise take the cheapest ticket.

    Volunteers first, cheapest bid first — an auction the airline wins by paying less than the
    statutory 200%. Involuntary order is fare tier ascending, then latest arrival, so the
    passenger who paid four times as much is not bumped because security was slow.
    """

    def bump_order(self, contenders: list[Contender]) -> list[Contender]:
        volunteers = sorted(
            (c for c in contenders if c.volunteered), key=lambda c: (c.bid_cents, c.arrival)
        )
        involuntary = sorted(
            (c for c in contenders if not c.volunteered),
            key=lambda c: (c.pnr.fare.tier, -c.arrival),
        )
        return volunteers + involuntary


@dataclass(frozen=True, slots=True)
class GateOutcome:
    flew: tuple[str, ...]
    denied: tuple[str, ...]
    cost_cents: int


class GateController:
    """One flight, one cabin, one gate. Composition over `AirlineService`.

    Holds no inventory of its own: `capacity` and `boarded` are read from `CabinInventory`, and
    every actual boarding goes through `AirlineService.board`, so the physical-capacity invariant
    and the PNR state machine stay exactly where they were.
    """

    def __init__(
        self,
        service: AirlineService,
        flight_no: str,
        cabin: Cabin,
        policy: BumpPolicy | None = None,
    ) -> None:
        self._svc = service
        self._flight_no = flight_no
        self._cabin = cabin
        self._policy = policy or VolunteersThenCheapestFare()
        self._contenders: list[Contender] = []
        self._bids: dict[str, int] = {}
        self._accepted: dict[str, int] = {}
        self._arrivals = 0
        self._open = False
        self.contested = 0
        self.threshold = 0

    # -- gate lifecycle ----------------------------------------------------

    def open_boarding(self) -> int:
        """Snapshot the oversale and derive the guaranteed prefix. Returns the threshold."""
        inventory = self._svc._legs[self._flight_no].cabin(self._cabin)
        checked_in = sum(
            1
            for pnr in self._svc._pnrs.values()
            if pnr.state is PnrState.CHECKED_IN
            and self._flight_no not in pnr.flown_legs
            and any(leg.flight_no == self._flight_no for leg in pnr.itinerary.legs)
        )
        self.contested = max(0, checked_in - inventory.capacity)
        self.threshold = max(0, inventory.capacity - self.contested)
        self._open = True
        return self.threshold

    def volunteer(self, locator: str, bid_cents: int) -> None:
        """Offer to give up the seat for `bid_cents`. Free if the seat is never needed."""
        if not self._open:
            raise InvalidTransitionError("solicit volunteers after boarding opens")
        self._bids[locator] = bid_cents
        for contender in self._contenders:
            if contender.pnr.locator == locator:
                contender.bid_cents = bid_cents

    def board(self, locator: str) -> str:
        """`"boarded"` — guaranteed, seat taken. `"deferred"` — waits for the gate to close."""
        if not self._open:
            raise InvalidTransitionError("boarding is not open")
        inventory = self._svc._legs[self._flight_no].cabin(self._cabin)
        self._arrivals += 1
        if inventory.boarded < self.threshold:
            self._svc.board(locator, self._flight_no)
            return "boarded"
        self._contenders.append(
            Contender(self._svc._pnrs[locator], self._arrivals, self._bids.get(locator))
        )
        return "deferred"

    def close(self) -> GateOutcome:
        """Resolve every contender. Winners meet the aircraft first; losers meet it after."""
        inventory = self._svc._legs[self._flight_no].cabin(self._cabin)
        seats_left = inventory.capacity - inventory.boarded
        ordered = self._policy.bump_order(self._contenders)
        assert len(ordered) == len(self._contenders), "a policy may reorder, not drop"
        losers = ordered[: max(0, len(ordered) - seats_left)]
        winners = [c for c in ordered if c not in losers]

        flew, denied, cost = [], [], 0
        for contender in sorted(winners, key=lambda c: c.arrival):
            self._svc.board(contender.pnr.locator, self._flight_no)
            flew.append(contender.pnr.passenger)
        for contender in losers:
            try:
                # Same call, same capacity check, same state transition. The policy only chose
                # the order; the aircraft still does the refusing.
                self._svc.board(contender.pnr.locator, self._flight_no)
            except DeniedBoardingError:
                denied.append(contender.pnr.passenger)
                if contender.volunteered:
                    self._accepted[contender.pnr.locator] = contender.bid_cents
                cost += self.compensation(contender.pnr.locator)
            else:  # pragma: no cover - would mean the seat count was wrong
                raise AssertionError("a bumped contender must not fit on the aircraft")
        self._open = False
        return GateOutcome(tuple(flew), tuple(denied), cost)

    def compensation(self, locator: str) -> int:
        """An accepted volunteer is paid their bid; everyone else gets the statutory amount."""
        if locator in self._accepted:
            return self._accepted[locator]
        return self._svc.denied_boarding_compensation(locator)


def build_flight(policy: BumpPolicy) -> tuple[AirlineService, GateController, dict[str, Pnr]]:
    """Eight passengers checked in for six seats, in a fixed arrival order."""
    now = [0.0]
    service = AirlineService(
        FARES,
        overbooking=NoShowRateOverbooking({("ORD-JFK", Cabin.ECONOMY): 0.25}, cap=1.5),
        clock=lambda: now[0],
    )
    ord_jfk = Leg("UA300", "ORD", "JFK", datetime(2026, 7, 4, 13, 30), datetime(2026, 7, 4, 16, 45))
    # Nesting is cumulative cabin sales, so Q's ceiling has to clear the four non-Q sales that
    # land before the last Q booking; this extension is about the gate, not about closing classes.
    service.schedule(ord_jfk, {Cabin.ECONOMY: 6}, {Cabin.ECONOMY: {"Q": 6, "M": 8}})
    itinerary = Itinerary((ord_jfk,))

    # Arrival order is the point: the two Y passengers arrive last and would be the FCFS victims.
    roster = [("qi", "Q"), ("qu", "Q"), ("ma", "M"), ("mo", "M"), ("qe", "Q"), ("mu", "M"),
              ("ya", "Y"), ("yo", "Y")]
    pnrs: dict[str, Pnr] = {}
    for name, code in roster:
        pnr = service.hold(name, itinerary, code)
        service.ticket(pnr.locator)
        service.check_in(pnr.locator)
        pnrs[name] = pnr
    return service, GateController(service, "UA300", Cabin.ECONOMY, policy), pnrs


def main() -> None:
    service, gate, pnrs = build_flight(VolunteersThenCheapestFare())
    inventory = service._legs["UA300"].cabin(Cabin.ECONOMY)
    print(f"UA300 economy: {inventory.capacity} seats, authorised {inventory.authorized}, "
          f"{service.seats_sold('UA300', Cabin.ECONOMY)} sold and all checked in")
    assert inventory.authorized == 8 and service.seats_sold("UA300", Cabin.ECONOMY) == 8

    threshold = gate.open_boarding()
    print(f"contested {gate.contested} seats, so the first {threshold} arrivals are guaranteed")
    assert gate.contested == 2 and threshold == 4

    order = ["qi", "qu", "ma", "mo", "qe", "mu", "ya", "yo"]
    results = {}
    for name in order:
        results[name] = gate.board(pnrs[name].locator)
        if name == "qe":
            gate.volunteer(pnrs["qe"].locator, 30_000)  # takes the next flight for a voucher
    print(f"at the jet bridge: {results}")

    # The bounded approximation: exactly the guaranteed prefix boarded instantly, and the number
    # of people left standing is the contested pool — 4 contenders for 2 remaining seats.
    assert [n for n, r in results.items() if r == "boarded"] == ["qi", "qu", "ma", "mo"]
    assert inventory.boarded == threshold == 4
    deferred = [n for n, r in results.items() if r == "deferred"]
    assert deferred == ["qe", "mu", "ya", "yo"]
    assert len(deferred) <= 2 * gate.contested, "more people waited than could ever have lost"

    outcome = gate.close()
    print(f"gate closed: flew {outcome.flew}, denied {outcome.denied}, "
          f"cost {outcome.cost_cents} cents")

    # The whole point: the last two to arrive are the two most valuable tickets, and they fly.
    assert outcome.flew == ("ya", "yo"), outcome.flew
    assert outcome.denied == ("qe", "mu"), outcome.denied
    assert pnrs["yo"].state is PnrState.FLOWN and pnrs["ya"].state is PnrState.FLOWN
    assert inventory.boarded == inventory.capacity == 6

    # Denial is still written by the core's capacity check, not by the policy.
    assert pnrs["qe"].state is PnrState.DENIED_BOARDING
    assert pnrs["mu"].state is PnrState.DENIED_BOARDING

    # The volunteer is paid the auction price; the involuntary passenger the statutory 200%.
    assert gate.compensation(pnrs["qe"].locator) == 30_000
    assert gate.compensation(pnrs["mu"].locator) == pnrs["mu"].price_cents * 2 == 24_000
    assert outcome.cost_cents == 54_000, outcome.cost_cents
    print(f"volunteer qe paid the 30000 bid; mu paid the statutory "
          f"{pnrs['mu'].price_cents * 2} cents")

    # The statutory method is untouched and still refuses to answer for a passenger who flew.
    try:
        service.denied_boarding_compensation(pnrs["yo"].locator)
    except InvalidTransitionError as exc:
        print(f"statutory rule unchanged: {exc}")
    else:  # pragma: no cover
        raise AssertionError("compensation is only owed to a denied passenger")

    # Price the clause we replaced. Same flight, same arrivals, the old first-come rule.
    old_service, old_gate, old_pnrs = build_flight(LastToArrive())
    old_gate.open_boarding()
    for name in order:
        old_gate.board(old_pnrs[name].locator)
    old_outcome = old_gate.close()
    print(f"under the old contract: denied {old_outcome.denied}, cost {old_outcome.cost_cents} cents")
    assert old_outcome.denied == ("yo", "ya"), old_outcome.denied
    assert old_outcome.cost_cents == 86_400, old_outcome.cost_cents  # 2 x 200% of a Y fare
    assert outcome.cost_cents < old_outcome.cost_cents
    saving = old_outcome.cost_cents - outcome.cost_cents
    print(f"replacing first-come-first-served: {saving} cents cheaper and the two full-fare "
          f"passengers fly")

    # A flight that is not oversold pays nothing for any of this: contested is 0, the threshold is
    # the whole cabin, and every arrival boards instantly exactly as before.
    for name in ("ya", "yo"):
        assert old_pnrs[name].state is PnrState.DENIED_BOARDING
    calm_service, calm_gate, calm_pnrs = build_flight(VolunteersThenCheapestFare())
    for name in ("mu", "ya"):
        calm_service.cancel(calm_pnrs[name].locator)
    assert calm_gate.open_boarding() == 6 and calm_gate.contested == 0
    calm_results = [calm_gate.board(calm_pnrs[n].locator) for n in order if n not in ("mu", "ya")]
    assert calm_results == ["boarded"] * 6
    assert calm_gate.close() == GateOutcome((), (), 0)
    print("a flight that is not oversold defers nobody and pays nobody")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
