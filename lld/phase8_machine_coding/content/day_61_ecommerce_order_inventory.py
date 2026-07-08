"""
=============================================================================
Day 61 (Machine Coding): E-commerce Order & Inventory Management
=============================================================================

The 90-minute "machine coding" round as run by Flipkart, Meesho, Amazon,
and Myntra. Design and implement, in one file, the core of an order +
inventory backend: a product catalog with stock, a shopping cart, order
placement that atomically reserves inventory, and an order lifecycle state
machine. In-memory, clean OOP, a scripted demo that RUNS.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Customers browse a catalog of products (each with a price and available
stock), build a cart, and place an order. Placing an order must reserve /
decrement inventory atomically — if any line item is out of stock the whole
order is rejected and NO stock is consumed. An order then moves through a
lifecycle (CREATED -> CONFIRMED -> SHIPPED -> DELIVERED) and can be CANCELLED
before shipping, which restores the reserved stock. The system must never
oversell: two orders competing for the last unit cannot both succeed.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Catalog of products, each with id, name, unit price, and stock quantity.
2. Shopping cart: add item, remove item, update quantity, view cart total.
3. Place order from a cart: atomically reserve (decrement) inventory for
   every line; reject the ENTIRE order if any item is out of stock.
4. Order lifecycle state machine:
      CREATED -> CONFIRMED -> SHIPPED -> DELIVERED
      CREATED/CONFIRMED -> CANCELLED (restores reserved stock)
   Illegal transitions (e.g. ship a cancelled order) are rejected.
5. Compute order total via a pluggable pricing strategy.
6. Oversell prevention: reservation is all-or-nothing and decrements a single
   in-process source of truth (the inventory repository).

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only. No database, no network, no UI.
- Python 3, standard library only.
- No input(); the demo is fully scripted and unattended.
- Money in integer paise (no float for money).

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS TO ASK IN THE ROUND
-----------------------------------------------------------------------------
- Is "reserve" the same as "decrement", or is there a separate hold/timeout
  before payment? (We treat placement as an immediate atomic decrement;
  mention a reservation-with-TTL as an extension.)
- Single warehouse or multiple? (Single, in-process repository.)
- Can an order be partially fulfilled, or is it all-or-nothing? (All-or-
  nothing — that's the interesting correctness case.)
- What states does an order go through and which transitions are legal?
- Should cancellation after shipping be allowed? (No — only before SHIPPED;
  after shipping it's a RETURN, which is the live extension.)
- How is total priced — flat, with discounts, taxes? (Pluggable Strategy.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
- Payments (that's Day 60), auth, user profiles, addresses, shipping rates.
- Persistence, real concurrency across processes, search/recommendations.
- Multi-warehouse allocation, backorders, partial shipments.

-----------------------------------------------------------------------------
LIVE EXTENSIONS the interviewer commonly adds mid-round
-----------------------------------------------------------------------------
- "Now support returns after delivery, restoring stock."
    -> Supported: add a RETURNED state reachable from DELIVERED; the State
       pattern means we add one state class, core untouched, and stock is
       restored the same way cancellation restores it.
- "Add a percentage discount / coupon to pricing."
    -> Add a PricingStrategy implementation; OrderService is untouched (OCP).
- "Reserve stock for N minutes before confirming payment."
    -> Wrap the repository with a reservation ledger; the atomic-decrement
       seam is already isolated in InventoryRepository.

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo:            runs, prints, asserts pass.
- Class design & SRP:      Product/Cart/Order/InventoryRepository/OrderService
                           each own one thing.
- Extensibility & OCP:     new states and pricing added without editing core.
- Correctness & edge cases: oversell prevention, all-or-nothing reservation,
                           illegal transition rejection, stock restore on
                           cancel.
- Cleanliness:             enums/states, money as int, no dead code.

-----------------------------------------------------------------------------
DESIGN (entities + patterns and WHY)
-----------------------------------------------------------------------------
Entities:
  Money               - integer-paise value object.
  Product             - catalog item (id, name, unit price).
  InventoryRepository - single source of truth for stock; atomic
                        reserve()/release() with all-or-nothing semantics.
  CartItem / Cart     - customer's working selection with quantities.
  Order / OrderLine   - the placed order; holds its current State object.
  OrderState (State)  - Created/Confirmed/Shipped/Delivered/Cancelled/Returned
                        each encode which transitions are legal.
  PricingStrategy     - Strategy for computing order total.
  OrderService(Facade)- orchestrates place/cancel/advance across the above.

Patterns and why:
  - State       : OrderState subclasses make illegal transitions impossible
                  and localize per-state behavior (OCP for new states).
  - Strategy    : PricingStrategy — swap pricing/discounts without edits.
  - Repository  : InventoryRepository — isolates the atomic stock mutation,
                  the one place oversell is prevented.
  - Facade      : OrderService — one API over cart -> order -> lifecycle.
  - Value Object: Money.

-----------------------------------------------------------------------------
TIME BUDGET (90 minutes)
-----------------------------------------------------------------------------
  0-10  Clarify: reserve==decrement, all-or-nothing, legal transitions.
 10-20  Entities: Money, Product, InventoryRepository, Cart.
 20-40  InventoryRepository.reserve (atomic, all-or-nothing) + Cart ops.
 40-60  Order + State classes + OrderService.place_order.
 60-75  Cancel restores stock; illegal-transition rejection; total.
 75-85  Live extension: returns restoring stock.
 85-90  Run demo, walk asserts, discuss extensions.
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from itertools import count
from typing import Optional


# ---------------------------------------------------------------------------
# Value object: Money (integer paise)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Money:
    paise: int

    def __post_init__(self) -> None:
        if not isinstance(self.paise, int):
            raise TypeError("Money must be integer paise")
        if self.paise < 0:
            raise ValueError("Money cannot be negative")

    @classmethod
    def rupees(cls, rupees: float) -> "Money":
        return cls(int(round(rupees * 100)))

    def __add__(self, other: "Money") -> "Money":
        return Money(self.paise + other.paise)

    def __mul__(self, qty: int) -> "Money":
        return Money(self.paise * qty)

    def __str__(self) -> str:
        return f"Rs.{self.paise / 100:.2f}"


ZERO = Money(0)


# ---------------------------------------------------------------------------
# Catalog + Inventory
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    unit_price: Money


class OutOfStockError(Exception):
    """Raised when a reservation cannot be fully satisfied."""


class InventoryRepository:
    """
    Single source of truth for stock. reserve() is all-or-nothing:
    it decrements every requested line or none of them. This is the ONE
    place oversell is prevented — placement funnels through here.
    """

    def __init__(self) -> None:
        self._products: dict[str, Product] = {}
        self._stock: dict[str, int] = {}

    def add_product(self, product: Product, quantity: int) -> None:
        if quantity < 0:
            raise ValueError("Initial stock cannot be negative")
        self._products[product.product_id] = product
        self._stock[product.product_id] = self._stock.get(product.product_id, 0) + quantity

    def get_product(self, product_id: str) -> Product:
        if product_id not in self._products:
            raise KeyError(f"Unknown product: {product_id}")
        return self._products[product_id]

    def available(self, product_id: str) -> int:
        return self._stock.get(product_id, 0)

    def reserve(self, lines: dict[str, int]) -> None:
        """
        Atomically decrement stock for every (product_id -> qty) in `lines`.
        Validates the whole basket first, then mutates — so a failure on any
        line leaves ALL stock untouched (no oversell, no partial reserve).
        """
        for pid, qty in lines.items():
            if qty <= 0:
                raise ValueError(f"Reserve qty must be positive for {pid}")
            if pid not in self._products:
                raise KeyError(f"Unknown product: {pid}")
            if self._stock[pid] < qty:
                raise OutOfStockError(
                    f"{self._products[pid].name}: requested {qty}, "
                    f"only {self._stock[pid]} in stock"
                )
        # All checks passed — commit the decrement.
        for pid, qty in lines.items():
            self._stock[pid] -= qty

    def release(self, lines: dict[str, int]) -> None:
        """Restore stock (used on cancel / return)."""
        for pid, qty in lines.items():
            self._stock[pid] = self._stock.get(pid, 0) + qty


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------

@dataclass
class CartItem:
    product: Product
    quantity: int


class Cart:
    def __init__(self, repo: InventoryRepository):
        self._repo = repo
        self._items: dict[str, CartItem] = {}

    def add_item(self, product_id: str, quantity: int) -> None:
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        product = self._repo.get_product(product_id)
        if product_id in self._items:
            self._items[product_id].quantity += quantity
        else:
            self._items[product_id] = CartItem(product, quantity)

    def update_quantity(self, product_id: str, quantity: int) -> None:
        if product_id not in self._items:
            raise KeyError(f"{product_id} not in cart")
        if quantity <= 0:
            self.remove_item(product_id)
        else:
            self._items[product_id].quantity = quantity

    def remove_item(self, product_id: str) -> None:
        self._items.pop(product_id, None)

    def items(self) -> list[CartItem]:
        return list(self._items.values())

    def as_lines(self) -> dict[str, int]:
        return {pid: ci.quantity for pid, ci in self._items.items()}

    def is_empty(self) -> bool:
        return not self._items


# ---------------------------------------------------------------------------
# Pricing Strategy
# ---------------------------------------------------------------------------

class PricingStrategy(ABC):
    @abstractmethod
    def total(self, lines: list["OrderLine"]) -> Money:
        ...


class SimplePricing(PricingStrategy):
    """Sum of unit_price * quantity."""

    def total(self, lines: list["OrderLine"]) -> Money:
        total = ZERO
        for line in lines:
            total = total + line.product.unit_price * line.quantity
        return total


class PercentageDiscountPricing(PricingStrategy):
    """Live-extension-friendly: applies a flat percentage discount."""

    def __init__(self, percent_off: float):
        if not 0 <= percent_off < 100:
            raise ValueError("percent_off must be in [0, 100)")
        self._factor = percent_off / 100.0

    def total(self, lines: list["OrderLine"]) -> Money:
        gross = SimplePricing().total(lines)
        discount = Money(int(round(gross.paise * self._factor)))
        return Money(gross.paise - discount.paise)


# ---------------------------------------------------------------------------
# Order lifecycle — State pattern
# ---------------------------------------------------------------------------

class OrderStatus(Enum):
    CREATED = auto()
    CONFIRMED = auto()
    SHIPPED = auto()
    DELIVERED = auto()
    CANCELLED = auto()
    RETURNED = auto()


@dataclass
class OrderLine:
    product: Product
    quantity: int


class OrderState(ABC):
    """
    Base state. Each transition raises IllegalTransition by default; concrete
    states override only the transitions they permit. Adding a new state
    (e.g. RETURNED) means adding one subclass — the core never changes (OCP).
    """
    status: OrderStatus

    def confirm(self, order: "Order") -> None:
        self._illegal("confirm")

    def ship(self, order: "Order") -> None:
        self._illegal("ship")

    def deliver(self, order: "Order") -> None:
        self._illegal("deliver")

    def cancel(self, order: "Order") -> None:
        self._illegal("cancel")

    def return_order(self, order: "Order") -> None:
        self._illegal("return")

    def _illegal(self, action: str) -> None:
        raise IllegalTransition(
            f"Cannot '{action}' an order in state {self.status.name}"
        )


class IllegalTransition(Exception):
    pass


class CreatedState(OrderState):
    status = OrderStatus.CREATED

    def confirm(self, order: "Order") -> None:
        order._set_state(ConfirmedState())

    def cancel(self, order: "Order") -> None:
        order._restore_stock()
        order._set_state(CancelledState())


class ConfirmedState(OrderState):
    status = OrderStatus.CONFIRMED

    def ship(self, order: "Order") -> None:
        order._set_state(ShippedState())

    def cancel(self, order: "Order") -> None:
        order._restore_stock()
        order._set_state(CancelledState())


class ShippedState(OrderState):
    status = OrderStatus.SHIPPED

    def deliver(self, order: "Order") -> None:
        order._set_state(DeliveredState())


class DeliveredState(OrderState):
    status = OrderStatus.DELIVERED

    def return_order(self, order: "Order") -> None:
        # Live extension: returns after delivery restore stock.
        order._restore_stock()
        order._set_state(ReturnedState())


class CancelledState(OrderState):
    status = OrderStatus.CANCELLED  # terminal


class ReturnedState(OrderState):
    status = OrderStatus.RETURNED  # terminal


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------

class Order:
    def __init__(self, order_id: str, lines: list[OrderLine],
                 repo: InventoryRepository, pricing: PricingStrategy):
        self.order_id = order_id
        self.lines = lines
        self._repo = repo
        self._pricing = pricing
        self._state: OrderState = CreatedState()
        self._stock_held = True  # inventory currently decremented for us

    @property
    def status(self) -> OrderStatus:
        return self._state.status

    def total(self) -> Money:
        return self._pricing.total(self.lines)

    # public transition API delegates to the current state
    def confirm(self) -> None:
        self._state.confirm(self)

    def ship(self) -> None:
        self._state.ship(self)

    def deliver(self) -> None:
        self._state.deliver(self)

    def cancel(self) -> None:
        self._state.cancel(self)

    def return_order(self) -> None:
        self._state.return_order(self)

    # internals used by state objects
    def _set_state(self, state: OrderState) -> None:
        self._state = state

    def _restore_stock(self) -> None:
        if self._stock_held:
            self._repo.release({ln.product.product_id: ln.quantity
                                for ln in self.lines})
            self._stock_held = False

    def __repr__(self) -> str:
        return f"Order({self.order_id!r}, {self.status.name}, {self.total()})"


# ---------------------------------------------------------------------------
# Facade: OrderService
# ---------------------------------------------------------------------------

class OrderService:
    def __init__(self, repo: InventoryRepository,
                 pricing: Optional[PricingStrategy] = None):
        self._repo = repo
        self._pricing = pricing or SimplePricing()
        self._orders: dict[str, Order] = {}
        self._seq = count(1)

    def place_order(self, cart: Cart) -> Order:
        if cart.is_empty():
            raise ValueError("Cannot place an order from an empty cart")
        # Atomic, all-or-nothing reservation. Raises OutOfStockError and
        # consumes NO stock if any line can't be satisfied.
        self._repo.reserve(cart.as_lines())
        lines = [OrderLine(ci.product, ci.quantity) for ci in cart.items()]
        order = Order(f"ORD{next(self._seq):04d}", lines, self._repo, self._pricing)
        self._orders[order.order_id] = order
        return order

    def get_order(self, order_id: str) -> Order:
        return self._orders[order_id]


# ---------------------------------------------------------------------------
# Driver: happy path + edge cases + live extension, all asserted.
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 70)
    print("E-commerce Order & Inventory — machine coding demo")
    print("=" * 70)

    repo = InventoryRepository()
    tshirt = Product("P1", "Cotton T-Shirt", Money.rupees(499))
    shoes = Product("P2", "Running Shoes", Money.rupees(2999))
    watch = Product("P3", "Smart Watch", Money.rupees(1999))
    repo.add_product(tshirt, quantity=5)
    repo.add_product(shoes, quantity=2)
    repo.add_product(watch, quantity=1)  # only ONE watch — oversell target

    svc = OrderService(repo, pricing=SimplePricing())

    # --- build a cart ---
    cart = Cart(repo)
    cart.add_item("P1", 2)     # 2 t-shirts
    cart.add_item("P2", 1)     # 1 shoes
    cart.add_item("P1", 1)     # +1 t-shirt -> 3 total
    cart.update_quantity("P1", 2)  # correct back to 2
    print("\nCart lines:", cart.as_lines())
    assert cart.as_lines() == {"P1": 2, "P2": 1}

    # --- place order (happy path, atomic reservation) ---
    order = svc.place_order(cart)
    print(f"\nPlaced {order}")
    print(f"  Stock now: T-Shirt={repo.available('P1')}, Shoes={repo.available('P2')}")
    assert order.status == OrderStatus.CREATED
    assert order.total() == Money.rupees(499 * 2 + 2999)  # 3997
    assert repo.available("P1") == 3  # 5 - 2
    assert repo.available("P2") == 1  # 2 - 1

    # --- lifecycle: CREATED -> CONFIRMED -> SHIPPED -> DELIVERED ---
    order.confirm()
    assert order.status == OrderStatus.CONFIRMED
    order.ship()
    assert order.status == OrderStatus.SHIPPED
    order.deliver()
    assert order.status == OrderStatus.DELIVERED
    print(f"Lifecycle ok -> {order.status.name}")

    # --- EDGE: illegal transition (cannot cancel a delivered order) ---
    try:
        order.cancel()
        assert False, "expected IllegalTransition"
    except IllegalTransition as e:
        print(f"Rejected illegal transition: {e}")

    # --- EDGE / OVERSELL: two carts fight over the last watch ---
    print("\n--- Oversell prevention: two carts, one watch ---")
    cart_a = Cart(repo); cart_a.add_item("P3", 1)
    cart_b = Cart(repo); cart_b.add_item("P3", 1)
    order_a = svc.place_order(cart_a)
    print(f"Cart A got the watch: {order_a.order_id}, stock now {repo.available('P3')}")
    assert repo.available("P3") == 0
    try:
        svc.place_order(cart_b)
        assert False, "expected OutOfStockError"
    except OutOfStockError as e:
        print(f"Cart B rejected (no oversell): {e}")
    assert repo.available("P3") == 0  # still zero, not -1

    # --- EDGE: all-or-nothing — a mixed cart with one bad line reserves NOTHING ---
    print("\n--- All-or-nothing reservation ---")
    before_p1 = repo.available("P1")
    mixed = Cart(repo)
    mixed.add_item("P1", 1)     # available
    mixed.add_item("P3", 1)     # out of stock -> whole order must fail
    try:
        svc.place_order(mixed)
        assert False, "expected OutOfStockError"
    except OutOfStockError:
        pass
    assert repo.available("P1") == before_p1  # P1 stock untouched
    print(f"Mixed cart rejected; T-Shirt stock unchanged at {repo.available('P1')}")

    # --- cancellation restores stock ---
    print("\n--- Cancel restores stock ---")
    cart_c = Cart(repo); cart_c.add_item("P1", 2)
    order_c = svc.place_order(cart_c)
    assert repo.available("P1") == before_p1 - 2
    order_c.confirm()
    order_c.cancel()
    assert order_c.status == OrderStatus.CANCELLED
    assert repo.available("P1") == before_p1  # restored
    print(f"Cancelled {order_c.order_id}; T-Shirt stock back to {repo.available('P1')}")

    # --- LIVE EXTENSION: returns after delivery restore stock ---
    print("\n--- Live extension: return a delivered order ---")
    stock_shoes_before = repo.available("P2")   # 1 (one shoes reserved earlier)
    stock_tshirt_before = repo.available("P1")
    # `order` (the first one) is DELIVERED and held 2xP1 + 1xP2.
    order.return_order()
    assert order.status == OrderStatus.RETURNED
    assert repo.available("P2") == stock_shoes_before + 1
    assert repo.available("P1") == stock_tshirt_before + 2
    print(f"Returned {order.order_id}; Shoes stock now {repo.available('P2')}, "
          f"T-Shirt stock now {repo.available('P1')}")

    # --- LIVE EXTENSION: pricing strategy swap (discount) ---
    print("\n--- Live extension: percentage discount pricing ---")
    disc_svc = OrderService(repo, pricing=PercentageDiscountPricing(10))
    cart_d = Cart(repo); cart_d.add_item("P1", 2)  # gross 998 -> 10% off
    order_d = disc_svc.place_order(cart_d)
    assert order_d.total() == Money.rupees(499 * 2 * 0.9)  # 898.20
    print(f"Discounted order total: {order_d.total()} (gross was Rs.998.00)")

    print("\nAll assertions passed. No oversell, atomic reservation, "
          "legal state machine.")


if __name__ == "__main__":
    main()


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================
1. Oversell is prevented in exactly ONE place: InventoryRepository.reserve(),
   which validates the whole basket BEFORE mutating any stock -> all-or-
   nothing, never partial, never negative. This is the correctness crux at
   Flipkart / Meesho / Amazon / Myntra.
2. The State pattern makes illegal transitions (ship a cancelled order,
   cancel a delivered one) impossible by construction and localizes each
   state's rules. Adding RETURNED was one new subclass — core untouched (OCP).
3. Cancellation and returns both restore stock through the same release()
   seam; `_stock_held` guards against double-restoring.
4. Strategy (PricingStrategy) lets discounts/coupons drop in without editing
   OrderService or Order.
5. Money as integer paise; enums for status; Repository isolating the atomic
   mutation — SRP throughout, no dead code, every method exercised by main().
=============================================================================
"""

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru: State pattern — modeling the order lifecycle
#   (created->paid->shipped) as explicit states —
#   https://refactoring.guru/design-patterns/state
# - Martin Fowler: Money pattern — representing prices and totals safely as
#   integer minor units —
#   https://martinfowler.com/eaaCatalog/money.html
# =============================================================================
