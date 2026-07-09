"""
=============================================================================
MODULE 0.1: Python Classes vs Java Classes
=============================================================================

GOAL: Understand how Python's class model differs from Java's.
      If you're coming from Java, these are the key shifts.

=============================================================================
1. CLASS BASICS — self is explicit
=============================================================================

In Java, `this` is implicit:
    class Dog { String name; Dog(String name) { this.name = name; } }

In Python, `self` is the FIRST parameter of every instance method:
"""


class Dog:
    def __init__(self, name):
        self.name = name         # self is explicit

    def bark(self):              # self must be listed
        return f"{self.name} says Woof!"


"""
=============================================================================
2. __init__ IS NOT A CONSTRUCTOR
=============================================================================

Java constructors create AND initialize. Python separates these:
  - __new__(cls)  → creates the instance (rarely overridden)
  - __init__(self) → initializes the instance (what you write 99% of the time)

__init__ receives an ALREADY CREATED object (self) and sets it up.

WHO CALLS WHOM — the order is NOT what you'd guess:
  __init__ does NOT call __new__. Neither calls the other. When you CALL a
  class (Singleton("first")), Python's metaclass machinery (type.__call__)
  runs both, in this fixed order:

      def __call__(cls, *args, **kwargs):       # what `Singleton(...)` triggers
          obj = cls.__new__(cls, *args, **kwargs)   # STEP 1: create the object
          if isinstance(obj, cls):
              cls.__init__(obj, *args, **kwargs)    # STEP 2: initialize it
          return obj

  __new__ MUST run first: __init__(self, ...) needs a `self` to work on, and
  `self` is the object that __new__ builds. You can't initialize something
  that doesn't exist yet. So creation (__new__) always precedes setup (__init__).

WHAT ARE *args, **kwargs (in __new__ above)?
  - *args   collects extra POSITIONAL args into a tuple:  f(1, 2) -> args=(1, 2)
  - **kwargs collects extra KEYWORD args into a dict:      f(a=1) -> kwargs={"a":1}
  type.__call__ forwards WHATEVER you passed the class to BOTH __new__ and
  __init__. Singleton.__new__ doesn't actually use the value — only __init__
  does — so *args/**kwargs let __new__ "swallow and ignore" anything passed.
  Without them, `def __new__(cls):` would raise TypeError when given "first".

WHY THIS MATTERS — Singleton via __new__:
  Because __new__ controls INSTANCE CREATION (before __init__), you can
  override it to return the SAME instance every time — making a Singleton.
"""


class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y


class Singleton:
    """Override __new__ to ensure only ONE instance is ever created."""
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            # Only create a new instance if one doesn't exist yet
            cls._instance = super().__new__(cls)
        return cls._instance       # always return the SAME object

    def __init__(self, value=None):
        # ⚠️ __init__ is called EVERY time Singleton() is used,
        # even though __new__ returns the same object.
        # Guard against re-initialization:
        if not hasattr(self, "_initialized"):
            self.value = value
            self._initialized = True


# s1 = Singleton("first")
# s2 = Singleton("second")
# s1 is s2       → True   (SAME object — "second" reuses what "first" created)
# s1.value       → "first" (not overwritten because of the guard)
# s2.value       → "first" (the "second" you passed is thrown away!)

