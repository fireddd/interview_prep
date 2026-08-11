# C++ Concurrency Progress Tracker

> **End-of-phase quiz:** No per-day scores are tracked. At the end of each phase (or week for weekly-structured tracks), Claude quizzes me verbally on that phase's material to test retention; weak spots are noted for review.

Goal: finish before 2027.

Weekly time budget: 5-6 hours/week.

Check-in cadence: Sunday evening.

Recommended pace from 2026-07-02 to 2026-12-31: about 26 weeks. The curriculum
has 50 lesson-days plus 8 capstones and review/buffer weekends, so aim for 2-3
study units most weeks.

Build once before you start (all days compile from a single tree):

```sh
cmake -S cpp/concurrency -B cpp/concurrency/build
cmake --build cpp/concurrency/build
```

Each `content/day_NN_*.cpp` and `exercise_day_NN.cpp` becomes its own runnable
target (e.g. `content_week1_foundations_day_01_concurrency_fundamentals`).

Status legend:
- Not started
- In progress
- Done
- Needs review

## Weekly Rhythm

| Day | Target |
|---|---|
| Weekdays | Optional 10-20 minute review or reading |
| Saturday | Main study block: read/build/run the day's `.cpp` file, take notes |
| Sunday | Exercise + interview-question recall from this week's `interview_questions.md` |
| Sunday evening | Accountability check-in |

## Week 1: Foundations (Days 1-7)

Folder: `week1_foundations/` — questions in `week1_foundations/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 1 | Concurrency fundamentals -- concurrency vs parallelism, processes vs threads, context switching | [ ] | [ ] | Not started |  |
| 2 | Threading basics -- `std::thread` lifecycle, join vs detach, `hardware_concurrency` | [ ] | [ ] | Not started |  |
| 3 | Mutex locks -- `std::mutex`, `std::lock_guard`, `std::unique_lock`, RAII | [ ] | [ ] | Not started |  |
| 4 | Recursive mutex & lock granularity -- `std::recursive_mutex`, coarse vs fine-grained, lock striping, false sharing | [ ] | [ ] | Not started |  |
| 5 | Condition variables -- `std::condition_variable`, predicate waits, spurious wakeups | [ ] | [ ] | Not started |  |
| 6 | Semaphores, latches, barriers -- `std::counting_semaphore`, `std::binary_semaphore`, `std::latch`, `std::barrier` | [ ] | [ ] | Not started |  |
| 7 | Deadlocks -- Coffman conditions, lock ordering, `std::scoped_lock` | [ ] | [ ] | Not started |  |
| Cap | Concurrent Download Manager | [ ] | [ ] | Not started |  |

## Week 2: Mutexes and Synchronization (Days 8-16)

Folder: `week2_mutexes_sync/` — questions in `week2_mutexes_sync/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | LeetCode | Notes |
|---|---|---:|---:|---|---|---|
| 8 | Producer-consumer -- bounded buffers, blocking queues, backpressure | [ ] | [ ] | Not started |  |  |
| 9 | Producer-consumer advanced -- multi-producer/consumer, close semantics, poison-pill alternatives | [ ] | [ ] | Not started |  |  |
| 10 | Readers-writers -- `std::shared_mutex`, `std::shared_lock`, exclusive writers | [ ] | [ ] | Not started |  |  |
| 11 | Dining philosophers -- resource ordering, `std::scoped_lock` | [ ] | [ ] | Not started | LC 1226 |  |
| 12 | Print in order -- ordering constraints, condition variables, futures/promises | [ ] | [ ] | Not started | LC 1114 |  |
| 13 | FizzBuzz multithreaded -- multi-condition coordination, turn-taking | [ ] | [ ] | Not started | LC 1195 |  |
| 14 | Zero even odd -- alternating threads, semaphores, CV state machines | [ ] | [ ] | Not started | LC 1116 |  |
| 15 | Thread pool -- work queues, worker lifecycle, shutdown protocols | [ ] | [ ] | Not started |  |  |
| 16 | Blocking queue -- thread-safe queue, close semantics, bounded capacity | [ ] | [ ] | Not started | LC 1188 |  |
| Cap | Traffic Intersection | [ ] | [ ] | Not started | LC 1279 |  |

