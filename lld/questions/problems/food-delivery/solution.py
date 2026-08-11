"""Food Delivery (Swiggy) — a three-sided marketplace: customer, restaurant, courier.

Central abstraction: `Order`, which advances through two loosely-coupled clocks — the kitchen's
preparation timeline and the courier's pickup/dropoff timeline — that must be joined at the
handover. Patterns: Strategy for `CourierAssigner` (single vs batched) and `EtaEstimator`,
State machine for the order lifecycle, Observer for customer-facing tracking updates.
"""

from __future__ import annotations

import itertools
import math
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Protocol

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class DeliveryError(Exception):
    """Base class for failures raised by this module."""


class IllegalOrderTransitionError(DeliveryError):
    """An order state transition the lifecycle forbids."""


class NoCourierAvailableError(DeliveryError):
    """No courier could be assigned to the order."""


class RestaurantClosedError(DeliveryError):
    """Order placed against a restaurant that is not accepting orders."""


class ItemUnavailableError(DeliveryError):
    """A requested menu item is not on the restaurant's menu."""


# ---------------------------------------------------------------------------
# Geo + value objects
# ---------------------------------------------------------------------------

_KM_PER_DEGREE = 111.0


@dataclass(frozen=True, slots=True)
class Location:
    lat: float
    lng: float

    def distance_km(self, other: Location) -> float:
        dx = (self.lng - other.lng) * math.cos(math.radians((self.lat + other.lat) / 2))
        return math.hypot(dx, self.lat - other.lat) * _KM_PER_DEGREE


@dataclass(frozen=True, slots=True)
class MenuItem:
    item_id: str
    name: str
    price: float
    prep_minutes: int


@dataclass(frozen=True, slots=True)
class OrderLine:
    item: MenuItem
    quantity: int

    @property
    def subtotal(self) -> float:
        return round(self.item.price * self.quantity, 2)


# ---------------------------------------------------------------------------
# Side one: the restaurant
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Restaurant:
    """Supply side one. `kitchen_load` is the number of orders currently in the queue; it is what
    makes prep time a function of the moment rather than a constant on the menu item."""

    restaurant_id: str
    name: str
    location: Location
    menu: dict[str, MenuItem] = field(default_factory=dict)
    accepting_orders: bool = True
    kitchen_load: int = 0
    parallel_stations: int = 3

    def add_item(self, item: MenuItem) -> None:
        self.menu[item.item_id] = item

    def line_for(self, item_id: str, quantity: int) -> OrderLine:
        if item_id not in self.menu:
            raise ItemUnavailableError(f"{item_id} is not on {self.name}'s menu")
        return OrderLine(self.menu[item_id], quantity)

    def prep_minutes(self, lines: Iterable[OrderLine]) -> float:
        """Slowest dish sets the floor; queue depth beyond the station count adds backlog."""
        base = max((line.item.prep_minutes for line in lines), default=0)
        backlog = max(0, self.kitchen_load - self.parallel_stations) * 2.0
        return base + backlog


# ---------------------------------------------------------------------------
# Side two: the courier
# ---------------------------------------------------------------------------


class CourierStatus(Enum):
    OFFLINE = "OFFLINE"
    IDLE = "IDLE"
    DELIVERING = "DELIVERING"


@dataclass(slots=True)
class Courier:
    courier_id: str
    name: str
    location: Location
    status: CourierStatus = CourierStatus.OFFLINE
    capacity: int = 2
    active_orders: list[str] = field(default_factory=list)
    speed_kmph: float = 20.0

    @property
    def has_room(self) -> bool:
        return len(self.active_orders) < self.capacity

    def travel_minutes(self, a: Location, b: Location) -> float:
        return a.distance_km(b) / self.speed_kmph * 60.0


# ---------------------------------------------------------------------------
# Side three: the order and its lifecycle
# ---------------------------------------------------------------------------


class OrderState(Enum):
    PLACED = "PLACED"
    CONFIRMED = "CONFIRMED"
    PREPARING = "PREPARING"
    READY = "READY"
    PICKED_UP = "PICKED_UP"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