"""
HOW IT WORKS step by step:
  1. Singleton("first")
     → __new__ runs: _instance is None, so create a new object, store it
     → __init__ runs: _initialized not set, so set value="first"

  2. Singleton("second")
     → __new__ runs: _instance already exists, return the SAME object from step 1
       (nothing new is allocated — you get back the very object made for "first")
     → __init__ STILL runs (it fires on EVERY call!): but _initialized is already
       True, so the guard skips — value stays "first" and "second" is discarded

This is only possible because Python SEPARATES creation (__new__) from
initialization (__init__). In Java, the constructor does both — so you'd
need a static getInstance() method or an enum to achieve a Singleton.

You'll see more Singleton approaches (metaclass, decorator) in Module 2.5.


FORWARD REFERENCE — choosing a DIFFERENT object based on config:
  The same "__new__ controls creation" idea powers the FACTORY pattern: pick
  which class to instantiate from a config value. Three approaches, in order
  of preference:
    1. Factory function   — a plain function with if/elif returning the class
    2. Registry / dispatch — a {name: class} dict (relies on "classes are
                             objects", section 7); scales best, favors
                             open/closed. This is the interview-preferred one.
    3. __new__ dispatch    — the base class's __new__ returns a subclass.
                             Clever, but note the trap: type.__call__ still
                             calls __init__ with the SAME args on the returned
                             subclass, so every subclass's __init__ must accept
                             that signature.
  Full treatment lands with the Factory pattern in Module 2.x. Sketch:

      registry = {"json": JsonExporter, "csv": CsvExporter}  # classes as values
      def make_exporter(config):
          return registry[config["format"]]()                # look up, then call
"""


"""
=============================================================================
3. INSTANCE vs CLASS vs STATIC METHODS
=============================================================================

Java has instance methods, static methods, and no direct equivalent of
classmethods. Python has all three:

  instance method  — def method(self):      — accesses instance via self
  class method     — @classmethod def(cls): — accesses class via cls
  static method    — @staticmethod def():   — no access to self or cls

KEY INSIGHT: @classmethod is Python's way to create alternative constructors.
"""


class Date:
    def __init__(self, year, month, day):
        self.year = year
        self.month = month
        self.day = day

    @classmethod
    def from_string(cls, date_string):
        """Alternative constructor — like Java's overloaded constructors."""
        year, month, day = map(int, date_string.split("-"))
        return cls(year, month, day)

    @classmethod
    def today(cls):
        """Another alternative constructor."""
        from datetime import date
        d = date.today()
        return cls(d.year, d.month, d.day)

    @staticmethod
    def is_valid_date(year, month, day):
        """Utility — doesn't need self or cls."""
        return 1 <= month <= 12 and 1 <= day <= 31

    def display(self):
        """Instance method — uses self."""
        return f"{self.year}-{self.month:02d}-{self.day:02d}"


"""
ALTERNATIVE CONSTRUCTORS EXPLAINED — why @classmethod, in depth:

THE PROBLEM:
  __init__ takes three ints:  Date(2025, 6, 15). But real data arrives in
  other shapes — a string "2025-06-15", or "right now". In Java you'd add an
  OVERLOADED constructor Date(String s). Python FORBIDS two methods with the
  same name (the second just overwrites the first), so you can't have two
  __init__s. The Pythonic fix: a @classmethod that builds and returns a Date.
  That is all "alternative constructor" means — a method OTHER than __init__
  whose job is to hand you a finished object.

from_string, line by line:
    @classmethod
    def from_string(cls, date_string):
        year, month, day = map(int, date_string.split("-"))
        return cls(year, month, day)
  - @classmethod    → first param is the CLASS (cls), not an instance (self).
                      Here cls IS Date.
  - .split("-")     → "2025-06-15" -> ["2025", "06", "15"]  (still strings)
  - map(int, ...)   → applies int() to each -> 2025, 6, 15   (now ints)
  - year,month,day= → unpacks the three values
  - return cls(...) → THE KEY LINE. cls(y, m, d) == Date(2025, 6, 15): it runs
                      the normal constructor (__new__ then __init__) and returns
                      the finished object.
  Call it on the CLASS, since no instance exists yet — making one is the point:
      d = Date.from_string("2025-06-15")

today, same idea, different input:
  Its "input" isn't a string — it's the current system date. It asks the stdlib
  date.today() for y/m/d, then does the same return cls(...). Call: Date.today().

WHY cls INSTEAD OF HARDCODING Date?
  return Date(...) would work, but return cls(...) is inheritance-safe. If a
  subclass USDate(Date) calls USDate.from_string(...), cls is USDate, so you get
  back a USDate. Hardcoding Date would wrongly return a plain Date.

MENTAL MODEL — all three give you a Date, they differ in INPUT SHAPE:
  Date(2025, 6, 15)              primary constructor    (canonical form)
  Date.from_string("2025-06-15") alt constructor        (string -> convert -> cls)
  Date.today()                   alt constructor        (no input; sources itself)
  This is Python's replacement for Java's overloaded constructors: ONE __init__,
  plus as many @classmethod factories as you need. Real stdlib examples:
  datetime.fromtimestamp(...), datetime.now(), dict.fromkeys(...).


When to use which:
  - Instance method:  needs to read/modify the specific object
  - Class method:     needs the class itself (alternate constructors, factory)
  - Static method:    pure utility, doesn't need the object or class at all

REAL-WORLD STDLIB EXAMPLES:
  datetime.fromtimestamp(ts)     → classmethod
  datetime.now()                 → classmethod
  str.maketrans()                → staticmethod
"""


