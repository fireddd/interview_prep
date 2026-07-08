# Pop Quiz — Low-Level Design, Phase 1: SOLID

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a principle's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech srp`

<!-- FORMAT: `## Principle — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Principle` + number. -->

## Single Responsibility Principle (SRP) — `day_07_srp.py`
1. State SRP in one line, and define "a reason to change" the way that actually helps you spot violations.
2. What's the smell SRP fixes? Name three concrete code smells that flag an SRP violation.
3. Give the classic before/after: a `UserManager` (or `OrderManager`) doing four things — what are they, and what do you split it into?
4. In the refactor, what is the ONE job of the coordinating `OrderService`, and how does it differ from the four services it uses?
5. How small is too small? Give the test for whether two methods belong in the same class.
6. What's the Python twist on SRP that Java doesn't emphasize?
7. What's the interview one-liner for SRP?

## Open/Closed Principle (OCP) — `day_08_ocp.py`
1. State OCP in one line and translate it into a practical rule about code changes.
2. What's the smell OCP fixes? What's the #1 red-flag pattern?
3. Why is modifying existing working code risky — name two costs OCP avoids.
4. Give the before/after: the `if/elif shape["type"]` area function — what's the polymorphism-based fix?
5. Name the three OCP techniques shown, and which is the most Pythonic.
6. How does a dict-of-functions registry (with a `@register` decorator) achieve OCP?
7. When is OCP overkill — when should you just write the `if/elif`?
8. What's the interview one-liner for OCP?

## Liskov Substitution Principle (LSP) — `day_09_lsp.py`
1. State LSP in one line. What must be true about substituting a subclass for its parent?
2. What's the smell LSP fixes? Name three subclass behaviors that violate it.
3. Walk the Rectangle/Square violation: why does `Square(Rectangle)` break, and what's the fix?
4. Walk the Bird/Penguin violation and its fix.
5. State the precondition and postcondition rules a subclass must obey.
6. What's the concrete test for an LSP violation involving the parent's test suite?
7. Why does LSP matter MORE in Python than in a statically typed language?
8. What's the interview one-liner for LSP?

## Interface Segregation Principle (ISP) — `day_10_isp.py`
1. State ISP in one line. What does it prefer — few large interfaces or many small ones?
2. What's the smell ISP fixes? What is a "fat interface" and what does it force on implementors?
3. Give the before/after: the `IWorker` interface with `work/eat/sleep/recharge/oil_joints` — what breaks for `Human` and `Robot`, and what's the fix?
4. Name three concrete red flags of an ISP violation.
5. How does Python's duck typing give you ISP "for free," and when must you still think about ISP explicitly?
6. Give the repository example: how does splitting `Read`/`Write` interfaces serve a read-only client?
7. ISP vs SRP — what's the difference in perspective?
8. What's the interview one-liner for ISP?

## Dependency Inversion Principle (DIP) — `day_11_dip.py`
1. State DIP's two clauses in one line each. What is being "inverted"?
2. What's the smell DIP fixes? Give the tightly-coupled before example and its problems.
3. Give the after: how does injecting a `DataSource` abstraction into `ReportGenerator` fix it?
4. DIP vs Dependency Injection — what's the relationship, and name the three DI styles (and the preferred one).
5. Which way should the dependency arrow point, and where does the abstraction "live"?
6. Why is property injection discouraged versus constructor injection?
7. What's the single biggest practical benefit of DIP, and how does the `InMemoryDatabase`/fake demonstrate it?
8. What's the interview one-liner for DIP?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Single Responsibility Principle (SRP)
1. A class should have only ONE reason to change. "A reason to change" = one actor/stakeholder whose requirements could force you to modify the class — so ask "WHO would request a change here?" Different stakeholders = different reasons = SRP violation.
2. The smell is a class that does several unrelated things, so unrelated changes all land in it and ripple into each other. Red flags: the name contains "And"/"Manager"/"Handler"; methods don't share the same instance variables; you can't describe its purpose without saying "and"; it imports from many unrelated modules; it's very long (>200 lines).
3. `OrderManager` did pricing/tax, DB persistence, sending confirmation emails, and updating inventory — four stakeholders (analytics/finance, DBA, marketing, ops). Split into `PricingService`, `OrderRepository`, `NotificationService`, `InventoryService`, plus an `OrderService` that coordinates them.
4. `OrderService` only COORDINATES the workflow — it calls the four services in order and stitches the result together, but does none of their work itself. The four services each own one concrete responsibility (compute, persist, notify, adjust stock); the coordinator owns the sequencing.
5. Ask: "Would DIFFERENT stakeholders change these methods independently?" If they'd all change together for the same reason, they're ONE responsibility and belong together. SRP does NOT mean one method per class — `AdditionService`/`SubtractionService` is too granular; a single `Calculator` is right.
6. In Python a MODULE (file) is also a unit of organization, not just a class. A module of well-named functions (e.g. `math_utils.py` with `add`, `sub`) is often cleaner than a class of static methods — you don't need a class just to group functions.
7. "One class, one reason to change — if you describe it with an 'and,' split it. Group what changes together, separate what changes for different actors."

