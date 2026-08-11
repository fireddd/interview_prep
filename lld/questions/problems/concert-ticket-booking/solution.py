"""
Concert Ticket Booking — an on-sale where fifty thousand people want the same two thousand seats.

Central abstractions: `WaitingRoom`, which admits a bounded number of shoppers so the seat map is
never touched by more people than it can serve, and `HoldRegistry`, an expiry heap that reclaims
abandoned seats without a timer per hold. Seat transitions are compare-and-set under a per-section
lock stripe, so the winner of a race is decided in one critical section.
Patterns: Strategy (`AdmissionPolicy`, `HoldPolicy`), State (`SeatStatus`), lock striping.
"""

from __future__ import annotations

import heapq
import itertools
import random
import threading
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class TicketingError(Exception):
    """Base class for deliberate failures during an on-sale."""


class NotAdmittedError(TicketingError):
    pass


class SeatUnavailableError(TicketingError):
    pass


class HoldExpiredError(TicketingError):
    pass


class TicketLimitError(TicketingError):
    pass


class InvalidTransitionError(TicketingError):
    pass


# ---------------------------------------------------------------------------
# Value objects and closed sets
# ---------------------------------------------------------------------------


class SeatStatus(Enum):
    FREE = "free"
    HELD = "held"
    SOLD = "sold"


@dataclass(slots=True)
class Seat:
    seat_id: str
    section: str
    row: str
    number: int
    price_cents: int
    status: SeatStatus = SeatStatus.FREE
    hold_id: str | None = None


@dataclass(frozen=True, slots=True)
class Hold:
    hold_id: str
    fan: str
    seat_ids: tuple[str, ...]
    expires_at: float
    total_cents: int


@dataclass(slots=True)
class Order:
    order_id: str
    fan: str
    seat_ids: tuple[str, ...]
    total_cents: int


# ---------------------------------------------------------------------------
# Extensibility seam 1: who gets let in
# ---------------------------------------------------------------------------


class AdmissionPolicy(ABC):
    """The waiting room's fairness rule. Every on-sale argues about this one."""

    @abstractmethod
    def select(self, queue: Sequence[str], slots: int) -> list[str]: ...


class FifoAdmission(AdmissionPolicy):
    """Reward the people who queued first. Predictable, and it rewards bots that queued at 3am."""

    def select(self, queue: Sequence[str], slots: int) -> list[str]:
        return list(queue[:slots])


class WeightedLotteryAdmission(AdmissionPolicy):
    """Draw from the head of the queue instead of taking it in order, so being 400th is not
    materially worse than being 40th. Seeded, because a lottery you cannot replay is a lottery
    you cannot defend."""

    def __init__(self, window: int = 8, seed: int = 42) -> None:
        self._window = window
        self._rng = random.Random(seed)

    def select(self, queue: Sequence[str], slots: int) -> list[str]:
        pool = list(queue[: self._window])
        self._rng.shuffle(pool)
        return pool[:slots]


# ---------------------------------------------------------------------------
# Extensibility seam 2: how long a hold lasts
# ---------------------------------------------------------------------------


class HoldPolicy(ABC):
    @abstractmethod
    def ttl_seconds(self, demand_ratio: float) -> float: ...


class FixedHoldTtl(HoldPolicy):
    def __init__(self, seconds: float = 600.0) -> None:
        self._seconds = seconds

    def ttl_seconds(self, demand_ratio: float) -> float:
        return self._seconds


class LoadAdaptiveHoldTtl(HoldPolicy):
    """Shorten the checkout window as the queue outgrows the remaining seats. Ten minutes is
    generous at 10% sold and indefensible when a hundred people wait per free seat."""

    def __init__(self, base: float = 600.0, floor: float = 120.0) -> None:
        self._base = base
        self._floor = floor

    def ttl_seconds(self, demand_ratio: float) -> float:
        return max(self._floor, self._base / (1.0 + demand_ratio))


# ---------------------------------------------------------------------------
# The waiting room
# ---------------------------------------------------------------------------


