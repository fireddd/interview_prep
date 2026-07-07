# Recall — Phase 2: Creational Patterns

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase2_creational`.

## Day 12 — Factory Method
- Q: What OCP problem does Factory Method solve versus a big if/elif that constructs objects?
  A: Direct if/elif construction couples the client to every concrete class and must be edited
     for each new type (OCP violation). Factory Method decouples "what to create" from "how it's
     used", so new types are added without touching client code.
- Q: Factory Method vs Simple Factory — what actually differs, and which do you start with?
  A: Simple Factory = one function/dict deciding the type in one place. Factory Method (GoF) =
     subclasses override create_*, each subclass is its own factory. Start simple (dict +
     function); upgrade only when creation is complex or factories must vary independently.
- Q: How does __init_subclass__ give you a factory registry for free?
  A: Each subclass registers itself at definition time (Truck(transport_type="ground")) into the
     base's _registry dict, so create() looks it up by key with zero manual registration.
- Q: When is Factory Method the WRONG choice?
  A: When you always know the class to build (just call the constructor), there are only 2-3
     stable types, or there's no complex creation logic — the indirection isn't worth it.

## Day 13 — Abstract Factory
- Q: What's the one-line difference between Factory Method and Abstract Factory?
  A: Factory Method creates ONE product; Abstract Factory creates a FAMILY of related products
     (button + text field + menu) that are meant to be used together.
- Q: What guarantee does Abstract Factory give that a pile of independent factories doesn't?
  A: Consistency within a family — you can't accidentally pair a LightButton with a
     DarkTextField, because one factory produces the whole matching set.
- Q: How do you add a whole new product family, and why is that OCP-friendly?
  A: Add one new concrete factory implementing the abstract factory interface. Client code, typed
     to the abstract factory, is untouched.
- Q: What's the Pythonic shortcut, and when is the full GoF version still worth it?
  A: A dict-of-classes (theme -> {button: cls, ...}) or a @dataclass config holding the classes.
     Reach for full GoF when families are complex or you want enforced ABC contracts. Skip
     Abstract Factory entirely if products are independent (no family relationship).

## Day 14 — Builder
- Q: What "telescoping constructor" problem does Builder fix?
  A: A constructor with 10+ positional args is error-prone (which one is timeout vs cache_size?).
     Builder separates step-by-step construction from the final object, so each field is set by
     a named, readable step.
- Q: What makes a Pythonic fluent builder chainable?
  A: Each setter mutates internal state and returns self, so calls chain
     (ServerConfig().host(...).port(...).ssl().build()); a final build() returns the object.
- Q: Why is @dataclass with defaults + keyword args often the best "builder" in Python?
  A: Keyword arguments are already self-documenting and cover ~80% of Builder use cases with zero
     builder code. Reserve a real Builder for construction with ordering or validation logic.
- Q: What does a Step Builder enforce that a fluent builder doesn't?
  A: A required ORDER / required fields — each step's return type exposes only the next legal step
     (cpu -> ram -> storage -> build), or build() raises if required keys are missing.

## Day 15 — Prototype
- Q: What's the core idea of Prototype, and when does cloning beat constructing?
  A: Create new objects by copying a configured prototype instead of building from scratch. Wins
     when construction is expensive (DB/API/complex init) and you need many near-identical
     variations.
- Q: Shallow vs deep copy — what's the trap, and which does Prototype usually need?
  A: copy.copy() (shallow) copies the object but SHARES nested mutable refs, so mutating a nested
     object also changes the original. Prototype almost always needs copy.deepcopy(). Immutable
     objects (str/int/tuple) are safe to share.
- Q: In a custom __deepcopy__, why register the clone in memo before recursing?
  A: `memo[id(self)] = clone` prevents infinite recursion on cyclic references and ensures a
     shared subobject is copied once, not duplicated.
- Q: What's the most Pythonic Prototype for data objects?
  A: dataclasses.replace(obj, field=new) — clones a dataclass with selected overrides, no manual
     clone() method needed.

## Day 16 — Singleton
- Q: Why is a module-level instance the recommended Singleton in Python?
  A: Modules are imported once and cached, so a module-level variable is a shared single object
     for free — no class, no thread-safety code, no boilerplate. It's the most Pythonic approach.
- Q: In the __new__ Singleton, what's the subtle bug and its guard?
  A: __init__ runs on EVERY call even though __new__ returns the same object, so later args can
     overwrite state. Guard with `if not hasattr(self, "_initialized")`. Metaclass and decorator
     approaches call __init__ only once, which is cleaner.
- Q: Explain double-checked locking in a thread-safe Singleton.
  A: Check `_instance is None` WITHOUT the lock (fast path once created); if None, acquire the
     lock and check AGAIN inside it, because another thread may have created it while you waited.
     Only then construct.
- Q: Borg vs classic Singleton — what does Borg share, and why prefer DI over Singleton generally?
  A: Borg allows many instances that share ONE __dict__ (same state, different objects). Singleton
     is controversial: hidden global mutable state, tight coupling, hard to test/mock — Dependency
     Injection is usually better.
