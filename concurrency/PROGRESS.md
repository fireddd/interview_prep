# Python Concurrency Progress Tracker

Goal: finish before 2027.

Weekly time budget: 5-6 hours/week.

Check-in cadence: Sunday evening.

Recommended pace from 2026-06-07 to 2026-12-31: about 29 full weeks. The curriculum has 74 content days plus capstones/reviews, so aim for 2-3 study units most weeks.

Status legend:
- Not started
- In progress
- Done
- Needs review

Quiz score legend:
- Green: confident, move on
- Yellow: mostly good, needs one mini-drill
- Red: repeat before moving on

## Weekly Rhythm

| Day | Target |
|---|---|
| Weekdays | Optional 10-20 minute review or reading |
| Saturday | Main study block: read/run content, take notes |
| Sunday | Exercise + Hermes quiz/review |
| Sunday evening | Accountability check-in |

## Phase 1: Foundations

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 1 | Concurrency fundamentals | [ ] | [ ] |  | Not started |  |
| 2 | Threading basics | [ ] | [ ] |  | Not started |  |
| 3 | OS memory model -- heap/stack, virtual memory, TLB, CoW | [ ] | [ ] |  | Not started |  |
| 4 | CPU caches, false sharing, MESI, cache line bouncing, branch prediction | [ ] | [ ] |  | Not started |  |
| 5 | Locks | [ ] | [ ] |  | Not started |  |
| 6 | RLock & lock granularity | [ ] | [ ] |  | Not started |  |
| 7 | Condition variables | [ ] | [ ] |  | Not started |  |
| 8 | Semaphores | [ ] | [ ] |  | Not started |  |
| 9 | Deadlocks | [ ] | [ ] |  | Not started |  |
| 10 | Failure modes beyond deadlock -- livelock, priority inversion, thundering herd, starvation | [ ] | [ ] |  | Not started |  |
| Cap | Concurrent Download Manager | [ ] | [ ] |  | Not started |  |

## Phase 2: Classic Problems

| Day | Topic | Content run | Exercise done | Quiz score | Status | LeetCode | Notes |
|---|---|---:|---:|---|---|---|---|
| 11 | Producer-consumer | [ ] | [ ] |  | Not started |  |  |
| 12 | Readers-writers | [ ] | [ ] |  | Not started |  |  |
| 13 | Dining philosophers | [ ] | [ ] |  | Not started | LC 1226 |  |
| 14 | Print in order | [ ] | [ ] |  | Not started | LC 1114 |  |
| 15 | Print FooBar alternately | [ ] | [ ] |  | Not started | LC 1115 |  |
| 16 | FizzBuzz multithreaded | [ ] | [ ] |  | Not started | LC 1195 |  |
| 17 | Zero-even-odd | [ ] | [ ] |  | Not started | LC 1116 |  |
| 18 | Building H2O | [ ] | [ ] |  | Not started | LC 1117 |  |
| Cap | Traffic Intersection | [ ] | [ ] |  | Not started | LC 1279 |  |

## Phase 3: Real-World Patterns

| Day | Topic | Content run | Exercise done | Quiz score | Status | LeetCode | Notes |
|---|---|---:|---:|---|---|---|---|
| 19 | Thread pool | [ ] | [ ] |  | Not started |  |  |
| 20 | Blocking queue | [ ] | [ ] |  | Not started | LC 1188 |  |
| 21 | Rate limiter | [ ] | [ ] |  | Not started |  |  |
| 22 | Thread-safe singleton | [ ] | [ ] |  | Not started |  |  |
| 23 | Thread-safe LRU cache | [ ] | [ ] |  | Not started |  |  |
| 24 | Multithreaded web crawler | [ ] | [ ] |  | Not started | LC 1242 |  |
| 25 | Thread-safe logger | [ ] | [ ] |  | Not started |  |  |
| 26 | Thread-local storage & contextvars -- threading.local(), ContextVar, request ID propagation | [ ] | [ ] |  | Not started |  |  |
| Cap | Thread-Safe Web Server | [ ] | [ ] |  | Not started |  |  |

## Phase 4: Advanced Concurrency

*Days 28, 31, and 33 are previews — they introduce concepts at a high level; full coverage comes in later phases.*

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 27 | GIL deep dive | [ ] | [ ] |  | Not started |  |
| 28 | Multiprocessing intro *(preview — full API in Phase 7)* | [ ] | [ ] |  | Not started |  |
| 29 | Threads vs processes quantitative -- 1x8 vs 8x1, Amdahl's law | [ ] | [ ] |  | Not started |  |
| 30 | Python internals for concurrency -- refcounting races, GC pauses, pymalloc, free-threaded Python | [ ] | [ ] |  | Not started |  |
| 31 | Async thinking *(preview — full async in Phase 6)* | [ ] | [ ] |  | Not started |  |
| 32 | Deadlock detection | [ ] | [ ] |  | Not started |  |
| 33 | Lock-free thinking *(preview — full lock-free in Phase 8)* | [ ] | [ ] |  | Not started |  |
| 34 | concurrent.futures advanced | [ ] | [ ] |  | Not started |  |
| 35 | System design patterns | [ ] | [ ] |  | Not started |  |

