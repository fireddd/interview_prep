"""
=============================================================================
MODULE 0.2: Dunder (Magic) Methods
=============================================================================

GOAL: Master Python's double-underscore methods — the protocol that makes
      Python objects behave like built-in types.

Java equivalents: toString → __str__, equals → __eq__, hashCode → __hash__,
                  compareTo → __lt__, Iterable → __iter__

=============================================================================
1. STRING REPRESENTATION: __str__ vs __repr__
=============================================================================

__repr__  → unambiguous, for developers. Ideally eval(repr(obj)) recreates it.
__str__   → readable, for end users. Used by print() and str().

RULE: Always implement __repr__. Implement __str__ only if you want a
      different user-friendly output.
"""


class Product:
    def __init__(self, name, price):
        self.name = name
        self.price = price

    def __repr__(self):
        return f"Product({self.name!r}, {self.price})"

    def __str__(self):
        return f"{self.name}: ${self.price:.2f}"


# repr(Product("Laptop", 999))  → "Product('Laptop', 999)"
# str(Product("Laptop", 999))   → "Laptop: $999.00"
# print uses __str__, falling back to __repr__
# f-strings use __str__ by default, __repr__ with !r

"""
THE !r CONVERSION FLAG (used above in __repr__):
  In an f-string, {value} formats with str(); {value!r} formats with repr().
  Three flags exist:  !s -> str() (default)   !r -> repr()   !a -> ascii()

  Why !r matters inside __repr__ — it quotes strings:
      name = "Laptop"
      f"{name}"    -> Laptop     (str: bare characters, NO quotes)
      f"{name!r}"  -> 'Laptop'   (repr: WITH quotes)

  So f"Product({self.name!r}, {self.price})" produces:
      Product('Laptop', 999)      <- name is quoted, price (a number) is not

  This serves __repr__'s goal (line 16): eval(repr(obj)) should recreate the
  object. Product('Laptop', 999) is valid Python you could paste back; without
  !r you'd get Product(Laptop, 999), where `Laptop` is an undefined name.
  RULE OF THUMB: use !r for every field you interpolate into a __repr__.
"""


"""
=============================================================================
2. EQUALITY & HASHING: __eq__ and __hash__
=============================================================================

Java:  equals() + hashCode() must be consistent
Python: __eq__ + __hash__ must be consistent (same rule!)

CRITICAL RULES:
  - If you define __eq__, Python sets __hash__ = None (unhashable!)
  - You MUST define __hash__ if you want objects in sets/dict keys
  - Equal objects MUST have equal hashes
  - Unequal objects SHOULD have different hashes (for performance)

PRECISE RULE (the "= None" is NOT unconditional — common confusion):
  Defining __eq__ sets that class's __hash__ to None ONLY IF you don't also
  define __hash__ yourself. Writing your own __hash__ overwrites that None.
  Three outcomes:
    | What you define         | __hash__ becomes      | Hashable? |
    |-------------------------|-----------------------|-----------|
    | neither (object default)| identity-based hash   | yes       |
    | __eq__ only             | None  (Python sets it)| NO        |
    | __eq__ AND __hash__     | your __hash__         | yes       |

WHY Python does this (it's a guardrail, not a punishment):
  The invariant "equal objects MUST have equal hashes" powers sets/dicts (hash
  picks the bucket, == confirms). When you redefine __eq__ you change what
  "equal" means — but the inherited default __hash__ is IDENTITY-based (memory
  address), so two "equal" objects would get DIFFERENT default hashes and
  silently corrupt any set/dict. Rather than ship that bug, Python makes the
  type unhashable until you supply a consistent __hash__.

  STANDARD FIX (see Money.__hash__ below): hash a TUPLE of the SAME fields you
  compare in __eq__ -> "equal implies equal hash" comes for free.
"""


class BrokenMoney:
    """__eq__ WITHOUT __hash__ -> Python sets __hash__ = None -> unhashable."""
    def __init__(self, amount, currency):
        self.amount = amount
        self.currency = currency

    def __eq__(self, other):
        return (isinstance(other, BrokenMoney)
                and self.amount == other.amount
                and self.currency == other.currency)
    # NOTE: no __hash__ defined on purpose to show the failure.


