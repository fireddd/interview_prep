# Pop Quiz — Low-Level Design, Phase 2: Creational Patterns

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a pattern's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech factory_method`

<!-- FORMAT: `## Pattern — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Pattern` + number. -->

## Factory Method — `day_12_factory_method.py`
1. What is the intent of Factory Method, and what problem does it solve?
2. Name the four participants (GoF structure) and what each does.
3. What's the concrete smell in client code that Factory Method removes?
4. Factory Method vs Simple Factory — what's the difference, and which do you reach for first?
5. Give a concrete use case where Factory Method earns its keep.
6. What are the Pythonic alternatives to the full GoF hierarchy, and which covers ~90% of cases?
7. How does `__init_subclass__` give you auto-registration, and why is that nice?
8. When should you NOT use Factory Method?
9. How does Factory Method differ from Abstract Factory?

## Abstract Factory — `day_13_abstract_factory.py`
1. What is the intent of Abstract Factory in one sentence?
2. What's the KEY difference between Factory Method and Abstract Factory?
3. What is a "product family," and what consistency guarantee does the pattern buy you?
4. Name the participants and how the client stays decoupled from concrete classes.
5. Give a concrete real-world use case.
6. When you add a whole new family (e.g. a new theme or payment provider), what changes — and why is that OCP-friendly?
7. What's the Pythonic simplification, and when is it enough?
8. When should you NOT use Abstract Factory?

## Builder — `day_14_builder.py`
1. What is the intent of Builder, and the specific anti-pattern it replaces?
2. Name the four GoF participants and what the Director does.
3. What's the most common Pythonic Builder, and how does method chaining work?
4. When does a plain `@dataclass` with defaults make a Builder unnecessary?
5. What is a Step Builder for, and how does it enforce order?
6. Builder vs Factory vs Constructor — when does each fit?
7. When SHOULD you actually write a Builder instead of using keyword args?
8. In the fluent Builder, what must every step method return, and why?

## Prototype — `day_15_prototype.py`
1. What is the intent of Prototype, and when is cloning better than constructing?
2. Shallow vs deep copy — what's the trap, and which does Prototype usually want?
3. What do `__copy__` and `__deepcopy__` let you customize, and what is the `memo` dict for?
4. What is a Prototype Registry and what does it store?
5. What's the most Pythonic prototype tool for data objects, and what does it do?
6. Give a concrete use case where Prototype pays off.
7. When should you NOT use Prototype?
8. Why are immutable objects (str, int, tuple) safe to share in a shallow copy?

## Singleton — `day_16_singleton.py`
1. What is the intent of Singleton, and why is it flagged as the most overused pattern?
2. What is the simplest, most Pythonic "singleton," and why does it work for free?
3. In the `__new__` approach, what's the gotcha with `__init__`, and how is it guarded?
4. How does the metaclass approach improve on `__new__`?
5. Why isn't the naive Singleton thread-safe, and what is double-checked locking?
6. What is the Borg pattern, and how does it differ from a classic Singleton?
7. Why is Singleton controversial, and what are the better alternatives?
8. When IS a Singleton actually justified?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Factory Method
1. Define an interface for creating an object, but let subclasses decide which
   concrete class to instantiate — it defers instantiation to subclasses. It
   decouples "what to create" from "how it's used" so client code isn't coupled
   to every concrete class.
2. **Product** (abstract interface for created objects, e.g. `Notification`),
   **ConcreteProduct** (the actual objects, e.g. `EmailNotification`),
   **Creator** (abstract, declares `factory_method()` and uses it in higher-level
   logic like `notify()`), **ConcreteCreator** (overrides the factory method to
   return a specific product, e.g. `EmailFactory`).
3. A long `if channel == "email" … elif "sms" … elif "push"` chain — client code
   coupled to EVERY concrete class, so adding a channel means editing that
   function (an Open/Closed Principle violation).
