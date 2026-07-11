"""
=============================================================================
MODULE 0.3: Python-Specific OOP Features
=============================================================================

GOAL: Master the Python features that have NO direct Java equivalent —
      properties, dataclasses, ABC, Protocol, multiple inheritance.

=============================================================================
1. PROPERTIES — Pythonic Getters/Setters
=============================================================================

Java: private field + getX() / setX() boilerplate
Python: @property — access like an attribute, but with logic behind it.

RULE: Start with plain attributes. Add @property ONLY when you need
      validation, computation, or controlled access.
"""


class BankAccount:
    def __init__(self, owner, balance=0):
        self.owner = owner
        self._balance = balance    # "private" by convention

    @property
    def balance(self):
        """Getter — accessed as account.balance (no parentheses)."""
        return self._balance

    @balance.setter
    def balance(self, value):
        """Setter — triggered by account.balance = 100."""
        if value < 0:
            raise ValueError("Balance cannot be negative")
        self._balance = value

    @property
    def is_overdrawn(self):
        """Read-only computed property — no setter defined."""
        return self._balance < 0


# account = BankAccount("Alice", 1000)
# account.balance          → 1000   (calls getter)
# account.balance = 500    → OK     (calls setter)
# account.balance = -100   → ValueError!
# account.is_overdrawn     → False  (computed, read-only)

"""
HOW @property AND @balance.setter ACTUALLY WORK

`@property` is just sugar. This getter block:

    @property
    def balance(self):
        return self._balance

is identical to:

    def balance(self):
        return self._balance
    balance = property(balance)     # name `balance` now holds a PROPERTY OBJECT

So after that block, the class attribute `balance` is NOT a function — it's a
`property` object that wraps your getter. A property object holds THREE internal
function references — think of them as three labelled boxes:

    property(fget=<getter>, fset=None, fdel=None)
                  |             |            |
               get box      set box     delete box

That is what I mean by a "slot" here: one of these three boxes (fget / fset /
fdel). ⚠️ This is NOT Python's `__slots__` feature (a memory optimization, day 5)
— unrelated; here "slot" just means "one of the property's get/set/delete boxes."

A property object exposes three methods that each return a NEW property with one
box filled in, copying the other two across:
    .getter(fn)  -> new property with the GET box   = fn
    .setter(fn)  -> new property with the SET box    = fn
    .deleter(fn) -> new property with the DELETE box = fn

So `@balance.setter` desugars to:

    def balance(self, value): ...          # the setter function
    balance = balance.setter(balance)      # (the property obj).setter(new fn)

Step by step during class creation:
  1. after the getter block, `balance` = property P1 with only the GET box filled
  2. `@balance.setter` reads `.setter` OFF P1 (that method only exists because
     `balance` is already a property — a plain function has no `.setter`!)
  3. P1.setter(your_fn) returns a NEW property P2 = P1's getter + your setter
  4. P2 is rebound to the name `balance`
=> `balance` is now ONE property with both a getter and a setter. This is why the
   getter MUST come first, and why both methods share the name `balance`.

At runtime (descriptor protocol):
  account.balance        -> property.__get__ -> runs fget -> returns self._balance
  account.balance = 100  -> property.__set__ -> runs fset -> validates + stores
  del account.balance    -> property.__delete__ -> runs fdel  (see below)

WHAT @deleter DOES
`@balance.deleter` fills the DELETE box: it defines what happens on
`del account.balance`. Use it to run cleanup when an attribute is removed —
release a resource, clear a cache, drop the object from a registry:

    @balance.deleter
    def balance(self):
        print("clearing balance")
        del self._balance          # remove the backing attribute

    del account.balance            # -> prints, then removes self._balance

If a property has no DELETE box filled, `del account.balance` raises
AttributeError — exactly like `is_overdrawn` (GET box only) rejects assignment.
A getter-only property = read-only; add .setter for writes, .deleter for deletes.

Gotcha: the data lives in `self._balance` (a plain attribute); the property
`balance` is the gate. The getter/setter must touch `self._balance`, never
`self.balance` — `self.balance` inside the getter would call the getter again =
infinite recursion.
"""
    
"""
WHY THIS IS BETTER THAN JAVA:
  - No get_balance() / set_balance() clutter
  - Callers use attribute syntax: account.balance
  - You can ADD validation later without changing the caller's code
  - "Uniform access principle" — callers don't know if it's stored or computed


=============================================================================
2. DATACLASSES — Python's Lombok / Java Records
=============================================================================

WHY DO WE NEED THIS?
Any "data holder" class needs the same three methods to be usable: __init__ to
accept the fields, __repr__ so it prints readably when you debug, and __eq__ so
two objects with the same data compare equal. Skip __eq__ and == silently falls
back to identity — Point(1, 2) != Point(1, 2), which quietly breaks sets, dict
keys, and test assertions. Writing those three by hand for every value object is
tedious and easy to get subtly wrong. @dataclass GENERATES them from the field
declarations, so you write the fields once and get correct boilerplate for free.
Reach for it whenever a class is mostly "a bundle of fields with a little
behavior" (DTOs, config objects, value objects) — which is exactly what we build
below.

@dataclass auto-generates: __init__, __repr__, __eq__
Optionally: __hash__, __lt__ (ordering), __post_init__ (validation)
"""

