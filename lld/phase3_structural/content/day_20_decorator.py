"""
=============================================================================
MODULE 3.4: Decorator Pattern (GoF)
=============================================================================

INTENT: Attach additional responsibilities to an object dynamically.
        Decorators provide a flexible alternative to subclassing for
        extending functionality.

NOTE: This is the GoF STRUCTURAL pattern (object wrapping), distinct from
      Python's @decorator syntax (which is a function wrapper).
      Both share the concept of wrapping, but they're different tools.

WHEN TO USE:
  - Add behavior to individual objects, not entire classes
  - Combine behaviors flexibly (like toppings on a pizza)
  - When subclassing would create a class explosion

=============================================================================
1. THE PROBLEM — Subclass Explosion
=============================================================================

Coffee shop: Coffee, Milk, Sugar, Whip
  Coffee
  CoffeeWithMilk
  CoffeeWithSugar
  CoffeeWithMilkAndSugar
  CoffeeWithMilkAndSugarAndWhip
  ... every combination = new class!

With Decorator: Coffee + wrap(Milk) + wrap(Sugar) + wrap(Whip)
"""
'''
my code:

from abc import ABC, abstractmethod

class Coffee(ABC):

    @abstractmethod
    def cost(self):
        pass


class SimpleCoffee(Coffee):

    def cost(self):
        return 2.0

class CoffeeDecorator(Coffee):
    def __init__(self, coffee):
        self.coffee = coffee
    def cost(self):
        return self.coffee.cost()

class MilkCoffeeDecorator(CoffeeDecorator):
    def cost(self):
        return self.coffee.cost() + 2.5


# c1 = SimpleCoffee()
# c2 = MilkCoffeeDecorator(c1)
# print(c2.cost())

'''
from abc import ABC, abstractmethod


"""
=============================================================================
2. CLASSIC GoF DECORATOR
=============================================================================
"""


class Coffee(ABC):
    """Component — the interface."""
    @abstractmethod
    def cost(self) -> float: pass

    @abstractmethod
    def description(self) -> str: pass


class SimpleCoffee(Coffee):
    """Concrete component — the base object."""
    def cost(self):
        return 2.00

    def description(self):
        return "Simple coffee"


class CoffeeDecorator(Coffee):
    """Base decorator — wraps a Coffee and delegates."""
    def __init__(self, coffee: Coffee):
        self._coffee = coffee

    def cost(self):
        return self._coffee.cost()

    def description(self):
        return self._coffee.description()


class MilkDecorator(CoffeeDecorator):
    def cost(self):
        return self._coffee.cost() + 0.50

    def description(self):
        return f"{self._coffee.description()}, milk"


class SugarDecorator(CoffeeDecorator):
    def cost(self):
        return self._coffee.cost() + 0.25

    def description(self):
        return f"{self._coffee.description()}, sugar"


class WhipDecorator(CoffeeDecorator):
    def cost(self):
        return self._coffee.cost() + 0.75

    def description(self):
        return f"{self._coffee.description()}, whip"


# Stack decorators:
# coffee = WhipDecorator(MilkDecorator(SimpleCoffee()))
# coffee.description() → "Simple coffee, milk, whip"
# coffee.cost()        → 3.25


"""
=============================================================================
3. REAL-WORLD: Data Stream Processing
=============================================================================
"""


class DataSource(ABC):
    @abstractmethod
    def write(self, data: str) -> str: pass

    @abstractmethod
    def read(self) -> str: pass


class FileDataSource(DataSource):
    def __init__(self):
        self._data = ""

    def write(self, data):
        self._data = data
        return f"Wrote: {data}"

    def read(self):
        return self._data


class DataSourceDecorator(DataSource):
    def __init__(self, source: DataSource):
        self._source = source

    def write(self, data):
        return self._source.write(data)

    def read(self):
        return self._source.read()


class EncryptionDecorator(DataSourceDecorator):
    """Encrypts data on write, decrypts on read."""
    def write(self, data):
        encrypted = data[::-1]   # simple reversal as "encryption"
        return self._source.write(f"[ENC]{encrypted}")

    def read(self):
        data = self._source.read()
        if data.startswith("[ENC]"):
            return data[5:][::-1]
        return data


class CompressionDecorator(DataSourceDecorator):
    """Compresses data on write, decompresses on read."""
    def write(self, data):
        compressed = data.replace("  ", " ").strip()
        return self._source.write(f"[ZIP]{compressed}")

    def read(self):
        data = self._source.read()
        if data.startswith("[ZIP]"):
            return data[5:]
        return data


class LoggingDecorator(DataSourceDecorator):
    def write(self, data):
        print(f"  [LOG] Writing {len(data)} chars")
        return self._source.write(data)

    def read(self):
        data = self._source.read()
        print(f"  [LOG] Reading {len(data)} chars")
        return data


"""
Stack: source = LoggingDecorator(EncryptionDecorator(FileDataSource()))
  write → logs → encrypts → stores
  read  → retrieves → decrypts → logs


=============================================================================
4. PYTHON @DECORATOR vs GoF DECORATOR
=============================================================================

PYTHON @decorator: wraps a FUNCTION
  @timer
  def slow_func(): ...

GoF Decorator: wraps an OBJECT
  encrypted_source = EncryptionDecorator(file_source)

When to use which:
  - Wrapping functions → Python @decorator
  - Wrapping objects with state/interface → GoF Decorator pattern
  - Both can be combined!
"""

import functools


