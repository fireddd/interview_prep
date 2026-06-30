# Python Concurrency -- Weekend Learning Schedule

**Pace:** 2 content days per weekend, with buffer weekends every 4th week.  
**Total:** 74 content days + capstones/buffers = ~48 weekends (~12 months)  
**Start:** whenever you're ready. Fill in dates as you go.

---

## Phase 1: Foundations (Days 1-10)

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 1 | Day 1 | Concurrency fundamentals | `content/week1_foundations/day_01_*` |
| 1 | Day 2 | Threading basics | `content/week1_foundations/day_02_*` |
| 2 | Day 3 | OS memory model -- virtual memory, heap vs stack, page tables, TLB, CoW, RSS measurement | `content/week1_foundations/day_03_*` |
| 2 | Day 4 | CPU caches, cache lines, false sharing -- L1/L2/L3 hierarchy, MESI protocol, cache line bouncing, branch prediction, false sharing demo + fix with padding | `content/week1_foundations/day_04_*` |
| 3 | Day 5 | Locks | `content/week1_foundations/day_05_*` |
| 3 | Day 6 | RLock & lock granularity | `content/week1_foundations/day_06_*` |
| 4 | Day 7 | Condition variables | `content/week1_foundations/day_07_*` |
| 4 | Day 8 | Semaphores | `content/week1_foundations/day_08_*` |
| 5 | Day 9 | Deadlocks | `content/week1_foundations/day_09_*` |
| 5 | Day 10 | Failure modes beyond deadlock -- livelock, priority inversion (Mars Pathfinder), thundering herd, starvation | `content/week1_foundations/day_10_*` |
| 6 | -- | **Capstone: Concurrent Download Manager** | `capstone/week1_foundations/` |
| **6** | **--** | **Buffer: review Phase 1, redo exercises, rest** | |

**Interview questions for this phase:**
- "What's copy-on-write? How does fork() use it?" — DRW (Day 3)
- "What is false sharing? How would you detect and fix it?" — HRT (Day 4)
- "What's false sharing?" — Common across firms (Day 4)
- "Walk through what happens when two threads contend on a lock at the CPU level." — HRT (Day 5)
- "What's a condition variable? How does it differ from busy-waiting?" — Jane Street (Day 7)
- "What's a semaphore? Implement a connection pool using one." — Optiver/IMC (Day 8)
- "Explain deadlock conditions. Given this code, identify the deadlock and fix it." — Jane Street (Day 9)
- "Explain deadlock conditions and prevention" — Common across firms (Day 9)
- "What's priority inversion? How did it crash the Mars Pathfinder?" — Jane Street (Day 10)
- "Explain the difference between a thread and a process at the OS level. What's shared and what's not?" — Tower Research (Day 1)
- "You're writing a market data handler in Python. Two threads update a shared dictionary — one writes prices, one reads them. What can go wrong even with the GIL?" — HRT (Day 2)
- "Walk through a virtual address translation: page table, TLB lookup, page fault. How does this affect multithreaded performance?" — Jump Trading (Day 3)
- "Explain the MESI protocol. How does cache coherence traffic affect concurrent code on a multi-socket machine?" — Jump Trading (Day 4)
- "What's the difference between Lock and RLock in Python? Give a scenario where using Lock causes a deadlock but RLock doesn't." — Citadel (Day 6)
- "Implement a bounded buffer using only condition variables — no semaphores." — Optiver/IMC (Day 7)
- "You see a system where CPU utilization is 100% but throughput is near zero. Name three concurrency failure modes that could cause this." — Two Sigma (Day 10)
- "What is livelock? How does it differ from deadlock, and how would you detect it in production?" — DRW (Day 10)
- "Explain thundering herd. Your service has 200 threads waiting on a condition variable and you call notify_all(). What happens and how do you fix it?" — Virtu (Day 7)
- "You're implementing a spin lock for a low-latency order book. When does spinning waste more CPU than a mutex? How do you decide the spin count before falling back to a syscall?" — Graviton (Day 5)
- "In Python, two threads update a shared list — one appending, one popping. The GIL makes individual bytecodes atomic, but why can this still produce incorrect results? Show a concrete interleaving." — Alphagrep (Day 2)
- "Implement a basic test-and-set lock using only atomic operations. What's the difference between TAS and TTAS (test-and-test-and-set) in terms of cache coherence traffic?" — Quantbox (Day 5)
- "Two threads increment adjacent fields in a struct. Throughput drops 10x compared to incrementing fields in separate cache lines. Explain why and fix it without changing the algorithm." — Quadeye (Day 4)
- "Compare pipes, Unix domain sockets, and shared memory for IPC between a market data receiver process and a strategy process. What are the latency characteristics of each?" — NK Securities (Day 1)
- "You're designing a system where 200 workers process independent tasks but must report progress to a coordinator. What concurrency primitive minimizes coordinator bottleneck?" — WorldQuant (Day 7)
- "Explain the difference between a mutex and a semaphore. When would you choose one over the other in a producer-consumer system?" — SIG (Day 5, 8)
- "From first principles, derive all four Coffman conditions for deadlock. Prove that removing any single condition prevents deadlock, and explain which condition is cheapest to break in practice." — Five Rings Capital (Day 9)
- "You're building a low-latency order entry system. Compare a spin lock vs a mutex for protecting a shared order queue accessed by two threads. At what contention level does spinning become wasteful?" — Akuna Capital (Day 5)
- "Prove that a test-and-set lock is starvation-possible. What additional mechanism do you need to guarantee bounded waiting?" — DE Shaw (Day 5)
- "Your concurrent system has 50 worker threads. How would you instrument it to detect when threads are spending more time waiting on locks than doing useful work?" — Point72 (Day 5-7)

## Phase 2: Classic Problems (Days 11-18)

LeetCode concurrency problems are integrated after the topic that teaches the underlying technique.

| Weekend | Day | Topic | Files | LeetCode |
|---------|-----|-------|-------|----------|
| 7 | Day 11 | Producer-consumer | `content/week2_classic_problems/day_11_*` | |
| 7 | Day 12 | Readers-writers | `content/week2_classic_problems/day_12_*` | |
| 8 | Day 13 | Dining philosophers | `content/week2_classic_problems/day_13_*` | **LC 1226** |
| 8 | Day 14 | Print in order | `content/week2_classic_problems/day_14_*` | **LC 1114** |
| 9 | Day 15 | Print FooBar alternately | `content/week2_classic_problems/day_15_*` | **LC 1115** |
| 9 | Day 16 | FizzBuzz multithreaded | `content/week2_classic_problems/day_16_*` | **LC 1195** |
| 10 | Day 17 | Zero-even-odd | `content/week2_classic_problems/day_17_*` | **LC 1116** |
| 10 | Day 18 | Building H2O | `content/week2_classic_problems/day_18_*` | **LC 1117** |
| 11 | -- | **Capstone: Traffic Intersection** | `capstone/week2_classic_problems/` | **LC 1279** |
| **11** | **--** | **Buffer: review classic problems, revisit any tricky ones** | | |

**Interview questions for this phase:**
- "Implement a thread-safe queue" — Common across firms (Day 11)
- "Implement producer-consumer" — Common across firms (Day 11)
- "Implement a producer-consumer pipeline with backpressure." — Citadel (Day 11)
- "Explain readers-writers problem. Implement a solution that prevents writer starvation." — Optiver/IMC (Day 12)
- "Implement the dining philosophers without deadlock. Prove your solution is deadlock-free." — Jane Street (Day 13)
- "You have a single-producer, multi-consumer pipeline for market data updates. How do you ensure every consumer sees every update without duplicating work?" — Virtu (Day 11)
- "Implement a readers-writers lock that gives priority to readers. Now change it to give priority to writers. What are the starvation trade-offs?" — HRT (Day 12)
- "Design a barrier that blocks N threads until all arrive, then releases them simultaneously. How would you reuse it for multiple rounds?" — Two Sigma (Day 13)
- "Three threads must print numbers in strict sequential order: thread 1 prints 1, thread 2 prints 2, thread 3 prints 3, then thread 1 prints 4, etc. Implement this." — Jane Street (Day 14)
- "Implement a concurrent FizzBuzz where four threads handle 'fizz', 'buzz', 'fizzbuzz', and numbers respectively. What synchronization primitive is most natural here?" — Tower Research (Day 16)
- "You have a pipeline where Stage A produces items 10x faster than Stage B can consume them. Without dropping data, how do you prevent unbounded memory growth?" — DRW (Day 11)
- "In the dining philosophers problem, compare the resource-hierarchy solution vs. the arbitrator solution. Which has better throughput and why?" — Jump Trading (Day 13)
- "Implement a rendezvous (zero-capacity channel) — a producer blocks until a consumer is ready and vice versa. How does this differ from a bounded queue of size 1?" — Citadel (Day 11)
- "Implement a producer-consumer queue where the producer must never block. If the consumer falls behind, what strategies can you use without locks on the hot path?" — Graviton (Day 11)
- "Design a multi-stage producer-consumer pipeline where each stage has different throughput. How do you size intermediate buffers and detect when a stage becomes a bottleneck?" — Alphagrep (Day 11)
- "Implement a thread-safe bounded queue using only CAS operations (no locks). How does your approach handle the case where the queue is full?" — Quantbox (Day 11)
- "You have a producer process and three consumer processes communicating via shared memory. How do you signal consumers that new data is available without using busy-waiting?" — NK Securities (Day 11)
- "Design a task scheduling system where tasks have priorities and dependencies. How do you ensure high-priority tasks aren't starved by long-running low-priority ones?" — WorldQuant (Day 14)
- "Implement a producer-consumer pattern using only condition variables. Walk through the signaling protocol step by step — what happens if you signal before the consumer waits?" — SIG (Day 11)
- "Prove that the resource hierarchy solution to dining philosophers is deadlock-free. What is the maximum parallelism — how many philosophers can eat simultaneously for N philosophers?" — DE Shaw (Day 13)
- "Three threads must coordinate to print 'ABC' repeatedly (thread 1 prints A, thread 2 prints B, thread 3 prints C). Design a solution and prove it cannot deadlock or livelock." — Five Rings Capital (Day 14-15)
- "Design a bounded queue for a trading system where the producer (market data feed) must never block. What happens when the queue is full — do you drop the oldest or newest update, and why?" — Akuna Capital (Day 11)
- "You have a 5-stage data pipeline where each stage has different throughput. How do you monitor queue depths between stages to detect bottlenecks before they cause data loss?" — Point72 (Day 11)

