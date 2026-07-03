"""
Phase 5 Capstone: Food Delivery Platform (Swiggy / DoorDash / Uber Eats -lite)
=============================================================================
A single integrated LLD that wires together the patterns taught across the
Real-World Problems phase into one working end-to-end system: a customer places
an order, the platform prices it, a restaurant prepares it, an agent is matched
and delivers it, and every party is notified at each step.

This is deliberately a *composition* exercise — the point is how the patterns
interlock, not any single one in isolation.

PATTERNS AND WHERE THEY LIVE
  Singleton  -> FoodDeliveryPlatform: one process-wide registry of restaurants,
                agents, and orders. Everyone talks to the same instance.
  Factory    -> OrderStateFactory maps an OrderStatus to its State object;
                Platform.place_order() is a factory method for Orders.
  State      -> Order lifecycle (PLACED -> CONFIRMED -> PREPARING -> READY ->
                ASSIGNED -> PICKED_UP -> DELIVERED / CANCELLED). Each state
                permits only its legal transitions; illegal ones raise.
  Strategy   -> PricingStrategy (normal vs surge) and MatchingStrategy
                (nearest-agent vs first-available) are swappable policies.
  Observer   -> Order notifies subscribers (customer app, restaurant dashboard,
                analytics) on every status change — no polling.

Run:
    python capstone_food_delivery.py

Dependencies: Python stdlib only.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional
import itertools


# =============================================================================
# Value objects
# =============================================================================

@dataclass(frozen=True)
class Location:
    """A point on a simple integer grid (city blocks)."""
    x: int
    y: int

    def distance_to(self, other: "Location") -> float:
        # Manhattan distance — a fine proxy for city-grid driving distance.
        return abs(self.x - other.x) + abs(self.y - other.y)


@dataclass(frozen=True)
class MenuItem:
    name: str
    price: int   # cents


@dataclass
class Customer:
    id: str
    name: str
    location: Location


class AgentStatus(Enum):
    AVAILABLE = auto()
    BUSY = auto()


@dataclass
class DeliveryAgent:
    id: str
    name: str
    location: Location
    status: AgentStatus = AgentStatus.AVAILABLE


@dataclass
class Restaurant:
    id: str
    name: str
    location: Location
    menu: dict = field(default_factory=dict)   # item name -> MenuItem

    def add_item(self, item: MenuItem) -> None:
        self.menu[item.name] = item


# =============================================================================
# Pricing — Strategy
# =============================================================================

@dataclass
class PriceBreakdown:
    subtotal: int
    delivery_fee: int
    surge: int
    total: int


class PricingStrategy(ABC):
    @abstractmethod
    def price(self, subtotal: int, distance: float) -> PriceBreakdown:
        raise NotImplementedError


class StandardPricing(PricingStrategy):
    """Flat base fee + per-block delivery fee. No surge."""
    BASE_FEE = 199
    PER_BLOCK = 20

    def price(self, subtotal: int, distance: float) -> PriceBreakdown:
        delivery = self.BASE_FEE + int(self.PER_BLOCK * distance)
        return PriceBreakdown(subtotal, delivery, 0, subtotal + delivery)


class SurgePricing(PricingStrategy):
    """Peak-hours pricing: adds a surge percentage on the food subtotal."""
    def __init__(self, multiplier: float = 1.5):
        self._multiplier = multiplier
        self._base = StandardPricing()

    def price(self, subtotal: int, distance: float) -> PriceBreakdown:
        base = self._base.price(subtotal, distance)
        surge = int(subtotal * (self._multiplier - 1.0))
        return PriceBreakdown(subtotal, base.delivery_fee, surge,
                              base.total + surge)


# =============================================================================
# Agent matching — Strategy
# =============================================================================

class MatchingStrategy(ABC):
    @abstractmethod
    def match(self, agents: list, restaurant: Restaurant) -> Optional[DeliveryAgent]:
        raise NotImplementedError


class NearestAgentMatching(MatchingStrategy):
    """Pick the AVAILABLE agent closest to the restaurant."""
    def match(self, agents, restaurant):
        available = [a for a in agents if a.status == AgentStatus.AVAILABLE]
        if not available:
            return None
        return min(available, key=lambda a: a.location.distance_to(restaurant.location))


class FirstAvailableMatching(MatchingStrategy):
    """Pick the first AVAILABLE agent in registration order."""
    def match(self, agents, restaurant):
        return next((a for a in agents if a.status == AgentStatus.AVAILABLE), None)


# =============================================================================
# Observer
# =============================================================================

class OrderObserver(ABC):
    @abstractmethod
    def on_status_change(self, order: "Order", old: "OrderStatus",
                         new: "OrderStatus") -> None:
        raise NotImplementedError


class CustomerNotifier(OrderObserver):
    """Pushes a notification to the customer's phone app."""
    def on_status_change(self, order, old, new):
        print(f"    [app -> {order.customer.name}] Your order {order.id} is now {new.name}")