# BrokenMoney(10, "USD") == BrokenMoney(10, "USD")  → True  (equality still works)
# hash(BrokenMoney(10, "USD"))   → TypeError: unhashable type: 'BrokenMoney'
# {BrokenMoney(10, "USD")}       → TypeError  (can't go in a set / dict key)
# BrokenMoney.__hash__           → None       (Python set it for us)
#
# Fix = add a __hash__, exactly what Money (below) does.


class Money:
    def __init__(self, amount, currency):
        self.amount = amount
        self.currency = currency

    def __eq__(self, other):
        if not isinstance(other, Money):
            return NotImplemented      # let Python try other.__eq__(self)
        return self.amount == other.amount and self.currency == other.currency

    def __hash__(self):
        return hash((self.amount, self.currency))

    def __repr__(self):
        return f"Money({self.amount}, {self.currency!r})"


# Money(10, "USD") == Money(10, "USD")  → True
# {Money(10, "USD"), Money(10, "USD")}  → one element (equal + same hash)

"""
IMPORTANT: Return NotImplemented (not NotImplementedError!) from __eq__
when you get an unknown type. This lets Python try the reverse comparison.


=============================================================================
3. ORDERING: __lt__, __le__, __gt__, __ge__
=============================================================================

Java:  Comparable<T> interface with compareTo()
Python: Implement __lt__ etc., OR use @functools.total_ordering

@total_ordering: you define __eq__ + ONE of (__lt__, __le__, __gt__, __ge__),
and Python fills in the rest.
"""

from functools import total_ordering


@total_ordering
class Version:
    def __init__(self, major, minor, patch):
        self.major = major
        self.minor = minor
        self.patch = patch

    def __eq__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return (self.major, self.minor, self.patch) == (other.major, other.minor, other.patch)

    def __lt__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return (self.major, self.minor, self.patch) < (other.major, other.minor, other.patch)

    def __hash__(self):
        return hash((self.major, self.minor, self.patch))

    def __repr__(self):
        return f"v{self.major}.{self.minor}.{self.patch}"


# v1 = Version(1, 2, 3)
# v2 = Version(1, 3, 0)
# v1 < v2  → True   (from __lt__)
# v1 >= v2 → False  (auto-generated by @total_ordering)
# sorted([v2, v1])  → [v1, v2]

"""
TUPLE COMPARISON TRICK: Python compares tuples element by element.
So (1, 2, 3) < (1, 3, 0) → True (because 2 < 3 at index 1).
Use this for clean multi-field comparisons.


=============================================================================
4. ARITHMETIC: __add__, __sub__, __mul__, etc.
=============================================================================

Make your objects support +, -, *, / operators.
Also: __radd__ (reverse add) for when your object is on the RIGHT side.
"""


class Vector:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def __add__(self, other):
        if isinstance(other, Vector):
            return Vector(self.x + other.x, self.y + other.y)
        return NotImplemented

    def __mul__(self, scalar):
        if isinstance(scalar, (int, float)):
            return Vector(self.x * scalar, self.y * scalar)
        return NotImplemented

    def __rmul__(self, scalar):
        return self.__mul__(scalar)

    def __abs__(self):
        return (self.x ** 2 + self.y ** 2) ** 0.5

    def __repr__(self):
        return f"Vector({self.x}, {self.y})"


# Vector(1, 2) + Vector(3, 4) → Vector(4, 6)
# Vector(1, 2) * 3            → Vector(3, 6)
# 3 * Vector(1, 2)            → Vector(3, 6) (uses __rmul__)
# abs(Vector(3, 4))           → 5.0


"""
=============================================================================
5. CONTAINER PROTOCOL: __len__, __getitem__, __iter__, __contains__
=============================================================================

Make your object behave like a list, dict, or other collection.

  len(obj)       → __len__
  obj[key]       → __getitem__
  for x in obj   → __iter__ (or falls back to __getitem__)
  x in obj       → __contains__ (or falls back to __iter__)
"""


