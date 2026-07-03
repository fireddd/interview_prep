# Low-Level Design & Python Fundamentals

A hands-on curriculum that takes a **Java/OOP programmer to fluent Python
object modeling and Low-Level Design (LLD)** — the design-patterns, SOLID, and
"design this system's classes" material that software-engineering interviews
(including the software roles at trading firms) actually test.

Where the companion `concurrency/`, `networks/`, and `os/` modules teach systems
depth, this module teaches **how to model a domain in classes**: Python's object
model and idioms, the SOLID principles, all 23 Gang-of-Four design patterns, a
dozen classic real-world LLD problems, testing/quality, and a bonus deep dive on
**Python memory management** (the internals HFT firms grill Python candidates on).

It is *not* an introduction to programming. It assumes you can already write
basic Python (or know another OO language) and teaches the design layer on top.

Every `.py` file is a **standalone program with its own `main()`** — read it,
then run it. Content files teach + demonstrate; exercise files make you write
code before you peek at the reference solution.

## Layout

Layout is phase-first; each phase folder has `content/`, `exercises/`,
`capstone/`, and `interview_questions.md`:

```
lld/
  phase0_python_oop/       # Days 1-6   — Python's object model & idioms
  phase1_solid/            # Days 7-11  — the 5 SOLID principles
  phase2_creational/       # Days 12-16 — Factory, Abstract Factory, Builder, Prototype, Singleton
  phase3_structural/       # Days 17-23 — Adapter, Bridge, Composite, Decorator, Facade, Flyweight, Proxy
  phase4_behavioral/       # Days 24-34 — Strategy…Visitor + Interpreter (all 11)
  phase5_real_world/       # Days 35-46 — parking lot, elevator, splitwise, ATM, vending machine, booking, tic-tac-toe…
  phase6_testing/          # Days 47-48 — unit testing, TDD, SOLID review checklist
  phase7_python_memory/    # Days 49-58 — refcounting, GC, __slots__, weakref, leaks, profiling
  phase8_machine_coding/   # Days 59-67, 82-83 — timed machine-coding-round builds (Indian product firms)
  phase9_distributed_lld/  # Days 68-75, 84-85 — distributed & systems-flavored LLD (Uber, Databricks, LinkedIn, Stripe…)
  phase10_concurrent_lld/  # Days 76-81, 86-87 — thread-safe / concurrent LLD (locking, deadlock-free, RW locks)
  tests/                   # pytest harness over the testable exercise solutions
  SCHEDULE.md  PROGRESS.md
```

## How to use it

```
Per lesson:
  1. Read the content/day_NN_*.py file top to bottom, then run it.
  2. Do exercises/exercise_day_NN.py — write your answer above the reference
     solution before you read it. Run it; it should print/assert green.
  3. At the end of a phase, build the capstone/ project and answer the phase's
     interview_questions.md from cold memory.
```

Run anything directly:

```bash
cd lld/phase2_creational/content && python3 day_16_singleton.py
cd lld/tests && python3 -m pytest -q
```

## Machine coding rounds (Indian product firms)

`phase8_machine_coding/` targets the **timed machine-coding round** used by
Flipkart, Meesho, Swiggy, Zomato, PhonePe, Paytm, Razorpay, CRED, Groww,
Zerodha, Ola, Uber India, Rapido, and Zepto: ~90 minutes to build a working,
extensible, in-memory OOP solution that you then demo and extend live. It opens
with a **playbook** (Day 59: the format, the evaluation rubric, a 90-minute time
budget, and common mistakes) and then drills the highest-frequency problems —
digital wallet/UPI with idempotency, e-commerce order & inventory, a coupon/offer
engine, ride-hailing driver-matching, an in-memory KV store with TTL &
transactions, a multi-channel notification system, a job scheduler, and an order
matching engine, plus firm-specific additions (a spreadsheet/formula engine and
a listing-search-with-filters build). Each `content/` file is a worked reference
solution; each
`exercises/` file is the **timed DIY version** (stubbed, with the reference
solution below a "don't peek" line). The phase's `interview_questions.md`
includes a **firm × problem coverage matrix**. Several Phase 5 problems
(Splitwise, Snake & Ladder, Parking Lot, Rate Limiter, Logger, ATM, Vending
Machine, Movie Booking, Tic-Tac-Toe) are also staple machine-coding prompts —
practice them under the same 90-minute clock.

## Distributed & systems-flavored LLD (top global firms)

`phase9_distributed_lld/` covers the systems-leaning LLD problems asked at
Uber, Databricks, LinkedIn, Stripe, Google, Amazon, Meta, Dropbox, Airbnb,
Netflix, Microsoft, Confluent, and Discord — the kind that simulate distributed
behavior in a single process: a **distributed cache** with consistent hashing +
TTL + replication, a **Kafka-lite message queue** (partitions, consumer groups,
offsets), a **Stripe-style payment API** (idempotency keys + webhook retry/
backoff), a **URL shortener**, an **in-memory file system**, **autocomplete/
typeahead** (trie + top-k), a **feature-flag / A-B experimentation** system with
stable bucketing, and a **calendar/meeting scheduler**, plus firm-specific
additions (a geospatial "nearby" index and a schema registry). The capstone wires a
message queue + distributed cache + circuit breaker + feature flag into a
real-time analytics pipeline. Same runnable-file discipline; the phase's
`interview_questions.md` carries a firm × problem coverage matrix.

## Thread-safe / concurrent LLD

`phase10_concurrent_lld/` is the **"design a thread-safe X"** round — LLD builds
where locking and multithreading are the core challenge, not an afterthought.
Eight problems: a bounded **blocking queue** (condition variables), a
**thread-safe LRU cache** (striped/sharded locking), a **thread pool/executor**
with graceful shutdown and futures, a **bounded connection pool** (semaphore +
blocking acquire), a **deadlock-free money transfer** (global lock ordering to
break circular wait), a from-scratch **read-write lock** (writer-starvation-
aware), a **parallel DAG task executor** (concurrent run with a max-concurrency
cap), and a **thread-safe rate limiter** (locked token bucket / sliding window).
Each file states, for every shared datum, its invariant and the lock
that guards it; the capstone is a concurrent ticket-booking service that
guarantees no seat is ever double-booked under heavy contention. Tests assert
**final invariants after joining all threads** (money conserved, no lost
updates, no double-booking) so they never flake. This complements the repo's
[`../concurrency/`](../concurrency/) module, which teaches the primitives
themselves (mutexes, semaphores, the GIL, lock-free). HFT firms (Optiver, IMC,
Jane Street, HRT) probe this hardest, but Uber, Google, Databricks, and
Confluent ask "make it thread-safe" too.

## Why LLD for trading-firm interviews?

Trading firms hire a lot of software engineers, not just quants. Those loops
include object-modeling rounds ("design an order book / a rate limiter / a
matching-engine event bus"), and Python-heavy shops probe the **object model and
memory internals** hard (`__slots__`, refcounting, GC pauses, `weakref` caches,
copy semantics). Phase 7 exists for exactly that. See each phase's
`interview_questions.md` for firm-attributed questions.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day plan and
[`PROGRESS.md`](PROGRESS.md) to track completion. The authoring bar every file
meets is described in [`../cpp/CONTENT_STANDARD.md`](../cpp/CONTENT_STANDARD.md).
