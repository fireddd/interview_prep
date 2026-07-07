"""
Module 4.1: Strategy Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Strategy pattern do?
# A) Creates objects
# B) Defines a family of algorithms, encapsulates each, and makes them interchangeable
# C) Adds behavior to objects
# D) Manages object state

# Q2: In Python, what's the simplest way to implement Strategy?
# A) Abstract class hierarchy
# B) Just pass a function (callable)
# C) Use a metaclass
# D) Use a decorator

# Q3: When should you use Strategy?
# A) When you have many if/elif for different algorithms
# B) Always
# C) Only in Java
# D) Only for sorting

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Strategy encapsulates interchangeable algorithms
# Q2: B — In Python, passing a callable is the simplest Strategy
# Q3: A — Strategy replaces conditional algorithm selection


# ============================================================================
# EXERCISE 1: Pricing System with Discount Strategies
# ============================================================================
# Task: Build a pricing system:
#   Class-based: DiscountStrategy ABC → NoDiscount, PercentageDiscount, BuyOneGetOneFree
#   Function-based: Dict of callables
#   ShoppingCart uses a strategy to calculate final price

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod
from dataclasses import dataclass


class DiscountStrategy(ABC):
    @abstractmethod
    def calculate(self, items):
        pass


class NoDiscount(DiscountStrategy):
    def calculate(self, items):
        return sum(i.price * i.quantity for i in items)


class PercentageDiscount(DiscountStrategy):
    def __init__(self, percent):
        self._percent = percent

    def calculate(self, items):
        total = sum(i.price * i.quantity for i in items)
        return total * (1 - self._percent / 100)


class BuyOneGetOneFree(DiscountStrategy):
    def calculate(self, items):
        total = 0
        for item in items:
            paid_qty = (item.quantity + 1) // 2
            total += item.price * paid_qty
        return total


@dataclass
class CartItem:
    name: str
    price: float
    quantity: int


class ShoppingCart:
    def __init__(self, strategy: DiscountStrategy = None):
        self._items = []
        self._strategy = strategy or NoDiscount()

    def add_item(self, name, price, quantity=1):
        self._items.append(CartItem(name, price, quantity))

    def set_strategy(self, strategy):
        self._strategy = strategy

    def total(self):
        return self._strategy.calculate(self._items)


def no_discount(items):
    return sum(i.price * i.quantity for i in items)


def percentage_discount(percent):
    def calculate(items):
        total = sum(i.price * i.quantity for i in items)
        return total * (1 - percent / 100)
    return calculate


def buy_one_get_one(items):
    total = 0
    for item in items:
        paid_qty = (item.quantity + 1) // 2
        total += item.price * paid_qty
    return total


STRATEGIES = {
    "none": no_discount,
    "10_percent": percentage_discount(10),
    "20_percent": percentage_discount(20),
    "bogo": buy_one_get_one,
}


# ============================================================================
# EXERCISE 2: Sorting Strategy
# ============================================================================
# Task: Create a SortedCollection that can sort by different strategies:
#   - by_name, by_price, by_rating
#   - Strategy is just a key function passed in

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

@dataclass
class Product:
    name: str
    price: float
    rating: float


class SortedCollection:
    def __init__(self, items=None):
        self._items = list(items) if items else []

    def add(self, item):
        self._items.append(item)

    def sorted_by(self, key_func, reverse=False):
        return sorted(self._items, key=key_func, reverse=reverse)


def _verify():
    # Strategy swaps behavior: same cart, different totals per strategy
    cart = ShoppingCart()
    cart.add_item("Laptop", 1000.0, 1)
    cart.add_item("Mouse", 30.0, 4)  # base = 1000 + 120 = 1120

    cart.set_strategy(NoDiscount())
    assert abs(cart.total() - 1120.0) < 1e-9, cart.total()
    cart.set_strategy(PercentageDiscount(10))
    assert abs(cart.total() - 1120.0 * 0.9) < 1e-9, cart.total()
    cart.set_strategy(BuyOneGetOneFree())
    # Laptop qty1 -> pay 1 (1000); Mouse qty4 -> pay 2 (60) => 1060
    assert abs(cart.total() - 1060.0) < 1e-9, cart.total()

    # Function-based strategies match their class-based counterparts
    items = [CartItem("Laptop", 1000.0, 1), CartItem("Mouse", 30.0, 4)]
    assert abs(STRATEGIES["none"](items) - NoDiscount().calculate(items)) < 1e-9
    assert abs(STRATEGIES["10_percent"](items) - PercentageDiscount(10).calculate(items)) < 1e-9
    assert abs(STRATEGIES["bogo"](items) - BuyOneGetOneFree().calculate(items)) < 1e-9

    # Sorting strategy: each key yields a different order, source untouched
    coll = SortedCollection([
        Product("B", 30.0, 4.2),
        Product("A", 10.0, 4.9),
        Product("C", 20.0, 4.5),
    ])
    assert [p.name for p in coll.sorted_by(lambda p: p.name)] == ["A", "B", "C"]
    assert [p.price for p in coll.sorted_by(lambda p: p.price)] == [10.0, 20.0, 30.0]
    assert [p.rating for p in coll.sorted_by(lambda p: p.rating, reverse=True)] == [4.9, 4.5, 4.2]
    assert [p.name for p in coll._items] == ["B", "A", "C"]  # sort is non-mutating


if __name__ == "__main__":
    print("=== Exercise 1: Pricing Strategies ===")
    cart = ShoppingCart()
    cart.add_item("Laptop", 999.99, 1)
    cart.add_item("Mouse", 29.99, 4)

    for strategy in [NoDiscount(), PercentageDiscount(10), BuyOneGetOneFree()]:
        cart.set_strategy(strategy)
        print(f"  {strategy.__class__.__name__}: ${cart.total():.2f}")

    print("\nFunction-based:")
    items = [CartItem("Laptop", 999.99, 1), CartItem("Mouse", 29.99, 4)]
    for name, fn in STRATEGIES.items():
        print(f"  {name}: ${fn(items):.2f}")

    print("\n=== Exercise 2: Sorting Strategies ===")
    products = SortedCollection([
        Product("Laptop", 999.99, 4.5),
        Product("Mouse", 29.99, 4.8),
        Product("Keyboard", 79.99, 4.2),
        Product("Monitor", 349.99, 4.7),
    ])

    for label, key in [("Name", lambda p: p.name), ("Price", lambda p: p.price), ("Rating (desc)", lambda p: p.rating)]:
        reverse = "desc" in label
        result = products.sorted_by(key, reverse=reverse)
        print(f"  By {label}: {[(p.name, p.price) for p in result]}")

    _verify()
    print("[OK] exercise_day_24.py verification passed")
