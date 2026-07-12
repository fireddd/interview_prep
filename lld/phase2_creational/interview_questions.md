# Interview Questions — phase2_creational

_Low-Level Design curriculum. Firm-attributed questions for the creational patterns (Factory Method, Abstract Factory, Builder, Prototype, Singleton). Day numbers point to the content/exercise file that prepares you for each question._

- "You have a `create_notification` function that's a growing if/elif chain over channel type. Refactor it so adding a new channel doesn't touch existing code. Which pattern, and why does it satisfy Open/Closed?" — Amazon (Day 12)
- "What's the difference between a Simple Factory, the Factory Method pattern, and just calling a constructor? When is each the right call?" — Microsoft (Day 12)
- "Show how `__init_subclass__` gives you auto-registration for a factory. What's the tradeoff versus an explicit registry dict?" — Google (Day 12)
- "Design a payment-method factory for a checkout service. New providers get added monthly — how do you keep the client code stable as they're added?" — Stripe (Day 12)
- "GoF Factory Method is a method that subclasses override, not a standalone function. Show the Creator/ConcreteCreator structure and explain why the factory lives as a method on the class that consumes the product — what does that buy you over a free function?" — Databricks (Day 12)
- "Factory Method vs Abstract Factory — draw the line. Give one system where you'd start with Factory Method and later need to upgrade to Abstract Factory." — Uber (Day 12, 13)
- "You're building a cross-platform UI toolkit with Light and Dark themes. How do you guarantee a Light button never renders next to a Dark text field? Which pattern enforces that family consistency?" — Atlassian (Day 13)
- "Explain 'product family' in Abstract Factory. What breaks if a client mixes objects from two different concrete factories?" — Microsoft (Day 13)
- "Abstract Factory makes swapping a whole family cheap but adding a brand-new product type expensive — every concrete factory must change. Explain that asymmetry and how you'd soften it when you know new product types are coming." — Netflix (Day 13)
- "Design the object-creation layer for a game that spawns enemies from different factions, where each faction has a matched body, weapon, and loot table. Which creational pattern keeps the family consistent, and how do you swap the whole family at runtime?" — Meta (Day 13)
- "You have a `ServerConfig` constructor taking 10 positional args and callers keep transposing them. Fix it with a fluent API and validate invariants before the object exists. Where exactly does validation belong?" — Amazon (Day 14)
- "Builder pattern: what's the role of the Director, and when do you actually need one versus just chaining setters on the builder?" — Flipkart (Day 14)
- "Compare the Builder pattern to Python's keyword-only arguments with defaults. For a config object with 12 optional fields, when does a real Builder actually beat `__init__(*, ...)` with validation, and when is it ceremony?" — Airbnb (Day 14)
- "Design a fluent query/request builder for an internal API client. How do you make illegal states unrepresentable and return an immutable product from `build()`?" — Stripe (Day 14)
- "Walk through shallow copy vs deep copy in Python. Given a `Person` holding a mutable `Address`, show a concrete bug when you use `copy.copy()` for a prototype." — Google (Day 15)
- "You need thousands of objects that are expensive to configure but differ only slightly. Compare rebuilding each from a factory versus cloning a registered prototype. When does Prototype win?" — Uber (Day 15)
- "Design a prototype registry that hands out pre-configured clones by name. Why is cloning a registered template often cheaper than re-running a factory, and where does the deep-copy cost bite you?" — LinkedIn (Day 15)
- "How do `__copy__` and `__deepcopy__` work, and what is the `memo` dict for? Why does deep-copying a graph with cycles need it?" — Two Sigma (Day 15)
- "Give me five ways to implement a Singleton in Python and rank them. Why is a module-level instance usually the most Pythonic answer?" — Amazon (Day 16)
- "Implement a thread-safe Singleton. Explain double-checked locking: what are the two checks, and why is the first one outside the lock?" — Jane Street (Day 16)
- "Singleton is often called an anti-pattern. What concrete testing and coupling problems does it cause, and what would you use instead in a service that needs one shared config object?" — Atlassian (Day 16)
- "Explain the Borg (Monostate) pattern. How does 'one shared state' differ from 'one shared instance', and when would you prefer it?" — Optiver (Day 16)
- "Design an object pool for expensive DB connections. How does acquire/release work, what happens on pool exhaustion, and why must you reset an object's state before it goes back in the pool?" — Booking.com (Day 16)
- "When is an object pool even worth it in a garbage-collected language like Python? Give the allocation/setup-cost condition that justifies pooling and one case where it's a premature optimization that just adds bug surface." — PhonePe (Day 16)
- "Your team banned Singletons and told everyone to inject dependencies instead. Rewrite a `Logger.instance()` global into a constructor-injected design. What did you gain for testing, and where do you now wire up the single instance?" — Uber (Day 16)
- "A DI container wires your whole object graph from configuration. What does it buy over hand-wiring in `main()`, and what magic/debugging cost does it add? When is a manual composition-root wiring the better call?" — Stripe (Day 16)
- "Design a market-data / connection-pool singleton accessed by many worker threads. What race exists at first construction, and how do you close it without paying a lock cost on every access?" — Jane Street (Day 16)
- "You're wiring a system that needs a factory to produce products AND a single registry that owns those factories. How do Singleton and Abstract Factory compose, and what are the lifecycle risks?" — Flipkart (Day 13, 16)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. The follow-up "twist" — usually 'now make it run / thread-safe / handle this edge case' — is what's actually graded._

- "Create an object of a class that has only a private constructor." — DE Shaw (Day 16)
  - ↳ Twist: reach for a static factory method; the interviewer then chains into Singleton, virtual destructor vs. virtual constructor, and composition vs. inheritance.
