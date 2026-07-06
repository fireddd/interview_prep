# C++ Concurrency -- Weekend Learning Schedule

**Pace:** ~2 content days per weekend, with a capstone/buffer weekend at the end of each week.
**Total:** 50 content days + 8 capstones + review/buffer weekends = ~37 weekends (~9 months at one weekend each; ~6 months if you double up).
**Start:** whenever you're ready. Fill in dates as you go.

This is the C++20 counterpart to the Python `concurrency/` track. It teaches the same
beginner-to-expert path but replaces Python-runtime topics (the GIL, `asyncio`,
`multiprocessing`) with C++ equivalents: the memory model and data-race UB, `std::future`/
`std::async`/coroutines, and process/IPC + `std::atomic` lock-free programming.

---

## Folder layout

Everything for a week lives in that week's folder:

```
cpp/concurrency/
  week1_foundations/
    content/               # day_NN_*.cpp teaching files
    exercises/             # exercise_day_NN.cpp practice files
    capstone/              # the week's project(s)
    interview_questions.md # firm-attributed questions for this week
  week2_mutexes_sync/
    ...
  week7_architecture_patterns/   # days 45d-45h -- built patterns + capstone
  SCHEDULE.md  PROGRESS.md
```

Each week's `interview_questions.md` is that week's firm-attributed interview-question
deck, pulled out into its own file.

---

## Build and run

Configure once; every day/exercise/capstone becomes its own target:

```sh
cmake -S cpp/concurrency -B cpp/concurrency/build
cmake --build cpp/concurrency/build
```

Target names are the file path with separators replaced by `_`, e.g.
`content_week1_foundations_day_01_concurrency_fundamentals`. Run a single day with:

```sh
./cpp/concurrency/build/content_week1_foundations_day_01_concurrency_fundamentals
```

Build with sanitizers when studying data races and lock-free code:

```sh
cmake -S cpp/concurrency -B cpp/concurrency/build-tsan \
  -DCMAKE_CXX_FLAGS="-fsanitize=thread -g -O1"
```

---

## Ordering note (this curriculum is already high-yield-first)

Like the Python track, the highest-ROI interview material is front-loaded: RAII locks,
deadlock, and false sharing (Week 1); producer-consumer + the LeetCode set + thread pool
(Week 2); rate limiter, LRU cache, and the memory-model deep dive (Week 3). The advanced
weeks (async/futures, parallel algorithms, lock-free, distributed) correctly sit last.
Follow the weeks in order.

**If you must compress for a near-term interview,** prioritize: Week 1 (RAII locks,
deadlock, false sharing) → Week 2 D8 producer-consumer + D15 thread pool → Week 3 D17
rate limiter + D19 LRU + D22 memory model → Week 6 D41 lock-free theory + D42 Treiber
stack → Week 8 D46 CAP + D48 leader election. Backfill the rest.

---

## Spaced-Repetition Review Loop

One pass per week means early material (RAII locks, the memory model, studied months 1-3)
goes cold by the lock-free and distributed weeks. Fix it with a cumulative review cadence
that reuses each week's `interview_questions.md` as a recall deck.

**Every buffer weekend is also a Review Weekend:**

1. **Cold recall** — answer the `interview_questions.md` from your **two oldest completed
   weeks** + the **most recent** week. No notes first; grade yourself, then re-read only
   what you missed.
2. **Re-build and re-run one prior capstone** end-to-end from memory of its design.
3. **Log misses** in the Retention Ledger below and pull their revisit dates in.

**Retention Ledger** — revisit each high-yield topic at expanding intervals (active
recall, ~15 min each).