from dataclasses import dataclass, field


@dataclass
class Point:
    x: float
    y: float

    def distance_to(self, other):
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5


# Auto-generated:
# __init__(self, x, y)
# __repr__  → Point(x=1.0, y=2.0)
# __eq__    → Point(1, 2) == Point(1, 2) → True


@dataclass(order=True)
class Student:
    """order=True generates __lt__, __le__, __gt__, __ge__ based on field order."""
    sort_index: float = field(init=False, repr=False)
    name: str
    gpa: float
    year: int = 1

    def __post_init__(self):
        """Called after __init__ — use for validation or computed fields."""
        if self.gpa < 0 or self.gpa > 4.0:
            raise ValueError(f"GPA must be 0-4.0, got {self.gpa}")
        self.sort_index = self.gpa    # sort by GPA


@dataclass(frozen=True)
class Color:
    """frozen=True makes instances immutable AND hashable."""
    r: int
    g: int
    b: int


# Color(255, 0, 0) can be used as dict key or in sets (it's frozen/hashable)
# Color(255, 0, 0).r = 100  → FrozenInstanceError!

"""
FIELD OPTIONS:
  field(default=0)             — default value
  field(default_factory=list)  — default mutable (NEVER use [] directly!)
  field(init=False)            — excluded from __init__
  field(repr=False)            — excluded from __repr__
  field(compare=False)         — excluded from __eq__ and ordering

WHEN TO USE @dataclass vs regular class:
  @dataclass:  Data containers, DTOs, value objects
  Regular:     Complex behavior, state machines, lots of methods


=============================================================================
3. ABC — Abstract Base Classes
=============================================================================

Python's closest equivalent to Java interfaces. Enforced at instantiation.

from abc import ABC, abstractmethod
"""

from abc import ABC, abstractmethod


class Shape(ABC):
    """Cannot be instantiated directly. Subclasses MUST implement area()."""

    @abstractmethod
    def area(self) -> float:
        pass

    @abstractmethod
    def perimeter(self) -> float:
        pass

    def describe(self):
        """Concrete method — inherited by all subclasses."""
        return f"{self.__class__.__name__}: area={self.area():.2f}"


class Circle(Shape):
    def __init__(self, radius):
        self.radius = radius

    def area(self):
        import math
        return math.pi * self.radius ** 2

    def perimeter(self):
        import math
        return 2 * math.pi * self.radius


# Shape()   → TypeError: Can't instantiate abstract class
# Circle(5) → OK, all abstract methods implemented

"""
ABC vs Java interfaces:
  Java:  interface Shape { double area(); }
  Python: class Shape(ABC): @abstractmethod def area(self): pass

KEY DIFFERENCE: Python ABCs can have concrete methods (like Java default methods).
ABCs are checked at INSTANTIATION, not at class definition.

WHEN TO USE ABC:
  - When you need to ENFORCE that subclasses implement certain methods
  - When you have shared concrete methods in the base
  - When isinstance() checks are needed


=============================================================================
4. PROTOCOLS — Structural Subtyping (Go-style Interfaces)
=============================================================================

Protocol (Python 3.8+) is STRUCTURAL — it matches based on methods,
not inheritance. Like Go interfaces or TypeScript structural types.

Key difference from ABC:
  ABC:      class Dog(Animal):    — explicit inheritance required
  Protocol: Dog just needs matching methods — no inheritance needed
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class Drawable(Protocol):
    def draw(self) -> str:
        ...   # ... (Ellipsis) means "this is just a signature"


class Circle2:
    """Does NOT inherit from Drawable, but matches its structure."""
    def draw(self) -> str:
        return "Drawing a circle"


class Square:
    """Also matches Drawable structurally."""
    def draw(self) -> str:
        return "Drawing a square"


class Fish:
    """Does NOT match Drawable — no draw() method."""
    def swim(self):
        return "Swimming"


def render(shape: Drawable):
    """Type checker knows shape has draw(). Works with any matching class."""
    print(shape.draw())


# render(Circle2())  → works
# render(Fish())     → type checker warns (no draw method)

# @runtime_checkable allows isinstance checks:
# isinstance(Circle2(), Drawable) → True
# isinstance(Fish(), Drawable)    → False

"""
PROTOCOL vs ABC — When to use which:

  USE PROTOCOL when:
    - You want structural typing (no inheritance needed)
    - You're defining interfaces for code you don't control
    - You prefer loose coupling

  USE ABC when:
    - You want to FORCE subclasses to implement methods
    - You have shared concrete methods
    - You need runtime enforcement at instantiation


