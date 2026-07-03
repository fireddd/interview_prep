"""
Phase 0 Capstone: A Pythonic Data Model
=======================================
A small, cohesive library that models money and vectors as first-class value
objects, plus a Portfolio container that holds money positions. It is built to
exercise every Phase-0 skill end to end -- if you can read and extend this file,
you have the Python object model in your hands.

Covers (Days 1-6):
  - Dunder methods: __init__ / __repr__ / __eq__ / __hash__ / __lt__ / __add__
    / __len__ / __getitem__ / __iter__ / __contains__      (Day 2)
  - @property with validation, computed properties           (Day 3)
  - @dataclass(frozen=True) as an immutable value object     (Day 3)
  - An abstract base class (ABC) with polymorphic subclasses (Day 3)
  - A context manager for an all-or-nothing transaction      (Day 5)
  - A decorator that instruments a method                    (Day 4/5)
  - A generator for lazy running totals                      (Day 5)

Design idea: value objects (Money, Vector) are immutable and compare BY VALUE;
the container (Portfolio) is mutable, iterable, and knows how to render itself
through a pluggable Formatter (chosen at construction time -- a preview of the
dependency injection you formalize in Phase 1).

Usage:
    python3 capstone_pythonic_data_model.py

Dependencies: Python stdlib only (dataclasses, abc, functools, math, decimal).
"""
from __future__ import annotations

import functools
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


