# Low-Level Design & Python Fundamentals — Schedule

**Goal**: Java/OOP programmer → fluent Python object modeling and interview-ready
LLD (SOLID, all 23 GoF patterns, classic design problems, testing, Python memory
internals).

**Format**: 87 lesson-days + 11 phase capstones + interview prep. Weekend pace
(~2 lessons/weekend) ≈ 10 months; daily pace ≈ 3 months.

**Language**: Python 3 (stdlib only). Every lesson is a standalone runnable program.

**Reference**: GoF *Design Patterns*; refactoring.guru/design-patterns (all 23
patterns). This module ports and extends a Python LLD study repo into the
repo-standard phase/content/exercises/capstone layout.

---

## How to Use This Curriculum

```
Per lesson (content/day_NN_*.py):
  Read   → run the file, read the KEY TAKEAWAYS, take notes
  Do     → exercises/exercise_day_NN.py: write your answer, THEN read the solution
  Recall → at phase end, answer interview_questions.md cold, build the capstone

Folder layout — everything for a phase lives in that phase's folder:
  phaseN_xxx/
    content/                 day_NN_*.py teaching files (runnable)
    exercises/               exercise_day_NN.py practice files (runnable)
    capstone/                the phase integration project
    interview_questions.md   firm-attributed questions for this phase
```

---

## Fast-Track Order (high-yield first)

The phases below are the linear *reference* path, ordered pedagogically. If you
are interviewing soon, front-load the highest-ROI material:

| Order | Block | Days | Why first |
|-------|-------|------|-----------|
| 1 | **SOLID + core patterns** | Ph1 (D7–11), Ph2 (D12–16), Ph4 Strategy/Observer/State/Command (D24–28) | These are the patterns interviewers name directly and the vocabulary for every design round. |
| 2 | **Real-world LLD problems** ⭐ | Ph5 (D35–46) | The actual "design X" round: parking lot, elevator, rate limiter, ATM, booking, tic-tac-toe. Practice out loud. |
| 2b | **Machine coding — Indian firms** ⭐ | Ph8 (D59–67) | If interviewing at Flipkart/Meesho/Swiggy/PhonePe/Razorpay/Groww etc.: the 90-min timed build. Start with the Day 59 playbook. |
| 2c | **Distributed / systems LLD** ⭐ | Ph9 (D68–75) | If interviewing at Uber/Databricks/LinkedIn/Stripe/Google etc.: distributed cache, message queue, idempotent APIs, feature flags. |
| 2d | **Thread-safe / concurrent LLD** ⭐ | Ph10 (D76–81) | If the round is "design a thread-safe X" (HFT firms especially): blocking queue, LRU, thread pool, deadlock-free transfer, RW lock. |
| 3 | **Python object model** | Ph0 (D1–6) | Dunder methods, properties, dataclasses, ABC/Protocol, first-class functions — needed to write any of the above idiomatically. |
| 4 | **Python memory internals** ⭐ | Ph7 (D49–58) | Where Python-heavy trading firms probe hardest: refcounting, GC, `__slots__`, `weakref`, leaks. |
| 5 | **Remaining structural/behavioral** | Ph3 (D17–23), Ph4 rest (D29–34) | Rounds out the pattern catalog. |
| 6 | **Testing & quality** | Ph6 (D47–48) | TDD, mocking, and a SOLID review checklist to critique any design. |

---

**✚** marks firm-specific problems that broaden coverage (Days 82–87); they live
in their phase's folder (8/9/10) even though their day numbers continue past the
base sequence.

## Phase 0: Python OOP Foundations (Days 1-6)

*Goal*: See how Python's object model differs from Java — many patterns look
different or disappear entirely. This is the vocabulary the rest of the module
uses.