## Open/Closed Principle (OCP)
1. Software entities should be OPEN for extension but CLOSED for modification. Practical rule: you should be able to ADD new behavior by writing NEW code, without editing existing, working code.
2. The smell is that every new variant forces you to edit the same function/switch. #1 red flag: `if/elif` (or `switch`) chains that branch on an object's type or a type string — plus scattered `isinstance()` checks and comments like "add new types here."
3. Every edit to working code risks introducing bugs into features that already work, forces you to re-test everything it touches, and creates merge conflicts with others on the same code. OCP lets new behavior arrive as isolated new code that can't break the old paths.
4. Before: `calculate_area(shape)` with `if shape["type"] == "circle"/... elif ...` — every new shape edits it. After: a `Shape` ABC with an abstract `area()`, and one subclass per shape (`Circle`, `Rectangle`, `Triangle`); a `total_area(shapes)` that calls `s.area()` never changes when a new shape is added.
5. (1) Polymorphism via an ABC/class hierarchy; (2) a Strategy/registry — a dict mapping keys to functions, populated by a `@register` decorator; (3) a plugin system via `__init_subclass__` that auto-registers subclasses. The dict-of-functions registry is the most Pythonic / simplest.
6. You keep a `AREA_CALCULATORS = {}` dict and a `@register_area("circle")` decorator that inserts the function under its key; `calculate_area` just looks up and calls it. Adding a triangle is a new function with a new `@register_area("triangle")` — zero edits to existing code.
7. OCP is overkill when the variation is truly stable or tiny — 2-3 types that will never grow, or fixed sets like days of the week / card suits. Premature abstraction is worse than a simple `if/elif`. Apply OCP once you've ALREADY seen "add a type → edit this code," or the area changes often / is shared by many devs / is library code.
8. "Add new behavior with new code, don't modify working code — reach for polymorphism or a registry the moment you see an `if/elif` chain switching on type."

## Liskov Substitution Principle (LSP)
1. Objects of a superclass must be replaceable by objects of any subclass without breaking the program's correctness. Code written against the base type must work unchanged for every subtype — no surprises.
2. The smell is inheritance that lies — a subclass that isn't really substitutable. Violations: it throws unexpected exceptions (e.g. `NotImplementedError`) from an inherited method, silently no-ops a method, changes a method's meaning/adds surprising side effects, or forces the caller to check its concrete subtype first.
3. `Square(Rectangle)` overrides the width/height setters so setting one also sets the other. A function that sets `width=5, height=10` and asserts `area == 50` passes for Rectangle but gets 100 for Square — the invariant "width and height are independent" is broken. Fix: don't inherit; make `Rectangle` and `Square` SIBLINGS under a common `Shape` interface, each with its own `area()`.
4. `Penguin(Bird)` overrides `fly()` to raise `NotImplementedError`, so any code calling `fly()` on a `Bird` crashes for penguins. Fix: separate "can fly" from "is a bird" — a `Bird` ABC with `move()`/`eat()`, then `FlyingBird` and `SwimmingBird` subclasses; `Eagle` moves by flying, `Penguin` moves by swimming. Every bird can `move()`, no exceptions.
5. Preconditions (inputs): a subclass may WEAKEN them (accept more) but must NOT STRENGTHEN them (reject inputs the parent accepted). Postconditions (outputs): a subclass may STRENGTHEN them (guarantee more, e.g. positive instead of non-negative) but must NOT WEAKEN them. And it must not break the parent's invariants.
6. Write the parent's tests, then run them against EVERY subclass — they must all pass. If you find yourself needing to skip or special-case tests for a particular subclass, LSP is violated.
7. Python has no compile-time type checking, so a broken substitution isn't caught until it blows up at RUNTIME (often in production). Static languages can catch some contract mismatches at compile time; in Python you lean on ABCs, Protocols, type hints, and base-class tests to defend LSP.
8. "If you can't swap a subclass in for its parent without the caller noticing, the inheritance is wrong — no surprise exceptions, no no-ops, no side effects; prefer siblings or composition over forcing a bad 'is-a'."

