"""
=============================================================================
MODULE 0.5: Python Idioms That Replace Patterns
=============================================================================

GOAL: Know which GoF patterns are BUILT INTO Python's language features.
      Don't implement a complex pattern when Python has a one-liner.

=============================================================================
1. GENERATORS REPLACE THE ITERATOR PATTERN
=============================================================================

Java Iterator pattern: create an Iterator class with hasNext() + next().
Python: just use `yield`. That's it.
"""


def fibonacci():
    """Infinite fibonacci generator — replaces a stateful Iterator class."""
    a, b = 0, 1
    while True:
        yield a
        a, b = b, a + b


# for num in fibonacci():
#     if num > 100: break
#     print(num)

# LAZY: values computed one at a time, no list in memory


def read_large_file(path):
    """Process a file line by line without loading it all into memory."""
    with open(path) as f:
        for line in f:
            yield line.strip()


def chunks(lst, size):
    """Split a list into fixed-size chunks."""
    for i in range(0, len(lst), size):
        yield lst[i:i + size]


# list(chunks([1,2,3,4,5,6,7], 3))  → [[1,2,3], [4,5,6], [7]]


"""
yield from — delegate to another generator:
"""


def flatten(nested):
    for item in nested:
        if isinstance(item, list):
            yield from flatten(item)    # recurse into sub-lists
        else:
            yield item


# list(flatten([1, [2, [3, 4]], 5]))  → [1, 2, 3, 4, 5]


"""
GENERATOR EXPRESSIONS — like list comprehensions but lazy:

  [x**2 for x in range(10)]     → list (all in memory)
  (x**2 for x in range(10))     → generator (lazy, one at a time)

  sum(x**2 for x in range(1000000))  → efficient, no list created


=============================================================================
2. CONTEXT MANAGERS REPLACE TEMPLATE METHOD (for resource management)
=============================================================================

Template Method pattern for resource management:
  1. Acquire resource
  2. Do work (varies)
  3. Release resource (guaranteed)

Python's `with` statement handles this natively.
"""

from contextlib import contextmanager


@contextmanager
def managed_resource(name):
    """Creates a context manager from a generator function."""
    print(f"Acquiring {name}")
    try:
        yield name                # everything before yield = __enter__
    except Exception as e:
        print(f"Error with {name}: {e}")
        raise
    finally:
        print(f"Releasing {name}")  # everything after yield = __exit__


# with managed_resource("database") as db:
#     print(f"Using {db}")
# → Acquiring database
# → Using database
# → Releasing database


@contextmanager
def transaction(connection):
    """Database transaction pattern — commit or rollback."""
    try:
        yield connection
        print("COMMIT")
    except Exception:
        print("ROLLBACK")
        raise


"""
contextlib also provides:
  - closing(thing)       — calls thing.close() on exit
  - suppress(Exception)  — ignores specified exceptions
  - redirect_stdout(f)   — redirects stdout to a file


=============================================================================
3. DECORATORS REPLACE PROXY/DECORATOR PATTERN
=============================================================================

GoF Decorator: Wrap an object in another object with the same interface.
Python @decorator: Wrap a function in another function.

For functions, Python's @decorator IS the Decorator/Proxy pattern:
"""

import functools
import time


def cache(func):
    """Caching proxy — memoizes function results."""
    memo = {}

    @functools.wraps(func)
    def wrapper(*args):
        if args not in memo:
            memo[args] = func(*args)
        return memo[args]
    wrapper.cache = memo
    return wrapper


@cache
def expensive_compute(n):
    time.sleep(0.01)
    return n ** 2


def log_calls(func):
    """Logging proxy — logs every call."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        print(f"Calling {func.__name__}({args}, {kwargs})")
        result = func(*args, **kwargs)
        print(f"  → returned {result}")
        return result
    return wrapper


def validate_positive(func):
    """Validation proxy — checks arguments."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        if any(a < 0 for a in args if isinstance(a, (int, float))):
            raise ValueError("All arguments must be positive")
        return func(*args, **kwargs)
    return wrapper


@log_calls
@validate_positive
def divide(a, b):
    return a / b


"""
BUILT-IN: functools.lru_cache — production-ready memoization:

  @functools.lru_cache(maxsize=128)
  def fibonacci(n):
      if n < 2: return n
      return fibonacci(n-1) + fibonacci(n-2)

  fibonacci(100)  → instant (cached)
  fibonacci.cache_info()  → hits, misses, size


=============================================================================
4. METACLASSES & __init_subclass__ FOR REGISTRATION PATTERNS
=============================================================================

Java Plugin pattern: manual registration with ServiceLoader or annotations.
Python: automatic registration with __init_subclass__ or metaclasses.

__init_subclass__ (Python 3.6+) — simplest approach:
"""


class Plugin:
    """Base class that auto-registers all subclasses."""
    _registry = {}

    def __init_subclass__(cls, plugin_name=None, **kwargs):
        super().__init_subclass__(**kwargs)
        name = plugin_name or cls.__name__.lower()
        Plugin._registry[name] = cls

    @classmethod
    def create(cls, name, *args, **kwargs):
        plugin_cls = cls._registry.get(name)
        if not plugin_cls:
            raise ValueError(f"Unknown plugin: {name}. Available: {list(cls._registry.keys())}")
        return plugin_cls(*args, **kwargs)


