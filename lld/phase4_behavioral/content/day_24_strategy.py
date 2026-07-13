"""
=============================================================================
MODULE 4.1: Strategy Pattern
=============================================================================

INTENT: Define a family of algorithms, encapsulate each one, and make them
        interchangeable. Strategy lets the algorithm vary independently
        from the clients that use it.

PYTHON INSIGHT: In Python, Strategy is often just "pass a function."
                Classes are needed only when the strategy has STATE.

=============================================================================
1. THE PROBLEM — Hardcoded Algorithms
=============================================================================
"""


# ❌ Every new algorithm requires modifying this class
class ShippingCalculatorBad:
    def calculate(self, weight, method):
        if method == "ground":
            return weight * 1.5
        elif method == "air":
            return weight * 3.0
        elif method == "express":
            return weight * 5.0
        # New method? → modify this class → OCP violation


"""
=============================================================================
2. CLASSIC STRATEGY (GoF — Class-Based)
=============================================================================
"""

from abc import ABC, abstractmethod


class ShippingStrategy(ABC):
    @abstractmethod
    def calculate(self, weight: float) -> float: pass


class GroundShipping(ShippingStrategy):
    def calculate(self, weight):
        return weight * 1.5


class AirShipping(ShippingStrategy):
    def calculate(self, weight):
        return weight * 3.0


class ExpressShipping(ShippingStrategy):
    def calculate(self, weight):
        return weight * 5.0 + 10.0   # express has a flat fee


class ShippingCalculator:
    """Context — uses a strategy without knowing which one."""
    def __init__(self, strategy: ShippingStrategy):
        self._strategy = strategy

    def set_strategy(self, strategy: ShippingStrategy):
        self._strategy = strategy

    def calculate(self, weight: float) -> float:
        return self._strategy.calculate(weight)


"""
=============================================================================
3. PYTHONIC STRATEGY — Functions as Strategies
=============================================================================

When strategies are STATELESS, just use functions:
"""


def ground_shipping(weight: float) -> float:
    return weight * 1.5


def air_shipping(weight: float) -> float:
    return weight * 3.0


def express_shipping(weight: float) -> float:
    return weight * 5.0 + 10.0


from typing import Callable

ShippingFn = Callable[[float], float]


class SimpleShippingCalculator:
    def __init__(self, strategy: ShippingFn):
        self._strategy = strategy

    def calculate(self, weight: float) -> float:
        return self._strategy(weight)


"""
=============================================================================
4. STRATEGY WITH DICT — Most Pythonic
=============================================================================

WHY THIS MATTERS —
Sections 2–3 still hand you a strategy object; SOMETHING upstream must pick
it. But the choice usually arrives as DATA — a "ground"/"air" string from a
form, a config value, a DB column. A dict maps that key straight to the
algorithm, so the whole "if method == ... elif ..." dispatch from section 1
collapses to a single lookup, and registering a new method is one assignment
(see "drone" below) — no context class, no branch to touch.
"""

SHIPPING_STRATEGIES: dict[str, ShippingFn] = {
    "ground": ground_shipping,
    "air": air_shipping,
    "express": express_shipping,
}


def calculate_shipping(weight: float, method: str) -> float:
    strategy = SHIPPING_STRATEGIES.get(method)
    if not strategy:
        raise ValueError(f"Unknown method: {method}")
    return strategy(weight)


# Adding a new strategy: ZERO code changes to existing functions
SHIPPING_STRATEGIES["drone"] = lambda w: w * 4.0 + 5.0


"""
=============================================================================
5. STATEFUL STRATEGY — When You Need Classes
=============================================================================

Use classes when strategy needs configuration or state:
"""


class DiscountStrategy(ABC):
    @abstractmethod
    def apply(self, price: float) -> float: pass


class PercentageDiscount(DiscountStrategy):
    def __init__(self, percent: float):
        self._percent = percent    # STATE: configurable

    def apply(self, price):
        return price * (1 - self._percent / 100)


class FixedDiscount(DiscountStrategy):
    def __init__(self, amount: float):
        self._amount = amount

    def apply(self, price):
        return max(0, price - self._amount)


class BuyNGetFree(DiscountStrategy):
    def __init__(self, buy: int, free: int):
        self._buy = buy
        self._free = free

    def apply(self, price):
        total_items = self._buy + self._free
        return price * (self._buy / total_items)


class PriceCalculator:
    def __init__(self, discount: DiscountStrategy):
        self._discount = discount

    def final_price(self, price: float) -> float:
        return self._discount.apply(price)