## Phase 3: Real-World Patterns (Days 19-26)

| Weekend | Day | Topic | Files | LeetCode |
|---------|-----|-------|-------|----------|
| 12 | Day 19 | Thread pool | `content/week3_real_world/day_19_*` | |
| 12 | Day 20 | Blocking queue | `content/week3_real_world/day_20_*` | **LC 1188** |
| 13 | Day 21 | Rate limiter | `content/week3_real_world/day_21_*` | |
| 13 | Day 22 | Thread-safe singleton | `content/week3_real_world/day_22_*` | |
| 14 | Day 23 | Thread-safe LRU cache | `content/week3_real_world/day_23_*` | |
| 14 | Day 24 | Multithreaded web crawler | `content/week3_real_world/day_24_*` | **LC 1242** |
| 15 | Day 25 | Thread-safe logger | `content/week3_real_world/day_25_*` | |
| 15 | Day 26 | Thread-local storage and context variables -- threading.local(), contextvars, request ID propagation, copy_context() | `content/week3_real_world/day_26_*` | |
| 16 | -- | **Capstone: Thread-Safe Web Server** | `capstone/week3_real_world/` | |
| **16** | **--** | **Buffer: build something small of your own using Phases 1-3** | | |

**Interview questions for this phase:**
- "Implement a thread pool with graceful shutdown." — HRT (Day 19)
- "Build a bounded blocking queue with multiple producers and consumers." — HRT (Day 20)
- "Design a rate limiter" — Common across firms (Day 21)
- "Build a concurrent rate limiter that handles burst traffic." — Jump Trading (Day 21)
- "Design a thread-safe LRU cache. What granularity of locking would you use?" — Jane Street (Day 23)
- "Design a concurrent logging system that doesn't block the hot path." — DRW (Day 25)
- "What is thread-local storage? When would you use it vs passing context explicitly?" — Optiver/IMC (Day 26)
- "Implement a thread-safe object pool for reusing expensive-to-create database connections. How do you handle timeouts when the pool is exhausted?" — Citadel (Day 22)
- "Design a multithreaded web crawler that respects per-domain rate limits. How do you coordinate threads so the same URL isn't fetched twice?" — Two Sigma (Day 24)
- "Your thread pool's worker threads are all blocked on I/O. New tasks pile up in the queue. How do you detect this and what do you do about it?" — HRT (Day 19)
- "Implement a thread-safe singleton without using locks (in Python). What pattern makes this safe given the GIL?" — Tower Research (Day 22)
- "Design a logging system for a trading application where log writes must not add more than 1 microsecond of latency to the critical path." — Jump Trading (Day 25)
- "Explain Python's `contextvars` module. How does `copy_context()` work, and why is it important for async code that spawns tasks?" — Citadel (Day 26)
- "You need a concurrent LRU cache where reads are 1000x more frequent than writes. Compare fine-grained locking vs a read-write lock vs sharding. Which do you pick and why?" — HRT (Day 23)
- "Implement a token bucket rate limiter that's safe for concurrent access. How does it differ from a sliding window rate limiter under burst traffic?" — Optiver/IMC (Day 21)
- "Your web crawler has 50 threads but network throughput plateaus at 10 threads. Diagnose and fix this." — Virtu (Day 24)
- "Implement a thread pool optimized for sub-microsecond task dispatch latency. How do you avoid the overhead of condition variable signaling for waking worker threads?" — Graviton (Day 19)
- "Design a thread pool where worker threads can dynamically grow and shrink based on load. What metrics do you monitor, and how do you avoid thrashing between growth and shrinkage?" — Alphagrep (Day 19)
- "Implement a concurrent queue that supports both blocking and non-blocking dequeue. What atomic operations do you need for the non-blocking path?" — Quantbox (Day 20)
- "Design a concurrent hash map that minimizes false sharing between threads operating on different keys. How do you choose the number of shards and the shard-to-cacheline mapping?" — Quadeye (Day 23)
- "Design a concurrent logging system where multiple processes (not threads) write to a shared log file. How do you prevent interleaved writes without a global lock?" — NK Securities (Day 25)
- "Implement a distributed rate limiter that works across multiple Python processes on the same machine. How do you handle clock skew between processes?" — WorldQuant (Day 21)
- "Design a task orchestration system that retries failed tasks with exponential backoff while maintaining a global concurrency limit. How do you monitor retry storms?" — Point72 (Day 19-21)
- "You're building a concurrent backup system that must snapshot a set of files atomically while the application continues writing. How do you ensure snapshot consistency without stopping the application?" — Rubrik (Day 22-23)
- "Implement a thread pool that supports task priorities. How do you prevent low-priority task starvation?" — SIG (Day 19)
- "Design a thread-safe LRU cache and analyze its throughput under contention. At what read/write ratio does a single lock become the bottleneck? Derive the crossover point." — Five Rings Capital (Day 23)
- "Implement a thread pool where worker wake-up latency is minimized. Compare eventfd, futex, and pipe-based signaling for waking idle workers in a trading system." — Akuna Capital (Day 19)

## Phase 4: Advanced Concurrency (Days 27-35)

*Phase 4 builds cross-cutting knowledge. Days 28, 31, and 33 are previews -- they introduce concepts at a high level so you can reason about trade-offs. Full hands-on coverage comes in later phases. This keeps each preview distinct from the deep-dive: the preview answers "why and when," the deep-dive answers "how, in detail."*

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 17 | Day 27 | GIL deep dive | `content/week4_advanced/day_27_*` |
| 17 | Day 28 | Multiprocessing intro *(preview — why processes escape the GIL; full API in Phase 7)* | `content/week4_advanced/day_28_*` |
| 18 | Day 29 | Threads vs processes quantitative -- memory overhead, context switching, Amdahl's law, 1x8 vs 8x1, thread count tuning | `content/week4_advanced/day_29_*` |
| 18 | Day 30 | Python internals for concurrency -- refcounting races, cyclic GC pauses, pymalloc thread safety, free-threaded Python (PEP 703) | `content/week4_advanced/day_30_*` |
| 19 | Day 31 | Async thinking *(preview — event-driven vs threaded I/O model; full async in Phase 6)* | `content/week4_advanced/day_31_*` |
| 19 | Day 32 | Deadlock detection | `content/week4_advanced/day_32_*` |
| 20 | Day 33 | Lock-free thinking *(preview — CAS and progress guarantees; full lock-free in Phase 8)* | `content/week4_advanced/day_33_*` |
| 20 | Day 34 | concurrent.futures advanced | `content/week4_advanced/day_34_*` |
| 21 | Day 35 | System design patterns | `content/week4_advanced/day_35_*` |
| **21** | **--** | **Buffer: review Phase 4, revisit GIL and deadlock topics** | |

