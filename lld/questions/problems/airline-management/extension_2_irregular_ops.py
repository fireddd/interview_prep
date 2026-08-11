"""Extension 2 (Senior) — Irregular operations: a leg cancels and its passengers must be moved.

The README names this as the unmodelled failure: "today the PNRs referencing it keep their state
and the passengers have no itinerary". This adds the missing flow — `cancel_leg`, `rebook`,
`refund_disrupted` — on top of `AirlineService` by composition, without touching the sell path.

The hard part is ordering, not code. Re-accommodation is *two* inventory mutations on different
legs: give back the seats on the dead journey, take seats on the new one. Do them in that order
and a passenger whose alternative turns out to be full ends up holding nothing at all; do them in
the other order and the passenger transiently holds two seats and a crash between them leaks one.
The resolution is the one the core already uses for `hold`: acquire the union of old and new leg
locks in the same global flight-number order, validate every new leg, and only then mutate — sell
the new legs and release the old ones inside one critical section. There is no rollback path
because there is no window. The same sorted order means a re-accommodation and an ordinary sale
touching the same two legs cannot deadlock each other.

The second decision is who gets the last seat. `cancel_leg` returns the disrupted PNRs in
re-accommodation priority (fare tier descending), which is a policy that deliberately starves
somebody: the demo has three disrupted passengers and two seats, and the Q fare is the one that
does not fly. Starvation is the honest outcome — the alternative is a fair-order queue that leaves
the airline's most valuable passenger on the ground — so the policy is explicit and the starved
passenger is refunded rather than left in limbo.

Client contract delta:
  - `hold`, `ticket`, `cancel`, `check_in`, `board`, `denied_boarding_compensation`: unchanged.
  - New: `cancel_leg(flight_no) -> list[Pnr]` closes the leg for new sales (authorised count goes
    to zero, so `hold` raises `ClassClosedError` as it always did) and returns the live PNRs that
    reference it, in re-accommodation order.
  - New: `rebook(locator, new_legs, fare_code=None) -> Pnr` **guarantees all-or-nothing**: on
    `ClassClosedError` the passenger keeps the itinerary and the seats they already had. The
    record locator survives; a CHECKED_IN passenger drops back to TICKETED because they must
    check in again for a different aircraft; the price never rises — the airline broke the
    journey, so a passenger moved into the last Y seat still pays their original fare.
  - New: `refund_disrupted(locator) -> int` refunds the **full** fare regardless of
    `FareClass.refundable`, unlike `cancel`. Refundability prices the passenger's right to change
    their mind; it has nothing to say about the airline changing its.
  - `Itinerary.MAX_CONNECT` is relaxed exactly once on a re-accommodated journey: the connection
    window is a *sales* rule, and an overnight wait caused by a cancellation is not a sale.

    python3 problems/airline-management/extension_2_irregular_ops.py
"""
from __future__ import annotations

import threading
from datetime import datetime

from solution import (
    FARES,
    AirlineService,
    Cabin,
    ClassClosedError,
    InvalidTransitionError,
    Itinerary,
    Leg,
    NoItineraryError,
    Pnr,
    PnrState,
)


class ReaccommodatedItinerary(Itinerary):
    """A journey the airline rebuilt: airports still line up, but one gap may be arbitrarily long.

    `Itinerary.MAX_CONNECT` exists so nobody is *sold* a six-hour layover dressed up as a
    connection. A passenger whose flight was cancelled at 13:30 and who leaves at 08:00 the next
    morning was not sold anything — so exactly one gap is allowed to exceed the window, and every
    other gap is still a legal connection. Allowing one and not many keeps the value object able
    to say what shape it is.
    """

    def __post_init__(self) -> None:
        breaks = 0
        for first, second in zip(self.legs, self.legs[1:]):
            if first.destination != second.origin:
                raise NoItineraryError(
                    f"{first.flight_no} lands at {first.destination}, "
                    f"{second.flight_no} leaves {second.origin}"
                )
            gap = second.depart - first.arrive
            if gap < self.MIN_CONNECT:
                raise NoItineraryError(f"{gap} at {first.destination} is not enough to change planes")
            if gap > self.MAX_CONNECT:
                breaks += 1
                if breaks > 1:
                    raise NoItineraryError("a re-accommodated journey has one break, not two")


