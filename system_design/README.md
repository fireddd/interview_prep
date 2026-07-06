# High-Level System Design (HLD) — Designing Systems at Scale

A hands-on curriculum for the **system-design interview** — the "design Twitter /
Uber / a rate limiter / a notification system" round that **Uber, DE Shaw, and
every senior SWE loop** run. It teaches a repeatable method, the building blocks,
the scaling and reliability patterns, and then drills a dozen full case studies.

Where the companion `dbms/` track teaches the data layer in depth and `lld/`
teaches object-modeling (the *low*-level design round), this track is the
**high-level** view: boxes, arrows, data flow, capacity math, and tradeoffs.

## Runnable, not just diagrams

System design is conceptual, but this track keeps the repo's "every file runs"
discipline where it adds understanding: the abstract ideas ship with small,
**runnable in-process models** — a back-of-envelope estimation calculator, a load
balancer that actually distributes requests across algorithms, a cache with
cache-aside / write-through / stampede behavior, a token-bucket rate limiter, a
consistent-hash ring, a fan-out-on-write vs fan-out-on-read timeline. You run
them and watch the tradeoff appear in the numbers. Concepts that can't be
usefully simulated (colocation, CDN geography) are taught in the docstring with
the interview framing.

Every `.py` file is a standalone program with its own `main()`.

## Layout

```
system_design/
  phase1_fundamentals/    # Days 1-4   — the HLD framework, estimation, building blocks, availability/latency
  phase2_scaling/         # Days 5-9b  — scale 0→millions, load balancing, caching, consistent hashing, DB scaling, multi-region & cells
  phase3_communication/   # Days 10-13 — API design, message queues & streaming, realtime (WS/SSE), rate limiting
  phase4_reliability/     # Days 14-17b — CAP/PACELC, consensus & quorums, fault tolerance, saga/outbox/idempotency, CDC
  phase5_case_studies/    # Days 18-25 — URL shortener, feed/Twitter, chat, Uber, notifications, typeahead, and more
  phase6_staff_design/    # Days 26-28 — DRIVING the conversation, scaling curveballs, tradeoffs-unprompted (+ rehearsal_map.md)
  tests/                  # pytest harness (unit tests on the runnable models + "every file runs" smoke test)
  SCHEDULE.md  PROGRESS.md
```

## Phase 6 — the staff-level layer (do this if you're targeting senior/staff)

Phases 1–5 teach the components. **Phase 6 teaches whether you DRIVE the design**
— the axis that separates a senior from a staff leveling call. It covers the
driving moves (scope out loud, surface tradeoffs unprompted, recommend don't
enumerate, self-select the deep dive), the curveball playbook ("now 10x / now
multi-region / now a senior disagrees"), and the choice→cost→condition sentence
shape — each with a runnable self-grading model. Then rehearse 6–8 designs out
loud against the drills in `cross_curriculum/verbal_rehearsal/design_drills/`
using [`phase6_staff_design/rehearsal_map.md`](phase6_staff_design/rehearsal_map.md).

## The method (drilled in Phase 1, Day 1)

Every case study follows the same 7-step frame so you never freeze on a blank
whiteboard:

1. **Functional requirements** — what it must do (and explicitly what's out).
2. **Non-functional requirements** — scale, latency, availability, consistency.
3. **Capacity estimation** — QPS, storage, bandwidth (back-of-envelope).
4. **API design** — the handful of endpoints/contracts.
5. **Data model** — entities, and the store(s) that fit (bridge to `dbms/`).
6. **High-level design** — the boxes and arrows; the request path.
7. **Deep dive & bottlenecks** — pick the hard part, scale it, name the tradeoffs.

## How to use it

```
Per lesson:
  1. Read content/day_NN_*.py, then RUN it and read the model's output.
  2. Do exercises/exercise_day_NN.py — estimate / design before revealing the
     reference. Case-study exercises ask you to produce the 7-step frame.
  3. At the end of a phase, answer interview_questions.md from cold memory.
```

## Why HLD for Uber / DE Shaw / SWE loops

The system-design round is where **senior** candidates are separated from
mid-level. It rewards structured thinking, capacity math, and knowing the
tradeoffs (SQL vs NoSQL, strong vs eventual consistency, fan-out on write vs
read, sync vs async). Uber leans on real-time/geospatial designs; DE Shaw and the
big-tech loops lean on data-intensive systems and correctness under scale. This
track prepares both.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day plan and
[`PROGRESS.md`](PROGRESS.md) to track completion.