## Interface Segregation Principle (ISP)
1. Clients should not be forced to depend on methods they don't use. It prefers MANY small, focused (role-based) interfaces over one large one.
2. The smell is a "fat interface" — a big interface that forces every implementor to provide methods it doesn't need, so classes fill them with `pass`/no-ops or `raise NotImplementedError`. That misleads callers about what actually works and couples unrelated classes to changes in methods they never use.
3. `IWorker` demanded `work/eat/sleep/recharge/oil_joints`. `Human` has to no-op `recharge`/`oil_joints`; `Robot` has to no-op `eat`/`sleep` — meaningless stubs. Fix: split into small interfaces (`Workable`, `Feedable`, `Sleepable`, `Rechargeable`, `Maintainable`), and each class implements only the ones it truly does (`HumanWorker` = Workable+Feedable+Sleepable; `RobotWorker` = Workable+Rechargeable+Maintainable). Functions then accept the minimal role (`assign_work(worker: CanWork)`).
4. Classes implementing methods as `pass`/`NotImplementedError`; large interfaces where most implementors use only a subset; tests whose mocks must stub many unused methods; "god interfaces" with 10+ methods; a parameter typed as a big interface when only 1-2 of its methods are called.
5. Duck typing means a function only ever calls the methods it actually uses — it never declares (or is bound to) a full interface — so implementors aren't forced to satisfy unused methods. You still need ISP thinking when designing explicit ABCs/`Protocol`s for a framework, service, or repository/gateway that others implement.
6. Split the repository into a `ReadRepository` (`find_by_id`, `find_all`) and a `WriteRepository` (`save`, `delete`), with a `FullRepository` combining both. A read-only `ReportService` depends only on `ReadRepository`, so it never sees `save`/`delete` — it can't misuse them, and it's trivial to mock.
7. SRP is about the CLASS's implementation ("one reason to change"); ISP is about the CLIENT's view of the interface ("depend only on what you use"). A class can satisfy SRP (one cohesive CRUD repository) yet violate ISP if a read-only client is forced to see `save`/`delete` — ISP says split the interface the clients see.
8. "Keep interfaces small and role-based so clients depend only on the methods they actually use — no client should be forced to implement or see methods it doesn't need; in Python, `Protocol` makes this cheap."

## Dependency Inversion Principle (DIP)
1. (A) High-level modules should not depend on low-level modules; both should depend on abstractions. (B) Abstractions should not depend on details; details should depend on abstractions. What's "inverted" is the dependency direction: instead of high-level → low-level, both point at an abstraction the high-level module owns.
2. The smell is hardcoded concrete dependencies. Before: `ReportGenerator.__init__` does `self._db = MySQLDatabase()` — it creates its own dependency. Problems: you can't test it without a real MySQL, you can't switch to Postgres without editing `ReportGenerator`, business logic KNOWS about a low-level detail, and DB changes ripple up.
3. Define a `DataSource` abstraction (a `Protocol`/ABC with `query`) and INJECT it via the constructor: `ReportGenerator(data_source: DataSource)`. Now it depends only on the abstraction — pass `MySQLDatabase`, `PostgreSQLDatabase`, or `InMemoryDatabase` with zero changes to `ReportGenerator`.
4. DIP is the goal (depend on abstractions); Dependency Injection is the MECHANISM that achieves it (pass dependencies in from outside). Three styles: constructor injection (preferred — object is valid immediately), method injection (per-call dependencies), and property injection (rare, avoid).
5. WRONG: high-level → low-level (`OrderService → MySQLDatabase`). RIGHT: high-level → abstraction ← low-level (`OrderService → DataSource ← MySQLDatabase`). The abstraction belongs to / lives with the HIGH-LEVEL module, not the low-level detail — that ownership reversal is the "inversion."
6. With property injection the dependency is `None` until someone sets it, so the object is in an invalid, half-constructed state and crashes if a method runs before the property is set. Constructor injection guarantees every required dependency is present the moment the object exists.
7. Testability. Because the high-level class depends on an abstraction, you inject a fake/`InMemoryDatabase` in tests and verify business logic in milliseconds with no real DB, network, or seeded data — e.g. `ReportGenerator(InMemoryDatabase([...]))` asserts the report count without any infrastructure.
8. "Don't instantiate your dependencies — depend on an abstraction (Protocol/ABC) and inject the concrete implementation from outside; the abstraction belongs to the high-level module, and the payoff is trivially testable code."