class DisruptionService:
    """Leg cancellation and re-accommodation, wrapped around `AirlineService`.

    Composition, not a subclass: nothing in the sell path changes, and the atomicity primitive is
    reused rather than reimplemented — `rebook` borrows `AirlineService._LegLocks` through
    `_locked_legs`, so old legs and new legs are locked in one sorted set and a rebooking cannot
    deadlock against an ordinary connecting sale.
    """

    def __init__(self, service: AirlineService) -> None:
        self._svc = service
        self.cancelled: set[str] = set()

    # -- disruption --------------------------------------------------------

    def cancel_leg(self, flight_no: str) -> list[Pnr]:
        """Ground a flight. Returns its live PNRs in re-accommodation priority order."""
        inventory = self._svc._legs[flight_no]
        with inventory.lock:
            self.cancelled.add(flight_no)
            for cabin in inventory.cabins.values():
                # The authorised count is the only ceiling the sell path consults, and it is a
                # plain attribute — zeroing it closes every class at once, with no core change
                # and no new branch in `can_sell`.
                cabin.authorized = 0
        disrupted = [
            pnr
            for pnr in self._svc._pnrs.values()
            if pnr.is_live
            and flight_no not in pnr.flown_legs
            and any(leg.flight_no == flight_no for leg in pnr.itinerary.legs)
        ]
        return sorted(disrupted, key=self._priority)

    @staticmethod
    def _priority(pnr: Pnr) -> tuple[int, str]:
        """Highest fare tier first, then locator for determinism.

        This starves the cheap fare when seats are scarce, on purpose. The alternative — strict
        booking order — is defensible too, and would be a different `_priority`; what is not
        defensible is leaving the choice implicit in dict iteration order.
        """
        return (-pnr.fare.tier, pnr.locator)

    # -- re-accommodation --------------------------------------------------

    def rebook(self, locator: str, new_legs: tuple[Leg, ...], fare_code: str | None = None) -> Pnr:
        """Swap the unflown part of a journey for another one. All-or-nothing, locator preserved."""
        svc = self._svc
        pnr = svc._pnrs[locator]
        if not pnr.is_live:
            raise InvalidTransitionError(f"cannot rebook a {pnr.state.value} PNR")

        flown = tuple(leg for leg in pnr.itinerary.legs if leg.flight_no in pnr.flown_legs)
        remaining = tuple(leg for leg in pnr.itinerary.legs if leg.flight_no not in pnr.flown_legs)
        here = flown[-1].destination if flown else pnr.itinerary.origin
        if new_legs[0].origin != here:
            raise NoItineraryError(f"passenger is at {here}, not {new_legs[0].origin}")
        if new_legs[-1].destination != pnr.itinerary.destination:
            raise NoItineraryError(
                f"re-accommodation must still reach {pnr.itinerary.destination}, "
                f"not {new_legs[-1].destination}"
            )
        combined = ReaccommodatedItinerary(flown + tuple(new_legs))
        fare = svc.fare(fare_code) if fare_code else pnr.fare

        # A leg the passenger keeps must not be sold to them a second time — and must not be
        # released either. Only meaningful when the cabin is unchanged; a cabin change is a real
        # sell-here/release-there on the same leg.
        kept = (
            {leg.flight_no for leg in remaining} & {leg.flight_no for leg in new_legs}
            if fare.cabin is pnr.fare.cabin
            else set()
        )
        old_inv = [svc._legs[leg.flight_no] for leg in remaining if leg.flight_no not in kept]
        new_inv = [svc._legs[leg.flight_no] for leg in new_legs if leg.flight_no not in kept]

        with svc._locked_legs(old_inv + new_inv):
            blocked = [
                inv.leg.flight_no for inv in new_inv if not inv.cabin(fare.cabin).can_sell(fare)
            ]
            if blocked:
                raise ClassClosedError(
                    f"{locator} not re-accommodated: {fare.code} closed on {', '.join(blocked)}; "
                    f"original itinerary retained"
                )
            for inv in new_inv:
                inv.cabin(fare.cabin).sell(fare)
            for inv in old_inv:
                inv.cabin(pnr.fare.cabin).unsell()

        pnr.itinerary = combined
        pnr.fare = fare  # price_cents deliberately untouched: no upsell on our own cancellation
        if pnr.state is PnrState.CHECKED_IN:
            pnr.state = PnrState.TICKETED  # different aircraft, check in again
        return pnr

    def refund_disrupted(self, locator: str) -> int:
        """Nobody could be moved. Full fare back, refundable or not, and the seats come back."""
        svc = self._svc
        with svc._registry_lock:
            pnr = svc._pnrs[locator]
            if not pnr.is_live:
                raise InvalidTransitionError(f"cannot refund a {pnr.state.value} PNR")
            pnr.state = PnrState.CANCELLED
        remaining = [leg for leg in pnr.itinerary.legs if leg.flight_no not in pnr.flown_legs]
        inventories = [svc._legs[leg.flight_no] for leg in remaining]
        with svc._locked_legs(inventories):
            for inv in inventories:
                inv.cabin(pnr.fare.cabin).unsell()
        return pnr.price_cents


