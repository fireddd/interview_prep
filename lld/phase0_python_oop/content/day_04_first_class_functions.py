"""
=============================================================================
MODULE 0.4: First-Class Functions & Closures
=============================================================================

GOAL: Understand that functions ARE objects in Python. This is THE key
      insight that makes many design patterns simpler or unnecessary.

WHY THIS MATTERS FOR DESIGN PATTERNS:
  Strategy pattern  → just pass a function
  Command pattern   → just pass a function or closure
  Template method   → just pass a function
  Factory           → just pass a callable class

=============================================================================
1. FUNCTIONS ARE OBJECTS
=============================================================================

In Java, you need Runnable, Callable, Function<T,R>, etc.
In Python, functions are first-class objects: pass, return, store them.
"""


def greet(name):
    return f"Hello, {name}!"


# Functions are objects — they have attributes
print(greet.__name__)     # "greet"
print(type(greet))        # <class 'function'>

# Assign to variable
say_hello = greet
print(say_hello("Alice")) # "Hello, Alice!"

# Store in collections
operations = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
}
print(operations["add"](3, 4))  # 7


# Pass as argument
def apply(func, value):
    return func(value)


print(apply(len, "hello"))    # 5
print(apply(str.upper, "hi")) # "HI"


# Return from function
def make_greeting(prefix):
    def greeter(name):
        return f"{prefix}, {name}!"
    return greeter


formal = make_greeting("Dear")
casual = make_greeting("Hey")
print(formal("Alice"))   # "Dear, Alice!"
print(casual("Bob"))     # "Hey, Bob!"


"""
=============================================================================
2. LAMBDA EXPRESSIONS
=============================================================================

Lambda = anonymous function. Single expression, no statements.
Java equivalent: (x) -> x * 2
"""

square = lambda x: x ** 2
add = lambda a, b: a + b

# Common with sorted, map, filter:
names = ["Charlie", "Alice", "Bob"]
sorted_names = sorted(names, key=lambda n: len(n))
# → ["Bob", "Alice", "Charlie"]

numbers = [1, 2, 3, 4, 5]
evens = list(filter(lambda x: x % 2 == 0, numbers))
# → [2, 4]

doubled = list(map(lambda x: x * 2, numbers))
# → [2, 4, 6, 8, 10]

"""
RULE: Use lambda for SHORT, ONE-LINE expressions only.
If it needs a name or is complex, use a regular def.

BAD:  callback = lambda x: (x.strip().lower().replace(" ", "_") if x else "")
GOOD: def normalize(x): ...


=============================================================================
3. CLOSURES
=============================================================================

A closure is a function that "remembers" variables from its enclosing scope,
even after that scope has finished executing.
"""


def make_counter(start=0):
    count = start

    def counter():
        nonlocal count    # needed to MODIFY the enclosed variable
        count += 1
        return count

    return counter


c = make_counter()
print(c())  # 1
print(c())  # 2
print(c())  # 3 — it remembers `count`!


"""
ASIDE — `nonlocal` vs `global` (the two "let me reassign an outer var" keywords):

By DEFAULT, a function can READ variables from any enclosing scope, but the
moment it ASSIGNS to a name, Python treats that name as a brand-new LOCAL.
So to reassign a variable that lives OUTSIDE the function, you must declare
which outer scope you mean:

  - `nonlocal x` → reassign `x` in the nearest ENCLOSING FUNCTION scope
                   (this is what closures use — see make_counter above).
  - `global x`   → reassign `x` at the MODULE (top-level / global) scope.

They are mutually exclusive: `nonlocal` needs an enclosing *function*,
`global` skips straight to module level. Reaching for `global` to mutate
shared state is usually a code smell — prefer returning values or a class.
"""

hits = 0    # a module-level (global) variable


def record_hit():
    global hits       # without this, `hits += 1` would make a NEW local and crash
    hits += 1
    return hits


print(record_hit())  # 1
print(record_hit())  # 2
print(hits)          # 2 — the MODULE-level `hits` was mutated (no closure involved)


def make_multiplier(factor):
    def multiply(x):
        return x * factor    # `factor` is captured from enclosing scope
    return multiply


double = make_multiplier(2)
triple = make_multiplier(3)
print(double(5))  # 10
print(triple(5))  # 15

"""
CLOSURE RULES:
  1. Inner function references a variable from the outer function
  2. The outer function returns the inner function
  3. The returned function "closes over" the outer variables
  4. Use `nonlocal` to MODIFY a closure variable (read-only by default);
     the `global` keyword is the analogous tool for MODULE-level variables
     (see the nonlocal-vs-global aside above the multiplier example)


CLASSIC GOTCHA — late binding in loops:

WHY this happens — a closure captures the VARIABLE, not its VALUE.
It does NOT take a snapshot of `i` when the lambda is defined. It keeps a
live reference to the one loop variable `i`, and only looks up "what is `i`
now?" at CALL time. In a `for` loop, `i` is a SINGLE variable reassigned each
pass (0, then 1, then 2) — not three separate variables. So all three lambdas
share the same `i`, and by the time we actually call them the loop has ended
with `i == 2`. Hence [2, 2, 2]. This is what "late binding" means: the name
is bound to a value late, at call time — not when the function was created.
"""


