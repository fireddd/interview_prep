"""Extension 1 (SDE-1) — Round trips priced as a unit.

The airline wants to sell SFO-JFK-SFO as one product with one price, one record locator and a
return discount that only applies if the passenger stays over. The insight is that the domain
already models this: an itinerary *is* an ordered tuple of legs, and the only thing standing
between a connection and a round trip is `Itinerary.MAX_CONNECT` — a class constant, which is the
seam. A round trip is a chain with exactly one gap that is a *stay* rather than a connection.

So this costs nothing in the core: `RoundTripItinerary` subclasses the value object and swaps its
validation rule, `RoundTripFare` decorates whatever `FareRule` is already configured. `hold` still
takes an itinerary and locks every leg in it; atomicity, cancellation and boarding are untouched.
If you found yourself adding a `trip_type` flag to `AirlineService.hold`, or a second inventory
path, the Value Object seam was not being used.

Client contract delta: none. `hold`/`cancel`/`board` are unchanged, and `search` still returns
one-way itineraries only — a round trip is assembled by the caller from two searches, which is
also how a real shopping engine does it (outbound set x inbound set, priced as combinations).

    python3 problems/airline-management/extension_1_round_trip.py
"""
from __future__ import annotations

from datetime import datetime, timedelta

from solution import (
    FARES,
    AirlineService,
    Cabin,
    ClassClosedError,
    FareClass,
    FareRule,
    Itinerary,
    Leg,
    NoItineraryError,
    ThroughFareWithConnectionDiscount,
)


class RoundTripItinerary(Itinerary):
    """An itinerary that comes home: same continuity rules, but exactly one gap is a stay.

    Everything the base class checks still holds — airports line up, and every gap that is *not*
    the stay must be a legal connection. Only the turnaround is allowed to be long, and it must be
    long enough that nobody is pretending a six-hour layover is a holiday.
    """

    MIN_STAY = timedelta(hours=12)
    MAX_STAY = timedelta(days=330)

    def __post_init__(self) -> None:
        stays = 0
        for first, second in zip(self.legs, self.legs[1:]):
            if first.destination != second.origin:
                raise NoItineraryError(
                    f"{first.flight_no} lands at {first.destination}, "
                    f"{second.flight_no} leaves {second.origin}"
                )
            gap = second.depart - first.arrive
            if Itinerary.MIN_CONNECT <= gap <= Itinerary.MAX_CONNECT:
                continue
            if self.MIN_STAY <= gap <= self.MAX_STAY:
                stays += 1
                if stays > 1:
                    raise NoItineraryError("a round trip has one stay; this is a multi-city trip")
                continue
            raise NoItineraryError(
                f"{gap} at {first.destination} is neither a legal connection nor a stay"
            )
        if stays == 0:
            raise NoItineraryError("no stay: that is a connection, not a round trip")
        if self.destination != self.origin:
            raise NoItineraryError(
                f"round trip must return to {self.origin}, ends at {self.destination}"
            )

    def _turn_index(self) -> int:
        """Index of the last outbound leg — the gap after it is the stay."""
        for i, (first, second) in enumerate(zip(self.legs, self.legs[1:])):
            if second.depart - first.arrive > Itinerary.MAX_CONNECT:
                return i
        raise AssertionError("validated round trip always has a stay")  # pragma: no cover

    @property
    def outbound(self) -> tuple[Leg, ...]:
        return self.legs[: self._turn_index() + 1]

    @property
    def inbound(self) -> tuple[Leg, ...]:
        return self.legs[self._turn_index() + 1 :]

    @property
    def stay(self) -> timedelta:
        i = self._turn_index()
        return self.legs[i + 1].depart - self.legs[i].arrive

    @property
    def stops(self) -> int:
        """The stay is not a stop. A passenger changing planes once each way has one stop."""
        return len(self.outbound) - 1 + len(self.inbound) - 1


class RoundTripFare(FareRule):
    """Decorator: price each half with the underlying rule, discount the return after a real stay.

    Wrapping rather than replacing means the connection discount in
    `ThroughFareWithConnectionDiscount` still applies *within* each half — a one-stop outbound is
    still cheaper than two nonstops — and swapping the base rule next quarter changes nothing here.
    """

    def __init__(
        self,
        inner: FareRule,
        return_discount: float = 0.20,
        min_stay_for_discount: timedelta = timedelta(days=2),
    ) -> None:
        self._inner = inner
        self._discount = return_discount
        self._min_stay = min_stay_for_discount

    def price_cents(self, itinerary: Itinerary, fare: FareClass) -> int:
        if not isinstance(itinerary, RoundTripItinerary):
            return self._inner.price_cents(itinerary, fare)
        out = self._inner.price_cents(Itinerary(itinerary.outbound), fare)
        back = self._inner.price_cents(Itinerary(itinerary.inbound), fare)
        if itinerary.stay >= self._min_stay:
            back = round(back * (1 - self._discount))
        return out + back