def main() -> None:
    now = [0.0]
    service = AirlineService(FARES, hold_ttl=3_600.0, clock=lambda: now[0])
    irrops = DisruptionService(service)
    at = lambda d, h, m: datetime(2026, 7, d, h, m)  # noqa: E731 - terse demo helper

    sfo_ord = Leg("UA200", "SFO", "ORD", at(4, 6, 0), at(4, 12, 15))
    ord_jfk = Leg("UA300", "ORD", "JFK", at(4, 13, 30), at(4, 16, 45))   # cancels
    morning = Leg("UA700", "ORD", "JFK", at(5, 8, 0), at(5, 11, 15))     # 2 seats
    late = Leg("UA701", "ORD", "JFK", at(5, 18, 0), at(5, 21, 15))       # 1 seat
    ord_bos = Leg("UA800", "ORD", "BOS", at(5, 9, 0), at(5, 11, 0))

    service.schedule(sfo_ord, {Cabin.ECONOMY: 6})
    service.schedule(ord_jfk, {Cabin.ECONOMY: 6})
    service.schedule(morning, {Cabin.ECONOMY: 2})
    service.schedule(late, {Cabin.ECONOMY: 1})
    service.schedule(ord_bos, {Cabin.ECONOMY: 4})

    def sell(name: str, itinerary: Itinerary, code: str) -> Pnr:
        pnr = service.hold(name, itinerary, code)
        service.ticket(pnr.locator)
        return pnr

    connection = Itinerary((sfo_ord, ord_jfk))
    ana = sell("ana", connection, "Y")
    bo = sell("bo", Itinerary((ord_jfk,)), "M")
    cy = sell("cy", Itinerary((ord_jfk,)), "Q")
    dee = sell("dee", Itinerary((ord_jfk,)), "M")
    eli = sell("eli", Itinerary((ord_jfk,)), "M")

    # ana is already airborne on the first leg when the second one dies.
    service.check_in(ana.locator)
    service.board(ana.locator, "UA200")
    assert ana.flown_legs == {"UA200"} and ana.state is PnrState.CHECKED_IN

    disrupted = irrops.cancel_leg("UA300")
    print(f"UA300 cancelled; disrupted in priority order: {[p.passenger for p in disrupted]}")
    assert [p.passenger for p in disrupted] == ["ana", "bo", "dee", "eli", "cy"]

    # The leg is closed to new sales, using the ceiling the sell path already consults.
    try:
        service.hold("walk-in", Itinerary((ord_jfk,)), "Y")
    except ClassClosedError as exc:
        print(f"no new sales on a cancelled leg: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a cancelled leg must not sell")

    # ana is in ORD, so a re-accommodation must start there and still end at JFK.
    for legs, why in (((sfo_ord,), "she is not in SFO"), ((ord_bos,), "her ticket says JFK")):
        try:
            irrops.rebook(ana.locator, (legs[0],))
        except NoItineraryError as exc:
            print(f"rejected: {exc}")
        else:  # pragma: no cover
            raise AssertionError(f"should have rejected: {why}")

    irrops.rebook(ana.locator, (morning,))
    assert isinstance(ana.itinerary, ReaccommodatedItinerary)
    assert [leg.flight_no for leg in ana.itinerary.legs] == ["UA200", "UA700"]
    assert ana.state is PnrState.TICKETED, ana.state  # must check in again
    assert service.seats_sold("UA300", Cabin.ECONOMY) == 4  # her dead seat came back
    print(f"ana rebooked onto UA700 overnight, keeping {ana.locator}; UA300 down to "
          f"{service.seats_sold('UA300', Cabin.ECONOMY)} sold")

    # A passenger moved into a higher booking class does not pay more for it.
    price_before = bo.price_cents
    irrops.rebook(bo.locator, (morning,), fare_code="Y")
    assert bo.fare.code == "Y" and bo.price_cents == price_before, bo.price_cents
    print(f"bo upgraded into Y on UA700 at the original {bo.price_cents} cents (no upsell)")

    # UA700 is now full. cy's re-accommodation must fail without costing cy anything.
    assert service.seats_sold("UA700", Cabin.ECONOMY) == 2
    cy_itinerary_before = cy.itinerary
    cy_sold_before = service.seats_sold("UA300", Cabin.ECONOMY)
    try:
        irrops.rebook(cy.locator, (morning,))
    except ClassClosedError as exc:
        print(f"cy not moved: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a full alternative must not consume the old seat")
    assert cy.itinerary is cy_itinerary_before and cy.state is PnrState.TICKETED
    assert service.seats_sold("UA300", Cabin.ECONOMY) == cy_sold_before, "failed rebook released a seat"
    assert service.seats_sold("UA700", Cabin.ECONOMY) == 2

    # Two disrupted passengers race for the one seat on UA701. Exactly one wins; the loser's old
    # seat is still theirs, which is the whole point of validating before mutating.
    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}

    def race(pnr: Pnr) -> None:
        barrier.wait()
        try:
            irrops.rebook(pnr.locator, (late,))
            outcomes[pnr.passenger] = "rebooked"
        except ClassClosedError:
            outcomes[pnr.passenger] = "closed"

    threads = [threading.Thread(target=race, args=(p,)) for p in (dee, eli)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f"race for the last UA701 seat: {outcomes}")
    assert sorted(outcomes.values()) == ["closed", "rebooked"], outcomes
    assert service.seats_sold("UA701", Cabin.ECONOMY) == 1
    loser = next(p for p in (dee, eli) if outcomes[p.passenger] == "closed")
    assert [leg.flight_no for leg in loser.itinerary.legs] == ["UA300"]
    assert service.seats_sold("UA300", Cabin.ECONOMY) == 2, service.seats_sold("UA300", Cabin.ECONOMY)

    # cy and the loser cannot be moved at all: full fare back even though Q and M are not
    # refundable, which is where `refund_disrupted` and `cancel` part company.
    assert cy.fare.refundable is False
    payout = irrops.refund_disrupted(cy.locator)
    assert payout == cy.price_cents > 0, payout
    assert service.seats_sold("UA300", Cabin.ECONOMY) == 1
    print(f"cy refunded {payout} cents on a non-refundable Q fare (cancel() would have paid 0)")
    irrops.refund_disrupted(loser.locator)
    assert service.seats_sold("UA300", Cabin.ECONOMY) == 0

    # ana finishes the journey on the replacement leg; the PNR reaches FLOWN as it always did.
    service.check_in(ana.locator)
    service.board(ana.locator, "UA700")
    assert ana.state is PnrState.FLOWN, ana.state
    assert ana.flown_legs == {"UA200", "UA700"}
    print(f"ana flew {[leg.flight_no for leg in ana.itinerary.legs]} and is {ana.state.value}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
