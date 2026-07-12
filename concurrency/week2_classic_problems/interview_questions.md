# Interview Questions — week2_classic_problems

_Concurrency curriculum. Firm-attributed questions for this phase, extracted from `SCHEDULE.md`. Day numbers point to the content/exercise file that prepares you for each question._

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
- "Design a multi-stage data pipeline where each stage has a different number of workers. How do you implement backpressure between stages using only standard library primitives?" — Squarepoint Capital (Day 11)
- "Implement a task scheduler that dispatches jobs to worker threads based on priority and estimated execution time. How do you prevent priority inversion?" — Squarepoint Capital (Day 14)
- "Implement a producer-consumer queue where the producer must never block and the consumer must wake within 1 microsecond of new data arriving. What synchronization strategy minimizes wake-up latency?" — Headlands Technologies (Day 11)
- "Design a low-latency bounded buffer where the producer writes market data and the consumer processes it. How do you avoid kernel transitions in the signaling path?" — Headlands Technologies (Day 11)
- "Design a concurrent order management system where market data updates flow through a producer-consumer pipeline. How do you handle the case where the consumer (risk check) is slower than the producer (market data)?" — Flow Traders (Day 11)
- "Implement a readers-writers pattern for a shared order book where reads (price queries) vastly outnumber writes (order updates). What's your locking strategy?" — Flow Traders (Day 12)
- "Build a concurrent trade blotter where one thread appends new trades and multiple threads query historical trades. How do you minimize locking on the read path?" — Flow Traders (Day 12)
- "You need to process 1TB of financial time-series data. Design a parallel processing pipeline that splits data by time range, processes each chunk independently, and merges results. How do you handle chunks at range boundaries?" — AQR Capital Management (Day 11)
- "Implement a parallel reduce pattern where multiple threads compute partial sums of a dataset. How do you merge results efficiently without a single global lock?" — AQR Capital Management (Day 14)
- "Implement a producer-consumer pattern optimized for a single producer publishing market events and multiple consumers applying different strategies. How do you ensure each consumer sees every event without duplicating data?" — QRT (Day 11)
- "Design a concurrent barrier that releases N threads simultaneously for coordinated strategy execution. How do you minimize the jitter between the first and last thread to proceed?" — QRT (Day 13-14)
- "Implement a lock-free single-producer multi-consumer broadcast pattern for distributing market data to strategy threads. How does this differ from a shared queue with locks?" — QRT (Day 11)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Several firms grade whether your concurrent code actually COMPILES and runs, not just pseudocode — the follow-up "twist" is the point._

- "Solve Dining Philosophers so five philosophers eat without deadlock or starvation." — DE Shaw (Day 13)
  - ↳ Twist: resource ordering / an arbitrator to break the circular wait; write code that actually compiles (a candidate was rejected for syntax errors despite good reasoning).
- "Semaphore vs mutex (binary vs counting); producer-consumer with condition variables." — DE Shaw (Day 11)
- "Implement a thread-safe queue (mutex + condition variable), handle spurious wakeups, then rewrite it lock-free (SPSC), then add bounded-queue backpressure." — Optiver/HRT (Day 11)
  - ↳ Twist: the escalating ladder — correctness first, then lock-free, then backpressure.