# ---------------------------------------------------------------------------
# Money -- an immutable value object built with @dataclass
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Money:
    """Currency amount as a value object. Frozen => immutable, hashable, safe
    as a dict key. Two Money are equal iff amount AND currency match.

    Amount is kept as a Decimal quantized to cents so arithmetic is exact --
    never use float for money.
    """
    amount: Decimal
    currency: str = "USD"

    def __post_init__(self):
        # Validation belongs in __post_init__ for a frozen dataclass. We must
        # use object.__setattr__ to normalize because the instance is frozen.
        if not isinstance(self.currency, str) or len(self.currency) != 3:
            raise ValueError(f"currency must be a 3-letter code, got {self.currency!r}")
        amount = Decimal(self.amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        object.__setattr__(self, "amount", amount)
        object.__setattr__(self, "currency", self.currency.upper())

    def _check_currency(self, other: "Money") -> None:
        if self.currency != other.currency:
            raise ValueError(f"cannot mix {self.currency} and {other.currency}")

    def __add__(self, other: "Money") -> "Money":
        self._check_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __lt__(self, other: "Money") -> bool:
        self._check_currency(other)
        return self.amount < other.amount

    def __repr__(self) -> str:
        return f"Money({self.amount}, {self.currency!r})"

    def __str__(self) -> str:
        return f"{self.currency} {self.amount:,.2f}"

    def __format__(self, spec: str) -> str:
        # Let callers align/pad Money in f-strings, e.g. f"{m:>14}".
        return format(str(self), spec)

    @classmethod
    def zero(cls, currency: str = "USD") -> "Money":
        return cls(Decimal("0"), currency)


# ---------------------------------------------------------------------------
# Vector -- a hand-written value object exercising the full dunder protocol
# ---------------------------------------------------------------------------

class Vector:
    """An n-dimensional vector. Immutable value semantics (compares by
    components), but carries a mutable, validated `label` to demonstrate a
    @property setter.

    Implements the container protocol so a Vector behaves like a read-only
    sequence of its components.
    """

    def __init__(self, *components: float, label: str = "v"):
        if not components:
            raise ValueError("a vector needs at least one component")
        for c in components:
            if not isinstance(c, (int, float)) or isinstance(c, bool):
                raise TypeError(f"components must be real numbers, got {c!r}")
        self._components = tuple(float(c) for c in components)
        self.label = label  # routed through the validating setter below

    # --- @property with validation (mutable) + computed property (read-only) --
    @property
    def label(self) -> str:
        return self._label

    @label.setter
    def label(self, value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("label must be a non-empty string")
        self._label = value

    @property
    def magnitude(self) -> float:
        """Euclidean length -- computed on demand, never stored."""
        return math.sqrt(sum(c * c for c in self._components))

    # --- value-object dunders ---
    def __repr__(self) -> str:
        inner = ", ".join(str(c) for c in self._components)
        return f"Vector({inner}, label={self._label!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Vector):
            return NotImplemented
        return self._components == other._components

    def __hash__(self) -> int:
        return hash(self._components)

    def __lt__(self, other: "Vector") -> bool:
        return self.magnitude < other.magnitude

    def __add__(self, other: "Vector") -> "Vector":
        if len(self) != len(other):
            raise ValueError("dimension mismatch")
        summed = [a + b for a, b in zip(self, other)]
        return Vector(*summed, label=f"({self._label}+{other._label})")

    # --- container protocol ---
    def __len__(self) -> int:
        return len(self._components)

    def __getitem__(self, index: int) -> float:
        return self._components[index]

    def __iter__(self):
        return iter(self._components)

    def __contains__(self, value: float) -> bool:
        return value in self._components


# ---------------------------------------------------------------------------
# Formatter -- an ABC with polymorphic renderers (chosen via injection)
# ---------------------------------------------------------------------------

class Formatter(ABC):
    """Strategy for turning a Portfolio into text. Subclasses must render."""

    @abstractmethod
    def render(self, positions: dict[str, "Money"]) -> str:
        raise NotImplementedError


class PlainFormatter(Formatter):
    def render(self, positions: dict[str, "Money"]) -> str:
        return "; ".join(f"{name}={money}" for name, money in positions.items())


class TableFormatter(Formatter):
    def render(self, positions: dict[str, "Money"]) -> str:
        width = max((len(n) for n in positions), default=6)
        rows = [f"{name:<{width}} | {money:>14}" for name, money in positions.items()]
        return "\n".join(rows)


# ---------------------------------------------------------------------------
# A decorator that instruments a method
# ---------------------------------------------------------------------------

def traced(method):
    """Record every call to the wrapped method on the instance's ._trace log.
    functools.wraps keeps the wrapped method's name/docstring intact.
    """
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        result = method(self, *args, **kwargs)
        self._trace.append(f"{method.__name__}{args}")
        return result
    return wrapper


# ---------------------------------------------------------------------------
# Portfolio -- a mutable container of Money positions
# ---------------------------------------------------------------------------

class Portfolio:
    """Named Money positions in a single currency. Iterable, indexable by name,
    renders through an injected Formatter, supports an atomic transaction, and
    can stream running totals lazily.
    """

    def __init__(self, currency: str = "USD", formatter: Formatter | None = None):
        self._currency = currency
        self._positions: dict[str, Money] = {}
        self._formatter = formatter or PlainFormatter()
        self._trace: list[str] = []

    @traced
    def add(self, name: str, money: Money) -> None:
        if money.currency != self._currency:
            raise ValueError(f"portfolio holds {self._currency}, not {money.currency}")
        if name in self._positions:
            self._positions[name] = self._positions[name] + money
        else:
            self._positions[name] = money

    def total(self) -> Money:
        acc = Money.zero(self._currency)
        for money in self._positions.values():
            acc = acc + money
        return acc

    # --- generator: lazy cumulative totals, position by position ---
    def running_totals(self):
        """Yield (name, cumulative_total) as we walk the positions. A generator
        so a caller can stop early without computing the whole sequence."""
        acc = Money.zero(self._currency)
        for name, money in self._positions.items():
            acc = acc + money
            yield name, acc

    # --- context manager: all-or-nothing batch of mutations ---
    def transaction(self) -> "_Transaction":
        return _Transaction(self)

    def render(self) -> str:
        return self._formatter.render(self._positions)

    @property
    def trace(self) -> list[str]:
        return list(self._trace)

    # --- container protocol ---
    def __len__(self) -> int:
        return len(self._positions)

    def __getitem__(self, name: str) -> Money:
        return self._positions[name]

    def __iter__(self):
        return iter(self._positions.values())

    def __contains__(self, name: str) -> bool:
        return name in self._positions

    def __add__(self, other: "Portfolio") -> "Portfolio":
        """Merge two portfolios into a new one (positions summed by name)."""
        if self._currency != other._currency:
            raise ValueError("cannot merge portfolios of different currencies")
        merged = Portfolio(self._currency, self._formatter)
        for name, money in {**self._positions}.items():
            merged.add(name, money)
        for name, money in other._positions.items():
            merged.add(name, money)
        return merged

    def __repr__(self) -> str:
        return f"Portfolio({self._currency}, {len(self)} positions, total={self.total()})"


class _Transaction:
    """Context manager: snapshot the portfolio on enter, commit on clean exit,
    roll back to the snapshot if the body raises. Classic __enter__/__exit__."""

    def __init__(self, portfolio: Portfolio):
        self._portfolio = portfolio
        self._snapshot: dict[str, Money] = {}

    def __enter__(self) -> Portfolio:
        self._snapshot = dict(self._portfolio._positions)
        return self._portfolio

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            # Roll back: restore the snapshot, then swallow nothing -- we return
            # False so the exception still propagates to the caller.
            self._portfolio._positions = self._snapshot
            return False
        return False


# ---------------------------------------------------------------------------
# Main -- every piece above is exercised here.
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 62)
    print("  PHASE 0 CAPSTONE: A PYTHONIC DATA MODEL")
    print("=" * 62)

    # -- Money: value semantics, exact arithmetic, ordering, dict-key usage --
    print("\n[1] Money -- immutable value object (@dataclass frozen)")
    print("-" * 62)
    a = Money(Decimal("189.505"), "USD")   # rounds half-up to 189.51
    b = Money(Decimal("10.49"))
    print(f"  a               = {a!r}   (str: {a})")
    print(f"  a + b           = {a + b}")
    print(f"  a == Money(...) = {a == Money(Decimal('189.51'))}")
    print(f"  b < a           = {b < a}")
    prices = {a: "AAPL", b: "fee"}   # Money is hashable -> usable as dict keys
    print(f"  used as dict keys -> {prices[a]}, {prices[b]}")
    try:
        _ = a + Money(Decimal("1"), "EUR")
    except ValueError as e:
        print(f"  currency guard  -> ValueError: {e}")

    # -- Vector: full dunder protocol + property validation --
    print("\n[2] Vector -- full dunder protocol + @property validation")
    print("-" * 62)
    v1 = Vector(3, 4, label="a")
    v2 = Vector(1, 0, label="b")
    print(f"  v1              = {v1!r}")
    print(f"  len(v1)         = {len(v1)}   v1[0] = {v1[0]}   4 in v1 = {4 in v1}")
    print(f"  list(iter(v1))  = {list(v1)}")
    print(f"  v1.magnitude    = {v1.magnitude}")
    print(f"  v1 + v2         = {v1 + v2!r}")
    print(f"  v2 < v1         = {v2 < v1}   (compares magnitude)")
    print(f"  v1 == Vector(3,4) = {v1 == Vector(3, 4)}   (value equality)")
    print(f"  hash stable     = {hash(v1) == hash(Vector(3, 4))}")
    v1.label = "renamed"       # exercises the validating setter
    print(f"  after relabel   = {v1!r}")
    try:
        v1.label = "   "
    except ValueError as e:
        print(f"  label guard     -> ValueError: {e}")

    # -- Portfolio: container + decorator + ABC formatter --
    print("\n[3] Portfolio -- container, injected Formatter (ABC), @traced add")
    print("-" * 62)
    pf = Portfolio("USD", formatter=TableFormatter())
    pf.add("AAPL", Money(Decimal("189.51")))
    pf.add("MSFT", Money(Decimal("430.00")))
    pf.add("AAPL", Money(Decimal("10.49")))   # merges into existing position
    print(f"  len(pf)         = {len(pf)}   'AAPL' in pf = {'AAPL' in pf}")
    print(f"  pf['AAPL']      = {pf['AAPL']}")
    print(f"  total           = {pf.total()}")
    print("  render (TableFormatter):")
    for line in pf.render().splitlines():
        print(f"      {line}")
    print(f"  @traced log     = {pf.trace}")

    # -- generator: lazy running totals --
    print("\n[4] running_totals() -- a generator (lazy cumulative sum)")
    print("-" * 62)
    for name, cumulative in pf.running_totals():
        print(f"  after {name:<5} cumulative = {cumulative}")

    # -- context manager: atomic transaction with rollback --
    print("\n[5] transaction() -- context manager (commit / rollback)")
    print("-" * 62)
    before = pf.total()
    with pf.transaction() as tx:
        tx.add("GOOG", Money(Decimal("175.00")))
    print(f"  committed batch -> total {before} -> {pf.total()}   ('GOOG' in pf = {'GOOG' in pf})")
    before = pf.total()
    try:
        with pf.transaction() as tx:
            tx.add("NVDA", Money(Decimal("1200.00")))
            raise RuntimeError("simulated failure mid-batch")
    except RuntimeError as e:
        print(f"  batch raised    -> {e}")
    print(f"  rolled back     -> total still {pf.total()}   ('NVDA' in pf = {'NVDA' in pf})")

    # -- merge two portfolios via __add__ --
    print("\n[6] Portfolio + Portfolio -- container __add__ merge")
    print("-" * 62)
    other = Portfolio("USD")
    other.add("AAPL", Money(Decimal("5.00")))
    other.add("TSLA", Money(Decimal("250.00")))
    merged = pf + other
    print(f"  {pf!r}")
    print(f"  + {other!r}")
    print(f"  = {merged!r}")
    print(f"  merged['AAPL']  = {merged['AAPL']}   (positions summed by name)")

    print("\n" + "=" * 62)
    print("  KEY TAKEAWAYS")
    print("=" * 62)
    print("  1. Value objects are immutable + compare by value (Money, Vector).")
    print("  2. The dunder protocol lets your types behave like built-ins.")
    print("  3. @property adds validation without changing the call site.")
    print("  4. An ABC + injected implementation decouples policy from data.")
    print("  5. Context managers make 'all-or-nothing' trivial and exception-safe.")
    print("  6. Generators compute lazily; decorators instrument without edits.")


if __name__ == "__main__":
    main()