| Topic | File | +2 wk | +6 wk | +14 wk |
|-------|------|:-----:|:-----:|:------:|
| Deadlock: 4 Coffman conditions + `scoped_lock` fix | Wk1 D7 | ☐ | ☐ | ☐ |
| False sharing + fix (`alignas`/padding) | Wk1 D4 | ☐ | ☐ | ☐ |
| Producer-consumer / bounded queue | Wk2 D8 / D16 | ☐ | ☐ | ☐ |
| Thread pool with graceful shutdown | Wk2 D15 | ☐ | ☐ | ☐ |
| Thread-safe LRU + locking granularity | Wk3 D19 | ☐ | ☐ | ☐ |
| Memory model: data-race UB + happens-before | Wk3 D22 | ☐ | ☐ | ☐ |
| `std::future`/`promise`/`packaged_task` | Wk4 D27 | ☐ | ☐ | ☐ |
| CAS + ABA problem (Treiber stack) | Wk6 D41-42 | ☐ | ☐ | ☐ |
| Michael-Scott lock-free queue | Wk6 D43 | ☐ | ☐ | ☐ |
| CAP / distributed locking / leader election | Wk8 D46-48 | ☐ | ☐ | ☐ |

Rule of thumb: if you can't cold-recall a ledger row, it resets to +2 wk.

---

## Week 1: Foundations (Days 1-7)

