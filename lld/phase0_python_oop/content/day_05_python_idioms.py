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
HOW `yield` ACTUALLY WORKS — SUSPEND & RESUME (the mechanism)

WHY you need to understand this: a generator looks like a function, but it does
NOT run top-to-bottom and return once. Calling `fibonacci()` runs ZERO of the
body — it just hands you a generator OBJECT with the function frozen at the top.
The body only advances when someone calls `next()` on it (which `for` does under
the hood). Grasping the suspend/resume mechanism is what makes the "it remembers
where it was" behavior stop feeling like magic.

Step by step, for `g = fibonacci()`:

  1. `fibonacci()` builds a generator object. The function's FRAME — its local
     variables `a`, `b`, and the instruction pointer — is created but PAUSED at
     the very first line. Nothing has executed yet.
  2. `next(g)` RESUMES the frame. It runs until it hits `yield a`. At `yield`,
     the frame FREEZES exactly there: `a` and `b` keep their current values, and
     Python remembers we're parked at that yield. The yielded value is handed
     back to the caller.
  3. `next(g)` again RESUMES from the line AFTER the yield — not from the top.
     `a, b = b, a + b` runs, the loop goes around, we hit `yield a` again, freeze
     again. Repeat forever.

So the local state (`a`, `b`) lives INSIDE the frozen frame between calls. That
is the whole trick: a generator is a function whose frame is kept alive and
resumed, instead of being destroyed on return. This is why it replaces a
hand-written Iterator class that would have stored `a`/`b` as instance
attributes — `yield` stores them in the frame for you.
"""


def demo_suspend_resume():
    def counter():
        print("  start")          # only prints on the FIRST next()
        n = 0
        while True:
            yield n               # freeze here, hand out n
            n += 1                # resumes HERE on the next next()

    g = counter()                 # body not run yet — no "start" printed
    first = next(g)               # prints "start", runs to yield → 0
    second = next(g)              # resumes after yield: n += 1, yield → 1
    return first, second          # (0, 1)


"""
ONE-SHOT EXHAUSTION — the #1 generator gotcha

A generator is SINGLE-USE. Once you've consumed it to the end, the frame is
dead — re-iterating yields NOTHING (it does not restart). This bites people who
treat a generator like a list. A list is a stored collection you can walk over
and over; a generator is a one-time stream of "here's the next value, then I'm
gone."

  nums_list = [x * x for x in range(3)]     # a LIST — re-iterable
  sum(nums_list)   → 5
  sum(nums_list)   → 5   ✅ same answer, the list is still there

  nums_gen = (x * x for x in range(3))      # a GENERATOR — one-shot
  sum(nums_gen)    → 5
  sum(nums_gen)    → 0   ❌ already exhausted! nothing left to yield

The trap in real code — passing a generator somewhere that iterates it twice:

    def report(rows):
        total = sum(r["amt"] for r in rows)   # first pass drains `rows`...
        count = len(list(rows))               # ...second pass sees nothing → 0

  Call report with a generator and `count` is 0. Fixes: materialize once with
  `rows = list(rows)` at the top, or accept the value eagerly. Rule of thumb: if
  a value must be traversed more than once, it should be a list, not a generator.
"""


def is_exhausted_demo():
    gen = (x * x for x in range(3))
    first_pass = list(gen)        # [0, 1, 4] — drains the generator
    second_pass = list(gen)       # []        — nothing left, one-shot
    return first_pass, second_pass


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
HOW @contextmanager MAPS A GENERATOR ONTO __enter__/__exit__

WHY this is worth understanding: a real context manager is a class with
`__enter__` and `__exit__` methods. `@contextmanager` lets you write one as a
single generator instead — but only if you follow two rules, and they only make
sense once you see how the `with` statement drives the generator.

The mechanism, for `with managed_resource("db") as r:`:

  1. `__enter__`  →  the decorator calls `next()` on your generator, running the
     body UP TO the `yield`. Whatever you `yield` becomes the `as r` value. The
     generator is now FROZEN at the yield (same suspend mechanism as above),
     holding the open resource alive in its frame.
  2. the `with` body runs, using `r`.
  3. `__exit__`  →  the decorator resumes your generator PAST the yield, running
     the code after it (the `finally`/cleanup). Then the generator finishes.

RULE 1 — EXACTLY ONE yield. Zero yields means there's no point to hand back to
the body (RuntimeError). Two yields means `__exit__` would resume into a SECOND
yield and the manager would try to "enter" twice — also a RuntimeError. The
single yield is the seam between setup (before) and teardown (after).

RULE 2 — an exception in the `with` body is THROWN INTO the generator AT the
yield. This is the key insight. If the body raises, `__exit__` does not just
call `next()` — it calls `gen.throw(exc)`, which makes the `yield` expression
itself RAISE that exception inside your generator. That is precisely why wrapping
the yield in `try/except/finally` gives you `__exit__` semantics for free:

    try:
        yield name          # body's exception re-raises HERE
    except Exception:
        ...                 # this IS your __exit__ error-handling branch
        raise               # re-raise to propagate (or swallow to suppress)
    finally:
        release(name)       # this ALWAYS runs — guaranteed cleanup

  So `except` around the yield = "handle an error from the with-block," and
  `finally` around the yield = "cleanup that runs whether or not it errored."
  The generator body literally reads as enter-code / yield / exit-code.
"""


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
# - PEP 8 -- the idiomatic style conventions this lesson leans on
#   https://peps.python.org/pep-0008/
# =============================================================================