def make_functions_wrong():
    funcs = []
    for i in range(3):
        funcs.append(lambda: i)    # i is looked up LATE (at call time)
    return funcs


# [f() for f in make_functions_wrong()]  → [2, 2, 2]  NOT [0, 1, 2]!


"""
FIX 1 — capture the VALUE now via a default argument.

Default arguments are evaluated ONCE, at definition time (i.e. during the
loop), not at call time. We name the parameter `x` (instead of reusing `i`) to
make the two roles obvious: `lambda x=i: x` means "parameter `x`, defaulting to
whatever the loop variable `i` is RIGHT NOW." Each lambda gets its own private
`x` frozen to 0, 1, 2 respectively.

  (You'll often see this written `lambda i=i: i` — same mechanism, but the
   repeated name hides which `i` is the parameter and which is the loop var.)
"""


def make_functions_right():
    funcs = []
    for i in range(3):
        funcs.append(lambda x=i: x)  # default arg freezes current value of i into x
    return funcs


# [f() for f in make_functions_right()]  → [0, 1, 2]  ✓


"""
FIX 2 — a factory function gives each lambda a FRESH variable to close over.

Every call to make() creates a brand-new local `x`, so the three lambdas close
over three DIFFERENT variables (not one shared loop variable). This is the
cleaner pattern in real code — default-arg abuse can look cryptic.
"""


def make(x):
    return lambda: x        # closes over make()'s own local x — one per call


funcs_factory = [make(i) for i in range(3)]
# [f() for f in funcs_factory]  → [0, 1, 2]  ✓


"""
=============================================================================
4. FUNCTOOLS.PARTIAL
=============================================================================

partial creates a new function with some arguments pre-filled.
Like currying in functional programming.
"""

from functools import partial


def power(base, exponent):
    return base ** exponent


square_fn = partial(power, exponent=2)
cube_fn = partial(power, exponent=3)

print(square_fn(5))  # 25
print(cube_fn(5))    # 125


def log_message(level, message, timestamp=None):
    from datetime import datetime
    ts = timestamp or datetime.now().isoformat()
    return f"[{ts}] {level}: {message}"


info = partial(log_message, "INFO")
error = partial(log_message, "ERROR")
# info("Server started")  → "[2025-...] INFO: Server started"
# error("Disk full")      → "[2025-...] ERROR: Disk full"


"""
=============================================================================
5. DECORATORS
=============================================================================

A decorator wraps a function to modify its behavior.
Syntax:  @decorator  is sugar for  func = decorator(func)

WHY DO WE NEED THIS?
Some behavior is CROSS-CUTTING — timing, retrying, caching, logging, access
checks. It's the same wrapper logic you'd want around many different functions,
and it has nothing to do with what any one function actually computes. Without
decorators you'd paste that timing/retry code into every function body (or wrap
each call site by hand) — repetitive and easy to make inconsistent. A decorator
lets you write the wrapper ONCE and attach it with a single @line, keeping each
function's own code focused on its real job. It's the same "wrap to add behavior"
idea as the GoF Decorator pattern (Module 0.5), applied to functions. The three
levels below build up from the simplest form to a stateful, class-based one.

THREE LEVELS:
  1. Simple decorator (no arguments)
  2. Decorator with arguments
  3. Class-based decorator
"""

import functools
import time


# --- LEVEL 1: Simple decorator ---

def timer(func):
    @functools.wraps(func)          # preserves func.__name__, __doc__
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        print(f"{func.__name__} took {elapsed:.4f}s")
        return result
    return wrapper

@timer
def slow_function():
    time.sleep(0.01)
    return "done"

# slow_function() → prints "slow_function took 0.01s" and returns "done"


# --- LEVEL 2: Decorator with arguments ---