Folder: `week1_foundations/` — see `week1_foundations/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 1 | Day 1 | Concurrency fundamentals -- concurrency vs parallelism, processes vs threads, context switching | `week1_foundations/content/day_01_*` |
| 1 | Day 2 | Threading basics -- `std::thread` lifecycle, join vs detach, `hardware_concurrency` | `week1_foundations/content/day_02_*` |
| 2 | Day 3 | Mutex locks -- `std::mutex`, `std::lock_guard`, `std::unique_lock`, RAII locking | `week1_foundations/content/day_03_*` |
| 2 | Day 4 | Recursive mutex & lock granularity -- `std::recursive_mutex` (C++'s RLock), coarse vs fine-grained, lock striping, false sharing + fix | `week1_foundations/content/day_04_*` |
| 3 | Day 5 | Condition variables -- `std::condition_variable`, predicate waits, spurious wakeups, thundering herd | `week1_foundations/content/day_05_*` |
| 3 | Day 6 | Semaphores, latches, barriers -- `std::counting_semaphore`, `std::binary_semaphore`, `std::latch`, `std::barrier` | `week1_foundations/content/day_06_*` |
| 4 | Day 7 | Deadlocks -- Coffman conditions, lock ordering, `std::scoped_lock`/`std::lock` deadlock-free acquisition | `week1_foundations/content/day_07_*` |
| 4 | -- | **Capstone: Concurrent Download Manager** | `week1_foundations/capstone/` |
| **5** | **--** | **Buffer / Review: redo Week 1 exercises, cold-recall `interview_questions.md`** | |

## Week 2: Mutexes and Synchronization (Days 8-16)

Folder: `week2_mutexes_sync/` — see `week2_mutexes_sync/interview_questions.md`.
LeetCode concurrency problems are integrated after the topic that teaches the technique.

| Weekend | Day | Topic | Files | LeetCode |
|---------|-----|-------|-------|----------|
| 6 | Day 8 | Producer-consumer -- bounded buffers, blocking queues, backpressure | `week2_mutexes_sync/content/day_08_*` | |
| 6 | Day 9 | Producer-consumer advanced -- multiple producers/consumers, close semantics, poison-pill alternatives | `week2_mutexes_sync/content/day_09_*` | |
| 7 | Day 10 | Readers-writers -- `std::shared_mutex`, `std::shared_lock`, exclusive writers | `week2_mutexes_sync/content/day_10_*` | |
| 7 | Day 11 | Dining philosophers -- resource ordering, `std::scoped_lock`, deadlock prevention | `week2_mutexes_sync/content/day_11_*` | **LC 1226** |
| 8 | Day 12 | Print in order -- ordering constraints, condition variables, futures/promises | `week2_mutexes_sync/content/day_12_*` | **LC 1114** |
| 8 | Day 13 | FizzBuzz multithreaded -- multi-condition coordination, turn-taking, `notify_all` | `week2_mutexes_sync/content/day_13_*` | **LC 1195** |
| 9 | Day 14 | Zero even odd -- alternating threads, semaphores, CV state machines | `week2_mutexes_sync/content/day_14_*` | **LC 1116** |
| 9 | Day 15 | Thread pool -- work queues, worker lifecycle, shutdown protocols | `week2_mutexes_sync/content/day_15_*` | |
| 10 | Day 16 | Blocking queue -- thread-safe queue design, close semantics, bounded capacity | `week2_mutexes_sync/content/day_16_*` | **LC 1188** |
| 10 | -- | **Capstone: Traffic Intersection** | `week2_mutexes_sync/capstone/` | **LC 1279** |
| **11** | **--** | **Buffer / Review: revisit tricky coordination problems, cold-recall** | | |

## Week 3: Atomics and the Memory Model (Days 17-23)

Folder: `week3_atomics_memory_model/` — see `week3_atomics_memory_model/interview_questions.md`.

| Weekend | Day | Topic | Files | LeetCode |
|---------|-----|-------|-------|----------|
| 12 | Day 17 | Rate limiter -- token bucket, leaky bucket, mutex-protected time accounting | `week3_atomics_memory_model/content/day_17_*` | |
| 12 | Day 18 | Thread-safe singleton -- function-local statics, `std::call_once`, `std::once_flag` | `week3_atomics_memory_model/content/day_18_*` | |
| 13 | Day 19 | Thread-safe LRU cache -- `unordered_map` + list, mutex-protected compound invariants, eviction | `week3_atomics_memory_model/content/day_19_*` | |
| 13 | Day 20 | Multithreaded web crawler -- frontier queues, visited-set synchronization, worker pools | `week3_atomics_memory_model/content/day_20_*` | **LC 1242** |
| 14 | Day 21 | Thread-safe logger -- single-writer log queue, batched flushing, shutdown ordering | `week3_atomics_memory_model/content/day_21_*` | |
| 14 | Day 22 | C++ memory model deep dive -- data races are UB, happens-before, atomic ordering *(C++ counterpart to Python's GIL day)* | `week3_atomics_memory_model/content/day_22_*` | |
| 15 | Day 23 | Processes and IPC -- process isolation, fork/exec, pipes | `week3_atomics_memory_model/content/day_23_*` | |
| 15 | -- | **Capstone: Thread-Safe Web Server** | `week3_atomics_memory_model/capstone/` | |
| **16** | **--** | **Buffer / Review: re-read the memory-model day under TSan, cold-recall** | | |

## Week 4: Async, Futures, and Coroutines (Days 24-35)

Folder: `week4_async_futures/` — see `week4_async_futures/interview_questions.md`.
This is the C++ counterpart to Python's async phase: futures/promises, `std::async`,
the C++20 coroutine vocabulary, and async I/O ecosystem notes. It also folds in
deadlock detection, lock-free concepts, testing/debugging, and system-design patterns.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 17 | Day 24 | Cooperative concurrency -- event loops, nonblocking I/O, C++20 coroutine model | `week4_async_futures/content/day_24_*` |
| 17 | Day 25 | Deadlock detection -- wait-for graphs, cycle detection, instrumenting lock acquisition | `week4_async_futures/content/day_25_*` |
| 18 | Day 26 | Lock-free concepts -- `compare_exchange_weak/strong`, CAS retry loops, progress guarantees | `week4_async_futures/content/day_26_*` |
| 18 | Day 27 | Futures advanced -- `std::future`, `std::promise`, `std::packaged_task` | `week4_async_futures/content/day_27_*` |
| 19 | Day 28 | Concurrency patterns for system design -- actor model, reactor/proactor, pipeline | `week4_async_futures/content/day_28_*` |
| 19 | Day 29 | Testing & debugging concurrent code -- stress tests, deterministic schedulers, ThreadSanitizer | `week4_async_futures/content/day_29_*` |
| 20 | Day 30 | Review & capstone preparation -- choosing primitives, reasoning about ownership, throughput vs latency | `week4_async_futures/content/day_30_*` |
| 20 | Day 31 | Async fundamentals -- sync vs async execution, readiness vs completion, event-loop mental model | `week4_async_futures/content/day_31_*` |
| 21 | Day 32 | Tasks and gather -- fan-out/fan-in, collecting futures, barriers | `week4_async_futures/content/day_32_*` |
| 21 | Day 33 | Async synchronization primitives -- async mutex concepts, semaphores, channels | `week4_async_futures/content/day_33_*` |
| 22 | Day 34 | Async patterns -- timeouts, retries, circuit breakers | `week4_async_futures/content/day_34_*` |
| 22 | Day 35 | Async I/O -- nonblocking sockets, completion queues, epoll/kqueue/IOCP overview | `week4_async_futures/content/day_35_*` |
| 23 | -- | **Capstone: Async Chat Server** | `week4_async_futures/capstone/` |
| 24 | -- | **Capstone: Distributed Task Processor** | `week4_async_futures/capstone/` |
| **24** | **--** | **Buffer / Review: cold-recall Weeks 1-4, re-run one capstone** | |

## Week 5: Parallel Algorithms and Processes (Days 36-40)

Folder: `week5_parallel_algorithms/` — see `week5_parallel_algorithms/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 25 | Day 36 | Process basics -- process vs thread review, address spaces, copy-on-write | `week5_parallel_algorithms/content/day_36_*` |
| 25 | Day 37 | Inter-process communication -- pipes, sockets, message queues | `week5_parallel_algorithms/content/day_37_*` |
| 26 | Day 38 | Parallel pools -- CPU-bound parallelism, work partitioning, work queues | `week5_parallel_algorithms/content/day_38_*` |
| 26 | Day 39 | Shared memory advanced -- cache lines, false sharing, alignment | `week5_parallel_algorithms/content/day_39_*` |
| 27 | Day 40 | Map reduce -- map phase, shuffle/grouping, reduce phase | `week5_parallel_algorithms/content/day_40_*` |
| 27 | -- | **Capstone: Parallel Data Processor** | `week5_parallel_algorithms/capstone/` |
| **28** | **--** | **Buffer / Review: benchmark threads vs processes for CPU-bound work** | |

