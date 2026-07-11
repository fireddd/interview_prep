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
HOW @property, @x.setter AND @x.deleter WORK

`@property` is just sugar. This getter block:

    @property
    def balance(self):
        return self._balance

is identical to:

    def balance(self):
        return self._balance
    balance = property(balance)     # the name `balance` now holds a PROPERTY OBJECT

So after that block, the class attribute `balance` is NOT a function — it's a
`property` object that wraps your getter. That property object can also remember a
setter and a deleter, and it gives you two more decorators to attach them:

    @balance.setter   -> attach a setter   (runs on  account.balance = X)
    @balance.deleter  -> attach a deleter  (runs on  del account.balance)

So `@balance.setter` desugars to:

    def balance(self, value): ...          # the setter function
    balance = balance.setter(balance)      # (the property object).setter(new fn)

Two things to remember:
  - The getter MUST come first. `@balance.setter` / `@balance.deleter` only exist
    because `balance` is already a property object — a plain function has no
    `.setter`/`.deleter`, so you can't swap the order.
  - All three methods share the name `balance` on purpose — that keeps them
    attached to the same property (and keeps the public name `balance`).

WHAT EACH ONE DOES (the summary)

    decorator          role      triggered by               required?
    -----------------  --------  -------------------------  -------------------------
    @property          getter    account.balance            yes — the base
    @balance.setter    setter    account.balance = value    no — omit ⇒ read-only
    @balance.deleter   deleter   del account.balance        no — rarely needed

  - Getter only  → read-only computed attribute (like `is_overdrawn`); assigning
    to it raises AttributeError.
  - Add a setter → assignment works and can validate (reject negatives, etc.).
  - Add a deleter → `del` runs your cleanup; with no deleter, `del` raises
    AttributeError.

WHEN YOU'D USE A DELETER (it's rare)

Only when `del obj.attr` should DO something, not just drop data. The clearest
case is cache invalidation — "forget the cached result, recompute next time":

    class Report:
        def __init__(self, rows):
            self.rows = rows
            self._summary = None

        @property
        def summary(self):
            if self._summary is None:
                self._summary = sum(self.rows)   # pretend this is expensive
            return self._summary

        @summary.deleter
        def summary(self):
            self._summary = None                 # drop the cached value

    r = Report([1, 2, 3])
    r.summary          # computes → 6
    r.rows.append(10)  # data changed; cache is now stale
    del r.summary      # invalidate
    r.summary          # recomputes → 16

(The other real case is releasing a resource — close a connection/file in the
deleter. In practice most teams expose an explicit `.invalidate()` / `.close()`
method instead, because `del obj.attr` running logic surprises readers.)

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

@dataclass vs PYDANTIC (BaseModel) — the one difference that matters: VALIDATION.
(Pydantic is a third-party lib, `pip install pydantic` — not stdlib, so the
snippets below are illustrative; we don't import it in this course file, which is
stdlib-only.)

  - @dataclass does NOT check types. The annotations are advisory only — nobody
    enforces them at runtime:
        @dataclass
        class Point:
            x: int
            y: int
        Point(x="hello", y=[1, 2])   # runs fine! no error — dataclass never checks
    It just generates __init__/__repr__/__eq__ from the field names.

  - Pydantic VALIDATES and COERCES against the annotations when you construct it:
        from pydantic import BaseModel
        class User(BaseModel):
            name: str
            age: int
        User(name="Al", age="30")    # age coerced str->int  -> age == 30
        User(name="Al", age="abc")   # raises ValidationError (not a valid int)
    Plus it gives you: parsing from dict/JSON, serialization (`.model_dump()`,
    `.model_dump_json()`), field constraints (`Field(gt=0)`), nested models, and
    JSON-schema generation. FastAPI uses Pydantic for request/response models.

  RULE OF THUMB:
    @dataclass → internal, TRUSTED data (value objects/DTOs inside your code);
                 zero dependencies; no validation cost. Stdlib.
    Pydantic   → the BOUNDARY: UNTRUSTED/external input (HTTP bodies, config
                 files, env vars, third-party JSON). Validate once at the edge,
                 then trust it inside.

  Middle grounds: `@dataclass` + `__post_init__` for cheap manual validation with
  no dependency (see the Student example above); or Pydantic dataclasses (below).

  One-liner: dataclass = structure + boilerplate, no runtime type checking;
  Pydantic = structure + runtime validation/coercion/serialization, at the cost of
  a dependency and some overhead.