class RestaurantDashboard(OrderObserver):
    def on_status_change(self, order, old, new):
        if new in (OrderStatus.CONFIRMED, OrderStatus.PREPARING, OrderStatus.READY,
                   OrderStatus.PICKED_UP):
            print(f"    [kitchen@{order.restaurant.name}] Order {order.id}: {new.name}")


class AnalyticsCollector(OrderObserver):
    """Aggregates lifecycle events for metrics."""
    def __init__(self):
        self.transitions: list = []

    def on_status_change(self, order, old, new):
        self.transitions.append((order.id, old.name, new.name))


# =============================================================================
# Order lifecycle — State
# =============================================================================

class OrderStatus(Enum):
    PLACED = auto()
    CONFIRMED = auto()
    PREPARING = auto()
    READY = auto()
    ASSIGNED = auto()
    PICKED_UP = auto()
    DELIVERED = auto()
    CANCELLED = auto()


class IllegalTransition(Exception):
    pass


class OrderState(ABC):
    """Base state. Every action is illegal unless a concrete state allows it."""
    status: OrderStatus

    def confirm(self, order): self._illegal("confirm")
    def prepare(self, order): self._illegal("prepare")
    def ready(self, order): self._illegal("ready")
    def assign(self, order, agent): self._illegal("assign")
    def pick_up(self, order): self._illegal("pick_up")
    def deliver(self, order): self._illegal("deliver")
    def cancel(self, order): self._illegal("cancel")

    def _illegal(self, action: str):
        raise IllegalTransition(
            f"Cannot '{action}' an order in {self.status.name} state")


class PlacedState(OrderState):
    status = OrderStatus.PLACED
    def confirm(self, order): order._transition(OrderStatus.CONFIRMED)
    def cancel(self, order): order._transition(OrderStatus.CANCELLED)


class ConfirmedState(OrderState):
    status = OrderStatus.CONFIRMED
    def prepare(self, order): order._transition(OrderStatus.PREPARING)
    def cancel(self, order): order._transition(OrderStatus.CANCELLED)


class PreparingState(OrderState):
    status = OrderStatus.PREPARING
    def ready(self, order): order._transition(OrderStatus.READY)


class ReadyState(OrderState):
    status = OrderStatus.READY
    def assign(self, order, agent):
        order.agent = agent
        agent.status = AgentStatus.BUSY
        order._transition(OrderStatus.ASSIGNED)


class AssignedState(OrderState):
    status = OrderStatus.ASSIGNED
    def pick_up(self, order): order._transition(OrderStatus.PICKED_UP)


class PickedUpState(OrderState):
    status = OrderStatus.PICKED_UP
    def deliver(self, order):
        if order.agent:
            order.agent.status = AgentStatus.AVAILABLE
            order.agent.location = order.customer.location  # agent ends at drop-off
        order._transition(OrderStatus.DELIVERED)


class DeliveredState(OrderState):
    status = OrderStatus.DELIVERED


class CancelledState(OrderState):
    status = OrderStatus.CANCELLED


class OrderStateFactory:
    """Factory: map an OrderStatus to a fresh State object."""
    _registry = {
        OrderStatus.PLACED: PlacedState,
        OrderStatus.CONFIRMED: ConfirmedState,
        OrderStatus.PREPARING: PreparingState,
        OrderStatus.READY: ReadyState,
        OrderStatus.ASSIGNED: AssignedState,
        OrderStatus.PICKED_UP: PickedUpState,
        OrderStatus.DELIVERED: DeliveredState,
        OrderStatus.CANCELLED: CancelledState,
    }

    @classmethod
    def create(cls, status: OrderStatus) -> OrderState:
        return cls._registry[status]()