**Interview questions for this phase:**
- "Explain the GIL. How does it affect multithreaded Python? How do you work around it for CPU-bound tasks?" — HRT (Day 27)
- "What is the GIL and how do you work around it?" — Common across firms (Day 27)
- "Compare threads, processes, and async in Python. When do you use each?" — Tower Research (Day 29)
- "Threads vs processes vs async — when to use each?" — Common across firms (Day 29)
- "Compare asyncio vs threading for I/O-bound workloads. When does each win?" — Jump Trading (Day 31)
- "Explain deadlock conditions. Given this code, identify the deadlock and fix it." — Jane Street (Day 32)
- "How do you debug a deadlock in production?" — Common across firms (Day 32)
- "You have a Python service processing market data. CPU usage is 100% on one core but 0% on the others. What's happening and how do you fix it?" — HRT (Day 27)
- "Explain Python's reference counting. Why does it make the GIL necessary? What would break if you removed the GIL without changing the memory model?" — HRT (Day 30)
- "What is PEP 703 (free-threaded Python)? How does it plan to replace reference counting with deferred reference counting and biased reference counting?" — Two Sigma (Day 30)
- "When would you use `ProcessPoolExecutor` vs `ThreadPoolExecutor`? Show how `concurrent.futures.as_completed()` differs from `map()` for latency-sensitive workloads." — Tower Research (Day 34)
- "You have a graph of tasks with dependencies. Design a system using `concurrent.futures` that executes tasks with maximum parallelism while respecting the dependency order." — Citadel (Day 34)
- "Explain the difference between `fork()` and `spawn()` start methods in Python multiprocessing. When does `fork()` cause problems?" — DRW (Day 28)
- "What is Amdahl's law? Your program is 80% parallelizable. What's the maximum speedup with 16 cores? How does this change your architecture decisions?" — Jump Trading (Day 29)
- "Describe a wait-free algorithm. How does it differ from lock-free? Give an example of each." — Jump Trading (Day 33)
- "Design a system where an async event loop dispatches I/O results to a thread pool for CPU-bound processing. How do you safely pass data between the two?" — Jane Street (Day 31)
- "You inherit a codebase with 50 different lock instances. How do you systematically check for potential deadlocks without running the code?" — Jane Street (Day 32)
- "Explain compare-and-swap (CAS) at the hardware level. What happens in the cache coherence protocol when two cores execute CAS on the same cache line simultaneously?" — Graviton (Day 33)
- "Your CPU-bound Python code runs on 8 cores but gets no speedup from threading due to the GIL. Compare three approaches: multiprocessing, C extension with GIL release, and free-threaded Python (PEP 703). What are the trade-offs of each?" — Alphagrep (Day 27)
- "What is the difference between lock-free and wait-free algorithms? Give a practical example where lock-free is sufficient and one where you need wait-free guarantees." — Quantbox (Day 33)
- "Your multithreaded application shows 400% CPU usage but only 1.5x throughput compared to single-threaded. Cache miss counters are high. Diagnose the likely cause and propose a fix involving data layout." — Quadeye (Day 29)
- "Compare fork() vs spawn() for creating worker processes in Python. Your main process has open database connections and a thread pool — what happens to them after fork()?" — NK Securities (Day 28)
- "Design a task orchestration system where async I/O tasks feed into CPU-bound processing stages. How do you prevent the async event loop from being blocked by slow synchronous code?" — WorldQuant (Day 31)
- "Your Python trading system processes market data on 8 cores. The GIL limits throughput. Compare releasing the GIL in a C extension vs using shared memory between processes. What are the latency implications of each?" — Akuna Capital (Day 27-28)
- "Formally define linearizability vs sequential consistency. Give an execution trace that is sequentially consistent but not linearizable." — DE Shaw (Day 33)
- "Given a program with N threads and M locks, derive the upper bound on the number of possible lock orderings. How does this inform practical deadlock prevention strategies?" — Five Rings Capital (Day 32)
- "Explain Python's GIL with a diagram showing how threads alternate execution. What happens to I/O-bound threads vs CPU-bound threads under the GIL's check interval?" — SIG (Day 27)
- "You have a backup system that must detect deadlocks between concurrent backup jobs competing for shared resources (tape drives, network bandwidth). Design an automated deadlock detection and recovery mechanism." — Rubrik (Day 32)

## Phase 5: Systems & Performance (Days 36-42)

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 22 | Day 36 | Backpressure deep dive -- bounded queues, dropping strategies (tail/head/RED), load shedding, async backpressure | `content/week4_advanced/day_36_*` |
| 22 | Day 37 | Actor model -- actors vs shared state, thread-based actors, async actors, supervision, let-it-crash | `content/week4_advanced/day_37_*` |
| 23 | Day 38 | Hybrid concurrency pipelines -- asyncio + processes + threads in one pipeline | `content/week4_advanced/day_38_*` |
| 23 | Day 39 | Low-latency concurrency patterns -- huge pages, CPU pinning, NUMA, spin locks, cache warming, latency percentiles (p50/p99/p99.9), FPGA | `content/week4_advanced/day_39_*` |
| 24 | Day 40 | Testing & debugging | `content/week4_advanced/day_40_*` |
| 24 | Day 41 | Profiling tools -- cProfile, py-spy, perf stat, perf c2c, ftrace, eBPF/bpftrace | `content/week4_advanced/day_41_*` |
| 25 | Day 42 | Capstone review | `content/week4_advanced/day_42_*` |
| 25 | -- | **Capstone: Distributed Task Processor** | `capstone/week4_advanced/` |
| **26** | **--** | **Buffer: profile your own code, try py-spy on a real program** | |

**Interview questions for this phase:**
- "Design a market data processing pipeline that uses all cores. How do you handle backpressure?" — HRT (Day 36)
- "Explain backpressure. How do you implement it?" — Common across firms (Day 36)
- "Explain the actor model. How does it compare to shared-memory concurrency?" — Citadel (Day 37)
- "What is the actor model?" — Common across firms (Day 37)
- "Compare spin locks vs mutexes. When would you use each in a low-latency system?" — HRT (Day 39)
- "What's a spin lock? When is it appropriate?" — Common across firms (Day 39)
- "How do you pin threads to CPU cores? What's the NUMA implication?" — Jump Trading (Day 39)
- "How do huge pages affect performance in a latency-sensitive system?" — Optiver/IMC (Day 39)
- "What is a race condition? Find the bug in this code." — Common across firms (Day 40)
- "How would you test concurrent code for correctness? What tools exist?" — Jane Street (Day 40)
- "How do you profile a multithreaded Python program? Walk through py-spy and perf." — Tower Research (Day 41)
- "Design a hybrid pipeline: async I/O fetches market data, a process pool runs pricing models, and a thread pool writes results to disk. How do you wire them together?" — HRT (Day 38)
- "You're processing 10 million market data updates per second. Explain how you'd use CPU pinning, huge pages, and cache warming together to minimize tail latency." — Jump Trading (Day 39)
- "What are p50, p99, and p99.9 latencies? Your system has p50=10us but p99.9=50ms. What concurrency issues could cause this tail latency?" — Optiver/IMC (Day 39)
- "Implement a supervisor that monitors worker threads and restarts them if they crash. How does this relate to the actor model's 'let it crash' philosophy?" — Citadel (Day 37)
- "You have a concurrent system that passes all unit tests but fails intermittently in production. Describe your debugging strategy using ThreadSanitizer, stress testing, and deterministic replay." — Jane Street (Day 40)
- "Compare `perf stat`, `perf c2c`, and `py-spy` for diagnosing concurrency bottlenecks. When would you reach for each tool?" — Tower Research (Day 41)
- "Design a load-shedding strategy for a market data handler. When downstream consumers can't keep up, how do you decide what to drop?" — Virtu (Day 36)
- "Implement a thread-safe pipeline where each stage can be independently scaled (1 parser, 4 enrichers, 2 writers). How do you balance throughput across stages?" — DRW (Day 38)
- "What is cache warming? Your trading system takes 30 seconds after startup before latency stabilizes. How do you fix this?" — HRT (Day 39)
- "You're building a tick-to-trade pipeline with a p99 latency budget of 5 microseconds. How do you use spin locks, CPU pinning, and pre-allocated memory pools together to hit this target?" — Graviton (Day 39)
- "Design a pipeline with 3 stages (parse, enrich, write) where each stage can be backed by a configurable number of threads. How do you implement backpressure between stages without blocking the fastest stage?" — Alphagrep (Day 36-38)
- "Explain the difference between a compiler memory barrier (__asm__ volatile) and a CPU memory barrier (mfence/lfence/sfence). When do you need each, and what happens if you use the wrong one?" — Quantbox (Day 39)
- "Your 16-core system has 2 NUMA nodes. Threads on node 0 access data allocated on node 1, causing 3x latency. How do you restructure your concurrent application for NUMA awareness?" — Quadeye (Day 39)
- "Design an IPC mechanism using shared memory and futexes for low-latency communication between a C++ market data handler and a Python strategy engine. What's your synchronization protocol?" — NK Securities (Day 38-39)
- "You have a distributed pipeline processing financial data across 50 machines. How do you implement end-to-end backpressure so upstream producers slow down when any downstream consumer is overwhelmed?" — WorldQuant (Day 36)
- "Design a spin-wait strategy for a trading system: pure spin, spin-then-yield, or spin-then-park. How do you tune the spin count based on expected wait time and CPU topology?" — Akuna Capital (Day 39)
- "Your concurrent pipeline has p50=100us but p99=50ms. Design a monitoring system that tracks per-stage latency contributions and identifies which stage causes tail latency spikes in real-time." — Point72 (Day 39-41)
- "Design a parallel merge sort that achieves O(n log n / p) work with p processors. What is the optimal task granularity before switching to sequential sort, and how do you minimize synchronization overhead?" — DE Shaw (Day 38-39)
- "Derive Amdahl's law from first principles. Your profiling shows 5% of execution is serial. With 64 cores, what is the theoretical maximum speedup? Now factor in synchronization overhead — how does the real curve differ?" — Five Rings Capital (Day 39)
- "You're designing a parallel deduplication engine for backup data. Multiple threads scan data blocks concurrently and must check/update a shared hash index. How do you partition work to minimize lock contention?" — Rubrik (Day 38-41)