## Week 3: Atomics and the Memory Model (Days 17-23)

Folder: `week3_atomics_memory_model/` — questions in `week3_atomics_memory_model/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | LeetCode | Notes |
|---|---|---:|---:|---|---|---|
| 17 | Rate limiter -- token bucket, leaky bucket, mutex-protected time accounting | [ ] | [ ] | Not started |  |  |
| 18 | Thread-safe singleton -- function-local statics, `std::call_once`, `std::once_flag` | [ ] | [ ] | Not started |  |  |
| 19 | Thread-safe LRU cache -- `unordered_map` + list, compound invariants, eviction | [ ] | [ ] | Not started |  |  |
| 20 | Multithreaded web crawler -- frontier queues, visited-set sync, worker pools | [ ] | [ ] | Not started | LC 1242 |  |
| 21 | Thread-safe logger -- single-writer log queue, batched flushing, shutdown ordering | [ ] | [ ] | Not started |  |  |
| 22 | C++ memory model deep dive -- data races as UB, happens-before, atomic ordering *(C++ counterpart to Python's GIL day)* | [ ] | [ ] | Not started |  |  |
| 22b | `volatile` is not a concurrency primitive -- no atomicity, no fences, no coherence role; MMIO/`sig_atomic_t`/`asm volatile`; vs Java's `volatile` | [ ] | [ ] | Not started |  |  |
| 23 | Processes and IPC -- process isolation, fork/exec, pipes | [ ] | [ ] | Not started |  |  |
| Cap | Thread-Safe Web Server | [ ] | [ ] | Not started |  |  |

## Week 4: Async, Futures, and Coroutines (Days 24-35)

Folder: `week4_async_futures/` — questions in `week4_async_futures/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 24 | Cooperative concurrency -- event loops, nonblocking I/O, C++20 coroutine model | [ ] | [ ] | Not started |  |
| 25 | Deadlock detection -- wait-for graphs, cycle detection, instrumenting lock acquisition | [ ] | [ ] | Not started |  |
| 26 | Lock-free concepts -- `compare_exchange_weak/strong`, CAS retry loops, progress guarantees | [ ] | [ ] | Not started |  |
| 27 | Futures advanced -- `std::future`, `std::promise`, `std::packaged_task` | [ ] | [ ] | Not started |  |
| 28 | Concurrency patterns for system design -- actor model, reactor/proactor, pipeline | [ ] | [ ] | Not started |  |
| 29 | Testing & debugging concurrent code -- stress tests, deterministic schedulers, ThreadSanitizer | [ ] | [ ] | Not started |  |
| 30 | Review & capstone preparation -- choosing primitives, ownership, throughput vs latency | [ ] | [ ] | Not started |  |
| 31 | Async fundamentals -- sync vs async, readiness vs completion, event-loop mental model | [ ] | [ ] | Not started |  |
| 32 | Tasks and gather -- fan-out/fan-in, collecting futures, barriers | [ ] | [ ] | Not started |  |
| 33 | Async synchronization primitives -- async mutex concepts, semaphores, channels | [ ] | [ ] | Not started |  |
| 34 | Async patterns -- timeouts, retries, circuit breakers | [ ] | [ ] | Not started |  |
| 35 | Async I/O -- nonblocking sockets, completion queues, epoll/kqueue/IOCP overview | [ ] | [ ] | Not started |  |
| Cap | Async Chat Server | [ ] | [ ] | Not started |  |
| Cap | Distributed Task Processor | [ ] | [ ] | Not started |  |

## Week 5: Parallel Algorithms and Processes (Days 36-40)