# =============================================================================
# Order (subject in the Observer relationship, context for State)
# =============================================================================

@dataclass
class OrderLine:
    item: MenuItem
    qty: int

    @property
    def line_total(self) -> int:
        return self.item.price * self.qty


class Order:
    def __init__(self, order_id: str, customer: Customer, restaurant: Restaurant,
                 lines: list, pricing: PriceBreakdown):
        self.id = order_id
        self.customer = customer
        self.restaurant = restaurant
        self.lines = lines
        self.pricing = pricing
        self.agent: Optional[DeliveryAgent] = None
        self._state: OrderState = OrderStateFactory.create(OrderStatus.PLACED)
        self._observers: list = []
        self.history: list = [OrderStatus.PLACED]

    @property
    def status(self) -> OrderStatus:
        return self._state.status

    def subscribe(self, observer: OrderObserver) -> None:
        self._observers.append(observer)

    def _transition(self, new_status: OrderStatus) -> None:
        old = self._state.status
        self._state = OrderStateFactory.create(new_status)
        self.history.append(new_status)
        for obs in self._observers:
            obs.on_status_change(self, old, new_status)

    # -- lifecycle actions delegate to the current state --
    def confirm(self): self._state.confirm(self)
    def prepare(self): self._state.prepare(self)
    def ready(self): self._state.ready(self)
    def assign(self, agent): self._state.assign(self, agent)
    def pick_up(self): self._state.pick_up(self)
    def deliver(self): self._state.deliver(self)
    def cancel(self): self._state.cancel(self)


# =============================================================================
# Platform — Singleton registry + Facade
# =============================================================================