## Phase 6: Async (Days 43-51)

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 27 | Day 43 | Coroutine internals -- generators as coroutines, send/throw, yield from, __await__ protocol, building a minimal coroutine scheduler from generators | `content/week5_async/day_43_*` |
| 27 | Day 44 | Async fundamentals | `content/week5_async/day_44_*` |
| 28 | Day 45 | Tasks and gather | `content/week5_async/day_45_*` |
| 28 | Day 46 | Structured concurrency -- TaskGroup, ExceptionGroup, except*, gather() vs TaskGroup migration | `content/week5_async/day_46_*` |
| 29 | Day 47 | Async sync primitives | `content/week5_async/day_47_*` |
| 29 | Day 48 | Async patterns | `content/week5_async/day_48_*` |
| 30 | Day 49 | Cancellation, timeouts, and graceful shutdown -- CancelledError, wait_for, asyncio.timeout, shield, signal handling, shutdown ordering | `content/week5_async/day_49_*` |
| 30 | Day 50 | I/O multiplexing -- select/poll/epoll/kqueue, selectors module, building a socket-based event loop using selectors, level vs edge triggered | `content/week5_async/day_50_*` |
| 31 | Day 51 | Async I/O | `content/week5_async/day_51_*` |
| 31 | -- | **Capstone: Async Chat Server** | `capstone/week5_async/` |
| **32** | **--** | **Buffer: convert a threading exercise to async, compare** | |

**Interview questions for this phase:**
- "Explain structured concurrency. How do TaskGroups improve over gather()?" — Citadel (Day 46)
- "How does epoll work?" — Common across firms (Day 50)
- "How does io_uring compare to epoll for async I/O?" — Two Sigma (Day 50)
- "Explain how Python's `async`/`await` compiles down to generator-based coroutines. What does `__await__` return?" — Jane Street (Day 43)
- "You call a blocking function inside an async coroutine and your entire server freezes. Explain why and give two ways to fix it." — HRT (Day 44)
- "Compare `asyncio.gather()` with `asyncio.TaskGroup`. What happens when one task raises an exception in each case?" — Citadel (Day 45-46)
- "Implement an async semaphore that limits concurrent HTTP requests to 50. How does this differ from a threading semaphore?" — Optiver/IMC (Day 47)
- "Design an async pipeline that fetches data from 5 APIs concurrently, but cancels all remaining requests if any one fails. How do you handle cleanup?" — Two Sigma (Day 49)
- "Explain the difference between `asyncio.wait_for()`, `asyncio.timeout()`, and `asyncio.shield()`. When would you use each in a trading system?" — Citadel (Day 49)
- "Explain level-triggered vs edge-triggered epoll. Why does edge-triggered require non-blocking I/O? What happens if you forget?" — Jump Trading (Day 50)
- "You need to make 100,000 HTTP requests as fast as possible from a single Python process. Walk through your async architecture." — Virtu (Day 51)
- "What is structured concurrency and why does it matter? How do exception groups (`except*`) change error handling in concurrent code?" — Jane Street (Day 46)
- "Design an async rate limiter that works across coroutines. How does it differ from a threaded rate limiter in implementation?" — Tower Research (Day 47-48)
- "Your async trading system has a critical path coroutine that must complete within 100 microseconds. How do you prevent other coroutines from causing scheduling delays in the event loop?" — Graviton (Day 49)
- "Implement an async producer-consumer pattern where the producer is an async generator and consumers process items concurrently with a concurrency limit. How does this differ from the threaded version?" — Alphagrep (Day 48)
- "Implement an async bounded queue using only asyncio primitives (no threading locks). How does the async version's fairness differ from a threaded bounded queue?" — Quantbox (Day 47)
- "Compare epoll, kqueue, and io_uring for building a high-performance async I/O layer. What are the syscall overhead differences and when does each win?" — NK Securities (Day 50)
- "Design an async task orchestration system that executes a DAG of 1000 tasks with dependencies, rate limits per task type, and automatic retries with exponential backoff." — WorldQuant (Day 45-48)
- "Design an async data pipeline that ingests from 10 sources, each with different reliability characteristics. How do you implement per-source circuit breakers and health monitoring without blocking the event loop?" — Point72 (Day 48-49)
- "Prove that a coroutine scheduler using cooperative multitasking cannot deadlock in the traditional sense. What analogous liveness failure can occur, and how do you detect it?" — DE Shaw (Day 43-44)
- "You have a synchronous library that blocks for 100ms per call. You need to call it from an async application. Walk through three approaches to integrate it and their trade-offs." — SIG (Day 44)
- "Explain from first principles how `asyncio.Lock` works without OS threads. What guarantees does it provide that a `threading.Lock` does not, and vice versa?" — Five Rings Capital (Day 47)
- "Design an async system that coordinates backup streams across multiple storage targets. If one target becomes slow, how do you implement timeout-based failover without cancelling successful writes?" — Rubrik (Day 49)

## Phase 7: Multiprocessing (Days 52-57)

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 33 | Day 52 | Process basics | `content/week6_multiprocessing/day_52_*` |
| 33 | Day 53 | IPC | `content/week6_multiprocessing/day_53_*` |
| 34 | Day 54 | Pool | `content/week6_multiprocessing/day_54_*` |
| 34 | Day 55 | Shared memory advanced | `content/week6_multiprocessing/day_55_*` |
| 35 | Day 56 | Memory pools, mmap, allocation strategies -- memory pools, arena allocators, mmap IPC, object pooling, pymalloc internals | `content/week6_multiprocessing/day_56_*` |
| 35 | Day 57 | MapReduce | `content/week6_multiprocessing/day_57_*` |
| 36 | -- | **Capstone: Parallel Data Processor** | `capstone/week6_multiprocessing/` |
| **36** | **--** | **Buffer: benchmark threads vs processes for CPU-bound work** | |

**Interview questions for this phase:**
- "How does Python's multiprocessing.shared_memory work? What are the pitfalls?" — Citadel (Day 55)
- "Compare `multiprocessing.Queue`, `multiprocessing.Pipe`, and shared memory for IPC. What are the throughput and latency trade-offs?" — HRT (Day 53)
- "You have a CPU-bound task that processes 1GB of data. Compare `multiprocessing.Pool.map()` vs `imap_unordered()`. When does ordering matter for performance?" — Tower Research (Day 54)
- "Design an mmap-based IPC mechanism for sharing real-time market data between a Python process and a C++ process. What synchronization do you need?" — HRT (Day 56)
- "Implement a MapReduce framework using `multiprocessing`. How do you handle stragglers (workers that are much slower than others)?" — Two Sigma (Day 57)
- "Your multiprocessing workers each consume 500MB of memory. You have 32 cores and 64GB RAM. How do you size your pool and what happens if a worker crashes?" — DRW (Day 52)
- "What happens to locks, file descriptors, and threads when you `fork()` a Python process? Why is `fork()` considered unsafe in multithreaded programs?" — Jump Trading (Day 52)
- "Design an object pool using shared memory that multiple worker processes can use to avoid serialization overhead. How do you handle allocation and deallocation?" — Citadel (Day 56)
- "You're using `multiprocessing.Pool` but see diminishing returns beyond 4 workers despite having 16 cores. What could cause this?" — Optiver/IMC (Day 54)
- "Compare pickle vs shared memory for passing large numpy arrays between processes. Quantify the overhead difference." — Virtu (Day 55)
- "Design a zero-copy shared memory ring buffer between a C++ producer process and a Python consumer process. What synchronization primitives do you need at the shared memory level?" — Graviton (Day 55-56)
- "Your multiprocessing.Pool workers need to share a large read-only lookup table (500MB). Compare copying it to each worker vs shared memory vs memory-mapped files. What are the latency and memory trade-offs?" — Alphagrep (Day 54-55)
- "Your multiprocessing workers are allocated across NUMA nodes. Data allocated by the main process is on node 0, but workers on node 1 access it frequently. How do you fix the cross-node memory access penalty?" — Quadeye (Day 52)
- "Design a shared memory region that allows a producer process to publish market data snapshots and 10 consumer processes to read them lock-free. How do you handle readers that fall behind?" — NK Securities (Day 55)
- "Implement a distributed MapReduce that handles worker failures by reassigning tasks. How do you detect a dead worker vs a slow worker, and what's your stragglers strategy?" — WorldQuant (Day 57)
- "You're implementing a parallel restore operation that reads backup chunks from multiple sources and writes them to disk in order. How do you coordinate out-of-order chunk arrival with sequential disk writes?" — Rubrik (Day 54-55)
- "Design a parallel algorithm for matrix multiplication using shared memory between processes. How do you partition the matrices to minimize IPC overhead while maximizing cache locality?" — DE Shaw (Day 55-57)
- "Your multiprocessing pipeline has 4 stages. How do you instrument inter-process queues to detect backpressure and automatically scale the number of workers per stage?" — Point72 (Day 54)
- "Your trading system uses multiprocessing to bypass the GIL. Compare the latency of `multiprocessing.Queue` vs a shared memory ring buffer for passing 64-byte market data updates between processes." — Akuna Capital (Day 53-55)
- "Explain the trade-offs between `fork()` and `spawn()` start methods for multiprocessing. Write a scenario where `fork()` causes a subtle bug in a program using threading and database connections." — SIG (Day 52)

## Phase 8: Lock-Free (Days 58-64)