class JSONPlugin(Plugin, plugin_name="json"):
    def process(self, data):
        return f"JSON: {data}"


class XMLPlugin(Plugin, plugin_name="xml"):
    def process(self, data):
        return f"XML: {data}"


# Plugin.create("json").process("hello")  → "JSON: hello"
# No manual registration needed!


"""
HOW IT WORKS:
  When Python encounters `class JSONPlugin(Plugin, plugin_name="json"):`,
  it calls Plugin.__init_subclass__(cls=JSONPlugin, plugin_name="json")
  AUTOMATICALLY. No decorators, no manual registration.

METACLASSES — more powerful but rarely needed:
"""


class SingletonMeta(type):
    """Metaclass that makes any class a singleton."""
    _instances = {}

    def __call__(cls, *args, **kwargs):
        if cls not in cls._instances:
            cls._instances[cls] = super().__call__(*args, **kwargs)
        return cls._instances[cls]


class DatabaseConfig(metaclass=SingletonMeta):
    def __init__(self, host="localhost"):
        self.host = host


# DatabaseConfig("server1") is DatabaseConfig("server2")  → True (same instance)

"""
WHEN TO USE WHAT:
  __init_subclass__  → 95% of cases (registration, validation)
  Metaclass          → advan    ced (ORM, API builders, singleton)
  Descriptor         → attribute-level control

RULE: If you think you need a metaclass, you probably don't.
      Try __init_subclass__ first.


=============================================================================
5. __new__ FOR SINGLETON & FLYWEIGHT
=============================================================================

__new__ is called BEFORE __init__. It creates the instance.
Override it to control instance creation:
"""


class Singleton:
    """Only one instance ever exists."""
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, value=None):
        if not hasattr(self, '_initialized'):
            self.value = value
            self._initialized = True


"""
But the SIMPLEST singleton in Python is just a module:

  # config.py
  settings = {"debug": True, "db_url": "localhost"}

  # elsewhere
  from config import settings    # always the same dict object

Modules are imported ONCE and cached. That's a singleton for free.


=============================================================================
6. __slots__ FOR MEMORY OPTIMIZATION (FLYWEIGHT-LIKE)
=============================================================================

By default, Python stores instance attributes in a __dict__ (dictionary).
__slots__ replaces this with a fixed-size array — saves ~40% memory.
"""


class PointRegular:
    def __init__(self, x, y):
        self.x = x
        self.y = y


class PointSlotted:
    __slots__ = ("x", "y")

    def __init__(self, x, y):
        self.x = x
        self.y = y


import sys
r = PointRegular(1, 2)
s = PointSlotted(1, 2)
# sys.getsizeof(r) + sys.getsizeof(r.__dict__) → ~152 bytes
# sys.getsizeof(s)                              → ~56 bytes

"""
__slots__ TRADE-OFFS:
  ✅ ~40-60% less memory per instance
  ✅ Slightly faster attribute access
  ❌ Cannot add dynamic attributes
  ❌ Cannot use __dict__
  ❌ Inheritance gets tricky

USE WHEN: You have thousands/millions of small objects (game entities,
          pixels, data points, flyweight pattern).


=============================================================================
SUMMARY: Patterns You DON'T Need to Build in Python
=============================================================================

| GoF Pattern        | Python Built-in                          |
|--------------------|------------------------------------------|
| Iterator           | yield / generators                       |
| Template Method    | Context managers / higher-order functions |
| Decorator/Proxy    | @decorator / functools.wraps             |
| Singleton          | Module-level instance                    |
| Flyweight          | __slots__ / lru_cache                    |
| Strategy           | First-class functions / dict of callables|
| Command            | Closures / functools.partial             |
| Observer           | Callbacks / property setters             |
| Plugin Registry    | __init_subclass__                        |

Learn both the classic OOP pattern AND the Pythonic shortcut.
Use the pattern when you need STATE + complex BEHAVIOR.
Use the shortcut when a function or built-in feature suffices.
"""

if __name__ == "__main__":
    print("=== Generators ===")
    fib_10 = []
    for n in fibonacci():
        if n > 50:
            break
        fib_10.append(n)
    print(f"Fibonacci < 50: {fib_10}")

    print(f"Flatten: {list(flatten([1, [2, [3, 4]], [5, 6]]))}")

    print("\n=== Context Manager ===")
    with managed_resource("database") as r:
        print(f"  Working with {r}")

    print("\n=== Plugin Registry ===")
    for name in Plugin._registry:
        p = Plugin.create(name)
        print(f"  {name}: {p.process('data')}")

    print("\n=== Singleton ===")
    s1 = Singleton("first")
    s2 = Singleton("second")
    print(f"  Same? {s1 is s2}, value={s1.value}")

    print("\n=== Memory: slots vs regular ===")
    print(f"  Regular: {sys.getsizeof(r)} bytes + dict")
    print(f"  Slotted: {sys.getsizeof(s)} bytes (no dict)")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: contextlib -- context managers that replace manual
#   setup/teardown boilerplate
#   https://docs.python.org/3/library/contextlib.html
# - Fluent Python (Ramalho), Ch. 10 "Design Patterns with First-Class
#   Functions" -- using functions to collapse classic GoF patterns
# - PEP 8 -- the idiomatic style conventions this module leans on
#   https://peps.python.org/pep-0008/
# =============================================================================