4. Simple Factory = one function/method with the decision in one place (good for
   simple cases). Factory Method = subclasses decide what to create, each a
   separate factory (good when creation is complex or varies). Rule of thumb:
   START simple (dict + function), upgrade to Factory Method when creation needs
   complex init, different factories configure products differently, or you need
   OCP for the factories themselves.
5. Creation depends on configuration/environment, new types are added frequently,
   or creation involves setup/validation/multi-step init — e.g. picking a
   notification channel or transport (ground/sea/air) at runtime.
6. A dict registry + a simple factory function (`_MAP.get(name)()`), or
   `__init_subclass__` auto-registration, or an enum-keyed class map. The simple
   factory function (dict + function) covers ~90% of real cases in Python.
7. Defining `class Truck(Transport, transport_type="ground")` triggers
   `__init_subclass__`, which registers the subclass in the base's `_registry`
   automatically — so a new subclass is available to `create()` with zero extra
   registration code (no manual `register()` call to forget).
8. When you always know which class to create (just call the constructor), there
   are only 2-3 types that won't grow, or there's no complex creation logic.
9. Factory Method creates ONE product (varied by subclass override); Abstract
   Factory creates a FAMILY of related products (varied by which factory
   implementation you pick).

## Abstract Factory
1. Provide an interface for creating FAMILIES of related objects without
   specifying their concrete classes.
2. Factory Method creates ONE product; Abstract Factory creates a whole FAMILY of
   related products that are meant to be used together.
3. A family is a set of related products that must be consistent together (e.g.
   LightButton + LightTextField + LightMenu). The pattern guarantees you never
   mix families — you won't get a LightButton next to a DarkTextField.
4. **AbstractFactory** (`UIFactory` with `create_button/create_text_field/…`),
   **ConcreteFactory** (`LightThemeFactory`, `DarkThemeFactory`), **AbstractProduct**
   (`Button`, `TextField`), **ConcreteProduct** (`LightButton`…). The client
   (`Application`) takes a factory in its constructor and calls the create methods,
   never naming a concrete class.
5. UI themes (light/dark), cross-platform payments (Stripe vs PayPal families of
   processor + refund + receipt), or database dialects — anywhere you swap an
   entire provider/platform at once.
6. You add ONE new concrete factory class (plus its concrete products); no
   existing factory or client code changes. Adding a family = adding a class,
   which is exactly Open/Closed.
7. A dict-of-classes (theme → {role: class}) or a dataclass holding the product
   classes with `create_*` methods. It's enough when you don't need the full
   abstract-class hierarchy and just want to group classes by family.
8. When the products are independent (no family relationship), there's only one
   product type, or creation is simple with no cross-product consistency
   requirement.

## Builder
1. Separate the construction of a complex object from its representation so the
   same process can build different representations. It replaces telescoping
   constructors — a constructor with 10+ positional args where you can't tell
   which arg is `timeout` vs `cache_size` and easily transpose them.
2. **Product** (the complex object, e.g. `Computer`), **Builder** (abstract
   interface of construction steps like `set_cpu/set_ram`), **ConcreteBuilder**
   (implements the steps, e.g. `GamingComputerBuilder`), **Director** (orchestrates
   the step SEQUENCE, calling `set_cpu().set_ram()….build()` in a fixed order).
3. The fluent interface: each setter mutates state and returns `self`, so calls
   chain — `ServerConfig().host("…").port(443).ssl().build()` reads like English
   and lets you set only the fields you care about.
4. When there's no ordering/validation logic — a `@dataclass` with defaults +
   keyword args is self-documenting construction and covers ~80% of "Builder"
   use cases with zero builder code. (`SimpleBuilder` covers the rest generically.)
5. When steps MUST happen in a specific order or required fields must be present.
   It enforces order/completeness — either via Protocol-typed return types that
   only expose the next legal step, or by validating required keys in `build()`
   and raising if any are missing.
