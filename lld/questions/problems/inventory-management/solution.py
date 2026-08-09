"""Inventory Management — multi-warehouse stock levels with reservations and an audit trail.

Central abstraction: `StockLedger`, which owns per-(sku, warehouse) `StockLevel` records and the
lock that makes on-hand/reserved arithmetic atomic. Every mutation emits a `StockEvent` to an
append-only `AuditTrail`, so the current numbers are always reconstructible from history.

Patterns: Strategy (AllocationPolicy: nearest-first vs most-stock-first), Observer (ReorderMonitor
subscribes to the audit stream), Command-style reservation objects with explicit lifecycle states.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class InventoryError(Exception):
    """Base class for every inventory failure."""


class InsufficientStockError(InventoryError):
    """Raised when the requested quantity cannot be satisfied from available stock."""


class UnknownSkuError(InventoryError):
    """Raised when a sku has never been stocked in the requested warehouse."""


class ReservationStateError(InventoryError):
    """Raised on an illegal reservation transition, e.g. committing a released hold."""


# ---------------------------------------------------------------------------
# Value objects and enums
# ---------------------------------------------------------------------------


class MovementType(Enum):
    RECEIPT = "receipt"          # stock arriving from a supplier
    RESERVE = "reserve"          # on-hand moved into reserved
    RELEASE = "release"          # reserved moved back to on-hand
    COMMIT = "commit"            # reserved shipped out and gone
    ADJUSTMENT = "adjustment"    # cycle count correction, positive or negative


class ReservationState(Enum):
    HELD = "held"
    COMMITTED = "committed"
    RELEASED = "released"


@dataclass(frozen=True, slots=True)
class Warehouse:
    code: str
    region: str
    distance_rank: int  # lower is closer to the customer; a stand-in for real geo


@dataclass(frozen=True, slots=True)
class StockEvent:
    """One immutable line in the audit trail. The ledger is a projection of these."""

    seq: int
    at: float
    sku: str
    warehouse: str
    movement: MovementType
    quantity: int
    reference: str

    def render(self) -> str:
        sign = "+" if self.quantity >= 0 else ""
        return f"#{self.seq:03d} {self.sku}@{self.warehouse} {self.movement.value:<10} {sign}{self.quantity:>4}  {self.reference}"


@dataclass(slots=True)
class StockLevel:
    """On-hand and reserved for one sku in one warehouse. Never negative, never over-reserved."""

    sku: str
    warehouse: str
    on_hand: int = 0
    reserved: int = 0
    reorder_point: int = 0
    reorder_quantity: int = 0

    @property
    def available(self) -> int:
        """What a new reservation may consume. This, not on_hand, is the sellable number."""
        return self.on_hand - self.reserved

    def check_invariants(self) -> None:
        if self.on_hand < 0 or self.reserved < 0 or self.reserved > self.on_hand:
            raise InventoryError(f"invariant violated for {self.sku}@{self.warehouse}: {self}")


@dataclass(slots=True)
class Allocation:
    warehouse: str
    quantity: int


@dataclass(slots=True)
class Reservation:
    """A hold across one or more warehouses, with an explicit lifecycle."""

    reservation_id: str
    sku: str
    allocations: list[Allocation]
    state: ReservationState = ReservationState.HELD
    created_at: float = 0.0

    @property
    def quantity(self) -> int:
        return sum(a.quantity for a in self.allocations)


# ---------------------------------------------------------------------------
# Audit trail and subscribers (Observer)
# ---------------------------------------------------------------------------


class AuditSubscriber(ABC):
    """Anything that reacts to stock movements without the ledger knowing about it."""

    @abstractmethod
    def on_event(self, event: StockEvent, level: StockLevel) -> None: ...


class AuditTrail:
    """Append-only event log plus a fan-out to subscribers.

    Kept separate from the ledger so replay, export and alerting never touch stock arithmetic.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._events: list[StockEvent] = []
        self._subscribers: list[AuditSubscriber] = []
        self._seq = itertools.count(1)
        self._clock = clock

    def subscribe(self, subscriber: AuditSubscriber) -> None:
        self._subscribers.append(subscriber)

    def record(
        self, sku: str, warehouse: str, movement: MovementType, quantity: int, reference: str, level: StockLevel
    ) -> StockEvent:
        event = StockEvent(next(self._seq), self._clock(), sku, warehouse, movement, quantity, reference)
        self._events.append(event)
        # Subscribers run inline and synchronously; a slow one blocks the ledger's lock holder.
        for subscriber in self._subscribers:
            subscriber.on_event(event, level)
        return event

    def events(self, sku: str | None = None) -> list[StockEvent]:
        return [e for e in self._events if sku is None or e.sku == sku]

    def replay_on_hand(self, sku: str, warehouse: str) -> int:
        """Rebuild on-hand from history. If this disagrees with the ledger, the ledger is wrong."""
        total = 0
        for event in self._events:
            if event.sku != sku or event.warehouse != warehouse:
                continue
            if event.movement in (MovementType.RECEIPT, MovementType.ADJUSTMENT):
                total += event.quantity
            elif event.movement is MovementType.COMMIT:
                total -= event.quantity
        return total