Folder: `week5_parallel_algorithms/` — questions in `week5_parallel_algorithms/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 36 | Process basics -- process vs thread review, address spaces, copy-on-write | [ ] | [ ] | Not started |  |
| 37 | Inter-process communication -- pipes, sockets, message queues | [ ] | [ ] | Not started |  |
| 38 | Parallel pools -- CPU-bound parallelism, work partitioning, work queues | [ ] | [ ] | Not started |  |
| 39 | Shared memory advanced -- cache lines, false sharing, alignment | [ ] | [ ] | Not started |  |
| 40 | Map reduce -- map phase, shuffle/grouping, reduce phase | [ ] | [ ] | Not started |  |
| Cap | Parallel Data Processor | [ ] | [ ] | Not started |  |

## Week 6: Advanced Lock-Free Programming (Days 41-45, plus 45b/45c)

Folder: `week6_advanced_lock_free/` — questions in `week6_advanced_lock_free/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 41 | Lock-free theory -- CAS, lock-free vs wait-free vs obstruction-free | [ ] | [ ] | Not started |  |
| 42 | Lock-free stack -- Treiber stack, `compare_exchange` on head, ABA hazards | [ ] | [ ] | Not started |  |
| 43 | Lock-free queue -- Michael-Scott queue, dummy node, head/tail advancement | [ ] | [ ] | Not started |  |
| 44 | Atomic patterns -- seqlock, SPSC ring buffer, `fetch_add` vs CAS | [ ] | [ ] | Not started |  |
| 45 | Concurrent data structures -- sharded maps, striped locks, copy-on-write | [ ] | [ ] | Not started |  |
| 45b | Hazard pointers -- safe memory reclamation, per-thread hazard slots, retire lists, safe delete-under-contention | [ ] | [ ] | Not started |  |
| 45c | Bounded MPMC queue -- Vyukov array algorithm, per-cell sequence numbers, allocation-free/reclamation-free, `alignas` padding | [ ] | [ ] | Not started |  |
| Cap | Lock-Free Library | [ ] | [ ] | Not started |  |

## Week 7: Architecture Patterns (Days 45d-45h)

Folder: `week7_architecture_patterns/` — questions in `week7_architecture_patterns/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 45d | Thread-per-core / shared-nothing -- pinned pipeline stages, SPSC hops, symbol sharding | [ ] | [ ] | Not started |  |
| 45e | Actor model -- bounded mailbox + serial worker, move-only messages, promise replies | [ ] | [ ] | Not started |  |
| 45f | Event loop / reactor -- poll/epoll/kqueue, drain-to-EAGAIN, head-of-line blocking | [ ] | [ ] | Not started |  |
| 45g | Work stealing -- Chase-Lev deque, LIFO-local/FIFO-steal, seq_cst fences | [ ] | [ ] | Not started |  |
| 45h | Backpressure -- block/drop policies + conflating (coalescing) quote queue | [ ] | [ ] | Not started |  |
| Cap | Market-Data Pipeline (latency histogram p50/p99) | [ ] | [ ] | Not started |  |

## Week 8: Distributed Systems (Days 46-50)

Folder: `week8_distributed/` — questions in `week8_distributed/interview_questions.md`

| Day | Topic | Built/ran | Exercise done | Status | Notes |
|---|---|---:|---:|---|---|
| 46 | Distributed concurrency concepts -- CAP theorem, network partitions, idempotency | [ ] | [ ] | Not started |  |
| 47 | Distributed locking -- lease-based locks, TTL expiry, fencing tokens | [ ] | [ ] | Not started |  |
| 48 | Leader election -- bully algorithm, Raft-style terms, heartbeats | [ ] | [ ] | Not started |  |
| 49 | Saga pattern -- distributed transactions, compensating actions, orchestration vs choreography | [ ] | [ ] | Not started |  |
| 50 | Distributed task queue -- at-least-once processing, deduplication, visibility timeouts | [ ] | [ ] | Not started |  |
| Cap | Distributed KV Store | [ ] | [ ] | Not started |  |

## Weekly Check-in Template

Use this every Sunday evening:

1. What did I complete this week?
2. How many hours did I spend?
3. What concept felt hardest?
4. What exercise or capstone should I redo?
5. Next week target:

## First Week Target

- Complete Day 1: Concurrency fundamentals.
- Complete Day 2: Threading basics.
- Get the CMake build working and run at least one day's target end-to-end.
- If time remains, start Day 3: Mutex locks.