class Deck:
    SUITS = ["♠", "♥", "♦", "♣"]
    RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]

    def __init__(self):
        self._cards = [f"{r}{s}" for s in self.SUITS for r in self.RANKS]

    def __len__(self):
        return len(self._cards)

    def __getitem__(self, index):
        return self._cards[index]

    def __contains__(self, card):
        return card in self._cards

    def __iter__(self):
        return iter(self._cards)

    def __repr__(self):
        return f"Deck({len(self)} cards)"


# deck = Deck()
# len(deck)          → 52
# deck[0]            → "2♠"
# deck[-1]           → "A♣"
# deck[0:3]          → ["2♠", "3♠", "4♠"]  (slicing works via __getitem__)
# "A♠" in deck       → True
# for card in deck:  → iterates all 52


"""
=============================================================================
6. CONTEXT MANAGER: __enter__ and __exit__
=============================================================================

Java:  try-with-resources → AutoCloseable.close()
Python: with statement → __enter__ + __exit__

The `with` block guarantees __exit__ is called, even on exception — that
guarantee is the whole point. Acquire the resource (file, DB connection,
lock) in __enter__, release it in __exit__, and the release happens no matter
how the block exits (normal return, `break`, or a raised exception).

The two hooks:
  __enter__(self):
    Runs on entry. Whatever it returns is bound to the `as` variable.

  __exit__(self, exc_type, exc_val, exc_tb):
    Runs on exit — always. Its three parameters describe HOW the block exited:
      exc_type  — the exception class, or None if the block finished normally
      exc_val   — the exception instance (None if there was no exception)
      exc_tb    — the traceback         (None if there was no exception)
    Return True to SUPPRESS the exception; return False/None to let it
    propagate. Watch the code below: it inspects exc_type, then returns False
    so the caller still sees the error.
"""


class DatabaseConnection:
    def __init__(self, db_url):
        self.db_url = db_url
        self.connected = False

    def __enter__(self):
        print(f"Connecting to {self.db_url}")
        self.connected = True
        return self                # returned value bound to `as` variable

    def __exit__(self, exc_type, exc_val, exc_tb):
        print(f"Disconnecting from {self.db_url}")
        self.connected = False
        if exc_type:
            print(f"Error occurred: {exc_val}")
        return False               # False = don't suppress the exception

    def query(self, sql):
        if not self.connected:
            raise RuntimeError("Not connected")
        return f"Result of: {sql}"


# with DatabaseConnection("postgres://localhost") as db:
#     print(db.query("SELECT 1"))
# → Connecting...
# → Result of: SELECT 1
# → Disconnecting...  (guaranteed, even if exception)

"""
=============================================================================
7. CALLABLE OBJECTS: __call__
=============================================================================

Make instances callable like functions — write `obj()` and Python runs
obj.__call__(...) under the hood. No Java equivalent.

WHY DO WE NEED THIS?
A plain function has no memory between calls and carries no configuration.
When you need something that is called like a function but ALSO holds state or
config, a __call__ object is the clean answer:
  - State across calls: a running average, a retry counter, a rate limiter —
    each call updates internal state. A bare function would have to reach for a
    global or a closure; __call__ keeps the state on the object, where you can
    still inspect it (avg.count, retry.attempts).
  - Configured behaviour: build `PercentageDiscount(10)` once, then call it
    like a function as many times as you want — the config (10%) lives on the
    instance instead of being passed on every call.
  - Callable AND object: it keeps everything a class gives you (attributes,
    methods, repr) while being callable, so it slots straight into the Strategy
    pattern — pass it anywhere a function is expected.
In short: reach for __call__ when the thing is conceptually "a function with
memory or configuration." The examples below are exactly those three cases.
"""


class Multiplier:
    def __init__(self, factor):
        self.factor = factor

    def __call__(self, value):
        return value * self.factor


double = Multiplier(2)
triple = Multiplier(3)
# double(5)  → 10
# triple(5)  → 15
# callable(double)  → True


# ── USE CASE 1: Stateful function (function with memory) ──────────────────

class RunningAverage:
    def __init__(self):
        self.total = 0
        self.count = 0

    def __call__(self, value):
        self.total += value
        self.count += 1
        return self.total / self.count


