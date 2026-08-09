"""
Airbnb — a nightly-stay marketplace where hosts publish listings and guests book date ranges.

Central abstraction: `AvailabilityCalendar`, a per-listing sorted index of half-open date ranges
that answers "is [check_in, check_out) free?" in O(log n) and mutates in O(n) via bisect.
Patterns: Strategy (`PricingPolicy`), Specification (`ListingCriterion` composed with `&`),
Value Object (`DateRange`), and a hold -> confirm -> release state machine with a TTL and an
injectable clock so the demo is deterministic.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Callable, Iterable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class MarketplaceError(Exception):
    """Base class for every failure this module raises deliberately."""


class UnknownListingError(MarketplaceError):
    pass


class UnknownBookingError(MarketplaceError):
    pass


class DatesUnavailableError(MarketplaceError):
    pass


class MinimumStayError(MarketplaceError):
    pass


class GuestDoubleBookingError(MarketplaceError):
    pass


class HoldExpiredError(MarketplaceError):
    pass


class InvalidTransitionError(MarketplaceError):
    pass


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class DateRange:
    """Half-open stay window: the guest sleeps on `start`..`end - 1` and leaves on `end`.

    Half-open is the whole trick. A checkout on the 5th and a check-in on the 5th do not
    conflict, which is exactly how hotels and Airbnb actually behave.
    """

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError(f"checkout {self.end} must be after check-in {self.start}")

    @property
    def nights(self) -> int:
        return (self.end - self.start).days

    def overlaps(self, other: DateRange) -> bool:
        return self.start < other.end and other.start < self.end

    def nights_iter(self) -> Iterator[date]:
        for offset in range(self.nights):
            yield self.start + timedelta(days=offset)

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.start.isoformat()}->{self.end.isoformat()}"


class BookingState(Enum):
    HELD = "held"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


# ---------------------------------------------------------------------------
# Availability index
# ---------------------------------------------------------------------------


class AvailabilityCalendar:
    """Sorted, non-overlapping occupancy for one listing.

    Kept as a list ordered by start date so an overlap probe is two bisect lookups. A tree
    (or a per-night bitset) would give O(log n) writes too, but a single listing holds tens of
    reservations, not millions, and the list keeps the code auditable.
    """

    __slots__ = ("_starts", "_ranges", "_owners")

    def __init__(self) -> None:
        self._starts: list[date] = []
        self._ranges: list[DateRange] = []
        self._owners: list[str] = []

    def __len__(self) -> int:
        return len(self._ranges)

    def is_free(self, window: DateRange) -> bool:
        idx = bisect_left(self._starts, window.start)
        if idx > 0 and self._ranges[idx - 1].end > window.start:
            return False
        return not (idx < len(self._ranges) and self._ranges[idx].start < window.end)

    def reserve(self, window: DateRange, owner: str) -> None:
        if not self.is_free(window):
            raise DatesUnavailableError(f"{window} collides with an existing reservation")
        idx = bisect_left(self._starts, window.start)
        self._starts.insert(idx, window.start)
        self._ranges.insert(idx, window)
        self._owners.insert(idx, owner)

    def release(self, owner: str) -> None:
        for idx, holder in enumerate(self._owners):
            if holder == owner:
                del self._starts[idx], self._ranges[idx], self._owners[idx]
                return

    def blocked_ranges(self) -> Sequence[DateRange]:
        return tuple(self._ranges)


# ---------------------------------------------------------------------------
# Domain entities
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Listing:
    listing_id: str
    host_id: str
    city: str
    sleeps: int
    base_nightly_cents: int
    amenities: frozenset[str] = field(default_factory=frozenset)
    min_nights: int = 1
    calendar: AvailabilityCalendar = field(default_factory=AvailabilityCalendar)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


@dataclass(slots=True)
class Booking:
    booking_id: str
    listing_id: str
    guest_id: str
    window: DateRange
    quote_cents: int
    state: BookingState
    expires_at: float

    def is_live(self) -> bool:
        return self.state in (BookingState.HELD, BookingState.CONFIRMED)


# ---------------------------------------------------------------------------
# Extensibility seam 1: pricing
# ---------------------------------------------------------------------------


class PricingPolicy(ABC):
    """How a stay turns into money. Pricing rules change weekly; the calendar does not."""

    @abstractmethod
    def quote_cents(self, listing: Listing, window: DateRange) -> int: ...


class WeekendSurgePricing(PricingPolicy):
    """Flat nightly rate with a multiplier on Friday and Saturday nights."""

    def __init__(self, weekend_multiplier: float = 1.25) -> None:
        self._multiplier = weekend_multiplier

    def quote_cents(self, listing: Listing, window: DateRange) -> int:
        total = 0.0
        for night in window.nights_iter():
            rate = listing.base_nightly_cents
            if night.weekday() in (4, 5):
                rate *= self._multiplier
            total += rate
        return round(total)


class LengthOfStayDiscountPricing(PricingPolicy):
    """Wraps another policy and shaves a percentage off longer stays (decorator-flavoured)."""

    def __init__(self, inner: PricingPolicy, tiers: dict[int, float] | None = None) -> None:
        self._inner = inner
        self._tiers = dict(sorted((tiers or {7: 0.10, 28: 0.25}).items()))

    def quote_cents(self, listing: Listing, window: DateRange) -> int:
        gross = self._inner.quote_cents(listing, window)
        discount = 0.0
        for threshold, rate in self._tiers.items():
            if window.nights >= threshold:
                discount = rate
        return round(gross * (1 - discount))


# ---------------------------------------------------------------------------
# Extensibility seam 2: search criteria (Specification)
# ---------------------------------------------------------------------------


class ListingCriterion(ABC):
    """A composable search predicate. `a & b` builds an AND node, so adding a new filter
    never touches the search loop."""

    @abstractmethod
    def matches(self, listing: Listing) -> bool: ...

    def __and__(self, other: ListingCriterion) -> ListingCriterion:
        return _AndCriterion(self, other)


class _AndCriterion(ListingCriterion):
    def __init__(self, *parts: ListingCriterion) -> None:
        self._parts = parts

    def matches(self, listing: Listing) -> bool:
        return all(part.matches(listing) for part in self._parts)


class SleepsAtLeast(ListingCriterion):
    def __init__(self, guests: int) -> None:
        self._guests = guests

    def matches(self, listing: Listing) -> bool:
        return listing.sleeps >= self._guests


class InCity(ListingCriterion):
    def __init__(self, city: str) -> None:
        self._city = city.casefold()

    def matches(self, listing: Listing) -> bool:
        return listing.city.casefold() == self._city


class HasAmenities(ListingCriterion):
    def __init__(self, *amenities: str) -> None:
        self._required = frozenset(amenities)

    def matches(self, listing: Listing) -> bool:
        return self._required <= listing.amenities


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class BookingService:
    """Search, hold, confirm, cancel.

    Locking: one `threading.Lock` per listing guards that listing's calendar (contention is
    per-property, so a global lock would serialise unrelated cities), plus `_registry_lock`
    for the booking/guest maps. Locks are never held nested in the other order.
    """

    HOLD_TTL_SECONDS = 15 * 60

    def __init__(
        self,
        pricing: PricingPolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
        hold_ttl: float = HOLD_TTL_SECONDS,
    ) -> None:
        self._pricing = pricing or LengthOfStayDiscountPricing(WeekendSurgePricing())
        self._clock = clock
        self._hold_ttl = hold_ttl
        self._listings: dict[str, Listing] = {}
        self._bookings: dict[str, Booking] = {}
        self._guest_trips: dict[str, list[Booking]] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- catalogue ---------------------------------------------------------

    def publish(self, listing: Listing) -> Listing:
        with self._registry_lock:
            self._listings[listing.listing_id] = listing
        return listing

    def search(self, window: DateRange, criterion: ListingCriterion) -> list[Listing]:
        """Filter cheaply first, then probe the calendar; the calendar probe is the expensive
        part and the criteria are pure field comparisons."""
        self._sweep_expired()
        hits = []
        with self._registry_lock:
            candidates = list(self._listings.values())
        for listing in candidates:
            if not criterion.matches(listing):
                continue
            if window.nights < listing.min_nights:
                continue
            with listing.lock:
                if listing.calendar.is_free(window):
                    hits.append(listing)
        return sorted(hits, key=lambda item: item.base_nightly_cents)

    def quote(self, listing_id: str, window: DateRange) -> int:
        return self._pricing.quote_cents(self._require(listing_id), window)

    # -- booking lifecycle -------------------------------------------------

    def hold(self, listing_id: str, guest_id: str, window: DateRange) -> Booking:
        listing = self._require(listing_id)
        if window.nights < listing.min_nights:
            raise MinimumStayError(
                f"{listing_id} requires {listing.min_nights} nights, asked for {window.nights}"
            )
        self._sweep_expired()
        self._assert_guest_free(guest_id, window)

        # Price before reserving. `quote_cents` is an injected strategy, so it is the one step
        # here that can fail for reasons this class does not control. Reserving first would leave
        # the dates held by a booking_id that no `Booking` was ever built for — nothing can cancel
        # it, nothing sweeps it, and the listing loses those nights permanently. The contract says
        # "on failure nothing is reserved", so the fallible work happens before the mutation.
        quote_cents = self._pricing.quote_cents(listing, window)

        booking_id = f"bk-{next(self._ids):04d}"
        with listing.lock:
            listing.calendar.reserve(window, booking_id)
        booking = Booking(
            booking_id=booking_id,
            listing_id=listing_id,
            guest_id=guest_id,
            window=window,
            quote_cents=quote_cents,
            state=BookingState.HELD,
            expires_at=self._clock() + self._hold_ttl,
        )
        try:
            with self._registry_lock:
                self._bookings[booking_id] = booking
                self._guest_trips.setdefault(guest_id, []).append(booking)
        except BaseException:
            with listing.lock:
                listing.calendar.release(booking_id)
            raise
        return booking

    def confirm(self, booking_id: str) -> Booking:
        self._sweep_expired()
        with self._registry_lock:
            booking = self._require_booking(booking_id)
            if booking.state is BookingState.EXPIRED:
                raise HoldExpiredError(f"{booking_id} expired before payment settled")
            if booking.state is not BookingState.HELD:
                raise InvalidTransitionError(f"{booking_id} is {booking.state.value}")
            booking.state = BookingState.CONFIRMED
            return booking

    def cancel(self, booking_id: str) -> Booking:
        with self._registry_lock:
            booking = self._require_booking(booking_id)
            if not booking.is_live():
                raise InvalidTransitionError(f"cannot cancel a {booking.state.value} booking")
            booking.state = BookingState.CANCELLED
        self._free(booking)
        return booking

    def host_calendar(self, host_id: str) -> dict[str, Sequence[DateRange]]:
        with self._registry_lock:
            listings = [item for item in self._listings.values() if item.host_id == host_id]
        return {item.listing_id: item.calendar.blocked_ranges() for item in listings}

    def guest_itinerary(self, guest_id: str) -> list[Booking]:
        with self._registry_lock:
            trips = [trip for trip in self._guest_trips.get(guest_id, []) if trip.is_live()]
        return sorted(trips, key=lambda trip: trip.window)

    # -- internals ---------------------------------------------------------

    def _require_booking(self, booking_id: str) -> Booking:
        """Caller holds `_registry_lock`. A miss is a client error, not a dict miss."""
        try:
            return self._bookings[booking_id]
        except KeyError as exc:
            raise UnknownBookingError(booking_id) from exc

    def _require(self, listing_id: str) -> Listing:
        with self._registry_lock:
            try:
                return self._listings[listing_id]
            except KeyError as exc:
                raise UnknownListingError(listing_id) from exc

    def _assert_guest_free(self, guest_id: str, window: DateRange) -> None:
        for trip in self.guest_itinerary(guest_id):
            if trip.window.overlaps(window):
                raise GuestDoubleBookingError(
                    f"{guest_id} is already staying at {trip.listing_id} during {trip.window}"
                )

    def _free(self, booking: Booking) -> None:
        listing = self._listings[booking.listing_id]
        with listing.lock:
            listing.calendar.release(booking.booking_id)

    def _sweep_expired(self) -> list[Booking]:
        """Lazy TTL reclaim: cheaper than a timer thread and good enough because every entry
        point sweeps before it reads. A real deployment adds a periodic sweeper so dead holds
        do not linger on cold listings."""
        now = self._clock()
        with self._registry_lock:
            stale = [
                bk
                for bk in self._bookings.values()
                if bk.state is BookingState.HELD and bk.expires_at <= now
            ]
            for booking in stale:
                booking.state = BookingState.EXPIRED
        for booking in stale:
            self._free(booking)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    fake_now = [1_000.0]

    def clock() -> float:
        return fake_now[0]

    service = BookingService(clock=clock, hold_ttl=600.0)
    service.publish(
        Listing("L1", "host-ana", "Lisbon", sleeps=4, base_nightly_cents=12_000,
                amenities=frozenset({"wifi", "kitchen"}), min_nights=2)
    )
    service.publish(
        Listing("L2", "host-ana", "Lisbon", sleeps=2, base_nightly_cents=8_000,
                amenities=frozenset({"wifi"}))
    )
    service.publish(
        Listing("L3", "host-bo", "Lisbon", sleeps=6, base_nightly_cents=21_000,
                amenities=frozenset({"wifi", "kitchen", "pool"}), min_nights=3)
    )

    stay = DateRange(date(2026, 6, 12), date(2026, 6, 16))  # Fri-Mon, 4 nights
    wanted = InCity("Lisbon") & SleepsAtLeast(4) & HasAmenities("wifi", "kitchen")
    matches = service.search(stay, wanted)
    print(f"search {stay} sleeps>=4 wifi+kitchen -> {[item.listing_id for item in matches]}")
    assert [item.listing_id for item in matches] == ["L1", "L3"]

    print(f"quote L1 4 nights (2 weekend nights) = {service.quote('L1', stay) / 100:.2f} EUR")
    assert service.quote("L1", stay) == 54_000

    booking = service.hold("L1", "guest-kim", stay)
    print(f"held {booking.booking_id} on L1 for guest-kim, expires at t={booking.expires_at}")
    assert booking.state is BookingState.HELD

    # A held range is invisible to everyone else, even before payment settles.
    assert "L1" not in [item.listing_id for item in service.search(stay, wanted)]
    try:
        service.hold("L1", "guest-lee", DateRange(date(2026, 6, 14), date(2026, 6, 18)))
    except DatesUnavailableError as exc:
        print(f"overlapping hold rejected: {exc}")
    else:  # pragma: no cover - the assert below is the real guard
        raise AssertionError("overlapping hold should have been rejected")

    # Half-open ranges: checking in the morning someone checks out is legal.
    back_to_back = service.hold("L2", "guest-mo", DateRange(date(2026, 6, 16), date(2026, 6, 19)))
    same_day = service.hold("L1", "guest-lee", DateRange(date(2026, 6, 16), date(2026, 6, 20)))
    print(f"back-to-back check-in on 06-16 accepted: {same_day.booking_id} after checkout")
    assert same_day.state is BookingState.HELD

    try:
        service.hold("L3", "guest-kim", DateRange(date(2026, 6, 13), date(2026, 6, 17)))
    except GuestDoubleBookingError as exc:
        print(f"guest calendar guard: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a guest cannot sleep in two cities at once")

    service.confirm(booking.booking_id)
    print(f"confirmed {booking.booking_id}: {booking.state.value}, {booking.quote_cents} cents")
    assert booking.state is BookingState.CONFIRMED

    fake_now[0] += 601.0  # both outstanding holds age past their TTL
    expired = service._sweep_expired()
    print(f"TTL sweep at t={fake_now[0]} expired {sorted(bk.booking_id for bk in expired)}")
    assert {bk.booking_id for bk in expired} == {back_to_back.booking_id, same_day.booking_id}
    assert booking.state is BookingState.CONFIRMED, "confirmed stays survive the sweeper"

    reopened = service.search(DateRange(date(2026, 6, 16), date(2026, 6, 20)), InCity("Lisbon"))
    print(f"released dates are searchable again -> {[item.listing_id for item in reopened]}")
    assert {item.listing_id for item in reopened} == {"L1", "L2", "L3"}

    calendar = service.host_calendar("host-ana")
    print(f"host-ana calendar: {{ {', '.join(f'{k}: {[str(r) for r in v]}' for k, v in calendar.items())} }}")
    assert len(calendar["L1"]) == 1 and len(calendar["L2"]) == 0

    service.cancel(booking.booking_id)
    assert service.host_calendar("host-ana")["L1"] == ()
    try:
        service.cancel(booking.booking_id)
    except InvalidTransitionError as exc:
        print(f"double cancel rejected: {exc}")

    long_stay = DateRange(date(2026, 9, 1), date(2026, 10, 1))  # 30 nights
    plain = WeekendSurgePricing().quote_cents(service._require("L2"), long_stay)
    discounted = service.quote("L2", long_stay)
    print(f"30-night stay: {plain} cents list, {discounted} cents after the 25% LOS discount")
    assert discounted == round(plain * 0.75)
    print("all invariants held")


if __name__ == "__main__":
    demo()