def logging_decorator(func):
    """Python @decorator — wraps a function."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        print(f"  Calling {func.__name__}")
        result = func(*args, **kwargs)
        print(f"  {func.__name__} returned {result}")
        return result
    return wrapper


"""
=============================================================================
5. PYTHONIC GoF DECORATOR — Using __getattr__
=============================================================================
"""


class AutoDelegatingDecorator:
    """Automatically delegates ALL methods to the wrapped object.
    Override only what you want to change."""
    def __init__(self, wrapped):
        self._wrapped = wrapped

    def __getattr__(self, name):
        return getattr(self._wrapped, name)


class LoggingWrapper(AutoDelegatingDecorator):
    """Only overrides write — everything else delegates automatically."""
    def write(self, data):
        print(f"  [AUTO-LOG] write called")
        return self._wrapped.write(data)


"""
=============================================================================
6. DECORATOR ORDER MATTERS
=============================================================================

Decorators are applied inside-out (like function composition):

  encrypted_logged = LoggingDecorator(EncryptionDecorator(source))
  → write: logging → encryption → source
  → read:  source → decryption → logging

  logged_encrypted = EncryptionDecorator(LoggingDecorator(source))
  → write: encryption → logging → source
  → read:  source → logging → decryption

Different order = different behavior!


=============================================================================
THE GOTCHA — "A decorator can add a method or tweak a signature"
=============================================================================

THE MISCONCEPTION:
  "A decorator EXTENDS the object, so surely it can add a shiny new method or
   take an extra argument the base didn't." Tempting — and it quietly breaks the
   entire pattern. Watch what makes decorators work: they stack transparently.

      source = LoggingDecorator(EncryptionDecorator(FileDataSource()))

  The client holds `source` and calls `source.write(...)`. It has NO IDEA whether
  it's holding a raw `FileDataSource` or a three-deep wrapping. It can't tell,
  and that's the whole point — every layer IS-A `DataSource` and is
  substitutable for one. This is Liskov Substitution (LSP) in the flesh: a
  decorator must be usable ANYWHERE the base type is used, indistinguishably.

  That substitutability holds ONLY IF every decorator preserves the EXACT
  interface — same methods, same signatures, same return contract. The base
  decorator (`CoffeeDecorator`, `DataSourceDecorator`) exists precisely to
  guarantee this: it re-declares every method and delegates, so a subclass that
  overrides `write` still answers `read`, `cost`, `description` untouched.

WHAT BREAKS IT — walk the failure:

    class BrokenDecorator(DataSourceDecorator):
        def write_twice(self, data):        # NEW method — not on DataSource
            ...

    src = LoggingDecorator(BrokenDecorator(FileDataSource()))
    src.write_twice(...)                     # AttributeError!

  `write_twice` lived on the inner wrapper, but `LoggingDecorator` on the outside
  only knows the `DataSource` interface (write/read) — so from the outside the
  new method is invisible. The moment a decorator ADDS to the interface, that
  addition is unreachable through any layer stacked on top of it. Same story if
  it CHANGES a signature (`write(data, mode)`): a caller holding the base type
  calls `write(data)` and blows up — the wrapper is no longer substitutable.

THE CONTRAST WITH SUBCLASSING (why this constraint is the point):
  Subclassing is exactly where you're ALLOWED to grow the interface — a subclass
  can add methods, and callers who WANT the richer type ask for it by name. But
  that richer type is baked in at class-definition time and can't be composed at
  runtime. Decorator trades that freedom away on purpose: by refusing to touch
  the interface, it buys the ability to STACK wrappers in any order and any depth
  with clients none the wiser. Add/remove methods → you get a subclass. Keep the
  interface identical and wrap → you get a decorator. You can't have both.

  (This is why `AutoDelegatingDecorator` uses `__getattr__` to forward EVERYTHING
  by default — it's structurally defending interface preservation: unless you
  deliberately override a method, the wrapper is transparent.)

THE RULE:
  A decorator may change WHAT a method does. It must never change WHICH methods
  exist or WHAT they accept and return. Same interface in, same interface out —
  or transparent stacking silently falls apart.


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. GoF Decorator wraps OBJECTS to add behavior dynamically
2. Each decorator has the SAME INTERFACE as the wrapped object
3. Stack decorators for combined functionality
4. Order matters: decorators apply inside-out
5. Python @decorator = function wrapping (different but related concept)
6. __getattr__ enables automatic delegation (less boilerplate)
7. Prefer Decorator over subclassing when behaviors are combinable
"""

if __name__ == "__main__":
    print("=== Coffee Decorators ===")
    coffee = SimpleCoffee()
    print(f"  {coffee.description()}: ${coffee.cost():.2f}")

    fancy = WhipDecorator(MilkDecorator(SugarDecorator(SimpleCoffee())))
    print(f"  {fancy.description()}: ${fancy.cost():.2f}")

    print("\n=== Data Stream Decorators ===")
    source = LoggingDecorator(EncryptionDecorator(FileDataSource()))
    print(source.write("Hello World"))
    print(f"  Read back: {source.read()}")

    print("\n=== Auto-Delegating Decorator ===")
    base = FileDataSource()
    logged = LoggingWrapper(base)
    logged.write("test data")
    print(f"  Read: {logged.read()}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Decorator: attaching behavior by wrapping rather
#   than subclassing
#   https://refactoring.guru/design-patterns/decorator
# - Refactoring.Guru -- Decorator in Python (and how it differs from the
#   @decorator function syntax)
#   https://refactoring.guru/design-patterns/decorator/python/example
# - GoF, "Design Patterns" -- Decorator (Structural)
# =============================================================================
