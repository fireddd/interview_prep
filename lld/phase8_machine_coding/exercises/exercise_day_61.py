"""
Machine Coding Exercise — Day 61: E-commerce Order & Inventory Management
Time limit: 90 minutes

Asked at Flipkart, Meesho, Amazon, and Myntra.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the in-memory core of an order + inventory backend. Customers build a
cart from a catalog, then place an order that atomically reserves (decrements)
inventory. If any line item is out of stock the WHOLE order is rejected and no
stock is consumed. An order moves through a lifecycle and can be cancelled
before shipping, which restores stock. The system must never oversell.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Catalog of products (id, name, unit price) with stock quantities.
2. Cart: add_item, update_quantity, remove_item, and a line view.
3. place_order(cart): atomic, all-or-nothing inventory reservation; reject the
   entire order (OutOfStockError) if any line can't be satisfied.
4. Order lifecycle state machine:
      CREATED -> CONFIRMED -> SHIPPED -> DELIVERED
      CREATED/CONFIRMED -> CANCELLED (restores stock)
   Illegal transitions must be rejected.
5. order.total() via a pluggable pricing strategy.
6. Oversell prevention: two carts competing for the last unit — only one wins.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only; Python 3 stdlib only; no DB/UI/network; no input().
- Money in integer paise. Never float for money.

-----------------------------------------------------------------------------
EXTENSION REQUIREMENT (implement this too)
-----------------------------------------------------------------------------
- Add a RETURNED state reachable from DELIVERED via order.return_order(),
  which restores stock. Adding it should require ONE new state class, not a
  rewrite (that's the point of the State pattern).

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
- Working demo (tests pass) | SRP class split | OCP via State + Strategy |
  correctness (oversell prevention, all-or-nothing reserve, illegal-transition
  rejection, stock restore) | cleanliness (int paise, enums, no dead code).

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1: Why validate the ENTIRE basket before decrementing any stock in reserve()?
Q2: Which pattern models the order lifecycle so illegal transitions are
    impossible by construction, and how do you add a new state?
Q3: Two carts each hold the last unit of a product. What guarantees only one
    place_order() succeeds?
Q4: Where should the atomic stock mutation live, and why only there?
Q5: How does cancelling an order restore stock without the Order class knowing
    inventory internals?

Answers:
A1: So reservation is all-or-nothing: if any line fails you have mutated
    nothing, so there's no partial reserve to unwind and no oversell.
A2: The State pattern — each OrderState subclass permits only its legal
    transitions and raises otherwise; a new state is one new subclass (OCP).
A3: reserve() checks-then-decrements a single in-process source of truth
    (InventoryRepository); the second call sees stock==0 and raises.
A4: In InventoryRepository.reserve/release only — one funnel means one place
    to reason about correctness and prevent oversell.
A5: Order calls repo.release({product_id: qty}); the repository owns the
    stock map, Order just holds line quantities (SRP).
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from itertools import count
from typing import Optional


# ===========================================================================
# YOUR CODE — fill in the stubs. Run this file; tests() must pass.
# ===========================================================================

@dataclass(frozen=True)
class Money:
    paise: int

    @classmethod
    def rupees(cls, rupees: float) -> "Money":
        raise NotImplementedError  # TODO(you): to integer paise (round)

    def __add__(self, other: "Money") -> "Money":
        raise NotImplementedError  # TODO(you)

    def __mul__(self, qty: int) -> "Money":
        raise NotImplementedError  # TODO(you)


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    unit_price: Money


class OutOfStockError(Exception):
    pass


class IllegalTransition(Exception):
    pass


class InventoryRepository:
    def __init__(self) -> None:
        raise NotImplementedError  # TODO(you): product map + stock map

    def add_product(self, product: Product, quantity: int) -> None:
        raise NotImplementedError  # TODO(you)

    def get_product(self, product_id: str) -> Product:
        raise NotImplementedError  # TODO(you)

    def available(self, product_id: str) -> int:
        raise NotImplementedError  # TODO(you)

    def reserve(self, lines: dict) -> None:
        # TODO(you): validate the WHOLE basket, then decrement all — so any
        # failure leaves all stock untouched (raise OutOfStockError).
        raise NotImplementedError

    def release(self, lines: dict) -> None:
        raise NotImplementedError  # TODO(you): add stock back


class Cart:
    def __init__(self, repo: InventoryRepository):
        raise NotImplementedError  # TODO(you)

    def add_item(self, product_id: str, quantity: int) -> None:
        raise NotImplementedError  # TODO(you)

    def update_quantity(self, product_id: str, quantity: int) -> None:
        raise NotImplementedError  # TODO(you): qty<=0 removes the item

    def remove_item(self, product_id: str) -> None:
        raise NotImplementedError  # TODO(you)

    def as_lines(self) -> dict:
        raise NotImplementedError  # TODO(you): {product_id: qty}

    def items(self) -> list:
        raise NotImplementedError  # TODO(you)

    def is_empty(self) -> bool:
        raise NotImplementedError  # TODO(you)


class PricingStrategy(ABC):
    @abstractmethod
    def total(self, lines: list) -> "Money":
        ...


class SimplePricing(PricingStrategy):
    def total(self, lines: list) -> "Money":
        raise NotImplementedError  # TODO(you): sum unit_price * quantity


class OrderStatus(Enum):
    CREATED = auto()
    CONFIRMED = auto()
    SHIPPED = auto()
    DELIVERED = auto()
    CANCELLED = auto()
    RETURNED = auto()


# TODO(you): implement OrderState base + Created/Confirmed/Shipped/Delivered/
# Cancelled/Returned states (State pattern) and an Order that delegates
# confirm/ship/deliver/cancel/return_order to its current state, plus an
# OrderService.place_order(cart) that reserves atomically. See reference.


# ===========================================================================
# REFERENCE SOLUTION (don't peek until done)
# ===========================================================================

def _install_reference_solution() -> dict:

    @dataclass(frozen=True)
    class Money:
        paise: int

        def __post_init__(self):
            if not isinstance(self.paise, int):
                raise TypeError("Money must be integer paise")
            if self.paise < 0:
                raise ValueError("Money cannot be negative")

        @classmethod
        def rupees(cls, rupees):
            return cls(int(round(rupees * 100)))

        def __add__(self, other):
            return Money(self.paise + other.paise)

        def __mul__(self, qty):
            return Money(self.paise * qty)

        def __str__(self):
            return f"Rs.{self.paise / 100:.2f}"

    ZERO = Money(0)

    @dataclass(frozen=True)
    class Product:
        product_id: str
        name: str
        unit_price: Money

    class OutOfStockError(Exception):
        pass

    class IllegalTransition(Exception):
        pass

    class InventoryRepository:
        def __init__(self):
            self._products = {}
            self._stock = {}

        def add_product(self, product, quantity):
            if quantity < 0:
                raise ValueError("negative stock")
            self._products[product.product_id] = product
            self._stock[product.product_id] = self._stock.get(product.product_id, 0) + quantity

        def get_product(self, product_id):
            return self._products[product_id]

        def available(self, product_id):
            return self._stock.get(product_id, 0)

        def reserve(self, lines):
            for pid, qty in lines.items():
                if qty <= 0:
                    raise ValueError("qty must be positive")
                if pid not in self._products:
                    raise KeyError(pid)
                if self._stock[pid] < qty:
                    raise OutOfStockError(
                        f"{self._products[pid].name}: want {qty}, have {self._stock[pid]}")
            for pid, qty in lines.items():
                self._stock[pid] -= qty

        def release(self, lines):
            for pid, qty in lines.items():
                self._stock[pid] = self._stock.get(pid, 0) + qty

    @dataclass
    class CartItem:
        product: Product
        quantity: int

    class Cart:
        def __init__(self, repo):
            self._repo = repo
            self._items = {}

        def add_item(self, product_id, quantity):
            if quantity <= 0:
                raise ValueError("qty must be positive")
            product = self._repo.get_product(product_id)
            if product_id in self._items:
                self._items[product_id].quantity += quantity
            else:
                self._items[product_id] = CartItem(product, quantity)

        def update_quantity(self, product_id, quantity):
            if product_id not in self._items:
                raise KeyError(product_id)
            if quantity <= 0:
                self.remove_item(product_id)
            else:
                self._items[product_id].quantity = quantity

        def remove_item(self, product_id):
            self._items.pop(product_id, None)

        def as_lines(self):
            return {pid: ci.quantity for pid, ci in self._items.items()}

        def items(self):
            return list(self._items.values())

        def is_empty(self):
            return not self._items

    @dataclass
    class OrderLine:
        product: Product
        quantity: int

    class SimplePricing:
        def total(self, lines):
            total = ZERO
            for ln in lines:
                total = total + ln.product.unit_price * ln.quantity
            return total

    class OrderState(ABC):
        status = None

        def confirm(self, order):
            self._illegal("confirm")

        def ship(self, order):
            self._illegal("ship")

        def deliver(self, order):
            self._illegal("deliver")

        def cancel(self, order):
            self._illegal("cancel")

        def return_order(self, order):
            self._illegal("return")

        def _illegal(self, action):
            raise IllegalTransition(f"cannot {action} in {self.status.name}")

    class CreatedState(OrderState):
        status = OrderStatus.CREATED

        def confirm(self, order):
            order._set_state(ConfirmedState())

        def cancel(self, order):
            order._restore_stock()
            order._set_state(CancelledState())

    class ConfirmedState(OrderState):
        status = OrderStatus.CONFIRMED

        def ship(self, order):
            order._set_state(ShippedState())

        def cancel(self, order):
            order._restore_stock()
            order._set_state(CancelledState())

    class ShippedState(OrderState):
        status = OrderStatus.SHIPPED

        def deliver(self, order):
            order._set_state(DeliveredState())

    class DeliveredState(OrderState):
        status = OrderStatus.DELIVERED

        def return_order(self, order):
            order._restore_stock()
            order._set_state(ReturnedState())

    class CancelledState(OrderState):
        status = OrderStatus.CANCELLED

    class ReturnedState(OrderState):
        status = OrderStatus.RETURNED

    class Order:
        def __init__(self, order_id, lines, repo, pricing):
            self.order_id = order_id
            self.lines = lines
            self._repo = repo
            self._pricing = pricing
            self._state = CreatedState()
            self._stock_held = True

        @property
        def status(self):
            return self._state.status

        def total(self):
            return self._pricing.total(self.lines)

        def confirm(self):
            self._state.confirm(self)

        def ship(self):
            self._state.ship(self)

        def deliver(self):
            self._state.deliver(self)

        def cancel(self):
            self._state.cancel(self)

        def return_order(self):
            self._state.return_order(self)

        def _set_state(self, state):
            self._state = state

        def _restore_stock(self):
            if self._stock_held:
                self._repo.release({ln.product.product_id: ln.quantity
                                    for ln in self.lines})
                self._stock_held = False

    class OrderService:
        def __init__(self, repo, pricing=None):
            self._repo = repo
            self._pricing = pricing or SimplePricing()
            self._orders = {}
            self._seq = count(1)

        def place_order(self, cart):
            if cart.is_empty():
                raise ValueError("empty cart")
            self._repo.reserve(cart.as_lines())
            lines = [OrderLine(ci.product, ci.quantity) for ci in cart.items()]
            order = Order(f"ORD{next(self._seq):04d}", lines, self._repo, self._pricing)
            self._orders[order.order_id] = order
            return order

    return {
        "Money": Money, "Product": Product, "OutOfStockError": OutOfStockError,
        "IllegalTransition": IllegalTransition,
        "InventoryRepository": InventoryRepository, "Cart": Cart,
        "SimplePricing": SimplePricing, "OrderService": OrderService,
    }


# ===========================================================================
# TESTS
# ===========================================================================

def tests() -> None:
    ns = _install_reference_solution()
    Money = ns["Money"]
    Product = ns["Product"]
    OutOfStockError = ns["OutOfStockError"]
    IllegalTransition = ns["IllegalTransition"]
    InventoryRepository = ns["InventoryRepository"]
    Cart = ns["Cart"]
    OrderService = ns["OrderService"]

    repo = InventoryRepository()
    tshirt = Product("P1", "T-Shirt", Money.rupees(499))
    shoes = Product("P2", "Shoes", Money.rupees(2999))
    watch = Product("P3", "Watch", Money.rupees(1999))
    repo.add_product(tshirt, 5)
    repo.add_product(shoes, 2)
    repo.add_product(watch, 1)

    svc = OrderService(repo)

    # cart edits
    cart = Cart(repo)
    cart.add_item("P1", 2)
    cart.add_item("P2", 1)
    cart.add_item("P1", 1)
    cart.update_quantity("P1", 2)
    assert cart.as_lines() == {"P1": 2, "P2": 1}

    # place order -> atomic reserve
    order = svc.place_order(cart)
    assert order.status == OrderStatus.CREATED
    assert order.total() == Money.rupees(499 * 2 + 2999)
    assert repo.available("P1") == 3
    assert repo.available("P2") == 1

    # lifecycle
    order.confirm()
    assert order.status == OrderStatus.CONFIRMED
    order.ship()
    order.deliver()
    assert order.status == OrderStatus.DELIVERED

    # illegal transition
    try:
        order.cancel()
        assert False
    except IllegalTransition:
        pass

    # oversell prevention
    ca = Cart(repo); ca.add_item("P3", 1)
    cb = Cart(repo); cb.add_item("P3", 1)
    svc.place_order(ca)
    assert repo.available("P3") == 0
    try:
        svc.place_order(cb)
        assert False
    except OutOfStockError:
        pass
    assert repo.available("P3") == 0

    # all-or-nothing
    before = repo.available("P1")
    mixed = Cart(repo)
    mixed.add_item("P1", 1)
    mixed.add_item("P3", 1)  # out of stock
    try:
        svc.place_order(mixed)
        assert False
    except OutOfStockError:
        pass
    assert repo.available("P1") == before  # untouched

    # cancel restores stock
    cc = Cart(repo); cc.add_item("P1", 2)
    oc = svc.place_order(cc)
    assert repo.available("P1") == before - 2
    oc.confirm()
    oc.cancel()
    assert oc.status == OrderStatus.CANCELLED
    assert repo.available("P1") == before

    # extension: return restores stock
    p1_before = repo.available("P1")
    p2_before = repo.available("P2")
    order.return_order()  # the delivered order held 2xP1 + 1xP2
    assert order.status == OrderStatus.RETURNED
    assert repo.available("P1") == p1_before + 2
    assert repo.available("P2") == p2_before + 1


if __name__ == "__main__":
    tests()
    print("All tests passed.")