def main() -> None:
    now = [0.0]
    service = AirlineService(
        FARES,
        fare_rule=RoundTripFare(ThroughFareWithConnectionDiscount()),
        clock=lambda: now[0],
    )
    at = lambda d, h, m: datetime(2026, 7, d, h, m)  # noqa: E731 - terse demo helper

    sfo_ord = Leg("UA200", "SFO", "ORD", at(4, 6, 0), at(4, 12, 15))
    ord_jfk = Leg("UA300", "ORD", "JFK", at(4, 13, 30), at(4, 16, 45))
    long_home = Leg("UA900", "JFK", "SFO", at(11, 9, 0), at(11, 12, 30))   # 6-day stay
    quick_home = Leg("UA901", "JFK", "SFO", at(5, 9, 0), at(5, 12, 30))    # 16-hour stay
    same_night = Leg("UA902", "JFK", "SFO", at(5, 0, 45), at(5, 4, 15))    # 8-hour gap

    for leg in (sfo_ord, ord_jfk, quick_home, same_night):
        service.schedule(leg, {Cabin.ECONOMY: 6}, {Cabin.ECONOMY: {"Q": 5}})
    service.schedule(long_home, {Cabin.ECONOMY: 6}, {Cabin.ECONOMY: {"Q": 1}})

    week = RoundTripItinerary((sfo_ord, ord_jfk, long_home))
    assert [leg.flight_no for leg in week.outbound] == ["UA200", "UA300"]
    assert [leg.flight_no for leg in week.inbound] == ["UA900"]
    assert week.stops == 1, week.stops
    assert week.stay == timedelta(days=6, hours=16, minutes=15), week.stay
    print(f"round trip {week}: {week.stops} stop, stay {week.stay}")

    # Pricing: outbound is a discounted connection, the return is a nonstop less 20%.
    m = service.fare("M")
    outbound_only = service._fare_rule.price_cents(Itinerary(week.outbound), m)
    assert outbound_only == 19_800, outbound_only
    long_price = service._fare_rule.price_cents(week, m)
    assert long_price == 19_800 + 9_600, long_price

    # The same shape with a 16-hour stay is a legal round trip but earns no return discount.
    overnight = RoundTripItinerary((sfo_ord, ord_jfk, quick_home))
    short_price = service._fare_rule.price_cents(overnight, m)
    assert short_price == 19_800 + 12_000, short_price
    print(f"stay-over fare {long_price} cents vs same-day-ish {short_price} cents")

    # Rejections the value object does for you, before any inventory is touched.
    for legs, why in (
        ((sfo_ord, ord_jfk, same_night), "8h gap is neither connection nor stay"),
        ((sfo_ord, ord_jfk), "never comes home"),
        ((ord_jfk, long_home), "JFK-SFO does not return to ORD"),
    ):
        try:
            RoundTripItinerary(legs)
        except NoItineraryError as exc:
            print(f"rejected: {exc}")
        else:  # pragma: no cover
            raise AssertionError(f"should have rejected: {why}")

    # One sale, one locator, every leg decremented.
    pnr = service.hold("ana", week, "M")
    service.ticket(pnr.locator)
    assert pnr.price_cents == 29_400, pnr.price_cents
    assert all(service.seats_sold(f, Cabin.ECONOMY) == 1 for f in ("UA200", "UA300", "UA900"))
    print(f"{pnr.locator} holds all three legs for {pnr.price_cents} cents")

    # Atomicity carries over unchanged. UA900's Q ceiling is 1 and serial nesting means the M
    # sale above already consumed it, so Q is closed on the return leg while it is open on both
    # outbound legs — and neither outbound leg is decremented.
    assert service.open_classes("UA900", Cabin.ECONOMY) == ["M", "Y"]
    assert service.open_classes("UA200", Cabin.ECONOMY) == ["Q", "M", "Y"]
    before = [service.seats_sold(f, Cabin.ECONOMY) for f in ("UA200", "UA300", "UA900")]
    try:
        service.hold("cy", week, "Q")
    except ClassClosedError as exc:
        print(f"round trip refused atomically: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a closed return leg must abort the whole round trip")
    after = [service.seats_sold(f, Cabin.ECONOMY) for f in ("UA200", "UA300", "UA900")]
    assert after == before == [1, 1, 1], (before, after)

    # Cancelling gives back all three legs in one go, refund driven by the fare as before.
    refund = service.cancel(pnr.locator)
    assert refund == 0, refund  # M is non-refundable; the seats still come back
    assert [service.seats_sold(f, Cabin.ECONOMY) for f in ("UA200", "UA300", "UA900")] == [0, 0, 0]
    assert service.open_classes("UA900", Cabin.ECONOMY) == ["Q", "M", "Y"]
    print(f"cancelled {pnr.locator}: refund {refund} cents, all three legs reopened")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