# The lifecycle as data. Note that a courier can be assigned at any point up to READY, which is
# why assignment is not itself a state — it is an orthogonal fact about the order.
_LEGAL: dict[OrderState, frozenset[OrderState]] = {
    OrderState.PLACED: frozenset({OrderState.CONFIRMED, OrderState.CANCELLED}),
    OrderState.CONFIRMED: frozenset({OrderState.PREPARING, OrderState.CANCELLED}),
    OrderState.PREPARING: frozenset({OrderState.READY, OrderState.CANCELLED}),
    OrderState.READY: frozenset({OrderState.PICKED_UP}),
    OrderState.PICKED_UP: frozenset({OrderState.DELIVERED}),
    OrderState.DELIVERED: frozenset(),
    OrderState.CANCELLED: frozenset(),
}


@dataclass(slots=True)
class Order:
    order_id: str
    customer_id: str
    restaurant: Restaurant
    lines: list[OrderLine]
    deliver_to: Location
    placed_at: float
    state: OrderState = OrderState.PLACED
    courier: Courier | None = None
    promised_eta_minutes: float | None = None
    delivered_at: float | None = None
    cancel_reason: str | None = None

    @property
    def total(self) -> float:
        return round(sum(line.subtotal for line in self.lines), 2)

    def can_transition(self, target: OrderState) -> bool:
        return target in _LEGAL[self.state]

    def transition_to(self, target: OrderState) -> None:
        if target not in _LEGAL[self.state]:
            raise IllegalOrderTransitionError(
                f"order {self.order_id}: {self.state.value} -> {target.value} is not allowed"
            )
        self.state = target


# ---------------------------------------------------------------------------
# Strategy seam 1: ETA estimation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EtaBreakdown:
    """Split so the customer app can show 'preparing' and 'on the way' separately, and so a
    late delivery can be blamed on the right side of the marketplace."""

    prep_minutes: float
    pickup_minutes: float
    delivery_minutes: float

    @property
    def total_minutes(self) -> float:
        # The courier rides to the restaurant while the kitchen cooks: those overlap.
        return round(max(self.prep_minutes, self.pickup_minutes) + self.delivery_minutes, 1)


class EtaEstimator(ABC):
    """The number the customer judges you on. Swapped out constantly as ML models land."""

    @abstractmethod
    def estimate(self, order: Order, courier: Courier | None) -> EtaBreakdown: ...


class DistanceBasedEta(EtaEstimator):
    """Deterministic baseline: kitchen time from the menu, travel from straight-line distance."""

    def __init__(
        self, default_speed_kmph: float = 20.0, unassigned_pickup_minutes: float = 5.0
    ) -> None:
        self.default_speed_kmph = default_speed_kmph
        # Confirmation happens before assignment, so we need a fleet-average stand-in.
        self.unassigned_pickup_minutes = unassigned_pickup_minutes

    def estimate(self, order: Order, courier: Courier | None) -> EtaBreakdown:
        prep = order.restaurant.prep_minutes(order.lines)
        kitchen, home = order.restaurant.location, order.deliver_to
        if courier is None:
            pickup = self.unassigned_pickup_minutes
            drop = kitchen.distance_km(home) / self.default_speed_kmph * 60.0
        else:
            pickup = courier.travel_minutes(courier.location, kitchen)
            drop = courier.travel_minutes(kitchen, home)
        return EtaBreakdown(round(prep, 1), round(pickup, 1), round(drop, 1))


class BufferedEta(EtaEstimator):
    """Decorates any estimator with a padding factor plus a flat buffer. Under-promising is the
    cheapest customer-satisfaction lever in the business, so it is a first-class policy."""

    def __init__(self, inner: EtaEstimator, factor: float = 1.15, flat_minutes: float = 3.0) -> None:
        self._inner = inner
        self.factor = factor
        self.flat_minutes = flat_minutes

    def estimate(self, order: Order, courier: Courier | None) -> EtaBreakdown:
        base = self._inner.estimate(order, courier)
        return EtaBreakdown(
            round(base.prep_minutes * self.factor + self.flat_minutes, 1),
            round(base.pickup_minutes * self.factor, 1),
            round(base.delivery_minutes * self.factor, 1),
        )


# ---------------------------------------------------------------------------
# Strategy seam 2: courier assignment
# ---------------------------------------------------------------------------


class CourierAssigner(ABC):
    """How supply meets demand. The batching variant is the interesting one and the reason this
    is an interface: batching changes economics, not correctness, so it must be swappable."""

    @abstractmethod
    def assign(self, order: Order, couriers: Iterable[Courier]) -> Courier | None: ...


