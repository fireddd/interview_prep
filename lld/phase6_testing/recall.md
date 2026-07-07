# Recall — Phase 6: Testing

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track lld/phase6_testing`.

## Day 47 — Unit Testing Patterns with pytest
- Q: The four test doubles — Stub, Mock, Spy, Fake — what distinguishes them and which Python tool implements each?
  A: Stub returns canned responses (`Mock(return_value=/side_effect=)`); Mock verifies calls happened (`Mock()` + `assert_called_*`); Spy wraps a real object and records calls (`wraps=real`); Fake is a working alternative impl (in-memory dict/DB). `patch` replaces module-level objects.
- Q: When mocking a dependency, why prefer `Mock(spec=SomeClass)` over a bare `Mock()`?
  A: `spec` constrains the mock to the real class's attributes/methods, so calling a nonexistent method raises `AttributeError` instead of silently returning another Mock — it catches typos and API drift.
- Q: `patch`/`patch.object` — what does it replace, for how long, and the classic gotcha?
  A: It replaces an object at a specific location for the test's duration, then restores it. Gotcha: patch where the name is *looked up* (the importing module), not where it's *defined*.
- Q: Why does DIP make a class easy to unit-test, and what should the test actually assert?
  A: Constructor-injected dependencies can be swapped for a Mock/fake, so you test the unit in isolation. Assert the CONTRACT (was `send` called once with these args?) — not implementation details.

## Day 48 — SOLID Verification Checklist
- Q: What is the single best test for LSP compliance across a hierarchy?
  A: Run the base class's contract test suite against EVERY subclass; if any fails, LSP is violated. Red flags: `raise NotImplementedError` or a no-op `pass` in an inherited method.
- Q: The OCP smell detector flags two code patterns — what are they and the fix?
  A: More than ~2 `isinstance`/`type()` checks, and long `if/elif` chains switching on a "kind". Fix: replace with polymorphism, Strategy, or a registry so a new kind ADDS code instead of editing the chain.
- Q: The lesson distills OCP into one operational review question — what is it?
  A: "If I need to add feature X, how many files do I change?" Ideally 1–2, not 10. Few files touched = good extension seams; many = a missing abstraction.
- Q: How does an SRP smell differ from an ISP smell on the checklist?
  A: SRP is the CLASS's view — one reason/actor to change (smells: broad names like Manager/Handler, >10 methods, >5 imports). ISP is the CLIENT's view — small role interfaces (3–5 methods), no `pass`/no-op stub implementations forced on a client.
