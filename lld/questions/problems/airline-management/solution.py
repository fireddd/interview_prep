"""
Airline Management — selling multi-leg itineraries out of nested fare-class inventory that is
deliberately oversold.

Central abstraction: `CabinInventory`, which holds an authorised count above physical capacity and
a serially nested booking limit per fare class, so cheap fares close long before the cabin does.
An itinerary is atomic across legs: `AirlineService` acquires every leg lock in a fixed order and
validates all of them before any of them is decremented. Patterns: Strategy (`OverbookingPolicy`,
`FareRule`), Value Object (`Itinerary`), state machine on the PNR, ordered multi-lock acquisition.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class AirlineError(Exception):
    """Base class for deliberate failures in the reservations domain."""


class ClassClosedError(AirlineError):
    pass


class NoItineraryError(AirlineError):
    pass


class InvalidTransitionError(AirlineError):
    pass


class HoldExpiredError(AirlineError):
    pass


class DeniedBoardingError(AirlineError):
    pass


# ---------------------------------------------------------------------------
# Closed sets and value objects
# ---------------------------------------------------------------------------


class Cabin(Enum):
    ECONOMY = "economy"
    PREMIUM = "premium"
    BUSINESS = "business"


class PnrState(Enum):
    HELD = "held"
    TICKETED = "ticketed"
    CHECKED_IN = "checked_in"
    FLOWN = "flown"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    DENIED_BOARDING = "denied_boarding"


@dataclass(frozen=True, slots=True)
class FareClass:
    """A booking class: the letter on the ticket. `tier` orders the nest — a higher tier keeps
    selling after the cheap ones are closed."""

    code: str
    cabin: Cabin
    tier: int
    multiplier: float
    refundable: bool = False


@dataclass(frozen=True, slots=True)
class Leg:
    """One take-off and landing. Itineraries are sequences of these; inventory lives per leg."""

    flight_no: str
    origin: str
    destination: str
    depart: datetime
    arrive: datetime

    @property
    def duration(self) -> timedelta:
        return self.arrive - self.depart


@dataclass(frozen=True, slots=True)
class Itinerary:
    """An ordered chain of legs that actually connects: airports line up and the layover is
    inside the legal window."""

    legs: tuple[Leg, ...]

    MIN_CONNECT = timedelta(minutes=45)
    MAX_CONNECT = timedelta(hours=6)

    def __post_init__(self) -> None:
        for first, second in zip(self.legs, self.legs[1:]):
            if first.destination != second.origin:
                raise NoItineraryError(f"{first.flight_no} lands at {first.destination}, "
                                       f"{second.flight_no} leaves {second.origin}")
            layover = second.depart - first.arrive
            if not (self.MIN_CONNECT <= layover <= self.MAX_CONNECT):
                raise NoItineraryError(f"illegal {layover} connection at {first.destination}")

    @property
    def origin(self) -> str:
        return self.legs[0].origin

    @property
    def destination(self) -> str:
        return self.legs[-1].destination

    @property
    def elapsed(self) -> timedelta:
        return self.legs[-1].arrive - self.legs[0].depart

    @property
    def stops(self) -> int:
        return len(self.legs) - 1

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return "/".join(leg.flight_no for leg in self.legs)


# ---------------------------------------------------------------------------
# Extensibility seam 1: how far above capacity do we sell?
# ---------------------------------------------------------------------------


class OverbookingPolicy(ABC):
    """Revenue management's dial. Sell too few and the plane flies with empty seats; sell too
    many and you buy people off at the gate."""

    @abstractmethod
    def authorized(self, leg: Leg, cabin: Cabin, capacity: int) -> int: ...


class NoOverbooking(OverbookingPolicy):
    def authorized(self, leg: Leg, cabin: Cabin, capacity: int) -> int:
        return capacity


class NoShowRateOverbooking(OverbookingPolicy):
    """Authorise capacity / (1 - expected no-show rate), per route and cabin, capped so a bad
    estimate cannot oversell a widebody by thirty seats."""

    def __init__(self, rates: dict[tuple[str, Cabin], float], default: float = 0.05, cap: float = 1.25) -> None:
        self._rates = rates
        self._default = default
        self._cap = cap

    def authorized(self, leg: Leg, cabin: Cabin, capacity: int) -> int:
        rate = self._rates.get((f"{leg.origin}-{leg.destination}", cabin), self._default)
        return min(int(capacity / (1 - rate)), int(capacity * self._cap))


# ---------------------------------------------------------------------------
# Extensibility seam 2: pricing
# ---------------------------------------------------------------------------


class FareRule(ABC):
    @abstractmethod
    def price_cents(self, itinerary: Itinerary, fare: FareClass) -> int: ...


class PerLegFare(FareRule):
    """Every leg carries a base fare; a connection costs the sum of its parts."""

    def __init__(self, base_cents: int = 12_000) -> None:
        self._base = base_cents

    def price_cents(self, itinerary: Itinerary, fare: FareClass) -> int:
        return round(self._base * len(itinerary.legs) * fare.multiplier)


class ThroughFareWithConnectionDiscount(FareRule):
    """Price the journey, not the legs: the second leg is discounted, which is how a connection
    ends up cheaper than the nonstop it competes with."""

    def __init__(self, base_cents: int = 12_000, connection_discount: float = 0.35) -> None:
        self._base = base_cents
        self._discount = connection_discount

    def price_cents(self, itinerary: Itinerary, fare: FareClass) -> int:
        total = self._base
        for _ in itinerary.legs[1:]:
            total += round(self._base * (1 - self._discount))
        return round(total * fare.multiplier)


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------


class CabinInventory:
    """Authorised count plus serially nested booking limits.

    Nesting is the piece candidates miss. Each class has a cumulative limit: class Q can sell
    only while total cabin sales are below Q's limit, while Y's limit is the whole authorised
    count. So the cheap buckets close first and the expensive ones keep selling — one counter
    and a dict of ceilings, no per-class counters to reconcile.
    """

    __slots__ = ("capacity", "authorized", "_sold", "_limits", "_boarded")

    def __init__(self, capacity: int, authorized: int, limits: dict[str, int]) -> None:
        self.capacity = capacity
        self.authorized = authorized
        self._limits = dict(limits)
        self._sold = 0
        self._boarded = 0

    @property
    def sold(self) -> int:
        return self._sold

    @property
    def boarded(self) -> int:
        return self._boarded

    def limit_for(self, fare: FareClass) -> int:
        return min(self._limits.get(fare.code, self.authorized), self.authorized)

    def can_sell(self, fare: FareClass) -> bool:
        return self._sold < self.limit_for(fare)

    def sell(self, fare: FareClass) -> None:
        if not self.can_sell(fare):
            raise ClassClosedError(f"class {fare.code} closed at {self._sold}/{self.limit_for(fare)}")
        self._sold += 1

    def unsell(self) -> None:
        self._sold = max(0, self._sold - 1)

    def board(self) -> None:
        """The physical aircraft does not care what revenue management authorised."""
        if self._boarded >= self.capacity:
            raise DeniedBoardingError(f"cabin full at {self.capacity} seats")
        self._boarded += 1

    def open_classes(self, fares: Iterable[FareClass]) -> list[str]:
        return [fare.code for fare in fares if self.can_sell(fare)]


class LegInventory:
    """All cabins on one leg, with the lock that makes multi-leg booking atomic."""

    def __init__(self, leg: Leg, cabins: dict[Cabin, CabinInventory]) -> None:
        self.leg = leg
        self.cabins = cabins
        self.lock = threading.Lock()

    def cabin(self, cabin: Cabin) -> CabinInventory:
        return self.cabins[cabin]


# ---------------------------------------------------------------------------
# The record locator
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Pnr:
    locator: str
    passenger: str
    itinerary: Itinerary
    fare: FareClass
    price_cents: int
    state: PnrState
    expires_at: float
    flown_legs: set[str] = field(default_factory=set)

    @property
    def is_live(self) -> bool:
        return self.state in (PnrState.HELD, PnrState.TICKETED, PnrState.CHECKED_IN)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class AirlineService:
    """Schedule, search, sell, check in, board.

    Locking: one lock per leg. A connecting itinerary must be all-or-nothing, so `_locked_legs`
    acquires every leg lock sorted by flight number and validates every leg before any leg is
    decremented — with all locks held there is nothing to roll back, which is why the sell path
    has no compensation logic.
    """

    def __init__(
        self,
        fares: Sequence[FareClass],
        overbooking: OverbookingPolicy | None = None,
        fare_rule: FareRule | None = None,
        hold_ttl: float = 1_800.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fares = {fare.code: fare for fare in fares}
        self._overbooking = overbooking or NoOverbooking()
        self._fare_rule = fare_rule or PerLegFare()
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._legs: dict[str, LegInventory] = {}
        self._pnrs: dict[str, Pnr] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- schedule ----------------------------------------------------------

    def schedule(
        self,
        leg: Leg,
        capacity: dict[Cabin, int],
        limits: dict[Cabin, dict[str, int]] | None = None,
    ) -> LegInventory:
        limits = limits or {}
        cabins = {
            cabin: CabinInventory(
                capacity=seats,
                authorized=self._overbooking.authorized(leg, cabin, seats),
                limits=limits.get(cabin, {}),
            )
            for cabin, seats in capacity.items()
        }
        inventory = LegInventory(leg, cabins)
        with self._registry_lock:
            self._legs[leg.flight_no] = inventory
        return inventory

    def fare(self, code: str) -> FareClass:
        return self._fares[code]

    # -- search ------------------------------------------------------------

    def search(self, origin: str, destination: str, depart_after: datetime, max_stops: int = 1) -> list[Itinerary]:
        """Depth-limited walk over the leg graph, keeping only connections `Itinerary` accepts.
        One stop is what a real engine caps at for most markets; the cap is the pruning."""
        with self._registry_lock:
            legs = [inv.leg for inv in self._legs.values()]
        found: list[Itinerary] = []

        def walk(chain: list[Leg]) -> None:
            last = chain[-1]
            if last.destination == destination:
                found.append(Itinerary(tuple(chain)))
                return
            if len(chain) > max_stops:
                return
            for leg in legs:
                if leg.origin != last.destination or leg.flight_no in {c.flight_no for c in chain}:
                    continue
                try:
                    Itinerary(tuple(chain + [leg]))
                except NoItineraryError:
                    continue
                walk(chain + [leg])

        for leg in legs:
            if leg.origin == origin and leg.depart >= depart_after:
                walk([leg])
        return sorted(found, key=lambda it: (it.stops, it.elapsed))

    def open_classes(self, flight_no: str, cabin: Cabin) -> list[str]:
        inventory = self._legs[flight_no].cabin(cabin)
        ordered = sorted(self._fares.values(), key=lambda fare: fare.tier)
        with self._legs[flight_no].lock:
            return inventory.open_classes(fare for fare in ordered if fare.cabin is cabin)

    def seats_sold(self, flight_no: str, cabin: Cabin) -> int:
        return self._legs[flight_no].cabin(cabin).sold

    # -- selling -----------------------------------------------------------

    def hold(self, passenger: str, itinerary: Itinerary, fare_code: str) -> Pnr:
        """All legs or none. Any leg that cannot sell the class aborts the whole sale."""
        self._sweep_expired()
        fare = self._fares[fare_code]
        inventories = [self._legs[leg.flight_no] for leg in itinerary.legs]
        with self._locked_legs(inventories):
            blocked = [
                inv.leg.flight_no
                for inv in inventories
                if not inv.cabin(fare.cabin).can_sell(fare)
            ]
            if blocked:
                raise ClassClosedError(
                    f"class {fare_code} unavailable on {', '.join(blocked)}; itinerary not sold"
                )
            for inv in inventories:
                inv.cabin(fare.cabin).sell(fare)
        pnr = Pnr(
            locator=f"PNR{next(self._ids):03d}",
            passenger=passenger,
            itinerary=itinerary,
            fare=fare,
            price_cents=self._fare_rule.price_cents(itinerary, fare),
            state=PnrState.HELD,
            expires_at=self._clock() + self._hold_ttl,
        )
        with self._registry_lock:
            self._pnrs[pnr.locator] = pnr
        return pnr

    def ticket(self, locator: str) -> Pnr:
        self._sweep_expired()
        with self._registry_lock:
            pnr = self._pnrs[locator]
            if pnr.state is PnrState.EXPIRED:
                raise HoldExpiredError(f"{locator} expired before ticketing")
            self._require(pnr, PnrState.HELD)
            pnr.state = PnrState.TICKETED
            return pnr

    def cancel(self, locator: str) -> int:
        """Returns the refund. Non-refundable fares give inventory back but not money."""
        with self._registry_lock:
            pnr = self._pnrs[locator]
            if not pnr.is_live:
                raise InvalidTransitionError(f"cannot cancel a {pnr.state.value} PNR")
            pnr.state = PnrState.CANCELLED
        self._release(pnr)
        return pnr.price_cents if pnr.fare.refundable else 0

    # -- the airport -------------------------------------------------------

    def check_in(self, locator: str) -> Pnr:
        with self._registry_lock:
            pnr = self._pnrs[locator]
            self._require(pnr, PnrState.TICKETED)
            pnr.state = PnrState.CHECKED_IN
            return pnr

    def board(self, locator: str, flight_no: str) -> Pnr:
        """Where overbooking meets the aircraft. Boarding is first come, first served; a
        volunteer auction would slot in here as another strategy."""
        with self._registry_lock:
            pnr = self._pnrs[locator]
            self._require(pnr, PnrState.CHECKED_IN)
        inventory = self._legs[flight_no]
        with inventory.lock:
            try:
                inventory.cabin(pnr.fare.cabin).board()
            except DeniedBoardingError:
                pnr.state = PnrState.DENIED_BOARDING
                raise
        pnr.flown_legs.add(flight_no)
        if pnr.flown_legs == {leg.flight_no for leg in pnr.itinerary.legs}:
            pnr.state = PnrState.FLOWN
        else:
            pnr.state = PnrState.CHECKED_IN
        return pnr

    def denied_boarding_compensation(self, locator: str) -> int:
        """Statutory-style rule: 200% of the fare paid. A real carrier makes this a policy
        object keyed by jurisdiction and delay length."""
        pnr = self._pnrs[locator]
        if pnr.state is not PnrState.DENIED_BOARDING:
            raise InvalidTransitionError(f"{locator} was not denied boarding")
        return pnr.price_cents * 2

    # -- internals ---------------------------------------------------------

    class _LegLocks:
        """Context manager acquiring several leg locks in a fixed global order."""

        def __init__(self, inventories: Sequence[LegInventory]) -> None:
            self._locks = [
                inv.lock for inv in sorted(set(inventories), key=lambda inv: inv.leg.flight_no)
            ]

        def __enter__(self) -> None:
            for lock in self._locks:
                lock.acquire()

        def __exit__(self, *exc: object) -> None:
            for lock in reversed(self._locks):
                lock.release()

    def _locked_legs(self, inventories: Sequence[LegInventory]) -> AirlineService._LegLocks:
        return AirlineService._LegLocks(inventories)

    @staticmethod
    def _require(pnr: Pnr, expected: PnrState) -> None:
        if pnr.state is not expected:
            raise InvalidTransitionError(f"{pnr.locator} is {pnr.state.value}, expected {expected.value}")

    def _release(self, pnr: Pnr) -> None:
        inventories = [self._legs[leg.flight_no] for leg in pnr.itinerary.legs]
        with self._locked_legs(inventories):
            for inv in inventories:
                inv.cabin(pnr.fare.cabin).unsell()

    def _sweep_expired(self) -> list[Pnr]:
        now = self._clock()
        with self._registry_lock:
            stale = [pnr for pnr in self._pnrs.values() if pnr.state is PnrState.HELD and pnr.expires_at <= now]
            for pnr in stale:
                pnr.state = PnrState.EXPIRED
        for pnr in stale:
            self._release(pnr)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


FARES = (
    FareClass("Q", Cabin.ECONOMY, tier=1, multiplier=0.6),
    FareClass("M", Cabin.ECONOMY, tier=2, multiplier=1.0),
    FareClass("Y", Cabin.ECONOMY, tier=3, multiplier=1.8, refundable=True),
    FareClass("J", Cabin.BUSINESS, tier=4, multiplier=4.0, refundable=True),
)


def demo() -> None:
    fake_now = [0.0]
    service = AirlineService(
        FARES,
        overbooking=NoShowRateOverbooking({("ORD-JFK", Cabin.ECONOMY): 0.20}),
        fare_rule=ThroughFareWithConnectionDiscount(),
        hold_ttl=300.0,
        clock=lambda: fake_now[0],
    )
    at = lambda h, m: datetime(2026, 7, 4, h, m)  # noqa: E731 - terse demo helper
    sfo_jfk = Leg("UA100", "SFO", "JFK", at(7, 0), at(15, 30))
    sfo_ord = Leg("UA200", "SFO", "ORD", at(6, 0), at(12, 15))
    ord_jfk = Leg("UA300", "ORD", "JFK", at(13, 30), at(16, 45))
    tight = Leg("UA400", "ORD", "JFK", at(12, 30), at(15, 45))

    service.schedule(sfo_jfk, {Cabin.ECONOMY: 6, Cabin.BUSINESS: 2},
                     {Cabin.ECONOMY: {"Q": 2, "M": 4}})
    service.schedule(sfo_ord, {Cabin.ECONOMY: 6}, {Cabin.ECONOMY: {"Q": 3, "M": 5}})
    service.schedule(ord_jfk, {Cabin.ECONOMY: 4}, {Cabin.ECONOMY: {"Q": 1, "M": 2}})
    service.schedule(tight, {Cabin.ECONOMY: 4})

    options = service.search("SFO", "JFK", at(5, 0))
    print(f"SFO-JFK options: {[f'{it} {it.elapsed}' for it in options]}")
    assert [str(it) for it in options] == ["UA100", "UA200/UA300"]  # UA400 connection is 15 min

    nonstop, connection = options
    print(
        f"through fare M: nonstop {service._fare_rule.price_cents(nonstop, service.fare('M'))} cents, "
        f"connection {service._fare_rule.price_cents(connection, service.fare('M'))} cents"
    )

    # Overbooking: ORD-JFK economy is authorised above its 4 physical seats.
    ord_jfk_inv = service._legs["UA300"].cabin(Cabin.ECONOMY)
    print(f"UA300 economy: {ord_jfk_inv.capacity} seats, authorised {ord_jfk_inv.authorized}")
    assert ord_jfk_inv.authorized == 5

    # Nested classes: Q closes at 1 sale on UA300 while M and Y keep selling.
    first = service.hold("ana", connection, "Q")
    service.ticket(first.locator)
    print(f"{first.locator} sold Q on both legs for {first.price_cents} cents; "
          f"UA300 open classes now {service.open_classes('UA300', Cabin.ECONOMY)}")
    assert service.open_classes("UA300", Cabin.ECONOMY) == ["M", "Y"]
    assert service.open_classes("UA200", Cabin.ECONOMY) == ["Q", "M", "Y"]

    # All-or-nothing: Q is closed on the second leg, so the first leg is not decremented either.
    before = service.seats_sold("UA200", Cabin.ECONOMY)
    try:
        service.hold("bo", connection, "Q")
    except ClassClosedError as exc:
        print(f"connection refused atomically: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a leg with no Q inventory must abort the whole itinerary")
    assert service.seats_sold("UA200", Cabin.ECONOMY) == before, "no partial sale"

    bo = service.hold("bo", connection, "M")
    service.ticket(bo.locator)
    print(f"{bo.locator} bought up to M and cleared both legs ({bo.price_cents} cents)")

    # Fill UA300 to its authorised count, one seat past the aircraft.
    riders = [bo]
    for name in ("cy", "di", "ed"):
        pnr = service.hold(name, Itinerary((ord_jfk,)), "Y")
        service.ticket(pnr.locator)
        riders.append(pnr)
    print(f"UA300 sold {service.seats_sold('UA300', Cabin.ECONOMY)} against {ord_jfk_inv.capacity} seats")
    assert service.seats_sold("UA300", Cabin.ECONOMY) == 5

    try:
        service.hold("fi", Itinerary((ord_jfk,)), "Y")
    except ClassClosedError as exc:
        print(f"sale past the authorised count refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("authorised count is a hard ceiling")

    # Everyone shows up. The last passenger meets the aircraft, not the spreadsheet.
    boarded = []
    denied: Pnr | None = None
    for pnr in [first] + riders:
        service.check_in(pnr.locator)
        try:
            service.board(pnr.locator, "UA300")
            boarded.append(pnr.passenger)
        except DeniedBoardingError as exc:
            denied = pnr
            print(f"{pnr.passenger} denied boarding: {exc}")
    print(f"boarded {boarded} onto {ord_jfk_inv.capacity} seats")
    assert len(boarded) == 4 and denied is not None
    payout = service.denied_boarding_compensation(denied.locator)
    print(f"{denied.passenger} compensated {payout} cents (200% of a {denied.price_cents} cent fare)")
    assert payout == denied.price_cents * 2

    # Refundability is a fare-class property, not a booking one.
    flex = service.hold("ia", Itinerary((sfo_jfk,)), "Y")
    service.ticket(flex.locator)
    sold_y = service.seats_sold("UA100", Cabin.ECONOMY)
    refund_y = service.cancel(flex.locator)
    print(f"cancelling a Y fare refunds {refund_y} cents and reopens a seat "
          f"(UA100 economy {sold_y} -> {service.seats_sold('UA100', Cabin.ECONOMY)} sold)")
    assert refund_y > 0 and service.seats_sold("UA100", Cabin.ECONOMY) == sold_y - 1
    try:
        service.cancel(flex.locator)
    except InvalidTransitionError as exc:
        print(f"double cancel rejected: {exc}")

    cheap = service.hold("gu", Itinerary((sfo_jfk,)), "Q")
    refund_q = service.cancel(cheap.locator)
    print(f"cancelling a Q fare refunds {refund_q} cents but the seat still comes back")
    assert refund_q == 0

    # An unticketed hold does not hold a seat forever.
    squatter = service.hold("hu", Itinerary((sfo_jfk,)), "M")
    sold_before = service.seats_sold("UA100", Cabin.ECONOMY)
    fake_now[0] += 301.0
    expired = service._sweep_expired()
    print(f"TTL sweep expired {[pnr.locator for pnr in expired]}, UA100 economy back to "
          f"{service.seats_sold('UA100', Cabin.ECONOMY)} sold")
    assert expired == [squatter] and service.seats_sold("UA100", Cabin.ECONOMY) == sold_before - 1

    conservative = AirlineService(FARES, overbooking=NoOverbooking(), clock=lambda: fake_now[0])
    conservative.schedule(ord_jfk, {Cabin.ECONOMY: 4})
    print(f"NoOverbooking authorises {conservative._legs['UA300'].cabin(Cabin.ECONOMY).authorized} "
          f"on the same aircraft")
    assert conservative._legs["UA300"].cabin(Cabin.ECONOMY).authorized == 4
    print("all invariants held")


if __name__ == "__main__":
    demo()
