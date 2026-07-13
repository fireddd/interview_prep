"""
=============================================================================
PROBLEM 11: Movie Ticket Booking System (BookMyShow-lite)
=============================================================================

Design the core of a movie-ticket booking service: users search for shows in a
city, pick seats for a specific show, and pay. The hard part of this problem is
NOT the data model — it is *concurrency*: two users must never both walk away
with the same seat for the same show. The interview almost always drills into
"how do you prevent double booking?", so we make seat locking explicit.

=============================================================================
CLARIFYING QUESTIONS (ask these in the interview)
=============================================================================

  - Search axes? (By city and optionally movie -> list of shows.)
  - Can a user hold seats while paying? (Yes — a short-lived lock/hold, then
    either confirm on payment or let it expire.)
  - How is double booking prevented? (A per-show seat lock: whoever locks the
    seat first owns the right to book it; a second locker is rejected.)
  - Do we need real threads? (No — an in-process lock table demonstrates the
    invariant; in production this is a row lock / Redis SETNX / DB unique index.)
  - Payment: real gateway? (Modelled as a pluggable PaymentGateway; always
    approves in the demo, but shows where the integration point lives.)

=============================================================================
ENTITIES
=============================================================================

  City      -> a location; theaters belong to a city.
  Theater   -> belongs to a City; has Screens.
  Screen    -> a physical auditorium in a theater; hosts Shows.
  Movie     -> title + metadata.
  Show      -> a Movie playing on a Screen at a start time; owns its Seats.
  Seat      -> a seat *within a show* (row+number); has a status.
  SeatHold  -> a temporary lock on seats for one user (prevents double booking).
  Booking   -> a confirmed set of seats for a show, tied to a payment.
  Payment   -> the money side of a booking.

  SeatStatus: AVAILABLE -> HELD -> BOOKED  (or HELD -> AVAILABLE on release)

DESIGN PATTERNS
  Facade        -> BookingService is the one object callers use.
  Strategy      -> PaymentGateway (swap card / wallet / mock).
  Repository    -> in-memory stores keyed by id (stand-ins for a DB).
  State-ish     -> SeatStatus drives what is allowed on a seat.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Optional
import itertools


# --- Core entities -----------------------------------------------------------

@dataclass(frozen=True)
class City:
    id: str
    name: str


@dataclass(frozen=True)
class Movie:
    id: str
    title: str
    duration_min: int
    language: str = "English"


class SeatStatus(Enum):
    AVAILABLE = auto()
    HELD = auto()
    BOOKED = auto()


@dataclass
class Seat:
    """A seat within a specific show. `seat_id` is unique within the show."""
    seat_id: str            # e.g. "A5"
    price: int              # in cents
    status: SeatStatus = SeatStatus.AVAILABLE

    @property
    def is_available(self) -> bool:
        return self.status == SeatStatus.AVAILABLE


@dataclass
class Screen:
    id: str
    name: str               # e.g. "Screen 1"


@dataclass
class Theater:
    id: str
    name: str
    city_id: str
    screens: list = field(default_factory=list)


@dataclass
class Show:
    id: str
    movie_id: str
    theater_id: str
    screen_id: str
    start_time: datetime
    seats: dict = field(default_factory=dict)   # seat_id -> Seat

    def available_seats(self) -> list:
        return [s.seat_id for s in self.seats.values() if s.is_available]


@dataclass
class SeatHold:
    hold_id: str
    show_id: str
    user_id: str
    seat_ids: list
    expires_at: datetime


@dataclass
class Payment:
    id: str
    amount: int
    approved: bool
    reference: str


@dataclass
class Booking:
    id: str
    show_id: str
    user_id: str
    seat_ids: list
    amount: int
    payment: Payment
    created_at: datetime = field(default_factory=datetime.now)


# --- Payment strategy --------------------------------------------------------

class PaymentGateway:
    """Strategy seam for payment. The demo gateway always approves."""

    def __init__(self):
        self._counter = itertools.count(1)

    def charge(self, user_id: str, amount: int) -> Payment:
        ref = f"PAY-{next(self._counter):05d}"
        return Payment(id=ref, amount=amount, approved=True, reference=ref)


# --- Errors ------------------------------------------------------------------

class SeatUnavailableError(Exception):
    """Raised when requested seats cannot be held (already held/booked)."""


# --- Booking service (Facade) ------------------------------------------------

class BookingService:
    """
    In-memory movie booking service.

    Double-booking prevention: seats live on the Show and carry a SeatStatus.
    `hold_seats` atomically flips a set of AVAILABLE seats to HELD, or fails the
    whole request if any seat is not AVAILABLE. Because a single BookingService
    call is not interleaved with another (the check-and-set below is one
    uninterrupted block), the first caller to hold a seat wins; a second caller
    sees HELD/BOOKED and is rejected. In production this same invariant is
    enforced by a DB row lock, a unique (show_id, seat_id) constraint, or a
    Redis SETNX — the *logic* is identical, only the lock lives elsewhere.

    HOLD EXPIRY (why `HOLD_TTL` / `expires_at` exist — and must be ENFORCED):
    A user who holds seats and then closes the tab never calls `release_hold`.
    Without an expiry mechanism those seats stay HELD forever and are lost to
    everyone — a slow leak that empties the theater. So every hold carries an
    `expires_at`; after the TTL the hold is void and its seats must return to
    AVAILABLE. Two ways to reap expired holds:
      - BACKGROUND REAPER: a timer thread periodically sweeps. Prompt, but needs
        a running loop and its own locking.
      - LAZY EXPIRY (what we do): sweep expired holds at the top of every
        operation that reads seat availability (`hold_seats`, `confirm_booking`).
        No background thread; the cost is that an expired seat only visibly frees
        up when *someone next touches the show*. That's the same trick Redis uses
        for key TTLs (lazy + sampled). `_sweep_expired` below is that sweep, and
        because it routes through `release_hold`, confirm-of-an-expired-hold then
        finds the hold gone and fails cleanly via the existing "unknown hold" path.
    """

    HOLD_TTL = timedelta(minutes=5)

    def __init__(self, gateway: Optional[PaymentGateway] = None):
        self._cities: dict = {}
        self._movies: dict = {}
        self._theaters: dict = {}
        self._shows: dict = {}
        self._holds: dict = {}          # hold_id -> SeatHold
        self._bookings: dict = {}       # booking_id -> Booking
        self._gateway = gateway or PaymentGateway()
        self._ids = itertools.count(1)

    def _next_id(self, prefix: str) -> str:
        return f"{prefix}-{next(self._ids):04d}"

    # -- registration / setup --
    def add_city(self, city: City) -> None:
        self._cities[city.id] = city

    def add_movie(self, movie: Movie) -> None:
        self._movies[movie.id] = movie

    def add_theater(self, theater: Theater) -> None:
        self._theaters[theater.id] = theater

    def add_show(self, show_id: str, movie_id: str, theater_id: str, screen_id: str,
                 start_time: datetime, rows: int, cols: int, price: int) -> Show:
        if theater_id not in self._theaters:
            raise ValueError(f"Unknown theater: {theater_id}")
        if movie_id not in self._movies:
            raise ValueError(f"Unknown movie: {movie_id}")
        seats: dict = {}
        for r in range(rows):
            row_letter = chr(ord("A") + r)
            for c in range(1, cols + 1):
                sid = f"{row_letter}{c}"
                seats[sid] = Seat(seat_id=sid, price=price)
        show = Show(show_id, movie_id, theater_id, screen_id, start_time, seats)
        self._shows[show_id] = show
        return show

    # -- search --
    def search_shows(self, city_id: str, movie_id: Optional[str] = None) -> list:
        """Return shows in a city, optionally filtered by movie."""
        theaters_in_city = {t.id for t in self._theaters.values() if t.city_id == city_id}
        results = []
        for show in self._shows.values():
            if show.theater_id not in theaters_in_city:
                continue
            if movie_id is not None and show.movie_id != movie_id:
                continue
            results.append(show)
        return sorted(results, key=lambda s: s.start_time)

    # -- seat holding (the anti-double-booking step) --
    def hold_seats(self, show_id: str, user_id: str, seat_ids: list) -> SeatHold:
        self._sweep_expired()   # reclaim abandoned holds before checking availability
        show = self._shows.get(show_id)
        if show is None:
            raise ValueError(f"Unknown show: {show_id}")

        # 1) Validate: every requested seat must exist and be AVAILABLE.
        #    We check ALL before mutating ANY, so a partial request is atomic.
        for sid in seat_ids:
            seat = show.seats.get(sid)
            if seat is None:
                raise ValueError(f"No seat {sid} in show {show_id}")
            if not seat.is_available:
                raise SeatUnavailableError(
                    f"Seat {sid} is {seat.status.name} — cannot hold.")

        # 2) Commit: flip them all to HELD.
        for sid in seat_ids:
            show.seats[sid].status = SeatStatus.HELD

        hold = SeatHold(
            hold_id=self._next_id("HOLD"),
            show_id=show_id,
            user_id=user_id,
            seat_ids=list(seat_ids),
            expires_at=datetime.now() + self.HOLD_TTL,
        )
        self._holds[hold.hold_id] = hold
        return hold

    def release_hold(self, hold_id: str) -> None:
        """Return HELD seats to AVAILABLE (e.g. user abandons checkout)."""
        hold = self._holds.pop(hold_id, None)
        if hold is None:
            return
        show = self._shows[hold.show_id]
        for sid in hold.seat_ids:
            seat = show.seats.get(sid)
            if seat and seat.status == SeatStatus.HELD:
                seat.status = SeatStatus.AVAILABLE

    def _sweep_expired(self, now: Optional[datetime] = None) -> None:
        """
        Lazy expiry: release every hold whose TTL has lapsed (see class docstring).
        Called at the top of every availability-touching operation, so an
        abandoned hold can't pin seats past its TTL. `now` is injectable so tests
        can simulate time passing without sleeping. We snapshot the expired ids
        first because `release_hold` mutates `self._holds` mid-iteration.
        """
        now = now or datetime.now()
        expired = [hid for hid, h in self._holds.items() if h.expires_at <= now]
        for hid in expired:
            self.release_hold(hid)

    # -- booking + payment --
    def confirm_booking(self, hold_id: str) -> Booking:
        self._sweep_expired()   # an expired hold is swept away here, then fails the check below
        hold = self._holds.get(hold_id)
        if hold is None:
            raise ValueError(f"Unknown or expired hold: {hold_id}")
        show = self._shows[hold.show_id]
        amount = sum(show.seats[sid].price for sid in hold.seat_ids)

        payment = self._gateway.charge(hold.user_id, amount)
        if not payment.approved:
            # Payment failed -> release the seats so others can book them.
            self.release_hold(hold_id)
            raise RuntimeError(f"Payment {payment.reference} declined")

        for sid in hold.seat_ids:
            show.seats[sid].status = SeatStatus.BOOKED
        self._holds.pop(hold_id, None)

        booking = Booking(
            id=self._next_id("BKG"),
            show_id=hold.show_id,
            user_id=hold.user_id,
            seat_ids=list(hold.seat_ids),
            amount=amount,
            payment=payment,
        )
        self._bookings[booking.id] = booking
        return booking

    # -- convenience --
    def movie_title(self, movie_id: str) -> str:
        return self._movies[movie_id].title


# =============================================================================
# DEMO
# =============================================================================

if __name__ == "__main__":
    print("=== Movie Ticket Booking LLD Demo ===\n")

    svc = BookingService()

    # -- Setup: cities, movies, theaters, shows --
    nyc = City("nyc", "New York")
    sf = City("sf", "San Francisco")
    svc.add_city(nyc)
    svc.add_city(sf)

    dune = Movie("m1", "Dune: Part Two", 166)
    oppie = Movie("m2", "Oppenheimer", 180)
    svc.add_movie(dune)
    svc.add_movie(oppie)

    amc = Theater("t1", "AMC Empire 25", city_id="nyc",
                  screens=[Screen("s1", "Screen 1"), Screen("s2", "Screen 2")])
    regal = Theater("t2", "Regal Union Square", city_id="nyc",
                    screens=[Screen("s3", "Screen 1")])
    metreon = Theater("t3", "AMC Metreon", city_id="sf",
                      screens=[Screen("s4", "Screen 1")])
    for t in (amc, regal, metreon):
        svc.add_theater(t)

    base = datetime(2026, 7, 3, 18, 0)
    svc.add_show("SHOW-1", "m1", "t1", "s1", base, rows=3, cols=5, price=1800)
    svc.add_show("SHOW-2", "m1", "t2", "s3", base + timedelta(hours=1), rows=2, cols=4, price=1600)
    svc.add_show("SHOW-3", "m2", "t1", "s2", base, rows=2, cols=4, price=2000)
    svc.add_show("SHOW-4", "m1", "t3", "s4", base, rows=2, cols=4, price=1900)  # SF

    # -- Search: Dune in New York --
    print("Search: 'Dune: Part Two' in New York")
    for show in svc.search_shows("nyc", "m1"):
        theater = svc._theaters[show.theater_id]
        print(f"  {show.id}: {svc.movie_title(show.movie_id)} @ {theater.name} "
              f"{show.start_time:%H:%M} — {len(show.available_seats())} seats free")

    # -- User A books seats A1, A2 on SHOW-1 --
    print("\n--- User Alice books A1, A2 on SHOW-1 ---")
    hold_a = svc.hold_seats("SHOW-1", "alice", ["A1", "A2"])
    print(f"  Held {hold_a.seat_ids} (hold {hold_a.hold_id})")
    booking_a = svc.confirm_booking(hold_a.hold_id)
    print(f"  Booking {booking_a.id}: seats {booking_a.seat_ids}, "
          f"paid {booking_a.amount}c via {booking_a.payment.reference}")
    assert booking_a.seat_ids == ["A1", "A2"]

    # -- User B tries the SAME seat A1 -> rejected (double-booking prevented) --
    print("\n--- User Bob tries to book A1, A3 on SHOW-1 ---")
    try:
        svc.hold_seats("SHOW-1", "bob", ["A1", "A3"])
        raise AssertionError("Double booking should have been rejected!")
    except SeatUnavailableError as e:
        print(f"  Rejected as expected: {e}")

    # And critically, A3 must still be AVAILABLE (atomic all-or-nothing hold).
    assert svc._shows["SHOW-1"].seats["A3"].status == SeatStatus.AVAILABLE
    print("  (A3 was NOT silently held — hold is all-or-nothing.)")

    # -- User B books different seats successfully --
    print("\n--- User Bob books A3, A4 on SHOW-1 ---")
    hold_b = svc.hold_seats("SHOW-1", "bob", ["A3", "A4"])
    booking_b = svc.confirm_booking(hold_b.hold_id)
    print(f"  Booking {booking_b.id}: seats {booking_b.seat_ids}, paid {booking_b.amount}c")

    # -- Hold then release (abandoned checkout) frees the seats --
    print("\n--- Carol holds B1, B2 then abandons checkout ---")
    hold_c = svc.hold_seats("SHOW-1", "carol", ["B1", "B2"])
    print(f"  Held {hold_c.seat_ids}; B1 status = {svc._shows['SHOW-1'].seats['B1'].status.name}")
    svc.release_hold(hold_c.hold_id)
    print(f"  Released; B1 status = {svc._shows['SHOW-1'].seats['B1'].status.name}")
    assert svc._shows["SHOW-1"].seats["B1"].status == SeatStatus.AVAILABLE

    # -- Abandoned hold (never released) is reclaimed once its TTL lapses --
    print("\n--- Dave holds C1 then vanishes; TTL lapses ---")
    hold_d = svc.hold_seats("SHOW-1", "dave", ["C1"])
    print(f"  Held C1; status = {svc._shows['SHOW-1'].seats['C1'].status.name}")
    # Simulate wall-clock passing beyond the hold's TTL, then someone touches the
    # service (here, an explicit sweep with an injected 'now' just past expiry):
    svc._sweep_expired(now=hold_d.expires_at + timedelta(seconds=1))
    print(f"  TTL lapsed + swept; C1 status = {svc._shows['SHOW-1'].seats['C1'].status.name}")
    assert svc._shows["SHOW-1"].seats["C1"].status == SeatStatus.AVAILABLE
    # Confirming the now-expired hold fails cleanly (it was swept away):
    try:
        svc.confirm_booking(hold_d.hold_id)
        raise AssertionError("Expired hold should not confirm!")
    except ValueError as e:
        print(f"  Confirm of expired hold rejected: {e}")

    remaining = len(svc._shows["SHOW-1"].available_seats())
    print(f"\nSHOW-1 now has {remaining} seats free (15 - 4 booked).")
    assert remaining == 11
    print("\nAll assertions passed.")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: swap the payment gateway (card,
#   wallet, mock) behind one seam
#   https://refactoring.guru/design-patterns/strategy
# - Refactoring.Guru -- State: seat status transitions gate what is
#   allowed (available -> held -> booked)
#   https://refactoring.guru/design-patterns/state
# =============================================================================