"""
=============================================================================
4. NO ACCESS MODIFIERS — Convention Only
=============================================================================

Java: public, private, protected, default(package)
Python: NOTHING enforced. Everything is public.

WHY THIS MATTERS — if nothing is enforced, why care about the conventions?
You'll use them every day for two concrete reasons:
  - To communicate intent. A leading underscore (_balance) is a sign that reads
    "internal — don't depend on this from outside." It's the only encapsulation
    signal Python gives you, so teams rely on it to mark public API vs private
    detail. Your reviewer and linter both read it; the interpreter ignores it.
  - To prevent a real bug. Double-underscore name mangling (__pin) isn't about
    secrecy — it's about avoiding accidental collisions. If a subclass defines
    its OWN __pin, mangling keeps the two from clobbering each other, so a base
    class's private state stays private to that class. That's the one case where
    the "convention" actually has teeth — watch it happen in the example below.

CONVENTIONS:
  name          — public (use freely)
  _name         — "internal" / "protected" (don't touch from outside)
  __name        — name mangling (avoid accidental override in subclasses)
  __name__      — dunder / magic methods (reserved for Python)

Name mangling example:
"""


class Account:
    def __init__(self, owner, balance):
        self.owner = owner          # public
        self._balance = balance     # convention: internal
        self.__pin = 1234           # mangled to _Account__pin

    def get_balance(self):
        return self._balance


a = Account("Alice", 1000)
# a.__pin          → AttributeError
# a._Account__pin  → 1234  (mangling exposed, but DON'T do this)
# a._balance       → 1000  (accessible, but convention says "don't")


"""
=============================================================================
5. NO INTERFACES — Duck Typing
=============================================================================

Java REQUIRES explicit interfaces:
  interface Flyable { void fly(); }
  class Bird implements Flyable { void fly() {...} }

Python uses DUCK TYPING — "If it walks like a duck and quacks like a duck,
it's a duck." No need to declare that you implement an interface.
"""


class Bird:
    def fly(self):
        return "Flapping wings"


class Airplane:
    def fly(self):
        return "Jet engines"


class Fish:
    def swim(self):
        return "Swimming"


def make_it_fly(thing):
    """Works with ANYTHING that has a fly() method. No interface needed."""
    return thing.fly()


# make_it_fly(Bird())     → works
# make_it_fly(Airplane()) → works
# make_it_fly(Fish())     → AttributeError at runtime (no compile-time check)


"""
This is POWERFUL but risky. For safety, Python offers two opt-in systems:
  1. ABC (Abstract Base Classes) — like Java interfaces, checked at instantiation
  2. Protocol (typing.Protocol) — structural typing, checked by type checkers

You'll learn both in Module 0.3.


=============================================================================
6. INHERITANCE — Single and Multiple
=============================================================================

Java: single class inheritance + multiple interface implementation
Python: MULTIPLE CLASS INHERITANCE (powerful but dangerous)
"""