## Week 6: Advanced Lock-Free Programming (Days 41-45, plus 45b/45c)

Folder: `week6_advanced_lock_free/` — see `week6_advanced_lock_free/interview_questions.md`.
Unlike the Python track (which simulates CAS with locks), these use real `std::atomic`
compare-exchange.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 29 | Day 41 | Lock-free theory -- CAS, lock-free vs wait-free vs obstruction-free | `week6_advanced_lock_free/content/day_41_*` |
| 29 | Day 42 | Lock-free stack -- Treiber stack, `compare_exchange` on head, ABA hazards | `week6_advanced_lock_free/content/day_42_*` |
| 30 | Day 43 | Lock-free queue -- Michael-Scott queue, dummy node, head/tail advancement | `week6_advanced_lock_free/content/day_43_*` |
| 30 | Day 44 | Atomic patterns -- seqlock, SPSC ring buffer, `fetch_add` vs CAS | `week6_advanced_lock_free/content/day_44_*` |
| 31 | Day 45 | Concurrent data structures -- sharded maps, striped locks, copy-on-write | `week6_advanced_lock_free/content/day_45_*` |
| 31 | Day 45b | Hazard pointers -- safe memory reclamation, per-thread hazard slots, retire lists, safe delete-under-contention | `week6_advanced_lock_free/content/day_45b_*` |
| 31 | Day 45c | Bounded MPMC queue -- Vyukov array algorithm, per-cell sequence numbers, allocation-free/reclamation-free, `alignas` false-sharing padding | `week6_advanced_lock_free/content/day_45c_*` |
| 31 | -- | **Capstone: Lock-Free Library** | `week6_advanced_lock_free/capstone/` |
| **32** | **--** | **Buffer / Review: benchmark your lock-free implementations under TSan** | |

## Week 7: Architecture Patterns (Days 45d-45h)

Folder: `week7_architecture_patterns/` — the patterns introduced on Day 28, now built
for real: each day is a working implementation with asserted invariants, HFT-framed.

| Day | Topic |
|-----|-------|
| 45d | Thread-per-core / shared-nothing — pinned feed→book→strategy pipeline over SPSC rings, symbol-sharded lanes, bit-exact vs serial reference |
| 45e | Actor model — bounded-mailbox actor vs mutex-guarded shared state, move-only messages (zero deep copies asserted), promise-in-message request/response |
| 45f | Event loop / reactor — poll(2) reactor, drain-until-EAGAIN, measured head-of-line blocking from one slow handler |
| 45g | Work stealing — real Chase–Lev deque (correct fences, TSan-clean), LIFO-local/FIFO-steal pool, exactly-once asserts, skew rebalancing |
| 45h | Backpressure & conflation — block/drop-newest/drop-oldest conservation laws + seqlock conflating quote queue (THE market-data pattern) |
| Cap | **Market-data pipeline** — pinned stages + conflated monitor tap + tick-to-signal latency histogram (p50/p90/p99/max) |

