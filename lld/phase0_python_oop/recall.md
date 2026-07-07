# Recall — Phase 0: Python OOP

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase0_python_oop`.

## Day 01 — Python Classes vs Java Classes
- Q: Why can Python build a Singleton by overriding __new__ when a Java constructor can't?
  A: Python SEPARATES creation (__new__) from initialization (__init__). __new__ runs
     first and controls which object is returned, so it can hand back the same instance
     every time. A Java constructor always creates AND initializes a fresh object, so you
     need a static getInstance() or an enum instead.
- Q: On the second call Singleton("second"), __new__ returns the existing object — what still runs, and how do you stop it clobbering state?
  A: __init__ still runs every time, even though no new object was made. Guard it (e.g.
     `if not hasattr(self, "_initialized")`) so re-initialization is skipped and the first
     value survives.
- Q: What Python role does @classmethod fill that Java has no direct equivalent for?
  A: Alternative constructors / factories — cls comes in, cls(...) goes out (Date.from_string,
     Date.today). @staticmethod is a pure utility that touches neither self nor cls.
- Q: Python has no `private` keyword, so what does a __name (double underscore) attribute actually do?
  A: It triggers name mangling (__pin -> _Account__pin) to avoid accidental override in
     subclasses — NOT to enforce privacy. Everything stays accessible; `_name` and `__name`
     are conventions, not access control.

## Day 02 — Dunder (Magic) Methods
- Q: __repr__ vs __str__ — which do you always implement, and who is each for?
  A: Always implement __repr__ (unambiguous, for developers; ideally eval(repr(obj)) rebuilds it).
     Add __str__ only for a separate human-readable form (used by print/str). print falls back
     to __repr__ when __str__ is absent.
- Q: If you define __eq__ and nothing else, what breaks and why?
  A: Python sets __hash__ = None, so instances become unhashable and can't go in sets or as
     dict keys. You must also define __hash__, and equal objects MUST hash equal.
- Q: Why return NotImplemented (not raise NotImplementedError) from __eq__ on an unknown type?
  A: Returning NotImplemented tells Python to try the reflected comparison (other.__eq__(self)),
     so the operation can still succeed. Raising NotImplementedError just crashes.
- Q: What does @functools.total_ordering save you, and what's the minimum you must supply?
  A: Define __eq__ plus ONE of __lt__/__le__/__gt__/__ge__ and it fills in the rest. Clean trick:
     compare a tuple of fields, since Python compares tuples element by element.

## Day 03 — Python-Specific OOP Features
- Q: When should you reach for @property instead of a plain attribute?
  A: Only when you need validation, computation, or controlled access. Start with a plain
     attribute; @property lets you add logic LATER without changing caller code (uniform
     access — callers can't tell stored from computed).
- Q: What does @dataclass generate for free, and what does frozen=True add?
  A: __init__, __repr__, __eq__ (plus ordering with order=True). frozen=True makes instances
     immutable AND hashable, so they can serve as dict keys or set members.
- Q: ABC vs Protocol — core difference and when you pick each?
  A: ABC needs explicit inheritance and enforces implementation at instantiation (good for
     shared concrete methods + forced contracts). Protocol is structural — a class matches by
     having the right methods, no inheritance (good for loose coupling / code you don't own).
- Q: In cooperative multiple inheritance, does super().__init__() call the literal parent class?
  A: No — super() follows the MRO (C3 linearization), not the direct parent. Inside Left(Base),
     super().__init__() can call Right, not Base, when the instance is a Child(Left, Right).

## Day 04 — First-Class Functions & Closures
- Q: Why do Strategy and Command nearly vanish as patterns in Python?
  A: Functions are objects — pass, return, store them. "Passing behavior around" needs no
     interface + concrete classes; just pass a function, closure, or dict of callables. Use a
     class only when you need STATE + BEHAVIOR together.
- Q: What is the late-binding closure gotcha in a loop, and the standard fix?
  A: `lambda: i` captures the variable i, looked up at CALL time, so every closure sees the
     final value ([2,2,2]). Fix: bind per-iteration with a default arg, `lambda i=i: i`.
- Q: What does `nonlocal` do, and when do you actually need it?
  A: Closures can READ enclosing-scope variables for free; nonlocal is required to REASSIGN one
     (e.g. count += 1), otherwise Python treats the name as a new local.
- Q: What does functools.wraps do inside a decorator, and why bother?
  A: It copies the wrapped function's metadata (__name__, __doc__) onto the wrapper, so the
     decorated function doesn't masquerade as "wrapper" in introspection and tracebacks.

## Day 05 — Python Idioms That Replace Patterns
- Q: Which GoF pattern does `yield` replace, and what's the payoff?
  A: The Iterator pattern — no hasNext()/next() class. Generators are lazy: one value at a time,
     so you can model infinite sequences (fibonacci) or stream a huge file without holding it
     all in memory.
- Q: How does __init_subclass__ replace a manual registry/plugin pattern?
  A: Defining a subclass auto-calls Base.__init_subclass__(cls=...), so the base registers each
     subclass automatically — no decorators, no manual register() call. Preferred over a
     metaclass for ~95% of registration/validation needs.
- Q: What's the simplest Singleton in Python, and why is it free?
  A: A module-level instance. Modules execute once and are cached in sys.modules, so
     `from config import settings` always returns the same object.
- Q: What does __slots__ trade away for its ~40-60% memory saving?
  A: It replaces the per-instance __dict__ with a fixed array, so you lose dynamic attributes
     and __dict__, and inheritance gets trickier. Use it for millions of small objects
     (flyweight-like).

## Day 06 — Python's Import System
- Q: How is a Python import fundamentally different from a Java import?
  A: Java import is a compile-time namespace hint — no code runs. Python import is a RUNTIME
     statement: it finds, loads, and EXECUTES the module top-to-bottom (first time), caches it
     in sys.modules, then binds the name.
- Q: Why does a module's top-level code run only once no matter how often it's imported?
  A: The first import caches the module object in sys.modules; later imports return that cached
     object. This is exactly why module-level instances behave as singletons.
- Q: Give two legitimate reasons to put an import inside a function.
  A: (1) Break a circular import; (2) defer a heavy/optional dependency (e.g. pandas) so it's
     not paid at startup. The module is cached after the first call, so the overhead is
     negligible thereafter.
- Q: How do you use a type hint from another module without a runtime circular import?
  A: Put the import under `if TYPE_CHECKING:` (with `from __future__ import annotations`). The
     type checker sees it, but it's never imported at runtime, so no cycle forms.