avg = RunningAverage()
# avg(10)  → 10.0   (10 / 1)
# avg(20)  → 15.0   (30 / 2)
# avg(30)  → 20.0   (60 / 3)


class RetryTracker:
    def __init__(self, max_retries):
        self.max_retries = max_retries
        self.attempts = 0

    def __call__(self):
        self.attempts += 1
        if self.attempts > self.max_retries:
            raise Exception(f"Max retries ({self.max_retries}) exceeded")
        print(f"Attempt {self.attempts}/{self.max_retries}")


retry = RetryTracker(max_retries=3)
# retry()  → Attempt 1/3
# retry()  → Attempt 2/3
# retry()  → Attempt 3/3
# retry()  → Exception: Max retries (3) exceeded


# ── USE CASE 2: Strategy pattern (pass callable objects) ──────────────────

class PercentageDiscount:
    def __init__(self, percent):
        self.percent = percent

    def __call__(self, price):
        return price * (1 - self.percent / 100)


class FlatDiscount:
    def __init__(self, amount):
        self.amount = amount

    def __call__(self, price):
        return max(0, price - self.amount)


class BuyOneGetOneFree:
    def __call__(self, price):
        return price / 2


def checkout(price, discount_strategy):
    final = discount_strategy(price)
    print(f"Original: {price}, Final: {final}")


# checkout(100, PercentageDiscount(20))    → Original: 100, Final: 80.0
# checkout(100, FlatDiscount(30))          → Original: 100, Final: 70
# checkout(100, BuyOneGetOneFree())        → Original: 100, Final: 50.0
# checkout(100, lambda p: p * 0.9)         → Works too — lambda is also callable


# ── USE CASE 3: Class-based decorator ─────────────────────────────────────

class CountCalls:
    def __init__(self, func):
        self.func = func
        self.call_count = 0

    def __call__(self, *args, **kwargs):
        self.call_count += 1
        print(f"[{self.func.__name__}] called {self.call_count} times")
        return self.func(*args, **kwargs)


@CountCalls
def say_hello(name):
    return f"Hello, {name}!"


# say_hello("Alice")   → [say_hello] called 1 times → Hello, Alice!
# say_hello("Bob")     → [say_hello] called 2 times → Hello, Bob!
# say_hello.call_count → 2


"""
WHAT IF SEVERAL FUNCTIONS ARE DECORATED WITH @CountCalls?
Each one gets its OWN counter. They never interfere. To see why, desugar the
decorator — `@CountCalls` above a `def` is *exactly* this:

    def say_hello(name): ...
    say_hello = CountCalls(say_hello)      # rebinds the name to an instance

So every `@CountCalls` runs `CountCalls(...)` once, at import time, and that
constructor call builds a fresh object with its own `self.call_count = 0`.
Two decorated functions are two unrelated instances that happen to share a
class. `say_hello` is no longer a function at all — it's a CountCalls object
that is callable.

    @CountCalls
    def greet(name): return f"Hi {name}"

    @CountCalls
    def farewell(name): return f"Bye {name}"

    greet("A"); greet("B"); farewell("A")
    # greet.call_count     → 2
    # farewell.call_count  → 1
    # greet is farewell    → False   (different objects)
    # type(greet)          → <class 'CountCalls'>   (not <class 'function'>)

The rule underneath: `call_count` is set in `__init__` as `self.call_count`,
so it's INSTANCE state — one slot per object. Nothing about the class is
shared between them except the code of the methods.

WANT A COUNTER SHARED ACROSS ALL DECORATED FUNCTIONS?
Then deliberately put it on the class, not the instance:

    class CountCalls:
        total_calls = 0                       # class attribute — one copy

        def __init__(self, func):
            self.func = func
            self.call_count = 0               # instance attribute — per object

        def __call__(self, *args, **kwargs):
            self.call_count += 1
            CountCalls.total_calls += 1       # note: CountCalls.…, not self.…
            return self.func(*args, **kwargs)

Write `CountCalls.total_calls += 1`, never `self.total_calls += 1`. The latter
reads the class value, adds one, and then *creates an instance attribute* that
shadows the class one — so each object silently drifts off with its own copy.

TWO GOTCHAS WORTH KNOWING (both bite in interviews)

1. Metadata is lost. The name `say_hello` now points at a CountCalls object,
   and that object has no `__name__` or `__doc__`:
       say_hello.__name__   → AttributeError
   Inside `__call__` we print `self.func.__name__`, which works because the
   *wrapped function* still has it. Fix the outer object with
   `functools.update_wrapper(self, func)` in `__init__` (the class-decorator
   equivalent of `@functools.wraps`).

2. It breaks on methods. Decorate a method and calls lose `self`:

       class Svc:
           @CountCalls
           def greet(self, name): ...

       Svc().greet("x")   → TypeError: greet() missing 1 required
                            positional argument: 'name'

   Why: `Svc.greet` is a CountCalls *instance*, not a function. Functions are
   descriptors — `obj.method` triggers `function.__get__` which binds `obj` as
   the first argument. Our class implements `__call__` but not `__get__`, so
   no binding happens and `"x"` lands in the `self` slot. The fix is to make
   it a descriptor too:

       def __get__(self, obj, objtype=None):
           from functools import partial
           return partial(self.__call__, obj)   # re-attach the instance

   (Which is also why function-based decorators — a plain closure returning a
   plain function — are the safer default. The returned wrapper *is* a
   function, so descriptor binding just works.)
"""