## Week 8: Distributed Systems (Days 46-50)

Folder: `week8_distributed/` — see `week8_distributed/interview_questions.md`.

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 34 | Day 46 | Distributed concurrency concepts -- CAP theorem, network partitions, idempotency | `week8_distributed/content/day_46_*` |
| 34 | Day 47 | Distributed locking -- lease-based locks, TTL expiry, fencing tokens | `week8_distributed/content/day_47_*` |
| 35 | Day 48 | Leader election -- bully algorithm, Raft-style term concepts, heartbeats | `week8_distributed/content/day_48_*` |
| 35 | Day 49 | Saga pattern -- distributed transactions, compensating actions, orchestration vs choreography | `week8_distributed/content/day_49_*` |
| 36 | Day 50 | Distributed task queue -- at-least-once processing, deduplication, visibility timeouts | `week8_distributed/content/day_50_*` |
| 36 | -- | **Capstone: Distributed KV Store** | `week8_distributed/capstone/` |
| **37** | **--** | **Buffer / Final review: cold-recall all weeks, pick a capstone to extend** | |

---

## LeetCode Concurrency Problem Index

| LC# | Problem | Difficulty | Day |
|-----|---------|------------|-----|
| 1114 | Print in Order | Easy | Day 12 |
| 1116 | Print Zero Even Odd | Medium | Day 14 |
| 1188 | Design Bounded Blocking Queue | Medium | Day 16 |
| 1195 | Fizz Buzz Multithreaded | Medium | Day 13 |
| 1226 | The Dining Philosophers | Medium | Day 11 |
| 1242 | Web Crawler Multithreaded | Medium | Day 20 |
| 1279 | Traffic Light Controlled Intersection | Easy | Capstone Week 2 |

## Progress Tracker

```
Week 1:  [1] [2] [3] [4] [5] [6] [7] [cap] [buf]
Week 2:  [8] [9] [10] [11] [12] [13] [14] [15] [16] [cap] [buf]
Week 3:  [17] [18] [19] [20] [21] [22] [23] [cap] [buf]
Week 4:  [24] [25] [26] [27] [28] [29] [30] [31] [32] [33] [34] [35] [cap] [cap] [buf]
Week 5:  [36] [37] [38] [39] [40] [cap] [buf]
Week 6:  [41] [42] [43] [44] [45] [45b] [45c] [cap] [buf]
Week 7:  [45d] [45e] [45f] [45g] [45h] [cap] [buf]
Week 8:  [46] [47] [48] [49] [50] [cap] [buf]
```

## Tips for Weekend Learning

- **Saturday = learn, Sunday = practice.** Build and read the day's `.cpp` file on
  Saturday, do the matching `exercise_day_NN.cpp` on Sunday. If both feel light, do two
  content days on Saturday and both exercises on Sunday.
- **Buffer weekends are not optional.** Use them to redo exercises you struggled with,
  extend a capstone, or rest. They double as the spaced-repetition review weekend.
- **Build and run every demo.** Don't just read the code — compile the target and watch
  the output. Modify parameters and re-run.
- **Run the memory-model and lock-free days under sanitizers.** ThreadSanitizer
  (`-fsanitize=thread`) catches the data races that make C++ concurrency bugs undefined
  behavior; it is your single most valuable debugging tool for Weeks 3 and 6.
- **Do exercises before checking solutions.** The struggle is where learning happens.
- **Keep a notes file.** Write down things that surprised you — those insights stick.
- **LeetCode practice.** After a day with a LeetCode reference, solve it on LeetCode
  itself. Note that LeetCode's concurrency judge is language-specific; use these problems
  to drill the underlying coordination technique.
- **Cold-recall each week's `interview_questions.md`.** These are firm-attributed and
  grounded in that week's files — the fastest way to convert study into interview reps.
