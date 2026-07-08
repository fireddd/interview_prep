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
# s1 is s2       → True  (same object!)
# s1.value       → "first" (not overwritten because of the guard)

"""
HOW IT WORKS step by step:
  1. Singleton("first")
     → __new__ runs: _instance is None, so create a new object, store it
     → __init__ runs: _initialized not set, so set value="first"

  2. Singleton("second")
     → __new__ runs: _instance already exists, return the SAME object
     → __init__ runs: _initialized is already True, so SKIP

This is only possible because Python SEPARATES creation (__new__) from
initialization (__init__). In Java, the constructor does both — so you'd
need a static getInstance() method or an enum to achieve a Singleton.

You'll see more Singleton approaches (metaclass, decorator) in Module 2.5.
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