*Note: Python does not have native CAS or atomic operations. The lock-free implementations in this phase SIMULATE CAS using locks. The goal is to learn the algorithms and reasoning for interview preparedness. See Day 59's "Python Reality Check" section for details.*

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 37 | Day 58 | Memory ordering and barriers -- acquire/release, seq_cst, happens-before, TSO, store buffers, Dekker's algorithm | `content/week7_lock_free/day_58_*` |
| 37 | Day 59 | Lock-free theory (+ Python reality check) | `content/week7_lock_free/day_59_*` |
| 38 | Day 60 | Lock-free stack | `content/week7_lock_free/day_60_*` |
| 38 | Day 61 | Lock-free queue | `content/week7_lock_free/day_61_*` |
| 39 | Day 62 | Atomic patterns | `content/week7_lock_free/day_62_*` |
| 39 | Day 63 | Concurrent data structures -- striped hash map, COW, seqlock, RCU, sharded counters | `content/week7_lock_free/day_63_*` |
| 40 | Day 64 | SPSC/MPMC ring buffers and Disruptor -- lock-free ring buffer, wait strategies (spin/yield/sleep/block), LMAX Disruptor, bounded queues | `content/week7_lock_free/day_64_*` |
| 40 | -- | **Capstone: Lock-Free Library** | `capstone/week7_lock_free/` |
| **41** | **--** | **Buffer: review lock-free week, benchmark your implementations** | |

**Interview questions for this phase:**
- "Explain memory ordering: acquire, release, seq_cst. What does x86 TSO give you for free?" — Jump Trading (Day 58)
- "Explain happens-before relationships. How does a data race differ from a race condition?" — Two Sigma (Day 58)
- "Explain memory ordering (acquire/release)" — Common across firms (Day 58)
- "Explain CAS. What's the ABA problem and how do you solve it?" — Jump Trading (Day 59-60)
- "What is CAS? Explain the ABA problem." — Common across firms (Day 59-60)
- "Implement a lock-free stack with CAS." — Jump Trading (Day 60)
- "What is a seqlock? When is it better than a reader-writer lock?" — Tower Research (Day 63)
- "Implement a read-copy-update (RCU) pattern." — Tower Research (Day 63)
- "Implement a lock-free SPSC ring buffer. What memory ordering guarantees do you need?" — HRT (Day 64)
- "What is the LMAX Disruptor pattern? Why is it faster than a traditional queue?" — Jump Trading (Day 64)
- "What is a ring buffer? Why is it cache-friendly?" — Common across firms (Day 64)
- "Explain store buffers and why they can cause reordering on x86. What does a store buffer flush cost?" — HRT (Day 58)
- "What are progress guarantees: wait-free, lock-free, obstruction-free? Implement an obstruction-free counter and upgrade it to lock-free." — Jane Street (Day 59)
- "Implement a lock-free queue using CAS. How does your solution handle the ABA problem differently than the stack?" — Jump Trading (Day 61)
- "Design a sharded atomic counter for tracking message throughput across 16 cores. When do you aggregate, and what's the trade-off?" — Virtu (Day 62)
- "Implement a striped concurrent hash map where the number of stripes is independent of the number of buckets. How do you choose the stripe count?" — Tower Research (Day 63)
- "Explain copy-on-write (COW) as a concurrency technique. How does it differ from RCU? Implement a COW list in Python." — Two Sigma (Day 63)
- "Design an MPMC ring buffer. Why is MPMC fundamentally harder than SPSC? What additional atomic operations do you need?" — HRT (Day 64)
- "What is a seqlock's retry loop? Under what workload patterns does a seqlock outperform a reader-writer lock, and when does it degrade?" — Optiver/IMC (Day 63)
- "You need to publish market data updates to 8 consumer threads with minimal latency. Compare Disruptor-style sequencing vs an MPMC queue vs 8 SPSC queues. Which do you pick?" — Jump Trading (Day 64)
- "Implement a lock-free SPSC ring buffer using only acquire/release memory ordering (not seq_cst). Prove why seq_cst is unnecessary for the single-producer single-consumer case." — Graviton (Day 64)
- "Explain the Disruptor pattern's sequence barrier. How does it achieve mechanical sympathy with CPU caches, and why is padding the sequence counter to a full cache line critical?" — Graviton (Day 64)
- "Implement a lock-free stack with safe memory reclamation using hazard pointers. What problem does this solve that tagged pointers (ABA counter) cannot?" — Quantbox (Day 60)
- "Design a concurrent hash map where readers never block and writers use fine-grained CAS. How do you handle table resizing without stopping readers?" — Quadeye (Day 63)
- "Compare striped locking, lock-free CAS, and RCU for a concurrent data structure with 99% reads and 1% writes. Which gives the best throughput and why?" — Alphagrep (Day 63)
- "You need to share a lock-free queue between two processes via shared memory. What additional challenges arise compared to sharing it between threads in the same address space?" — NK Securities (Day 64)
- "Implement a lock-free SPSC queue optimized for a single producer (market data feed) and single consumer (strategy engine). What memory ordering is minimally required and why?" — Akuna Capital (Day 64)
- "Prove that the Michael-Scott lock-free queue is linearizable. Identify the linearization points for enqueue and dequeue operations." — DE Shaw (Day 61)
- "Explain why acquire/release ordering is sufficient for a SPSC ring buffer but not for an MPMC queue. Derive the minimum ordering constraints for MPMC from first principles." — Five Rings Capital (Day 58, 64)
- "Design a concurrent data structure for tracking which data blocks have been backed up. It must support concurrent mark, unmark, and iteration. Compare a lock-free bitmap vs a concurrent skip list." — Rubrik (Day 63)
- "Explain CAS (compare-and-swap) to someone who has never seen it. Then implement an atomic counter using CAS and demonstrate why naive increment is not thread-safe." — SIG (Day 59, 62)

## Phase 9: Distributed (Days 65-73)

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 42 | Day 65 | Distributed concepts | `content/week8_distributed/day_65_*` |
| 42 | Day 66 | CAP theorem, consistency models, and idempotency -- CAP, strong/eventual/causal consistency, vector clocks, at-least-once/exactly-once, idempotency keys, CRDTs | `content/week8_distributed/day_66_*` |
| 43 | Day 67 | Real networking / sockets | `content/week8_distributed/day_67_*` |
| 43 | Day 68 | Distributed locking | `content/week8_distributed/day_68_*` |
| 44 | Day 69 | Leader election | `content/week8_distributed/day_69_*` |
| 44 | Day 70 | Saga pattern | `content/week8_distributed/day_70_*` |
| 45 | Day 71 | Distributed task queue | `content/week8_distributed/day_71_*` |
| 45 | Day 72 | Event-driven architecture and message queues -- pub/sub, competing consumers, partitioned consumption (Kafka-style), dead letter queues, ordering guarantees | `content/week8_distributed/day_72_*` |
| 46 | Day 73 | Order matching engine -- price-time priority, concurrent multi-symbol engine, per-symbol sharding, deterministic replay, HFT system design | `content/week8_distributed/day_73_*` |
| 46 | -- | **Capstone: Distributed KV Store** | `capstone/week8_distributed/` |
| **47** | **--** | **Buffer: final review, pick a capstone to extend** | |

**Interview questions for this phase:**
- "What are CRDTs? When would you use eventual consistency?" — Citadel (Day 66)
- "Build a distributed lock using sockets." — Citadel (Day 68)
- "Implement leader election between processes." — DRW (Day 69)
- "What is the Saga pattern? How do you handle partial failures in distributed transactions?" — Two Sigma (Day 70)
- "Design a distributed task queue with at-least-once delivery and idempotency." — Citadel (Day 71)
- "Design an event-driven system with pub/sub and partitioned consumption." — Two Sigma (Day 72)
- "Design an order matching engine. How do you shard across symbols while maintaining price-time priority?" — Jump Trading (Day 73)
- "Explain the CAP theorem. Your trading system requires strong consistency for order state but eventual consistency for analytics. How do you architect this?" — Two Sigma (Day 65-66)
- "Implement vector clocks for tracking causality between three processes. How do you detect concurrent events?" — Jane Street (Day 66)
- "Design a TCP-based RPC framework that handles connection drops, reconnection, and request deduplication. What concurrency model do you use for the server?" — DRW (Day 67)
- "Compare Redlock vs a single-node Redis lock vs a ZooKeeper lock. What are the failure modes of each?" — Citadel (Day 68)
- "Implement a bully algorithm for leader election. What happens during a network partition? How do you prevent split-brain?" — HRT (Day 69)
- "You're designing a distributed order management system. An order must be placed, risk-checked, and confirmed atomically across three services. Implement this using the saga pattern with compensating transactions." — Two Sigma (Day 70)
- "Design a distributed task queue where workers can steal tasks from each other's queues. How does work-stealing improve throughput over a central queue?" — Jump Trading (Day 71)
- "What are dead letter queues? Design a system where failed messages are retried with exponential backoff and eventually moved to a DLQ after N failures." — DRW (Day 72)
- "Design a market data fan-out system that receives 5 million updates/second and distributes them to 20 downstream consumers with different filtering criteria. How do you partition?" — Virtu (Day 72-73)
- "Your order matching engine must support deterministic replay for regulatory audits. How do you make a concurrent system produce deterministic output?" — Optiver/IMC (Day 73)
- "Your order matching engine processes 1 million orders/second. How do you shard the order book across threads while maintaining FIFO ordering within each price level?" — Graviton (Day 73)
- "Design a distributed task queue where tasks can be cancelled mid-execution. How do you handle the race between cancellation and task completion?" — Alphagrep (Day 71)
- "Design a distributed concurrent hash map sharded across machines. How do you handle rebalancing when a node joins or leaves without blocking readers?" — Quadeye (Day 65-68)
- "Implement a low-latency IPC protocol using Unix domain sockets with zero-copy message passing. How does this compare to shared memory for messages under 4KB?" — NK Securities (Day 67)
- "Design a distributed rate limiter that enforces a global rate limit of 10,000 requests/second across 50 service instances. How do you handle network partitions between instances?" — WorldQuant (Day 65-66)
- "Implement an event-driven architecture where events from multiple sources must be processed in causal order across distributed consumers. How do you handle out-of-order delivery?" — WorldQuant (Day 72)
- "Implement a distributed locking service for coordinating backup jobs across a cluster. Compare a Raft-based lock vs a lease-based lock with heartbeats. What happens during a network partition?" — Rubrik (Day 68-69)
- "Compare Raft and Paxos for distributed consensus. Under what network conditions does Raft's leader-based approach outperform multi-Paxos, and when does it become a bottleneck?" — DE Shaw (Day 69)
- "Design a distributed data pipeline with exactly-once processing semantics. How do you handle duplicate detection across pipeline restarts and worker failures?" — Point72 (Day 66, 71)
- "A distributed system has N nodes. Prove that any consensus protocol requires at least N/2 + 1 nodes to agree for safety. What happens if you relax this to N/3 + 1?" — Five Rings Capital (Day 65-66)
- "Explain the CAP theorem with a concrete example. You're designing a distributed cache for a trading system — walk through the trade-offs of choosing CP vs AP." — SIG (Day 65-66)