6. Constructor: few params, all required. Factory: choose between types, simple
   creation. Builder: many optional params or step-by-step construction with
   ordering/validation. Dataclass: a data container with defaults.
7. When construction involves validation, ordering, or genuine complexity — not
   just to set optional fields (keyword args / dataclass defaults already do
   that in Python).
8. It returns `self` (the builder), so the next method can be called on the
   result — that's what makes the chain / fluent interface work.

## Prototype
1. Specify the kinds of objects to create via a prototypical instance and make
   new objects by cloning it (`obj.clone()`), not by constructing from scratch.
   Cloning wins when construction is expensive (DB queries, API calls, heavy
   init) or you need many near-identical variations of a base object.
2. Shallow copy (`copy.copy`) duplicates the top object but SHARES nested mutable
   refs — mutating `shallow.address.city` also changes the original. Deep copy
   (`copy.deepcopy`) recursively copies everything, so the copy is fully
   independent. Prototype almost always wants a DEEP copy.
3. They let you control cloning behavior — e.g. assign a fresh id per clone, or
   selectively share vs copy fields (shared inventory in `__copy__`, independent
   inventory in `__deepcopy__`). The `memo` dict maps `id(original) → clone` and
   is registered BEFORE recursing so shared/cyclic references aren't duplicated
   and infinite recursion on cycles is prevented.
4. A class holding a dict of pre-configured, named prototype instances; you call
   `create(name, **overrides)` which clones the stored prototype and applies the
   overrides — so you register templates once and stamp out copies on demand.
5. `dataclasses.replace(obj, **changes)` — it returns a NEW dataclass instance
   that's a copy of the original with the given fields replaced, leaving the
   original untouched. It's the most Pythonic prototype for data objects.
6. Objects that are expensive to create and needed in many variations — game
   entities ("clone this enemy template 100 times"), or records fetched from a
   DB/API that you want cheap local copies of.
7. When objects are cheap to construct from scratch, there's no meaningful "base"
   object to clone, or objects have circular references that make deep copy
   complex.
8. Because they're immutable, sharing a reference is safe — nobody can mutate
   them in place, so a "shared" str/int/tuple can never surprise you the way a
   shared mutable `Address` can.

## Singleton
1. Ensure a class has only ONE instance and provide a global access point. It's
   the most overused pattern because it's usually really global mutable state in
   disguise — often a code smell.
2. A module-level instance: a Python module is imported once and cached, so a
   variable defined at module scope is effectively a singleton — same object
   everywhere it's imported, no class or machinery needed.
3. `__new__` returns the cached instance, but `__init__` still runs on EVERY call
   — so `SingletonNew("second")` would re-init and clobber state. It's guarded
   with a `_initialized` flag (`if not hasattr(self, "_initialized")`) so init
   runs only the first time.
4. A metaclass overrides `__call__`, caching the instance in `_instances[cls]`
   and calling `super().__call__` (which runs `__new__` + `__init__`) only ONCE
   — so `__init__` runs exactly once, cleaner than the `__new__` guard, and it
   composes with inheritance.
5. Two threads can both pass the `_instance is None` check before either assigns,
   creating two instances. Double-checked locking fixes it: check without the
   lock (fast path), acquire the lock, then check AGAIN inside the lock before
   creating — the second check prevents the race.
6. Borg (Monkey/shared-state) ensures one STATE, not one INSTANCE: every instance
   sets `self.__dict__ = _shared_state`, so instances are distinct objects
   (`b1 is b2` is False) but share all attributes. Classic Singleton shares the
   identity itself.
7. It creates hidden dependencies, global mutable state, tight coupling that's
   hard to test/mock, mixes lifecycle management with real responsibility (SRP),
   and adds thread-safety complexity. Better: a module-level instance, Dependency
   Injection (pass the one instance to whoever needs it), or a factory that owns
   the lifecycle.
8. For genuinely single expensive resources — connection/thread pools, an
   application config loaded once, or a single logging entry point.