"""
=============================================================================
5b. THE BOUNDARY — WHEN A "STATEFUL STRATEGY" HAS SECRETLY BECOME STATE
=============================================================================

WHY THIS MATTERS (the interview trap) —
Strategy and State are structurally IDENTICAL: a context holds a reference to
a swappable object and delegates a method to it. Because of that, once a
strategy starts holding state, people ask "is this still Strategy, or is it
State now?" The honest answer isn't about the code shape — it's about WHO
drives the swap and WHETHER the objects know about each other.

First, be precise about "stateful," because it's the word that causes the
confusion. There are TWO different kinds of state:

  - CONFIGURATION state — data fixed at construction that just parameterises
    ONE algorithm. `PercentageDiscount(20)` above holds `_percent = 20`. It
    never changes it, never swaps itself out, and has no idea `FixedDiscount`
    exists. That is STILL Strategy. Holding config does NOT make it State.

  - SUCCESSOR-AWARE state — the object, mid-run, decides "I am done being ME;
    the context should now behave like THAT other object" and points at its
    replacement. THAT is State, not Strategy.

The line you cross — three tells, all of which must be TRUE for it to be State:

  1. WHO CHOOSES: In Strategy the CLIENT picks the algorithm ONCE (up front,
     or via set_strategy from outside) and the context just uses it. In State
     the OBJECT transitions ITSELF between behaviours as events arrive; the
     client never names the next behaviour.

  2. SIBLING AWARENESS: A Strategy is an island — GroundShipping has never
     heard of AirShipping and would work fine if every sibling were deleted.
     A State knows its SUCCESSORS by name: DraftState literally references
     ReviewState to transition into it (see day_28). Delete the siblings and
     a State class won't even import.

  3. DIRECTION OF THE SWAP: Strategy swaps point OUTWARD (client → context).
     State swaps point INWARD (the current state → the context's next state).

MENTAL MODEL:
  Strategy = "You handed me a tool; I use the one tool you gave me."
  State    = "I am a tool that, after you use me, hands you the NEXT tool."

NAME THE MOMENT YOU'VE CROSSED THE LINE: the instant a strategy object calls
something like `context.set_strategy(OtherStrategy())` — i.e. it names a
sibling and installs it — you are no longer writing Strategy. You've built a
State machine and should model it as one (day_28), or the "strategies" will
quietly grow a hidden, undocumented transition graph nobody can follow.
(None of the discount/shipping classes above do this — they only ever READ
their own config — which is exactly why they are Strategy and not State.)


=============================================================================
6. REAL-WORLD: Sorting Strategies
=============================================================================
"""


# Python's sorted() IS the Strategy pattern:
data = ["banana", "Apple", "cherry"]

sorted(data)                        # default: lexicographic
sorted(data, key=str.lower)         # strategy: case-insensitive
sorted(data, key=len)               # strategy: by length
sorted(data, key=lambda s: s[-1])   # strategy: by last character


"""
=============================================================================
7. WHEN TO USE CLASS vs FUNCTION STRATEGY
=============================================================================

USE FUNCTIONS when:
  ✅ Strategy is stateless (no configuration)
  ✅ Single method (just the algorithm)
  ✅ Simple and short

USE CLASSES when:
  ✅ Strategy needs configuration (discount %, connection params)
  ✅ Strategy has multiple related methods
  ✅ Strategy maintains state across calls
  ✅ You need type checking (isinstance)


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Strategy = swap algorithms at runtime
2. Python: stateless strategy → just a function
3. Python: stateful strategy → class with __init__ for config
4. Dict of strategies is the most Pythonic implementation
5. Python's sorted(key=...) is a real-world Strategy pattern
6. Eliminates if/elif chains for algorithm selection
"""

if __name__ == "__main__":
    print("=== Class-based Strategy ===")
    calc = ShippingCalculator(GroundShipping())
    print(f"  Ground 10kg: ${calc.calculate(10):.2f}")
    calc.set_strategy(ExpressShipping())
    print(f"  Express 10kg: ${calc.calculate(10):.2f}")

    print("\n=== Function Strategy ===")
    for method in ["ground", "air", "express", "drone"]:
        cost = calculate_shipping(10, method)
        print(f"  {method} 10kg: ${cost:.2f}")

    print("\n=== Stateful Strategy (Discounts) ===")
    for disc in [PercentageDiscount(20), FixedDiscount(15), BuyNGetFree(2, 1)]:
        pc = PriceCalculator(disc)
        print(f"  {disc.__class__.__name__}: $100 → ${pc.final_price(100):.2f}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: interchangeable algorithm objects
#   behind one interface, chosen at runtime
#   https://refactoring.guru/design-patterns/strategy
# - SourceMaking -- Strategy: intent, structure, and Strategy-vs-
#   inheritance trade-offs
#   https://sourcemaking.com/design_patterns/strategy
# - Gamma, Helm, Johnson, Vlissides -- "Design Patterns" (GoF),
#   Strategy chapter (no stable URL)
# =============================================================================
