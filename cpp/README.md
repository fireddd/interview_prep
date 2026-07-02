# C++

The language-specific C++ learning track for this repo. Where the top-level
`concurrency/` tree teaches concurrency in Python, `cpp/` is the home for
learning C++ itself — the language, its runtime model, and the systems idioms
that interviews for C++ roles actually test.

## Modules

### `concurrency/` — C++20 Concurrency & Distributed Systems

The C++20 counterpart to the Python `concurrency/` track: a beginner-to-expert
path over **8 weeks / 50 lesson-days**, plus 8 capstones. It replaces
Python-runtime topics (the GIL, `asyncio`, `multiprocessing`) with their C++
equivalents — RAII lock guards, the memory model and data-race UB,
`std::future`/`std::async`/coroutines, and real `std::atomic` lock-free
programming — and extends into distributed-systems design (CAP, distributed
locking, leader election, sagas, task queues).

Layout is week-first; each week folder has `content/`, `exercises/`,
`capstone/`, and `interview_questions.md`:

- `week1_foundations` (Days 1-7) — threads, RAII mutexes, condition variables, semaphores, deadlocks
- `week2_mutexes_sync` (Days 8-16) — producer-consumer, readers-writers, classic coordination, thread pool
- `week3_atomics_memory_model` (Days 17-23) — rate limiter, LRU, logger, the C++ memory model, IPC
- `week4_async_futures` (Days 24-35) — futures/promises, coroutines, async patterns, testing/debugging
- `week5_parallel_algorithms` (Days 36-40) — processes, IPC, parallel pools, shared memory, map-reduce
- `week6_advanced_lock_free` (Days 41-45) — CAS, Treiber stack, Michael-Scott queue, concurrent structures
- `week7_architecture_patterns` — synthesis week (patterns applied across Weeks 4-8; no standalone lessons)
- `week8_distributed` (Days 46-50) — CAP, distributed locking, leader election, sagas, task queues

Start here:
- [`concurrency/SCHEDULE.md`](concurrency/SCHEDULE.md) — weekend-by-weekend study plan
- [`concurrency/PROGRESS.md`](concurrency/PROGRESS.md) — per-week / per-day progress tracker

Build (every day, exercise, and capstone becomes its own runnable target):

```sh
cmake -S cpp/concurrency -B cpp/concurrency/build
cmake --build cpp/concurrency/build
```

## Planned modules

`cpp/` is intended to grow into a full language track. Future core-language
modules (not yet written) include:

- **RAII & ownership** — object lifetime, scope-bound resource management, the rule of 0/3/5
- **Move semantics** — value categories, `std::move`, perfect forwarding, copy vs move elision
- **Templates & generics** — function/class templates, concepts, CRTP, template metaprogramming
- **The STL** — containers, iterators, algorithms, ranges, allocators
- **Smart pointers & memory** — `unique_ptr`/`shared_ptr`/`weak_ptr`, custom allocators
- **Error handling** — exceptions vs `std::expected`, `noexcept`, RAII-based cleanup

Each new module follows the same shape as `concurrency/`: content, exercises,
capstones, and a `SCHEDULE.md` / `PROGRESS.md` pair.
