# Build: In-Memory Limit-Order-Book Matching Engine

> **Your project.** You design and write this. Claude is interviewer / design
> reviewer / idiom-explainer — it does **not** write the matching loop or the
> class model. That's the muscle we're building.

This is the LLD-track capstone: take the interview-toy matching engine past the
90-minute version into something real and portfolio-worthy. Same design later
ports to C++ + a latency benchmark (the LinkedIn write-up).

---

## Step 0 — Learn the LLD fundamentals PROPERLY first (no skipping)

The engine is the **capstone** of the LLD track — prerequisites are phases 0–5
done thoroughly (every lesson + exercise) plus the `day_59` playbook. Learn it
the right way; do not rush to the build.

Go through, in order (see `WEEKLY_REVIEW.md` for the weekly plan):
- **`phase0_python_oop`** (6) — the object model. New; full attention. Dunders
  (`__lt__`/`__eq__` for priority ordering), first-class functions, idioms, packages.
- **`phase1_solid`** (5) — SOLID in a duck-typed world: DIP via `Protocol`, LSP/ISP
  under duck typing. Do every exercise.
- **`phase2_creational`** (5) — Pythonic forms + when *not* to use the pattern.
- **`phase3_structural`** (7) — `@decorator` vs the Decorator pattern; Proxy via
  `__getattr__`; Flyweight via `__slots__`.
- **`phase4_behavioral`** (11) — the collapses: Strategy→callable, Command→`partial`,
  Iterator→generator, Observer→callbacks, State machines. (This is *why* the
  `MatchStrategy` here is a callable, not a class.)
- **`phase5_real_world`** (12) — the core LLD-round reps. Design out loud *before*
  reading each solution.
- **`phase8_machine_coding` → `day_59` playbook** — how to attack a timed build.

Idioms you'll reach for in the engine: `dataclass` (`Order`/`Fill`), `enum`
(`Side`/`OrderType`/`OrderStatus`), `@property`, `ABC`/`Protocol`, `__lt__`,
callables-as-strategy. You'll have all of these after phases 0–4.

> ⚠️ **Do NOT read `lld/phase8_machine_coding/content/day_67_order_matching_engine.py` yet.**
> That's the reference solution. You attempt your design cold first; then we diff
> against it and see where yours is better/worse. Reading it now defeats the rep.

> Phases **6 (testing)**, **7 (Python memory)**, and the rest of **8** continue
> around/after the build — 7 is Python-internals depth, not an engine prerequisite.

---

## The problem statement

Design and implement an **in-memory limit-order-book matching engine.**

### Functional requirements
- `add_order(side, price, qty, type)` → matches against the resting book by
  **price–time priority**, generates **fills** (an aggressive order can partially
  or fully fill against multiple resting price levels), and rests any remainder.
- `cancel(order_id)` and `modify(order_id, new_price/new_qty)`
  (modify = cancel/re-add semantics — decide and **defend** where it loses time
  priority).
- Order types: **LIMIT** first; then **MARKET**, **IOC** (fill what you can,
  cancel the rest), **FOK** (all-or-nothing, no partial).
- Emit a stream of events: `Fill(maker_id, taker_id, price, qty)`, `Cancel`, `Ack`.
- **Trades execute at the resting (maker) price** — get this right; it's the #1
  thing candidates miss.

### Non-functional / senior rubric (what gets graded)
- **Extensibility** — adding a new order type must not touch the matching core.
  Pluggable match policy.
- **Data structures** — what backs the book? Justify the price→level and
  level→queue choices and their complexity for `add` / `cancel` / `best-bid`.
- **Separation** — `Order` / `PriceLevel` / `OrderBook` / `MatchingEngine` /
  event emission as clean boundaries. No god-class.
- **Correctness** — partial fills, price-improvement for the taker, self-trade
  handling, empty-book edges.
- **Testability** — deterministic; no wall-clock in the matching logic.

### Constraints
- In-memory, **single-threaded first** (thread-safety is a later extension — just
  name where the lock would go).
- Python **stdlib only**.
- ~90-minute target for the LIMIT core; the rest is extension work.

---

## Staged plan

| Stage | You do | Claude does |
|------|--------|-------------|
| 0 | Go through the content above | Explain idioms on demand |
| 1 | **Design sketch**: classes, responsibilities, key interfaces, book data structures, one line of complexity per op | Poke holes **before** you code |
| 2 | Implement add/cancel/match (LIMIT) + fills | — |
| 3 | Write tests (partial fill, price-improvement, self-trade, empty book) | Review coverage |
| 4 | Extend: MARKET / IOC / FOK, modify, event bus | Review extensibility |
| 5 | Diff against `day_67` reference | Compare designs |
| 6 | Port hot path to C++ + latency benchmark | Review + writeup |

---

## Design sketch (Stage 1 — you fill this in)

_Post your class/interface breakdown here (or in chat). Just structure +
data-structure choices + complexity per operation — no implementation yet._

```
(your sketch)
```
