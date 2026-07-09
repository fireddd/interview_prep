# Python Concurrency — From Threads to Distributed Systems

A hands-on curriculum that takes a working Python programmer to
**interview-ready on concurrency and parallelism** — threads and the GIL, locks
and deadlock, condition variables and semaphores, `asyncio`, multiprocessing,
lock-free data structures, and the distributed-systems patterns that sit on top.
This is the systems-depth companion to the repo's `lld/` track: `lld/` teaches
you to *model a domain in classes*; this track teaches you what happens when
several threads, processes, or machines touch that model at once.

It is *not* an introduction to Python. It assumes you can write basic Python and
teaches the concurrency layer on top. Every `.py` file is a **standalone program
with its own `main()`** — read it, then run it and watch threads race, deadlock,
or cooperate.

## The differentiator: Python concurrency taught honestly

Most "learn concurrency" material is written for languages where a `Lock` and a
CAS mean what the textbook says. Python is different, and this track never
pretends otherwise. It teaches **where the GIL changes the rules** (why a shared
`dict` can still corrupt even though "only one thread runs at a time," why
CPU-bound work needs processes not threads) and is explicit that Python can only
**simulate** the lock-free primitives — CAS, memory barriers, atomic stacks and
queues are taught as *interview knowledge* built on top of locks, with the file
saying so and mapping each back to what C++/hardware actually does. The
high-yield material is front-loaded: locks, deadlock, and false sharing come in
Week 1, not Week 8.

## Layout

Layout is theme-first; each `weekN_*` folder has `content/`, `exercises/`,
`capstone/`, `interview_questions.md`, `pop_quiz.md`, and `recall.md`:

```
concurrency/
  week1_foundations/       # Days 1-10  — threads, GIL-vs-races, locks, RLock, condition vars, semaphores, deadlock, failure modes
  week2_classic_problems/  # Days 11-18 — producer-consumer, readers-writers, dining philosophers + the LeetCode set (LC 1114-1226)
  week3_real_world/        # Days 19-26 — thread pool, blocking queue, rate limiter, thread-safe singleton/LRU, web crawler, logger, contextvars
  week4_advanced/          # Days 27-42 — GIL deep dive, threads-vs-processes, backpressure, actor model, low-latency patterns, profiling
  week5_async/             # Days 43-51 — coroutine internals, asyncio, tasks/gather, structured concurrency, cancellation, I/O multiplexing
  week6_multiprocessing/   # Days 52-57 — processes, IPC, pools, shared memory, mmap, MapReduce
  week7_lock_free/         # Days 58-64 — memory ordering, lock-free stack/queue, atomic patterns, concurrent structures, SPSC/MPMC ring buffers
  week8_distributed/       # Days 65-73 — CAP, distributed locking, leader election/Raft, saga, task queue, event-driven, order matching
  interview_prep/          # Day 74     — rapid-fire, spot-the-bug, timed design (content/ + exercises/)
  tests/                   # pytest over the exercise solutions
  SCHEDULE.md  PROGRESS.md
```

The `weekN_*` folders group the material by theme; `PROGRESS.md` further splits
it into ten numbered phases for tracking (Week 4 covers both the "Advanced
Concurrency" and "Systems & Performance" phases; the final interview-prep phase
lives in `interview_prep/`).

## How to use it

```
Per weekend (2 content days is the target pace):
  Saturday  → Read content/day_NN_*.py top to bottom, then RUN it and watch it.
  Sunday    → Do exercises/exercise_day_NN.py — write your answer above the
              reference solution before you peek. Run it; it should assert green.
  End of week → Build the capstone/ project and answer interview_questions.md
              from cold memory.
```

Run anything directly, and run the test harness:

```bash
cd concurrency/week1_foundations/content && python3 day_09_deadlocks.py
cd concurrency/tests && python3 -m pytest -q
```

The exercise tests assert **final invariants after every thread has joined**
(no lost updates, no double-processing, money conserved), so they don't flake on
timing.

## Verbal rehearsal

Every `weekN_*` folder ships a `pop_quiz.md` (rapid recall of that week's
mechanisms) and a `recall.md` (spaced-repetition prompts). Drive them with the
cross-curriculum runners:

```bash
python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --track concurrency/week3_real_world
python cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week3_real_world
```

`SCHEDULE.md` builds these into a review cadence — every 4th weekend you re-quiz
your two oldest completed weeks plus the most recent, so the GIL and deadlock
material studied early isn't cold by the lock-free weeks months later.

## Why concurrency for trading-firm loops

HFT firms (HRT, Jane Street, Jump Trading, Citadel, Two Sigma, Optiver, IMC)
probe this material hardest — "what's false sharing and how would you detect
it?", "explain a condition variable vs busy-waiting," "two threads update a
shared dict, one writes prices one reads — what goes wrong even with the GIL?",
"implement a connection pool with a semaphore" are all real, firm-attributed
questions carried in each week's `interview_questions.md`. But the same round
shows up as "make it thread-safe" at strong general-SWE loops (Uber, Google,
Databricks, Confluent). Week 2's problem set is also a LeetCode concurrency
sweep (LC 1114/1115/1116/1117/1188/1195/1226/1242/1279), so the practice doubles
as coding-round prep.

See [`SCHEDULE.md`](SCHEDULE.md) for the day-by-day weekend plan and
[`PROGRESS.md`](PROGRESS.md) to track completion.
