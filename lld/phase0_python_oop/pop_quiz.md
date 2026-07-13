# Pop Quiz — Low-Level Design, Phase 0: Python OOP

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech classes`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Python Classes vs Java Classes — `day_01_classes.py`
1. Why is `self` the explicit first parameter of every instance method, and how does it differ from Java's `this`?
2. `__init__` is not really a constructor. What are `__new__` and `__init__` each responsible for, and why does the split matter?
3. How do you build a Singleton by overriding `__new__`, and why must you guard `__init__` against re-initialization?
4. Instance vs class vs static methods — what does each get access to, and which one is Python's idiom for alternative constructors?
5. Python has no `private`/`protected`. What do the `_name`, `__name`, and `__name__` conventions each signal, and what does `__name` actually do?
6. What is duck typing, and what's the risk versus a Java interface?
7. Python allows multiple class inheritance. What is the MRO, what algorithm computes it, and what's the rule of thumb about using multiple inheritance?
8. "Everything is an object" — what three concrete capabilities does that give you that Java primitives/classes don't?

## Dunder (Magic) Methods — `day_02_dunder_methods.py`
1. `__str__` vs `__repr__` — who is each for, which does `print()` use, and which should you always implement?
2. What is the contract between `__eq__` and `__hash__`, and what surprising thing happens to `__hash__` when you define `__eq__`?
3. Why return `NotImplemented` (not raise `NotImplementedError`) from `__eq__` on an unknown type?
4. What does `@functools.total_ordering` require you to define, and what does it generate?
5. What is `__radd__`/`__rmul__` for — when does Python call the reflected operator?
6. Name the four container-protocol dunders and what each enables. What does `__getitem__` alone give you for free?
7. `__enter__`/`__exit__` — what does `with` guarantee, what does `__enter__`'s return value bind to, and what does returning `True` from `__exit__` do?
8. What does `__call__` enable, and give two use cases where a callable object beats a plain function.

## Python-Specific OOP Features — `day_03_oop_features.py`
1. What does `@property` buy you over Java-style getters/setters, and when should you reach for it (the rule)?
2. What does `@dataclass` auto-generate, and what do `order=True` and `frozen=True` add?
3. Why must you use `field(default_factory=list)` instead of a bare `[]` default in a dataclass?
4. What is an ABC, when is it checked, and how does it differ from a Java interface?
5. `Protocol` vs `ABC` — what's the core difference, and when do you pick each?
6. In the diamond `class D(B, C)` where both `B` and `C` subclass `A`, what is D's MRO and which `method` wins?
7. In cooperative inheritance, `super().__init__()` inside `Left` calls what — its "real" parent `Base`, or something else? Why?
8. What is a mixin, and what makes it the one legitimate use of multiple inheritance?
9. Can Python always compute an MRO? Give an inheritance arrangement that raises `TypeError: Cannot create a consistent MRO`, and explain why C3 rejects it.

## First-Class Functions & Closures — `day_04_first_class_functions.py`
1. "Functions are objects." Name three things that lets you do, and why it makes patterns like Strategy trivial in Python.
2. What is a lambda limited to, and what's the rule for when to use it vs a named `def`?
3. What is a closure, and what does `nonlocal` do inside one? How does `global` differ from `nonlocal` — which scope does each reassign, and why can't you use them interchangeably?
4. Explain the late-binding loop gotcha (`lambda: i` in a loop): *why* does it print `[2,2,2]` and not `[0,1,2]` — what exactly does the closure capture? Give the two fixes (default-arg `lambda x=i:` and a factory function) and why each works.
5. What does `functools.partial` do, and how does it relate to currying?
6. Walk the three levels of decorator: simple, with-arguments, class-based. For the with-arguments case, desugar `@retry(max_attempts=3)` on `def f` into plain calls — why does *configuring* a decorator force an extra layer of nesting, and what does each of the three layers receive and return?
7. What does `@functools.wraps` preserve, and why does it matter?
8. Decorators stack. What is `@a` over `@b` over `def f` equivalent to in plain function calls?
9. `pipeline(*functions)` returns a new function that applies them left-to-right (`pipeline(f, g, h)(x) == h(g(f(x)))`). Explain the two "pass a function" mechanics that make it work: what does `*functions` do to the arguments, and why must you pass `double` (not `double()`)? How does the inner `execute` reach `functions`?

## Python Idioms That Replace Patterns — `day_05_python_idioms.py`
1. Which GoF pattern do generators (`yield`) replace, and what does "lazy" buy you?
2. What does `yield from` do, and give one use case.
3. How does `@contextmanager` turn a generator into a context manager — what maps to `__enter__` vs `__exit__`?
4. How do decorators serve as the Decorator/Proxy pattern for functions, and what's the batteries-included memoization decorator?
5. What is `__init_subclass__`, and which GoF pattern does it collapse?
6. What is the simplest Singleton in Python, and why does it work for free?
7. What does `__slots__` change about attribute storage, what does it save, and what are its two main trade-offs?
8. Give three GoF patterns and the Python built-in that makes each mostly unnecessary.

## Python's Import System — `day_06_imports_and_packages.py`
1. Java's `import` is a compile-time hint. What does Python's `import` actually do at runtime — the five steps?
2. Why does a module's top-level code run only once no matter how many times it's imported, and what does that make module-level state?
3. `import module` vs `from module import name` vs `import module as alias` vs `from module import *` — one line on each and which to avoid.
4. Where can imports legally go, and name two legitimate reasons to put an import inside a function (deferred import).
5. What makes a directory a package, and what is `__init__.py` for?
6. Absolute vs relative imports — what does `.` vs `..` mean, and when do relative imports NOT work?
7. What is a circular import, why does it break at runtime, and name two fixes.
8. What is `TYPE_CHECKING` (with `from __future__ import annotations`) for?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Python Classes vs Java Classes
1. Python's object model passes the instance explicitly as the first argument; by convention it's named `self`. Java's `this` is an implicit keyword the compiler injects. In Python you must list `self` in the signature and use it to reach instance state — it's the same object, just made explicit.
2. `__new__(cls)` allocates/creates the instance (rarely overridden); `__init__(self)` receives the already-created object and initializes it (what you write 99% of the time). The split matters because controlling creation separately from initialization is what lets you do Singleton/Flyweight by overriding `__new__` — Java's constructor does both, so you'd need a static `getInstance()`.
3. Keep a class attribute `_instance = None`; in `__new__`, create-and-store only if it's `None`, otherwise return the stored object — so every call returns the SAME object. You must guard `__init__` (e.g. `if not hasattr(self, "_initialized")`) because `__init__` runs on EVERY `Singleton()` call even though `__new__` returned the existing object, and would otherwise re-overwrite its state.
4. Instance method takes `self` (reads/modifies the specific object); class method takes `cls` via `@classmethod` (reaches the class — used for alternative constructors / factories); static method via `@staticmethod` takes neither (pure utility). `@classmethod` is the idiom for alternative constructors (e.g. `Date.from_string`, `datetime.now`).
5. `_name` = "internal/protected" by convention (don't touch from outside); `__name` triggers name mangling to `_ClassName__name` (avoids accidental override in subclasses, not true privacy); `__name__` (dunder) is reserved for Python's magic methods. Nothing is enforced — everything is technically public.
6. Duck typing: "if it walks/quacks like a duck, it's a duck" — a function works with any object that has the needed method, no interface declaration required. Risk: there's no compile-time check, so calling a missing method fails with an `AttributeError` at runtime rather than being caught by the compiler.
7. MRO = Method Resolution Order, the linearized order Python searches for a method/attribute across base classes. It's computed by the C3 linearization algorithm (check via `Cls.__mro__` / `Cls.mro()`). Rule of thumb: prefer composition over multiple inheritance; use multiple inheritance mainly for mixins.
8. Ints, strings, functions, and even classes are all objects. That lets you (a) store a class in a variable (`cls = Dog`), (b) pass a class as an argument, and (c) put classes in a dict registry (`{"dog": Dog}`) — the foundation for factory/registry patterns being one-liners in Python.

## Dunder (Magic) Methods
1. `__repr__` is for developers — unambiguous, ideally `eval(repr(obj))` recreates it; `__str__` is the readable end-user form. `print()` and `str()` use `__str__`, falling back to `__repr__` if it's absent. Always implement `__repr__`; add `__str__` only if you want a different friendly output.
2. Equal objects MUST have equal hashes (and unequal objects should differ, for performance) — the same rule as Java's `equals`/`hashCode`. Surprise: the moment you define `__eq__`, Python sets `__hash__ = None`, making instances unhashable; you must define `__hash__` yourself (e.g. `hash((self.a, self.b))`) to use them in sets/dict keys.
3. Returning `NotImplemented` (a singleton value, not an exception) tells Python "I don't know how to compare these" so it tries the reflected operation `other.__eq__(self)`; raising `NotImplementedError` would instead crash the comparison outright.
4. You define `__eq__` plus exactly ONE of `__lt__/__le__/__gt__/__ge__`; `@total_ordering` fills in the remaining comparison operators automatically. (Tip: compare field tuples — `(a,b,c) < (x,y,z)` compares element by element.)
5. The reflected operators handle the case where your object is on the RIGHT side and the left operand doesn't know how to combine with it (e.g. `3 * Vector(1,2)` — `int.__mul__` returns `NotImplemented`, so Python calls `Vector.__rmul__`).
6. `__len__` → `len(obj)`; `__getitem__` → `obj[key]`; `__iter__` → `for x in obj`; `__contains__` → `x in obj`. `__getitem__` alone gives you indexing, slicing (`obj[0:3]`), and iteration/`in` as fallbacks even without `__iter__`/`__contains__`.
7. `with` guarantees `__exit__` runs even if the block raises. `__enter__`'s return value is bound to the `as` variable. Returning `True` from `__exit__` SUPPRESSES the exception; returning `False` (or nothing) lets it propagate. `__exit__` receives `(exc_type, exc_val, exc_tb)`, all `None` if no exception.
8. `__call__` makes instances callable like functions (`obj(args)`), useful when you need STATE + call behavior together. Use cases: a stateful function with memory (running average, call counter, rate limiter), a strategy object you pass around, or a class-based decorator that tracks state across calls.

## Python-Specific OOP Features
1. `@property` lets callers use plain attribute syntax (`account.balance`) while logic (validation, computation) runs behind it — no `getX()/setX()` clutter, and you can add validation later WITHOUT changing caller code (uniform access principle). Rule: start with plain attributes; add `@property` only when you need validation, computation, or controlled access.
2. `@dataclass` auto-generates `__init__`, `__repr__`, and `__eq__`. `order=True` adds the comparison methods (`__lt__` etc.) based on field order; `frozen=True` makes instances immutable AND hashable (usable as dict keys / in sets). `__post_init__` runs after `__init__` for validation/computed fields.
3. A bare `[]` default is created ONCE at class-definition time and SHARED across all instances (the classic mutable-default bug). `field(default_factory=list)` calls the factory fresh for each new instance, giving each its own list.
4. An Abstract Base Class (`from abc import ABC, abstractmethod`) can't be instantiated until all `@abstractmethod`s are implemented — enforcement happens at INSTANTIATION, not class definition. Unlike a Java interface, an ABC can also carry concrete methods (like Java default methods). Use it to force subclasses to implement methods and share base behavior.
5. `ABC` requires explicit inheritance and enforces at instantiation (nominal typing); `Protocol` is structural — a class matches just by having the right methods, no inheritance needed (Go/TypeScript-style). Use Protocol for loose coupling / code you don't control; use ABC when you want to FORCE implementation, share concrete methods, or need runtime enforcement.
6. MRO is `D → B → C → A → object`, so `D().method()` returns `B.method` (B comes before C, and both before their shared parent A). This is C3 linearization: the class first, then bases left-to-right, a class always before its parents, and a shared parent after both children.
7. It calls `Right.__init__`, NOT `Base`. `super()` follows the MRO chain, not the literal parent — for `Child(Left, Right)` the MRO is `Child → Left → Right → Base`, so `super()` inside `Left` resolves to `Right`. This is why every `__init__` in a cooperative hierarchy must call `super().__init__()`.
8. A mixin is a small, focused class that adds one cross-cutting capability (e.g. `to_json()`, `log()`) to any class it's mixed into, without being a standalone base. It's the legitimate use of multiple inheritance because mixins are narrow, stateless-ish, and composable — you inherit behavior, not a deep hierarchy.
9. No — C3 fails when the base orderings contradict. Minimal example: `class A: pass`, `class B(A): pass`, then `class Y(A, B): pass` raises `TypeError: Cannot create a consistent MRO`. Two rules collide: (a) local precedence — `Y(A, B)` lists `A` before `B`, so A must precede B; (b) monotonicity — a class must precede its parents, and since `B` subclasses `A`, B must precede A. "A before B" and "B before A" can't both hold, so no linearization exists. Fix: list the more-derived class first — `class Y(B, A)` works (MRO `Y → B → A → object`). Rule of thumb: put the child before its parent in the base list.

## First-Class Functions & Closures
1. You can assign a function to a variable, pass it as an argument, return it from another function, and store it in a dict/list. That makes Strategy trivial: instead of an interface + implementing classes, you just pass a function (or a dict of callables) — no class hierarchy needed.
2. A lambda is a single EXPRESSION with no statements (no assignments, loops, etc.). Rule: use lambdas only for short one-liners (typically as a `key=`/`filter`/`map` argument); if it needs a name or is complex, use a regular `def`.
3. A closure is an inner function that "remembers" variables from its enclosing scope even after that scope has returned (e.g. `make_multiplier(factor)` returns a `multiply` that captured `factor`). A function can READ any enclosing variable for free, but ASSIGNING to a name makes it a new LOCAL unless you declare otherwise. `nonlocal x` reassigns `x` in the nearest ENCLOSING FUNCTION scope (what closures use — e.g. a counter). `global x` reassigns `x` at the MODULE (top-level) scope. They're not interchangeable: `nonlocal` requires an enclosing *function* and never reaches module level; `global` jumps straight to module level and ignores enclosing functions. (Reaching for `global` to share mutable state is usually a smell — prefer returning values or a class.)
4. A closure captures the VARIABLE, not a snapshot of its value — it holds a live reference and only looks up "what is `i` now?" at CALL time (late binding). In a `for` loop, `i` is a SINGLE variable reassigned each pass, so all lambdas share it; by the time they're called the loop has ended with `i == 2` → `[2,2,2]`. Two fixes: (a) **default arg** `lambda x=i: x` — defaults are evaluated ONCE at definition time, freezing the current value of `i` into each lambda's own `x` → (0,1,2); (b) **factory function** `def make(x): return lambda: x`, then `[make(i) for i in range(3)]` — each call gets a FRESH local `x`, so the lambdas close over different variables. The factory is cleaner in real code; default-arg abuse can look cryptic.
5. `functools.partial(func, *args, **kwargs)` returns a new callable with some arguments pre-filled (e.g. `square = partial(power, exponent=2)`). It's like currying — fixing some parameters to derive a more specialized function.
6. Level 1 (simple): `def deco(func)` returns a `wrapper`. Level 2 (with args): a decorator FACTORY `def deco(arg)` returns the actual decorator, which returns the wrapper — one extra layer of nesting. Level 3 (class-based): a class whose `__init__(self, func)` stores the function and `__call__` wraps it, letting it hold state across calls. **Desugaring the with-args case:** `@retry(max_attempts=3)` on `def f` means `f = retry(max_attempts=3)(f)` — `retry(...)` is a CALL that runs first and must RETURN a decorator, which is then applied to `f`. That's why config forces the third layer: `retry(config)` → returns `decorator(func)` → returns `wrapper(*args, **kwargs)`. Layer 1 takes the config (runs once, at `@`-line), layer 2 takes the function (runs once, at application), layer 3 takes the call's args and runs on every call. Each layer is a closure, which is how `wrapper` still sees both the config and `func`.
7. `@functools.wraps(func)` copies the wrapped function's metadata (`__name__`, `__doc__`, etc.) onto the wrapper. Without it, the decorated function reports as `wrapper`, breaking introspection, debugging, and tools that rely on the real name/docstring.
8. `@a` over `@b` over `def f` is `f = a(b(f))` — decorators apply bottom-up (innermost/closest to the function first), then wrap outward.
9. Two mechanics: (a) `*functions` is argument PACKING — it collects all positional arguments into a single tuple, so `pipeline(f, g, h)` gives `functions == (f, g, h)`; that's how it accepts any number of steps. (b) You pass `double` (the function object) not `double()` because functions are first-class — pipeline stores the callables and invokes them LATER; `double()` would call it immediately and pass its result instead. The inner `execute` reaches `functions` by CLOSURE (it's a free variable captured from the enclosing `pipeline` scope), then loops `result = func(result)` to thread the value through each — left-to-right, so `pipeline(f,g,h)(x) == h(g(f(x)))`.

## Python Idioms That Replace Patterns
1. Generators replace the Iterator pattern — instead of a class with `hasNext()`/`next()`, you just `yield`. "Lazy" means values are produced one at a time on demand, so you can represent infinite sequences (fibonacci) or stream a huge file line-by-line without holding it all in memory.
2. `yield from iterable` delegates to a sub-generator/iterable, yielding all its values — used for flattening nested structures (recurse with `yield from flatten(sublist)`) or composing generators.
3. `@contextmanager` wraps a generator: everything BEFORE the single `yield` is the `__enter__` (setup), the yielded value is bound to `as`, and everything AFTER `yield` (in a `finally`) is the `__exit__` (teardown, guaranteed). Exceptions in the block surface at the `yield`.
4. For functions, a decorator wraps a function in another function with the same interface — that IS the Decorator/Proxy pattern (caching proxy, logging proxy, validation proxy). The batteries-included memoizer is `@functools.lru_cache(maxsize=...)`, which also exposes `.cache_info()`.
5. `__init_subclass__(cls, ...)` is a hook the base class runs automatically whenever a subclass is DEFINED — perfect for auto-registering subclasses into a registry. It collapses the Plugin/Registry pattern with no decorators or manual registration.
6. A module-level instance (e.g. `settings = {...}` in `config.py`). Modules are imported once and cached in `sys.modules`, so every `from config import settings` gets the same object — a singleton for free, no `__new__` gymnastics.
7. `__slots__ = ("x", "y")` replaces the per-instance `__dict__` with a fixed-size array of named slots. It saves ~40-60% memory per instance (and gives slightly faster attribute access). Trade-offs: you can't add attributes not declared in slots, and there's no `__dict__` (plus inheritance gets trickier). Use it for millions of small objects.
8. Iterator → generators/`yield`; Strategy → first-class functions / dict of callables; Command → closures / `functools.partial`; Singleton → module-level instance; Decorator/Proxy → `@decorator`; Flyweight → `__slots__` / `lru_cache`; Plugin Registry → `__init_subclass__`. (Any three.) Learn the OOP pattern too — use it when you need STATE + complex BEHAVIOR.

## Python's Import System
1. `import` is a runtime STATEMENT that executes the module. Steps: (1) check the `sys.modules` cache and return it if already loaded; (2) find the module file by searching `sys.path`; (3) execute the module's code top-to-bottom (first import only); (4) cache the module object in `sys.modules`; (5) bind the name in the current scope.
2. Because step 1 returns the cached module on every subsequent import, the module body executes exactly once. That makes any module-level object effectively a singleton — the same object is shared everywhere it's imported.
3. `import module` binds the module (access via `module.name`); `from module import name` binds specific names directly (concise, but less clear where they came from); `import module as alias` binds a shorter name (only for well-known aliases like `np`); `from module import *` dumps everything into scope — AVOID in production (namespace pollution, collisions, unclear origins).
4. Imports can go anywhere code runs — top of file (standard, PEP 8 order: stdlib → third-party → local), inside a function, inside a class body, under `if __name__ == "__main__"`, or conditionally. Two good reasons for a deferred (in-function) import: avoiding the startup cost of a heavy/optional dependency, and breaking a circular import.
5. A directory becomes a package by containing an `__init__.py` (can be empty). `__init__.py` runs when the package is first imported and is used to expose a clean public API (e.g. re-export `from .user import User` so callers do `from pkg import User`).
6. Absolute imports spell the full path from the project root (`from myapp.models import User`) — preferred, unambiguous. Relative imports use dots: `.` = current package, `..` = parent, `...` = grandparent. Relative imports only work INSIDE a package — they fail in a script run directly with `python file.py`.
7. A circular import is two modules importing each other. It breaks because `import` executes top-to-bottom: while module A is still loading, it imports B, which imports A — but A isn't finished, so the needed name isn't defined yet (`ImportError`/`AttributeError`). Fixes: deferred (in-function) import, import the module not the name, restructure shared code into a third module, or use `TYPE_CHECKING` for annotation-only imports.
8. `from typing import TYPE_CHECKING` with `from __future__ import annotations` lets you import names ONLY for type hints — the `if TYPE_CHECKING:` block is seen by type checkers but never runs at runtime, so you get type annotations without triggering circular imports or paying an import cost.