=============================================================================
5. MULTIPLE INHERITANCE & MRO
=============================================================================

Python supports multiple inheritance. Java doesn't (only interfaces).
Understanding MRO (Method Resolution Order) is critical.
"""


class A:
    def method(self):
        return "A.method"


class B(A):
    def method(self):
        return "B.method"


class C(A):
    def method(self):
        return "C.method"


class D(B, C):
    pass


# D().method() → "B.method" (not A, not C)
# MRO: D → B → C → A → object
# Python uses C3 LINEARIZATION algorithm

"""
C3 LINEARIZATION RULES:
  1. The class itself comes first
  2. Then left-to-right order of base classes
  3. A class appears before its parents
  4. If two classes share a parent, the parent comes after both children

Check MRO: ClassName.__mro__ or ClassName.mro()


COOPERATIVE MULTIPLE INHERITANCE (using super()):
"""


class Base:
    def __init__(self):
        print("Base.__init__")


class Left(Base):
    def __init__(self):
        print("Left.__init__")
        super().__init__()     # super() follows MRO, not just parent!


class Right(Base):
    def __init__(self):
        print("Right.__init__")
        super().__init__()


class Child(Left, Right):
    def __init__(self):
        print("Child.__init__")
        super().__init__()


# Child()
# → Child.__init__
# → Left.__init__
# → Right.__init__   ← super() in Left calls Right, NOT Base!
# → Base.__init__

"""
CRITICAL: super() follows the MRO chain, not the direct parent.
In Left.__init__, super().__init__() calls Right.__init__, not Base.__init__.

MIXIN PATTERN — the main legitimate use of multiple inheritance:
"""


class JsonMixin:
    """Mixin: adds JSON serialization to any class with __dict__."""
    def to_json(self):
        import json
        return json.dumps(self.__dict__)


class LoggingMixin:
    """Mixin: adds logging capability."""
    def log(self, message):
        print(f"[{self.__class__.__name__}] {message}")


@dataclass
class User(JsonMixin, LoggingMixin):
    name: str
    email: str


# u = User("Alice", "alice@test.com")
# u.to_json()   → '{"name": "Alice", "email": "alice@test.com"}'
# u.log("Hello") → [User] Hello

"""
RULES FOR MULTIPLE INHERITANCE:
  1. Prefer composition over inheritance
  2. Use mixins for cross-cutting concerns
  3. Keep mixin classes small and focused
  4. Always use super() in __init__ for cooperative inheritance
  5. Check __mro__ when debugging


=============================================================================
KEY TAKEAWAYS
=============================================================================

| Feature       | Java Equivalent            | Python Way              |
|---------------|---------------------------|-------------------------|
| Getters/Setters| getX()/setX() methods    | @property               |
| Data classes   | Records/Lombok            | @dataclass              |
| Interfaces     | interface keyword         | ABC or Protocol         |
| Structural type| N/A                       | Protocol                |
| Multi-inherit  | Not allowed (interfaces)  | Allowed (use carefully) |
| Mixins         | Default interface methods | Multiple inheritance    |
"""

if __name__ == "__main__":
    a = BankAccount("Alice", 1000)
    print(f"Balance: {a.balance}")
    a.balance = 500
    print(f"Updated: {a.balance}")

    p1, p2 = Point(0, 0), Point(3, 4)
    print(f"\nDistance: {p1.distance_to(p2)}")

    s1 = Student("Alice", 3.8)
    s2 = Student("Bob", 3.5)
    print(f"Sorted: {sorted([s2, s1])}")

    c = Circle(5)
    print(f"\n{c.describe()}")

    print(f"\nCircle2 is Drawable? {isinstance(Circle2(), Drawable)}")
    print(f"Fish is Drawable? {isinstance(Fish(), Drawable)}")

    print(f"\nD MRO: {[c.__name__ for c in D.__mro__]}")

    print("\nCooperative inheritance:")
    Child()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: abc -- abstract base classes and @abstractmethod for
#   enforced interfaces
#   https://docs.python.org/3/library/abc.html
# - Python docs: typing.Protocol -- structural subtyping (static duck
#   typing) without inheritance
#   https://docs.python.org/3/library/typing.html#typing.Protocol
# - Python HOWTO: Descriptors -- how @property and managed attributes
#   work under the hood
#   https://docs.python.org/3/howto/descriptor.html
# =============================================================================