class WaitingRoom:
    """A bounded set of admitted shoppers plus an ordered queue of everyone else.

    This is the load shedder. Without it, every fan hits the seat map at once and the entire
    system's throughput is spent on failed compare-and-sets. With it, contention is capped at
    `capacity` regardless of how many people showed up.
    """

    def __init__(self, capacity: int, policy: AdmissionPolicy, session_ttl: float = 900.0) -> None:
        self._capacity = capacity
        self._policy = policy
        self._session_ttl = session_ttl
        self._queue: deque[str] = deque()
        self._admitted: dict[str, float] = {}
        self._lock = threading.Lock()

    def join(self, fan: str) -> int:
        with self._lock:
            if fan in self._admitted or fan in self._queue:
                return self.position(fan)
            self._queue.append(fan)
            return len(self._queue)

    def position(self, fan: str) -> int:
        if fan in self._admitted:
            return 0
        try:
            return list(self._queue).index(fan) + 1
        except ValueError:
            return -1

    def is_admitted(self, fan: str, now: float) -> bool:
        with self._lock:
            expiry = self._admitted.get(fan)
            return expiry is not None and expiry > now

    def admit(self, now: float) -> list[str]:
        """Expire dead sessions first, then refill the room up to capacity."""
        with self._lock:
            for fan, expiry in list(self._admitted.items()):
                if expiry <= now:
                    del self._admitted[fan]
            slots = self._capacity - len(self._admitted)
            if slots <= 0 or not self._queue:
                return []
            chosen = self._policy.select(list(self._queue), slots)
            for fan in chosen:
                self._queue.remove(fan)
                self._admitted[fan] = now + self._session_ttl
            return chosen

    def leave(self, fan: str) -> None:
        with self._lock:
            self._admitted.pop(fan, None)

    def waiting(self) -> int:
        return len(self._queue)

    def admitted(self) -> int:
        return len(self._admitted)


# ---------------------------------------------------------------------------
# Hold expiry
# ---------------------------------------------------------------------------