class NearestIdleAssigner(CourierAssigner):
    """One order per courier. Fastest per-order delivery, worst cost per order."""

    def assign(self, order: Order, couriers: Iterable[Courier]) -> Courier | None:
        idle = [c for c in couriers if c.status is CourierStatus.IDLE and not c.active_orders]
        return min(
            idle, key=lambda c: c.location.distance_km(order.restaurant.location), default=None
        )


class BatchingAssigner(CourierAssigner):
    """Prefer a courier already carrying an order whose restaurant is close to this one and whose
    dropoff is roughly on the way — the classic detour-bounded batching heuristic. Falls back to
    the nearest idle courier when no batch is cheap enough."""

    def __init__(
        self,
        orders_by_id: dict[str, Order],
        max_detour_km: float = 1.5,
        fallback: CourierAssigner | None = None,
    ) -> None:
        self._orders = orders_by_id
        self.max_detour_km = max_detour_km
        self._fallback = fallback or NearestIdleAssigner()

    def _detour_km(self, courier: Courier, order: Order) -> float:
        """Extra kilometres this order adds to the courier's current route."""
        existing = [self._orders[oid] for oid in courier.active_orders]
        if not existing:
            return math.inf
        current = existing[-1]
        direct = current.restaurant.location.distance_km(current.deliver_to)
        via = (
            current.restaurant.location.distance_km(order.restaurant.location)
            + order.restaurant.location.distance_km(order.deliver_to)
            + order.deliver_to.distance_km(current.deliver_to)
        )
        return via - direct

    def assign(self, order: Order, couriers: Iterable[Courier]) -> Courier | None:
        pool = list(couriers)
        batchable = [
            c
            for c in pool
            if c.status is CourierStatus.DELIVERING
            and c.has_room
            and self._detour_km(c, order) <= self.max_detour_km
        ]
        if batchable:
            return min(batchable, key=lambda c: self._detour_km(c, order))
        return self._fallback.assign(order, pool)


# ---------------------------------------------------------------------------
# Observer seam: order tracking
# ---------------------------------------------------------------------------


class OrderObserver(Protocol):
    def on_order_event(self, order: Order, event: str) -> None: ...