"""
WHY THREE NESTED LAYERS? — this is the part everyone stumbles on.

A LEVEL-1 decorator like `timer` takes ONE thing: the function to wrap. So
`@timer` works because `timer(func)` is exactly the call the @ syntax makes.

But now we want to CONFIGURE the decorator: `@retry(max_attempts=3)`. Notice
that's a CALL — `retry(max_attempts=3)` runs FIRST, and whatever it RETURNS is
then used as the decorator. So `retry` can't be the decorator itself; it must
RETURN a decorator. That extra requirement adds one layer. Hence three:

  retry(max_attempts, delay)      LAYER 1 — the "decorator factory".
    │                             Takes the CONFIG. Returns `decorator`.
    │                             Runs once, when you write @retry(...).
    │
    └─ decorator(func)            LAYER 2 — the actual decorator.
         │                        Takes the FUNCTION. Returns `wrapper`.
         │                        Runs once, at @-application time.
         │
         └─ wrapper(*args, **kw)  LAYER 3 — the replacement function.
                                  Takes the CALL's args. Returns the result.
                                  Runs every time you call the decorated func.

Reading it as plain calls, `@retry(max_attempts=3)` on `flaky_api_call` means:

    flaky_api_call = retry(max_attempts=3)(flaky_api_call)
                     └── returns decorator ──┘└─ returns wrapper ─┘

So `flaky_api_call` is now really `wrapper`. Each layer is a CLOSURE: `wrapper`
closes over `max_attempts`/`delay` (from layer 1) and `func` (from layer 2),
which is how it still "knows" the config and the original function at call time.

WHY *args/**kwargs? — `wrapper` replaces functions of ANY signature, so it must
accept whatever arguments the caller passes and forward them untouched to `func`.
"""


def retry(max_attempts=3, delay=0.1):
    """Decorator factory — returns the actual decorator."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # Try up to max_attempts times. `attempt` runs 1..max_attempts.
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)   # success → return immediately, no more retries
                except Exception as e:
                    if attempt == max_attempts:
                        raise                      # last attempt failed → give up, re-raise the real error
                    print(f"Retry {attempt}/{max_attempts}: {e}")
                    time.sleep(delay)              # wait, then loop back for the next attempt
        return wrapper
    return decorator

@retry(max_attempts=3)
def flaky_api_call():
    import random
    if random.random() < 0.7:
        raise ConnectionError("Server down")
    return "Success"


# --- LEVEL 3: Class-based decorator ---

class CountCalls:
    """Decorator as a class — maintains state across calls."""
    def __init__(self, func):
        functools.update_wrapper(self, func)
        self.func = func
        self.count = 0

    def __call__(self, *args, **kwargs):
        self.count += 1
        return self.func(*args, **kwargs)


@CountCalls
def say_hello():
    return "hello"

# say_hello()
# say_hello()
# say_hello.count  → 2

"""
GOOD TO KNOW (depth, not something to chase):

- Why update_wrapper is here: `@CountCalls` rebinds the name `say_hello` to a
  CountCalls *instance*, and an instance is not a function — so without help,
  `say_hello.__name__` / `__doc__` would be gone (AttributeError), because those
  live on function objects, not on arbitrary instances. `update_wrapper(self,
  func)` copies __name__/__doc__/__qualname__/etc. from func onto the instance so
  it impersonates the original. It's just the class-based equivalent of
  `@functools.wraps` (which does the same copy onto a wrapper function).

- Why `self.func.__name__` still works regardless: the decoration only changed
  what the *name* say_hello points to. The original function object is untouched
  and still lives on as self.func, metadata intact.

- Gotcha if you ever use a class-decorator on a METHOD: `instance.method` won't
  bind `self`, because binding is the DESCRIPTOR protocol. A function object
  defines __get__, so `instance.method` triggers `func.__get__(instance, Cls)`,
  which returns a BOUND method with `self` pre-filled — that's the machinery that
  makes `self` appear "for free." A CountCalls *instance* has no __get__, so
  `instance.method` hands back the raw instance, unbound; the call then reaches
  __call__ with no `instance`, and the wrapped method is missing its `self`. See
  the runnable BROKEN-vs-FIXED demo below. This is the main reason decorators are
  usually written as functions/closures — a wrapper function is ALREADY a
  descriptor, so methods just work. Reach for a class only when you need
  inspectable state like `.count`.


DECORATOR CHAINING — decorators stack bottom-up:

  @decorator_a
  @decorator_b
  def func():

Is equivalent to: func = decorator_a(decorator_b(func))

Two orderings people conflate — and they're OPPOSITE:
  - APPLICATION (at def time): bottom-up. `decorator_b` (closest to def) wraps
    first, then `decorator_a` wraps that — so `decorator_a` is the OUTER layer.
  - EXECUTION (at call time): outer-first. Calling func() runs decorator_a's
    wrapper first, which calls decorator_b's wrapper, which calls the real func.
