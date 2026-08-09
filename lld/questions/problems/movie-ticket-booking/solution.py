"""
Movie Ticket Booking — scheduling shows onto screens and seating groups together.

Two problems in one file. `Screen` owns a non-overlapping show timeline (runtime plus trailers plus
clean-down), and `SeatMap` owns a bitmask per row so "find four adjacent free seats that do not
cross an aisle" is a scan over integers rather than a scan over seat objects. Which of the candidate
runs a group gets is a strategy, as is pricing.
Patterns: Strategy (`SeatAllocator`, `PricingStrategy`), Value Object (`SeatRun`), per-show locking.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from bisect import bisect_left, insort
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Callable, Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class CinemaError(Exception):
    """Base class for deliberate failures in the cinema domain."""


class ScheduleConflictError(CinemaError):
    pass


class UnknownShowError(CinemaError):
    pass


class UnknownScreenError(CinemaError):
    pass


class UnknownBookingError(CinemaError):
    pass


class NoContiguousBlockError(CinemaError):
    pass


class SeatUnavailableError(CinemaError):
    pass


class HoldExpiredError(CinemaError):
    pass


class InvalidTransitionError(CinemaError):
    pass


# ---------------------------------------------------------------------------
# Value objects and closed sets
# ---------------------------------------------------------------------------


class RowTier(Enum):
    """Front rows are cheap because nobody wants to sit there."""

    FRONT = "front"
    STANDARD = "standard"
    RECLINER = "recliner"


class BookingState(Enum):
    HELD = "held"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class Movie:
    title: str
    runtime: timedelta
    rating: str = "PG-13"


@dataclass(frozen=True, slots=True)
class SeatRun:
    """A block of adjacent seats in one row: the unit a group actually books."""

    row: str
    start_col: int
    length: int

    @property
    def columns(self) -> range:
        return range(self.start_col, self.start_col + self.length)

    def seat_ids(self) -> tuple[str, ...]:
        return tuple(f"{self.row}{col + 1}" for col in self.columns)

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.row}{self.start_col + 1}-{self.row}{self.start_col + self.length}"


# ---------------------------------------------------------------------------
# The seat map
# ---------------------------------------------------------------------------


class SeatMap:
    """Occupancy for one show, one bitmask per row.

    A row is an int; bit c set means seat c is taken. Contiguity is then a shift-and-mask test
    instead of a walk over seat objects, and the whole auditorium for a show is a few dozen
    integers — small enough to copy, snapshot or ship to a client as-is.
    """

    __slots__ = ("rows", "cols", "_aisles", "_masks", "_segments")

    def __init__(self, rows: Sequence[str], cols: int, aisles: frozenset[int] = frozenset()) -> None:
        self.rows = tuple(rows)
        self.cols = cols
        self._aisles = aisles
        self._masks: dict[str, int] = {row: 0 for row in self.rows}
        self._segments = self._compute_segments()

    def _compute_segments(self) -> tuple[tuple[int, int], ...]:
        """Columns split by aisles. A group may not be seated across an aisle."""
        bounds = sorted(self._aisles | {self.cols})
        segments, start = [], 0
        for edge in bounds:
            if edge > start:
                segments.append((start, edge))
            start = edge
        return tuple(segments)

    def is_free(self, row: str, col: int) -> bool:
        return not self._masks[row] >> col & 1

    def free_count(self) -> int:
        return sum(
            1 for row in self.rows for col in range(self.cols) if self.is_free(row, col)
        )

    def free_seat_ids(self) -> list[str]:
        return [
            f"{row}{col + 1}"
            for row in self.rows
            for col in range(self.cols)
            if self.is_free(row, col)
        ]

    def runs_of(self, length: int) -> Iterator[SeatRun]:
        """Every maximal-position run of `length` adjacent free seats inside one aisle segment."""
        window = (1 << length) - 1
        for row in self.rows:
            mask = self._masks[row]
            for seg_start, seg_end in self._segments:
                for start in range(seg_start, seg_end - length + 1):
                    if not (mask >> start) & window:
                        yield SeatRun(row, start, length)

    def segment_of(self, col: int) -> tuple[int, int]:
        for segment in self._segments:
            if segment[0] <= col < segment[1]:
                return segment
        raise IndexError(col)

    def neighbours_free(self, run: SeatRun) -> tuple[bool, bool]:
        seg_start, seg_end = self.segment_of(run.start_col)
        left = run.start_col - 1
        right = run.start_col + run.length
        return (
            left >= seg_start and self.is_free(run.row, left),
            right < seg_end and self.is_free(run.row, right),
        )

    def take(self, run: SeatRun) -> None:
        mask = self._masks[run.row]
        window = ((1 << run.length) - 1) << run.start_col
        if mask & window:
            raise SeatUnavailableError(f"{run} is not free")
        self._masks[run.row] = mask | window

    def free(self, run: SeatRun) -> None:
        window = ((1 << run.length) - 1) << run.start_col
        self._masks[run.row] &= ~window


# ---------------------------------------------------------------------------
# Extensibility seam 1: which run does the group get?
# ---------------------------------------------------------------------------


class SeatAllocator(ABC):
    """Given every legal run, pick one. This is the house's opinion about its own auditorium."""

    @abstractmethod
    def rank(self, run: SeatRun, seat_map: SeatMap, tiers: dict[str, RowTier]) -> tuple: ...

    def choose(self, seat_map: SeatMap, party: int, tiers: dict[str, RowTier]) -> SeatRun:
        best: SeatRun | None = None
        best_key: tuple | None = None
        for run in seat_map.runs_of(party):
            key = self.rank(run, seat_map, tiers)
            if best_key is None or key < best_key:
                best, best_key = run, key
        if best is None:
            raise NoContiguousBlockError(
                f"no block of {party} adjacent seats inside one aisle segment "
                f"({seat_map.free_count()} seats free)"
            )
        return best