@dataclass
class ReorderAlert:
    sku: str
    warehouse: str
    available: int
    reorder_point: int
    suggested_quantity: int


class ReorderMonitor(AuditSubscriber):
    """Watches the event stream and raises a purchase suggestion when availability drops.

    Deliberately an observer rather than a check inside the ledger: reorder policy changes far
    more often than stock arithmetic does, and it must never be able to block a movement.
    """

    def __init__(self) -> None:
        self.alerts: list[ReorderAlert] = []
        self._alerted: set[tuple[str, str]] = set()

    def on_event(self, event: StockEvent, level: StockLevel) -> None:
        key = (level.sku, level.warehouse)
        if level.reorder_point and level.available <= level.reorder_point:
            if key not in self._alerted:  # edge-triggered, not level-triggered: no alert storms
                self._alerted.add(key)
                self.alerts.append(
                    ReorderAlert(level.sku, level.warehouse, level.available, level.reorder_point, level.reorder_quantity)
                )
        elif key in self._alerted:
            self._alerted.discard(key)  # restocked; re-arm the alert


class MovementLog(AuditSubscriber):
    """Second subscriber, to prove the fan-out is real: keeps a human-readable tail."""

    def __init__(self, keep: int = 5) -> None:
        self.lines: list[str] = []
        self._keep = keep

    def on_event(self, event: StockEvent, level: StockLevel) -> None:
        self.lines.append(event.render())
        del self.lines[: -self._keep]


# ---------------------------------------------------------------------------
# Allocation policies (Strategy)
# ---------------------------------------------------------------------------


class AllocationPolicy(ABC):
    """Decides which warehouses fill an order, and in what order."""

    @abstractmethod
    def order(self, candidates: Sequence[StockLevel], warehouses: dict[str, Warehouse]) -> list[StockLevel]: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class NearestFirstPolicy(AllocationPolicy):
    """Minimise shipping distance. Fragments inventory across sites over time."""

    def order(self, candidates: Sequence[StockLevel], warehouses: dict[str, Warehouse]) -> list[StockLevel]:
        return sorted(candidates, key=lambda lvl: (warehouses[lvl.warehouse].distance_rank, lvl.warehouse))


class MostStockFirstPolicy(AllocationPolicy):
    """Drain the deepest pool first, so single-warehouse shipments stay likely."""

    def order(self, candidates: Sequence[StockLevel], warehouses: dict[str, Warehouse]) -> list[StockLevel]:
        return sorted(candidates, key=lambda lvl: (-lvl.available, lvl.warehouse))


# ---------------------------------------------------------------------------
# The ledger
# ---------------------------------------------------------------------------


