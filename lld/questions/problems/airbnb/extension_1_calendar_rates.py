"""Extension 1 (SDE-1) — Host-set per-date rates.

Hosts want to price individual nights themselves: 300 EUR for the night of the marathon, the
listing's normal price for everything else. Today pricing is a rule (`WeekendSurgePricing`) and
a host cannot override a single date.

`PricingPolicy` is already the seam, so this is a policy that consults a per-(listing, night)
rate table and *delegates the nights the host has not touched* by asking the wrapped policy for a
one-night quote. Nothing in `AvailabilityCalendar`, `hold` or `search` moves. The existing
`LengthOfStayDiscountPricing` still composes on the outside, which is the tell that the seam was
placed correctly: calendar rates and the weekly discount are independent decisions.

The one honest caveat is stated in `CalendarRatePricing.quote_cents`: per-night delegation is only
faithful for inner policies that are additive per night. `WeekendSurgePricing` is; a discount tier
is not, which is why the discount decorator belongs *outside* this one and not inside.

Client contract delta: none. `quote` still returns cents and mutates nothing, `hold` still stamps
`quote_cents` on the booking at hold time.

    python3 problems/airbnb/extension_1_calendar_rates.py
"""
from __future__ import annotations

from datetime import date, timedelta

from solution import (
    BookingService,
    DateRange,
    LengthOfStayDiscountPricing,
    Listing,
    PricingPolicy,
    WeekendSurgePricing,
)


class CalendarRatePricing(PricingPolicy):
    """Per-(listing, night) overrides in front of any other policy.

    Storage is a flat dict keyed by (listing_id, night) rather than a per-listing range tree:
    hosts set rates for a season at a time, so the map is O(nights actually touched) and the
    lookup is O(1) per night of the stay.
    """

    def __init__(self, inner: PricingPolicy) -> None:
        self._inner = inner
        self._rates: dict[tuple[str, date], int] = {}

    def set_rate(self, listing_id: str, night: date, cents: int) -> None:
        if cents < 0:
            raise ValueError("a nightly rate cannot be negative")
        self._rates[(listing_id, night)] = cents

    def set_range(self, listing_id: str, window: DateRange, cents: int) -> None:
        for night in window.nights_iter():
            self.set_rate(listing_id, night, cents)

    def clear(self, listing_id: str, night: date) -> None:
        self._rates.pop((listing_id, night), None)

    def overridden_nights(self, listing_id: str, window: DateRange) -> list[date]:
        return [n for n in window.nights_iter() if (listing_id, n) in self._rates]

    def quote_cents(self, listing: Listing, window: DateRange) -> int:
        """Sum the stay a night at a time.

        Nights the host has priced use that number verbatim. Every other night is delegated by
        asking the inner policy for a single-night window — correct for any policy that is
        additive over nights (the weekend surge is), wrong for one that prices the stay as a
        whole. That is why `LengthOfStayDiscountPricing` wraps *this* rather than the reverse.
        """
        total = 0
        for night in window.nights_iter():
            override = self._rates.get((listing.listing_id, night))
            if override is not None:
                total += override
            else:
                total += self._inner.quote_cents(listing, DateRange(night, night + timedelta(days=1)))
        return total


def main() -> None:
    clock_now = [1_000.0]
    surge = WeekendSurgePricing()
    calendar_rates = CalendarRatePricing(surge)
    pricing = LengthOfStayDiscountPricing(calendar_rates)  # discount still composes on the outside

    service = BookingService(pricing=pricing, clock=lambda: clock_now[0], hold_ttl=600.0)
    service.publish(Listing("L1", "host-ana", "Lisbon", sleeps=4, base_nightly_cents=12_000))

    stay = DateRange(date(2026, 6, 12), date(2026, 6, 16))  # Fri, Sat, Sun, Mon
    assert service.quote("L1", stay) == 54_000, service.quote("L1", stay)
    print(f"before any override: {stay} = {service.quote('L1', stay)} cents (15000+15000+12000+12000)")

    # The city marathon is on the 13th; the host triples that night.
    calendar_rates.set_rate("L1", date(2026, 6, 13), 30_000)
    assert service.quote("L1", stay) == 69_000, service.quote("L1", stay)
    print(f"after the 06-13 override:   {stay} = {service.quote('L1', stay)} cents")

    # Untouched nights still follow the weekend rule: only the 13th moved.
    assert calendar_rates.overridden_nights("L1", stay) == [date(2026, 6, 13)]
    assert service.quote("L1", DateRange(date(2026, 6, 14), date(2026, 6, 15))) == 12_000
    assert service.quote("L1", DateRange(date(2026, 6, 12), date(2026, 6, 13))) == 15_000
    print("neighbouring nights unchanged: 06-14 = 12000, 06-12 = 15000 (still surging)")

    # Overrides are per listing, not global.
    service.publish(Listing("L2", "host-bo", "Lisbon", sleeps=2, base_nightly_cents=12_000))
    assert service.quote("L2", stay) == 54_000
    print(f"L2 on the same dates is untouched: {service.quote('L2', stay)} cents")

    # And the length-of-stay decorator still discounts the overridden total.
    week = DateRange(date(2026, 6, 12), date(2026, 6, 19))  # 7 nights -> 10% off
    gross = calendar_rates.quote_cents(service._require("L1"), week)
    assert gross == 105_000, gross
    assert service.quote("L1", week) == 94_500, service.quote("L1", week)
    print(f"7-night stay: {gross} cents gross, {service.quote('L1', week)} after the 10% LOS tier")

    # The booking path picks it up with no change at all: the quote is stamped at hold time.
    booking = service.hold("L1", "guest-kim", stay)
    assert booking.quote_cents == 69_000, booking.quote_cents
    print(f"{booking.booking_id} held at {booking.quote_cents} cents via the same hold path")

    # A rate edited after the hold does not re-price a booking already taken.
    calendar_rates.set_rate("L1", date(2026, 6, 13), 90_000)
    assert booking.quote_cents == 69_000
    assert service.quote("L1", stay) == 129_000
    print("host raised 06-13 again: new quote 129000, the existing booking stays at 69000")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