PYDANTIC DATACLASSES (`pydantic.dataclasses.dataclass`) — dataclass syntax WITH
Pydantic validation. You swap exactly ONE import; everything else is the same:

    from pydantic.dataclasses import dataclass   # NOT `from dataclasses import dataclass`

    @dataclass
    class Point:
        x: int
        y: int

    Point(x="3", y="4")    # coerced → Point(x=3, y=4)   (validated in __init__)
    Point(x="abc", y=1)    # raises ValidationError

  The field syntax you already know still works — `field(...)`, defaults,
  `__post_init__` — but the annotations are now ENFORCED at construction.

  Why it exists (vs BaseModel): the result is a REAL dataclass. `is_dataclass()`
  is True, and `dataclasses.fields()` / `dataclasses.asdict()` work, so it drops
  into any code that expects a stdlib dataclass. A `BaseModel` is NOT a dataclass,
  so it won't interop that way.

  So the three-way choice:
    stdlib   @dataclass  → dataclass semantics, NO validation, zero deps.
    pydantic @dataclass  → dataclass semantics + validation; best when you want
                           dataclass interop, or a one-line upgrade of existing
                           dataclasses to get type enforcement.
    pydantic BaseModel   → the richest surface (`.model_dump()`, JSON schema,
                           aliases, `@field_validator`, `model_config`,
                           serialization) → the default for API request/response.

  Notes:
    - PYDANTIC's field validation/coercion runs inside the auto-generated
      __init__; if you define a `__post_init__` hook it runs AFTER that, so your
      hook sees already-validated/coerced values.
    - Like BaseModel, Pydantic validates on construction but NOT on later
      attribute assignment unless you pass `config=ConfigDict(validate_assignment=True)`.
    - You can attach `Field(gt=0, ...)` constraints and `@field_validator`s just
      like on a BaseModel.
    - Pydantic is third-party (`pip install pydantic`); the snippets above are
      illustrative and NOT imported — this course file (day_03) is stdlib-only.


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

WHAT "COOPERATIVE" MEANS: no class hard-codes WHICH class runs next. Each class
just calls super(), which defers to the instance's MRO to pick the next one. They
"cooperate" by all honoring the same contract — (1) call super().__init__, and
(2) accept + forward **kwargs — so control flows down the whole MRO and each
ancestor runs EXACTLY ONCE. It only works if EVERY class plays along: a class that
calls a parent DIRECTLY (e.g. Base.__init__(self)) or skips super() is
NON-cooperative and breaks the chain.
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

WHY super() AND NOT A DIRECT CALL (the diamond problem): Base appears ONCE in the
MRO, so cooperative super() runs it once. If Left and Right instead called
Base.__init__(self) DIRECTLY, Child() would run Base.__init__ TWICE (once via each
path) — a real bug if __init__ opens a file, increments a counter, or allocates a
resource. Cooperating through super() collapses the diamond so each ancestor runs
once.

FIRST — THE TWO JOBS OF `*` AND `**` (the part that trips everyone up):
`**kwargs` means OPPOSITE things depending on WHERE it appears.
  - In a def (PACKING):    def f(*, a, **kwargs)  → bind `a`, then COLLECT every
    OTHER keyword argument into a dict named kwargs.
  - In a call (UNPACKING):  f(**kwargs)            → EXPLODE that dict back into
    keyword args. If kwargs == {"fmt": "yaml"}, then f(**kwargs) IS f(fmt="yaml").
And a lone `*` in a def (def f(self, *, a, ...)) means "everything after me is
KEYWORD-ONLY" — callers must pass by name (f(a=1), not f(1)). That name-matching
is what makes the pack/unpack line up.

