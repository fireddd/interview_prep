"""
Phase 5, Problem 11: Movie Ticket Booking
Key Patterns: Facade, Repository, Strategy (payment)

Design the seat-booking core of a movie ticketing system that:
- Lets users search shows by city (and optionally movie)
- Holds seats atomically to prevent double booking
- Confirms a booking after payment

============================================================================
QUIZ
============================================================================
Q1: The classic interview follow-up is "how do you stop two users booking the
    same seat?" Which mechanism does that?
    A) Sorting seats    B) A per-seat lock/hold that only the first caller wins
    C) Caching    D) Bigger theaters

Q2: A user asks to hold seats [A1, A3] but A1 is already booked. What should
    happen to A3?
    A) A3 is held anyway    B) The whole request is rejected; A3 stays AVAILABLE
    (holds are all-or-nothing)    C) A3 is booked    D) Undefined

Q3: What is the seat status lifecycle?
    A) BOOKED -> HELD -> AVAILABLE    B) AVAILABLE -> HELD -> BOOKED
    C) HELD -> BOOKED -> HELD    D) There is only one status

Q4: In production, what enforces "one booking per seat" instead of an in-process
    lock?
    A) Nothing    B) A DB row lock / unique (show_id, seat_id) constraint / Redis
    SETNX    C) A bigger server    D) Client-side JavaScript

Answers: Q1-B, Q2-B, Q3-B, Q4-B

============================================================================
YOUR TASK
============================================================================
Implement the methods marked `# --- YOUR CODE HERE ---`:
  1) BookingService.search_shows(city_id, movie_id)  -> list[Show]
  2) BookingService.hold_seats(show_id, seat_ids)    -> atomically HELD or raise
  3) BookingService.confirm(show_id, seat_ids)       -> Booking (flip HELD->BOOKED)

Reference solution is shown below each stub. `tests()` validates behaviour.
"""

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional
import itertools


class SeatStatus(Enum):
    AVAILABLE = auto()
    HELD = auto()
    BOOKED = auto()


class SeatUnavailableError(Exception):
    pass


@dataclass
class Seat:
    seat_id: str
    price: int
    status: SeatStatus = SeatStatus.AVAILABLE


@dataclass
class Show:
    id: str
    movie_id: str
    city_id: str
    seats: dict = field(default_factory=dict)   # seat_id -> Seat


@dataclass
class Booking:
    id: str
    show_id: str
    seat_ids: list
    amount: int


# ============================================================================
# REFERENCE SOLUTION
# ============================================================================

class BookingService:
    def __init__(self):
        self._shows: dict = {}
        self._ids = itertools.count(1)

    def add_show(self, show_id, movie_id, city_id, seat_ids, price) -> Show:
        seats = {sid: Seat(sid, price) for sid in seat_ids}
        show = Show(show_id, movie_id, city_id, seats)
        self._shows[show_id] = show
        return show

    def search_shows(self, city_id: str, movie_id: Optional[str] = None) -> list:
        # --- YOUR CODE HERE ---
        return [s for s in self._shows.values()
                if s.city_id == city_id and (movie_id is None or s.movie_id == movie_id)]

    def hold_seats(self, show_id: str, seat_ids: list) -> None:
        """Flip all requested seats AVAILABLE -> HELD, or reject atomically."""
        # --- YOUR CODE HERE ---
        show = self._shows[show_id]
        # Check ALL before mutating ANY (all-or-nothing).
        for sid in seat_ids:
            seat = show.seats.get(sid)
            if seat is None:
                raise ValueError(f"No seat {sid}")
            if seat.status != SeatStatus.AVAILABLE:
                raise SeatUnavailableError(f"Seat {sid} is {seat.status.name}")
        for sid in seat_ids:
            show.seats[sid].status = SeatStatus.HELD

    def confirm(self, show_id: str, seat_ids: list) -> Booking:
        """Flip HELD seats to BOOKED and return a Booking. (Payment omitted.)"""
        # --- YOUR CODE HERE ---
        show = self._shows[show_id]
        for sid in seat_ids:
            if show.seats[sid].status != SeatStatus.HELD:
                raise SeatUnavailableError(f"Seat {sid} not held")
        amount = sum(show.seats[sid].price for sid in seat_ids)
        for sid in seat_ids:
            show.seats[sid].status = SeatStatus.BOOKED
        return Booking(f"BKG-{next(self._ids):04d}", show_id, list(seat_ids), amount)


# ============================================================================
# TESTS
# ============================================================================

def tests() -> None:
    svc = BookingService()
    svc.add_show("S1", "dune", "nyc", ["A1", "A2", "A3"], price=1800)
    svc.add_show("S2", "dune", "sf", ["A1", "A2"], price=1900)
    svc.add_show("S3", "oppie", "nyc", ["A1"], price=2000)

    # Search by city + movie.
    nyc_dune = svc.search_shows("nyc", "dune")
    assert [s.id for s in nyc_dune] == ["S1"]
    assert {s.id for s in svc.search_shows("nyc")} == {"S1", "S3"}

    # Alice holds and confirms A1, A2.
    svc.hold_seats("S1", ["A1", "A2"])
    booking = svc.confirm("S1", ["A1", "A2"])
    assert booking.amount == 3600
    assert svc._shows["S1"].seats["A1"].status == SeatStatus.BOOKED

    # Bob tries A1 (booked) + A3 -> rejected, and A3 stays AVAILABLE.
    try:
        svc.hold_seats("S1", ["A1", "A3"])
        assert False, "expected rejection"
    except SeatUnavailableError:
        pass
    assert svc._shows["S1"].seats["A3"].status == SeatStatus.AVAILABLE

    # Bob books A3 fine.
    svc.hold_seats("S1", ["A3"])
    b2 = svc.confirm("S1", ["A3"])
    assert b2.seat_ids == ["A3"]

    print("All tests passed.")


if __name__ == "__main__":
    print("=== Exercise: Movie Ticket Booking ===\n")
    tests()