| Day | Topic | Key Concepts |
|-----|-------|--------------|
| 1 | Classes vs Java Classes | explicit `self`, instance/class/static methods, `_private` convention, duck typing |
| 2 | Dunder (Magic) Methods | `__repr__`/`__eq__`/`__hash__`/`__lt__`, `__len__`/`__getitem__`/`__iter__`, `__enter__`/`__exit__`, `__call__` |
| 3 | Python-Specific OOP | `@property`, `@dataclass`, ABCs, `Protocol` (structural typing), multiple inheritance & MRO |
| 4 | First-Class Functions & Closures | functions as objects, `lambda`/`partial`, closures, decorators |
| 5 | Idioms That Replace Patterns | generators=Iterator, context managers, decorators, `__init_subclass__`, `__new__` |
| 6 | Imports, Modules & Packages | absolute/relative imports, `__name__`/`__main__`, packages, circular imports |
| — | **Capstone: Pythonic Data Model** | build a value object + container using the whole object model |

## Phase 1: SOLID Principles (Days 7-11)

*Goal*: Internalize the principles that tell you *when* a pattern is warranted.

| Day | Topic | Key Concepts |
|-----|-------|--------------|
| 7 | Single Responsibility (SRP) | one reason to change; split a god-class; modules as a unit of organization |
| 8 | Open/Closed (OCP) | open for extension, closed for modification; duck typing & first-class functions |
| 9 | Liskov Substitution (LSP) | subtypes substitutable; the Rectangle/Square & Penguin traps |
| 10 | Interface Segregation (ISP) | small focused `Protocol`s over fat ABCs |
| 11 | Dependency Inversion (DIP) | depend on abstractions; constructor injection |
| — | **Capstone: SOLID Refactor** | refactor a god-object app applying all five principles |

## Phase 2: Creational Patterns (Days 12-16)

*Goal*: Control *how* objects are created.

| Day | Pattern | One-liner |
|-----|---------|-----------|
| 12 | Factory Method | subclass decides which concrete class to instantiate |
| 13 | Abstract Factory | create families of related objects |
| 14 | Builder | step-by-step fluent construction with validation |
| 15 | Prototype | clone a configured instance instead of rebuilding it |
| 16 | Singleton | one instance; the `__new__`/metaclass/module ways, and why it's often an anti-pattern |
| — | **Capstone: Creational Pipeline** | one system using all five creational patterns |

## Phase 3: Structural Patterns (Days 17-23)

*Goal*: Compose objects into larger structures.

| Day | Pattern | One-liner |
|-----|---------|-----------|
| 17 | Adapter | make an incompatible interface fit |
| 18 | Bridge | separate an abstraction from its implementation |
| 19 | Composite | treat trees of objects uniformly |
| 20 | Decorator | add behavior by wrapping (vs Python `@decorator`) |
| 21 | Facade | one simple entry point over a subsystem |
| 22 | Flyweight | share immutable state across many objects |
| 23 | Proxy | stand-in for lazy loading / access control / caching |
| — | **Capstone: Structural Filesystem** | a virtual filesystem/media library using all seven |

## Phase 4: Behavioral Patterns (Days 24-34)

*Goal*: Assign responsibilities and manage communication between objects. All 11
GoF behavioral patterns — including **Interpreter** (added to complete the set).

| Day | Pattern | One-liner |
|-----|---------|-----------|
| 24 | Strategy | swap an algorithm at runtime (often just a function in Python) |
| 25 | Observer | publish/subscribe notifications |
| 26 | Command | encapsulate a request as an object; undo/redo |
| 27 | Template Method | fixed skeleton, overridable steps |
| 28 | State | behavior changes with internal state |
| 29 | Chain of Responsibility | pass a request along handlers |
| 30 | Iterator | sequential access (Python generators) |
| 31 | Mediator | centralize many-to-many communication |
| 32 | Memento | capture/restore state (snapshots) |
| 33 | Visitor | add operations to a type hierarchy without editing it |
| 34 | Interpreter | evaluate sentences in a small grammar (AST) |
| — | **Capstone: Behavioral Workflow Engine** | integrate Command+State+Observer+Strategy+CoR |