## Phase 10: Interview Prep (Day 74)

| Weekend | Day | Topic | Files |
|---------|-----|-------|-------|
| 48 | Day 74 | Concurrency interview prep -- 15 rapid-fire questions, 5 spot-the-bug code reviews, 5 timed design exercises, behavioral/depth probes, mock interview drills | `content/interview_prep/day_74_*` |
| 48 | -- | **Timed mock interview practice** -- do exercises under time pressure | `exercises/interview_prep/exercise_day_74.py` |

---

## LeetCode Concurrency Problem Index

| LC# | Problem | Difficulty | Day |
|-----|---------|------------|-----|
| 1114 | Print in Order | Easy | Day 14 |
| 1115 | Print FooBar Alternately | Medium | Day 15 |
| 1116 | Print Zero Even Odd | Medium | Day 17 |
| 1117 | Building H2O | Medium | Day 18 |
| 1188 | Design Bounded Blocking Queue | Medium | Day 20 |
| 1195 | Fizz Buzz Multithreaded | Medium | Day 16 |
| 1226 | The Dining Philosophers | Medium | Day 13 |
| 1242 | Web Crawler Multithreaded | Medium | Day 24 |
| 1279 | Traffic Light Controlled Intersection | Easy | Capstone Phase 2 |

## Past Interview Questions (by firm)

Sourced from Glassdoor, Blind, Reddit, engineering blogs, and interview prep repos.
Use these to practice after completing the relevant phase.

### HRT (Hudson River Trading)

**Concurrency / Systems**
1. "Explain the GIL. How does it affect multithreaded Python? How do you work around it for CPU-bound tasks?" (Phase 4 Day 27)
2. "Implement a lock-free SPSC ring buffer. What memory ordering guarantees do you need?" (Phase 8 Day 64)
3. "Design a market data processing pipeline that uses all cores. How do you handle backpressure?" (Phase 5 Day 36 + Phase 7)
4. "What is false sharing? How would you detect and fix it?" (Phase 1 Day 4)
5. "Compare spin locks vs mutexes. When would you use each in a low-latency system?" (Phase 5 Day 39)
6. "Walk through what happens when two threads contend on a lock at the CPU level." (Phase 1 Day 5 + Phase 8 Day 58)

**Coding**
7. Build a bounded blocking queue with multiple producers and consumers. (Phase 3 Day 20)
8. Implement a thread pool with graceful shutdown. (Phase 3 Day 19)

### Jump Trading

**Low-Latency Concurrency**
1. "Explain memory ordering: acquire, release, seq_cst. What does x86 TSO give you for free?" (Phase 8 Day 58)
2. "Design an order matching engine. How do you shard across symbols while maintaining price-time priority?" (Phase 9 Day 73)
3. "What is the LMAX Disruptor pattern? Why is it faster than a traditional queue?" (Phase 8 Day 64)
4. "How do you pin threads to CPU cores? What's the NUMA implication?" (Phase 5 Day 39)
5. "Explain CAS. What's the ABA problem and how do you solve it?" (Phase 8 Day 59-60)
6. "Compare asyncio vs threading for I/O-bound workloads. When does each win?" (Phase 4 Day 31 + Phase 6)

**Coding**
7. Implement a lock-free stack with CAS. (Phase 8 Day 60)
8. Build a concurrent rate limiter that handles burst traffic. (Phase 3 Day 21)

### Jane Street

**Concurrency Fundamentals**
1. "Explain deadlock conditions. Given this code, identify the deadlock and fix it." (Phase 1 Day 9 + Phase 4 Day 32)
2. "What's priority inversion? How did it crash the Mars Pathfinder?" (Phase 1 Day 10)
3. "Implement the dining philosophers without deadlock. Prove your solution is deadlock-free." (Phase 2 Day 13)
4. "What's a condition variable? How does it differ from busy-waiting?" (Phase 1 Day 7)

**Systems Design**
5. "Design a thread-safe LRU cache. What granularity of locking would you use?" (Phase 3 Day 23)
6. "How would you test concurrent code for correctness? What tools exist?" (Phase 5 Day 40)

### Citadel Securities

**Infrastructure / Concurrency**
1. "Explain the actor model. How does it compare to shared-memory concurrency?" (Phase 5 Day 37)
2. "Design a distributed task queue with at-least-once delivery and idempotency." (Phase 9 Day 71 + Day 66)
3. "What are CRDTs? When would you use eventual consistency?" (Phase 9 Day 66)
4. "How does Python's multiprocessing.shared_memory work? What are the pitfalls?" (Phase 7 Day 55)
5. "Explain structured concurrency. How do TaskGroups improve over gather()?" (Phase 6 Day 46)

**Coding**
6. Implement a producer-consumer pipeline with backpressure. (Phase 2 Day 11 + Phase 5 Day 36)
7. Build a distributed lock using sockets. (Phase 9 Day 68)

### Tower Research Capital

**Concurrency**
1. "Compare threads, processes, and async in Python. When do you use each?" (Phase 4 Day 29)
2. "What is a seqlock? When is it better than a reader-writer lock?" (Phase 8 Day 63)
3. "Implement a read-copy-update (RCU) pattern." (Phase 8 Day 63)
4. "How do you profile a multithreaded Python program? Walk through py-spy and perf." (Phase 5 Day 41)

### Two Sigma

**Systems / Concurrency**
1. "Explain happens-before relationships. How does a data race differ from a race condition?" (Phase 8 Day 58)
2. "Design an event-driven system with pub/sub and partitioned consumption." (Phase 9 Day 72)
3. "How does io_uring compare to epoll for async I/O?" (Phase 6 Day 50 + OS repo)
4. "What is the Saga pattern? How do you handle partial failures in distributed transactions?" (Phase 9 Day 70)

### Optiver / IMC Trading

**Fundamentals**
1. "What's a semaphore? Implement a connection pool using one." (Phase 1 Day 8)
2. "Explain readers-writers problem. Implement a solution that prevents writer starvation." (Phase 2 Day 12)
3. "What is thread-local storage? When would you use it vs passing context explicitly?" (Phase 3 Day 26)
4. "How do huge pages affect performance in a latency-sensitive system?" (Phase 5 Day 39)

### DRW

**Infrastructure**
1. "Design a concurrent logging system that doesn't block the hot path." (Phase 3 Day 25)
2. "Implement leader election between processes." (Phase 9 Day 69)
3. "What's copy-on-write? How does fork() use it?" (Phase 1 Day 3)

### Graviton Research Capital

**Concurrency / Low-Latency**
1. "You're implementing a spin lock for a low-latency order book. When does spinning waste more CPU than a mutex? How do you decide the spin count before falling back to a syscall?" (Phase 1 Day 5)
2. "Explain compare-and-swap (CAS) at the hardware level. What happens in the cache coherence protocol when two cores execute CAS on the same cache line simultaneously?" (Phase 4 Day 33)
3. "Implement a lock-free SPSC ring buffer using only acquire/release memory ordering (not seq_cst). Prove why seq_cst is unnecessary for the single-producer single-consumer case." (Phase 8 Day 64)
4. "Explain the Disruptor pattern's sequence barrier. How does it achieve mechanical sympathy with CPU caches, and why is padding the sequence counter to a full cache line critical?" (Phase 8 Day 64)
5. "You're building a tick-to-trade pipeline with a p99 latency budget of 5 microseconds. How do you use spin locks, CPU pinning, and pre-allocated memory pools together to hit this target?" (Phase 5 Day 39)
6. "Implement a thread pool optimized for sub-microsecond task dispatch latency. How do you avoid the overhead of condition variable signaling for waking worker threads?" (Phase 3 Day 19)
7. "Design a zero-copy shared memory ring buffer between a C++ producer process and a Python consumer process. What synchronization primitives do you need at the shared memory level?" (Phase 7 Day 55-56)
8. "Your order matching engine processes 1 million orders/second. How do you shard the order book across threads while maintaining FIFO ordering within each price level?" (Phase 9 Day 73)