class CentredAllocator(SeatAllocator):
    """The default cinema answer: middle of the auditorium, centred horizontally, and penalise
    runs that would strand a single orphan seat beside them."""

    def rank(self, run: SeatRun, seat_map: SeatMap, tiers: dict[str, RowTier]) -> tuple:
        row_index = seat_map.rows.index(run.row)
        row_distance = abs(row_index - (len(seat_map.rows) - 1) / 2)
        centre = (run.start_col + (run.length - 1) / 2) - (seat_map.cols - 1) / 2
        left_free, right_free = seat_map.neighbours_free(run)
        orphan_risk = self._orphans(run, seat_map, left_free, right_free)
        return (orphan_risk, round(row_distance, 3), round(abs(centre), 3), run.row, run.start_col)

    @staticmethod
    def _orphans(run: SeatRun, seat_map: SeatMap, left_free: bool, right_free: bool) -> int:
        """A gap of exactly one seat on either side is a seat nobody will ever buy."""
        count = 0
        seg_start, seg_end = seat_map.segment_of(run.start_col)
        left = run.start_col - 1
        if left_free and (left - 1 < seg_start or not seat_map.is_free(run.row, left - 1)):
            count += 1
        right = run.start_col + run.length
        if right_free and (right + 1 >= seg_end or not seat_map.is_free(run.row, right + 1)):
            count += 1
        return count


class CheapSeatsFirstAllocator(SeatAllocator):
    """Fill the front rows first — used for discount screenings, and it keeps the recliners
    available for the customers who will pay for them."""

    TIER_ORDER = {RowTier.FRONT: 0, RowTier.STANDARD: 1, RowTier.RECLINER: 2}

    def rank(self, run: SeatRun, seat_map: SeatMap, tiers: dict[str, RowTier]) -> tuple:
        return (
            self.TIER_ORDER[tiers.get(run.row, RowTier.STANDARD)],
            seat_map.rows.index(run.row),
            run.start_col,
        )


# ---------------------------------------------------------------------------
# Extensibility seam 2: pricing
# ---------------------------------------------------------------------------


class PricingStrategy(ABC):
    @abstractmethod
    def price_cents(self, show: Show, run: SeatRun, tier: RowTier) -> int: ...


class FlatPricing(PricingStrategy):
    def __init__(self, per_seat_cents: int = 1_200) -> None:
        self._per_seat = per_seat_cents

    def price_cents(self, show: Show, run: SeatRun, tier: RowTier) -> int:
        return self._per_seat * run.length