## Phase 5: Real-World LLD Problems (Days 35-46)

*Goal*: The actual "design this system's classes" interview round. Practice
stating requirements, asking clarifying questions, and defending your class model.

| Day | Problem | Patterns exercised |
|-----|---------|--------------------|
| 35 | Parking Lot | Strategy (pricing), Factory, State |
| 36 | Library Management | Repository, State, Observer |
| 37 | Elevator System | State, Strategy (scheduling) |
| 38 | Snake & Ladder | Factory, composition, game loop |
| 39 | Splitwise (expense sharing) | Strategy (split types), Observer |
| 40 | Rate Limiter | Strategy (token bucket / sliding window) |
| 41 | Pub/Sub System | Observer, Mediator |
| 42 | Logger | Chain of Responsibility, Singleton, Strategy (sinks) |
| 43 | ATM | State machine, Chain of Responsibility |
| 44 | Vending Machine | State pattern, inventory |
| 45 | Movie Ticket Booking | seat locking, search, Factory |
| 46 | Tic-Tac-Toe (NxN) | board model, win detection, Strategy |
| — | **Capstone: Food Delivery / Ride-Hailing** | Strategy+Observer+State+Factory+Singleton end to end |

## Phase 6: Testing & Quality (Days 47-48)

*Goal*: Prove a design works and critique it.

| Day | Topic | Key Concepts |
|-----|-------|--------------|
| 47 | Unit Testing & TDD | `unittest`/`pytest`, fixtures, mocks/stubs, red-green-refactor |
| 48 | SOLID Review Checklist | how to spot violations and smells in a design review |
| — | **Capstone: Tested Library** | build a component test-first with a full suite |

## Phase 7: Python Memory Management (Days 49-58)

*Goal*: The Python internals that trading firms grill candidates on.

| Day | Topic | Key Concepts |
|-----|-------|--------------|
| 49 | Memory Model | stack vs heap, names vs objects, id/is vs == |
| 50 | Reference Counting | `sys.getrefcount`, when refs drop, deterministic destruction |
| 51 | Garbage Collection | cyclic GC, generations, `gc` module, pauses |
| 52 | Allocation Internals | pymalloc, arenas/pools/blocks, small-int & string interning |
| 53 | Memory Optimization | `__slots__`, generators, `array`, interning, struct packing |
| 54 | Weak References | `weakref`, caches that don't leak, finalizers |
| 55 | Copy & Mutability | assignment vs shallow vs deep copy, mutable-default trap |
| 56 | Memory Profiling | `tracemalloc`, `sys.getsizeof`, finding hotspots |
| 57 | Memory Leaks | unbounded caches, lingering references, cycles, how to hunt them |
| 58 | Interview Questions | rapid-fire Python-memory Q&A |
| — | **Capstone: Memory Investigation** | measure leaks/cycles/`__slots__` and fix them |

## Phase 8: Machine Coding Rounds — Indian Product Firms (Days 59-67, 82-83)

*Goal*: Crack the **timed machine-coding round** (~90 min, in-memory, working +
extensible OOP, live extension) used by Flipkart, Meesho, Swiggy, Zomato,
PhonePe, Paytm, Razorpay, CRED, Groww, Zerodha, Ola, Uber India, Rapido, Zepto.
Each `content/` file is a worked reference; each `exercises/` file is the timed
DIY version. Practice each against a real 90-minute clock.

