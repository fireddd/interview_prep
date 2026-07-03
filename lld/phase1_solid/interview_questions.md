# Interview Questions — phase1_solid

_LLD curriculum. Firm-attributed questions for the SOLID principles phase. Day numbers point to the content/exercise file (Days 7-11) that prepares you for each question._

- "Define the Single Responsibility Principle in terms of 'reasons to change'. Given a `UserManager` that authenticates, emails, persists, and reports, split it and name each new class." — Amazon (Day 7)
- "In Python a module can be a unit of organization, not just a class. When is a module of well-named functions the better SRP boundary than a class of static methods?" — Google (Day 7)
- "Here's a 250-line `OrderManager` that does pricing, tax, persistence, email, and inventory. Walk me through refactoring it and what each extracted class's single reason to change is." — Uber (Day 7)
- "What code smells make you suspect an SRP violation before you even read the methods? Give at least four." — Atlassian (Day 7)
- "State the Open/Closed Principle. Show how to add a new discount type to a checkout flow without editing the existing pricing code." — Stripe (Day 8)
- "You have an `if/elif` ladder over a `payment_type` string that grows with every new method. Refactor it to satisfy OCP. What replaces the ladder?" — Flipkart (Day 8)
- "How do first-class functions and the Strategy pattern relate to OCP in Python? When is a full ABC strategy overkill versus just passing a callable?" — Two Sigma (Day 8)
- "Give a concrete example where making code 'open for extension' too early is over-engineering. How do you decide which axis to leave open?" — Microsoft (Day 8)
- "Explain the Liskov Substitution Principle formally. Then explain why `Square extends Rectangle` with independent width/height setters violates it." — Jane Street (Day 9)
- "List the behavioral rules a subclass must not break to stay LSP-clean: preconditions, postconditions, invariants, exceptions. Give an example of each violation." — IMC (Day 9)
- "A `Bird` base class has `fly()`, and `Ostrich` overrides it to raise NotImplementedError. Why is that an LSP violation and how do you fix the hierarchy?" — Amazon (Day 9)
- "How would you prove substitutability in a test suite — i.e., write one test that must pass for every subtype of an abstraction?" — Optiver (Day 9)
- "State the Interface Segregation Principle. Given a fat `IWorker` interface with `work/eat/sleep/recharge`, redesign it so a `Robot` isn't forced to implement `eat`." — Uber (Day 10)
- "In Python, how do `typing.Protocol` and small ABCs let you follow ISP with structural typing? What's a `runtime_checkable` Protocol and its limitation?" — Meta (Day 10)
- "Why is a class implementing methods that just `pass` (no-ops) a symptom of an ISP problem? How does that also interact with LSP?" — Atlassian (Day 10)
- "State both halves of the Dependency Inversion Principle. Then refactor a `ReportGenerator` that news up a concrete `MySQLDatabase` internally." — Google (Day 11)
- "Explain the difference between dependency inversion and dependency injection. Show constructor injection making a service testable without a real database." — Stripe (Day 11)
- "In a low-latency system you want to swap a real market-data feed for a recorded one in tests. Which SOLID principle enables that and how do you wire it?" — Jane Street (Day 11)
- "Walk me through designing a checkout pipeline that applies all five SOLID principles at once. Where does each principle show up in your class diagram?" — Microsoft (Day 7, 11)
- "SOLID can be taken too far into a maze of tiny classes and interfaces. Give two heuristics for knowing when you've applied enough abstraction and should stop." — Flipkart (Day 8, 10)
