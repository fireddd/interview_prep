# Pop Quiz — Low-Level Design, Phase 6: Testing

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech unit_testing`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## Unit Testing & Mocking (pytest) — `day_47_unit_testing.py`
1. How does pytest DISCOVER tests — the naming conventions for files, functions, and classes?
2. What do fixtures replace, how are they given to a test, and what are the four fixture scopes?
3. What does `@pytest.mark.parametrize` buy you, and why is it better than a loop of asserts?
4. Name the four test doubles (stub / mock / spy / fake) in one line each, and what "state verification vs behavior verification" means.
5. Mock's `return_value` vs `side_effect` — what's the difference and when do you use each?
6. What does `Mock(spec=SomeClass)` give you over a bare `Mock()`?
7. What does `patch` / `patch.object` do, and what's the "patch where it's LOOKED UP, not where it's defined" rule?
8. How do you assert an interaction happened correctly — name the main Mock assertion methods.
9. Why does dependency injection (DIP) make code easy to test, and what's the guideline about WHAT to assert (contracts vs implementation)?

## SOLID Verification Checklist — `day_48_solid_checklist.py`
1. SRP: what's the one-sentence test for a single responsibility, and what class-name / size smells signal a violation?
2. OCP: state the principle in one line, and what code smells (conditionals, type checks) betray a violation? What's the fix?
3. LSP: what's the single best TEST for LSP, and name two things a subclass must NOT do.
4. ISP: what's the smell that flags an over-fat interface, and how small should an interface be?
5. DIP: what's the core rule about how a class gets its dependencies, and what should high-level modules depend on?
6. Beyond the five principles, what are the per-CLASS design-review questions (size, cohesion, coupling, injection)?
7. Is SOLID a set of hard rules? What's the practical one-question test for whether your design is extensible enough?
8. For every design PATTERN you use, what four questions should you ask to avoid over-engineering?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Unit Testing & Mocking (pytest)
1. Files named `test_*.py` or `*_test.py`; functions named `test_*`; classes named `Test*`. No boilerplate — just write functions with plain `assert`; pytest rewrites the assert to give a rich failure message.
2. Fixtures replace `setUp`/`tearDown` with dependency injection — a fixture is a function decorated with `@pytest.fixture`, and a test receives it by naming it as a PARAMETER (matched by name). Scopes: `function` (default, new per test), `class`, `module`, `session` (one per whole run).
3. It runs the SAME test body against many `(input, expected)` cases, each reported as a SEPARATE test — so one failing case is named and isolated, and you get real per-case pass/fail counts instead of one loop that stops at the first failure.
4. Stub = returns pre-canned responses (`Mock(return_value=...)`). Mock = records calls so you can assert they happened (`assert_called_*`). Spy = wraps a REAL object and records calls (`wraps=real`). Fake = a working lightweight implementation (in-memory DB / dict). State verification checks the resulting VALUE/state; behavior verification checks that the right CALLS were made — mocks/spies do the latter, stubs/fakes support the former.
5. `return_value` makes the mock return a fixed value on every call (a stub). `side_effect` is richer: set it to an exception CLASS/instance to make the call raise, to a function to compute the return dynamically, or to an iterable to return a different value per successive call. Use `side_effect` to simulate failures (e.g. `ConnectionError`) or varying responses.
6. `spec=SomeClass` makes the mock reject attributes/methods that don't exist on the real class — so a typo'd or renamed method (`mock.snd(...)`) raises `AttributeError` instead of silently passing. It keeps the test honest against the real interface.
7. `patch` temporarily replaces an object at a given import location for the duration of the test (as a decorator or context manager); `patch.object` targets a specific attribute on a specific object/class. The rule: patch the name in the module where it is USED/looked up, not where the class is defined — because `from x import y` binds a local name that patching the source module won't affect.
8. `assert_called_once_with(args)` (called exactly once with those args), `assert_called_with(args)` (most recent call), `assert_any_call(args)` (called at least once with those args among many), and the `.call_count` attribute for the number of calls.
9. Because dependencies are passed IN through the constructor (DIP), the test can substitute a mock/fake for the real collaborator with no patching — the class talks to an abstraction, so tests inject a test double. Guideline: test the CONTRACT / observable behavior (was the notifier called with the right args? did the order come back "placed"?), not private implementation details, so refactors don't break tests.

## SOLID Verification Checklist
1. Can you describe the class's purpose in ONE sentence WITHOUT the word "and"? A class should have only one reason to change. Smells: names like `Manager`/`Handler`/`Processor`/`Helper`/`Utils`, more than ~10 public methods, over ~200 lines, or too many imports (spanning many concerns like DB + email + business logic).
2. "Open for extension, closed for modification" — you should add new behavior by adding new CODE, not editing existing code. Smells: long `if/elif` chains that branch on a type/kind, and repeated `isinstance()`/`type()` checks. Fix: replace the conditional with polymorphism, a strategy, or a registry so a new case is a new class, not an edited branch.
3. The best test: run the PARENT's test suite against EVERY subclass — if a subclass fails a test the base passes, LSP is broken. A subclass must NOT strengthen preconditions or weaken postconditions, and must NOT stub inherited methods with `raise NotImplementedError` or a no-op `pass` (that means it can't truly substitute for the parent).
4. Smell: a `pass`/no-op or `raise NotImplementedError` implementation of an interface method — it means the implementer was forced to depend on a method it doesn't use. Keep interfaces small (~3–5 methods); split a fat interface so each client sees only what it needs (use `Protocol` for structural typing).
5. Dependencies are INJECTED through `__init__`, never created inside the class (`self.db = Postgres()` is the violation). High-level modules should depend on ABSTRACTIONS (an ABC/`Protocol`), not concrete implementations — so you can swap real for fake/mock and there's no direct import of a concrete class in the business logic.
6. Naming (does the name describe it?), Size (< ~200 lines, < 10 public methods?), Cohesion (do all methods use the same instance vars?), Coupling (can you test it in isolation?), Extension (add a feature without modifying it?), Contracts (do subclasses honor the parent?), Interfaces (do clients see only what they need?), Injection (are deps passed in, not created?).
7. No — SOLID is a set of GUIDELINES, not absolute rules; prefer the simplest solution and only add abstraction when complexity demands it. The practical test: "If I need to add feature X, how many files do I change?" — ideally 1–2, not 10.
8. Necessity (does the pattern solve a REAL problem here?), Simplicity (could a plain function/dict work instead?), Over-engineering (am I abstracting for a future that may never come?), Readability (would another dev understand it in 5 minutes?).