class FoodDeliveryPlatform:
    """Process-wide singleton registry and order-placement facade."""
    _instance: Optional["FoodDeliveryPlatform"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._restaurants: dict = {}
        self._agents: dict = {}
        self._orders: dict = {}
        self._ids = itertools.count(1)
        self.pricing_strategy: PricingStrategy = StandardPricing()
        self.matching_strategy: MatchingStrategy = NearestAgentMatching()

    @classmethod
    def reset(cls) -> None:
        """Test helper: drop the singleton so a demo starts clean."""
        cls._instance = None

    # -- registration --
    def register_restaurant(self, r: Restaurant) -> None:
        self._restaurants[r.id] = r

    def register_agent(self, a: DeliveryAgent) -> None:
        self._agents[a.id] = a

    # -- factory method: build a priced Order from a cart --
    def place_order(self, customer: Customer, restaurant_id: str,
                    cart: list) -> Order:
        """cart = list of (item_name, qty). Returns a PLACED, priced Order."""
        restaurant = self._restaurants[restaurant_id]
        lines = []
        for name, qty in cart:
            item = restaurant.menu[name]
            lines.append(OrderLine(item, qty))
        subtotal = sum(line.line_total for line in lines)
        distance = customer.location.distance_to(restaurant.location)
        pricing = self.pricing_strategy.price(subtotal, distance)

        order = Order(f"ORD-{next(self._ids):04d}", customer, restaurant, lines, pricing)
        self._orders[order.id] = order
        return order

    def assign_agent(self, order: Order) -> Optional[DeliveryAgent]:
        """Use the matching strategy to pick an agent and assign the order."""
        agent = self.matching_strategy.match(list(self._agents.values()),
                                              order.restaurant)
        if agent is None:
            return None
        order.assign(agent)
        return agent


# =============================================================================
# Main — end-to-end scenario
# =============================================================================

def main() -> None:
    print("=" * 62)
    print("  PHASE 5 CAPSTONE: FOOD DELIVERY PLATFORM")
    print("=" * 62)

    FoodDeliveryPlatform.reset()
    platform = FoodDeliveryPlatform()
    assert platform is FoodDeliveryPlatform(), "Singleton: same instance everywhere"

    # -- Seed restaurants --
    tacos = Restaurant("R1", "Taco Town", Location(2, 2))
    tacos.add_item(MenuItem("Taco", 250))
    tacos.add_item(MenuItem("Burrito", 700))
    sushi = Restaurant("R2", "Sushi Bar", Location(9, 9))
    sushi.add_item(MenuItem("Roll", 900))
    platform.register_restaurant(tacos)
    platform.register_restaurant(sushi)

    # -- Seed delivery agents at different locations --
    platform.register_agent(DeliveryAgent("A1", "Alice", Location(8, 8)))   # near sushi
    platform.register_agent(DeliveryAgent("A2", "Bob", Location(1, 1)))     # near tacos
    platform.register_agent(DeliveryAgent("A3", "Carol", Location(5, 5)))

    customer = Customer("C1", "Dana", Location(3, 4))

    # -- Observers --
    analytics = AnalyticsCollector()

    # ---------------------------------------------------------------
    print("\n[1] Place order (surge pricing active)")
    print("-" * 62)
    platform.pricing_strategy = SurgePricing(multiplier=1.5)   # swap strategy
    order = platform.place_order(customer, "R1", [("Taco", 3), ("Burrito", 1)])
    order.subscribe(CustomerNotifier())
    order.subscribe(RestaurantDashboard())
    order.subscribe(analytics)

    p = order.pricing
    print(f"  Order {order.id} placed at {order.restaurant.name}")
    print(f"  Subtotal={p.subtotal}c  delivery={p.delivery_fee}c  "
          f"surge={p.surge}c  TOTAL={p.total}c")
    assert p.subtotal == 3 * 250 + 700           # 1450
    assert p.surge == int(1450 * 0.5)            # surge on subtotal
    assert p.total == p.subtotal + p.delivery_fee + p.surge
    assert order.status == OrderStatus.PLACED

    # ---------------------------------------------------------------
    print("\n[2] Restaurant confirms and prepares")
    print("-" * 62)
    order.confirm()
    order.prepare()
    order.ready()
    assert order.status == OrderStatus.READY

    # ---------------------------------------------------------------
    print("\n[3] Match nearest agent to the restaurant")
    print("-" * 62)
    agent = platform.assign_agent(order)
    print(f"  Matched agent: {agent.name} at {agent.location} "
          f"(restaurant at {order.restaurant.location})")
    # Taco Town is at (2,2); Bob at (1,1) is nearest.
    assert agent.name == "Bob"
    assert agent.status == AgentStatus.BUSY
    assert order.status == OrderStatus.ASSIGNED

    # ---------------------------------------------------------------
    print("\n[4] Pick up and deliver")
    print("-" * 62)
    order.pick_up()
    order.deliver()
    assert order.status == OrderStatus.DELIVERED
    # Agent is freed and now sits at the customer's location.
    assert agent.status == AgentStatus.AVAILABLE
    assert agent.location == customer.location
    print(f"  Delivered by {agent.name}. Agent freed at {agent.location}.")

    # ---------------------------------------------------------------
    print("\n[5] Illegal transition is rejected")
    print("-" * 62)
    try:
        order.confirm()   # already delivered
        raise AssertionError("delivered order should not be confirmable")
    except IllegalTransition as e:
        print(f"  Rejected as expected: {e}")

    # ---------------------------------------------------------------
    print("\n[6] A second order matches a different agent")
    print("-" * 62)
    order2 = platform.place_order(customer, "R2", [("Roll", 2)])  # Sushi Bar (9,9)
    order2.subscribe(analytics)
    order2.confirm(); order2.prepare(); order2.ready()
    agent2 = platform.assign_agent(order2)
    print(f"  Order {order2.id} at Sushi Bar matched {agent2.name} at {agent2.location}")
    # Bob is at (3,4) now (freed there), Alice at (8,8) is nearest to sushi (9,9).
    assert agent2.name == "Alice"

    # ---------------------------------------------------------------
    print("\n[7] Analytics summary")
    print("-" * 62)
    print(f"  Recorded {len(analytics.transitions)} lifecycle transitions.")
    print(f"  {order.id} history: {[s.name for s in order.history]}")
    assert order.history == [
        OrderStatus.PLACED, OrderStatus.CONFIRMED, OrderStatus.PREPARING,
        OrderStatus.READY, OrderStatus.ASSIGNED, OrderStatus.PICKED_UP,
        OrderStatus.DELIVERED,
    ]

    print("\n" + "=" * 62)
    print("  All stages completed. All assertions passed.")
    print("=" * 62)


if __name__ == "__main__":
    main()