class TieredPrimeTimePricing(PricingStrategy):
    """Row tier multiplier, plus an evening surcharge. Two knobs, both things cinemas change."""

    MULTIPLIER = {RowTier.FRONT: 0.75, RowTier.STANDARD: 1.0, RowTier.RECLINER: 1.6}

    def __init__(self, base_cents: int = 1_200, prime_from: int = 17, prime_uplift: float = 0.3) -> None:
        self._base = base_cents
        self._prime_from = prime_from
        self._uplift = prime_uplift

    def price_cents(self, show: Show, run: SeatRun, tier: RowTier) -> int:
        rate = self._base * self.MULTIPLIER[tier]
        if show.starts_at.hour >= self._prime_from:
            rate *= 1 + self._uplift
        return round(rate) * run.length


# ---------------------------------------------------------------------------
# Screens and shows
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Show:
    show_id: str
    movie: Movie
    screen_id: str
    starts_at: datetime
    ends_at: datetime
    seat_map: SeatMap
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.show_id} {self.movie.title} {self.starts_at:%H:%M}-{self.ends_at:%H:%M}"


class Screen:
    """One auditorium: a fixed seat geometry and a non-overlapping timeline of shows.

    The timeline is the second scheduling problem in this file: a show occupies the screen for
    its runtime plus trailers plus the clean-down before the next audience walks in.
    """

    TRAILERS = timedelta(minutes=15)
    CLEAN_DOWN = timedelta(minutes=20)

    def __init__(self, screen_id: str, rows: Sequence[str], cols: int,
                 aisles: frozenset[int] = frozenset(), tiers: dict[str, RowTier] | None = None) -> None:
        self.screen_id = screen_id
        self.rows = tuple(rows)
        self.cols = cols
        self.aisles = aisles
        self.tiers = tiers or {row: RowTier.STANDARD for row in rows}
        self._starts: list[datetime] = []
        self._blocks: list[tuple[datetime, datetime, str]] = []

    def block_for(self, movie: Movie, starts_at: datetime) -> tuple[datetime, datetime]:
        ends = starts_at + self.TRAILERS + movie.runtime
        return starts_at, ends + self.CLEAN_DOWN

    def can_host(self, movie: Movie, starts_at: datetime) -> bool:
        start, end = self.block_for(movie, starts_at)
        idx = bisect_left(self._starts, start)
        if idx > 0 and self._blocks[idx - 1][1] > start:
            return False
        return not (idx < len(self._blocks) and self._blocks[idx][0] < end)

    def add(self, movie: Movie, starts_at: datetime, show_id: str) -> Show:
        start, block_end = self.block_for(movie, starts_at)
        if not self.can_host(movie, starts_at):
            raise ScheduleConflictError(
                f"{self.screen_id} is busy around {starts_at:%H:%M} (needs the screen until "
                f"{block_end:%H:%M})"
            )
        insort(self._starts, start)
        insort(self._blocks, (start, block_end, show_id))
        return Show(
            show_id=show_id,
            movie=movie,
            screen_id=self.screen_id,
            starts_at=starts_at,
            ends_at=start + self.TRAILERS + movie.runtime,
            seat_map=SeatMap(self.rows, self.cols, self.aisles),
        )

    def timeline(self) -> list[tuple[datetime, datetime, str]]:
        return list(self._blocks)


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Booking:
    booking_id: str
    customer: str
    show_id: str
    run: SeatRun
    price_cents: int
    state: BookingState
    expires_at: float

    def seat_ids(self) -> tuple[str, ...]:
        return self.run.seat_ids()