### Alphagrep

**Concurrency / Thread Design**
1. "In Python, two threads update a shared list — one appending, one popping. The GIL makes individual bytecodes atomic, but why can this still produce incorrect results? Show a concrete interleaving." (Phase 1 Day 2)
2. "Design a thread pool where worker threads can dynamically grow and shrink based on load. What metrics do you monitor, and how do you avoid thrashing between growth and shrinkage?" (Phase 3 Day 19)
3. "Design a multi-stage producer-consumer pipeline where each stage has different throughput. How do you size intermediate buffers and detect when a stage becomes a bottleneck?" (Phase 2 Day 11)
4. "Your CPU-bound Python code runs on 8 cores but gets no speedup from threading due to the GIL. Compare three approaches: multiprocessing, C extension with GIL release, and free-threaded Python (PEP 703). What are the trade-offs of each?" (Phase 4 Day 27)
5. "Design a pipeline with 3 stages (parse, enrich, write) where each stage can be backed by a configurable number of threads. How do you implement backpressure between stages without blocking the fastest stage?" (Phase 5 Day 36-38)
6. "Compare striped locking, lock-free CAS, and RCU for a concurrent data structure with 99% reads and 1% writes. Which gives the best throughput and why?" (Phase 8 Day 63)
7. "Design a distributed task queue where tasks can be cancelled mid-execution. How do you handle the race between cancellation and task completion?" (Phase 9 Day 71)

### Quantbox Research

**Concurrency / Lock-Free Algorithms**
1. "Implement a basic test-and-set lock using only atomic operations. What's the difference between TAS and TTAS (test-and-test-and-set) in terms of cache coherence traffic?" (Phase 1 Day 5)
2. "Implement a thread-safe bounded queue using only CAS operations (no locks). How does your approach handle the case where the queue is full?" (Phase 2 Day 11)
3. "Implement a concurrent queue that supports both blocking and non-blocking dequeue. What atomic operations do you need for the non-blocking path?" (Phase 3 Day 20)
4. "What is the difference between lock-free and wait-free algorithms? Give a practical example where lock-free is sufficient and one where you need wait-free guarantees." (Phase 4 Day 33)
5. "Explain the difference between a compiler memory barrier and a CPU memory barrier (mfence/lfence/sfence). When do you need each, and what happens if you use the wrong one?" (Phase 5 Day 39)
6. "Implement a lock-free stack with safe memory reclamation using hazard pointers. What problem does this solve that tagged pointers (ABA counter) cannot?" (Phase 8 Day 60)
7. "Implement an async bounded queue using only asyncio primitives (no threading locks). How does the async version's fairness differ from a threaded bounded queue?" (Phase 6 Day 47)

### Quadeye

**Concurrency / Cache-Aware Systems**
1. "Two threads increment adjacent fields in a struct. Throughput drops 10x compared to incrementing fields in separate cache lines. Explain why and fix it without changing the algorithm." (Phase 1 Day 4)
2. "Design a concurrent hash map that minimizes false sharing between threads operating on different keys. How do you choose the number of shards and the shard-to-cacheline mapping?" (Phase 3 Day 23)
3. "Your multithreaded application shows 400% CPU usage but only 1.5x throughput compared to single-threaded. Cache miss counters are high. Diagnose the likely cause and propose a fix involving data layout." (Phase 4 Day 29)
4. "Your 16-core system has 2 NUMA nodes. Threads on node 0 access data allocated on node 1, causing 3x latency. How do you restructure your concurrent application for NUMA awareness?" (Phase 5 Day 39)
5. "Design a concurrent hash map where readers never block and writers use fine-grained CAS. How do you handle table resizing without stopping readers?" (Phase 8 Day 63)
6. "Your multiprocessing workers are allocated across NUMA nodes. Data allocated by the main process is on node 0, but workers on node 1 access it frequently. How do you fix the cross-node memory access penalty?" (Phase 7 Day 52)
7. "Design a distributed concurrent hash map sharded across machines. How do you handle rebalancing when a node joins or leaves without blocking readers?" (Phase 9 Day 65-68)

### NK Securities

**Concurrency / IPC & Multiprocessing**
1. "Compare pipes, Unix domain sockets, and shared memory for IPC between a market data receiver process and a strategy process. What are the latency characteristics of each?" (Phase 1 Day 1)
2. "You have a producer process and three consumer processes communicating via shared memory. How do you signal consumers that new data is available without using busy-waiting?" (Phase 2 Day 11)
3. "Design a concurrent logging system where multiple processes (not threads) write to a shared log file. How do you prevent interleaved writes without a global lock?" (Phase 3 Day 25)
4. "Compare fork() vs spawn() for creating worker processes in Python. Your main process has open database connections and a thread pool — what happens to them after fork()?" (Phase 4 Day 28)
5. "Design an IPC mechanism using shared memory and futexes for low-latency communication between a C++ market data handler and a Python strategy engine." (Phase 5 Day 38-39)
6. "Design a shared memory region that allows a producer process to publish market data snapshots and 10 consumer processes to read them lock-free. How do you handle readers that fall behind?" (Phase 7 Day 55)
7. "You need to share a lock-free queue between two processes via shared memory. What additional challenges arise compared to sharing it between threads in the same address space?" (Phase 8 Day 64)
8. "Implement a low-latency IPC protocol using Unix domain sockets with zero-copy message passing. How does this compare to shared memory for messages under 4KB?" (Phase 9 Day 67)

### WorldQuant

**Concurrency / Distributed & Orchestration**
1. "You're designing a system where 200 workers process independent tasks but must report progress to a coordinator. What concurrency primitive minimizes coordinator bottleneck?" (Phase 1 Day 7)
2. "Design a task scheduling system where tasks have priorities and dependencies. How do you ensure high-priority tasks aren't starved by long-running low-priority ones?" (Phase 2 Day 14)
3. "Implement a distributed rate limiter that works across multiple Python processes on the same machine. How do you handle clock skew between processes?" (Phase 3 Day 21)
4. "Design a task orchestration system where async I/O tasks feed into CPU-bound processing stages. How do you prevent the async event loop from being blocked by slow synchronous code?" (Phase 4 Day 31)
5. "You have a distributed pipeline processing financial data across 50 machines. How do you implement end-to-end backpressure so upstream producers slow down when any downstream consumer is overwhelmed?" (Phase 5 Day 36)
6. "Design an async task orchestration system that executes a DAG of 1000 tasks with dependencies, rate limits per task type, and automatic retries with exponential backoff." (Phase 6 Day 45-48)
7. "Design a distributed rate limiter that enforces a global rate limit of 10,000 requests/second across 50 service instances. How do you handle network partitions between instances?" (Phase 9 Day 65-66)
8. "Implement an event-driven architecture where events from multiple sources must be processed in causal order across distributed consumers. How do you handle out-of-order delivery?" (Phase 9 Day 72)

### SIG (Susquehanna International Group)

**Concurrency Fundamentals (education-focused)**
1. "Explain the difference between a mutex and a semaphore. When would you choose one over the other in a producer-consumer system?" (Phase 1 Day 5, 8)
2. "Implement a producer-consumer pattern using only condition variables. Walk through the signaling protocol step by step." (Phase 2 Day 11)
3. "Implement a thread pool that supports task priorities. How do you prevent low-priority task starvation?" (Phase 3 Day 19)
4. "Explain Python's GIL with a diagram showing how threads alternate execution. What happens to I/O-bound vs CPU-bound threads?" (Phase 4 Day 27)
5. "You have a synchronous library that blocks for 100ms per call. Walk through three approaches to use it from an async application." (Phase 6 Day 44)
6. "Explain the trade-offs between fork() and spawn() start methods. Show a scenario where fork() causes a subtle bug with threading and database connections." (Phase 7 Day 52)
7. "Explain CAS to someone who has never seen it. Then implement an atomic counter using CAS and demonstrate why naive increment is not thread-safe." (Phase 8 Day 59, 62)
8. "Explain the CAP theorem with a concrete example for a distributed trading system cache. Walk through CP vs AP trade-offs." (Phase 9 Day 65-66)

### DE Shaw

**Advanced Concurrency Theory**
1. "Prove that a test-and-set lock is starvation-possible. What additional mechanism do you need to guarantee bounded waiting?" (Phase 1 Day 5)
2. "Prove that the resource hierarchy solution to dining philosophers is deadlock-free. What is the maximum parallelism for N philosophers?" (Phase 2 Day 13)
3. "Formally define linearizability vs sequential consistency. Give an execution trace that is sequentially consistent but not linearizable." (Phase 4 Day 33)
4. "Design a parallel merge sort that achieves O(n log n / p) work with p processors. What is the optimal task granularity before switching to sequential sort?" (Phase 5 Day 38-39)
5. "Prove that a coroutine scheduler using cooperative multitasking cannot deadlock in the traditional sense. What analogous liveness failure can occur?" (Phase 6 Day 43-44)
6. "Design a parallel algorithm for matrix multiplication using shared memory between processes. How do you partition for cache locality?" (Phase 7 Day 55-57)
7. "Prove that the Michael-Scott lock-free queue is linearizable. Identify the linearization points for enqueue and dequeue." (Phase 8 Day 61)
8. "Compare Raft and Paxos for distributed consensus. Under what network conditions does Raft's leader-based approach become a bottleneck?" (Phase 9 Day 69)