class StockLedger:
    """Owns stock levels and the reservation lifecycle. The only writer of StockLevel.

    Thread safety: a single RLock serialises every read-modify-write on stock. The contended
    resource is `available`, and the classic bug is two threads both reading available == 1 and
    both reserving it. Reserve, release and commit are therefore whole-method critical sections;
    they are microseconds of arithmetic, so a coarse lock costs nothing here. Per-sku striping is
    the first optimisation if it ever does.
    """

    def __init__(
        self,
        warehouses: Iterable[Warehouse],
        policy: AllocationPolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._warehouses = {w.code: w for w in warehouses}
        self._levels: dict[tuple[str, str], StockLevel] = {}
        self._reservations: dict[str, Reservation] = {}
        self._policy: AllocationPolicy = policy or NearestFirstPolicy()
        self._clock = clock
        self.audit = AuditTrail(clock)
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    # -- configuration -----------------------------------------------------
    def stock_item(self, sku: str, warehouse: str, reorder_point: int = 0, reorder_quantity: int = 0) -> StockLevel:
        with self._lock:
            if warehouse not in self._warehouses:
                raise UnknownSkuError(f"no such warehouse {warehouse!r}")
            level = self._levels.setdefault(
                (sku, warehouse),
                StockLevel(sku, warehouse, reorder_point=reorder_point, reorder_quantity=reorder_quantity),
            )
            level.reorder_point = reorder_point or level.reorder_point
            level.reorder_quantity = reorder_quantity or level.reorder_quantity
            return level

    def set_policy(self, policy: AllocationPolicy) -> None:
        with self._lock:
            self._policy = policy

    # -- inbound -----------------------------------------------------------
    def receive(self, sku: str, warehouse: str, quantity: int, reference: str) -> StockEvent:
        if quantity <= 0:
            raise InventoryError("receipt quantity must be positive")
        with self._lock:
            level = self._require(sku, warehouse)
            level.on_hand += quantity
            level.check_invariants()
            return self.audit.record(sku, warehouse, MovementType.RECEIPT, quantity, reference, level)

    def adjust(self, sku: str, warehouse: str, delta: int, reference: str) -> StockEvent:
        """Cycle-count correction. May be negative, but may never break the reserved invariant."""
        with self._lock:
            level = self._require(sku, warehouse)
            if level.on_hand + delta < level.reserved:
                raise InsufficientStockError(
                    f"adjustment of {delta} would leave {level.on_hand + delta} on hand "
                    f"against {level.reserved} reserved"
                )
            level.on_hand += delta
            level.check_invariants()
            return self.audit.record(sku, warehouse, MovementType.ADJUSTMENT, delta, reference, level)

    # -- reservation lifecycle --------------------------------------------
    def reserve(self, sku: str, quantity: int, reference: str) -> Reservation:
        """Hold `quantity` across warehouses per the policy. All-or-nothing."""
        if quantity <= 0:
            raise InventoryError("reservation quantity must be positive")
        with self._lock:
            candidates = [lvl for (s, _), lvl in self._levels.items() if s == sku and lvl.available > 0]
            if not candidates:
                raise UnknownSkuError(f"{sku!r} is not stocked anywhere with availability")
            total = sum(lvl.available for lvl in candidates)
            if total < quantity:
                raise InsufficientStockError(f"{sku}: requested {quantity}, only {total} available")

            allocations: list[Allocation] = []
            remaining = quantity
            for level in self._policy.order(candidates, self._warehouses):
                if remaining == 0:
                    break
                take = min(level.available, remaining)
                if take == 0:
                    continue
                level.reserved += take
                level.check_invariants()
                remaining -= take
                allocations.append(Allocation(level.warehouse, take))
                self.audit.record(sku, level.warehouse, MovementType.RESERVE, take, reference, level)

            reservation = Reservation(f"RES-{next(self._ids):04d}", sku, allocations, created_at=self._clock())
            self._reservations[reservation.reservation_id] = reservation
            return reservation

    def commit(self, reservation_id: str, reference: str) -> Reservation:
        """Ship it: reserved stock leaves the building and on-hand drops."""
        with self._lock:
            reservation = self._require_reservation(reservation_id, ReservationState.HELD, "commit")
            for allocation in reservation.allocations:
                level = self._require(reservation.sku, allocation.warehouse)
                level.reserved -= allocation.quantity
                level.on_hand -= allocation.quantity
                level.check_invariants()
                self.audit.record(
                    reservation.sku, allocation.warehouse, MovementType.COMMIT, allocation.quantity, reference, level
                )
            reservation.state = ReservationState.COMMITTED
            return reservation

    def release(self, reservation_id: str, reference: str) -> Reservation:
        """Cancel: reserved stock becomes available again. On-hand never moved, so it is untouched."""
        with self._lock:
            reservation = self._require_reservation(reservation_id, ReservationState.HELD, "release")
            for allocation in reservation.allocations:
                level = self._require(reservation.sku, allocation.warehouse)
                level.reserved -= allocation.quantity
                level.check_invariants()
                self.audit.record(
                    reservation.sku, allocation.warehouse, MovementType.RELEASE, allocation.quantity, reference, level
                )
            reservation.state = ReservationState.RELEASED
            return reservation

    def expire_holds(self, older_than: float, reference: str = "hold-expiry") -> list[str]:
        """Sweep abandoned carts. Without this, a crash between reserve and commit leaks stock."""
        now = self._clock()
        with self._lock:
            stale = [
                r.reservation_id
                for r in self._reservations.values()
                if r.state is ReservationState.HELD and now - r.created_at >= older_than
            ]
            for reservation_id in stale:
                self.release(reservation_id, reference)
            return stale

    # -- queries -----------------------------------------------------------
    def available(self, sku: str, warehouse: str | None = None) -> int:
        with self._lock:
            if warehouse is not None:
                return self._require(sku, warehouse).available
            return sum(lvl.available for (s, _), lvl in self._levels.items() if s == sku)

    def on_hand(self, sku: str, warehouse: str) -> int:
        with self._lock:
            return self._require(sku, warehouse).on_hand

    def level(self, sku: str, warehouse: str) -> StockLevel:
        with self._lock:
            return self._require(sku, warehouse)

    def reservation(self, reservation_id: str) -> Reservation:
        with self._lock:
            return self._reservations[reservation_id]

    # -- internals ---------------------------------------------------------
    def _require(self, sku: str, warehouse: str) -> StockLevel:
        level = self._levels.get((sku, warehouse))
        if level is None:
            raise UnknownSkuError(f"{sku!r} is not stocked at {warehouse!r}")
        return level

    def _require_reservation(self, reservation_id: str, expected: ReservationState, action: str) -> Reservation:
        reservation = self._reservations.get(reservation_id)
        if reservation is None:
            raise ReservationStateError(f"no reservation {reservation_id!r}")
        if reservation.state is not expected:
            raise ReservationStateError(
                f"cannot {action} {reservation_id}: state is {reservation.state.value}, expected {expected.value}"
            )
        return reservation


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


WAREHOUSES = [
    Warehouse("BLR", "south", distance_rank=1),
    Warehouse("DEL", "north", distance_rank=2),
    Warehouse("MUM", "west", distance_rank=3),
]


def demo() -> None:
    clock = FakeClock()
    ledger = StockLedger(WAREHOUSES, policy=NearestFirstPolicy(), clock=clock)
    monitor, log = ReorderMonitor(), MovementLog()
    ledger.audit.subscribe(monitor)
    ledger.audit.subscribe(log)

    for code, qty in (("BLR", 5), ("DEL", 20), ("MUM", 8)):
        ledger.stock_item("KEYBOARD", code, reorder_point=4, reorder_quantity=50)
        ledger.receive("KEYBOARD", code, qty, reference=f"PO-{code}")
    print(f"stocked KEYBOARD in 3 warehouses, total available {ledger.available('KEYBOARD')}")

    # --- nearest-first spills across warehouses in distance order ---------
    res = ledger.reserve("KEYBOARD", 9, reference="ORDER-1001")
    plan = [(a.warehouse, a.quantity) for a in res.allocations]
    assert plan == [("BLR", 5), ("DEL", 4)], plan
    print(f"{res.reservation_id} nearest-first plan for 9 units: {plan}")

    # --- reserving moves availability without moving on-hand --------------
    assert ledger.on_hand("KEYBOARD", "BLR") == 5, "a hold does not ship anything"
    assert ledger.available("KEYBOARD", "BLR") == 0, "but it does make it unsellable"
    print("hold semantics: BLR on_hand=5, available=0 (reserved, not shipped)")

    # --- the other policy makes a different, equally valid plan -----------
    ledger.set_policy(MostStockFirstPolicy())
    res2 = ledger.reserve("KEYBOARD", 9, reference="ORDER-1002")
    plan2 = [(a.warehouse, a.quantity) for a in res2.allocations]
    assert plan2 == [("DEL", 9)], plan2
    print(f"{res2.reservation_id} most-stock-first plan for 9 units: {plan2}")

    # --- reorder monitor fired without the ledger knowing it exists -------
    assert any(a.warehouse == "BLR" for a in monitor.alerts), monitor.alerts
    fired = ", ".join(f"{a.warehouse}(avail {a.available} <= {a.reorder_point})" for a in monitor.alerts)
    print(f"reorder alerts raised by observer: {fired}")

    # --- commit ships; on-hand finally drops ------------------------------
    ledger.commit(res.reservation_id, reference="SHIP-1001")
    assert ledger.on_hand("KEYBOARD", "BLR") == 0, "committed stock left the warehouse"
    assert ledger.reservation(res.reservation_id).state is ReservationState.COMMITTED
    print(f"committed {res.reservation_id}: BLR on_hand now {ledger.on_hand('KEYBOARD', 'BLR')}")

    # --- edge case 1: double commit is an illegal transition --------------
    try:
        ledger.commit(res.reservation_id, reference="SHIP-1001-retry")
        raise AssertionError("committing twice should be rejected")
    except ReservationStateError as exc:
        print(f"illegal transition blocked: {exc}")

    # --- edge case 2: oversell is impossible ------------------------------
    remaining = ledger.available("KEYBOARD")
    try:
        ledger.reserve("KEYBOARD", remaining + 1, reference="ORDER-GREEDY")
        raise AssertionError("overselling should be rejected")
    except InsufficientStockError as exc:
        print(f"oversell blocked: {exc}")

    # --- edge case 3: adjustment may not strand a reservation -------------
    try:
        ledger.adjust("KEYBOARD", "DEL", -20, reference="CYCLE-COUNT")
        raise AssertionError("adjustment below reserved should be rejected")
    except InsufficientStockError as exc:
        print(f"cycle-count guard: {exc}")

    # --- edge case 4: abandoned hold is swept, stock comes back -----------
    before = ledger.available("KEYBOARD", "DEL")
    clock.advance(1800)
    expired = ledger.expire_holds(older_than=900.0)
    assert res2.reservation_id in expired, expired
    after = ledger.available("KEYBOARD", "DEL")
    assert after == before + 9, f"released hold must return 9 units, {before} -> {after}"
    print(f"expired {len(expired)} stale hold(s); DEL availability {before} -> {after}")

    # --- audit trail is the source of truth -------------------------------
    replayed = ledger.audit.replay_on_hand("KEYBOARD", "DEL")
    assert replayed == ledger.on_hand("KEYBOARD", "DEL"), f"{replayed} != {ledger.on_hand('KEYBOARD', 'DEL')}"
    print(f"replayed DEL on_hand from {len(ledger.audit.events('KEYBOARD'))} events: {replayed} (matches ledger)")
    for line in log.lines[-3:]:
        print(f"  audit {line}")

    print("all inventory invariants hold")


if __name__ == "__main__":
    demo()