class TrackingFeed:
    """What the customer sees in the app. One line per meaningful transition."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def on_order_event(self, order: Order, event: str) -> None:
        self.lines.append(f"{order.order_id}: {event}")


class RestaurantDashboard:
    """Second observer: the tablet in the kitchen. Only cares about the prep window, and keeps
    `kitchen_load` honest so the ETA estimator sees real queue depth."""

    def __init__(self) -> None:
        self.tickets: list[str] = []

    def on_order_event(self, order: Order, event: str) -> None:
        if event == "CONFIRMED":
            order.restaurant.kitchen_load += 1
            self.tickets.append(f"FIRE {order.order_id}")
        elif event in {"PICKED_UP", "CANCELLED"}:
            order.restaurant.kitchen_load = max(0, order.restaurant.kitchen_load - 1)


# ---------------------------------------------------------------------------
# The service
# ---------------------------------------------------------------------------


class DeliveryService:
    """Joins the three sides. Holds the only mutable registry of couriers and orders, so it owns
    the lock: assignment mutates courier capacity and order state together and must be atomic."""

    def __init__(
        self,
        assigner: CourierAssigner,
        eta: EtaEstimator,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._assigner = assigner
        self._eta = eta
        self._clock = clock
        self._couriers: dict[str, Courier] = {}
        self._orders: dict[str, Order] = {}
        self._observers: list[OrderObserver] = []
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    @property
    def orders(self) -> dict[str, Order]:
        return self._orders

    def subscribe(self, observer: OrderObserver) -> None:
        self._observers.append(observer)

    def register_courier(self, courier: Courier) -> None:
        with self._lock:
            courier.status = CourierStatus.IDLE
            self._couriers[courier.courier_id] = courier

    def set_assigner(self, assigner: CourierAssigner) -> None:
        self._assigner = assigner

    def place_order(
        self, customer_id: str, restaurant: Restaurant, cart: list[tuple[str, int]], to: Location
    ) -> Order:
        if not restaurant.accepting_orders:
            raise RestaurantClosedError(f"{restaurant.name} is not accepting orders")
        lines = [restaurant.line_for(item_id, qty) for item_id, qty in cart]
        with self._lock:
            order = Order(
                order_id=f"ord-{next(self._ids)}",
                customer_id=customer_id,
                restaurant=restaurant,
                lines=lines,
                deliver_to=to,
                placed_at=self._clock(),
            )
            self._orders[order.order_id] = order
        self._emit(order, "PLACED")
        return order

    def confirm(self, order: Order) -> EtaBreakdown:
        """Restaurant accepts. The promise made here is the number we are judged against."""
        order.transition_to(OrderState.CONFIRMED)
        self._emit(order, "CONFIRMED")  # dashboard bumps kitchen_load before we estimate
        breakdown = self._eta.estimate(order, order.courier)
        order.promised_eta_minutes = breakdown.total_minutes
        return breakdown

    def assign_courier(self, order: Order) -> Courier:
        with self._lock:
            courier = self._assigner.assign(order, self._couriers.values())
            if courier is None:
                raise NoCourierAvailableError(f"no courier for {order.order_id}")
            courier.active_orders.append(order.order_id)
            courier.status = CourierStatus.DELIVERING
            order.courier = courier
        self._emit(order, "ASSIGNED")
        return courier

    def start_preparing(self, order: Order) -> None:
        order.transition_to(OrderState.PREPARING)
        self._emit(order, "PREPARING")

    def mark_ready(self, order: Order) -> None:
        order.transition_to(OrderState.READY)
        self._emit(order, "READY")

    def pick_up(self, order: Order) -> None:
        # State legality first, so an out-of-order call reports the real problem.
        if order.can_transition(OrderState.PICKED_UP) and order.courier is None:
            raise NoCourierAvailableError(f"{order.order_id} has no courier to pick it up")
        order.transition_to(OrderState.PICKED_UP)
        order.courier.location = order.restaurant.location
        self._emit(order, "PICKED_UP")

    def deliver(self, order: Order) -> float:
        """Returns minutes elapsed since placement, for comparison against the promise."""
        order.transition_to(OrderState.DELIVERED)
        order.delivered_at = self._clock()
        with self._lock:
            courier = order.courier
            if courier is not None:
                courier.active_orders.remove(order.order_id)
                courier.location = order.deliver_to
                if not courier.active_orders:
                    courier.status = CourierStatus.IDLE
        self._emit(order, "DELIVERED")
        return round(((order.delivered_at or 0.0) - order.placed_at) / 60.0, 1)

    def cancel(self, order: Order, reason: str) -> None:
        order.transition_to(OrderState.CANCELLED)
        order.cancel_reason = reason
        with self._lock:
            courier = order.courier
            if courier is not None:
                courier.active_orders.remove(order.order_id)
                if not courier.active_orders:
                    courier.status = CourierStatus.IDLE
                order.courier = None
        self._emit(order, "CANCELLED")

    def _emit(self, order: Order, event: str) -> None:
        for observer in self._observers:
            observer.on_order_event(order, event)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def demo() -> None:
    # Injectable clock, 20 minutes per tick, so elapsed-time output is reproducible.
    ticks = iter([1200.0 * i for i in range(1, 400)])
    clock: Callable[[], float] = lambda: next(ticks)

    biryani_house = Restaurant("r1", "Biryani House", Location(12.9716, 77.5946))
    biryani_house.add_item(MenuItem("m1", "Chicken Biryani", 320.0, prep_minutes=18))
    biryani_house.add_item(MenuItem("m2", "Raita", 60.0, prep_minutes=2))
    noodle_bar = Restaurant("r2", "Noodle Bar", Location(12.9726, 77.5952))
    noodle_bar.add_item(MenuItem("m3", "Hakka Noodles", 220.0, prep_minutes=10))

    service = DeliveryService(NearestIdleAssigner(), DistanceBasedEta(), clock)
    feed, kitchen = TrackingFeed(), RestaurantDashboard()
    service.subscribe(feed)
    service.subscribe(kitchen)

    ravi = Courier("c1", "Ravi", Location(12.9700, 77.5930), capacity=2)
    meena = Courier("c2", "Meena", Location(12.9800, 77.6100), capacity=2)
    for courier in (ravi, meena):
        service.register_courier(courier)

    home = Location(12.9600, 77.5900)
    order = service.place_order("cust-1", biryani_house, [("m1", 1), ("m2", 2)], home)
    print(f"{order.order_id} placed: {len(order.lines)} lines, total {order.total}")
    assert order.total == 440.0, "320 + 2 x 60"

    eta = service.confirm(order)
    print(f"promised ETA {eta.total_minutes} min "
          f"(prep {eta.prep_minutes} | pickup {eta.pickup_minutes} | drop {eta.delivery_minutes})")
    assert eta.total_minutes == round(max(eta.prep_minutes, eta.pickup_minutes)
                                      + eta.delivery_minutes, 1), "prep and pickup overlap"

    courier = service.assign_courier(order)
    print(f"assigned {courier.name}, {courier.location.distance_km(biryani_house.location):.2f} km "
          f"from the kitchen")
    assert courier is ravi, "Ravi is much closer than Meena"

    service.start_preparing(order)
    service.mark_ready(order)
    service.pick_up(order)
    elapsed = service.deliver(order)
    print(f"delivered in {elapsed} min against a {order.promised_eta_minutes} min promise")
    assert order.state is OrderState.DELIVERED and ravi.status is CourierStatus.IDLE

    # --- batching: a second order from a neighbouring kitchen rides along ------
    service.set_assigner(BatchingAssigner(service.orders, max_detour_km=2.0))
    first = service.place_order("cust-2", biryani_house, [("m1", 1)], Location(12.9605, 77.5905))
    service.confirm(first)
    rider_a = service.assign_courier(first)
    second = service.place_order("cust-3", noodle_bar, [("m3", 2)], Location(12.9598, 77.5896))
    service.confirm(second)
    rider_b = service.assign_courier(second)
    print(f"batched: {rider_b.name} now carries {len(rider_b.active_orders)} orders")
    assert rider_a is rider_b, "nearby pickup and nearly identical dropoff should batch"
    assert len(rider_b.active_orders) == 2 and not rider_b.has_room

    # --- capacity is respected: a third order cannot join a full bag ----------
    third = service.place_order("cust-4", noodle_bar, [("m3", 1)], Location(12.9599, 77.5897))
    service.confirm(third)
    rider_c = service.assign_courier(third)
    print(f"third order went to {rider_c.name}, not the full courier")
    assert rider_c is not rider_b, "capacity 2 means the batch is closed"

    # --- kitchen load feeds back into the ETA --------------------------------
    print(f"kitchen_load at Biryani House: {biryani_house.kitchen_load}")
    biryani_house.kitchen_load = 9
    busy_order = service.place_order("cust-5", biryani_house, [("m1", 1)], home)
    busy = DistanceBasedEta().estimate(busy_order, ravi)
    calm = EtaBreakdown(18.0, busy.pickup_minutes, busy.delivery_minutes)
    print(f"backlogged kitchen pushes prep {calm.prep_minutes} -> {busy.prep_minutes} min")
    assert busy.prep_minutes > calm.prep_minutes, "queue depth must lengthen the promise"

    padded = BufferedEta(DistanceBasedEta(), factor=1.15, flat_minutes=3.0)
    print(f"buffered estimator promises {padded.estimate(busy_order, ravi).total_minutes} min "
          f"vs {busy.total_minutes} raw")
    assert padded.estimate(busy_order, ravi).total_minutes > busy.total_minutes

    # --- an order cannot be picked up before it is ready ----------------------
    try:
        service.pick_up(busy_order)  # still PLACED
    except IllegalOrderTransitionError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("pickup before READY must fail")

    # --- cancellation frees the courier and the kitchen ticket -----------------
    service.confirm(busy_order)
    service.assign_courier(busy_order)
    load_before = biryani_house.kitchen_load
    service.cancel(busy_order, reason="customer changed their mind")
    print(f"cancelled {busy_order.order_id}; kitchen load {load_before} -> "
          f"{biryani_house.kitchen_load}")
    assert busy_order.courier is None and biryani_house.kitchen_load == load_before - 1

    # --- a closed restaurant refuses new orders --------------------------------
    noodle_bar.accepting_orders = False
    try:
        service.place_order("cust-6", noodle_bar, [("m3", 1)], home)
    except RestaurantClosedError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("closed restaurant must refuse orders")

    try:
        service.place_order("cust-6", biryani_house, [("m9", 1)], home)
    except ItemUnavailableError as exc:
        print(f"rejected: {exc}")
    else:  # pragma: no cover
        raise AssertionError("unknown menu item must be rejected")

    print(f"tracking feed emitted {len(feed.lines)} events, kitchen fired "
          f"{len(kitchen.tickets)} tickets")
    assert feed.lines[0] == "ord-1: PLACED"
    print("all food-delivery invariants hold")


if __name__ == "__main__":
    demo()