class Animal:
    def __init__(self, name):
        self.name = name

    def speak(self):
        return "..."


class Mammal(Animal):
    def __init__(self, name, fur_color):
        super().__init__(name)     # ALWAYS call super().__init__()
        self.fur_color = fur_color


class Pet:
    def __init__(self, name, owner):
        super().__init__(name)
        self.owner = owner


class PetDog(Mammal, Pet):
    """Multiple inheritance — inherits from both Mammal and Pet."""
    pass


"""
METHOD RESOLUTION ORDER (MRO):
When PetDog calls a method, Python searches in C3 linearization order:
  PetDog → Mammal → Pet → Animal → object

Check with: PetDog.__mro__ or PetDog.mro()

FORWARD REFERENCE — this is just the appetizer. Day 3, section 5 goes deep:
  the classic diamond D(B, C), the C3 linearization RULES (not just the result),
  and the big non-obvious one — super() follows the MRO chain of the actual
  instance, NOT your static parent. So in a diamond, super() in the "left"
  branch calls the "right" branch, not the shared base. That surprise is a
  common interview question (see interview_questions.md, Microsoft).

RULE OF THUMB: Prefer composition over multiple inheritance.
Use multiple inheritance mainly for mixin classes.


=============================================================================
7. EVERYTHING IS AN OBJECT
=============================================================================

In Java: primitives (int, boolean) are NOT objects.
In Python: EVERYTHING is an object — ints, strings, functions, classes.
"""

x = 42
print(type(x))           # <class 'int'>
print(isinstance(x, object))  # True

print(type(Dog))          # <class 'type'>
print(isinstance(Dog, object))  # True — even classes are objects!


"""
This means you can:
  - Store classes in variables: cls = Dog
  - Pass classes as arguments: def create(cls): return cls("name")
  - Store classes in dicts: registry = {"dog": Dog, "cat": Cat}

This is the foundation for many design patterns being simpler in Python.


=============================================================================
KEY TAKEAWAYS: Java → Python Mental Model
=============================================================================

| Java                         | Python                              |
|------------------------------|-------------------------------------|
| this (implicit)              | self (explicit first parameter)     |
| Constructor                  | __init__ (initializer, not truly    |
|                              | a constructor)                      |
| static method                | @staticmethod                       |
| No equivalent                | @classmethod (alt constructors)     |
| public/private/protected     | Convention: _, __, no enforcement   |
| interface Foo { }            | Duck typing (or ABC/Protocol)       |
| Single class inheritance     | Multiple class inheritance          |
| Primitives ≠ objects         | Everything is an object             |
| Foo.class                    | type(foo) or foo.__class__          |
| instanceof                   | isinstance(obj, Class)              |
"""

if __name__ == "__main__":
    d = Date.from_string("2025-06-15")
    print(d.display())
    print(f"Valid? {Date.is_valid_date(2025, 13, 1)}")
    print(f"Today: {Date.today().display()}")

    print(f"\nBird flies: {make_it_fly(Bird())}")
    print(f"Airplane flies: {make_it_fly(Airplane())}")

    print(f"\nMRO of PetDog: {[c.__name__ for c in PetDog.__mro__]}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python Tutorial: Classes -- instance vs class attributes, methods,
#   inheritance, and how Python's object model differs from Java
#   https://docs.python.org/3/tutorial/classes.html
# - Python Language Reference: __mro__ -- the C3 linearization behind
#   multiple inheritance and super()
#   https://docs.python.org/3/reference/datamodel.html#object.__mro__
# - Python Glossary: duck typing -- why Python uses it instead of
#   Java-style interfaces
#   https://docs.python.org/3/glossary.html#term-duck-typing
# =============================================================================