The order is a correctness knob, not cosmetics: `@require_login` OUTSIDE
`@log_call` rejects an unauthenticated request BEFORE it's logged; swap them and
you log every unauthorized probe. See the bold/italic demo below.
"""


# --- Class-decorator on a METHOD: the descriptor gotcha (broken vs fixed) ---

class CountCallsBroken:
    """Class decorator WITHOUT __get__ — fine on functions, breaks on methods."""
    def __init__(self, func):
        functools.update_wrapper(self, func)
        self.func = func
        self.count = 0

    def __call__(self, *args, **kwargs):
        self.count += 1
        return self.func(*args, **kwargs)


class GreeterBroken:
    def __init__(self, name):
        self.name = name

    @CountCallsBroken
    def greet(self):
        return f"Hi, {self.name}"


# `GreeterBroken.greet` is a CountCallsBroken instance with no __get__, so
# `g.greet` is unbound — the call reaches __call__ with zero args and the wrapped
# `greet` never receives `self`.
try:
    GreeterBroken("Ana").greet()
except TypeError as e:
    print(f"CountCallsBroken on a method → {type(e).__name__}: {e}")


class CountCalls2:
    """Same idea, but a proper descriptor: __get__ binds `self` like a function."""
    def __init__(self, func):
        functools.update_wrapper(self, func)
        self.func = func
        self.count = 0

    def __call__(self, *args, **kwargs):
        self.count += 1
        return self.func(*args, **kwargs)

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self                               # accessed on the class itself
        return functools.partial(self.__call__, obj)  # pre-fill `self` = obj


class Greeter:
    def __init__(self, name):
        self.name = name

    @CountCalls2
    def greet(self):
        return f"Hi, {self.name}"


g = Greeter("Ana")
print(g.greet(), "|", g.greet())          # now `self` binds correctly
# NOTE: one CountCalls2 object per decorated method, so `.count` is SHARED across
# all Greeter instances — it's a per-method counter, not per-object.
print("greet call count (shared):", Greeter.greet.count)


# --- Decorator chaining: application is bottom-up, execution is outer-first ---

def bold(func):
    @functools.wraps(func)
    def wrapper(*a, **k):
        return "<b>" + func(*a, **k) + "</b>"
    return wrapper


def italic(func):
    @functools.wraps(func)
    def wrapper(*a, **k):
        return "<i>" + func(*a, **k) + "</i>"
    return wrapper


@bold        # outer → runs first at call time, so <b> ends up outermost
@italic      # inner → wraps greet_html first at def time
def greet_html():
    return "hello"


# greet_html = bold(italic(greet_html))
print(greet_html())          # <b><i>hello</i></b>


"""
=============================================================================
6. WHY THIS MATTERS FOR DESIGN PATTERNS
=============================================================================

Pattern: Strategy
  Java:  interface Strategy { int execute(int a, int b); }
         class AddStrategy implements Strategy { ... }
  Python: Just pass a function!
"""


def calculate(a, b, strategy):
    return strategy(a, b)


# calculate(3, 4, lambda a, b: a + b)  → 7
# calculate(3, 4, lambda a, b: a * b)  → 12
# No classes needed!

"""
Pattern: Command
  Java:  interface Command { void execute(); }
  Python: Just pass a callable!

Pattern: Template Method
  Java:  abstract class with abstract steps
  Python: Pass the varying steps as functions!

RULE OF THUMB: If a pattern's only purpose is to pass behavior around,
a function or closure is usually cleaner in Python. Use classes when you
need STATE + BEHAVIOR together.


=============================================================================
KEY TAKEAWAYS
=============================================================================

| Concept              | Java Equivalent           | Python Way              |
|----------------------|---------------------------|-------------------------|
| Pass behavior        | Functional interfaces     | Just pass a function    |
| Anonymous functions  | Lambda expressions        | lambda (simpler)        |
| Capture variables    | Effectively final vars    | Closures (nonlocal)     |
| Pre-fill arguments   | N/A                       | functools.partial       |
| Modify functions     | Annotations/AOP           | @decorator              |
| Stateful callable    | Callable<V> + class       | __call__ or closure     |
"""

if __name__ == "__main__":
    print("=== Functions as objects ===")
    result = operations["mul"](6, 7)
    print(f"6 * 7 = {result}")

    print("\n=== Closures ===")
    counter = make_counter(10)
    print(f"Count: {counter()}, {counter()}, {counter()}")

    print("\n=== Partial ===")
    print(f"5² = {square_fn(5)}")
    print(f"5³ = {cube_fn(5)}")

    print("\n=== Decorator ===")
    slow_function()

    print("\n=== Strategy via functions ===")
    for op_name, op_fn in operations.items():
        print(f"  {op_name}(10, 3) = {op_fn(10, 3)}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python Language Reference: Function definitions -- default args,
#   nonlocal, and the closure scoping rules
#   https://docs.python.org/3/reference/compound_stmts.html#function-definitions
# - Python docs: functools -- partial, reduce, and wraps for building
#   higher-order functions
#   https://docs.python.org/3/library/functools.html
# - Fluent Python (Ramalho), Ch. 7 "Functions as First-Class Objects"
#   -- treating functions as data you can pass and return
# =============================================================================
