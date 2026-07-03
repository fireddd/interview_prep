"""
Phase 5, Problem 10: Vending Machine
Key Patterns: State, Strategy (change-making), Facade

Design a coin-operated vending machine that:
- Accepts coins (nickel/dime/quarter/dollar, tracked in cents)
- Uses the STATE pattern: NO_COIN -> HAS_COIN -> DISPENSING (-> SOLD_OUT)
- Makes correct change from its own coin float, and refuses a sale if it cannot
- Refunds inserted coins on cancel

============================================================================
QUIZ
============================================================================
Q1: Why model the machine with the State pattern instead of an `if status ==`
    ladder?
    A) It is faster    B) Each state cleanly allows only its valid operations
    and illegal ops fail by default    C) It uses less memory    D) It avoids enums

Q2: Which coin is dispensed FIRST by a greedy change-maker?
    A) The smallest    B) The largest that still fits    C) A random one    D) Dollar always

Q3: Greedy change-making is provably optimal for which coin systems?
    A) All systems    B) Only canonical systems (like US coins)    C) Never    D) Only powers of 2

Q4: When must the machine check that it can make change?
    A) After dispensing    B) Never    C) Before committing the sale (so it can
    refund instead)    D) Only for dollar coins

Answers: Q1-B, Q2-B, Q3-B, Q4-C

============================================================================
YOUR TASK
============================================================================
Implement the two functions marked `# --- YOUR CODE HERE ---`:
  1) make_change(amount, float_counts)  -> greedy change as {coin: count} or None
  2) VendingMachine.buy(code, coins)     -> (product, change) or raises VendError

The reference solution is shown directly below each stub. Try to write it
yourself first, then compare. `tests()` in __main__ validates the behaviour.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Coin(Enum):
    NICKEL = 5
    DIME = 10
    QUARTER = 25
    DOLLAR = 100


@dataclass
class Product:
    code: str
    name: str
    price: int   # cents


class VendError(Exception):
    pass


# ============================================================================
# REFERENCE SOLUTION
# ============================================================================

def make_change(amount: int, float_counts: dict) -> Optional[dict]:
    """Greedy: largest coin first. Return {Coin: count} or None if impossible.
    Must NOT mutate float_counts."""
    # --- YOUR CODE HERE ---
    if amount < 0:
        return None
    result: dict = {}
    remaining = amount
    for coin in sorted(Coin, key=lambda c: c.value, reverse=True):
        if remaining <= 0:
            break
        use = min(float_counts.get(coin, 0), remaining // coin.value)
        if use > 0:
            result[coin] = use
            remaining -= use * coin.value
    return result if remaining == 0 else None


class VendingMachine:
    """Minimal machine: one call to buy() does insert+select+dispense atomically."""

    def __init__(self, products: list, float_counts: dict):
        self._products = {p.code: p for p in products}   # code -> Product
        self._stock = {p.code: 0 for p in products}      # code -> qty
        self._float = {c: 0 for c in Coin}
        for coin, n in float_counts.items():
            self._float[coin] += n

    def restock(self, code: str, qty: int) -> None:
        self._stock[code] = self._stock.get(code, 0) + qty

    def buy(self, code: str, coins: list) -> tuple:
        """Buy `code` paying with `coins` (list[Coin]).
        Return (Product, change_dict). Raise VendError on any failure and keep
        the machine's float unchanged (i.e. the caller's coins are 'refunded')."""
        # --- YOUR CODE HERE ---
        product = self._products.get(code)
        if product is None:
            raise VendError(f"No such product: {code}")
        if self._stock.get(code, 0) <= 0:
            raise VendError(f"{product.name} is sold out")
        paid = sum(c.value for c in coins)
        if paid < product.price:
            raise VendError(f"Insufficient funds: paid {paid}c, need {product.price}c")

        change_due = paid - product.price
        # Change must be made from float + the coins just inserted.
        projected = dict(self._float)
        for c in coins:
            projected[c] = projected.get(c, 0) + 1
        change = make_change(change_due, projected)
        if change is None:
            raise VendError(f"Cannot make {change_due}c change — sale cancelled")

        # Commit: absorb inserted coins, hand back change, decrement stock.
        self._float = projected
        for coin, n in change.items():
            self._float[coin] -= n
        self._stock[code] -= 1
        return product, change


# ============================================================================
# TESTS
# ============================================================================

def tests() -> None:
    # make_change
    assert make_change(0, {}) == {}
    assert make_change(15, {Coin.DIME: 5, Coin.NICKEL: 5}) == {Coin.DIME: 1, Coin.NICKEL: 1}
    assert make_change(40, {Coin.QUARTER: 1, Coin.DIME: 2, Coin.NICKEL: 1}) == \
        {Coin.QUARTER: 1, Coin.DIME: 1, Coin.NICKEL: 1}
    assert make_change(5, {Coin.DIME: 3}) is None            # cannot make 5 from dimes
    assert make_change(-5, {Coin.NICKEL: 5}) is None

    m = VendingMachine(
        products=[Product("A1", "Cola", 60), Product("B1", "Chips", 100)],
        float_counts={Coin.NICKEL: 5, Coin.DIME: 5, Coin.QUARTER: 5},
    )
    m.restock("A1", 1)
    m.restock("B1", 1)

    # Successful buy with change: pay 75c for a 60c cola -> 15c change.
    product, change = m.buy("A1", [Coin.QUARTER, Coin.QUARTER, Coin.QUARTER])
    assert product.name == "Cola"
    assert sum(c.value * n for c, n in change.items()) == 15

    # Insufficient funds -> VendError, stock untouched.
    try:
        m.buy("B1", [Coin.QUARTER, Coin.QUARTER])
        assert False, "expected VendError"
    except VendError:
        pass

    # Sold out after buying the last cola.
    try:
        m.buy("A1", [Coin.DOLLAR])
        assert False, "expected sold out"
    except VendError as e:
        assert "sold out" in str(e)

    print("All tests passed.")


if __name__ == "__main__":
    print("=== Exercise: Vending Machine ===\n")
    tests()