| Day | Problem | Firms (representative) | Patterns / focus |
|-----|---------|------------------------|------------------|
| 59 | **Machine Coding Playbook** | all | the round format, rubric, 90-min time budget, skeleton, common mistakes |
| 59b | **Data-Structure Design Playbook** ("design a StickyList") | Akuna, Optiver, IMC, Jane Street, HRT, DE Shaw, Uber | decode the ADJECTIVE not the noun; derive structure from the operation profile; slot map (stable handles) vs vector vs flat/node hashmap; API + invalidation contract; tail-latency reserve() |
| 60 | Digital Wallet & UPI Payments | PhonePe, Paytm, CRED, Razorpay | atomic transfer, **idempotency**, double-entry ledger, Strategy |
| 61 | E-commerce Order & Inventory | Flipkart, Meesho, Amazon, Myntra | State (order lifecycle), atomic stock reservation, Repository |
| 62 | Coupon / Offer Engine | Flipkart, Meesho, Swiggy, Zomato | Strategy + rules pipeline, offer stacking, OCP |
| 63 | Ride-Hailing / Cab Booking | Ola, Uber, Rapido, Namma Yatri | driver matching Strategy, State, surge pricing |
| 64 | In-Memory KV Store | Meesho, Flipkart, Atlassian, Arcesium | TTL (injectable clock), LRU/LFU eviction, nested transactions |
| 65 | Notification System | Swiggy, PhonePe, Meesho, Zomato | channel Strategy/Factory, preferences, retry, Observer |
| 66 | Job / Task Scheduler | Flipkart, Meesho, Uber, Google | DAG deps + cycle detect, heapq priority, virtual clock, retry |
| 67 | Order Matching Engine | Groww, Zerodha, Optiver, Jane Street | limit order book, price-time priority, partial fills |
| 82 | Spreadsheet / Formula Engine ✚ | Databricks, Airbnb, Google | dependency graph, topological recompute, cycle detection |
| 83 | Listing Search with Filters ✚ | Airbnb, Booking.com | composable filter Strategy, multi-key sort, pagination |
| — | **Capstone: Quick-Commerce Checkout** | Zepto, Swiggy Instamart, Meesho | cart + coupon + wallet + order-State + notification-Observer end to end |

*Also drill as machine-coding builds*: Splitwise (D39), Snake & Ladder (D38),
Parking Lot (D35), Rate Limiter (D40), Logger (D42), ATM (D43), Vending Machine
(D44), Movie Booking (D45), Tic-Tac-Toe (D46) — all recurring 90-minute prompts.

## Phase 9: Distributed & Systems-Flavored LLD — Top Global Firms (Days 68-75, 84-85)

*Goal*: The systems-leaning LLD round asked at Uber, Databricks, LinkedIn,
Stripe, Google, Amazon, Meta, Dropbox, Airbnb, Netflix, Microsoft. Each problem
simulates distributed behavior **in a single process** (no real networking) so
you can reason about it end to end. Same content/exercise split as Phase 8.

| Day | Problem | Firms (representative) | Focus |
|-----|---------|------------------------|-------|
| 68 | Distributed Cache | Databricks, Uber, Discord | consistent hashing + virtual nodes, TTL, replication, minimal reshuffle |
| 69 | Message Queue / Kafka-lite | LinkedIn, Confluent, Databricks | topics/partitions, per-key order, consumer groups, offsets |
| 70 | Stripe-style Payment API | Stripe, Adyen, Razorpay | **idempotency keys**, webhook delivery with retry + backoff, HMAC signing |
| 71 | URL Shortener | Google, Amazon, Bitly | base62-of-counter, custom alias, expiry, analytics |
| 72 | In-Memory File System | Dropbox, Google, Meta | Composite tree, path resolution, mkdir -p/ls/find/du |
| 73 | Autocomplete / Typeahead | LinkedIn, Google, Amazon | trie, top-k by weight, usage learning |
| 74 | Feature Flags / A-B Experiments | LinkedIn, Databricks, Uber | targeting rules, **stable % bucketing**, variants |
| 75 | Calendar / Meeting Scheduler | Google, Microsoft, Airbnb | interval conflict detection, free-slot finding, recurrence |
| 84 | Geospatial "Nearby" Index ✚ | Uber, Uber Freight, DoorDash | grid/geohash bucketing, radius & k-nearest queries |
| 85 | Schema Registry ✚ | Confluent | versioned subjects, backward/forward compatibility checks |
| — | **Capstone: Real-time Analytics Pipeline** | Uber, Databricks | message queue + distributed cache + circuit breaker + feature flag end to end |