## Phase 5: Systems & Performance

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 36 | Backpressure deep dive -- bounded queues, dropping strategies, load shedding | [ ] | [ ] |  | Not started |  |
| 37 | Actor model -- actors vs shared state, supervision, let-it-crash | [ ] | [ ] |  | Not started |  |
| 38 | Hybrid concurrency pipelines -- asyncio + threads + processes | [ ] | [ ] |  | Not started |  |
| 39 | Low-latency patterns -- huge pages, CPU pinning, NUMA, spin locks, p50/p99/p99.9, FPGA | [ ] | [ ] |  | Not started |  |
| 40 | Testing & debugging | [ ] | [ ] |  | Not started |  |
| 41 | Profiling tools -- cProfile, py-spy, perf stat, perf c2c, eBPF | [ ] | [ ] |  | Not started |  |
| 42 | Capstone review | [ ] | [ ] |  | Not started |  |
| Cap | Distributed Task Processor | [ ] | [ ] |  | Not started |  |

## Phase 6: Async

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 43 | Coroutine internals -- generators, send/throw, yield from, __await__, coroutine scheduler | [ ] | [ ] |  | Not started |  |
| 44 | Async fundamentals | [ ] | [ ] |  | Not started |  |
| 45 | Tasks and gather | [ ] | [ ] |  | Not started |  |
| 46 | Structured concurrency -- TaskGroup, ExceptionGroup, except* | [ ] | [ ] |  | Not started |  |
| 47 | Async sync primitives | [ ] | [ ] |  | Not started |  |
| 48 | Async patterns | [ ] | [ ] |  | Not started |  |
| 49 | Cancellation, timeouts, shutdown -- CancelledError, wait_for, shield, signal handling | [ ] | [ ] |  | Not started |  |
| 50 | I/O multiplexing -- selectors, epoll/kqueue, socket-based event loop | [ ] | [ ] |  | Not started |  |
| 51 | Async I/O | [ ] | [ ] |  | Not started |  |
| Cap | Async Chat Server | [ ] | [ ] |  | Not started |  |

## Phase 7: Multiprocessing

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 52 | Process basics | [ ] | [ ] |  | Not started |  |
| 53 | IPC | [ ] | [ ] |  | Not started |  |
| 54 | Pool | [ ] | [ ] |  | Not started |  |
| 55 | Shared memory advanced | [ ] | [ ] |  | Not started |  |
| 56 | Memory pools, mmap, allocation -- memory pools, arena allocators, mmap IPC | [ ] | [ ] |  | Not started |  |
| 57 | MapReduce | [ ] | [ ] |  | Not started |  |
| Cap | Parallel Data Processor | [ ] | [ ] |  | Not started |  |

## Phase 8: Lock-Free

*Note: Python simulates CAS via locks -- these concepts are for interview knowledge. See Day 59.*

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 58 | Memory ordering & barriers -- acquire/release, seq_cst, happens-before | [ ] | [ ] |  | Not started |  |
| 59 | Lock-free theory (+ Python reality check) | [ ] | [ ] |  | Not started |  |
| 60 | Lock-free stack | [ ] | [ ] |  | Not started |  |
| 61 | Lock-free queue | [ ] | [ ] |  | Not started |  |
| 62 | Atomic patterns | [ ] | [ ] |  | Not started |  |
| 63 | Concurrent data structures -- striped hash map, COW, seqlock, RCU | [ ] | [ ] |  | Not started |  |
| 64 | SPSC/MPMC ring buffers, Disruptor, wait strategies (spin/yield/sleep/block) | [ ] | [ ] |  | Not started |  |
| Cap | Lock-Free Library | [ ] | [ ] |  | Not started |  |

## Phase 9: Distributed

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 65 | Distributed concepts | [ ] | [ ] |  | Not started |  |
| 66 | CAP theorem, consistency, idempotency -- CAP, vector clocks, delivery guarantees, CRDTs | [ ] | [ ] |  | Not started |  |
| 67 | Real networking / sockets | [ ] | [ ] |  | Not started |  |
| 68 | Distributed locking | [ ] | [ ] |  | Not started |  |
| 69 | Leader election | [ ] | [ ] |  | Not started |  |
| 70 | Saga pattern | [ ] | [ ] |  | Not started |  |
| 71 | Distributed task queue | [ ] | [ ] |  | Not started |  |
| 72 | Event-driven architecture -- pub/sub, competing consumers, partitioned consumption, DLQ | [ ] | [ ] |  | Not started |  |
| 73 | Order matching engine -- price-time priority, deterministic replay, HFT system design | [ ] | [ ] |  | Not started |  |
| Cap | Distributed KV Store | [ ] | [ ] |  | Not started |  |

## Phase 10: Interview Prep

| Day | Topic | Content run | Exercise done | Quiz score | Status | Notes |
|---|---|---:|---:|---|---|---|
| 74 | Concurrency interview prep -- rapid-fire questions, spot-the-bug, timed design, behavioral probes | [ ] | [ ] |  | Not started |  |
| Mock | Timed mock interview exercises | [ ] | [ ] |  | Not started |  |

## Weekly Check-in Template

Use this every Sunday evening:

1. What did I complete this week?
2. How many hours did I spend?
3. What concept felt hardest?
4. What exercise or demo should I redo?
5. Quiz result: Green / Yellow / Red
6. Next week target:

## First Week Target

- Complete Day 1: Concurrency fundamentals.
- Complete Day 2: Threading basics.
- If time remains, start Day 3: OS memory model.
