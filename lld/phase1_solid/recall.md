# Recall — Phase 1: SOLID

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase1_solid`.

## Day 07 — Single Responsibility Principle
- Q: State SRP precisely — what does "one reason to change" actually mean?
  A: A class should answer to exactly one stakeholder / axis of change. "One
     reason to change" = one actor who could request a change. Two actors ->
     two reasons -> split.
- Q: What's the fastest smell test for an SRP violation in a class description?
  A: If you describe the class using "and" (it parses payments AND emails
     receipts), it probably has more than one responsibility.
- Q: Why can over-splitting also violate the spirit of SRP?
  A: SRP is "group what changes together." Splitting things that always change
     together creates needless coupling across classes and hurts cohesion —
     the opposite failure mode.

## Day 08 — Open/Closed Principle
- Q: State OCP and the mechanism that makes it possible.
  A: Software should be open for extension, closed for modification: add new
     behavior by adding new code, not editing tested code. Polymorphism (a
     stable abstraction with swappable implementations) is what enables it.
- Q: What's the #1 code smell that signals a missing OCP seam?
  A: An if/elif chain that type-checks or switches on a "kind"/enum — every new
     kind edits that chain. Replace with polymorphism / a strategy / a registry.
- Q: Name three concrete OCP techniques and the simplest one in Python.
  A: Polymorphism (subclasses), the Strategy pattern, a plugin registry, and
     decorators. Simplest in Python: a dict mapping keys -> functions.
- Q: When is applying OCP a mistake?
  A: When the code is simple and stable. Speculative abstraction for a variation
     that never comes adds indirection with no payoff — YAGNI.

## Day 09 — Liskov Substitution Principle
- Q: What is the operational test for an LSP violation?
  A: Substitute a subclass wherever the parent is expected; if code written
     against the parent breaks, LSP is violated and the hierarchy is wrong.
- Q: How may a valid subclass vary its input and output contracts?
  A: Preconditions may only WEAKEN (accept more inputs); postconditions may only
     STRENGTHEN (promise more). Strengthening inputs or weakening outputs breaks
     substitutability.
- Q: Why is `raise NotImplementedError` in an inherited method an LSP red flag,
     and what's the fix?
  A: It means the subclass can't honor the parent's contract, so it isn't
     substitutable. Fix by restructuring — pull the method out, or use sibling
     classes / composition instead of forcing a bad "is-a".
- Q: How do you test for LSP compliance across a hierarchy?
  A: Write the behavioral tests against the BASE type and run the same suite on
     every subclass. If one fails, that subclass isn't substitutable.

## Day 10 — Interface Segregation Principle
- Q: State ISP and whose perspective it takes.
  A: No client should be forced to depend on methods it doesn't use. It's the
     CLIENT's view (what a caller needs), whereas SRP is the CLASS's view (what
     a class is responsible for).
- Q: What harm does a "fat" interface cause implementors and callers?
  A: Implementors must supply meaningless/stub methods (often raising), and
     callers get coupled to methods they never call, so unrelated changes ripple.
- Q: What Python feature is the natural fit for ISP, and why?
  A: `typing.Protocol` — structural typing means a class satisfies a small
     role-interface without inheriting it, so you can define narrow, role-based
     interfaces (3-5 methods) with zero coupling.
- Q: What's the ISP rule of thumb when writing a function signature?
  A: Accept the MINIMUM interface you actually use (e.g. `Iterable` not `list`),
     so the widest set of callers can pass in what they have.

## Day 11 — Dependency Inversion Principle
- Q: State DIP — which way do dependencies point and who owns the abstraction?
  A: High- and low-level modules both depend on abstractions, not on each other.
     Crucially the abstraction is OWNED by the high-level module (defined for its
     needs), and the low-level module implements it.
- Q: What's the concrete anti-pattern DIP removes, and the cleanest Python fix?
  A: A class that instantiates its own concrete dependency (`self.db =
     PostgresClient()`), hard-wiring it. Fix: inject the dependency via the
     constructor, typed as a Protocol/ABC.
- Q: What is the single biggest practical payoff of DIP?
  A: Testability — you inject a fake/stub in tests instead of standing up the
     real service, so units test in isolation, fast and deterministic.
- Q: Duck typing already gives loose coupling in Python — what does a Protocol
     add on top?
  A: Static type safety and a documented contract: duck typing gives DIP at
     runtime for free, Protocol makes the required interface explicit and
     checkable without forcing inheritance.