## Phase 10: Thread-Safe / Concurrent LLD (Days 76-81, 86-87)

*Goal*: The **"design a thread-safe X"** round — LLD where locking and
multithreading are the core challenge. State, for every shared datum, its
invariant and the primitive that guards it; avoid deadlock and starvation.
Complements the `concurrency/` module (which teaches the primitives). Tests
assert final invariants after joining all threads, so they never flake.

| Day | Problem | Firms (representative) | Concurrency focus |
|-----|---------|------------------------|-------------------|
| 76 | Bounded Blocking Queue | Optiver, IMC, Uber, Amazon | mutex + two condition variables, producer/consumer, backpressure |
| 77 | Thread-Safe LRU Cache | Uber, Google, Amazon, HFT | striped/sharded locking, atomic get-and-touch, no lost updates |
| 78 | Thread Pool / Executor | Uber, Google, HFT | worker threads, task queue, futures, graceful shutdown |
| 79 | Bounded Connection Pool | Uber, Databricks, HFT | semaphore, blocking acquire w/ timeout, lease context manager |
| 80 | Deadlock-Free Money Transfer | Optiver, IMC, Jane Street, HRT | global lock ordering, breaks circular-wait, money conservation |
| 81 | Read-Write Lock (+ registry) | Google, Uber, Databricks, HFT | shared/exclusive, writer-starvation avoidance |
| 86 | Parallel DAG Task Executor ✚ | Databricks | concurrent DAG run, indegree counters, max-concurrency cap |
| 87 | Thread-Safe Rate Limiter ✚ | Uber, Confluent, Stripe | locked token bucket / sliding window, injectable clock |
| 88 | Optimistic vs Pessimistic Store ✚ | Uber, Stripe, Optiver, HRT | lock-per-key vs version + compare-and-swap + retry; no lost updates (in-memory companion to dbms Day 16b) |
| — | **Capstone: Concurrent Ticket Booking** | Optiver, Uber, BookMyShow | per-seat/striped locks + thread pool + blocking queue, no double-booking |

---

## Spaced-Repetition Review Loop

LLD is a recall skill — you must be able to produce a class model out loud under
time pressure. Every 4th study session is a **Review session**:

1. **Cold recall** — answer `interview_questions.md` from your two oldest phases
   plus the most recent phase, no notes; grade, then re-read only the misses.
2. **Re-design one prior problem** on a whiteboard from memory, then diff against
   the `content/` file.
3. **Re-run one capstone** and explain each pattern it uses.

**Retention Ledger** — revisit at expanding intervals (~15 min each):

| Topic | File | +2 wk | +6 wk | +14 wk |
|-------|------|:-----:|:-----:|:------:|
| The 5 SOLID principles | Ph1 D7–11 | ☐ | ☐ | ☐ |
| Strategy / Observer / State / Command | Ph4 D24–28 | ☐ | ☐ | ☐ |
| Singleton — the three ways + pitfalls | Ph2 D16 | ☐ | ☐ | ☐ |
| Parking Lot / Elevator design | Ph5 D35, D37 | ☐ | ☐ | ☐ |
| Rate Limiter (token bucket vs sliding window) | Ph5 D40 | ☐ | ☐ | ☐ |
| `__slots__` vs `__dict__` footprint | Ph7 D53 | ☐ | ☐ | ☐ |
| Refcounting + cyclic GC generations | Ph7 D50–51 | ☐ | ☐ | ☐ |
| shallow vs deep copy, mutable-default trap | Ph7 D55 | ☐ | ☐ | ☐ |

Rule of thumb: if you can't cold-recall a row, it resets to +2 wk.