import time


class RateLimiter:
    def __init__(self, min_interval_seconds):
        self.min_interval = min_interval_seconds
        self.last_called = 0

    def __call__(self, func):
        def wrapper(*args, **kwargs):
            now = time.time()
            elapsed = now - self.last_called
            if elapsed < self.min_interval:
                print(f"Rate limited! Wait {self.min_interval - elapsed:.1f}s")
                return None
            self.last_called = now
            return func(*args, **kwargs)
        return wrapper


@RateLimiter(min_interval_seconds=2)
def call_api(endpoint):
    print(f"Calling {endpoint}")


# call_api("/users")    → Calling /users
# call_api("/users")    → Rate limited! Wait 1.8s
# time.sleep(2)
# call_api("/users")    → Calling /users


"""
HOW THIS __call__-AS-A-DECORATOR WORKS (read once, the confusion disappears)

The PARENTHESES matter. `@RateLimiter(min_interval_seconds=2)` has `(...)`, so it
is a PARAMETERIZED decorator (a decorator that takes config). That forces one
extra layer compared to a bare `@SomeClass`. Desugar the `@` line completely —
give every object its own name, nothing hidden:

    # A: RateLimiter          -> the CLASS object itself
    # B: original_call_api     -> the function you wrote (def call_api)

    rl       = RateLimiter(min_interval_seconds=2)   # C: creates ONE new object
    wrapper  = rl.__call__(original_call_api)         # D: rl builds & returns a func
    call_api = wrapper                               # the name now points at D

FOUR DISTINCT OBJECTS — and "the instance" means exactly ONE of them:

    | Tag | Name              | type(...)   | What it is                        |
    |-----|-------------------|-------------|-----------------------------------|
    |  A  | RateLimiter       | type        | the CLASS (a factory/blueprint)   |
    |  B  | original_call_api | function    | your untouched def call_api       |
    |  C  | rl                | RateLimiter | THE INSTANCE  (state lives here)  |
    |  D  | wrapper           | function    | the closure that replaces call_api|

"The instance" = object C = `rl`, the single object that
`RateLimiter(min_interval_seconds=2)` returns.
  - type(rl) is RateLimiter  -> True   (it is an instance OF the class)
  - it is NOT the class A, NOT the wrapper D, NOT the original function B
  - it holds the state: rl.min_interval == 2, rl.last_called == 0
  - it is built exactly ONCE, at decoration/import time; each separate
    @RateLimiter(...) you write makes its own separate rl.

WHERE `self` FITS: inside __call__, `self` IS object C (rl). The inner `wrapper`
closes over that same `self`, so all three are the SAME object:
    the rl returned by RateLimiter(2)   ==   self in __call__   ==   self in wrapper
    (rl is self  ->  True; they share one id()).
That identity is the whole mechanism: state lives on C (rl); the wrapper D reads
it back via the closed-over self (self.last_called) on every real call.

THREE LAYERS OF "CALLABLE", stated without ambiguity:
    1. factory : A `RateLimiter` (the class)  — called as RateLimiter(2)      -> produces C
    2. decorator: C `rl`  (instance of the class) — called as rl(B) i.e. rl.__call__(B) -> produces D
    3. stand-in : D `wrapper` (a function)    — called as call_api("/users") -> runs the check, calls B or returns None

Contrast with the earlier `@CountCalls` (no parens): there __init__ received the
FUNCTION and __call__ was the per-call logic (2 layers). With parens here,
__init__ receives the CONFIG and __call__ receives the FUNCTION and returns a
wrapper (3 layers). Rule of thumb: parentheses on a decorator = one more layer.

NOTE — this is teaching plumbing, not a production limiter: it isn't thread-safe
(check-then-set race on last_called), it DROPS calls (returns None) instead of
blocking/raising, and uses wall-clock time.time() (time.monotonic() is safer).
The real algorithms (token bucket / sliding window) and thread-safe versions are
built in day_40_rate_limiter.py and day_87_thread_safe_rate_limiter.py.


=============================================================================
COMPLETE DUNDER REFERENCE TABLE
=============================================================================

| Category       | Dunder              | Triggered by           | Java equivalent    |
|----------------|---------------------|------------------------|--------------------|
| String         | __repr__            | repr(obj), debug       | toString()         |
| String         | __str__             | str(obj), print(obj)   | toString()         |
| Equality       | __eq__              | obj == other           | equals()           |
| Hashing        | __hash__            | hash(obj), sets, dicts | hashCode()         |
| Ordering       | __lt__, __le__, etc | <, <=, >, >=          | compareTo()        |
| Arithmetic     | __add__, __sub__    | +, -                   | N/A (no overload)  |
| Container      | __len__             | len(obj)               | size()             |
| Container      | __getitem__         | obj[key]               | get(key)           |
| Container      | __iter__            | for x in obj           | iterator()         |
| Container      | __contains__        | x in obj               | contains()         |
| Context mgr    | __enter__/__exit__  | with obj as x:         | AutoCloseable      |
| Callable       | __call__            | obj(args)              | N/A                |
| Creation       | __new__             | before __init__        | N/A                |
| Attribute      | __getattr__         | obj.missing_attr       | N/A                |
| Boolean        | __bool__            | bool(obj), if obj:     | N/A                |
"""