### Point72

**Concurrent Data Pipelines & Monitoring**
1. "How would you instrument a concurrent system with 50 threads to detect when threads spend more time waiting on locks than doing useful work?" (Phase 1 Day 5-7)
2. "You have a 5-stage data pipeline where each stage has different throughput. How do you monitor queue depths between stages to detect bottlenecks before data loss?" (Phase 2 Day 11)
3. "Design a task orchestration system that retries failed tasks with exponential backoff while maintaining a global concurrency limit. How do you monitor retry storms?" (Phase 3 Day 19-21)
4. "Your concurrent pipeline has p50=100us but p99=50ms. Design a monitoring system that tracks per-stage latency contributions and identifies tail latency causes in real-time." (Phase 5 Day 39-41)
5. "Design an async data pipeline ingesting from 10 sources with different reliability characteristics. How do you implement per-source circuit breakers without blocking the event loop?" (Phase 6 Day 48-49)
6. "Your multiprocessing pipeline has 4 stages. How do you instrument inter-process queues to detect backpressure and automatically scale workers per stage?" (Phase 7 Day 54)
7. "Design a distributed data pipeline with exactly-once processing semantics. How do you handle duplicate detection across pipeline restarts and worker failures?" (Phase 9 Day 66, 71)

### Rubrik

**Distributed Locking & Concurrent Backup/Restore**
1. "Design a concurrent backup system that must snapshot a set of files atomically while the application continues writing. How do you ensure snapshot consistency?" (Phase 3 Day 22-23)
2. "Design automated deadlock detection and recovery for concurrent backup jobs competing for shared resources (tape drives, network bandwidth)." (Phase 4 Day 32)
3. "Design a parallel deduplication engine for backup data where multiple threads check/update a shared hash index. How do you partition work to minimize lock contention?" (Phase 5 Day 38-41)
4. "Design an async system that coordinates backup streams across multiple storage targets. How do you implement timeout-based failover without cancelling successful writes?" (Phase 6 Day 49)
5. "Implement a parallel restore operation that reads backup chunks from multiple sources and writes them to disk in order. How do you coordinate out-of-order chunk arrival?" (Phase 7 Day 54-55)
6. "Design a concurrent data structure for tracking which data blocks have been backed up — must support concurrent mark, unmark, and iteration. Compare lock-free bitmap vs concurrent skip list." (Phase 8 Day 63)
7. "Implement a distributed locking service for coordinating backup jobs. Compare Raft-based lock vs lease-based lock with heartbeats. What happens during a network partition?" (Phase 9 Day 68-69)

### Akuna Capital

**Lock-Free & Low-Latency Concurrency**
1. "Compare a spin lock vs a mutex for protecting a shared order queue accessed by two threads. At what contention level does spinning become wasteful?" (Phase 1 Day 5)
2. "Design a bounded queue for a trading system where the producer (market data feed) must never block. What's the drop policy when the queue is full — oldest or newest?" (Phase 2 Day 11)
3. "Implement a thread pool where worker wake-up latency is minimized. Compare eventfd, futex, and pipe-based signaling for waking idle workers." (Phase 3 Day 19)
4. "Your Python trading system's throughput is GIL-limited. Compare releasing the GIL in a C extension vs using shared memory IPC between processes. What are the latency implications?" (Phase 4 Day 27-28)
5. "Design a spin-wait strategy for a trading system: pure spin, spin-then-yield, or spin-then-park. How do you tune the spin count based on expected wait time and CPU topology?" (Phase 5 Day 39)
6. "Compare multiprocessing.Queue vs a shared memory ring buffer for passing 64-byte market data updates between processes. Quantify the latency difference." (Phase 7 Day 53-55)
7. "Implement a lock-free SPSC queue optimized for a market data feed to strategy engine path. What memory ordering is minimally required and why?" (Phase 8 Day 64)

### Five Rings Capital

**Deep Concurrency Fundamentals & First-Principles Reasoning**
1. "From first principles, derive all four Coffman conditions for deadlock. Prove that removing any single condition prevents deadlock, and explain which is cheapest to break." (Phase 1 Day 9)
2. "Three threads must coordinate to print 'ABC' repeatedly. Design a solution and prove it cannot deadlock or livelock." (Phase 2 Day 14-15)
3. "Design a thread-safe LRU cache and analyze throughput under contention. At what read/write ratio does a single lock become the bottleneck? Derive the crossover point." (Phase 3 Day 23)
4. "Given N threads and M locks, derive the upper bound on possible lock orderings. How does this inform practical deadlock prevention?" (Phase 4 Day 32)
5. "Derive Amdahl's law from first principles. With 5% serial execution and 64 cores, what is theoretical max speedup? Factor in synchronization overhead — how does the real curve differ?" (Phase 5 Day 39)
6. "Explain from first principles how asyncio.Lock works without OS threads. What guarantees does it provide that threading.Lock does not, and vice versa?" (Phase 6 Day 47)
7. "Explain why acquire/release ordering is sufficient for SPSC but not MPMC. Derive minimum MPMC ordering constraints from first principles." (Phase 8 Day 58, 64)
8. "A distributed system has N nodes. Prove that any consensus protocol requires at least N/2 + 1 nodes to agree for safety. What happens if you relax this to N/3 + 1?" (Phase 9 Day 65-66)

### Common Across All Firms

These questions appear at nearly every HFT systems interview:

| Question | Relevant Phase |
|----------|---------------|
| "What is the GIL and how do you work around it?" | Phase 4 Day 27 |
| "Implement a thread-safe queue" | Phase 2 Day 11, Phase 3 Day 20 |
| "Explain deadlock conditions and prevention" | Phase 1 Day 9, Phase 4 Day 32 |
| "Threads vs processes vs async — when to use each?" | Phase 4 Day 29, Phase 6 |
| "What is a race condition? Find the bug in this code." | Phase 5 Day 40 |
| "What is CAS? Explain the ABA problem." | Phase 8 Day 59-60 |
| "Design a rate limiter" | Phase 3 Day 21 |
| "What is false sharing?" | Phase 1 Day 4 |
| "How does epoll work?" | Phase 6 Day 50 |
| "Explain memory ordering (acquire/release)" | Phase 8 Day 58 |
| "Implement producer-consumer" | Phase 2 Day 11 |
| "What's a spin lock? When is it appropriate?" | Phase 5 Day 39 |
| "What is the actor model?" | Phase 5 Day 37 |
| "How do you debug a deadlock in production?" | Phase 4 Day 32 |
| "Explain backpressure. How do you implement it?" | Phase 5 Day 36 |
| "What is a ring buffer? Why is it cache-friendly?" | Phase 8 Day 64 |

---

## Progress Tracker

```
Phase 1:  [1] [2] [3] [4] [5] [6] [7] [8] [9] [10] [cap] [buf]
Phase 2:  [11] [12] [13] [14] [15] [16] [17] [18] [cap] [buf]
Phase 3:  [19] [20] [21] [22] [23] [24] [25] [26] [cap] [buf]
Phase 4:  [27] [28] [29] [30] [31] [32] [33] [34] [35] [buf]
Phase 5:  [36] [37] [38] [39] [40] [41] [42] [cap] [buf]
Phase 6:  [43] [44] [45] [46] [47] [48] [49] [50] [51] [cap] [buf]
Phase 7:  [52] [53] [54] [55] [56] [57] [cap] [buf]
Phase 8:  [58] [59] [60] [61] [62] [63] [64] [cap] [buf]
Phase 9:  [65] [66] [67] [68] [69] [70] [71] [72] [73] [cap] [buf]
Phase 10: [74] [mock]
```

## Tips for Weekend Learning

- **Saturday = learn, Sunday = practice.** Read the content day on Saturday, do the exercise on Sunday. If both feel light, do two content days on Saturday and both exercises on Sunday.
- **Buffer weekends are not optional.** Use them to re-do exercises you struggled with, build a small project, or just rest. Burnout kills learning speed.
- **Run every demo.** Don't just read the code -- `python day_XX.py` and watch the output. Modify parameters and re-run.
- **Do exercises before checking solutions.** The struggle is where learning happens.
- **Keep a notes file.** Write down things that surprised you -- those are the insights that stick.
- **LeetCode practice.** After completing a day with a LeetCode reference, try solving it on LeetCode itself. The exercise files use the same problem structure but LeetCode's judge catches edge cases you might miss.
- **Interview prep is not optional.** Day 74 exists to train you to perform under pressure. Do the timed exercises honestly -- set a timer, no peeking at solutions.
- **Preview days (28, 31, 33) are intentional.** They give you the "why" and "when" before the deep-dive phases give you the "how." When you reach the deep-dive, re-read the preview -- you'll appreciate the connections.