class HoldRegistry:
    """Live holds plus a min-heap keyed by expiry.

    One timer per hold does not survive an on-sale; a heap pops only what has actually expired,
    so a sweep costs O(k log n) for the k dead holds rather than O(n) over every live one.
    Cancelled holds are left in the heap and skipped on pop — the classic lazy-deletion trick.
    """

    def __init__(self) -> None:
        self._holds: dict[str, Hold] = {}
        self._expiry: list[tuple[float, str]] = []
        self._lock = threading.Lock()

    def add(self, hold: Hold) -> None:
        with self._lock:
            self._holds[hold.hold_id] = hold
            heapq.heappush(self._expiry, (hold.expires_at, hold.hold_id))

    def get(self, hold_id: str) -> Hold | None:
        return self._holds.get(hold_id)

    def discard(self, hold_id: str) -> Hold | None:
        with self._lock:
            return self._holds.pop(hold_id, None)

    def pop_expired(self, now: float) -> list[Hold]:
        dead: list[Hold] = []
        with self._lock:
            while self._expiry and self._expiry[0][0] <= now:
                _, hold_id = heapq.heappop(self._expiry)
                hold = self._holds.get(hold_id)
                if hold is not None and hold.expires_at <= now:
                    del self._holds[hold_id]
                    dead.append(hold)
        return dead

    def live_for(self, fan: str) -> int:
        return sum(len(hold.seat_ids) for hold in self._holds.values() if hold.fan == fan)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class TicketExchange:
    """The on-sale.

    Locking: one lock per section (a stripe), because a seat is only ever contended with other
    seats in its own section and a global seat-map lock would serialise the entire on-sale.
    Multi-section holds acquire the stripes in sorted name order, so there is no lock cycle.
    """

    TICKET_LIMIT = 4

    def __init__(
        self,
        seats: Iterable[Seat],
        clock: Callable[[], float],
        room_capacity: int = 500,
        admission: AdmissionPolicy | None = None,
        hold_policy: HoldPolicy | None = None,
        session_ttl: float = 900.0,
    ) -> None:
        self._seats: dict[str, Seat] = {seat.seat_id: seat for seat in seats}
        self._by_section: dict[str, list[Seat]] = defaultdict(list)
        for seat in self._seats.values():
            self._by_section[seat.section].append(seat)
        self._stripes = {section: threading.Lock() for section in self._by_section}
        self._clock = clock
        self._room = WaitingRoom(room_capacity, admission or FifoAdmission(), session_ttl)
        self._hold_policy = hold_policy or FixedHoldTtl()
        self._holds = HoldRegistry()
        self._orders: dict[str, Order] = {}
        self._ids = itertools.count(1)
        self._registry_lock = threading.Lock()

    # -- queue -------------------------------------------------------------

    def join_queue(self, fan: str) -> int:
        return self._room.join(fan)

    def admit_next(self) -> list[str]:
        self.sweep()
        return self._room.admit(self._clock())

    def queue_depth(self) -> int:
        return self._room.waiting()

    # -- seat map ----------------------------------------------------------

    def free_seats(self, section: str | None = None) -> list[str]:
        pool = self._by_section[section] if section else self._seats.values()
        return sorted(seat.seat_id for seat in pool if seat.status is SeatStatus.FREE)

    def demand_ratio(self) -> float:
        free = sum(1 for seat in self._seats.values() if seat.status is SeatStatus.FREE)
        return self._room.waiting() / max(1, free)

    # -- holds -------------------------------------------------------------

    def hold(self, fan: str, seat_ids: Sequence[str]) -> Hold:
        now = self._clock()
        if not self._room.is_admitted(fan, now):
            raise NotAdmittedError(f"{fan} is not in the shopping room")
        if self._holds.live_for(fan) + len(seat_ids) > self.TICKET_LIMIT:
            raise TicketLimitError(f"{fan} would exceed the {self.TICKET_LIMIT}-ticket limit")
        seats = [self._require_seat(sid) for sid in seat_ids]
        hold_id = f"hold-{next(self._ids):04d}"
        ttl = self._hold_policy.ttl_seconds(self.demand_ratio())
        sections = sorted({seat.section for seat in seats})
        for section in sections:
            self._stripes[section].acquire()
        try:
            taken = [seat.seat_id for seat in seats if seat.status is not SeatStatus.FREE]
            if taken:
                raise SeatUnavailableError(f"{', '.join(taken)} already gone")
            for seat in seats:
                seat.status = SeatStatus.HELD
                seat.hold_id = hold_id
        finally:
            for section in reversed(sections):
                self._stripes[section].release()
        hold = Hold(
            hold_id=hold_id,
            fan=fan,
            seat_ids=tuple(seat.seat_id for seat in seats),
            expires_at=now + ttl,
            total_cents=sum(seat.price_cents for seat in seats),
        )
        self._holds.add(hold)
        return hold

    def release(self, hold_id: str) -> Hold:
        hold = self._holds.discard(hold_id)
        if hold is None:
            raise InvalidTransitionError(f"{hold_id} is not a live hold")
        self._free_seats_of(hold)
        return hold

    def confirm(self, hold_id: str) -> Order:
        """Payment cleared. The hold becomes an order and the seats become unrecoverable."""
        self.sweep()
        hold = self._holds.discard(hold_id)
        if hold is None:
            raise HoldExpiredError(f"{hold_id} expired or was already used")
        sections = sorted({self._seats[sid].section for sid in hold.seat_ids})
        for section in sections:
            self._stripes[section].acquire()
        try:
            for seat_id in hold.seat_ids:
                seat = self._seats[seat_id]
                if seat.hold_id != hold_id:
                    raise InvalidTransitionError(f"{seat_id} no longer belongs to {hold_id}")
                seat.status = SeatStatus.SOLD
        finally:
            for section in reversed(sections):
                self._stripes[section].release()
        order = Order(f"ord-{next(self._ids):04d}", hold.fan, hold.seat_ids, hold.total_cents)
        with self._registry_lock:
            self._orders[order.order_id] = order
        self._room.leave(hold.fan)
        return order

    def sweep(self) -> list[Hold]:
        """Reclaim abandoned checkouts. Called on every entry point and cheap when nothing died."""
        dead = self._holds.pop_expired(self._clock())
        for hold in dead:
            self._free_seats_of(hold)
        return dead

    # -- internals ---------------------------------------------------------

    def _require_seat(self, seat_id: str) -> Seat:
        try:
            return self._seats[seat_id]
        except KeyError as exc:
            raise SeatUnavailableError(f"no such seat {seat_id}") from exc

    def _free_seats_of(self, hold: Hold) -> None:
        sections = sorted({self._seats[sid].section for sid in hold.seat_ids})
        for section in sections:
            self._stripes[section].acquire()
        try:
            for seat_id in hold.seat_ids:
                seat = self._seats[seat_id]
                if seat.hold_id == hold.hold_id and seat.status is SeatStatus.HELD:
                    seat.status = SeatStatus.FREE
                    seat.hold_id = None
        finally:
            for section in reversed(sections):
                self._stripes[section].release()


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_venue() -> list[Seat]:
    seats = []
    for section, rows, price in (("FLOOR", "AB", 24_000), ("STAND", "CD", 9_500)):
        for row in rows:
            for number in range(1, 5):
                seats.append(Seat(f"{section}-{row}{number}", section, row, number, price))
    return seats