So ONE shrinking "envelope" of leftover keywords rides up the MRO — each class
PACKS the leftovers on the way in, and UNPACKS them into its super() call on the
way out:

    Document(title="Report", fmt="yaml", created_at="2026-07-12")
    Document      keeps title       → forwards {fmt, created_at}
    Serializable  keeps fmt         → forwards {created_at}
    Timestamped   keeps created_at  → forwards {}
    Base          keeps nothing     → object()   ✓ (envelope must be EMPTY here)

If a keyword NOBODY names rides all the way to object.__init__(), you get
`TypeError: object.__init__() takes no arguments` — the classic "a kwarg nobody
consumed" error.

PASSING CONSTRUCTOR ARGS — the **kwargs "peel and forward" idiom: cooperative multiple inheritance
only works if every __init__ has a COMPATIBLE signature. Each class consumes the
keyword it understands and forwards the rest up the MRO:

    class Base:
        def __init__(self, **kwargs):
            super().__init__(**kwargs)           # ends at object() with nothing left

    class Serializable(Base):
        def __init__(self, *, fmt="json", **kwargs):
            self.fmt = fmt
            super().__init__(**kwargs)            # forward the rest

    class Timestamped(Base):
        def __init__(self, *, created_at=None, **kwargs):
            self.created_at = created_at
            super().__init__(**kwargs)

    class Document(Serializable, Timestamped):
        def __init__(self, *, title, **kwargs):
            self.title = title
            super().__init__(**kwargs)

    Document(title="Report", fmt="yaml", created_at="2026-07-12")
    # MRO: Document -> Serializable -> Timestamped -> Base -> object
    # each __init__ consumes its own kwarg, forwards the rest; every class runs once.

REQUIREMENTS for cooperation:
  1. EVERY class in the hierarchy calls super().__init__ (one that doesn't breaks it).
  2. Signatures are compatible — the `*, **kwargs` peel-and-forward pattern above.
  3. A common ancestor finally STOPS forwarding — object.__init__() takes no args,
     so nothing should reach it with leftover kwargs.
  4. Trust the MRO (Cls.__mro__), not your intuition about "the parent".

CONSUMED ARGUMENT vs SHARED self STATE (a subtle but important distinction):
"Is a value taken by one class available to a LATER class in the chain?" Two
different answers:

  - As a forwarded ARGUMENT: NO. Once a class names a keyword (e.g. Timestamped's
    `created_at`), it is PEELED OFF the kwargs envelope, so super().__init__(**kwargs)
    no longer carries it. Base never receives `created_at` as an argument. (If you
    WANT it to flow onward, don't name it — leave it in **kwargs.)

  - As instance STATE (self.created_at): YES, but ORDER-DEPENDENT. Every __init__
    runs on the SAME object, so self.created_at set by Timestamped is visible to
    Base — but ONLY if Base runs AFTER the assignment:

        class Timestamped(Base):
            def __init__(self, *, created_at=None, **kwargs):
                self.created_at = created_at   # (1) assign FIRST
                super().__init__(**kwargs)     # (2) THEN Base runs -> can read it

    Flip those two lines (super() first, assign after) and Base runs BEFORE
    self.created_at exists -> AttributeError.

  DESIGN NOTE: even when it works, a base reading a subclass-set attribute is a
  smell — a plain Base() (no Timestamped in the chain) wouldn't have it. Rule:
  a class should only read self.<x> that it, or something guaranteed to run first,
  sets. If Base truly needs the value, make it a Base PARAMETER and let it flow in.

  AFTER CONSTRUCTION (in regular methods) the story flips to "always yes." All
  classes in a multiple-inheritance hierarchy share ONE self, so once the object
  is fully built EVERY attribute any class set coexists on it. A METHOD defined in
  the base class can therefore read attributes set by derived classes:

      class Animal(ABC):                     # the base
          def describe(self):
              return f"{self.name}: {self.wing_span}, {self.speed}"
      # Flyer set self.wing_span, Swimmer set self.speed, yet Animal.describe()
      # reads both — after construction they all live on the same self.

  The order-dependency above is ONLY about the construction window (inside
  __init__, before the deeper classes have assigned). Once __init__ finishes,
  every attribute is present. (The smell caveat still holds: a base METHOD that
  hard-requires a subclass attribute breaks for a plain Base() — guard with
  hasattr/getattr or keep the read in the class that owns the attribute.)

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
