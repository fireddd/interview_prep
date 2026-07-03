# C++

The language-specific C++ learning track for this repo. Where the top-level
`concurrency/` tree teaches concurrency in Python, `cpp/` is the home for
learning C++ itself — the language, its runtime model, and the systems idioms
that interviews for C++ roles actually test.

## Modules

### `fundamentals/` — C++20 Language Fundamentals

The core-language track: a beginner-to-expert path over **8 weeks / 40
lesson-days**, plus a `week0_onramp` and 8 capstones, covering the language and
runtime model that C++ interviews (especially low-latency / HFT roles) actually
test. Start here before `concurrency/` if you're building C++ from the ground up.

Layout is week-first; each week folder has `content/`, `exercises/`,
`capstone/`, and `interview_questions.md`:

- `week0_onramp` (4 lessons, no capstone) — LeetCode-to-language on-ramp: how a C++ program builds, values/references/pointers, stack/heap/ownership, undefined behavior + sanitizers
- `week1_object_model` (Days 1-5) — value/reference semantics, object lifetime, storage duration, alignment, trivial/standard-layout/POD
- `week2_raii_smart_pointers` (Days 6-10) — RAII, rule of 0/3/5, `unique_ptr`/`shared_ptr`/`weak_ptr`, custom deleters
- `week3_move_semantics` (Days 11-15) — value categories, move ctor/assignment, copy elision/RVO, perfect forwarding, `noexcept` moves
- `week4_templates_generics` (Days 16-20) — templates, deduction, SFINAE, C++20 concepts, variadics/CRTP
- `week5_stl` (Days 21-26) — sequence & associative containers, iterators, algorithms, ranges, allocators
- `week6_modern_idioms` (Days 27-31) — `auto`/structured bindings, lambdas, `constexpr`/`consteval`, `optional`/`variant`/`any`, `string_view`/`span`
- `week7_ub_performance` (Days 32-37) — undefined behavior & sanitizers, strict aliasing/`bit_cast`, inlining/ABI/linkage, cache-friendly layout, branch prediction, latency measurement (TSC/`rdtscp`, percentiles, benchmark pitfalls)
- `week8_error_handling` (Days 37-40) — exception safety guarantees, `noexcept`, error codes/`std::expected`, RTTI/`dynamic_cast`

Start here:
- [`fundamentals/SCHEDULE.md`](fundamentals/SCHEDULE.md) — weekend-by-weekend study plan
- [`fundamentals/PROGRESS.md`](fundamentals/PROGRESS.md) — per-week / per-day progress tracker

Build (every day, exercise, and capstone becomes its own runnable target):

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build
cmake --build cpp/fundamentals/build
```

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
- `week6_advanced_lock_free` (Days 41-45, +45b/45c) — CAS, Treiber stack, Michael-Scott queue, seqlock/SPSC ring, concurrent structures, hazard-pointer reclamation (day 45b: safe memory reclamation under concurrent pop), and a bounded MPMC queue (day 45c: Vyukov array algorithm with per-cell sequence numbers)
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

`cpp/` is intended to grow into a full language track. The core language
(RAII/ownership, move semantics, templates, the STL, smart pointers, error
handling) is covered by `fundamentals/`. Candidate future modules include:

- **Build systems & tooling** — CMake in depth, sanitizers, `perf`, compiler flags/LTO/PGO
- **Template metaprogramming** — deeper TMP, type traits, `constexpr` computation, reflection (C++26)
- **Coroutines** — the language feature end-to-end (promise types, awaiters, generators)
- **Networking & systems** — sockets, `io_uring`, kernel-bypass, serialization for low-latency

Each new module follows the same shape as the existing ones: content,
exercises, capstones, and a `SCHEDULE.md` / `PROGRESS.md` pair.
