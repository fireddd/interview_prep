"""
Restaurant Management — seating parties by fitting them onto tables that can be pushed together.

Central abstraction: `FloorPlan`, which enumerates *connected* table combinations that seat a party
and ranks them, plus `TableSchedule`, the per-table interval log. How long a party sits is a
prediction, not a fact, so `TurnTimeEstimator` is a strategy that learns from completed covers.
Patterns: Strategy (`TurnTimeEstimator`, `CombinationRanker`), Value Object (`Seating`), a
reservation state machine, and a wait-quote engine driving the walk-in waitlist.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from bisect import insort
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class RestaurantError(Exception):
    """Base class for deliberate failures in the seating domain."""


class NoTableFitsError(RestaurantError):
    pass


class SlotUnavailableError(RestaurantError):
    pass


class InvalidTransitionError(RestaurantError):
    pass


class HoldExpiredError(RestaurantError):
    pass


# ---------------------------------------------------------------------------
# Value objects and closed sets
# ---------------------------------------------------------------------------


class Zone(Enum):
    MAIN = "main"
    PATIO = "patio"
    BAR = "bar"


class ReservationState(Enum):
    HELD = "held"
    CONFIRMED = "confirmed"
    SEATED = "seated"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class Table:
    """`priority` is the house rotation order — lower tables get filled first when two
    combinations are otherwise equally good."""

    table_id: str
    seats: int
    zone: Zone
    priority: int = 0


@dataclass(frozen=True, slots=True)
class Seating:
    """A concrete way to seat a party: which tables, for which half-open window."""

    tables: tuple[str, ...]
    start: datetime
    end: datetime
    seats: int

    def waste(self, party_size: int) -> int:
        return self.seats - party_size

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{'+'.join(self.tables)} {self.start:%H:%M}-{self.end:%H:%M}"


# ---------------------------------------------------------------------------
# Per-table interval log
# ---------------------------------------------------------------------------


class TableSchedule:
    """Sorted, non-overlapping occupancy for one table.

    Kept per table rather than per floor: a combination reserves several tables, and every one
    of them has to be free for the whole window, so the primitive is "is this table free".
    """

    __slots__ = ("_slots",)

    def __init__(self) -> None:
        self._slots: list[tuple[datetime, datetime, str]] = []

    def is_free(self, start: datetime, end: datetime) -> bool:
        return all(not (start < slot_end and slot_start < end) for slot_start, slot_end, _ in self._slots)

    def occupy(self, start: datetime, end: datetime, owner: str) -> None:
        insort(self._slots, (start, end, owner))

    def release(self, owner: str) -> None:
        self._slots = [slot for slot in self._slots if slot[2] != owner]

    def resize(self, owner: str, new_end: datetime) -> datetime | None:
        """A party that lingers or leaves early moves its own end, not the next party's start.

        Shrinking is free. Growing is not: writing `new_end` in unchecked would let a lingering
        party's slot swallow the next booking's start, and this list would then claim the table
        is both free and occupied at 20:30. The end is clamped to the next slot's start and the
        applied end is returned, so a caller that asked for more can see it did not get it. The
        clamp does not evict the lingering party — it only keeps the log from lying about a
        double-booking that the floor has to resolve in person.

        Returns the end actually applied, or None if `owner` holds no slot here.
        """
        for idx, (start, _, holder) in enumerate(self._slots):
            if holder != owner:
                continue
            ceiling = min(
                (s for s, _, other in self._slots if other != owner and s >= start),
                default=None,
            )
            applied = new_end if ceiling is None else min(new_end, ceiling)
            applied = max(applied, start)  # never invert the interval
            self._slots[idx] = (start, applied, holder)
            self._slots.sort()
            return applied
        return None

    def busy_until(self, after: datetime) -> list[datetime]:
        return sorted(end for _, end, _ in self._slots if end > after)


# ---------------------------------------------------------------------------
# Extensibility seam 1: how long will they sit?
# ---------------------------------------------------------------------------


class TurnTimeEstimator(ABC):
    """Turn time drives every downstream number: how long a table is blocked, what wait we
    quote, how many covers we can book. It is a prediction, so it is a strategy."""

    @abstractmethod
    def estimate(self, party_size: int) -> timedelta: ...

    def observe(self, party_size: int, actual: timedelta) -> None:
        """Default: learn nothing. Estimators that learn override this."""


class FixedTurnTime(TurnTimeEstimator):
    """Banded by party size, the way a host stand actually works."""

    def __init__(self, bands: Sequence[tuple[int, int]] = ((2, 60), (4, 90), (6, 110), (99, 135))) -> None:
        self._bands = tuple(sorted(bands))

    def estimate(self, party_size: int) -> timedelta:
        for ceiling, minutes in self._bands:
            if party_size <= ceiling:
                return timedelta(minutes=minutes)
        return timedelta(minutes=self._bands[-1][1])


class AdaptiveTurnTime(TurnTimeEstimator):
    """Exponentially weighted mean of observed covers, falling back to a seed estimator until
    a party size has been seen. Friday's slow tables become Saturday's honest quotes."""

    def __init__(self, seed: TurnTimeEstimator | None = None, alpha: float = 0.4) -> None:
        self._seed = seed or FixedTurnTime()
        self._alpha = alpha
        self._mean_minutes: dict[int, float] = {}

    def estimate(self, party_size: int) -> timedelta:
        if party_size in self._mean_minutes:
            return timedelta(minutes=round(self._mean_minutes[party_size]))
        return self._seed.estimate(party_size)

    def observe(self, party_size: int, actual: timedelta) -> None:
        minutes = actual.total_seconds() / 60.0
        previous = self._mean_minutes.get(party_size, self._seed.estimate(party_size).total_seconds() / 60.0)
        self._mean_minutes[party_size] = self._alpha * minutes + (1 - self._alpha) * previous


# ---------------------------------------------------------------------------
# Extensibility seam 2: which of the feasible combinations do we use?
# ---------------------------------------------------------------------------


class CombinationRanker(ABC):
    """Several table sets can seat a party. Which one you pick is a floor-management opinion."""

    @abstractmethod
    def sort_key(self, tables: Sequence[Table], party_size: int) -> tuple: ...


class LeastWastedSeats(CombinationRanker):
    """Protect large tables: minimise empty seats, then table count, then house rotation."""

    def sort_key(self, tables: Sequence[Table], party_size: int) -> tuple:
        seats = sum(table.seats for table in tables)
        return (
            seats - party_size,
            len(tables),
            sum(table.priority for table in tables),
            tuple(t.table_id for t in tables),
        )


class PreferZoneThenFewestTables(CombinationRanker):
    """Fill the patio first (it turns faster and guests ask for it), avoid pushing tables
    together when a single table will do."""

    def __init__(self, preferred: Zone = Zone.PATIO) -> None:
        self._preferred = preferred

    def sort_key(self, tables: Sequence[Table], party_size: int) -> tuple:
        seats = sum(table.seats for table in tables)
        off_zone = 0 if all(table.zone is self._preferred for table in tables) else 1
        return (off_zone, len(tables), seats - party_size, tuple(t.table_id for t in tables))


# ---------------------------------------------------------------------------
# The floor
# ---------------------------------------------------------------------------


class FloorPlan:
    """Tables, which tables can be pushed together, and the fitting search.

    A combination is legal only if the tables are in the same zone and form a connected
    subgraph of the adjacency map — you cannot seat a party of eight across the room.
    """

    MAX_TABLES_PER_PARTY = 3

    def __init__(self, tables: Iterable[Table], adjacency: dict[str, set[str]] | None = None) -> None:
        self._tables: dict[str, Table] = {table.table_id: table for table in tables}
        self._adjacent: dict[str, set[str]] = {tid: set() for tid in self._tables}
        for left, rights in (adjacency or {}).items():
            for right in rights:
                self._adjacent[left].add(right)
                self._adjacent[right].add(left)
        self.schedules: dict[str, TableSchedule] = {tid: TableSchedule() for tid in self._tables}

    def table(self, table_id: str) -> Table:
        return self._tables[table_id]

    def _connected(self, combo: Sequence[Table]) -> bool:
        if len(combo) == 1:
            return True
        ids = {table.table_id for table in combo}
        seen = {combo[0].table_id}
        stack = [combo[0].table_id]
        while stack:
            current = stack.pop()
            for neighbour in self._adjacent[current] & ids:
                if neighbour not in seen:
                    seen.add(neighbour)
                    stack.append(neighbour)
        return seen == ids

    def candidate_combos(self, party_size: int, ranker: CombinationRanker) -> list[tuple[Table, ...]]:
        """Every connected, same-zone, sufficient combination, best first.

        Brute force over combinations up to `MAX_TABLES_PER_PARTY`. A dining room has tens of
        tables, so C(n, 3) is a few thousand tuples in the worst case and the cap is what keeps
        it bounded; a larger floor would pre-index combos per zone at startup.
        """
        found: list[tuple[Table, ...]] = []
        tables = list(self._tables.values())
        for size in range(1, self.MAX_TABLES_PER_PARTY + 1):
            for combo in itertools.combinations(tables, size):
                if sum(table.seats for table in combo) < party_size:
                    continue
                if len({table.zone for table in combo}) > 1:
                    continue
                if not self._connected(combo):
                    continue
                found.append(combo)
        found.sort(key=lambda combo: ranker.sort_key(combo, party_size))
        return found

    def free_combo(
        self, party_size: int, start: datetime, end: datetime, ranker: CombinationRanker
    ) -> tuple[Table, ...] | None:
        for combo in self.candidate_combos(party_size, ranker):
            if all(self.schedules[table.table_id].is_free(start, end) for table in combo):
                return combo
        return None


# ---------------------------------------------------------------------------
# Reservations and the waitlist
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Reservation:
    reservation_id: str
    guest: str
    party_size: int
    seating: Seating
    state: ReservationState
    expires_at: float
    seated_at: datetime | None = None


@dataclass(slots=True)
class WalkIn:
    guest: str
    party_size: int
    arrived_at: datetime
    quoted_wait: timedelta


class Waitlist:
    """FIFO by arrival. Quoting is what makes it useful; seating order stays honest."""

    def __init__(self) -> None:
        self._queue: deque[WalkIn] = deque()

    def __len__(self) -> int:
        return len(self._queue)

    def add(self, walk_in: WalkIn) -> int:
        self._queue.append(walk_in)
        return len(self._queue)

    def peek(self) -> WalkIn | None:
        return self._queue[0] if self._queue else None

    def pop(self) -> WalkIn:
        return self._queue.popleft()


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class SeatingService:
    """Reserve, seat, complete, quote waits, run the walk-in list.

    Locking: one `_floor_lock` for the whole floor plan, deliberately. A combination spans
    several tables, so per-table locks would need ordered multi-acquire for every booking, and
    a dining room does maybe one seating decision per second — the coarse lock is the right
    trade here and it is the reason this design does not need lock ordering at all.
    """

    CLEAN_DOWN = timedelta(minutes=10)

    def __init__(
        self,
        floor: FloorPlan,
        estimator: TurnTimeEstimator | None = None,
        ranker: CombinationRanker | None = None,
        hold_ttl: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._floor = floor
        self._estimator = estimator or FixedTurnTime()
        self._ranker = ranker or LeastWastedSeats()
        self._hold_ttl = hold_ttl
        self._clock = clock
        self._reservations: dict[str, Reservation] = {}
        self._waitlist = Waitlist()
        self._floor_lock = threading.RLock()
        self._ids = itertools.count(1)

    # -- planning ----------------------------------------------------------

    def window_for(self, party_size: int, start: datetime) -> tuple[datetime, datetime]:
        return start, start + self._estimator.estimate(party_size) + self.CLEAN_DOWN

    def hold(self, guest: str, party_size: int, start: datetime) -> Reservation:
        self._sweep_expired()
        window_start, window_end = self.window_for(party_size, start)
        with self._floor_lock:
            if not self._floor.candidate_combos(party_size, self._ranker):
                raise NoTableFitsError(f"party of {party_size} does not fit any legal combination")
            combo = self._floor.free_combo(party_size, window_start, window_end, self._ranker)
            if combo is None:
                raise SlotUnavailableError(
                    f"no combination free for {party_size} at {start:%H:%M}"
                )
            reservation = Reservation(
                reservation_id=f"res-{next(self._ids):03d}",
                guest=guest,
                party_size=party_size,
                seating=Seating(
                    tables=tuple(table.table_id for table in combo),
                    start=window_start,
                    end=window_end,
                    seats=sum(table.seats for table in combo),
                ),
                state=ReservationState.HELD,
                expires_at=self._clock() + self._hold_ttl,
            )
            for table in combo:
                self._floor.schedules[table.table_id].occupy(
                    window_start, window_end, reservation.reservation_id
                )
            self._reservations[reservation.reservation_id] = reservation
            return reservation

    def confirm(self, reservation_id: str) -> Reservation:
        self._sweep_expired()
        with self._floor_lock:
            res = self._reservations[reservation_id]
            if res.state is ReservationState.EXPIRED:
                raise HoldExpiredError(f"{reservation_id} expired before the guest confirmed")
            self._require(res, ReservationState.HELD)
            res.state = ReservationState.CONFIRMED
            return res

    def cancel(self, reservation_id: str) -> Reservation:
        with self._floor_lock:
            res = self._reservations[reservation_id]
            if res.state not in (ReservationState.HELD, ReservationState.CONFIRMED):
                raise InvalidTransitionError(f"cannot cancel a {res.state.value} reservation")
            res.state = ReservationState.CANCELLED
            self._free(res)
            return res

    # -- service -----------------------------------------------------------

    def seat(self, reservation_id: str, now: datetime) -> Reservation:
        with self._floor_lock:
            res = self._reservations[reservation_id]
            self._require(res, ReservationState.CONFIRMED)
            res.state = ReservationState.SEATED
            res.seated_at = now
            return res

    def complete(self, reservation_id: str, now: datetime) -> timedelta:
        """Closing a cover is where the estimator learns and where the table comes back early."""
        with self._floor_lock:
            res = self._reservations[reservation_id]
            self._require(res, ReservationState.SEATED)
            actual = now - (res.seated_at or res.seating.start)
            res.state = ReservationState.COMPLETED
            new_end = now + self.CLEAN_DOWN
            applied = [
                self._floor.schedules[table_id].resize(res.reservation_id, new_end)
                for table_id in res.seating.tables
            ]
            # A table whose next booking starts sooner clamps the resize. Record what the
            # schedules actually accepted, so the reservation and the floor agree.
            settled = max((end for end in applied if end is not None), default=new_end)
            res.seating = Seating(res.seating.tables, res.seating.start, settled, res.seating.seats)
        self._estimator.observe(res.party_size, actual)
        return actual

    # -- walk-ins ----------------------------------------------------------

    def quote_wait(self, party_size: int, now: datetime) -> timedelta:
        """Earliest instant a legal combination is free for the whole predicted turn.

        Candidate instants are `now` plus every moment a relevant table frees up — the only
        times the answer can change.
        """
        duration = self._estimator.estimate(party_size) + self.CLEAN_DOWN
        with self._floor_lock:
            combos = self._floor.candidate_combos(party_size, self._ranker)
            if not combos:
                raise NoTableFitsError(f"party of {party_size} does not fit any legal combination")
            instants = {now}
            for combo in combos:
                for table in combo:
                    instants.update(self._floor.schedules[table.table_id].busy_until(now))
            for instant in sorted(instants):
                if self._floor.free_combo(party_size, instant, instant + duration, self._ranker):
                    return instant - now
        raise SlotUnavailableError(f"no combination frees up for a party of {party_size}")

    def join_waitlist(self, guest: str, party_size: int, now: datetime) -> WalkIn:
        walk_in = WalkIn(guest, party_size, now, self.quote_wait(party_size, now))
        self._waitlist.add(walk_in)
        return walk_in

    def seat_next_walk_in(self, now: datetime) -> Reservation | None:
        """Front of the queue only: seating the second party first is how restaurants get
        one-star reviews, so a party that cannot be seated blocks the line by design."""
        head = self._waitlist.peek()
        if head is None:
            return None
        window_start, window_end = self.window_for(head.party_size, now)
        with self._floor_lock:
            if self._floor.free_combo(head.party_size, window_start, window_end, self._ranker) is None:
                return None
        self._waitlist.pop()
        reservation = self.hold(head.guest, head.party_size, now)
        self.confirm(reservation.reservation_id)
        return self.seat(reservation.reservation_id, now)

    def waitlist_depth(self) -> int:
        return len(self._waitlist)

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _require(res: Reservation, expected: ReservationState) -> None:
        if res.state is not expected:
            raise InvalidTransitionError(
                f"{res.reservation_id} is {res.state.value}, expected {expected.value}"
            )

    def _free(self, res: Reservation) -> None:
        for table_id in res.seating.tables:
            self._floor.schedules[table_id].release(res.reservation_id)

    def _sweep_expired(self) -> list[Reservation]:
        now = self._clock()
        with self._floor_lock:
            stale = [
                res
                for res in self._reservations.values()
                if res.state is ReservationState.HELD and res.expires_at <= now
            ]
            for res in stale:
                res.state = ReservationState.EXPIRED
                self._free(res)
        return stale


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_floor() -> FloorPlan:
    tables = [
        Table("T1", 2, Zone.MAIN, priority=0),
        Table("T2", 2, Zone.MAIN, priority=0),
        Table("T3", 4, Zone.MAIN, priority=0),
        Table("T4", 4, Zone.MAIN, priority=0),
        Table("P1", 2, Zone.PATIO, priority=1),
        Table("P2", 4, Zone.PATIO, priority=1),
        Table("B1", 2, Zone.BAR, priority=2),
    ]
    adjacency = {"T1": {"T2"}, "T2": {"T3"}, "T3": {"T4"}, "P1": {"P2"}}
    return FloorPlan(tables, adjacency)


def demo() -> None:
    fake_now = [0.0]
    service = SeatingService(build_floor(), estimator=AdaptiveTurnTime(),
                             hold_ttl=90.0, clock=lambda: fake_now[0])
    at = lambda h, m: datetime(2026, 5, 8, h, m)  # noqa: E731 - terse demo helper

    two_top = service.hold("ana", 2, at(19, 0))
    service.confirm(two_top.reservation_id)
    print(f"party of 2 at 19:00 -> {two_top.seating} (a 2-top, not half a 4-top)")
    assert two_top.seating.tables == ("T1",)

    # Six does not fit on any single table: T2 and T3 are adjacent and in the same zone.
    six = service.hold("bo", 6, at(19, 0))
    service.confirm(six.reservation_id)
    print(f"party of 6 at 19:00 -> {six.seating} seats={six.seating.seats} (2-top pushed onto a 4-top)")
    assert six.seating.tables == ("T2", "T3")

    # A second six goes to the patio pair; T1+P1 would seat four but crosses zones.
    six_b = service.hold("cy", 6, at(19, 0))
    service.confirm(six_b.reservation_id)
    print(f"second party of 6 -> {six_b.seating} (patio pair; the main-room pair is committed)")
    assert six_b.seating.tables == ("P1", "P2")

    four = service.hold("di", 4, at(19, 0))
    service.confirm(four.reservation_id)
    print(f"party of 4 at 19:00 -> {four.seating} (exact fit beats pushing two 2-tops together)")
    assert four.seating.tables == ("T4",)

    try:
        service.hold("ed", 12, at(19, 0))
    except NoTableFitsError as exc:
        print(f"party of 12 refused outright: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the largest legal combination in this room seats ten")

    # A third party of six at the same time has nowhere to go: quote the wait instead.
    six_pm_wait = service.quote_wait(6, at(19, 0))
    print(f"walk-in party of 6 at 19:00 quoted {int(six_pm_wait.total_seconds() // 60)} min")
    assert six_pm_wait == timedelta(minutes=120)
    waiting = service.join_waitlist("fi", 6, at(19, 0))
    print(f"{waiting.guest} joined the waitlist, depth={service.waitlist_depth()}")

    try:
        service.hold("gu", 6, at(19, 30))
    except SlotUnavailableError as exc:
        print(f"overlapping 6-top reservation rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("every six-seat combination is committed at 19:30")

    # The six-top leaves early; the table (and the estimator) both learn from it.
    service.seat(six.reservation_id, at(19, 5))
    actual = service.complete(six.reservation_id, at(20, 5))
    print(f"party of 6 sat {int(actual.total_seconds() // 60)} min against a 110 min estimate")
    assert service._estimator.estimate(6) < timedelta(minutes=110)

    seated = service.seat_next_walk_in(at(20, 20))
    assert seated is not None
    print(f"waitlist promoted {seated.guest} onto {seated.seating}, well before the 21:00 quote")
    assert seated.seating.tables == ("T2", "T3") and service.waitlist_depth() == 0

    # Swapping the ranker changes the floor's opinion without touching the search.
    patio_first = SeatingService(build_floor(), ranker=PreferZoneThenFewestTables(),
                                 clock=lambda: fake_now[0])
    pref = patio_first.hold("hu", 2, at(19, 0))
    print(f"PreferZoneThenFewestTables sends the 2-top to {pref.seating.tables[0]}, LeastWastedSeats said T1")
    assert pref.seating.tables == ("P1",)

    # Cancelling gives the slot straight back.
    service.cancel(two_top.reservation_id)
    reclaimed = service.hold("io", 2, at(19, 0))
    print(f"after cancelling ana, {reclaimed.reservation_id} takes {reclaimed.seating.tables[0]} at 19:00")
    assert reclaimed.seating.tables == ("T1",)
    try:
        service.cancel(two_top.reservation_id)
    except InvalidTransitionError as exc:
        print(f"double cancel rejected: {exc}")

    # An unconfirmed hold does not squat on the floor.
    fake_now[0] += 91.0
    expired = service._sweep_expired()
    print(f"TTL sweep released {[res.reservation_id for res in expired]}")
    assert [res.reservation_id for res in expired] == [reclaimed.reservation_id]
    assert service._floor.schedules["T1"].is_free(at(19, 0), at(20, 0))
    print("all invariants held")


if __name__ == "__main__":
    demo()