class CinemaService:
    """Schedule shows, allocate seats, hold and confirm.

    Locking: one lock per show. Two customers booking different showings never contend, and a
    seat map is small enough that the critical section is a handful of integer operations.
    """

    def __init__(
        self,
        allocator: SeatAllocator | None = None,
        pricing: PricingStrategy | None = None,
        hold_ttl: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._allocator = allocator or CentredAllocator()
        self._pricing = pricing or TieredPrimeTimePricing()
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._screens: dict[str, Screen] = {}
        self._shows: dict[str, Show] = {}
        self._bookings: dict[str, Booking] = {}
        self._registry_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- scheduling --------------------------------------------------------

    def add_screen(self, screen: Screen) -> Screen:
        with self._registry_lock:
            self._screens[screen.screen_id] = screen
        return screen

    def schedule(self, screen_id: str, movie: Movie, starts_at: datetime) -> Show:
        with self._registry_lock:
            screen = self._screens[screen_id]
            show = screen.add(movie, starts_at, f"show-{next(self._ids):03d}")
            self._shows[show.show_id] = show
            return show

    def showings(self, screen_id: str) -> list[str]:
        try:
            screen = self._screens[screen_id]
        except KeyError as exc:
            raise UnknownScreenError(screen_id) from exc
        return [entry[2] for entry in screen.timeline()]

    # -- booking -----------------------------------------------------------

    def hold(self, customer: str, show_id: str, party: int) -> Booking:
        self._sweep_expired()
        show = self._shows[show_id]
        tiers = self._screens[show.screen_id].tiers
        with show.lock:
            run = self._allocator.choose(show.seat_map, party, tiers)
            show.seat_map.take(run)
        booking = Booking(
            booking_id=f"bkg-{next(self._ids):04d}",
            customer=customer,
            show_id=show_id,
            run=run,
            price_cents=self._pricing.price_cents(show, run, tiers[run.row]),
            state=BookingState.HELD,
            expires_at=self._clock() + self._hold_ttl,
        )
        with self._registry_lock:
            self._bookings[booking.booking_id] = booking
        return booking

    def hold_specific(self, customer: str, show_id: str, row: str, start_col: int, party: int) -> Booking:
        """The customer clicked seats on the map instead of taking what we offered."""
        self._sweep_expired()
        show = self._shows[show_id]
        run = SeatRun(row, start_col, party)
        tiers = self._screens[show.screen_id].tiers
        with show.lock:
            show.seat_map.take(run)
        booking = Booking(
            booking_id=f"bkg-{next(self._ids):04d}",
            customer=customer,
            show_id=show_id,
            run=run,
            price_cents=self._pricing.price_cents(show, run, tiers[row]),
            state=BookingState.HELD,
            expires_at=self._clock() + self._hold_ttl,
        )
        with self._registry_lock:
            self._bookings[booking.booking_id] = booking
        return booking


    def _require_booking(self, booking_id: str) -> Booking:
        """Caller holds `_registry_lock`. A miss is a client error, not a dict miss."""
        try:
            return self._bookings[booking_id]
        except KeyError as exc:
            raise UnknownBookingError(booking_id) from exc

    def confirm(self, booking_id: str) -> Booking:
        self._sweep_expired()
        with self._registry_lock:
            booking = self._require_booking(booking_id)
            if booking.state is BookingState.EXPIRED:
                raise HoldExpiredError(f"{booking_id} expired before payment")
            if booking.state is not BookingState.HELD:
                raise InvalidTransitionError(f"{booking_id} is {booking.state.value}")
            booking.state = BookingState.CONFIRMED
            return booking

    def cancel(self, booking_id: str) -> Booking:
        with self._registry_lock:
            booking = self._require_booking(booking_id)
            if booking.state not in (BookingState.HELD, BookingState.CONFIRMED):
                raise InvalidTransitionError(f"cannot cancel a {booking.state.value} booking")
            booking.state = BookingState.CANCELLED
        self._release(booking)
        return booking

    def free_seats(self, show_id: str) -> list[str]:
        try:
            show = self._shows[show_id]
        except KeyError as exc:
            raise UnknownShowError(show_id) from exc
        return show.seat_map.free_seat_ids()

    # -- internals ---------------------------------------------------------

    def _release(self, booking: Booking) -> None:
        show = self._shows[booking.show_id]
        with show.lock:
            show.seat_map.free(booking.run)

    def _sweep_expired(self) -> list[Booking]:
        now = self._clock()
        with self._registry_lock:
            stale = [
                bk for bk in self._bookings.values()
                if bk.state is BookingState.HELD and bk.expires_at <= now
            ]
            for booking in stale:
                booking.state = BookingState.EXPIRED
        for booking in stale:
            self._release(booking)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    fake_now = [0.0]
    service = CinemaService(hold_ttl=200.0, clock=lambda: fake_now[0])
    # Rows A-E, 8 seats, aisle between seats 4 and 5. Back row reclines.
    screen1 = service.add_screen(
        Screen("S1", "ABCDE", 8, aisles=frozenset({4}),
               tiers={"A": RowTier.FRONT, "B": RowTier.FRONT, "C": RowTier.STANDARD,
                      "D": RowTier.STANDARD, "E": RowTier.RECLINER})
    )
    service.add_screen(Screen("S2", "AB", 6))

    dune = Movie("Dune Part Three", timedelta(minutes=155))
    short = Movie("Paddington 4", timedelta(minutes=95))

    evening = service.schedule("S1", dune, datetime(2026, 2, 14, 18, 0))
    print(f"scheduled {evening} on S1 (155 min + 15 trailers, screen busy until 21:10)")

    try:
        service.schedule("S1", short, datetime(2026, 2, 14, 20, 45))
    except ScheduleConflictError as exc:
        print(f"overlapping showing rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a screen cannot run two films at once")

    late = service.schedule("S1", short, datetime(2026, 2, 14, 21, 15))
    print(f"scheduled {late} once the clean-down finishes; S1 now runs {service.showings('S1')}")
    assert len(service.showings("S1")) == 2

    # Centred allocation for a group of three: middle row, middle of a segment.
    trio = service.hold("ana", evening.show_id, 3)
    service.confirm(trio.booking_id)
    print(f"party of 3 -> {trio.run} seats {list(trio.seat_ids())} for {trio.price_cents} cents")
    assert trio.run.row == "C"

    # An aisle is a hard boundary: no run of 5 exists in a 4+4 row even in an empty auditorium.
    try:
        service.hold("bo", evening.show_id, 5)
    except NoContiguousBlockError as exc:
        print(f"party of 5 cannot straddle the aisle: {exc}")
    else:  # pragma: no cover
        raise AssertionError("segments are 4 wide; a run of 5 is impossible")

    pair = service.hold("bo", evening.show_id, 2)
    service.confirm(pair.booking_id)
    print(f"party of 2 -> {pair.run} (avoids stranding a single orphan seat)")

    # Fill the auditorium by hand until only scattered singles are left.
    scattered = []
    for row in "ABDE":
        for start in (0, 2, 4, 6):
            scattered.append(service.hold_specific("filler", evening.show_id, row, start, 2))
    service.hold_specific("filler", evening.show_id, "C", 6, 1)
    free_now = service.free_seats(evening.show_id)
    print(f"auditorium nearly full: free seats {free_now}")
    assert free_now == ["C1", "C8"]

    try:
        service.hold("cy", evening.show_id, 2)
    except NoContiguousBlockError as exc:
        print(f"two seats free but not together: {exc}")
    else:  # pragma: no cover
        raise AssertionError("C1 and C8 are not adjacent")

    single = service.hold("cy", evening.show_id, 1)
    print(f"a lone moviegoer still fits: {single.run}")
    assert single.run.seat_ids() == ("C1",)

    # Cancelling gives a whole run back at once.
    service.cancel(scattered[0].booking_id)
    print(f"cancelled a filler booking; A1-A2 are free again: {service.free_seats(evening.show_id)[:3]}")
    assert "A1" in service.free_seats(evening.show_id)
    try:
        service.cancel(scattered[0].booking_id)
    except InvalidTransitionError as exc:
        print(f"double cancel rejected: {exc}")

    # Same map, different house policy.
    discount = CinemaService(allocator=CheapSeatsFirstAllocator(), pricing=FlatPricing(),
                             clock=lambda: fake_now[0])
    discount.add_screen(screen1)
    matinee = discount.schedule("S1", dune, datetime(2026, 2, 15, 11, 0))
    cheap = discount.hold("di", matinee.show_id, 3)
    print(f"CheapSeatsFirstAllocator seats the same party at {cheap.run} instead of C-row centre")
    assert cheap.run.row == "A"

    prime = TieredPrimeTimePricing()
    recliner = SeatRun("E", 0, 2)
    print(
        f"2 recliner seats: matinee {prime.price_cents(matinee, recliner, RowTier.RECLINER)} cents, "
        f"evening {prime.price_cents(evening, recliner, RowTier.RECLINER)} cents"
    )
    assert prime.price_cents(evening, recliner, RowTier.RECLINER) > prime.price_cents(
        matinee, recliner, RowTier.RECLINER
    )

    # An unpaid hold gives the seats back.
    fake_now[0] += 201.0
    expired = service._sweep_expired()
    print(f"TTL sweep expired {len(expired)} unpaid holds, returning their runs to the map")
    assert single.state is BookingState.EXPIRED and "C1" in service.free_seats(evening.show_id)
    assert trio.state is BookingState.CONFIRMED, "confirmed bookings survive the sweep"
    print("all invariants held")


if __name__ == "__main__":
    demo()