def demo() -> None:
    fake_now = [1_000.0]
    clock = lambda: fake_now[0]  # noqa: E731 - injectable clock for a deterministic demo
    exchange = TicketExchange(
        build_venue(), clock=clock, room_capacity=2, session_ttl=500.0,
        admission=FifoAdmission(), hold_policy=LoadAdaptiveHoldTtl(base=600.0, floor=120.0),
    )
    print(f"venue: {len(exchange.free_seats())} seats, shopping room capacity 2")

    fans = ["ana", "bo", "cy", "di", "ed"]
    for fan in fans:
        print(f"  {fan} joins the queue at position {exchange.join_queue(fan)}")
    assert exchange.queue_depth() == 5

    admitted = exchange.admit_next()
    print(f"admitted {admitted}; {exchange.queue_depth()} still waiting")
    assert admitted == ["ana", "bo"]

    try:
        exchange.hold("cy", ["FLOOR-A1"])
    except NotAdmittedError as exc:
        print(f"queue is not decorative: {exc}")
    else:  # pragma: no cover
        raise AssertionError("only admitted fans may touch the seat map")

    hold = exchange.hold("ana", ["FLOOR-A1", "FLOOR-A2"])
    print(f"ana holds {list(hold.seat_ids)} for {hold.expires_at - clock():.0f}s "
          f"(TTL shortened by demand ratio {exchange.demand_ratio():.2f})")
    assert hold.expires_at - clock() < 600.0

    try:
        exchange.hold("bo", ["FLOOR-A2", "FLOOR-A3"])
    except SeatUnavailableError as exc:
        print(f"bo loses the overlap: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a held seat is not free")
    assert exchange._seats["FLOOR-A3"].status is SeatStatus.FREE, "failed hold takes nothing"

    try:
        exchange.hold("ana", ["FLOOR-B1", "FLOOR-B2", "FLOOR-B3"])
    except TicketLimitError as exc:
        print(f"bot defence: {exc}")

    # Real contention: eight threads released simultaneously onto one seat.
    arena = TicketExchange(build_venue(), clock=clock, room_capacity=8)
    for fan in (f"racer{i}" for i in range(8)):
        arena.join_queue(fan)
    arena.admit_next()
    barrier = threading.Barrier(8)
    winners: list[str] = []
    winners_lock = threading.Lock()

    def grab(fan: str) -> None:
        barrier.wait()
        try:
            arena.hold(fan, ["STAND-C1"])
        except SeatUnavailableError:
            return
        with winners_lock:
            winners.append(fan)

    threads = [threading.Thread(target=grab, args=(f"racer{i}",)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f"8 threads raced for STAND-C1: {len(winners)} winner, {8 - len(winners)} rejected")
    assert len(winners) == 1, "compare-and-set under the section stripe admits exactly one"
    assert arena._seats["STAND-C1"].status is SeatStatus.HELD

    # ana wanders off. The heap reclaims her seats and her session, and the room refills.
    fake_now[0] += 601.0
    reclaimed = exchange.sweep()
    print(f"sweep at t={fake_now[0]:.0f} reclaimed {[h.hold_id for h in reclaimed]} -> "
          f"{exchange.free_seats('FLOOR')[:4]} free again")
    assert exchange._seats["FLOOR-A1"].status is SeatStatus.FREE
    try:
        exchange.confirm(hold.hold_id)
    except HoldExpiredError as exc:
        print(f"paying for an expired hold fails loudly: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an expired hold cannot be confirmed")

    now_in = exchange.admit_next()
    print(f"expired sessions freed the room; admitted {now_in}")
    assert now_in == ["cy", "di"]

    bought = exchange.hold("cy", ["FLOOR-A1", "FLOOR-A2"])
    order = exchange.confirm(bought.hold_id)
    print(f"cy paid: {order.order_id} {list(order.seat_ids)} for {order.total_cents} cents")
    assert exchange._seats["FLOOR-A1"].status is SeatStatus.SOLD
    assert exchange._room.is_admitted("cy", clock()) is False, "checkout releases the room slot"

    fake_now[0] += 2_000.0
    exchange.sweep()
    assert exchange._seats["FLOOR-A1"].status is SeatStatus.SOLD, "sold seats never come back"
    print("sold seats survive every later sweep")

    # Same queue, different fairness rule.
    lottery = TicketExchange(build_venue(), clock=clock, room_capacity=2,
                            admission=WeightedLotteryAdmission(window=5, seed=42))
    for fan in fans:
        lottery.join_queue(fan)
    drawn = lottery.admit_next()
    print(f"WeightedLotteryAdmission drew {drawn} from the same queue FIFO answered with ['ana', 'bo']")
    assert set(drawn) <= set(fans) and len(drawn) == 2
    print("all invariants held")


if __name__ == "__main__":
    demo()