if __name__ == "__main__":
    p = Product("Laptop", 999.99)
    print(f"repr: {repr(p)}")
    print(f"str:  {p}")

    m1 = Money(100, "USD")
    m2 = Money(100, "USD")
    print(f"\n{m1} == {m2}: {m1 == m2}")
    print(f"In set: {len({m1, m2})} unique")

    v1 = Version(2, 1, 0)
    v2 = Version(2, 0, 5)
    print(f"\n{v1} > {v2}: {v1 > v2}")
    print(f"sorted: {sorted([v1, v2, Version(1, 0, 0)])}")

    vec = Vector(3, 4)
    print(f"\n{vec} * 2 = {vec * 2}")
    print(f"|{vec}| = {abs(vec)}")

    deck = Deck()
    print(f"\n{deck}")
    print(f"First 5: {deck[0:5]}")
    print(f"A♠ in deck: {'A♠' in deck}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python Language Reference: Special method names -- the full catalog
#   of dunder hooks (__init__, __repr__, __eq__, __hash__, ...)
#   https://docs.python.org/3/reference/datamodel.html#special-method-names
# - Python Language Reference: Emulating numeric types -- __add__,
#   __mul__, __abs__ and the operator-overloading dispatch rules
#   https://docs.python.org/3/reference/datamodel.html#emulating-numeric-types
# - Fluent Python (Ramalho), Ch. 1 "The Python Data Model" -- how dunder
#   methods make your objects behave like built-ins
# =============================================================================
